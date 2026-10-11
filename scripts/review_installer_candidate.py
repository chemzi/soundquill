"""Review one already-built/extracted NSIS candidate; never rebuild/relabel."""
import hashlib,json,subprocess
from datetime import datetime,timezone
from pathlib import Path
from build_provenance import ROOT,inputs,tree_hashes

build=Path('G:/SoundQuill_Builds/v0.1.3_20261011')
output=ROOT/'evidence/v0.1.3/retry';output.mkdir(parents=True,exist_ok=True)
desktop=json.loads((build/'desktop-build-provenance.json').read_text())
backend=json.loads((build/'backend-build-provenance.json').read_text())
assert desktop['build_git_revision']==backend['build_git_revision']
allowed_generated={'src-tauri/gen/schemas/acl-manifests.json','src-tauri/gen/schemas/capabilities.json','src-tauri/gen/schemas/desktop-schema.json','src-tauri/gen/schemas/windows-schema.json'}
asset_changes=[]
for index,(name,old) in enumerate(zip(('installer-source','third-party-notices','frozen/soundquill-backend','sidecar'),desktop['asset_inputs']['directories'])):
    new=tree_hashes(build/name);added=set(new)-set(old)
    assert not set(old)-set(new),(name,'removed')
    assert all(old[k]==new[k] for k in old),(name,'changed')
    assert added<=allowed_generated if index==0 else not added,(name,'unexpected additions')
    asset_changes.append({'asset':name,'generated_additions':sorted(added)})
override=build/'tauri-installer.json'
assert hashlib.sha256(override.read_bytes()).hexdigest()==desktop['asset_inputs']['files'][0]
assert tree_hashes(build/'frozen/soundquill-backend')==backend['payload_sha256']
current=inputs();changes=sorted(k for k in desktop['inputs'] if current.get(k)!=desktop['inputs'][k])
assert set(changes)<={'scripts/build_provenance.py','packaging/build-installer.ps1'},changes
assert set(current)==set(desktop['inputs'])
extracted=build/'解包 听见'
for relative,digest in backend['payload_sha256'].items():
    assert hashlib.sha256((extracted/relative).read_bytes()).hexdigest()==digest,relative
notice_hashes=tree_hashes(extracted/'third-party-notices')
assert notice_hashes==desktop['asset_inputs']['directories'][1]
assert tree_hashes(extracted/'_internal/dist')==tree_hashes(ROOT/'dist')
exe=build/'tauri-target/debug/soundquill.exe'
original=exe.read_bytes();bundled=(extracted/'soundquill.exe').read_bytes()
# Tauri stamps the bundled copy as NSIS and restores the target executable.
# Permit this one documented marker replacement, never arbitrary byte drift.
unknown=b'__TAURI_BUNDLE_TYPE_VAR_UNK';nsis=b'__TAURI_BUNDLE_TYPE_VAR_NSS'
assert original.count(unknown)==1
assert original.replace(unknown,nsis,1)==bundled
installer=build/'tauri-target/debug/bundle/nsis/SoundQuill_0.1.3_x64-setup.exe'
record={'reviewed_utc':datetime.now(timezone.utc).isoformat(),'build_revision':desktop['build_git_revision'],
 'reviewed_against_revision':subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip(),
 'original_automated_finish':'rejected four generated schema additions; original record preserved',
 'asset_changes':asset_changes,'post_build_tool_changes':changes,'runtime_inputs_match':True,
 'extracted_payload_matches':True,'extracted_frontend_matches':True,'extracted_notices_match':True,
 'installer_bytes':installer.stat().st_size,'installer_sha256':hashlib.sha256(installer.read_bytes()).hexdigest(),
 'desktop_exe_sha256':hashlib.sha256(exe.read_bytes()).hexdigest(),'backend_exe_sha256':backend['exe_sha256'],
 'bundled_desktop_exe_sha256':hashlib.sha256(bundled).hexdigest(),'bundle_stamp':'only UNK to NSS, exactly 3 bytes',
 'backend_payload_file_count':len(backend['payload_sha256']),'bundled_notices_file_count':len(notice_hashes),
 'installed':False,'native_window_verified':False,'real_summary_inference':False,
 'review_tool_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}
(output/'installer_artifact_review.json').write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps({k:record[k] for k in ('build_revision','installer_bytes','installer_sha256','runtime_inputs_match','extracted_payload_matches')}))
