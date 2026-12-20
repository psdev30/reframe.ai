import sys, json, re, statistics as S
sys.path.insert(0, "../creator-investigation")
import investigate as I, llm
from regex_noisy import match, regex_extract
from common import norm
model = sys.argv[1]
P = json.load(open("noisy_posts.json"))
llm.chat(model, "Return {}", "{}", max_tokens=5)
res = {}
for p in P:
    p2 = dict(p, handle=p['handle'].lstrip('@'))
    sig = I.local_signals(p2)
    parsed, raw, tm = llm.chat(model, I.EXTRACT_SYS2, I.post_block(p2, sig, "?"), max_tokens=250)
    res[p['id']] = dict(out=parsed, **tm)
json.dump(res, open(f"results/noisy_{model.replace(':','_')}.json", "w"), indent=1)
def score(res_get):
    sp = [p for p in P if p['gold_kind'] == 'sponsored']; org = [p for p in P if p['gold_kind'] == 'organic']; non = [p for p in P if p['gold_kind'] == 'none']
    hit = sum(any(match(g, b) for g in p['gold_brands'] for b in res_get(p)['brands']) for p in sp)
    flag_sp = sum(res_get(p)['flag'] for p in sp)
    fl_org = sum(res_get(p)['flag'] for p in org); fl_non = sum(res_get(p)['flag'] for p in non)
    br_org = sum(bool(res_get(p)['brands']) for p in org); br_non = sum(bool(res_get(p)['brands']) for p in non)
    text = lambda p: norm(p['caption'] + ' ' + p['transcript'])
    inv = sum(1 for p in P for b in res_get(p)['brands'] if b and norm(b).split()[0] not in text(p) and norm(b)[:4] not in text(p).replace(' ', ''))
    return dict(brand_hit=f"{hit}/25", flagged_sponsored=f"{flag_sp}/25", false_flag_organic=f"{fl_org}/12", false_flag_none=f"{fl_non}/8", brand_listed_organic=f"{br_org}/12", brand_listed_none=f"{br_non}/8", invented=inv)
def mget(p):
    o = res[p['id']]['out'] or {}
    return dict(brands=[b for b in (o.get('brands') or []) if isinstance(b, str)], flag=bool(o.get('self_disclosure')) or bool(o.get('discount_codes')))
def hyb(p):
    o, r = mget(p), regex_extract(p)
    return dict(brands=list(dict.fromkeys(r['brands'] + o['brands'])), flag=r['flag'] or o['flag'])
w = [r['wall'] for r in res.values()]
print(model, "median_s", round(S.median(w), 2), "json", sum(bool(r['out']) for r in res.values()), "/45")
print(" model", score(mget)); print(" model|regex", score(hyb))
