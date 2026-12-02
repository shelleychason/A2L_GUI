from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile
from model import Document, decode, integer, unquote

ROOT=Path(__file__).resolve().parent
ENGINE=(Path(sys.executable).parent if getattr(sys,'frozen',False) else ROOT)/'a2ltool.exe'
sys.path.insert(0,str(ROOT/'vendor'))
from elftools.elf.elffile import ELFFile

def run(doc,args):
    with tempfile.TemporaryDirectory(prefix='a2lstudio-') as tmp:
        src=Path(tmp)/'input.a2l'; dst=Path(tmp)/'result.a2l'
        src.write_bytes(doc.text.encode('utf-8'))
        p=subprocess.run([str(ENGINE),str(src),*map(str,args),'--output',str(dst)],
                         capture_output=True,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        log=(p.stdout+b'\n'+p.stderr).decode('utf-8','replace').strip()
        if p.returncode or not dst.is_file(): raise ValueError(log[-4000:] or f'a2ltool 返回 {p.returncode}')
        result=Document.load(dst)
        result.enc=doc.enc
        return result,log

def load_document(path):
    p=Path(path); text,enc=decode(p.read_bytes())
    if re.search(r'(?m)^\s*/include\b',text):
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp)/'expanded.a2l'
            proc=subprocess.run([str(ENGINE),str(p),'--merge-includes','--output',str(out)],
                                capture_output=True,cwd=p.parent,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            if proc.returncode or not out.exists(): raise ValueError((proc.stdout+proc.stderr).decode('utf-8','replace'))
            return Document.load(out)
    doc=Document(text,enc)
    if doc.includes: raise ValueError('请先用 a2ltool 展开 /include 后打开')
    return doc

def merge(doc,paths,mode):
    if mode not in ('BOTH','NEW','EXISTING') or not paths: raise ValueError('请选择合并文件和冲突策略')
    with tempfile.TemporaryDirectory() as tmp:
        args=[]
        for i,p in enumerate(paths):
            other=load_document(p)
            target=Path(tmp)/f'merge{i}.a2l';target.write_bytes(other.text.encode('utf-8'));args+=['--merge',target]
        return run(doc,args+['--merge-preference',mode])

@dataclass(frozen=True)
class Symbol:
    name:str
    address:int
    size:int|None=None

def elf_symbols(path):
    with open(path,'rb') as f:
        elf=ELFFile(f)
        if elf.header.e_type not in ('ET_EXEC','ET_DYN'): raise ValueError('需要已链接的 ELF 映像')
        sec=elf.get_section_by_name('.symtab') or elf.get_section_by_name('.dynsym')
        if sec is None: raise ValueError('未找到 ELF 符号表')
        strings=elf.get_section(sec['sh_link']).data()
        fmt=struct.Struct(('<' if elf.little_endian else '>')+('IIIBBH' if elf.elfclass==32 else 'IBBHQQ'))
        if fmt.size!=sec['sh_entsize']: raise ValueError('不支持的 ELF 符号表记录长度')
        result=set()
        for row in fmt.iter_unpack(sec.data()):
            if elf.elfclass==32: pos,addr,size,info,_,index=row
            else: pos,info,_,index,addr,size=row
            if info&15!=1 or index==0 or not pos: continue
            end=strings.find(b'\0',pos)
            name=strings[pos:end].decode('utf-8','replace')
            if name: result.add(Symbol(name,addr,size))
        return sorted(result,key=lambda s:(s.name,s.address,s.size))

def map_symbols(path):
    text,_=decode(Path(path).read_bytes()); result=set()
    ident=r'([A-Za-z_$][\w.$\[\]]*)'; num=r'((?:0[xX])?[0-9A-Fa-f]+)'
    # nm -S / nm; Arm linker global/local Data; GNU ld data sections; address-name exports.
    nm=re.compile(r'^\s*'+num+r'\s+(?:'+num+r'\s+)?[bBdDrRsSgGvV]\s+'+ident+r'\s*$')
    arm=re.compile(r'^\s*'+ident+r'\s+0x([0-9a-fA-F]+)\s+(?:Data|Object)\s+(\d+)\b',re.I)
    plain=re.compile(r'^\s*(0[xX][0-9a-fA-F]+)\s+'+ident+r'\s*$')
    named=re.compile(r'^\s*'+ident+r'\s+(0[xX][0-9a-fA-F]+)\s*$')
    inmap='Linker script and memory map' in text; data=False; pending=None
    for line in text.splitlines():
        sec=re.match(r'^\s*(\.[\w.$-]+)(?:\s|$)',line)
        if sec:
            parts=sec[1].split('.',2)
            data=parts[1] in ('data','bss','rodata','sdata','sbss','srodata','noinit')
            pending=None
        m=nm.match(line)
        if m: result.add(Symbol(m[3],int(m[1],16),int(m[2],16) if m[2] else None));continue
        m=arm.match(line)
        if m: result.add(Symbol(m[1],int(m[2],16),int(m[3])));continue
        if inmap and not data: continue
        if sec and data and len(parts)==3 and re.fullmatch(ident,parts[2]):
            pending=parts[2]; tail=line[sec.end():].strip()
        else: tail=line.strip()
        if pending and tail:
            m=re.match(r'^0x([0-9a-fA-F]+)\s+0x([0-9a-fA-F]+)\s+\S+',tail)
            if m: result.add(Symbol(pending,int(m[1],16),int(m[2],16)))
            pending=None
        m=plain.match(line)
        if m: result.add(Symbol(m[2],int(m[1],16)))
        m=named.match(line)
        if m: result.add(Symbol(m[1],int(m[2],16)))
    if not result: raise ValueError('未识别 MAP 符号。支持 GNU ld 数据段、Arm Data、nm 输出及十六进制地址/名称两列。')
    return sorted(result,key=lambda s:(s.name,s.address,s.size or 0))

def address_plan(doc,symbols,elf=None):
    names=defaultdict(set)
    for s in symbols: names[s.name].add(s.address)
    dwarf={}; note=''
    if elf:
        try:
            result,note=run(doc,['--elffile',elf,'--update','ADDRESSES','--update-mode','PRESERVE'])
            for b in result.variables:
                addr=b.values()['address']
                if addr and integer(addr): dwarf[(b.parent.name,b.kind,b.name)]=integer(addr)
        except ValueError as exc: note='调试信息解析失败，按符号表匹配：'+str(exc)
    rows=[]
    for b in doc.variables:
        key=b.option('SYMBOL_LINK')
        name=unquote(b.val(key)) if key is not None else b.name
        offset=int(b.val(key+1),0) if key is not None else 0
        candidates=names.get(name,set()); new=None
        if len(candidates)>1: status='重名，跳过'
        elif (b.parent.name,b.kind,b.name) in dwarf:
            new=dwarf[b.parent.name,b.kind,b.name];status='ELF 调试信息'
        elif candidates: new=next(iter(candidates))+offset;status='符号表'
        else: status='未匹配'
        if new is not None and not 0<=new<=0xffffffff: new=None;status='地址超限'
        old=b.values()['address']
        if new is not None and old and integer(old)==new: status='地址相同'
        rows.append((b,old,new,status))
    return rows,note
