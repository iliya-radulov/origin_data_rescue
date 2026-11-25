"""A small made-up Origin project for tests that need no real files."""
import numpy as np

from origin_rescue import core
from origin_rescue.labels import Label, Labels


def make_project(label='demo', source='demo.opju'):
    cols = {
        'Book1_A': np.array([1.0, 2.0, 3.0, 4.0]),
        'Book1_B': np.array([10.5, 20.5, 30.5]),               # shorter column: padded with empty cells
        'Book1_C': np.array([5.0, 6.0, 7.0, 8.0]),
        'Book1_D': np.array([2460599.0, 2460600.0, np.nan, 2460601.0]),   # a date column
        'Book2_A': np.array([7.0, 8.0]),
        'Book2_B': np.array([0.25, 0.5]),
        'Book2_C@2': np.array([9.0]),
    }
    labels = Labels(
        columns={'Book1_B': Label(long_name='Temperature', units='K'),
                 'Book1_C': Label(long_name='Temperature', units='K'),         # same header twice
                 'Book1_D': Label(long_name='Date', number_format="dd'.'MM'.'yyyy")},   # column A has no label
        sheets={('Book1', 1): 'Measurements', ('Book2', 2): 'Second'})
    proj = core.Project(label=label, source=source, version='CPYUA test', columns=cols,
                        missed={'Book3_A': 'text cells'}, how={k: 'layout' for k in cols}, labels=labels)
    proj.sheets = [core.Sheet(book, sheet, c, labels.sheets.get((book, sheet)))
                   for (book, sheet), c in core.books(cols).items()]
    return proj
