"""Bounded local subtitle discovery. Checks structure, not semantic accuracy.

Candidates are never silently treated as authoritative. The import request must
repeat the selected content hash and confirm language/content after preview.
"""
import hashlib
import json
import math
import os
import re
import stat
import subprocess
import tempfile
from pathlib import Path
from .external_process import spawn
from .text_import import parse_source

LIMIT = 16 * 1024 * 1024
TEXT_CODECS = {'subrip', 'webvtt', 'mov_text', 'ass', 'ssa', 'text'}


def parse_vtt(text):
    normalized = text.lstrip('\ufeff').replace('\r\n', '\n').strip()
    if not re.match(r'^WEBVTT(?:[ \t][^\n]*)?(?:\n|$)',normalized):
        raise ValueError('VTT 缺少 WEBVTT 标头。')
    blocks = re.split(r'\n\s*\n', normalized)
    cues = []
    stamp = r'(?:\d{2,}:)?\d{2}:\d{2}\.\d{3}'
    for block in blocks[1:]:
        if re.match(r'^(NOTE|STYLE|REGION)(?:\s|$)', block):
            continue
        lines = block.splitlines()
        if lines and '-->' not in lines[0]:
            lines = lines[1:]  # optional cue identifier
        if len(lines) < 2:
            raise ValueError('VTT 存在不完整字幕段。')
        match = re.fullmatch(rf'({stamp})\s+-->\s+({stamp})(?:\s+[^\n]+)?', lines[0])
        if not match:
            raise ValueError('VTT 时间格式无效。')
        def srt_stamp(value):
            parts=value.split(':')
            if int(parts[-2])>59 or float(parts[-1])>=60: raise ValueError('VTT 分秒超出有效范围。')
            return ('00:' if value.count(':') == 1 else '') + value.replace('.', ',')
        # Preserve text as supplied; do not invent corrected or translated words.
        cues.append(f'{len(cues)+1}\n{srt_stamp(match[1])} --> {srt_stamp(match[2])}\n'+'\n'.join(lines[1:]))
    if not cues:
        raise ValueError('VTT 中没有完整字幕。')
    return parse_source({'format': 'srt', 'text': '\n\n'.join(cues)})


def assess(text, kind, duration):
    transcript = parse_vtt(text) if kind == 'vtt' else parse_source({'format': 'srt', 'text': text})
    segments = transcript['segments']
    first, last = segments[0]['start'], max(cue['end'] for cue in segments)
    warnings = []
    if not math.isfinite(duration) or duration <= 0:
        warnings.append('媒体时长未知，无法检查覆盖范围。')
    else:
        if first > max(15, duration * .08): warnings.append('字幕开头缺少较长时间，请核对是否遗漏。')
        if last < duration - max(15, duration * .08): warnings.append('字幕未覆盖媒体尾部，请核对是否截断。')
        if last > duration + 2: warnings.append('字幕时间超出媒体时长，请核对版本或偏移。')
    for previous, current in zip(segments, segments[1:]):
        if current['start'] < previous['end']:
            warnings.append('字幕存在重叠，请核对多说话人或时间错位。'); break
    if math.isfinite(duration) and duration>0 and any(current['start']-previous['end']>max(15,duration*.08) for previous,current in zip(segments,segments[1:])):
        warnings.append('字幕中间存在较长空白，请核对是否遗漏；空白也可能是静音。')
    transcript.update(source_type=f'media-{kind}-subtitle', timestamp_source='supplied-subtitle',
                      original_input_sha256=hashlib.sha256(text.encode('utf-8')).hexdigest())
    return transcript, warnings, [first, last]


def _run(command, timeout=30):
    process = spawn(command, external=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                    creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
    try:
        output, _ = process.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        process.kill(); process.communicate()
        raise ValueError('字幕检测超时，未开始识别。') from None
    if process.returncode:
        raise ValueError('媒体或内嵌字幕无法解析。')
    return output


def discover(path, binary):
    """Only the selected media and exact same-stem SRT/VTT; no disk scanning."""
    path = Path(path)
    before = path.stat()
    identity = f'{before.st_size}:{before.st_mtime_ns}'
    probe = json.loads(_run([binary('ffprobe'), '-v', 'error', '-show_entries',
                            'format=duration:stream=index,codec_type,codec_name:stream_tags=language,title', '-of', 'json', str(path)]))
    try: duration = float(probe.get('format', {}).get('duration', 0))
    except (TypeError, ValueError): duration = 0
    candidates = []

    def add(identifier, label, language, kind, read):
        candidate = {'id': identifier, 'label': label, 'language': language or '未标注', 'format': kind}
        try:
            text = read()
            if len(text.encode('utf-8')) >= LIMIT: raise ValueError('字幕超过保护上限，未截断导入。')
            transcript, warnings, span = assess(text, kind, duration)
            candidate.update(usable=True, sha256=transcript['original_input_sha256'], warnings=warnings,
                             span=span, segments=len(transcript['segments']), preview=transcript['text'][:240],
                             transcript=transcript, text=text)
        except (ValueError, OSError, UnicodeError, OverflowError) as error:
            candidate.update(usable=False, warnings=[str(error)])
        candidates.append(candidate)

    for kind in ('srt', 'vtt'):
        sidecar = path.with_suffix('.'+kind)
        if sidecar.is_file():
            def read(sidecar=sidecar):
                metadata=sidecar.lstat()
                if not stat.S_ISREG(metadata.st_mode) or getattr(metadata,'st_file_attributes',0)&0x400:raise ValueError('同名字幕不是普通本地文件。')
                if sidecar.stat().st_size >= LIMIT: raise ValueError('字幕超过保护上限。')
                return sidecar.read_text(encoding='utf-8-sig')
            add('sidecar-'+kind, '同名字幕 · '+sidecar.name, None, kind, read)
    for stream in probe.get('streams', []):
        if stream.get('codec_type') != 'subtitle': continue
        index = stream['index']; tags = stream.get('tags', {})
        if stream.get('codec_name') not in TEXT_CODECS:
            candidates.append({'id': f'embedded-{index}', 'label': '内嵌图像/不支持字幕', 'language': tags.get('language', '未标注'), 'usable': False, 'warnings': ['需 OCR 或其他解析，不作为可靠文字来源。']})
            continue
        def extract(index=index):
            with tempfile.TemporaryDirectory(prefix='soundquill-subtitle-') as folder:
                output = Path(folder)/'subtitle.srt'
                _run([binary('ffmpeg'), '-v', 'error', '-nostdin', '-i', str(path), '-map', f'0:{index}', '-c:s', 'srt', '-fs', str(LIMIT), str(output)])
                if output.stat().st_size >= LIMIT: raise ValueError('内嵌字幕超过保护上限，未截断导入。')
                return output.read_text(encoding='utf-8-sig')
        add(f'embedded-{index}', '内嵌文字字幕 · '+str(tags.get('title') or index), tags.get('language'), 'srt', extract)
    after = path.stat()
    if (after.st_size, after.st_mtime_ns) != (before.st_size, before.st_mtime_ns):
        raise ValueError('检测期间媒体变化，请重新选择文件。')
    return {'media_identity': identity, 'duration': duration if math.isfinite(duration) else 0, 'candidates': candidates}


def public_preview(value):
    return {**value, 'candidates': [{k: v for k, v in candidate.items() if k not in ('transcript', 'text')} for candidate in value['candidates']]}
