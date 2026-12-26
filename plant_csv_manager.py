#!/usr/bin/env python3
"""Standalone editor and merger for Desert Landscape Studio plant catalogs."""
import csv
import os
from pathlib import Path
import tempfile
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from desert_landscape import BASE_FIELDS, CATEGORIES, FIELDS, import_image_bytes, validate_plant

from plant_profiles import FIELDS as PROFILE_FIELDS, show_profile

POLICIES = ('Keep both variants', 'Keep existing row', 'Use incoming row')
DISPLAY = ('name','botanical','category','spread_ft','height_ft','water','sun','image')


def read_catalog(path):
    csv.field_size_limit(max(csv.field_size_limit(),6_000_000))
    with Path(path).open(encoding='utf-8-sig', newline='') as stream:
        reader = csv.DictReader(stream, strict=True)
        required = {'name','category','spread_ft','height_ft','color'}
        if not required.issubset(reader.fieldnames or []):
            raise ValueError(f'{Path(path).name} needs these columns: {", ".join(sorted(required))}.')
        result = []
        for record in reader:
            try:
                if None in record:
                    raise ValueError('Too many columns. Check quoting around commas.')
                result.append(validate_plant({key:value or '' for key,value in record.items()}))
            except (ValueError, TypeError) as error:
                raise ValueError(f'{Path(path).name}, line {reader.line_num}: {error}') from error
        return result


def merge_catalogs(existing, incoming, policy):
    """Return a new working catalog and the number of conflicting names."""
    records = {plant['name'].casefold(): plant.copy() for plant in existing}
    conflicts = 0
    for plant in incoming:
        name = plant['name']
        key = name.casefold()
        if key in records:
            if records[key] == plant:
                continue
            conflicts += 1
            if policy == POLICIES[1]:
                continue
            if policy == POLICIES[0]:
                suffix = 2
                while f'{name} ({suffix})'.casefold() in records:
                    variant = {**plant,'name':f'{name} ({suffix})'}
                    if records[variant['name'].casefold()] == variant:
                        break
                    suffix += 1
                name = f'{name} ({suffix})'
                key = name.casefold()
        records[key] = {**plant,'name':name}
    return list(records.values()), conflicts


def write_catalog(path, plants):
    path = Path(path)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode='w',encoding='utf-8',newline='',
                                         dir=path.parent,prefix='.plants-',suffix='.tmp',
                                         delete=False) as stream:
            temporary = Path(stream.name)
            writer = csv.DictWriter(stream,fieldnames=FIELDS)
            writer.writeheader()
            writer.writerows(plants)
        os.replace(temporary,path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


class CatalogManager(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title('Plant CSV Manager')
        self.geometry('1030x570')
        self.minsize(700,350)
        self.rows=[]
        self.category=tk.StringVar(value='All')
        self.sort_key='name'
        self.sort_descending=False
        self.dirty=False
        self.policy=tk.StringVar(value=POLICIES[0])
        self.search=tk.StringVar()
        self.status=tk.StringVar(value='Open a catalog or merge several CSV files into the list.')
        tools=ttk.Frame(self,padding=8)
        tools.pack(fill='x')
        for label,command in [('Open CSV…',lambda:self.load(True)),('Merge CSV files…',lambda:self.load(False)),
                              ('Add plant…',lambda:self.edit(False)),('Edit selected…',lambda:self.edit(True)),
                              ('Plant information…',self.profile),('Remove selected',self.remove),('Save CSV as…',self.save)]:
            ttk.Button(tools,text=label,command=command).pack(side='left',padx=3)
        options=ttk.Frame(self,padding=(8,0,8,8))
        options.pack(fill='x')
        ttk.Label(options,text='Same-name rows').pack(side='left',padx=4)
        ttk.Combobox(options,textvariable=self.policy,values=POLICIES,state='readonly',width=23).pack(side='left')
        ttk.Label(options,text='Search').pack(side='left',padx=(14,4))
        ttk.Entry(options,textvariable=self.search,width=26).pack(side='left')
        category=ttk.Combobox(options,textvariable=self.category,values=['All',*CATEGORIES],
                              state='readonly',width=13)
        category.pack(side='left',padx=8)
        category.bind('<<ComboboxSelected>>',lambda event:self.refresh())
        frame=ttk.Frame(self,padding=(8,0,8,0))
        frame.pack(fill='both',expand=True)
        frame.columnconfigure(0,weight=1)
        frame.rowconfigure(0,weight=1)
        self.table=ttk.Treeview(frame,columns=DISPLAY,show='headings',selectmode='extended')
        self.table.grid(row=0,column=0,sticky='nsew')
        for key,title,width in zip(DISPLAY,('Name','Botanical name','Category','Spread (ft)','Height (ft)','Water','Sun','Artwork'),
                                   (190,175,100,80,80,105,125,75)):
            self.table.heading(key,text=title,command=lambda key=key:self.sort_by(key))
            self.table.column(key,width=width,minwidth=65)
        vertical=ttk.Scrollbar(frame,orient='vertical',command=self.table.yview)
        horizontal=ttk.Scrollbar(frame,orient='horizontal',command=self.table.xview)
        vertical.grid(row=0,column=1,sticky='ns')
        horizontal.grid(row=1,column=0,sticky='ew')
        self.table.configure(yscrollcommand=vertical.set,xscrollcommand=horizontal.set)
        self.table.bind('<Double-Button-1>',lambda event:self.edit(True) if self.table.identify_row(event.y) else None)
        self.search.trace_add('write',lambda *args:self.refresh())
        ttk.Label(self,textvariable=self.status,wraplength=960,padding=8).pack(fill='x')
        self.protocol('WM_DELETE_WINDOW',self.close)

    def sort_by(self, key):
        self.sort_descending = not self.sort_descending if key == self.sort_key else False
        self.sort_key = key
        self.refresh()

    def profile(self):
        selected = self.table.selection()
        plant = self.rows[int(selected[0])] if len(selected) == 1 else None

        def apply(fields):
            if any(row is plant for row in self.rows):
                plant.update(fields)
                self.dirty = True
                self.status.set('Plant information updated. Save CSV as… to keep changes.')

        show_profile(self, plant, apply)

    def refresh(self):
        self.table.delete(*self.table.get_children())
        query=self.search.get().strip().casefold()
        def sort_value(pair):
            value = pair[1][self.sort_key]
            if self.sort_key == 'image':
                return bool(value)
            return value.casefold() if isinstance(value,str) else value

        category = self.category.get()
        for index,plant in sorted(enumerate(self.rows),key=sort_value,reverse=self.sort_descending):
            if category != 'All' and plant['category'] != category:
                continue
            if query not in ' '.join(plant[key] for key in ('name','botanical','category',*PROFILE_FIELDS)).casefold():
                continue
            values=[plant[key] if key!='image' else 'Yes' if plant[key] else '' for key in DISPLAY]
            self.table.insert('', 'end', iid=str(index), values=values)

    def load(self, replace):
        options=dict(parent=self,filetypes=[('Plant catalog CSV','*.csv')])
        if replace:
            path=filedialog.askopenfilename(**options)
            paths=(path,) if path else ()
        else:
            paths=filedialog.askopenfilenames(**options)
        if not paths:
            return
        if replace and not self.confirm_saved():
            return
        try:
            incoming=[plant for path in paths for plant in read_catalog(path)]
            rows,conflicts=merge_catalogs([] if replace else self.rows,incoming,self.policy.get())
        except (OSError,ValueError,csv.Error) as error:
            messagebox.showerror('Could not read catalog',str(error),parent=self)
            return
        self.rows=rows
        self.dirty=not replace or len(paths)>1 or len(rows)!=len(incoming) or conflicts>0
        self.search.set('')
        self.refresh()
        self.status.set(f'{len(rows)} plants from {len(paths)} file(s). {conflicts} same-name conflicts handled using {self.policy.get().lower()}.')

    def edit(self, existing):
        selected=self.table.selection()
        if existing and len(selected)!=1:
            messagebox.showinfo('Edit plant','Select one plant to edit.',parent=self)
            return
        index=int(selected[0]) if existing else None
        plant=self.rows[index].copy() if existing else dict(zip(BASE_FIELDS,['New shrub','','Shrub',5,5,'Verify','Verify','#88aa66','','','']))
        win=tk.Toplevel(self)
        win.title('Edit plant' if existing else 'Add plant')
        win.transient(self)
        win.grab_set()
        fields={}
        for row,key in enumerate(key for key in FIELDS if key not in ('image', 'side_image') and key not in PROFILE_FIELDS):
            ttk.Label(win,text=key.replace('_',' ')).grid(row=row,column=0,sticky='w',padx=8,pady=4)
            value=tk.StringVar(master=win,value=plant[key])
            fields[key]=value
            control=(ttk.Combobox(win,textvariable=value,values=CATEGORIES,state='readonly') if key=='category'
                     else ttk.Entry(win,textvariable=value,width=52))
            control.grid(row=row,column=1,sticky='ew',padx=8,pady=4)
        image_note=tk.StringVar(master=win,value='Embedded artwork' if plant['image'] else 'No artwork')

        def choose_image():
            path=filedialog.askopenfilename(parent=win,filetypes=[('Plant artwork','*.png *.jpg *.jpeg')])
            if not path:
                return
            try:
                plant['image']=import_image_bytes(Path(path).read_bytes())
            except (OSError,ValueError) as error:
                messagebox.showerror('Could not read artwork',str(error),parent=win)
                return
            image_note.set(Path(path).name)

        def save_row():
            try:
                values = {**plant, **{key:value.get() for key,value in fields.items()}}
                if values['botanical'].strip().casefold() != plant['botanical'].casefold():
                    for key in PROFILE_FIELDS:
                        values.pop(key, None)
                row = validate_plant(values)
                if any(i!=index and other['name'].casefold()==row['name'].casefold() for i,other in enumerate(self.rows)):
                    raise ValueError('Use a unique name for the plant or variant.')
            except (ValueError,TypeError) as error:
                messagebox.showerror('Check plant details',str(error),parent=win)
                return
            if index is None:
                self.rows.append(row)
            else:
                self.rows[index]=row
            self.dirty=True
            self.refresh()
            self.status.set(f'{len(self.rows)} plants. Save CSV as… to keep changes.')
            win.destroy()

        artwork=ttk.Frame(win,padding=8)
        artwork.grid(row=len(fields),column=0,columnspan=2,sticky='ew')
        ttk.Label(artwork,textvariable=image_note).pack(side='left',padx=4)
        ttk.Button(artwork,text='Choose artwork…',command=choose_image).pack(side='left',padx=4)
        ttk.Button(artwork,text='Clear artwork',command=lambda:(plant.update(image=''),image_note.set('No artwork'))).pack(side='left',padx=4)
        ttk.Button(win,text='Apply',command=save_row).grid(row=len(fields)+1,column=1,sticky='e',padx=8,pady=8)

    def remove(self):
        indices=sorted((int(item) for item in self.table.selection()),reverse=True)
        if indices and messagebox.askyesno('Remove rows',f'Remove {len(indices)} selected row(s) from the working list?',parent=self):
            for index in indices:
                del self.rows[index]
            self.dirty=True
            self.refresh()
            self.status.set(f'{len(self.rows)} plants. Save CSV as… to keep changes.')

    def save(self):
        path=filedialog.asksaveasfilename(parent=self,defaultextension='.csv',initialfile='merged_plants.csv',
                                          filetypes=[('Plant catalog CSV','*.csv')])
        if not path:
            return False
        try:
            write_catalog(path,self.rows)
        except (OSError,csv.Error) as error:
            messagebox.showerror('Could not save catalog',str(error),parent=self)
            return False
        self.dirty=False
        self.status.set(f'Saved {len(self.rows)} plants to {Path(path).name}.')
        return True

    def confirm_saved(self):
        if not self.dirty:
            return True
        choice=messagebox.askyesnocancel('Unsaved catalog','Save the working list first?',parent=self)
        if choice is None:
            return False
        return self.save() if choice else True

    def close(self):
        if self.confirm_saved():
            self.destroy()


if __name__ == '__main__':
    manager = CatalogManager()
    bundled = Path(__file__).with_name('merged_plants_organized.csv')
    if bundled.is_file():
        manager.rows = read_catalog(bundled)
        manager.refresh()
        manager.status.set(f'Opened {bundled.name} · {len(manager.rows)} entries')
    manager.mainloop()
