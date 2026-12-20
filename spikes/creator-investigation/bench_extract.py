import asyncio,json,glob,os,sys,time,re,statistics as S
os.environ["REFRAME_LLM"]="ollama"
model=sys.argv[1]; os.environ["REFRAME_OLLAMA_MODEL"]=model
import httpx, investigate as I
async def main():
    res={}
    async with httpx.AsyncClient() as c:
        await I.llm(c,"Return JSON {}","{}",tier="extract",max_tokens=5)
        for f in sorted(glob.glob("eval/posts/*.json")):
            h=os.path.basename(f)[:-5]; post=json.load(open(f)); tgt=post["brands"][0]; p2={k:v for k,v in post.items() if k!="brands"}
            sig=I.local_signals(p2); t=time.monotonic()
            try: ex=await I.llm(c,I.EXTRACT_SYS2,I.post_block(p2,sig,"?"),tier="extract",max_tokens=250); ok=True
            except Exception as e: ex={}; ok=False
            dt=time.monotonic()-t
            norm=lambda s:re.sub(r"[^a-z0-9]","",s.lower())
            hit=any(norm(tgt)[:5] in norm(b) or norm(b)[:5] in norm(tgt) for b in ex.get("brands",[]) if b)
            wrong=[b for b in ex.get("brands",[]) if b and not any(norm(b)[:4] in norm(post["caption"]+post["transcript"]+post["name"]) for _ in [0])]
            res[h]={"s":round(dt,2),"json_ok":ok and bool(ex),"brand_hit":hit,"brands":ex.get("brands"),"not_in_text":wrong,"codes":ex.get("discount_codes"),"self":ex.get("self_disclosure")}
    v=[x["s"] for x in res.values()]
    print(model,"median",S.median(v),"p90",sorted(v)[int(.9*29)],"json",sum(x["json_ok"] for x in res.values()),"hit",sum(x["brand_hit"] for x in res.values()),"invented",sum(bool(x["not_in_text"]) for x in res.values()))
    json.dump(res,open(f"eval/extract_{model.replace(':','_')}.json","w"),indent=1)
asyncio.run(main())
