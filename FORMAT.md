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
- A **dataset** is a 146-byte header block, short name at offset 88
  (`Book1_A`; `Book1_A@2` for sheet 2 of the book), followed by a block of
  values: float64, either 8 bytes per value or a 2-byte flag + 8 bytes
  (the reader takes the layout giving sensible numbers). Missing value
  marker: −1.23456789e−300.
- **Long names and units** are stored in the window section: for each
  worksheet column, a 503-byte (4.3024) or 493-byte (4.2946) header with
  the column letter at offset 18, followed by a text block
  `long name\r\nunits\r\ncomment@${…}`. Seen: "Cr content", "x (Nominal)",
  "x(EDX)", "DTmax". Units were empty in all 46 embedded graphs. **Not yet
  used by the reader.**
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

Date columns are numbers: 2460599 = 16.10.2024 (astronomical Julian date
at 00:00 minus 0.5); time of day as a fraction of a day (0.511933 =
12:17:11); durations likewise (1 s = 1.157e−5). Checked against the CSV
date and time text.

### 3.4 Verification summary

| File | Check | Result |
|---|---|---|
| SPS_Data.opju (4.3445) | 60 numeric columns vs the instrument's CSV exports | equal in every row |
| Powder.opju (4.3721) | `Book2_A` = Mastersizer size-class edges 0.01 … 3500, 10000 µm | exact |
| Powder.opju | distributions sum to 100 %; D10/D50/D90 vs preview table | 100.00 ± 0.02; within 1–2 % |
| MH_20250321.opju (4.3721) | sheet 6 field and moment vs the worksheet preview image | equal to displayed precision, incl. the empty first row |
| MH_20250321.opju | field ±40,000 Oe, moment saturates symmetrically ±14.12, T = 300.0 K | yes |
| SPS_results_NdCu.opju (4.3721) | time column starts 14:58:00, steps 1 s, as in the preview | yes |

Not decoded: text columns, and objects that are not worksheet columns
(tables, connectors; some are found by search and labelled `searched`).

Open point: in sheet 6 of the M(H) file, column C (a formula column,
`Col("Moment")…`) is 0.9477 × the displayed values in every row. Possibly
stored values computed with an older constant; not resolved.

## 4. Prior work

- liborigin (GPL) reads `.opj`; used by LabPlot and SciDAVis. Not used here.
- Quantized v0.3.0 (github.com/pquarterman17/quantized) announces a
  clean-room reader for `.opj` and `.opju` with "LEB128 varint record
  framing". Its code was not read for this work.
