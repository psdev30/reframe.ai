import re
from common import norm
REL = {"owner": "owns or founded", "cofounder": "co-founded", "equity_investor": "holds equity in", "paid_sponsorship": "is sponsored by (per the post itself)",
       "brand_ambassador": "is a brand ambassador for", "affiliate": "promotes with an affiliate/discount code for", "endorsement_deal": "has an endorsement deal with",
       "parent_company": "is the parent company of", "acquired_by": "was acquired by", "regulatory_action": "was subject to a regulatory action involving", "other": "is linked to"}
def template(findings):
    out = []
    for f in findings:
        out.append(f"{f['subject']} {REL.get(f['relationship'], 'is linked to')} {f['object']} [{f['id']}] (source says: \"{f['evidence_quote']}\").")
    return " ".join(out)
MOTIVE = re.compile(r"\b(because|in order to|motivat\w*|incentiv\w*|profit\w*|stand[s]? to gain|benefit\w* from|likely|probably|bias\w*|secretly|hidden|conflict of interest|suggests?|implies?|may be|might|could be|agenda|so that)\b", re.I)
def check(expl, findings, post):
    known = norm(" ".join(f"{f['summary']} {f['evidence_quote']} {f['subject']} {f['object']}" for f in findings) + " " + post['name'] + " " + " ".join(post['brands']) + " " + post['caption'] + " " + post['transcript'])
    sents = [s for s in re.split(r"(?<=[.!?])\s+", expl.strip()) if s]
    ids = {f['id'] for f in findings}
    uncited = [s for s in sents if not re.search(r"\[F\d+\]", s)]
    unknown = [c for c in re.findall(r"\[(F\d+)\]", expl) if c not in ids]
    clean = re.sub(r"\[F\d+\]", "", expl)
    clean_nofirst = " ".join(" ".join(x.split()[1:]) for x in re.split(r"(?<=[.!?])\s+", clean.strip()))
    words = {w for w in re.findall(r"[A-Za-z0-9$%][A-Za-z0-9$%.'-]*", clean_nofirst)}
    outside = [w for w in words if len(w) > 3 and norm(w) and norm(w) not in known and (w[0].isupper() or any(c.isdigit() for c in w)) and not re.match(r"^(The|This|That|These|Their|They|There|According|Per|Wikipedia|Source|Sources)$", w)]
    return dict(n_sent=len(sents), uncited=len(uncited), unknown_cites=len(unknown), motive=MOTIVE.findall(clean), outside_terms=outside)
