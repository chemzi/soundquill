from test_analysis import analysis
from test_analysis_workflow import workflow,value,settled

def test_default_opening_only_never_launches_duplicate_full(workflow):
    w,_,identifier,current,calls,_,complete,*_=workflow
    current[0]=value('甲'*1000+'。')
    first=w.ensure_opening(identifier);settled(w,identifier,'opening')
    assert calls==['opening'] and w.load(identifier)['request']['opening_only']
    assert w.ensure_opening(identifier)['workflow_id']==first['workflow_id']
    complete('甲'*1200+'。');w.tick(identifier)
    assert calls==['opening'] and w.read(identifier)['phases']['full']['state']=='skipped'

def test_preanalysis_explicit_false_is_honored(workflow):
    w,_,identifier,_,calls,*_=workflow
    original=w.analysis.configuration
    w.analysis.configuration=lambda:{**original(),'preanalysis':False}
    assert w.ensure_opening(identifier)=={'armed':False} and calls==[]

def test_running_legacy_full_rechecks_budget_at_completion(workflow):
    w,_,identifier,current,calls,payload,complete,*_=workflow
    w.arm(identifier,payload())
    complete('甲'*100001+'。');w.tick(identifier)
    doc=w.read(identifier)
    assert doc['state']=='budget_required' and not doc['phases']['full']['reserved'] and calls==[]
