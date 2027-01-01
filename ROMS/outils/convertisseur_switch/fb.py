# Lecteur FlatBuffers minimal (lecture seule) : les fichiers .gfbmdl et .gfbanm
# de Game Freak sont des FlatBuffers ; on évite une dépendance à flatc.
import struct
class T:
    def __init__(s, b, pos):
        s.b, s.pos = b, pos
        vt = pos - struct.unpack_from('<i', b, pos)[0]
        s.vlen = struct.unpack_from('<H', b, vt)[0]
        s.vt = vt
    def _off(s, i):
        o = 4 + 2 * i
        return struct.unpack_from('<H', s.b, s.vt + o)[0] if o < s.vlen else 0
    def has(s, i): return s._off(i) != 0
    def sc(s, i, fmt, d=0):
        o = s._off(i)
        return struct.unpack_from('<' + fmt, s.b, s.pos + o)[0] if o else d
    def st(s, i, fmt):  # struct en ligne
        o = s._off(i)
        return struct.unpack_from('<' + fmt, s.b, s.pos + o) if o else None
    def _ind(s, i):
        o = s._off(i)
        if not o: return None
        p = s.pos + o
        return p + struct.unpack_from('<I', s.b, p)[0]
    def tab(s, i):
        p = s._ind(i)
        return T(s.b, p) if p is not None else None
    def s_(s, i):
        p = s._ind(i)
        if p is None: return None
        n = struct.unpack_from('<I', s.b, p)[0]
        return s.b[p + 4:p + 4 + n].decode('utf-8', 'replace')
    def vec(s, i):  # (début des éléments, nombre)
        p = s._ind(i)
        if p is None: return (0, 0)
        return (p + 4, struct.unpack_from('<I', s.b, p)[0])
    def vtab(s, i):
        a, n = s.vec(i)
        out = []
        for k in range(n):
            q = a + 4 * k
            out.append(T(s.b, q + struct.unpack_from('<I', s.b, q)[0]))
        return out
    def vstr(s, i):
        a, n = s.vec(i)
        out = []
        for k in range(n):
            q = a + 4 * k; p = q + struct.unpack_from('<I', s.b, q)[0]
            m = struct.unpack_from('<I', s.b, p)[0]
            out.append(s.b[p + 4:p + 4 + m].decode('utf-8', 'replace'))
        return out
    def vbytes(s, i, size=1):
        a, n = s.vec(i)
        return s.b[a:a + n * size]
def racine(b):
    return T(b, struct.unpack_from('<I', b, 0)[0])
