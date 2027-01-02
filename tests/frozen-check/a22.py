"""a22.py SET JUDGE_ROOT OUT: as a21.py, with a sign or letter too many put before a sign of every display that has one"""
import sys,os,json,glob,re,io,random,collections,time
from multiprocessing import Pool
H=os.path.expanduser('~/ctandrill/work/ctan-cases/judge'); os.chdir(H); ROOT=os.path.abspath(os.path.expanduser(sys.argv[2])); sys.path.insert(0,ROOT)
from inkdrill import scanjudge as S, judge as J
T=(H+'/setf/' if sys.argv[1]=='setf' else os.path.expanduser('~/drillgroup/data/ibm-truth/%s/'%sys.argv[1])); TAG=os.path.basename(sys.argv[3]).split('.')[0]
src=open('feat.py').read(); ns={'re':re,'random':random}; exec(src[src.index('PL={'):src.index('def feats(')],ns); PL,plant=ns['PL'],ns['plant']
MC=ns['MATHCMD']
EX={'+ too many':(r'(?<![_^{\\\\&])=(?![_^}])','+'),'- too many':(r'(?<![_^{\\\\&])=(?![_^}])','-'),'B too many':(r'(?<![_^{])[-+=](?![_^}])','B'),'2 too many':(r'(?<![_^{])[-+=](?![_^}])','2')}
PL=dict.fromkeys(EX)
try: from inkdrill import cellshape as C
except ImportError: C=None
W={}
_w=C.weigh
def _log(*a):
    """every tested character of a display with its page box, ink there or not"""
    i=sys._getframe(1).f_locals['i']; W.setdefault(str(i),[]).extend([x[0]]+[round(v) for v in x[3]] for x in C.cells(a[1],a[2])); return _w(*a)
C.weigh=_log
def page(a):
    f,kind=a; k=os.path.basename(f).split('.')[0]; rng=random.Random('%s%s%d'%(k,kind,1)); d=json.load(open(f)); d['pages'][0]['page']=1; lv=J.leaves(d['pages'][0]); ids=[]
    for i,l in enumerate(lv):
        if l.get('type')!='math': continue
        if kind in EX:                                  # a sign or letter too many, beside one of its kind
            hit=[m for m in re.finditer(EX[kind][0],l['text']) if not any(q.start()<=m.start()<q.end() for q in MC.finditer(l['text']))]
            if not hit: continue
            m=rng.choice(hit); l['text']=l['text'][:m.start()]+EX[kind][1]+l['text'][m.start():]
        elif kind:
            t,m=plant(l['text'],kind,rng)
            if t is None: continue
            l['text']=t
        ids.append(i)
    w='out/a22/%s-%s-%d'%(TAG,k,list([None]+list(PL)).index(kind)); os.makedirs(w,exist_ok=True); json.dump(d,open(w+'/r.json','w')); o=io.StringIO(); t0=time.time(); W.clear()
    try: S.judge_scan(T+'pages/%s.pdf'%k,1,w+'/r.json',w,out=o)
    except Exception as e: return k,kind,{'err':repr(e)},'',0
    c=collections.defaultdict(collections.Counter)
    for m in re.finditer(r'^S L(\d+) (invented|holes|swap|cell)(.*)$',o.getvalue(),re.M): c[int(m[1])][m[2]]+=1; c[int(m[1])]['t'+m[3]]+=(m[2]=='cell')
    return k,kind,{str(i):dict(c[i]) for i in ids},(re.findall(r'^SCAN1.*',o.getvalue(),re.M)+[''])[0],time.time()-t0,dict(W)
if __name__=='__main__':
    fs=sorted(glob.glob(T+'truth/old/*mathpix.lines.json'))
    with Pool(3) as p: R=p.map(page,[(f,k) for k in ([None]+sys.argv[5:] if 'R' in sys.argv[4:] else [None]+list(PL)) for f in fs],chunksize=2)
    json.dump(R,open(sys.argv[3],'w')); print(len(R),'runs',[r[2] for r in R if 'err' in r[2]][:2],'mean s %.2f'%(sum(r[4] for r in R)/len(R)))
