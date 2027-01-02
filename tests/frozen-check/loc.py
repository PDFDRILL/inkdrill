"""loc.py SETDIR IBEM OLD.json NEW.json: planted errors by both measures, two judges side by side.
count: the display's findings rise. place: a finding stands at the planted character's own box that the unplanted reading does not have there"""
import json,sys,collections,re,os
from confirm import confirm,J
PAD=6
n=lambda c:sum(c.get(x,0) for x in('invented','holes','swap','cell'))
mid=lambda q:((q[1]+q[3])/2,(q[2]+q[4])/2)
def spot(new,old):
    """the planted character's cell: a character the planted run has more of, standing where the other had one it has fewer of"""
    a,b=collections.Counter(x[0] for x in new),collections.Counter(x[0] for x in old); up,down=a-b,b-a; best=None
    far=lambda x,S:min((abs(mid(x)[0]-mid(y)[0])+abs(mid(x)[1]-mid(y)[1]) for y in S),default=999)
    for x in new:
        if x[0] in up:
            s=min(far(x,[y for y in old if y[0] in down]),999)-min(far(x,[y for y in old if y[0]==x[0]]),60)
            if best is None or s<best[0]: best=(s,x)
    if not best: return None
    x=best[1]; gone=[y for y in old if y[0] in down]                 # the place: its box and that of the character it replaced
    if not gone: return x
    y=min(gone,key=lambda y:abs(mid(x)[0]-mid(y)[0])+abs(mid(x)[1]-mid(y)[1]))
    if abs(mid(x)[0]-mid(y)[0])+abs(mid(x)[1]-mid(y)[1])>60: return x
    return [x[0],min(x[1],y[1]),min(x[2],y[2]),max(x[3],y[3]),max(x[4],y[4])]
def at(c,q):
    """the findings of a display at a place"""
    out=set()
    for t in c:
        if t[0]!='t': continue
        v=t[2:].split(); w=[int(x) for x in v if re.fullmatch(r'-?\d+',x)]
        if len(v)==4 and len(w)==4 and not(len(v[0])==1 and len(v[1])==1): x,y=(w[0]+w[2])/2,(w[1]+w[3])/2; kind='invented'
        else: x,y=w[-2]+PAD,w[-1]+PAD; kind=' '.join(v[:-2])
        if q[1]-PAD<=x<=q[3]+PAD and q[2]-PAD<=y<=q[4]+PAD: out.add(kind)
    return out
def table(f,S,ok):
    R=json.load(open(f)); base={r[0]:r for r in R if r[1] is None}; T=collections.OrderedDict(); none=0
    for k,kd,rec,_,_,w in R:
        if kd is None: continue
        for i,c in rec.items():
            o=base[k][2].get(i,{}); q=spot(w.get(i,[]),base[k][5].get(i,[])); none+=q is None
            hit=(n(c)>n(o),bool(q and at(c,q)-at(o,q))); t=T.setdefault(kd,collections.Counter())
            for g,on in(('all',1),('rows',i in S[k]),('right',int(i) in ok[k])):
                if on: t[g]+=1; t[g,0]+=hit[0]; t[g,1]+=hit[1]
    return T,none
if __name__=='__main__':
    D,sub,a,b=sys.argv[1:5]; I,ok=confirm(sub,D); S={}
    for k in ok: L=J.leaves(json.load(open('%s/truth/old/%s.mathpix.lines.json'%(D,k)))['pages'][0]); S[k]={str(i) for i,l in enumerate(L) if l.get('type')=='math' and J.display_rows(l['text'])}
    (A,x),(B,y)=table(a,S,ok),table(b,S,ok); print('plants without a place: old %d, new %d of %d'%(x,y,sum(t['all'] for t in A.values())))
    for g in('all','rows','right'):
        print('--',g,'| count old -> new | place old -> new')
        for kd in A: N=A[kd][g]; p=[A[kd][g,0],B[kd][g,0],A[kd][g,1],B[kd][g,1]]; print('  %-12s of %3d | %3d -> %3d | %3d -> %3d  %d%% %s%s'%(kd,N,*p,100*p[3]/max(N,1),'pass' if p[3]>=.8*N else 'FAIL',' WORSE' if p[3]<p[2] else ''))
