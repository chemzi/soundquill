"""Normalize engine-provided timestamps, never invent alignment."""
import math
import re
from datetime import timedelta
import srt

SEGMENTATION_VERSION = 'sentence-observed-v1'
SENSEVOICE_TIMING = 'sensevoice-local-ctc-forced-alignment'
SENSEVOICE_CHUNK_WINDOW = 'sensevoice-observed-chunk-window'
SOFT_CUE_CHARS, HARD_CUE_CHARS = 96, 160
PREFERRED_CUE_SECONDS, MAX_CUE_SECONDS = 20, 30
# Protect numeric expressions/units and Latin words; never correct ASR text.
PROTECTED_TEXT = re.compile(
    r'(?:[$€£¥￥]\s*)?[+-]?[0-9０-９]+(?:[.,．][0-9０-９]+)*'
    r'(?:\s*(?:人民币|美元|欧元|千克|公斤|毫升|公里|厘米|万元|亿元|元|欧|块|吨|克|升|米|秒|分钟|小时|岁|个|%|％|kg|km|cm|ml|USD|CNY|EUR))?'
    r"|[A-Za-z]+(?:['’\-][A-Za-z]+)*", re.IGNORECASE)

def cue_ranges(tokens):
    """Sentence-first, bounded cues over the complete observed token stream."""
    text=''.join(t['text'] for t in tokens)
    offsets=[0]
    for t in tokens:
        if len(t['text'])>HARD_CUE_CHARS:
            raise ValueError('单个时间戳token过长，无法在不估算时间的情况下安全分段。')
        offsets.append(offsets[-1]+len(t['text']))
    protected=[(m.start(),m.end()) for m in PROTECTED_TEXT.finditer(text)]
    if any(end-start>HARD_CUE_CHARS for start,end in protected):
        raise ValueError('不可拆分的数字或词语超过安全段长，未强行拆开或估算时间。')
    p=0;safe=[True]*(len(tokens)+1)
    for i,pos in enumerate(offsets):
        while p<len(protected) and protected[p][1]<=pos:p+=1
        safe[i]=not (p<len(protected) and protected[p][0]<pos<protected[p][1])
    begin=0;natural=None;fallback=None;sentence=False
    closers='”’」』）》】)]}'
    i=0
    while i<len(tokens):
        token=tokens[i];end=i+1
        chars=offsets[end]-offsets[begin]
        seconds=token['end']-tokens[begin]['start']
        value=token['text'];following=tokens[end]['text'] if end<len(tokens) else ''
        is_closer=bool(value) and all(c in closers for c in value)
        sentence=(sentence and is_closer) or bool(value and value[-1] in '。！？!?；;\n.')
        if safe[end] and sentence and not (following and all(c in closers for c in following)):
            yield begin,end;begin=end;natural=None;fallback=None;sentence=False;i=end;continue
        gap=tokens[end]['start']-token['end'] if end<len(tokens) else 0
        if safe[end] and chars>=12 and (value.endswith(tuple('，,、：: ')) or gap>=.5):natural=end
        if chars>=SOFT_CUE_CHARS or seconds>=PREFERRED_CUE_SECONDS:
            boundary=natural if natural and natural>begin else None
            if boundary is None and safe[end]:boundary=end
            if boundary is None and fallback and fallback>begin:boundary=fallback
            if boundary is not None:
                yield begin,boundary;begin=boundary;natural=None;fallback=None;sentence=False;i=boundary;continue
        if chars>HARD_CUE_CHARS:
            # One protected atom may carry the soft limit, but never grows unbounded.
            raise ValueError('连续无安全边界的文本超过段长上限，未拆分金额或词语。')
        if seconds>=MAX_CUE_SECONDS and safe[end]:
            yield begin,end;begin=end;natural=None;fallback=None;sentence=False
        if safe[end]:fallback=end
        i=end
    if begin<len(tokens):yield begin,len(tokens)

class EmptyTranscript(ValueError):
    pass

def clean_text(text):
    return re.sub(r'<\|[^|]+\|>', '', text or '').strip()

def normalize(raw_chunks, duration, engine):
    text_parts, segments, words, warnings, token_chunks = [], [], [], [], []
    timing = engine.get('timing') or {}
    unit_known = timing.get('unit') == 'seconds'
    declared_source = timing.get('source')
    sensevoice = unit_known and engine.get('provider') == 'sensevoice' and declared_source == SENSEVOICE_TIMING
    nano = engine.get('provider') == 'nano' and declared_source == 'nano-local-ctc-forced-alignment'
    source = declared_source if sensevoice or nano else 'engine-returned-timestamps'
    chunk_windows = []
    previous_chunk_end, previous_token_end = 0.0, 0.0
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError('音频时长无效。')
    epsilon = 1/16000  # One extracted PCM sample; no frame-padding/estimated allowance.
    for chunk_index,chunk in enumerate(raw_chunks):
        offset = float(chunk['offset'])
        chunk_duration = float(chunk['duration'])
        if not (math.isfinite(offset) and math.isfinite(chunk_duration) and chunk_duration>0
                and offset >= previous_chunk_end-epsilon and offset+chunk_duration <= duration+epsilon):
            raise ValueError('音频分片边界或顺序无效；已停止字幕导出。')
        previous_chunk_end = offset+chunk_duration
        text_begin, token_begin, prior_end = len(text_parts), len(words), previous_token_end
        untimed = False
        for output in chunk['output']:
            text = clean_text(output.get('text'))
            if not text:
                continue
            text_parts.append(text)
            times = output.get('timestamps') or []
            if times and not unit_known:
                warnings.append('引擎未声明可靠时间单位：保留文字，禁用 SRT。')
                continue
            valid = []
            for item in times:
                local_start, local_end = float(item['start_time']), float(item['end_time'])
                start, end = local_start+offset, local_end+offset
                if not (math.isfinite(local_start) and math.isfinite(local_end)
                        and 0 <= local_start < local_end <= chunk_duration+epsilon
                        and end <= duration+epsilon):
                    raise ValueError('模型返回越界或无效时间戳；已停止字幕导出。')
                if start < previous_token_end-epsilon:
                    raise ValueError('模型时间戳顺序异常；已停止字幕导出。')
                previous_token_end = end
                valid.append({'text': item['token'], 'start': start, 'end': end, 'confidence': item.get('score')})
            if not valid:
                if sensevoice:
                    untimed = True
                else:
                    warnings.append('模型未返回可靠时间戳：保留文字，禁用 SRT。')
                continue
            if ''.join(w['text'] for w in valid).replace(' ', '') != text.replace(' ', ''):
                raise ValueError('时间戳token与最终文本不一致；已停止字幕导出。')
            words.extend(valid)
            token_chunks.extend([chunk_index]*len(valid))
        if untimed:
            # SenseVoice generates one result per window. In a partial result,
            # keep the whole window separate so no coarse cue overlaps CTC cues.
            del words[token_begin:]
            del token_chunks[token_begin:]
            previous_token_end = prior_end
            chunk_windows.append((token_begin, dict(
                text=''.join(text_parts[text_begin:]), start=offset, end=previous_chunk_end, confidence=None,
                timestamp_source=SENSEVOICE_CHUNK_WINDOW, source_chunk_indices=[chunk_index],
            )))
    text = ''.join(text_parts)
    if not text:
        raise EmptyTranscript('未识别到文字，未生成字幕或摘要。')
    def append_observed(first, last):
        for begin, end in cue_ranges(words[first:last]):
            begin, end = first + begin, first + end
            segment=_segment(words[begin:end],source)
            segment.update(token_start=begin,token_end=end,source_chunk_indices=sorted(set(token_chunks[begin:end])))
            segments.append(segment)

    if chunk_windows and not words:
        warnings.append('模型未返回可靠时间戳：保留文字，禁用 SRT。')
    if not warnings:
        first = 0
        for index, segment in chunk_windows:
            append_observed(first, index)
            segments.append(segment)
            first = index
        append_observed(first, len(words))
        if chunk_windows:
            warnings.append(f'{len(chunk_windows)} 个 SenseVoice 片段缺少可靠词级时间，字幕与回听使用对应的原始音频分片范围。')
    return {'schema_version': '0.1.1', 'text': text, 'segments': segments, 'words': words, 'tokens': words, 'timestamps': words,
            'duration': duration, 'engine': engine, 'timestamp_source': source if segments else None,
            'timing_granularity': timing.get('granularity','engine-token') if words else None,
            'confidence': None, 'warnings': sorted(set(warnings)), 'summary_status': 'not_implemented',
            'segmentation': {'version':SEGMENTATION_VERSION,'soft_char_limit':SOFT_CUE_CHARS,'hard_char_limit':HARD_CUE_CHARS,
                'preferred_seconds':PREFERRED_CUE_SECONDS,'max_seconds':MAX_CUE_SECONDS,'mapping':'half-open token indices'}}

def _segment(words,source):
    return {'text': ''.join(w['text'] for w in words), 'start': words[0]['start'], 'end': words[-1]['end'],
            'confidence': None, 'timestamp_source': source}

def render_srt(transcript):
    if not transcript['segments']:
        raise ValueError('此转写没有可靠时间戳，无法导出 SRT。')
    cues = [srt.Subtitle(index=i+1, start=timedelta(seconds=s['start']), end=timedelta(seconds=s['end']), content=s['text'])
            for i, s in enumerate(transcript['segments'])]
    return srt.compose(cues, reindex=True, strict=True)

def render_vtt(transcript):
    lines = render_srt(transcript).splitlines()
    return 'WEBVTT\n\n' + '\n'.join(line.replace(',', '.') if re.match(r'^\d{2}:\d{2}:\d{2},\d{3} --> ', line) else line for line in lines) + '\n'
