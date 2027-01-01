# Lecture des archives GARC (« CRAG ») de la 3DS (Ultra-Soleil/Ultra-Lune) et
# décompression LZ11, utilisée par la plupart de leurs fichiers.
import glob
import os
import struct


def trouver(jeu, *archive):
    """Archive d'un jeu 3DS : dans son dossier, ou dans le sous-dossier au numéro de titre. None si absente."""
    return next((x for x in [os.path.join(jeu, *archive)] + sorted(glob.glob(os.path.join(jeu, '*', *archive))) if os.path.exists(x)), None)


class Garc:
    def __init__(self, chemin):
        self.f = open(chemin, 'rb')
        h = self.f.read(0x1C)
        assert h[:4] == b'CRAG', 'pas une archive GARC'
        taille_tete = struct.unpack_from('<I', h, 4)[0]
        self.debut_donnees = struct.unpack_from('<I', h, 0x10)[0]
        self.f.seek(taille_tete)
        # FATO : index -> position dans FATB
        fato = self.f.read(12)
        assert fato[:4] == b'OTAF'
        taille_fato, n = struct.unpack_from('<IH', fato, 4)
        self.f.seek(taille_tete + taille_fato)
        fatb = self.f.read(12)
        assert fatb[:4] == b'BTAF'
        taille_fatb, _total = struct.unpack_from('<II', fatb, 4)
        corps = self.f.read(taille_fatb - 12)
        self.entrees = []
        o = 0
        for _ in range(n):   # n fichiers ; _total compte aussi les sous-fichiers
            masque = struct.unpack_from('<I', corps, o)[0]; o += 4
            sous = []
            for b in range(32):
                if masque & (1 << b):
                    deb, fin, lg = struct.unpack_from('<III', corps, o); o += 12
                    sous.append((deb, lg))
            self.entrees.append(sous)

    def __len__(self):
        return len(self.entrees)

    def lire(self, i, k=0):
        deb, lg = self.entrees[i][k]
        self.f.seek(self.debut_donnees + deb)
        d = self.f.read(lg)
        if d[:1] == b'\x11':
            try:
                return lz11(d)
            except Exception:
                return d
        return d

def lz11(d):
    """Décompression LZ11 (Nintendo)."""
    taille = d[1] | (d[2] << 8) | (d[3] << 16)
    p = 4
    if taille == 0:
        taille = struct.unpack_from('<I', d, 4)[0]; p = 8
    out = bytearray()
    while len(out) < taille:
        drapeaux = d[p]; p += 1
        for bit in range(8):
            if len(out) >= taille:
                break
            if not (drapeaux & (0x80 >> bit)):
                out.append(d[p]); p += 1
                continue
            b0 = d[p]
            ind = b0 >> 4
            if ind == 0:
                n = (((b0 & 0xF) << 4) | (d[p + 1] >> 4)) + 0x11
                dist = (((d[p + 1] & 0xF) << 8) | d[p + 2]) + 1
                p += 3
            elif ind == 1:
                n = (((b0 & 0xF) << 12) | (d[p + 1] << 4) | (d[p + 2] >> 4)) + 0x111
                dist = (((d[p + 2] & 0xF) << 8) | d[p + 3]) + 1
                p += 4
            else:
                n = ind + 1
                dist = (((b0 & 0xF) << 8) | d[p + 1]) + 1
                p += 2
            bloc = out[-dist:][:n]
            out += bloc * (n // dist) + bloc[:n % dist] if dist < n else bloc   # un motif plus court que la copie se répète
    return bytes(out)
