"""1.1.2 offline narrative/schema and saved synthetic SSE replay regressions."""
import copy
import hashlib
import json
import threading

import httpx
import pytest

from backend.long_analysis import AnalysisPlan, NARRATIVE_SYSTEM, checked_report, encode, size
from backend.providers import OpenAICompatibleProvider
from backend.understanding_schema import NARRATIVE_SCHEMA, is_overview_paragraph
from test_analysis import analysis, session, submit, wait
from test_understanding_v11 import legacy_inputs


SOURCE = {'id': 'seg000001', 'text': '合成资料主张先核对证据，资料与结论的联系支持这一主张。', 'start': 0, 'end': 2}
SOURCES = {SOURCE['id']: SOURCE}
TEMPLATE = {'body': '只分析提供资料。', 'version': 1}
PARAGRAPH = '这段合成资料围绕先核对证据展开，作者用资料与结论的联系支持这一主张，作者的进一步动机未明示；据此作出的分析判断是，整体结论应保留资料范围的限定。'


def response(source=SOURCE):
    citation = {'segment_id': source['id'], 'quote': source['text'][-12:]}
    return {'schema': NARRATIVE_SCHEMA, 'overview': {'point_index': 0},
        'points': [{'claim': PARAGRAPH, 'attribution': 'analysis', 'citations': [citation]},
            {'claim': '合成资料用论据支持主题，构成资料中的联系陈述。', 'attribution': 'author_claim',
             'citations': [copy.deepcopy(citation)]}],
        'knowledge_graph': {'nodes': [
            {'id': 'topic', 'parent_id': None, 'title': '主题', 'point_indices': [0]},
            {'id': 'basis', 'parent_id': 'topic', 'title': '论据', 'point_indices': [1]}],
            'relations': [{'source_id': 'basis', 'target_id': 'topic', 'relation': 'supports', 'point_indices': [1]}]},
        'uncertainty': '自有合成资料；引用存在不等于语义正确认证。'}


def check(value):
    return checked_report(value, SOURCES, 65536, expected_schema=NARRATIVE_SCHEMA)


def test_overview_is_one_verified_statement_and_graph_survives_normalization():
    original = response()
    original['overview']['text'] = '不复制这个额外文本字段。'
    snapshot = copy.deepcopy(original)
    result = check(original)
    assert original == snapshot
    assert result['overview'] == {'point_index': 0}
    assert result['points'][0]['claim'] == PARAGRAPH
    assert result['points'][0]['citations'][0]['start'] == 0
    assert len(result['knowledge_graph']['nodes']) == 2 and result['knowledge_graph']['relations']
    assert 'understanding_issues' not in result
    assert check(result) == result
    assert '不复制这个额外文本字段' not in encode(result)


@pytest.mark.parametrize('index', [True, False, '0', 0.0, -1, 2, None, [], {}])
def test_overview_index_is_exactly_one_non_boolean_integer(index):
    value = response()
    value['overview']['point_index'] = index
    result = check(value)
    assert result['points'] and result['knowledge_graph'] and 'overview' not in result
    assert result['understanding_issues'] == [{'section': 'overview', 'code': 'invalid_point_indices'}]


@pytest.mark.parametrize('claim', [
    '# 标题', '#', '- 项目', '+ 项目', '* 项目', '1. 项目', '2) 项目', '> 引用块',
    '```代码', '~~~代码', '| 表格 |', '第一段。\n第二段。', '第一段。\r第二段。',
    '第一段。\u2028第二段。', '第一段。\u2029第二段。'])
def test_overview_rejects_heading_list_and_multiple_paragraphs_without_losing_points(claim):
    value = response()
    value['points'][0]['claim'] = claim
    result = check(value)
    assert not is_overview_paragraph(claim)
    assert result['points'][0]['claim'] == claim and result['knowledge_graph']
    assert 'overview' not in result
    assert result['understanding_issues'] == [{'section': 'overview', 'code': 'invalid_overview'}]
    assert check(result) == result


@pytest.mark.parametrize('removed,code,sections', [
    ('schema', 'missing_schema', {'overview', 'knowledge_graph'}),
    ('overview', 'missing_structure', {'overview'}),
    ('knowledge_graph', 'missing_structure', {'knowledge_graph'})])
def test_new_response_missing_fields_is_explicit_and_keeps_valid_main_text(removed, code, sections):
    value = response()
    value.pop(removed)
    result = check(value)
    assert len(result['points']) == 2
    assert {issue['section'] for issue in result['understanding_issues']} == sections
    assert {issue['code'] for issue in result['understanding_issues']} == {code}
    assert check(result) == result


def test_old_format_returned_to_new_request_is_not_silently_called_complete_understanding():
    value = response()
    value['schema'] = 'understanding-v1'
    value.pop('overview')
    result = check(value)
    assert result['points'] and 'schema' not in result and 'knowledge_graph' not in result
    assert result['understanding_issues'] == [
        {'section': 'overview', 'code': 'unsupported_schema'},
        {'section': 'knowledge_graph', 'code': 'unsupported_schema'}]
    assert check(result) == result
    old = {'points': value['points'], 'uncertainty': value['uncertainty']}
    assert 'understanding_issues' not in checked_report(old, SOURCES, 65536)


def test_empty_graph_and_self_relation_are_unavailable_without_fabrication():
    value = response()
    value['knowledge_graph'] = {'nodes': [], 'relations': []}
    result = check(value)
    assert result['overview'] and 'knowledge_graph' not in result
    assert result['understanding_issues'] == [{'section': 'knowledge_graph', 'code': 'empty_graph'}]
    value = response()
    value['knowledge_graph']['relations'][0]['source_id'] = 'topic'
    result = check(value)
    assert result['points'] and 'knowledge_graph' not in result
    assert result['understanding_issues'] == [{'section': 'knowledge_graph', 'code': 'invalid_relation'}]
    value = response()
    value['knowledge_graph']['relations'] = []
    value['uncertainty'] = '只确认主题层级，资料没有可靠跨主题联系。'
    assert check(value)['knowledge_graph']['relations'] == []


def test_no_evidence_keeps_uncertainty_and_marks_new_missing_parts_without_creating_points():
    result = check({'schema': NARRATIVE_SCHEMA, 'points': [], 'uncertainty': '资料不足。'})
    assert result['points'] == []
    assert result['understanding_issues'] == [
        {'section': 'overview', 'code': 'missing_structure'},
        {'section': 'knowledge_graph', 'code': 'missing_structure'}]


@pytest.mark.parametrize('level,digest,message_hash,coverage_hash', [
    ('medium', '6ed2348b55208a117649961e00149f0ae50a3a1f1c38be4e49cd050d0e009657',
     '182ad950acbc17c8f0e7706b2fabff76c108d119a5e107257b039dd98b454080',
     '3233fb7aaf26c5fd0390acfdcc0fe5a22a407fd68dd76f14adefacb77d04e96b'),
    ('long', 'fff73b9b4fe477914d9c6bf84e83d34bbe34c85d2eec6c3662fc290c65e6ff2f',
     '8c3b1e12405165c285b4371d6d59df7bc1b0910f2002e3e9e690fecb48461bb4',
     'e4aac5eb589a34429f189a71d67588a429b3491011c5b23f20d25b742764656b')])
def test_pipeline5_matches_00ace09_message_coverage_and_digest(level, digest, message_hash, coverage_hash):
    data, template, history = legacy_inputs()
    plan = AnalysisPlan(data, '完整分析', template, history, 8192, None, 65536,
        pipeline_version=5, detail_level=level)
    messages = [plan.message('map', sources=plan.chunks[0], output_bytes=plan.final_report_budget),
        plan.message('merge', reports=[], output_bytes=plan.final_report_budget)]
    assert plan.digest == digest
    assert hashlib.sha256(encode(messages).encode()).hexdigest() == message_hash
    assert hashlib.sha256(encode(plan.coverage).encode()).hexdigest() == coverage_hash


def test_new_pipeline_has_one_complete_json_example_and_preserves_resource_settings():
    plan = AnalysisPlan({'duration': 2, 'segments': [SOURCE]}, '概括', TEMPLATE, [], 4096)
    assert plan.pipeline_version == 6 and plan.coverage['result_schema'] == NARRATIVE_SCHEMA
    assert plan.coverage['max_output_tokens_per_call'] is None and plan.coverage['max_total_output_tokens'] is None
    assert 'knowledge_graph可省略' not in NARRATIVE_SYSTEM
    assert '输出JSON {"points"' not in NARRATIVE_SYSTEM
    example, _ = json.JSONDecoder().raw_decode(NARRATIVE_SYSTEM.split('完整JSON范例：', 1)[1])
    assert example['schema'] == NARRATIVE_SCHEMA and example['overview'] == {'point_index': 0}
    assert example['knowledge_graph']['nodes'] and example['knowledge_graph']['relations']


def test_summary_template_is_v3_and_old_snapshot_is_not_mutated(analysis):
    _, service, *_ = analysis
    old = {'id': 'summary', 'version': 2, 'body': '旧摘要模板快照'}
    before = copy.deepcopy(old)
    template = service.template('summary')
    assert template['version'] == 3 and '一整段' in template['body'] and '知识联系' in template['body']
    plan = AnalysisPlan({'duration': 2, 'segments': [SOURCE]}, '概括', old, [], pipeline_version=5)
    assert plan.base['template'] == before['body'] and old == before
    assert AnalysisPlan({'duration': 2, 'segments': [SOURCE]}, '概括', template, [], 4096).pipeline_version == 6


class NarrativeProvider:
    def __init__(self): self.calls = []
    def generate_stream(self, messages, cancel, delta):
        self.calls.append(messages)
        payload = json.loads(messages[1]['content'])
        if payload['mode'] == 'map':
            result = response(payload['sources'][-1])
        else:
            reports = payload['reports']
            assert all(item['schema'] == NARRATIVE_SCHEMA for item in reports)
            evidence = copy.deepcopy(reports[-1]['points'][1])
            narrative = {'claim': PARAGRAPH, 'attribution': 'analysis',
                'citations': copy.deepcopy(reports[0]['points'][0]['citations'])}
            result = response()
            result['points'] = [evidence, narrative]
            result['overview'] = {'point_index': 1}
            result['knowledge_graph']['nodes'][0]['point_indices'] = [1]
            result['knowledge_graph']['nodes'][1]['point_indices'] = [0]
            result['knowledge_graph']['relations'][0]['point_indices'] = [0]
        delta(encode(result))
        return result


@pytest.mark.parametrize('opening', [False, True])
def test_narrative_and_graph_follow_rebuilt_merge_indices_with_same_number_of_calls(opening):
    data = {'duration': 2, 'segments': [{**SOURCE, 'text': SOURCE['text'] * 900}]}
    plan = AnalysisPlan(data, '概括所有提供资料', TEMPLATE, [], 8192, detail_level='long')
    provider = NarrativeProvider()
    result = plan.execute(provider, threading.Event(), lambda *a, **kw: None, lambda *a: None,
        diagnostic_context={'context': 'opening' if opening else 'manual'})
    assert result['api_calls'] == len(provider.calls) == 2 * len(plan.chunks) - 1
    assert all(size(messages) <= plan.budget for messages in provider.calls)
    assert result['overview'] == {'point_index': 1}
    assert result['points'][1]['claim'] == PARAGRAPH
    assert result['knowledge_graph']['nodes'][0]['point_indices'] == [1]
    assert result['knowledge_graph']['relations'][0]['point_indices'] == [0]
    assert 'understanding_issues' not in result
    scopes = [json.loads(messages[1]['content'])['full_source_scope'] for messages in provider.calls]
    assert scopes[-1] == (0 if opening else 1)
    assert all(value == 0 for value in scopes[:len(plan.chunks)])


def stream_bytes(value, finish='stop'):
    event = {'choices': [{'delta': {'content': encode(value)}, 'finish_reason': finish}]}
    return ('data: ' + json.dumps(event, ensure_ascii=False) + '\n\ndata: [DONE]\n\n').encode()


@pytest.mark.parametrize('kind,state,error_code,section_code', [
    ('normal', 'completed', None, None),
    ('missing', 'completed', None, 'missing_schema'),
    ('bad_graph', 'completed', None, 'invalid_hierarchy'),
    ('truncated', 'failed', 'output_length', None),
    ('bad_citation', 'failed', 'citation_mismatch', None)])
def test_saved_synthetic_sse_replays_through_production_provider_sqlite_and_get(
        analysis, monkeypatch, tmp_path, kind, state, error_code, section_code):
    module, service, client, ids, *_ = analysis
    config = client.post('/api/settings/analysis', json={'base_url': 'https://example.invalid/v1',
        'model': 'synthetic', 'api_key': 'SYNTHETIC-V112-LOCAL-ONLY', 'allow_text_upload': True}).json()
    source = {**module.lookup(ids[0])['transcript']['segments'][0], 'id': 'seg000001'}
    value = response(source)
    if kind == 'missing':
        value = {key: value[key] for key in ('points', 'uncertainty')}
    elif kind == 'bad_graph':
        value['knowledge_graph']['nodes'][0]['parent_id'] = 'basis'
    elif kind == 'bad_citation':
        value['points'][0]['citations'][0]['quote'] = '这个引文不存在'
    saved_bytes = tmp_path / 'self-authored-response.sse'
    saved_bytes.write_bytes(stream_bytes(value, 'length' if kind == 'truncated' else 'stop'))
    calls = []
    def handle(request):
        calls.append(json.loads(request.content))
        return httpx.Response(200, content=saved_bytes.read_bytes())
    monkeypatch.setattr(service, 'provider_factory', lambda: OpenAICompatibleProvider(
        **service.api_config, transport=httpx.MockTransport(handle)))
    sid = session(client, ids[0])
    preview = client.post(f'/api/jobs/{ids[0]}/chat/sessions/{sid}/preview',
        json={'question': '整理合成资料', 'template_id': 'summary', 'detail_level': 'long'}).json()
    started = submit(client, ids[0], sid, question='整理合成资料', template_id='summary',
        template_version=3, detail_level='long', allow_text_upload=True, consent_mode='configured',
        destination_fingerprint=config['destination_fingerprint'], transcript_digest=preview['transcript_digest'],
        analysis_plan_digest=preview['analysis_plan_digest'])
    assert started.status_code == 200, started.text
    gid = started.json()['generation_id']
    wait(service, gid)
    result = client.get(f'/api/jobs/{ids[0]}/chat/generations/{gid}').json()
    assert result['state'] == state and result.get('error_code') == error_code
    assert len(calls) == 1 and 'max_tokens' not in calls[0]
    assert 'knowledge_graph可省略' not in calls[0]['messages'][0]['content']
    assert json.loads(calls[0]['messages'][1]['content'])['detail_level'] == 'long'
    with service.db() as con:
        stored = json.loads(con.execute('SELECT document FROM chat_turns WHERE id=?', (gid,)).fetchone()[0])
    assert stored['result'] == result['result']
    if kind == 'normal':
        assert result['result']['overview'] == {'point_index': 0}
        assert result['result']['points'][0]['claim'] == PARAGRAPH
        assert result['result']['knowledge_graph']['nodes'] and result['result']['knowledge_graph']['relations']
        assert 'understanding_issues' not in result['result']
    elif section_code:
        assert result['result']['points'] and result['result']['understanding_issues']
        assert {issue['code'] for issue in result['result']['understanding_issues']} == {section_code}
    else:
        assert result['result'] is None and result['partial_result']['draft']['text']
