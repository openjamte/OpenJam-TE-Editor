import sys; sys.path.insert(0,'.')
from common import *
def cstr(d,o):
    e=d.index(b'\0',o); return d[o:e].decode('latin1')
def parse_types(d):
    base=0x20
    n=u32(d,base+4)
    types=[]
    for i in range(n):
        p=base+u32(d,base+8+8*i+4)
        nf=u32(d,p); stroff=u32(d,p+4); z=u32(d,p+8); s2=u32(d,p+12); slen=u32(d,p+16); size=u32(d,p+20)
        align=u16(d,p+24); one=u16(d,p+26); h=u32(d,p+28)
        st=p+s2
        refs=[0x20+u32(d,p+stroff+8*j+4) for j in range(z)]
        recs=[]
        for k in range(nf+1):
            r=p+0x20+16*k
            a,b,no=u16(d,r),u16(d,r+2),u16(d,r+4); kind=d[r+6]; x=d[r+7]; ref=u32(d,r+8); off=u32(d,r+12)
            recs.append(dict(a=a,b=b,name=cstr(d,st+no) if (no or k) else '',kind=kind,x=x,ref=ref,off=off))
        types.append(dict(idx=i,pos=p,name=cstr(d,st+1),nf=nf,size=size,align=align,one=one,hash=h,z=z,s2=s2,slen=slen,base=recs[0],fields=recs[1:],refs=refs))
    pos2idx={t['pos']:t['idx'] for t in types}
    for t in types:
        t['refidx']=[pos2idx.get(r) for r in t['refs']]
        for f in t['fields']+[t['base']]:
            f['reftype']=t['refidx'][f['ref']] if f['ref']!=0xffffffff and f['ref']<len(t['refidx']) else None
    return types
if __name__=='__main__':
    d=load(); T=parse_types(d)
    from collections import Counter
    print(Counter(t['one'] for t in T), Counter(t['z'] for t in T))
    print(Counter(f['kind'] for t in T for f in t['fields']))
    print(Counter((f['x'],f['ref']!=0xffffffff) for t in T for f in t['fields']))
    for t in T[:5]+[x for x in T if 'Tuner' in x['name']][:3]:
        print(t['idx'],hex(t['pos']),t['name'],'size',hex(t['size']),'hash',hex(t['hash']),'base',t['base'])
        for f in t['fields']: print('   ',f)
