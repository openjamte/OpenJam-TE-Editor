"""Read-only parser for EA ANT .cba files (ANTSTM3b / ANTREF2b / ANTDAT4b), NBA JAM OFE X360."""
import sys, struct, uuid; sys.path.insert(0,'.')
from common import *
from antref import parse_types, cstr
from antdat import walk

ESIZE={1:1,2:1,3:1,4:2,5:2,6:4,7:4,8:4,9:8,11:16,12:16,13:16,15:16}
KNAME={0:'none',1:'bool',2:'s8',3:'u8',4:'s16',5:'u16',6:'s32',7:'u32',8:'f32',9:'ptr',10:'struct',11:'vec3',12:'vec4',13:'quat',15:'assetref'}
def kname(k,T=None,rt=None):
    base=KNAME.get(k&0x7f,'k%d'%(k&0x7f))
    if (k&0x7f)==10 and rt is not None and T: base='struct<%s>'%T[rt]['name']
    return ('array<%s>'%base) if k&0x80 else base

class Asset:
    pass

class AntFile:
    def __init__(self,path=F):
        self.d=d=open(path,'rb').read()
        assert d[:8]==b'ANTSTM3b' and d[0x10:0x18]==b'ANTREF2b'
        self.T=parse_types(d); self.H={t['hash']:t for t in self.T}
        self.assets=[]; self.byguid={}
        for _,o,size,rel in walk(d):
            a=Asset(); a.off=o; a.size=size; a.reloff=rel; b=a.base=o+0x10
            a.type=self.H[u32(d,b+0x1c)]; a.tname=a.type['name']
            a.poff=u32(d,b+0x20); a.payload=b+a.poff
            a.guid=d[b+0x30:b+0x40]
            a.name=cstr(d,b+0x40) if a.poff>0x40 else ''
            nrel=u32(d,o+rel); a.relocs=[u32(d,o+rel+4+4*i) for i in range(nrel)]; a.relocs_set=set(a.relocs)
            a.idx=len(self.assets); self.assets.append(a); self.byguid.setdefault(a.guid,a)
    def guidstr(self,g):
        if g==b'\0'*16: return None
        a=self.byguid.get(g)
        return ('%s "%s"'%(a.tname,a.name)) if a else 'GUID:'+g.hex()
    def read_value(self,a,addr,kind,rt,depth=0):
        d=self.d; k=kind&0x7f
        if kind&0x80:
            cnt,cap=u32(d,addr),u32(d,addr+4); ptr=struct.unpack_from('>Q',d,addr+8)[0]
            if cnt==0: return []
            ea=a.base+ptr
            es=self.T[rt]['size'] if k==10 else ESIZE.get(k,4)
            if k==10: es=(es+15)//16*16 if self.T[rt]['align']==16 else (es+self.T[rt]['align']-1)//max(1,self.T[rt]['align'])*max(1,self.T[rt]['align'])
            if k in (2,3) : # char/byte array -> string-ish
                raw=d[ea:ea+cnt]
                return raw.split(b'\0')[0].decode('latin1') if k==2 else raw.hex()
            return [self.read_value(a,ea+i*es,k,rt,depth+1) for i in range(cnt)]
        if k==8: return f32(d,addr)
        if k==6: return struct.unpack_from('>i',d,addr)[0]
        if k==7: return u32(d,addr)
        if k in (1,3): return d[addr]
        if k==2: return struct.unpack_from('>b',d,addr)[0]
        if k==4: return struct.unpack_from('>h',d,addr)[0]
        if k==5: return u16(d,addr)
        if k in (11,12,13): return struct.unpack_from('>4f',d,addr)
        if k==15: return self.guidstr(d[addr:addr+16])
        if k==9:
            ptr=struct.unpack_from('>Q',d,addr)[0]
            if (addr-a.base) not in a.relocs_set: return None
            return self.read_embedded(a,a.base+ptr,depth+1)
        if k==10: return self.read_struct(a,addr,self.T[rt],depth+1)
        return ('raw',d[addr:addr+4].hex())
    def read_embedded(self,a,oh,depth=0):
        d=self.d
        t=self.H.get(u32(d,oh+0x1c))
        if t is None or depth>12: return ('badobj',hex(oh))
        r={'@type':t['name']}
        r.update(self.read_struct(a,oh+u32(d,oh+0x20),t,depth))
        return r
    def read_struct(self,a,addr,t,depth=0):
        out={}
        b=t['base']
        if b['kind']==9:
            v=self.read_value(a,addr+b['off'],9,None,depth)
            if v is not None: out['<BaseClass>']=v
        for f in sorted(t['fields'],key=lambda f:f['off']):
            out[f['name']]=self.read_value(a,addr+f['off'],f['kind'],f['reftype'],depth)
        return out
    def fields_flat(self,a):
        """yield (fieldname, kind, file_offset, value) for scalar top-level fields"""
        t=a.type
        for f in sorted(t['fields'],key=lambda f:f['off']):
            addr=a.payload+f['off']
            yield f['name'],kname(f['kind'],self.T,f['reftype']),addr,self.read_value(a,addr,f['kind'],f['reftype'])

    def decode(self,a):
        return self.read_embedded(a,a.base)

    # ---- flattening with absolute file offsets (for editing later) ----
    def flatten(self,a,maxarr=64):
        """yield (path, kindname, file_offset, value) for every leaf value of asset a"""
        out=[]
        self._flat_obj(a,a.base,'',out,0,maxarr)
        return out
    def _flat_obj(self,a,oh,path,out,depth,maxarr):
        t=self.H.get(u32(self.d,oh+0x1c))
        if t is None or depth>12: return
        self._flat_struct(a,oh+u32(self.d,oh+0x20),t,path,out,depth,maxarr)
    def _flat_struct(self,a,addr,t,path,out,depth,maxarr):
        d=self.d
        b=t['base']
        if b['kind']==9 and (addr+b['off']-a.base) in a.relocs_set:
            self._flat_obj(a,a.base+struct.unpack_from('>Q',d,addr+b['off'])[0],path+'<Base>.',out,depth+1,maxarr)
        for f in sorted(t['fields'],key=lambda f:f['off']):
            if f['b']>1 and not f['kind']&0x80:   # fixed-size inline array
                k=f['kind']&0x7f
                es=self.T[f['reftype']]['size'] if k==10 else ESIZE.get(k,4)
                for i in range(f['b']):
                    self._flat_val(a,addr+f['off']+i*es,f['kind'],f['reftype'],'%s%s[%d]'%(path,f['name'],i),out,depth,maxarr)
                continue
            self._flat_val(a,addr+f['off'],f['kind'],f['reftype'],path+f['name'],out,depth,maxarr)
    def _flat_val(self,a,addr,kind,rt,path,out,depth,maxarr):
        d=self.d; k=kind&0x7f
        if kind&0x80:
            cnt=u32(d,addr); ptr=struct.unpack_from('>Q',d,addr+8)[0]
            if cnt==0: return
            ea=a.base+ptr
            if k==2:
                out.append((path,'string',ea,d[ea:ea+cnt].split(b'\0')[0].decode('latin1'))); return
            if k==10:
                tt=self.T[rt]; al=max(1,tt['align']); es=(tt['size']+al-1)//al*al
            else: es=ESIZE.get(k,4)
            n=cnt if maxarr is None else min(cnt,maxarr)
            for i in range(n):
                self._flat_val(a,ea+i*es,k,rt,'%s[%d]'%(path,i),out,depth+1,maxarr)
            if n<cnt: out.append((path+'[...]','truncated',ea,cnt))
            return
        if k==9:
            if (addr-a.base) in a.relocs_set:
                self._flat_obj(a,a.base+struct.unpack_from('>Q',d,addr)[0],path+'.',out,depth+1,maxarr)
            return
        if k==10:
            self._flat_struct(a,addr,self.T[rt],path+'.',out,depth+1,maxarr); return
        out.append((path,kname(kind),addr,self.read_value(a,addr,kind,rt)))
