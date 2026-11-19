"""
Column labels of Origin projects: long name, units, comment, plus the file
the data were imported from, the date/time number format and, where
recognised, the sheet names.

Label text is stored per column as one string, 'long name\\r\\nunits\\r\\ncomment'
(trailing empty parts are omitted). How it is found (see FORMAT.md):

  .opj   the 503-byte (4.3024) / 493-byte (4.2946) column header block, short
         name at offset 18, is followed by a block whose text up to '@${'
         is the label string. Sheets of a workbook are walked in order; a
         repeated short name starts the next sheet.

  .opju  every column record starts '10 80 03 <ctr> 00 09|0b' (or the
         variant '10 01 00 00 <ctr> 00 09|0b') and ends with the label as
         '<len+1> <len> text 00'. Records are grouped by workbook (window
         header '80 .. .. 00 00 <book name>') and by sheet (sheet name
         followed by '0a 00 10 01 09 _SEPD'), then matched to the datasets of
         that sheet in file order. A window or sheet whose record count
         differs from its dataset count is skipped and reported, never
         guessed.
"""
import re
from dataclasses import asdict, dataclass, field

from . import opj, opju

_WINDOW_TAIL = rb'(?![A-Za-z0-9_@])'
_MARK = re.compile(rb'\x10(?:\x80\x03|\x01\x00\x00)(.)\x00[\x00-\x0f]', re.S)
_SHEET = re.compile(rb'([\x20-\x7e]{1,120})\x0a\x00\x10\x01\x09_SEPD')
_PATH = re.compile(rb'[A-Za-z]:(?:\\\\|\\)[^\x00-\x1f<>"|?*]{3,300}')
_FMT = re.compile(rb"(?:[dMyHhms]{1,4}|'[^']{0,3}'|[./: -])+")


@dataclass
class Label:
    long_name: str = ''
    units: str = ''
    comment: str = ''
    source_file: str = None       # file the column was imported from
    number_format: str = None     # e.g. "dd'.'MM'.'yyyy" for date columns
    raw: str = ''                 # label string as stored

    def header(self, short):
        """Name for a CSV header: long name (+ units if not already in it), else the short name."""
        if not self.long_name:
            return short
        u = self.units.strip()
        if u and not _numeric(u) and u not in self.long_name:
            return f'{self.long_name} [{u}]'
        return self.long_name


@dataclass
class Labels:
    columns: dict = field(default_factory=dict)      # dataset name -> Label
    sheets: dict = field(default_factory=dict)       # (book, sheet number) -> sheet name
    warnings: list = field(default_factory=list)

    def as_json(self):
        return {'columns': {k: asdict(v) for k, v in self.columns.items()},
                'sheets': {f'{b}@{s}': n for (b, s), n in self.sheets.items()},
                'warnings': self.warnings}


def _numeric(s):
    try:
        float(s.replace(',', '.'))
        return True
    except ValueError:
        return False


def _decode(b):
    try:
        return b.decode('utf-8')
    except UnicodeDecodeError:
        return b.decode('cp1252', errors='replace')


def parse_label(text, source_file=None, number_format=None):
    """'long name\\r\\nunits\\r\\ncomment'. A numeric second line is not a unit
    (an import script wrote a value there): it is kept as the comment."""
    parts = text.replace('\x00', '').split('\r\n')
    long_name = parts[0].strip()
    units = parts[1].strip() if len(parts) > 1 else ''
    comment = '\n'.join(parts[2:]).strip()
    if len(parts) == 2 and units and _numeric(units):
        units, comment = '', units
    return Label(long_name=long_name, units=units, comment=comment, source_file=source_file,
                 number_format=number_format, raw=text)


def _source(seg):
    """Import file path, only when complete (ends in a file extension): paths
    split by the file's own compression are cut off and are not reported."""
    for m in _PATH.finditer(seg):
        path = _decode(m.group()).replace('\\\\', '\\')
        if re.search(r'\.[A-Za-z0-9]{1,5}$', path):
            return path
    return None


def _short_token(token):
    book, _, col = token.rpartition('_')
    sheet = int(col.split('@')[1]) if '@' in col else 1
    return book, col.split('@')[0], sheet


# ---------------------------------------------------------------- .opj
def _window_name(pay, known):
    m = re.match(rb'..([A-Za-z][A-Za-z0-9_]*)\x00', pay, re.S)
    return m.group(1).decode() if m and m.group(1).decode() in known else None


def opj_labels(data):
    out = Labels()
    tokens = set(opj.datasets(data))
    known = {t.rpartition('_')[0] for t in tokens}
    blocks = list(opj._blocks(data))
    book, sheet, last = None, 1, -99
    for i, (s, z) in enumerate(blocks[:-1]):
        pay = data[s:s + z]
        name = _window_name(pay, known) if 150 <= z <= 400 else None
        if name:
            book, sheet, last = name, 1, -99
            continue
        if z in (503, 493) and book:
            short = pay[18:30].split(b'\0')[0]
            if not re.fullmatch(rb'[A-Za-z][A-Za-z0-9]{0,5}', short or b'-'):
                continue
            if last >= 0 and i - last > 4:           # many layer blocks in between: next sheet
                sheet += 1
            last = i
            token = f'{book}_{short.decode()}' + (f'@{sheet}' if sheet > 1 else '')
            ns, nz = blocks[i + 1]
            text = data[ns:ns + nz]
            if token in tokens:
                out.columns[token] = parse_label(_decode(text.split(b'@${')[0]), _source(text))
            else:
                out.warnings.append(f'{token}: column header without a dataset')
    return out


# ---------------------------------------------------------------- .opju
def _label_in(seg):
    """Last label string in seg. Layout: <outer len> <inner len> <text> <end>
    with end = NUL (inner counts it) or, for strings with trailing spaces,
    a 4-byte run 'c1 <char> <n> 00' (inner counts the text only)."""
    best = None
    for i in range(len(seg) - 3):
        outer, inner = seg[i], seg[i + 1]
        end = i + 1 + outer
        if inner < 1 or outer < inner + 1 or end > len(seg):
            continue
        tail = seg[i + 2:end]
        if len(tail) == inner and tail[-1] == 0:
            t = tail[:-1]
        elif len(tail) > inner and re.fullmatch(rb'\xc1.[\x01-\xff]\x00', tail[inner:], re.S):
            t = tail[:inner]
        else:
            continue
        if t and all(c >= 32 or c in (10, 13) for c in t) and re.search(rb'[A-Za-z0-9%(\xc2\xb5]', t):
            best = t
    return _decode(best) if best is not None else None


def _number_format(seg):
    for i in range(len(seg) - 4):
        if seg[i] == 0x03 and 3 <= seg[i + 1] <= 40:
            cand = seg[i + 2:i + 2 + seg[i + 1]]
            if len(cand) == seg[i + 1] and _FMT.fullmatch(cand) and len(re.findall(rb'[dMyHms]', cand)) >= 3:
                return _decode(cand)
    return None


def _sheet_names(data, lo, hi):
    out = []
    for m in _SHEET.finditer(data, lo, hi):
        run = m.group(1)
        pos = m.start(1)
        name = None
        for k in range(len(run), 0, -1):                 # length byte precedes the name
            prev = run[-k - 1] if k < len(run) else data[pos - 1]
            if prev == k:
                name = run[-k:]
                break
        out.append((m.start(), _decode(name or run)))
    return out


def opju_labels(data):
    out = Labels()
    # datasets in file order, by (book, sheet)
    order = {}
    seen = set()
    for pos, tok in opju._names(data):
        if tok in seen:
            continue
        seen.add(tok)
        book, col, sheet = _short_token(tok)
        order.setdefault(book, {}).setdefault(sheet, []).append(tok)
    wins = []
    for book in order:
        for m in re.finditer(rb'\x80[\x00-\xff]{1,4}?\x00\x00(' + re.escape(book.encode()) + rb')' + _WINDOW_TAIL, data):
            wins.append((m.start(1), book))
    wins.sort()
    bounds = [p for p, _ in wins] + [len(data)]
    for (lo, book), hi in zip(wins, bounds[1:]):
        marks = [(m.start(), m.end()) for m in _MARK.finditer(data, lo, hi)]
        if not marks:
            continue
        sheets = _sheet_names(data, lo, hi) or [(lo, None)]
        sheets.append((hi, None))
        for si in range(len(sheets) - 1):
            a, b = sheets[si][0], sheets[si + 1][0]
            sh = si + 1
            toks = order[book].get(sh, [])
            mk = [m for m in marks if a <= m[0] < b]
            if sheets[si][1] is not None:
                out.sheets[(book, sh)] = sheets[si][1]
            if not toks:
                continue
            if len(mk) != len(toks):
                out.warnings.append(f'{book} sheet {sh}: {len(mk)} column records but {len(toks)} datasets; labels skipped')
                continue
            for k, (ms, me) in enumerate(mk):
                end = mk[k + 1][0] if k + 1 < len(mk) else min(b, ms + 3000)
                seg = data[me:end]
                text = _label_in(seg)
                out.columns[toks[k]] = parse_label(text or '', _source(seg), _number_format(seg))
    return out


def read_labels(data):
    """Labels of one Origin project (bytes of an .opj/.opju or an embedded project)."""
    if opju.is_opju(data):
        return opju_labels(data)
    if opj.is_opj(data):
        return opj_labels(data)
    raise ValueError('not an Origin project')
