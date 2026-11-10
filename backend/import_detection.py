"""Offline import planning only. No file I/O, HTTP, process, queue or model calls.

Candidate for SoundQuill 4098216. A plan is NOT an executed import. Keep the
original text when a VTT parser payload is normalized to the existing SRT API.
"""
import hashlib
import re

TEXT_LIMIT = 16 * 1024 * 1024
CHAR_LIMIT = 2_000_000
MEDIA_LIMIT = 2 * 1024 ** 3
TEXT_EXTENSIONS = {'.txt', '.srt', '.vtt'}
MEDIA_EXTENSIONS = {'.mp4', '.mov', '.mkv', '.mp3', '.wav'}


class ImportDetectionError(ValueError):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def _fail(code, message):
    raise ImportDetectionError(code, message)


def _extension(name):
    leaf = str(name or '').replace('\\', '/').rsplit('/', 1)[-1]
    return '.' + leaf.rsplit('.', 1)[-1].lower() if '.' in leaf else ''


def _stamp(value, vtt=False):
    pattern = r'(?:[0-9]{2,}:)?[0-9]{2}:[0-9]{2}\.[0-9]{3}' if vtt else r'[0-9]{2,}:[0-9]{2}:[0-9]{2}[,.][0-9]{3}'
    if not re.fullmatch(pattern, value):
        _fail('invalid_timestamp', '字幕时间格式不完整；未导入。可明确选择按普通文本保留原文。')
    parts = value.replace(',', '.').split(':')
    hours, minutes, seconds = (['00'] + parts if len(parts) == 2 else parts)
    sec, millis = seconds.split('.')
    if len(hours) > 10 or int(minutes) >= 60 or int(sec) >= 60:
        _fail('invalid_timestamp', '字幕时间的时、分或秒超出支持范围；未导入。')
    return ((int(hours) * 60 + int(minutes)) * 60 + int(sec)) * 1000 + int(millis)


def _srt_stamp(millis):
    seconds, ms = divmod(millis, 1000)
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    return f'{hours:02d}:{minutes:02d}:{seconds:02d},{ms:03d}'


def _subtitle_cues(normalized, kind):
    blocks = re.split(r'\n[ \t]*\n', normalized.strip())
    if kind == 'vtt':
        header = blocks.pop(0).splitlines()
        if not header or not re.fullmatch(r'WEBVTT(?:[ \t][^\n]*)?', header[0]):
            _fail('invalid_vtt_header', 'VTT 缺少有效 WEBVTT 标头。')
        if any('-->' in line for line in header[1:]):
            _fail('invalid_vtt_header', 'WEBVTT 标头后须有空行；未丢弃首段字幕。')
    cues = []
    skipped_metadata = 0
    for block in blocks:
        lines = block.splitlines()
        if kind == 'vtt' and re.match(r'^(NOTE|STYLE|REGION)(?:\s|$)', block):
            skipped_metadata += 1
            continue
        if kind == 'srt':
            if len(lines) < 3 or not re.fullmatch(r'[0-9]+', lines[0]):
                _fail('invalid_subtitle', 'SRT 每段须包含序号、完整时间范围与正文；未导入部分字幕。')
            lines = lines[1:]
        elif lines and '-->' not in lines[0]:
            lines = lines[1:]
        if len(lines) < 2:
            _fail('invalid_subtitle', '字幕段缺少完整时间或正文；未导入部分字幕。')
        pattern = r'(\S+)\s+-->\s+(\S+)' + (r'(?:[ \t]+[^\n]+)?' if kind == 'vtt' else '')
        match = re.fullmatch(pattern, lines[0])
        if not match:
            _fail('invalid_subtitle', '字幕时间范围无效；未导入部分字幕。')
        start, end = (_stamp(match[1], kind == 'vtt'), _stamp(match[2], kind == 'vtt'))
        content = '\n'.join(lines[1:])
        if not content.strip() or start >= end or (cues and start < cues[-1]['start_ms']):
            _fail('invalid_time_range', '字幕正文为空、时间倒序或结束时间不晚于开始时间；未导入。')
        cues.append({'start_ms': start, 'end_ms': end, 'text': content})
    if not cues:
        _fail('empty_subtitle', '未找到完整字幕；不会生成或估算时间戳。')
    return cues, skipped_metadata


def inspect_text(text, *, format_override='auto'):
    """Classify complete decoded text. Explicit plain preserves even malformed cues."""
    if format_override not in ('auto', 'plain', 'srt', 'vtt'):
        _fail('unsupported_override', '仅支持自动识别、纯文本、SRT 或 VTT。')
    if not isinstance(text, str) or not text.strip('\ufeff \t\r\n'):
        _fail('empty_text', '来源为空；未创建任务。')
    if len(text) > CHAR_LIMIT:
        _fail('text_too_large', '来源超过保护上限；未截断或导入。')
    try:
        encoded = text.encode('utf-8')
    except UnicodeError:
        _fail('invalid_encoding', '文字包含无效字符编码；未替换或丢弃原文。')
    if len(encoded) > TEXT_LIMIT:
        _fail('text_too_large', '来源超过保护上限；未截断或导入。')
    if any(ord(ch) < 32 and ch not in '\t\n\r' for ch in text):
        _fail('binary_content', '内容包含二进制控制字符，不能作为普通文本导入。')
    normalized = text.lstrip('\ufeff').replace('\r\n', '\n').replace('\r', '\n')
    stripped = normalized.strip()
    kind = format_override
    if kind == 'auto':
        if re.match(r'^WEBVTT(?:[ \t\n]|$)', stripped):
            kind = 'vtt'
        elif re.search(r'(?m)^\s*(?:[+-]?[0-9]+:){1,2}[0-9][^\n]*-->', normalized) or re.search(r'(?m)^[0-9]+\n[0-9]{2,}:[0-9]{2}:', normalized):
            kind = 'srt'
        elif re.search(r'(?mi)^\s*\[(?:Script Info|Events)\]|^\s*\[[0-9]{1,3}:[0-9]{2}(?:\.[0-9]+)?\]', normalized):
            _fail('unsupported_timed_format', '检测到当前不支持的时间标记格式；可转换为 SRT/VTT，或明确按普通文本导入。')
        else:
            kind = 'plain'
    cues, skipped = ([], 0) if kind == 'plain' else _subtitle_cues(normalized, kind)
    parser_text = text
    if kind == 'vtt':
        parser_text = '\n\n'.join(f"{index}\n{_srt_stamp(cue['start_ms'])} --> {_srt_stamp(cue['end_ms'])}\n{cue['text']}" for index, cue in enumerate(cues, 1)) + '\n'
    elif kind == 'srt':
        # Normalize only transport newlines for the existing parser; original stays separate.
        parser_text = normalized
    warnings = []
    if any(current['start_ms'] < previous['end_ms'] for previous, current in zip(cues, cues[1:])):
        warnings.append('字幕时间有重叠；原时间已保留，需核对是否为同时说话。')
    if skipped:
        warnings.append('VTT 的 NOTE/STYLE/REGION 不作为正文；原始文件完整保留在计划中。')
    return {
        'route': 'transcript', 'format': kind, 'has_timestamps': bool(cues),
        'endpoint': '/api/jobs/import-transcript', 'method': 'POST',
        'parser_payload': {'format': 'srt' if cues else 'plain', 'text': parser_text},
        'original_text': text, 'original_input_sha256': hashlib.sha256(encoded).hexdigest(),
        'cues': cues, 'warnings': warnings,
        'requires_source_preserving_adapter': parser_text != text or kind == 'vtt',
        'executed': False,
    }


def _media_signature(head):
    if len(head) >= 12 and head[:4] == b'RIFF' and head[8:12] == b'WAVE':
        return {'.wav'}
    if len(head) >= 4 and head[:4] == b'\x1a\x45\xdf\xa3':
        return {'.mkv'}
    if len(head) >= 10 and head[:3] == b'ID3' and head[3] in (2, 3, 4) and all(x < 128 for x in head[6:10]):
        return {'.mp3'}
    if len(head) >= 4 and head[0] == 255 and head[1] & 224 == 224 and head[1] & 24 != 8 and head[1] & 6 != 0 and head[2] >> 4 not in (0, 15) and head[2] & 12 != 12:
        return {'.mp3'}
    if len(head) >= 16 and head[4:8] == b'ftyp' and int.from_bytes(head[:4], 'big') >= 16:
        brand = head[8:12]
        if brand == b'qt  ':
            return {'.mov', '.mp4'}
        if brand in {b'isom', b'iso2', b'iso4', b'iso5', b'iso6', b'avc1', b'mp41', b'mp42', b'M4V ', b'dash'}:
            return {'.mp4', '.mov'}
    return set()


def plan_file_import(name, content, *, total_size=None, transport='native', format_override='auto'):
    """Full bytes for text; up to 4096 header bytes are enough for media candidates.

    Signatures are routing hints, never proof that a complete file is playable.
    The existing media probe and all consent/ASR gates remain mandatory.
    """
    if not isinstance(content, bytes):
        _fail('invalid_input', '需要文件字节内容。')
    if transport not in ('native', 'browser'):
        _fail('invalid_transport', '未知的导入途径。')
    size = len(content) if total_size is None else total_size
    if type(size) is not int or size < len(content) or not content:
        _fail('invalid_size', '文件为空或大小信息不完整；未创建任务。')
    extension = _extension(name)
    signatures = _media_signature(content[:4096])
    if signatures:
        if format_override != 'auto':
            _fail('media_text_conflict', '内容为媒体容器，不能强制按字幕或文字解析。')
        if extension not in signatures:
            _fail('media_extension_mismatch', '媒体内容与扩展名不匹配；请核对文件类型，未启动转写。')
        if size > MEDIA_LIMIT:
            _fail('media_too_large', '当前版本单文件上限 2GiB；未启动转写。')
        return {'route': 'media', 'endpoint': '/api/jobs/import-media' if transport == 'native' else '/api/jobs',
                'method': 'POST', 'media_extension': extension, 'requires_media_probe': True,
                'preserve_provider_and_boundary_policy': True, 'executed': False}
    if extension in MEDIA_EXTENSIONS and size > TEXT_LIMIT:
        _fail('unrecognized_media', '未识别出支持的媒体文件头；需原媒体校验，不会按扩展名直接启动转写。')
    if size > TEXT_LIMIT or size != len(content):
        _fail('incomplete_or_large_text', '文字内容未完整读取或超过保护上限；不会截断检测。')
    try:
        text = content.decode('utf-8')
    except UnicodeError:
        _fail('invalid_encoding', '当前仅支持 UTF-8 文字文件；请另存为 UTF-8 后再导入。')
    plan = inspect_text(text, format_override=format_override)
    # Preserve byte identity, including an original UTF-8 BOM, separately from decoded text.
    plan['original_file_sha256'] = hashlib.sha256(content).hexdigest()
    if plan['format'] == 'plain' and format_override == 'auto' and extension not in TEXT_EXTENSIONS and extension != '':
        _fail('unsupported_file', '内容不是受支持的字幕，文件类型也不是 TXT/SRT/VTT；请核对文件。')
    if extension and extension != '.' + ('txt' if plan['format'] == 'plain' else plan['format']):
        plan['warnings'].append('内容识别结果与扩展名不同，已按完整内容分类；未修改原文件。')
    return plan


def prepare_transcript_import(payload, *, parse_source):
    """Pure adapter; caller injects backend.text_import.parse_source.

    Run before any folder/job creation. Persist original_text, not parser_payload.
    Keep current downstream srt-import schema while marking actual original_format.
    """
    if not isinstance(payload, dict):
        _fail('invalid_input', '导入内容须为对象。')
    text = payload.get('text')
    override = payload.get('format', 'auto')
    plan = inspect_text(text, format_override=override)
    if payload.get('source_filename'):
        plan = plan_file_import(payload['source_filename'], text.encode('utf-8'), format_override=override)
        if plan['route'] != 'transcript':
            _fail('wrong_endpoint', '媒体文件应使用本地转写入口，未创建文字任务。')
    transcript = parse_source(dict(plan['parser_payload']))
    segments = transcript.get('segments', [])
    if plan['has_timestamps']:
        if len(segments) != len(plan['cues']):
            _fail('parser_mismatch', '识别与解析得到的字幕数量不同；未创建任务。')
        for actual, expected in zip(segments, plan['cues']):
            if (actual.get('start') != expected['start_ms'] / 1000 or
                    actual.get('end') != expected['end_ms'] / 1000 or
                    actual.get('text') != expected['text']):
                _fail('parser_mismatch', '识别与解析得到的字幕正文或时间不同；未创建任务。')
    elif transcript.get('text') != plan['original_text'] or any(segment.get('start') is not None or segment.get('end') is not None for segment in segments):
        _fail('parser_mismatch', '普通文本解析未完整保留原文，或出现了不应有的时间戳。')
    transcript = {**transcript, 'original_input_sha256': plan['original_input_sha256'],
                  'original_format': plan['format'],
                  'warnings': list(transcript.get('warnings', [])) + plan['warnings']}
    if plan['format'] == 'vtt':
        transcript['timestamp_source'] = 'user-supplied-vtt'
    return {'plan': plan, 'transcript': transcript, 'original_text': plan['original_text'],
            'original_format': plan['format'], 'storage_extension': '.' + ('txt' if plan['format'] == 'plain' else plan['format']),
            'export_timestamps': plan['has_timestamps']}
