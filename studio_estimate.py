"""Quantity takeoff, editable concept estimates, and irrigation visibility."""
from collections import defaultdict
from decimal import Decimal, InvalidOperation
import html
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

DEFAULTS = {
    'Plant': ('15', '65'), 'Tree': ('60', '250'),
    'Finish material': ('35', '95'), 'Base material': ('30', '75'),
    'Structure': ('15', '65'), 'Irrigation': ('80', '300'),
}
CENT = Decimal('0.01')


def inventory(project, ground_quantities):
    quantities = defaultdict(float)
    zones = set()
    for obj in project['objects']:
        kind = obj['kind']
        if kind == 'Plant':
            plant = obj['plant']
            group = 'Tree' if plant.get('category') == 'Tree' else 'Plant'
            quantities[(group, plant['name'], 'each')] += 1
        elif kind == 'Ground':
            dimensions = ground_quantities(obj)
            quantities[('Finish material', obj['material']['name'], 'cu yd')] += dimensions['finish_cuyd']
            quantities[('Base material', 'Unspecified base aggregate', 'cu yd')] += dimensions['base_cuyd']
        elif kind == 'Structure':
            (x, y), (u, v) = obj['points']
            quantities[(kind, obj['structure']['name'], 'sq ft')] += abs((u-x)*(v-y))
        elif kind == 'Building':
            (x, y), (u, v) = obj['points']
            quantities[('Structure', obj.get('label') or 'Building', 'sq ft')] += abs((u-x)*(v-y))
        elif kind == 'Irrigation':
            zone = str(obj.get('zone') or 'A').strip() or 'A'
            zones.add(zone.upper())
    for zone in zones:
        quantities[('Irrigation', f'Zone {zone}', 'zone')] = 1
    return [(key, value) for key, value in sorted(quantities.items()) if value > 0]


def number(value, upper='100000000'):
    try:
        amount = Decimal(value.strip())
        if not amount.is_finite() or not Decimal(0) <= amount <= Decimal(upper):
            raise InvalidOperation
        return amount.quantize(CENT)
    except (InvalidOperation, AttributeError):
        raise ValueError(f'Enter a number from 0 to {upper}.')

    
def calculate(rows, rates, percentages):
    lines = []
    for key, quantity in rows:
        low, high = rates[key]
        exact = Decimal(str(quantity))
        lines.append((key, quantity, low, high, (exact*low).quantize(CENT),
                      (exact*high).quantize(CENT)))
    subtotal = tuple(sum((line[col] for line in lines), Decimal(0)) for col in (4, 5))
    totals = [('Materials and equipment', *subtotal)]
    for title, percent in percentages:
        totals.append((f'{title} ({percent:g}%)',
                       *((amount*percent/100).quantize(CENT) for amount in subtotal)))
    totals.append(('Total estimated range', *(sum(line[i] for line in totals) for i in (1, 2))))
    return lines, totals


def report(title, lines, totals, notes):
    escape = html.escape
    money = lambda value: f'${value:,.2f}'
    body = ''.join(
        '<tr>' + ''.join(f'<td>{escape(str(x))}</td>' for x in
        (group, name, f'{qty:.4f}'.rstrip('0').rstrip('.'), unit,
         money(low), money(high), money(ext_low), money(ext_high))) + '</tr>'
        for (group, name, unit), qty, low, high, ext_low, ext_high in lines)
    summary = ''.join(f'<tr><th colspan="6">{escape(label)}</th><td>{money(low)}</td>'
                      f'<td>{money(high)}</td></tr>' for label, low, high in totals)
    return f"""<!doctype html><html lang="en"><meta charset="utf-8">
<title>{escape(title)} · Landscape estimate</title>
<style>
body{{margin:3rem auto;max-width:68rem;padding:0 1rem;font:16px system-ui;color:#19352c}}
h1{{margin-bottom:.25rem}} table{{width:100%;border-collapse:collapse;margin:1.5rem 0}}
th,td{{padding:.5rem;border-bottom:1px solid #b7c6be;text-align:right}}
td:nth-child(-n+2),thead th:nth-child(-n+2){{text-align:left}}
thead,tfoot tr:last-child{{background:#e1ebe4}} .notes{{white-space:pre-wrap}}
@media print{{body{{margin:0}}tr{{break-inside:avoid}}}}
</style>
<h1>Landscape estimate</h1><p>{escape(title)}</p>
<p>Planning estimate in USD. Replace sample rates before using this as a quote. Tax is excluded.
Labor, overhead and contingency percentages are each applied to the materials subtotal.</p>
<table><thead><tr><th>Category</th><th>Item</th><th>Qty</th><th>Unit</th><th>Unit low</th>
<th>Unit high</th><th>Total low</th><th>Total high</th></tr></thead>
<tbody>{body}</tbody><tfoot>{summary}</tfoot></table>
<h2>Scope and notes</h2><p class="notes">{escape(notes)}</p>
<p>Structure quantities use footprint area. Ground quantities use drawn area and layer depth.
Overlapping ground patches are counted separately. Irrigation is budgeted per mapped zone.</p>
</html>"""


def estimate_window(app, ground_quantities):
    project = app.project
    win = tk.Toplevel(app)
    win.title('Inventory & estimate')
    win.transient(app)
    win.geometry('900x570')
    win.grab_set()
    rows = inventory(project, ground_quantities)
    saved = project.get('estimate', {})
    rates = {}
    for key, _ in rows:
        stored = saved.get('rates', {}).get(' | '.join(key), DEFAULTS[key[0]])
        rates[key] = tuple(number(value) for value in stored)
    percentages = []
    bar = ttk.Frame(win, padding=8)
    bar.pack(fill='x')
    for title, default in [('Labor', '30'), ('Overhead', '10'), ('Contingency', '10')]:
        ttk.Label(bar, text=f'{title} %').pack(side='left', padx=(8, 3))
        variable = tk.StringVar(win, saved.get(title, default))
        ttk.Entry(bar, textvariable=variable, width=7).pack(side='left')
        percentages.append((title, variable))
    frame = ttk.Frame(win, padding=8)
    frame.pack(fill='both', expand=True)
    columns = ('group', 'item', 'quantity', 'unit', 'low', 'high', 'extension')
    table = ttk.Treeview(frame, columns=columns, show='headings', selectmode='browse')
    headings = ('Category', 'Item', 'Quantity', 'Unit', 'Unit low $', 'Unit high $', 'Line range $')
    for col, heading, width in zip(columns, headings, (120, 180, 75, 55, 85, 85, 140)):
        table.heading(col, text=heading)
        table.column(col, width=width)
    scroll = ttk.Scrollbar(frame, command=table.yview)
    table.configure(yscrollcommand=scroll.set)
    table.pack(side='left', fill='both', expand=True)
    scroll.pack(side='right', fill='y')
    footer = ttk.Frame(win, padding=8)
    footer.pack(fill='x')
    ttk.Label(footer, text='Scope / notes').pack(anchor='w')
    notes = tk.Text(footer, height=3, wrap='word')
    notes.pack(fill='x', pady=(2, 6))
    notes.insert('1.0', saved.get('notes', ''))
    summary = tk.StringVar(win)
    ttk.Label(footer, textvariable=summary).pack(anchor='w', pady=4)
    buttons = ttk.Frame(footer)
    buttons.pack(fill='x')

    def figures():
        parsed = [(name, number(var.get(), '1000')) for name, var in percentages]
        return calculate(rows, rates, parsed)

    def refresh():
        lines, totals = figures()
        for index, ((group, item, unit), qty, low, high, ext_low, ext_high) in enumerate(lines):
            values = (group, item, f'{qty:.4f}'.rstrip('0').rstrip('.'), unit,
                      f'{low:,.2f}', f'{high:,.2f}', f'{ext_low:,.2f} – {ext_high:,.2f}')
            if table.exists(str(index)):
                table.item(str(index), values=values)
            else:
                table.insert('', 'end', iid=str(index), values=values)
        _, low, high = totals[-1]
        summary.set(f'Estimated total ${low:,.2f} – ${high:,.2f} USD   •   Sample rates are editable.')

    def safely(action):
        try:
            action()
        except (OSError, ValueError) as error:
            messagebox.showerror('Estimate', str(error), parent=win)

    def edit_price(event=None):
        selected = table.selection()
        if not selected:
            return
        key = rows[int(selected[0])][0]
        edit = tk.Toplevel(win)
        edit.title(key[1])
        edit.transient(win)
        edit.grab_set()
        values = []
        for row, (label, amount) in enumerate(zip(('Low price', 'High price'), rates[key])):
            ttk.Label(edit, text=f'{label} per {key[2]}').grid(row=row, column=0, padx=8, pady=6)
            variable = tk.StringVar(edit, str(amount))
            ttk.Entry(edit, textvariable=variable).grid(row=row, column=1, padx=8, pady=6)
            values.append(variable)
        def close():
            edit.destroy()
            win.grab_set()
        def apply():
            try:
                low, high = (number(var.get()) for var in values)
                if high < low:
                    raise ValueError('High price must be at least the low price.')
                figures()
            except ValueError as error:
                messagebox.showerror('Check prices', str(error), parent=edit)
                return
            rates[key] = (low, high)
            close()
            refresh()
        edit.protocol('WM_DELETE_WINDOW', close)
        ttk.Button(edit, text='Apply', command=apply).grid(row=2, column=1, padx=8, pady=8)

    def save():
        figures()
        settings = dict(saved.get('rates', {}))
        settings.update({' | '.join(key): [str(v) for v in values] for key, values in rates.items()})
        project['estimate'] = {'rates': settings, 'notes': notes.get('1.0', 'end-1c'),
                               **{name: str(number(var.get(), '1000')) for name, var in percentages}}
        app.dirty = True
        app.status.set('Estimate settings updated. Save the garden to keep these prices.')
        refresh()

    def export():
        lines, totals = figures()
        options = dict(parent=win, defaultextension='.html', initialfile='landscape_estimate.html',
                       filetypes=[('Printable estimate', '*.html')], initialdir=Path(__file__).parent)
        try:
            import studio_recent_dialogs
        except ImportError:
            chosen = filedialog.asksaveasfilename(**options)
        else:
            chosen = studio_recent_dialogs.choose('asksaveasfilename', **options)
        if chosen:
            Path(chosen).write_text(report(project['title'], lines, totals, notes.get('1.0', 'end-1c')),
                                    encoding='utf-8')

    table.bind('<Double-1>', edit_price)
    for label, action in [('Edit selected price', edit_price), ('Recalculate', refresh),
                          ('Keep prices in design', save), ('Export printable estimate…', export)]:
        ttk.Button(buttons, text=label, command=lambda fn=action: safely(fn)).pack(side='left', padx=3)
    refresh()


def setup(app, ground_quantities):
    """Attach the tools to an existing Studio instance after its widgets are built."""
    menu = tk.Menu(app.nametowidget(app['menu']), tearoff=False)
    app.nametowidget(app['menu']).add_cascade(label='Estimate', menu=menu)
    menu.add_command(label='Inventory & estimate…', command=lambda: estimate_window(app, ground_quantities))
    visibility = tk.BooleanVar(app, value=True)
    original_draw = app.draw_object

    def draw(obj, index):
        if obj['kind'] != 'Irrigation' or visibility.get():
            original_draw(obj, index)

    app.draw_object = draw

    if hasattr(app, 'visible_plan'):
        original_visible = app.visible_plan
        def visible_plan():
            plan = original_visible()
            if visibility.get():
                return plan
            return {**plan, 'objects': [obj for obj in plan['objects'] if obj['kind'] != 'Irrigation']}
        app.visible_plan = visible_plan

    def toggle():
        index = app.selected
        if (not visibility.get() and index is not None
                and app.project['objects'][index]['kind'] == 'Irrigation'):
            app.selected = None
        if not visibility.get() and app.tool.get() == 'Irrigation':
            app.tool.set('Select')
        app.cancel()
        app.redraw()

    def map_zone():
        visibility.set(True)
        app.tool.set('Irrigation')
        app.cancel()
        app.status.set('Drag a rectangle to map a zone. Use Object details to name its zone.')
        app.redraw()

    menu.add_separator()
    menu.add_command(label='Map irrigation zone', command=map_zone)
    menu.add_checkbutton(label='Show irrigation layer', variable=visibility, command=toggle)
