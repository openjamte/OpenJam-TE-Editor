"""Structural validation: chunk tiling, reloc targets, and byte coverage by schema-decoded fields."""
import sys; sys.path.insert(0,'.')
from antfile import *
from collections import Counter
A=AntFile(); d=A.d
print('assets',len(A.assets),'ANTSTM size field ok:',u32(d,8)==len(d))
tot_rel=sum(len(a.relocs) for a in A.assets); print('total relocs',tot_rel,'hdr word',u32(d,12), 'sum payload sizes?')
# tiling
end=A.assets[-1].off+A.assets[-1].size; print('tiles to EOF:',end==len(d), 'contiguous:',all(A.assets[i].off+A.assets[i].size==A.assets[i+1].off for i in range(len(A.assets)-1)))
# coverage
unc=Counter(); uncb=Counter(); badrel=0; dangling=0; nguid=0
for a in A.assets:
    cov=bytearray(a.size)
    def mark(o,n):
        for i in range(max(0,o-a.off),min(a.size,o-a.off+n)): cov[i]=1
    mark(a.off,0x10); mark(a.off+a.reloff,4+4*len(a.relocs))
    # object headers: walk all embedded objects via flatten paths -> mark headers by scanning reloc targets
    seen=set()
    def objhdr(oh):
        if oh in seen: return
        seen.add(oh); mark(oh,u32(d,oh+0x20))
    objhdr(a.base)
    for r in a.relocs:
        tgt=a.base+struct.unpack_from('>Q',d,a.base+r)[0]
        if not (a.off<=tgt<=a.off+a.size): badrel+=1
        if d[tgt:tgt+8]==b'\xff\xff\xff\xff\xf5\x8c\xaa\xaf': objhdr(tgt)
        mark(a.base+r,8)  # pointer itself (array ptr or obj ptr)
    for path,k,off,v in A.flatten(a,maxarr=None):
        if k=='truncated': continue
        n={'f32':4,'s32':4,'u32':4,'bool':1,'u8':1,'s8':1,'s16':2,'u16':2,'vec3':16,'vec4':16,'quat':16,'assetref':16}.get(k,len(v)+1 if k=='string' else 4)
        mark(off,n)
        if k=='assetref' and isinstance(v,str) and v.startswith('GUID:'): dangling+=1
    # array headers: count/cap words preceding each reloc'd array pointer
    for r in a.relocs: mark(a.base+r-8,8)
    u=sum(1 for i in range(a.size) if not cov[i] and d[a.off+i]!=0)
    if u: unc[a.tname]+=1; uncb[a.tname]+=u
print('bad reloc targets',badrel,'dangling guid refs',dangling)
print('types with uncovered nonzero bytes:',len(unc))
for t,n in uncb.most_common(40): print('  %-40s assets=%d bytes=%d'%(t,unc[t],n))
