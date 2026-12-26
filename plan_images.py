"""Geometry and layer controls for embedded plan artwork."""
import base64
import io
import math
import re
from functools import lru_cache

import tkinter as tk
from tkinter import ttk



def geometry(obj):
    (x, y), (u, v) = obj['points']
    return min(x, u), min(y, v), abs(u-x), abs(v-y)


def corners(obj):
    x,y,w,h = geometry(obj)
    cx,cy = x+w/2,y+h/2
    angle = math.radians(obj.get('rotation', 0))
    c,s = math.cos(angle), math.sin(angle)
    return [(cx+dx*c-dy*s,cy+dx*s+dy*c) for dx,dy in
            [(-w/2,-h/2),(w/2,-h/2),(w/2,h/2),(-w/2,h/2)]]


def transform_points(points, center, angle=0, horizontal=False, vertical=False):
    cx,cy = center
    angle = math.radians(angle)
    c,s = math.cos(angle),math.sin(angle)
    result = []
    for x,y in points:
        dx,dy = (cx-x if horizontal else x-cx),(cy-y if vertical else y-cy)
        result.append([cx+dx*c-dy*s,cy+dx*s+dy*c])
    return result


def outline(obj):
    if obj['kind'] != 'Boulder':
        return corners(obj)
    x,y,w,h = geometry(obj)
    center = x+w/2,y+h/2
    points = [(center[0]+w/2*math.cos(i*math.tau/72),
               center[1]+h/2*math.sin(i*math.tau/72)) for i in range(72)]
    return transform_points(points,center,obj.get('rotation',0))


def transform_object(obj, angle=0, horizontal=False, vertical=False):
    points = obj['points']
    explicit_shape = obj['kind'] in ('Path','Measure') or (
        obj['kind']=='Ground' and obj.get('shape') in ('Polygon','Freehand'))
    if explicit_shape:
        xs,ys=zip(*points)
        center=(min(xs)+max(xs))/2,(min(ys)+max(ys))/2
        obj['points']=transform_points(points,center,angle,horizontal,vertical)
    else:
        obj['rotation']=(obj.get('rotation',0)+angle)%360
        if horizontal:
            obj['flip_horizontal']=not obj.get('flip_horizontal',False)
        if vertical:
            obj['flip_vertical']=not obj.get('flip_vertical',False)


def orient_bitmap(image, obj):
    from PIL import Image
    if obj.get('flip_horizontal'):
        image=image.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    if obj.get('flip_vertical'):
        image=image.transpose(Image.Transpose.FLIP_TOP_BOTTOM)
    return image


def svg_transform(obj, cx, cy):
    direction_x = -1 if obj.get('flip_horizontal') else 1
    direction_y = -1 if obj.get('flip_vertical') else 1
    rotation = f"rotate({obj.get('rotation',0)} {cx} {cy})"
    if direction_x == direction_y == 1:
        return rotation
    return f'{rotation} translate({cx} {cy}) scale({direction_x} {direction_y}) translate({-cx} {-cy})'


def contains(obj, point):
    x,y,w,h = geometry(obj)
    dx,dy = point[0]-x-w/2,point[1]-y-h/2
    angle = math.radians(obj.get('rotation', 0))
    c,s = math.cos(angle),math.sin(angle)
    return abs(dx*c+dy*s) <= w/2 and abs(-dx*s+dy*c) <= h/2


def is_visible(obj):
    return obj['kind'] != 'Image' or not obj.get('hidden', False)



def belongs_in_3d(obj):
    """Recognize hardscape images; explicit image-layer choice wins."""
    if obj.get('kind')!='Image' or obj.get('hidden'):
        return False
    if 'include_3d' in obj:
        return bool(obj['include_3d'])
    name=str(obj.get('label','')).casefold()
    return bool(re.search(r'pool|deck|patio|paver|pergola|gazebo|walkway|driveway|hardscape|water.?feature|pond|spa(?:\b|_)', name))

def stack_key(obj):
    if obj['kind'] == 'Structure':
        return 0
    if obj['kind'] == 'Image':
        return 3 if obj.get('above_objects', False) else 1
    return 2


def validate(obj):
    if 'rotation' in obj:
        angle = float(obj['rotation'])
        if not math.isfinite(angle):
            raise ValueError('Rotation must be a finite angle.')
        obj['rotation'] = angle % 360
    for flag in ('flip_horizontal','flip_vertical','include_3d'):
        if flag in obj and not isinstance(obj[flag],bool):
            raise ValueError('Invalid flip setting.')
    if obj['kind'] not in ('Image','Structure'):
        return
    _,_,w,h = geometry(obj)
    angle = float(obj.get('rotation', 0))
    opacity = float(obj.get('opacity', 100))
    if w <= 0 or h <= 0 or not math.isfinite(angle) or not 0 <= opacity <= 100:
        raise ValueError('Artwork needs positive dimensions, a finite angle and opacity from 0 to 100.')
    image = obj.get('image', '')
    if obj['kind'] == 'Image' and not image:
        raise ValueError('Choose an image for this layer.')
    if image and (not isinstance(image, str) or len(image)>5_400_000 or
                  not base64.b64decode(image, validate=True).startswith(b'\x89PNG\r\n\x1a\n')):
        raise ValueError('Invalid embedded PNG artwork.')
    obj.update(rotation=angle % 360, opacity=opacity)


@lru_cache(maxsize=16)
def source_image(data):
    from PIL import Image
    with Image.open(io.BytesIO(base64.b64decode(data))) as source:
        return source.convert('RGBA')


def bitmap(obj, scale, limit):
    from PIL import Image
    _,_,w,h = geometry(obj)
    w,h = max(1,round(w*scale)),max(1,round(h*scale))
    ratio = min(1, limit/max(w,h))
    # Source artwork is normalized to PNG, including any transparent pixels.
    picture = source_image(obj['image']).resize((max(1,round(w*ratio)),max(1,round(h*ratio))),
                                                Image.Resampling.LANCZOS)
    picture = orient_bitmap(picture,obj)
    opacity = obj.get('opacity', 100) / 100
    if opacity != 1:
        picture.putalpha(picture.getchannel('A').point(lambda alpha: round(alpha*opacity)))
    return picture.rotate(-obj.get('rotation',0), Image.Resampling.BICUBIC, expand=True), ratio


class ImageLayers(ttk.Frame):
    def __init__(self, parent, app):
        super().__init__(parent, padding=6)
        self.app = app
        ttk.Button(self,text='Add image…',command=app.add_plan_image).pack(fill='x')
        self.listbox = tk.Listbox(self, width=26, height=9, exportselection=False)
        scroll = ttk.Scrollbar(self, command=self.listbox.yview)
        scroll.pack(side='right', fill='y')
        self.listbox.configure(yscrollcommand=scroll.set)
        self.listbox.pack(fill='both', expand=True, pady=5)
        self.listbox.bind('<<ListboxSelect>>',self.select)
        self.listbox.bind('<Double-1>',lambda event: app.details())
        for label, action in [('Image details…',app.details),
                              ('Rotate 90°',self.rotate),
                              ('Move layer up',lambda: self.move(-1)),
                              ('Move layer down',lambda: self.move(1)),
                              ('Above / below plants',lambda: self.toggle('above_objects')),
                              ('Toggle selected image in 3D',self.toggle_3d),
                              ('Show / hide',lambda: self.toggle('hidden')),
                              ('Lock / unlock',lambda: self.toggle('locked'))]:
            ttk.Button(self,text=label,command=action).pack(fill='x')
        self.indices = []
        self.signature = None

    def refresh(self):
        objects = self.app.project['objects']
        self.indices = sorted((i for i,obj in enumerate(objects) if obj['kind']=='Image'),
                              key=lambda i:(stack_key(objects[i]),i),reverse=True)
        labels = []
        for i in self.indices:
            obj = objects[i]
            flags = (' [hidden]' if obj.get('hidden') else '') + (' [locked]' if obj.get('locked') else '')
            if belongs_in_3d(obj): flags += ' [3D]'
            labels.append(('Top · ' if obj.get('above_objects') else 'Base · ') + obj['label'] + flags)
        if labels != self.signature:
            self.listbox.delete(0,'end')
            for label in labels:
                self.listbox.insert('end',label)
            self.signature = labels
        selected = self.app.selected
        row = self.indices.index(selected) if selected in self.indices else None
        selection = self.listbox.curselection()
        if selection != (() if row is None else (row,)):
            self.listbox.selection_clear(0,'end')
            if row is not None:
                self.listbox.selection_set(row)
                self.listbox.see(row)

    def select(self,event=None):
        rows = self.listbox.curselection()
        if rows:
            self.app.cancel()
            self.app.tool.set('Select')
            self.app.selected = self.indices[rows[0]]
            self.app.redraw()

    def current(self):
        i = self.app.selected
        if i in self.indices:
            return i,self.app.project['objects'][i]
        return None,None

    def rotate(self):
        _,obj = self.current()
        if obj is not None:
            self.app.snapshot()
            obj['rotation'] = (obj.get('rotation',0)+90)%360
            self.app.redraw()

    def toggle(self,key):
        _,obj = self.current()
        if obj is not None:
            self.app.snapshot()
            obj[key] = not obj.get(key,False)
            self.app.redraw()

    def toggle_3d(self):
        _,obj=self.current()
        if obj is not None:
            self.app.snapshot()
            # Evaluate as visible so a hidden image can still be configured.
            obj['include_3d']=not belongs_in_3d({**obj,'hidden':False})
            self.app.redraw()
            self.app.status.set('Image will appear in 3D when visible.' if obj['include_3d'] else 'Image kept as 2D only.')

    def move(self,direction):
        i,obj = self.current()
        if obj is None:
            return
        peers = [j for j in self.indices if stack_key(self.app.project['objects'][j])==stack_key(obj)]
        row = peers.index(i)+direction
        if 0 <= row < len(peers):
            j = peers[row]
            self.app.snapshot()
            objects = self.app.project['objects']
            objects[i],objects[j] = objects[j],objects[i]
            self.app.selected = j
            self.app.redraw()


def read_artwork(path):
    try:
        from PIL import Image, ImageOps
    except ImportError as error:
        raise ValueError('Install Pillow to use plan images.') from error
    with Image.open(path) as source:
        if max(source.size)>4096:
            raise ValueError('Artwork dimensions must be at most 4096 pixels per side.')
        image = ImageOps.exif_transpose(source).convert('RGBA')
        image.thumbnail((1600,1600),Image.Resampling.LANCZOS)
        output = io.BytesIO()
        image.save(output,format='PNG')
        if output.tell()>4_000_000:
            raise ValueError('Artwork exceeds 4 MB after conversion. Resize it or use a simpler image.')
    return base64.b64encode(output.getvalue()).decode('ascii')


@lru_cache(maxsize=16)
def canvas_bitmap(image,w,h,scale,rotation,opacity,flip_horizontal=False,flip_vertical=False):
    return bitmap(dict(image=image,points=[[0,0],[w,h]],rotation=rotation,opacity=opacity,
                       flip_horizontal=flip_horizontal,flip_vertical=flip_vertical),scale,2048)[0]


def viewport_bitmap(obj, scale, center, viewport):
    """Render the visible crop of a large overlay without shrinking its footprint."""
    from PIL import Image
    _,_,w,h = geometry(obj)
    w,h = w*scale,h*scale
    cx,cy = center
    angle = math.radians(obj.get('rotation',0))
    c,s = math.cos(angle),math.sin(angle)
    rx,ry = (abs(c)*w+abs(s)*h)/2,(abs(s)*w+abs(c)*h)/2
    left,top = max(0,math.floor(cx-rx)),max(0,math.floor(cy-ry))
    right,bottom = min(viewport[0],math.ceil(cx+rx)),min(viewport[1],math.ceil(cy+ry))
    if right<=left or bottom<=top:
        return None,(left,top)
    source = orient_bitmap(source_image(obj['image']),obj)
    sx,sy = source.width/w,source.height/h
    dx,dy = left-cx,top-cy
    matrix = (c*sx,s*sx,(dx*c+dy*s)*sx+source.width/2,
              -s*sy,c*sy,(-dx*s+dy*c)*sy+source.height/2)
    picture = source.transform((right-left,bottom-top),Image.Transform.AFFINE,matrix,
                               resample=Image.Resampling.BICUBIC)
    opacity = obj.get('opacity',100)/100
    if opacity != 1:
        picture.putalpha(picture.getchannel('A').point(lambda alpha: round(alpha*opacity)))
    return picture,(left,top)
