"""fresh.py SETDIR IBEM_SUBSET RESULT.json: the one check. Every planted kind, all displays / several rows / those right by truth; then false
character findings on the unplanted displays that truth confirms. Gate 8 of 10 per kind"""
import json,sys,os,collections
from confirm import confirm,J
S=sys.argv[1]; I,ok=confirm(sys.argv[2],S); R=json.load(open(sys.argv[3])); base={r[0]:r[2] for r in R if r[1] is None}
n=lambda c:sum(c.get(x,0) for x in('invented','holes','swap','cell'))
rows={}
for k in base:
    L=J.leaves(json.load(open('%s/truth/old/%s.mathpix.lines.json'%(S,k)))['pages'][0]); rows[k]={str(i) for i,l in enumerate(L) if l.get('type')=='math' and J.display_rows(l['text'])}
T=collections.OrderedDict()
for k,kd,rec,*_ in R:
    if kd is None or 'err' in rec: continue
    for i,c in rec.items():
        h=n(c)>n(base[k].get(i,{})); t=T.setdefault(kd,[[0,0],[0,0],[0,0]])
        for s,on in enumerate((True,i in rows[k],int(i) in ok[k])):
            if on: t[s][0]+=h; t[s][1]+=1
f=lambda a:'%d/%d %s%s'%(a[0],a[1],'%d%%'%(100*a[0]/a[1]) if a[1] else '-','' if not a[1] else ' pass' if a[0]>=.8*a[1] else ' FAIL')
print('pages',len(base),'without a display',sum(not v for v in base.values()),'| displays',sum(map(len,base.values())),'several rows',sum(map(len,rows.values())),'| right by truth',sum(map(len,ok.values())),'| pages without truth',sum(I.get(k) is None for k in base),'| errors',sum('err' in r[2] for r in R))
for kd,t in T.items(): print(kd.ljust(12),'all',f(t[0]),'| several rows',f(t[1]),'| right by truth',f(t[2]))
c=[base[k].get(str(i),{}).get('cell',0) for k in base for i in ok[k]]; print('false character findings on right displays:',sum(c),'in',sum(x>0 for x in c),'of',len(c))
