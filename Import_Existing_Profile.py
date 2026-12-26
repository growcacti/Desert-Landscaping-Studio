"""Copy a prior local Landscape Studio profile without modifying its original."""
import json, shutil
from datetime import datetime
from pathlib import Path
import tkinter as tk
from tkinter import filedialog,messagebox
from portable_paths import ROOT,DATA,keep_asset
def run():
    w=tk.Tk();w.withdraw()
    folder=filedialog.askdirectory(title='Choose your old .desert_landscape_studio profile',initialdir=str(Path.home()/'.desert_landscape_studio'))
    if not folder:return
    source=Path(folder).resolve()
    if source==DATA.resolve() or not any((source/f).exists() for f in ('library.json','blender_bridge.json','structures.csv')):
        messagebox.showerror('Import profile','Select the old profile folder, not the program folder.');return
    if any(p.name != 'README.txt' for p in DATA.iterdir()):
        if not messagebox.askyesno('Import profile','Replace the current portable profile? A backup will be saved beside Data.'):return
        backup=ROOT/('Data_Backup_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f'))
        shutil.copytree(DATA,backup)
    try:
        shutil.copytree(source,DATA,dirs_exist_ok=True)
        file=DATA/'blender_bridge.json';missing=[]
        if file.is_file():
            d=json.loads(file.read_text())
            d.pop('executable',None)
            for field in ('models','top_images'):
                for key,value in d.get(field,{}).items():
                    if not value:continue
                    p=Path(value)
                    # Existing bundle references use the newest included assets.
                    if 'Phoenix_3D_Assets' in p.parts:
                        dest=ROOT/'Phoenix_3D_Assets'/p.parent.name/p.name
                        if dest.is_file():
                            d[field][key]=dest.relative_to(ROOT).as_posix();continue
                    if not p.is_absolute():p=source/p
                    if p.is_file():d[field][key]=keep_asset(p)
                    else:missing.append(key)
            file.write_text(json.dumps(d,indent=2))
        messagebox.showinfo('Profile copied','Your old profile was not changed.\nClose and restart Landscape Studio.\nCopy your saved design JSON files into Projects separately.'+ ('\nSome missing model/image links may need reassociation: '+', '.join(sorted(set(missing))[:15]) if missing else ''))
    except (OSError,ValueError,TypeError) as exc:messagebox.showerror('Import failed',str(exc))
    finally:w.destroy()
if __name__=='__main__':run()
