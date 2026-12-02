"""Scrollable data grid; original row IDs remain stable while the view is sorted."""
from decimal import Decimal, InvalidOperation
from tkinter import ttk


class DataGrid(ttk.Treeview):
    def __init__(self, parent, columns, *, multiple=False):
        frame = ttk.Frame(parent)
        frame.pack(fill='both', expand=True)
        self.column_keys = [key for key, _, _ in columns]
        super().__init__(frame, columns=self.column_keys, displaycolumns=self.column_keys, show='headings',
                         selectmode='extended' if multiple else 'browse')
        self.labels = {key: title for key, title, _ in columns}
        self.rows = ()
        self.order_by = None
        self.descending = False
        self.pressed = None
        self.on_open = None
        for key, title, width in columns:
            self.heading(key, text=title, anchor='w', command=lambda k=key: self.sort_by(k))
            self.column(key, width=width, minwidth=55, stretch=key in ('name','comment','dtype','status'))
        vert = ttk.Scrollbar(frame, command=self.yview)
        hor = ttk.Scrollbar(frame, orient='horizontal', command=self.xview)
        self.configure(yscrollcommand=vert.set, xscrollcommand=hor.set)
        self.grid(row=0, column=0, sticky='nsew')
        vert.grid(row=0, column=1, sticky='ns')
        hor.grid(row=1, column=0, sticky='ew')
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(0, weight=1)
        self.bind('<ButtonPress-1>', self._press)
        self.bind('<B1-Motion>', self._motion)
        self.bind('<ButtonRelease-1>', self._release)
        self.bind('<Double-Button-1>', self._double)
        if multiple:
            self.bind('<Control-a>', self._select_all)
        # One Tcl call for a whole result set, including large ELF symbol tables.
        self.tk.eval("""
            namespace eval ::a2lstudio {}
            proc ::a2lstudio::fill {tree rows} {
                $tree delete [$tree children {}]
                set i 0
                foreach values $rows {
                    $tree insert {} end -id $i -values $values
                    incr i
                }
            }
        """)

    def set_rows(self, rows):
        self.rows = tuple(rows)
        self.tk.call('::a2lstudio::fill', self._w, self.rows)
        if self.order_by:
            self._order_rows()
        self.yview_moveto(0)

    def _select_all(self, event):
        self.selection_set(self.get_children())
        return 'break'

    def _column_at(self, x):
        column = self.identify_column(x)
        order = self['displaycolumns']
        pos = int(column[1:]) - 1 if column else -1
        return order[pos] if 0 <= pos < len(order) else None

    def _press(self, e):
        self.pressed = None
        if self.identify_region(e.x, e.y) == 'heading':
            key = self._column_at(e.x)
            if key:
                self.pressed = (key, e.x)
                return 'break'

    def _double(self, e):
        region = self.identify_region(e.x, e.y)
        if region == 'heading':
            return self._press(e)
        if region == 'cell' and self.identify_row(e.y) and self.on_open:
            self.on_open()
            return 'break'

    def _motion(self, e):
        if self.pressed:
            if abs(e.x - self.pressed[1]) > 5:
                self.configure(cursor='fleur')
            return 'break'

    def _release(self, e):
        if not self.pressed:
            return
        key, start = self.pressed
        self.pressed = None
        self.configure(cursor='')
        dest = self._column_at(e.x)
        if dest and self.identify_region(e.x,e.y) in ('heading','separator'):
            if key == dest and abs(e.x-start) <= 5:
                self.sort_by(key)
            elif key != dest and abs(e.x-start) > 5:
                order = list(self['displaycolumns'])
                target = order.index(dest)
                order.remove(key)
                order.insert(target,key)
                self.configure(displaycolumns=order)
        return 'break'

    def sort_by(self, key):
        self.descending = not self.descending if self.order_by == key else False
        self.order_by = key
        for col, title in self.labels.items():
            arrow = (' ▼' if self.descending else ' ▲') if col == key else ''
            self.heading(col, text=title + arrow)
        self._order_rows()
        self.yview_moveto(0)

    def _order_rows(self):
        key = self.order_by
        col = self.column_keys.index(key)
        numeric = key in ('address','size','low','high','old','new')
        values, missing = [], []
        for i, row in enumerate(self.rows):
            raw = str(row[col])
            if raw in ('', '—'):
                missing.append(i)
                continue
            if numeric:
                try:
                    value = int(raw,16) if raw.lower().lstrip('+-').startswith('0x') else Decimal(raw)
                    if isinstance(value, Decimal) and value.is_nan(): raise ValueError
                except (ValueError, InvalidOperation):
                    missing.append(i)
                    continue
            else:
                value = raw.casefold()
            values.append((value,i))
        values.sort(key=lambda entry: entry[0], reverse=self.descending)
        self.set_children('', *(i for _,i in values), *missing)
