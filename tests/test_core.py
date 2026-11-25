"""The shared reading / exporting code (used by the command line and the window). No real files needed."""
import json

import numpy as np
import pandas as pd

from origin_rescue import core

from _synthetic import make_project


def test_books_groups_datasets_by_book_and_sheet():
    got = core.books({'Book1_A': 1, 'Book1_B': 2, 'Book2_A@2': 3, 'My_Book_A': 4})
    assert set(got) == {('Book1', 1), ('Book2', 2), ('My_Book', 1)}
    assert list(got[('Book1', 1)]) == ['A', 'B']


def test_sheet_key_rows_and_columns():
    proj = make_project()
    keys = {s.key: s for s in proj.sheets}
    assert set(keys) == {'Book1', 'Book2', 'Book2@2'}
    assert keys['Book1'].n_columns == 4 and keys['Book1'].n_rows == 4 and keys['Book1'].name == 'Measurements'
    assert keys['Book2@2'].name == 'Second'


def test_headers_use_long_names_and_stay_unique():
    proj = make_project()
    table, headers, n = core.build_table(proj, proj.sheets[0])
    assert n == 4
    assert [h for _, h in headers] == ['A', 'Temperature [K]', 'Temperature [K] (C)', 'Date']   # unique; no label -> letter
    assert table.shape == (4, 4) and np.isnan(table.iloc[3, 1])                                 # shorter column padded


def test_short_names_and_dates():
    proj = make_project()
    _, headers, _ = core.build_table(proj, proj.sheets[0], short_names=True)
    assert [h for _, h in headers] == ['A', 'B', 'C', 'D']
    table, _, _ = core.build_table(proj, proj.sheets[0], dates=True)
    assert list(table['Date']) == ['2024-10-16', '2024-10-17', '', '2024-10-18']


def test_preview_limit_keeps_the_first_rows_only():
    proj = make_project()
    table, _, n = core.build_table(proj, proj.sheets[0], max_rows=2)
    assert n == 2 and len(table) == 2 and list(table.iloc[:, 0]) == [1.0, 2.0]
    _, _, n_all = core.build_table(proj, proj.sheets[0], max_rows=1000)
    assert n_all == 4


def test_export_writes_csv_per_sheet_and_labels_json(tmp_path):
    proj = make_project()
    written = core.export_project(proj, tmp_path / 'out')
    assert {w.file for w in written} == {'demo__Book1.csv', 'demo__Book2.csv', 'demo__Book2@2.csv'}
    assert (tmp_path / 'out' / 'demo__Book1.csv').read_text().splitlines()[0] == 'A,Temperature [K],Temperature [K] (C),Date'
    meta = json.loads((tmp_path / 'out' / 'demo__labels.json').read_text())
    assert set(meta['worksheets']) == {'Book1', 'Book2', 'Book2@2'}
    assert meta['worksheets']['Book1']['sheet_name'] == 'Measurements'


def test_export_selected_sheets_only(tmp_path):
    proj = make_project()
    written = core.export_project(proj, tmp_path, sheets=[proj.sheets[1]])
    assert [w.file for w in written] == ['demo__Book2.csv']
    assert not (tmp_path / 'demo__Book1.csv').exists()
    assert pd.read_csv(tmp_path / 'demo__Book2.csv').shape == (2, 2)


def test_scan_reports_an_unreadable_project_instead_of_raising(monkeypatch):
    monkeypatch.setattr(core, 'projects', lambda path: iter([('good', b'x'), ('bad', b'y')]))

    def fake_read(data):
        if data == b'y':
            raise ValueError('not an Origin project')
        return {'Book1_A': np.array([1.0])}, {}, 'CPYUA test', {'Book1_A': 'layout'}

    monkeypatch.setattr(core, 'read', fake_read)
    monkeypatch.setattr(core, 'read_labels', lambda data: (_ for _ in ()).throw(RuntimeError('broken labels')))
    found = core.scan('whatever.opju')
    assert [p.label for p in found] == ['good', 'bad']
    assert found[0].error is None and found[0].sheets[0].key == 'Book1'
    assert any('labels not read' in w for w in found[0].labels.warnings)          # labels never block the data
    assert found[1].error == 'not an Origin project'
