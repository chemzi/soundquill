import json
from backend.reader_contract import prompt

def test_key_excerpt_editorial_contract_is_independent_and_source_grounded():
    source={'revision':'r'}
    unit={'id':'u','topicId':'t','speakerId':None,'sentences':[{'id':'s1','text':'这个方法只适用于小组。'}]}
    skeleton={'revision':'sk','conditionIds':['s1'],'claims':[]}
    request=json.loads(prompt('bundle',source,unit,skeleton)[1]['content'])
    rules=request['editorialTargets']['keyExcerpts']
    assert '不是导图要点' in rules['purpose']
    assert '无合适内容返回空数组' in rules['selection']
    assert '否定' in rules['context'] and '期限' in rules['context']
    assert '按source句表顺序' in rules['ordering']
    assert request['source']['sentences']==unit['sentences']
    assert request['contract']['conditionIds']==['s1']
