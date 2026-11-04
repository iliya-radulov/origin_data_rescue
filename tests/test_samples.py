"""
Checks on real Origin files. The files are not part of the repository;
set ORIGIN_SAMPLES to a folder containing them, otherwise these tests are
skipped. The expected values are independent of this reader:
  - Powder.opju (Malvern Mastersizer export): the size-class edges are the
    instrument's standard series; each volume distribution sums to 100 %;
    cumulative curves rise to 100 %.
  - MH_20250321.opju (magnetometer M(H) loop at 300 K, +-4 T): field and
    moment are symmetric, temperature constant.
  - .opj files: Origin 4.3024 projects with temperature / field / moment.
"""
import os
from pathlib import Path

import numpy as np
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


def test_powder_distributions_sum_to_100():
    """The FPC part of each volume distribution sums to 100 %. These records
    use a header variant that is not parsed yet, so they are labelled
    'searched' (row alignment to the size classes not verified)."""
    cols, missed, _, how = load('Powder.opju')
    for c in 'BCHIJKM':
        assert abs(cols[f'Book2_{c}'].sum() - 100) < 0.05, c
        assert how[f'Book2_{c}'] == 'searched'
    for c in 'NOP':                           # cumulative curves: segmented encoding, not decoded yet
        assert 'other encoding' in missed[f'Book2_{c}'], c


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


def test_sps_time_column_and_partial_columns_rejected():
    cols, missed, _, _ = load('SPS_results_NdCu.opju')
    t = cols['Book2_C']                       # time of day as fraction of a day
    assert len(t) == 1921 and abs(t[0] * 86400 - (14 * 3600 + 58 * 60)) < 1
    assert np.allclose(np.diff(t[:10]) * 86400, 1, atol=0.01)
    assert 'Book2_E' in missed and 'other encoding' in missed['Book2_E']
