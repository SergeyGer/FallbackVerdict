import json,sys,time,urllib.request
model=sys.argv[1]; ntok=int(sys.argv[2]) if len(sys.argv)>2 else 20
payload={'model':model,'messages':[{'role':'user','content':'Reply with exactly: {"ok":true}'}],'stream':False,'options':{'temperature':0,'num_predict':ntok}}
req=urllib.request.Request('http://127.0.0.1:11434/api/chat',data=json.dumps(payload).encode(),headers={'Content-Type':'application/json'})
t0=time.perf_counter()
with urllib.request.urlopen(req,timeout=120) as r: d=json.loads(r.read())
print(json.dumps({'wall_s':round(time.perf_counter()-t0,2),'load_s':round(d.get('load_duration',0)/1e9,2),'pe_s':round(d.get('prompt_eval_duration',0)/1e9,2),'eval_s':round(d.get('eval_duration',0)/1e9,2),'eval_count':d.get('eval_count'),'content':d.get('message',{}).get('content')}))
