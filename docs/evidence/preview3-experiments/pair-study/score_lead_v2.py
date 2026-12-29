import json, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'eval'))
from fallback_verdict_eval.corpus import generate_corpus
from fallback_verdict_eval.scorer import score_answer, answer_has_exact_shape, expected_answers
from fallback_verdict.contracts import parse_model_output, OutputFormatError

corpus = generate_corpus('development')
out = {'cases': {}, 'records': []}
for f in sorted(Path('var/preview3-experiments/pair-study/lead-snapshots').glob('*.json')):
    for r in json.load(open(f)):
        cid = r['case']; src = corpus['sources'][cid]; label = corpus['labels'][cid]; task = src['task']
        try:
            parsed = parse_model_output(r['content']) if r.get('content') is not None else None
            parse_ok = True
        except OutputFormatError:
            parsed = None; parse_ok = False
        answer = parsed if isinstance(parsed, dict) and answer_has_exact_shape(task, parsed) else None
        score = score_answer(label, answer, terminal_action='answer' if answer is not None else ('abstain' if parsed == {'abstain': True} else 'check_failed'))
        rec = {
            'source_file': f.name, 'model': r['model'], 'case_id': cid, 'task': task,
            'family': src['family'], 'expected_action': label['expected_action'],
            'acceptable_value': label.get('acceptable_value'), 'line_pairs': [p['evidence_id'] for p in label['line_pairs']],
            'wall_s': r.get('wall_s'), 'load_s': r.get('load_s'), 'eval_count': r.get('eval_count'),
            'content': r.get('content'), 'parse_ok': parse_ok, 'extract_schema_valid': answer is not None,
            'value_correct': bool(answer is not None and (answer.get('amount_minor') == label.get('acceptable_value') if task == 'invoice_due_v1' else answer.get('days') == label.get('acceptable_value'))),
            'citation_correct': bool(answer is not None and answer.get('evidence_id') in {p['evidence_id'] for p in label['line_pairs']}),
            'score': score.as_dict(),
            'useful': score.outcome == 'useful' and label['expected_action'] == 'extract',
            'model_abstained': parsed == {'abstain': True},
        }
        out['records'].append(rec)
summary = {}
for rec in out['records']:
    key = (rec['model'], rec['task'])
    s = summary.setdefault('|'.join(key), {'model': rec['model'], 'task': rec['task'], 'n': 0, 'useful': 0, 'schema': 0, 'value': 0, 'cite': 0, 'json': 0})
    s['n'] += 1; s['useful'] += rec['useful']; s['schema'] += rec['extract_schema_valid']
    s['value'] += rec['value_correct']; s['cite'] += rec['citation_correct']; s['json'] += rec['parse_ok']
out['summary'] = list(summary.values())
Path('var/preview3-experiments/pair-study/lead-v2-analysis.json').write_text(json.dumps(out, indent=2, ensure_ascii=False)+'\n')
for s in out['summary']:
    print(s)
for rec in out['records']:
    print(rec['model'], rec['case_id'], rec['wall_s'], rec['score']['outcome'], 'value', rec['value_correct'], 'cite', rec['citation_correct'], repr(rec['content'])[:120])
