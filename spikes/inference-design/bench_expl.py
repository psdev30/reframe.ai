import sys, json, statistics as S
from common import *
import llm, expl as X
model = sys.argv[1]
SYS = """You write the viewer-facing explanation for Reframe from a list of verified findings. Return JSON {"explanation": "..."}.
Rules: 2-4 plain sentences. Use ONLY facts in the findings below; add no other facts, names, numbers or background. Every sentence must end with the citation of the finding it states, like [F1]. State only what the findings state; never say why anyone does anything, never speculate, never say 'because', 'likely', 'may' or imply motive."""
D = load(); out = {}
llm.chat(model, "Return {}", "{}", max_tokens=5)
for h, d in D.items():
    fs = d['findings']
    if not fs: continue
    fl = "\n".join(f"[{f['id']}] {f['subject']} -> {f['object']} ({f['relationship']}; {f['status']}): {f['summary']}" for f in fs[:6])
    p = d['post']; user = f"Post by {p['name']} promoting {', '.join(p['brands'])}.\nFINDINGS:\n{fl}"
    parsed, raw, tm = llm.chat(model, SYS, user, max_tokens=300)
    e = (parsed or {}).get('explanation', '') if parsed else ''
    if isinstance(e, list): e = " ".join(map(str, e))
    out[h] = dict(expl=e, chk=X.check(e, fs[:6], p), **tm)
json.dump(out, open(f"results/expl_{model.replace(':','_')}.json", "w"), indent=1)
v = list(out.values())
print(model, "n", len(v), "med_s", round(S.median(x['wall'] for x in v), 2), "uncited_sent", sum(x['chk']['uncited'] for x in v), "/", sum(x['chk']['n_sent'] for x in v),
      "unknown_cites", sum(x['chk']['unknown_cites'] for x in v), "motive_hits", sum(bool(x['chk']['motive']) for x in v), "creators w/ outside terms", sum(bool(x['chk']['outside_terms']) for x in v), "empty", sum(not x['expl'] for x in v))
