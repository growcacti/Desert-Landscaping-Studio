"""Catalog actions that preserve the plant copies stored on the design."""
import tkinter as tk
from tkinter import messagebox


def matching_placements(project, plant):
    return [obj for obj in project['objects'] if obj['kind'] == 'Plant'
            and all(obj['plant'].get(key, '') == plant.get(key, '')
                    for key in ('name', 'botanical', 'image'))]


def update_placement_artwork(app, old, image):
    if image == old.get('image', ''):
        return 0
    matches = matching_placements(app.project, old)
    if matches:
        app.snapshot()
        for obj in matches:
            obj['plant']['image'] = image
    return len(matches)


def remove_catalog_plant(app, plant=None, parent=None):
    parent = parent or app
    if plant is None:
        plant = app.chosen()
    if plant is None:
        messagebox.showinfo('Remove catalog plant', 'Select a plant in the library first.', parent=parent)
        return False
    if not messagebox.askyesno(
        'Remove catalog plant',
        f"Remove {plant['name']} from this design’s plant catalog?\n\n"
        'Plants already on the sheet and their schedule entries will stay. '
        'Save the design to retain this change, or use Save reusable libraries to use this catalog at startup.',
        parent=parent,
    ):
        return False
    app.catalog = [entry for entry in app.catalog if entry is not plant]
    app.dirty = True
    app.refresh_catalog()
    app.status.set(f"Removed {plant['name']} from the catalog.")
    return True
