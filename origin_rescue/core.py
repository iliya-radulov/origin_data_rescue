"""
Reading and exporting Origin projects, without printing anything.

Used by the command line (`python -m origin_rescue FILE`) and by the window
(`python -m origin_rescue.gui`), so both give the same files.

    for project in scan('project.opju'):          # one per Origin project in the file
        project.sheets                            # worksheets: key, name, columns, rows
        table, headers, n = build_table(project, project.sheets[0], short_names=False, dates=False)
        export_project(project, 'out/')           # CSV per worksheet + <name>__labels.json
"""
import json
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

from . import convert, projects, read, read_labels
from .labels import Labels


@dataclass
class Sheet:
    book: str
    sheet: int                       # 1 for the first sheet of a book
    columns: dict                    # short name ('A', 'B', ...) -> (dataset token, values)
    name: str | None = None          # sheet name stored in the project, if any

    @property
    def key(self):
        return self.book + (f'@{self.sheet}' if self.sheet > 1 else '')

    @property
    def n_columns(self):
        return len(self.columns)

    @property
    def n_rows(self):
        return max((len(v) for _, v in self.columns.values()), default=0)


@dataclass
class Project:
    label: str                       # name used in file names (file stem, plus slide / object for embedded graphs)
    source: str = ''                 # the file it was found in
    version: str = ''
    columns: dict = field(default_factory=dict)       # token -> values
    missed: dict = field(default_factory=dict)        # token -> reason not decoded
    how: dict = field(default_factory=dict)           # token -> 'layout' | 'searched'
    labels: Labels = field(default_factory=Labels)
    sheets: list = field(default_factory=list)
    error: str | None = None         # set when the data is not an Origin project that can be read

    @property
    def searched(self):
        return [k for k, h in self.how.items() if h == 'searched']

    @property
    def n_with_long_names(self):
        return sum(1 for k in self.columns if k in self.labels.columns and self.labels.columns[k].long_name)

    def summary(self):
        return (f"{self.label}: {self.version}; {len(self.columns)} datasets decoded"
                + (f", {len(self.missed)} not decoded" if self.missed else '')
                + f"; {self.n_with_long_names} with long names")


def books(cols):
    """{(book, sheet): {column: (token, values)}} from the dataset tokens 'Book1_A@2'."""
    out = {}
    for name, v in cols.items():
        base, _, sheet = name.partition('@')
        book, _, col = base.rpartition('_')
        out.setdefault((book, int(sheet) if sheet else 1), {})[col] = (name, v)
    return out


def scan(path):
    """Every Origin project in a file (an .opj / .opju, or an Office file with embedded graphs).
    Returns a list; empty if there is none. A project that cannot be read has `error` set."""
    found = []
    for label, data in projects(path):
        proj = Project(label=label, source=str(path))
        try:
            proj.columns, proj.missed, proj.version, proj.how = read(data)
        except ValueError as e:
            proj.error = str(e)
            found.append(proj)
            continue
        try:
            proj.labels = read_labels(data)
        except Exception as e:                    # labels are an extra: never block the data
            proj.labels = Labels(warnings=[f'labels not read: {e}'])
        proj.sheets = [Sheet(book, sheet, c, proj.labels.sheets.get((book, sheet)))
                       for (book, sheet), c in books(proj.columns).items()]
        found.append(proj)
    return found


def build_table(project, sheet, short_names=False, dates=False, max_rows=None):
    """(DataFrame, [(column, header)], n_rows) of one worksheet.

    Headers are the long names stored in the project where there are any, else the column letters
    (`short_names` always uses letters); `dates` turns date/time columns into ISO text.
    `max_rows` keeps only the first rows (for a preview); n_rows is then the number kept."""
    n = sheet.n_rows if max_rows is None else min(sheet.n_rows, max_rows)
    data, headers, used = {}, [], set()
    for col, (token, v) in sheet.columns.items():
        lab = project.labels.columns.get(token)
        v = v[:n]
        values = np.pad(np.asarray(v, float), (0, n - len(v)), constant_values=np.nan)
        if dates and lab is not None:
            text = convert.to_strings(values, lab.number_format)
            if text is not None:
                values = text
        head = col if short_names or lab is None else lab.header(col)
        if head in used:                          # keep headers unique
            head = f'{head} ({col})'
        used.add(head)
        headers.append((col, head))
        data[head] = values
    return pd.DataFrame(data), headers, n


@dataclass
class Written:
    key: str
    n_columns: int
    n_rows: int
    file: str
    sheet_name: str | None


def export_project(project, out_dir, short_names=False, dates=False, sheets=None, labels_json=True):
    """Write one CSV per worksheet (`sheets`: only these Sheet objects, default all) and, if `labels_json`,
    `<label>__labels.json`. Returns a list of Written, one per CSV."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    chosen = project.sheets if sheets is None else list(sheets)
    files, written = {}, []
    for sh in chosen:
        table, headers, n = build_table(project, sh, short_names, dates)
        name = f"{project.label}__{sh.key}.csv"
        table.to_csv(out / name, index=False)
        files[sh.key] = {'file': name, 'sheet_name': sh.name,
                         'columns': [{'short': s, 'header': h} for s, h in headers]}
        written.append(Written(sh.key, sh.n_columns, n, name, sh.name))
    if project.columns and labels_json:
        meta = project.labels.as_json()
        meta['worksheets'] = files
        (out / f"{project.label}__labels.json").write_text(json.dumps(meta, indent=1, ensure_ascii=False))
    return written
