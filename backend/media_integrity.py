"""Bounded MP4 timing checks; recover only the proven zero-origin duration wrap."""
import hashlib,json,struct,wave
from os import PathLike
from pathlib import Path
from .asr_checkpoint import atomic_json,encode,file_sha,read_json

class AudioIntegrityError(ValueError):pass
LIMIT=32*1024*1024

def inspect_mp4(path):
    tracks=[];movie=None;visited=0;read_bytes=0
    with Path(path).open('rb') as stream:
        def boxes(begin,end,depth=0):
            nonlocal visited
            if depth>8:raise AudioIntegrityError('媒体结构过深，完整性未确认。')
            pos=begin
            while pos+8<=end:
                visited+=1
                if visited>100000:raise AudioIntegrityError('媒体结构超过完整性保护上限。')
                stream.seek(pos);header=stream.read(8)
                if len(header)!=8:raise AudioIntegrityError('媒体结构不完整。')
                size,kind=struct.unpack('>I4s',header);head=8
                if size==1:
                    data=stream.read(8)
                    if len(data)!=8:raise AudioIntegrityError('媒体结构不完整。')
                    size=struct.unpack('>Q',data)[0];head=16
                if size==0:size=end-pos
                if size<head or pos+size>end:raise AudioIntegrityError('媒体结构越界，完整性未确认。')
                yield kind,pos+head,pos+size
                pos+=size
        def data(start,end):
            nonlocal read_bytes
            read_bytes+=end-start
            if read_bytes>LIMIT:raise AudioIntegrityError('媒体时间轴元数据超过保护上限。')
            stream.seek(start);value=stream.read(end-start)
            if len(value)!=end-start:raise AudioIntegrityError('媒体时间轴元数据不完整。')
            return value
        def duration(value):
            if value[0]==0:scale,ticks=struct.unpack_from('>II',value,12)
            elif value[0]==1:scale=struct.unpack_from('>I',value,20)[0];ticks=struct.unpack_from('>Q',value,24)[0]
            else:raise AudioIntegrityError('媒体时间轴版本不支持。')
            if not scale or ticks in (0xffffffff,0xffffffffffffffff):raise AudioIntegrityError('媒体时间基或时长哨兵无效。')
            return {'version':value[0],'timescale':scale,'duration_ticks':ticks}
        def track_boxes(begin,end,track,depth):
            for kind,start,stop in boxes(begin,end,depth):
                if kind in (b'mdia',b'minf',b'stbl',b'edts'):track_boxes(start,stop,track,depth+1)
                elif kind in (b'tkhd',b'mdhd',b'hdlr',b'elst',b'stts'):
                    value=data(start,stop)
                    if kind==b'mdhd':track['mdhd']=duration(value)
                    elif kind==b'tkhd':track['track_id']=struct.unpack_from('>I',value,12 if value[0]==0 else 20)[0]
                    elif kind==b'hdlr':track['handler']=value[8:12].decode('ascii')
                    elif kind==b'elst':
                        count=struct.unpack_from('>I',value,4)[0];offset=8;edits=[]
                        if count>10000:raise AudioIntegrityError('媒体编辑列表超过保护上限。')
                        for _ in range(count):
                            if value[0]==0:d,m,r,f=struct.unpack_from('>Iihh',value,offset);offset+=12
                            elif value[0]==1:d,m,r,f=struct.unpack_from('>Qqhh',value,offset);offset+=20
                            else:raise AudioIntegrityError('媒体编辑列表版本不支持。')
                            edits.append({'duration':d,'media_time':m,'rate':r,'fraction':f})
                        track['edits']=edits
                    else:
                        count=struct.unpack_from('>I',value,4)[0]
                        if count>1000000 or len(value)!=8+count*8:raise AudioIntegrityError('媒体样本时间表不完整。')
                        entries=[struct.unpack_from('>II',value,8+i*8) for i in range(count)]
                        if not entries or any(not a or not b for a,b in entries):raise AudioIntegrityError('媒体样本时间表无效。')
                        track['stts']={'count':sum(a for a,b in entries),'ticks':sum(a*b for a,b in entries),'deltas':sorted({b for a,b in entries})}
        try:
            root=list(boxes(0,Path(path).stat().st_size))
            if any(kind==b'moof' for kind,a,b in root):return {'fragmented':True}
            moovs=[(a,b) for kind,a,b in root if kind==b'moov']
            if len(moovs)!=1:raise AudioIntegrityError('媒体时间轴缺失或重复，完整性未确认。')
            children=list(boxes(*moovs[0]))
            if any(kind==b'mvex' for kind,a,b in children):return {'fragmented':True}
            for kind,start,end in children:
                if kind==b'mvhd':movie=duration(data(start,end))
                elif kind==b'trak':track={};track_boxes(start,end,track,1);tracks.append(track)
            if not movie:raise AudioIntegrityError('媒体时间轴缺失，完整性未确认。')
        except (struct.error,IndexError,UnicodeError) as error:raise AudioIntegrityError('媒体时间轴元数据损坏。') from error
    return {'movie':movie,'tracks':tracks}

def choose_policy(timing,media):
    audios=[s for s in media.get('streams',[]) if s.get('codec_type')=='audio']
    if not audios:raise AudioIntegrityError('该文件没有音轨。')
    selected=audios[0]
    base={'mode':'ffmpeg-default-v1','policy_version':1,'stream_index':selected['index']}
    if timing is not None and timing.get('fragmented'):
        base['recovery_check']='not-applicable-fragmented-v1'
        return {'strategy':base,'input_args':[],'expected_duration_s':None,'recovered':False}
    if timing is None:return {'strategy':base,'input_args':[],'expected_duration_s':None,'recovered':False}
    tracks=[t for t in timing['tracks'] if t.get('handler')=='soun']
    explicit_id=True
    try:track_id=int(str(selected['id']),0)
    except (ValueError,KeyError):
        explicit_id=False
        if len(tracks)!=1:raise AudioIntegrityError('音轨身份无法与媒体时间表绑定。')
        track_id=tracks[0].get('track_id')
    matching=[t for t in tracks if t.get('track_id')==track_id]
    if len(matching)!=1:raise AudioIntegrityError('音轨身份与媒体时间表不一致。')
    track=matching[0]
    if 'mdhd' not in track or 'stts' not in track:raise AudioIntegrityError('音轨完整时间表缺失。')
    mdhd,stts=track['mdhd'],track['stts'];scale=mdhd['timescale'];difference=stts['ticks']-mdhd['duration_ticks']
    if difference==0:
        base.update(track_id=track_id,timing_sha256=hashlib.sha256(encode(track)).hexdigest())
        return {'strategy':base,'input_args':[],'expected_duration_s':None,'recovered':False}
    edits=track.get('edits',[]);videos=[s for s in media['streams'] if s.get('codec_type')=='video']
    video_tracks=[t for t in timing['tracks'] if t.get('handler')=='vide']
    raw_duration=stts['ticks']/scale;movie_scale=timing['movie']['timescale']
    zero=lambda stream:abs(float(stream.get('start_time','nan')))<1e-6
    def zero_edit(t):
        items=t.get('edits',[])
        return len(items)==1 and items[0]['media_time']==0 and items[0]['rate']==1 and items[0]['fraction']==0
    valid=(explicit_id and mdhd['version']==0 and difference==2**32 and len(audios)==len(tracks)==1 and len(videos)==len(video_tracks)==1
           and selected.get('codec_name')=='aac' and zero(selected) and zero(videos[0]) and zero_edit(track) and zero_edit(video_tracks[0])
           and len(stts['deltas'])==1 and abs(edits[0]['duration']/movie_scale-mdhd['duration_ticks']/scale)<.002
           and abs(raw_duration-timing['movie']['duration_ticks']/movie_scale)<.1
           and abs(raw_duration-video_tracks[0].get('stts',{}).get('ticks',0)/video_tracks[0].get('mdhd',{}).get('timescale',1))<.1
           and abs(raw_duration-video_tracks[0]['edits'][0]['duration']/movie_scale)<.1
           and video_tracks[0].get('mdhd',{}).get('duration_ticks')==video_tracks[0].get('stts',{}).get('ticks'))
    if not valid:raise AudioIntegrityError('音轨时长与完整样本时间表不一致，恢复模式未确认；已停止，避免静默截断。')
    strategy={'mode':'mp4-audio-duration-wrap32-zero-origin-v1','policy_version':1,'stream_index':selected['index'],
              'track_id':track_id,'timing_sha256':hashlib.sha256(encode(timing)).hexdigest(),'timescale':scale,
              'raw_ticks':stts['ticks'],'sample_count':stts['count'],'sample_delta_ticks':stts['deltas'][0]}
    return {'strategy':strategy,'input_args':['-ignore_editlist','1'],'expected_duration_s':raw_duration,'recovered':True}

def inspect_policy(path,media):
    names=media.get('format',{}).get('format_name','').split(',')
    timing=inspect_mp4(path) if any(name in ('mov','mp4','m4a','3gp','3g2','mj2') for name in names) else None
    result=choose_policy(timing,media)
    result['strategy']['policy_code_sha256']=file_sha(__file__)
    return result

def validate_recovery_packets(source,policy):
    """Validate compact ffprobe packet records as they arrive."""
    if isinstance(source,(str,PathLike)):
        with Path(source).open(encoding='utf-8') as lines:
            return validate_recovery_packets(lines,policy)
    strategy=policy['strategy'];count=0;first=None;previous_end=None;last_end=None;payload=0
    for line in source:
        fields=dict(item.split('=',1) for item in line.strip().split('|') if '=' in item)
        if 'stream_index' not in fields:continue
        try:index,pts,dts,duration,size=[int(fields[k]) for k in ('stream_index','pts','dts','duration','size')]
        except (KeyError,ValueError):raise AudioIntegrityError('恢复音轨的包时间戳不完整，未开始转写。') from None
        final_slack=strategy.get('final_duration_slack_ticks',0) if count+1==strategy['sample_count'] else 0
        if index!=strategy['stream_index'] or pts!=dts or abs(duration-strategy['sample_delta_ticks'])>final_slack or size<=0:
            raise AudioIntegrityError('恢复音轨包身份或时间步长不一致，未开始转写。')
        if first is None:first=pts
        if previous_end is not None and pts!=previous_end:raise AudioIntegrityError('恢复音轨存在时间轴间隙或重排，未开始转写。')
        previous_end=last_end=pts+duration;count+=1;payload+=size
        if count>strategy['sample_count']:raise AudioIntegrityError('恢复音轨包数量超过样本表。')
    if first!=0 or count!=strategy['sample_count'] or abs((last_end or 0)-strategy['raw_ticks'])>strategy.get('final_duration_slack_ticks',0):
        raise AudioIntegrityError('恢复音轨首尾或包数量不完整，未开始转写。')
    return {'count':count,'first_pts':first,'last_end_ticks':last_end,'payload_bytes':payload,'continuous':True}

def preparation_paths(folder,source_sha,strategy):
    identity=hashlib.sha256(encode({'source_sha256':source_sha,'strategy':strategy})).hexdigest()
    root=Path(folder)/'asr-audio'/identity
    return root/'audio.wav',root/'receipt.json'

def validate_wave(path,policy):
    with wave.open(str(path),'rb') as source:
        if (source.getframerate(),source.getnchannels(),source.getsampwidth())!=(16000,1,2):raise AudioIntegrityError('准备音轨不是16kHz单声道PCM。')
        duration=source.getnframes()/16000
    if duration<=0:raise AudioIntegrityError('准备音轨为空。')
    if policy['expected_duration_s'] is not None and abs(duration-policy['expected_duration_s'])>.1:
        raise AudioIntegrityError('恢复音轨解码时长未覆盖完整样本时间表，已停止；不发布截短结果。')
    return duration

def prepare_audio(folder,source,media,run,binary,reuse=False):
    """Keep original media/legacy WAV; make a policy-bound playable copy if needed."""
    folder=Path(folder);policy=inspect_policy(source,media);source_sha=file_sha(source)
    audio,receipt=preparation_paths(folder,source_sha,policy['strategy']);root=audio.parent
    root.mkdir(parents=True,exist_ok=True)
    playback=root/'recovered.mp4'
    can_reuse=reuse and reusable_preparation(audio,receipt,source_sha,policy)
    saved=read_json(receipt) or {}
    if policy['recovered']:
        can_reuse=bool(can_reuse and playback.is_file() and saved.get('playback_sha256')==file_sha(playback))
    if can_reuse:
        validate_wave(audio,policy)
    else:
        packet_validation=None
        if policy['recovered']:
            packet_validation=run([binary('ffprobe'),'-v','error',*policy['input_args'],'-select_streams','a:0','-show_packets',
                '-show_entries','packet=stream_index,pts,dts,duration,size','-of','compact=p=0:nk=0',str(source)],
                'checking_audio_integrity',180,stdout_consumer=lambda lines:validate_recovery_packets(lines,policy))
            run([binary('ffmpeg'),'-v','error','-nostdin','-y',*policy['input_args'],'-i',str(source),
                 '-map','0:v:0','-map','0:a:0','-c','copy','-copyts','-start_at_zero','-avoid_negative_ts','disabled',
                 '-movflags','+faststart',str(playback)],'recovering_media',300)
            recovered_probe=run([binary('ffprobe'),'-v','error','-show_streams','-show_format','-of','json',str(playback)],'checking_playback',30)
            recovered_media=json.loads(recovered_probe.read_text(encoding='utf-8'))
            clean=inspect_policy(playback,recovered_media)
            recovered_audio=next(s for s in recovered_media['streams'] if s['codec_type']=='audio')
            recovered_video=next(s for s in recovered_media['streams'] if s['codec_type']=='video')
            if clean['recovered'] or abs(float(recovered_audio.get('start_time','nan')))>1e-6 or abs(float(recovered_video.get('start_time','nan')))>1e-6 or abs(float(recovered_audio.get('duration',0))-policy['expected_duration_s'])>.1:
                raise AudioIntegrityError('恢复播放副本首尾时间轴未通过校验，未开始转写。')
            # Default demux of the playable copy must expose every original audio packet.
            playback_timing=next(t['stts'] for t in inspect_mp4(playback)['tracks'] if t['handler']=='soun')
            playback_strategy=dict(policy['strategy']);playback_strategy.update(stream_index=recovered_audio['index'],
                timescale=int(recovered_audio['time_base'].split('/')[1]),raw_ticks=playback_timing['ticks'],
                sample_delta_ticks=playback_timing['deltas'][0],
                final_duration_slack_ticks=round(int(recovered_audio['time_base'].split('/')[1])*.002))
            playback_check=run([binary('ffprobe'),'-v','error','-select_streams','a:0','-show_packets',
                '-show_entries','packet=stream_index,pts,dts,duration,size','-of','compact=p=0:nk=0',str(playback)],
                'checking_playback_integrity',180,
                stdout_consumer=lambda lines:validate_recovery_packets(lines,{'strategy':playback_strategy}))
            if playback_check['payload_bytes']!=packet_validation['payload_bytes']:raise AudioIntegrityError('恢复播放副本音频数据量不一致，未开始转写。')
            packet_validation['playback_packets']=playback_check
        input_media=playback if policy['recovered'] else source
        run([binary('ffmpeg'),'-v','error','-nostdin','-y','-i',str(input_media),'-map','0:a:0','-ac','1','-ar','16000','-c:a','pcm_s16le',str(audio)],'extracting',300)
        duration=validate_wave(audio,policy)
        if file_sha(source)!=source_sha:raise AudioIntegrityError('原媒体在音轨准备期间变化，未开始转写。')
        saved={'source_sha256':source_sha,'audio_sha256':file_sha(audio),'strategy':policy['strategy'],
               'sample_rate':16000,'channels':1,'sample_width':2,'frames':round(duration*16000),'duration_s':duration,
               'packet_validation':packet_validation,'playback_sha256':file_sha(playback) if policy['recovered'] else None}
        saved['prepared_identity']=hashlib.sha256(encode({k:saved[k] for k in ('source_sha256','strategy','audio_sha256','frames')})).hexdigest()
        atomic_json(receipt,saved)
    identity=root.name
    current={'preparation_id':identity,'strategy':policy['strategy'],'source_sha256':source_sha,'audio_sha256':saved['audio_sha256'],
             'frames':saved['frames'],'duration_s':saved['duration_s'],'playback_sha256':saved.get('playback_sha256')}
    atomic_json(folder/'audio_current.json',current)
    return audio,receipt,current,can_reuse

def playback_media(folder,extension):
    folder=Path(folder);current=read_json(folder/'audio_current.json')
    if current and current.get('strategy',{}).get('mode')=='mp4-audio-duration-wrap32-zero-origin-v1':
        identity=current.get('preparation_id','')
        if len(identity)!=64 or any(c not in '0123456789abcdef' for c in identity):raise AudioIntegrityError('恢复播放副本身份无效。')
        path=folder/'asr-audio'/identity/'recovered.mp4'
        if not path.is_file():raise AudioIntegrityError('恢复播放副本缺失，不能回退到截短原音轨。')
        return path
    return folder/('input'+extension)

def reusable_preparation(audio,receipt,source_sha,policy):
    value=read_json(receipt)
    if not audio.is_file() or not value:return False
    bound={'source_sha256':source_sha,'strategy':policy['strategy'],'audio_sha256':value.get('audio_sha256'),'frames':value.get('frames')}
    return (value.get('prepared_identity')==hashlib.sha256(encode(bound)).hexdigest()
            and value.get('source_sha256')==source_sha and value.get('strategy')==policy['strategy']
            and value.get('audio_sha256')==file_sha(audio)
            and (not policy['recovered'] or value.get('packet_validation',{}).get('continuous') is True))
