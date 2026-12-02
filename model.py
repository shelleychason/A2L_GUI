"""Span-based A2L editing. Keep source text, encoding and unrelated blocks intact."""
from __future__ import annotations
import codecs
import math
import os
from pathlib import Path
import re
import tempfile
from dataclasses import dataclass, field

TOKEN = re.compile(r'/\*[\s\S]*?\*/|//[^\r\n]*|"(?:\\[\s\S]|""|[^"\\])*"|/begin\b|/end\b|(?:[^\s"/]|/(?![/*]))+')
TYPES = "UBYTE SBYTE UWORD SWORD ULONG SLONG A_UINT64 A_INT64 FLOAT32_IEEE FLOAT64_IEEE".split()
KINDS = ("MEASUREMENT", "CHARACTERISTIC", "AXIS_PTS")
REFLIST = set("REF_MEASUREMENT REF_CHARACTERISTIC DEF_CHARACTERISTIC LOC_MEASUREMENT IN_MEASUREMENT OUT_MEASUREMENT VIRTUAL".split())
IDENT = re.compile(r'[A-Za-z_][A-Za-z0-9_.$\[\]]*\Z')

@dataclass(eq=False)
class Block:
    kind: str
    start: int
    parent: object
    tokens: list = field(default_factory=list)
    close: int = 0
    end: int = 0

    def val(self, i):
        return self.tokens[i].group() if i is not None else ''

    def option(self, key):
        return next((i+1 for i,t in enumerate(self.tokens[:-1]) if t.group()==key),None)

    @property
    def name(self):
        return self.val(0) if self.tokens else ''

    def fields(self):
        if self.kind=='MEASUREMENT':
            addr,typ,conv,low,high=self.option('ECU_ADDRESS'),2,3,6,7
        elif self.kind=='CHARACTERISTIC':
            addr,typ,conv,low,high=3,4,6,7,8
        else:
            addr,typ,conv,low,high=2,4,6,8,9
        return dict(name=0,comment=1,address=addr,dtype=typ,conversion=conv,low=low,high=high)

    def values(self):
        v={k:self.val(i) for k,i in self.fields().items()}
        v['comment']=unquote(v['comment'])
        return v

def unquote(s):
    return s[1:-1].replace(r'\"','"').replace('""','"').replace('\\\\','\\') if s.startswith('"') else s

def quote(s):
    return '"'+s.replace('\\','\\\\').replace('"',r'\"')+'"'

def integer(s):
    return int(s,16 if s.lower().startswith('0x') else 10)

def decode(b):
    if b.startswith(codecs.BOM_UTF8): return b.decode('utf-8-sig'),'utf-8-sig'
    for enc in ('utf-8','gb18030','latin1'):
        try: return b.decode(enc),enc
        except UnicodeDecodeError: pass

class Document:
    def __init__(self,text,enc='utf-8'):
        self.text,self.enc=text,enc
        self.nl='\r\n' if '\r\n' in text else '\n'
        self.blocks=[]; self.modules=[]; self.variables=[]; self.includes=False
        stack=[]; it=iter(t for t in TOKEN.finditer(text) if not t.group().startswith(('/*','//')))
        for t in it:
            s=t.group()
            if s in ('/begin','/end'):
                k=next(it,None)
                if k is None: raise ValueError('文件末尾的块不完整')
                if s=='/begin':
                    b=Block(k.group(),t.start(),stack[-1] if stack else None)
                    self.blocks.append(b); stack.append(b)
                else:
                    if not stack or k.group()!=stack[-1].kind: raise ValueError(f'块未配对：{k.group()}')
                    b=stack.pop(); b.close=t.start(); b.end=k.end()
            elif stack:
                stack[-1].tokens.append(t)
                if s=='/include': self.includes=True
            elif s=='/include': self.includes=True
        if stack: raise ValueError('文件中有未结束的块')
        self.modules=[b for b in self.blocks if b.kind=='MODULE']
        self.variables=[b for b in self.blocks if b.kind in KINDS and b.parent in self.modules]
        if not self.modules: raise ValueError('未找到 MODULE')
        for b in self.variables: b.values()

    @classmethod
    def load(cls,path):
        return cls(*decode(Path(path).read_bytes()))

    def save(self,path):
        data=self.text.encode(self.enc)
        fd,tmp=tempfile.mkstemp(dir=Path(path).parent)
        try:
            with os.fdopen(fd,'wb') as f: f.write(data)
            os.replace(tmp,path)
        finally:
            Path(tmp).unlink(missing_ok=True)

    def changed(self, edits):
        out=[]; last=0
        for a,b,s in sorted(edits):
            if a<last: raise ValueError('编辑范围重叠')
            out.extend((self.text[last:a],s)); last=b
        return Document(''.join(out)+self.text[last:],self.enc)

    def address_edit(self,b,address):
        if not 0<=address<=0xffffffff: raise ValueError('A2L 地址超出 32 位范围')
        i=b.fields()['address']; val=f'0x{address:08X}'
        if i is None: return b.close,b.close,'  ECU_ADDRESS '+val+self.nl+'    '
        t=b.tokens[i]; return t.start(),t.end(),val

    def edit(self,module,kind,v,b=None):
        name=v['name'].strip()
        if not IDENT.fullmatch(name): raise ValueError('请输入有效的 A2L 标识符')
        if (not b or name!=b.name) and any(x is not b and x.parent is module and x.name==name for x in self.blocks): raise ValueError('模块内名称已存在')
        lo,hi=float(v['low']),float(v['high'])
        if not math.isfinite(lo) or not math.isfinite(hi) or lo>hi: raise ValueError('上下限无效')
        addr=integer(v['address']) if v['address'] else None
        if addr is not None and not 0<=addr<=0xffffffff: raise ValueError('地址超出 32 位范围')
        layouts=[x.name for x in self.blocks if x.parent is module and x.kind=='RECORD_LAYOUT']
        convs=['NO_COMPU_METHOD']+[x.name for x in self.blocks if x.parent is module and x.kind=='COMPU_METHOD']
        if v['conversion'] not in convs: raise ValueError('转换方法在该模块中不存在')
        if v['dtype'] not in (TYPES if kind=='MEASUREMENT' else layouts): raise ValueError('请选择有效的数据类型或记录布局')
        if b is None:
            if addr is None: raise ValueError('请输入地址')
            prefix=f'/begin {kind} {name} {quote(v["comment"])} '
            if kind=='MEASUREMENT':
                body=f'{v["dtype"]} {v["conversion"]} 0 0 {v["low"]} {v["high"]}{self.nl}      ECU_ADDRESS 0x{addr:08X}'
            elif kind=='CHARACTERISTIC':
                body=f'VALUE 0x{addr:08X} {v["dtype"]} 0 {v["conversion"]} {v["low"]} {v["high"]}'
            else: raise ValueError('新增支持测量量和标量标定量')
            return self.changed([(module.close,module.close,'  '+prefix+body+self.nl+'    /end '+kind+self.nl+'  ')])
        edits=[]; old=b.values()
        for key,i in b.fields().items():
            if key=='address':
                if v[key]!=old[key]:
                    if addr is None: raise ValueError('地址不能为空')
                    edits.append(self.address_edit(b,addr))
            elif v[key]!=old[key]:
                t=b.tokens[i]; edits.append((t.start(),t.end(),quote(v[key]) if key=='comment' else v[key]))
        if name!=b.name:
            for owner,t in self.refs(b):
                edits.append((t.start(),t.end(),name))
        return self.changed(edits)

    def refs(self,b):
        refs=[]
        for owner in self.blocks:
            scope=owner
            while scope and scope.kind!='MODULE': scope=scope.parent
            if scope is not b.parent: continue
            for i,t in enumerate(owner.tokens):
                if t.group()!=b.name or (owner is b and i==0): continue
                if owner.kind not in REFLIST:
                    raise ValueError(f'{owner.kind} 中有同名引用，请先处理该依赖')
                refs.append((owner,t))
        return refs

    def remove(self,b):
        return self.remove_many([b])

    def remove_many(self, blocks):
        targets=set(blocks)
        if not targets:return self
        if not targets.issubset(self.variables):raise ValueError('所选变量已发生变化，请重新选择')
        names={}
        for b in targets:names.setdefault(b.parent,set()).add(b.name)
        edits=[(b.start,b.end,'') for b in targets]
        for owner in self.blocks:
            scope=owner
            while scope and scope not in targets and scope.kind!='MODULE':
                scope=scope.parent
            # References inside a deleted variable disappear along with that variable.
            if scope not in names:continue
            refs=[t for t in owner.tokens if t.group() in names[scope]]
            if not refs:continue
            if owner.kind not in REFLIST:
                raise ValueError(f'{owner.kind} 仍引用 {refs[0].group()}，本次未删除任何变量。请先处理该依赖。')
            if len(refs)==len(owner.tokens) and owner.kind in ('REF_MEASUREMENT','REF_CHARACTERISTIC') and owner.parent.kind=='GROUP':
                edits.append((owner.start,owner.end,''))
            else:
                edits.extend((t.start(),t.end(),'') for t in refs)
        return self.changed(edits)
