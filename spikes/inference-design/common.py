import json, glob, os, re, sys
EV = os.path.join(os.path.dirname(__file__), "..", "creator-investigation", "eval")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "creator-investigation"))
def norm(s): return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()
def load():
    out = {}
    for f in sorted(glob.glob(f"{EV}/posts/*.json")):
        h = os.path.basename(f)[:-5]
        post = json.load(open(f))
        b = "r2b" if os.path.exists(f"{EV}/r2b/{h}.json") else "r2"
        s = "synth2b" if os.path.exists(f"{EV}/synth2b/{h}.json") else "synth2"
        res = json.load(open(f"{EV}/{b}/{h}.json"))
        syn = json.load(open(f"{EV}/{s}/{h}.json"))
        ev = res["evidence"]
        pos = {i for fd in syn["findings"] for i in fd["evidence_ids"]}
        out[h] = dict(post=post, evidence=ev, findings=syn["findings"], pos=pos, res=res, synth=syn)
    return out
