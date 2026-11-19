"""
Labels (long name / units / comment), date conversion and the 4.2946 datasets.

The unit tests need no data. The checks on real files need ORIGIN_SAMPLES
(a folder with the sample projects; not distributed) and are skipped
otherwise. Reference values are independent of this reader:
  - SPS_Data.opju: the SPS software's own CSV exports 413/418/419.CSV (header
    row and units row) must equal the long names and units, for every column;
  - MH_20250321.opju: worksheet preview image stored in the file (tab DCT11,
    columns Magnetic Field / Moment / M. Std. Err.);
  - Powder.opju: preview of the Mastersizer table (Größe (μm), Volumen %).
"""
import os
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from origin_rescue import convert, labels as labels_mod, projects, read, read_labels

SAMPLES = Path(os.environ.get('ORIGIN_SAMPLES', '/nonexistent'))


def project(name, pick=None):
    path = SAMPLES / name
    if not path.exists():
        pytest.skip(f'{name} not available (set ORIGIN_SAMPLES)')
    found = list(projects(path))
    if pick:
        found = [(label, data) for label, data in found if label.endswith(pick)]
    (label, data), = found
    return data


# ------------------------------------------------------------------ unit tests
def test_parse_label_lines():
    lab = labels_mod.parse_label('Volumen\r\n%\r\nw/o HREE')
    assert (lab.long_name, lab.units, lab.comment) == ('Volumen', '%', 'w/o HREE')
    assert labels_mod.parse_label('x (Nominal)').units == ''
    assert labels_mod.parse_label('\r\n\x00').long_name == ''


def test_numeric_second_line_is_a_comment_not_a_unit():
    lab = labels_mod.parse_label('Temperature (K)\r\n300.0070496')
    assert lab.units == '' and lab.comment == '300.0070496'
    assert lab.header('C1') == 'Temperature (K)'


def test_header_appends_units_unless_already_in_name():
    assert labels_mod.parse_label('AV Pyro top\r\n°C').header('E') == 'AV Pyro top [°C]'
    assert labels_mod.parse_label('Temperature (K)\r\nK').header('E') == 'Temperature (K)'
    assert labels_mod.parse_label('').header('E') == 'E'


def test_label_string_variants():
    f = labels_mod._label_in
    assert f(b'\x00\x0a\x07\x06Datum\x00\x0a\x00\x80') == 'Datum'                          # NUL-terminated
    assert f(b'\x9a\x00\x12\x11AV Pyro top\r\n\xc2\xb0C\x00\x0a') == 'AV Pyro top\r\n°C'    # UTF-8 units
    # text followed by a 'trailing spaces' run instead of a NUL: inner length counts the text only
    assert f(b'\x9a\x00\x18\x13SV Temperature\r\n\xc2\xb0C\xc1\x20\x01\x00\x0a') == 'SV Temperature\r\n°C'
    assert f(b'\x03\x00\x00\x01\x02\x03') is None                                          # no label


def test_dates_and_times():
    assert convert.to_strings([2460599.0, np.nan], "dd'.'MM'.'yyyy").tolist() == ['2024-10-16', '']
    t = convert.to_strings([0.5119328703703704, 0.0, 1.5], "HH':'mm':'ss")
    assert t.tolist() == ['12:17:11', '00:00:00', '36:00:00']       # durations may exceed a day
    assert convert.to_strings([2460599.5], "dd'.'MM'.'yyyy HH':'mm':'ss").tolist() == ['2024-10-16 12:00:00']
    assert convert.to_strings([1.0], None) is None and convert.to_strings([1.0], '0.00') is None


# ------------------------------------------------------------ checks on real files
@pytest.mark.parametrize('book,csv', [('Book2', '413'), ('Book3', '418'), ('Book4', '419')])
def test_sps_labels_equal_instrument_csv_header_and_units(book, csv):
    path = SAMPLES / f'{csv}.CSV'
    if not path.exists():
        pytest.skip(f'{csv}.CSV not available')
    lab = read_labels(project('SPS_Data.opju'))
    assert not lab.warnings
    raw = pd.read_csv(path, sep=';', header=None, nrows=2, encoding='latin1', dtype=str)
    heads, units = raw.iloc[0].tolist(), raw.iloc[1].fillna('').tolist()
    for i, letter in enumerate('ABCDEFGHIJKLMNOPQRSTUVW'):
        got = lab.columns[f'{book}_{letter}']
        assert got.long_name == heads[i].strip() and got.units == units[i].strip(), letter


def test_sps_sheet_names_and_number_formats():
    lab = read_labels(project('SPS_Data.opju'))
    assert lab.sheets == {('Book2', 1): '413', ('Book3', 1): '418', ('Book4', 1): '419'}
    assert lab.columns['Book2_B'].number_format == "dd'.'MM'.'yyyy"
    assert lab.columns['Book2_C'].number_format == "HH':'mm':'ss"
    assert lab.columns['Book2_E'].number_format is None


def test_sps_dates_reproduce_csv_text():
    path = SAMPLES / '413.CSV'
    if not path.exists():
        pytest.skip('413.CSV not available')
    data = project('SPS_Data.opju')
    cols, _, _, _ = read(data)
    lab = read_labels(data)
    csv = pd.read_csv(path, sep=';', skiprows=[1], encoding='latin1', dtype=str)
    date = convert.to_strings(cols['Book2_B'], lab.columns['Book2_B'].number_format)
    time = convert.to_strings(cols['Book2_C'], lab.columns['Book2_C'].number_format)
    dur = convert.to_strings(cols['Book2_D'], lab.columns['Book2_D'].number_format)
    assert [d[8:10] + '.' + d[5:7] + '.' + d[:4] for d in date] == csv['Datum'].tolist()
    assert time.tolist() == csv['Zeit'].tolist() and dur.tolist() == csv['P.Zeit'].tolist()


def test_mh_sheet_titles_and_long_names():
    lab = read_labels(project('MH_20250321.opju'))
    assert [lab.sheets[('A75sec', i)] for i in range(1, 8)] == ['ref', 'DCT7', 'DCT8', 'DCT9', 'DCT10', 'DCT11', 'DCT12']
    assert [lab.columns[f'A75sec_{c}@6'].long_name for c in 'ABC'] == ['Magnetic Field', 'Moment', 'M. Std. Err.']
    assert lab.columns['A75sec_A@6'].source_file.endswith('20230711_SPS_sample6_demag_37.695mg.dat')
    assert not lab.warnings


def test_mh_missing_marker_is_nan():
    cols, _, _, _ = read(project('MH_20250321.opju'))
    v = cols['A75sec_F@6']
    assert np.isnan(v[0]) and not np.any(np.abs(np.nan_to_num(v) + 1.23456789e-300) < 1e-310)


def test_powder_labels_three_parts():
    lab = read_labels(project('Powder.opju')).columns
    assert (lab['Book2_A'].long_name, lab['Book2_A'].units) == ('Größe', '(μm)')
    assert (lab['Book2_B'].long_name, lab['Book2_B'].units, lab['Book2_B'].comment) == ('Volumen', '%', 'w/o HREE')
    assert (lab['Book2_N'].long_name, lab['Book2_N'].units) == ('Rec1', '%')


def test_count_mismatch_is_reported_not_guessed():
    path = SAMPLES / 'SPS_results_NdCu.opju'
    if not path.exists():
        pytest.skip('SPS_results_NdCu.opju not available')
    lab = read_labels(project('SPS_results_NdCu.opju'))
    assert any('Book11' in w and 'skipped' in w for w in lab.warnings)
    assert not any(k.startswith('Book11_') for k in lab.columns)


@pytest.mark.parametrize('name,token,long_name', [('Hyst_TF_10_300_K.opj', 'Book2_C2', 'Magnetic Field (Oe)'),
                                                  ('samples_Grenoble.opj', 'Book1_C3', 'Moment (emu)')])
def test_opj_labels_and_import_file(name, token, long_name):
    lab = read_labels(project(name))
    assert lab.columns[token].long_name == long_name
    assert lab.columns[token].source_file.endswith('.dat')
    assert not lab.warnings


def test_opj_numeric_second_line_goes_to_comment():
    lab = read_labels(project('samples_Grenoble.opj')).columns['Book1_C1']
    assert lab.long_name == 'Temperature (K)' and lab.units == '' and lab.comment == '299.9959106'


def test_embedded_workbook_labels():
    lab = read_labels(project('Results_second_stay.pptx', 'slide3_oleObject1')).columns
    assert (lab['Book1_A'].long_name, lab['Book1_B'].long_name) == ('x (Nominal)', 'x(EDX)')


def test_older_format_4_2946_datasets():
    """The 4.2946 projects use 140-byte dataset headers (4.3024: 146)."""
    ds = read(project('Results_first_stay.pptx', 'slide15_oleObject6'))[0]
    assert len(ds) == 10
    t = ds['Book1_C1']                              # temperature sweep 300 K -> 150 K
    assert len(t) == 2910 and abs(np.nanmax(t) - 300) < 0.1 and abs(np.nanmin(t) - 150) < 0.2
    m = ds['Book1_D']                               # normalised moment
    assert 0 <= np.nanmin(m) and np.nanmax(m) <= 1.0001
