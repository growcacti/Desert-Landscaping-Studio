#!/usr/bin/env python3
"""Launch Desert Landscape Studio with an optional external Blender menu."""
from pathlib import Path
import json
import hashlib
import csv
from functools import lru_cache
import math
import shutil
import subprocess
import tempfile
import tkinter as tk
from tkinter import filedialog, messagebox
import os
import sys
import webbrowser

import desert_landscape as studio
import plan_images
import structure_library
import bundled_library
from plant_model_manager import ModelManager
from model_landscape_preview import ModelLandscapePreview

HERE = Path(__file__).resolve().parent
from portable_paths import DATA, ROOT, keep_asset, relative, resolve
CONFIG = DATA / 'blender_bridge.json'
WORKER = HERE / 'blender_scene_worker.py'
MODEL_TYPES = [('3D models', '*.glb *.gltf *.obj *.blend'), ('All files', '*')]


def read_config(catalog=()):
    if not CONFIG.exists():
        return bundled_library.effective_associations({}, catalog)
    data = json.loads(CONFIG.read_text(encoding='utf-8'))
    if not isinstance(data, dict) or not isinstance(data.get('models', {}), dict) or not isinstance(data.get('top_images', {}), dict):
        raise ValueError('Invalid Blender settings file: ' + str(CONFIG))
    if not isinstance(data.get('disabled_models', []), list):
        raise ValueError('Invalid disabled model settings')
    return bundled_library.effective_associations(data, catalog)


def save_config(data):
    CONFIG.parent.mkdir(parents=True, exist_ok=True)
    tmp = CONFIG.with_suffix('.tmp')
    data = dict(data)
    data.pop('approximate_models', None)
    for field in ('models', 'top_images'):
        data[field] = {key: keep_asset(value) for key,value in data.get(field, {}).items()}
    if data.get('executable'):
        data['executable'] = relative(resolve(data['executable']))
    tmp.write_text(json.dumps(data, indent=2), encoding='utf-8')
    tmp.replace(CONFIG)


def model_key(plant):
    return plant['name'].strip().casefold()


def surface_info(name, image='', kind='ground', color='', opacity=100):
    """Choose illustrative material settings from a selected catalog record."""
    n = name.casefold()
    if kind == 'ground':
        if any(t in n for t in ('paver', 'brick', 'concrete', 'patio', 'asphalt', 'flagstone')):
            kind = 'paving'
        elif any(t in n for t in ('mulch', 'bark')):
            kind = 'mulch'
        elif any(t in n for t in ('wood', 'deck')):
            kind = 'wood'
        elif any(t in n for t in ('water', 'pool')):
            kind = 'water'
        elif any(t in n for t in ('soil', 'sand', 'earth', 'dirt')):
            kind = 'soil'
        else:
            kind = 'gravel'
    tile_ft = 2.0
    if 'half inch' in n or '1/2' in n or 'three eight' in n or '3/8' in n:
        tile_ft = 1.0
    elif 'three quarter' in n or '3/4' in n:
        tile_ft = 1.5
    return {'name': name, 'kind': kind, 'tile_ft': tile_ft,
            'texture': hashlib.sha256(image.encode('ascii')).hexdigest() if image else '',
            'opacity': float(opacity)/100}


def structure_model_fields(obj, entry):
    model=obj.get('resolved_structure_model','')
    if not model:
        ref=obj.get('structure',{}).get('model_file','')
        model=structure_library.resolve_model(ref,studio.USER_LIBRARY.parent)
    if not model:return
    entry['structure_model_requested']=model
    if not Path(model).is_file() or Path(model).suffix.lower()!='.glb':return
    x,y,w,d=plan_images.geometry(obj)
    if min(w,d)<=0:return
    entry.update(model=model, point=[x+w/2,y+d/2], width_ft=w, depth_ft=d,
                 rotation=obj.get('rotation',0), flip_horizontal=obj.get('flip_horizontal',False),
                 flip_vertical=obj.get('flip_vertical',False))
    if obj['kind']=='Image':
        entry['height']=float(obj.get('linked_structure_height',0))


def build_payload(project, models):
    """Prepare plan geometry in feet. No Blender imports in the Studio process."""
    p = {'title': project.get('title', 'Landscape'), 'width': project['width'],
         'depth': project['depth'], 'objects': [], 'textures': {}}
    for o in project['objects']:
        k = o['kind']
        if k == 'Plant':
            plant = o['plant']
            model = models.get(model_key(plant)) or ''
            if model and not Path(model).is_file():
                raise ValueError(f"Missing model for {plant['name']}: {model}")
            p['objects'].append(dict(kind=k, name=plant['name'], color=plant['color'],
                category=plant['category'], point=o['points'][0], spread=plant['spread_ft'],
                height=plant['height_ft'], model=model, rotation=o.get('rotation', 0),
                flip_horizontal=o.get('flip_horizontal', False), flip_vertical=o.get('flip_vertical', False)))
        elif k == 'Image' and plan_images.belongs_in_3d(o) and o.get('image'):
            name=o.get('label') or 'Hardscape image'
            image=o['image']
            info=surface_info(name,image,kind='solid',opacity=o.get('opacity',100))
            info.update(fit=True,decal=True,flip_horizontal=o.get('flip_horizontal',False),
                        flip_vertical=o.get('flip_vertical',False))
            p['textures'][info['texture']]=image
            entry=dict(kind='Image',name=name,points=plan_images.corners(o),
                color='#ad9e90',height=0,surface=info,above_objects=o.get('above_objects',False))
            structure_model_fields(o,entry)
            p['objects'].append(entry)
        elif k in ('Ground', 'Bed', 'Building', 'Structure', 'Boulder'):
            entry = dict(kind=k, name=o.get('label') or k,
                         points=studio.object_ground_outline(o) if k == 'Ground' else plan_images.corners(o),
                         color='#b49a71', height=0)
            if k == 'Ground':
                m = o['material']
                image = m.get('image','')
                info = surface_info(m['name'], image)
                entry.update(color=m['color'], surface=info)
                if image: p['textures'][info['texture']] = image
            elif k == 'Bed':
                entry.update(color='#a89069', surface=surface_info('Planting bed', kind='soil'))
            elif k == 'Building':
                entry.update(color='#c9bbb0', height=o.get('height', 10))
            elif k == 'Structure':
                s = o['structure']
                entry.update(name=s.get('name', k), color=s.get('color', '#c9bbb0'), height=s.get('height_ft', 0))
                types={'pool':'water','deck':'wood','patio':'paving','stairs':'paving'}
                image=o.get('image','')
                info=surface_info(s.get('name',k),image,types.get(s.get('type','').casefold(),'solid'),opacity=o.get('opacity',100))
                info.update(fit=True, decal=bool(image and float(entry['height'])==0),
                            flip_horizontal=o.get('flip_horizontal',False), flip_vertical=o.get('flip_vertical',False))
                entry['surface']=info
                structure_model_fields(o,entry)
                if image: p['textures'][info['texture']]=image
            elif k == 'Boulder':
                entry.update(color='#a29a89', height=1, surface=surface_info('Boulder',kind='stone'))
            p['objects'].append(entry)
        elif k == 'Path':
            p['objects'].append(dict(kind=k, name=o.get('label') or k, points=o['points'],
                                     width=o.get('width', 4), color='#b8a185', surface=surface_info('Path',kind='paving')))
    return p


class BlenderStudio(studio.Studio):
    def load_libraries(self):
        # Starter catalog first, saved user libraries take precedence.
        try:
            defaults = bundled_library.bundled_catalog(studio.validate_plant, studio.image_data)
            self.catalog = self.merge_named(self.catalog, defaults)
            # Keep four named artwork variants from the original 37-record CSV.
            legacy=HERE/'merged_plants_organized.csv'
            if legacy.is_file():
                known={plant['name'].casefold() for plant in self.catalog}
                with legacy.open(encoding='utf-8-sig',newline='') as stream:
                    self.catalog.extend(studio.validate_plant(row) for row in csv.DictReader(stream)
                                        if row['name'].casefold() not in known)
            # Populate real image data in all fresh default records. Existing personal
            # records remain intact below; the linked-artwork display takes precedence.
            links=bundled_library.linked_top_images(bundled_library.effective_associations({},self.catalog))
            self.catalog=[bundled_library.plant_with_top(plant,links,studio.image_data) for plant in self.catalog]
        except (OSError, ValueError, TypeError) as exc:
            self.after(500, lambda error=str(exc): messagebox.showwarning('Bundled plant library', error, parent=self))
        super().load_libraries()
    def refresh_linked_artwork(self):
        # Called when the catalog or association settings change, not per canvas redraw.
        try:
            data=self.current_config()
            paths=bundled_library.linked_top_images(data)
        except (OSError,ValueError,TypeError):
            paths={}
        if paths!=getattr(self,'linked_top_paths',{}):
            self.cached_top_image.cache_clear()
        self.linked_top_paths=paths

    @staticmethod
    @lru_cache(maxsize=150)
    def cached_top_image(path):
        return studio.image_data(path)

    def linked_plant(self, plant):
        if not getattr(self,'prefer_linked_top',None) or not self.prefer_linked_top.get():
            return plant
        return bundled_library.plant_with_top(plant,getattr(self,'linked_top_paths',{}),self.cached_top_image)

    def refresh_catalog(self):
        self.refresh_linked_artwork()
        super().refresh_catalog()

    def plant_image(self, plant, pixels):
        if 'category' in plant and 'spread_ft' in plant:
            plant=self.linked_plant(plant)
        return super().plant_image(plant,pixels)

    def draw_object(self, obj, index):
        if obj['kind']=='Plant':
            obj={**obj,'plant':self.linked_plant(obj['plant'])}
        return super().draw_object(obj,index)

    def visible_plan(self):
        project=super().visible_plan()
        # Older placed structures sometimes predate artwork saved in the reusable database.
        library=getattr(self,'structures',None)
        templates={row['name'].casefold():row for row in getattr(library,'rows',[])}
        model_dir=getattr(library,'path',studio.USER_LIBRARY).parent
        objects=[]
        for obj in project['objects']:
            if obj['kind']=='Plant':
                obj={**obj,'plant':self.linked_plant(obj['plant'])}
            elif obj['kind'] in ('Structure','Image'):
                name=obj.get('structure',{}).get('name') or obj.get('label','')
                template=templates.get(name.casefold())
                if template:
                    obj=dict(obj)
                    ref=template.get('model_file','')
                    obj['resolved_structure_model']=structure_library.resolve_model(ref,model_dir)
                    if obj['kind']=='Structure':
                        obj['structure']={**obj['structure'],'model_file':ref}
                        if not obj.get('image'):obj['image']=template.get('image','')
                    elif 'include_3d' not in obj:
                        obj['include_3d']=True
                    if obj['kind']=='Image':
                        obj['linked_structure_height']=template.get('height_ft',0)
                elif obj['kind']=='Structure':
                    obj={**obj,'resolved_structure_model':structure_library.resolve_model(
                        obj['structure'].get('model_file',''),model_dir)}
            objects.append(obj)
        return {**project,'objects':objects}

    def toggle_linked_top(self):
        if self.prefer_linked_top.get():self.show_images.set(True)
        if self.chosen():self.update_preview(self.chosen())
        self.redraw()

    def save_model_config(self,data):
        save_config(data)
        self.cached_top_image.cache_clear()
        self.refresh_linked_artwork()
        self.toggle_linked_top()

    def apply_linked_top_to_database(self):
        self.refresh_linked_artwork()
        changes=[]
        for plant in list(self.catalog)+[o['plant'] for o in self.project.get('objects',[]) if o['kind']=='Plant']:
            updated=bundled_library.plant_with_top(plant,self.linked_top_paths,self.cached_top_image)
            if updated.get('image')!=plant.get('image'):
                changes.append((plant,updated['image']))
        if not changes:
            messagebox.showinfo('Linked plant artwork','No additional matching artwork to apply.',parent=self);return
        if not messagebox.askyesno('Update plant database',f'Replace {len(changes)} catalog/placed plant images with their linked top-down PNGs? Unmatched plants are left alone. Save a backup of your existing design first if needed.',parent=self):
            return
        self.snapshot()
        for plant,data in changes:plant['image']=data
        self.dirty=True
        self.refresh_catalog();self.toggle_linked_top()
        self.status.set('Linked plant artwork applied. Save design and reusable libraries to retain changes.')

    def artwork_coverage(self):
        self.refresh_linked_artwork()
        config=self.current_config()
        missing=[]
        for plant in sorted(self.catalog,key=lambda p:p['name'].casefold()):
            key=model_key(plant)
            lacks=[]
            if key not in self.linked_top_paths:lacks.append('linked PNG')
            if not Path(config.get('models',{}).get(key) or '/nonexistent').is_file():lacks.append('3D model')
            if lacks:missing.append(plant['name']+' — '+', '.join(lacks))
        win=tk.Toplevel(self);win.title('Plants needing artwork / models');win.geometry('620x420')
        box=tk.Text(win,wrap='word');box.pack(fill='both',expand=True)
        box.insert('1.0', '\n'.join(missing) if missing else 'All catalog plants have a linked PNG and 3D model.')
        box.configure(state='disabled')

    def current_config(self):
        # Include older project-specific plants and recently imported catalog rows.
        plants = list(self.catalog)
        plants.extend(o['plant'] for o in self.project.get('objects', []) if o.get('kind') == 'Plant')
        return read_config(plants)

    def build(self):
        self.prefer_linked_top=tk.BooleanVar(value=True)
        self.show_images.set(True)
        super().build()
        menu = self.nametowidget(self.cget('menu'))
        sub = tk.Menu(menu, tearoff=False)
        menu.add_cascade(label='Blender', menu=sub)
        sub.add_command(label='3D Plant Model Manager…', command=self.model_manager)
        sub.add_command(label='Apply linked top-down PNGs to database…',command=self.apply_linked_top_to_database)
        sub.add_command(label='Plants needing artwork / models…',command=self.artwork_coverage)
        sub.add_command(label='3D landscape preview (associated models)…', command=self.model_preview)
        # Make the preview available directly in the regular View menu too.
        try:
            view=self.nametowidget(menu.entrycget('View','menu'))
            old=view.index('3D landscape preview…')
            view.entryconfigure(old,label='Fast 3D preview (simple shapes)…')
            view.insert_command(old,label='3D landscape preview (associated models)…',command=self.model_preview)
            view.add_checkbutton(label='Prefer linked top-down PNGs',variable=self.prefer_linked_top,command=self.toggle_linked_top)
        except tk.TclError:
            pass
        sub.add_command(label='Set Blender executable…', command=self.blender_settings)
        sub.add_command(label='Associate 3D model with selected plant…', command=self.associate_model)
        sub.add_command(label='Remove selected plant model association', command=self.remove_model)
        sub.add_separator()
        sub.add_command(label='Export landscape as .blend…', command=lambda: self.export_blender(False))
        sub.add_command(label='Export and open in Blender…', command=lambda: self.export_blender(True))
        sub.add_command(label='Open existing Blender project…', command=self.open_blender)
        helpmenu=tk.Menu(menu,tearoff=False)
        menu.add_cascade(label='Help',menu=helpmenu)
        helpmenu.add_command(label='User manual (PDF)…',command=self.open_manual)
        self.blender_job = None

    def open_manual(self):
        path=HERE/'docs'/'Desert_Landscape_Studio_User_Manual.pdf'
        if not path.is_file():
            messagebox.showinfo('User manual','The manual is not installed. Copy the PDF into the docs folder.',parent=self);return
        try:
            if sys.platform.startswith('win'):
                os.startfile(str(path))
            elif shutil.which('xdg-open'):
                subprocess.Popen(['xdg-open',str(path)])
            else:
                webbrowser.open(path.as_uri())
        except OSError as exc:
            messagebox.showerror('User manual',str(exc),parent=self)

    def model_preview(self):
        existing=getattr(self,'model_preview_window',None)
        if existing is not None and existing.winfo_exists():
            existing.lift();existing.focus_set();return
        self.model_preview_window=ModelLandscapePreview(self,build_payload)

    def model_manager(self):
        try:
            existing=getattr(self,'plant_model_manager_window',None)
            if existing is not None and existing.winfo_exists():
                existing.lift();existing.focus_set();return
            self.plant_model_manager_window=ModelManager(self, self.current_config, self.save_model_config, studio.validate_plant)
        except (OSError, ValueError, TypeError, tk.TclError) as e:
            messagebox.showerror("3D Plant Model Manager", str(e), parent=self)

    def guarded_config(self):
        try:
            return self.current_config()
        except (OSError, ValueError) as e:
            messagebox.showerror('Blender settings', str(e), parent=self)
            return None

    def blender_settings(self):
        data = self.guarded_config()
        if data is None:
            return
        path = filedialog.askopenfilename(parent=self, title='Select Blender executable (not a .blend file)',
                                          initialdir='/usr/bin' if sys.platform.startswith('linux') else str(Path.home()))
        if path:
            if Path(path).name.lower() not in ('blender', 'blender.exe', 'blender.bin') or not os.access(path, os.X_OK):
                messagebox.showerror('Blender', 'Select an executable file.', parent=self)
                return
            data['executable'] = path
            try:
                save_config(data)
                self.status.set('Blender executable saved.')
            except OSError as e:
                messagebox.showerror('Blender', str(e), parent=self)

    def executable(self, data):
        chosen = resolve(data['executable']) if data.get('executable') else None
        default = ROOT / 'runtime' / 'blender'
        exe = chosen if chosen and chosen.is_file() and os.access(chosen, os.X_OK) else default if default.is_file() else shutil.which('blender')
        if not exe or not Path(exe).is_file() or not os.access(exe, os.X_OK):
            messagebox.showinfo('Blender', 'Install Blender or choose Blender → Set Blender executable…', parent=self)
            return None
        return str(Path(exe).resolve())

    def chosen_for_blender(self):
        # Prefer the plant catalog selection so its artwork and CSV remain independent.
        p = self.chosen()
        if not p:
            messagebox.showinfo('3D plant models', 'Select a plant in the Plants catalog first.', parent=self)
        return p

    def associate_model(self):
        p = self.chosen_for_blender()
        data = self.guarded_config()
        if not p or data is None:
            return
        existing = data.get('models', {}).get(model_key(p), '')
        path = filedialog.askopenfilename(parent=self, title=f"3D model for {p['name']}",
                    initialdir=str(Path(existing).parent) if existing else str(Path.home()), filetypes=MODEL_TYPES)
        if not path:
            return
        if Path(path).suffix.lower() not in {'.glb','.gltf','.obj','.blend'}:
            messagebox.showerror('3D plant model', 'Choose GLB, GLTF, OBJ or BLEND.', parent=self)
            return
        data.setdefault('models', {})[model_key(p)] = str(Path(path).resolve())
        data['disabled_models'] = [key for key in data.get('disabled_models', []) if key != model_key(p)]
        data.setdefault('top_images', {}).pop(model_key(p), None)
        try:
            self.save_model_config(data)
            self.status.set(f"3D model associated with {p['name']}: {Path(path).name}")
        except OSError as e:
            messagebox.showerror('Blender', str(e), parent=self)

    def remove_model(self):
        p = self.chosen_for_blender()
        data = self.guarded_config()
        if not p or data is None:
            return
        data.setdefault('models', {}).pop(model_key(p), None)
        data['disabled_models'] = sorted(set(data.get('disabled_models', [])) | {model_key(p)})
        data.setdefault('top_images', {}).pop(model_key(p), None)
        try:
            self.save_model_config(data)
            self.status.set(f"Removed 3D model association for {p['name']}.")
        except OSError as e:
            messagebox.showerror('Blender', str(e), parent=self)

    def open_blender(self):
        data = self.guarded_config()
        exe = self.executable(data) if data is not None else None
        if exe:
            path = filedialog.askopenfilename(parent=self, filetypes=[('Blender projects','*.blend')])
            if path:
                self.launch(exe, path)

    def launch(self, exe, path):
        try:
            subprocess.Popen([exe, str(path)], cwd=str(Path(path).parent))
        except OSError as e:
            messagebox.showerror('Blender', str(e), parent=self)

    def export_blender(self, open_after):
        if self.blender_job is not None:
            messagebox.showinfo('Blender', 'An export is already running.', parent=self)
            return
        data = self.guarded_config()
        exe = self.executable(data) if data is not None else None
        if not exe:
            return
        try:
            payload = build_payload(self.visible_plan(), data.get('models', {}))
        except (ValueError, KeyError, TypeError) as e:
            messagebox.showerror('Blender export', str(e), parent=self)
            return
        path = filedialog.asksaveasfilename(parent=self, defaultextension='.blend',
                    initialfile='Landscape.blend', filetypes=[('Blender projects','*.blend')])
        if not path:
            return
        dest = Path(path).resolve()
        temp = None
        try:
            temp = tempfile.TemporaryDirectory(prefix='landscape_blender_')
            folder = Path(temp.name)
            (folder/'plan.json').write_text(json.dumps(payload), encoding='utf-8')
            log = (folder/'blender.log').open('w', encoding='utf-8')
            try:
                process = subprocess.Popen([exe, '--background', '--factory-startup', '--python-exit-code', '1',
                    '--python', str(WORKER), '--', str(folder/'plan.json'), str(folder/'scene.blend')],
                    stdout=log, stderr=subprocess.STDOUT)
            finally:
                log.close()
            self.blender_job = process
        except OSError as e:
            if temp is not None:
                temp.cleanup()
            messagebox.showerror('Blender export', str(e), parent=self)
            return
        self.status.set('Blender is creating your 3D landscape…')

        def poll():
            if process.poll() is None:
                self.after(400, poll)
                return
            self.blender_job = None
            try:
                if process.returncode != 0 or not (folder/'scene.blend').is_file():
                    raise RuntimeError((folder/'blender.log').read_text(errors='replace')[-3500:])
                # Copy into a same-directory staging file, then atomically replace destination.
                with tempfile.NamedTemporaryFile(dir=dest.parent, suffix='.blend', delete=False) as f:
                    staging = Path(f.name)
                try:
                    shutil.copyfile(folder/'scene.blend', staging)
                    staging.replace(dest)
                finally:
                    staging.unlink(missing_ok=True)
                self.status.set(f'Blender scene saved: {dest}')
                if open_after:
                    self.launch(exe, dest)
                else:
                    messagebox.showinfo('Blender export', f'Saved {dest}', parent=self)
            except (OSError, RuntimeError) as e:
                self.status.set('Blender export failed.')
                messagebox.showerror('Blender export failed', str(e), parent=self)
            finally:
                temp.cleanup()
        self.after(400, poll)


if __name__ == '__main__':
    BlenderStudio().mainloop()
