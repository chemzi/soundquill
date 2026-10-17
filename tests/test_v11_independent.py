"""Independent v11 acceptance. Only authored synthetic text and saved chunk JSON.

No ASR engine, external provider, desktop process, or credential access is used.
"""
import copy
import hashlib
import json
import sqlite3
import threading
import time
import uuid

import httpx
import pytest

from backend import asr_pause_boundary
from backend.asr_checkpoint import ChunkStore, atomic_json, file_sha
from backend.asr_worker import REVIEWED_ALIGNMENT
from backend.incremental_transcript import snapshot, opening_snapshot, character_count, input_windows
from backend.analysis_workflow import opening_compatible
from backend.long_analysis import AnalysisPlan, checked_report, original_sources, size
from backend.understanding_schema import normalize_detail_level
from test_analysis import analysis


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


# v1.1.2: these immutable values were independently obtained from 00ace09's
# AnalysisPlan, not copied from the new implementation under test.
LEGACY_GOLDEN = {
    3: ('967fb8a425358bfbd55f4abb570bc49b2cac81722865a91eec00f98c09375835',
        '80ef60bd462e8797f2916ae4af5be2fe1d344bff145bf3b76cb309ef067a0e46',
        '549239a336849833e4b2703e10629f265b6cdc945eb43c8a8122b4094589fe89'),
    4: ('61386218b8f770023cf29e4871937d978c143fb215ec0f8ba86dbd218b9e8f1b',
        'e4a5ed94e6a165bb098cd729ffedc790c79a366736e411dabcd039ca3da86530',
        'e162c2789b306c7227d6986425b5ccdaff2687a88436cb968ade2f0097ccfa2b'),
    5: ('371b0eaba958c77fbbd802e9a66392c41add2fad437876756278f37b8f3d23bf',
        'f005f81572decceedf9548a8db1e61da2772758e18981898f25b937e5f1e565a',
        'f8a3ca3232a1234922a50cc278e556a166a0403d78a9c2a44b09961abed92523'),
}


@pytest.mark.parametrize('version', [3, 4, 5])
def test_v112_legacy_messages_coverage_and_digests_match_00ace09_golden(version):
    from backend.long_analysis import encode
    plan = AnalysisPlan(transcript(['公开合成原文。']), '概括', TEMPLATE, [], input_budget=8192,
        max_output_tokens=1234, max_output_bytes=100000, pipeline_version=version, detail_level='long')
    sha = lambda value: hashlib.sha256(encode(value).encode()).hexdigest()
    assert (plan.digest, sha(plan.message('map', sources=plan.chunks[0], output_bytes=plan.final_report_budget)), sha(plan.coverage)) == LEGACY_GOLDEN[version]


def v2_output():
    value = output()
    value.update(schema='understanding-v2', overview={'point_index': 0})
    value.pop('synthesis')
    value['points'][0]['claim'] = ('本资料讨论减少无效往返，并以原文作为核对依据；作者的进一步意图未明示，'
        '因此只能将其理解为一项带限制的核对思路，仍须人工判断。')
    return value


@pytest.mark.parametrize('invalid', [True, False, -1, 1, 0.5, '0', None, [0]])
def test_v112_overview_index_must_be_one_real_integer_and_damage_is_local(invalid):
    value = v2_output(); value['overview']['point_index'] = invalid
    result = checked(value)
    assert 'overview' not in result and result['points'][0]['claim'] == value['points'][0]['claim']
    assert 'knowledge_graph' in result and any(issue['section'] == 'overview' for issue in result['understanding_issues'])


@pytest.mark.parametrize('claim', ['# 标题', '- 项目一\n- 项目二', '第一段。\n\n第二段。', '1. 项目列表', '  '])
def test_v112_overview_requires_one_prose_paragraph_without_consuming_other_points(claim):
    value = v2_output()
    # The main valid point remains available even when another overview point is bad.
    value['points'].append({**copy.deepcopy(value['points'][0]), 'claim': claim or ' '})
    value['overview']['point_index'] = 1
    if not claim.strip():
        # Empty main claims remain subject to the original strict main gate.
        with pytest.raises(ValueError): checked(value)
        return
    result = checked(value)
    assert 'overview' not in result and len(result['points']) == 2
    assert result['points'][0]['claim'] == value['points'][0]['claim'] and 'knowledge_graph' in result


def test_v112_valid_overview_resolves_exactly_one_verified_paragraph_and_graph_rejects_self_links():
    value = v2_output(); result = checked(value)
    assert result['overview'] == {'point_index': 0}
    assert result['points'][result['overview']['point_index']]['claim'] == value['points'][0]['claim']
    value['knowledge_graph']['relations'] = [{'source_id': 'root', 'target_id': 'root', 'relation': 'supports', 'point_indices': [0]}]
    result = checked(value)
    assert 'knowledge_graph' not in result and result['overview'] == {'point_index': 0}


def sse_bytes(value, truncated=False):
    raw = json.dumps(value, ensure_ascii=False, separators=(',', ':'))
    if truncated: raw = raw[:len(raw)//2]
    def frame(content, reason=None):
        return ('data: ' + json.dumps({'choices': [{'index': 0, 'delta': {'content': content}, 'finish_reason': reason}]}, ensure_ascii=False) + '\n\n').encode()
    mid = len(raw)//2
    return frame(raw[:mid]) + frame(raw[mid:]) + frame('', 'length' if truncated else 'stop') + b'data: [DONE]\n\n'


@pytest.mark.parametrize('scenario', ['normal', 'missing_fields', 'truncated', 'bad_reference', 'bad_auxiliary'])
def test_v112_saved_sse_production_adapter_to_sqlite_and_get_preserves_exact_outcome(analysis, monkeypatch, scenario):
    from backend.providers import OpenAICompatibleProvider
    module, service, client, ids, _, _, _, directory = analysis
    base_url = 'https://independent-replay.invalid/v1'; model = 'controlled-independent'
    key = 'INDEPENDENT-SAVED-SSE-ONLY-abcdefghijklmnop'
    configured = client.post('/api/settings/analysis', json={'base_url': base_url, 'model': model, 'api_key': key, 'allow_text_upload': True})
    assert configured.status_code == 200
    project = ids[0]; job = module.lookup(project)
    job['transcript'] = transcript(['公开合成原文：减少无效往返。'])
    module.save(job)
    value = v2_output()
    if scenario == 'missing_fields':
        for field in ('schema', 'overview', 'knowledge_graph'): value.pop(field)
    if scenario == 'bad_reference': value['points'][0]['citations'][0]['quote'] = '来源中没有此句。'
    if scenario == 'bad_auxiliary': value['overview']['point_index'] = True
    saved_path = directory/f'{scenario}.sse'; saved_path.write_bytes(sse_bytes(value, scenario == 'truncated'))
    calls = []; providers = []
    def handle(request):
        calls.append(json.loads(request.content))
        return httpx.Response(200, content=saved_path.read_bytes(), headers={'Content-Type': 'text/event-stream'})
    def factory():
        provider = OpenAICompatibleProvider(base_url, model, key, transport=httpx.MockTransport(handle))
        providers.append(provider); return provider
    monkeypatch.setattr(service, 'provider_factory', factory)
    session = client.post(f'/api/jobs/{project}/chat/sessions').json()['id']
    template = next(item for item in client.get('/api/templates').json() if item['id'] == 'summary')
    assert template['version'] == 3
    payload = {'question': '用一段连贯总述概括，并保留知识图与来源。', 'template_id': 'summary', 'template_version': 3, 'detail_level': 'medium'}
    preview = client.post(f'/api/jobs/{project}/chat/sessions/{session}/preview', json=payload).json()
    payload.update(request_id=uuid.uuid4().hex, allow_text_upload=True, destination_fingerprint=preview['destination']['destination_fingerprint'],
        analysis_plan_digest=preview['analysis_plan_digest'], transcript_digest=preview['transcript_digest'])
    response = client.post(f'/api/jobs/{project}/chat/sessions/{session}/turns', json=payload)
    assert response.status_code == 200, response.text
    generation = response.json()['generation_id']; deadline = time.monotonic()+5
    while time.monotonic()<deadline:
        document = client.get(f'/api/jobs/{project}/chat/generations/{generation}').json()
        if document['state'] not in ('queued', 'running', 'cancelling'): break
        time.sleep(.01)
    assert document['state'] not in ('queued', 'running', 'cancelling')
    assert len(calls) == 1 and document['pipeline_version'] == 6
    assert 'understanding-v2' in calls[0]['messages'][0]['content']
    with sqlite3.connect(directory/'soundquill.sqlite3') as connection:
        saved = json.loads(connection.execute('SELECT document FROM chat_turns WHERE id=?', (generation,)).fetchone()[0])
    reread = next(item for item in client.get(f'/api/jobs/{project}/chat/sessions/{session}/turns').json() if item['generation_id'] == generation)
    assert saved['result'] == document['result'] == reread['result']
    assert saved['state'] == document['state'] == reread['state']
    assert key not in json.dumps(saved)
    diagnostics = providers[-1].last_response_diagnostics
    if scenario in ('truncated', 'bad_reference'):
        assert document['state'] == 'failed' and document['result'] is None
        assert document['error_code'] == ('output_length' if scenario == 'truncated' else 'citation_mismatch')
        assert (saved.get('partial_result') or {}).get('draft', {}).get('text')
        assert diagnostics['model_finish_reason'] == ('length' if scenario == 'truncated' else 'stop')
    else:
        assert document['state'] == 'completed'
        assert document['result']['points'][0]['claim'] == value['points'][0]['claim']
        assert diagnostics['model_finish_reason'] == 'stop'
        if scenario == 'normal':
            assert document['result']['overview'] == {'point_index': 0}
            assert document['result']['knowledge_graph']['nodes']
        elif scenario == 'missing_fields':
            assert 'overview' not in document['result'] and 'knowledge_graph' not in document['result']
            assert {'overview', 'knowledge_graph'} <= {issue['section'] for issue in document['result']['understanding_issues']}
        else:
            assert 'overview' not in document['result'] and document['result']['knowledge_graph']['nodes']
    before = saved.copy(); service.recover()
    after = client.get(f'/api/jobs/{project}/chat/generations/{generation}').json()
    assert after['state'] == before['state'] and after['result'] == before['result'] and len(calls) == 1


@pytest.mark.parametrize('schema', ['understanding-v1', None])
def test_v112_production_get_of_historical_records_preserves_original_json_and_template_snapshot(analysis, monkeypatch, schema):
    module, service, client, ids, _, _, _, directory = analysis
    project = ids[0]; job = module.lookup(project); job['transcript'] = transcript(['公开合成原文：减少无效往返。']); module.save(job)
    session = client.post(f'/api/jobs/{project}/chat/sessions').json()['id']
    generation = uuid.uuid4().hex; result = checked(output())
    if schema is None:
        for field in ('schema', 'synthesis', 'knowledge_graph'): result.pop(field, None)
    # Authored historical fixture, not alleged user data or a newly generated v6 answer.
    document = {'project_id': project, 'session_id': session, 'turn_id': generation, 'generation_id': generation,
        'request_id': 'historical-synthetic', 'question': '旧格式公开合成记录。', 'state': 'completed', 'stage': 'completed',
        'pipeline_version': 5, 'detail_level': 'medium', 'template_snapshot': {'id': 'summary', 'version': 2, 'body': '旧模板保留原样。', 'name': '摘要'},
        'coverage': {'mode': 'full', 'source_chunks': 1, 'included_segments': 1, 'total_segments': 1}, 'result': result, 'error': None}
    raw = json.dumps(document, ensure_ascii=False)
    with service.db() as connection:
        connection.execute('INSERT INTO chat_turns(id,project,session,request_id,payload,document) VALUES (?,?,?,?,?,?)',
            (generation, project, session, document['request_id'], '{}', raw))
    def forbidden_generation(): pytest.fail('a historical GET must not invoke a provider or regenerate structure')
    monkeypatch.setattr(service, 'provider_factory', forbidden_generation)
    first = client.get(f'/api/jobs/{project}/chat/generations/{generation}').json()
    history = client.get(f'/api/jobs/{project}/chat/sessions/{session}/turns').json()
    service.recover()
    second = client.get(f'/api/jobs/{project}/chat/generations/{generation}').json()
    assert first['result'] == second['result'] == history[0]['result'] == result
    assert first['template_snapshot'] == second['template_snapshot'] == document['template_snapshot']
    assert 'overview' not in first['result'] and first['pipeline_version'] == 5
    with sqlite3.connect(directory/'soundquill.sqlite3') as connection:
        assert connection.execute('SELECT document FROM chat_turns WHERE id=?', (generation,)).fetchone()[0] == raw
