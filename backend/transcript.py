"""Normalize engine-provided timestamps, never invent alignment."""
import math
import re
from datetime import timedelta
import srt

class EmptyTranscript(ValueError):
    pass

def clean_text(text):
    return re.sub(r'<\|[^|]+\|>', '', text or '').strip()

def normalize(raw_chunks, duration, engine):
    text_parts, segments, words, warnings = [], [], [], []
    timing = engine.get('timing') or {}
    unit_known = timing.get('unit') == 'seconds'
    declared_source = timing.get('source')
    source = ('nano-local-ctc-forced-alignment'
              if engine.get('provider') == 'nano' and declared_source == 'nano-local-ctc-forced-alignment'
              else 'engine-returned-timestamps')
    previous_chunk_end, previous_token_end = 0.0, 0.0
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError('音频时长无效。')
    epsilon = 1/16000  # One extracted PCM sample; no frame-padding/estimated allowance.
    for chunk in raw_chunks:
        offset = float(chunk['offset'])
        chunk_duration = float(chunk['duration'])
        if not (math.isfinite(offset) and math.isfinite(chunk_duration) and chunk_duration>0
                and offset >= previous_chunk_end-epsilon and offset+chunk_duration <= duration+epsilon):
            raise ValueError('音频分片边界或顺序无效；已停止字幕导出。')
        previous_chunk_end = offset+chunk_duration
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
                warnings.append('模型未返回可靠时间戳：保留文字，禁用 SRT。')
                continue
            if ''.join(w['text'] for w in valid).replace(' ', '') != text.replace(' ', ''):
                raise ValueError('时间戳token与最终文本不一致；已停止字幕导出。')
            words.extend(valid)
            # Group observed tokens only; cue boundaries are first/last engine times.
            group = []
            for word in valid:
                group.append(word)
                if word['text'] in '。！？!?；;' or len(group) >= 24 or word['end'] - group[0]['start'] >= 8:
                    segments.append(_segment(group,source))
                    group = []
            if group:
                segments.append(_segment(group,source))
    text = ''.join(text_parts)
    if not text:
        raise EmptyTranscript('未识别到文字，未生成字幕或摘要。')
    # Partial timing cannot safely represent the entire transcript.
    if warnings:
        segments = []
    return {'schema_version': '0.1.1', 'text': text, 'segments': segments, 'words': words, 'tokens': words, 'timestamps': words,
            'duration': duration, 'engine': engine, 'timestamp_source': source if segments else None,
            'timing_granularity': timing.get('granularity','engine-token') if words else None,
            'confidence': None, 'warnings': sorted(set(warnings)), 'summary_status': 'not_implemented'}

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
