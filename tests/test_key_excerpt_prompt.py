from backend.reader_contract import prompt

def test_key_excerpt_editorial_contract_is_independent_and_source_grounded():
    source={'revision':'r'}
    unit={'sentences':[{'id':'seg000001:0:12','text':'这个方法只适用于小组。'}]}
    request=prompt('unit_analysis',source,unit)[1]['content']
    rules=next(line for line in request.splitlines() if line.startswith('- excerptSentenceIds'))
    assert '独立选取关键句' in rules and '无合适内容返回空数组' in rules
    assert '否定' in rules and '期限' in rules
    assert '按原句顺序' in rules and '连续句 ID' in rules
    assert '[s1] 这个方法只适用于小组。' in request
