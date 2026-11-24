import sys; sys.path.insert(0,'.')
from common import *
from antref import parse_types
from collections import defaultdict
d=load(); T=parse_types(d)
ks=defaultdict(set); ex=defaultdict(list)
for t in T:
    if not t['name']: print('UNNAMED',t['idx'],hex(t['pos']),t['size'],[f['name'] for f in t['fields']])
    fs=sorted([f for f in t['fields']],key=lambda f:f['off'])
    for i,f in enumerate(fs):
        nxt=fs[i+1]['off'] if i+1<len(fs) else t['size']
        ks[f['kind']].add(nxt-f['off'])
        if len(ex[f['kind']])<6: ex[f['kind']].append(t['name']+'.'+f['name'])
    if t['base']['kind']: ks['base']=ks['base']|{t['base']['off']}
for k in sorted(ks,key=str): print(k, sorted(ks[k])[:8], ex.get(k))
for t in T:
  for f in t['fields']+[t['base']]:
    if f['ref']!=0xffffffff or f['x']: print(t['name'],f)
