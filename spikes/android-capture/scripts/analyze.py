import re,sys,statistics as st
L=open(sys.argv[1]).read().splitlines()
def kv(l):
    t=int(re.search(r't=(\d+)',l).group(1)); k=re.search(r'kind=(\w+)',l).group(1); return t,k,l
ev=[kv(l) for l in L if 't=' in l and 'kind=' in l]
plays=[(t,re.search(r'handle=(\S+)',l).group(1)) for t,k,l in ev if k=='play']
chg=[(t,re.search(r'to=(\S+)',l).group(1)) for t,k,l in ev if k=='reel_change']
lags=[]
for t,h in plays:
    c=[x for x in chg if x[1]==h and x[0]>=t-50]
    if c: lags.append(c[0][0]-t)
print("reels played",len(plays),"a11y detected",len(lags),"lag ms median/p90/max",st.median(lags),sorted(lags)[int(.9*len(lags))-1],max(lags))
def truth(t):
    cur=None
    for pt,h in plays:
        if pt<=t: cur=h
    return cur
dur=[(plays[i+1][0]-plays[i][0]) for i in range(len(plays)-1)]
print("dwell ms (min/median/max)",min(dur),st.median(dur),max(dur))
# partial attribution
P=[(t,re.search(r'handle=(\S+)',l).group(1),re.search(r'text=(.*?) peak=',l).group(1)) for t,k,l in ev if k=='partial']
wrong=sum(1 for t,h,_ in P if h!=truth(t)); print("partials",len(P),"label!=truth",wrong)
# first partial after each play, and first partial that has new text
for i,(pt,h) in enumerate(plays):
    nxt=plays[i+1][0] if i+1<len(plays) else 10**12
    ps=[(t,hh,tx) for t,hh,tx in P if pt<=t<nxt]
    print(h,"dwell",(nxt-pt) if nxt<10**12 else None,"partials",len(ps),"first_partial_after_play_ms",(ps[0][0]-pt) if ps else None,"first_text",(ps[0][2][:40] if ps else None))
