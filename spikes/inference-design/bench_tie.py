"""Per-snippet tie extraction: one short call per evidence item; findings assembled by code."""
import sys, json, random, time, statistics as S
from common import *
import llm
model = sys.argv[1]; limit = int(sys.argv[2]) if len(sys.argv) > 2 else 10**9
SYS = """You check ONE evidence snippet for Reframe. Given a creator and the brand(s) in their post, decide whether the snippet explicitly documents a financial, ownership, sponsorship or business tie involving the creator and/or the brand (e.g. founder, owner, investor, parent company, acquired by, sponsorship, ambassador, endorsement deal, affiliate).
Return JSON only: {"tie": true or false, "relationship": "owner|cofounder|equity_investor|paid_sponsorship|brand_ambassador|affiliate|endorsement_deal|parent_company|acquired_by|regulatory_action|other|none", "subject": "entity holding the tie", "object": "counterparty entity", "quote": "exact words copied from the snippet that state it, max 200 chars"}
Rules: use ONLY the snippet text, never outside knowledge. tie=true only if the snippet itself states the relationship. If it is about a different person or company, or only mentions them in passing, return tie=false and relationship "none"."""
def toks(s): return [t for t in norm(s).split() if len(t) >= 4]
D = load(); random.seed(7)
items = []
for h, d in D.items():
    p = d['post']; ct = toks(p['name']) + [p['handle'].lower()]; bt = toks(' '.join(p['brands']))
    anyneg = []; bothneg = []
    for e in d['evidence']:
        t = norm(e['title'] + ' ' + e['text'])
        a, b = any(x in t for x in ct), any(x in t for x in bt)
        if e['id'] in d['pos']: items.append((h, e))
        elif a and b: bothneg.append((h, e))
        elif a or b: anyneg.append((h, e))
    items += random.sample(bothneg, min(4, len(bothneg))) + random.sample(anyneg, min(2, len(anyneg)))
items = items[:limit]
print(model, len(items), flush=True)
llm.chat(model, "Return {}", "{}", max_tokens=5)
res = []
for h, e in items:
    p = D[h]['post']
    user = f"Creator: {p['name']} (@{p['handle']})\nBrand(s) in post: {', '.join(p['brands'])}\nSnippet [{e['kind']}] {e['title'][:100]}:\n{e['text'][:600]}"
    parsed, raw, tm = llm.chat(model, SYS, user, max_tokens=160)
    res.append(dict(h=h, id=e['id'], kind=e['kind'], pos=e['id'] in D[h]['pos'], out=parsed, **tm))
    if len(res) % 50 == 0: print(len(res), flush=True)
json.dump(res, open(f"results/tie_{model.replace(':','_')}.json", "w"), indent=1)
w = [r['wall'] for r in res]
print(model, "median", round(S.median(w), 2), "p90", round(sorted(w)[int(.9 * len(w))], 2), "json", sum(bool(r['out']) for r in res), "/", len(res))
