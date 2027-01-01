# Lecture des animations .gfbanm (Épée/Bouclier) : pistes par os
# (échelle, rotation, translation), d'après le format décrit par Switch Toolbox.
import math
import struct
import numpy as np
from fb import racine

def _fnv64(s):
    # hash FNV-1a 64 bits : c'est ainsi que l'archive .gfpak stocke les noms
    h = 0xcbf29ce484222645
    for c in s.encode():
        h ^= c
        h = (h * 0x100000001b3) & 0xFFFFFFFFFFFFFFFF
    return h

def noms_possibles(modeles, bases):
    """hash -> nom d'animation, à partir des modèles de noms connus."""
    # le hash porte sur le chemin complet : bin/pokemon/<dossier>/anm/<nom>
    out = {}
    for t in modeles:
        for dossier in bases:
            for base in bases:
                n = t.replace('pmXXXX_00', base)
                out[_fnv64(f'bin/pokemon/{dossier}/anm/{n}')] = n
    return out

_ECHELLE_Q = 1 / (0x399E * math.sqrt(2.0))
_SWZ = [(0, 3, 2, 1), (3, 0, 2, 1), (3, 2, 0, 1), (3, 2, 1, 0)]

def _s15(u):
    signe = (u >> 14) & 1
    u &= 0x3FFF
    return u - 0x4000 if signe == 0 else u

def _quat(x, y, z):
    # quaternion compressé sur 48 bits : 3 composantes de 15 bits + indice de
    # la composante manquante (recalculée car le quaternion est unitaire)
    cq = x | (y << 16) | (z << 32)
    extra = cq & 7
    num = cq >> 3
    a = _s15((num >> 30) & 0x7FFF) * _ECHELLE_Q
    b = _s15((num >> 15) & 0x7FFF) * _ECHELLE_Q
    c = _s15(num & 0x7FFF) * _ECHELLE_Q
    q = [math.sqrt(max(0.0, 1 - a * a - b * b - c * c)), a, b, c]
    m = _SWZ[extra & 3]
    r = [q[m[0]], q[m[1]], q[m[2]], q[m[3]]]  # x, y, z, w
    if extra >> 2:
        r = [-v for v in r]
    return r

def _piste(tab_bone, i_type, i_val, nb_images, quat):
    """Renvoie (images, valeurs) ou None. Types : 1 fixe, 2 par image, 3 images 16 bits, 4 images 8 bits."""
    t = tab_bone.sc(i_type, 'B')
    if not t:
        return None
    p = tab_bone.tab(i_val)
    if p is None:
        return None
    taille = 6 if quat else 12
    def valeurs(idx):
        a, n = p.vec(idx)
        if quat:
            v = [_quat(*struct.unpack_from('<3H', p.b, a + 6 * k)) for k in range(n)]
        else:
            v = [struct.unpack_from('<3f', p.b, a + 12 * k) for k in range(n)]
        return np.array(v, np.float32)
    if t == 1:
        v = p.st(0, '3H' if quat else '3f')
        if v is None:
            return None
        v = np.array([_quat(*v) if quat else v], np.float32)
        return np.array([0.0], np.float32), v
    if t == 2:
        v = valeurs(0)
        return np.arange(len(v), dtype=np.float32), v
    if t in (3, 4):
        a, n = p.vec(0)
        fmt = '<u2' if t == 3 else 'u1'
        images = np.frombuffer(p.b[a:a + n * (2 if t == 3 else 1)], fmt).astype(np.float32)
        v = valeurs(1)
        k = min(len(images), len(v))
        images, v = images[:k], v[:k]
        # le jeu répète la première et la dernière image (0,0,...,110,110) ;
        # le glTF exige des temps strictement croissants : on garde la
        # dernière valeur de chaque image répétée (sinon division par zéro
        # dans l'interpolation et membres déformés).
        garde = np.ones(k, bool)
        garde[:-1] = images[1:] != images[:-1]
        images, v = images[garde], v[garde]
        ordre = np.concatenate([[True], np.diff(images) > 0]) if len(images) else garde[:0]
        return images[ordre], v[ordre]
    return None

def lire(b):
    a = racine(b)
    cfg = a.tab(0)
    nb = cfg.sc(1, 'I') if cfg else 0
    ips = (cfg.sc(2, 'I') if cfg else 30) or 30
    pistes = {}
    bl = a.tab(1)
    for o in (bl.vtab(0) if bl else []):
        nom = o.s_(0)
        pistes[nom] = {'S': _piste(o, 1, 2, nb, False),
                       'R': _piste(o, 3, 4, nb, True),
                       'T': _piste(o, 5, 6, nb, False)}
    # pistes de matériau : changements d'expression (yeux, bouche) faits en
    # déplaçant la zone de texture affichée (ColorBaseU/V...)
    mats = {}
    ml = a.tab(2)
    for mt in (ml.vtab(0) if ml else []):
        vals = {}
        for mv in mt.vtab(2):
            pv = _piste_valeur(mv)
            if pv is not None:
                vals[mv.s_(0)] = pv
        if vals:
            mats[mt.s_(0)] = vals
    # visibilité des morceaux (lianes, flammes...) : par nom de groupe
    vis = {}
    gl = a.tab(3)
    for gr in (gl.vtab(0) if gl else []):
        pv = _piste_booleenne(gr, nb)
        if pv is not None:
            vis[gr.s_(0)] = pv
    return {'images': nb, 'ips': ips, 'os': pistes, 'materiaux': mats, 'visibilite': vis}

def _piste_booleenne(gr, nb):
    """(images, 0/1). 1 fixe ; 2 un bit par image rangé par paquets de 16 ;
    3 et 4 images (16 ou 8 bits) + un bit par image clé."""
    t = gr.sc(1, 'B')
    p = gr.tab(2)
    if not t or p is None:
        return None
    if t == 1:
        return np.array([0.0], np.float32), np.array([1 if p.sc(0, 'b') else 0])
    a, n = p.vec(0 if t == 2 else 1)
    mots = struct.unpack_from('<%dH' % n, p.b, a)
    if t == 2:
        total = max(1, nb or n * 16)
        bits = np.array([(mots[f // 16] >> (f % 16)) & 1 if f // 16 < n else 0 for f in range(total)])
        im = np.arange(total, dtype=np.float32)
    else:
        # 3 : images sur 16 bits ; 4 : images sur 8 bits (flamme de la bouche
        # de Dracaufeu Gigamax...). Lire du 16 bits ici donnait des temps absurdes.
        fa, fn = p.vec(0)
        if t == 4:
            im = np.frombuffer(p.b[fa:fa + fn], 'u1').astype(np.float32)
        else:
            im = np.array(struct.unpack_from('<%dH' % fn, p.b, fa), np.float32)
        bits = np.array([(mots[k // 16] >> (k % 16)) & 1 if k // 16 < n else 0 for k in range(fn)])
    # on ne garde que les changements
    garde = np.ones(len(bits), bool); garde[1:] = bits[1:] != bits[:-1]
    return im[garde], bits[garde]

def _piste_valeur(mv):
    """Piste d'un nombre : 1 fixe, 2 une valeur par image, 3 et 4 images (16 ou 8 bits) + valeurs."""
    t = mv.sc(1, 'B')
    p = mv.tab(2)
    if not t or p is None:
        return None
    def flottants(i):
        a, n = p.vec(i)
        return np.frombuffer(p.b[a:a + 4 * n], '<f4').astype(np.float32)
    if t == 1:
        return np.array([0.0], np.float32), np.array([p.sc(0, 'f')], np.float32)
    if t == 2:
        v = flottants(0)
        return np.arange(len(v), dtype=np.float32), v
    if t in (3, 4):
        # 4 : images sur 8 bits (animations de moins de 256 images). Ces pistes étaient perdues :
        # 3e œil et étoiles filantes de Solgaleo et Lunala, étoiles de Cosmovum...
        a, n = p.vec(0)
        im = np.frombuffer(p.b[a:a + (2 * n if t == 3 else n)], '<u2' if t == 3 else 'u1').astype(np.float32)
        v = flottants(1)
        k = min(len(im), len(v))
        im, v = im[:k], v[:k]
        garde = np.ones(k, bool); garde[:-1] = im[1:] != im[:-1]  # images répétées
        return im[garde], v[garde]
    return None
