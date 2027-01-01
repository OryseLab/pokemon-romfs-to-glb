#!/usr/bin/env python3
"""Os étirés entre deux images clés (têtes de Pomdorochi, mains, lianes, langues...).

Dans le jeu, l'étirement d'un os ne passe pas à ses enfants. Dans le .glb, un nœud « <os>_ssc » placé entre les deux
porte l'échelle inverse du parent. Aux images clés, les deux s'annulent. Entre deux clés, le lecteur avance en ligne droite
sur chacun : à mi-chemin de 0,1 -> 1 et de 10 -> 1, on a 0,55 x 5,5 = 3, et cela se multiplie d'os en os.
On ajoute donc des clés au nœud « _ssc », juste assez pour que l'annulation tienne partout. Les clés du jeu ne changent pas.
"""
import numpy as np
import glb  # noqa: E402

VERSION = 1
ECART = 0.03          # étirement toléré entre deux clés
PROFONDEUR = 12       # un intervalle est coupé en 2^12 au plus


def _cles(ts, vs, tp, vp):
    """Nouvelles clés (t, v) du nœud « _ssc », ou None si rien à corriger."""
    f = lambda t, k, v: np.array([np.interp(t, k, v[:, i]) for i in range(3)]).T
    T = np.union1d(ts, tp).astype(float)
    S, P = f(T, ts, vs), f(T, tp, vp)
    bon = (np.abs(S * P - 1) < .05).all(-1)                # l'annulation est voulue par le jeu
    if len(T) < 2 or not bon.any():
        return None
    t2, v2, touche = [T[0]], [S[0]], False

    def coupe(ta, a, pa, tb, b, pb, n):
        nonlocal touche
        pm = (pa + pb) / 2
        if n and (np.abs((a + b) / 2 * pm - 1) > ECART).any() and (np.abs(pm) > 1e-9).all():
            touche, tm, m = True, (ta + tb) / 2, 1 / pm
            coupe(ta, a, pa, tm, m, pm, n - 1)
            coupe(tm, m, pm, tb, b, pb, n - 1)
        else:
            t2.append(tb)
            v2.append(b)
    for i in range(len(T) - 1):
        coupe(T[i], S[i], P[i], T[i + 1], S[i + 1], P[i + 1], PROFONDEUR if bon[i] and bon[i + 1] else 0)
    if not touche:
        return None
    t2, v2 = np.array(t2, '<f4'), np.array(v2, '<f4')
    garde = np.r_[True, np.diff(t2) > 0]                   # clés confondues une fois arrondies
    return t2[garde], v2[garde]


def corriger(g, b):
    """Corrige toutes les animations du .glb chargé ; renvoie le nombre de pistes complétées."""
    N, lus, n = g['nodes'], {}, 0
    if not any((x.get('name') or '').endswith('_ssc') for x in N):
        return 0
    parent = {c: i for i, x in enumerate(N) for c in x.get('children', [])}

    def lis(i):
        if i not in lus:
            a = g['accessors'][i]
            v = g['bufferViews'][a['bufferView']]
            c = {'SCALAR': 1, 'VEC3': 3}[a['type']]
            lus[i] = np.frombuffer(bytes(b[(d := v.get('byteOffset', 0) + a.get('byteOffset', 0)):d + 4 * c * a['count']]), '<f4').reshape(-1, c)
        return lus[i]

    def ajoute(x, sorte):
        glb.aligner(b)
        g['bufferViews'].append({'buffer': 0, 'byteOffset': len(b), 'byteLength': x.nbytes})
        b.extend(x.tobytes())
        y = x.reshape(len(x), -1)
        g['accessors'].append({'bufferView': len(g['bufferViews']) - 1, 'componentType': 5126, 'count': len(x), 'type': sorte,
                               'min': [float(k) for k in y.min(0)], 'max': [float(k) for k in y.max(0)]})
        return len(g['accessors']) - 1

    for an in g.get('animations', []):
        ech = {c['target']['node']: c for c in an['channels'] if c['target']['path'] == 'scale' and 'node' in c['target']}
        for nd, c in ech.items():
            p = ech.get(parent.get(nd))
            if p is None or not (N[nd].get('name') or '').endswith('_ssc'):
                continue
            s, q = an['samplers'][c['sampler']], an['samplers'][p['sampler']]
            if any(x.get('interpolation', 'LINEAR') != 'LINEAR' or g['accessors'][x['output']]['componentType'] != 5126
                   or not g['accessors'][x['output']]['count'] for x in (s, q)):
                continue
            r = _cles(lis(s['input'])[:, 0], lis(s['output']), lis(q['input'])[:, 0], lis(q['output']))
            if r:
                an['samplers'].append({'input': ajoute(r[0], 'SCALAR'), 'output': ajoute(r[1], 'VEC3'), 'interpolation': 'LINEAR'})
                c['sampler'] = len(an['samplers']) - 1
                n += 1
    return n


def poser(chemin, sortie=None):
    """Corrige une chimère sur place, sans la refaire. Le fichier n'est réécrit que si besoin."""
    g, b = glb.lire(chemin)
    n = corriger(g, b)
    g['extras']['chimere']['compense'] = VERSION
    glb.ecrire(sortie or chemin, g, b, accents=True)
    return n
