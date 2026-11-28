"""
Origin Data Rescue as a window: add Origin files, look at the worksheets, export CSV.

    python -m origin_rescue.gui          (or:  python -m origin_rescue   with no file names)

Only the Python standard library (tkinter) is used for the window; on Linux the package
`python3-tk` may have to be installed. Reading and writing are done by origin_rescue.core,
the same code as the command line, so both give the same files.
"""
import os
import queue
import subprocess
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import numpy as np

from . import __version__, core

SUFFIXES = ('.opj', '.opju', '.pptx', '.docx', '.xlsx')
FILE_TYPES = [('Origin projects and Office files', '*.opj *.opju *.pptx *.docx *.xlsx'),
              ('Origin projects', '*.opj *.opju'), ('Office files with Origin graphs', '*.pptx *.docx *.xlsx'),
              ('All files', '*.*')]
PREVIEW_ROWS = 300
EXPAND_LIMIT = 80          # projects + worksheets: up to this many rows the list starts fully expanded
HELP = ('1  Add your Origin files (.opj, .opju, or PowerPoint / Word / Excel files with Origin graphs).   '
        '2  Pick a worksheet to look at its data.   3  Choose an output folder and export to CSV.')


def _fmt(x):
    if isinstance(x, (float, np.floating)):
        return '' if not np.isfinite(x) else f'{x:.10g}'
    return '' if x is None else str(x)


def open_folder(path):
    """Show a folder in the file manager (best effort)."""
    path = str(path)
    try:
        if sys.platform.startswith('win'):
            os.startfile(path)                              # noqa: no os.startfile off Windows
        elif sys.platform == 'darwin':
            subprocess.Popen(['open', path])
        else:
            subprocess.Popen(['xdg-open', path])
    except Exception as exc:
        messagebox.showinfo('Output folder', f'{path}\n\n(could not open it automatically: {exc})')


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(f'Origin Data Rescue {__version__}')
        self.geometry('1180x760')
        self.minsize(900, 600)
        style = ttk.Style(self)
        if style.theme_use() == 'default':
            style.theme_use('clam')

        self.files = []                     # paths in the order added
        self.projects = []                  # core.Project of all files
        self.node = {}                      # tree item id -> (project, sheet or None)
        self.busy = False
        self.events = queue.Queue()
        self.out_var = tk.StringVar()
        self.short_var = tk.BooleanVar(value=False)
        self.dates_var = tk.BooleanVar(value=False)
        self.status_var = tk.StringVar(value='Add some Origin files to begin.')
        self._out_touched = False

        self._build()
        self.after(100, self._poll)
        self.after(50, self._place_divider)

    # ------------------------------------------------------------------ layout
    def _place_divider(self):
        """Start with enough room for the worksheet list (name + two number columns) next to the preview."""
        try:
            self.mid.sashpos(0, min(520, max(360, self.winfo_width() // 2)))
        except tk.TclError:
            pass

    def _build(self):
        pad = {'padx': 8, 'pady': 4}
        ttk.Label(self, text=HELP, wraplength=1100, foreground='#444').pack(fill='x', **pad)

        top = ttk.LabelFrame(self, text='1  Files')
        top.pack(fill='x', **pad)
        bar = ttk.Frame(top)
        bar.pack(fill='x', padx=6, pady=(6, 2))
        self.add_btn = ttk.Button(bar, text='Add files…', command=self.add_files)
        self.add_btn.pack(side='left', padx=2)
        self.folder_btn = ttk.Button(bar, text='Add folder…', command=self.add_folder)
        self.folder_btn.pack(side='left', padx=2)
        self.remove_btn = ttk.Button(bar, text='Remove selected', command=self.remove_selected)
        self.remove_btn.pack(side='left', padx=2)
        self.clear_btn = ttk.Button(bar, text='Clear all', command=self.clear_all)
        self.clear_btn.pack(side='left', padx=2)
        self.files_tree = ttk.Treeview(top, columns=('status',), height=4, selectmode='extended')
        self.files_tree.heading('#0', text='File')
        self.files_tree.heading('status', text='Found')
        self.files_tree.column('#0', width=700)
        self.files_tree.column('status', width=300)
        self.files_tree.pack(fill='x', padx=6, pady=(2, 6))

        mid = ttk.PanedWindow(self, orient='horizontal')
        mid.pack(fill='both', expand=True, **pad)
        self.mid = mid

        left = ttk.LabelFrame(mid, text='Worksheets found')
        tools = ttk.Frame(left)
        tools.pack(side='top', fill='x', padx=4, pady=(4, 0))
        self.expand_btn = ttk.Button(tools, text='Expand all', command=self.expand_all)
        self.expand_btn.pack(side='left', padx=2)
        self.collapse_btn = ttk.Button(tools, text='Collapse all', command=self.collapse_all)
        self.collapse_btn.pack(side='left', padx=2)
        self.tree = ttk.Treeview(left, columns=('cols', 'rows'), selectmode='browse')
        self.tree.heading('#0', text='Project / worksheet')
        self.tree.heading('cols', text='Columns')
        self.tree.heading('rows', text='Rows')
        self.tree.column('#0', width=330, minwidth=200)
        self.tree.column('cols', width=66, minwidth=60, stretch=False, anchor='e')
        self.tree.column('rows', width=60, minwidth=55, stretch=False, anchor='e')
        sb = ttk.Scrollbar(left, orient='vertical', command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side='left', fill='both', expand=True)
        sb.pack(side='right', fill='y')
        self.tree.bind('<<TreeviewSelect>>', self._on_select)
        mid.add(left, weight=2)

        right = ttk.Notebook(mid)
        prev = ttk.Frame(right)
        self.info_var = tk.StringVar(value='Select a worksheet on the left to see its data.')
        ttk.Label(prev, textvariable=self.info_var, foreground='#444').pack(fill='x', padx=6, pady=(6, 2))
        holder = ttk.Frame(prev)
        holder.pack(fill='both', expand=True, padx=6, pady=(0, 6))
        holder.rowconfigure(0, weight=1)
        holder.columnconfigure(0, weight=1)
        self.table = ttk.Treeview(holder, show='headings')
        ys = ttk.Scrollbar(holder, orient='vertical', command=self.table.yview)
        xs = ttk.Scrollbar(holder, orient='horizontal', command=self.table.xview)
        self.table.configure(yscrollcommand=ys.set, xscrollcommand=xs.set)
        self.table.grid(row=0, column=0, sticky='nsew')
        ys.grid(row=0, column=1, sticky='ns')
        xs.grid(row=1, column=0, sticky='ew')
        right.add(prev, text='Data preview')

        det = ttk.Frame(right)
        self.details = tk.Text(det, wrap='word', height=10, font=('TkFixedFont', 10), state='disabled')
        dsb = ttk.Scrollbar(det, orient='vertical', command=self.details.yview)
        self.details.configure(yscrollcommand=dsb.set)
        self.details.pack(side='left', fill='both', expand=True, padx=(6, 0), pady=6)
        dsb.pack(side='right', fill='y', pady=6)
        right.add(det, text='Details')
        self.right = right
        mid.add(right, weight=3)

        bottom = ttk.LabelFrame(self, text='2  Export')
        bottom.pack(fill='x', **pad)
        row1 = ttk.Frame(bottom)
        row1.pack(fill='x', padx=6, pady=(6, 2))
        ttk.Label(row1, text='Output folder:').pack(side='left')
        entry = ttk.Entry(row1, textvariable=self.out_var)
        entry.pack(side='left', fill='x', expand=True, padx=6)
        entry.bind('<Key>', lambda e: setattr(self, '_out_touched', True))
        self.browse_btn = ttk.Button(row1, text='Browse…', command=self.browse_out)
        self.browse_btn.pack(side='left')
        row2 = ttk.Frame(bottom)
        row2.pack(fill='x', padx=6, pady=2)
        ttk.Checkbutton(row2, text='Use column letters as headers (A, B, …) instead of long names',
                        variable=self.short_var, command=self._on_option).pack(side='left', padx=(0, 16))
        ttk.Checkbutton(row2, text='Write dates and times as text (2024-10-16, 12:17:11)',
                        variable=self.dates_var, command=self._on_option).pack(side='left')
        row3 = ttk.Frame(bottom)
        row3.pack(fill='x', padx=6, pady=(2, 6))
        self.export_all_btn = ttk.Button(row3, text='Export everything to CSV', command=self.export_all)
        self.export_all_btn.pack(side='left', padx=2)
        self.export_sel_btn = ttk.Button(row3, text='Export selected only', command=self.export_selected)
        self.export_sel_btn.pack(side='left', padx=2)
        self.open_btn = ttk.Button(row3, text='Open output folder', command=self.open_out)
        self.open_btn.pack(side='left', padx=2)
        self.progress = ttk.Progressbar(row3, mode='determinate', length=220)
        self.progress.pack(side='right', padx=2)

        ttk.Label(self, textvariable=self.status_var, relief='sunken', anchor='w').pack(fill='x', side='bottom')
        self._set_buttons()

    # ----------------------------------------------------------------- state
    def _set_buttons(self):
        idle = 'disabled' if self.busy else 'normal'
        has = bool(self.projects)
        for b in (self.add_btn, self.folder_btn, self.remove_btn, self.clear_btn, self.browse_btn):
            b.configure(state=idle)
        for b in (self.export_all_btn, self.export_sel_btn):
            b.configure(state='normal' if (has and not self.busy) else 'disabled')

    def _status(self, text):
        self.status_var.set(text)

    # --------------------------------------------------------------- adding files
    def add_files(self):
        paths = filedialog.askopenfilenames(title='Choose Origin files', filetypes=FILE_TYPES)
        if paths:
            self.add_paths(paths)

    def add_folder(self):
        folder = filedialog.askdirectory(title='Choose a folder (searched including sub-folders)')
        if folder:
            found = sorted(p for p in Path(folder).rglob('*')
                           if p.suffix.lower() in SUFFIXES and not p.name.startswith(('~$', '.')))
            if not found:
                messagebox.showinfo('Add folder', 'No .opj, .opju, .pptx, .docx or .xlsx files found in that folder.')
                return
            self.add_paths([str(p) for p in found])

    def add_paths(self, paths):
        new = [str(p) for p in paths if str(p) not in self.files]
        if not new:
            return
        if not self.files and not self._out_touched:
            self.out_var.set(str(Path(new[0]).resolve().parent / 'origin_export'))
        for p in new:
            self.files.append(p)
            self.files_tree.insert('', 'end', iid=p, text=Path(p).name, values=('reading…',))
        self.busy = True
        self._set_buttons()
        self.progress.configure(maximum=len(new), value=0)
        self._status(f'Reading {len(new)} file(s)…')
        threading.Thread(target=self._scan_worker, args=(new,), daemon=True).start()

    def _scan_worker(self, paths):
        for i, p in enumerate(paths, 1):
            try:
                self.events.put(('scanned', p, core.scan(p), None, i, len(paths)))
            except Exception as exc:                        # damaged or unsupported file: report, go on
                self.events.put(('scanned', p, [], f'{type(exc).__name__}: {exc}', i, len(paths)))
        self.events.put(('scan_done',))

    def remove_selected(self):
        for iid in self.files_tree.selection():
            self.files = [f for f in self.files if f != iid]
            self.projects = [pr for pr in self.projects if pr.source != iid]
            self.files_tree.delete(iid)
        self._rebuild_tree()

    def clear_all(self):
        self.files, self.projects = [], []
        for iid in self.files_tree.get_children():
            self.files_tree.delete(iid)
        self._rebuild_tree()
        self._status('Add some Origin files to begin.')

    # ------------------------------------------------------------- worksheet tree
    def _rebuild_tree(self):
        self.tree.delete(*self.tree.get_children())
        self.node = {}
        n_rows = len(self.projects) + sum(len(p.sheets) for p in self.projects)
        show_open = n_rows <= EXPAND_LIMIT            # a very long list starts collapsed (use "Expand all")
        for pr in self.projects:
            if pr.error:
                iid = self.tree.insert('', 'end', text=f'⚠ {pr.label}', values=('', ''))
                self.node[iid] = (pr, None)
                continue
            iid = self.tree.insert('', 'end', text=pr.label, values=(len(pr.columns), ''), open=show_open)
            self.node[iid] = (pr, None)
            for sh in pr.sheets:
                title = sh.key + (f'   “{sh.name}”' if sh.name else '')
                sid = self.tree.insert(iid, 'end', text=title, values=(sh.n_columns, sh.n_rows))
                self.node[sid] = (pr, sh)
        self._set_buttons()
        self._clear_preview()

    def _set_open(self, is_open):
        for iid in self.tree.get_children():
            self.tree.item(iid, open=is_open)

    def expand_all(self):
        """Show the worksheets of every project."""
        self._set_open(True)

    def collapse_all(self):
        """Show only the project names."""
        self._set_open(False)

    def _clear_preview(self):
        self.table.delete(*self.table.get_children())
        self.table['columns'] = ()
        self.info_var.set('Select a worksheet on the left to see its data.')
        self._write_details('')

    def _on_option(self):
        sel = self.tree.selection()
        if sel:
            self._on_select()

    def _on_select(self, _event=None):
        sel = self.tree.selection()
        if not sel or sel[0] not in self.node:
            return
        pr, sh = self.node[sel[0]]
        self._write_details(self._details_text(pr))
        if sh is None:
            self.table.delete(*self.table.get_children())
            self.table['columns'] = ()
            self.info_var.set(pr.error or f'{pr.label}: {len(pr.sheets)} worksheet(s). Pick one to see its data.')
            return
        table, headers, n = core.build_table(pr, sh, self.short_var.get(), self.dates_var.get(), max_rows=PREVIEW_ROWS)
        cols = [f'c{i}' for i in range(len(headers))]
        self.table.delete(*self.table.get_children())
        self.table['columns'] = cols
        for c, (short, head) in zip(cols, headers):
            self.table.heading(c, text=head)
            w = max(90, min(240, 8 * len(head) + 24))
            self.table.column(c, width=w, minwidth=w, stretch=False, anchor='e')   # scroll sideways instead of squeezing
        for row in table.itertuples(index=False):
            self.table.insert('', 'end', values=[_fmt(x) for x in row])
        shown = f'first {n} of {sh.n_rows}' if sh.n_rows > n else f'all {n}'
        self.info_var.set(f'{pr.label} / {sh.key}{"  “" + sh.name + "”" if sh.name else ""}: '
                          f'{sh.n_columns} columns, {sh.n_rows} rows ({shown} rows shown)')

    def _details_text(self, pr):
        if pr.error:
            return f'{pr.label}\n\nCannot be read: {pr.error}\n'
        lines = [pr.summary(), f'found in: {pr.source}', '']
        if pr.missed:
            lines.append('Columns that could not be decoded (nothing is guessed):')
            for reason in sorted(set(pr.missed.values())):
                names = [k for k, r in pr.missed.items() if r == reason]
                lines.append(f'  {reason}: {", ".join(names[:12])}{" …" if len(names) > 12 else ""}')
            lines.append('')
        if pr.searched:
            lines += [f'{len(pr.searched)} dataset(s) found by search because their record header was not recognised '
                      '(start row 0 assumed):', '  ' + ', '.join(pr.searched[:12]) + (' …' if len(pr.searched) > 12 else ''), '']
        for w in pr.labels.warnings[:8]:
            lines.append(f'labels: {w}')
        return '\n'.join(lines).rstrip() + '\n'

    def _write_details(self, text):
        self.details.configure(state='normal')
        self.details.delete('1.0', 'end')
        self.details.insert('end', text)
        self.details.configure(state='disabled')

    # ------------------------------------------------------------------- export
    def browse_out(self):
        folder = filedialog.askdirectory(title='Choose the output folder', mustexist=False)
        if folder:
            self.out_var.set(folder)
            self._out_touched = True

    def open_out(self):
        out = self.out_var.get().strip()
        if out and Path(out).exists():
            open_folder(out)
        else:
            messagebox.showinfo('Output folder', 'The output folder does not exist yet; export something first.')

    def export_all(self):
        self._export([(pr, None) for pr in self.projects if not pr.error])

    def export_selected(self):
        sel = self.tree.selection()
        if not sel or sel[0] not in self.node:
            messagebox.showinfo('Export selected', 'Select a project or a worksheet in the list first.')
            return
        pr, sh = self.node[sel[0]]
        if pr.error:
            messagebox.showinfo('Export selected', f'{pr.label} cannot be read, so there is nothing to export.')
            return
        self._export([(pr, [sh] if sh is not None else None)])

    def _export(self, jobs):
        out = self.out_var.get().strip()
        if not out:
            messagebox.showwarning('Export', 'Choose an output folder first.')
            return
        if not jobs:
            messagebox.showinfo('Export', 'There is nothing to export.')
            return
        clash = [f'{pr.label}__{sh.key}.csv' for pr, sheets in jobs for sh in (pr.sheets if sheets is None else sheets)
                 if (Path(out) / f'{pr.label}__{sh.key}.csv').exists()]
        if clash and not messagebox.askyesno(
                'Overwrite?', f'{len(clash)} file(s) already exist in the output folder and will be replaced '
                              f'(for example {clash[0]}).\n\nContinue?'):
            return
        self.busy = True
        self._set_buttons()
        self.progress.configure(maximum=len(jobs), value=0)
        self._status('Exporting…')
        threading.Thread(target=self._export_worker, args=(jobs, out, self.short_var.get(), self.dates_var.get()),
                         daemon=True).start()

    def _export_worker(self, jobs, out, short, dates):
        total = 0
        for i, (pr, sheets) in enumerate(jobs, 1):
            try:
                total += len(core.export_project(pr, out, short, dates, sheets=sheets))
                self.events.put(('exported', i, len(jobs), pr.label, None, total))
            except Exception as exc:
                self.events.put(('exported', i, len(jobs), pr.label, f'{type(exc).__name__}: {exc}', total))
        self.events.put(('export_done', out, total))

    # -------------------------------------------------------- worker -> window
    def _poll(self):
        try:
            while True:
                self._handle(self.events.get_nowait())
        except queue.Empty:
            pass
        self.after(100, self._poll)

    def _handle(self, ev):
        kind = ev[0]
        if kind == 'scanned':
            _, path, found, err, i, n = ev
            self.progress.configure(value=i)
            if path not in self.files:                       # removed while it was being read
                return
            if err:
                status = f'⚠ cannot be read ({err})'
            elif not found:
                status = 'no Origin project found'
            else:
                n_sheets = sum(len(p.sheets) for p in found)
                status = f'{len(found)} project(s), {n_sheets} worksheet(s)' + (
                    ' — some could not be read' if any(p.error for p in found) else '')
            if self.files_tree.exists(path):
                self.files_tree.item(path, values=(status,))
            self.projects.extend(found)
            self._status(f'Read {i} of {n} file(s)…')
        elif kind == 'scan_done':
            self.busy = False
            self._rebuild_tree()
            n = sum(len(p.sheets) for p in self.projects)
            self._status(f'{len(self.projects)} project(s), {n} worksheet(s) ready.' if self.projects
                         else 'No Origin data found in the chosen files.')
        elif kind == 'exported':
            _, i, n, label, err, total = ev
            self.progress.configure(value=i)
            if err:
                messagebox.showerror('Export', f'{label}: {err}')
            self._status(f'Exported {i} of {n} project(s)…')
        elif kind == 'export_done':
            _, out, total = ev
            self.busy = False
            self._set_buttons()
            self._status(f'Done: {total} CSV file(s) written to {out}')
            if total and messagebox.askyesno('Export finished',
                                             f'{total} CSV file(s) written to\n{out}\n\nOpen the folder?'):
                open_folder(out)


def main():
    try:
        app = App()
    except tk.TclError as exc:                                # no display (e.g. a server without a screen)
        print(f'Cannot open a window: {exc}\nUse the command line instead: python -m origin_rescue FILE -o OUT_DIR')
        return 1
    app.mainloop()
    return 0


if __name__ == '__main__':
    sys.exit(main())
