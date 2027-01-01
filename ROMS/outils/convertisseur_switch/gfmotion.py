# Animations des modèles Pokémon 3DS (GFMotion, structures reprises de SPICA).
# Chaque valeur est une courbe d'Hermite (valeur + pente). Le glTF ne connaît
# que le linéaire : on échantillonne donc chaque image, ce qui reproduit la
# courbe du jeu exactement aux images entières.
import struct
import numpy as np
from gfl2 import paquet, _L

def _cles(L, drap, nb):
    """Une composante : constante, absente ou liste d'images clés."""
    t = drap & 7
    if t == 3:
        return [(0, L.u('f'), 0.0)]
    if t not in (4, 5):
        return []
    n = L.u('I')
    images = [L.u('H' if nb > 0xFF else 'B') for _ in range(n)]
    while L.p & 3:
        L.p += 1
    if drap & 1:
        return [(images[k],) + L.u('ff') for k in range(n)]
    vs, vo, ps, po = L.u('ffff')
    out = []
    for k in range(n):
        a, b = L.u('HH')
        out.append((images[k], a / 65535 * vs + vo, b / 65535 * ps + po))
    return out

def _courbe(cles, nb, defaut):
    """Valeur à chaque image 0..nb (interpolation d'Hermite de SPICA)."""
    x = np.full(nb + 1, defaut, np.float64)
    if len(cles) == 1:
        x[:] = cles[0][1]
    if len(cles) < 2:
        return x
    f, v, p = np.array(cles, np.float64).T      # image, valeur, pente
    i = np.arange(nb + 1)
    g = np.searchsorted(f, i, 'right') - 1
    x = v[np.clip(g, 0, None)]
    k = np.flatnonzero((g >= 0) & (g < len(f) - 1) & (f[g] != i))
    g, d = g[k], i[k] - f[g[k]]
    w = d / (f[g + 1] - f[g])
    x[k] = v[g] + (v[g] - v[g + 1]) * (2 * w - 3) * w * w + (d * (w - 1)) * (p[g] * (w - 1) + p[g + 1] * w)
    return x

def _chaines(L, n):
    return [L.ch_octet() for _ in range(n)]

def _quat_axe(v):
    a = np.linalg.norm(v, axis=1) * 2
    q = np.zeros((len(v), 4)); q[:, 3] = 1
    ok = a > 0
    ax = v[ok] / np.linalg.norm(v[ok], axis=1, keepdims=True)
    q[ok, :3] = ax * np.sin(a[ok] / 2)[:, None]; q[ok, 3] = np.cos(a[ok] / 2)
    return q

def _quat_euler(r):
    # ordre Z·Y·X, comme le jeu (même convention qu'Épée)
    cx, sx = np.cos(r[:, 0] / 2), np.sin(r[:, 0] / 2)
    cy, sy = np.cos(r[:, 1] / 2), np.sin(r[:, 1] / 2)
    cz, sz = np.cos(r[:, 2] / 2), np.sin(r[:, 2] / 2)
    return np.stack([sx * cy * cz - cx * sy * sz, cx * sy * cz + sx * cy * sz,
                     cx * cy * sz - sx * sy * cz, cx * cy * cz + sx * sy * sz], 1)

def lire(d, squelette):
    """Un GFMotion -> même dictionnaire que gfbanm.lire (Épée)."""
    L = _L(d)
    L.u('I'); ns = L.u('I')
    sections = [L.u('III') for _ in range(ns)]
    L.p = sections[0][2]
    nb = L.u('I'); boucle = L.u('H') & 1; L.u('H')
    defaut = {o['nom']: o for o in squelette}
    out = {'images': nb, 'ips': 30, 'os': {}, 'materiaux': {}, 'visibilite': {}, 'boucle': bool(boucle)}
    im = np.arange(nb + 1, dtype=np.float32)
    for typ, _lg, adr in sections[1:]:
        L.p = adr
        if typ == 1:  # squelette
            n, lgn = L.u('Ii'); p = L.p; noms = _chaines(L, n); L.p = p + lgn
            for nom in noms:
                drap = L.u('I'); L.u('I')
                axe = (drap >> 31) == 0
                cl = []
                for _ in range(9):
                    cl.append(_cles(L, drap, nb)); drap >>= 3
                o = defaut.get(nom)
                if o is None:
                    continue
                base = list(o['S']) + list(o['R']) + list(o['T'])
                c = np.stack([_courbe(cl[k], nb, base[k]) for k in range(9)], 1)
                rot = c[:, 3:6]
                q = _quat_axe(rot) if axe else _quat_euler(rot)
                # une piste absente garde la pose de repos : inutile de l'écrire
                pis = {}
                if any(cl[0:3]): pis['S'] = (im, c[:, 0:3].astype(np.float32))
                if any(cl[3:6]): pis['R'] = (im, q.astype(np.float32))
                if any(cl[6:9]): pis['T'] = (im, c[:, 6:9].astype(np.float32))
                if pis:
                    out['os'][nom] = pis
        elif typ == 3:  # matériaux : défilement de texture (yeux, bouche)
            n, lgn = L.u('Ii'); unites = [L.u('I') for _ in range(n)]
            p = L.p; noms = _chaines(L, n); L.p = p + lgn
            for k, nom in enumerate(noms):
                for _ in range(unites[k]):
                    u = L.u('I'); drap = L.u('I'); L.u('I')
                    cl = []
                    for _ in range(5):
                        cl.append(_cles(L, drap, nb)); drap >>= 3
                    # pistes par unité de texture (la texture de couleur affichée
                    # n'est pas toujours l'unité 0 : bouche de Marshadow...)
                    v = out['materiaux'].setdefault(nom, {})
                    if cl[3]: v['TU%d' % u] = (im, _courbe(cl[3], nb, 0).astype(np.float32))
                    if cl[4]: v['TV%d' % u] = (im, _courbe(cl[4], nb, 0).astype(np.float32))
        elif typ == 6:  # visibilité des morceaux
            n, lgn = L.u('Ii'); p = L.p; noms = _chaines(L, n); L.p = p + lgn
            for nom in noms:
                bits = []
                octet = 0
                for i in range(nb + 1):
                    if i & 7 == 0:
                        octet = L.u('B')
                    bits.append((octet >> (i & 7)) & 1)
                out['visibilite'][nom] = (im, np.array(bits))
    return out

def lire_paquets(paquets, squelette):
    """Paquets d'animations (entrées +4..+7 du GARC) -> [(nom, anim)]."""
    res = []
    for ip, d in enumerate(paquets):
        if not d or d[:2] != b'PC':
            continue
        for k, m in enumerate(paquet(d)):
            if len(m) < 16 or struct.unpack_from('<I', m, 0)[0] != 0x00060000:
                continue
            try:
                res.append(('%s_%02d' % (NOMS_PAQUETS[ip], k), lire(m, squelette)))
            except Exception as e:  # une animation abîmée ne bloque pas le modèle
                print('   animation %d/%d ignorée : %s' % (ip, k, e))
    return res

# noms provisoires des 4 paquets (combat, Poké Récré, ...)
NOMS_PAQUETS = ['combat', 'recre', 'paquet3', 'paquet4']


def couleurs_animees(d):
    """Dans une animation : couleurs constantes (section 5) et images (section 3)
    des matières, à chaque image -> {matière: {'C0': [[r...], [v...], ...], 'TU0': [...]}}"""
    import gfl2
    L = gfl2._L(d)
    L.u('I')
    sections = [L.u('III') for _ in range(L.u('I'))]
    L.p = sections[0][2]
    nb, out = L.u('I'), {}
    for typ, _lg, adr in sections[1:]:
        if typ not in (3, 5):
            continue
        L.p = adr
        n, lgn = L.u('Ii')
        unites = [L.u('I') for _ in range(n)]
        p = L.p
        noms = _chaines(L, n)
        L.p = p + lgn
        for k, nom in enumerate(noms):
            v = out.setdefault(nom, {})
            for _ in range(unites[k]):
                q, drap = L.u('II')
                L.u('I')
                cl = []
                for _c in range(5 if typ == 3 else 4):
                    cl.append(_cles(L, drap, nb))
                    drap >>= 3
                if typ == 3:
                    for c, x, defaut in zip(('SU', 'SV', 'R', 'TU', 'TV'), cl, (1, 1, 0, 0, 0)):
                        if x:
                            v['%s%d' % (c, q)] = [round(float(y), 4) for y in _courbe(x, nb, defaut)]
                else:
                    c = [[round(float(y), 3) for y in _courbe(x, nb, 0)] if x else None for x in cl]
                    if any(c):
                        v['C%d' % q] = c           # une liste par composante ; None : valeur de repos
    return out
