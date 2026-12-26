"""Display preferences, layout inspection, and landscape calculators."""
import base64
import json
import math
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

PLANS = Path(__file__).resolve().parent / 'plans'
DEFAULTS = {'labels': False, 'grid': True, 'artwork': True, 'shadows': True, 'dark': True}
VIEW_LABELS = {'labels': 'Object labels', 'grid': 'Grid', 'artwork': 'Plant artwork',
               'shadows': 'Approximate shadows', 'dark': 'Dark mode'}


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + '.tmp')
    temporary.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
    temporary.replace(path)


def load_preferences(path):
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def image_size(data):
    if not data:
        return None
    try:
        header = base64.b64decode(data[:32], validate=True)
        if len(header) == 24 and header[:8] == b'\x89PNG\r\n\x1a\n':
            return int.from_bytes(header[16:20], 'big'), int.from_bytes(header[20:24], 'big')
    except ValueError:
        pass
    return None


def size_text(data):
    dimensions = image_size(data)
    return f'{dimensions[0]} × {dimensions[1]} px' if dimensions else '—'


def defaults_window(app):
    win = tk.Toplevel(app)
    win.title('Default display settings')
    win.transient(app)
    frame = ttk.Frame(win, padding=14)
    frame.pack(fill='both', expand=True)
    variables = {key: tk.BooleanVar(win, bool(app.preferences.get(key, value)))
                 for key, value in DEFAULTS.items()}
    for key, var in variables.items():
        ttk.Checkbutton(frame, text=VIEW_LABELS[key], variable=var).pack(anchor='w')

    def apply():
        updated = {**app.preferences, **{key: var.get() for key, var in variables.items()}}
        try:
            write_json(app.preferences_path, updated)
        except OSError as ex:
            messagebox.showerror('Could not save defaults', str(ex), parent=win)
            return
        app.preferences = updated
        for key, var in app.display_options.items():
            var.set(updated[key])
        app.apply_theme()
        win.destroy()

    ttk.Button(frame, text='Save defaults and apply', command=apply).pack(pady=(12, 0))


def layout_window(app):
    win = tk.Toplevel(app)
    win.title('Plant layout and image sizes')
    win.geometry('850x390')
    win.transient(app)
    header = ttk.Label(win, padding=8)
    header.pack(fill='x')
    frame = ttk.Frame(win)
    frame.pack(fill='both', expand=True, padx=8)
    columns = ('plant', 'x', 'y', 'spread', 'height', 'image', 'art')
    table = ttk.Treeview(frame, columns=columns, show='headings', selectmode='browse')
    headings = ('Plant', 'X (ft)', 'Y (ft)', 'Spread (ft)', 'Height (ft)', 'Stored image', 'On plan (ft)')
    for key, title in zip(columns, headings):
        table.heading(key, text=title)
        table.column(key, width=210 if key == 'plant' else 91, minwidth=55)
    scroll = ttk.Scrollbar(frame, command=table.yview)
    table.configure(yscrollcommand=scroll.set)
    scroll.pack(side='right', fill='y')
    table.pack(side='left', fill='both', expand=True)
    buttons = ttk.Frame(win, padding=8)
    buttons.pack(fill='x')
    shown = {}

    def refresh():
        source = app.project
        shown.clear()
        header.configure(text=f"{source['title']}  ·  {source['width']:g} × {source['depth']:g} ft  ·  X from left, Y from top")
        table.delete(*table.get_children())
        for index, obj in enumerate(source['objects']):
            if obj['kind'] != 'Plant':
                continue
            plant = obj['plant']
            x, y = obj['points'][0]
            spread = plant['spread_ft']
            dimensions = image_size(plant.get('image'))
            art = '—'
            if dimensions:
                w, h = dimensions
                art = f'{spread*w/max(w,h):.2f} × {spread*h/max(w,h):.2f}'
            shown[str(index)] = obj
            table.insert('', 'end', iid=str(index), values=(
                plant['name'], f'{x:g}', f'{y:g}', f'{spread:g}', f"{plant['height_ft']:g}",
                size_text(plant.get('image')), art))
        if app.selected is not None and table.exists(str(app.selected)):
            table.selection_set(str(app.selected))
            table.see(str(app.selected))

    def select_row(event=None):
        selected = table.selection()
        if not selected:
            return
        obj = shown[selected[0]]
        index = next((i for i, item in enumerate(app.project['objects']) if item is obj), None)
        if index is None:
            refresh()
            return
        app.cancel()
        app.tool.set('Select')
        app.selected = index
        x, y = obj['points'][0]
        app.offset = [app.canvas.winfo_width()/2-x*app.scale, app.canvas.winfo_height()/2-y*app.scale]
        app.redraw()

    ttk.Label(buttons, text='On plan shows the nominal artwork rectangle, including transparent edges.').pack(side='left')
    ttk.Button(buttons, text='Refresh', command=refresh).pack(side='right')
    table.bind('<Double-1>', select_row)
    refresh()


def calculate(length, width, depth, waste, spacing, shape):
    if (not all(math.isfinite(v) for v in (length, width, depth, waste, spacing))
            or min(length, width, depth, spacing) <= 0 or waste < 0):
        raise ValueError('Use positive dimensions and spacing, and zero or more for extra material.')
    area = math.pi * (length / 2)**2 if shape == 'Circle' else length * width
    cubic_feet = area * depth / 12 * (1 + waste / 100)
    return area, cubic_feet, cubic_feet / 27, round(area / spacing**2)


def calculator_window(app, selected_ground=None):
    win = tk.Toplevel(app)
    win.title('Landscape calculator')
    win.transient(app)
    frame = ttk.Frame(win, padding=14)
    frame.pack()
    p = app.project
    shapes = ['Rectangle', 'Circle']
    if selected_ground:
        shapes.append('Selected ground area')
    shape = tk.StringVar(win, shapes[-1] if selected_ground else shapes[0])
    ttk.Label(frame, text='Shape').grid(row=0, column=0, sticky='w')
    ttk.Combobox(frame, textvariable=shape, values=shapes, state='readonly').grid(row=0, column=1)
    values = (p['width'], p['depth'], selected_ground[1] if selected_ground else 2, 10, 3)
    entries = []
    for row, (label, value) in enumerate(zip(('Length or diameter (ft)', 'Width (ft)', 'Depth (in)',
                                            'Extra material (%)', 'Plant spacing (ft)'), values), 1):
        ttk.Label(frame, text=label).grid(row=row, column=0, sticky='w', pady=3)
        variable = tk.StringVar(win, value)
        entry = ttk.Entry(frame, textvariable=variable)
        entry.grid(row=row, column=1)
        entries.append((variable, entry))
    output = tk.StringVar(win)

    def update(*args):
        kind = shape.get()
        entries[0][1].configure(state='disabled' if kind == 'Selected ground area' else 'normal')
        entries[1][1].configure(state='normal' if kind == 'Rectangle' else 'disabled')
        try:
            if kind == 'Selected ground area':
                length, width = selected_ground[0], 1
            else:
                length = float(entries[0][0].get())
                width = float(entries[1][0].get()) if kind == 'Rectangle' else 1
            depth, waste, spacing = (float(var.get()) for var, _ in entries[2:])
            area, feet, yards, count = calculate(length, width, depth, waste, spacing, kind)
            output.set(f'Area  {area:,.2f} sq ft\nMaterial  {feet:,.2f} cu ft  ·  {yards:,.2f} cu yd\n'
                       f'Estimated plants at square spacing  {count:,}')
        except (ValueError, OverflowError) as ex:
            output.set(str(ex))

    ttk.Label(frame, textvariable=output, wraplength=390, padding=(0, 10)).grid(
        row=6, column=0, columnspan=2, sticky='w')
    for variable, _ in entries:
        variable.trace_add('write', update)
    shape.trace_add('write', update)
    update()


def plan_browser(app):
    win = tk.Toplevel(app)
    win.title('Saved plans')
    win.geometry('760x350')
    win.transient(app)
    table = ttk.Treeview(win, columns=('file', 'title', 'objects'), show='headings', selectmode='browse')
    for key, title, width in [('file', 'File', 315), ('title', 'Design title', 290), ('objects', 'Objects', 80)]:
        table.heading(key, text=title)
        table.column(key, width=width)
    table.pack(fill='both', expand=True, padx=8, pady=8)
    folders = {PLANS}
    if app.filename:
        folders.add(Path(app.filename).resolve().parent)
    for folder in sorted(folders):
        for path in sorted(folder.glob('*.json')):
            try:
                project = json.loads(path.read_text(encoding='utf-8'))['project']
                table.insert('', 'end', iid=str(path), values=(path.name, project['title'], len(project['objects'])))
            except (OSError, ValueError, KeyError, TypeError):
                continue

    def open_row(event=None):
        if table.selection() and app.open(table.selection()[0]):
            win.destroy()

    def browse():
        path = filedialog.askopenfilename(parent=win, initialdir=PLANS, filetypes=[('Landscape design', '*.json')])
        if path and app.open(path):
            win.destroy()

    table.bind('<Double-1>', open_row)
    row = ttk.Frame(win, padding=(8, 0, 8, 8))
    row.pack(fill='x')
    ttk.Button(row, text='Open selected', command=open_row).pack(side='left')
    ttk.Button(row, text='Browse folders…', command=browse).pack(side='left', padx=5)
