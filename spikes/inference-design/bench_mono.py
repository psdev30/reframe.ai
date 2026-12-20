import sys, os, json, statistics as S
os.environ["REFRAME_LLM"] = "ollama"
sys.path.insert(0, "../creator-investigation")
import investigate as I, llm, expl as X
from common import *
model = sys.argv[1]
D = load(); out = {}
llm.chat(model, "Return {}", "{}", max_tokens=5)
for h, d in D.items():
    p = d['post']; ev = I.Evidence(); ev.items = d['evidence']
    sig = I.local_signals(p)
    user = I.post_block(p, sig, p['brands']) + "\nEVIDENCE:\n" + I.evidence_block(ev)
    parsed, raw, tm = llm.chat(model, I.SYNTH_SYS, user, max_tokens=900)
    v = I.validate(parsed or {}, ev)
    fs = v['findings']
    c = X.check(v['explanation'], fs, p) if v['explanation'] else None
    cited_pos = sum(1 for f in fs if set(f.get('evidence_ids', [])) & d['pos'])
    out[h] = dict(n=len(fs), quote_ok=sum(bool(f.get('quote_verified')) for f in fs), match_agent=cited_pos, chk=c, **tm, findings=[{k: f.get(k) for k in ('relationship', 'subject', 'object', 'summary', 'evidence_ids', 'evidence_quote', 'status', 'quote_verified')} for f in fs])
json.dump(out, open(f"results/mono_{model.replace(':','_')}.json", "w"), indent=1)
v = list(out.values())
print(model, "med_s", round(S.median(x['wall'] for x in v), 1), "findings", sum(x['n'] for x in v), "quote_ok", sum(x['quote_ok'] for x in v), "match_agent", sum(x['match_agent'] for x in v),
      "creators_with_finding", sum(x['n'] > 0 for x in v), "motive", sum(bool(x['chk'] and x['chk']['motive']) for x in v), "uncited_sent", sum(x['chk']['uncited'] for x in v if x['chk']), "outside", sum(bool(x['chk'] and x['chk']['outside_terms']) for x in v))
