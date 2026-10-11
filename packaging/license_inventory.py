"""Collect public dependency notices from this project's isolated caches."""
import argparse,json,shutil,subprocess,sys
from pathlib import Path
from email.parser import Parser
try:
    import tomllib
except ImportError:
    import tomli as tomllib

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--build-root',required=True);args=parser.parse_args()
    root=Path(__file__).resolve().parents[1];build=Path(args.build_root)
    out=build/'third-party-notices';out.mkdir(exist_ok=True)
    items=[]
    def collect(name,version,expression,folder):
        destination=out/'licenses'/(name+'-'+version);destination.mkdir(parents=True,exist_ok=True)
        copied=[]
        for source in folder.rglob('*'):
            if source.is_file() and source.name.upper().startswith(('LICENSE','COPYING','NOTICE')):
                # Cache source folders contain only downloaded public packages.
                relative=source.relative_to(folder);target=destination/relative
                target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(source,target)
                copied.append(str(target.relative_to(out)).replace('\\','/'))
        items.append({'name':name,'version':version,'license':expression,'notice_files':copied})
    for folder in sorted((build/'freeze-env/Lib/site-packages').glob('*.dist-info')):
        meta=Parser().parsestr((folder/'METADATA').read_text(encoding='utf-8'))
        collect(meta['Name'],meta['Version'],meta['License-Expression'] or meta['License'] or 'CHECK METADATA',folder)
    cargo=json.loads(subprocess.check_output(['cargo','metadata','--locked','--offline','--filter-platform','x86_64-pc-windows-msvc','--format-version','1','--manifest-path',str(root/'src-tauri/Cargo.toml')],text=True,encoding='utf-8'))
    for package in cargo['packages']:
        if package.get('source'):
            collect(package['name'],package['version'],package.get('license') or 'CHECK LICENSE',Path(package['manifest_path']).parent)
    for module in ('react','react-dom','@tauri-apps/api'):
        folder=root/'node_modules'/module
        info=json.loads((folder/'package.json').read_text(encoding='utf-8'))
        collect(info['name'].replace('/','-').replace('@',''),info['version'],info.get('license','CHECK LICENSE'),folder)
    python_license=Path(sys.base_prefix)/'LICENSE.txt'
    if python_license.exists():
        destination=out/'licenses/Python-3.10.7';destination.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(python_license,destination/'LICENSE.txt')
        items.append({'name':'Python','version':'3.10.7','license':'PSF and bundled third-party notices','notice_files':['licenses/Python-3.10.7/LICENSE.txt']})
    (out/'inventory.json').write_text(json.dumps(items,ensure_ascii=False,indent=2),encoding='utf-8')
    text='SoundQuill third-party notices. Internal testing candidate; application distribution license not selected.\nASR, ffmpeg, Ollama and model weights are external and are not bundled.\nPyInstaller GPL-2.0-or-later with executable exception; hooks runtime Apache-2.0.\nInventory includes build and optional dependencies conservatively; it is not an exact runtime SBOM.\n\n'
    text+='\n'.join(f"{x['name']} {x['version']}: {x['license']} ({len(x['notice_files'])} notice files)" for x in items)
    (out/'THIRD_PARTY_NOTICES.txt').write_text(text,encoding='utf-8')
    print(json.dumps({'inventory_components':len(items),'missing_notice_files':sum(not x['notice_files'] for x in items)}))

if __name__=='__main__':main()
