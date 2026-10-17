"""Public synthetic subtitle fixtures only; no app, profile, media, ASR or provider."""
import copy
import hashlib
import json
import math
import re

import pytest
import srt

from backend.correction_proposals import overlay, validate_proposals
from backend.long_analysis import original_sources
from backend.subtitle_layout import (
    APPROXIMATE_TIMING, HARD_CUE_CHARS, render_subtitle_srt,
    render_subtitle_vtt, subtitle_layout,
)


def aligned(texts, token_groups=None):
    tokens, segments, cursor = [], [], 125
    for parent, text in enumerate(texts):
        begin = len(tokens)
        for item in token_groups[parent] if token_groups else text:
            start = cursor
            cursor += 17 + len(tokens) % 4 * 7
            tokens.append(dict(text=item, start=start / 1000, end=cursor / 1000))
            cursor += len(tokens) % 3 * 3
        segments.append(dict(text=text, start=tokens[begin]['start'], end=tokens[-1]['end'],
                             token_start=begin, token_end=len(tokens)))
        cursor += 200
    return dict(text=''.join(texts), segments=segments, tokens=tokens, words=tokens,
                timestamps=tokens, duration=cursor / 1000,
                timestamp_source='synthetic-observed-token-times')


def parent_timed(text, start=1, end=11):
    return dict(text=text, segments=[dict(text=text, start=start, end=end)],
                duration=end, source_type='srt-import', timestamp_source='user-supplied-srt')


def source_digest(transcript):
    content = json.dumps(transcript, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
    return hashlib.sha256(content.encode()).hexdigest()


def check_layout(transcript, layout):
    assert layout['status'] == 'ready'
    previous = 0
    for index, parent in enumerate(transcript['segments']):
        children = [cue for cue in layout['cues'] if cue['parent_index'] == index]
        assert children
        cursor = 0
        identity = f'seg{index + 1:06d}'
        for child in children:
            assert child['parent_segment_id'] == child['segment_id'] == identity
            assert child['start_char'] == cursor < child['end_char'] <= len(parent['text'])
            assert child['text'] == parent['text'][cursor:child['end_char']]
            assert parent['start'] <= child['start'] < child['end'] <= parent['end']
            assert child['start'] >= previous
            assert child['cue_id'].startswith(identity + ':')
            previous = child['end']
            cursor = child['end_char']
        assert cursor == len(parent['text'])
        assert ''.join(child['text'] for child in children) == parent['text']
    assert len({cue['cue_id'] for cue in layout['cues']}) == len(layout['cues'])
    serialized = list(srt.parse(render_subtitle_srt(layout)))
    assert len(serialized) == len(layout['cues'])
    previous = 0
    for original, rendered in zip(layout['cues'], serialized):
        assert original['start'] <= rendered.start.total_seconds() < rendered.end.total_seconds() <= original['end']
        assert rendered.start.total_seconds() >= previous
        previous = rendered.end.total_seconds()


def test_aligned_long_clauses_use_actual_sparse_token_times_and_complete_ranges():
    transcript = aligned(['甲' * 18 + '，' + '乙' * 18 + '，' + '丙' * 24 + '。', '原始短句。'])
    before = copy.deepcopy(transcript)
    layout = subtitle_layout(transcript)
    check_layout(transcript, layout)
    assert len([cue for cue in layout['cues'] if cue['parent_index'] == 0]) > 1
    assert not layout['approximate'] and not layout['warnings']
    for cue in layout['cues']:
        tokens = transcript['tokens'][cue['token_start']:cue['token_end']]
        assert cue['text'] == ''.join(token['text'] for token in tokens)
        assert (cue['start'], cue['end']) == (tokens[0]['start'], tokens[-1]['end'])
        assert cue['timing_source'] == transcript['timestamp_source']
        assert len(cue['text']) <= HARD_CUE_CHARS
    short = layout['cues'][-1]
    assert short['text'] == '原始短句。'
    assert (short['start'], short['end']) == (transcript['segments'][1]['start'], transcript['segments'][1]['end'])
    assert transcript == before


def test_sentence_precedes_comma_and_closing_quotes_remain_with_the_sentence():
    text = '他说“' + '甲' * 18 + '。”' + '乙' * 16 + '，' + '丙' * 22 + '。'
    transcript = aligned([text])
    layout = subtitle_layout(transcript)
    check_layout(transcript, layout)
    assert layout['cues'][0]['text'] == '他说“' + '甲' * 18 + '。”'
    assert any(cue['text'].endswith('，') for cue in layout['cues'][1:])


@pytest.mark.parametrize('atom', ['1,234.50元', '５０．７５公斤', '123.45 USD', 'SoundQuill', "can't-recut"])
def test_number_units_and_latin_words_are_not_split_even_with_character_tokens(atom):
    transcript = aligned(['甲' * 33 + atom + '，' + '乙' * 30 + '。'])
    layout = subtitle_layout(transcript)
    check_layout(transcript, layout)
    assert any(atom in cue['text'] for cue in layout['cues'])
    assert all(len(cue['text']) <= HARD_CUE_CHARS for cue in layout['cues'])


def test_emoji_and_exact_whitespace_remain_in_parent_code_point_ranges():
    text = '  ' + '甲' * 32 + '👩🏽\u200d💻，\n' + '乙' * 20 + '🇨🇳。\n\n尾句。  '
    transcript = parent_timed(text)
    layout = subtitle_layout(transcript)
    check_layout(transcript, layout)
    assert any('👩🏽\u200d💻' in cue['text'] for cue in layout['cues'])
    assert any('🇨🇳' in cue['text'] for cue in layout['cues'])
    assert layout['cues'][0]['text'].startswith('  ')
    assert layout['cues'][-1]['text'].endswith('  ')
    assert '<c></c>' in render_subtitle_vtt(layout)


def test_multi_character_tokens_never_receive_invented_internal_boundaries():
    groups = ['多字词语' * 6 + '，', '后半内容' * 6 + '，', '完整尾句。']
    transcript = aligned([''.join(groups)], [groups])
    layout = subtitle_layout(transcript)
    check_layout(transcript, layout)
    assert not layout['approximate']
    assert all(cue['text'] in groups or cue['text'] == ''.join(groups[1:]) for cue in layout['cues'])
    assert all(cue['start'] in {token['start'] for token in transcript['tokens']} for cue in layout['cues'])


@pytest.mark.parametrize('observed', [True, False])
def test_indivisible_oversized_token_or_word_is_retained_and_reported(observed):
    atom = 'Unbreakable' * 7
    text = atom + '，后续内容。'
    transcript = aligned([text], [[atom, '，', '后续内容。']]) if observed else parent_timed(text)
    layout = subtitle_layout(transcript)
    check_layout(transcript, layout)
    assert any(atom in cue['text'] for cue in layout['cues'])
    assert layout['warnings'] and any('48' in warning for warning in layout['warnings'])
    assert layout['approximate'] is not observed


def test_old_token_ranges_are_recovered_only_by_complete_exact_source_text():
    transcript = aligned(['甲' * 30 + '，' + '乙' * 30 + '。', '尾部。'])
    for segment in transcript['segments']:
        segment.pop('token_start')
        segment.pop('token_end')
    before = source_digest(transcript)
    layout = subtitle_layout(transcript)
    check_layout(transcript, layout)
    assert not layout['approximate']
    assert layout['cues'][-1]['token_start'] == len(transcript['tokens']) - len('尾部。')
    assert source_digest(transcript) == before


@pytest.mark.parametrize('embedded_ids', [
    ('original-parent-17', 'original-parent-17'), ('seg000002', 'seg000001'),
])
def test_word_field_alias_uses_canonical_parent_ids_despite_conflicting_embedded_ids(embedded_ids):
    transcript = aligned(['甲' * 20 + '，' + '乙' * 30 + '。', '原始尾段。'])
    transcript['words'] = [dict(word=token['text'], start=token['start'], end=token['end']) for token in transcript['tokens']]
    transcript.pop('tokens')
    transcript.pop('timestamps')
    for segment, embedded in zip(transcript['segments'], embedded_ids):
        segment['segment_id'] = embedded
    before, digest = copy.deepcopy(transcript), source_digest(transcript)
    layout = subtitle_layout(transcript)
    check_layout(transcript, layout)
    assert not layout['approximate']
    assert {cue['parent_segment_id'] for cue in layout['cues']} == set(original_sources(transcript))
    assert transcript == before and source_digest(transcript) == digest
    assert layout == subtitle_layout(transcript)


@pytest.mark.parametrize('problem', ['text', 'overlap', 'outside', 'indices', 'nonfinite', 'empty-token'])
def test_invalid_word_mapping_falls_back_to_explicit_parent_duration_approximation(problem):
    transcript = aligned(['甲' * 20 + '，' + '乙' * 30 + '。'])
    if problem == 'text':
        transcript['tokens'][0]['text'] = '不匹配'
    elif problem == 'overlap':
        transcript['tokens'][1]['start'] = transcript['tokens'][0]['start']
    elif problem == 'outside':
        transcript['tokens'][-1]['end'] = transcript['segments'][0]['end'] + 1
    elif problem == 'indices':
        transcript['segments'][0]['token_start'] = -1
    elif problem == 'nonfinite':
        transcript['tokens'][0]['start'] = math.nan
    else:
        transcript['tokens'][0]['text'] = ''
    before = source_digest(transcript)
    layout = subtitle_layout(transcript)
    check_layout(transcript, layout)
    assert layout['approximate'] and layout['warnings']
    assert all(cue['timing_source'] == APPROXIMATE_TIMING and 'token_start' not in cue for cue in layout['cues'])
    assert source_digest(transcript) == before


def test_missing_words_use_deterministic_character_proportions_inside_original_milliseconds():
    text = '甲' * 18 + '，' + '乙' * 18 + '，' + '丙' * 18 + '。'
    transcript = parent_timed(text, 10.0004, 10.1019)
    layout = subtitle_layout(transcript)
    check_layout(transcript, layout)
    assert layout['approximate']
    assert [(cue['start'], cue['end']) for cue in layout['cues']] == [
        (10.001, 10.034), (10.034, 10.067), (10.067, 10.101),
    ]
    assert layout == subtitle_layout(transcript)


def test_short_millisecond_parent_merges_cues_without_losing_any_text():
    transcript = parent_timed('甲，乙。' * 70, 0, .003)
    layout = subtitle_layout(transcript)
    check_layout(transcript, layout)
    assert 1 <= len(layout['cues']) <= 3
    assert layout['cues'][0]['start'] == 0 and layout['cues'][-1]['end'] == .003
    assert layout['approximate'] and layout['warnings']


def test_submillisecond_observed_children_merge_using_real_token_endpoints():
    text = '甲' * 200
    tokens = [dict(text=char, start=index / 100000, end=(index + 1) / 100000) for index, char in enumerate(text)]
    transcript = dict(text=text, segments=[dict(text=text, start=0, end=.002, token_start=0, token_end=200)],
                      tokens=tokens, duration=.002)
    layout = subtitle_layout(transcript)
    check_layout(transcript, layout)
    assert not layout['approximate'] and layout['warnings']
    assert layout['cues'][0]['start'] == 0 and layout['cues'][-1]['end'] == .002


@pytest.mark.parametrize('begin,end', [(0, .0009), (.0002, .0014), (.0011, .0019)])
def test_unrepresentable_parent_milliseconds_never_expand_original_boundaries(begin, end):
    transcript = parent_timed('原文。', begin, end)
    result = subtitle_layout(transcript)
    assert result['status'] == 'unrepresentable-duration' and not result['cues']
    assert result['warnings']


def test_unrepresentable_real_alignment_never_borrows_a_wider_parent_duration():
    transcript = parent_timed('原文。', 0, 1)
    transcript['tokens'] = [dict(text='原文。', start=.0001, end=.0009)]
    result = subtitle_layout(transcript)
    assert result['status'] == 'unrepresentable-duration' and not result['cues']


def test_original_overlapping_srt_is_explicit_and_never_silently_retimed():
    transcript = parent_timed('第一段。', 0, 2)
    transcript['segments'].append(dict(text='重叠的第二段。', start=1, end=3))
    transcript['duration'] = 3
    before = source_digest(transcript)
    result = subtitle_layout(transcript)
    assert result['status'] == 'overlapping-source' and not result['cues']
    assert source_digest(transcript) == before


@pytest.mark.parametrize('transcript', [
    {}, dict(segments=[]), dict(text='无时间文本', segments=[dict(text='无时间文本', start=None, end=None)], duration=0),
    dict(segments=[dict(text='原文。', start=-1, end=1)], duration=1),
    dict(segments=[dict(text='原文。', start=0, end=2)], duration=1),
    dict(segments=[dict(text='原文。', start=0, end=math.inf)], duration=3),
])
def test_untimed_or_invalid_sources_do_not_manufacture_cues(transcript):
    result = subtitle_layout(transcript)
    assert result['status'] == 'unavailable' and not result['cues']


def test_layout_and_rendering_leave_analysis_sources_digests_and_corrections_unchanged():
    transcript = aligned(['🧪罗马生态，' + '公开合成原文，' * 12, '原始尾段。'])
    for segment in transcript['segments']:
        segment['segment_id'] = 'seg000002'
    before, digest, sources = copy.deepcopy(transcript), source_digest(transcript), original_sources(transcript)
    suggestion = dict(segment_id='seg000001', start_char=1, end_char=5, before='罗马生态',
                      after='罗马生菜', reason='公开合成测试建议', confidence=.6, kind='spelling', evidence=[])
    proposals = validate_proposals(dict(suggestions=[suggestion]), transcript)
    accepted = [{**proposals['proposals'][0], 'status': 'accepted'}]
    correction_view = overlay(transcript, accepted)
    layout = subtitle_layout(transcript)
    check_layout(transcript, layout)
    render_subtitle_vtt(layout)
    assert transcript == before and source_digest(transcript) == digest
    assert original_sources(transcript) == sources
    assert validate_proposals(dict(suggestions=[suggestion]), transcript) == proposals
    assert overlay(transcript, accepted) == correction_view


def test_srt_body_has_no_approximation_hint_and_vtt_uses_note_and_safe_text():
    transcript = parent_timed('原始 <b>文字</b> & 标点。')
    layout = subtitle_layout(transcript)
    rendered_srt, rendered_vtt = render_subtitle_srt(layout), render_subtitle_vtt(layout)
    assert list(srt.parse(rendered_srt))[0].content == transcript['text']
    assert '近似' not in rendered_srt
    assert rendered_vtt.startswith('WEBVTT\n\nNOTE ')
    assert '\n\n1\n' in rendered_vtt
    assert '&lt;b&gt;文字&lt;/b&gt; &amp; 标点。' in rendered_vtt
    assert len(re.findall(r'^\d{2}:\d{2}:\d{2}\.\d{3} --> ', rendered_vtt, re.M)) == len(layout['cues'])
    actual = subtitle_layout(aligned(['真实时间测试。']))
    assert 'NOTE ' not in render_subtitle_vtt(actual)


@pytest.mark.parametrize('status', ['unavailable', 'overlapping-source', 'unrepresentable-duration'])
@pytest.mark.parametrize('renderer', [render_subtitle_srt, render_subtitle_vtt])
def test_nonready_layouts_cannot_be_rendered_as_success(status, renderer):
    with pytest.raises(ValueError):
        renderer(dict(status=status, cues=[], approximate=False, warnings=['合成原因']))
