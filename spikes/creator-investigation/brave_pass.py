import asyncio,httpx,json,glob,sys,time,os
import investigate as I
async def main():
    ok=0;n429=0;rows={}
    async with httpx.AsyncClient() as c:
        for f in sorted(glob.glob('eval/r2/*.json')):
            h=os.path.basename(f)[:-5];d=json.load(open(f))
            brand=(d['brands'] or [json.load(open(f'eval/posts/{h}.json'))['brands'][0]])[0]
            name=d['input'].get('name') or h
            q=f'"{name}" "{brand}" sponsor promo code'
            t=time.monotonic()
            try:
                r=await I.brave_scrape(c,q,5); ok+=1
                ev=I.Evidence(); ev.items=d['evidence']
                for u,ti,tx,dt in r: ev.add('brave_sponsor',u,ti,tx,dt,q)
                d['evidence']=ev.items; json.dump(d,open(f,'w'),indent=2)
                rows[h]=len(r)
            except Exception as e:
                n429+=1; rows[h]=str(e)[:30]
            print(h,rows[h],round(time.monotonic()-t,2),flush=True)
            await asyncio.sleep(7)
    print('ok',ok,'fail',n429)
asyncio.run(main())
