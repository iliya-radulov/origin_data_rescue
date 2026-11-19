# What is known about the Origin file formats

Working notes from reverse engineering, with the evidence for each claim.
Determined from real files only: no Origin software was used or
disassembled, and no third-party reader code was read. "Verified" means
checked against values that are independent of this reader.

Sample files (not in the repository; owned by I. Radulov):

| File | Header | Content |
|---|---|---|
| `samples_Grenoble.opj` | `CPYA 4.3024 45 W64` | magnetometer runs (T, H, M) |
| `Hyst_TF_10_300_K.opj` | `CPYA 4.3024 45 W64` | hysteresis loops 10–300 K |
| `Powder.opju` | `CPYUA 4.3721 188` | laser-diffraction particle sizes (Malvern Mastersizer export) |
| `MH_20250321.opju` | `CPYUA 4.3721 188` | magnetometer M(H) loops, 300 K, ±4 T |
| `SPS_results_NdCu.opju` | `CPYUA 4.3721 188` | spark-plasma-sintering logs |
| `SPS_Data.opju` + `413/418/419.CSV` | `CPYUA 4.3445 200` | three SPS logs and the instrument's own CSV exports of them |
| 46 graphs embedded in two PowerPoint reports | `CPYA 4.2946 161` / `CPYA 4.3024 45 W32/W64` | ΔS(T), M(T), XRD, … |

## 1. Old format (`.opj`, header `CPYA`)

- First line: `CPYA <file version> <build> [W32|W64] #`, then `\n`.
- Then a sequence of blocks `[int32 size]['\n'][payload]['\n']`
  (size 0: no payload, no trailing `\n`).
- A **dataset** is a header block with the short name at offset 88
  (`Book1_A`; `Book1_A@2` for sheet 2 of the book): **146 bytes in version
  4.3024, 140 bytes in 4.2946**. It is followed by a block of values:
  float64, either 8 bytes per value or a 2-byte flag + 8 bytes (the reader
  takes the layout giving sensible numbers). Missing value marker:
  −1.23456789e−300.
  The 4.2946 projects were unreadable until the 140-byte header was
  recognised: nine embedded graphs in the two stay reports then gave 61
  more datasets (temperature sweeps 300 → 150 K with normalised moment,
  DTA curves, 2,700–2,900-point patterns).
- **Labels** (long name, units, comment). Per worksheet column there is a
  503-byte (4.3024) or 493-byte (4.2946) column header block with the short
  name at offset 18, followed by a block whose text up to `@${` is the label
  string `long name\r\nunits\r\ncomment` (trailing empty parts omitted;
  an empty label is `\r\n\0`). The rest of that block is an XML tree
  (`<ImportFile>`) holding the **path of the file the column was imported
  from**. Sheets of a workbook follow each other; between two sheets lie
  many layer blocks (gap of more than 4 blocks), which is how the sheet
  number is found. The workbook window header is a block of 150–400 bytes
  with the book name at offset 2 (the string `ORIGIN` is not always
  present, so the name is matched against the dataset names).
  Seen: "Temperature (K)", "Magnetic Field (Oe)", "Moment (emu)", "Cr
  content", "x (Nominal)", "x(EDX)". Graph-only embeddings (the data of a
  plotted curve without its workbook) have no column headers at all.
  Oddity: in `samples_Grenoble.opj` the second line is a number (the
  column's mean, written by an import script); a numeric second line is
  therefore reported as the comment, not as units.
- Graph axis titles are stored as text blocks in Origin's escape syntax,
  e.g. `\i(T\-(trans)) (K)`.

Verified: the Ni series' T_c, |ΔS| and ΔT_ad read from embedded graphs
agree with the values the NIMS database took from the published paper;
the peaks of the seven Cr ΔS(T) curves agree with NIMS to ±0.3 J/kg K.

## 2. Embedded graphs (PowerPoint, Word, Excel)

An Origin graph pasted into an Office file is an OLE object
(`ppt|word|xl/embeddings/oleObjectN.bin`, ProgID `Origin50.Graph`) whose
`Contents` stream is a complete old-format project (section 1).

## 3. New format (`.opju`, header `CPYUA`)

- First line `CPYUA <file version> <build>\n`. Not compressed as a whole
  (entropy 7.4 bits/byte, mostly from embedded PNG previews); names and
  text are plain.
- Records use compact encodings: LEB128 varints, length-prefixed strings
  (a dataset name is preceded by its length byte), zero-run suppression in
  fixed headers (not decoded).
- **Preview images**: each window has a PNG preview (~200 px wide),
  showing the first worksheet rows or the graph. Used here as independent
  ground truth.

### 3.1 Numeric columns: FPC

Column values are compressed with **FPC** (Burtscher & Ratanaworabhan,
IEEE Trans. Computers 58 (2009) 18). Details found:

| Item | Value | Evidence |
|---|---|---|
| predictors | FCM and DFCM hash tables, 2¹² entries each, reset for every FPC chunk | see below; 3.2 |
| hashes | FCM `h = ((h<<6) ^ (v>>48)) & mask`; DFCM `h = ((h<<2) ^ ((v−last)>>40)) & mask` | the published ones |
| codes | 4 bits per value, two per byte, low nibble first; bit 3 = DFCM | |
| residual bytes | bits 0–2 → 0, 1, 2, 3, 5, 6, 7, 8 bytes (little-endian low bytes of value XOR prediction) | zero runs decode only with this mapping |

How the table size was pinned down: in `Powder.opju` column `Book2_A`,
value 89 (859 µm) is decoded from a DFCM slot written at value 76 (a hash
collision). It comes out exactly 859 only with the published hash and a
12-bit table; 11 bits breaks this column, 13–14 bits break others.

### 3.2 Column record

```
<len><name> … 0a 05 <rows allocated> <groups>

groups, in order:
  <f> 00 00                  first f rows empty (seen at the start only)
  ff ff <c> 01  <segment>    c empty rows (one segment, tag 00)
  ff ff <c> 00  <segments>   c stored rows
  <segment>                  no group header: one segment is the whole column
segment:  <L varint> <tag> … n = (L + 1) // 2 rows
  tag 0c                     FPC chunk of n values (3.1); tables reset per chunk;
                             for odd n the padding code's bytes follow
  tag 9k + 8, k = 0…8        n copies of one value; its top k bytes follow
                             (trailing zero bytes dropped): 11 → 1, 1a → 2,
                             23 → 3, 50 → 8 bytes
  tag 64                     n copies of 0.0
  tag 65                     n missing values (probable, see below)
  tag 00                     n empty rows (inside an empty group)
```

`<rows allocated>` is the column's capacity, not its length. Trailing
`ff ff <c> 01` groups after the stored rows are empty rows at the end.

Evidence:
- **Run segments and FPC chunks**: `SPS_Data.opju` holds three SPS logs
  whose CSV exports (413/418/419.CSV, from the instrument software) were
  available. All 60 numeric columns (3 × 20, 3,635 rows) decode equal to
  the CSV in every row. Example, pyrometer column: `a8 04 23 40 6f 40` =
  276 × 250.0, then `05 0c …` = FPC chunk 250.1, 250.0, 250.2, then
  `08 50 <8 bytes>` = 4 × 250.1 — exactly the CSV.
  (One column, relative piston travel, was re-zeroed in Origin: decoded =
  CSV − first value, in all three logs.)
- **Empty groups and alignment**: in `Powder.opju` the distributions are
  `ff ff 38 01 70 00` (56 empty rows) + `ff ff 2c 00` (44 stored: `08 64` =
  4 × 0.0, `4f 0c` = 40 FPC values). With row r = bin ending at size edge
  A[r], D10/D50/D90 computed from the decoded columns reproduce the summary
  table in the file's preview image: 79/188/402 vs 78/190/400 µm (Rec1),
  107/270/535 vs 108/272/537 µm (Rec2).
- **First-row form**: in `MH_20250321.opju` sheet 6, the moment column is
  `01 00 00 ff ff 96 0a 00 ab 14 0c …` (row 1 empty, 1302 stored) and the
  preview shows row 1 blank.
- **Tag 65 = missing**: only seen in the cumulative curves of
  `Powder.opju`, covering the leading rows where the distribution is
  empty. Not checked against an independent value.

### 3.3 Dates and times

Date columns are numbers: 2460599 = 16.10.2024 (Excel serial + 2415018);
time of day as a fraction of a day (0.511933 = 12:17:11); durations likewise
(1 s = 1.157e−5). The column's number format string (`dd'.'MM'.'yyyy`,
`HH':'mm':'ss`) is stored in its record as `03 <len> <text>` and says which
it is. Checked against the CSV date and time text, all 1,214 rows.

### 3.4 Labels, sheet names, import files

Each column record starts `10 80 03 <ctr> 00 09|0b` (variant
`10 01 00 00 <ctr> 00 09|0b`); `<ctr>` is a running column number (global
across the project), `09` = record with an annotation tree (it holds the
`ImportFile` path), `0b` = without. The label is the last string in the
record of the form `<outer len> <inner len> <text> <end>`:

- `<end>` = NUL, inner len counts it (outer = inner + 1); or
- a 4-byte run `c1 20 01 00` standing for trailing spaces, inner len counts
  the text only (outer = inner + 5). Seen for "SV Temperature", "SV Force".

Text is UTF-8 (`°C`, `Größe`, `μm`) and `long name\r\nunits\r\ncomment`; the
three-line form is seen in Powder (`Volumen\r\n%\r\nw/o HREE`).

Records are assigned like this:
- **Window** (workbook): header `80 <1–4 bytes> 00 00 <book name>`, usually
  right after the window's preview PNG (`IEND`). Window order in the file
  differs from the order of the data (SPS_Data: Book4, Book2, Book3).
- **Sheet**: sheet name followed by `0a 00 10 01 09 _SEPD`, preceded by its
  length byte (names of any length occur). One per sheet, in tab order,
  before that sheet's first column record. Not found in SPS_results (4.3721):
  there each book is read as one sheet.
- **Column**: the k-th record of a sheet is the k-th dataset of that sheet
  (order of first appearance of its name in the data section). If a window
  or sheet has a different number of records and datasets, its labels are
  skipped and reported (SPS_results Book11: 15 records, 24 datasets).

The sheet names found: SPS_Data sheets are named after their CSV file (413,
418, 419); MH_20250321 has `ref`, `DCT7` … `DCT12` and
`20250321_MARS_DCT_12_RT_MH_102.38mg`.

Verified against independent values:
- SPS_Data: header row and units row of the SPS software's own CSV exports —
  **all 69 columns** (3 × 23) equal, long name and units;
- MH_20250321: sheet 6 = tab `DCT11`, columns Magnetic Field / Moment /
  M. Std. Err., as in the worksheet preview image stored in the file;
- Powder: `Größe (μm)`, `Volumen % w/o HREE`, `Rec1 %`, as in the preview
  tables.

Missing value marker −1.23456789e−300 also occurs in `.opju` columns
(MH_20250321) and is mapped to NaN.

### 3.5 Verification summary

| File | Check | Result |
|---|---|---|
| SPS_Data.opju (4.3445) | 60 numeric columns vs the instrument's CSV exports | equal in every row |
| Powder.opju (4.3721) | `Book2_A` = Mastersizer size-class edges 0.01 … 3500, 10000 µm | exact |
| Powder.opju | distributions sum to 100 %; D10/D50/D90 vs preview table | 100.00 ± 0.02; within 1–2 % |
| MH_20250321.opju (4.3721) | sheet 6 field and moment vs the worksheet preview image | equal to displayed precision, incl. the empty first row |
| MH_20250321.opju | field ±40,000 Oe, moment saturates symmetrically ±14.12, T = 300.0 K | yes |
| SPS_results_NdCu.opju (4.3721) | time column starts 14:58:00, steps 1 s, as in the preview | yes |

Not decoded: the text cells of text columns (their labels are read), and
objects that are not worksheet columns (tables, connectors; some are found by
search and labelled `searched`).

Open point: in sheet 6 of the M(H) file, column C (a formula column,
`Col("Moment")…`) is 0.9477 × the displayed values in every row. Possibly
stored values computed with an older constant; not resolved.

## 4. Prior work

- liborigin (GPL) reads `.opj`; used by LabPlot and SciDAVis. Not used here.
- Quantized v0.3.0 (github.com/pquarterman17/quantized) announces a
  clean-room reader for `.opj` and `.opju` with "LEB128 varint record
  framing". Its code was not read for this work.
