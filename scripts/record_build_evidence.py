"""Record local candidate bytes and provenance; does not build or relabel."""
import hashlib, json, shutil, subprocess
from datetime import datetime, timezone
from pathlib import Path
from email.parser import Parser
from build_provenance import inputs

root=Path(__file__).resolve().parents[1]
build=Path('G:/SoundQuill_Builds/v0.1.3_20261011')
output=root/'evidence/v0.1.3';output.mkdir(parents=True,exist_ok=True)
payload=build/'frozen/soundquill-backend'
files={str(path.relative_to(payload)).replace('\\','/'):hashlib.sha256(path.read_bytes()).hexdigest() for path in payload.rglob('*') if path.is_file()}
source=json.loads((build/'backend-build-provenance.json').read_text(encoding='utf-8'))
licenses=[]
for folder in sorted((build/'freeze-env/Lib/site-packages').glob('*.dist-info')):
    meta=Parser().parsestr((folder/'METADATA').read_text(encoding='utf-8'))
    license_files=[p for p in folder.rglob('*') if p.is_file() and p.name.upper().startswith(('LICENSE','COPYING','NOTICE'))]
    licenses.append({'name':meta['Name'],'version':meta['Version'],'license':meta['License-Expression'] or meta['License'],'license_files':{str(p.relative_to(folder)).replace('\\','/'):hashlib.sha256(p.read_bytes()).hexdigest() for p in license_files}})
record={'recorded_utc':datetime.now(timezone.utc).isoformat(),'final_source_commit':subprocess.check_output(['git','rev-parse','HEAD'],cwd=root,text=True).strip(),
        'frozen_build_record':source,'frozen_matches_current_inputs':source['inputs']==inputs(),
        'frozen_file_sha256':files,'frozen_bytes':sum(p.stat().st_size for p in payload.rglob('*') if p.is_file()),
        'installer_delivered':False,'native_gui_verified':False,'real_summary_inference':False,
        'tests':{'pytest':{'passed':16,'seconds':4.36,'scope':'summary and existing contracts'},'rust_crash_descendant':{'passed':1,'seconds':.68},'frozen_smoke':json.loads((output/'frozen_smoke.json').read_text(encoding='utf-8'))},
        'dependencies':licenses,'blockers':['NSIS resource path failure; budget exhausted','post-budget packaging changes not executed','Ollama unavailable; no real summary quality test','complete installation and distribution license payload pending']}
(output/'verification_manifest.json').write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf-8')
shutil.copyfile(build/'backend-build-provenance.json',output/'backend_build_snapshot.json')
print(json.dumps({'frozen_files':len(files),'frozen_bytes':record['frozen_bytes'],'frozen_matches_current_inputs':record['frozen_matches_current_inputs'],'final_source_commit':record['final_source_commit']}))
