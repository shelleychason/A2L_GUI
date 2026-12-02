import sys
from pathlib import Path
import tkinter as tk
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from grid import DataGrid

root=tk.Tk()
root.geometry('600x260')
g=DataGrid(root,[('name','Name',220),('address','Address',120),('low','Limit',120)],multiple=True)
g.set_rows([('z','0x10','-1e2'),('a','0x2','-2'),('x','—','12'),('b','0x1','1e1')])
root.update()

def point(key):
    pts=[x for x in range(1,g.winfo_width()) if g.identify_region(x,10)=='heading' and g._column_at(x)==key]
    return pts[len(pts)//2]

def gesture(start,end):
    g.event_generate('<ButtonPress-1>',x=start,y=10)
    if end!=start:g.event_generate('<B1-Motion>',x=end,y=10)
    g.event_generate('<ButtonRelease-1>',x=end,y=10)
    root.update()

g.selection_set(('0','2'))
gesture(point('address'),point('address'))
assert g.get_children()==('3','1','0','2') and set(g.selection())=={'0','2'}
gesture(point('address'),point('address'))
assert g.get_children()==('0','1','3','2')
gesture(point('low'),point('name'))
assert g['displaycolumns']==('low','name','address') and g.order_by=='address'
gesture(point('low'),point('low'))
assert g.get_children()==('0','1','3','2') and g.order_by=='low'
old=g.column('low','width')
x=next(x for x in range(g.winfo_width()) if g.identify_region(x,10)=='separator')
gesture(x,x+22)
assert g.column('low','width')>old and g.order_by=='low'
g.set_rows([('B','0x3','9e1'),('C','0x1','-3e2')])
assert g.get_children()==('1','0') and g['displaycolumns'][0]=='low'
root.destroy()
print('PASS click sort both ways, numeric & missing, column reorder, native separator resize, stable selection and filter refresh')
