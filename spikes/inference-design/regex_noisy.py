import json, re, sys, os
sys.path.insert(0, "../creator-investigation")
import investigate as I
from common import norm
def match(a, b):
    a, b = re.sub(r"[^a-z0-9]", "", a.lower()), re.sub(r"[^a-z0-9]", "", b.lower())
    return bool(a and b) and (a[:5] in b or b[:5] in a)
def regex_extract(p):
    reads = I.sponsor_reads(p); sig = I.local_signals(p)
    brands = [r['brand'] for r in reads if r.get('brand')]
    flag = bool(reads or sig['disclosures'] or sig['codes'])
    return dict(brands=brands, flag=flag, codes=sig['codes'])
if __name__ == "__main__":
    P = json.load(open("noisy_posts.json"))
    for kind in ("sponsored", "organic", "none"):
        S = [p for p in P if p['gold_kind'] == kind]
        if kind == "sponsored":
            hit = flag = 0; miss = []
            for p in S:
                r = regex_extract(p); h = any(match(g, b) for g in p['gold_brands'] for b in r['brands']); hit += h; flag += r['flag']
                if not h: miss.append(p['id'])
            print(kind, len(S), "brand hit", hit, "flagged", flag, "miss", miss)
        else:
            fl = [p['id'] for p in S if regex_extract(p)['flag']]
            print(kind, len(S), "false flags", len(fl), fl)
