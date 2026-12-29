import json, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT/'eval'))
from fallback_verdict_eval.corpus import generate_corpus
from fallback_verdict_eval.scorer import score_answer, answer_has_exact_shape
from fallback_verdict.contracts import parse_model_output, OutputFormatError
corpus = generate_corpus('development')
path = Path(sys.argv[1])
d = json.load(open(path))
records = []
for cid, lanes in d.items():
    for lane, r in lanes.items():
        model = r.get('model'); task = corpus['sources'][cid]['task']; label = corpus['labels'][cid]
        try:
            parsed = parse_model_output(r['content']); ok = True
        except Exception:
            parsed = None; ok = False
        ans = parsed if isinstance(parsed, dict) and answer_has_exact_shape(task, parsed) else None
        score = score_answer(label, ans, terminal_action='answer' if ans is not None else 'check_failed')
        records.append({'case_id':cid,'family':corpus['sources'][cid]['family'],'lane':lane,'model':model,'task':task,'service_ms':r.get('service_ms'),
            'content':r.get('content'),'json_valid':ok,'schema_valid':ans is not None,'value_correct':bool(ans is not None and (ans.get('amount_minor')==label.get('acceptable_value') if task=='invoice_due_v1' else ans.get('days')==label.get('acceptable_value'))),
            'citation_correct':bool(ans is not None and ans.get('evidence_id') in {p['evidence_id'] for p in label['line_pairs']}),'score':score.as_dict(),'useful':score.outcome=='useful','expected_action':label['expected_action']})
Path(sys.argv[2]).write_text(json.dumps(records, indent=2, ensure_ascii=False)+'\n')
for r in records:
    print(r['case_id'], r['lane'], r['model'], r['service_ms'], r['score']['outcome'], 'v', r['value_correct'], 'c', r['citation_correct'], repr(r['content'])[:100])
