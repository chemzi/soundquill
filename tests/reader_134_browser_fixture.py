"""Local data and provider for the production Reader 1.3.4 browser check."""
import json
import math
import subprocess
import threading
import time
import uuid
import wave

import httpx

from backend.providers import OpenAICompatibleProvider
from backend.reader_contract import PROMPT_STRINGS
from reader_fixture import FixtureProvider, UNIT_LINE, wire_answer, wire_stage


AUDIO_TITLE = '河岸花园的四季观察.wav'
BROKEN_AUDIO_TITLE = '损坏音轨的字幕核对.wav'
GRID_TITLE = '花园观察记录合集.txt'
HTTP_TITLE = '服务失败验收.txt'
LENGTH_TITLE = '篇幅失败验收.txt'
VIDEO_TITLE = '前奏访谈验收.mp4'
HTTP_MARKER = '模拟服务错误。'
LENGTH_MARKER = '模拟篇幅超限。'
MEDIA_DURATION = 900
TOPICS = (
    '记录水位变化', '区分栖息环境', '保持采样间隔', '比较不同季节', '核对观察条件',
    '追踪岸边植物', '检查记录误差', '归纳重复现象', '保存观察依据',
)
OBSERVATIONS = (
    '观察员沿着固定的路线从河岸起点开始记录，每次先核对当天的天气、光照和观测位置。',
    '同一地点由不同观察员分别填写原始记录，完成后才汇总，以便检查测量之间的差异。',
    '连续两个观测周期出现相似的变化，记录中保留当时的时间与条件，便于回看原始依据。',
    '记录同一事项时采用前后一致的单位，并且在对照表中标出缺测位置和可能的误差来源。',
    '最后把能够核对的原始记录按出现顺序保存，同时注明这份记录仅适用于本次观察。',
)


class Reader134Provider(FixtureProvider):
    requires_text_consent = True
    model = 'synthetic-local'
    base_url = 'https://fixture.invalid/v1'

    def __init__(self, config):
        self.config = config.copy()

    def generate_stream(self, messages, cancel, delta):
        provider = OpenAICompatibleProvider(**self.config, transport=httpx.MockTransport(self.qa_response))
        try:
            return provider.generate_stream(messages, cancel, delta)
        finally:
            provider.close()

    @staticmethod
    def qa_response(request):
        payload = json.loads(json.loads(request.content)['messages'][-1]['content'])
        if '等待停止' in payload['question']:
            time.sleep(3)
        sources = payload['sources']
        if any('就只是在前奏里有提' in source['text'] for source in sources):
            answer = '这句话出现在前奏里。访谈未补充更多细节。'
            citations = [dict(segment_id='seg000001', quote='就只是在前奏里有提')]
        else:
            answer = ('文章的核心主张是：河岸观察要用一致的方法记录，并保留能复核的原始依据。\n\n'
                      '观察员沿固定路线采样，先记录天气、光照和地点，再分别记录、汇总并比较结果。')
            citations = [dict(segment_id=source['id'], quote=source['text'][:22]) for source in sources[:4]]
            citations[0]['segment_id'] = sources[1]['id']
        result = dict(schema='qa-v1', answer=answer, citations=citations + [dict(segment_id='seg000001', quote='没有这条引文')],
                      uncertainty='结论限于这份观察记录。' if len(citations) > 1 else '')
        event = dict(choices=[dict(delta=dict(content=json.dumps(result, ensure_ascii=False)), finish_reason='stop')])
        return httpx.Response(200, text=f'data: {json.dumps(event)}\n\ndata: [DONE]\n\n')

    def generate(self, messages, cancel):
        content = messages[-1]['content']
        stage = wire_stage(messages)
        if stage == 'overview':
            return wire_answer(stage, content)

        rows = UNIT_LINE.findall(content)
        aliases = [alias for alias, _ in rows]
        full = ''.join(sentence for _, sentence in rows)
        if HTTP_MARKER in full:
            transport = httpx.MockTransport(
                lambda request: httpx.Response(503, text='fixture-private-provider-body')
            )
            provider = OpenAICompatibleProvider(
                'https://fixture.invalid/v1', 'synthetic-local', 'synthetic-test-only',
                transport=transport,
            )
            try:
                return provider.generate(messages, cancel)
            finally:
                self.last_response_diagnostics = provider.last_response_diagnostics
                provider.close()
        if stage == 'concise':
            ratio = .4
            if LENGTH_MARKER in full:
                ratio = .9 if PROMPT_STRINGS['repair_header'] in content else .75
            return dict(text=full[:round(len(full) * ratio)], conditionIds=aliases[-1:])

        claims = [
            dict(title=title, detail='按来源保留本项观察、当时条件和复核方法，便于检查记录的一致性。',
                 sentenceIds=aliases[index * 5:(index + 1) * 5])
            for index, title in enumerate(TOPICS) if len(aliases) >= (index + 1) * 5
        ]
        return dict(title='河岸花园的观察方法', takeaway='按顺序记录观察条件、过程与结果，可逐项回看现场依据。',
                    roles=['practice'], conditionIds=aliases[-1:], excerptSentenceIds=aliases[:3],
                    claims=claims)


def subtitles_time(seconds):
    minutes, seconds = divmod(seconds, 60)
    return f'00:{minutes:02d}:{seconds:02d},000'


def timed_project(module, name, srt_text):
    job = module.import_transcript(dict(format='srt', name=name, text=srt_text))
    return module.save(dict(job, extension='.wav', duration=MEDIA_DURATION,
                            input_source=dict(job['input_source'], kind='media-subtitle', language='zh')))


def seed_processing_job(module):
    identifier, attempt = uuid.uuid4().hex, uuid.uuid4().hex
    folder = module.DATA / identifier
    folder.mkdir()
    job = dict(id=identifier, asr_attempt_id=attempt, name='长录音处理验收.wav', extension='.wav',
               provider='nano', state='running', stage='transcribing', exports=[], warnings=[], error=None,
               folder=folder, storage_root=str(folder.parent), lock=threading.Lock(), cancel_event=threading.Event())
    module.atomic_json(folder/'asr_stage.json', {'attempt_id': attempt, 'stage': 'model_loading'})
    module.jobs[identifier] = job
    return module.save(job)


def seed_asr_recovery_job(module):
    identifier, attempt = uuid.uuid4().hex, uuid.uuid4().hex
    folder = module.DATA / identifier
    folder.mkdir()
    for name in ('input.wav', 'audio.wav'):
        (folder / name).write_bytes(b'Synthetic recovery fixture')
    with module.asr_gate_lock:
        module.unconfirmed_asr[identifier] = None
        marker = dict(job_id=identifier, attempt_id=attempt, status='pending', reason='process_scope_unconfirmed')
        module.atomic_json(module.DATA / 'asr-gates' / (attempt + '.json'), marker)
        module.atomic_json(module.DATA / 'asr-exit-unconfirmed.json', marker)
        job = module.save(dict(id=identifier, asr_attempt_id=attempt, name='转写解锁验收.wav', extension='.wav',
                               provider='nano', state='failed', stage='failed', exports=[], warnings=[],
                               error='合成取消失败记录', asr_exit_guard_pending=True, asr_exit_unconfirmed=True))
    module.runtime_config_state = lambda: ({}, {})
    return job


def seed_projects(module):
    from long_job_fixture import long_job
    historical = long_job(uuid.uuid4().hex)
    with module.db() as con:
        con.execute('INSERT INTO jobs VALUES (?,?)',
                    (historical['id'], json.dumps(historical, ensure_ascii=False)))

    cues = []
    sentences = []
    for index, topic in enumerate(TOPICS):
        for (start, end), observation in zip(((12, 14), (14, 16), (31, 34), (56, 59), (83, 86)), OBSERVATIONS):
            start += index * 100
            end += index * 100
            sentence = f'{topic}时，{observation}'
            sentences.append(sentence)
            cues.append(f'{len(cues) + 1}\n{subtitles_time(start)} --> {subtitles_time(end)}\n{sentence}')
    subtitles = '\n\n'.join(cues)
    audio = timed_project(module, AUDIO_TITLE, subtitles)
    folder = module.project_folder(audio)
    sample_rate = 8000
    one_second = bytes(128 + round(12 * math.sin(i * 2 * math.pi * 330 / sample_rate))
                       for i in range(sample_rate))
    with wave.open(str(folder / 'input.wav'), 'wb') as wav:
        wav.setparams((1, 1, sample_rate, 0, 'NONE', 'not compressed'))
        wav.writeframes(one_second * MEDIA_DURATION)
    broken_subtitles = subtitles.replace(OBSERVATIONS[0], '这条合成字幕可单独核对内容，音频文件故意无法解码。', 1)
    broken = timed_project(module, BROKEN_AUDIO_TITLE, broken_subtitles)
    (module.project_folder(broken) / 'input.wav').write_bytes(b'Synthetic fixture with invalid WAV bytes.')

    source = '\n\n'.join(sentences)
    measured_length = len(LENGTH_MARKER) + sum(map(len, sentences))
    padding_length = (-measured_length - 1) % 20 + 1
    padding = '补充保留原始观测记录以便核对时间与所在位置'[:padding_length - 1] + '。'
    for name, content in (
        (GRID_TITLE, '\n\n'.join((source, source, source))),
        (HTTP_TITLE, HTTP_MARKER + source),
        (LENGTH_TITLE, LENGTH_MARKER + source + '\n\n' + padding),
    ):
        document = module.import_transcript(dict(format='plain', name=name, text=content))
        if name == GRID_TITLE:
            service = module.analysis_service
            project = document['id']
            session = service.create_session(project)['id']
            point = dict(claim='历史观察认为，固定采样方法有利于复核。', attribution='author_claim',
                         citations=[dict(segment_id='seg000001', quote=sentences[0][:12])])
            result = dict(schema='understanding-v2', overview=dict(point_index=0), points=[point])
            turn = dict(project_id=project, session_id=session, generation_id='old-qa-fixture', turn_id='old-qa-fixture',
                        state='completed', question='历史观察的结论是什么？', pipeline_version=6, result=result)
            with service.db() as db:
                db.execute('INSERT INTO chat_turns VALUES (?,?,?,?,?,?)',
                           (turn['generation_id'], project, session, 'old-qa-request', '{}', json.dumps(turn)))

    video = module.import_transcript(dict(format='srt', name=VIDEO_TITLE,
        text='1\n00:00:00,000 --> 00:00:04,000\n先说明背景。\n\n'
             '2\n00:00:04,000 --> 00:00:08,000\n😀随后换了话题。就只是在前奏里有提。'))
    destination = module.project_folder(video) / 'input.mp4'
    subprocess.run(['ffmpeg', '-hide_banner', '-loglevel', 'error', '-f', 'lavfi', '-i', 'color=c=0x465d50:s=320x180:r=25',
        '-f', 'lavfi', '-i', 'sine=frequency=330:sample_rate=44100', '-t', '8', '-c:v', 'libx264', '-pix_fmt', 'yuv420p',
        '-c:a', 'aac', '-shortest', str(destination)], check=True)
    module.save(dict(video, extension='.mp4', input_source=dict(video['input_source'], kind='media-subtitle', language='zh')))
    return audio['id']
