"""Artwork import, gallery selection, and visibility controls."""
import base64
import hashlib
import io
import math
from tempfile import NamedTemporaryFile
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
import zipfile

from image_to_3d import preview_image_3d
import plant_library
import studio_tools

ASSET_DIR = Path(__file__).resolve().parent / "assets"
MATERIAL_DIR = Path(__file__).resolve().parent / "materials"

try:
    from PIL import Image, ImageOps, ImageTk
except ImportError:
    Image = None


def image_data(path):
    raw=Path(path).read_bytes()
    if len(raw)>4_000_000 or not raw.startswith(b'\x89PNG\r\n\x1a\n'):
        raise ValueError('Choose a PNG image smaller than 4 MB.')
    # PNG IHDR dimensions; constrain images before allocating GUI resources.
    if len(raw)<24 or max(int.from_bytes(raw[16:20],'big'),int.from_bytes(raw[20:24],'big'))>4096:
        raise ValueError('PNG dimensions must be at most 4096 pixels.')
    return base64.b64encode(raw).decode('ascii')

def import_image_bytes(raw):
    if len(raw)>4_000_000:raise ValueError('Image must be smaller than 4 MB.')
    if Image is None:
        if not raw.startswith(b'\x89PNG\r\n\x1a\n'):raise ValueError('JPEG imports need optional Pillow. PNG works without it.')
        data=base64.b64encode(raw).decode('ascii')
        if len(raw)<24 or not 0<max(int.from_bytes(raw[16:20],'big'),int.from_bytes(raw[20:24],'big'))<=4096:
            raise ValueError('Invalid PNG dimensions.')
        return data
    with Image.open(io.BytesIO(raw)) as im:
        if max(im.size)>4096 or min(im.size)<1:raise ValueError('Image dimensions must be 1–4096 pixels.')
        im.load();im=ImageOps.exif_transpose(im).convert('RGBA');im.thumbnail((512,512),Image.Resampling.LANCZOS)
        output=io.BytesIO();im.save(output,format='PNG');return base64.b64encode(output.getvalue()).decode('ascii')

def image_fingerprint(data):
    if not data:
        return ''
    raw = base64.b64decode(data)
    if Image is not None:
        try:
            with Image.open(io.BytesIO(raw)) as source:
                image = source.convert('RGBA')
                image.thumbnail((512, 512), Image.Resampling.LANCZOS)
                return hashlib.sha256(str(image.size).encode() + image.tobytes()).hexdigest()
        except (OSError, ValueError, Image.DecompressionBombError):
            pass
    return hashlib.sha256(raw).hexdigest()

IMAGE_SUFFIXES = ('.png', '.jpg', '.jpeg', '.webp')
IMAGE_TYPES = [('Pictures', '*.png *.jpg *.jpeg *.webp *.PNG *.JPG *.JPEG *.WEBP')]
BATCH_TYPES = [('Pictures or ZIP', IMAGE_TYPES[0][1] + ' *.zip *.ZIP'), ('All files', '*')]
IMAGE_ERRORS = (OSError, ValueError, RuntimeError, tk.TclError, zipfile.BadZipFile)
if Image is not None:
    IMAGE_ERRORS += (Image.DecompressionBombError,)


def read_image(path):
    if path.stat().st_size > 4_000_000:
        raise ValueError('Image must be smaller than 4 MB.')
    data = import_image_bytes(path.read_bytes())
    if Image is None:
        tk.PhotoImage(data=data)
    return data


def import_asset_records(paths):
    """Read named images and ZIP entries without extracting archive paths."""
    records, skipped = [], []
    for path in map(Path, paths):
        try:
            if path.suffix.lower() != '.zip':
                records.append((path.stem, read_image(path)))
                continue
            with zipfile.ZipFile(path) as archive:
                entries = [entry for entry in archive.infolist() if not entry.is_dir()
                           and Path(entry.filename).suffix.lower() in IMAGE_SUFFIXES]
                if len(entries) > 200 or sum(entry.file_size for entry in entries) > 60_000_000:
                    raise ValueError('ZIP limit: 200 images, 60 MB uncompressed.')
                for entry in entries:
                    try:
                        if entry.file_size > 4_000_000:
                            raise ValueError('Image must be smaller than 4 MB.')
                        data = import_image_bytes(archive.read(entry))
                        if Image is None:
                            tk.PhotoImage(data=data)
                        name = Path(entry.filename.replace(chr(92), '/')).stem
                        records.append((name, data))
                    except IMAGE_ERRORS as error:
                        skipped.append(f'{entry.filename}: {error}')
        except IMAGE_ERRORS as error:
            skipped.append(f'{path.name}: {error}')
    return records, skipped


def gallery_path_image(path, edge=512):
    """Downsample bundled files as needed, without importing them on gallery open."""
    if Image is None:
        return image_data(path)
    with Image.open(path) as source:
        picture = ImageOps.exif_transpose(source).convert('RGBA')
        picture.thumbnail((edge, edge), Image.Resampling.LANCZOS)
        buffer = io.BytesIO()
        picture.save(buffer, format='PNG')
    return base64.b64encode(buffer.getvalue()).decode('ascii')


def replace_picture_file(path, data):
    """Atomically replace a bundled image while preserving its on-disk format."""
    raw = base64.b64decode(data)
    with NamedTemporaryFile(dir=path.parent, delete=False) as temporary:
        staged = Path(temporary.name)
    try:
        if path.suffix.lower() == '.png':
            staged.write_bytes(raw)
        else:
            if Image is None:
                raise ValueError('Replacing this file format requires Pillow.')
            with Image.open(path) as original:
                file_format = original.format
            with Image.open(io.BytesIO(raw)) as image:
                if file_format == 'JPEG':
                    background = Image.new('RGB', image.size, 'white')
                    background.paste(image, mask=image.getchannel('A'))
                    image = background
                image.save(staged, format=file_format)
        staged.chmod(path.stat().st_mode & 0o777)
        staged.replace(path)
    finally:
        staged.unlink(missing_ok=True)


class GalleryMixin:
    def visible_asset_paths(self, folder):
        hidden=self.preferences.get('hidden_assets', [])
        return sorted(path for path in folder.rglob('*')
                      if path.is_file() and (path.suffix.lower() in IMAGE_SUFFIXES or not path.suffix)
                      and path.relative_to(ASSET_DIR.parent).as_posix() not in hidden) if folder.is_dir() else []

    def asset_gallery(self, choose_image=None, *, initial_source="All"):
        win=tk.Toplevel(self)
        win.title('Asset gallery')
        win.geometry('850x650')
        win.transient(self)
        win.configure(bg=self.palette['bg'])
        prior_grab=self.grab_current()
        win.grab_set()
        def close_gallery():
            win.destroy()
            if prior_grab and prior_grab.winfo_exists():
                prior_grab.grab_set()
        win.protocol('WM_DELETE_WINDOW',close_gallery)
        local_images = []
        selected_material = self.chosen_material()

        def library_records():
            records = [(p['name'], 'Catalog plants', p.get('image', ''), p) for p in self.catalog
                       if p.get('image') or not choose_image]
            records.extend((m['name'], 'Ground materials', m.get('image', ''), m)
                           for m in self.materials if m.get('image') or not choose_image)
            for folder, kind in [(ASSET_DIR, 'Plant files'), (MATERIAL_DIR, 'Ground materials')]:
                records.extend((path.stem, kind, '', path) for path in self.visible_asset_paths(folder))
            return records + local_images

        records = library_records()
        filter_row=ttk.Frame(win)
        filter_row.pack(fill='x',padx=10,pady=8)
        search=tk.StringVar(master=win)
        source=tk.StringVar(master=win,value=initial_source)
        ttk.Label(filter_row,text='Search').pack(side='left')
        ttk.Entry(filter_row,textvariable=search,width=24).pack(side='left',padx=5)
        sources=('All','Catalog plants','Plant files','Ground materials','Selected material','Local images')
        source_box=ttk.Combobox(filter_row,textvariable=source,values=sources,state='readonly',width=19)
        source_box.pack(side='left',padx=5)
        ttk.Button(filter_row,text='Browse images…',command=lambda:load_images()).pack(side='left',padx=5)
        cards=ttk.Frame(win)
        cards.pack(fill='both',expand=True,padx=10)
        footer=ttk.Frame(win)
        footer.pack(fill='x',padx=10,pady=5)
        selection=tk.StringVar(master=win,value='Select an image')
        ttk.Label(win,textvariable=selection,wraplength=710).pack(fill='x',padx=12,pady=3)
        actions=ttk.Frame(win)
        actions.pack(fill='x',padx=10,pady=(3,10))
        page=0
        page_size=12
        chosen=None
        thumbnails=[]
        page_text=tk.StringVar(master=win)
        category=tk.StringVar(master=win,value='Shrub')

        def select(record):
            nonlocal chosen
            chosen = record
            if isinstance(record[3], Path):
                try:
                    chosen = (*record[:2], gallery_path_image(record[3]), record[3])
                except IMAGE_ERRORS as error:
                    messagebox.showerror('Could not open picture', str(error), parent=win)
            record = chosen
            selection.set(f'{record[0]}  ·  {record[1]}  ·  {studio_tools.size_text(record[2])}')
            if remove_button:
                can_remove=record[1] in ('Catalog plants','Local images') or isinstance(record[3],Path)
                remove_button.state(['!disabled'] if can_remove else ['disabled'])
                replace_button.state(['!disabled'] if isinstance(record[3], (dict, Path)) else ['disabled'])
            for button in action_buttons:
                button.state(['!disabled'] if record[2] else ['disabled'])
            if place_button:
                available=(record[1]=='Catalog plants' or
                           (record[1]=='Ground materials' and isinstance(record[3],dict)))
                place_button.state(['!disabled'] if available else ['disabled'])

        def render(reset=False):
            nonlocal page,chosen
            if reset:
                page=0
            chosen=None
            selection.set('Select an image')
            for button in action_buttons:
                button.state(['disabled'])
            if remove_button:
                remove_button.state(['disabled'])
                replace_button.state(['disabled'])
            kind = source.get()
            query = search.get().strip().casefold()
            filtered = [record for record in records
                        if (kind == 'All' or kind == record[1] or
                            (kind == 'Selected material' and selected_material is not None and
                             record[1] == 'Ground materials' and record[3] is selected_material))
                        and query in record[0].casefold()]
            total=max(1,math.ceil(len(filtered)/page_size))
            page=max(0,min(page,total-1))
            page_text.set(f'Page {page+1} of {total}  ·  {len(filtered)} images')
            prev.state(['!disabled'] if page else ['disabled'])
            nxt.state(['!disabled'] if page+1<total else ['disabled'])
            for widget in cards.winfo_children():
                widget.destroy()
            thumbnails.clear()
            for i,record in enumerate(filtered[page*page_size:(page+1)*page_size]):
                try:
                    if isinstance(record[3], Path) and Image is not None:
                        with Image.open(record[3]) as picture:
                            picture = ImageOps.exif_transpose(picture)
                            picture.thumbnail((92, 76), Image.Resampling.LANCZOS)
                            photo = ImageTk.PhotoImage(picture, master=win)
                    else:
                        data = gallery_path_image(record[3], 76) if isinstance(record[3], Path) else record[2]
                        photo = self.plant_image({'image': data}, 76)
                except IMAGE_ERRORS:
                    photo = None
                thumbnails.append(photo)
                title=record[0].replace('_',' ')
                if len(title)>23:
                    title=title[:22]+'…'
                button=ttk.Button(cards,text=title,image=photo or '',compound='top',
                                  command=lambda record=record:select(record))
                button.grid(row=i//4,column=i%4,sticky='nsew',padx=3,pady=3)
            for col in range(4):
                cards.columnconfigure(col,weight=1,uniform='asset')
            for row in range(3):
                cards.rowconfigure(row,weight=1,uniform='asset')
            if not filtered:
                ttk.Label(cards,text='No matching images').grid(row=0,column=0,columnspan=4)

        def change_page(delta):
            nonlocal page
            page+=delta
            render()

        def load_images():
            paths=filedialog.askopenfilenames(parent=win,filetypes=BATCH_TYPES)
            if not paths:
                return
            try:
                images,skipped=import_asset_records(paths)
            except (OSError,ValueError,RuntimeError,zipfile.BadZipFile) as ex:
                messagebox.showerror('Could not open images',str(ex),parent=win)
                return
            local_images.extend((name,'Local images',data,None) for name,data in images)
            records[:] = library_records()
            search.set('')
            source.set('Local images')
            render(True)
            if skipped:
                messagebox.showinfo('Skipped images','\n'.join(skipped[:8]),parent=win)

        def use_image():
            if chosen:
                choose_image(chosen[2],chosen[0])
                close_gallery()

        def new_plant(copy_plant=False):
            if not chosen:
                return
            base=self.chosen() if copy_plant else None
            if copy_plant and not base:
                messagebox.showinfo('Copy plant','Select a plant in the main plant library first.',parent=win)
                return
            name,_,artwork,_=chosen
            close_gallery()
            self.plant_editor(False,category.get(),source=base,artwork=artwork,name=name.replace('_',' '))

        def new_material():
            if chosen:
                name,_,artwork,_=chosen
                close_gallery()
                self.material_editor(False,artwork=artwork,name=name.replace('_',' '))

        def use_catalog_item():
            if not chosen:
                return
            _,kind,_,item=chosen
            if kind=='Catalog plants':
                self.select_catalog_plant(item)
            elif kind=='Ground materials' and isinstance(item,dict):
                index=next(i for i,record in enumerate(self.materials) if record is item)
                self.material_list.selection_clear(0,'end')
                self.material_list.selection_set(index)
                self.material_list.see(index)
                self.choose_material()
                self.status.set(f"Draw a ground area with {item['name']}.")
            close_gallery()

        def remove_image():
            if not chosen:
                return
            name,kind,_,item=chosen
            if kind=='Catalog plants':
                if not plant_library.remove_catalog_plant(self,item,win):
                    return
            elif isinstance(item,Path):
                if not messagebox.askyesno('Hide image',f'Hide {name} from the gallery?',parent=win):
                    return
                hidden=[*self.preferences.get('hidden_assets',[]),
                        item.relative_to(ASSET_DIR.parent).as_posix()]
                updated={**self.preferences,'hidden_assets':hidden}
                try:
                    studio_tools.write_json(self.preferences_path,updated)
                except OSError as ex:
                    messagebox.showerror('Could not hide image',str(ex),parent=win)
                    return
                self.preferences=updated
            elif kind!='Local images':
                return
            if kind == 'Local images':
                local_images.remove(chosen)
            records[:] = library_records()
            render(True)

        def restore_hidden():
            updated={**self.preferences,'hidden_assets':[]}
            try:
                studio_tools.write_json(self.preferences_path,updated)
            except OSError as ex:
                messagebox.showerror('Could not restore images',str(ex),parent=win)
                return
            self.preferences=updated
            close_gallery()
            self.asset_gallery(initial_source=source.get())

        def bulk_add(ground):
            if self.import_assets(ground, parent=win, category=category.get()):
                records[:] = library_records()
                source.set('Ground materials' if ground else 'Catalog plants')
                search.set('')
                render(True)

        def replace_image():
            name, kind, _, item = chosen
            path = filedialog.askopenfilename(parent=win, filetypes=IMAGE_TYPES)
            if not path:
                return
            try:
                artwork = read_image(Path(path))
                if isinstance(item, Path):
                    if not messagebox.askyesno('Replace picture file?',
                                               f'Replace {item.name} in the asset folder?', parent=win):
                        return
                    replace_picture_file(item, artwork)
                elif kind == 'Catalog plants':
                    count = plant_library.update_placement_artwork(self, item, artwork)
                    item['image'] = artwork
                    self.dirty = True
                    if self.chosen() is item:
                        self.update_preview(item)
                    self.status.set(f'Replaced {name} artwork and updated {count} matching plants on the plan.')
                else:
                    matches = [obj for obj in self.project['objects']
                               if obj['kind'] == 'Ground' and obj['material'] == item]
                    if matches and artwork != item.get('image'):
                        self.snapshot()
                        for obj in matches:
                            obj['material']['image'] = artwork
                    item['image'] = artwork
                    self.dirty = True
                    if self.chosen_material() is item:
                        self.choose_material(set_tool=False)
                    self.status.set(f'Replaced {name} artwork for the material and its matching ground areas.')
            except IMAGE_ERRORS as error:
                messagebox.showerror('Could not replace picture', str(error), parent=win)
                return
            self.redraw()
            records[:] = library_records()
            render()

        prev=self.button(footer,'Previous',lambda:change_page(-1))
        nxt=self.button(footer,'Next',lambda:change_page(1))
        ttk.Label(footer,textvariable=page_text).pack(side='left',padx=10)
        place_button=None
        remove_button=replace_button=None
        if choose_image:
            action_buttons=[self.button(actions,'Use image',use_image)]
        else:
            management=ttk.Frame(win)
            management.pack(fill='x',padx=10,pady=(0,8))
            remove_button=self.button(management,'Remove / hide selected',remove_image)
            replace_button=self.button(management,'Replace selected picture…',replace_image)
            self.button(management,'Restore hidden images',restore_hidden)
            ttk.Combobox(actions,textvariable=category,values=self.plant_categories,state='readonly',width=12).pack(side='left')
            self.button(management, 'Import plant pictures…', lambda: bulk_add(False))
            self.button(management, 'Import material pictures…', lambda: bulk_add(True))
            place_button=self.button(actions,'Select for drawing',use_catalog_item)
            action_buttons=[self.button(actions,'Add as plant…',new_plant),
                            self.button(actions,'Copy selected plant with image…',lambda:new_plant(True)),
                            self.button(actions,'Add as material…',new_material),
                            self.button(actions,'Preview in 3D…',
                                        lambda: preview_image_3d(win, chosen[2], chosen[0])),
                            place_button]
        search.trace_add('write',lambda *args:render(True))
        source_box.bind('<<ComboboxSelected>>',lambda event:render(True))
        render(True)

