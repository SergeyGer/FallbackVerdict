import json, sys, time, urllib.request
from pathlib import Path
sys.path.insert(0, 'eval')
from fallback_verdict_eval.corpus import generate_corpus
c = generate_corpus('development')
models = ['qwen2.5:1.5b-instruct', 'qwen2.5:3b-instruct-q4_K_M']
cases = ['INV-DEV-SIMPLE-00','INV-DEV-REORDERED-00','INV-DEV-DISTRACTOR-00','PAY-DEV-SIMPLE-00','PAY-DEV-TERMINATION-00','PAY-DEV-REPEATED-00']
out = Path('var/preview3-experiments/lead/v2_eval.json')
records = []
for model in models:
    for cid in cases:
        task = c['sources'][cid]['task']
        prompt = Path('var/preview3-experiments/prompts/v2') / f'{task}.txt'
        payload = {'model': model, 'messages': [{'role':'system','content':prompt.read_text()},{'role':'user','content':c['sources'][cid]['text']}], 'stream': False, 'format':'json', 'options': {'temperature':0,'num_predict':128}}
        req = urllib.request.Request('http://127.0.0.1:11434/api/chat', data=json.dumps(payload).encode(), headers={'Content-Type':'application/json'})
        t0=time.perf_counter()
        try:
            with urllib.request.urlopen(req, timeout=240) as r: d=json.loads(r.read())
            rec={'model':model,'case':cid,'task':task,'wall_s':round(time.perf_counter()-t0,2),'load_s':round(d.get('load_duration',0)/1e9,2),'eval_count':d.get('eval_count'),'done_reason':d.get('done_reason'),'content':d.get('message',{}).get('content')}
        except Exception as e:
            rec={'model':model,'case':cid,'task':task,'wall_s':round(time.perf_counter()-t0,2),'error':repr(e)}
        records.append(rec); out.write_text(json.dumps(records,indent=2,ensure_ascii=False)+'\n')
        print(model,cid,rec['wall_s'],rec.get('eval_count'),rec.get('done_reason'),repr(rec.get('content',''))[:160],rec.get('error',''),flush=True)
