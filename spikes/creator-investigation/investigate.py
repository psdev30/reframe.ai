#!/usr/bin/env python3
"""Reframe spike: seconds-fast creator incentive investigation.

Input: {handle, name, transcript, caption, post_date}. Output: sourced findings + explanation.
Fast path = local signals + hop-1 (creator) + hop-2 (brand) lookups in parallel, then LLM synthesis.
Deep path (--deep) = hop-3 on entities found (investors/parents) + page fetches, re-synthesized.
Throwaway feasibility code; not product code.
"""
import argparse, asyncio, base64, html, json, os, re, sys, time, urllib.parse
import httpx

UA_BROWSER = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
UA_SEC = "Reframe feasibility spike research@reframe.invalid"
T0 = 0.0
EVENTS = []
COST = {"llm_in": 0, "llm_out": 0, "llm_calls": 0, "search_calls": 0, "usd": 0.0}
PRICES = {  # USD per 1M tokens (in, out); per-search USD
    "claude-haiku-4-5": (1.0, 5.0), "claude-sonnet-4-5": (3.0, 15.0), "claude-sonnet-4-6": (3.0, 15.0),
    "gpt-4.1-mini": (0.4, 1.6), "gpt-5-mini": (0.25, 2.0), "gemini-2.5-flash": (0.3, 2.5),
}
SEARCH_PRICE = {"tavily": 0.008, "exa": 0.005, "brave": 0.005, "bing_scrape": 0.0}


def now():
    return round(time.monotonic() - T0, 3)


def emit(kind, **kw):
    ev = {"t": now(), "event": kind, **kw}
    EVENTS.append(ev)
    if os.environ.get("REFRAME_VERBOSE"):
        print(json.dumps(ev)[:300], file=sys.stderr)


def clean(x):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<.*?>", " ", x or ""))).strip()


# ---------------------------------------------------------------- local signals
DISCLOSURE_RE = re.compile(r"#(ad|sponsored|sponsor|partner|paidpartnership|paidpartner|gifted|ambassador|collab|brandpartner)\b|paid partnership with\s+@?([\w.]+)|in partnership with\s+@?([\w.]+)|sponsored by\s+@?([\w.]+)", re.I)
CODE_RE = re.compile(r"\b(?:promo\s+code|discount\s+code|use\s+code|code)\s*[:\"']?\s*([A-Z0-9]{3,20})\b", re.I)
URL_RE = re.compile(r"(https?://[^\s)\]]+|\b[a-z0-9-]+\.(?:com|co|io|shop|ly|link|me|gg|tv|store)(?:/[^\s)]*)?)", re.I)
MENTION_RE = re.compile(r"@([A-Za-z0-9_.]{2,30})")


def local_signals(post):
    text = f"{post.get('caption','')}\n{post.get('transcript','')}"
    disc = []
    for m in DISCLOSURE_RE.finditer(post.get("caption", "")):
        disc.append(m.group(0))
    codes = sorted({c.upper() for c in CODE_RE.findall(text) if not c.isdigit() or len(c) > 3})
    urls = sorted({u.rstrip(".,!") for u in URL_RE.findall(text)})
    mentions = sorted({m.rstrip(".") for m in MENTION_RE.findall(text)} - {post["handle"]})
    return {"disclosures": disc, "codes": codes, "urls": urls, "mentions": mentions}


# ---------------------------------------------------------------- evidence store
class Evidence:
    def __init__(self):
        self.items, self.seen = [], set()

    def add(self, kind, url, title, text, date=None, query=None):
        key = (url, (text or "")[:80])
        if not url or key in self.seen:
            return
        self.seen.add(key)
        eid = f"E{len(self.items)+1}"
        self.items.append({"id": eid, "kind": kind, "url": url, "title": clean(title)[:200],
                           "text": clean(text)[:1500], "date": date, "query": query, "t": now()})
        return eid


# ---------------------------------------------------------------- search providers
async def search(client, ev, query, kind="web", n=5):
    prov = os.environ.get("REFRAME_SEARCH") or ("tavily" if os.environ.get("TAVILY_API_KEY") else "exa" if os.environ.get("EXA_API_KEY") else "brave" if os.environ.get("BRAVE_API_KEY") else "bing_scrape")
    t = now()
    try:
        COST["search_calls"] += 1
        COST["usd"] += SEARCH_PRICE.get(prov, 0)
        if prov == "tavily":
            r = await client.post("https://api.tavily.com/search", timeout=8, headers={"Authorization": f"Bearer {os.environ['TAVILY_API_KEY']}"},
                                  json={"query": query, "max_results": n, "search_depth": "basic", "include_answer": False})
            r.raise_for_status()
            res = [(x["url"], x.get("title", ""), x.get("content", ""), x.get("published_date")) for x in r.json().get("results", [])]
        elif prov == "exa":
            r = await client.post("https://api.exa.ai/search", timeout=8, headers={"x-api-key": os.environ["EXA_API_KEY"]},
                                  json={"query": query, "numResults": n, "type": "fast", "contents": {"highlights": {"numSentences": 3, "highlightsPerUrl": 2}}})
            r.raise_for_status()
            res = [(x["url"], x.get("title") or "", " ... ".join(x.get("highlights") or []), (x.get("publishedDate") or "")[:10] or None) for x in r.json().get("results", [])]
        elif prov == "brave":
            r = await client.get("https://api.search.brave.com/res/v1/web/search", timeout=8, params={"q": query, "count": n, "extra_snippets": "true"},
                                 headers={"X-Subscription-Token": os.environ["BRAVE_API_KEY"], "Accept": "application/json"})
            r.raise_for_status()
            res = [(x["url"], x.get("title", ""), " ".join([x.get("description", "")] + x.get("extra_snippets", [])), x.get("page_age", "")[:10] or None)
                   for x in r.json().get("web", {}).get("results", [])]
        else:
            res = await bing_scrape(client, query, n)
    except Exception as e:
        emit("lookup_error", source=prov, query=query, error=str(e)[:200])
        return []
    ids = [ev.add(kind, u, ti, tx, d, query) for u, ti, tx, d in res]
    emit("lookup_done", source=prov, query=query, n=len(res), dt=round(now() - t, 3))
    return ids


async def bing_scrape(client, query, n):
    for attempt in range(2):
        r = await client.get("https://www.bing.com/search", params={"q": query, "setlang": "en", "cc": "US"}, timeout=8,
                             headers={"User-Agent": UA_BROWSER, "Accept-Language": "en-US"})
        if '<li class="b_algo"' in r.text:
            break
        await asyncio.sleep(0.5)
    out = []
    for blk in r.text.split('<li class="b_algo"')[1:]:
        m = re.search(r'<h2[^>]*><a[^>]*href="([^"]+)"[^>]*>(.*?)</a>', blk, re.S)
        sn = re.search(r"<p[^>]*>(.*?)</p>", blk, re.S)
        if not m:
            continue
        u = html.unescape(m.group(1))
        uu = re.search(r"[?&]u=a1([^&]+)", u)
        if uu:
            s = uu.group(1) + "=" * (-len(uu.group(1)) % 4)
            u = base64.urlsafe_b64decode(s).decode(errors="ignore")
        out.append((u, clean(m.group(2)), clean(sn.group(1)) if sn else "", None))
    return out[:n]


# ---------------------------------------------------------------- free structured sources
BIZ_KW = re.compile(r"found|co-found|owner|owns|stake|invest|equity|ambassador|endorse|partnership|sponsor|acquir|brand|company|launched|venture|SEC|settle|paid|deal|line of|shareholder|backed|valuation|parent", re.I)


async def wikipedia(client, ev, title_query, kind, extra_terms=()):
    t = now()
    try:
        r = await client.get("https://en.wikipedia.org/w/api.php", timeout=6, headers={"User-Agent": UA_SEC},
                             params={"action": "query", "generator": "search", "gsrsearch": title_query, "gsrlimit": 1,
                                     "prop": "extracts|info", "explaintext": 1, "inprop": "url", "format": "json", "redirects": 1})
        pages = (r.json().get("query") or {}).get("pages") or {}
        ids = []
        for p in pages.values():
            txt = p.get("extract", "")
            paras = [x for x in re.split(r"\n+", txt) if len(x) > 60]
            terms = [t.lower() for t in extra_terms if t]
            keep = paras[:1] + [x for x in paras[1:] if BIZ_KW.search(x) and (not terms or any(tt in x.lower() for tt in terms) or len(terms) == 0)]
            if len(keep) < 3:
                keep += [x for x in paras[1:] if BIZ_KW.search(x) and x not in keep][:6]
            for i, para in enumerate(keep[:10]):
                ids.append(ev.add(kind, p.get("fullurl"), f"Wikipedia: {p.get('title')}", para, p.get("touched", "")[:10] or None, title_query))
        emit("lookup_done", source="wikipedia", query=title_query, n=len(ids), dt=round(now() - t, 3))
        return ids
    except Exception as e:
        emit("lookup_error", source="wikipedia", query=title_query, error=str(e)[:200])
        return []


WD_PROPS = {"P127": "owned by", "P749": "parent organization", "P112": "founded by", "P1830": "owner of", "P355": "subsidiary"}


async def wikidata(client, ev, entity, kind):
    t = now()
    try:
        r = await client.get("https://www.wikidata.org/w/api.php", timeout=6, headers={"User-Agent": UA_SEC},
                             params={"action": "wbsearchentities", "search": entity, "language": "en", "format": "json", "limit": 1})
        hits = r.json().get("search") or []
        if not hits:
            return []
        qid = hits[0]["id"]
        r = await client.get(f"https://www.wikidata.org/wiki/Special:EntityData/{qid}.json", timeout=6, headers={"User-Agent": UA_SEC})
        ent = r.json()["entities"][qid]
        claims = ent.get("claims", {})
        refs = []
        for pid, label in WD_PROPS.items():
            for c in claims.get(pid, [])[:5]:
                v = c["mainsnak"].get("datavalue", {}).get("value", {})
                if isinstance(v, dict) and v.get("id"):
                    q = c.get("qualifiers", {})
                    start = (q.get("P580", [{}])[0].get("datavalue", {}).get("value", {}).get("time", "") or "")[1:11]
                    end = (q.get("P582", [{}])[0].get("datavalue", {}).get("value", {}).get("time", "") or "")[1:11]
                    refs.append((label, v["id"], start, end))
        if refs:
            ids_needed = "|".join({x[1] for x in refs})
            r = await client.get("https://www.wikidata.org/w/api.php", timeout=6, headers={"User-Agent": UA_SEC},
                                 params={"action": "wbgetentities", "ids": ids_needed, "props": "labels", "languages": "en", "format": "json"})
            labels = {k: v.get("labels", {}).get("en", {}).get("value", k) for k, v in r.json().get("entities", {}).items()}
            name = ent.get("labels", {}).get("en", {}).get("value", entity)
            desc = ent.get("descriptions", {}).get("en", {}).get("value", "")
            facts = "; ".join(f"{label}: {labels.get(q, q)}" + (f" (from {s})" if s else "") + (f" (until {e})" if e else "") for label, q, s, e in refs)
            ev.add(kind, f"https://www.wikidata.org/wiki/{qid}", f"Wikidata: {name}", f"{name} ({desc}). {facts}", None, entity)
        emit("lookup_done", source="wikidata", query=entity, n=len(refs), dt=round(now() - t, 3))
    except Exception as e:
        emit("lookup_error", source="wikidata", query=entity, error=str(e)[:200])
    return []


async def edgar(client, ev, phrase, kind, n=4):
    t = now()
    try:
        r = await client.get("https://efts.sec.gov/LATEST/search-index", timeout=6, headers={"User-Agent": UA_SEC},
                             params={"q": f'"{phrase}"'})
        hits = r.json().get("hits", {}).get("hits", [])
        for h in hits[:n]:
            s = h["_source"]
            adsh, fname = h["_id"].split(":", 1)
            cik = (s.get("ciks") or ["0"])[0].lstrip("0")
            url = f"https://www.sec.gov/Archives/edgar/data/{cik}/{adsh.replace('-', '')}/{fname}"
            ev.add(kind, url, f"SEC EDGAR {s.get('form')} {', '.join(s.get('display_names') or [])}",
                   f'SEC filing (form {s.get("form")}, filed {s.get("file_date")}) by {", ".join(s.get("display_names") or [])} mentions "{phrase}". Full-text match only; filing contents not read in fast path.',
                   s.get("file_date"), phrase)
        emit("lookup_done", source="edgar", query=phrase, n=min(n, len(hits)), dt=round(now() - t, 3))
    except Exception as e:
        emit("lookup_error", source="edgar", query=phrase, error=str(e)[:200])


AFFILIATE_HINTS = re.compile(r"[?&](ref|aff|affiliate|tag|utm_source|utm_campaign|irclickid|clickid|sca_ref|discount|code|rfsn)=|/discount/|amzn\.to|bit\.ly|linktr\.ee|shopmy|ltk|liketoknow|go\.|impact\.com|rakuten|skimresources|howl", re.I)


async def resolve_url(client, ev, url, handle):
    t = now()
    u = url if url.startswith("http") else "https://" + url
    try:
        r = await client.get(u, timeout=5, follow_redirects=True, headers={"User-Agent": UA_BROWSER})
        chain = [str(h.url) for h in r.history] + [str(r.url)]
        title = clean((re.search(r"<title[^>]*>(.*?)</title>", r.text[:20000], re.S | re.I) or [None, ""])[1])
        aff = [c for c in chain if AFFILIATE_HINTS.search(c)]
        ev.add("link_resolution", str(r.url), f"Resolved link from @{handle}'s post: {u}",
               f"Link {u} resolves via {len(chain)-1} redirect(s) to {r.url} (page title: {title[:100]}). Affiliate/tracking markers: {aff or 'none detected'}.", None, u)
        emit("lookup_done", source="resolve_url", query=u, dt=round(now() - t, 3))
    except Exception as e:
        emit("lookup_error", source="resolve_url", query=u, error=str(e)[:200])


# ---------------------------------------------------------------- LLM
OLLAMA_MODEL = os.environ.get("REFRAME_OLLAMA_MODEL", "qwen3.5:9b")


def llm_model(tier):
    if os.environ.get("REFRAME_LLM") == "ollama":
        return "ollama", OLLAMA_MODEL
    if os.environ.get("ANTHROPIC_API_KEY"):
        return "anthropic", os.environ.get(f"REFRAME_{tier.upper()}_MODEL", "claude-haiku-4-5")
    if os.environ.get("OPENAI_API_KEY"):
        return "openai", os.environ.get(f"REFRAME_{tier.upper()}_MODEL", "gpt-4.1-mini")
    if os.environ.get("GEMINI_API_KEY"):
        return "gemini", os.environ.get(f"REFRAME_{tier.upper()}_MODEL", "gemini-2.5-flash")
    return None, None


async def llm(client, system, user, tier="synth", max_tokens=2500):
    prov, model = llm_model(tier)
    if not prov:
        raise RuntimeError("no LLM key (ANTHROPIC_API_KEY / OPENAI_API_KEY / GEMINI_API_KEY)")
    t = now()
    if prov == "ollama":
        r = await client.post("http://127.0.0.1:11434/api/chat", timeout=300,
                              json={"model": model, "stream": False, "think": False, "format": "json",
                                    "options": {"temperature": 0, "num_ctx": 4096, "num_predict": max_tokens},
                                    "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]})
        r.raise_for_status()
        j = r.json()
        out = j["message"]["content"]
        tin, tout = j.get("prompt_eval_count", 0), j.get("eval_count", 0)
        emit("ollama_timing", tier=tier, load_s=j.get("load_duration", 0) / 1e9, prompt_s=j.get("prompt_eval_duration", 0) / 1e9, gen_s=j.get("eval_duration", 0) / 1e9)
    elif prov == "anthropic":
        r = await client.post("https://api.anthropic.com/v1/messages", timeout=60,
                              headers={"x-api-key": os.environ["ANTHROPIC_API_KEY"], "anthropic-version": "2023-06-01"},
                              json={"model": model, "max_tokens": max_tokens, "system": system, "temperature": 0,
                                    "messages": [{"role": "user", "content": user}]})
        r.raise_for_status()
        j = r.json()
        out = "".join(b.get("text", "") for b in j["content"])
        tin, tout = j["usage"]["input_tokens"], j["usage"]["output_tokens"]
    else:
        base = "https://api.openai.com/v1" if prov == "openai" else "https://generativelanguage.googleapis.com/v1beta/openai"
        key = os.environ["OPENAI_API_KEY" if prov == "openai" else "GEMINI_API_KEY"]
        r = await client.post(f"{base}/chat/completions", timeout=60, headers={"Authorization": f"Bearer {key}"},
                              json={"model": model, "max_tokens": max_tokens, "temperature": 0, "response_format": {"type": "json_object"},
                                    "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]})
        r.raise_for_status()
        j = r.json()
        out = j["choices"][0]["message"]["content"]
        tin, tout = j["usage"]["prompt_tokens"], j["usage"]["completion_tokens"]
    COST["llm_calls"] += 1
    COST["llm_in"] += tin
    COST["llm_out"] += tout
    pin, pout = PRICES.get(model, (3.0, 15.0))
    COST["usd"] += tin / 1e6 * pin + tout / 1e6 * pout
    emit("llm_done", tier=tier, model=model, dt=round(now() - t, 3), tin=tin, tout=tout)
    m = re.search(r"\{.*\}", out, re.S)
    return json.loads(m.group(0)) if m else {}


EXTRACT_SYS = """You extract the commercial subject of a social media post. Return JSON only:
{"brands": [up to 3 brand/company/product names promoted or praised, most prominent first], "product": "short product description or null", "claims": [up to 2 short claims made about the product]}
Only list names that literally appear in (or are unambiguously referred to by) the caption/transcript/mentions/codes. Return empty lists if the post promotes nothing."""

EXTRACT_SYS2 = """Extract from a social media post. Return JSON only: {"speaker": "creator name", "brands": ["brand names promoted, max 3"], "claims": ["max 2 short claims"], "lookup_terms": ["max 4 search phrases combining creator and brand"], "self_disclosure": true/false, "discount_codes": []}. Use only names present in the text; empty lists if none. self_disclosure is true only if the text says it is an ad/sponsored/paid partnership or "brought to you by"."""

SYNTH_SYS = """You are the evidence synthesizer for Reframe, which tells viewers who financially benefits from what a creator says.
You receive a post and a numbered evidence list (search snippets, Wikipedia paragraphs, Wikidata facts, SEC filing hits, link resolutions, and the post's own disclosure text).
Return JSON only:
{"findings":[{"id":"F1","relationship":"owner|cofounder|equity_investor|paid_sponsorship|brand_ambassador|affiliate|endorsement_deal|parent_company|acquired_by|regulatory_action|other",
  "subject":"who has the tie (creator or an entity)","object":"the counterparty entity","entities":["..."],
  "summary":"one factual sentence","evidence_ids":["E3"],"evidence_quote":"verbatim span (<=200 chars) copied from one cited evidence item that states the fact",
  "dates":{"start":"YYYY or YYYY-MM or null","end":"... or null","as_of":"date of the source if known or null"},
  "status":"documented|inferred","strength":"strong|moderate|weak",
  "relevant_to_post":true/false,"active_at_post_date":"yes|no|unknown","supports":["F#",...]}],
 "explanation":"2-4 plain-language sentences for a viewer. Every sentence must end with citations like [F1]. Cite only findings above.",
 "not_found":"one sentence naming what was checked but not found (never imply the creator is clean)"}
Rules:
- A finding is DOCUMENTED only if a cited evidence item explicitly states the relationship. evidence_quote must be copied verbatim from that item.
- INFERRED findings are only allowed as a labeled chain built from documented findings (list them in "supports"); phrase them as "possible" and never as fact.
- Never state or imply a motive, intent, dishonesty or wrongdoing unless a cited evidence item documents it (e.g. a regulator's finding). Do not say a creator promotes something "because" of a tie.
- Strength: strong = primary source (company/SEC/regulator/creator's own disclosure) or multiple reputable outlets; moderate = one reputable outlet or Wikipedia; weak = single low-quality or ambiguous source.
- Prefer findings about the brand(s) in this post. Include other material financial ties of the creator only if documented, mark relevant_to_post=false.
- Use active_at_post_date against the post date (e.g. a stake sold before the post date => "no").
- Ignore evidence about a different person with a similar name.
- If nothing is documented, return an empty findings list. Max 8 findings, most relevant first."""


def evidence_block(ev, ids=None):
    items = [e for e in ev.items if ids is None or e["id"] in ids]
    lim = 700
    if os.environ.get("REFRAME_LLM") == "ollama":
        lim = 260
        order = ["post_disclosure", "brand_wikidata", "link_resolution", "creator_brand", "creator_ventures", "creator_sponsors", "brand_ownership", "creator_wiki", "brand_wiki", "regulatory", "sec_fulltext", "discount_code"]
        items = sorted(items, key=lambda e: order.index(e["kind"]) if e["kind"] in order else 99)
        seen, keep = {}, []
        for e in items:
            if seen.get(e["kind"], 0) < 3 and len(keep) < 14:
                seen[e["kind"]] = seen.get(e["kind"], 0) + 1
                keep.append(e)
        items = keep
    return "\n".join(f"[{e['id']}] ({e['kind']}; {e['date'] or 'n.d.'}) {e['title'][:60]} <{e['url'][:70]}>\n    {e['text'][:lim]}" for e in items)


def post_block(post, sig, brands):
    return (f"POST by @{post['handle']} ({post.get('name')}), posted {post.get('post_date','unknown date')}\n"
            f"Caption: {post.get('caption','')}\nTranscript: {post.get('transcript','')}\n"
            f"Detected signals: {json.dumps(sig)}\nBrands in post: {brands}\n")


def norm(s):
    return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()


def validate(result, ev):
    """Guardrails: URLs come only from cited evidence; quotes must appear in cited evidence; explanation cites only real findings."""
    by_id = {e["id"]: e for e in ev.items}
    kept, dropped = [], []
    for f in result.get("findings", []) or []:
        cited = [by_id[i] for i in f.get("evidence_ids", []) if i in by_id]
        if not cited:
            dropped.append({**f, "drop_reason": "no valid evidence ids"}); continue
        q = norm(f.get("evidence_quote"))
        quote_ok = bool(q) and any(q in norm(e["text"]) or q in norm(e["title"]) for e in cited)
        if not quote_ok and q:
            words = q.split()
            quote_ok = any(sum(w in norm(e["text"]) for w in words) / max(1, len(words)) > 0.85 for e in cited)
        f["quote_verified"] = quote_ok
        if f.get("status") == "documented" and not quote_ok:
            f["strength"] = "weak"
            f["guardrail_note"] = "quote not found verbatim in cited evidence; downgraded"
        f["sources"] = [{"url": e["url"], "title": e["title"], "date": e["date"], "kind": e["kind"]} for e in cited]
        kept.append(f)
    ids = {f["id"] for f in kept}
    expl = result.get("explanation") or ""
    bad = [c for c in re.findall(r"\[(F\d+)\]", expl) if c not in ids]
    sentences = [s for s in re.split(r"(?<=[.!?])\s+", expl.strip()) if s]
    uncited = [s for s in sentences if not re.search(r"\[F\d+\]", s)]
    return {"findings": kept, "dropped": dropped, "explanation": expl, "not_found": result.get("not_found"),
            "explanation_checks": {"unknown_citations": bad, "uncited_sentences": uncited}}


async def synthesize(client, post, sig, brands, ev, tier, label):
    user = post_block(post, sig, brands) + "\nEVIDENCE:\n" + evidence_block(ev)
    try:
        res = await llm(client, SYNTH_SYS, user, tier=tier)
    except Exception as e:
        emit("llm_error", tier=tier, error=str(e)[:300])
        return {"findings": [], "dropped": [], "explanation": "", "error": str(e)[:300]}
    out = validate(res, ev)
    out["evidence_count"] = len(ev.items)
    for f in out["findings"]:
        emit("finding", stage=label, id=f["id"], relationship=f.get("relationship"), object=f.get("object"))
    emit(f"synth_done", stage=label, n=len(out["findings"]))
    return out


# ---------------------------------------------------------------- pipeline
async def fast_path(post, deep=False, no_llm=False):
    global T0
    T0 = time.monotonic()
    EVENTS.clear()
    for k in COST: COST[k] = 0 if k != "usd" else 0.0
    name, handle = post.get("name") or post["handle"], post["handle"]
    sig = local_signals(post)
    ev = Evidence()
    instant = []
    for d in sig["disclosures"]:
        eid = ev.add("post_disclosure", f"https://www.instagram.com/{handle}/", f"Disclosure in @{handle}'s caption", f"Caption contains disclosure marker: {d}", post.get("post_date"))
        instant.append({"id": f"D{len(instant)+1}", "relationship": "paid_sponsorship", "subject": name, "object": (sig["mentions"] or ["unspecified brand"])[0],
                        "summary": f"The post itself carries a disclosure marker ({d}).", "evidence_ids": [eid], "status": "documented", "strength": "strong",
                        "relevant_to_post": True, "active_at_post_date": "yes", "sources": [{"url": f"https://www.instagram.com/{handle}/", "kind": "post_disclosure"}]})
        emit("finding", stage="local", id=instant[-1]["id"], relationship="paid_sponsorship")
    async with httpx.AsyncClient(http2=False, limits=httpx.Limits(max_connections=40)) as client:
        mention_terms = " ".join(sig["mentions"][:2])
        hop1 = [
            search(client, ev, f'"{name}" founder OR co-founder OR owner OR stake brand company', "creator_ventures"),
            search(client, ev, f'"{name}" sponsorship OR "brand ambassador" OR "paid partnership" OR endorsement deal {mention_terms}', "creator_sponsors"),
            search(client, ev, f'"{name}" SEC OR FTC settlement OR charged promoting undisclosed payment', "regulatory"),
            wikipedia(client, ev, name, "creator_wiki"),
            edgar(client, ev, name, "sec_fulltext"),
        ] + [search(client, ev, f'"{c}" discount code', "discount_code", n=3) for c in sig["codes"][:2]] \
          + [resolve_url(client, ev, u, handle) for u in sig["urls"][:3]]
        brands_task = asyncio.create_task(extract_brands(client, post, sig, no_llm))
        hop1_task = asyncio.gather(*hop1)

        brands = await brands_task
        emit("brands", brands=brands)
        hop2 = []
        for b in brands[:2]:
            hop2 += [search(client, ev, f'"{name}" "{b}" owner OR founder OR investor OR partnership OR sponsored OR ambassador', "creator_brand"),
                     search(client, ev, f'"{b}" parent company OR acquired OR investors OR owned by', "brand_ownership"),
                     wikidata(client, ev, b, "brand_wikidata"),
                     wikipedia(client, ev, f"{b} brand company", "brand_wiki", extra_terms=[b, name.split()[-1]])]
        hop2_task = asyncio.gather(*hop2)
        await hop1_task
        emit("hop1_done", evidence=len(ev.items))
        early = None
        if not no_llm:
            early_task = asyncio.create_task(synthesize(client, post, sig, brands, ev, "early", "early"))
        await hop2_task
        emit("hop2_done", evidence=len(ev.items))
        if no_llm:
            final = {"findings": [], "explanation": "", "note": "no LLM key: lookup-only run"}
        else:
            early = await early_task
            final = await synthesize(client, post, sig, brands, ev, "synth", "final")
        emit("fast_done")
        deep_out = None
        if deep and not no_llm:
            deep_out = await deep_path(client, post, sig, brands, ev, final)
            emit("deep_done")
    times = {"first_finding_any": next((e["t"] for e in EVENTS if e["event"] == "finding"), None),
             "first_web_finding": next((e["t"] for e in EVENTS if e["event"] == "finding" and e.get("stage") != "local"), None),
             "hop1_done": next((e["t"] for e in EVENTS if e["event"] == "hop1_done"), None),
             "hop2_done": next((e["t"] for e in EVENTS if e["event"] == "hop2_done"), None),
             "fast_done": next((e["t"] for e in EVENTS if e["event"] == "fast_done"), None),
             "deep_done": next((e["t"] for e in EVENTS if e["event"] == "deep_done"), None)}
    return {"input": post, "signals": sig, "brands": brands, "disclosure_findings": instant,
            "early": early, "fast": final, "deep": deep_out, "timings_s": times, "cost": dict(COST),
            "providers": {"search": os.environ.get("REFRAME_SEARCH") or ("tavily" if os.environ.get("TAVILY_API_KEY") else "exa" if os.environ.get("EXA_API_KEY") else "brave" if os.environ.get("BRAVE_API_KEY") else "bing_scrape"),
                          "llm": llm_model("synth")}, "evidence": ev.items, "events": EVENTS[:]}


async def extract_brands(client, post, sig, no_llm):
    if post.get("brands"):
        return post["brands"]
    heur = [m for m in sig["mentions"]][:3]
    if no_llm:
        return heur
    try:
        r = await llm(client, EXTRACT_SYS, post_block(post, sig, "?"), tier="extract", max_tokens=300)
        return [b for b in (r.get("brands") or []) if b][:3] or heur
    except Exception as e:
        emit("llm_error", tier="extract", error=str(e)[:200])
        return heur


async def deep_path(client, post, sig, brands, ev, fast):
    ents = []
    for f in fast.get("findings", []):
        for x in [f.get("object")] + (f.get("entities") or []):
            if x and x not in ents and norm(x) != norm(post.get("name")):
                ents.append(x)
    ents = ents[:4]
    tasks = []
    for e in ents:
        tasks += [search(client, ev, f'"{e}" investors OR "funding round" OR "led by" OR stake', "deep_investors"),
                  search(client, ev, f'"{e}" parent company OR subsidiary OR acquired by OR agency', "deep_parent"),
                  edgar(client, ev, e, "deep_sec", n=3)]
    tasks += [search(client, ev, f'"{post.get("name")}" podcast OR newsletter sponsors', "deep_podcast")]
    await asyncio.gather(*tasks)
    return await synthesize(client, post, sig, brands, ev, "synth", "deep")


def main():
    ap = argparse.ArgumentParser(description="Reframe creator incentive investigation (spike)")
    ap.add_argument("--handle"); ap.add_argument("--name"); ap.add_argument("--caption", default="")
    ap.add_argument("--transcript", default=""); ap.add_argument("--post-date", default=None)
    ap.add_argument("--json", help="input JSON file with handle/name/caption/transcript/post_date")
    ap.add_argument("--deep", action="store_true"); ap.add_argument("--no-llm", action="store_true")
    ap.add_argument("--out", help="write full result JSON here")
    ap.add_argument("--finalize", nargs=2, metavar=("RESULT_JSON", "FINDINGS_JSON"), help="validate agent-written findings against saved evidence (no network)")
    a = ap.parse_args()
    if a.finalize:
        res = json.load(open(a.finalize[0])); ev = Evidence(); ev.items = res["evidence"]
        out = validate(json.load(open(a.finalize[1])), ev)
        res["agent_synthesis"] = out
        json.dump(res, open(a.finalize[0], "w"), indent=2)
        print(json.dumps({"findings": len(out["findings"]), "dropped": len(out["dropped"]), "checks": out["explanation_checks"],
                          "unverified_quotes": [f["id"] for f in out["findings"] if not f.get("quote_verified")]}))
        return
    post = json.load(open(a.json)) if a.json else {"handle": a.handle, "name": a.name, "caption": a.caption, "transcript": a.transcript, "post_date": a.post_date}
    res = asyncio.run(fast_path(post, deep=a.deep, no_llm=a.no_llm))
    if a.out:
        json.dump(res, open(a.out, "w"), indent=2)
    view = {k: res[k] for k in ("brands", "disclosure_findings", "timings_s", "cost", "providers")}
    view["findings"] = [{k: f.get(k) for k in ("id", "relationship", "subject", "object", "summary", "status", "strength", "dates", "active_at_post_date", "relevant_to_post", "quote_verified")} | {"sources": [s["url"] for s in f["sources"]]} for f in (res["deep"] or res["fast"]).get("findings", [])]
    view["explanation"] = (res["deep"] or res["fast"]).get("explanation")
    print(json.dumps(view, indent=2))


if __name__ == "__main__":
    main()
