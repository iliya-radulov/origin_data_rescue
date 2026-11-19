"""
Origin stores dates and times as plain numbers; the column's number format
(see labels.Label.number_format) says how to read them:

  date       days; 2460599 = 16.10.2024  (Origin date = Excel serial + 2415018)
  time       fraction of a day; 0.511933 = 12:17:11  (also used for durations)
  date+time  both in one number

Formats seen: dd'.'MM'.'yyyy (date), HH':'mm':'ss (time).
"""
import numpy as np
import pandas as pd

ORIGIN_EPOCH_OFFSET = 2415018        # Origin date number of 1899-12-30 + 0 (Excel serial 0)


def kind(number_format):
    """'date', 'time', 'datetime' or None for an Origin number format string."""
    if not number_format:
        return None
    has_date = any(t in number_format for t in ('yy', 'dd', 'DD'))
    has_time = any(t in number_format for t in ('HH', 'hh', 'ss'))
    return 'datetime' if has_date and has_time else 'date' if has_date else 'time' if has_time else None


def to_strings(values, number_format):
    """ISO text ('2024-10-16', '12:17:11', '2024-10-16 12:17:11') for a numeric
    column; NaN stays empty. Time is rounded to the second. None if the
    format is not a date/time format."""
    k = kind(number_format)
    if k is None:
        return None
    v = np.asarray(values, float)
    out = np.full(len(v), '', dtype=object)
    ok = np.isfinite(v)
    if k == 'time':
        secs = np.rint(v[ok] * 86400).astype(np.int64)
        h, rem = divmod(secs, 3600)
        m, s = divmod(rem, 60)
        out[ok] = [f'{a:02d}:{b:02d}:{c:02d}' for a, b, c in zip(h, m, s)]
    else:
        ts = pd.to_datetime(v[ok] - ORIGIN_EPOCH_OFFSET, unit='D', origin='1899-12-30').round('s')
        out[ok] = ts.strftime('%Y-%m-%d' if k == 'date' else '%Y-%m-%d %H:%M:%S')
    return out
