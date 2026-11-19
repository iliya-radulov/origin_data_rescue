"""origin_rescue: read the numeric data of Origin projects without Origin."""
from . import opj, opju
from .containers import projects
from .labels import Label, Labels, read_labels

__version__ = '0.1.0'


def read(data):
    """({name: values}, {name: reason not decoded}, format version,
    {name: how found}) of one project. 'how' is 'layout' (record parsed)
    or 'searched' (.opju only: header not recognised, start row 0 assumed)."""
    if opju.is_opju(data):
        cols, missed, how = opju.datasets(data, with_layout=True)
        return cols, missed, opju.version(data), how
    if opj.is_opj(data):
        cols = opj.datasets(data)
        return cols, {}, opj.version(data), {k: 'layout' for k in cols}
    raise ValueError('not an Origin project')
