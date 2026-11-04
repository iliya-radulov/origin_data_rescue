import math
import random

from origin_rescue import fpc


def _roundtrip(values):
    blob = fpc.encode(values)
    got, end = fpc.decode(blob, 0, len(values))
    assert all((math.isnan(a) and math.isnan(b)) or a == b for a, b in zip(got, values))
    if len(values) % 2 == 0:
        assert end == len(blob)


def test_roundtrip_smooth():
    _roundtrip([0.01 * 1.1384 ** i for i in range(102)])


def test_roundtrip_repeats_and_zeros():
    _roundtrip([0.0] * 50 + [1.5, 1.5, 2.0] * 20 + [-0.0, 0.0])


def test_roundtrip_random_odd_length():
    rnd = random.Random(1)
    _roundtrip([rnd.uniform(-1e6, 1e6) for _ in range(999)])


def test_roundtrip_special_values():
    _roundtrip([float('inf'), -float('inf'), 5e-324, 1.7976931348623157e308, float('nan')])
