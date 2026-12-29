import json, sys, time, urllib.request
from pathlib import Path
sys.path.insert(0,'eval')
from fallback_verdict_eval.corpus import generate_corpus
c=generate_corpus('development')
model=sys.argv[1]; cid=sys.argv[2]; timeout=float(sys.argv[3]) if len(sys.argv)>3 else 20
task=c['sources'][cid]['task']
prompt=Path(f'config/prompts/{task}.txt').read_text()
payload={'model':model,'messages':[{'role':'system','content':prompt},{'role':'user','content':c['sources'][cid]['text']}],'stream':False,'format':'json','options':{'temperature':0,'num_predict':512}}
req=urllib.request.Request('' + (__import__('os').environ.get('OLLAMA_BASE_URL','http://127.0.0.1:11434')) + '/api/chat',data=json.dumps(payload).encode(),headers={'Content-Type':'application/json'})
t0=time.perf_counter()
try:
    with urllib.request.urlopen(req,timeout=timeout) as r: data=json.loads(r.read())
    wall=time.perf_counter()-t0
    out={'model':model,'case':cid,'wall_s':round(wall,2)}
    for k in ['total_duration','load_duration','prompt_eval_duration','eval_duration']:
        out[k+'_s']=round(data.get(k,0)/1e9,2)
    for k in ['prompt_eval_count','eval_count','done_reason']:
        out[k]=data.get(k)
    out['content']=data.get('message',{}).get('content')
    print(json.dumps(out, ensure_ascii=False))
except Exception as e:
    print(json.dumps({'model':model,'case':cid,'wall_s':round(time.perf_counter()-t0,2),'error':repr(e)}, ensure_ascii=False))
