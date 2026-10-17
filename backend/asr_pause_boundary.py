"""Opt-in, non-overlapping PCM cuts at measured quiet ranges; no text edits."""
import array
import sys
import wave

SETTINGS={'version':'pause-safe-v1','rate':16000,'energy_block_frames':320,
          'quiet_rms':.008,'minimum_quiet_frames':4800,'quiet_margin_frames':2400,
          'lookback_frames':96000,'maximum_input_frames':320000,
          'minimum_preferred_frames':192000,'local_cut_grid_frames':960,
          'no_pause_action':'bounded-hard-cut-explicitly-unsafe'}


def plan_frames(total, quiet, source_origin_frames=0):
    if type(total) is not int or total<=0 or type(source_origin_frames) is not int or source_origin_frames<0:
        raise ValueError('pause_boundary_frame_contract')
    previous_end=0
    for a,b in quiet:
        if not (type(a) is int and type(b) is int and previous_end<=a<b<=total):
            raise ValueError('pause_boundary_quiet_contract')
        previous_end=b
    budget=SETTINGS['maximum_input_frames'];grid=SETTINGS['local_cut_grid_frames']
    nominal=((source_origin_frames//budget)+1)*budget-source_origin_frames
    begin=0;windows=[]
    while begin<total:
        cap=min(begin+budget,total);target=min(nominal,cap)
        chosen=None
        if cap==total:
            end,reason=total,'source-tail'
        else:
            choices=[]
            for a,b in quiet:
                if b-a<SETTINGS['minimum_quiet_frames']:continue
                low=max(begin+SETTINGS['minimum_preferred_frames'],target-SETTINGS['lookback_frames'],a+SETTINGS['quiet_margin_frames'])
                high=min(target,b-SETTINGS['quiet_margin_frames'])
                cut=begin+((high-begin)//grid)*grid
                if low<=cut<=high and begin<cut:choices.append((cut,a,b))
            if choices:
                end,a,b=max(choices);chosen=[a,b];reason='measured-quiet-local-grid'
            else:
                end,reason=target,'unsafe-hard-budget-no-qualified-pause'
        if not begin<end<=cap:raise ValueError('pause_boundary_progress_or_budget')
        windows.append({'index':len(windows),'begin_frame':begin,'end_frame':end,
            'source_origin_frames':source_origin_frames,'nominal_grid_target_frame':nominal,
            'budget_cap_frame':cap,'boundary_reason':reason,'quiet_range_frames':chosen,
            'unsafe_boundary':reason.startswith('unsafe-')})
        begin=end;nominal+=budget
    return windows


def plan_wav(path, check_active=None, *, source_origin_frames=0):
    quiet=[];run=None
    with wave.open(str(path),'rb') as source:
        total=source.getnframes()
        if (source.getframerate(),source.getnchannels(),source.getsampwidth())!=(16000,1,2) or total<=0:
            raise ValueError('pause_boundary_pcm_contract')
        begin=0;block=SETTINGS['energy_block_frames']
        while begin<total:
            if check_active is not None and begin%16000==0:check_active()
            count=min(block,total-begin);raw=source.readframes(count)
            if len(raw)!=count*2:raise ValueError('pause_boundary_truncated_pcm')
            samples=array.array('h',raw)
            if sys.byteorder!='little':samples.byteswap()
            low=sum(x*x for x in samples)<=count*(32768*SETTINGS['quiet_rms'])**2
            if low and run is None:run=begin
            if not low and run is not None:
                if begin-run>=SETTINGS['minimum_quiet_frames']:quiet.append((run,begin))
                run=None
            begin+=count
        if run is not None and total-run>=SETTINGS['minimum_quiet_frames']:quiet.append((run,total))
    if check_active is not None:check_active()
    return plan_frames(total,quiet,source_origin_frames)
