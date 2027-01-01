# Lecture des archives Trinity (Écarlate/Violet, Légendes Z-A) :
#  - data.trpfd : liste des fichiers (hash du chemin) -> numéro de paquet
#  - data.trpfs : les paquets (.trpak) les uns à la suite des autres
#  - .trpak     : fichiers d'un paquet, compressés en Oodle (module « ooz »)
import struct
from fb import racine

def fnv64(s):
    h = 0xcbf29ce484222645
    for c in s.encode():
        h ^= c
        h = (h * 0x100000001b3) & 0xFFFFFFFFFFFFFFFF
    return h

def fichiers_paquet(data):
    """hash -> contenu décompressé, pour un paquet .trpak."""
    r = racine(data)
    a, n = r.vec(0)
    hs = struct.unpack_from('<%dQ' % n, data, a)
    out = {}
    for h, e in zip(hs, r.vtab(1)):
        typ = e.sc(1, 'b', -1)
        taille = e.sc(3, 'Q')
        brut = e.vbytes(4)
        if typ == 3:  # Oodle
            import ooz
            out[h] = ooz.decompress(brut, taille)
        elif typ in (-1, 0, 255):
            out[h] = bytes(brut)
        else:
            raise ValueError(f'compression {typ} non geree')
    return out

class Romfs:
    """Accès aux fichiers d'un romfs Trinity par leur chemin."""
    def __init__(self, dossier_arc):
        self.fd = open(dossier_arc + '/data.trpfd', 'rb').read()
        q = racine(self.fd)
        a, n = q.vec(0)
        hs = struct.unpack_from('<%dQ' % n, self.fd, a)
        infos = q.vtab(2)
        self.paquet_de = {h: infos[i].sc(0, 'Q') for i, h in enumerate(hs)}
        self.noms = q.vstr(1)
        self.tailles = [p.sc(0, 'Q') for p in q.vtab(3)]
        self.fs = open(dossier_arc + '/data.trpfs', 'rb')
        self.fs.seek(8)
        off = struct.unpack('<Q', self.fs.read(8))[0]
        self.fs.seek(off)
        r = racine(self.fs.read())
        a, n = r.vec(0); ph = struct.unpack_from('<%dQ' % n, r.b, a)
        a, n = r.vec(1); po = struct.unpack_from('<%dQ' % n, r.b, a)
        self.pos = dict(zip(ph, po))
        self._cache = {}

    def paquet(self, i):
        if i not in self._cache:
            if len(self._cache) > 8:
                self._cache.clear()
            self.fs.seek(self.pos[fnv64(self.noms[i])])
            self._cache[i] = fichiers_paquet(self.fs.read(self.tailles[i]))
        return self._cache[i]

    def existe(self, chemin):
        return fnv64(chemin) in self.paquet_de

    def lire(self, chemin):
        h = fnv64(chemin)
        if h not in self.paquet_de:
            return None
        return self.paquet(self.paquet_de[h]).get(h)
