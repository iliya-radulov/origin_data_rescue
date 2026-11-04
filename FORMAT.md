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
| predictors | FCM and DFCM hash tables, 2¹² entries each, reset per column | see below |
| hashes | FCM `h = ((h<<6) ^ (v>>48)) & mask`; DFCM `h = ((h<<2) ^ ((v−last)>>40)) & mask` | the published ones |
| codes | 4 bits per value, two per byte, low nibble first; bit 3 = DFCM | |
| residual bytes | bits 0–2 → 0, 1, 2, 3, 5, 6, 7, 8 bytes (little-endian low bytes of value XOR prediction) | zero runs decode only with this mapping |

How the table size was pinned down: in `Powder.opju` column `Book2_A`,
value 89 (859 µm) is decoded from a DFCM slot written at value 76 (a hash
collision). It comes out exactly 859 only with the published hash and a
12-bit table; 11 bits breaks this column, 13–14 bits break others.

### 3.2 Column record

```
<len><name> … 0a 05 <rows allocated> [<first row> 00 00] [ff ff <n> 00] <L> 0c <FPC data>
```

- n = (L + 1) // 2 values; Origin stores only filled rows.
- `<first row>` (0-based, optional): stored values start there; the
  rows before are empty. Verified: in `MH_20250321.opju` the moment column
  of sheet 6 is blank in row 1 in the preview and has first row = 1.
- `ff ff <n> 00` (optional): stored count, equal to n where present.
- **Variants not decoded yet:**
  - Powder distributions: `0a 05 65 ff ff 38 01 70 00 ff ff 2c 00 08 64 4f 0c`
    (two `ff ff` fields, meaning unknown). The FPC block is found by
    search and decodes correctly (sums to 100 %), but its start row is not
    known: the reader labels such columns `searched`.
  - **Segmented columns**: the count says e.g. 1921 values, but the block
    is a sequence of segments. In SPS `Book2_E`:
    `ff ff 81 0f 00 96 09 23 40 6f 40 15 0c <FPC x 11>` — `40 6f 40` are
    the top bytes of 250.0 (the pyrometer temperature) and `96 09` = 1174
    looks like a repeat count. Hypothesis: runs of a constant value plus
    FPC chunks. The reader reports these as `other encoding`.
- Text columns (dates, labels) not decoded.

### 3.3 Verification on the sample files

| File | Check | Result |
|---|---|---|
| Powder.opju | `Book2_A` = Mastersizer size-class edges 0.01 … 3500, 10000 µm (102 values) | exact |
| Powder.opju | volume distributions B, C, H, I, J, K, M sum to 100 % | 100.00 ± 0.02 |
| MH_20250321.opju | sheet 6 field and moment vs the worksheet preview image | equal to displayed precision, incl. the empty first row |
| MH_20250321.opju | field ±40,000 Oe, moment saturates symmetrically ±14.12, T = 300.0 K | yes |
| SPS_results_NdCu.opju | `Book2_C` (time of day) starts 14:58:00 and steps 1 s, as in the preview | yes |

Open point: in sheet 6 of the M(H) file, column C (a formula column,
`Col("Moment")…`) is 0.9477 × the displayed values in every row. Possibly
stored values computed with an older constant; not resolved.

## 4. Prior work

- liborigin (GPL) reads `.opj`; used by LabPlot and SciDAVis. Not used here.
- Quantized v0.3.0 (github.com/pquarterman17/quantized) announces a
  clean-room reader for `.opj` and `.opju` with "LEB128 varint record
  framing". Its code was not read for this work.
