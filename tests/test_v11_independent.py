"""Independent v11 acceptance. Only authored synthetic text and saved chunk JSON.

No ASR engine, external provider, desktop process, or credential access is used.
"""
import copy
import json
import threading

import pytest

from backend import asr_pause_boundary
from backend.asr_checkpoint import ChunkStore, atomic_json, file_sha
from backend.asr_worker import REVIEWED_ALIGNMENT
from backend.incremental_transcript import snapshot, opening_snapshot, character_count, input_windows
from backend.analysis_workflow import opening_compatible
from backend.long_analysis import AnalysisPlan, checked_report, original_sources, size
from backend.understanding_schema import normalize_detail_level


TEMPLATE = {'id': 'summary', 'version': 1, 'body': '按本次公开合成资料概括，保留来源。'}


def transcript(texts):
    return {'duration': len(texts) * 2, 'text': ''.join(texts),
        'segments': [{'text': text, 'start': i * 2., 'end': i * 2. + 2.} for i, text in enumerate(texts)]}


def output(source_id='seg000001', quote='公开合成原文', claim='减少无效往返。'):
    return {'schema': 'understanding-v1', 'points': [{'claim': claim, 'attribution': 'analysis',
        'citations': [{'segment_id': source_id, 'quote': quote}]}], 'uncertainty': '仍需核对来源语义。',
        'synthesis': {'central_idea': {'point_indices': [0]}, 'author_intent': {'point_indices': []},
            'overall_conclusion': {'point_indices': [0]}},
        'knowledge_graph': {'nodes': [{'id': 'root', 'parent_id': None, 'title': '有效阅读', 'point_indices': [0]}], 'relations': []}}


def checked(value):
    return checked_report(value, original_sources(transcript(['公开合成原文：减少无效往返。'])), 100000)


@pytest.mark.parametrize('broken_section', ['synthesis', 'knowledge_graph'])
def test_auxiliary_damage_keeps_strictly_verified_statements_and_other_section(broken_section):
    value = output()
    value[broken_section] = {'arbitrary': '未核对额外文字不应保存'}
    before = copy.deepcopy(value)
    result = checked(value)
    assert result['points'][0]['claim'] == value['points'][0]['claim']
    assert result['points'][0]['citations'] == [{'segment_id': 'seg000001', 'quote': '公开合成原文', 'start': 0., 'end': 2.}]
    assert result['points'][0]['attribution'] == 'analysis'
    assert broken_section not in result
    assert ('knowledge_graph' if broken_section == 'synthesis' else 'synthesis') in result
    assert result['understanding_issues'][0]['section'] == broken_section
    assert '未核对额外文字' not in json.dumps(result, ensure_ascii=False)
    assert value == before


@pytest.mark.parametrize('indices', [[True], [-1], [1], ['0'], [0.5], []])
def test_invalid_auxiliary_indices_cannot_claim_a_new_statement(indices):
    value = output(); value['synthesis']['central_idea']['point_indices'] = indices
    result = checked(value)
    assert 'synthesis' not in result and result['points'][0]['claim'] == value['points'][0]['claim']
    assert result['knowledge_graph']['nodes'][0]['point_indices'] == [0]


def test_citation_failure_still_rejects_main_points_even_when_auxiliary_fields_are_valid():
    for citation in [{'segment_id': 'missing', 'quote': '公开合成原文'}, {'segment_id': 'seg000001', 'quote': '并不存在的引文'}]:
        value = output(); value['points'][0]['citations'] = [citation]
        with pytest.raises(ValueError): checked(value)


def test_missing_schema_old_results_are_preserved_without_inventing_structure():
    value = output(); del value['schema']; del value['synthesis']; del value['knowledge_graph']
    result = checked(value)
    assert 'schema' not in result and 'synthesis' not in result and 'knowledge_graph' not in result
    assert result['points'][0]['claim'] == value['points'][0]['claim']


def test_no_material_exit_keeps_uncertainty_without_manufacturing_conclusions():
    result = checked({'schema': 'understanding-v1', 'points': [], 'uncertainty': '公开合成资料不足，无法判断。'})
    assert result['points'] == [] and result['uncertainty'].startswith('公开合成资料不足')
    assert 'synthesis' not in result and 'knowledge_graph' not in result


@pytest.mark.parametrize('count,accepted', [(200, True), (201, False)])
def test_backend_graph_limit_does_not_discard_main_material(count, accepted):
    value = output(); value['knowledge_graph']['nodes'] = [{'id': f'n{i}', 'parent_id': None if i == 0 else f'n{i-1}', 'title': f'主题{i}', 'point_indices': [0]} for i in range(count)]
    result = checked(value)
    assert ('knowledge_graph' in result) is accepted
    assert result['points'][0]['claim'] == value['points'][0]['claim'] and 'synthesis' in result


def test_disconnected_cycle_and_relation_without_evidence_degrade_only_graph():
    for mutation in ('cycle', 'empty_relation'):
        value = output()
        value['knowledge_graph']['nodes'].append({'id': 'leaf', 'parent_id': 'root', 'title': '子主题', 'point_indices': [0]})
        if mutation == 'cycle': value['knowledge_graph']['nodes'][0]['parent_id'] = 'leaf'
        else: value['knowledge_graph']['relations'] = [{'source_id': 'root', 'target_id': 'leaf', 'relation': 'supports', 'point_indices': []}]
        result = checked(value)
        assert 'knowledge_graph' not in result and 'synthesis' in result and len(result['points']) == 1


def test_detail_levels_change_bound_plan_and_prompt_without_resource_changes():
    plans = [AnalysisPlan(transcript(['公开合成原文。']), '概括', TEMPLATE, [], input_budget=8192,
        max_output_tokens=1234, max_output_bytes=100000, pipeline_version=5, detail_level=level) for level in ('short', 'medium', 'long')]
    assert len({plan.digest for plan in plans}) == 3
    for level, plan in zip(('short', 'medium', 'long'), plans):
        payload = json.loads(plan.message('map', sources=plan.chunks[0])[-1]['content'])
        assert payload['detail_level'] == level and plan.coverage['detail_level'] == level
        assert plan.coverage['max_output_tokens_per_call'] == 1234
        assert plan.coverage['max_output_bytes'] == 100000
        assert plan.coverage['input_budget_bytes'] == 8192
    assert AnalysisPlan(transcript(['公开合成原文。']), '概括', TEMPLATE, []).detail_level == 'medium'
    for bad in ('', 'verbose', None, True, 1):
        with pytest.raises(ValueError): normalize_detail_level(bad)


def test_old_pipeline_digests_remain_independent_of_new_detail_option():
    data = transcript(['公开合成原文。'])
    for version in (3, 4):
        first = AnalysisPlan(data, '概括', TEMPLATE, [], pipeline_version=version)
        second = AnalysisPlan(data, '概括', TEMPLATE, [], pipeline_version=version, detail_level='long')
        assert first.digest == second.digest and 'detail_level' not in first.base
        assert 'understanding-v1' not in first.message('map', sources=first.chunks[0])[0]['content']


class SavedSyntheticProvider:
    def __init__(self): self.calls = []

    def generate_stream(self, messages, cancel, delta):
        self.calls.append(copy.deepcopy(messages)); payload = json.loads(messages[-1]['content'])
        if payload['mode'] == 'map':
            source = payload['sources'][-1]
            result = output(source['id'], source['text'][-8:])
        else:
            # New local ordering and indices: the second final point is the overview.
            # This detects accidental concatenation of child-local point indices.
            inherited = copy.deepcopy(payload['reports'][-1]['points'][-1])
            result = output(inherited['citations'][0]['segment_id'], inherited['citations'][0]['quote'])
            result['points'] = [copy.deepcopy(inherited), inherited]
            result['points'][1]['claim'] = '本次合并的整体判断。'
            for section in ('central_idea', 'overall_conclusion'): result['synthesis'][section]['point_indices'] = [1]
            result['knowledge_graph']['nodes'][0]['point_indices'] = [1]
        return result


def test_pipeline5_uses_only_existing_map_reduce_calls_and_final_local_indices():
    data = transcript(['公开合成事实。' * 350 for _ in range(4)])
    plan = AnalysisPlan(data, '概括', TEMPLATE, [], input_budget=8192, pipeline_version=5, detail_level='long')
    assert len(plan.chunks) > 1
    provider = SavedSyntheticProvider()
    result = plan.execute(provider, threading.Event(), lambda *args, **kwargs: None, lambda *args: None)
    assert len(provider.calls) == result['api_calls'] == 2 * len(plan.chunks) - 1
    assert result['synthesis']['central_idea']['point_indices'] == [1]
    assert result['points'][1]['claim'] == '本次合并的整体判断。'
    assert result['knowledge_graph']['nodes'][0]['point_indices'] == [1]
    assert all(size(messages) <= plan.budget for messages in provider.calls)
    for messages in provider.calls:
        payload = json.loads(messages[-1]['content'])
        assert payload['detail_level'] == 'long'
        for point in payload.get('reports', [{}])[0].get('points', []):
            for citation in point['citations']:
                assert citation['quote'] in plan.sources[citation['segment_id']]['text']


def checkpoint_fixture(tmp_path):
    frames = 48000; attempt = 'a' * 32
    windows = [{'index': i, 'begin_frame': a, 'end_frame': b, 'source_origin_frames': 0}
        for i, (a, b) in enumerate(((0, 16000), (16000, 40000), (40000, 48000)))]
    descriptor = {'sample_rate': 16000, 'channels': 1, 'frames': frames, 'chunk_frames': 320000, 'provider': 'nano',
        'audio_sha256': 'synthetic-audio', 'input_preparation': {'source_sha256': 'synthetic-source'}, 'alignment_code_sha256': REVIEWED_ALIGNMENT,
        'input_boundary': {'settings': copy.deepcopy(asr_pause_boundary.SETTINGS), 'code_sha256': file_sha(asr_pause_boundary.__file__), 'plan': windows}}
    store = ChunkStore(tmp_path, descriptor)
    for i, text in enumerate(('甲乙', '丙丁')):
        begin, end = windows[i]['begin_frame'], windows[i]['end_frame']; duration = (end - begin) / 16000
        store.save(i, begin, end - begin, 16000, [{'text': text, 'timestamps': [
            {'token': char, 'start_time': j * duration / 2, 'end_time': (j + 1) * duration / 2} for j, char in enumerate(text)]}])
    atomic_json(tmp_path / 'asr_attempt.json', {'attempt_id': attempt})
    atomic_json(tmp_path / 'asr_progress.json', {'attempt_id': attempt, 'checkpoint_signature': store.signature, 'completed_chunks': 2})
    job = {'state': 'running', 'asr_attempt_id': attempt, 'input_preparation': {'audio_sha256': 'synthetic-audio', 'frames': frames, 'source_sha256': 'synthetic-source'}}
    return job, store, descriptor


def test_variable_checkpoint_reads_real_windows_without_writing_and_keeps_revision_across_reading_layout(tmp_path):
    job, store, descriptor = checkpoint_fixture(tmp_path)
    before = {str(path): path.read_bytes() for path in tmp_path.rglob('*.json')}
    result = snapshot(job, tmp_path)
    assert result['stable_char_count'] == 4 and result['completed_chunks'] == 2 and result['total_chunks'] == 3
    assert result['text'] == '甲乙丙丁' and result['analysis_source_status'] == 'ready'
    assert result['transcript']['segments'][-1]['end'] == 2.5
    altered = {**job, 'subtitle_reading': {'max_chars': 12, 'max_seconds': 3}}
    assert snapshot(altered, tmp_path)['revision'] == result['revision']
    assert before == {str(path): path.read_bytes() for path in tmp_path.rglob('*.json')}
    assert input_windows(descriptor, 48000, 320000) == [(0, 16000), (16000, 24000), (40000, 8000)]


def test_invalid_window_plan_and_unconfirmed_exit_never_provide_preview_sources(tmp_path):
    job, store, descriptor = checkpoint_fixture(tmp_path)
    for key, value in [('index', True), ('begin_frame', 1), ('source_origin_frames', 1), ('end_frame', 999999)]:
        changed = copy.deepcopy(descriptor); changed['input_boundary']['plan'][0][key] = value
        assert input_windows(changed, 48000, 320000) is None
    changed = copy.deepcopy(descriptor); changed['input_boundary']['plan'][-1]['end_frame'] = 47999
    assert input_windows(changed, 48000, 320000) is None
    for guard in ('asr_exit_guard_pending', 'asr_exit_unconfirmed'):
        result = snapshot({**job, guard: True}, tmp_path)
        assert result['stable_char_count'] == 0 and result['stable'] is False and result['transcript'] is None
    atomic_json(tmp_path / 'asr_cancel.json', {'attempt_id': job['asr_attempt_id']})
    assert snapshot(job, tmp_path)['stable'] is False


def test_verified_text_count_survives_missing_alignment_but_cannot_create_analysis_source(tmp_path, monkeypatch):
    job, _, _ = checkpoint_fixture(tmp_path)
    def unavailable(*args, **kwargs): raise ValueError('synthetic reliable alignment unavailable')
    monkeypatch.setattr('backend.incremental_transcript.normalize', unavailable)
    result = snapshot(job, tmp_path)
    assert result['text'] == '甲乙丙丁' and result['stable_char_count'] == 4
    assert result['transcript'] is None and result['segments'] == [] and result['analysis_source_status'] == 'unavailable'
    assert opening_snapshot({**result, 'stable_char_count': 1000}) is None


def test_999_1000_without_punctuation_uses_full_existing_source_boundary():
    source = transcript(['甲' * 500, '乙' * 500, '丙' * 10])
    source['segments'][0]['segment_id'] = 'seg000001'; source['segments'][1]['segment_id'] = 'seg000002'
    original = copy.deepcopy(source)
    value = {'attempt_id': 'a' * 32, 'stable': True, 'stable_char_count': 999, 'transcript': source}
    assert opening_snapshot(value) is None
    result = opening_snapshot({**value, 'stable_char_count': 1010})
    assert result['stable_char_count'] == 1000 and result['scope'] == 'opening' and result['provisional_scope'] is True
    assert result['transcript']['segments'] == source['segments'][:2]
    assert result['transcript']['text'] == '甲' * 500 + '乙' * 500
    assert source == original


def test_opening_compatibility_accepts_tail_metadata_and_rejects_used_prefix_edits():
    source = transcript(['公开开头。']); source['tokens'] = [{'text': '公开开头。', 'start': 0., 'end': 2.}]
    current = copy.deepcopy(source); current['segments'].append({'text': '新增尾部。', 'start': 2., 'end': 4.})
    current.update(text='公开开头。新增尾部。', duration=4., engine={'arbitrary': 'later metadata'})
    current['tokens'].append({'text': '新增尾部。', 'start': 2., 'end': 4.})
    assert opening_compatible(source, {'stable': True, 'transcript': current})
    for kind in ('text', 'start', 'end', 'word_time'):
        changed = copy.deepcopy(current)
        if kind == 'word_time': changed['tokens'][0]['end'] = 1.5
        elif kind == 'text': changed['segments'][0]['text'] = '已修订开头。'
        else: changed['segments'][0][kind] = .1 if kind == 'start' else 1.9
        assert not opening_compatible(source, {'stable': True, 'transcript': changed})
    assert not opening_compatible(source, {'stable': False, 'transcript': current})
