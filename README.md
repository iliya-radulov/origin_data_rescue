# origin_data_rescue

Read the numeric data of Origin projects without Origin and without
Windows: old `.opj` files, new `.opju` files, and Origin graphs embedded
in PowerPoint, Word or Excel files. Export to CSV.

Status: **early, experimental.** Pure Python, written from scratch from
the files themselves (see `FORMAT.md` for what is known and how it was
verified).

| Source | Numeric columns | Long names / units | Text columns |
|---|---|---|---|
| `.opj` (file versions 4.2946, 4.3024) | yes | not yet (location known) | no |
| Graphs embedded in .pptx / .docx / .xlsx | yes | not yet | no |
| `.opju` (file versions 4.3445, 4.3721) | yes (FPC chunks, runs, empty rows); dates and times as numbers | no | no |

Checked against independent values, among them the instrument's own CSV
exports for an SPS project (60 columns equal in every row). Every column
the reader cannot decode is listed with the reason; nothing is guessed.
Objects found without a recognised record header are labelled
"searched" (start row 0 assumed).

## Use

```bash
pip install -r requirements.txt
python -m origin_rescue project.opju slides.pptx -o export/
```

One CSV per worksheet (`Book1_A@2` = book Book1, column A, sheet 2).

```python
from origin_rescue import projects, read
for label, data in projects('project.opju'):
    columns, not_decoded, version, how = read(data)
```

## Tests

```bash
python -m pytest                                   # codec round-trip tests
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
