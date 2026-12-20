import json, glob, os, statistics as S
from common import *
D = load()
snip = {(h, e['id']): e for h, d in D.items() for e in d['evidence']}
agent_cr = sum(1 for d in D.values() if d['pos'])
BL = {x['item']: x for x in json.load(open('blind_labels.json'))}
rows = []
fp_dump = {}
for f in sorted(x for x in glob.glob("results/tie_*.json") if "fps" not in x):
    m = os.path.basename(f)[4:-5]; R = json.load(open(f))
    btp = bfp = bfn = 0; bq = bqn = 0; tp = fp = fn = tn = 0; valid = qv = qn = ent_bad = ent_n = 0; cr = set(); fps = []
    for i, r in enumerate(R):
        o = r['out'] or {}; valid += bool(r['out'])
        pred = bool(o.get('tie')) and o.get('relationship') not in (None, 'none')
        e = snip[(r['h'], r['id'])]; text = norm(e['title'] + ' ' + e['text'])
        if pred:
            qn += 1; q = norm(o.get('quote')); ok = bool(q) and q in text; qv += ok
            p = D[r['h']]['post']; ctx = norm(p['name'] + ' ' + p['handle'] + ' ' + ' '.join(p['brands']))
            ent_n += 1
            for k in ('subject', 'object'):
                v = norm(o.get(k))
                if v and v not in text and v not in ctx: ent_bad += 1; break
            if r['pos'] and ok: cr.add(r['h'])
        bt = BL[i]['tie']
        btp += pred and bt; bfp += pred and not bt; bfn += (not pred) and bt
        if pred and r['pos']: tp += 1
        elif pred: fp += 1; fps.append(dict(h=r['h'], id=r['id'], quote=o.get('quote'), rel=o.get('relationship'), subject=o.get('subject'), object=o.get('object')))
        elif r['pos']: fn += 1
        else: tn += 1
    w = [r['wall'] for r in R]
    bp = btp / max(1, btp + bfp); br = btp / max(1, btp + bfn)
    rows.append(dict(model=m, vs_blind_agent=f"P={bp:.2f} R={br:.2f} F1={2*bp*br/max(1e-9,bp+br):.2f}", n=len(R), json=f"{valid}/{len(R)}", recall=f"{tp}/{tp+fn}", fp=fp, prec_vs_agent=round(tp / max(1, tp + fp), 2),
                     quote_verbatim=f"{qv}/{qn}", entity_not_in_snippet=f"{ent_bad}/{ent_n}", creators_matched=f"{len(cr)}/{agent_cr}",
                     med_s=round(S.median(w), 2), p90_s=round(sorted(w)[int(.9 * len(w))], 2), med_tin=int(S.median(r['tin'] for r in R)), med_tout=int(S.median(r['tout'] for r in R))))
    fp_dump[m] = fps
for r in rows: print(r)
json.dump(fp_dump, open("results/tie_fps.json", "w"), indent=1)

# blind agent vs agent-synth ceiling
R0 = json.load(open('results/tie_qwen3.5_4b.json'))
a = sum(BL[i]['tie'] and r['pos'] for i, r in enumerate(R0)); print('blind agent tie on agent-cited positives', a, '/ 69; blind ties total', sum(x['tie'] for x in BL.values()), '; blind ties not cited by synth agent', sum(BL[i]['tie'] and not r['pos'] for i, r in enumerate(R0)))
