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
    for chunk in raw_chunks:
        offset = float(chunk['offset'])
        for output in chunk['output']:
            text = clean_text(output.get('text'))
            if not text:
                continue
            text_parts.append(text)
            times = output.get('timestamps') or []
            # Native Nano timestamps are seconds and contain final-text tokens.
            valid = []
            for item in times:
                start, end = float(item['start_time']) + offset, float(item['end_time']) + offset
                if not (math.isfinite(start) and math.isfinite(end) and 0 <= start < end <= duration + 0.10):
                    raise ValueError('模型返回越界或无效时间戳；已停止字幕导出。')
                if valid and start < valid[-1]['start']:
                    raise ValueError('模型时间戳顺序异常；已停止字幕导出。')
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
                    segments.append(_segment(group))
                    group = []
            if group:
                segments.append(_segment(group))
    text = ''.join(text_parts)
    if not text:
        raise EmptyTranscript('未识别到文字，未生成字幕或摘要。')
    # Partial timing cannot safely represent the entire transcript.
    if warnings:
        segments = []
    return {'schema_version': '0.1.0', 'text': text, 'segments': segments, 'words': words, 'timestamps': words,
            'duration': duration, 'engine': engine, 'timestamp_source': 'nano-native-ctc-forced-alignment' if segments else None,
            'confidence': None, 'warnings': sorted(set(warnings)), 'summary_status': 'not_implemented'}

def _segment(words):
    return {'text': ''.join(w['text'] for w in words), 'start': words[0]['start'], 'end': words[-1]['end'],
            'confidence': None, 'timestamp_source': 'nano-native-ctc-forced-alignment'}

def render_srt(transcript):
    if not transcript['segments']:
        raise ValueError('此转写没有可靠时间戳，无法导出 SRT。')
    cues = [srt.Subtitle(index=i+1, start=timedelta(seconds=s['start']), end=timedelta(seconds=s['end']), content=s['text'])
            for i, s in enumerate(transcript['segments'])]
    return srt.compose(cues, reindex=True, strict=True)

def render_vtt(transcript):
    lines = render_srt(transcript).splitlines()
    return 'WEBVTT\n\n' + '\n'.join(line.replace(',', '.') if re.match(r'^\d{2}:\d{2}:\d{2},\d{3} --> ', line) else line for line in lines) + '\n'
