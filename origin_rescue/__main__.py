"""
Export the numeric data of Origin projects to CSV.

  python -m origin_rescue FILE [FILE ...] -o OUT_DIR [--short-names] [--dates]

FILE: .opj, .opju, or an Office file (.pptx/.docx/.xlsx) with embedded
Origin graphs. One CSV per worksheet (dataset 'Book1_A@2' = book Book1,
column A, sheet 2), one column per dataset; shorter columns padded with empty
cells.

Column headers are the long names stored in the project ('Temperature (K)',
'AV Pyro top [°C]') where there are any, else the short column name
(A, B, ...); --short-names always uses the short names. A JSON file per
project (<name>__labels.json) lists every column's short name, long name,
units, comment, import file and number format, and the sheet names.
--dates writes date and time columns as ISO text using their stored number
format. A summary of what was and was not decoded is printed.
"""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from . import convert, projects, read, read_labels
from .labels import Labels


def _books(cols):
    books = {}
    for name, v in cols.items():
        base, _, sheet = name.partition('@')
        book, _, col = base.rpartition('_')
        books.setdefault((book, int(sheet) if sheet else 1), {})[col] = (name, v)
    return books


def _table(sheet_cols, labels, short_names, dates):
    n = max(len(v) for _, v in sheet_cols.values())
    data, headers, used = {}, [], set()
    for col, (token, v) in sheet_cols.items():
        lab = labels.columns.get(token)
        values = np.pad(np.asarray(v, float), (0, n - len(v)), constant_values=np.nan)
        if dates and lab is not None:
            text = convert.to_strings(values, lab.number_format)
            if text is not None:
                values = text
        head = col if short_names or lab is None else lab.header(col)
        if head in used:                                  # keep headers unique
            head = f'{head} ({col})'
        used.add(head)
        headers.append((col, head))
        data[head] = values
    return pd.DataFrame(data), headers, n


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('files', nargs='+')
    ap.add_argument('-o', '--out', default='origin_export')
    ap.add_argument('--short-names', action='store_true', help='use column letters as headers')
    ap.add_argument('--dates', action='store_true', help='write date/time columns as ISO text')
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
            try:
                labels = read_labels(data)
            except Exception as e:                        # labels are an extra: never block the data
                labels = Labels(warnings=[f'labels not read: {e}'])
            print(f"{label}: {ver}; {len(cols)} datasets decoded"
                  + (f", {len(missed)} not decoded" if missed else '')
                  + f"; {sum(1 for k in cols if k in labels.columns and labels.columns[k].long_name)} with long names")
            for reason in sorted(set(missed.values())):
                names = [k for k, r in missed.items() if r == reason]
                print(f"   not decoded, {reason}: {', '.join(names[:10])}{' ...' if len(names) > 10 else ''}")
            if searched:
                print(f"   {len(searched)} datasets found by search (record header not recognised; "
                      f"start row 0 assumed): {', '.join(searched[:10])}{' ...' if len(searched) > 10 else ''}")
            for w in labels.warnings[:5]:
                print(f"   labels: {w}")
            files = {}
            for (book, sheet), c in _books(cols).items():
                table, headers, n = _table(c, labels, args.short_names, args.dates)
                key = book + (f'@{sheet}' if sheet > 1 else '')
                name = f"{label}__{key}.csv"
                table.to_csv(out / name, index=False)
                files[key] = {'file': name, 'sheet_name': labels.sheets.get((book, sheet)),
                              'columns': [{'short': s, 'header': h} for s, h in headers]}
                print(f"   {key:24s} {len(c):3d} columns, {n:7d} rows -> {name}"
                      + (f"  [sheet '{labels.sheets[(book, sheet)]}']" if (book, sheet) in labels.sheets else ''))
            if cols:
                meta = labels.as_json()
                meta['worksheets'] = files
                (out / f"{label}__labels.json").write_text(json.dumps(meta, indent=1, ensure_ascii=False))
        if not found:
            print(f"{f}: no Origin project found")


if __name__ == '__main__':
    main()
