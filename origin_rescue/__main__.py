"""
Export the numeric data of Origin projects to CSV.

  python -m origin_rescue FILE [FILE ...] -o OUT_DIR

FILE: .opj, .opju, or an Office file (.pptx/.docx/.xlsx) with embedded
Origin graphs. One CSV per worksheet (dataset 'Book1_A@2' = book Book1,
column A, sheet 2), one column per dataset; shorter columns padded with empty
cells. A summary of what was and was not decoded is printed.
"""
import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from . import projects, read


def _books(cols):
    books = {}
    for name, v in cols.items():
        name, _, sheet = name.partition('@')
        book, _, col = name.rpartition('_')
        books.setdefault(book + (f'@{sheet}' if sheet else ''), {})[col] = v
    return books


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('files', nargs='+')
    ap.add_argument('-o', '--out', default='origin_export')
    args = ap.parse_args(argv)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    for f in args.files:
        found = False
        for label, data in projects(f):
            found = True
            try:
                cols, missed, ver, how = read(data)
                searched = [k for k, h in how.items() if h == 'searched']
            except ValueError as e:
                print(f"{label}: {e}")
                continue
            print(f"{label}: {ver}; {len(cols)} datasets decoded"
                  + (f", {len(missed)} not decoded" if missed else ''))
            for reason in sorted(set(missed.values())):
                names = [k for k, r in missed.items() if r == reason]
                print(f"   not decoded, {reason}: {', '.join(names[:10])}{' ...' if len(names) > 10 else ''}")
            if searched:
                print(f"   {len(searched)} datasets found by search (record header not recognised; "
                      f"start row 0 assumed): {', '.join(searched[:10])}{' ...' if len(searched) > 10 else ''}")
            for book, c in _books(cols).items():
                n = max(len(v) for v in c.values())
                table = pd.DataFrame({k: np.pad(v.astype(float), (0, n - len(v)), constant_values=np.nan)
                                      for k, v in c.items()})
                path = out / f"{label}__{book}.csv"
                table.to_csv(path, index=False)
                print(f"   {book:24s} {len(c):3d} columns, {n:7d} rows -> {path.name}")
        if not found:
            print(f"{f}: no Origin project found")


if __name__ == '__main__':
    main()
