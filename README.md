# origin_data_rescue

Read the numeric data of Origin projects without Origin and without
Windows: old `.opj` files, new `.opju` files, and Origin graphs embedded
in PowerPoint, Word or Excel files. Export to CSV.

Status: **early, experimental.** Pure Python, written from scratch from
the files themselves (see `FORMAT.md` for what is known and how it was
verified).

| Source | Numeric columns | Long names / units / comments | Text cells |
|---|---|---|---|
| `.opj` (file versions 4.2946, 4.3024) | yes | yes (with the import file path) | no |
| Graphs embedded in .pptx / .docx / .xlsx | yes (also the older 4.2946 graphs) | yes, where a workbook is embedded | no |
| `.opju` (file versions 4.3445, 4.3721) | yes (FPC chunks, runs, empty rows) | yes, plus sheet names and date/time formats | no |

Checked against independent values, among them the instrument's own CSV
exports for an SPS project (60 numeric columns equal in every row; all 69
long names and units equal to the CSV header and units rows). Every column
the reader cannot decode is listed with the reason; nothing is guessed.
Objects found without a recognised record header are labelled
"searched" (start row 0 assumed).

## Use: the window

```bash
pip install -r requirements.txt
python -m origin_rescue            # no file names: opens the window
```

1. **Add files…** (or **Add folder…**, which also searches sub-folders): `.opj`, `.opju`, and PowerPoint / Word /
   Excel files with Origin graphs. Every file is listed with what was found in it; files that cannot be read are
   reported and do not stop the others.
2. Pick a **worksheet** on the left to see its first 300 rows (long names and units as headers); the **Details**
   tab lists the columns that could not be decoded and why. Nothing is guessed.
3. Choose the **output folder** (by default `origin_export` next to the first file), tick the options if you want
   column letters instead of long names or dates written as text, and press **Export everything to CSV**, or
   **Export selected only** for one worksheet or project. Existing files are never replaced without asking.

The window only uses the Python standard library (tkinter; on Linux the package `python3-tk` may have to be
installed). On Windows `origin_rescue_gui.pyw` can be double-clicked. It writes exactly the same files as the
command line (checked byte for byte on real projects).

To make a stand-alone program that needs no Python (build it on the system you want it for; a Windows program has
to be built on Windows):

```bash
pip install pyinstaller
pyinstaller --windowed --name OriginDataRescue origin_rescue_gui.pyw
```

## Use: the command line

```bash
python -m origin_rescue project.opju slides.pptx -o export/
```

One CSV per worksheet (`Book1_A@2` = book Book1, column A, sheet 2). The
header of each column is its **long name** (`Temperature (K)`, `AV Pyro top
[°C]`) where the project has one, else the column letter (`--short-names`
always uses letters). A JSON file per project (`<name>__labels.json`) lists
for every column the short name, long name, units, comment, import file and
number format, and the sheet names. `--dates` writes date and time columns
as ISO text (`2024-10-16`, `12:17:11`) using their stored number format.

```python
from origin_rescue import projects, read, read_labels
for label, data in projects('project.opju'):
    columns, not_decoded, version, how = read(data)
    labels = read_labels(data)       # labels.columns['Book1_A'].long_name, .units, ...
```

## Tests

```bash
python -m pytest                                   # codec, labels, export logic (no data needed)
xvfb-run python -m pytest                          # on a server without a screen: also the window tests
ORIGIN_SAMPLES=/path/to/samples python -m pytest   # plus checks on real files
```

The real-file checks compare against values independent of this reader
(instrument standard series, distributions summing to 100 %, the preview
images stored in the files). Sample files are not distributed.

## Legal note

This reads your own data from files Origin wrote; it does not use or
modify Origin. Interoperability is the purpose. Origin and OriginPro are
trademarks of OriginLab Corporation; this project is not affiliated with
or endorsed by OriginLab.

## References

- M. Burtscher, P. Ratanaworabhan, "FPC: A High-Speed Compressor for
  Double-Precision Floating-Point Data", IEEE Trans. Computers 58 (2009) 18–31.
- liborigin (GPL), the long-standing open reader for `.opj` — not used here.
- Quantized v0.3.0 announces another clean-room `.opj`/`.opju` reader —
  its code was not consulted.
