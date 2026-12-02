"""Typed symbol import into the selected module, committed as one document change."""
from collections import Counter
from dataclasses import dataclass
from math import prod
from pathlib import Path
import re
import tempfile
from engine import Document, Symbol, run
from model import IDENT, integer

EMPTY='ASAP2_VERSION 1 71\n/begin PROJECT P ""\n/begin MODULE M ""\n/end MODULE\n/end PROJECT\n'
WIDTH=dict(UBYTE=1,SBYTE=1,UWORD=2,SWORD=2,ULONG=4,SLONG=4,A_UINT64=8,A_INT64=8,FLOAT32_IEEE=4,FLOAT64_IEEE=8)

def limits(dtype):
    if dtype=='FLOAT32_IEEE': return '-3.4028234663852886e38','3.4028234663852886e38'
    if dtype=='FLOAT64_IEEE': return '-1.7976931348623157e308','1.7976931348623157e308'
    bits=8*WIDTH[dtype]; signed=dtype in ('SBYTE','SWORD','SLONG','A_INT64')
    return (str(-(1<<(bits-1))),str((1<<(bits-1))-1)) if signed else ('0',str((1<<bits)-1))

@dataclass
class ImportRow:
    sym: Symbol
    dtype: str=''
    dims: tuple=()
    reason: str='待指定类型'
    blocked: bool=False
    bounds: tuple=()

    def assign(self,dtype):
        if self.blocked: return False
        if self.sym.size and self.sym.size != WIDTH[dtype]*prod(self.dims): return False
        self.dtype=dtype; self.bounds=limits(dtype); self.reason='手动指定'
        return True

def prepare(module,doc,selected,elf=None):
    existing={b.name for b in doc.blocks if b.parent is module}
    counts=Counter(s.name for s in selected); rows=[]
    for s in selected:
        block=('模块已有同名项' if s.name in existing else '所选名称重复' if counts[s.name]>1
               else '不是合法标识符' if not IDENT.fullmatch(s.name) else '地址超限' if not 0<=s.address<=0xffffffff else '')
        rows.append(ImportRow(s,reason=block or '待指定类型',blocked=bool(block)))
    todo=[r for r in rows if not r.blocked]
    if not elf or not todo: return rows,''
    with tempfile.TemporaryDirectory() as folder:
        rsp=Path(folder)/'symbols.rsp'
        rsp.write_text(''.join('--measurement '+r.sym.name+'\n' for r in todo),encoding='utf-8')
        try: generated,_=run(Document(EMPTY),['--elffile',elf,'@'+str(rsp)])
        except ValueError as exc:return rows,str(exc)
    found={b.name:b for b in generated.variables}
    for row in todo:
        b=found.get(row.sym.name)
        if not b:continue
        v=b.values();dtype=v['dtype']; dims=[]
        if not v['address'] or integer(v['address'])!=row.sym.address:
            row.reason='调试地址不符';continue
        if dtype not in WIDTH or v['conversion']!='NO_COMPU_METHOD' or b.option('BIT_MASK') or b.option('ADDRESS_TYPE'):
            row.reason='复杂类型，待确认';continue
        idx=b.option('MATRIX_DIM')
        if idx:
            for t in b.tokens[idx:]:
                if not t.group().isdigit():break
                dims.append(int(t.group()))
        if row.sym.size and WIDTH[dtype]*prod(dims)!=row.sym.size:
            row.reason='调试大小不符';continue
        row.dtype=dtype;row.dims=tuple(dims);row.bounds=(v['low'],v['high']);row.reason='ELF / DWARF'
    return rows,''

def import_rows(doc,module,rows,kind):
    if kind not in ('MEASUREMENT','CHARACTERISTIC'):raise ValueError('未知类别')
    content=[]; names={b.name for b in doc.blocks if b.parent is module};layouts={}
    version=re.search(r'(?m)^\s*ASAP2_VERSION\s+1\s+(\d+)',doc.text)
    minor=int(version[1]) if version else 0
    for b in doc.blocks:
        if b.kind=='RECORD_LAYOUT' and b.parent is module:
            ts=[t.group() for t in b.tokens]
            if len(ts)==6 and ts[1:3]==['FNC_VALUES','1'] and ts[4:]==['COLUMN_DIR','DIRECT']:
                if ts[0]=='Scalar_'+ts[3] or ts[3] not in layouts:layouts[ts[3]]=ts[0]
    chosen=[r for r in rows if r.dtype and not r.blocked]
    if not chosen:raise ValueError('没有已确认类型且可导入的符号')
    reserved=names|{r.sym.name for r in chosen}
    for r in chosen:
        name,addr=r.sym.name,f'0x{r.sym.address:08X}';dt=r.dtype;lo,hi=r.bounds or limits(dt)
        if name in names:raise ValueError('重复名称：'+name)
        names.add(name)
        dims=r.dims;dim=''
        if dims:
            if minor<70 and len(dims)==1:
                dim=('ARRAY_SIZE ' if kind=='MEASUREMENT' else 'NUMBER ')+str(dims[0])
            elif minor<70 and len(dims)>3:raise ValueError('旧版 A2L 无法表示超过三维的数组：'+name)
            else:dim='MATRIX_DIM '+' '.join(map(str,dims if minor>=70 else dims+(1,)*(3-len(dims))))
        if kind=='MEASUREMENT':
            body=f'{dt} NO_COMPU_METHOD 0 0 {lo} {hi}\n      ECU_ADDRESS {addr}'
        else:
            if dt not in layouts:
                base='StudioScalar_'+dt;key=base;n=1
                while key in reserved:n+=1;key=base+'_'+str(n)
                layouts[dt]=key;reserved.add(key)
                content.append(f'/begin RECORD_LAYOUT {key}\n      FNC_VALUES 1 {dt} COLUMN_DIR DIRECT\n    /end RECORD_LAYOUT')
            body=f'{"VAL_BLK" if dims else "VALUE"} {addr} {layouts[dt]} 0 NO_COMPU_METHOD {lo} {hi}'
        content.append(f'/begin {kind} {name} ""\n      {body}'+('\n      '+dim if dim else '')+f'\n    /end {kind}')
    chunk=('\n    '+'\n    '.join(content)+'\n  ').replace('\n',doc.nl)
    return doc.changed([(module.close,module.close,chunk)])
