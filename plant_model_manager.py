"""Bulk GLB associations and map artwork for Desert Landscape Studio.
Only standard-library Tkinter in Studio; Blender is launched externally.
"""
import base64
import csv
import copy
import re
import subprocess
import unicodedata
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

MODEL_SUFFIXES={'.glb','.gltf','.obj','.blend'}


def norm(s):
    """Exact normalized token matching, not fuzzy guesses."""
    s=unicodedata.normalize('NFKD',str(s or '')).casefold()
    s=''.join(c for c in s if not unicodedata.combining(c))
    return ''.join(c for c in s if c.isalnum())


def find_top(model):
    p=Path(model)
    names=[p.stem+'__top.png',p.stem+'_top.png',p.stem+'.png']
    for directory in (p.parent,p.parent.parent/'PNG',p.parent.parent/'Top_Down',p.parent.parent/'top_down'):
        for name in names:
            candidate=directory/name
            if candidate.is_file():return str(candidate.resolve())
    return ''


def scan_index(paths, indexes=()):
    """Return candidate data keyed by model and normalized exact aliases."""
    result={}
    for file in paths:
        p=Path(file)
        if p.is_file() and p.suffix.lower() in MODEL_SUFFIXES and p.name.casefold()!='plant_library.blend':
            key=str(p.resolve())
            result[key]={'path':key,'top':find_top(key),'names':{norm(p.stem)},'botanical':set()}
    for file in indexes:
        p=Path(file)
        with p.open(encoding='utf-8-sig',newline='') as f:
            for row in csv.DictReader(f):
                model=(p.parent/row.get('model_file','')).resolve()
                if str(model) not in result:continue
                rec=result[str(model)]
                for name in [row.get('display_name',''), row.get('name',''),row.get('reference_filename','')]+str(row.get('aliases','') or '').split(';'):
                    if name:
                        rec['names'].update([norm(name),norm(Path(name).stem)])
                if row.get('botanical'):rec['botanical'].add(norm(row['botanical']))
                if row.get('top_file'):
                    top=(p.parent/row['top_file']).resolve()
                    if top.is_file() and top.suffix.lower()=='.png':rec['top']=str(top)
    return result


def proposals(catalog, candidates):
    result={}
    for plant in catalog:
        key=plant['name'].strip().casefold()
        n,b=norm(plant['name']),norm(plant.get('botanical'))
        found=[]
        for rec in candidates.values():
            score=0
            if b and b in rec['botanical']:score=100
            elif n and n in rec['names']:score=90
            elif b and b in rec['names']:score=80
            if score:found.append((score,rec))
        if not found:continue
        # A conflict between exact common-name and botanical matches should
        # be reviewed: do not silently resolve an inconsistent catalog row.
        named={r['path'] for r in candidates.values() if n and n in r['names']}
        scientific={r['path'] for r in candidates.values() if b and (b in r['botanical'] or b in r['names'])}
        if named and scientific and named.isdisjoint(scientific):
            result[key]=None;continue
        if len(named)==1 and scientific and named.issubset(scientific):
            # Cultivars can share their botanical name; an unambiguous exact
            # common name (e.g. Pink Oleander) selects the correct variant.
            result[key]=next(r for _,r in found if r['path'] in named);continue
        strongest=max(score for score,rec in found)
        choices={r['path']:r for score,r in found if score==strongest}
        if len(choices)==1:result[key]=next(iter(choices.values()))
        else:result[key]=None  # ambiguity: never silently guess
    return result


def single_plant_payload(project,models):
    plant=project['objects'][0]['plant']
    key=plant['name'].strip().casefold()
    return {'title':plant['name'],'width':project['width'],'depth':project['depth'],'objects':[
        dict(kind='Plant',name=plant['name'],color=plant['color'],category=plant['category'],
             point=project['objects'][0]['points'][0],spread=plant['spread_ft'],height=plant['height_ft'],
             model=models.get(key,''),rotation=0,flip_horizontal=False,flip_vertical=False)]}


class ModelManager(tk.Toplevel):
    def __init__(self,app,read_config,save_config,validate_plant):
        super().__init__(app)
        self.app=app;self.read_config=read_config;self.save_config=save_config;self.validate_plant=validate_plant
        self.title('3D Plant Model Manager')
        width=max(760,min(1120,self.winfo_screenwidth()-60));height=max(520,min(710,self.winfo_screenheight()-90))
        self.geometry(f'{width}x{height}');self.minsize(760,510);self.transient(app)
        self.data=read_config();self.candidates={};self.suggestions={};self.paths=set();self.indexes=set()
        self.rows={};self.photos=[];self.query=tk.StringVar();self.filter=tk.StringVar(value='All plants');self.preview_plant=None;self.preview_model=''
        self.overwrite=tk.BooleanVar(value=False)
        self.replace_art=tk.BooleanVar(value=False)
        self.update_placed=tk.BooleanVar(value=False)
        self.message=tk.StringVar(value='Choose a model folder or multiple GLB files to discover matches.')
        top=ttk.Frame(self,padding=8);top.pack(fill='x')
        for label,cmd in [('Scan model folder…',self.scan_folder),('Choose multiple model files…',self.choose_files),('Refresh status',self.refresh)]:
            ttk.Button(top,text=label,command=cmd).pack(side='left',padx=3)
        search=ttk.Frame(self,padding=(8,0,8,4));search.pack(fill='x')
        ttk.Label(search,text='Search').pack(side='left')
        ttk.Entry(search,textvariable=self.query,width=32).pack(side='left',padx=5)
        ttk.Combobox(search,textvariable=self.filter,state='readonly',values=['All plants','Assigned','Unassigned','Missing files','Suggested','Ambiguous'],width=17).pack(side='left',padx=5)
        self.query.trace_add('write',lambda *args:self.refresh());self.filter.trace_add('write',lambda *args:self.refresh())
        body=ttk.Panedwindow(self,orient='horizontal');body.pack(fill='both',expand=True,padx=8,pady=4)
        left=ttk.Frame(body);body.add(left,weight=3)
        self.tree=ttk.Treeview(left,columns=('plant','botanical','status','model','suggestion','png'),
            displaycolumns=('plant','status','png'),show='headings',selectmode='extended')
        for col,title,width in [('plant','Plant name',210),('botanical','Botanical name',155),('status','3D model',95),('model','Assigned model',160),('suggestion','Proposed model',155),('png','Top PNG',80)]:
            self.tree.heading(col,text=title);self.tree.column(col,width=width,minwidth=60,stretch=col=='plant')
        vs=ttk.Scrollbar(left,orient='vertical',command=self.tree.yview);hs=ttk.Scrollbar(left,orient='horizontal',command=self.tree.xview)
        self.tree.configure(yscrollcommand=vs.set,xscrollcommand=hs.set)
        vs.pack(side='right',fill='y');hs.pack(side='bottom',fill='x');self.tree.pack(fill='both',expand=True)
        self.tree.bind('<<TreeviewSelect>>',self.preview)
        self.tree.bind('<Double-1>',self.double_click_plant)
        self.tree.bind('<Return>',lambda e:self.preview_selected_model())
        right=ttk.Frame(body,padding=6,width=350);body.add(right,weight=2)
        self.detail=ttk.Label(right,text='Select a plant',wraplength=330,justify='left');self.detail.pack(fill='x',pady=(0,4))
        previews=ttk.Frame(right);previews.pack(fill='x',pady=3)
        for i,title in enumerate(('Stored plant art','Linked top-down PNG')):
            previews.columnconfigure(i,weight=1)
            ttk.Label(previews,text=title,anchor='center').grid(row=0,column=i,sticky='ew')
        self.current_img=ttk.Label(previews,anchor='center',text='No plant selected')
        self.current_img.grid(row=1,column=0,padx=4,pady=3,sticky='nsew')
        self.top_img=ttk.Label(previews,anchor='center',text='No linked PNG')
        self.top_img.grid(row=1,column=1,padx=4,pady=3,sticky='nsew')
        buttons=ttk.Frame(right);buttons.pack(fill='x',pady=4)
        for i,(label,action) in enumerate([
            ('View selected plant in 3D',self.preview_selected_model),
            ('Edit plant details…',self.edit_plant),
            ('Replace GLB…',self.manual_model),
            ('Replace top PNG…',self.manual_top),
            ('Larger plant PNG…',self.large_top),
            ('Edit mesh in Blender…',self.preview_blender),
            ('Select for drawing',self.select_for_drawing),
        ]):
            if i==0:
                ttk.Button(buttons,text=label,command=action).grid(row=0,column=0,columnspan=2,sticky='ew',padx=2,pady=2)
            else:
                ttk.Button(buttons,text=label,command=action).grid(row=1+(i-1)//2,column=(i-1)%2,sticky='ew',padx=2,pady=2)
        buttons.columnconfigure(0,weight=1);buttons.columnconfigure(1,weight=1)
        ttk.Label(right,text='Double-click a plant to view its model. Ctrl/Shift-click for bulk selections.',wraplength=320,justify='left').pack(fill='x',pady=2)
        bulk=ttk.LabelFrame(self,text='Bulk associations and artwork',padding=(6,3));bulk.pack(fill='x',padx=8,pady=3)
        for i,(label,cb) in enumerate([
            ('Assign all proposed',lambda:self.accept(False)),('Assign selected',lambda:self.accept(True)),
            ('Remove associations',self.remove),('Apply all top PNGs',lambda:self.apply_art(False)),
            ('Apply selected PNGs',lambda:self.apply_art(True)),('Save reusable libraries',self.persist_library)]):
            bulk.columnconfigure(i%3,weight=1)
            ttk.Button(bulk,text=label,command=cb).grid(row=i//3,column=i%3,sticky='ew',padx=2,pady=2)
        options=ttk.Frame(self,padding=(8,0));options.pack(fill='x')
        ttk.Checkbutton(options,text='Replace existing model links',variable=self.overwrite).pack(side='left',padx=2)
        ttk.Checkbutton(options,text='Replace stored 2D artwork',variable=self.replace_art).pack(side='left',padx=5)
        ttk.Checkbutton(options,text='Update placed plants too',variable=self.update_placed).pack(side='left',padx=5)
        footer=ttk.Frame(self,padding=(8,2));footer.pack(fill='x')
        ttk.Label(footer,textvariable=self.message,wraplength=max(500,width-110)).pack(side='left',fill='x',expand=True)
        ttk.Button(footer,text='Close',command=self.destroy).pack(side='right')
        root=Path(__file__).resolve().parent/'Phoenix_3D_Assets'
        if (root/'plant_model_index.csv').is_file():
            self.paths.update((root/'GLB').glob('*.glb'))
            self.indexes.add(root/'plant_model_index.csv')
            self.scan()
        else:self.refresh()
        self.grab_set()

    def selected(self):
        return [self.rows[i] for i in self.tree.selection() if i in self.rows]

    def one(self):
        plants=self.selected()
        if len(plants)!=1:
            messagebox.showinfo('Select one plant','Select a single plant in the manager list.',parent=self);return None
        return plants[0]

    @staticmethod
    def key(plant):return plant['name'].strip().casefold()

    def get_top(self,p):
        key=self.key(p);path=self.data.get('top_images',{}).get(key)
        if path and Path(path).is_file():return path
        model=self.data.get('models',{}).get(key)
        if model:
            rec=self.candidates.get(model,{})
            top=rec.get('top') or find_top(model)
            if top and Path(top).is_file():return top
            return ''
        matched=self.suggestions.get(key)
        return matched.get('top','') if matched else ''

    def refresh(self):
        selected={self.key(p) for p in self.selected()}
        self.tree.delete(*self.tree.get_children());self.rows.clear()
        self.suggestions=proposals(self.app.catalog,self.candidates)
        q=self.query.get().casefold().strip();f=self.filter.get()
        count=0
        for p in sorted(self.app.catalog,key=lambda p:p['name'].casefold()):
            k=self.key(p);model=self.data.get('models',{}).get(k,'')
            match=self.suggestions.get(k);ambiguous=k in self.suggestions and match is None
            status='Missing file' if model and not Path(model).is_file() else 'Assigned' if model else 'Unassigned'
            if q and q not in (p['name']+' '+p.get('botanical','')+' '+model).casefold():continue
            if (f=='Assigned' and status!='Assigned') or (f=='Unassigned' and status!='Unassigned') or (f=='Missing files' and status!='Missing file') or (f=='Suggested' and not match) or (f=='Ambiguous' and not ambiguous):continue
            item=self.tree.insert('','end',values=(p['name'],p.get('botanical',''),status,Path(model).name if model else '',Path(match['path']).name if match else 'Multiple matches' if ambiguous else '', 'Ready' if self.get_top(p) else '—'))
            self.rows[item]=p;count+=1
            if k in selected:self.tree.selection_add(item)
        if not self.tree.selection() and self.rows:
            first=next(iter(self.rows))
            self.tree.selection_set(first);self.tree.focus(first);self.tree.see(first)
        elif self.tree.selection():
            self.tree.focus(self.tree.selection()[0]);self.tree.see(self.tree.selection()[0])
        assigned=sum(bool(self.data.get('models',{}).get(self.key(p))) and Path(self.data['models'][self.key(p)]).is_file() for p in self.app.catalog)
        self.message.set(f'{count} shown · {assigned}/{len(self.app.catalog)} model associations · {sum(bool(x) for x in self.suggestions.values())} unique proposals · {sum(x is None for x in self.suggestions.values())} ambiguous. Changes to associations save immediately.')
        self.preview()

    def scan(self):
        try:self.candidates=scan_index(self.paths,self.indexes)
        except (OSError,ValueError,csv.Error) as e:
            messagebox.showerror('Model scan failed',str(e),parent=self);return
        self.refresh()

    def scan_folder(self):
        path=filedialog.askdirectory(parent=self,title='Select the extracted model pack folder, or a GLB folder')
        if not path:return
        root=Path(path)
        self.paths.update(p for p in root.rglob('*') if p.is_file() and p.suffix.lower() in MODEL_SUFFIXES)
        self.indexes.update(root.rglob('plant_model_index.csv'))
        if (root.parent/'plant_model_index.csv').is_file():self.indexes.add(root.parent/'plant_model_index.csv')
        self.scan()

    def choose_files(self):
        files=filedialog.askopenfilenames(parent=self,title='Select multiple plant models',filetypes=[('3D models','*.glb *.gltf *.obj *.blend'),('All files','*')])
        if not files:return
        for p in map(Path,files):
            self.paths.add(p)
            for parent in (p.parent,p.parent.parent):
                f=parent/'plant_model_index.csv'
                if f.is_file():self.indexes.add(f)
        self.scan()

    def commit(self,models=None,tops=None,remove=()):
        # Re-read to preserve settings and associations changed outside this window.
        try:
            data=self.read_config()
            for k in remove:
                data.setdefault('models',{}).pop(k,None)
                data.setdefault('top_images',{}).pop(k,None)
            disabled=set(data.get('disabled_models', []))
            disabled.update(remove)
            disabled.difference_update((models or {}).keys())
            data['disabled_models']=sorted(disabled)
            data.setdefault('models',{}).update(models or {})
            data.setdefault('top_images',{}).update(tops or {})
            self.save_config(data);self.data=self.read_config()
        except (OSError,ValueError,TypeError) as e:
            messagebox.showerror('Association save failed',str(e),parent=self);return False
        self.refresh();return True

    def accept(self,only_selected):
        plants=self.selected() if only_selected else self.app.catalog
        models={};tops={}
        for p in plants:
            k=self.key(p);r=self.suggestions.get(k)
            assigned=self.data.get('models',{}).get(k)
            if not r or (not self.overwrite.get() and assigned and Path(assigned).is_file()):continue
            models[k]=r['path']
            tops[k]=r.get('top','')
        if not models:messagebox.showinfo('No new matches','No unassigned unique proposals. Scan the model folder first, or manually choose a model for ambiguous names.',parent=self);return
        if messagebox.askyesno('Assign proposed models',f'Save {len(models)} model associations? Existing 2D artwork will not change.',parent=self):
            if self.commit(models,tops):self.message.set(f'Saved {len(models)} model associations. Use Apply top PNGs to update the 2D artwork separately.')

    def manual_model(self):
        p=self.one()
        if not p:return
        file=filedialog.askopenfilename(parent=self,title='Model for '+p['name'],filetypes=[('3D models','*.glb *.gltf *.obj *.blend')])
        if not file:return
        path=Path(file).resolve()
        if path.suffix.lower() not in MODEL_SUFFIXES or not path.is_file():messagebox.showerror('Invalid model','Choose an existing 3D model.',parent=self);return
        k=self.key(p)
        if self.data.get('models',{}).get(k) and not messagebox.askyesno('Replace model','Replace the existing model for '+p['name']+'?',parent=self):return
        top=self.candidates.get(str(path),{}).get('top') or find_top(path)
        self.commit({k:str(path)},{k:top})

    def manual_top(self):
        p=self.one()
        if not p:return
        f=filedialog.askopenfilename(parent=self,title='Select top-down PNG for '+p['name'],filetypes=[('PNG image','*.png')])
        if f:
            try:self.image_data(f,p)
            except (OSError,ValueError) as e:messagebox.showerror('PNG failed',str(e),parent=self);return
            self.commit(tops={self.key(p):str(Path(f).resolve())})

    def remove(self):
        plants=self.selected()
        if plants and messagebox.askyesno('Remove associations',f'Remove links for {len(plants)} plants? The original model/image files and catalog art will not be deleted.',parent=self):
            self.commit(remove=[self.key(p) for p in plants])

    def image_data(self,path,plant):
        raw=Path(path).read_bytes()
        encoded=base64.b64encode(raw).decode('ascii')
        return self.validate_plant(dict(plant,image=encoded))['image']

    def apply_art(self,selected_only):
        plants=self.selected() if selected_only else self.app.catalog
        changes={};errors=[]
        for p in plants:
            k=self.key(p);path=self.get_top(p)
            if not path or (p.get('image') and not self.replace_art.get()):continue
            try:changes[k]=self.image_data(path,p)
            except (OSError,ValueError) as e:errors.append(f'{p["name"]}: {e}')
        if not changes:
            messagebox.showinfo('No artwork changes','No applicable PNGs. Scan model folder or allow replacing existing 2D artwork.\n'+'\n'.join(errors[:4]),parent=self);return
        if not messagebox.askyesno('Update artwork',f'Apply {len(changes)} top-down PNGs to the current catalog? Existing artwork is kept unless replacement was checked. Save your design and reusable library when ready.',parent=self):return
        placed=[]
        if self.update_placed.get():
            placed=[o for o in self.app.project['objects'] if o['kind']=='Plant' and self.key(o['plant']) in changes and (self.replace_art.get() or not o['plant'].get('image'))]
        if placed:self.app.snapshot()
        for p in self.app.catalog:
            if self.key(p) in changes:p['image']=changes[self.key(p)]
        for o in placed:o['plant']['image']=changes[self.key(o['plant'])]
        self.app.dirty=True;self.app.image_cache.clear();self.app.base_image_cache.clear();self.app.refresh_catalog();self.app.redraw()
        self.refresh();self.message.set(f'Applied {len(changes)} catalog PNGs and {len(placed)} placed plants. Save design and reusable libraries.')
        if errors:messagebox.showwarning('Some images skipped','\n'.join(errors[:10]),parent=self)

    def persist_library(self):
        if messagebox.askyesno('Save reusable libraries','Save the current plant and ground material catalog for future sessions?',parent=self):
            self.app.save_libraries()

    def preview(self,event=None):
        self.photos=[];self.current_img.configure(image='',text='');self.top_img.configure(image='',text='')
        plants=self.selected()
        if len(plants)!=1:
            self.detail.configure(text=f'{len(plants)} plants selected' if plants else 'Select one plant');return
        p=plants[0];k=self.key(p);model=self.data.get('models',{}).get(k,'');match=self.suggestions.get(k)
        note='\nIllustrative model for unidentified artwork' if k in self.data.get('approximate_models',[]) else ''
        model_label=('Model: '+Path(model).name) if model else ('Suggested: '+Path(match['path']).name) if match else 'No model assigned'
        top=self.get_top(p)
        self.detail.configure(text=f"{p['name']}\n{p.get('botanical','')}\n{p.get('category','')} · {p.get('spread_ft','?')} ft wide × {p.get('height_ft','?')} ft high\n{model_label}\nPNG: {Path(top).name if top else 'none'}"+note)
        try:
            photo=self.app.plant_image({'image':p.get('image','')},125)
            if photo:self.photos.append(photo);self.current_img.configure(image=photo,text='')
            else:self.current_img.configure(text='No artwork')
            top=self.get_top(p)
            if top:
                # Use the same thumbnail path as the Studio and keep a live PhotoImage reference.
                tmp={'image':base64.b64encode(Path(top).read_bytes()).decode('ascii')}
                photo=self.app.plant_image(tmp,125)
                if photo:self.photos.append(photo);self.top_img.configure(image=photo,text='')
                else:self.top_img.configure(text='Preview unavailable')
            else:self.top_img.configure(text='No matching PNG')
        except (OSError,ValueError,tk.TclError):self.top_img.configure(text='Preview unavailable')

    def double_click_plant(self,event):
        item=self.tree.identify_row(event.y)
        if item:
            self.tree.selection_set(item);self.tree.focus(item)
            self.preview_selected_model()

    def select_for_drawing(self):
        plant=self.one()
        if plant:
            self.app.select_catalog_plant(plant)
            self.destroy()

    def restore_grab(self,event,window):
        if event.widget is window:
            try:
                if self.winfo_exists():self.grab_set();self.lift()
            except tk.TclError:pass

    def selected_model(self,plant):
        key=self.key(plant)
        model=self.data.get('models',{}).get(key,'')
        if model and Path(model).is_file():return model
        match=self.suggestions.get(key)
        return match['path'] if match and Path(match['path']).is_file() else ''

    def large_top(self):
        p=self.one()
        if not p:return
        top=self.get_top(p)
        try:data=base64.b64encode(Path(top).read_bytes()).decode('ascii') if top else p.get('image','')
        except OSError as exc:
            messagebox.showerror('Plant picture',str(exc),parent=self);return
        if not data:messagebox.showinfo('Plant picture','No image is assigned to this plant.',parent=self);return
        win=tk.Toplevel(self);win.title(p['name']+' — top view');win.transient(self)
        try:
            photo=self.app.plant_image({'image':data},min(600,self.winfo_screenheight()-150))
            if not photo:raise ValueError('The picture could not be displayed.')
            win.photo=photo
            ttk.Label(win,image=photo).pack(padx=12,pady=12)
            ttk.Button(win,text='Close',command=win.destroy).pack(pady=6)
            win.bind('<Destroy>',lambda e:self.restore_grab(e,win),add='+');win.grab_set()
        except (OSError,ValueError,tk.TclError) as exc:
            win.destroy();messagebox.showerror('Plant picture',str(exc),parent=self)

    def edit_plant(self):
        p=self.one()
        if not p:return
        win=tk.Toplevel(self);win.title('Edit plant — '+p['name']);win.transient(self)
        fields=('name','botanical','category','spread_ft','height_ft','water','sun','color','notes','source')
        labels=('Name','Botanical name','Category','Mature spread (ft)','Mature height (ft)','Water','Sun','Color (#rrggbb)','Notes','Source')
        vars={}
        for i,(key,label) in enumerate(zip(fields,labels)):
            ttk.Label(win,text=label).grid(row=i,column=0,padx=10,pady=4,sticky='w')
            v=tk.StringVar(win,value=str(p.get(key,'')));vars[key]=v
            widget=ttk.Combobox(win,textvariable=v,values=('Tree','Cactus','Shrub','Accent','Groundcover'),state='readonly') if key=='category' else ttk.Entry(win,textvariable=v,width=48)
            widget.grid(row=i,column=1,padx=10,pady=4,sticky='ew')
        win.columnconfigure(1,weight=1)
        save_library=tk.BooleanVar(win,value=True)
        ttk.Checkbutton(win,text='Save edits to reusable plant library',variable=save_library).grid(row=len(fields),column=0,columnspan=2,sticky='w',padx=10,pady=6)
        ttk.Label(win,text='Existing placed plants retain their own dimensions and name. Model and PNG links are preserved when renaming.',wraplength=480).grid(row=len(fields)+1,column=0,columnspan=2,padx=10,pady=3)
        def apply():
            try:
                values={k:v.get() for k,v in vars.items()}
                plant=self.validate_plant({**p,**values})
                old_key=self.key(p);new_key=self.key(plant)
                if any(row is not p and self.key(row)==new_key for row in self.app.catalog):
                    raise ValueError('Choose a unique plant name.')
                if new_key!=old_key:
                    data=self.read_config()
                    if data.get('models',{}).get(old_key):
                        data.setdefault('models',{})[new_key]=data['models'][old_key]
                    if data.get('top_images',{}).get(old_key):
                        data.setdefault('top_images',{})[new_key]=data['top_images'][old_key]
                    self.save_config(data)
                p.update(plant);self.app.dirty=True
                self.app.refresh_catalog()
                if save_library.get():self.app.save_libraries()
                self.data=self.read_config();self.refresh()
                if not any(row is p for row in self.rows.values()):
                    self.query.set('');self.filter.set('All plants')
                for item,row in self.rows.items():
                    if row is p:self.tree.selection_set(item);self.tree.focus(item);self.tree.see(item);break
                self.preview();win.destroy()
                self.message.set('Plant details updated.'+(' Reusable library save requested.' if save_library.get() else ' Save reusable libraries to keep changes.'))
            except (OSError,ValueError,TypeError,KeyError) as exc:
                messagebox.showerror('Check plant details',str(exc),parent=win)
        bar=ttk.Frame(win);bar.grid(row=len(fields)+2,column=0,columnspan=2,pady=10)
        ttk.Button(bar,text='Apply',command=apply).pack(side='left',padx=4)
        ttk.Button(bar,text='Cancel',command=win.destroy).pack(side='left',padx=4)
        win.bind('<Destroy>',lambda e:self.restore_grab(e,win),add='+');win.grab_set();win.focus_set()

    def preview_selected_model(self):
        p=self.one()
        if not p:return
        model=self.selected_model(p)
        if not model:
            messagebox.showinfo('Plant 3D preview','No usable 3D file. Choose / replace GLB first.',parent=self);return
        from model_landscape_preview import ModelLandscapePreview
        self.preview_plant=copy.deepcopy(p);self.preview_model=model
        view=ModelLandscapePreview(self,single_plant_payload)
        view.title('3D plant preview — '+p['name'])
        view.quality.set('Draft')
        view.refresh_button.configure(text='Reload model')
        view.geometry(f'{min(960,self.winfo_screenwidth()-40)}x{min(690,self.winfo_screenheight()-80)}')
        view.bind('<Destroy>',lambda e:self.restore_grab(e,view),add='+')
        view.grab_set()

    # ModelLandscapePreview uses this manager as a small, independent plan.
    def guarded_config(self):
        return {**self.data,'models':{self.key(self.preview_plant):self.preview_model}}

    def executable(self,data):
        return self.app.executable(data)

    def visible_plan(self):
        plant=self.preview_plant
        size=max(1.,float(plant['spread_ft'])*1.18)
        return {'title':plant['name'],'width':size,'depth':size,'objects':[{'kind':'Plant','plant':plant,'points':[[size/2,size/2],[size/2,size/2]]}]}

    def preview_blender(self):
        p=self.one()
        if not p:return
        model=self.selected_model(p)
        if not model or not Path(model).is_file():messagebox.showinfo('Preview model','Assign an existing model first.',parent=self);return
        if not messagebox.askokcancel('Edit mesh in Blender',
            'To reshape leaves, stems or branches, edit the mesh in Blender.\n\n'
            'Save a separate .blend working copy, then export a NEW glTF Binary (.glb) file. '
            'Back in this manager, select the same plant and click Replace GLB. '
            'Keep your original model as a backup. If this file is shared by other plants, replacing the link '
            'for just this plant will not affect the others.\n\nOpen Blender now?',parent=self):return
        exe=self.app.executable(self.data)
        if not exe:return
        try:
            if Path(model).suffix.lower()=='.blend':subprocess.Popen([exe,model]);return
            import_op='bpy.ops.wm.obj_import' if Path(model).suffix.lower()=='.obj' else 'bpy.ops.import_scene.gltf'
            script='import bpy; bpy.ops.object.select_all(action="SELECT"); bpy.ops.object.delete(use_global=False); '+import_op+'(filepath='+repr(model)+')'
            script+='; bpy.ops.object.select_all(action="SELECT")'
            script+="; exec(\"for area in bpy.context.screen.areas:\\n if area.type == 'VIEW_3D':\\n  region = next((r for r in area.regions if r.type == 'WINDOW'), None)\\n  if region:\\n   with bpy.context.temp_override(area=area, region=region): bpy.ops.view3d.view_selected()\")"
            subprocess.Popen([exe,'--factory-startup','--python-expr',script])
        except OSError as e:messagebox.showerror('Blender launch',str(e),parent=self)
