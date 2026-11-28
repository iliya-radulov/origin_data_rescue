"""The window, with a real tkinter display. Skipped without tkinter or a display
(on a headless machine: xvfb-run python -m pytest). Reading is replaced by a made-up project, so no
Origin files are needed; with ORIGIN_SAMPLES set, one test also opens a real file."""
import os
import time
from pathlib import Path

import pytest

tk = pytest.importorskip('tkinter')
if not os.environ.get('DISPLAY') and not os.name == 'nt':
    pytest.skip('needs a display (xvfb-run)', allow_module_level=True)

from origin_rescue import core, gui

from _synthetic import make_project

SAMPLES = Path(os.environ.get('ORIGIN_SAMPLES', '/nonexistent'))


@pytest.fixture()
def app(monkeypatch, tmp_path):
    def fake_scan(path):
        name = Path(path).name
        if name == 'bad.opju':
            raise OSError('disk error')
        if name == 'empty.opju':
            return []
        if name == 'broken.opju':
            p = core.Project(label='broken', source=str(path), error='not an Origin project')
            return [p]
        return [make_project(label=Path(path).stem, source=str(path))]

    monkeypatch.setattr(core, 'scan', fake_scan)
    answers = {'yesno': True}
    monkeypatch.setattr(gui.messagebox, 'askyesno', lambda *a, **k: answers['yesno'])
    monkeypatch.setattr(gui.messagebox, 'showinfo', lambda *a, **k: answers.setdefault('info', []).append(a))
    monkeypatch.setattr(gui.messagebox, 'showerror', lambda *a, **k: answers.setdefault('error', []).append(a))
    monkeypatch.setattr(gui.messagebox, 'showwarning', lambda *a, **k: answers.setdefault('warning', []).append(a))
    monkeypatch.setattr(gui, 'open_folder', lambda p: answers.setdefault('opened', []).append(str(p)))
    a = gui.App()
    a.answers = answers
    a.update()
    yield a
    a.destroy()


def wait(app, cond=None, timeout=20):
    cond = cond or (lambda: not app.busy)
    t0 = time.time()
    while not cond() and time.time() - t0 < timeout:
        app.update()
        time.sleep(0.02)
    app.update()
    assert cond(), 'timed out'


def add(app, *names):
    app.add_paths([f'/data/{n}' for n in names])
    wait(app)


def sheets(app):
    return [(app.tree.item(i, 'text'), app.tree.item(i, 'values')) for p in app.tree.get_children()
            for i in app.tree.get_children(p)]


def test_starts_empty_with_export_buttons_disabled(app):
    assert str(app.export_all_btn['state']) == 'disabled' and str(app.export_sel_btn['state']) == 'disabled'
    assert 'Add some Origin files' in app.status_var.get()


def test_adding_a_file_lists_projects_and_worksheets(app):
    add(app, 'a.opju')
    assert [app.tree.item(i, 'text') for i in app.tree.get_children()] == ['a']
    titles = [t for t, _ in sheets(app)]
    assert titles == ['Book1   “Measurements”', 'Book2', 'Book2@2   “Second”']
    assert app.files_tree.item('/data/a.opju', 'values')[0] == '1 project(s), 3 worksheet(s)'
    assert str(app.export_all_btn['state']) == 'normal'
    assert app.out_var.get().endswith('origin_export')                   # default next to the first file


def test_selecting_a_worksheet_shows_headers_and_rows(app):
    add(app, 'a.opju')
    sheet = app.tree.get_children(app.tree.get_children()[0])[0]
    app.tree.selection_set(sheet)
    app.update()
    heads = [app.table.heading(c, 'text') for c in app.table['columns']]
    assert heads == ['A', 'Temperature [K]', 'Temperature [K] (C)', 'Date']
    rows = [app.table.item(i, 'values') for i in app.table.get_children()]
    assert len(rows) == 4 and rows[0][:2] == ('1', '10.5') and rows[3][1] == ''          # padded cell stays empty
    assert '4 columns, 4 rows' in app.info_var.get()
    app.dates_var.set(True)                                                 # an option re-renders the preview
    app._on_option()
    assert app.table.item(app.table.get_children()[0], 'values')[3] == '2024-10-16'


def test_selecting_a_project_shows_details(app):
    add(app, 'a.opju')
    app.tree.selection_set(app.tree.get_children()[0])
    app.update()
    text = app.details.get('1.0', 'end')
    assert 'not decoded' in text and 'text cells' in text and 'Book3_A' in text


def test_problem_files_are_reported_and_do_not_stop_the_others(app):
    add(app, 'bad.opju', 'empty.opju', 'broken.opju', 'ok.opju')
    st = {p: app.files_tree.item(p, 'values')[0] for p in app.files_tree.get_children()}
    assert 'cannot be read' in st['/data/bad.opju'] and 'disk error' in st['/data/bad.opju']
    assert st['/data/empty.opju'] == 'no Origin project found'
    assert 'could not be read' in st['/data/broken.opju']
    assert st['/data/ok.opju'].startswith('1 project(s)')
    broken = [i for i in app.tree.get_children() if app.tree.item(i, 'text').startswith('⚠')]
    assert len(broken) == 1
    app.tree.selection_set(broken[0])
    app.update()
    assert 'not an Origin project' in app.info_var.get()
    app.export_selected()                                                   # nothing to export for a broken project
    assert app.answers['info'] and not app.busy


def test_export_everything_writes_the_files_the_command_line_would(app, tmp_path):
    add(app, 'a.opju')
    out = tmp_path / 'out'
    app.out_var.set(str(out))
    app.export_all()
    wait(app, lambda: not app.busy and 'Done' in app.status_var.get())
    assert sorted(p.name for p in out.iterdir()) == ['a__Book1.csv', 'a__Book2.csv', 'a__Book2@2.csv', 'a__labels.json']
    ref = tmp_path / 'ref'
    core.export_project(make_project(label='a', source='/data/a.opju'), ref)
    for p in ref.iterdir():
        assert (out / p.name).read_bytes() == p.read_bytes()
    assert app.answers['opened'] == [str(out)]                              # "Open the folder?" answered yes


def test_options_reach_the_export(app, tmp_path):
    add(app, 'a.opju')
    app.out_var.set(str(tmp_path))
    app.short_var.set(True)
    app.dates_var.set(True)
    app.export_all()
    wait(app, lambda: not app.busy and 'Done' in app.status_var.get())
    lines = (tmp_path / 'a__Book1.csv').read_text().splitlines()
    assert lines[0] == 'A,B,C,D' and lines[1].endswith('2024-10-16')


def test_export_selected_worksheet_only(app, tmp_path):
    add(app, 'a.opju')
    app.out_var.set(str(tmp_path))
    app.tree.selection_set(app.tree.get_children(app.tree.get_children()[0])[1])        # Book2
    app.export_selected()
    wait(app, lambda: not app.busy and 'Done' in app.status_var.get())
    assert sorted(p.name for p in tmp_path.iterdir()) == ['a__Book2.csv', 'a__labels.json']


def test_existing_files_are_not_overwritten_without_asking(app, tmp_path):
    add(app, 'a.opju')
    (tmp_path / 'a__Book1.csv').write_text('keep me')
    app.out_var.set(str(tmp_path))
    app.answers['yesno'] = False
    app.export_all()
    app.update()
    assert not app.busy and (tmp_path / 'a__Book1.csv').read_text() == 'keep me'
    app.answers['yesno'] = True
    app.export_all()
    wait(app, lambda: not app.busy and 'Done' in app.status_var.get())
    assert (tmp_path / 'a__Book1.csv').read_text().startswith('A,Temperature')


def test_export_needs_an_output_folder(app):
    add(app, 'a.opju')
    app.out_var.set('')
    app.export_all()
    assert app.answers['warning'] and not app.busy


def test_remove_and_clear(app):
    add(app, 'a.opju', 'b.opju')
    assert len(app.tree.get_children()) == 2
    app.files_tree.selection_set('/data/a.opju')
    app.remove_selected()
    assert [app.tree.item(i, 'text') for i in app.tree.get_children()] == ['b']
    app.clear_all()
    assert not app.tree.get_children() and not app.files_tree.get_children() and str(app.export_all_btn['state']) == 'disabled'


def test_adding_the_same_file_twice_does_nothing(app):
    add(app, 'a.opju')
    app.add_paths(['/data/a.opju'])
    app.update()
    assert len(app.files) == 1 and not app.busy


@pytest.mark.skipif(not (SAMPLES / 'Powder.opju').exists(), reason='set ORIGIN_SAMPLES for a real-file check')
def test_a_real_file_opens(monkeypatch):
    a = gui.App()
    try:
        a.add_paths([str(SAMPLES / 'Powder.opju')])
        wait(a)
        assert a.projects and a.projects[0].sheets
        a.tree.selection_set(a.tree.get_children(a.tree.get_children()[0])[0])
        a.update()
        assert a.table.get_children()
    finally:
        a.destroy()


def _open_flags(app):
    return [bool(app.tree.item(i, 'open')) for i in app.tree.get_children()]


def test_worksheets_start_expanded_for_a_normal_list(app):
    add(app, 'a.opju', 'b.opju', 'c.opju', 'd.opju', 'e.opju')                # was: collapsed from 4 projects on
    assert _open_flags(app) == [True] * 5
    app.update()
    first = app.tree.get_children()[0]
    assert app.tree.get_children(first)                                     # worksheets are listed under it


def test_expand_all_and_collapse_all(app):
    add(app, 'a.opju', 'b.opju')
    app.collapse_all()
    assert _open_flags(app) == [False, False]
    app.expand_all()
    assert _open_flags(app) == [True, True]


def test_a_very_long_list_starts_collapsed_but_can_be_expanded(app, monkeypatch):
    monkeypatch.setattr(gui, 'EXPAND_LIMIT', 6)                             # 2 projects x (1 + 3 worksheets) = 8 rows > 6
    add(app, 'a.opju', 'b.opju')
    assert _open_flags(app) == [False, False]
    app.expand_all()
    assert _open_flags(app) == [True, True]
