# -*- coding: utf-8 -*-
"""Prépare le modèle cible avant un transfert d'animations (29/12/2026).

  ajouter_ssc   Le jeu étire souvent un os sans que ses enfants soient étirés (« SSC »). Perle
                Étincelante n'a pas ce réglage : l'étirement passait de travers aux os suivants,
                ailes de Noarfang et d'Étouraptor trop courtes en vol. On ajoute entre l'os et
                son parent un nœud « <os>_ssc », neutre au repos, qui peut annuler l'étirement.
  detacher      Morceaux que le jeu source cache par moments (griffes de Lixy, Luxio et Luxray,
                collerette de Typhlosion...) mais qui sont soudés au corps dans la cible : on en
                fait un maillage à part, sans changer un seul sommet, pour pouvoir le cacher.
"""
import re

import numpy as np

import transfert_exact as tx

# yeux, bouche : le jeu échange plusieurs versions superposées, que la cible fait par texture
EXCLUS = re.compile(r'eye|lid|mouth|tooth|teeth|iris|lip|face|brow|smoke|body_?mesh', re.I)


def ajouter_ssc(gc, gs):
    if not any((n.get('name') or '').endswith('_ssc') for n in gs['nodes']):
        return 0
    joints = {j for s in gc.get('skins', []) for j in s['joints']}
    parent = {c: i for i, n in enumerate(gc['nodes']) for c in n.get('children', [])}
    porteurs = set(joints)
    for j in joints:
        while j in parent:
            j = parent[j]
            porteurs.add(j)
    neuf = {}
    for i in sorted(porteurs):
        p = parent.get(i)
        n = gc['nodes'][i]
        if p is None or p not in porteurs or 'mesh' in n or not n.get('name') or 'matrix' in n:
            continue
        if n['name'].endswith('_ssc') or (gc['nodes'][p].get('name') or '').endswith('_ssc'):
            continue
        k = len(gc['nodes'])
        gc['nodes'].append({'name': n['name'] + '_ssc', 'translation': list(n.get('translation', (0, 0, 0))),
                            'scale': [1.0, 1.0, 1.0], 'children': [i]})
        gc['nodes'][p]['children'] = [k if c == i else c for c in gc['nodes'][p]['children']]
        n.pop('translation', None)
        neuf[i] = k
    for an in gc.get('animations', []):          # les animations d'origine : position sur le nœud ajouté
        for c in an['channels']:
            t = c['target']
            if t.get('path') == 'translation' and t.get('node') in neuf:
                t['node'] = neuf[t['node']]
    return len(neuf)


def _nom(n):
    return re.sub(r'^pm\d{4}(_\d\d){1,2}_', '', n or '')


def _points(M, nd, p):
    """Sommets d'une primitive, posés au repos."""
    a = p['attributes']
    sk = M.g['skins'][nd['skin']]
    ib = M.acc(sk['inverseBindMatrices']).astype(float).reshape(-1, 4, 4).transpose(0, 2, 1)
    P = M.acc(a['POSITION']).astype(float)
    return tx.poser([(np.c_[P, np.ones(len(P))], M.acc(a['JOINTS_0']).astype(int), M.acc(a['WEIGHTS_0']).astype(float),
                      ib, np.array(sk['joints']))], M.repos)


def detacher(gc, bc, gs, bs, ajouter):
    """Renvoie les noms des morceaux détachés. ajouter(g, b, tableau, type) -> n° d'accesseur."""
    S = tx.Modele(gs, bs)
    animes = set()                      # morceaux source réellement cachés ou montrés
    for an in gs.get('animations', []):
        for c in an['channels']:
            if c['target'].get('path') == 'weights':
                animes.add(c['target']['node'])
    def cachable(g, nd):
        return 'mesh' in nd and any(p.get('targets') for p in g['meshes'][nd['mesh']]['primitives'])
    deja = {re.sub(r'left', 'l', re.sub(r'right', 'r', re.sub(r'(_?mesh|skin)$', '', _nom(n.get('name')).lower()))).replace('_', '')
            for n in gc['nodes'] if cachable(gc, n)}
    voulus = []
    for i in sorted(animes):
        nd = gs['nodes'][i]
        nm = _nom(nd.get('name'))
        cle = re.sub(r'left', 'l', re.sub(r'right', 'r', re.sub(r'(_?mesh|skin)$', '', nm.lower()))).replace('_', '')
        if cachable(gs, nd) and 'skin' in nd and not EXCLUS.search(nm) and cle not in deja:
            voulus.append((i, nm))
    if not voulus or not gc.get('skins'):
        return []
    C = tx.Modele(gc, bc)
    pc, ps = C.peau(3000), S.peau(9000)
    if not pc or not ps:
        return []
    A0, B0 = tx.poser(pc, C.repos), tx.poser(ps, S.repos)
    ech, H = tx.rapport(A0, B0), float(np.ptp(A0, 0).max())
    # composantes connexes des maillages de la cible
    comp = []                           # (nœud, primitive, triangles, points)
    for ni, nd in enumerate(gc['nodes']):
        if 'mesh' not in nd or 'skin' not in nd or cachable(gc, nd):
            continue
        for pi, p in enumerate(gc['meshes'][nd['mesh']]['primitives']):
            if 'JOINTS_0' not in p['attributes'] or 'indices' not in p:
                continue
            X = _points(C, nd, p)
            f = C.acc(p['indices']).astype(int).reshape(-1, 3)
            _u, w = np.unique(np.round(X / H, 5), axis=0, return_inverse=True)
            w = np.asarray(w).ravel()
            r = np.arange(w.max() + 1)
            fw = w[f]
            while True:                 # plus petit numéro du voisinage, jusqu'à stabilité
                m = r[fw].min(1)
                n = r.copy()
                for k in range(3):
                    np.minimum.at(n, fw[:, k], m)
                n = n[n]
                if (n == r).all():
                    break
                r = n
            groupe = r[fw[:, 0]]
            for q in np.unique(groupe):
                t = np.where(groupe == q)[0]
                comp.append((ni, pi, t, X[np.unique(f[t])]))
    memo = {}
    def autres(i, cache=memo):
        # sommets des autres morceaux source
        if i not in cache:
            L = [_points(S, n, p) * ech for k, n in enumerate(gs['nodes']) if k != i and 'mesh' in n and 'skin' in n
                 and 'lod' not in n.get('name', '') for p in gs['meshes'][n['mesh']]['primitives'][:1]]
            cache[i] = np.concatenate(L)[::3]
        return cache[i]
    faits, pris = [], set()
    for i, nm in voulus:
        nd = gs['nodes'][i]
        Q = np.concatenate([_points(S, nd, p) * ech for p in gs['meshes'][nd['mesh']]['primitives']])
        lo, hi = Q.min(0) - 0.01 * H, Q.max(0) + 0.01 * H
        choix = []
        for k, (ni, pi, t, X) in enumerate(comp):
            if k in pris or (X.min(0) < lo).any() or (X.max(0) > hi).any():
                continue
            if (tx.proches(X, Q)[0] < 0.008 * H).mean() >= 0.9:
                choix.append(k)
        if not choix:
            continue
        T = np.concatenate([comp[k][3] for k in choix])
        if (tx.proches(Q, T)[0] < 0.02 * H).mean() < 0.7:
            continue                    # le morceau n'est retrouvé qu'en partie : ne rien faire
        # couches intérieures ou bords du même morceau (collerette de Typhlosion) : dans la même
        # boîte et surtout proches de lui, plus que du reste du corps source
        lo2, hi2 = Q.min(0) - 0.02 * H, Q.max(0) + 0.02 * H
        for k, (ni, pi, t, X) in enumerate(comp):
            if k in pris or k in choix or (X.min(0) < lo2).any() or (X.max(0) > hi2).any():
                continue
            d = tx.proches(X, Q)[0]
            if (d < 0.02 * H).mean() >= 0.5 and d.mean() < tx.proches(X, autres(i))[0].mean():
                choix.append(k)
        pris |= set(choix)
        noeuds = {}
        for k in choix:
            noeuds.setdefault(comp[k][0], {}).setdefault(comp[k][1], []).append(comp[k][2])
        for ni, prims in noeuds.items():
            me = gc['meshes'][gc['nodes'][ni]['mesh']]
            neuves = []
            for pi, L in prims.items():
                p = me['primitives'][pi]
                f = C.acc(p['indices']).astype(int).reshape(-1, 3)
                t = np.concatenate(L)
                P = C.acc(p['attributes']['POSITION']).astype(np.float32)
                q = {k_: v_ for k_, v_ in p.items() if k_ != '_garde'}
                typ = np.uint16 if len(P) < 65536 else np.uint32
                q['indices'] = ajouter(gc, bc, f[t].astype(typ).reshape(-1, 1), 'SCALAR')
                c = P[np.unique(f[t])].mean(0)
                q['targets'] = [{'POSITION': ajouter(gc, bc, (c[None] - P).astype(np.float32), 'VEC3')}]
                neuves.append(q)
                garde = np.ones(len(f), bool)
                garde[t] = False
                p['_garde'] = p.get('_garde', np.ones(len(f), bool)) & garde
            gc['meshes'].append({'name': nm, 'primitives': neuves, 'weights': [0.0]})
            nv = {k_: v_ for k_, v_ in gc['nodes'][ni].items() if k_ in ('skin', 'translation', 'rotation', 'scale')}
            nv.update(name=re.match(r'^(pm\d{4}(?:_\d\d){1,2}_)?', gc['nodes'][ni].get('name') or '').group(0) + nm, mesh=len(gc['meshes']) - 1)
            gc['nodes'].append(nv)
            par = next((n for n in gc['nodes'] if ni in n.get('children', [])), None)
            (par['children'] if par else gc['scenes'][0]['nodes']).append(len(gc['nodes']) - 1)
        faits.append(nm)
    for me in gc['meshes']:             # triangles restants des maillages d'origine
        reste = []
        for p in me['primitives']:
            g_ = p.pop('_garde', None)
            if g_ is not None:
                if not g_.any():
                    continue
                f = C.acc(p['indices']).astype(int).reshape(-1, 3)[g_]
                p['indices'] = ajouter(gc, bc, f.astype(np.uint16 if f.max() < 65535 else np.uint32).reshape(-1, 1), 'SCALAR')
            reste.append(p)
        if reste:
            me['primitives'] = reste
        else:                           # maillage entièrement détaché : un triangle vide
            p = me['primitives'][0]
            p['indices'] = ajouter(gc, bc, np.zeros((3, 1), np.uint16), 'SCALAR')
            me['primitives'] = [p]
    return faits
