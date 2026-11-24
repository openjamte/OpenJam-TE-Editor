import sys; sys.path.insert(0,'.')
from common import *
from antref import parse_types, cstr
def walk(d):
    o=0x10+u32(d,0x18)
    out=[]
    while o < len(d):
        tag=d[o:o+8]
        if tag!=b'ANTDAT4b':
            out.append(('BAD',o,tag)); break
        size=u32(d,o+8); rel=u32(d,o+12)
        out.append(('DAT',o,size,rel)); o+=size
    return out
if __name__=='__main__':
    d=load(); T=parse_types(d)
    H={t['hash']:t for t in T}
    ch=walk(d)
    print(len(ch), ch[-1], hex(ch[-1][1]+ch[-1][2]), hex(len(d)))
    from collections import Counter
    c=Counter(); miss=Counter(); w1=Counter(); w3=Counter()
    for k,o,size,rel in ch[:]:
        b=o+0x10
        w1[u32(d,b)]+=1; w3[u32(d,b+4)]+=1
        h=u32(d,b+0x1c)
        if h in H: c[H[h]['name']]+=1
        else: miss[hex(h)]+=1
    print('w0',w1.most_common(5)); print('w1',w3.most_common(5))
    print('types matched',sum(c.values()),'missed',sum(miss.values()), miss.most_common(10))
    for n,v in c.most_common(): print(v,n)
