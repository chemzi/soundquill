"""Import user-supplied subtitles/text as immutable local sources; never invoke media or ASR."""
import hashlib,math,re
import srt

def parse_source(payload):
    text=payload.get('text');kind=payload.get('format')
    if not isinstance(text,str) or not text.strip():raise ValueError('请粘贴非空字幕或文本。')
    if len(text.encode('utf-8'))>16*1024*1024 or len(text)>2_000_000:raise OverflowError('来源超过保护上限，未截断或导入。')
    if kind not in ('srt','plain'):raise ValueError('支持 SRT 字幕或无时间戳纯文本。')
    if kind=='srt':
        blocks=re.split(r'\n\s*\n',text.replace('\r\n','\n').strip().lstrip('\ufeff'))
        timestamp=r'\d{2,}:\d{2}:\d{2}[,.]\d{3}'
        if any(not re.match(r'^\d+\n'+timestamp+r'\s+-->\s+'+timestamp+r'[^\n]*\n[\s\S]+$',block) for block in blocks):raise ValueError('SRT 每段须包含完整序号、时间与正文；不导入截断的字幕。')
        try:cues=list(srt.parse(text.lstrip('\ufeff'),ignore_errors=False))
        except (ValueError,srt.SRTParseError):raise ValueError('SRT 时间或结构不完整，未导入半篇字幕。') from None
        if not cues:raise ValueError('未找到完整 SRT 字幕。')
        segments=[{'text':cue.content,'start':cue.start.total_seconds(),'end':cue.end.total_seconds()} for cue in cues]
        previous=0.
        for item in segments:
            begin,end=item['start'],item['end']
            if not item['text'].strip() or not math.isfinite(begin) or not math.isfinite(end) or not 0<=previous<=begin<end:raise ValueError('字幕内容或真实时间顺序无效。')
            previous=begin
        content='\n'.join(item['text'] for item in segments);duration=max(item['end'] for item in segments)
    else:
        # Keep original nonempty lines verbatim, including Unicode and indentation; no invented times.
        segments=[{'text':line,'start':None,'end':None} for line in text.splitlines() if line.strip()]
        content=text;duration=0.
    source_digest=hashlib.sha256(text.encode('utf-8')).hexdigest()
    return {'text':content,'segments':segments,'duration':duration,'source_type':'srt-import' if kind=='srt' else 'plain-import',
        'timestamp_source':'user-supplied-srt' if kind=='srt' else 'none-imported-text',
        'original_input_sha256':source_digest,'engine':{'provider':'imported-source'},'warnings':[]}
