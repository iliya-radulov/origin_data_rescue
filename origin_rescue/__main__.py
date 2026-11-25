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
import sys
from pathlib import Path

from . import core


def main(argv=None):
    argv = sys.argv[1:] if argv is None else list(argv)
    if not argv:                                      # no arguments (e.g. double-clicked): open the window
        try:
            from . import gui
        except ImportError as exc:                    # tkinter is missing (on Linux: install python3-tk)
            print(f'The window needs tkinter ({exc}). On Linux install the package python3-tk; '
                  'or use the command line: python -m origin_rescue FILE -o OUT_DIR')
            return 1
        return gui.main()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('files', nargs='+')
    ap.add_argument('-o', '--out', default='origin_export')
    ap.add_argument('--short-names', action='store_true', help='use column letters as headers')
    ap.add_argument('--dates', action='store_true', help='write date/time columns as ISO text')
    args = ap.parse_args(argv)
    Path(args.out).mkdir(parents=True, exist_ok=True)
    for f in args.files:
        found = core.scan(f)
        for proj in found:
            if proj.error:
                print(f"{proj.label}: {proj.error}")
                continue
            print(proj.summary())
            for reason in sorted(set(proj.missed.values())):
                names = [k for k, r in proj.missed.items() if r == reason]
                print(f"   not decoded, {reason}: {', '.join(names[:10])}{' ...' if len(names) > 10 else ''}")
            searched = proj.searched
            if searched:
                print(f"   {len(searched)} datasets found by search (record header not recognised; "
                      f"start row 0 assumed): {', '.join(searched[:10])}{' ...' if len(searched) > 10 else ''}")
            for w in proj.labels.warnings[:5]:
                print(f"   labels: {w}")
            for w in core.export_project(proj, args.out, args.short_names, args.dates):
                print(f"   {w.key:24s} {w.n_columns:3d} columns, {w.n_rows:7d} rows -> {w.file}"
                      + (f"  [sheet '{w.sheet_name}']" if w.sheet_name else ''))
        if not found:
            print(f"{f}: no Origin project found")


if __name__ == '__main__':
    main()
