"""UI regression: sorted/filtered deletion, safe references and one-step undo."""
import sys
import tkinter as tk
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from studio import Studio
from model import Document

def measurement(name):
    return f'/begin MEASUREMENT {name} "" UBYTE NO_COMPU_METHOD 0 0 0 255 /end MEASUREMENT'

objects='\n'.join(map(measurement,['FooA','Keep','FooC','FooB']))
text=f'''ASAP2_VERSION 1 71
/begin PROJECT Project ""
 /begin MODULE First ""
 {objects}
 /begin GROUP Group "" /begin REF_MEASUREMENT FooA Keep FooB FooC /end REF_MEASUREMENT /end GROUP
 /end MODULE
 /begin MODULE Second "" {measurement('FooA')} /end MODULE
/end PROJECT'''
root=tk.Tk()
try:
    doc=Document(text);app=Studio(root);app.source=Path('sample.a2l');app.saved=text
    app.show_doc(doc,'test');root.update()
    app.query.set('Foo');grid=app.vtree;grid.sort_by('name');grid.sort_by('name')
    ordered=grid.get_children()
    assert [grid.set(i,'name') for i in ordered]==['FooC','FooB','FooA']
    grid.selection_set((ordered[0],ordered[2]))
    with patch('studio.mb.askyesno',return_value=False):
        app.delete()
    assert app.doc is doc and not app.undo
    with patch('studio.mb.askyesno',return_value=True) as confirm:
        grid.focus_force();root.update();grid.event_generate('<Delete>');root.update()
    assert '2 项' in confirm.call_args.args[1]
    assert [(b.parent.name,b.name) for b in app.doc.variables]==[('First','Keep'),('First','FooB'),('Second','FooA')]
    ref=next(b for b in app.doc.blocks if b.kind=='REF_MEASUREMENT')
    assert [t.group() for t in ref.tokens]==['Keep','FooB']
    app.revert();assert app.doc.text==text
    grid.focus_force();grid.event_generate('<Control-a>');root.update()
    assert len(grid.selection())==3
    with patch('studio.mb.askyesno',return_value=True):app.delete()
    assert [b.name for b in app.doc.variables]==['Keep','FooA']
    # A retained unsupported reference blocks the entire operation.
    dep=Document(text.replace('/end MODULE','/begin FRAME Frame "" 1 1 FRAME_MEASUREMENT FooA /end FRAME /end MODULE',1))
    try:dep.remove_many([dep.variables[0],dep.variables[2]])
    except ValueError as exc:assert 'FooA' in str(exc)
    else:raise AssertionError('external reference was silently dropped')
    # Removing both a variable and the object referencing it is valid.
    linked=Document(text.replace(measurement('FooB'),measurement('FooB').replace('/end MEASUREMENT','/begin VIRTUAL FooA /end VIRTUAL /end MEASUREMENT')))
    emptied=linked.remove_many(linked.variables)
    assert emptied.variables==[] and 'REF_MEASUREMENT' not in emptied.text
finally:
    root.destroy()
print('PASS sorted multiselect, filtered select-all, cancel, references, module isolation and undo')
