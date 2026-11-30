import copy,hashlib,json,struct,wave
from pathlib import Path
import pytest
from backend.media_integrity import AudioIntegrityError,choose_policy,validate_recovery_packets,preparation_paths,validate_wave,reusable_preparation,inspect_mp4,inspect_policy,prepare_audio,playback_media
from backend.asr_checkpoint import ChunkStore,encode,file_sha,atomic_json

def fixture():
    audio={'track_id':2,'handler':'soun','mdhd':{'version':0,'timescale':441000,'duration_ticks':2650497024},
           'stts':{'count':678268,'ticks':6945464320,'deltas':[10240]},'edits':[{'duration':6010197,'media_time':0,'rate':1,'fraction':0}]}
    video={'track_id':1,'handler':'vide','mdhd':{'version':0,'timescale':3000,'duration_ticks':47248000},
           'stts':{'count':472480,'ticks':47248000,'deltas':[100]},'edits':[{'duration':15749333,'media_time':0,'rate':1,'fraction':0}]}
    return {'movie':{'version':0,'timescale':1000,'duration_ticks':15749333},'tracks':[video,audio]}, {'streams':[{'index':0,'codec_type':'video','start_time':'0'},{'index':1,'id':'0x2','codec_type':'audio','codec_name':'aac','start_time':'0'}]}

def test_exact_integer_wrap_uses_guarded_recovery_only():
    timing,media=fixture();plan=choose_policy(timing,media)
    assert plan['recovered'] and plan['input_args']==['-ignore_editlist','1']
    assert plan['expected_duration_s']==pytest.approx(15749.352199546485)

def test_legal_nonzero_edit_and_nonzero_start_keep_default():
    timing,media=fixture();audio=timing['tracks'][1];audio['mdhd']['duration_ticks']=audio['stts']['ticks'];audio['mdhd']['version']=1
    audio['edits'][0]['media_time']=10240;media['streams'][1]['start_time']='.02322'
    plan=choose_policy(timing,media);assert not plan['recovered'] and plan['input_args']==[]

@pytest.mark.parametrize('mutation',['nonzero','rate','empty','difference','version','identity','video-trim'])
def test_unsupported_mismatch_stops_instead_of_silent_trim(mutation):
    timing,media=fixture();audio=timing['tracks'][1]
    if mutation=='nonzero':audio['edits'][0]['media_time']=10240
    if mutation=='rate':audio['edits'][0]['rate']=2
    if mutation=='empty':audio['edits'].insert(0,{'duration':100,'media_time':-1,'rate':1,'fraction':0})
    if mutation=='difference':audio['mdhd']['duration_ticks']+=1
    if mutation=='version':audio['mdhd']['version']=1
    if mutation=='identity':media['streams'][1]['id']='0x3'
    if mutation=='video-trim':timing['tracks'][0]['edits'][0]['duration']=100000
    with pytest.raises(AudioIntegrityError):choose_policy(timing,media)

def test_packet_count_and_continuity_must_match(tmp_path):
    path=tmp_path/'packets';strategy={'stream_index':1,'sample_count':2,'sample_delta_ticks':10240,'raw_ticks':20480}
    path.write_text('stream_index=1|pts=0|dts=0|duration=10240|size=20\nstream_index=1|pts=10240|dts=10240|duration=10240|size=21\n')
    assert validate_recovery_packets(path,{'strategy':strategy})['count']==2
    path.write_text(path.read_text().replace('pts=10240','pts=10241'))
    with pytest.raises(AudioIntegrityError):validate_recovery_packets(path,{'strategy':strategy})

def test_streamed_packet_validation_accepts_compact_side_data_and_enforces_final_slack():
    policy={'strategy':{'stream_index':1,'sample_count':2,'sample_delta_ticks':10240,
                        'raw_ticks':20480,'final_duration_slack_ticks':2}}
    first='stream_index=1|pts=0|dts=0|duration=10240|size=20|side_data_type=Skip Samples\n'
    second='stream_index=1|pts=10240|dts=10240|duration=10239|size=21\n'
    assert validate_recovery_packets(iter([first,'\n',second]),policy)=={
        'count':2,'first_pts':0,'last_end_ticks':20479,'payload_bytes':41,'continuous':True}
    with pytest.raises(AudioIntegrityError):
        validate_recovery_packets(iter([first,second.replace('10239','10237')]),policy)

def test_recovered_preparation_streams_both_scans_and_binds_receipt(tmp_path,monkeypatch):
    from backend import media_integrity

    count=12000
    delta=1024
    duration=count*delta/44100
    source=tmp_path/'input.mp4'
    source.write_bytes(b'synthetic media')
    strategy={'mode':'mp4-audio-duration-wrap32-zero-origin-v1','stream_index':1,
              'sample_count':count,'sample_delta_ticks':delta,'raw_ticks':count*delta}
    policy={'strategy':strategy,'recovered':True,'expected_duration_s':duration,
            'input_args':['-ignore_editlist','1']}
    streams=[{'index':0,'codec_type':'video','start_time':'0'},
             {'index':1,'codec_type':'audio','start_time':'0','time_base':'1/44100','duration':str(duration)}]
    monkeypatch.setattr(media_integrity,'inspect_policy',
                        lambda path,media:policy if path==source else {'recovered':False})
    monkeypatch.setattr(media_integrity,'inspect_mp4',
                        lambda path:{'tracks':[{'handler':'soun','stts':{'ticks':count*delta,'deltas':[delta]}}]})
    packet_stages=[]

    def run(command,stage,timeout,*,stdout_consumer=None):
        output=Path(command[-1])
        if '-show_packets' in command:
            assert stdout_consumer is not None
            packet_stages.append(stage)
            rows=(f'stream_index=1|pts={i*delta}|dts={i*delta}|duration={delta}|size=200\n'
                  for i in range(count))
            summary=stdout_consumer(rows)
            (tmp_path/(stage+'.log')).write_text(json.dumps(summary))
            return summary
        if stage=='recovering_media':
            output.write_bytes(b'synthetic recovered media')
        elif stage=='checking_playback':
            output=tmp_path/'checking_playback.log'
            output.write_text(json.dumps({'streams':streams}))
        elif stage=='extracting':
            with wave.open(str(output),'wb') as wav:
                wav.setparams((1,2,16000,0,'NONE',''))
                wav.writeframes(b'\0\0'*round(duration*16000))
        return output

    audio,receipt,current,reused=prepare_audio(tmp_path,source,{'streams':streams},run,str)
    value=json.loads(receipt.read_bytes())
    assert packet_stages==['checking_audio_integrity','checking_playback_integrity']
    for stage in packet_stages:
        assert (tmp_path/(stage+'.log')).stat().st_size<256
    assert value['packet_validation']['playback_packets']=={
        'count':count,'first_pts':0,'last_end_ticks':count*delta,'payload_bytes':200*count,'continuous':True}
    assert value['packet_validation']['payload_bytes']==200*count
    assert value['source_sha256']==file_sha(source)
    assert current['audio_sha256']==value['audio_sha256']==file_sha(audio)
    assert value['playback_sha256']==file_sha(playback_media(tmp_path,'.mp4'))
    bound={key:value[key] for key in ('source_sha256','strategy','audio_sha256','frames')}
    assert value['prepared_identity']==hashlib.sha256(encode(bound)).hexdigest()
    assert not reused and reusable_preparation(audio,receipt,file_sha(source),policy)

def test_strategy_and_output_frames_isolate_audio_and_asr_caches(tmp_path):
    first={'mode':'default-v1'};second={'mode':'recovery-v1'}
    assert preparation_paths(tmp_path,'same',first)!=preparation_paths(tmp_path,'same',second)
    store=ChunkStore(tmp_path,{'audio_sha256':'same','frames':320000,'input_preparation':first});store.save(0,0,320000,16000,[])
    different=ChunkStore(tmp_path,{'audio_sha256':'same','frames':320000,'input_preparation':second})
    assert different.load(0,0,320000,16000) is None
    audio,receipt=preparation_paths(tmp_path,'source',second);audio.parent.mkdir(parents=True)
    with wave.open(str(audio),'wb') as w:w.setparams((1,2,16000,0,'NONE',''));w.writeframes(b'\0\0'*16000)
    fields={'source_sha256':'source','strategy':second,'audio_sha256':file_sha(audio),'frames':16000}
    value={**fields,'prepared_identity':hashlib.sha256(encode(fields)).hexdigest()};atomic_json(receipt,value)
    policy={'strategy':second,'recovered':False,'expected_duration_s':1}
    assert reusable_preparation(audio,receipt,'source',policy)
    value['frames']=32000;atomic_json(receipt,value);assert not reusable_preparation(audio,receipt,'source',policy)
    with pytest.raises(AudioIntegrityError):validate_wave(audio,{**policy,'expected_duration_s':2})

@pytest.mark.parametrize('kind',[b'moof',b'mvex'])
def test_fragmented_uses_default_without_special_recovery(tmp_path,kind):
    def box(kind,data):return struct.pack('>I4s',8+len(data),kind)+data
    content=box(b'moof',b'') if kind==b'moof' else box(b'moov',box(b'trak',box(b'mdia',box(b'mdhd',b'')))+box(b'mvex',b''))
    path=tmp_path/'input.mp4';path.write_bytes(content)
    timing=inspect_mp4(path);assert timing=={'fragmented':True}
    _,media=fixture();policy=choose_policy(timing,media)
    assert not policy['recovered'] and policy['input_args']==[] and policy['expected_duration_s'] is None
    assert policy['strategy']['recovery_check']=='not-applicable-fragmented-v1'

def test_nonfragmented_unknown_duration_sentinel_is_rejected(tmp_path):
    def box(kind,data):return struct.pack('>I4s',8+len(data),kind)+data
    path=tmp_path/'input.mp4'
    mvhd=b'\0'*4+struct.pack('>IIII',0,0,1000,0xffffffff)
    path.write_bytes(box(b'moov',box(b'mvhd',mvhd)))
    with pytest.raises(AudioIntegrityError):inspect_mp4(path)

def test_real_normal_fragmented_mp4_decodes_with_default_demux(tmp_path):
    from backend import media_integrity
    import shutil,subprocess
    ffmpeg,ffprobe=shutil.which('ffmpeg'),shutil.which('ffprobe')
    if not ffmpeg or not ffprobe:pytest.skip('Requires existing FFmpeg installation')
    source=tmp_path/'input.mp4'
    subprocess.run([ffmpeg,'-v','error','-y','-f','lavfi','-i','color=size=64x64:rate=5','-f','lavfi','-i','sine=frequency=440:sample_rate=16000',
                    '-t','1','-c:v','libx264','-pix_fmt','yuv420p','-c:a','aac','-movflags','empty_moov+frag_keyframe+default_base_moof',str(source)],check=True,capture_output=True)
    media=json.loads(subprocess.check_output([ffprobe,'-v','error','-show_streams','-show_format','-of','json',str(source)]))
    policy=inspect_policy(source,media);assert not policy['recovered'] and policy['input_args']==[]
    assert policy['strategy']['policy_code_sha256']==file_sha(media_integrity.__file__)
    commands=[]
    def run(command,stage,timeout):
        commands.append(command);log=tmp_path/(stage+'.log')
        with log.open('wb') as out:subprocess.run(command,stdout=out,stderr=subprocess.STDOUT,check=True,timeout=timeout)
        return log
    audio,receipt,current,reused=prepare_audio(tmp_path,source,media,run,lambda name:shutil.which(name))
    with wave.open(str(audio),'rb') as w:assert w.getnframes()>16000 and w.getframerate()==16000
    assert not reused and all('-ignore_editlist' not in command for command in commands)
    assert playback_media(tmp_path,'.mp4')==source and current['strategy']['recovery_check']=='not-applicable-fragmented-v1'

def test_media_route_only_selects_verified_recovery_namespace(tmp_path):
    original=tmp_path/'input.mp4';original.write_bytes(b'original')
    assert playback_media(tmp_path,'.mp4')==original
    atomic_json(tmp_path/'audio_current.json',{'strategy':{'mode':'mp4-audio-duration-wrap32-zero-origin-v1'},'preparation_id':'../bad'})
    with pytest.raises(AudioIntegrityError):playback_media(tmp_path,'.mp4')
    identity='a'*64;atomic_json(tmp_path/'audio_current.json',{'strategy':{'mode':'mp4-audio-duration-wrap32-zero-origin-v1'},'preparation_id':identity})
    with pytest.raises(AudioIntegrityError):playback_media(tmp_path,'.mp4')
    recovered=tmp_path/'asr-audio'/identity/'recovered.mp4';recovered.parent.mkdir(parents=True);recovered.write_bytes(b'recovered')
    assert playback_media(tmp_path,'.mp4')==recovered
