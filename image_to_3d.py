"""Build, rotate, and export shallow 3D meshes from individual pictures."""
import base64
from collections import defaultdict
import io
import math
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from landscape_preview import projection

try:
    from PIL import Image, ImageOps
except ImportError:
    Image = None


def build_faces(image, mode, depth):
    """Build outward-facing quads for the top, base, and exposed walls."""
    sample = image.convert('RGBA')
    sample.thumbnail((64, 64), Image.Resampling.LANCZOS)
    width, height = sample.size
    scale = max(width, height)
    pixels = sample.load()
    heights = {}
    for row in range(height):
        for col in range(width):
            r, g, b, alpha = pixels[col, height - row - 1]
            if alpha >= 128:
                brightness = (0.2126*r + 0.7152*g + 0.0722*b) / 255
                heights[col, row] = depth if mode == 'Silhouette' else depth * (0.2 + 0.8*brightness)
    faces = []
    for (col, row), top in heights.items():
        x, y = (col-width/2)/scale, (row-height/2)/scale
        u, v = (col+1-width/2)/scale, (row+1-height/2)/scale
        corners = [(x, y), (u, y), (u, v), (x, v)]
        color = pixels[col, height-row-1][:3]
        faces.append((tuple((a, b, top) for a, b in corners), color))
        faces.append((tuple((a, b, 0) for a, b in reversed(corners)), shade(color, 0.54)))
        neighbors = [(col, row-1), (col+1, row), (col, row+1), (col-1, row)]
        for i, neighbor in enumerate(neighbors):
            bottom = heights.get(neighbor, 0)
            if bottom < top:
                a, b = corners[i]
                c, d = corners[(i+1) % 4]
                faces.append((((a, b, bottom), (c, d, bottom), (c, d, top), (a, b, top)),
                              shade(color, 0.72 if i % 2 else 0.85)))
    return faces


def shade(color, factor):
    return tuple(round(channel*factor) for channel in color)


def export_obj(path, faces):
    """Write OBJ geometry with a companion material file for image colors."""
    materials = {}
    vertices = {}
    grouped_faces = defaultdict(list)
    for corners, color in faces:
        name = materials.setdefault(color, f'color_{len(materials)+1}')
        indices = [vertices.setdefault(point, len(vertices)+1) for point in corners]
        grouped_faces[name].append('f ' + ' '.join(map(str, indices)))
    path = Path(path)
    material_path = path.with_name(path.name + '.mtl')
    with material_path.open('w', encoding='utf-8') as output:
        for (red, green, blue), name in materials.items():
            output.write(f'newmtl {name}\nKd {red/255:.5f} {green/255:.5f} {blue/255:.5f}\n\n')
    with path.open('w', encoding='utf-8') as output:
        output.write(f'# Desert Landscape Studio, Z up\nmtllib {material_path.name}\n')
        for x, y, z in vertices:
            output.write(f'v {x:.8f} {y:.8f} {z:.8f}\n')
        for name, group in grouped_faces.items():
            output.write(f'usemtl {name}\n' + '\n'.join(group) + '\n')


def preview_image_3d(parent, data=None, name=''):
    if Image is None:
        messagebox.showinfo('Image to 3D', 'Install Pillow to use the Image to 3D tool.', parent=parent)
        return

    win = tk.Toplevel(parent)
    win.title('Image to 3D')
    win.transient(parent)
    win.geometry('800x620')
    bar = ttk.Frame(win, padding=8)
    bar.pack(fill='x')
    controls = ttk.Frame(win, padding=(8, 0))
    controls.pack(fill='x')
    canvas = tk.Canvas(win, background='#26323a', highlightthickness=0)
    canvas.pack(fill='both', expand=True)
    status = tk.StringVar(win, 'Open a picture to create a mesh.')
    ttk.Label(win, textvariable=status, padding=8).pack(fill='x')
    mode = tk.StringVar(win, 'Silhouette')
    depth = tk.DoubleVar(win, 0.18)
    heading = tk.DoubleVar(win, 20)
    tilt = tk.DoubleVar(win, 58)
    picture = None
    faces = []
    pending = None

    def draw():
        nonlocal pending
        pending = None
        canvas.delete('all')
        if not faces:
            return
        angle, elevation = map(math.radians, (heading.get(), tilt.get()))
        width, height = canvas.winfo_width(), canvas.winfo_height()
        scale = min(width, height)*0.66
        projected = {}
        visible = []
        for corners, color in faces:
            for point in corners:
                if point not in projected:
                    x, y, along = projection(point[0], point[1], point[2], angle, elevation)
                    camera_depth = along*math.cos(elevation) + point[2]*math.sin(elevation)
                    projected[point] = (width/2+x*scale, height/2+y*scale, camera_depth)
            a, b, c, d = (projected[point] for point in corners)
            area = (b[0]-a[0])*(c[1]-a[1]) - (b[1]-a[1])*(c[0]-a[0])
            if area > 1e-6:
                visible.append((sum(point[2] for point in (a, b, c, d)),
                                [coordinate for point in (a, b, c, d) for coordinate in point[:2]],
                                '#%02x%02x%02x' % color))
        for _, coordinates, color in sorted(visible, key=lambda face: face[0]):
            canvas.create_polygon(*coordinates, fill=color, outline=color)

    def queue_draw(event=None):
        nonlocal pending
        if pending is None:
            pending = win.after_idle(draw)

    def rebuild(*_):
        nonlocal faces
        if picture is None:
            return
        faces = build_faces(picture, mode.get(), depth.get())
        save_button.state(['!disabled'] if faces else ['disabled'])
        status.set(f'{name}  ·  {len(faces):,} faces  ·  Drag to rotate' if faces else
                   'The picture contains no sufficiently opaque pixels.')
        queue_draw()

    def set_picture(source, title):
        nonlocal picture, name
        picture = ImageOps.exif_transpose(source).convert('RGBA')
        picture.thumbnail((256, 256), Image.Resampling.LANCZOS)
        name = title
        mode.set('Silhouette' if picture.getchannel('A').getextrema()[0] < 128 else 'Relief')
        rebuild()

    def open_picture():
        path = filedialog.askopenfilename(parent=win, filetypes=[
            ('Pictures', '*.png *.jpg *.jpeg *.webp *.PNG *.JPG *.JPEG *.WEBP'), ('All files', '*')])
        if path:
            try:
                with Image.open(path) as source:
                    set_picture(source, Path(path).name)
            except (OSError, ValueError, Image.DecompressionBombError) as error:
                messagebox.showerror('Could not open picture', str(error), parent=win)

    def save_mesh():
        path = filedialog.asksaveasfilename(parent=win, defaultextension='.obj',
                                           initialfile=Path(name).stem+'.obj',
                                           filetypes=[('Wavefront OBJ', '*.obj')])
        if path:
            try:
                export_obj(path, faces)
                status.set(f'Saved {Path(path).name} and {Path(path).name}.mtl')
            except OSError as error:
                messagebox.showerror('Could not export 3D model', str(error), parent=win)

    def rotate(event):
        old_x, old_y, old_heading, old_tilt = drag_start
        heading.set((old_heading + event.x-old_x + 180) % 360 - 180)
        tilt.set(max(5, min(85, old_tilt + (event.y-old_y)*0.5)))
        queue_draw()

    def start_drag(event):
        drag_start[:] = [event.x, event.y, heading.get(), tilt.get()]

    ttk.Button(bar, text='Open picture…', command=open_picture).pack(side='left')
    save_button = ttk.Button(bar, text='Export OBJ…', command=save_mesh, state='disabled')
    save_button.pack(side='left', padx=6)
    picker = ttk.Combobox(bar, values=('Silhouette', 'Relief'), textvariable=mode, state='readonly', width=12)
    picker.pack(side='left', padx=6)
    picker.bind('<<ComboboxSelected>>', rebuild)
    for label, variable, low, high, callback in [
        ('Depth', depth, 0.02, 0.55, rebuild),
        ('Rotation', heading, -180, 180, lambda _: queue_draw()),
        ('Tilt', tilt, 5, 85, lambda _: queue_draw()),
    ]:
        ttk.Label(controls, text=label).pack(side='left', padx=(6, 2))
        ttk.Scale(controls, from_=low, to=high, variable=variable, command=callback).pack(side='left', fill='x', expand=True)
    drag_start = []
    canvas.bind('<Configure>', queue_draw)
    canvas.bind('<ButtonPress-1>', start_drag)
    canvas.bind('<B1-Motion>', rotate)
    if data:
        try:
            with Image.open(io.BytesIO(base64.b64decode(data))) as source:
                set_picture(source, name)
        except (OSError, ValueError, Image.DecompressionBombError) as error:
            messagebox.showerror('Could not open picture', str(error), parent=win)
    # A gallery already owns a modal grab. Transfer it while its 3D window is open.
    previous = parent.grab_current()
    if previous:
        win.grab_set()

        def restore_grab(event):
            if event.widget is win and previous.winfo_exists():
                previous.grab_set()
        win.bind('<Destroy>', restore_grab)
    return win
