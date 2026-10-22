"""Controlled frozen-runtime check, no inference or user media."""
import argparse,json, os, pathlib, subprocess, tempfile, urllib.request, shutil

root=pathlib.Path(__file__).resolve().parents[1]
parser=argparse.ArgumentParser();parser.add_argument('--payload',default='G:/SoundQuill_Builds/v0.1.3_20261011/frozen/soundquill-backend');parser.add_argument('--output',default='frozen_smoke.json');args=parser.parse_args()
build=pathlib.Path(args.payload)
report={'test':'frozen Chinese path and relocated payload','inference':False}
with tempfile.TemporaryDirectory(prefix='SoundQuill-') as temp:
    home=pathlib.Path(temp)/'听见 用户数据'; home.mkdir()
    local=pathlib.Path(temp)/'听见 安装位置'; shutil.copytree(build,local)
    config={'asr_python':__import__('sys').executable,'nano_model':str(home),'nano_code':str(home)}
    (home/'runtime.json').write_text(json.dumps(config),encoding='utf-8')
    env=os.environ.copy(); env['SOUNDQUILL_APP_HOME']=str(home)
    env.pop('SOUNDQUILL_CONFIG_PATH',None); env.pop('SOUNDQUILL_DATA_DIR',None)
    process=subprocess.Popen([str(local/'soundquill-backend.exe'),'--port','0'],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,env=env,cwd=temp,text=True,encoding='utf-8')
    try:
        process.stdin.write('start\n'); process.stdin.flush()
        event=json.loads(process.stdout.readline()); assert event['event']=='ready',event
        with urllib.request.urlopen(event['url']+'/api/health',timeout=5) as response: health=json.load(response)
        assert health['version']==json.loads((root/'package.json').read_text(encoding='utf-8'))['version'],health
        assert (home/'data/soundquill.sqlite3').exists()
        assert not (local/'_internal/data').exists()
        assert (local/'_internal/workers/asr_worker.py').exists()
        process.stdin.write('shutdown\n');process.stdin.flush();assert process.wait(timeout=25)==0
        report.update(passed=True,version=health['version'],user_data_outside_install=True,relocated=True,shutdown=True)
    finally:
        if process.poll() is None: process.kill();process.wait(timeout=5)
folder=root/'evidence/v0.1.3';folder.mkdir(parents=True,exist_ok=True)
(folder/args.output).write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(report,ensure_ascii=False))
