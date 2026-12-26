"""Rotatable concept preview using a flat site and mature plant envelopes."""
import math
from plan_images import corners
import tkinter as tk
from tkinter import ttk


def projection(x, y, z, heading, elevation):
    across = x * math.cos(heading) - y * math.sin(heading)
    along = x * math.sin(heading) + y * math.cos(heading)
    return across, along * math.sin(elevation) - z * math.cos(elevation), along


def preview_window(app, ground_outline, object_ground_outline):
    win = tk.Toplevel(app)
    win.title('3D landscape preview')
    win.transient(app)
    win.geometry('900x620')
    controls = ttk.Frame(win, padding=8)
    controls.pack(fill='x')
    heading = tk.DoubleVar(win, 35)
    elevation = tk.DoubleVar(win, 35)
    artwork = tk.BooleanVar(win, False)
    canvas = tk.Canvas(win, background='#e4edf0', highlightthickness=0)
    canvas.pack(fill='both', expand=True)
    photos = []

    def draw(event=None):
        canvas.delete('all')
        photos.clear()
        project = app.visible_plan()
        width, depth = project['width'], project['depth']
        angle = math.radians(heading.get())
        tilt = math.radians(elevation.get())
        corners = [(0, 0), (width, 0), (width, depth), (0, depth)]
        elements = [obj for obj in project['objects'] if obj['kind'] in ('Plant', 'Building', 'Structure')]
        max_height = max((obj['plant']['height_ft'] if obj['kind'] == 'Plant' else float(obj['structure']['height_ft'] if obj['kind'] == 'Structure' else obj.get('height', 10))
                          for obj in elements), default=0)
        vertices = [corner for obj in project['objects'] for corner in obj['points']]
        for obj in elements:
            if obj['kind'] == 'Plant':
                x, y = obj['points'][0]
                radius = obj['plant']['spread_ft'] / 2
                vertices.extend([(x-radius, y-radius), (x+radius, y-radius),
                                 (x+radius, y+radius), (x-radius, y+radius)])
        bounds = [projection(x, y, z, angle, tilt) for x, y in corners + vertices for z in (0, max_height)]
        u0, u1 = min(p[0] for p in bounds), max(p[0] for p in bounds)
        v0, v1 = min(p[1] for p in bounds), max(p[1] for p in bounds)
        w, h = canvas.winfo_width(), canvas.winfo_height()
        scale = min(max(1, w-64)/max(1, u1-u0), max(1, h-64)/max(1, v1-v0))

        def screen(x, y, z=0):
            u, v, _ = projection(x, y, z, angle, tilt)
            return w/2+(u-(u0+u1)/2)*scale, h/2+(v-(v0+v1)/2)*scale

        def polygon(vertices, color, outline='', z=0):
            points = [coord for x, y in vertices for coord in screen(x, y, z)]
            canvas.create_polygon(points, fill=color, outline=outline)

        polygon(corners, '#e0c994', '#8b7656')
        for kind in ('Ground', 'Bed', 'Path'):
            for obj in project['objects']:
                if obj['kind'] != kind:
                    continue
                if kind == 'Path':
                    points = [coord for point in obj['points'] for coord in screen(*point)]
                    canvas.create_line(*points, fill='#b8a185', width=max(1, float(obj.get('width', 4))*scale))
                else:
                    area = object_ground_outline(obj) if kind=='Ground' else corners(obj)
                    color = obj['material']['color'] if kind == 'Ground' else '#b99a70'
                    polygon(area, color, '#9f8763')

        def depth_key(obj):
            return sum(projection(*point, 0, angle, tilt)[2] for point in obj['points']) / len(obj['points'])

        for obj in sorted(elements, key=depth_key):
            x, y = obj['points'][0]
            if obj['kind'] in ('Building', 'Structure'):
                height = float(obj['structure']['height_ft'] if obj['kind'] == 'Structure' else obj.get('height', 10))
                base = corners(obj)
                color = obj.get('structure', {}).get('color', '#c9bbb0')
                if height == 0:
                    polygon(base, color, '#766a5f')
                    continue
                edges = zip(base, base[1:] + base[:1])
                def edge_depth(edge):
                    return sum(projection(*point, 0, angle, tilt)[2] for point in edge)
                for a, b in sorted(edges, key=edge_depth):
                    canvas.create_polygon(*screen(*a), *screen(*b), *screen(*b, height), *screen(*a, height),
                                          fill='#a19589', outline='#766a5f')
                polygon(base, color, '#766a5f', height)
                continue
            plant = obj['plant']
            span, height = plant['spread_ft'], plant['height_ft']
            px, floor = screen(x, y)
            _, top = screen(x, y, height)
            side_image = plant.get('side_image')
            if side_image and not obj.get('model_3d'):
                photo = app.plant_image({'image': side_image}, max(1, floor-top))
                if photo:
                    photos.append(photo)
                    canvas.create_image(px, floor, image=photo, anchor='s')
                    continue
            if artwork.get() and plant.get('image'):
                photo = app.plant_image(plant, max(span*scale, floor-top))
                if photo:
                    photos.append(photo)
                    canvas.create_image(px, floor, image=photo, anchor='s')
                    continue
            radius = span*scale/2
            crown_floor = floor - (floor-top)*0.32 if plant['category'] == 'Tree' else floor
            if crown_floor < floor:
                canvas.create_line(px, floor, px, crown_floor, fill='#78604b', width=max(1, radius*0.14))
            canvas.create_oval(px-radius, top, px+radius, max(top+1, crown_floor),
                               fill=plant['color'], outline='#4b6648')

    for title, variable, end, start in [('Rotate', heading, 360, 0), ('Tilt', elevation, 80, 10)]:
        ttk.Label(controls, text=title).pack(side='left', padx=(0, 4))
        ttk.Scale(controls, from_=start, to=end, variable=variable, command=draw, length=140).pack(side='left', padx=(0, 14))
    ttk.Checkbutton(controls, text='Show upright plant artwork', variable=artwork, command=draw).pack(side='left')
    ttk.Button(controls, text='Refresh', command=draw).pack(side='right')
    ttk.Label(win, text='Concept preview on flat ground. Plant shapes use the heights and spreads from the plan.').pack(pady=4)
    canvas.bind('<Configure>', draw)
