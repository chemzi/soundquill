"""Real FFmpeg assets and owned cancellation; no private media or models."""
import json
import os
import shutil
import subprocess
import threading
import time
from pathlib import Path
import pytest
from backend.audio_proxy import AudioProxyService, selected_rate
from backend.asr_checkpoint import file_sha, read_json, atomic_json, ChunkStore
from backend.external_process import spawn
from backend.media_integrity import inspect_policy, prepare_audio

def run(command):
    return subprocess.run(command, check=True, capture_output=True, timeout=30,
                          creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)

@pytest.fixture
def tools():
    if not shutil.which('ffmpeg') or not shutil.which('ffprobe'):
        pytest.skip('Requires existing FFmpeg')
    return shutil.which

def probe(source, tools):
    return json.loads(run([tools('ffprobe'), '-v', 'error', '-show_streams', '-show_format', '-of', 'json', str(source)]).stdout)

def prepare(folder, source, tools):
    media = probe(source, tools)
    def command(args, stage, timeout):
        path = folder / (stage + '.log')
        path.write_bytes(run(args).stdout)
        return path
    audio, receipt, current, reused = prepare_audio(folder, source, media, command, tools)
    return media, audio, receipt, current

def wait(service, folder):
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        value = service.snapshot(folder)
        if value and value['state'] not in ('queued', 'encoding', 'validating', 'cancelling'):
            return value
        time.sleep(.02)
    raise AssertionError('Proxy did not reach a terminal state')

@pytest.mark.parametrize('rate,result', [('319000',319000),('320000',320000),('321000',321000),('N/A',None),(None,None),('0',None),('-1',None),('320000.5',None),(True,None)])
def test_selected_stream_rate_never_uses_video_or_format(rate, result):
    assert selected_rate({'format':{'bit_rate':'12000000'}, 'streams':[{'index':0,'codec_type':'video','bit_rate':'12000000'},
        {'index':2,'codec_type':'audio','bit_rate':rate},{'index':3,'codec_type':'audio','bit_rate':'900000'}]}) == (2,result)

def test_low_unknown_and_exact_boundary_do_not_spawn(tmp_path):
    def forbidden(*args, **kwargs):
        raise AssertionError('Reusable or unknown audio must not spawn')
    service = AudioProxyService(forbidden, launcher=forbidden)
    try:
        for rate, state in [('319000','reused'),('320000','reused'),('N/A','unknown')]:
            value = service.start(tmp_path,tmp_path/'missing',{'streams':[{'index':2,'codec_type':'audio','bit_rate':rate}]},
                                  {'strategy':{'stream_index':2}},tmp_path/'missing')
            assert value['state'] == state and value['asr_input_unchanged']
    finally:
        service.shutdown()

def test_real_high_proxy_decode_cache_and_asr_artifacts_unchanged(tmp_path, tools):
    source=tmp_path/'input.wav'
    run([tools('ffmpeg'),'-v','error','-nostdin','-y','-f','lavfi','-i','sine=frequency=440:sample_rate=48000',
         '-t','3','-ac','2','-c:a','pcm_s16le',str(source)])
    media,audio,receipt,current=prepare(tmp_path,source,tools)
    assert selected_rate(media)[1] > 320000
    store=ChunkStore(tmp_path,{'audio_sha256':file_sha(audio),'frames':current['frames'],'input_preparation':current['strategy']})
    store.save(0,0,current['frames'],16000,[])
    protected=[source,audio,receipt,tmp_path/'audio_current.json'] + list((tmp_path/'asr-checkpoints').rglob('*.json'))
    before={str(p):file_sha(p) for p in protected}
    service=AudioProxyService(tools)
    try:
        service.start(tmp_path,source,media,current,source)
        ready=wait(service,tmp_path)
        assert ready['state']=='ready' and 0 < ready['verified_bit_rate'] <= 320000 and not ready['cache_reused']
        root=tmp_path/'audio-proxy'/ready['identity']; saved=read_json(root/'receipt.json')
        assert saved['complete_decode_verified'] and saved['binding']['mapped_stream_index']==0
        output=root/saved['output_file']; actual=probe(output,tools)
        assert len(actual['streams'])==1 and actual['streams'][0]['codec_name']=='aac'
        assert file_sha(output)==saved['output_sha256']
        service.start(tmp_path,source,media,current,source)
        assert wait(service,tmp_path)['cache_reused']
        assert before=={str(p):file_sha(p) for p in protected}
    finally:
        service.shutdown()
    restarted=AudioProxyService(tools)
    assert restarted.snapshot(tmp_path)['state']=='unverified'
    try:
        restarted.start(tmp_path,source,media,current,source)
        assert wait(restarted,tmp_path)['cache_reused']
        output.write_bytes(b'tampered cache')
        restarted.start(tmp_path,source,media,current,source)
        assert wait(restarted,tmp_path)['state']=='ready' and not restarted.snapshot(tmp_path)['cache_reused']
    finally:
        restarted.shutdown()

def test_real_multi_track_decision_binds_first_audio_not_total(tmp_path, tools):
    source=tmp_path/'input.mkv'
    run([tools('ffmpeg'),'-v','error','-y','-f','lavfi','-i','color=size=64x64:rate=5',
         '-f','lavfi','-i','sine=frequency=330:sample_rate=48000','-f','lavfi','-i','sine=frequency=660:sample_rate=48000',
         '-t','1','-map','0:0','-map','1:0','-map','2:0','-c:v','libx264','-c:a:0','aac','-b:a:0','128k',
         '-c:a:1','pcm_s16le',str(source)])
    actual=probe(source,tools); index,rate=selected_rate(actual)
    assert index==1 and rate is None  # Real Matroska lacks stream bit_rate; do not use tags/format estimates.
    service=AudioProxyService(tools)
    try:
        value=service.start(tmp_path,source,actual,{'strategy':{'stream_index':1}},source)
        assert value['state']=='unknown'
    finally:
        service.shutdown()

def test_real_owned_ffmpeg_cancel_restart_keeps_source_and_checkpoint(tmp_path, tools):
    source=tmp_path/'input.wav'
    run([tools('ffmpeg'),'-v','error','-y','-f','lavfi','-i','sine=sample_rate=48000','-t','2','-c:a','pcm_s16le',str(source)])
    media,audio,receipt,current=prepare(tmp_path,source,tools)
    checkpoint=tmp_path/'existing-checkpoint.json'; atomic_json(checkpoint,{'completed_chunks':2,'preserved':True})
    before={str(p):file_sha(p) for p in [source,audio,receipt,checkpoint]}
    owned=[]
    def realtime(command,**options):
        if Path(command[0]).stem=='ffmpeg' and '-c:a' in command:
            command=list(command); command.insert(command.index('-i'),'-re')
        child=spawn(command,**options); owned.append(child); return child
    service=AudioProxyService(tools,launcher=realtime)
    try:
        service.start(tmp_path,source,media,current,source)
        deadline=time.monotonic()+5
        while not owned and time.monotonic()<deadline:time.sleep(.01)
        assert owned and owned[0].poll() is None
        service.cancel(tmp_path)
        assert wait(service,tmp_path)['state']=='cancelled' and owned[0].poll() is not None
        assert not list((tmp_path/'audio-proxy').rglob('receipt.json'))
        service.start(tmp_path,source,media,current,source)
        assert wait(service,tmp_path)['state']=='ready'
        assert before=={str(p):file_sha(p) for p in [source,audio,receipt,checkpoint]}
        assert all(child.poll() is not None for child in owned)
    finally:
        service.shutdown()

def test_cancelled_queued_work_and_restart_marker_never_ready(tmp_path, tools):
    service=AudioProxyService(tools); service.slot.acquire()
    current={'strategy':{'stream_index':0}}
    try:
        service.start(tmp_path,tmp_path/'missing',{'streams':[{'index':0,'codec_type':'audio','bit_rate':'500000'}]},current,tmp_path/'missing')
        service.cancel(tmp_path)
        assert wait(service,tmp_path)['state']=='cancelled'
    finally:
        service.slot.release();service.shutdown()
    atomic_json(tmp_path/'audio_proxy.json',{'state':'encoding','generation':'old'})
    assert AudioProxyService(tools).snapshot(tmp_path)['state']=='interrupted'

@pytest.mark.parametrize('field,value',[('output_file',123),('duration_s','broken'),('duration_s',10**400)])
def test_malformed_receipt_is_miss_and_preserves_old_asset(tmp_path,tools,field,value):
    source=tmp_path/'input.wav'
    run([tools('ffmpeg'),'-v','error','-y','-f','lavfi','-i','sine=sample_rate=48000','-t','1','-c:a','pcm_s16le',str(source)])
    media,audio,receipt,current=prepare(tmp_path,source,tools);service=AudioProxyService(tools)
    try:
        service.start(tmp_path,source,media,current,source);ready=wait(service,tmp_path);assert ready['state']=='ready'
        path=tmp_path/'audio-proxy'/ready['identity']/'receipt.json';old=read_json(path)
        output=path.parent/old['output_file'];sha=file_sha(output)
        old[field]=value;atomic_json(path,old)
        service.start(tmp_path,source,media,current,source)
        ready=wait(service,tmp_path);assert ready['state']=='ready' and not ready['cache_reused']
        assert file_sha(output)==sha
    finally:service.shutdown()

def test_actual_old_generation_replace_then_shutdown_reaps_every_process(tmp_path,tools):
    source=tmp_path/'input.wav'
    run([tools('ffmpeg'),'-v','error','-y','-f','lavfi','-i','sine=sample_rate=48000','-t','3','-c:a','pcm_s16le',str(source)])
    media,audio,receipt,current=prepare(tmp_path,source,tools);owned=[]
    def realtime(command,**options):
        if '-c:a' in command:command=list(command);command.insert(command.index('-i'),'-re')
        child=spawn(command,**options);owned.append(child);return child
    service=AudioProxyService(tools,launcher=realtime)
    service.start(tmp_path,source,media,current,source)
    deadline=time.monotonic()+5
    while not owned and time.monotonic()<deadline:time.sleep(.01)
    assert owned and owned[0].poll() is None
    service.start(tmp_path,source,media,current,source)
    service.shutdown()
    assert all(child.poll() is not None for child in owned) and not service.live
    assert not list((tmp_path/'audio-proxy').rglob('receipt.json'))
