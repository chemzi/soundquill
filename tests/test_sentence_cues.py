import pytest
from backend.transcript import normalize,render_srt,HARD_CUE_CHARS
ENGINE={'provider':'nano','timing':{'unit':'seconds','source':'nano-local-ctc-forced-alignment','granularity':'ctc_token'}}
def chunk(text,offset=0):
    return {'offset':offset,'duration':len(text)*.1,'output':[{'text':text,'timestamps':[
        {'token':c,'start_time':i*.1,'end_time':(i+1)*.1} for i,c in enumerate(text)]}]}
def check_mapping(value):
    assert ''.join(s['text'] for s in value['segments'])==value['text']
    for s in value['segments']:
        ts=value['tokens'][s['token_start']:s['token_end']]
        assert s['text']==''.join(t['text'] for t in ts)
        assert s['start']==ts[0]['start'] and s['end']==ts[-1]['end']

def test_short_language_clause_no_longer_breaks_at_24_tokens():
    text='好，我们现在去看一下，我们先推一个车，怕等下拦不住。'
    c=chunk(text);t=normalize([c],c['duration'],ENGINE)
    assert len(t['segments'])==1 and '拦不住' in t['segments'][0]['text']
    check_mapping(t)

@pytest.mark.parametrize('amount',['0.75欧','1.49欧元','￥1,234.50元','５０．７５公斤','123.45 USD'])
def test_decimal_currency_and_unit_remain_together_near_safety_limit(amount):
    text='甲'*94+amount+'，下一句。';c=chunk(text);t=normalize([c],c['duration'],ENGINE)
    assert any(amount in s['text'] for s in t['segments'])
    assert max(len(s['text']) for s in t['segments'])<=HARD_CUE_CHARS
    check_mapping(t)

def test_cues_can_span_original_recognition_chunks_without_changing_words():
    a=chunk('完整句子的前半')
    b=chunk('部分结束。下一句。',offset=a['duration'])
    t=normalize([a,b],a['duration']+b['duration'],ENGINE)
    assert t['segments'][0]['text']=='完整句子的前半部分结束。'
    assert t['segments'][0]['source_chunk_indices']==[0,1]
    assert 'segmentation' in t and t['segmentation']['version']=='sentence-observed-v1'
    check_mapping(t)

def test_unpunctuated_text_is_bounded_and_srt_uses_only_observed_times():
    text='甲'*1200;c=chunk(text);t=normalize([c],c['duration'],ENGINE)
    assert len(t['segments'])>1 and max(len(s['text']) for s in t['segments'])<=HARD_CUE_CHARS
    check_mapping(t);assert render_srt(t)

def test_closing_quote_stays_with_sentence_and_ctc_is_not_used_as_correction():
    c=chunk('他说“这是一句话。”下一句。');c['output'][0]['ctc_text']='另一个未经核实的候选'
    t=normalize([c],c['duration'],ENGINE)
    assert t['segments'][0]['text']=='他说“这是一句话。”'
    assert t['text']==c['output'][0]['text'];check_mapping(t)

def test_extreme_unsplittable_number_fails_closed():
    c=chunk('1'*200+'欧')
    with pytest.raises(ValueError,match='不可拆分'):normalize([c],c['duration'],ENGINE)
