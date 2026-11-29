import json, sqlite3, threading
import httpx, pytest
from backend.analysis import AnalysisService
from backend.analysis_budget import DEFAULTS
from backend.analysis_preferences import migrate_input_budget
from backend.providers import OpenAICompatibleProvider, AnalysisAPIError
from backend.reader_diagnostics import failure_code, failure_message
from test_reader_production import make_service, start, wait
from reader_fixture import FixtureProvider


def test_legacy_migration_preserves_other_settings_and_is_once(tmp_path):
    original={'input_budget_bytes':13000,'max_output_bytes':65540,'model':'synthetic','base_url':'https://example.invalid/v1','auto_start':False}
    db=tmp_path/'soundquill.sqlite3'
    with sqlite3.connect(db) as c:
        c.execute('CREATE TABLE analysis_settings(id INTEGER PRIMARY KEY,document TEXT NOT NULL)')
        c.execute('INSERT INTO analysis_settings VALUES (1,?)',(json.dumps(original),))
    def service():return AnalysisService(lambda:tmp_path,lambda _:None,lambda _:tmp_path,threading.Lock())
    s=service();cfg=s.configuration()
    assert cfg['input_budget_bytes']==1048576
    assert cfg['max_output_bytes']==65540 and cfg['model']=='synthetic' and cfg['auto_start'] is False
    assert not cfg['configured'] and not cfg['text_upload_approved']
    # User deliberately re-enters the old value after upgrade; no API request.
    s.configure(dict(base_url='https://example.invalid/v1',model='synthetic',api_key='synthetic-key',input_budget_bytes=13000,allow_text_upload=False))
    assert service().configuration()['input_budget_bytes']==13000
    with sqlite3.connect(db) as c:d=json.loads(c.execute('SELECT document FROM analysis_settings').fetchone()[0])
    assert 'api_key' not in d and d['input_budget_migration_version']==1

@pytest.mark.parametrize('n',[4096,13001,65536,1048576])
def test_custom_limits_unchanged(n):
    original={'input_budget_bytes':n,'max_output_tokens':1234}
    result=migrate_input_budget(original)
    assert result['input_budget_bytes']==n and result['max_output_tokens']==1234
    assert original=={'input_budget_bytes':n,'max_output_tokens':1234}

def test_new_preferences_default_and_idempotence():
    d=migrate_input_budget({})
    assert 'input_budget_bytes' not in d and migrate_input_budget(d)==d
    assert DEFAULTS['input_budget_bytes']==1048576

@pytest.mark.parametrize('text,limit,success',[('短文测试',13000,True),('合成'*6000,13000,False),('合成'*6000,1048576,True),('合成'*180000,1048576,False)],ids=['short','legacy-exceeded','new-default','new-exceeded'])
def test_exact_byte_limit_and_no_send_on_oversize(text,limit,success):
    calls=[]
    def handler(request):
        calls.append(1)
        return httpx.Response(200,text='data: '+json.dumps({'choices':[{'delta':{'content':'{}'},'finish_reason':'stop'}]})+'\n\ndata: [DONE]\n\n')
    p=OpenAICompatibleProvider('https://example.invalid/v1','synthetic','test-only-key',input_budget_bytes=limit,transport=httpx.MockTransport(handler))
    messages=[{'role':'user','content':text}]
    try:
        if success:assert p.generate(messages,threading.Event())=={} and len(calls)==1
        else:
            with pytest.raises(AnalysisAPIError) as e:p.generate(messages,threading.Event())
            actual=len(json.dumps(messages,ensure_ascii=False,separators=(',',':')).encode('utf-8'))
            assert e.value.actual_input_bytes==actual and not calls
            assert failure_code(e.value)=='input_budget_exceeded'
            msg=failure_message(e.value)
            assert f'{actual:,}' in msg and f'{limit:,}' in msg and '尚未发送' in msg and '不会自动分块' in msg
            assert text not in msg and 'test-only-key' not in msg
    finally:p.close()

def test_reader_persists_actionable_safe_error(tmp_path):
    service,_=make_service(tmp_path)
    class Limited(FixtureProvider):
        def generate(self,messages,cancel):
            e=AnalysisAPIError('sensitive raw exception must not leak','input_budget_exceeded')
            e.actual_input_bytes=17000;e.input_budget_bytes=13000
            raise e
    service.analysis.provider_factory=Limited
    try:
        start(service);doc=wait(service)
        failed=[t for t in doc['tasks'].values() if t['status']=='failed']
        assert failed
        for t in failed:
            assert t['code']=='input_budget_exceeded' and '17,000' in t['message'] and '13,000' in t['message']
            assert 'sensitive' not in t['message']
    finally:service.shutdown()


def test_other_analysis_path_has_safe_preflight_details():
    from backend.workflow_errors import failure_details
    e=AnalysisAPIError('private response','input_budget_exceeded')
    e.actual_input_bytes=149512;e.input_budget_bytes=13000
    d=failure_details(e)
    assert d['error_code']=='input_budget_exceeded' and d['failure_stage']=='request_preflight'
    assert '149,512' in d['error_message'] and '13,000' in d['error_message']
    assert 'private' not in d['error_message']
