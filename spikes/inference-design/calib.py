import json, itertools
from common import *
D = load()
BL = {x['item']: x for x in json.load(open('blind_labels.json'))}
M = {m: json.load(open(f"results/tie_{m}.json")) for m in ["qwen3.5_2b", "qwen3.5_4b", "qwen3.5_9b", "gemma3_4b", "llama3.2_3b"]}
base = M["qwen3.5_4b"]; N = len(base)
snip = {(h, e['id']): e for h, d in D.items() for e in d['evidence']}
def pred(m, i):
    o = M[m][i]['out'] or {}; return bool(o.get('tie')) and o.get('relationship') not in (None, 'none')
def qok(m, i):
    o = M[m][i]['out'] or {}; r = base[i]; e = snip[(r['h'], r['id'])]
    q = norm(o.get('quote')); return bool(q) and q in norm(e['title'] + ' ' + e['text'])
def prf(sel):
    sel = set(sel); tp = sum(BL[i]['tie'] for i in sel); P = tp / max(1, len(sel)); R = tp / sum(x['tie'] for x in BL.values()); return f"n={len(sel)} P={P:.2f} R={R:.2f}"
def edges(sel):
    ed = {}
    for i in sel:
        r = base[i]; ed.setdefault((r['h'], norm((M['qwen3.5_4b'][i]['out'] or {}).get('object', ''))), set()).add(snip[(r['h'], r['id'])]['url'].split('/')[2])
    return ed
print("== single model, no gating"); [print(m, prf([i for i in range(N) if pred(m, i)])) for m in M]
print("== single model + verbatim quote required"); [print(m, prf([i for i in range(N) if pred(m, i) and qok(m, i)])) for m in M]
qw = ["qwen3.5_2b", "qwen3.5_4b", "qwen3.5_9b"]
for k in (1, 2, 3):
    print(f"== >= {k} of 3 qwen sizes agree (+ quote verbatim in agreeing model)", prf([i for i in range(N) if sum(pred(m, i) and qok(m, i) for m in qw) >= k]))
print("== 2-of-5 models + quote", prf([i for i in range(N) if sum(pred(m, i) and qok(m, i) for m in M) >= 2]))
print("== 3-of-5 models + quote", prf([i for i in range(N) if sum(pred(m, i) and qok(m, i) for m in M) >= 3]))
# edge-level: creator-visible findings = (creator, counterparty) edges; require quote + >=2 votes; count edges and how many blind-agent-supported
for name, gate in (("1 model(4b)+quote", lambda i: pred('qwen3.5_4b', i) and qok('qwen3.5_4b', i)), ("2of3 qwen+quote", lambda i: sum(pred(m, i) and qok(m, i) for m in qw) >= 2)):
    sel = [i for i in range(N) if gate(i)]
    by = {}
    for i in sel:
        r = base[i]; by.setdefault((r['h'], norm((M['qwen3.5_4b'][i]['out'] or {}).get('object', ''))), []).append(i)
    good = sum(any(BL[i]['tie'] for i in v) for v in by.values()); good2 = [k for k, v in by.items() if len({snip[(base[i]['h'], base[i]['id'])]['url'] for i in v}) >= 2]
    bad_single = sum(not any(BL[i]['tie'] for i in by[k]) for k in by)
    print(f"== edges [{name}]: {len(by)} edges, {good} supported by >=1 blind-agent tie, wrong edges {bad_single}; edges with >=2 distinct source URLs: {len(good2)}; creators with >=1 edge: {len({k[0] for k in by})}")
    print("   creators with >=1 edge w/ >=2 URLs:", len({k[0] for k in good2}))
