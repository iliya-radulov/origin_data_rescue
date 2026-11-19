"""
Reader for the numeric worksheet columns of new-style Origin projects
(.opju, 'CPYUA <version>' header; checked on versions 4.3445, 4.3721).

Column record (see FORMAT.md for the evidence):

  <len><name> ... 0a 05 <rows allocated> <groups>

  groups, in order:
    <f> 00 00                      first f rows empty (only at the start)
    ff ff <c> 01  <segment>        c empty rows (segment with tag 00)
    ff ff <c> 00  <segments>       c stored rows
    <segment>                      no group header: one segment, whole column
  segment:  <L varint> <tag> ...   n = (L + 1) // 2 rows
    tag 0c                         FPC chunk of n float64 (fpc.py)
    tag 9k + 8 (k = 0..8)          n copies of one value; its top k bytes follow
    tag 64                         n copies of 0.0
    tag 65                         n missing values (probable; see FORMAT.md)
    tag 00                         n empty rows (in an empty group)

Empty and missing rows are returned as NaN. Where the record cannot be
parsed this way, the reader searches the record for an FPC block that
decodes to finite numbers and labels the column 'searched' (start row 0
assumed). Columns it cannot read are reported with the reason.
"""
import re
import struct

import numpy as np

from . import fpc

NAME_RE = re.compile(rb'[A-Za-z][A-Za-z0-9]*_[A-Za-z0-9]+(?:@\d+)?')   # '@n': sheet n of the book
MAX_ROWS = 50_000_000
TAG_FPC, TAG_ZERO, TAG_MISSING, TAG_EMPTY = 0x0c, 0x64, 0x65, 0x00


class FormatError(ValueError):
    pass


def is_opju(data):
    return data[:6] == b'CPYUA '


def version(data):
    return data[:data.find(b'\n')].decode('latin-1').strip()


def _leb128(buf, p):
    v = sh = 0
    start = p
    while True:
        b = buf[p]
        p += 1
        v |= (b & 0x7f) << sh
        sh += 7
        if b < 0x80:
            return v, p
        if p - start >= 5:
            raise FormatError('varint too long')


def _names(data):
    """(position, name) of length-prefixed dataset names."""
    out = []
    for m in NAME_RE.finditer(data):
        s = m.start()
        if s > 0 and data[s - 1] == m.end() - s:
            out.append((s, m.group().decode('ascii')))
    return out


def _segment(data, p):
    """One segment -> (list of values, new position)."""
    L, p = _leb128(data, p)
    n = (L + 1) // 2
    if not 1 <= n <= MAX_ROWS:
        raise FormatError(f'segment length {n}')
    tag = data[p]
    p += 1
    if tag == TAG_FPC:
        values, p = fpc.decode(data, p, n)
        return values, p
    if tag in (TAG_EMPTY, TAG_MISSING):
        return [float('nan')] * n, p
    if tag == TAG_ZERO:
        return [0.0] * n, p
    if (tag - 8) % 9 == 0 and 0 <= (tag - 8) // 9 <= 8:
        k = (tag - 8) // 9
        value = struct.unpack('<d', bytes(8 - k) + data[p:p + k])[0]
        return [value] * n, p + k
    raise FormatError(f'unknown segment tag {tag:#04x}')


def _parse_record(data, start, stop):
    """Parse the column record; returns the values or raises FormatError."""
    i = data.find(b'\n\x05', start, stop)
    if i < 0:
        raise FormatError('no column record')
    try:
        _, p = _leb128(data, i + 2)                     # rows allocated (capacity)
        out = []
        if data[p:p + 2] != b'\xff\xff':
            f, q = _leb128(data, p)
            if data[q:q + 2] == b'\x00\x00':           # first f rows empty
                out += [float('nan')] * f
                p = q + 2
            else:                                       # no group header: one segment
                values, _ = _segment(data, p)
                return out + values
        stored = False
        while data[p:p + 2] == b'\xff\xff':
            c, q = _leb128(data, p + 2)
            kind = data[q]
            p = q + 1
            if kind == 1:                               # c empty rows: one 'empty' segment
                values, p = _segment(data, p)
                if len(values) != c:
                    raise FormatError('empty group length')
                if stored:                              # trailing empty rows: end of column
                    break
                out += values
            elif kind == 0:                             # c stored rows
                got = []
                while len(got) < c:
                    values, p = _segment(data, p)
                    got += values
                if len(got) != c:
                    raise FormatError('segments do not add up to the group')
                out += got
                stored = True
            else:
                raise FormatError(f'unknown group kind {kind}')
        return out                                      # may be all empty
    except (IndexError, ValueError) as e:
        raise FormatError(str(e)) from None


MISSING = -1.23456789e-300           # Origin's missing-value marker -> NaN


def _clean(values):
    arr = np.array(values, dtype=float)
    arr[np.abs(arr - MISSING) < 1e-310] = np.nan
    fin = arr[np.isfinite(arr)]
    return arr if np.all(np.abs(fin) < 1e300) and len(fin) else None


def _search(data, start, stop):
    """Fallback: first count + 0x0c + FPC block in data[start:stop] that decodes cleanly."""
    for k in range(start, min(stop, len(data))):
        if data[k] != TAG_FPC:
            continue
        for s in (k - 4, k - 3, k - 2, k - 1):      # longest varint ending at k first
            if s < start or not all(b & 0x80 for b in data[s:k - 1]) or data[k - 1] & 0x80:
                continue
            L, end = _leb128(data, s)
            n = (L + 1) // 2
            if end != k or not 1 <= n <= MAX_ROWS:
                continue
            try:
                arr = np.array(fpc.decode(data, k + 1, n)[0])
            except ValueError:
                continue
            if np.all(np.isfinite(arr)) and np.all(np.abs(arr) < 1e300):
                return arr
    return None


def _column(data, start, stop):
    """(values, status). status 'layout' (record parsed) or 'searched', or
    (None, reason not decoded)."""
    try:
        arr = _clean(_parse_record(data, start, stop))
        if arr is not None:
            return arr, 'layout'
        reason = 'empty column (no values stored)'
        return None, reason
    except FormatError as e:
        reason = f'record not understood ({e}); text column?'
    arr = _search(data, start, stop)
    if arr is not None:
        return arr, 'searched'
    return None, reason


def datasets(data, search=200, with_layout=False):
    """({name: numpy array}, {name: reason not decoded}); with
    with_layout=True also {name: 'layout' | 'searched'}."""
    names = _names(data)
    out, missed, how = {}, {}, {}
    for i, (pos, name) in enumerate(names):
        if name in out:
            continue
        stop = names[i + 1][0] if i + 1 < len(names) else len(data)
        lo, hi = pos + len(name), min(stop, pos + len(name) + search)
        values, status = _column(data, lo, hi)
        if values is None:
            missed.setdefault(name, status)
            continue
        out[name] = values
        how[name] = status
        missed.pop(name, None)
    return (out, missed, how) if with_layout else (out, missed)
