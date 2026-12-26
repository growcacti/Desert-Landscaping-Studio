"""Reusable structure templates and their placement controls."""
import csv
import hashlib
import shutil
import struct
import math
from pathlib import Path
import re
import tempfile
import tkinter as tk
from tkinter import ttk, messagebox, filedialog

import plan_images

FIELDS = ('name', 'type', 'width_ft', 'depth_ft', 'height_ft', 'color', 'notes')
ARTWORK_FIELDS = ('image', 'rotation', 'opacity', 'flip_horizontal', 'flip_vertical')
STARTER = Path(__file__).with_name('structures.csv')
BUNDLED_DIR=Path(__file__).with_name('Bundled_Structures')
BUNDLED_CSV=BUNDLED_DIR/'templates.csv'
PICTURES={'.png','.jpg','.jpeg','.webp','.bmp','.tif','.tiff'}
MODEL_FIELD = 'model_file'


def validate(record):
    item = {key: str(record.get(key, '')).strip() for key in FIELDS}
    if not item['name'] or not item['type']:
        raise ValueError('Enter a name and type.')
    if not re.fullmatch(r'#[0-9a-fA-F]{6}', item['color']):
        raise ValueError('Use a color such as #54acc7.')
    for key in ('width_ft', 'depth_ft', 'height_ft'):
        value = float(item[key])
        minimum = 0 if key == 'height_ft' else 0.01
        if not math.isfinite(value) or not minimum <= value <= 300:
            raise ValueError(f'{key} must be between {minimum:g} and 300 feet.')
        item[key] = value
    if MODEL_FIELD in record:
        item[MODEL_FIELD]=str(record.get(MODEL_FIELD) or '').strip()
    return item


def validate_template(record):
    item = validate(record)
    item.setdefault(MODEL_FIELD,'')
    artwork = dict(kind='Structure',points=[[0,0],[item['width_ft'],item['depth_ft']]],
                   image=record.get('image') or '',rotation=record.get('rotation') or 0,
                   opacity=100 if record.get('opacity') in ('', None) else record['opacity'])
    for key in ('flip_horizontal','flip_vertical'):
        artwork[key] = str(record.get(key,False)).strip().lower() in ('1','true','yes')
    plan_images.validate(artwork)
    item.update({key:artwork[key] for key in ARTWORK_FIELDS})
    return item


def read(path):
    # Embedded PNG artwork can exceed the csv module's default 128 KiB field limit.
    csv.field_size_limit(max(csv.field_size_limit(),6_000_000))
    with path.open(encoding='utf-8-sig', newline='') as stream:
        rows = [validate_template(record) for record in csv.DictReader(stream)]
    if len({row['name'].casefold() for row in rows}) != len(rows):
        raise ValueError('Structure template names must be unique.')
    return rows


def write(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', newline='',
                                     dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            writer = csv.DictWriter(stream, fieldnames=FIELDS + ARTWORK_FIELDS + (MODEL_FIELD,))
            writer.writeheader()
            writer.writerows(rows)
            stream.close()
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


def resolve_model(ref, directory):
    if not ref:return ''
    path=Path(ref).expanduser()
    if not path.is_absolute():
        path=(BUNDLED_DIR.parent/path) if path.parts and path.parts[0]==BUNDLED_DIR.name else Path(directory)/path
    return str(path.resolve())


def copy_glb(source, directory):
    """Store a private reusable GLB beside the user's structure CSV."""
    source=Path(source)
    with source.open('rb') as stream:
        header=stream.read(12)
        if len(header)!=12 or source.suffix.lower()!='.glb' or header[:4]!=b'glTF':
            raise ValueError('Choose a valid GLB model.')
        version,size=struct.unpack('<II',header[4:])
        if version!=2 or size!=source.stat().st_size:
            raise ValueError('GLB is not a complete glTF 2.0 binary model.')
        digest=hashlib.sha256()
        digest.update(header)
        for chunk in iter(lambda:stream.read(1024*1024),b''):digest.update(chunk)
    folder=Path(directory)/'structure_models';folder.mkdir(parents=True,exist_ok=True)
    stem=re.sub(r'[^a-zA-Z0-9_-]+','_',source.stem)[:70] or 'model'
    target=folder/(stem+'_'+digest.hexdigest()[:16]+'.glb')
    if source.resolve()!=target.resolve():
        # Atomic copy, never overwrite a different named user's model.
        with tempfile.NamedTemporaryFile(dir=folder,delete=False) as temp:
            temp_path=Path(temp.name)
        try:
            shutil.copyfile(source,temp_path)
            temp_path.replace(target)
        finally:
            temp_path.unlink(missing_ok=True)
    return target.relative_to(directory).as_posix()


class StructureLibrary(ttk.Frame):
    def __init__(self, parent, app, path):
        super().__init__(parent, padding=8)
        self.app, self.path = app, path
        try:
            self.rows = read(path if path.exists() else STARTER)
        except (ValueError, OSError, csv.Error) as error:
            self.rows = read(STARTER)
            messagebox.showwarning('Structure catalog', f'Using starter templates. {error}', parent=app)
        if not path.exists() and BUNDLED_CSV.is_file():
            try:
                used={r['name'].casefold() for r in self.rows}
                self.rows.extend(r for r in read(BUNDLED_CSV) if r['name'].casefold() not in used)
            except (OSError,ValueError,csv.Error):pass
        self.listbox = tk.Listbox(self, height=10, width=26, exportselection=False)
        bar = ttk.Scrollbar(self, command=self.listbox.yview)
        self.listbox.configure(yscrollcommand=bar.set)
        self.listbox.grid(row=0, column=0, sticky='nsew')
        bar.grid(row=0, column=1, sticky='ns')
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)
        self.info = ttk.Label(self, wraplength=225, justify='left')
        self.info.grid(row=1, column=0, sticky='w', pady=6)
        self.listbox.bind('<<ListboxSelect>>', self.pick)
        for row, (label, action) in enumerate([
            ('Place selected', self.pick), ('Add template…', lambda: self.edit(False)),
            ('Import picture / GLB folder…', self.import_folder),
            ('Import included models…', self.import_bundled),
            ('Edit selected template…', lambda: self.edit(True)),
            ('Save plan object as template…', self.save_plan_object),
            ('Associate GLB…', self.associate_glb), ('Remove GLB association', self.remove_glb),
            ('Remove template…', self.remove)
        ], 2):
            ttk.Button(self, text=label, command=action).grid(row=row, column=0, sticky='ew', pady=3)
        self.refresh()

    def import_bundled(self):
        try:
            bundled=read(BUNDLED_CSV)
            used={r['name'].casefold() for r in self.rows}
            new=[r for r in bundled if r['name'].casefold() not in used]
            if not new:
                messagebox.showinfo('Included models','The included templates are already in your library.',parent=self);return
            start=len(self.rows);self.persist(self.rows+new);self.refresh(start)
            self.app.status.set(f'Imported {len(new)} reusable templates with linked GLB and top artwork.')
            messagebox.showinfo('Included models',f'Added {len(new)} templates. Existing names and custom templates were kept.',parent=self)
        except (OSError,ValueError,csv.Error) as exc:
            messagebox.showerror('Included models',str(exc),parent=self)

    def import_folder(self):
        directory=filedialog.askdirectory(parent=self,title='Select a folder containing structure pictures and/or GLBs')
        if not directory:return
        def normalized(path):
            name=re.sub(r'(?:__top|_top|[- ]top(?:[- ]down)?)$','',path.stem.strip(),flags=re.I)
            return re.sub(r'[^a-z0-9]+','',name.casefold()),re.sub(r'[_-]+',' ',name).strip()
        groups={};skipped=[]
        try:
            for path in sorted(Path(directory).rglob('*')):
                if not path.is_file() or path.suffix.lower() not in PICTURES|{'.glb'}:continue
                key,name=normalized(path)
                if not key:continue
                group=groups.setdefault(key,{'name':name,'images':[],'models':[]})
                group['models' if path.suffix.lower()=='.glb' else 'images'].append(path)
        except OSError as exc:
            messagebox.showerror('Folder import',str(exc),parent=self);return
        if not groups:
            messagebox.showinfo('Folder import','No PNG, JPG, WEBP or GLB files found.',parent=self);return
        if not messagebox.askyesno('Import reusable structures',
            f'Import {len(groups)} name groups from this folder and subfolders? Matching picture/GLB filenames are linked. Dimensions are editable estimates. Existing names will not be changed.',parent=self):return
        used={r['name'].casefold() for r in self.rows};new=[]
        for group in groups.values():
            name=group['name'];key=name.casefold()
            if key in used:
                skipped.append(name+': already exists');continue
            if len(group['models'])>1 or len(group['images'])>1:
                skipped.append(name+': multiple matching pictures or GLBs; rename them to unique names');continue
            try:
                text=key
                kind,w,d,h,c='Other',10,8,0,'#ad9e90'
                if 'pool' in text:kind,w,d,c='Pool',24,12,'#54acc7'
                elif 'gazebo' in text or 'pergola' in text:kind,w,d,h,c='Gazebo',12,12,9,'#a98965'
                elif 'stone' in text or 'slab' in text:kind,w,d,c='Stone',3,3,'#a29a89'
                elif 'deck' in text or 'patio' in text:kind,w,d,c='Deck',12,10,'#b29a7d'
                elif 'fountain' in text:kind,w,d,h,c='Fountain',4,4,4,'#9da8ad'
                image=plan_images.read_artwork(group['images'][0]) if group['images'] else ''
                model=copy_glb(group['models'][0],self.path.parent) if group['models'] else ''
                new.append(validate_template(dict(name=name,type=kind,width_ft=w,depth_ft=d,height_ft=h if model else 0,
                    color=c,notes='Imported from folder; verify dimensions in feet.',image=image,model_file=model)))
                used.add(key)
            except (OSError,ValueError,RuntimeError) as exc:skipped.append(name+': '+str(exc))
        try:
            if new:
                start=len(self.rows);self.persist(self.rows+new);self.refresh(start)
                self.app.status.set(f'Imported {len(new)} reusable structures.')
            messagebox.showinfo('Folder import',f'Added {len(new)} templates. Skipped {len(skipped)}.'+
                ('\n\n'+'\n'.join(skipped[:12]) if skipped else ''),parent=self)
        except (OSError,ValueError) as exc:messagebox.showerror('Folder import',str(exc),parent=self)

    def selection(self):
        selected = self.listbox.curselection()
        return selected[0] if selected else None

    def refresh(self, selected=None):
        self.listbox.delete(0, 'end')
        for item in self.rows:
            self.listbox.insert('end', item['name'])
        if selected is not None:
            self.listbox.selection_set(selected)
            self.pick()
        else:
            self.info.configure(text='Select a template to place it on the plan.')

    def pick(self, event=None):
        index = self.selection()
        if index is None:
            return
        item = self.rows[index]
        model=resolve_model(item.get(MODEL_FIELD),self.path.parent)
        status='GLB: '+Path(model).name if model and Path(model).is_file() else 'GLB missing (picture fallback)' if model else 'GLB: not associated'
        self.info.configure(text=f"{item['type']} · {item['width_ft']:g} × {item['depth_ft']:g} ft\n{status}\n{item['notes']}")
        self.app.cancel()
        self.app.structures_visible.set(True)
        self.app.tool.set('Structure')
        self.app.status.set('Click the plan to place the selected structure at its default size.')
        self.app.redraw()

    def placement(self, point):
        index = self.selection()
        if index is None:
            return None
        item = self.rows[index].copy()
        x, y = point
        return dict(kind='Structure', structure={key:item[key] for key in FIELDS + (MODEL_FIELD,)}, label=item['name'],
                    points=[point, [x + item['width_ft'], y + item['depth_ft']]],
                    **{key:item[key] for key in ARTWORK_FIELDS})

    def persist(self, rows):
        try:
            write(self.path, rows)
        except OSError as error:
            raise ValueError(str(error)) from error
        self.rows = rows

    def save_plan_object(self):
        index = self.app.selected
        if index is None or self.app.project['objects'][index]['kind'] not in ('Structure', 'Image'):
            messagebox.showinfo('Reusable structure','Select a deck, pool, or image on the plan first.',
                                parent=self.app)
            return
        obj = self.app.project['objects'][index]
        _,_,width,depth = plan_images.geometry(obj)
        fields = dict(type='Other',height_ft=0,color='#ad9e90',notes='')
        fields.update(obj.get('structure',{}))
        # Retain the current reusable template link when saving a placed copy.
        old=next((r for r in self.rows if r['name'].casefold()==str(fields.get('name','')).casefold()),None)
        if old:fields[MODEL_FIELD]=old.get(MODEL_FIELD,'')
        fields.update(name=obj.get('label','') or 'New structure',width_ft=width,depth_ft=depth,
                      image=obj.get('image',''),rotation=obj.get('rotation',0),opacity=obj.get('opacity',100))
        for key in ('flip_horizontal','flip_vertical'):
            fields[key]=obj.get(key,False)
        name = fields['name']
        used = {row['name'].casefold() for row in self.rows}
        number = 2
        while fields['name'].casefold() in used:
            fields['name'] = f'{name} ({number})'
            number += 1
        self.template_form(fields, None)

    def edit(self, editing):
        index = self.selection() if editing else None
        if editing and index is None:
            return
        fields = self.rows[index].copy() if editing else dict(zip(
            FIELDS, ('New structure', 'Other', 10, 8, 0, '#ad9e90', '')))

        self.template_form(fields, index)

    def template_form(self, fields, index):
        model=fields.get(MODEL_FIELD,'')
        fields = {key:fields.get(key,'') for key in FIELDS + ARTWORK_FIELDS}
        fields['rotation'] = fields['rotation'] if fields['rotation'] != '' else 0
        fields['opacity'] = fields['opacity'] if fields['opacity'] != '' else 100

        def apply(values):
            item = validate_template({**values,MODEL_FIELD:model})
            if any(i != index and row['name'].casefold() == item['name'].casefold()
                   for i, row in enumerate(self.rows)):
                raise ValueError('Choose a unique template name.')
            rows = self.rows.copy()
            target = len(rows) if index is None else index
            rows[target:target+1] = [item]
            self.persist(rows)
            self.refresh(target)

        self.app.form('Structure template · dimensions in feet', fields, apply, plan_art=True)

    def associate_glb(self):
        index=self.selection()
        if index is None:
            messagebox.showinfo('Associate GLB','Select a pool, deck or other structure template first.',parent=self)
            return
        file=filedialog.askopenfilename(parent=self,title='Choose structure GLB',filetypes=[('glTF binary model','*.glb'),('All files','*')])
        if not file:return
        if self.rows[index].get(MODEL_FIELD) and not messagebox.askyesno('Replace model','Replace the model association for this template?',parent=self):
            return
        try:
            model=copy_glb(file,self.path.parent)
            rows=self.rows.copy();rows[index]={**rows[index],MODEL_FIELD:model}
            self.persist(rows);self.refresh(index)
            self.app.status.set('GLB linked and copied to your reusable structure model library.')
        except (OSError,ValueError) as error:
            messagebox.showerror('Could not associate GLB',str(error),parent=self)

    def remove_glb(self):
        index=self.selection()
        if index is None or not self.rows[index].get(MODEL_FIELD):return
        if not messagebox.askyesno('Remove association','Remove this template’s GLB link? The model file and 2D picture will be kept.',parent=self):return
        try:
            rows=self.rows.copy();rows[index]={**rows[index],MODEL_FIELD:''}
            self.persist(rows);self.refresh(index)
        except (OSError,ValueError) as error:
            messagebox.showerror('Could not remove association',str(error),parent=self)

    def remove(self):
        index = self.selection()
        if index is None or not messagebox.askyesno(
                'Remove template', f"Remove {self.rows[index]['name']} from the structure catalog?", parent=self):
            return
        try:
            self.persist(self.rows[:index] + self.rows[index+1:])
        except ValueError as error:
            messagebox.showerror('Could not save structure catalog', str(error), parent=self)
            return
        self.refresh()
