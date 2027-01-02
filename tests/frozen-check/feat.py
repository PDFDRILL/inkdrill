"""feat.py SET OUT: per character of every maths line, on the right reading and with one plant per line: size and shape against the page's ink"""
import sys,os,json,glob,re,io,random,collections,copy
from multiprocessing import Pool
H=os.path.expanduser('~/ctandrill/work/ctan-cases/judge'); os.chdir(H); sys.path.insert(0,'src-a20')
from inkdrill import scanjudge as S, judge as J
from inkdrill.raster import InkMask
from inkdrill import classify, pnmio
CUTS=(128,170,200)
T=os.path.expanduser('~/drillgroup/data/ibm-truth/%s/'%sys.argv[1])
PL={'e to c':(r'(?<![A-Za-z\\{])e(?![A-Za-z])','c'),'= to -':(r'(?<![_^{\\&])(?:=)(?![_^}])','-'),'- to +':(r'(?<![_^{])-(?![_^}])','+'),'- to =':(r'(?<![_^{])-(?![_^}])','='),'+ to -':(r'(?<![_^{])\+(?![_^}])','-'),'+ to =':(r'(?<![_^{])\+(?![_^}])','='),
 'x to B':(r'(?<![A-Za-z\\{])[a-z](?![A-Za-z])','B'),'letter to o':(r'(?<![A-Za-z\\{])[a-np-z](?![A-Za-z])','o'),'digit':(r'(?<![0-9])[0-9](?![0-9])','?'),'leq to geq':(r'\\leq(?![A-Za-z])',r'\\geq '),'greek':(r'\\(?:alpha|beta|gamma|mu|nu|lambda|phi|psi|rho|sigma|theta|xi)(?![A-Za-z])',r'\\delta ')}
MATHCMD=re.compile(r'\\[A-Za-z]+\*?(?:\{[A-Za-z*]+\})?')
def plant(t,kind,rng):
    pat,to=PL[kind]; bad=[(m.start(),m.end()) for m in MATHCMD.finditer(t)] if kind!='greek' else []
    hit=[m for m in re.finditer(pat,t) if not any(a<=m.start()<b for a,b in bad)]
    if not hit: return None,None
    m=rng.choice(hit); to=r'\delta ' if kind=='greek' else rng.choice([c for c in '0123456789' if c!=m[0]]) if kind=='digit' else to
    return t[:m.start()]+to+t[m.end():],m
def feats(A,js,glyphs,qs,mask,snip,scale):
    by=collections.OrderedDict()
    for c,q in qs:
        cx,cy=(c[0]+c[2])/2,(c[1]+c[3])/2; hit=[g for g in glyphs if g[1]-1<=cx<=g[3]+1 and g[2]-1<=cy<=g[4]+1]
        if hit:
            g=min(hit,key=lambda g:(g[3]-g[1])*(g[4]-g[2])); by.setdefault(id(g),(g,[]))[1].append((c,q))
    chars=[]
    for g,ps in by.values():
        r=(min(c[0] for c,_ in ps),min(c[1] for c,_ in ps),max(c[2] for c,_ in ps),max(c[3] for c,_ in ps))
        q=(min(q[0] for _,q in ps)+2,min(q[1] for _,q in ps)+2,max(q[2] for _,q in ps)-3,max(q[3] for _,q in ps)-2); chars.append((g,r,q,ps))
    em=sorted(a[3]-a[1] for a in (A[j] for j in js))
    out=[]
    for n,(g,r,q,ps) in enumerate(chars):
        size=10*600/72*scale                       # 1 em on the page, px
        pad=0.28*size
        mine=[]
        for j in js:
            x,y=(A[j][0]+A[j][2])/2,(A[j][1]+A[j][3])/2
            if not(q[0]-1<=x<=q[2]+1 and q[1]-pad<=y<=q[3]+pad): continue
            inside=q[1]-2<=y<=q[3]+2
            other=any(m!=n and o[2][0]-1<=x<=o[2][2]+1 and o[2][1]-2<=y<=o[2][3]+2 for m,o in enumerate(chars))
            if inside or not other: mine.append(j)
        if not mine: out.append((g[0],None)); continue
        b=(min(A[j][0] for j in mine),min(A[j][1] for j in mine),max(A[j][2] for j in mine),max(A[j][3] for j in mine))
        pw,ph,rw,rh=b[2]-b[0],b[3]-b[1],(r[2]-r[0])*scale,(r[3]-r[1])*scale
        a=S._normalise_box(mask,*b); t=S._normalise_box(snip,*r)
        out.append((g[0],((ph-rh)/size,(pw-rw)/size,bin(a^t).count('1'),len(mine),round(rh/size,4),round(rw/size,4),b[:2],str(a),str(t),g[5],sum(A[j][4] for j in mine))))
    return out
def page(a):
    f,kind,seed=a; k=os.path.basename(f).split('.')[0]; rng=random.Random('%s%s%d'%(k,kind,seed)); d=json.load(open(f)); d['pages'][0]['page']=1; lv=J.leaves(d['pages'][0]); pl={}
    for i,l in enumerate(lv):
        if l.get('type')!='math': continue
        if kind:
            t,m=plant(l['text'],kind,rng)
            if t is None: continue
            l['text']=t; pl[i]=m.start()
        else: pl[i]=None
    rec={c:{} for c in CUTS}; light={}
    real=S._page_side
    def side(pdf,pno,wd):
        r=real(pdf,pno,wd); p=S.render(pdf,os.path.join(wd,'light'),pno)[0]
        for c in CUTS:
            m=pnmio.load_mask(p,dpi=300,threshold=c); light[c]=([(x0,y0,x1+1,y1+1,h) for x0,y0,x1,y1,a,h in S.ink_components(m) if a>=4],m)
        os.remove(p); return r
    S._page_side=side
    def hook(i,l,A,js,glyphs,qs,mask,snip,scale):
        if i in pl and scale:
            x0,y0,x1,y1=min(A[j][0] for j in js)-9,min(A[j][1] for j in js)-9,max(A[j][2] for j in js)+9,max(A[j][3] for j in js)+9
            for c in CUTS:
                L,m=light[c]; rec[c][i]=feats(L,[j for j,a in enumerate(L) if x0<=(a[0]+a[2])/2<=x1 and y0<=(a[1]+a[3])/2<=y1],glyphs,qs,m,snip,scale)
    S.HOOK=hook; w='out/feat/%s-%s'%(k,re.sub(r'\W','',(kind or 'right').replace('+','p').replace('-','m').replace('=','e'))); os.makedirs(w,exist_ok=True); jf=w+'/r.json'; json.dump(d,open(jf,'w')); o=io.StringIO()
    try: S.judge_scan(T+'pages/%s.pdf'%k,1,jf,w,out=o)
    except Exception as e: return k,kind,{'err':repr(e)},''
    finally: S._page_side=real
    return k,kind,rec,re.search(r'^SCAN1.*|$',o.getvalue(),re.M)[0]
if __name__=='__main__':
    fs=sorted(glob.glob(T+'truth/old/*mathpix.lines.json')); kinds=[None]+list(PL)
    with Pool(4) as p: R=p.map(page,[(f,k,1) for k in kinds for f in fs],chunksize=2)
    [json.dump([(k,kd,rec.get(c,rec),o) for k,kd,rec,o in R],open('%s-%d.json'%(sys.argv[2],c),'w')) for c in CUTS]; print(len(R),'runs, errors',[r[2] for r in R if 'err' in r[2]][:3], collections.Counter((r[1] or 'right') for r in R for _ in r[2].get(128,())))
