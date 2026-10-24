"""Create a synthetic local video/subtitle pair in the explicitly supplied QA directory."""
import os,sys,subprocess
from pathlib import Path
root=Path(__file__).resolve().parents[1];sys.path.insert(0,str(root))
qa=Path(sys.argv[1]).resolve();os.environ['SOUNDQUILL_DATA_DIR']=str(qa/'data');os.environ['SOUNDQUILL_CONFIG_PATH']=str(qa/'unconfigured-runtime.json')
from backend import app
source='1\n00:00:00,000 --> 00:00:04,000\n第一段介绍要核对来源。\n\n2\n00:00:04,000 --> 00:00:08,000\n😀重复原句。重复原句。只在明确条件下使用。'
job=app.import_transcript(dict(format='srt',text=source,name='回听验收 · 合成视频.mp4'))
folder=app.project_folder(job)
subprocess.run(['ffmpeg','-hide_banner','-loglevel','error','-f','lavfi','-i','color=c=0x465d50:s=640x360:r=25','-f','lavfi','-i','sine=frequency=330:sample_rate=44100','-t','8','-c:v','libx264','-pix_fmt','yuv420p','-c:a','aac','-shortest',str(folder/'input.mp4')],check=True)
job.update(extension='.mp4',input_source={'kind':'media-subtitle','label':'合成 SRT','language':'zh'})
app.save(job);(qa/'media-project-id.txt').write_text(job['id']);print('Synthetic 8-second playback fixture saved; no ASR, no private media.')
