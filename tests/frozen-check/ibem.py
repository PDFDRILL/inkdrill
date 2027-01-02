"""stdin: IBEM.json; argv: page ids -> {id: [the displays' latex]} on stdout"""
import json,sys,re
D=json.load(open(sys.argv[1])); out={}
for k in [a for a in sys.argv[2:] if re.fullmatch(r'\w+_page\d+',a)]:
    d,p=re.fullmatch(r'(\w+)_page(\d+)',k).groups(); e=D.get('%s_page%03d'%(d,int(p)))
    out[k]=None if e is None else [[v['latex'],v['latex_norm'],v['x_min'],v['y_min'],v['x_max'],v['y_max'],v['split']] for v in e.get('isolated',{}).values()]
json.dump(out,sys.stdout)
