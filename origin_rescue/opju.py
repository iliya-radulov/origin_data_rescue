"""
Reader for the numeric worksheet columns of new-style Origin projects
(.opju, 'CPYUA <version>' header; checked on version 4.3721).

What is known (see FORMAT.md):
  - a dataset record carries its short name ('Book2_A') as a
    length-prefixed string;
  - its values follow as [LEB128 varint L][0x0c][FPC-coded float64 x n]
    with n = (L + 1) // 2; Origin stores only the filled rows;
  - usually preceded by  0a 05 <rows allocated> [<first row> 00 00]
    [ff ff <n> 00] <L> 0c: the optional first-row field (0-based) says
    where the stored values start (the rows before it are empty); the
    optional count must equal n;
  - some columns use another encoding (seen for long runs of repeated
    values): the count field says n values, but the block is not FPC.
    These are reported as not decoded.
  - the values are FPC-coded (fpc.py), predictor tables reset per column.

Where the record header is not recognised, the reader searches the
record for the first count + 0x0c + FPC block that decodes to finite
numbers, and labels the column 'searched'. Columns it cannot read are
reported with the reason, not guessed.
"""
import re

import numpy as np

from . import fpc

NAME_RE = re.compile(rb'[A-Za-z][A-Za-z0-9]*_[A-Za-z0-9]+(?:@\d+)?')   # '@n': sheet n of the book
MAX_ROWS = 50_000_000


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
            raise ValueError('varint too long')


def _names(data):
    """(position, name) of length-prefixed dataset names."""
    out = []
    for m in NAME_RE.finditer(data):
        s = m.start()
        if s > 0 and data[s - 1] == m.end() - s:
            out.append((s, m.group().decode('ascii')))
    return out


def _record(data, start, stop):
    """Parse '0a 05 <alloc> [<first> 00 00] [ff ff <count> 00] <L> 0c'.
    Returns (first, count, data_pos or None); data_pos is None when the
    bytes after the header do not have that form."""
    i = data.find(b'\n\x05', start, stop)
    if i < 0:
        return None, None, None
    try:
        p = i + 2
        _, p = _leb128(data, p)                         # rows allocated
        first = count = None
        if data[p:p + 2] != b'\xff\xff':
            f, q = _leb128(data, p)                     # optional first row + 00 00
            if data[q:q + 2] == b'\x00\x00':
                first, p = f, q + 2
        if data[p:p + 2] == b'\xff\xff':
            c, p = _leb128(data, p + 2)
            if data[p] != 0:                            # another record variant: not a count
                return first, None, None
            count, p = c, p + 1
        L, p = _leb128(data, p)
        if data[p] == 0x0c and (L + 1) // 2 >= 1:
            return first, count, (p + 1, (L + 1) // 2)
        return first, count, None
    except (IndexError, ValueError):
        return None, None, None


def _clean_decode(data, pos, n):
    try:
        values, _ = fpc.decode(data, pos, n)
    except ValueError:
        return None
    arr = np.array(values)
    return arr if np.all(np.isfinite(arr)) and np.all(np.abs(arr) < 1e300) else None


def _search(data, start, stop):
    """Fallback: first count + 0x0c + FPC block in data[start:stop] that decodes cleanly."""
    for k in range(start, min(stop, len(data))):
        if data[k] != 0x0c:
            continue
        for s in (k - 4, k - 3, k - 2, k - 1):      # longest varint ending at k first
            if s < start or not all(b & 0x80 for b in data[s:k - 1]) or data[k - 1] & 0x80:
                continue
            L, end = _leb128(data, s)
            n = (L + 1) // 2
            if end != k or not 1 <= n <= MAX_ROWS:
                continue
            arr = _clean_decode(data, k + 1, n)
            if arr is not None:
                return arr
    return None


def _column(data, start, stop):
    """(values, first_row, status). status: 'layout' (record header parsed),
    'searched' (header not recognised; block found by search, start row 0
    assumed), or a reason the column was not decoded."""
    first, count, at = _record(data, start, stop)
    if at is not None:
        arr = _clean_decode(data, *at)
        if arr is not None and (count is None or count == len(arr)):
            return arr, first or 0, 'layout'
    arr = _search(data, start, stop)
    if arr is None:
        return None, None, 'no numeric block found (text column or other storage)'
    if count is not None and count != len(arr):
        return None, None, f'other encoding ({count} values stored, not FPC)'
    return arr, 0, 'searched'


def datasets(data, search=200, with_layout=False):
    """({name: numpy array}, {name: reason not decoded}).

    Leading empty rows (first-row field) are filled with NaN. With
    with_layout=True a third item {name: 'layout' | 'searched'} is
    returned ('searched': record header not recognised, start row 0
    assumed)."""
    names = _names(data)
    out, missed, how = {}, {}, {}
    for i, (pos, name) in enumerate(names):
        if name in out:
            continue
        stop = names[i + 1][0] if i + 1 < len(names) else len(data)
        lo, hi = pos + len(name), min(stop, pos + len(name) + search)
        values, first, status = _column(data, lo, hi)
        if values is None:
            missed.setdefault(name, status)
            continue
        out[name] = np.concatenate([np.full(first, np.nan), values])
        how[name] = status
        missed.pop(name, None)
    return (out, missed, how) if with_layout else (out, missed)
