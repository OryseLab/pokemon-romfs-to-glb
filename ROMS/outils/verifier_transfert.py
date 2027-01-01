# -*- coding: utf-8 -*-
"""Contrôle d'un transfert d'animations : le modèle assemblé bouge-t-il comme l'original ?

    python verifier_transfert.py ASSEMBLE.glb SOURCE.glb [morceau de nom d'animation ...]

ASSEMBLE.glb : modèle fabriqué (maillage d'un jeu, animations d'un autre)
SOURCE.glb   : modèle du jeu d'où viennent les animations
Pour chaque animation commune, en deux instants :
  écart     distance moyenne entre la peau des deux modèles, en millièmes de la taille.
            Même modèle dans les deux jeux : 0 à 3 est bon, plus de 10 est à regarder.
            Modèles redessinés entre les deux jeux : l'écart au repos (1re ligne) est normal,
            c'est ce qui s'y AJOUTE pendant les animations qui compte.
  étirées   arêtes devenues plus de deux fois trop longues, pour mille (os mal relié).
Seule bibliothèque nécessaire : numpy. Ne modifie aucun fichier.
"""
import json
import struct
import sys

import numpy as np


class Modele:
    def __init__(self, chemin):
        f = open(chemin, 'rb').read()
        n = struct.unpack('<I', f[12:16])[0]
        self.j, self.b = json.loads(f[20:20 + n]), f[28 + n:]
        self.noeuds = self.j['nodes']
        self.parent = {c: i for i, nd in enumerate(self.noeuds) for c in nd.get('children', [])}

    def acc(self, k):
        a = self.j['accessors'][k]
        v = self.j['bufferViews'][a['bufferView']]
        n = {'SCALAR': 1, 'VEC2': 2, 'VEC3': 3, 'VEC4': 4, 'MAT4': 16}[a['type']]
        t = np.dtype({5126: '<f4', 5123: '<u2', 5121: 'u1', 5125: '<u4', 5122: '<i2', 5120: 'i1'}[a['componentType']])
        debut, pas = v.get('byteOffset', 0) + a.get('byteOffset', 0), v.get('byteStride') or t.itemsize * n
        r = np.ndarray((a['count'], n), t, self.b, debut, (pas, t.itemsize))
        if a.get('normalized'):
            return r / np.iinfo(t).max
        return r

    def pose(self, anim=None, x=0.0):
        """Matrices monde de tous les nœuds ; x = instant, en part de la durée (0 à 1)."""
        L = [[np.array(n.get('translation', (0, 0, 0)), float), np.array(n.get('rotation', (0, 0, 0, 1)), float),
              np.array(n.get('scale', (1, 1, 1)), float)] for n in self.noeuds]
        if anim:
            duree = max(self.acc(s['input'])[-1, 0] for s in anim['samplers'])
            for c in anim['channels']:
                rang = {'translation': 0, 'rotation': 1, 'scale': 2}.get(c['target']['path'])
                if rang is None:
                    continue
                s = anim['samplers'][c['sampler']]
                T, V = self.acc(s['input'])[:, 0], self.acc(s['output'])
                L[c['target']['node']][rang] = V[max(0, np.searchsorted(T, x * duree, side='right') - 1)].astype(float)
        W = {}

        def monde(i):
            if i not in W:
                (tx, (a, b, c, d), e), M = L[i], np.eye(4)
                R = np.array([[1 - 2 * (b * b + c * c), 2 * (a * b - d * c), 2 * (a * c + d * b)],
                              [2 * (a * b + d * c), 1 - 2 * (a * a + c * c), 2 * (b * c - d * a)],
                              [2 * (a * c - d * b), 2 * (b * c + d * a), 1 - 2 * (a * a + b * b)]])
                M[:3, :3], M[:3, 3] = R * e, tx
                W[i] = monde(self.parent[i]) @ M if i in self.parent else M
            return W[i]
        return [monde(i) for i in range(len(self.noeuds))]

    def peau(self, W):
        """[(sommets posés, sommets au repos, triangles)] des morceaux visibles."""
        sortie = []
        for nd in self.noeuds:
            if 'mesh' not in nd or 'skin' not in nd:
                continue
            me = self.j['meshes'][nd['mesh']]
            if (me.get('weights') or [0])[0] >= 0.5:
                continue  # morceau caché au repos
            sk = self.j['skins'][nd['skin']]
            ib = self.acc(sk['inverseBindMatrices']).reshape(-1, 4, 4).transpose(0, 2, 1)
            J = np.array([W[n] @ ib[k] for k, n in enumerate(sk['joints'])])
            for p in me['primitives']:
                a = p['attributes']
                if 'JOINTS_0' not in a or 'indices' not in p:
                    continue
                P = self.acc(a['POSITION'])
                P1 = np.c_[P, np.ones(len(P))]
                w = self.acc(a['WEIGHTS_0']).astype(float)
                X = np.einsum('nk,nkab,nb->na', w, J[self.acc(a['JOINTS_0'])], P1)[:, :3]
                sortie.append((X, P, self.acc(p['indices'])[:, 0].astype(int).reshape(-1, 3)))
        return sortie


def nuage(morceaux):
    return np.concatenate([m[0] for m in morceaux])


def ecart(A, B, n=1500):
    """Distance moyenne de A au point le plus proche de B (échantillon régulier de A)."""
    A = A[::max(1, len(A) // n)]
    d = [np.sqrt(((A[i:i + 100, None] - B[None]) ** 2).sum(2).min(1)) for i in range(0, len(A), 100)]
    return float(np.concatenate(d).mean())


def etirees(morceaux, taille):
    mauvais = total = 0
    for X, P, F in morceaux:
        for x, y in ((0, 1), (1, 2), (2, 0)):
            d = np.linalg.norm(X[F[:, x]] - X[F[:, y]], axis=1)
            d0 = np.linalg.norm(P[F[:, x]] - P[F[:, y]], axis=1)
            mauvais += int((d > 2 * d0 + 0.01 * taille).sum())
            total += len(F)
    return 1000 * mauvais / max(1, total)


def main():
    if len(sys.argv) < 3:
        print(__doc__)
        return 1
    C, S, filtres = Modele(sys.argv[1]), Modele(sys.argv[2]), sys.argv[3:]
    PC, PS = nuage(C.peau(C.pose())), nuage(S.peau(S.pose()))
    taille = float(np.ptp(PC, axis=0).max())
    ech = min((1.0, 100.0, 0.01), key=lambda e: abs(np.log(taille / np.ptp(PS, axis=0).max() / e)))
    print('%-46s %8s %9s %9s' % ('animation', 'écart', 'étirées', 'source'))
    print('%-46s %8.2f' % ('(repos)', 1000 * ecart(PC, PS * ech) / taille))
    # nom d'origine gardé par assembler_chimere.py dans les extras
    source = {a['name']: a for a in S.j.get('animations', [])}
    vus, somme = 0, 0.0
    for a in C.j.get('animations', []):
        ex = a.get('extras') or {}
        s = source.get(ex.get('nom_dans_le_jeu')) if 'transfert' in ex else None
        if s is None or (filtres and not any(f in a['name'] for f in filtres)):
            continue
        r = []
        for x in (0.25, 0.6):
            mc, ms = C.peau(C.pose(a, x)), S.peau(S.pose(s, x))
            r.append((1000 * ecart(nuage(mc), nuage(ms) * ech) / taille, etirees(mc, taille), etirees(ms, taille / ech)))
        r = np.max(r, axis=0)
        vus, somme = vus + 1, somme + r[0]
        print('%-46s %8.2f %9.2f %9.2f%s' % (a['name'][:46], *r, '   <- à regarder' if r[1] > r[2] + 1 else ''))
    print('%d animation(s) comparée(s)%s' % (vus, ', écart moyen %.2f' % (somme / vus) if vus else
                                            ' : la source est-elle le bon fichier ?'))
    return 0


if __name__ == '__main__':
    sys.exit(main())
