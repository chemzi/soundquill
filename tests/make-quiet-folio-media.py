from PIL import Image, ImageDraw, ImageFont
from pathlib import Path
canvas=Image.new('RGB',(960,540),'#273a33');d=ImageDraw.Draw(canvas)
font=ImageFont.truetype('C:/Windows/Fonts/msyh.ttc',36)
small=ImageFont.truetype('C:/Windows/Fonts/msyh.ttc',18)
d.rounded_rectangle((110,95,850,445),radius=25,outline='#536c5d',width=1)
d.text((480,220),'信息理解与可信记录',font=font,fill='#e9ecdf',anchor='mm')
d.text((480,280),'合成验收媒体 · 非真实转写结果',font=small,fill='#aabbac',anchor='mm')
d.text((480,378),'SOUNDQUILL / QUIET FOLIO',font=small,fill='#aabbac',anchor='mm')
runtime=Path(__file__).resolve().parents[1]/'.runtime'
runtime.mkdir(exist_ok=True)
canvas.save(runtime/'quiet-folio-qa.png')
