"""
Reader for the numeric datasets of old-style Origin projects ('CPYA ...'):
standalone .opj files and Origin graphs embedded in Office documents
(their OLE 'Contents' stream is a complete project).

Format (see FORMAT.md): after the 'CPYA <version> ...' line the file is a
sequence of blocks [int32 size]['\\n'][payload]['\\n']. A dataset is a
146-byte (version 4.3024) or 140-byte (4.2946) header block with its short
name ('Book1_A') at offset 88,
followed by a block of values: float64, either 8 bytes per value or a
2-byte flag + 8 bytes (detected per column). Checked on Origin file
versions 4.2946 and 4.3024 (32- and 64-bit). Text columns, long names and
units are not decoded yet.
"""
import re
import struct

import numpy as np

HEADER_SIZES = (146, 140)            # 4.3024 / 4.2946
NAME_OFFSET = 88
MISSING = -1.23456789e-300           # Origin's missing-value marker
NAME_RE = re.compile(rb'[A-Za-z0-9_.\-]+_[A-Za-z0-9]+(?:@\d+)?')   # '@n': sheet n of the book


def _blocks(data):
    p = data.find(b'\n') + 1          # skip the 'CPYA ...' header line
    while p + 5 <= len(data):
        size = struct.unpack('<i', data[p:p + 4])[0]
        if data[p + 4:p + 5] != b'\n' or size < 0 or p + 5 + size > len(data):
            return
        yield p + 5, size
        p += 5 + size + (1 if size > 0 else 0)


def _decode_values(raw):
    """Try the two value layouts; keep the one that gives sensible numbers."""
    best = None
    for width, offset in ((8, 0), (10, 2)):
        if not raw or len(raw) % width:
            continue
        arr = (np.frombuffer(raw, np.uint8).reshape(-1, width)[:, offset:offset + 8]
               .copy().view('<f8').ravel())
        score = (np.isfinite(arr) & (np.abs(arr) < 1e12)).mean()
        if best is None or score > best[0]:
            best = (score, arr)
    if best is None or best[0] < 0.9:
        return None
    arr = best[1].copy()
    arr[(np.abs(arr) > 1e12) | np.isclose(arr, MISSING, rtol=0, atol=1e-310)] = np.nan
    return arr


def is_opj(data):
    return data[:5] == b'CPYA '


def version(data):
    return data[:data.find(b'\n')].decode('latin-1').strip()


def datasets(data):
    """{dataset name: numpy array} from an old-style project."""
    blocks = list(_blocks(data))
    out = {}
    for k, (start, size) in enumerate(blocks[:-1]):
        if size not in HEADER_SIZES:
            continue
        name = data[start + NAME_OFFSET:start + NAME_OFFSET + 25].split(b'\0')[0]
        if not NAME_RE.fullmatch(name or b'-'):
            continue
        data_start, data_size = blocks[k + 1]
        values = _decode_values(data[data_start:data_start + data_size])
        if values is not None:
            out[name.decode()] = values
    return out
