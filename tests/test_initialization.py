import json,sys
from pathlib import Path
import pytest
from backend.initialization import initialize_default,validated_config,RuntimeSetupError
def environment(tmp_path):
    model=tmp_path/'model';model.mkdir();code=tmp_path/'code';code.mkdir()
    return {'asr_python':sys.executable,'nano_model':str(model),'nano_code':str(code)}
def test_first_start_reuses_paths_and_persists_without_unrelated_settings(tmp_path):
    source=tmp_path/'old.json';value=environment(tmp_path);value['api_key']='synthetic-test-marker';source.write_text(json.dumps(value))
    original=source.read_bytes();target=tmp_path/'new/runtime.json'
    result=initialize_default(target,[source]);assert result['nano_model']==value['nano_model']
    assert 'api_key' not in result and 'synthetic-test-marker' not in target.read_text()
    assert source.read_bytes()==original
    saved=target.read_bytes();assert initialize_default(target,[])==result and target.read_bytes()==saved
def test_valid_existing_config_preserved_byte_for_byte(tmp_path):
    target=tmp_path/'runtime.json';target.write_text(json.dumps(environment(tmp_path),indent=3));before=target.read_bytes()
    assert initialize_default(target,[])['asr_python']==sys.executable and target.read_bytes()==before
@pytest.mark.parametrize('bad',['not-json',json.dumps({'asr_python':'missing'}),json.dumps([])])
def test_invalid_existing_never_silently_replaced(tmp_path,bad):
    target=tmp_path/'runtime.json';target.write_text(bad);source=tmp_path/'hints.json';source.write_text(json.dumps(environment(tmp_path)))
    with pytest.raises(RuntimeSetupError,match='原'):initialize_default(target,[source])
    assert target.read_text()==bad
def test_absent_environment_is_actionable_and_does_not_create_false_config(tmp_path):
    target=tmp_path/'new/runtime.json'
    with pytest.raises(RuntimeSetupError,match='不会自动下载'):initialize_default(target,[])
    assert not target.exists()
def test_invalid_hint_skipped_and_specific_missing_field_reported(tmp_path):
    bad=tmp_path/'bad.json';bad.write_text('{}');good=tmp_path/'good.json';value=environment(tmp_path);good.write_text(json.dumps(value))
    assert initialize_default(tmp_path/'new.json',[bad,good])==value
    value['nano_model']='synthetic-missing-model';bad.write_text(json.dumps(value))
    with pytest.raises(RuntimeSetupError,match='中文转写模型'):validated_config(bad)
