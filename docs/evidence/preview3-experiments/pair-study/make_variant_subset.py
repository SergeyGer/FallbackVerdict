import json, sys, hashlib, datetime
from pathlib import Path
ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'eval'))
from fallback_verdict_eval.corpus import generate_corpus
from fallback_verdict.contracts import parse_source, precheck_source
from fallback_verdict.policy import PolicyRegistry
from fallback_verdict.routing import soft_trigger
corpus = generate_corpus('development')
ids = [
 'INV-DEV-SIMPLE-00','INV-DEV-REORDERED-00','INV-DEV-DISTRACTOR-00',
 'INV-DEV-NO-PAID-01','INV-DEV-ZERO-01','INV-DEV-MULTI-DUE-01',
 'PAY-DEV-SIMPLE-00','PAY-DEV-TERMINATION-00','PAY-DEV-REPEATED-00',
 'PAY-DEV-RENEWAL-01','PAY-DEV-DELIVERY-01','PAY-DEV-PARAPHRASE-01',
]
registry = PolicyRegistry(ROOT / 'config/routes.ollama.yaml')
r0 = registry.snapshot('R0'); r1 = registry.snapshot('R1')
out = {'split':'development','selection':'12 answerable families; six cases shared with lead v2 probe (index 00) + one index 01 for the other six families','seed':corpus.get('seed'),'cases':[]}
for cid in ids:
    src = corpus['sources'][cid]; lab = corpus['labels'][cid]
    doc = parse_source(src['task'], src['text']); pre = precheck_source(doc)
    out['cases'].append({
      'case_id': cid, 'task': src['task'], 'family': src['family'],
      'expected_action': lab['expected_action'], 'acceptable_value': lab.get('acceptable_value'),
      'line_pairs': lab['line_pairs'], 'label': lab, 'critical': lab.get('critical'),
      'source': src, 'source_sha256': hashlib.sha256(src['text'].encode()).hexdigest(),
      'precheck': {'action':pre.action,'reason':pre.reason,'proceeds':pre.proceeds,'multiple_durations':pre.multiple_durations,
        'durations':list(pre.durations),'payment_durations':list(pre.payment_durations),'notice_durations':list(pre.notice_durations),'delivery_durations':list(pre.delivery_durations)},
      'r1_extra_rule_fires': bool(soft_trigger(r0.policy, pre) != soft_trigger(r1.policy, pre)),
      'soft_trigger_R0': bool(soft_trigger(r0.policy, pre)), 'soft_trigger_R1': bool(soft_trigger(r1.policy, pre)),
    })
Path('var/preview3-experiments/pair-study/variant-subset.json').write_text(json.dumps(out, indent=2, ensure_ascii=False)+'\n')
for c in out['cases']:
    print(c['case_id'], c['family'], c['expected_action'], c['precheck']['action'], c['precheck']['reason'], 'r1_extra', c['r1_extra_rule_fires'])
