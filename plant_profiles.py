"""Plant reference fields and source links for both catalog editors."""
import tkinter as tk
from tkinter import ttk, messagebox
from urllib.parse import urlencode, urlsplit
import webbrowser

FIELDS = ('native_range', 'habitat', 'usda_zones', 'growing_notes',
          'range_source', 'growing_source', 'identity_note')
LABELS = ('Native range', 'Native habitat', 'USDA hardiness', 'Growing notes',
          'Range source URL', 'Growing source URL', 'Identification note')
REVIEW = {
    ('mexican palo verde', 'parkinsonia florida'):
        'Verify the plant against the photo. Mexican palo verde usually refers to Parkinsonia aculeata.',
    ('palo brea', 'parkinsonia florida'):
        'Verify the plant against the photo. Palo brea usually refers to Parkinsonia praecox.',
    ('chilieant mesquite', 'prosopis velutina'):
        'Verify the label and photo. The common name appears to refer to Chilean mesquite, while the botanical name is velvet mesquite.',
}
PROFILES = {
    'parkinsonia florida': (
        'Southeastern California, Arizona and northern Mexico', 'Desert washes and dry shrubland',
        'Hardy to 8b (Oregon State University)', 'Full sun and well-drained soil.',
        'https://powo.science.kew.org/taxon/urn:lsid:ipni.org:names:512245-1',
        'https://landscapeplants.oregonstate.edu/plants/parkinsonia-floridum'),
    'chilopsis linearis': (
        'Southwestern United States and northern Mexico', 'Dry washes and riverbanks',
        '7b–11 (UF/IFAS)', 'Prefers full sun and well-drained soil.',
        'https://plants.sc.egov.usda.gov/DocumentLibrary/plantguide/pdf/pg_chli2.pdf',
        'https://ask.ifas.ufl.edu/publication/ST159'),
    'carnegiea gigantea': (
        'Southeastern California, southern Arizona and northwestern Mexico',
        'Desert and dry shrubland', '', 'AMWUA lists 18°F cold hardiness and full or reflected sun.',
        'https://powo.science.kew.org/taxon/urn:lsid:ipni.org:names:47644-2', 'https://www.amwua.org/plants/saguaro'),
}


for name, region, slug, notes in (
    ('olneya tesota', 'Sonoran Desert', 'ironwood',
     'AMWUA lists 20°F cold hardiness and full sun.'),
    ('prosopis velutina', 'Sonoran and Chihuahuan deserts', 'velvet-mesquite',
     'AMWUA lists 0°F cold hardiness and full or reflected sun.'),
    ('simmondsia chinensis', 'Sonoran Desert', 'jojoba',
     'AMWUA lists 20°F cold hardiness and full or reflected sun.'),
    ('leucophyllum frutescens', 'Chihuahuan Desert', 'texas-sage',
     'AMWUA lists 10°F cold hardiness. Flowers often follow monsoon rains.'),
    ('hesperaloe parviflora', 'West Texas and northeastern Mexico', 'red-yucca',
     'AMWUA lists 10°F cold hardiness and full or reflected sun.'),
):
    source = f'https://www.amwua.org/plants/{slug}'
    PROFILES[name] = (region, '', '', notes, source, source)



def profile_for(plant):
    identity = tuple(plant.get(key, '').strip().casefold() for key in ('name', 'botanical'))
    review = REVIEW.get(identity, '')
    starter = dict(zip(FIELDS, PROFILES.get(identity[1], ()))) if not review else {}
    return {key: plant.get(key) or (review if key == 'identity_note' else starter.get(key, ''))
            for key in FIELDS}


def show_profile(parent, plant, save):
    if not plant:
        messagebox.showinfo('Plant information', 'Select one plant in the catalog.', parent=parent)
        return
    win = tk.Toplevel(parent)
    win.title('Plant information')
    win.transient(parent)
    win.columnconfigure(1, weight=1)
    fields = profile_for(plant)
    entries = {}
    ttk.Label(win, text=f"{plant['name']}  |  {plant['botanical']}", wraplength=630).grid(
        row=0, column=0, columnspan=2, sticky='w', padx=12, pady=12)
    for row, (key, label) in enumerate(zip(FIELDS, LABELS), 1):
        ttk.Label(win, text=label).grid(row=row, column=0, sticky='w', padx=12, pady=4)
        entry = ttk.Entry(win, width=65)
        entry.insert(0, fields[key])
        entry.grid(row=row, column=1, sticky='ew', padx=(0, 12), pady=4)
        entries[key] = entry

    def launch(url):
        try:
            parsed = urlsplit(url)
            valid = parsed.scheme in ('https', 'http') and bool(parsed.hostname)
        except ValueError:
            valid = False
        if valid:
            webbrowser.open(url)
        else:
            messagebox.showinfo('Source link', 'Enter a complete web address for the source.', parent=win)

    def apply():
        save({key: entry.get().strip() for key, entry in entries.items()})
        win.destroy()

    query = plant['botanical'] or plant['name']
    controls = ttk.Frame(win, padding=10)
    controls.grid(row=len(FIELDS)+1, column=0, columnspan=2, sticky='ew')
    actions = [
        ('Kew native range', lambda: launch('https://powo.science.kew.org/results?' + urlencode({'q': query}))),
        ('Find hardiness & care', lambda: launch('https://www.google.com/search?' + urlencode(
            {'q': query + ' USDA hardiness growing conditions extension botanical garden'}))),
        ('Open range source', lambda: launch(entries['range_source'].get())),
        ('Open growing source', lambda: launch(entries['growing_source'].get())),
        ('Apply', apply),
    ]
    for label, callback in actions:
        ttk.Button(controls, text=label, command=callback).pack(side='left', padx=3)
    if fields['identity_note']:
        ttk.Label(win, text=fields['identity_note'], wraplength=620).grid(
            row=len(FIELDS)+2, column=0, columnspan=2, sticky='w', padx=12, pady=(0, 10))
