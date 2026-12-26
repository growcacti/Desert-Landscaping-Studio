"""Relocatable library paths for the Linux portable edition."""
from pathlib import Path
import hashlib, shutil, os, tempfile
ROOT = Path(__file__).resolve().parent
DATA = ROOT / 'Data'
PROJECTS = ROOT / 'Projects'
def resolve(ref):
    p=Path(ref).expanduser()
    return p if p.is_absolute() else ROOT/p
def relative(path):
    p=Path(path).resolve()
    try:return p.relative_to(ROOT).as_posix()
    except ValueError:return str(p)
def keep_asset(path):
    if not path:return ''
    p=resolve(path)
    if not p.is_file():return relative(p)
    try:p.resolve().relative_to(ROOT);return relative(p)
    except ValueError:pass
    # GLBs and PNGs are self-contained. Preserve references to other formats
    # rather than silently dropping their external buffers/textures.
    if p.suffix.lower() not in ('.glb','.png'):return str(p)
    dest=DATA/'plant_assets';dest.mkdir(parents=True,exist_ok=True)
    h=hashlib.sha256()
    with p.open('rb') as f:
        for chunk in iter(lambda:f.read(1024*1024),b''):h.update(chunk)
    out=dest/f'{p.stem[:80]}_{h.hexdigest()[:16]}{p.suffix.lower()}'
    if not out.exists():
        fd,temp=tempfile.mkstemp(dir=dest);os.close(fd)
        try:shutil.copyfile(p,temp);os.replace(temp,out)
        finally:Path(temp).unlink(missing_ok=True)
    return relative(out)
