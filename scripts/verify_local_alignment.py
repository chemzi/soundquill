"""CPU-only synthetic check of the existing external aligner; no model load."""
import ast,hashlib,importlib,json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from backend.asr_worker import check_alignment_source,REVIEWED_ALIGNMENT
config=json.loads((ROOT/'.local-runtime.json').read_text(encoding='utf-8-sig'))
check_alignment_source(config)
adapter=Path(config['nano_code'])
sys.path.insert(0,str(adapter))
import torch
from tools.utils import forced_align
torch.set_num_threads(2)
sequence=[0,1,1,0,2,2,0,0]
logits=torch.full((8,3),-8.0)
for frame,token in enumerate(sequence):logits[frame,token]=8.0
frames=forced_align(torch.log_softmax(logits,dim=-1),torch.tensor([1,2],dtype=torch.int64),blank=0)
assert [(item['start_time'],item['end_time']) for item in frames]==[(1,3),(4,6)]
tree=ast.parse((adapter/'model.py').read_text(encoding='utf-8'))
assignments={}
lines={}
for node in ast.walk(tree):
    if isinstance(node,ast.Assign) and len(node.targets)==1:
        target=node.targets[0]
        if isinstance(target,ast.Subscript) and isinstance(target.value,ast.Name) and target.value.id=='timestamp':
            key=target.slice.value if isinstance(target.slice,ast.Constant) else None
            if key in ('start_time','end_time'):
                assignments[key]=compile(ast.Expression(node.value),'reviewed-model-expression','eval')
                lines[key]=node.lineno
assert set(assignments)=={'start_time','end_time'}
seconds=[]
for item in frames:
    timestamp=item.copy()
    for key,expression in assignments.items():
        timestamp[key]=eval(expression,{'__builtins__':{}},{'timestamp':timestamp})
    seconds.append(timestamp)
assert [(item['start_time'],item['end_time']) for item in seconds]==[(.06,.18),(.24,.36)]
report={'check':'passed','synthetic_ctc':True,'device':'cpu','model_loaded':False,'acoustic_accuracy_evaluated':False,
        'frame_intervals':frames,'second_intervals':seconds,'model_assignment_lines':lines,
        'reviewed_source_hashes':REVIEWED_ALIGNMENT,'relative_source_identifiers':['nano_adapter/'+name for name in REVIEWED_ALIGNMENT],
        'torch_version':torch.__version__,'torchaudio_version':importlib.import_module('torchaudio').__version__,
        'note':'Actual local forced_align on synthetic logits, then actual model.py assignment expressions; not full acoustic alignment or complete CTC-head verification.'}
out=ROOT/'evidence/v0.1.2';out.mkdir(parents=True,exist_ok=True)
(out/'synthetic_alignment_unit.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps({'passed':True,'frame_intervals':[(v['start_time'],v['end_time']) for v in frames],
                  'seconds':[(v['start_time'],v['end_time']) for v in seconds]},ensure_ascii=False))
