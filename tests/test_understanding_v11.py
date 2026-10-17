"""Source-backed synthetic responses only: no model, credentials or media."""
import copy
import hashlib
import json
import threading

import pytest

from backend.long_analysis import AnalysisPlan, ReportBudgetExceeded, checked_report, encode, size
from backend.summary import SummaryValidationError
from backend.understanding_schema import normalize_detail_level
from test_analysis import analysis, session, submit, wait


SOURCES = {'seg000001': {'id': 'seg000001', 'text': '合成资料明确说明主题、依据与联系。', 'start': 0, 'end': 2}}
TEMPLATE = {'body': '只分析提供的资料。', 'version': 1}


def response():
    points = [{'claim': claim, 'attribution': kind,
        'citations': [{'segment_id': 'seg000001', 'quote': '主题、依据与联系'}]}
        for claim, kind in (('作者说明主题。', 'author_claim'), ('依据支持主题的分析判断。', 'analysis'),
            ('资料给出的依据。', 'source_fact'))]
    return {'schema': 'understanding-v1', 'points': points, 'uncertainty': '合成资料仍需人工核对。',
        'synthesis': {'central_idea': {'point_indices': [0, 2, 0]},
            'author_intent': {'point_indices': []}, 'overall_conclusion': {'point_indices': [1]}},
        'knowledge_graph': {'nodes': [
            {'id': 'topic', 'parent_id': None, 'title': '主题', 'point_indices': [0]},
            {'id': 'evidence', 'parent_id': 'topic', 'title': '依据', 'point_indices': [2]}],
            'relations': [{'source_id': 'evidence', 'target_id': 'topic', 'relation': 'supports', 'point_indices': [1]}]}}


def check(value, limit=65536):
    return checked_report(value, SOURCES, limit)


def test_verified_points_are_the_only_claim_library_and_optional_fields_are_sanitized():
    original = response()
    original['synthesis']['central_idea']['unverified_text'] = '不保留这段额外文字'
    original['knowledge_graph']['nodes'][0]['citations'] = [{'quote': '模型额外引文'}]
    snapshot = copy.deepcopy(original)
    result = check(original)
    assert original == snapshot
    assert result['synthesis']['central_idea'] == {'point_indices': [0, 2]}
    assert result['points'][0]['attribution'] == 'author_claim'
    assert result['points'][1]['attribution'] == 'analysis'
    assert result['points'][0]['citations'][0]['start'] == 0
    assert result['knowledge_graph']['relations'][0]['point_indices'] == [1]
    assert 'unverified_text' not in encode(result) and '模型额外引文' not in encode(result)
    assert 'understanding_issues' not in result
    assert check(result) == result


def test_legacy_and_no_evidence_responses_remain_valid_without_invented_structure():
    value = response()
    legacy = {'points': [{'claim': '旧概括', 'citations': value['points'][0]['citations']}], 'uncertainty': ''}
    result = check(legacy)
    assert set(result) == {'points', 'uncertainty'}
    assert 'attribution' not in result['points'][0]
    assert check({'points': [], 'uncertainty': '资料不足。'}) == {'points': [], 'uncertainty': '资料不足。'}
    empty = {'schema': 'understanding-v1', 'points': [], 'uncertainty': '资料不足。',
        'synthesis': {name: {'point_indices': []} for name in ('central_idea', 'author_intent', 'overall_conclusion')},
        'knowledge_graph': {'nodes': [], 'relations': []}}
    assert check(empty) == empty


@pytest.mark.parametrize('section,mutation,code', [
    ('synthesis', lambda v: v['synthesis']['central_idea'].update(point_indices=[]), 'missing_core_points'),
    ('synthesis', lambda v: v['synthesis']['overall_conclusion'].update(point_indices=[True]), 'invalid_point_indices'),
    ('synthesis', lambda v: v['synthesis']['author_intent'].update(point_indices=[-1]), 'invalid_point_indices'),
    ('synthesis', lambda v: v['synthesis']['central_idea'].update(point_indices=[3]), 'invalid_point_indices'),
    ('synthesis', lambda v: v.update(synthesis={'central_idea': 'raw extra prose'}), 'invalid_structure'),
    ('knowledge_graph', lambda v: v['knowledge_graph']['nodes'][0].update(parent_id='evidence'), 'invalid_hierarchy'),
    ('knowledge_graph', lambda v: v['knowledge_graph']['nodes'][1].update(parent_id='unknown'), 'invalid_hierarchy'),
    ('knowledge_graph', lambda v: v['knowledge_graph']['nodes'][1].update(id='topic'), 'invalid_node'),
    ('knowledge_graph', lambda v: v['knowledge_graph']['nodes'][1].update(title='x' * 161), 'invalid_node'),
    ('knowledge_graph', lambda v: v['knowledge_graph']['nodes'][0].update(point_indices=[]), 'invalid_point_indices'),
    ('knowledge_graph', lambda v: v['knowledge_graph']['relations'][0].update(source_id='absent'), 'invalid_relation'),
    ('knowledge_graph', lambda v: v['knowledge_graph']['relations'][0].update(relation='invented'), 'invalid_relation'),
    ('knowledge_graph', lambda v: v['knowledge_graph']['relations'][0].update(point_indices=[]), 'invalid_point_indices'),
])
def test_bad_auxiliary_section_keeps_verified_main_text_and_the_other_section(section, mutation, code):
    value = response()
    mutation(value)
    result = check(value)
    assert len(result['points']) == 3
    assert section not in result
    other = 'knowledge_graph' if section == 'synthesis' else 'synthesis'
    assert other in result
    assert result['understanding_issues'] == [{'section': section, 'code': code}]
    assert check(result) == result  # The final verification retains the reason.


@pytest.mark.parametrize('nodes,edges,unavailable', [(200, 400, False), (201, 0, True), (2, 401, True)])
def test_graph_limits_are_bounded_and_do_not_limit_the_main_points(nodes, edges, unavailable):
    value = response()
    value['knowledge_graph'] = {'nodes': [{'id': str(i), 'parent_id': str(i - 1) if i else None,
        'title': '合成主题', 'point_indices': [0]} for i in range(nodes)],
        'relations': [{'source_id': '0', 'target_id': '1', 'relation': 'related', 'point_indices': [1]} for _ in range(edges)]}
    result = check(value, 2097152)
    assert len(result['points']) == 3
    assert ('knowledge_graph' not in result) is unavailable
    if unavailable:
        assert result['understanding_issues'] == [{'section': 'knowledge_graph', 'code': 'graph_limit'}]
    else:
        assert len(result['knowledge_graph']['nodes']) == 200
        assert len(result['knowledge_graph']['relations']) == 400


def test_unsupported_schema_and_untrusted_issue_prose_never_enter_optional_results():
    value = response()
    value['schema'] = 'unknown'
    value['understanding_issues'] = [{'section': 'synthesis', 'code': 'private extra text', 'raw': 'do not retain'}] * 50
    result = check(value)
    assert result['points'] and 'schema' not in result
    assert result['understanding_issues'] == [
        {'section': 'synthesis', 'code': 'unsupported_schema'},
        {'section': 'knowledge_graph', 'code': 'unsupported_schema'}]
    assert 'private extra text' not in encode(result) and 'do not retain' not in encode(result)
    value = response()
    value['points'][0]['attribution'] = {'bad': 'type'}
    assert check(value)['points'][0]['attribution'] == 'unspecified'


def test_bad_main_citation_still_fails_even_when_the_graph_is_bad():
    value = response()
    value['points'][0]['citations'][0]['quote'] = '原文没有这句'
    value['knowledge_graph'] = None
    with pytest.raises(SummaryValidationError) as error:
        check(value)
    assert error.value.code == 'citation_mismatch'


def test_projection_overflow_drops_only_optional_sections_not_the_cited_main_text():
    value = response()
    main = {key: value[key] for key in ('points', 'uncertainty')}
    limit = size(check(main))
    result = check(value, limit)
    assert result['points'] == check(main)['points']
    assert 'knowledge_graph' not in result and 'synthesis' not in result
    assert {issue['code'] for issue in result['understanding_issues']} == {'auxiliary_budget_exceeded'}
    with pytest.raises(ReportBudgetExceeded):
        check(main, 100)


def legacy_inputs():
    data = {'duration': 4, 'segments': [{'text': '合成开篇。' * 600, 'start': 0, 'end': 2},
        {'text': '末尾结论。' * 500, 'start': 2, 'end': 4}]}
    template = {'body': '核对来源', 'version': 7}
    history = [{'generation_id': 'previous', 'state': 'completed', 'question': '旧问题',
        'result': {'points': [{'claim': '旧概括', 'citations': [{'segment_id': 'seg000001',
            'quote': '合成开篇。', 'start': 0, 'end': 2}]}]}}]
    return data, template, history


@pytest.mark.parametrize('version,digest,message_hash,coverage_hash', [
    (3, 'd9e4cec6f61b301e39ff01f0e68615c404370038597c72e2e34806c5df8e8bfd',
     'd47b5c1623cc151c7f58d4be8d3b4801383bc08c2f31959cc19cb1561e97c4fa',
     '2767f55e121184f275a6922acff1b6b28509ca9e96ee930b30037ae326628e99'),
    (4, '6fff0e4f8d749616e6a608a383760bb0113e8b4afe094eee4697dbec837c0711',
     '42ac4ce82369ddc9b47459f8295c67b43efb1fa7c042785d5cd9eb1d6cae18aa',
     '7483ea79fe368f03fb5ca0b447ffe23a407865dda0f6428e53e252d2aa296c3e')])
def test_pipeline_3_4_match_immutable_baseline_06e9984(version, digest, message_hash, coverage_hash):
    # Hashes obtained from git show 06e9984:backend/long_analysis.py before edits.
    data, template, history = legacy_inputs()
    plan = AnalysisPlan(data, '完整分析', template, history, 8192, None, 65536,
        pipeline_version=version, detail_level='long')
    messages = [plan.message('map', sources=plan.chunks[0], output_bytes=plan.final_report_budget),
        plan.message('merge', reports=[], output_bytes=plan.final_report_budget)]
    assert plan.digest == digest
    assert hashlib.sha256(encode(messages).encode()).hexdigest() == message_hash
    assert hashlib.sha256(encode(plan.coverage).encode()).hexdigest() == coverage_hash
    assert 'detail_level' not in plan.base and 'pipeline_version' not in plan.coverage


@pytest.mark.parametrize('invalid', [None, '', 'large', True, 1, [], {}])
def test_invalid_detail_level_has_no_silent_coercion(invalid):
    with pytest.raises(ValueError):
        normalize_detail_level(invalid)


def test_detail_level_changes_only_new_plan_content_and_keeps_unset_token_limit():
    data = {'duration': 2, 'segments': list(SOURCES.values())}
    plans = [AnalysisPlan(data, '整体分析', TEMPLATE, [], 4096, pipeline_version=5, detail_level=level)
        for level in ('short', 'medium', 'long')]
    assert len({plan.digest for plan in plans}) == 3
    for level, plan in zip(('short', 'medium', 'long'), plans):
        assert plan.pipeline_version == 5 and plan.coverage['pipeline_version'] == 5
        assert plan.coverage['detail_level'] == level
        assert plan.coverage['max_output_tokens_per_call'] is None
        assert plan.coverage['max_total_output_tokens'] is None
        assert json.loads(plan.message('map', sources=plan.chunks[0])[1]['content'])['detail_level'] == level
    assert AnalysisPlan(data, '整体分析', TEMPLATE, [], 4096, pipeline_version=5).digest == plans[1].digest


class StructuredProvider:
    def __init__(self):
        self.calls = []

    def generate_stream(self, messages, cancel, delta):
        self.calls.append(messages)
        payload = json.loads(messages[1]['content'])
        if payload['mode'] == 'map':
            source = payload['sources'][-1]
            point = {'claim': '合成局部主题。', 'attribution': 'author_claim',
                'citations': [{'segment_id': source['id'], 'quote': source['text'][-12:]}]}
            points = [point, {**point, 'claim': '合成依据与主题的联系判断。', 'attribution': 'analysis'}]
        else:
            assert all(report['schema'] == 'understanding-v1' for report in payload['reports'])
            # Deliberately reorder child evidence and build indices for this answer.
            points = [payload['reports'][1]['points'][-1], payload['reports'][0]['points'][0]]
        result = {'schema': 'understanding-v1', 'points': points, 'uncertainty': '合成结果。',
            'synthesis': {'central_idea': {'point_indices': [1]}, 'author_intent': {'point_indices': []},
                'overall_conclusion': {'point_indices': [0]}},
            'knowledge_graph': {'nodes': [
                {'id': 'topic', 'parent_id': None, 'title': '主题', 'point_indices': [1]},
                {'id': 'detail', 'parent_id': 'topic', 'title': '联系', 'point_indices': [0]}],
                'relations': [{'source_id': 'detail', 'target_id': 'topic', 'relation': 'supports', 'point_indices': [0]}]}}
        if 'understanding-v2' in messages[0]['content']:
            result.pop('synthesis')
            result.update(schema='understanding-v2', overview={'point_index': 0})
        return result


@pytest.mark.parametrize('opening', [False, True])
def test_hierarchical_merge_rebuilds_indices_without_extra_requests_or_false_full_scope(opening):
    data = {'duration': 4, 'segments': [{'text': '合成主题依据。' * 1800, 'start': 0, 'end': 2},
        {'text': '末尾联系与限制。' * 1200, 'start': 2, 'end': 4}]}
    plan = AnalysisPlan(data, '归纳全部提供资料', TEMPLATE, [], 8192, pipeline_version=5, detail_level='long')
    provider = StructuredProvider()
    checkpoints = []
    result = plan.execute(provider, threading.Event(), lambda *a, **kw: None, lambda *a: None,
        checkpoints.append, diagnostic_context={'context': 'opening' if opening else 'manual'})
    assert result['api_calls'] == len(provider.calls) == plan.coverage['max_api_calls'] == 2 * len(plan.chunks) - 1
    assert all(size(messages) <= plan.budget for messages in provider.calls)
    assert result['synthesis']['central_idea']['point_indices'] == [1]
    final_payload = json.loads(provider.calls[-1][1]['content'])
    assert result['points'][1] == final_payload['reports'][0]['points'][0]
    assert result['knowledge_graph']['relations'][0]['point_indices'] == [0]
    assert len(checkpoints) == len(plan.chunks)
    scopes = [json.loads(messages[1]['content'])['full_source_scope'] for messages in provider.calls]
    assert scopes[-1] == (0 if opening else 1)
    assert set(scopes[:len(plan.chunks)]) == {0}
    if opening:
        assert set(scopes) == {0}


def test_manual_preview_submit_snapshot_and_idempotency_bind_detail_level(analysis, monkeypatch):
    _, service, client, ids, *_ = analysis
    config = client.post('/api/settings/analysis', json={'base_url': 'https://example.invalid/v1',
        'model': 'synthetic', 'api_key': 'SYNTHETIC-ONLY-LOCAL-TEST', 'allow_text_upload': True}).json()
    calls = []

    class Provider(StructuredProvider):
        model = 'synthetic'
        base_url = 'https://example.invalid/v1'
        fingerprint = config['destination_fingerprint']
        requires_text_consent = True

        def check_ready(self):
            pass

        def close(self):
            pass

        def generate_stream(self, messages, cancel, delta):
            calls.append(messages)
            return super().generate_stream(messages, cancel, delta)

    monkeypatch.setattr(service, 'provider_factory', Provider)
    sid = session(client, ids[0])
    endpoint = f'/api/jobs/{ids[0]}/chat/sessions/{sid}/preview'
    default = client.post(endpoint, json={'question': '整体分析'}).json()
    medium = client.post(endpoint, json={'question': '整体分析', 'detail_level': 'medium'}).json()
    long = client.post(endpoint, json={'question': '整体分析', 'detail_level': 'long'}).json()
    assert default['analysis_plan_digest'] == medium['analysis_plan_digest'] != long['analysis_plan_digest']
    assert long['coverage']['detail_level'] == 'long' and long['coverage']['max_output_tokens_per_call'] is None
    assert calls == []
    bound = {'question': '整体分析', 'template_id': 'summary', 'template_version': service.template('summary')['version'], 'detail_level': 'long',
        'allow_text_upload': True, 'consent_mode': 'configured', 'destination_fingerprint': config['destination_fingerprint'],
        'transcript_digest': long['transcript_digest'], 'analysis_plan_digest': long['analysis_plan_digest']}
    assert submit(client, ids[0], sid, **{**bound, 'detail_level': 'short'}).status_code == 409
    assert calls == []
    value = submit(client, ids[0], sid, request_id='detail-bound', **bound)
    assert value.status_code == 200, value.text
    gid = value.json()['generation_id']
    wait(service, gid)
    saved = service.generation(ids[0], gid)
    assert saved['state'] == 'completed' and saved['detail_level'] == 'long' and saved['pipeline_version'] == 6
    assert saved['result']['overview'] and saved['result']['knowledge_graph']
    assert saved['coverage']['detail_level'] == 'long'
    assert len(calls) == 1 and json.loads(calls[0][1]['content'])['detail_level'] == 'long'
    with service.db() as con:
        payload = json.loads(con.execute('SELECT payload FROM chat_turns WHERE id=?', (gid,)).fetchone()[0])
    assert payload['detail_level'] == 'long'
    assert submit(client, ids[0], sid, request_id='detail-bound', **bound).json()['generation_id'] == gid
    assert submit(client, ids[0], sid, request_id='detail-bound', **{**bound, 'detail_level': 'medium'}).status_code == 409
    assert len(calls) == 1


def test_invalid_manual_option_fails_before_provider_or_request_registration(analysis, monkeypatch):
    _, service, client, ids, *_ = analysis
    monkeypatch.setattr(service, 'provider_factory', lambda: pytest.fail('invalid option must not create a provider'))
    sid = session(client, ids[0])
    assert client.post(f'/api/jobs/{ids[0]}/chat/sessions/{sid}/preview',
        json={'question': '整体分析', 'detail_level': None}).status_code == 400
    assert submit(client, ids[0], sid, detail_level='invalid').status_code == 400
    assert service.turns(ids[0], sid) == []


def test_bad_auxiliary_structure_is_saved_as_completed_main_answer_without_regeneration(analysis, monkeypatch):
    _, service, client, ids, *_ = analysis
    calls = []

    class Provider(StructuredProvider):
        model = 'synthetic'

        def check_ready(self):
            pass

        def close(self):
            pass

        def generate_stream(self, messages, cancel, delta):
            calls.append(messages)
            value = super().generate_stream(messages, cancel, delta)
            value['knowledge_graph']['nodes'][0]['parent_id'] = 'detail'
            return value

    monkeypatch.setattr(service, 'provider_factory', Provider)
    sid = session(client, ids[0])
    first = submit(client, ids[0], sid)
    assert first.status_code == 200
    gid = first.json()['generation_id']
    wait(service, gid)
    for saved in (service.generation(ids[0], gid), service.turns(ids[0], sid)[0]):
        assert saved['state'] == 'completed' and saved['error'] is None
        assert saved['result']['points'] and saved['result']['overview']
        assert 'knowledge_graph' not in saved['result']
        assert saved['result']['understanding_issues'] == [
            {'section': 'knowledge_graph', 'code': 'invalid_hierarchy'}]
    terminal = service.events(ids[0], gid, 0)[-1]
    assert terminal['type'] == 'completed' and terminal['result']['understanding_issues']
    assert len(calls) == 1


def test_legacy_idempotent_payload_without_level_still_replays_as_medium(analysis):
    _, service, client, ids, release, *_ = analysis
    release.set()
    sid = session(client, ids[0])
    first = submit(client, ids[0], sid, request_id='legacy-request')
    assert first.status_code == 200
    gid = first.json()['generation_id']
    wait(service, gid)
    with service.db() as con:
        payload = json.loads(con.execute('SELECT payload FROM chat_turns WHERE id=?', (gid,)).fetchone()[0])
        payload.pop('detail_level')
        con.execute('UPDATE chat_turns SET payload=? WHERE id=?', (encode(payload), gid))
    assert submit(client, ids[0], sid, request_id='legacy-request', detail_level='medium').json()['generation_id'] == gid
