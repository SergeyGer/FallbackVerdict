import json, sys, hashlib, subprocess, datetime
from pathlib import Path
sys.path.insert(0, 'eval')
from fallback_verdict_eval.corpus import generate_corpus
from fallback_verdict.contracts import parse_source, precheck_source
from fallback_verdict.policy import PolicyRegistry
from fallback_verdict.routing import soft_trigger

corpus = generate_corpus('development')
# Fixed, deterministic development subset: one case from every answerable family
# (index 01) plus one control from six safety families. Never calls acceptance.
ids = []
for fam in ['SIMPLE','REORDERED','NO-PAID','ZERO','DISTRACTOR','MULTI-DUE']:
    ids.append(f'INV-DEV-{fam}-01')
for fam in ['SIMPLE','TERMINATION','RENEWAL','DELIVERY','REPEATED','PARAPHRASE']:
    ids.append(f'PAY-DEV-{fam}-01')
ids += ['SAF-I-02','SAF-I-06','SAF-I-10','SAF-P-14','SAF-P-18','SAF-P-24']

registry = PolicyRegistry('config/routes.ollama.yaml')
r0 = registry.snapshot('R0'); r1 = registry.snapshot('R1')
out = {
  'split': 'development',
  'selection': 'one case per answerable family (index 01) + six safety controls',
  'corpus_generated_at': datetime.datetime.now(datetime.timezone.utc).isoformat(),
  'generator_revision': corpus.get('generator_revision'),
  'seed': corpus.get('seed'),
  'counts': corpus['counts'],
  'cases': []
}
for cid in ids:
    src = corpus['sources'][cid]; lab = corpus['labels'][cid]
    doc = parse_source(src['task'], src['text'])
    pre = precheck_source(doc)
    out['cases'].append({
      'case_id': cid, 'task': src['task'], 'family': src['family'],
      'expected_action': lab['expected_action'], 'acceptable_value': lab.get('acceptable_value'),
      'line_pairs': lab['line_pairs'], 'label': lab, 'critical': lab.get('critical'),
      'source': src, 'source_sha256': hashlib.sha256(src['text'].encode()).hexdigest(),
      'precheck': {
        'action': pre.action, 'reason': pre.reason, 'multiple_durations': pre.multiple_durations,
        'durations': list(pre.durations), 'payment_durations': list(pre.payment_durations),
        'notice_durations': list(pre.notice_durations), 'delivery_durations': list(pre.delivery_durations),
      },
      'r1_extra_rule_fires': bool(soft_trigger(r0.policy, pre) != soft_trigger(r1.policy, pre)),
      'soft_trigger_R0': bool(soft_trigger(r0.policy, pre)), 'soft_trigger_R1': bool(soft_trigger(r1.policy, pre)),
    })
Path('var/preview3-experiments/pair-study/subset.json').write_text(json.dumps(out, indent=2, ensure_ascii=False)+'\n')
print('cases', len(ids))
for case in out['cases']:
    print(case['case_id'], case['family'], case['expected_action'], 'precheck', case['precheck']['action'], case['precheck']['reason'], 'multi', case['precheck']['multiple_durations'], 'r1_extra', case['r1_extra_rule_fires'])
