"""
Checks on real Origin files. The files are not part of the repository;
set ORIGIN_SAMPLES to a folder containing them, otherwise these tests are
skipped. The expected values are independent of this reader:
  - Powder.opju (Malvern Mastersizer export): the size-class edges are the
    instrument's standard series; each volume distribution sums to 100 %;
    cumulative curves rise to 100 %.
  - MH_20250321.opju (magnetometer M(H) loop at 300 K, +-4 T): field and
    moment are symmetric, temperature constant.
  - SPS_Data.opju (Origin 4.3445): the three SPS logs 413/418/419.CSV,
    exported by the instrument software, are the reference.
  - .opj files: Origin 4.3024 projects with temperature / field / moment.
"""
import os
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from origin_rescue import projects, read

SAMPLES = Path(os.environ.get('ORIGIN_SAMPLES', '/nonexistent'))
MALVERN_EDGES_START = [0.01, 0.0114, 0.0129, 0.0147, 0.0167, 0.0189, 0.0215, 0.0244]
MALVERN_EDGES_END = [1850, 2100, 2390, 2710, 3080, 3500, 10000]


def load(name):
    path = SAMPLES / name
    if not path.exists():
        pytest.skip(f'{name} not available (set ORIGIN_SAMPLES)')
    (label, data), = list(projects(path))
    return read(data)


def test_powder_class_edges():
    cols, _, ver, _ = load('Powder.opju')
    assert ver.startswith('CPYUA 4.3721')
    a = cols['Book2_A']
    assert len(a) == 102
    assert np.allclose(a[:8], MALVERN_EDGES_START) and np.allclose(a[-7:], MALVERN_EDGES_END)


def test_powder_distributions_aligned_to_size_classes():
    """Each volume distribution: 100 rows (row r = bin ending at edge A[r]),
    sums to 100 %; D10/D50/D90 reproduce the summary table in the preview
    image stored in the file (Rec1 78/190/400, Rec2 108/272/537 um)."""
    cols, missed, _, how = load('Powder.opju')
    edges = cols['Book2_A']

    def d_values(v):
        cum = np.cumsum(np.nan_to_num(v)) / np.nansum(v) * 100
        return np.array([np.exp(np.interp(p, cum, np.log(edges[:len(cum)]))) for p in (10, 50, 90)])

    for c in 'BCHIJKM':
        v = cols[f'Book2_{c}']
        assert len(v) == 100 and how[f'Book2_{c}'] == 'layout', c
        assert abs(np.nansum(v) - 100) < 0.05, c
    assert np.allclose(d_values(cols['Book2_B']), [78, 190, 400], rtol=0.02)
    assert np.allclose(d_values(cols['Book2_J']), [108, 272, 537], rtol=0.02)
    for c in 'NOP':                                   # cumulative curves
        v = cols[f'Book2_{c}']
        f = v[np.isfinite(v)]
        assert np.all(np.diff(f) >= 0) and 99.8 < f[-1] < 100.1, c


def test_mh_loop():
    cols, _, _, _ = load('MH_20250321.opju')
    h, m, t = cols['A20250321MAR5_D'], cols['A20250321MAR5_E'], cols['A20250321MAR5_C']
    assert len(h) == 1253 and len(m) == 1253 and np.isnan(m[0])   # moment starts at row 2
    assert abs(h.max() - 40000) < 5 and abs(h.min() + 40000) < 5
    assert abs(np.nanmax(m) + np.nanmin(m)) < 0.05          # symmetric saturation
    assert np.nanmax(np.abs(t - 300)) < 0.1


@pytest.mark.parametrize('name', ['samples_Grenoble.opj', 'Hyst_TF_10_300_K.opj'])
def test_opj(name):
    cols, _, ver, _ = load(name)
    assert ver.startswith('CPYA 4.3024')
    assert len(cols) >= 10
    temps = [v for k, v in cols.items() if k.endswith('_C1')]
    assert temps and all(np.nanmin(v) > 1 and np.nanmax(v) < 400 for v in temps)


def test_mh_sheet6_matches_preview():
    """Values read off the worksheet preview image stored in the file."""
    cols, _, _, how = load('MH_20250321.opju')
    a, b = cols['A75sec_A@6'], cols['A75sec_B@6']
    # the preview shows rounded values
    assert np.allclose(a[:7], [-0.15748, -0.10124, 47.0254, 104.46689, 209.46223, 332.79169, 450.93587], atol=6e-6)
    assert np.isnan(b[0]) and np.allclose(b[3:8], [-1.92939, -1.53879, -1.22448, -0.89065, -0.56133], atol=6e-6)
    assert how['A75sec_B@6'] == 'layout'


def test_sps_results_time_and_run_length_columns():
    cols, missed, _, _ = load('SPS_results_NdCu.opju')
    t = cols['Book2_C']                       # time of day as fraction of a day
    assert len(t) == 1921 and abs(t[0] * 86400 - (14 * 3600 + 58 * 60)) < 1
    assert np.allclose(np.diff(t[:10]) * 86400, 1, atol=0.01)
    e = cols['Book2_E']                       # pyrometer, long runs of 250.0 (run-length segments)
    assert len(e) == 1921 and abs(e[0] - 250) < 0.5
    assert not missed


@pytest.mark.parametrize('book,csv', [('Book2', '413'), ('Book3', '418'), ('Book4', '419')])
def test_sps_data_equals_instrument_csv(book, csv):
    """SPS_Data.opju holds the three SPS log files 413/418/419.CSV (exported by
    the SPS software): every numeric column must equal the CSV, every row.
    Column S (relative piston travel) was re-zeroed in Origin: S = CSV - first value."""
    path = SAMPLES / f'{csv}.CSV'
    if not path.exists():
        pytest.skip(f'{csv}.CSV not available')
    cols, missed, _, how = load('SPS_Data.opju')
    table = pd.read_csv(path, sep=';', decimal=',', skiprows=[1], encoding='latin1')
    compared = 0
    for i, letter in enumerate('ABCDEFGHIJKLMNOPQRSTUVW'):
        try:
            truth = table.iloc[:, i].to_numpy(float)
        except ValueError:                    # date / time text in the CSV
            continue
        if letter == 'S':
            truth = truth - truth[0]
        v = cols[f'{book}_{letter}']
        assert len(v) == len(truth) and np.allclose(v, truth, rtol=0, atol=1e-9), letter
        assert how[f'{book}_{letter}'] == 'layout'
        compared += 1
    assert compared == 20
    date, time = cols[f"{book}_B"], cols[f"{book}_C"]   # Origin date number, fraction of a day
    d0 = pd.Timestamp(table.iloc[0, 1].split('.')[2] + '-' + table.iloc[0, 1].split('.')[1] + '-' + table.iloc[0, 1].split('.')[0])
    assert date[0] == d0.to_julian_date() - 0.5         # Origin: 2460599 = 16.10.2024
    h, m, s_ = map(int, table.iloc[0, 2].split(':'))
    assert abs(time[0] * 86400 - (h * 3600 + m * 60 + s_)) < 0.5
