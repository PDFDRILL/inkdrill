"""confirm.py IBEM_SUBSET SETDIR: which displays of the readings are right by IBEM's truth, without the judge.
A display (type math) is right where texnorm.norm of it equals that of an isolated formula of its page; equation numbers, \\label,
closing punctuation and eqnarray's columns are no difference. -> {page: [leaf index as a20.py numbers it]}"""
import json,sys,os,re,glob,collections
sys.path.insert(0,os.path.expanduser('~/drillgroup/data/ibm-truth/tools')); sys.path.insert(0,os.path.expanduser('~/inkdrill'))
import texnorm
from inkdrill import judge as J
def key(t):
    t=re.sub(r'\\(p?label|nonumber|notag)\s*(\{[^{}]*\})?','',t); t=re.sub(r'\\(begin|end)\s+\{',r'\\\1{',t)
    t=re.sub(r'\\begin\{array\}\s*\{[^{}]*\}|\\end\{array\}','',t) if 'eqnarray' in t else t
    t=re.sub(r'\\(begin|end)\{(equation|displaymath|eqnarray|align|gather|multline)\*?\}','',t)
    t=re.sub(r'\\[lr]?vert(?![A-Za-z])','|',t); t=texnorm.norm(t); t=re.sub(r'[.,;]+(?=\\\\)','',t); t=re.sub(r'(\\\\)+$','',t); return re.sub(r'[.,;]+$','',t)
def confirm(sub,setdir):
    I=json.load(open(sub)); out={}
    for f in sorted(glob.glob(setdir+'/truth/old/*mathpix.lines.json')):
        k=os.path.basename(f).split('.')[0]; d=json.load(open(f)); E=I.get(k)
        T={key(x) for e in E or [] for x in e[:2]}-{''}
        out[k]=[i for i,l in enumerate(J.leaves(d['pages'][0])) if l.get('type')=='math' and key(l['text']) in T]
    return I,out
if __name__=='__main__':
    I,o=confirm(*sys.argv[1:3]); n=0
    for k in o: n+=sum(l.get('type')=='math' for l in J.leaves(json.load(open('%s/truth/old/%s.mathpix.lines.json'%(sys.argv[2],k)))['pages'][0]))
    print('pages',len(o),'without truth',sum(I.get(k) is None for k in o),'| truth displays',sum(len(v or []) for v in I.values()),'| displays read',n,'| right by truth',sum(map(len,o.values())))
