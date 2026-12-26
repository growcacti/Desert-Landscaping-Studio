#!/usr/bin/env python3
"""Desert Landscape Studio — standard-library desktop landscape concept planner."""
import base64
import io
import calendar
import copy
import csv
import datetime as dt
import html
import json
import math
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog
import webbrowser
import zipfile
import re

from asset_gallery import BATCH_TYPES, GalleryMixin, import_asset_records, import_image_bytes, image_fingerprint
from image_to_3d import preview_image_3d
from landscape_preview import preview_window
import studio_tools
import plant_profiles
import structure_library
import plan_images
import precision_tools

ASSET_DIR = Path(__file__).resolve().parent / 'assets'
MATERIAL_DIR = Path(__file__).resolve().parent / 'materials'
from portable_paths import DATA, PROJECTS
USER_LIBRARY = DATA / 'library.json'
csv.field_size_limit(8_000_000)
try:
    from PIL import Image, ImageTk, ImageDraw, ImageFont
except ImportError:
    Image = ImageTk = None

BASE_FIELDS = ['name','botanical','category','spread_ft','height_ft','water','sun','color','notes','source','image']
FIELDS = [*BASE_FIELDS[:-1], *plant_profiles.FIELDS, 'image', 'side_image']
CATEGORIES = ['Tree','Cactus','Shrub','Accent','Groundcover']
SOURCE = 'https://www.amwua.org/plants'
# Illustrative design defaults, deliberately editable rather than horticultural specifications.
SEEDS = [
 ('Blue palo verde','Parkinsonia florida','Tree',25,25,'Low','Full sun','#87ad60'),
 ('Velvet mesquite','Prosopis velutina','Tree',30,25,'Low','Full sun','#6b9657'),
 ('Desert willow','Chilopsis linearis','Tree',20,20,'Low','Full sun','#9bb27b'),
 ('Ironwood','Olneya tesota','Tree',25,25,'Low','Full sun','#7f9b7b'),
 ('Saguaro','Carnegiea gigantea','Cactus',8,35,'Very low','Full sun','#527f53'),
 ('Golden barrel','Echinocactus grusonii','Cactus',3,3,'Low','Sun / part shade','#c4b747'),
 ('Engelmann prickly pear','Opuntia engelmannii','Cactus',8,5,'Very low','Full sun','#759b78'),
 ('Organ pipe','Stenocereus thurberi','Cactus',12,15,'Very low','Full sun','#58835b'),
 ('Texas sage','Leucophyllum frutescens','Shrub',6,6,'Low','Full sun','#b19eb3'),
 ('Brittlebush','Encelia farinosa','Shrub',4,4,'Low','Full sun','#cbbe65'),
 ('Creosote bush','Larrea tridentata','Shrub',8,8,'Very low','Full sun','#819458'),
 ('Fairy duster','Calliandra eriophylla','Shrub',4,3,'Low','Full sun','#c98d9b'),
 ('Jojoba','Simmondsia chinensis','Shrub',6,6,'Low','Full sun','#96a886'),
 ('Red yucca','Hesperaloe parviflora','Accent',4,4,'Low','Full sun','#b86f67'),
 ('Desert spoon','Dasylirion wheeleri','Accent',5,5,'Low','Full sun','#91a79a'),
 ('Parry agave','Agave parryi','Accent',3,3,'Low','Sun / part shade','#9baeb0'),
 ('Deer grass','Muhlenbergia rigens','Accent',4,4,'Low','Sun / part shade','#b5ab70'),
 ('Trailing lantana','Lantana montevidensis','Groundcover',5,2,'Low','Sun / part shade','#b792bd'),
 ('Blackfoot daisy','Melampodium leucanthum','Groundcover',2,1,'Low','Full sun','#e0dabb'),
 ('Desert marigold','Baileya multiradiata','Groundcover',2,2,'Low','Full sun','#dbbd52')]

ASSET_MAP = {'Blue palo verde':'palo_verde.png','Ironwood':'ironwood_1.png',
             'Creosote bush':'creosote.png','Saguaro':'saguaro.png',
             'Engelmann prickly pear':'prickly_pear_1.png',
             'Palm (user artwork)':'desert_palm.png','Cholla (user artwork)':'cholla.png',
             'Desert plant (user artwork)':'desert_plant.png'}

def image_data(path):
    raw=Path(path).read_bytes()
    if len(raw)>4_000_000 or not raw.startswith(b'\x89PNG\r\n\x1a\n'):
        raise ValueError('Choose a PNG image smaller than 4 MB.')
    # PNG IHDR dimensions; constrain images before allocating GUI resources.
    if len(raw)<24 or max(int.from_bytes(raw[16:20],'big'),int.from_bytes(raw[20:24],'big'))>4096:
        raise ValueError('PNG dimensions must be at most 4096 pixels.')
    return base64.b64encode(raw).decode('ascii')

def validate_material(m):
    m={k:str(m.get(k,'')) for k in ['name','color','image','notes']}
    if not m['name'].strip():raise ValueError('A material needs a name.')
    # Reuse PNG/color validation, without inventing botanical properties.
    validate_plant(dict(name=m['name'],category='Accent',spread_ft=1,height_ft=1,color=m['color'],image=m['image']))
    return m

def starter_materials():
    manifest=MATERIAL_DIR/'catalog.json'
    return [validate_material(m) for m in json.loads(manifest.read_text(encoding='utf-8'))] if manifest.exists() else [dict(name='Plain gravel',color='#a99470',image='',notes='Concept surface; specification to be verified.')]

def ground_outline(points, shape):
    """World coordinates of the drawing boundary."""
    if shape in ('Polygon', 'Freehand'):
        return points
    (x, y), (u, v) = points
    if shape == 'Circle':
        radius = math.dist((x, y), (u, v))
        return [(x + radius * math.cos(i * math.tau / 120),
                 y + radius * math.sin(i * math.tau / 120)) for i in range(120)]
    return [(x, y), (u, y), (u, v), (x, v)]

def object_ground_outline(obj):
    shape = obj.get('shape','Rectangle')
    if shape == 'Rectangle' and obj.get('rotation'):
        return plan_images.corners(obj)
    return ground_outline(obj['points'],shape)


def ground_quantities(o):
    points = o['points']
    shape = o.get('shape', 'Rectangle')
    if shape == 'Circle':
        area = math.pi * math.dist(*points) ** 2
    else:
        vertices = ground_outline(points, shape)
        area = abs(sum(x*v-y*u for (x,y),(u,v) in zip(vertices, vertices[1:]+vertices[:1]))) / 2
    return dict(area_sqft=area,finish_cuyd=area*float(o.get('finish_in',2))/324,base_cuyd=area*float(o.get('base_in',0))/324)

def texture_layer(size, vertices, material, tile_size):
    """Render a material clipped to a local polygon in image coordinates."""
    mask = Image.new('L', size)
    ImageDraw.Draw(mask).polygon(vertices, fill=255)
    surface = Image.new('RGBA', size, material['color'])
    if material.get('image'):
        with Image.open(io.BytesIO(base64.b64decode(material['image']))) as source:
            tile = source.convert('RGBA').resize((tile_size, tile_size))
        for y in range(0, size[1], tile_size):
            for x in range(0, size[0], tile_size):
                surface.alpha_composite(tile, (x, y))
    surface.putalpha(mask)
    return surface

def transformed_label(text, font, foreground, background, obj):
    draw = ImageDraw.Draw(Image.new('RGBA',(1,1)))
    left,top,right,bottom = draw.textbbox((0,0),text,font=font)
    label = Image.new('RGBA',(max(1,right-left+4),max(1,bottom-top+4)),background)
    ImageDraw.Draw(label).text((2-left,2-top),text,font=font,fill=foreground)
    return plan_images.orient_bitmap(label,obj).rotate(-obj.get('rotation',0),
                                                       Image.Resampling.BICUBIC,expand=True)


def transformed_plant(obj, diameter):
    photo = plan_images.source_image(obj['plant']['image']).copy()
    photo.thumbnail((diameter,diameter),Image.Resampling.LANCZOS)
    return plan_images.orient_bitmap(photo,obj).rotate(-obj.get('rotation',0),
                                                       Image.Resampling.BICUBIC,expand=True)


def render_plan_png(project, longest_edge=2000, artwork=True, labels=False):
    """Render the whole site at a fixed resolution independent of the editor zoom."""
    scale = longest_edge / max(project['width'], project['depth'])
    width = max(1, round(project['width'] * scale))
    height = max(1, round(project['depth'] * scale))
    margin, header = 32, 64
    plan = Image.new('RGBA', (width, height), '#f8f3e5')
    draw = ImageDraw.Draw(plan)
    try:
        font = ImageFont.truetype('DejaVuSans.ttf', max(12, round(longest_edge / 120)))
    except OSError:
        font = ImageFont.load_default()

    def pixel(point):
        return tuple(v * scale for v in point)

    def bounds(a, b):
        x, y = pixel(a)
        u, v = pixel(b)
        return (min(x,u), min(y,v), max(x,u), max(y,v))

    captions = []
    transformed_labels = []
    for obj in project['objects']:
        if obj['kind'] != 'Ground':
            continue
        outline = [pixel(point) for point in object_ground_outline(obj)]
        xs, ys = zip(*outline)
        left, top = max(0, math.floor(min(xs))), max(0, math.floor(min(ys)))
        right, bottom = min(width, math.ceil(max(xs))), min(height, math.ceil(max(ys)))
        if right <= left or bottom <= top:
            continue
        layer = texture_layer((right-left, bottom-top), [(x-left,y-top) for x,y in outline],
                              obj['material'], max(16,min(256,round(6*scale))))
        plan.alpha_composite(layer, (left,top))
        draw.line(outline+[outline[0]], fill='#668778', width=2)

        if labels:
            captions.append((((min(xs)+max(xs))/2, max(ys)+4), obj.get('label', ''), 'mt'))

    for obj in sorted(project['objects'], key=plan_images.stack_key):
        kind = obj['kind']
        if kind == 'Ground' or not plan_images.is_visible(obj):
            continue
        a,b = obj['points']
        x,y = pixel(a)
        u,v = pixel(b)
        label = obj.get('label',kind)
        box = bounds(a,b)
        if kind == 'Plant':
            plant = obj['plant']
            radius = plant['spread_ft'] * scale / 2
            box = (x-radius,y-radius,x+radius,y+radius)
            draw.ellipse(box,fill=plant['color'],outline='#415940',width=2)
            if artwork and plant.get('image'):
                diameter = max(1,min(2*longest_edge,round(radius*2)))
                photo = transformed_plant(obj,diameter)
                plan.alpha_composite(photo,(round(x-photo.width/2),round(y-photo.height/2)))
        elif kind == 'Measure' and obj.get('dimension'):
            for start, end in precision_tools.dimension_lines(a, b, 5 / scale):
                draw.line((*pixel(start), *pixel(end)), fill='#36474d', width=2)
            x, y = pixel(precision_tools.midpoint(a, b))
            captions.append(((x, y), precision_tools.distance_label(a, b), 'mm'))
            continue
        elif kind in ('Path','Measure'):
            line_width = max(2,min(2*longest_edge,round(obj.get('width',4)*scale))) if kind=='Path' else 2
            draw.line((x,y,u,v),fill='#b7a78a' if kind=='Path' else '#36474d',width=line_width)
            if kind=='Measure':
                label=f'{math.dist(a,b):.1f} ft'
        elif kind in ('Structure', 'Image'):
            if obj.get('image'):
                picture, _ = plan_images.bitmap(obj, scale, 2*longest_edge)
                plan.alpha_composite(picture,(round((x+u-picture.width)/2),
                                              round((y+v-picture.height)/2)))
            elif kind == 'Structure':
                draw.polygon([pixel(p) for p in plan_images.corners(obj)],
                             fill=obj['structure']['color'],outline='#668778',width=2)
        elif kind in ('Bed','Building','Irrigation','Boulder'):
            draw.polygon([pixel(point) for point in plan_images.outline(obj)],
                         fill={'Bed':'#dfc99b','Building':'#b9aaa0','Irrigation':None,
                               'Boulder':'#a29a89'}[kind],outline='#668778',width=2)
        if labels or kind in ('Label', 'Measure'):
            position = (x, box[3]+4) if kind == 'Plant' else (x, y)
            if kind == 'Label' and any(obj.get(k) for k in ('rotation','flip_horizontal','flip_vertical')):
                transformed_labels.append((position,label,obj))
            else:
                captions.append((position, label, 'mt' if kind == 'Plant' else 'lt'))
    bottom_margin = margin
    if captions:
        bottom_margin = max(margin, math.ceil(max(y for (_, y), _, _ in captions) - height)
                            + max(12, round(longest_edge / 120)) + 6)
    output = Image.new('RGB', (width+2*margin, height+header+bottom_margin), '#f4efe4')
    output.paste(plan.convert('RGB'), (margin, header))
    frame = ImageDraw.Draw(output)
    frame.rectangle((margin-1, header-1, margin+width, header+height), outline='#776b50')
    for (x, y), text, anchor in captions:
        position = (x+margin, y+header)
        box = frame.textbbox(position, text, font=font, anchor=anchor)
        frame.rectangle(box, fill='#f8f3e5')
        frame.text(position, text, font=font, fill='#243d30', anchor=anchor)
    for (x,y),text,obj in transformed_labels:
        picture = transformed_label(text,font,'#243d30','#f8f3e5',obj)
        output.paste(picture,(round(x+margin-picture.width/2),
                              round(y+header-picture.height/2)),picture)
    frame.text((margin,16),project['title'],font=font,fill='#243d30')
    frame.text((margin,38),f"{project['width']:g} × {project['depth']:g} ft",font=font,fill='#243d30')
    cx,cy=margin+width-22,30
    angle=math.radians(-project['north'])
    dx,dy=math.sin(angle),-math.cos(angle)
    tip=(cx+16*dx,cy+16*dy)
    frame.line((cx-9*dx,cy-9*dy,*tip),fill='#243d30',width=2)
    frame.polygon([tip,(cx+6*dx-5*dy,cy+6*dy+5*dx),(cx+6*dx+5*dy,cy+6*dy-5*dx)],fill='#243d30')
    frame.text((cx+18,cy-7),'N',font=font,fill='#243d30')
    return output


def starter():
    rows=[dict(zip(BASE_FIELDS, list(p)+['Illustrative mature size; verify locally before specification.',SOURCE,''])) for p in SEEDS]
    for name,category,spread,height in [('Palm (user artwork)','Tree',15,25),('Cholla (user artwork)','Cactus',5,6),('Desert plant (user artwork)','Accent',3,3)]:
        rows.append(dict(zip(BASE_FIELDS,[name,'',category,spread,height,'Verify','Verify','#86a76a','Artwork supplied by user; species and dimensions need identification.','',''])))
    for row in rows:
        filename=ASSET_MAP.get(row['name'])
        if filename and (ASSET_DIR/filename).exists():row['image']=image_data(ASSET_DIR/filename)
    extra=ASSET_DIR/'extra_plants.json'
    if extra.exists():rows.extend(json.loads(extra.read_text(encoding='utf-8')))
    return rows

def validate_plant(p):
    p = {k:str(p.get(k,'')).strip() for k in FIELDS}
    if not p['name']: raise ValueError('Each plant needs a name.')
    if p['category'] not in CATEGORIES: raise ValueError('Category must be '+', '.join(CATEGORIES))
    for k in ['spread_ft','height_ft']:
        n=float(p[k])
        if not math.isfinite(n) or not 0<n<=300: raise ValueError(k+' must be between 0 and 300 feet.')
        p[k]=n
    if len(p['color'])!=7 or p['color'][0]!='#': raise ValueError('Use a color such as #669966.')
    int(p['color'][1:],16)
    for image_field in ('image', 'side_image'):
        if p[image_field]:
            try:
                raw=base64.b64decode(p[image_field],validate=True)
                if len(raw)>4_000_000 or len(raw)<24 or not raw.startswith(b'\x89PNG\r\n\x1a\n') or max(int.from_bytes(raw[16:20],'big'),int.from_bytes(raw[20:24],'big'))>4096:
                    raise ValueError('Invalid or oversized PNG image.')
            except (ValueError,TypeError) as ex:raise ValueError('Invalid embedded PNG image.') from ex
    return p

def solar(date, hour, lat, lon, utc):
    """NOAA fractional-year approximation. Geometric elevation; azimuth clockwise N."""
    days=366 if calendar.isleap(date.year) else 365
    g=2*math.pi/days*(date.timetuple().tm_yday-1+(hour-12)/24)
    eq=229.18*(.000075+.001868*math.cos(g)-.032077*math.sin(g)-.014615*math.cos(2*g)-.040849*math.sin(2*g))
    dec=.006918-.399912*math.cos(g)+.070257*math.sin(g)-.006758*math.cos(2*g)+.000907*math.sin(2*g)-.002697*math.cos(3*g)+.00148*math.sin(3*g)
    ha=math.radians(((hour*60+eq+4*lon-60*utc)/4)%360-180)
    la=math.radians(lat)
    el=math.asin(max(-1,min(1,math.sin(la)*math.sin(dec)+math.cos(la)*math.cos(dec)*math.cos(ha))))
    az=(math.degrees(math.atan2(math.sin(ha),math.cos(ha)*math.sin(la)-math.tan(dec)*math.cos(la)))+180)%360
    return math.degrees(el),az

def new_project():
    return dict(version=1,title='Desert teaching garden',width=100.,depth=70.,latitude=33.46,longitude=-111.95,utc=-7.,north=0.,notes='',objects=[])

def check_project(d):
    if d.get('version')!=1: raise ValueError('Unsupported project version.')
    for k,lo,hi in [('width',1,10000),('depth',1,10000),('latitude',-89.9,89.9),('longitude',-180,180),('utc',-12,14),('north',-360,360)]:
        v=float(d[k])
        if not math.isfinite(v) or not lo<=v<=hi: raise ValueError('Invalid '+k)
        d[k]=v
    if not isinstance(d['objects'],list): raise ValueError('Invalid objects.')
    for o in d['objects']:
        if o['kind'] not in ['Plant','Bed','Path','Building','Boulder','Irrigation','Measure','Label','Ground','Structure','Image']: raise ValueError('Unknown drawing object.')
        pts=o['points']
        shape = o.get('shape', 'Rectangle')
        freeform = o['kind']=='Ground' and shape in ('Polygon', 'Freehand')
        if not isinstance(pts,list) or (not 3<=len(pts)<=4096 if freeform else len(pts)!=2):
            raise ValueError('Invalid geometry.')

        for p in pts:
            if len(p)!=2 or not all(math.isfinite(float(v)) and abs(float(v))<100000 for v in p): raise ValueError('Invalid coordinates.')
        o['points']=[[float(v) for v in p] for p in pts]
        plan_images.validate(o)
        if o['kind']=='Plant': o['plant']=validate_plant(o['plant'])
        if o['kind']=='Structure':
            (x,y),(u,v)=o['points']
            o['structure']=structure_library.validate({
                **o['structure'], 'width_ft':abs(u-x), 'depth_ft':abs(v-y)})
        if o['kind']=='Ground':
            if shape not in ('Rectangle', 'Circle', 'Polygon', 'Freehand') or ('shape' in o and ground_quantities(o)['area_sqft']<=0):
                raise ValueError('Ground needs a valid shape with a positive area.')
            o['material']=validate_material(o['material'])
            for key,default in [('finish_in',2),('base_in',0)]:
                value=float(o.get(key,default))
                if not math.isfinite(value) or not 0<=value<=120:raise ValueError(key+' must be 0–120 inches.')
                o[key]=value
        for k in ['height','width']:
            if k in o and (not math.isfinite(float(o[k])) or not 0<float(o[k])<=300): raise ValueError('Invalid '+k)
    return d

class Studio(GalleryMixin, tk.Tk):
    plant_categories = CATEGORIES
    def __init__(self):
        super().__init__()
        self.title('Desert Landscape Studio')
        width=max(1000,min(1380,self.winfo_screenwidth()-30))
        height=max(680,min(880,self.winfo_screenheight()-70))
        self.geometry(f'{width}x{height}')
        self.minsize(1000,680)
        self.preferences_path = USER_LIBRARY.with_name('preferences.json')
        self.preferences = studio_tools.load_preferences(self.preferences_path)
        self.display_options = {
            key: tk.BooleanVar(value=self.preferences.get(key, default))
            for key, default in studio_tools.DEFAULTS.items()
        }
        self.dark = self.display_options['dark']
        self.show_images = self.display_options['artwork']
        self.image_cache={}; self.base_image_cache={}; self.preview_image=None
        self.project=new_project(); self.catalog=starter(); self.materials=starter_materials(); self.load_libraries(); self.filename=None; self.dirty=False
        self.history=[]; self.future=[]; self.selected=None; self.start=None; self.drag=None; self.scale=8.; self.offset=[35.,35.]
        self.ground_shape=tk.StringVar(value='Rectangle'); self.ground_points=[]
        self.precision_start = None
        self.object_snap = tk.BooleanVar(value=False)
        self.tool=tk.StringVar(value='Select'); self.search=tk.StringVar(); self.category=tk.StringVar(value='All')
        self.grid_on = self.display_options['grid']
        self.labels = self.display_options['labels']
        self.shadows = self.display_options['shadows']
        self.snap=tk.DoubleVar(value=1); self.date=tk.StringVar(value='2026-06-21'); self.hour=tk.DoubleVar(value=15)
        self.status=tk.StringVar(value='Choose a plant, then click in the plan. All distances are feet.')
        self.structures_visible = tk.BooleanVar(value=True)
        self.build(); self.apply_theme(); self.protocol('WM_DELETE_WINDOW',self.close)
        self.bind('<Control-s>',lambda e:self.save()); self.bind('<Control-z>',lambda e:self.undo()); self.bind('<Control-y>',lambda e:self.undo(True))
        self.canvas.bind('<Delete>',lambda e:self.delete()); self.canvas.bind('<Escape>',lambda e:self.cancel())
        self.canvas.bind('<Return>',self.finish_ground_polygon)
        self.after(150,self.fit)
    def button(self,parent,text,command):
        b=ttk.Button(parent,text=text,command=command); b.pack(side='left',padx=2,pady=3); return b
    def build(self):
        style=ttk.Style(self); style.theme_use('clam'); style.configure('TButton',padding=5)
        menu=tk.Menu(self); self.config(menu=menu)
        f=tk.Menu(menu,tearoff=False); menu.add_cascade(label='File',menu=f)
        for label,fn in [('New design',self.new),('Open design…',self.open),('Save design',self.save),('Save as…',lambda:self.save(True)),('Export plan SVG…',self.export_svg),('Export plan PNG…',self.export_png),('Export plant schedule CSV…',self.schedule),('Export ground quantities CSV…',self.ground_schedule),('Exit',self.close)]: f.add_command(label=label,command=fn)
        c=tk.Menu(menu,tearoff=False); menu.add_cascade(label='Plant database',menu=c)
        c.add_command(label='Apply selected plant’s side image to existing copies…',
                      command=self.apply_catalog_side_image)
        for label,fn in [('Add plant pictures in bulk…',lambda:self.import_assets(False)),('Save reusable libraries',self.save_libraries),('Add plant…',lambda:self.plant_editor(False)),('Edit selected catalog plant…',lambda:self.plant_editor(True)),('Import CSV…',self.import_catalog),('Export database CSV…',self.export_catalog),('Browse AMWUA plant database',lambda:webbrowser.open(SOURCE)),('NOAA solar method',lambda:webbrowser.open('https://gml.noaa.gov/grad/solcalc/solareqns.PDF'))]: c.add_command(label=label,command=fn)
        c.add_command(label='Plant information…', command=self.plant_profile)
        mat=tk.Menu(menu,tearoff=False);menu.add_cascade(label='Ground materials',menu=mat)
        for label,fn in [('Add material…',lambda:self.material_editor(False)),('Edit selected material…',lambda:self.material_editor(True)),('Add material pictures in bulk…',lambda:self.import_assets(True)),('Cover entire site',self.cover_site),('Export quantities…',self.ground_schedule),('Save reusable libraries',self.save_libraries)]:mat.add_command(label=label,command=fn)
        transform=tk.Menu(menu,tearoff=False);menu.add_cascade(label='Transform',menu=transform)
        for label,action in [('Move by feet…',self.move_selected),
                ('Rotate by degrees…',self.rotate_selected),
                ('Rotate 90° clockwise',lambda:self.transform_selected(angle=90)),
                ('Flip horizontally (mirror left/right)',lambda:self.transform_selected(horizontal=True)),
                ('Flip vertically (mirror top/bottom)',lambda:self.transform_selected(vertical=True))]:
            transform.add_command(label=label,command=action)
        view=tk.Menu(menu,tearoff=False);menu.add_cascade(label='View',menu=view)
        view.add_command(label='Asset gallery…',command=self.asset_gallery)
        view.add_command(label='Ground material gallery…',command=lambda: self.asset_gallery(initial_source='Ground materials'))
        view.add_command(label='Image to 3D…',command=lambda: preview_image_3d(self))
        view.add_command(label='3D landscape preview…',command=lambda: preview_window(self, ground_outline, object_ground_outline))
        view.add_command(label='Default display settings…',command=lambda: studio_tools.defaults_window(self))
        view.add_checkbutton(label='Dark mode',variable=self.dark,command=self.apply_theme)
        view.add_checkbutton(label='Structures layer', variable=self.structures_visible, command=self.toggle_structures)
        view.add_checkbutton(label='Plant artwork',variable=self.show_images,command=self.redraw)
        bar=ttk.Frame(self); bar.pack(fill='x')
        ttk.Checkbutton(bar,text='Dark mode',variable=self.dark,command=self.apply_theme).pack(side='right',padx=6)
        for text,fn in [('Site settings',self.settings),('Save',self.save),('Undo',self.undo),('Redo',lambda:self.undo(True)),('Delete',self.delete),('Duplicate',self.duplicate),('Object details',self.details),('Fit',self.fit),('Zoom +',lambda:self.zoom(1.2)),('Zoom −',lambda:self.zoom(1/1.2)),('Student review',self.review)]: self.button(bar,text,fn)
        body=ttk.Panedwindow(self,orient='horizontal'); body.pack(fill='both',expand=True)
        left=ttk.Frame(body,width=255); body.add(left,weight=0)
        tabs=ttk.Notebook(left);tabs.pack(fill='both',expand=True)
        self.library_tabs=tabs
        plant_tab=ttk.Frame(tabs);ground_tab=ttk.Frame(tabs);tabs.add(plant_tab,text='Plants');tabs.add(ground_tab,text='Ground')
        self.structures = structure_library.StructureLibrary(tabs, self, USER_LIBRARY.with_name('structures.csv'))
        tabs.add(self.structures, text='Structures')
        self.image_layers = plan_images.ImageLayers(tabs, self)
        tabs.add(self.image_layers, text='Image layers')
        left=plant_tab
        ttk.Label(left,text='DESERT PLANT LIBRARY',font=('',12,'bold')).pack(pady=8)
        ttk.Entry(left,textvariable=self.search).pack(fill='x',padx=6); self.search.trace_add('write',lambda *a:self.refresh_catalog())
        box=ttk.Combobox(left,textvariable=self.category,values=['All']+CATEGORIES,state='readonly'); box.pack(fill='x',padx=6,pady=4); box.bind('<<ComboboxSelected>>',lambda e:self.refresh_catalog())
        plant_scroll=ttk.Frame(left);plant_scroll.pack(fill='both',expand=True,padx=6)
        self.plants=tk.Listbox(plant_scroll,width=29,height=10,exportselection=False);self.plants.pack(side='left',fill='both',expand=True)
        plant_bar=ttk.Scrollbar(plant_scroll,command=self.plants.yview);plant_bar.pack(side='right',fill='y');self.plants.configure(yscrollcommand=plant_bar.set);self.plants.bind('<<ListboxSelect>>',self.choose_plant)
        self.preview=tk.Canvas(left,height=95,bg='#20272d',highlightthickness=0);self.preview.pack(fill='x',padx=6,pady=4)
        self.plant_info=tk.Text(left,height=6,width=29,wrap='word',bg='#f3f1e8'); self.plant_info.pack(fill='x',padx=6,pady=5)
        row=ttk.Frame(left); row.pack(fill='x',padx=6)
        templates=ttk.Menubutton(row,text='Add plant ▾')
        template_menu=tk.Menu(templates,tearoff=False)
        for category in CATEGORIES:
            template_menu.add_command(label=f'Add {category.lower()}',
                                      command=lambda category=category:self.plant_editor(False,category))
        template_menu.add_separator()
        template_menu.add_command(label='Copy selected plant…',command=self.copy_selected_plant)
        templates.configure(menu=template_menu)
        templates.pack(side='left')
        self.button(row,'Edit',lambda:self.plant_editor(True))
        ttk.Button(left,text='Asset gallery…',command=self.asset_gallery).pack(fill='x',padx=6,pady=3)
        ttk.Button(left,text='Add plant pictures in bulk…',command=lambda:self.import_assets(False)).pack(fill='x',padx=6,pady=4)
        ttk.Button(left,text='Plant information…',command=self.plant_profile).pack(fill='x',padx=6,pady=4)
        ttk.Label(left,text='Starter sizes are teaching defaults.\nVerify species, size and suitability.\nCSV import/export works offline.',wraplength=240).pack(pady=7)
        ttk.Label(ground_tab,text='GROUND MATERIALS',font=('',12,'bold')).pack(pady=8)
        material_scroll=ttk.Frame(ground_tab);material_scroll.pack(fill='both',expand=True,padx=6)
        self.material_list=tk.Listbox(material_scroll,width=30,height=12,exportselection=False);self.material_list.pack(side='left',fill='both',expand=True)
        material_bar=ttk.Scrollbar(material_scroll,command=self.material_list.yview);material_bar.pack(side='right',fill='y');self.material_list.configure(yscrollcommand=material_bar.set)
        self.material_list.bind('<<ListboxSelect>>',self.choose_material)
        shape_row=ttk.Frame(ground_tab);shape_row.pack(fill='x',padx=6,pady=4)
        ttk.Label(shape_row,text='Shape').pack(side='left',padx=(0,6))
        shape_picker=ttk.Combobox(shape_row,textvariable=self.ground_shape,
                                 values=('Rectangle','Circle','Polygon','Freehand'),state='readonly',width=12)
        shape_picker.pack(side='left')
        shape_picker.bind('<<ComboboxSelected>>',self.ground_shape_changed)
        self.button(shape_row,'Finish',self.finish_ground_polygon)

        self.material_preview=tk.Canvas(ground_tab,height=105,highlightthickness=0);self.material_preview.pack(fill='x',padx=6,pady=4)
        self.material_info=tk.Text(ground_tab,height=5,width=29,wrap='word');self.material_info.pack(fill='x',padx=6)
        for text,fn in [('Add material',lambda:self.material_editor(False)),('Edit selected material',lambda:self.material_editor(True)),('Add material pictures in bulk…',lambda:self.import_assets(True)),('Cover entire site',self.cover_site),('Apply to selected ground',self.apply_ground_material),('Save reusable libraries',self.save_libraries)]:ttk.Button(ground_tab,text=text,command=fn).pack(fill='x',padx=6,pady=3)
        ttk.Label(ground_tab,text='Circle: drag from center. Freehand: trace.\nPolygon: click corners, then Finish.\nObject details: finish/base depth,\nedging and drainage notes.\nConcept layers do not certify stability.',wraplength=245).pack(pady=8)
        self.refresh_materials()
        center=ttk.Frame(body); body.add(center,weight=1)
        tools=ttk.Frame(center); tools.pack(fill='x')
        for t in ['Select','Plant','Bed','Path','Building','Boulder','Irrigation','Measure','Dimension','Label','Ground']:
            ttk.Radiobutton(tools,text=t,variable=self.tool,value=t,command=self.cancel).pack(side='left')
        opts=ttk.Frame(center); opts.pack(fill='x')
        for text,var in [('Grid',self.grid_on),('Labels',self.labels),('Approx. shadows',self.shadows),('Plant artwork',self.show_images)]: ttk.Checkbutton(opts,text=text,variable=var,command=self.redraw).pack(side='left')
        ttk.Label(opts,text='Grid snap (ft)').pack(side='left'); ttk.Spinbox(opts,from_=0,to=10,increment=.5,textvariable=self.snap,width=5).pack(side='left')
        ttk.Checkbutton(opts,text='Object snap',variable=self.object_snap,
                        command=lambda:self.canvas.delete('snap_marker')).pack(side='left')
        ttk.Label(opts,text='  North ↑ by default • middle-drag pans • wheel zooms').pack(side='left')
        viewport=ttk.Frame(center)
        viewport.pack(fill='both',expand=True)
        viewport.rowconfigure(0,weight=1)
        viewport.columnconfigure(0,weight=1)
        self.canvas=tk.Canvas(viewport,bg='#f8f3e5',highlightthickness=0,width=480,height=240)
        self.canvas.grid(row=0,column=0,sticky='nsew')
        self.plan_bars=(
            ttk.Scrollbar(viewport,orient='horizontal',command=lambda *args:self.scroll_plan(0,*args)),
            ttk.Scrollbar(viewport,orient='vertical',command=lambda *args:self.scroll_plan(1,*args)),
        )
        self.plan_bars[0].grid(row=1,column=0,sticky='ew')
        self.plan_bars[1].grid(row=0,column=1,sticky='ns')
        for event,fn in [('<Button-1>',self.press),('<Motion>',self.hover),('<Leave>',self.leave_plan),('<B1-Motion>',self.motion),('<ButtonRelease-1>',self.release),('<Configure>',lambda e:self.redraw()),('<MouseWheel>',lambda e:self.zoom(1.1 if e.delta>0 else 1/1.1)),('<Button-4>',lambda e:self.zoom(1.1)),('<Button-5>',lambda e:self.zoom(1/1.1)),('<Button-2>',self.pan_start),('<B2-Motion>',self.pan_move),('<Double-Button-1>',self.double_click)]: self.canvas.bind(event,fn)
        sun=ttk.LabelFrame(center,text='Seasonal sun • local clock time • Phoenix UTC−7 (no daylight saving)'); sun.pack(fill='x')
        self.button(sun,'Spring',lambda:self.season('03-20')); self.button(sun,'Summer',lambda:self.season('06-21')); self.button(sun,'Autumn',lambda:self.season('09-22')); self.button(sun,'Winter',lambda:self.season('12-21'))
        controls=ttk.Frame(center);controls.pack(fill='x')
        ttk.Entry(controls,textvariable=self.date,width=12).pack(side='left'); self.button(controls,'Update',self.redraw)
        ttk.Scale(controls,from_=0,to=23.99,variable=self.hour,command=lambda v:self.redraw()).pack(side='left',fill='x',expand=True)
        self.sun_readout=ttk.Label(controls,width=48); self.sun_readout.pack(side='left')
        self.sun_canvas=tk.Canvas(center,height=160,bg='#edf1ed',highlightthickness=0); self.sun_canvas.pack(fill='x'); self.sun_canvas.bind('<Configure>',lambda e:self.draw_sun())
        ttk.Label(self,textvariable=self.status,anchor='w').pack(fill='x'); self.refresh_catalog()
    def apply_theme(self):
        dark=self.dark.get()
        self.palette=({'bg':'#20262d','panel':'#29323b','field':'#151d24','fg':'#eff3f7','muted':'#bac7ce','grid':'#35434a','plan':'#202c30','line':'#a9bab5','shadow':'#141d23','selected':'#ffc56a'} if dark else
                      {'bg':'#efede6','panel':'#e5e9df','field':'#ffffff','fg':'#233b30','muted':'#53675a','grid':'#e2dbc6','plan':'#f8f3e5','line':'#8c7956','shadow':'#d9d7c9','selected':'#b35a20'})
        p=self.palette;style=ttk.Style(self)
        style.configure('.',background=p['bg'],foreground=p['fg'],fieldbackground=p['field'],troughcolor=p['panel'],bordercolor=p['grid'],lightcolor=p['panel'],darkcolor=p['bg'])
        for name in ['TFrame','TLabel','TLabelframe','TLabelframe.Label','TPanedwindow','TRadiobutton','TCheckbutton','TNotebook','TNotebook.Tab']:
            style.configure(name,background=p['bg'],foreground=p['fg'])
        style.configure('TButton',background=p['panel'],foreground=p['fg'],padding=5)
        style.map('TButton',background=[('active','#42685e'),('pressed','#35534c')],foreground=[('disabled',p['muted']),('active','#ffffff')])
        for name in ['TEntry','TSpinbox','TCombobox']:
            style.configure(name,fieldbackground=p['field'],foreground=p['fg'],insertcolor=p['fg'],selectbackground='#426f65',selectforeground='#ffffff')
            style.map(name,fieldbackground=[('readonly',p['field'])],foreground=[('readonly',p['fg'])])
        for name in ['TRadiobutton','TCheckbutton']:
            style.map(name,background=[('active',p['panel'])],foreground=[('active',p['fg'])],indicatorbackground=[('selected','#69b597'),('!selected',p['field'])])
        self.option_add('*TCombobox*Listbox.background',p['field']);self.option_add('*TCombobox*Listbox.foreground',p['fg'])
        self.configure(bg=p['bg']);self.theme_widgets(self)
        self.canvas.configure(bg=p['plan']);self.sun_canvas.configure(bg=p['panel']);self.preview.configure(bg=p['field']);self.material_preview.configure(bg=p['field'])
        if self.chosen():self.update_preview(self.chosen())
        if self.chosen_material():self.choose_material(set_tool=False)
        self.redraw()
    def theme_widgets(self,root):
        p=self.palette
        for child in root.winfo_children():
            if isinstance(child,(tk.Text,tk.Entry,tk.Listbox)) and not isinstance(child,ttk.Widget):
                child.configure(bg=p['field'],fg=p['fg'],selectbackground='#426f65',selectforeground='#ffffff',highlightbackground=p['grid'])
                if isinstance(child,(tk.Text,tk.Entry)):child.configure(insertbackground=p['fg'])
            elif isinstance(child,tk.Menu):child.configure(bg=p['panel'],fg=p['fg'],activebackground='#426f65',activeforeground='#ffffff')
            elif isinstance(child,tk.Toplevel):child.configure(bg=p['bg'])
            self.theme_widgets(child)
    def plant_image(self,plant,pixels):
        data=plant.get('image','')
        if not data:return None
        size=max(4,min(700,int(pixels)));key=(data,size)
        if key in self.image_cache:return self.image_cache[key]
        try:
            if len(self.base_image_cache) >= 40 and data not in self.base_image_cache:
                self.base_image_cache.pop(next(iter(self.base_image_cache)))
            if Image is not None:
                if data not in self.base_image_cache:
                    original=Image.open(io.BytesIO(base64.b64decode(data)));original.load();self.base_image_cache[data]=original.convert('RGBA')
                im=self.base_image_cache[data];factor=size/max(im.size)
                photo=ImageTk.PhotoImage(im.resize((max(1,round(im.width*factor)),max(1,round(im.height*factor))),Image.Resampling.NEAREST),master=self)
            else:
                if data not in self.base_image_cache:self.base_image_cache[data]=tk.PhotoImage(data=data,master=self)
                raw=self.base_image_cache[data];edge=max(raw.width(),raw.height())
                photo=raw.zoom(max(1,size//edge)) if size>=edge else raw.subsample(max(1,math.ceil(edge/size)))
            if len(self.image_cache)>220:self.image_cache.clear()
            self.image_cache[key]=photo;return photo
        except (tk.TclError,ValueError,OSError):return None
    def update_preview(self,plant):
        self.preview.delete('all');self.preview_image=self.plant_image(plant,85)
        if self.preview_image:self.preview.create_image(max(120,self.preview.winfo_width()/2),47,image=self.preview_image)
        else:self.preview.create_text(125,47,text='No image assigned',fill=self.palette['muted'])
    def load_libraries(self):
        if not USER_LIBRARY.exists():return
        try:
            d=json.loads(USER_LIBRARY.read_text(encoding='utf-8'))
            plants=[validate_plant(p) for p in d['catalog']];materials=[validate_material(m) for m in d['materials']]
            self.catalog=self.merge_named(self.catalog,plants);self.materials=self.merge_named(self.materials,materials)
        except (ValueError,OSError,KeyError,TypeError) as ex:
            self.after(500,lambda error=str(ex):messagebox.showwarning('Reusable library could not load',error))
    @staticmethod
    def merge_named(old,new):
        merged={p['name'].casefold():p for p in old};merged.update({p['name'].casefold():p for p in new});return list(merged.values())
    def save_libraries(self):
        try:
            USER_LIBRARY.parent.mkdir(parents=True,exist_ok=True);tmp=USER_LIBRARY.with_suffix('.tmp')
            tmp.write_text(json.dumps(dict(catalog=self.catalog,materials=self.materials)),encoding='utf-8');tmp.replace(USER_LIBRARY)
            self.status.set('Reusable plants and ground materials saved for future sessions.')
        except OSError as ex:messagebox.showerror('Library save failed',str(ex))
    def refresh_materials(self):
        self.material_list.delete(0,'end')
        for m in self.materials:self.material_list.insert('end',m['name'])
    def chosen_material(self):
        sel=self.material_list.curselection();return self.materials[sel[0]] if sel else None
    def choose_material(self,event=None,set_tool=True):
        m=self.chosen_material()
        if not m:return
        if set_tool:
            self.library_tabs.select(1)
            self.cancel();self.tool.set('Ground')
        self.material_preview.delete('all');self.material_photo=self.plant_image(m,100)
        if self.material_photo:self.material_preview.create_image(max(120,self.material_preview.winfo_width()/2),52,image=self.material_photo)
        self.material_info.delete('1.0','end');self.material_info.insert('1.0',m['name']+'\n'+m['notes']+'\nChoose a shape to draw a ground area. Default depths are placeholders; edit Object details.')
    def material_editor(self,editing,artwork='',name='New ground material'):
        old=self.chosen_material() if editing else None
        if editing and not old:return
        values=old or dict(name=name,color='#a99470',image=artwork,notes='Verify gradation, substrate, drainage and edging.')
        def apply(v):
            m=validate_material(v)
            if old:self.materials[self.materials.index(old)]=m
            else:self.materials.append(m)
            self.dirty=True
            self.refresh_materials()
            index=next(i for i,record in enumerate(self.materials) if record is m)
            self.material_list.selection_set(index)
            self.material_list.see(index)
            self.choose_material()
        self.form('Ground material • use image dropdown or Browse', values, apply,
                  batch=None if editing else (True, 'Accent'))
    def import_assets(self, ground=False, *, parent=None, category='Accent'):
        paths=filedialog.askopenfilenames(parent=parent or self,filetypes=BATCH_TYPES)
        if not paths:return False
        try:
            records, skipped = import_asset_records(paths)
            library = self.materials if ground else self.catalog
            images = {image_fingerprint(record.get('image', '')) for record in library}
            names = {record['name'].casefold() for record in library}
            added = []
            duplicates = 0
            for stem, image in records:
                fingerprint = image_fingerprint(image)
                if fingerprint in images:
                    duplicates += 1
                    continue
                name = stem.strip() or 'Untitled image'
                original = name
                number = 2
                while name.casefold() in names:
                    name = f'{original} ({number})'
                    number += 1
                if ground:
                    record = validate_material(dict(name=name, color='#a99470', image=image,
                                                    notes='Imported texture. Verify material properties.'))
                else:
                    record = validate_plant(self.plant_template(category, name, image))
                added.append(record)
                images.add(fingerprint)
                names.add(name.casefold())
            if added:
                library.extend(added)
                self.dirty = True
                if ground:
                    self.refresh_materials()
                    self.material_list.selection_set(len(library)-1)
                    self.material_list.see(len(library)-1)
                    self.choose_material(set_tool=False)
                else:
                    self.select_catalog_plant(added[-1])
            summary = f'Added {len(added)}. Duplicate images skipped: {duplicates}.'
            if added:
                summary += '\nUse Save reusable libraries to keep these entries for future designs.'
            if skipped:
                summary += f'\n\nUnreadable files: {len(skipped)}\n' + '\n'.join(skipped[:8])
            messagebox.showinfo('Batch image import', summary, parent=parent or self)
            return bool(added)
        except (OSError, ValueError, zipfile.BadZipFile, RuntimeError, tk.TclError) as ex:
            messagebox.showerror('Asset import failed', str(ex), parent=parent or self)
            return False

    def make_ground(self,a,b,shape='Rectangle',points=None):
        m=self.chosen_material()
        if not m:messagebox.showinfo('Choose material','Choose a material in the Ground tab first.');return None
        return dict(kind='Ground',shape=shape,points=points if points is not None else [a,b],label=m['name'],material=copy.deepcopy(m),finish_in=2.,base_in=0.,subgrade='To be assessed',edging='To be specified',drainage='To be assessed')
    def apply_ground_material(self):
        if self.selected is None or self.project['objects'][self.selected]['kind']!='Ground':
            messagebox.showinfo('Select ground','Select a ground area on the plan first.');return
        m=self.chosen_material()
        if m:self.snapshot();self.project['objects'][self.selected]['material']=copy.deepcopy(m);self.project['objects'][self.selected]['label']=m['name'];self.redraw()
    def cover_site(self):
        o=self.make_ground([0,0],[self.project['width'],self.project['depth']])
        if o:self.snapshot();self.project['objects'].append(o);self.selected=len(self.project['objects'])-1;self.redraw()
    def ground_schedule(self):
        path=filedialog.asksaveasfilename(defaultextension='.csv',initialfile='ground_quantities.csv')
        if not path:return
        rows=[]
        for o in self.project['objects']:
            if o['kind']=='Ground':rows.append(dict(label=o.get('label',''),material=o['material']['name'],finish_in=o['finish_in'],base_in=o['base_in'],**{k:round(v,3) for k,v in ground_quantities(o).items()},subgrade=o.get('subgrade',''),edging=o.get('edging',''),drainage=o.get('drainage','')))
        self.write_csv(path,['label','material','finish_in','base_in','area_sqft','finish_cuyd','base_cuyd','subgrade','edging','drainage'],rows)
        self.status.set('Exported ground quantities. Overlapping areas are counted separately; no compaction/waste allowance.')
    def draw_ground(self,o,i):
        c=self.canvas;tag='obj'+str(i)
        shape=o.get('shape','Rectangle')
        outline=[self.xy(point) for point in object_ground_outline(o)]
        x1,y1=map(min,zip(*outline));x2,y2=map(max,zip(*outline))
        m=o['material']
        if shape!='Rectangle' or o.get('rotation'):
            coords=[value for point in outline for value in point]
            c.create_polygon(*coords,fill=m['color'],tags=tag)
            left,top=max(0,math.floor(x1)),max(0,math.floor(y1))
            right,bottom=min(c.winfo_width(),math.ceil(x2)),min(c.winfo_height(),math.ceil(y2))
            if Image is not None and m.get('image') and right>left and bottom>top:
                layer=texture_layer((right-left,bottom-top),[(x-left,y-top) for x,y in outline],m,96)
                photo=ImageTk.PhotoImage(layer,master=self)
                self.drawn_images.append(photo)
                c.create_image(left,top,image=photo,anchor='nw',tags=tag)
            c.create_polygon(*coords,fill='',outline=self.palette['selected'] if i==self.selected else self.palette['line'],
                             width=3 if i==self.selected else 1,tags=tag)
            self.ground_label(o, tag, (x1+x2)/2, y2)
            return
        c.create_rectangle(x1,y1,x2,y2,fill=m['color'],outline='',tags=tag)
        tile=self.plant_image(m,96) if m.get('image') else None
        if tile:
            tw,th=tile.width(),tile.height();self.drawn_images.append(tile)
            # Clip rendering to the visible viewport and to the ground rectangle.
            left=max(0,math.floor(x1));top=max(0,math.floor(y1));right=min(c.winfo_width(),math.ceil(x2));bottom=min(c.winfo_height(),math.ceil(y2))
            for y in range(top,bottom,th):
                for x in range(left,right,tw):
                    width=min(tw,right-x);height=min(th,bottom-y)
                    if width==tw and height==th:piece=tile
                    else:
                        key=(m['image'],'crop',tw,th,width,height)
                        piece=self.image_cache.get(key)
                        if piece is None:
                            piece=tk.PhotoImage(width=width,height=height,master=self);piece.tk.call(str(piece),'copy',str(tile),'-from',0,0,width,height,'-to',0,0);self.image_cache[key]=piece
                    self.drawn_images.append(piece);c.create_image(x,y,image=piece,anchor='nw',tags=tag)
        c.create_rectangle(x1,y1,x2,y2,outline=self.palette['selected'] if i==self.selected else self.palette['line'],width=3 if i==self.selected else 1,tags=tag)
        self.ground_label(o, tag, (x1+x2)/2, y2)
    def ground_label(self, o, tag, x, bottom):
        c=self.canvas;m=o['material']
        if self.labels.get():
            q=ground_quantities(o);item=c.create_text(x, bottom+4, anchor='n',text=f"{o.get('label',m['name'])} • {q['area_sqft']:.1f} sq ft",fill=self.palette['fg'],tags=tag)
            box=c.bbox(item)
            if box:back=c.create_rectangle(*box,fill=self.palette['bg'],outline='',tags=tag);c.tag_lower(back,item)
    def cancel(self):
        self.start=None
        self.drag=None
        self.ground_points=[]
        self.precision_start=None
        self.canvas.delete('preview')
        self.leave_plan()
    def ground_shape_changed(self,event=None):
        self.cancel()
        self.tool.set('Ground')
        self.status.set({'Rectangle':'Drag between opposite corners.',
                         'Circle':'Drag from the center to the edge.',
                         'Polygon':'Click each corner, then click Finish or press Enter.',
                         'Freehand':'Hold the mouse button and trace the outline.'}[self.ground_shape.get()])
    def ground_preview(self, points, shape):
        self.canvas.delete('preview')
        coords=[v for point in ground_outline(points,shape) for v in self.xy(point)]
        if len(coords)>=6:
            self.canvas.create_polygon(*coords,fill='',outline='#f5a34d',width=2,dash=(4,3),tags='preview')
        elif len(coords)==4:
            self.canvas.create_line(*coords,fill='#f5a34d',width=2,tags='preview')
    def commit_ground(self, points, shape):
        obj=self.make_ground(points[0],points[-1],shape,points)
        if obj and ground_quantities(obj)['area_sqft']>0:
            self.snapshot()
            self.project['objects'].append(obj)
            self.selected=len(self.project['objects'])-1
            return True
        self.status.set('Draw an outline that encloses an area.')
        return False
    def finish_ground_polygon(self,event=None):
        if self.tool.get()!='Ground' or self.ground_shape.get()!='Polygon':
            return
        if len(self.ground_points)<3:
            self.status.set('Click at least three corners before finishing.')
            return
        if self.commit_ground(self.ground_points,'Polygon'):
            self.cancel()
            self.redraw()

    def refresh_catalog(self):
        q=self.search.get().lower(); cat=self.category.get(); self.filtered=[p for p in self.catalog if (cat=='All' or p['category']==cat) and q in ' '.join(str(p.get(key,'')) for key in ('name','botanical','native_range','usda_zones')).lower()]
        self.plants.delete(0,'end')
        self.filtered.sort(key=lambda plant: plant['name'].casefold())
        for p in self.filtered: self.plants.insert('end',p['name'])
    def chosen(self):
        sel=self.plants.curselection(); return self.filtered[sel[0]] if sel else None
    def choose_plant(self,e=None):
        p=self.chosen()
        if not p:return
        self.update_preview(p)
        profile = plant_profiles.profile_for(p)
        details = '\n'.join(f'{label} {profile[key]}' for key, label in
                            (('native_range','Native range'), ('usda_zones','USDA hardiness'))
                            if profile[key])
        self.tool.set('Plant'); self.plant_info.delete('1.0','end'); self.plant_info.insert('1.0',f"{p['name']}\n{p['botanical']}\n{p['category']} • {p['water']} water\n{p['sun']}\nMature spread: {p['spread_ft']} ft\nHeight: {p['height_ft']} ft\n{details}\n{p['notes']}")
    def plant_profile(self):
        plant = self.chosen()

        def apply(fields):
            if not any(row is plant for row in self.catalog):
                return
            plant.update(fields)
            self.dirty = True
            self.choose_plant()
            self.status.set('Saved plant information to the working catalog. Save the design or reusable library.')

        plant_profiles.show_profile(self, plant, apply)

    def toggle_structures(self):
        if not self.structures_visible.get():
            if self.selected is not None and self.project['objects'][self.selected]['kind'] == 'Structure':
                self.selected = None
            if self.tool.get() == 'Structure':
                self.tool.set('Select')
            self.cancel()
        self.redraw()

    def snapshot(self):
        self.history.append(copy.deepcopy(self.project)); self.history=self.history[-80:]; self.future=[]; self.dirty=True
    def undo(self,redo=False):
        self.cancel()
        src,dst=(self.future,self.history) if redo else (self.history,self.future)
        if src: dst.append(copy.deepcopy(self.project)); self.project=src.pop(); self.selected=None; self.dirty=True; self.redraw()
    def xy(self,p): return (self.offset[0]+p[0]*self.scale,self.offset[1]+p[1]*self.scale)
    def snap_at(self, event):
        tool = self.tool.get()
        if (not self.object_snap.get() or tool == 'Select' or
                (tool == 'Ground' and self.ground_shape.get() == 'Freehand')):
            return None
        anchors, edges = [], []
        width, depth = self.project['width'], self.project['depth']
        site = [(0, 0), (width, 0), (width, depth), (0, depth)]
        edges.extend(zip(site, site[1:] + site[:1]))
        for obj in self.project['objects']:
            kind = obj['kind']
            if not plan_images.is_visible(obj) or (kind == 'Structure' and not self.structures_visible.get()):
                continue
            a, b = obj['points'][:2]
            if kind in ('Plant', 'Boulder') or (kind == 'Ground' and obj.get('shape') == 'Circle'):
                center = precision_tools.midpoint(a, b) if kind == 'Boulder' else a
                anchors.append((center, 'Center'))
                if kind != 'Boulder':
                    radius = float(obj['plant']['spread_ft']) / 2 if kind == 'Plant' else math.dist(a, b)
                    x, y = center
                    anchors.extend(((x + dx, y + dy), 'Edge') for dx, dy in
                                   ((radius, 0), (-radius, 0), (0, radius), (0, -radius)))
            elif kind in ('Path', 'Measure'):
                edges.append((a, b))
            elif kind != 'Label':
                outline = object_ground_outline(obj) if kind == 'Ground' else plan_images.corners(obj)
                edges.extend(zip(outline, outline[1:] + outline[:1]))
                if kind != 'Ground' or obj.get('shape', 'Rectangle') == 'Rectangle':
                    anchors.append((precision_tools.midpoint(a, b), 'Center'))
        point = ((event.x-self.offset[0])/self.scale, (event.y-self.offset[1])/self.scale)
        return precision_tools.nearby_snap(point, 9/self.scale, anchors, edges)

    def world(self,e, snap=None):
        if snap is not None:
            return list(snap[0])
        p=((e.x-self.offset[0])/self.scale,(e.y-self.offset[1])/self.scale)
        try:s=max(0,float(self.snap.get()))
        except (ValueError,tk.TclError):s=0
        return [round(v/s)*s if s else round(v,3) for v in p]
    def fit(self):
        self.scale=max(.01,min((self.canvas.winfo_width()-90)/self.project['width'],(self.canvas.winfo_height()-70)/self.project['depth'])); self.offset=[40.,35.]; self.redraw()
    def zoom(self,f):
        cx,cy=self.canvas.winfo_width()/2,self.canvas.winfo_height()/2
        old=self.scale; self.scale=max(.02,min(150,self.scale*f)); f=self.scale/old
        self.offset=[cx+(self.offset[0]-cx)*f,cy+(self.offset[1]-cy)*f]; self.redraw()
    def plan_scroll_bounds(self, axis):
        extent=self.canvas.winfo_width() if axis==0 else self.canvas.winfo_height()
        size=self.project['width' if axis==0 else 'depth']*self.scale
        visible_start=-self.offset[axis]
        # Include the full site and any extra space reached by middle-drag.
        return min(-45,visible_start),max(size+45,visible_start+extent),extent

    def update_plan_scrollbars(self):
        for axis,bar in enumerate(self.plan_bars):
            start,end,extent=self.plan_scroll_bounds(axis)
            visible=-self.offset[axis]
            bar.set((visible-start)/(end-start),(visible+extent-start)/(end-start))

    def scroll_plan(self, axis, action, amount, units=None):
        start,end,extent=self.plan_scroll_bounds(axis)
        if action=='moveto':
            position=start+float(amount)*(end-start)
        else:
            step=extent*.9 if units=='pages' else 36
            position=-self.offset[axis]+int(amount)*step
        self.offset[axis]=-max(start,min(position,end-extent))
        self.redraw()

    def pan_start(self,e):self.pan=(e.x,e.y,list(self.offset))
    def pan_move(self,e):self.offset=[self.pan[2][0]+e.x-self.pan[0],self.pan[2][1]+e.y-self.pan[1]]; self.redraw()
    def selected_object(self):
        if self.selected is None:
            messagebox.showinfo('Transform','Click Select, then select an object on the plan.',parent=self)
            return None
        obj = self.project['objects'][self.selected]
        if obj.get('locked'):
            messagebox.showinfo('Transform','Unlock this image in Image layers first.',parent=self)
            return None
        return obj

    def transform_selected(self, **operation):
        obj = self.selected_object()
        if obj is not None:
            self.snapshot()
            plan_images.transform_object(obj, **operation)
            self.redraw()

    def rotate_selected(self):
        if self.selected_object() is None:
            return
        angle = simpledialog.askfloat('Rotate', 'Clockwise degrees to add:',parent=self,
                                      initialvalue=90,minvalue=-36000,maxvalue=36000)
        if angle is not None and angle:
            self.transform_selected(angle=angle)

    def move_selected(self):
        obj = self.selected_object()
        if obj is None:
            return
        def apply(values):
            dx,dy = float(values['Right (ft)']),float(values['Down (ft)'])
            points=[[x+dx,y+dy] for x,y in obj['points']]
            if not all(math.isfinite(v) and abs(v)<100000 for point in points for v in point):
                raise ValueError('Move would exceed the allowed coordinates.')
            self.snapshot()
            obj['points']=points
        self.form('Move selected object', {'Right (ft)':0, 'Down (ft)':0},apply)

    def add_plan_image(self):
        if Image is None:
            messagebox.showinfo('Image layers', 'Install Pillow to use plan images.', parent=self)
            return
        path = filedialog.askopenfilename(parent=self, filetypes=[
            ('Plan images', '*.png *.jpg *.jpeg *.webp'), ('All files', '*')])
        if not path:
            return
        try:
            data = plan_images.read_artwork(path)
            source = plan_images.source_image(data)
        except (OSError, ValueError) as error:
            messagebox.showerror('Image import', str(error), parent=self)
            return
        w,d = self.project['width'],self.project['depth']
        scale = min(w/source.width,d/source.height)*0.4
        half_w,half_d = source.width*scale/2,source.height*scale/2
        self.snapshot()
        self.project['objects'].append(dict(kind='Image', label=Path(path).stem, image=data,
            points=[[w/2-half_w,d/2-half_d],[w/2+half_w,d/2+half_d]], rotation=0,opacity=100))
        self.cancel()
        self.tool.set('Select')
        self.selected = len(self.project['objects'])-1
        self.redraw()
        self.status.set('Image added at the center. Drag it to move it, or open Image details.')

    def hit(self,e):
        for item in reversed(self.canvas.find_overlapping(e.x-3,e.y-3,e.x+3,e.y+3)):
            for tag in self.canvas.gettags(item):
                if tag.startswith('obj'):
                    index=int(tag[3:])
                    obj=self.project['objects'][index]
                    if obj['kind'] in ('Image','Structure','Bed','Building','Irrigation','Boulder'):
                        point = ((e.x-self.offset[0])/self.scale,(e.y-self.offset[1])/self.scale)
                        if obj.get('locked') or not plan_images.contains(obj,point):
                            continue
                    if obj['kind']=='Ground' and (obj.get('shape','Rectangle')!='Rectangle' or obj.get('rotation')):
                        x,y=(e.x-self.offset[0])/self.scale,(e.y-self.offset[1])/self.scale
                        vertices=object_ground_outline(obj)
                        inside=sum((ay>y)!=(by>y) and x<(bx-ax)*(y-ay)/(by-ay)+ax
                                   for (ax,ay),(bx,by) in zip(vertices,vertices[1:]+vertices[:1]))%2
                        if not inside:continue
                    return index
        return None
    def leave_plan(self, event=None):
        self.canvas.delete('snap_marker')
        self.canvas.delete('precision_preview')

    def show_snap(self, snap):
        self.canvas.delete('snap_marker')
        if snap:
            x, y = self.xy(snap[0])
            color = self.palette['selected']
            self.canvas.create_rectangle(x-4, y-4, x+4, y+4, outline=color,
                                         width=2, tags='snap_marker')
            self.canvas.create_text(x+8, y-8, text=snap[1], fill=self.palette['fg'],
                                    anchor='sw', tags='snap_marker')

    def hover(self, event):
        snap = self.snap_at(event)
        if self.precision_start is not None:
            point = self.world(event, snap)
            self.canvas.delete('precision_preview')
            self.canvas.create_line(*self.xy(self.precision_start), *self.xy(point),
                                    fill=self.palette['selected'], dash=(4, 3), tags='precision_preview')
            self.status.set(f'{precision_tools.distance_label(self.precision_start, point)} • Click the second point.')
        self.show_snap(snap)

    def double_click(self, event):
        if self.tool.get() in ('Measure', 'Dimension'):
            self.press(event)
        else:
            self.details()

    def precision_click(self, tool, point):
        first = self.precision_start
        if first is None:
            self.precision_start = point
            self.status.set('Click the second point.')
            return
        if math.dist(first, point) <= 1e-9:
            self.status.set('Choose a different second point.')
            return
        self.cancel()
        label = precision_tools.distance_label(first, point)
        if tool == 'Dimension':
            self.snapshot()
            objects = self.project['objects']
            objects.append(dict(kind='Measure', dimension=True, label='Dimension', points=[first, point]))
            self.selected = len(objects)-1
            self.redraw()
        self.status.set(f'{tool} • {label}')

    def press(self,e):
        self.canvas.focus_set(); t=self.tool.get(); p=self.world(e,self.snap_at(e))
        if t in ('Measure', 'Dimension'):
            self.precision_click(t, p)
            return
        if t=='Select':
            self.selected=self.hit(e); self.drag=(p,copy.deepcopy(self.project['objects'][self.selected])) if self.selected is not None else None; self.moved=False; self.redraw(); return
        if t=='Structure':
            obj = self.structures.placement(p)
            if obj:
                self.snapshot()
                self.project['objects'].append(obj)
                self.selected = len(self.project['objects']) - 1
                self.redraw()
            return
        if t=='Plant':
            plant=self.chosen()
            if not plant:messagebox.showinfo('Choose a plant','Select a plant in the library first.');return
            self.snapshot(); self.project['objects'].append(dict(kind=t,points=[p,p],plant=copy.deepcopy(plant),label=plant['name'],zone='A')); self.redraw(); return
        if t=='Label':
            text=simpledialog.askstring('Label','Text:',parent=self)
            if text:self.snapshot();self.project['objects'].append(dict(kind=t,points=[p,p],label=text));self.redraw()
            return
        if t=='Ground' and not self.chosen_material():messagebox.showinfo('Choose material','Select a material in the Ground tab first.');return
        if t=='Ground':
            shape=self.ground_shape.get()
            if shape=='Polygon':
                if len(self.ground_points)<4096 and (not self.ground_points or p!=self.ground_points[-1]):
                    self.ground_points.append(p)
                self.ground_preview(self.ground_points,shape)
                return
            if shape=='Freehand':
                p=[(e.x-self.offset[0])/self.scale,(e.y-self.offset[1])/self.scale]
                self.ground_points=[p]
        self.start=p
    def motion(self,e):
        snap = self.snap_at(e)
        p=self.world(e,snap)
        if self.tool.get()=='Select' and self.drag:
            if not self.moved:self.snapshot();self.moved=True
            start,o=self.drag; self.project['objects'][self.selected]['points']=[[v[0]+p[0]-start[0],v[1]+p[1]-start[1]] for v in o['points']]; self.redraw()
        elif self.start and self.tool.get()=='Ground':
            shape=self.ground_shape.get()
            if shape=='Freehand':
                p=[(e.x-self.offset[0])/self.scale,(e.y-self.offset[1])/self.scale]
                if len(self.ground_points)<4096 and math.dist(p,self.ground_points[-1])*self.scale>=3:
                    self.ground_points.append(p)
                self.ground_preview(self.ground_points,shape)
            else:
                self.ground_preview([self.start,p],shape)
        elif self.start:
            self.canvas.delete('preview'); self.canvas.create_rectangle(*self.xy(self.start),*self.xy(p),outline='#c36a32',dash=(4,3),tags='preview')
        self.show_snap(snap)
    def release(self,e):
        if self.start:
            p=self.world(e,self.snap_at(e)); t=self.tool.get()
            if t=='Ground':
                shape=self.ground_shape.get()
                points=self.ground_points if shape=='Freehand' else [self.start,p]
                if len(points)>=(3 if shape=='Freehand' else 2):
                    self.commit_ground(points,shape)
                self.ground_points=[]
            elif math.dist(p,self.start)>.1:
                self.snapshot()
                self.project['objects'].append(dict(kind=t,points=[self.start,p],label=t,height=10.,width=4.,zone='A'))
                self.selected=len(self.project['objects'])-1
            self.start=None
            self.redraw()
        self.drag=None
    def delete(self):
        if self.selected is not None:self.snapshot();self.project['objects'].pop(self.selected);self.selected=None;self.redraw()
    def duplicate(self):
        if self.selected is not None:
            self.snapshot();o=copy.deepcopy(self.project['objects'][self.selected]);o['points']=[[x+2,y+2] for x,y in o['points']];self.project['objects'].append(o);self.selected=len(self.project['objects'])-1;self.redraw()
    def get_sun(self):return solar(dt.date.fromisoformat(self.date.get()),self.hour.get(),self.project['latitude'],self.project['longitude'],self.project['utc'])
    def shadow_offset(self,h,el,az):
        a=math.radians(az-self.project['north']); length=h/math.tan(math.radians(el));return (-math.sin(a)*length,math.cos(a)*length)
    def redraw(self):
        if not hasattr(self,'canvas'):return
        self.update_plan_scrollbars()
        c=self.canvas;c.delete('all');self.drawn_images=[];w=self.project['width'];d=self.project['depth']
        for i,o in enumerate(self.project['objects']):
            if o['kind']=='Ground':self.draw_ground(o,i)
        if self.grid_on.get():
            step=5 if self.scale>=3 else 20 if self.scale>=.5 else 100
            for x in range(0,int(w)+1,step):c.create_line(*self.xy((x,0)),*self.xy((x,d)),fill=self.palette['grid'])
            for y in range(0,int(d)+1,step):c.create_line(*self.xy((0,y)),*self.xy((w,y)),fill=self.palette['grid'])
        c.create_rectangle(*self.xy((0,0)),*self.xy((w,d)),outline=self.palette['line'],width=2)
        c.create_text(*self.xy((0,0)),text=f"{self.project['title']} • {w:g} × {d:g} ft",anchor='sw',fill=self.palette['fg'])
        try:el,az=self.get_sun();self.sun_readout.config(text=f'{self.hour.get():04.1f} h • elevation {el:.1f}° • azimuth {az:.1f}°')
        except (ValueError,tk.TclError):el,az=-1,0;self.sun_readout.config(text='Enter date YYYY-MM-DD')
        if self.shadows.get() and el>0:
            for o in self.project['objects']:
                if o['kind'] not in ['Plant','Building']:continue
                h=float(o['plant']['height_ft']) if o['kind']=='Plant' else o.get('height',10)
                dx,dy=self.shadow_offset(h,el,az);a,b=o['points'];end=[a[0]+dx,a[1]+dy]
                if o['kind']=='Plant':
                    r=float(o['plant']['spread_ft'])/2;self.oval(c,end,r,fill=self.palette['shadow'],outline='');c.create_line(*self.xy(a),*self.xy(end),width=max(1,min(r*self.scale,100)),fill=self.palette['shadow'])
                else:
                    pts=plan_images.corners(o); hull=convex_hull(pts+[(x+dx,y+dy) for x,y in pts]);c.create_polygon(*[v for p in hull for v in self.xy(p)],fill=self.palette['shadow'],outline='')
        self.image_layers.refresh()
        objects = sorted(enumerate(self.project['objects']),key=lambda pair:plan_images.stack_key(pair[1]))
        for i,o in objects:
            if o['kind'] != 'Ground' and plan_images.is_visible(o) and (
                    o['kind'] != 'Structure' or self.structures_visible.get()):
                self.draw_object(o,i)
        # True north direction relative to plan-up.
        ang=math.radians(-self.project['north']);x=c.winfo_width()-45;y=55
        c.create_line(x,y,x+27*math.sin(ang),y-27*math.cos(ang),arrow='last',width=2,fill=self.palette['fg']);c.create_text(x,y+15,text='N (true)',fill=self.palette['fg'])
        if el>0:
            a=math.radians(az-self.project['north']);cx=c.winfo_width()-115;cy=95
            sx=cx+45*math.sin(a);sy=cy-45*math.cos(a)
            c.create_line(cx,cy,sx,sy,arrow='last',fill='#c68c20',width=3)
            c.create_oval(sx-6,sy-6,sx+6,sy+6,fill='#efbd44',outline='#b7892e')
            c.create_text(cx,cy+55,text='Toward sun',fill='#8b641b')
        self.draw_sun()
        if self.ground_points and not self.start and self.tool.get()=='Ground' and self.ground_shape.get()=='Polygon':
            self.ground_preview(self.ground_points,'Polygon')
    def oval(self,c,p,r,**kw):
        x,y=self.xy(p);rr=r*self.scale;return c.create_oval(x-rr,y-rr,x+rr,y+rr,**kw)
    def draw_object(self,o,i):
        c=self.canvas;a,b=o['points'];t=o['kind'];tag='obj'+str(i);color=self.palette['selected'] if i==self.selected else self.palette['line'];lw=3 if i==self.selected else 1
        if t=='Plant':
            p=o['plant'];r=float(p['spread_ft'])/2;self.oval(c,a,r,fill='' if self.show_images.get() and p.get('image') else p['color'],outline=color,width=lw,dash=(3,3) if p.get('image') and self.show_images.get() else (),tags=tag)
            x,y=self.xy(a);rr=r*self.scale
            if p['category'] in ['Accent','Cactus'] and not (self.show_images.get() and p.get('image')):
                for k in range(8):
                    an=k*math.pi/4;c.create_line(x,y,x+rr*.85*math.sin(an),y+rr*.85*math.cos(an),fill='#415c40',tags=tag)
            elif not (self.show_images.get() and p.get('image')):self.oval(c,a,r*.7,outline='#d0dcaa',dash=(2,3),tags=tag)
            if self.show_images.get() and p.get('image'):
                # Cover decorative spokes with artwork, while retaining the mature-size circle.
                if ImageTk is not None and any(o.get(k) for k in ('rotation','flip_horizontal','flip_vertical')):
                    bitmap = transformed_plant(o, max(1,min(2048,round(2*r*self.scale))))
                    photo = ImageTk.PhotoImage(bitmap,master=self)
                else:
                    photo=self.plant_image(p,2*r*self.scale)
                if photo:self.drawn_images.append(photo);c.create_image(x,y,image=photo,tags=tag)
        elif t == 'Measure' and o.get('dimension'):
            for start, end in precision_tools.dimension_lines(a, b, 5 / self.scale):
                c.create_line(*self.xy(start), *self.xy(end), fill=color, width=2, tags=tag)
        elif t in ['Path','Measure']:
            c.create_line(*self.xy(a),*self.xy(b),fill='#c1b397' if t=='Path' else color,width=max(2,o.get('width',4)*self.scale) if t=='Path' else 2,tags=tag)
        elif t in ('Structure','Image'):
            footprint = [v for point in plan_images.corners(o) for v in self.xy(point)]
            if o.get('image') and ImageTk is not None:
                center = self.xy(((a[0]+b[0])/2,(a[1]+b[1])/2))
                dims = plan_images.geometry(o)[2:]
                if max(dims)*self.scale <= 2048:
                    picture = plan_images.canvas_bitmap(o['image'],*dims,self.scale,
                        o.get('rotation',0),o.get('opacity',100),
                        o.get('flip_horizontal',False),o.get('flip_vertical',False))
                    position, anchor = center, 'center'
                else:
                    picture,position = plan_images.viewport_bitmap(
                        o,self.scale,center,(c.winfo_width(),c.winfo_height()))
                    anchor = 'nw'
                if picture is not None:
                    photo = ImageTk.PhotoImage(picture,master=self)
                    self.drawn_images.append(photo)
                    c.create_image(*position,image=photo,anchor=anchor,tags=tag)
                if i == self.selected:
                    c.create_polygon(*footprint,fill='',outline=color,width=lw,tags=tag)
            else:
                c.create_polygon(*footprint,fill=o.get('structure',{}).get('color',''),
                                 outline=color,width=lw,tags=tag)
        elif t=='Label':pass
        else:
            coords=[v for point in plan_images.outline(o) for v in self.xy(point)]
            c.create_polygon(*coords,fill={'Bed':'#dfc99b','Building':'#b9aaa0','Boulder':'#a29a89',
                             'Irrigation':''}[t],outline='#5e9baf' if t=='Irrigation' else color,
                             width=lw,dash=(5,3) if t=='Irrigation' else (),tags=tag)
        if self.labels.get() or t in ['Label','Measure']:
            text=o.get('label',t)
            if t=='Measure':
                text = precision_tools.distance_label(a, b) if o.get('dimension') else f'{math.dist(a,b):.1f} ft'
            if t=='Irrigation':text+=' • zone '+o.get('zone','A')
            p=a if t in ['Plant','Label'] else [(a[0]+b[0])/2,(a[1]+b[1])/2]
            x, y = self.xy(p)
            below = t == 'Plant'
            if below:
                y += rr + 4
            if t=='Label' and ImageTk is not None and any(o.get(k) for k in ('rotation','flip_horizontal','flip_vertical')):
                try:
                    font = ImageFont.truetype('DejaVuSans.ttf',12)
                except OSError:
                    font = ImageFont.load_default()
                picture = transformed_label(text,font,self.palette['fg'],self.palette['bg'],o)
                photo = ImageTk.PhotoImage(picture,master=self)
                self.drawn_images.append(photo)
                c.create_image(x,y,image=photo,tags=tag)
                return
            item = c.create_text(x, y, anchor='n' if below else 'center',
                                 text=text, fill=self.palette['fg'], font=('',9), tags=tag,
                                 angle=-o.get('rotation',0) if t=='Label' else 0)
            if self.dark.get() or (t=='Measure' and o.get('dimension')):
                box=c.bbox(item)
                if box:
                    backdrop=c.create_rectangle(box[0]-2,box[1]-1,box[2]+2,box[3]+1,fill=self.palette['bg'],outline='',tags=tag);c.tag_lower(backdrop,item)
    def draw_sun(self):
        if not hasattr(self,'sun_canvas'):return
        c=self.sun_canvas;c.delete('all');w=max(400,c.winfo_width());x0=45;y0=130;pw=w-80;ph=100
        c.create_text(8,8,anchor='nw',text='Seasonal elevation versus local time • sun below horizon omitted • geometric approximation',fill=self.palette['fg'])
        for el in [0,30,60,90]:
            y=y0-el/90*ph;c.create_line(x0,y,w-25,y,fill=self.palette['grid']);c.create_text(x0-5,y,text=str(el)+'°',anchor='e',fill=self.palette['fg'])
        for hour in [0,6,12,18,24]:
            x=x0+hour/24*pw;c.create_text(x,y0+13,text=str(hour),fill=self.palette['fg']);c.create_line(x,y0,x,y0-ph,fill=self.palette['grid'])
        try:year=dt.date.fromisoformat(self.date.get()).year
        except ValueError:return
        for md,col in [('03-20','#6f9b55'),('06-21','#d59a28'),('09-22','#b77951'),('12-21','#668cb2')]:
            pts=[]
            for k in range(97):
                hour=k/4;el,_=solar(dt.date.fromisoformat(f'{year}-{md}'),hour,self.project['latitude'],self.project['longitude'],self.project['utc'])
                if el>=0:pts.extend([x0+hour/24*pw,y0-el/90*ph])
                elif len(pts)>=4:c.create_line(*pts,fill=col,width=2);pts=[]
            if len(pts)>=4:c.create_line(*pts,fill=col,width=2)
        try:
            el,az=self.get_sun();x=x0+self.hour.get()/24*pw;c.create_line(x,y0,x,y0-ph,fill='#8c6352',dash=(3,3))
            if el>=0:y=y0-el/90*ph;c.create_oval(x-4,y-4,x+4,y+4,fill='#efac30',outline='')
        except (ValueError,tk.TclError):pass
        c.create_text(w-25,28,anchor='ne',text='Spring green • Summer gold • Autumn rust • Winter blue',fill=self.palette['fg'])
    def season(self,md):
        try:year=dt.date.fromisoformat(self.date.get()).year
        except ValueError:year=dt.date.today().year
        self.date.set(f'{year}-{md}');self.redraw()
    def form(self, title, fields, on_save, *, batch=None, plan_art=False):
        win=tk.Toplevel(self);win.title(title);win.transient(self);entries={}
        for i,(key,value) in enumerate(fields.items()):
            ttk.Label(win,text=key).grid(row=i,column=0,sticky='w',padx=8,pady=3);v=tk.StringVar(value=str(value));entries[key]=v
            if key in ('image', 'side_image'):
                if key == 'side_image':
                    win.grid_slaves(row=i, column=0)[0].configure(text='Side image (3D)')
                elif 'side_image' in fields:
                    win.grid_slaves(row=i, column=0)[0].configure(text='Top-down image (plan)')
                row=ttk.Frame(win);row.grid(row=i,column=1,padx=8,pady=3,sticky='ew')
                choices=['Keep current image','No image']+sorted(str(a.relative_to(ASSET_DIR.parent)) for folder in [ASSET_DIR,MATERIAL_DIR] for a in folder.glob('*.png'))
                choice=ttk.Combobox(row,values=choices,state='readonly',width=34);choice.set(choices[0]);choice.pack(side='left')
                def choose(event=None,box=choice,var=v,current=str(value)):
                    name=box.get()
                    if name=='No image':var.set('')
                    elif name=='Keep current image':var.set(current)
                    else:var.set(plan_images.read_artwork(ASSET_DIR.parent/name) if plan_art else image_data(ASSET_DIR.parent/name))
                choice.bind('<<ComboboxSelected>>',choose)
                def browse(var=v,box=choice):
                    path=filedialog.askopenfilename(parent=win,filetypes=[('Image','*.png *.jpg *.jpeg *.webp')])
                    if path:
                        try:
                            data=plan_images.read_artwork(path) if plan_art else import_image_bytes(Path(path).read_bytes());tk.PhotoImage(data=data,master=self);var.set(data);box.set(Path(path).name)
                        except (OSError,ValueError,tk.TclError) as ex:messagebox.showerror('Image failed',str(ex),parent=win)
                ttk.Button(row,text='Browse image…',command=browse).pack(side='left',padx=4)
                def open_gallery(var=v,box=choice):
                    def use_image(data,name):
                        var.set(data)
                        box.set(name)
                    self.asset_gallery(use_image)
                ttk.Button(row,text='Gallery…',command=open_gallery).pack(side='left',padx=4)
            elif key=='category':
                ttk.Combobox(win,textvariable=v,values=CATEGORIES,state='readonly',width=24).grid(row=i,column=1,sticky='w',padx=8,pady=3)
            else:ttk.Entry(win,textvariable=v,width=65).grid(row=i,column=1,padx=8,pady=3)
        def save():
            try:on_save({k:v.get() for k,v in entries.items()})
            except (ValueError,KeyError,TypeError) as ex:messagebox.showerror('Check values',str(ex),parent=win);return
            win.destroy();self.redraw()
        buttons = ttk.Frame(win)
        buttons.grid(row=len(fields), column=1, pady=10)
        self.button(buttons, 'Apply', save)
        if batch is not None:
            def add_batch():
                ground, category = batch
                if self.import_assets(ground, parent=win, category=category):
                    win.destroy()
            self.button(buttons, 'Add multiple pictures…', add_batch)
        self.theme_widgets(win)
    def settings(self):
        keys=['title','width','depth','latitude','longitude','utc','north','notes']
        def apply(v):
            d=copy.deepcopy(self.project);d.update(v);check_project(d);self.snapshot();self.project=d;self.fit()
        self.form('Site • feet • longitude west negative • north = clockwise bearing of plan-up', {k:self.project[k] for k in keys},apply)
    def details(self):
        if self.selected is None:return
        index=self.selected;o=self.project['objects'][index];p=o['points'];fields=dict(label=o.get('label',''),x=p[0][0],y=p[0][1],end_x=p[1][0],end_y=p[1][1],zone=o.get('zone','A'))
        if o['kind']=='Plant':fields.update(spread_ft=o['plant']['spread_ft'],height_ft=o['plant']['height_ft'],image=o['plant'].get('image',''))
        if o['kind']=='Structure':
            fields.update({key:o['structure'][key] for key in ('type','height_ft','color','notes')})
        plan_art = o['kind'] in ('Structure','Image')
        if plan_art:
            del fields['zone']
            fields['rotation (clockwise degrees)'] = o.get('rotation',0)
            fields['opacity (%)'] = o.get('opacity',100)
            fields['image'] = o.get('image','')
        if o['kind']=='Building':fields['height']=o.get('height',10)
        if o['kind']=='Path':fields['width']=o.get('width',4)
        if o['kind']=='Ground':fields.update(finish_in=o.get('finish_in',2),base_in=o.get('base_in',0),subgrade=o.get('subgrade',''),edging=o.get('edging',''),drainage=o.get('drainage',''),image=o['material'].get('image',''))
        if o['kind']=='Plant':
            fields['side_image'] = o['plant'].get('side_image', '')
        freeform=o['kind']=='Ground' and o.get('shape') in ('Polygon','Freehand')
        if freeform:
            for key in ('x','y','end_x','end_y'):
                del fields[key]
            fields['vertices (x,y pairs)']=' '.join(f'{x:.5f},{y:.5f}' for x,y in p)
        if o['kind']=='Ground' and o.get('shape')=='Circle':
            fields['radius_ft']=math.dist(*p)
            del fields['end_x'],fields['end_y']
        def apply(v):
            obj=copy.deepcopy(o)
            if freeform:
                obj['points']=[pair.split(',') for pair in v['vertices (x,y pairs)'].split()]
            elif 'radius_ft' in v:
                x,y,r=float(v['x']),float(v['y']),float(v['radius_ft'])
                if not math.isfinite(r) or r<=0:raise ValueError('Radius must be positive.')
                obj['points']=[[x,y],[x+r,y]]
            else:
                obj['points']=[[float(v['x']),float(v['y'])],[float(v['end_x']),float(v['end_y'])]]
            obj['label']=v['label']
            if 'zone' in v:obj['zone']=v['zone']
            if plan_art:
                obj.update(image=v['image'],rotation=v['rotation (clockwise degrees)'],opacity=v['opacity (%)'])
            if obj['kind']=='Plant':obj['plant'].update({k:float(v[k]) for k in ['spread_ft','height_ft']});obj['plant'].update(image=v['image'], side_image=v['side_image']);obj['plant']=validate_plant(obj['plant'])
            if obj['kind']=='Ground':
                for k in ['finish_in','base_in']:obj[k]=float(v[k])
                for k in ['subgrade','edging','drainage']:obj[k]=v[k]
                obj['material']['image']=v['image']
            if obj['kind']=='Structure':
                obj['structure'].update({key:v[key] for key in ('type','height_ft','color','notes')})
            for k in ['height','width']:
                if k in v:obj[k]=float(v[k])
            d=copy.deepcopy(self.project);d['objects'][index]=obj;check_project(d);self.snapshot();self.project=d
        self.form('Object details • coordinates and dimensions in feet',fields,apply,plan_art=plan_art)
    def apply_catalog_side_image(self):
        plant = self.chosen()
        if not plant or not plant.get('side_image'):
            messagebox.showinfo('Side image', 'Select a catalog plant with a side image.', parent=self)
            return
        identity = lambda data: (data['name'].strip().casefold(), data.get('botanical', '').strip().casefold())
        key = identity(plant)
        matches = [obj['plant'] for obj in self.project['objects'] if obj['kind'] == 'Plant'
                   and identity(obj['plant']) == key
                   and obj['plant'].get('side_image') != plant['side_image']]
        if not matches:
            messagebox.showinfo('Side image', 'No matching placed plants need this image.', parent=self)
            return
        if messagebox.askyesno('Side image',
                               f'Apply this side image to {len(matches)} matching placed plant(s)?',
                               parent=self):
            self.snapshot()
            for placed in matches:
                placed['side_image'] = plant['side_image']
            self.status.set(f'Updated side artwork on {len(matches)} placed plant(s).')
            self.redraw()

    def select_catalog_plant(self, plant):
        self.library_tabs.select(0)
        self.category.set('All')
        self.search.set('')
        self.refresh_catalog()
        index=next(i for i,record in enumerate(self.filtered) if record is plant)
        self.plants.selection_set(index)
        self.plants.see(index)
        self.choose_plant()
        self.status.set(f"Click the plan to place {plant['name']}.")

    def copy_selected_plant(self):
        plant=self.chosen()
        if plant:
            self.plant_editor(False,source=plant)
        else:
            messagebox.showinfo('Copy plant','Select a plant in the library first.',parent=self)

    @staticmethod
    def plant_template(category, name, image=''):
        spread, height = {'Tree': (20, 20), 'Cactus': (4, 6), 'Shrub': (5, 5),
                          'Accent': (4, 4), 'Groundcover': (3, 1)}[category]
        return dict(zip(BASE_FIELDS, [name, '', category, spread, height, 'Verify', 'Verify',
                                 '#88aa66', 'Verify species and mature dimensions.', '', image]))

    def plant_editor(self, editing, category='Shrub', source=None, artwork=None, name=None):
        old=self.chosen() if editing else None
        if editing and not old:
            return
        if old:
            fields=old.copy()
        elif source:
            fields=source.copy()
            fields['name']=source['name']+' (variant)'
        else:
            fields = self.plant_template(category, name or f'New {category.lower()}')
        if artwork is not None:
            fields['image']=artwork

        def apply(values):
            reference = old or source or {}
            retained = {key:reference.get(key,'') for key in plant_profiles.FIELDS
                        if values['botanical'].strip().casefold() == reference.get('botanical','').casefold()}
            plant=validate_plant({**retained, **values})
            if any(record is not old and record['name'].casefold()==plant['name'].casefold()
                   for record in self.catalog):
                raise ValueError('Choose a unique name for this plant or artwork variant.')
            if old:
                index=next(i for i,record in enumerate(self.catalog) if record is old)
                self.catalog[index]=plant
            else:
                self.catalog.append(plant)
            self.dirty=True
            self.select_catalog_plant(plant)

        title='Edit plant' if editing else 'Copy plant as a variant' if source else f"Add {fields['category'].lower()}"
        fields = {key:value for key,value in fields.items() if key not in plant_profiles.FIELDS}
        fields.setdefault('side_image', '')
        self.form(title, fields, apply, batch=None if editing or source else (False, category))

    def import_catalog(self):
        path=filedialog.askopenfilename(filetypes=[('Plant database','*.csv')])
        if not path:return
        try:
            with open(path,encoding='utf-8-sig',newline='') as f:rows=[validate_plant(p) for p in csv.DictReader(f)]
            names={p['name'].casefold() for p in rows}
            if len(names)!=len(rows):raise ValueError('Duplicate plant names in import.')
            self.catalog=[p for p in self.catalog if p['name'].casefold() not in names]+rows;self.dirty=True;self.refresh_catalog();self.status.set(f'Imported {len(rows)} plants; matching names replaced. Save design or export database to retain edits.')
        except (OSError,ValueError) as ex:messagebox.showerror('Import failed',str(ex))
    def export_catalog(self):
        path=filedialog.asksaveasfilename(defaultextension='.csv',initialfile='desert_plants.csv')
        if path:self.write_csv(path,FIELDS,self.catalog)
    def write_csv(self,path,fields,rows):
        try:
            with open(path,'w',encoding='utf-8',newline='') as f:w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows(rows)
            self.status.set('Exported '+str(path))
        except OSError as ex:messagebox.showerror('Export failed',str(ex))
    def guard(self):
        if not self.dirty:return True
        answer=messagebox.askyesnocancel('Unsaved design','Save your design and plant database before continuing?')
        return False if answer is None else self.save() if answer else True
    def new(self):
        self.cancel()
        if self.guard():self.project=new_project();self.filename=None;self.selected=None;self.history=[];self.future=[];self.dirty=False;self.fit()
    def open(self):
        if not self.guard():return
        path=filedialog.askopenfilename(initialdir=str(PROJECTS),filetypes=[('Landscape design','*.json')])
        if not path:return
        try:
            d=json.loads(Path(path).read_text());proj=check_project(d['project']);cat=[validate_plant(p) for p in d['catalog']];materials=[validate_material(m) for m in d.get('materials',starter_materials())]
            self.cancel();self.project=proj;self.catalog=cat;self.materials=materials;self.refresh_materials();self.filename=path;self.dirty=False;self.selected=None;self.history=[];self.future=[];self.refresh_catalog();self.fit()
        except (OSError,ValueError,KeyError,TypeError) as ex:messagebox.showerror('Open failed',str(ex))
    def save(self,as_new=False):
        path=self.filename if not as_new else None
        if not path:path=filedialog.asksaveasfilename(initialdir=str(PROJECTS),defaultextension='.json',initialfile='desert_garden.json')
        if not path:return False
        try:
            target=Path(path);temp=target.with_suffix(target.suffix+'.tmp');temp.write_text(json.dumps(dict(project=self.project,catalog=self.catalog,materials=self.materials),indent=2),encoding='utf-8');temp.replace(target)
            self.filename=path;self.dirty=False;self.status.set('Saved '+path);return True
        except OSError as ex:messagebox.showerror('Save failed',str(ex));return False
    def close(self):
        if self.guard():self.destroy()
    def schedule(self):
        path=filedialog.asksaveasfilename(defaultextension='.csv',initialfile='plant_schedule.csv')
        if not path:return
        groups={}
        for o in self.project['objects']:
            if o['kind']=='Plant':
                p=o['plant'];key=(p['name'],p['botanical'],o.get('zone','A'),p['spread_ft'],p['height_ft'],p['water']);groups[key]=groups.get(key,0)+1
        fields=['name','botanical','zone','spread_ft','height_ft','water','quantity'];self.write_csv(path,fields,[dict(zip(fields,list(k)+[v])) for k,v in groups.items()])
    def review(self):
        plants=[o for o in self.project['objects'] if o['kind']=='Plant'];warnings=[]
        for i,o in enumerate(plants):
            x,y=o['points'][0];r=float(o['plant']['spread_ft'])/2
            if x-r<0 or y-r<0 or x+r>self.project['width'] or y+r>self.project['depth']:warnings.append(o['label']+': mature spread extends beyond site.')
            for b in plants[i+1:]:
                if math.dist(o['points'][0],b['points'][0])<r+float(b['plant']['spread_ft'])/2:warnings.append(o['label']+' / '+b['label']+': mature spread overlaps (may be intentional).')
        text=f'{len(plants)} plants • {len(set(p["plant"]["name"] for p in plants))} species\n\n'+'\n'.join(warnings[:60])
        grounds=[o for o in self.project['objects'] if o['kind']=='Ground']
        text+='\n\nGROUND LAYERS\n'+''.join(f"{o.get('label','Ground')}: {ground_quantities(o)['area_sqft']:.1f} sq ft; finish {o['finish_in']} in; base {o['base_in']} in.\n" for o in grounds)
        text+='Ground areas can overlap; quantities count each separately. Texture choice does not verify structural stability. Record subgrade, edging and drainage in Object details.\n'
        text+='\n\nSTUDENT DESIGN DISCUSSION\n• Explain plant choice and mature spacing.\n• Compare summer afternoon and winter sun.\n• Group plants by water needs; assign each plant a zone in Object details.\n• Identify pedestrian clearances, spines, visibility and access.\n• Sketch rainwater flow and infiltration areas; verify grading separately.\n• Document existing plants, proposed removals and establishment irrigation.\n\nThis is a concept planner. Overlap is informational. Irrigation rectangles do not automatically assign plants to zones. Verify dimensions and plant data with the instructor. Shading is illustrative; no terrain, canopy porosity or seasonal leaf model.'
        win=tk.Toplevel(self);win.title('Student design review');t=tk.Text(win,wrap='word',width=95,height=32);t.pack(fill='both',expand=True);t.insert('1.0',text);t.config(state='disabled');self.theme_widgets(win)
    def visible_plan(self):
        return {**self.project, 'objects':[obj for obj in self.project['objects']
                if plan_images.is_visible(obj) and
                (self.structures_visible.get() or obj['kind']!='Structure')]}

    def export_png(self):
        if Image is None:
            messagebox.showinfo('PNG export needs Pillow',
                                'Install Pillow for the Python that runs this app. On MX Linux, use python3-pil.')
            return
        edge = simpledialog.askinteger('PNG resolution', 'Pixels along the longest site edge',
                                       parent=self, initialvalue=2000, minvalue=400, maxvalue=5000)
        if edge is None:
            return
        path = filedialog.asksaveasfilename(parent=self, defaultextension='.png',
                                           initialfile='landscape_plan.png', filetypes=[('PNG image','*.png')])
        if not path:
            return
        try:
            render_plan_png(self.visible_plan(),edge,self.show_images.get(),self.labels.get()).save(path,format='PNG')
            self.status.set('Exported full-site PNG.')
        except (OSError,ValueError) as ex:
            messagebox.showerror('PNG export failed',str(ex))

    def export_svg(self):
        path=filedialog.asksaveasfilename(defaultextension='.svg',initialfile='landscape_plan.svg')
        if not path:return
        esc=lambda s:html.escape(str(s),quote=True);w=self.project['width'];d=self.project['depth'];out=[f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="-5 -8 {w+10} {d+20}">',f'<rect x="0" y="0" width="{w}" height="{d}" fill="#f8f3e5" stroke="#776b50" stroke-width=".2"/>',f'<text x="0" y="-3" font-size="2.5">{esc(self.project["title"])} — feet</text>']
        for index,o in enumerate(self.project['objects']):
            if o['kind']!='Ground':continue
            m=o['material'];fill=esc(m['color'])
            if m.get('image'):
                out.append(f'<defs><pattern id="ground{index}" patternUnits="userSpaceOnUse" width="6" height="6"><image width="6" height="6" preserveAspectRatio="none" href="data:image/png;base64,{esc(m["image"])}"/></pattern></defs>');fill=f'url(#ground{index})'
            shape=o.get('shape','Rectangle')
            if shape=='Circle':
                (x,y),edge=o['points']
                element=f'<circle cx="{x}" cy="{y}" r="{math.dist((x,y),edge)}"'
            else:
                points=' '.join(f'{x},{y}' for x,y in object_ground_outline(o))
                element=f'<polygon points="{points}"'
            out.append(element+f' fill="{fill}" stroke="#668778" stroke-width=".2"/>')
            if self.labels.get():
                xs, ys = zip(*object_ground_outline(o))
                out.append(f'<text x="{(min(xs)+max(xs))/2}" y="{max(ys)+1.7}" text-anchor="middle" '
                           f'font-size="1.5" fill="#243d30">{esc(o.get("label", m["name"]))}</text>')
        for o in sorted(self.visible_plan()['objects'], key=plan_images.stack_key):
            if o['kind']=='Ground':continue
            (x,y),(u,v)=o['points'];k=o['kind'];label=o.get('label',k)
            if k=='Plant':out.append(f'<circle cx="{x}" cy="{y}" r="{float(o["plant"]["spread_ft"])/2}" fill="{esc(o["plant"]["color"])}" stroke="#415940" stroke-width=".2"/>')
            elif k == 'Measure' and o.get('dimension'):
                for (ax, ay), (bx, by) in precision_tools.dimension_lines((x,y), (u,v), .35):
                    out.append(f'<line x1="{ax}" y1="{ay}" x2="{bx}" y2="{by}" stroke="#36474d" stroke-width=".15"/>')
                cx, cy = precision_tools.midpoint((x,y), (u,v))
                text = precision_tools.distance_label((x,y), (u,v))
                out.append(f'<text x="{cx}" y="{cy}" dominant-baseline="central" text-anchor="middle" '
                           f'font-size="1.5" fill="#243d30" stroke="#f8f3e5" stroke-width=".3" paint-order="stroke">{text}</text>')
                continue
            elif k in ['Path','Measure']:out.append(f'<line x1="{x}" y1="{y}" x2="{u}" y2="{v}" stroke="#b7a78a" stroke-width="{o.get("width",4) if k=="Path" else .2}"/>');label=f'{math.dist((x,y),(u,v)):.1f} ft' if k=='Measure' else label
            elif k in ('Structure','Image'):
                left,top,width,height = plan_images.geometry(o)
                transform = plan_images.svg_transform(o,left+width/2,top+height/2)
                geometry = f'x="{left}" y="{top}" width="{width}" height="{height}" transform="{transform}"'
                if o.get('image'):
                    opacity = o.get('opacity',100)/100
                    out.append(f'<image {geometry} preserveAspectRatio="none" opacity="{opacity}" href="data:image/png;base64,{esc(o["image"])}"/>')
                elif k == 'Structure':
                    out.append(f'<rect {geometry} fill="{esc(o["structure"]["color"])}" stroke="#668778" stroke-width=".2"/>')
            elif k!='Label':
                points=' '.join(f'{a},{b}' for a,b in plan_images.outline(o))
                fill=dict(Bed='#dfc99b',Building='#b9aaa0',Boulder='#a29a89',Irrigation='none')[k]
                out.append(f'<polygon points="{points}" fill="{fill}" stroke="#668778" stroke-width=".2"/>')
            if k=='Plant' and self.show_images.get() and o['plant'].get('image'):
                diameter=float(o['plant']['spread_ft']);r=diameter/2
                out.append(f'<image x="{x-r}" y="{y-r}" width="{diameter}" height="{diameter}" preserveAspectRatio="xMidYMid meet" transform="{plan_images.svg_transform(o,x,y)}" href="data:image/png;base64,{esc(o["plant"]["image"])}"/>')
            if self.labels.get() or k in ('Label', 'Measure'):
                if k == 'Plant':
                    y += float(o['plant']['spread_ft']) / 2 + 1.7
                anchor = 'middle' if k in ('Plant','Label') else 'start'
                transform = plan_images.svg_transform(o,x,y) if k=='Label' else ''
                out.append(f'<text x="{x}" y="{y}" transform="{transform}" text-anchor="{anchor}" font-size="1.5" fill="#243d30">{esc(label)}</text>')
        a=math.radians(-self.project['north']);out.append(f'<text x="0" y="{d+4}" font-size="1.6">Plan-up bearing: {self.project["north"]}° clockwise from true north • concept plan • mature plant spread</text>');out.append('</svg>')
        try:Path(path).write_text('\n'.join(out),encoding='utf-8');self.status.set('Exported SVG (plan only, without sun/shadow overlay). Open in browser or Inkscape to print.')
        except OSError as ex:messagebox.showerror('Export failed',str(ex))

def convex_hull(points):
    pts=sorted(set(points))
    def cross(o,a,b):return (a[0]-o[0])*(b[1]-o[1])-(a[1]-o[1])*(b[0]-o[0])
    lower=[];upper=[]
    for p in pts:
        while len(lower)>=2 and cross(lower[-2],lower[-1],p)<=0:lower.pop()
        lower.append(p)
    for p in reversed(pts):
        while len(upper)>=2 and cross(upper[-2],upper[-1],p)<=0:upper.pop()
        upper.append(p)
    return lower[:-1]+upper[:-1]

# Landscape estimate tools
import studio_estimate


class StudioWithEstimates(Studio):
    def build(self):
        super().build()
        studio_estimate.setup(self, ground_quantities)


Studio = StudioWithEstimates


if __name__=='__main__':Studio().mainloop()
