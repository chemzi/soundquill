"""Capture build inputs before compilation; never relabel old binaries as HEAD."""
import argparse,hashlib,json,subprocess
from datetime import datetime,timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]

def inputs(root=ROOT):
    files=[]
    for folder in ('backend','src','dist','src-tauri/src','src-tauri/icons','packaging'):
        files.extend(path for path in (root/folder).rglob('*') if path.is_file() and 'staging' not in path.parts and '__pycache__' not in path.parts)
    files.extend(root/name for name in ('package.json','package-lock.json','requirements-api.lock','requirements-freeze.lock','scripts/build_provenance.py','src-tauri/build.rs','src-tauri/Cargo.toml','src-tauri/Cargo.lock','src-tauri/tauri.conf.json'))
    hashes={str(path.relative_to(root)).replace('\\','/'):hashlib.sha256(path.read_bytes()).hexdigest() for path in sorted(set(files))}
    return hashes

def verify(marker,exe,root=ROOT):
    if marker.get('phase')!='built' or marker.get('inputs')!=inputs(root):
        raise ValueError('构建来源缺失或当前源码不同，拒绝把旧EXE标为新提交。')
    if marker.get('exe_sha256')!=hashlib.sha256(Path(exe).read_bytes()).hexdigest():
        raise ValueError('EXE与构建记录不同，拒绝发布。')
    return True

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('action',choices=['begin','finish','verify'])
    parser.add_argument('--marker',required=True);parser.add_argument('--exe',required=True)
    args=parser.parse_args();marker=Path(args.marker)
    revision=subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip()
    if args.action=='begin':
        data={'phase':'building','build_git_revision':revision,'inputs':inputs(),'began_utc':datetime.now(timezone.utc).isoformat()}
        marker.parent.mkdir(parents=True,exist_ok=True)
    else:
        data=json.loads(marker.read_text(encoding='utf-8'))
        if args.action=='finish':
            if data['inputs']!=inputs():raise ValueError('构建期间源码改变，拒绝发布。')
            data.update(phase='built',exe_sha256=hashlib.sha256(Path(args.exe).read_bytes()).hexdigest(),
                        finished_utc=datetime.now(timezone.utc).isoformat())
        else:
            verify(data,args.exe)
            data['validated_against_revision']=revision
    marker.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'phase':data['phase'],'build_git_revision':data['build_git_revision'],'validated_against_revision':data.get('validated_against_revision')}))

if __name__=='__main__':main()
