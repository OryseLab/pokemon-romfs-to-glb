# Animations de matériau / visibilité Trinity (.tracm) : on en tire la
# visibilité des morceaux (queue femelle de Pikachu, lianes, flammes...) et
# les décalages d'UV des yeux (expressions).
import numpy as np
from fb import racine

def _bools(p, t, nb=0):
    """(images, 0/1) d'une piste booléenne. 1 : valeur fixe ; 2 : un bit par
    image ; 3 / 4 : images clés (16 / 8 bits) + un bit par image clé.
    Les bits sont rangés par OCTETS (bit faible = première image) : le
    vecteur compte des octets (on en trouve 3, 5, 7). Le jeu ne range les
    bits que jusqu'au dernier changement ; ensuite le morceau GARDE son
    dernier état. Avant (21/12/2026) : lus par mots de 16 bits, d'où des
    octets parasites ou du remplissage pris pour des images, et des
    morceaux cachés à tort (canon de Méga-Zygarde à la fin de
    rangeattack02_end). Méga-Aligatueur reste juste : ses bras changent
    bien aux mêmes images."""
    def bits_de(a, n, combien):
        octets = p.b[a:a + n]
        return np.array([(octets[k // 8] >> (k % 8)) & 1 for k in range(min(combien, n * 8))])
    if t == 1:
        return np.array([0.0], np.float32), np.array([1 if p.sc(0, 'B') else 0])
    if t == 2:
        a, n = p.vec(0)  # n = nombre d'octets
        bits = bits_de(a, n, n * 8)
        if not len(bits):
            return np.array([0.0], np.float32), np.array([1])
        # au-delà des bits rangés : le dernier état est gardé (une piste en
        # « STEP » garde de toute façon sa dernière clé)
        return np.arange(len(bits), dtype=np.float32), bits
    if t in (3, 4):
        a, n = p.vec(0)
        im = np.frombuffer(p.b[a:a + n * (2 if t == 3 else 1)], '<u2' if t == 3 else 'u1').astype(np.float32)
        a2, n2 = p.vec(1)  # n2 = nombre d'octets
        bits = bits_de(a2, n2, len(im))
        if len(bits) < len(im):  # bits manquants : dernier état gardé
            bits = np.concatenate([bits, np.repeat(bits[-1:] if len(bits) else [1], len(im) - len(bits))])
        return im, bits
    return None

def lire(b):
    r = racine(b)
    cfg = r.tab(0)
    images = cfg.sc(1, 'I') if cfg else 0
    ips = (cfg.sc(2, 'I') if cfg else 30) or 30
    vis, uv, seuls = {}, {}, {}
    for tr in r.vtab(1):
        chemin = tr.s_(0) or ''
        va = tr.tab(5)
        if va is not None and va.tab(2) is not None:
            info = va.tab(2)
            t = info.sc(0, 'B')
            p = info.tab(1)
            if t and p is not None:
                res = _bools(p, t, images)
                if res is not None and len(res[0]):
                    im, bits = res
                    garde = np.ones(len(bits), bool); garde[1:] = bits[1:] != bits[:-1]
                    vis[chemin] = (im[garde], bits[garde])
        ma = tr.tab(4)
        if ma is not None:
            for tm in ma.vtab(2):
                for an in tm.vtab(1):          # réglages à une seule valeur (intensité lumineuse d'un calque)
                    lst = an.tab(1)
                    vals = [(x.sc(0, 'f'), x.sc(1, 'f')) for x in (lst.vtab(0) if lst else [])]
                    if vals:
                        seuls.setdefault(tm.s_(0), {})[an.s_(0)] = vals
                for an in tm.vtab(2):
                    canaux = an.tab(1)
                    if canaux is None:
                        continue
                    pistes = []
                    for c in range(4):
                        lst = canaux.tab(c)
                        vals = [(x.sc(0, 'f'), x.sc(1, 'f')) for x in (lst.vtab(0) if lst else [])]
                        pistes.append(vals)
                    uv.setdefault(tm.s_(0), {})[an.s_(0)] = pistes
    return {'images': images, 'ips': ips, 'visibilite': vis, 'materiaux': uv, 'valeurs': seuls}
