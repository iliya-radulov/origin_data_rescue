"""
Find Origin projects in files: standalone .opj / .opju, and Origin graphs
or worksheets embedded as OLE objects in Office files (.pptx, .docx,
.xlsx: zip archives with an embeddings folder; the OLE object's 'Contents'
stream is a complete old-style project).
"""
import re
import zipfile
from pathlib import Path

import olefile

EMBED_DIRS = ('ppt/embeddings/', 'word/embeddings/', 'xl/embeddings/')


def _natural(s):
    return [int(t) if t.isdigit() else t for t in re.split(r'(\d+)', s)]


def _slides(z):
    """{'oleObject5.bin': 'slide14'} from PowerPoint relationship files."""
    where = {}
    for name in z.namelist():
        m = re.fullmatch(r'ppt/slides/_rels/slide(\d+)\.xml\.rels', name)
        if m:
            for t in re.findall(r'Target="\.\./embeddings/([^"]+)"', z.read(name).decode('utf-8')):
                where.setdefault(t, f'slide{m.group(1)}')
    return where


def _from_ole(raw):
    if not olefile.isOleFile(raw):
        return None
    ole = olefile.OleFileIO(raw)
    try:
        if ole.exists('Contents'):
            data = ole.openstream('Contents').read()
            if data[:4] == b'CPYA':
                return data
    finally:
        ole.close()
    return None


def projects(path):
    """Yield (label, project bytes) for every Origin project in the file."""
    path = Path(path)
    raw = path.read_bytes()
    if raw[:4] == b'CPYA' or raw[:5] == b'CPYUA':
        yield path.stem, raw
        return
    if zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as z:
            where = _slides(z)
            for name in sorted((n for n in z.namelist() if n.startswith(EMBED_DIRS)), key=_natural):
                data = _from_ole(z.read(name))
                if data:
                    obj = Path(name).stem
                    yield f"{path.stem}_{where.get(Path(name).name, '')}{'_' if Path(name).name in where else ''}{obj}", data
        return
    data = _from_ole(raw)
    if data:
        yield path.stem, data
