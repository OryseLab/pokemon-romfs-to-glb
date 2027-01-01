# -*- coding: utf-8 -*-
"""Clignements d'Écarlate / Violet, lus dans le jeu au moment où une règle « paupieres » en a besoin (correctifs.py).

Le jeu ferme l'œil en faisant glisser deux planches : UVScaleOffset2 (paupière du haut) et UVScaleOffset4 (celle du
bas), pistes des fichiers .tracm. Il lit l'image à « u - décalage, v + décalage » : le signe de u est donc inversé."""
import json
import os

import convertir_trinity as ct
import tracm


def valeur(p, x):
    if x <= p[0][0]: return p[0][1]
    for (a, u), (b, w) in zip(p, p[1:]):
        if x <= b: return u + (w - u) * (x - a) / ((b - a) or 1)
    return p[-1][1]


def pistes(m, ips):
    """Une piste par matériau d'œil ; les yeux au même mouvement sont réunis, les clés inutiles retirées."""
    ensemble = {}
    for mat, p in m.items():
        P = [(p.get(k) or [[]] * 4)[c] for k in ('UVScaleOffset2', 'UVScaleOffset4') for c in (2, 3)]
        if not any(P): continue
        T = sorted({x for pp in P for x, _ in pp})
        V = [[round((-1 if i % 2 == 0 else 1) * valeur(pp, x), 4) + 0.0 if pp else None for i, pp in enumerate(P)] for x in T]
        K = [i for i in range(len(T)) if i in (0, len(T) - 1) or not V[i - 1] == V[i] == V[i + 1]]
        e = {'t': [round(T[i] / ips, 4) for i in K], 'v': [V[i] for i in K]}
        if all(v == e['v'][0] for v in e['v']): e = {'t': [0], 'v': [e['v'][0]]}
        ensemble.setdefault(json.dumps(e), []).append(mat)
    return [dict(json.loads(e), m=mats) for e, mats in ensemble.items()]


def du_modele(racine, nom):
    """Animation -> [{t : secondes, v : [haut u, haut v, bas u, bas v], m : matériaux}] du modèle « pmXXXX_YY_ZZ »."""
    rf, vus, A = ct.romfs(os.path.join(racine, 'ROMS', 'romfs-violet')), set(), {}
    for code in ct.CODES:
        b = rf.lire('pokemon/data/%s/%s/%s_%s.tracm' % (nom[:6], nom, nom, code))
        try: c = tracm.lire(b) if b else None
        except Exception: c = None                          # fichier illisible : cette animation ne cligne pas
        if not c: continue
        court = code[6:]; cle = code if court in vus else court; vus.add(court)
        q = pistes({k: x for k, x in c['materiaux'].items() if 'eye' in k}, c['ips'])
        if q: A[cle] = q
    return A
