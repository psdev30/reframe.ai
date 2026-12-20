import json, re, time, httpx
URL = "http://127.0.0.1:11434/api/chat"
def chat(model, system, user, max_tokens=300, ctx=4096, fmt=True):
    t = time.monotonic()
    body = {"model": model, "stream": False, "think": False,
            "options": {"temperature": 0, "num_ctx": ctx, "num_predict": max_tokens},
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
    if fmt: body["format"] = "json"
    r = httpx.post(URL, json=body, timeout=300)
    if r.status_code != 200 and "think" in r.text:
        body.pop("think"); r = httpx.post(URL, json=body, timeout=300)
    r.raise_for_status(); j = r.json()
    out = j["message"]["content"]
    m = re.search(r"\{.*\}", out, re.S)
    try: parsed = json.loads(m.group(0)) if m else None
    except Exception: parsed = None
    return parsed, out, dict(wall=time.monotonic() - t, tin=j.get("prompt_eval_count", 0), tout=j.get("eval_count", 0),
                             prompt_s=j.get("prompt_eval_duration", 0) / 1e9, gen_s=j.get("eval_duration", 0) / 1e9, load_s=j.get("load_duration", 0) / 1e9)
