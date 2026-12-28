# AES-256 in plain Python (FIPS 197): one block at a time, slowly. Picoware's firmware
# has AES built in (cryptolib), so this is for a firmware without it and for a computer,
# where the tests and the tools run. crypt.aes() picks. Pure logic.
_SB = _X2 = None


def _tables():
    global _SB, _X2
    sb, p, q = bytearray(256), 1, 1
    while True:
        p = (p ^ (p << 1) ^ (0x1B if p & 0x80 else 0)) & 0xFF
        q ^= q << 1
        q ^= q << 2
        q ^= q << 4
        q &= 0xFF
        if q & 0x80:
            q ^= 0x09
        x = q ^ (q << 1 | q >> 7) ^ (q << 2 | q >> 6) ^ (q << 3 | q >> 5) ^ (q << 4 | q >> 4)
        sb[p] = (x ^ 0x63) & 0xFF
        if p == 1:
            break
    sb[0] = 0x63
    _SB = bytes(sb)
    _X2 = bytes(((a << 1) ^ (0x1B if a & 0x80 else 0)) & 0xFF for a in range(256))


class Aes:
    def __init__(self, key):
        if _SB is None:
            _tables()
        w, sb, rc = bytearray(key) + bytearray(208), _SB, 1
        for i in range(32, 240, 4):
            t = w[i - 4:i]
            if i % 32 == 0:
                t = bytes((sb[t[1]] ^ rc, sb[t[2]], sb[t[3]], sb[t[0]]))
                rc = _X2[rc]
            elif i % 32 == 16:
                t = bytes(sb[x] for x in t)
            for j in range(4):
                w[i + j] = w[i - 32 + j] ^ t[j]
        self.w = bytes(w)

    def encrypt(self, data):
        out = bytearray(data)
        w, sb, x2 = self.w, _SB, _X2
        for at in range(0, len(out), 16):
            s = [out[at + i] ^ w[i] for i in range(16)]
            for r in range(16, 240, 16):
                t = (sb[s[0]], sb[s[5]], sb[s[10]], sb[s[15]], sb[s[4]], sb[s[9]], sb[s[14]],
                     sb[s[3]], sb[s[8]], sb[s[13]], sb[s[2]], sb[s[7]], sb[s[12]], sb[s[1]],
                     sb[s[6]], sb[s[11]])
                if r == 224:
                    s = [t[i] ^ w[r + i] for i in range(16)]
                    break
                for c in (0, 4, 8, 12):
                    a, b, d, e = t[c], t[c + 1], t[c + 2], t[c + 3]
                    x = a ^ b ^ d ^ e
                    s[c] = a ^ x ^ x2[a ^ b] ^ w[r + c]
                    s[c + 1] = b ^ x ^ x2[b ^ d] ^ w[r + c + 1]
                    s[c + 2] = d ^ x ^ x2[d ^ e] ^ w[r + c + 2]
                    s[c + 3] = e ^ x ^ x2[e ^ a] ^ w[r + c + 3]
            out[at:at + 16] = bytes(s)
        return bytes(out)
