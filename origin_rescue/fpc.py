"""
FPC float64 codec as used in Origin .opju worksheet columns.

FPC is the published lossless compressor of Burtscher & Ratanaworabhan
("FPC: A High-Speed Compressor for Double-Precision Floating-Point Data",
IEEE Trans. Computers 58 (2009) 18-31). This is an implementation from
that paper; the variant details below were determined from real .opju
files (see FORMAT.md):

  - two predictors, FCM and DFCM, each a table of 2**12 entries;
    hashes  fcm:  h = ((h << 6) ^ (v >> 48)) & mask
            dfcm: h = ((h << 2) ^ ((v - last) >> 40)) & mask
  - one 4-bit code per value, two codes per byte, low nibble first;
    bit 3 set = DFCM prediction, clear = FCM prediction;
    bits 0-2 = number of residual bytes stored: 0,1,2,3,5,6,7,8
  - residual = value XOR prediction, stored little-endian, low bytes only
  - tables start empty (zero) for every chunk (a column can consist of
    several FPC chunks and run segments, see opju.py).
"""
import struct

M64 = (1 << 64) - 1
TABLE_BITS = 12
NBYTES = (0, 1, 2, 3, 5, 6, 7, 8)       # 3-bit code -> stored residual bytes
CODE = {n: i for i, n in enumerate(NBYTES)}


class _State:
    def __init__(self, bits=TABLE_BITS):
        self.mask = (1 << bits) - 1
        self.fcm = [0] * (self.mask + 1)
        self.dfcm = [0] * (self.mask + 1)
        self.fh = self.dh = self.last = 0

    def predictions(self):
        return self.fcm[self.fh], (self.dfcm[self.dh] + self.last) & M64

    def update(self, v):
        self.fcm[self.fh] = v
        self.fh = ((self.fh << 6) ^ (v >> 48)) & self.mask
        d = (v - self.last) & M64
        self.dfcm[self.dh] = d
        self.dh = ((self.dh << 2) ^ (d >> 40)) & self.mask
        self.last = v


def decode(buf, pos, n, bits=TABLE_BITS):
    """Decode n float64 values starting at buf[pos]. Returns (values, end);
    for odd n, end is after the residual bytes of the padding code."""
    st = _State(bits)
    out = []
    while len(out) < n:
        if pos >= len(buf):
            raise ValueError('FPC stream truncated')
        ctrl = buf[pos]
        pos += 1
        for half, nib in enumerate((ctrl & 15, ctrl >> 4)):
            k = NBYTES[nib & 7]
            if pos + k > len(buf):
                raise ValueError('FPC stream truncated')
            r = int.from_bytes(buf[pos:pos + k], 'little')
            pos += k
            fcm, dfcm = st.predictions()
            v = r ^ (dfcm if nib & 8 else fcm)
            st.update(v)
            out.append(struct.unpack('<d', v.to_bytes(8, 'little'))[0])
            if len(out) == n:
                if half == 0:                         # odd count: skip the padding code's bytes
                    pos += NBYTES[(ctrl >> 4) & 7]
                break
    return out, pos


def encode(values, bits=TABLE_BITS):
    """Reference encoder (for tests): writes the format decode() reads. An
    odd count is padded with a zero-byte code (what Origin itself writes as
    padding is not known)."""
    st = _State(bits)
    out = bytearray()
    codes, payload = [], []
    for x in values:
        v = struct.unpack('<Q', struct.pack('<d', x))[0]
        fcm, dfcm = st.predictions()
        best = None
        for use_d, pred in ((False, fcm), (True, dfcm)):
            r = v ^ pred
            k = next(k for k in NBYTES if r < (1 << (8 * k)) or k == 8)
            if best is None or k < best[0]:
                best = (k, use_d, r)
        k, use_d, r = best
        codes.append((8 if use_d else 0) | CODE[k])
        payload.append(r.to_bytes(8, 'little')[:k])
        st.update(v)
    if len(codes) % 2:
        codes.append(0)
        payload.append(b'')
    for i in range(0, len(codes), 2):
        out.append(codes[i] | (codes[i + 1] << 4))
        out += payload[i] + payload[i + 1]
    return bytes(out)
