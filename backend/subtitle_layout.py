"""Read-only subtitle projection; analysis sources and their identities never change."""
from bisect import bisect_left, bisect_right
from decimal import Decimal, ROUND_CEILING, ROUND_FLOOR
from html import escape
import math
import unicodedata

from .transcript import PROTECTED_TEXT, SENSEVOICE_CHUNK_WINDOW

SOFT_CUE_CHARS = 36
HARD_CUE_CHARS = 48
APPROXIMATE_TIMING = 'approximate-parent-duration'
_CLOSERS = '”’」』）》】)]}\"\''
_SENTENCE_END = '。！？!?；;\n.'
_CLAUSE_END = '，,、：:'


def _failure(status, warning):
    return dict(status=status, cues=[], approximate=False, warnings=[warning])


def _number(value):
    return type(value) in (int, float) and math.isfinite(value)


def _milliseconds(start, end):
    """Round inward so the serialized interval cannot exceed its source bounds."""
    begin = int((Decimal(str(start)) * 1000).to_integral_value(rounding=ROUND_CEILING))
    finish = int((Decimal(str(end)) * 1000).to_integral_value(rounding=ROUND_FLOOR))
    return begin, finish


def _token_text(item):
    if isinstance(item, dict):
        for key in ('text', 'word', 'token'):
            if isinstance(item.get(key), str):
                return item[key]
    return None


def _token_candidates(transcript, source_text):
    candidates = []
    seen = set()
    for key in ('tokens', 'words', 'timestamps'):
        items = transcript.get(key)
        if not isinstance(items, list) or not items or id(items) in seen:
            continue
        seen.add(id(items))
        texts = [_token_text(item) for item in items]
        offsets = None
        if all(isinstance(text, str) and text for text in texts) and ''.join(texts) == source_text:
            offsets = [0]
            for text in texts:
                offsets.append(offsets[-1] + len(text))
        candidates.append((items, offsets))
    return candidates


def _observed_tokens(segment, parent_offset, candidates):
    """Accept exact token ranges or reconstruct old ranges from complete exact text."""
    explicit = 'token_start' in segment or 'token_end' in segment
    for items, offsets in candidates:
        if explicit:
            begin, end = segment.get('token_start'), segment.get('token_end')
            if type(begin) is not int or type(end) is not int or not 0 <= begin < end <= len(items):
                continue
        else:
            if offsets is None:
                continue
            begin = bisect_left(offsets, parent_offset)
            end = bisect_left(offsets, parent_offset + len(segment['text']))
            if begin >= len(offsets) or end >= len(offsets) or offsets[begin] != parent_offset or offsets[end] != parent_offset + len(segment['text']):
                continue
        selected = []
        previous = segment['start']
        for item in items[begin:end]:
            text = _token_text(item)
            if not isinstance(item, dict):
                break
            start = item.get('start', item.get('start_time'))
            finish = item.get('end', item.get('end_time'))
            if not text or not _number(start) or not _number(finish) or not previous <= start < finish <= segment['end']:
                break
            selected.append(dict(text=text, start=start, end=finish))
            previous = finish
        else:
            if selected and ''.join(item['text'] for item in selected) == segment['text']:
                return begin, selected
    return None


def _grapheme_link(text, position):
    if not 0 < position < len(text):
        return False
    before, after = text[position - 1], text[position]
    code = ord(after)
    return (before == '\u200d' or after == '\u200d'
            or unicodedata.category(after).startswith('M')
            or 0xFE00 <= code <= 0xFE0F or 0xE0100 <= code <= 0xE01EF
            or 0x1F3FB <= code <= 0x1F3FF
            or 0x1F1E6 <= ord(before) <= 0x1F1FF and 0x1F1E6 <= code <= 0x1F1FF)


def _safe_boundaries(text, positions):
    protected = [(match.start(), match.end()) for match in PROTECTED_TEXT.finditer(text)]
    result, atom = [], 0
    for position in positions:
        while atom < len(protected) and protected[atom][1] <= position:
            atom += 1
        if atom < len(protected) and protected[atom][0] < position < protected[atom][1]:
            continue
        if position < len(text) and (text[position] in _CLOSERS or _grapheme_link(text, position)):
            continue
        result.append(position)
    return result


def _punctuation(text, position):
    index = position - 1
    while index >= 0 and (text[index] in _CLOSERS or text[index].isspace() and text[index] != '\n'):
        index -= 1
    if index < 0:
        return None
    if text[index] in _SENTENCE_END:
        return 'sentence'
    if text[index] in _CLAUSE_END:
        return 'clause'
    return None


def _text_ranges(text, positions):
    boundaries = _safe_boundaries(text, positions)
    ranges, begin = [], 0
    while begin < len(text):
        if len(text) - begin <= SOFT_CUE_CHARS:
            ranges.append((begin, len(text)))
            break
        target, limit = begin + SOFT_CUE_CHARS, min(len(text), begin + HARD_CUE_CHARS)
        available = boundaries[bisect_right(boundaries, begin):bisect_right(boundaries, limit)]
        boundary = None
        for kind in ('sentence', 'clause'):
            natural = [end for end in available if end < len(text) and _punctuation(text, end) == kind]
            if natural:
                preceding = [end for end in natural if end <= target]
                boundary = preceding[-1] if preceding else natural[0]
                break
        if boundary is None:
            if len(text) - begin <= HARD_CUE_CHARS:
                ranges.append((begin, len(text)))
                break
            preceding = [end for end in available if end <= target]
            if preceding:
                boundary = preceding[-1]
            elif available:
                boundary = available[-1]
            else:
                # An observed token, number, word or grapheme may exceed the hard limit.
                boundary = boundaries[bisect_right(boundaries, limit)]
        ranges.append((begin, boundary))
        begin = boundary
    return ranges


def _merge_short_ranges(ranges, timing):
    """Merge, never drop, ranges which cannot be represented as positive milliseconds."""
    result, pending = [], None
    for begin, end in ranges:
        if pending is not None:
            begin = pending
        start, finish = timing(begin, end)
        start_ms, end_ms = _milliseconds(start, finish)
        if start_ms < end_ms:
            result.append((begin, end))
            pending = None
        else:
            pending = begin
    if pending is not None:
        if not result:
            return None
        result[-1] = result[-1][0], ranges[-1][1]
    return result


def subtitle_layout(transcript):
    """Return readable cues with immutable parent IDs and Unicode half-open ranges."""
    if not isinstance(transcript, dict) or not isinstance(transcript.get('segments'), list) or not transcript['segments']:
        return _failure('unavailable', '此来源没有可用的带时间原文段。')
    segments = transcript['segments']
    duration = transcript.get('duration')
    if duration is not None and (not _number(duration) or duration <= 0):
        return _failure('unavailable', '此来源没有有效的媒体时长或时间信息。')
    previous_start, previous_end = None, None
    for index, segment in enumerate(segments):
        if not isinstance(segment, dict) or not isinstance(segment.get('text'), str) or not segment['text']:
            return _failure('unavailable', f'第 {index + 1} 个原文段内容无效。')
        start, end = segment.get('start'), segment.get('end')
        if not _number(start) or not _number(end) or not 0 <= start < end or duration is not None and end > duration:
            return _failure('unavailable', f'第 {index + 1} 个原文段没有有效的原始起止时间。')
        if previous_start is not None and start < previous_start:
            return _failure('unavailable', '原文段时间顺序无效，未移动原时间。')
        if previous_end is not None and start < previous_end:
            return _failure('overlapping-source', '原始来源时间存在重叠，无法生成无重叠的新布局；原始字幕保留。')
        previous_start, previous_end = start, end

    candidates = _token_candidates(transcript, ''.join(segment['text'] for segment in segments))
    cues, warnings, approximate_count, chunk_window_count, parent_offset = [], [], 0, 0, 0
    for index, segment in enumerate(segments):
        text = segment['text']
        # Analysis original_sources and frontend sourceSegments both use array order.
        identity = f'seg{index + 1:06d}'
        if segment.get('timestamp_source') == SENSEVOICE_CHUNK_WINDOW:
            # Keep the observed window intact; no sentence within it has an observed boundary.
            cues.append(dict(cue_id=f'{identity}:reading:0001', parent_segment_id=identity,
                             segment_id=identity, parent_index=index, start_char=0, end_char=len(text),
                             text=text, start=segment['start'], end=segment['end'],
                             timing_source=SENSEVOICE_CHUNK_WINDOW))
            parent_offset += len(text)
            chunk_window_count += 1
            continue
        observed = _observed_tokens(segment, parent_offset, candidates)
        parent_offset += len(text)
        if observed is not None:
            token_begin, tokens = observed
            positions = [0]
            for item in tokens:
                positions.append(positions[-1] + len(item['text']))

            def timing(begin, end):
                return tokens[bisect_left(positions, begin)]['start'], tokens[bisect_left(positions, end) - 1]['end']

            source = segment.get('timestamp_source') or transcript.get('timestamp_source') or 'observed-token-timestamps'
        else:
            start_ms, end_ms = _milliseconds(segment['start'], segment['end'])
            if start_ms >= end_ms:
                return _failure('unrepresentable-duration', f'第 {index + 1} 个原文段没有位于原边界内的正毫秒区间。')
            positions = range(len(text) + 1)

            def timing(begin, end):
                span = end_ms - start_ms
                return (start_ms + span * begin // len(text)) / 1000, (start_ms + span * end // len(text)) / 1000

            source = APPROXIMATE_TIMING
            approximate_count += 1
        ranges = _merge_short_ranges(_text_ranges(text, positions), timing)
        if ranges is None:
            return _failure('unrepresentable-duration', f'第 {index + 1} 个原文段的对齐时间无法表示为正毫秒字幕。')
        if any(end - begin > HARD_CUE_CHARS for begin, end in ranges):
            warnings.append(f'第 {index + 1} 个原文段包含不可分内容或毫秒不足，部分字幕超过 {HARD_CUE_CHARS} 字。')
        for ordinal, (begin, end) in enumerate(ranges, 1):
            start, finish = timing(begin, end)
            cue = dict(cue_id=f'{identity}:reading:{ordinal:04d}', parent_segment_id=identity,
                       segment_id=identity, parent_index=index, start_char=begin, end_char=end,
                       text=text[begin:end], start=start, end=finish, timing_source=source)
            if observed is not None:
                cue.update(token_start=token_begin + bisect_left(positions, begin),
                           token_end=token_begin + bisect_left(positions, end))
            cues.append(cue)
    if approximate_count:
        warnings.insert(0, f'{approximate_count} 个原段无可靠词级映射，字幕时间按原段时长比例近似分配。')
    if chunk_window_count:
        warnings.insert(0, f'{chunk_window_count} 个 SenseVoice 片段沿用原始音频分片范围，未分配句内时间。')
    return dict(status='ready', cues=cues, approximate=bool(approximate_count or chunk_window_count), warnings=warnings)


def _stamp(milliseconds, separator):
    seconds, fraction = divmod(milliseconds, 1000)
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    return f'{hours:02d}:{minutes:02d}:{seconds:02d}{separator}{fraction:03d}'


def _render(layout, vtt):
    if not isinstance(layout, dict) or layout.get('status') != 'ready' or not layout.get('cues'):
        raise ValueError('此来源无法生成可读字幕布局。')
    blocks, previous = [], 0
    for index, cue in enumerate(layout['cues'], 1):
        start, end, text = cue.get('start'), cue.get('end'), cue.get('text')
        if not _number(start) or not _number(end) or not 0 <= start < end or not isinstance(text, str) or not text:
            raise ValueError('字幕布局内容或时间无效。')
        begin, finish = _milliseconds(start, end)
        if begin < previous or begin >= finish:
            raise ValueError('字幕布局包含重叠或无法表示的时间。')
        previous = finish
        if vtt:
            # Empty class tags preserve empty lines without terminating a WebVTT cue.
            text = '\n'.join(line if line else '<c></c>' for line in escape(text, quote=False).split('\n'))
        separator = '.' if vtt else ','
        blocks.append(f'{index}\n{_stamp(begin, separator)} --> {_stamp(finish, separator)}\n{text}\n\n')
    header = 'WEBVTT\n\n' if vtt else ''
    if vtt and layout.get('approximate'):
        header += 'NOTE 字幕时间按原段时长比例近似分配。\n\n'
    return header + ''.join(blocks)


def render_subtitle_srt(layout):
    return _render(layout, False)


def render_subtitle_vtt(layout):
    return _render(layout, True)
