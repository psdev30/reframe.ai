import asyncio, json, glob, os, sys, time, statistics
os.environ["REFRAME_LLM"]="ollama"
import httpx, investigate as I
async def main():
    handles=sorted(os.path.basename(f)[:-5] for f in glob.glob("eval/results/*.json"))
    async with httpx.AsyncClient() as c:
        # warm-up (model load excluded from per-call stats, reported separately)
        t=time.monotonic(); await I.llm(c,"Return JSON {}","{}",tier="extract",max_tokens=5); warm=time.monotonic()-t
        out={"warmup_s":round(warm,2),"items":{}}
        for h in handles:
            post=json.load(open(f"eval/posts/{h}.json")); post_nobrands={k:v for k,v in post.items() if k!="brands"}
            res=json.load(open(f"eval/results/{h}.json"))
            sig=I.local_signals(post)
            I.EVENTS.clear(); I.T0=time.monotonic()
            t=time.monotonic()
            try: ex=await I.llm(c,I.EXTRACT_SYS2,I.post_block(post_nobrands,sig,"?"),tier="extract",max_tokens=250); ok1=True
            except Exception as e: ex={"err":str(e)[:100]}; ok1=False
            t1=time.monotonic()-t
            ev=I.Evidence(); ev.items=res["evidence"]
            t=time.monotonic()
            try: sy=await I.llm(c,I.SYNTH_SYS,I.post_block(post,sig,post["brands"])+"\nEVIDENCE:\n"+I.evidence_block(ev),tier="synth",max_tokens=900); ok3=True
            except Exception as e: sy={"err":str(e)[:100]}; ok3=False
            t3=time.monotonic()-t
            tim=[e for e in I.EVENTS if e["event"]=="ollama_timing"]
            out["items"][h]={"extract":ex,"extract_s":round(t1,2),"extract_json_ok":ok1 and "err" not in ex,"synth":sy,"synth_s":round(t3,2),"synth_json_ok":ok3 and "err" not in sy,"timing":tim}
            print(h,round(t1,1),round(t3,1),flush=True)
        json.dump(out,open("eval/ollama_bench.json","w"),indent=1)
asyncio.run(main())
