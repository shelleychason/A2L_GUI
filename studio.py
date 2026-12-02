import csv
from pathlib import Path
import queue
import sys
import threading
import tkinter as tk
from tkinter import ttk, filedialog as fd, messagebox as mb
from engine import Document, Symbol, load_document, elf_symbols, map_symbols, address_plan, merge, run
from model import TYPES, KINDS
from symbol_import import prepare, import_rows

from grid import DataGrid
import engine_update
from engine import ENGINE, ENGINE_VERSION

def btn(parent,text,cmd,accent=False):
    b=ttk.Button(parent,text=text,command=cmd,style='Accent.TButton' if accent else 'TButton')
    b.pack(side='left',padx=(0,6));return b

class Studio:
    def __init__(self,root):
        self.root=root;root.title('A2L Studio');root.geometry('1160x730');root.minsize(850,540)
        self.doc=None;self.source=None;self.syms=[];self.sympath=None;self.undo=[];self.saved=None
        self.busy=False;self.queue=queue.Queue();self.filtered=[];self.pending=None
        style=ttk.Style();style.theme_use('clam')
        style.configure('.',font=('Microsoft YaHei UI',10),background='#f2f5f8',foreground='#18334b')
        style.configure('TButton',padding=(10,5));style.configure('Accent.TButton',background='#146b70',foreground='white')
        style.map('Accent.TButton',background=[('active','#12565b')])
        style.configure('Treeview',background='white',fieldbackground='white',rowheight=27)
        style.configure('Treeview.Heading',font=('Microsoft YaHei UI',9,'bold'),padding=5)
        head=tk.Frame(root,bg='#153b51',padx=18,pady=12);head.pack(fill='x')
        tk.Label(head,text='A2L Studio',fg='white',bg='#153b51',font=('Segoe UI',19,'bold')).pack(side='left')
        self.filelabel=tk.Label(head,text='尚未打开 A2L',fg='#d8eaec',bg='#153b51',font=('Microsoft YaHei UI',10));self.filelabel.pack(side='right')
        self.update_state=tk.StringVar(value='尚未检查')
        self.update_results=queue.Queue();self.checking=False
        ttk.Button(head,text='引擎与许可',command=self.engine_info).pack(side='left',padx=16)
        bar=ttk.Frame(root,padding=(12,9));bar.pack(fill='x')
        for title,fn,primary in [('打开 A2L',self.open,True),('另存为…',self.save,False),('合并 A2L…',self.merge_dialog,False),('加载 ELF / MAP',self.symbols,False),('更新地址…',self.update,True),('检查',self.check,False),('撤销',self.revert,False)]:
            btn(bar,title,fn,primary)
        self.note=ttk.Notebook(root);self.note.pack(fill='both',expand=True,padx=12)
        self.vars=ttk.Frame(self.note,padding=10);self.symtab=ttk.Frame(self.note,padding=10)
        self.note.add(self.vars,text='  A2L 变量  ');self.note.add(self.symtab,text='  ELF / MAP 符号  ')
        filters=ttk.Frame(self.vars);filters.pack(fill='x',pady=(0,7))
        self.mod=tk.StringVar();self.kind=tk.StringVar(value='所有类别');self.query=tk.StringVar()
        self.modbox=ttk.Combobox(filters,textvariable=self.mod,state='readonly',width=17);self.modbox.pack(side='left',padx=(0,6))
        ttk.Combobox(filters,textvariable=self.kind,values=['所有类别',*KINDS],state='readonly',width=16).pack(side='left')
        ttk.Label(filters,text='  搜索名称 / 注释  ').pack(side='left');ttk.Entry(filters,textvariable=self.query,width=22).pack(side='left')
        actions=ttk.Frame(filters);actions.pack(side='right')
        for t,f in [('新增',lambda:self.form()),('编辑',self.edit),('删除',self.delete)]:btn(actions,t,f)
        self.vtree=DataGrid(self.vars,[('name','变量名称',300),('kind','类别',132),('address','ECU 地址',106),('dtype','类型 / 记录布局',145),('low','下限',80),('high','上限',80),('comment','注释',130)],multiple=True)
        self.vtree.on_open=self.edit
        self.vtree.bind('<Delete>',lambda _:self.delete())
        foot=ttk.Frame(self.vars);foot.pack(fill='x',pady=(5,0))
        self.varinfo=tk.StringVar();ttk.Label(foot,textvariable=self.varinfo).pack(side='left')
        self.vtree.bind('<<TreeviewSelect>>',lambda _:self.variable_count())
        ttk.Label(foot,text='Ctrl 多选 · Shift 连选 · Ctrl+A 全选筛选结果 · Delete 删除').pack(side='right')
        for s in (self.mod,self.kind,self.query):s.trace_add('write',lambda *_:self.refresh_vars())
        sb=ttk.Frame(self.symtab);sb.pack(fill='x',pady=(0,8))
        self.squery=tk.StringVar();ttk.Label(sb,text='符号名  ').pack(side='left');ttk.Entry(sb,textvariable=self.squery,width=28).pack(side='left')
        btn(sb,'加入当前模块…',self.from_symbol,True)
        self.sinfo=tk.StringVar();ttk.Label(sb,textvariable=self.sinfo).pack(side='right')
        self.stree=DataGrid(self.symtab,[('name','符号名称',460),('address','地址',155),('size','字节数',100)],multiple=True)
        self.stree.bind('<<TreeviewSelect>>',lambda _:self.symbol_count())
        self.stree.on_open=self.from_symbol
        ttk.Label(self.symtab,text='点击列名排序，拖动列名换位，拖动分隔线调宽。Ctrl 多选，Shift 连选，Ctrl+A 全选当前结果。').pack(anchor='w',pady=4)
        self.squery.trace_add('write',self.search_symbols)
        self.status=tk.StringVar(value='打开一个 A2L 文件开始编辑。')
        ttk.Label(root,textvariable=self.status,padding=(15,8)).pack(fill='x')
        root.protocol('WM_DELETE_WINDOW',self.close)
        root.bind('<Control-o>',lambda e:self.open());root.bind('<Control-Shift-S>',lambda e:self.save())
        root.after(80,self.poll)
        if not engine_update.DISABLED.exists():root.after(1000,self.check_engine)

    def check_engine(self):
        if self.checking:return
        self.checking=True;self.update_state.set('正在检查 PyPI…')
        def worker():
            try:msg=engine_update.check()
            except Exception as exc:msg='未更新，继续使用当前引擎。'+str(exc)[:200]
            self.update_results.put(msg)
        threading.Thread(target=worker,daemon=True).start()

    def engine_info(self):
        w=self.dialog('引擎与开源许可')
        box=ttk.Frame(w,padding=14);box.pack(fill='both',expand=True)
        built=engine_update.BUNDLED
        ttk.Label(box,text=f'a2ltool {ENGINE_VERSION}  ·  内置版本 {built}').pack(anchor='w')
        ttk.Label(box,text='Copyright (c) 2021 Daniel Thaler\nhttps://github.com/DanielT/a2ltool\nA2L Studio 通过命令行调用上游程序，随附版本按 MIT 许可分发。').pack(anchor='w',pady=6)
        enabled=tk.BooleanVar(value=not engine_update.DISABLED.exists())
        def toggle():
            try:
                if enabled.get():engine_update.DISABLED.unlink(missing_ok=True)
                else:
                    engine_update.CACHE.mkdir(parents=True,exist_ok=True)
                    engine_update.DISABLED.touch()
            except OSError as exc:
                enabled.set(not engine_update.DISABLED.exists());mb.showerror('设置保存失败',str(exc),parent=w)
        ttk.Checkbutton(box,text='启动时自动检查并下载兼容的引擎更新',variable=enabled,command=toggle).pack(anchor='w')
        ttk.Label(box,textvariable=self.update_state,wraplength=560).pack(anchor='w',pady=5)
        ttk.Button(box,text='立即检查',command=self.check_engine).pack(anchor='w')
        text=tk.Text(box,width=78,height=17,wrap='word');text.pack(fill='both',expand=True,pady=8)
        base=engine_update.ROOT/'licenses'
        paths=list(sorted(base.glob('*')))
        if ENGINE.parent!=engine_update.ROOT:
            paths+=list(sorted(p for p in ENGINE.parent.iterdir() if p.name.upper().startswith(('LICENSE','NOTICE'))))
        for path in paths:
            if path.is_file():text.insert('end',path.name+'\n'+path.read_text(encoding='utf-8',errors='replace')+'\n\n')
        text.configure(state='disabled')

    def job(self,msg,work,finish):
        if self.busy:return
        self.busy=True;self.status.set(msg); self.root.config(cursor='watch')
        def worker():
            try:self.queue.put((finish,work(),None))
            except Exception as e:self.queue.put((None,None,str(e)))
        threading.Thread(target=worker,daemon=True).start()

    def poll(self):
        try:
            self.update_state.set(self.update_results.get_nowait());self.checking=False
        except queue.Empty:pass
        try:
            fn,res,err=self.queue.get_nowait();self.busy=False;self.root.config(cursor='')
            if err: self.status.set('操作未完成');mb.showerror('操作未完成',err)
            else:
                try: fn(res)
                except Exception as e:mb.showerror('操作未完成',str(e))
        except queue.Empty:pass
        self.root.after(80,self.poll)

    def ready(self):
        if self.busy:return False
        if not self.doc:mb.showinfo('打开文件','请先打开一个 A2L 文件。');return False
        return True

    def discard(self):
        return not self.doc or self.doc.text==self.saved or mb.askyesno('未保存的修改','放弃尚未另存的修改？')

    def close(self):
        if (not self.busy or mb.askyesno('操作进行中','关闭窗口并放弃当前操作？')) and self.discard():self.root.destroy()

    def open(self):
        if self.busy:return
        p=fd.askopenfilename(filetypes=[('ASAP2 描述文件','*.a2l'),('全部文件','*.*')])
        if not p or not self.discard():return
        self.open_path(p)

    def open_path(self,p):
        def done(d):
            self.source=Path(p);self.saved=d.text;self.undo=[];self.syms=[];self.sympath=None;self.squery.set('')
            self.show_doc(d,'已打开 '+str(p));self.note.select(self.vars)
        self.job('正在读取 A2L…',lambda:load_document(p),done)

    def show_doc(self,d,msg):
        self.doc=d; names=[m.name for m in d.modules];self.modbox.configure(values=names)
        self.mod.set(self.mod.get() if self.mod.get() in names else names[0])
        self.filelabel.config(text=self.source.name+('  • 未保存' if d.text!=self.saved else ''))
        self.status.set(msg)

    def change(self,d,msg):
        self.undo=(self.undo+[self.doc])[-12:];self.show_doc(d,msg)

    def revert(self):
        if self.ready() and self.undo:self.show_doc(self.undo.pop(),'已撤销上一步')

    def save(self):
        if not self.ready():return
        p=fd.asksaveasfilename(defaultextension='.a2l',initialdir=self.source.parent,initialfile=self.source.stem+'_edited.a2l',filetypes=[('A2L','*.a2l')])
        if p:
            try:self.doc.save(p);self.source=Path(p);self.saved=self.doc.text;self.show_doc(self.doc,'已保存 '+p)
            except Exception as e:mb.showerror('保存失败',str(e))

    def refresh_vars(self):
        if not self.doc:return
        q=self.query.get().lower();values=[]
        self.visible=[]
        for b in self.doc.variables:
            if b.parent.name!=self.mod.get() or self.kind.get() not in ('所有类别',b.kind):continue
            v=b.values()
            if q not in (b.name+' '+v['comment']).lower():continue
            values.append((b.name,b.kind,v['address'],v['dtype'],v['low'],v['high'],v['comment']))
            self.visible.append(b)
        self.vtree.set_rows(values)
        self.variable_count()

    def variable_count(self):
        if self.doc:
            self.varinfo.set(f'{len(self.visible):,} 项  ·  已选 {len(self.vtree.selection()):,}  ·  文件共 {len(self.doc.variables):,} 项')

    def selected(self):
        s=self.vtree.selection()
        if not s:mb.showinfo('选择变量','请先在表格中选择变量。')
        return [self.visible[int(i)] for i in s]

    def edit(self):
        if self.ready():
            chosen=self.selected()
            if len(chosen)==1:self.form(b=chosen[0])
            elif chosen:mb.showinfo('编辑变量','编辑属性时请选择一个变量。')

    def delete(self):
        if not self.ready():return
        chosen=self.selected()
        if not chosen:return
        count=len(chosen)
        sample='\n'.join(b.name for b in chosen[:6])
        if count>6:sample+=f'\n… 另有 {count-6} 项'
        if mb.askyesno('删除所选变量',f'从模块 {self.mod.get()} 删除选中的 {count} 项？\n\n{sample}\n\n相关列表引用会同步清理，整批可一次撤销。',default='no'):
            try:self.change(self.doc.remove_many(chosen),f'已删除 {count} 项，可一次撤销')
            except Exception as e:mb.showerror('无法删除',str(e))
        return 'break'

    def dialog(self,title):
        w=tk.Toplevel(self.root);w.title(title);w.transient(self.root);w.grab_set()
        w.geometry(f'+{self.root.winfo_rootx()+80}+{self.root.winfo_rooty()+65}');return w

    def form(self,b=None,sym=None):
        if not self.ready():return
        mod=next(m for m in self.doc.modules if m.name==self.mod.get());w=self.dialog('变量属性' if b else '新增变量')
        box=ttk.Frame(w,padding=18);box.pack(fill='both',expand=True);box.columnconfigure(1,weight=1)
        seed=b.values() if b else dict(name=sym.name if sym else '',comment='',address=f'0x{sym.address:X}' if sym else '0x0',dtype='' if sym else 'UBYTE',conversion='NO_COMPU_METHOD',low='0',high='255')
        data={k:tk.StringVar(value=v) for k,v in seed.items()};kind=tk.StringVar(value=b.kind if b else 'MEASUREMENT')
        ttk.Label(box,text=f'目标模块   {mod.name}').grid(row=0,columnspan=2,sticky='w',pady=6)
        choices=ttk.Combobox(box,textvariable=kind,values=list(KINDS[:2]),state='disabled' if b else 'readonly')
        ttk.Label(box,text='对象类别').grid(row=1,column=0,sticky='w');choices.grid(row=1,column=1,sticky='ew')
        labels=dict(name='名称',comment='注释',address='ECU 地址',dtype='数据类型 / 记录布局',conversion='转换方法',low='下限',high='上限')
        for i,(k,title) in enumerate(labels.items(),2):
            ttk.Label(box,text=title).grid(row=i,column=0,sticky='w',padx=(0,12))
            if k in ('dtype','conversion'):
                widget=ttk.Combobox(box,textvariable=data[k],state='readonly',width=44)
                if k=='dtype':dtypebox=widget
                else:widget['values']=['NO_COMPU_METHOD']+[x.name for x in self.doc.blocks if x.parent is mod and x.kind=='COMPU_METHOD']
            else:widget=ttk.Entry(box,textvariable=data[k],width=46)
            widget.grid(row=i,column=1,sticky='ew',pady=3)
        def toggle(*_):
            opts=TYPES if kind.get()=='MEASUREMENT' else [x.name for x in self.doc.blocks if x.parent is mod and x.kind=='RECORD_LAYOUT']
            dtypebox['values']=opts
            if data['dtype'].get() not in opts:data['dtype'].set('')
        kind.trace_add('write',toggle);toggle()
        def apply():
            try:
                d=self.doc.edit(mod,kind.get(),{k:v.get() for k,v in data.items()},b)
                self.change(d,'已写入变量 '+data['name'].get());w.destroy();self.note.select(self.vars)
            except Exception as e:mb.showerror('无法应用',str(e),parent=w)
        ttk.Button(box,text='应用到工作副本',command=apply,style='Accent.TButton').grid(row=12,column=1,sticky='e',pady=8)

    def symbols(self):
        if self.busy:return
        p=fd.askopenfilename(filetypes=[('符号文件','*.elf *.axf *.out *.map *.nm *.txt'),('全部文件','*.*')])
        if not p:return
        path=Path(p)
        def work():
            with path.open('rb') as f:iself=f.read(4)==b'\x7fELF'
            return (elf_symbols(path) if iself else map_symbols(path)),iself
        def done(res):
            self.syms,self.iself=res;self.sympath=path;self.squery.set('');self.note.select(self.symtab)
            self.status.set(f'已加载 {path.name} · {len(self.syms):,} 条数据符号')
        self.job('正在读取符号表…',work,done)

    def search_symbols(self,*args):
        if self.pending:self.root.after_cancel(self.pending)
        self.pending=self.root.after(130,self.render_symbols)

    def render_symbols(self):
        self.pending=None;q=self.squery.get().strip().casefold()
        self.filtered=[s for s in self.syms if q in s.name.casefold()] if q else self.syms
        self.stree.set_rows((s.name,f'0x{s.address:08X}',s.size if s.size is not None else '—') for s in self.filtered)
        self.symbol_count()

    def symbol_count(self):
        self.sinfo.set(f'{len(self.filtered):,} 项  ·  已选 {len(self.stree.selection()):,}')

    def from_symbol(self):
        if not self.ready():return
        selected=[self.filtered[int(i)] for i in self.stree.selection()]
        if not selected:mb.showinfo('加入变量','请选择一个或多个符号。');return
        doc=self.doc;module=next(m for m in doc.modules if m.name==self.mod.get())
        elf=self.sympath if self.iself else None
        self.job(f'正在准备 {len(selected):,} 项'+('，读取 ELF 调试类型…' if elf else '…'),
                 lambda:prepare(module,doc,selected,elf),
                 lambda result:self.import_dialog(module,*result))

    def import_dialog(self,module,rows,warning):
        w=self.dialog('批量加入 A2L');w.geometry('900x520')
        header=ttk.Frame(w,padding=10);header.pack(fill='x')
        ttk.Label(header,text='目标模块  '+module.name+'     对象类别  ').pack(side='left')
        kind=ttk.Combobox(header,state='readonly',values=KINDS[:2],width=18);kind.current(0);kind.pack(side='left')
        info=tk.StringVar();ttk.Label(header,textvariable=info).pack(side='right')
        if warning:ttk.Label(w,text='类型读取失败，可手动指定：'+warning[:220],wraplength=830).pack(fill='x')
        box=DataGrid(w,[('name','符号名称',300),('address','地址',110),('dtype','数据类型 / 维度',165),('status','识别结果',130)],multiple=True)
        def redraw():
            selected=box.selection()
            box.set_rows((r.sym.name,f'0x{r.sym.address:08X}',(r.dtype or '—')+''.join(f'[{d}]' for d in r.dims),r.reason) for r in rows)
            if selected:
                box.selection_set(selected);box.see(selected[0])
            n=sum(bool(r.dtype) and not r.blocked for r in rows)
            info.set(f'可加入 {n:,} 项  ·  跳过 {len(rows)-n:,} 项')
            apply_btn.configure(state='normal' if n else 'disabled')
        bar=ttk.Frame(w,padding=10);bar.pack(fill='x')
        typ=ttk.Combobox(bar,state='readonly',values=TYPES,width=14);typ.pack(side='left',padx=4)
        def override():
            ids=tuple(map(int,box.selection()))
            if not ids or not typ.get():mb.showinfo('指定类型','请选择预览行和数据类型。',parent=w);return
            done=sum(rows[i].assign(typ.get()) for i in ids);redraw()
            if done<len(ids):mb.showinfo('部分跳过','同名、无效或字节数不符的行不能套用该类型。',parent=w)
        btn(bar,'给选中行指定类型',override)
        def commit():
            try:
                d=import_rows(self.doc,module,rows,kind.get())
                total=len(d.variables)-len(self.doc.variables)
                self.change(d,f'已加入 {total} 项，跳过 {len(rows)-total} 项，可一次撤销')
                w.destroy();self.note.select(self.vars)
            except Exception as e:mb.showerror('导入失败',str(e),parent=w)
        apply_btn=ttk.Button(bar,text='加入全部可用项',command=commit,style='Accent.TButton')
        apply_btn.pack(side='right');redraw();self.status.set('请核对批量导入预览')

    def merge_dialog(self):
        if not self.ready():return
        paths=fd.askopenfilenames(title='选择要合入当前 A2L 的文件',filetypes=[('A2L','*.a2l')])
        if not paths:return
        w=self.dialog('合并 A2L');box=ttk.Frame(w,padding=16);box.pack()
        ttk.Label(box,text='基础文件  '+self.source.name).pack(anchor='w')
        for i,p in enumerate(paths,1):ttk.Label(box,text=f'{i}. {Path(p).name}').pack(anchor='w')
        modes={'保留双方，重命名冲突项':'BOTH','优先当前文件':'EXISTING','优先合入文件':'NEW'}
        sel=ttk.Combobox(box,values=list(modes),state='readonly',width=32);sel.current(0);sel.pack(pady=8)
        def go():
            mode=modes[sel.get()];w.destroy();original=self.doc
            self.job('正在合并 A2L…',lambda:merge(original,paths,mode),lambda r:self.change(r[0],f'已合入 {len(paths)} 份文件 · {len(original.variables)} → {len(r[0].variables)} 项，可撤销'))
        ttk.Button(box,text='合并到工作副本',command=go).pack(anchor='e')

    def check(self):
        if self.ready():
            def work():
                try:run(self.doc,['--check','--strict']);return '严格一致性检查通过'
                except ValueError as e:return str(e)
            self.job('正在检查…',work,lambda msg:self.report('一致性检查',msg))

    def report(self,title,msg):
        self.status.set(title+'已结束');w=self.dialog(title);t=tk.Text(w,wrap='word',height=20,width=94)
        t.pack(fill='both',expand=True);t.insert('end',msg);t.configure(state='disabled')

    def update(self):
        if not self.ready():return
        if not self.sympath:mb.showinfo('更新地址','请先加载 ELF 或 MAP。');return
        self.job('正在匹配符号和解析调试信息…',lambda:address_plan(self.doc,self.syms,self.sympath if self.iself else None),self.preview)

    def preview(self,result):
        rows,note=result;changes=[r for r in rows if r[2] is not None and r[3]!='地址相同']
        count=sum(r[2] is None for r in rows)
        msg=f'{len(changes)} 项地址变化  ·  {count} 项跳过  ·  {len(rows)-count-len(changes)} 项地址相同'
        self.status.set(msg);w=self.dialog('地址更新预览');w.geometry('900x490')
        bar=ttk.Frame(w,padding=8);bar.pack(fill='x');ttk.Label(bar,text=msg).pack(side='left')
        def apply():
            self.change(self.doc.changed([self.doc.address_edit(b,new) for b,_,new,_ in changes]),msg);w.destroy()
        if changes:ttk.Button(bar,text='应用所有变化',command=apply,style='Accent.TButton').pack(side='right')
        def export():
            path=fd.asksaveasfilename(parent=w,defaultextension='.csv',filetypes=[('CSV','*.csv')])
            if path:
                with open(path,'w',encoding='utf-8-sig',newline='') as f:
                    writer=csv.writer(f);writer.writerow(['模块','变量','原地址','新地址','匹配结果'])
                    writer.writerows((b.parent.name,b.name,old,hex(new) if new is not None else '',status) for b,old,new,status in rows)
        ttk.Button(bar,text='导出明细',command=export).pack(side='right',padx=5)
        t=DataGrid(w,[('name','变量名',350),('old','原地址',120),('new','新地址',120),('status','匹配结果',150)])
        t.set_rows((b.name,old,'—' if new is None else f'0x{new:08X}',status) for b,old,new,status in rows)
        if note.startswith('调试信息解析失败'):ttk.Label(w,text=note[:240],wraplength=850).pack()

if __name__=='__main__':
    if sys.argv[1:]==['--self-test']:
        from symbol_import import EMPTY
        root=tk.Tk();root.withdraw()
        try:
            checked,_=run(Document(EMPTY),['--check','--strict'])
            if not checked.modules or not (engine_update.ROOT/'licenses'/'LICENSE-MIT').is_file():
                raise RuntimeError('Engine or license self-test failed')
        finally:root.destroy()
        sys.exit(0)
    root=tk.Tk(); app=Studio(root)
    if len(sys.argv)==2:root.after(100,lambda:app.open_path(Path(sys.argv[1]).resolve()))
    root.mainloop()
