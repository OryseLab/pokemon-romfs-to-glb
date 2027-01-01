# -*- coding: utf-8 -*-
# Place des lustres Téracristal sur les modèles de la bibliothèque (final/chimere).
# Les fiches du jeu (placement_lustres.json, tirées de world/data/gem) donnent, dans le repère d'un os
# du squelette de VIOLET : position, rotation, échelle. Les chimères gardent le squelette de leur
# maillage (Perle Étincelante, Épée, Z-A...) : mêmes os, mais autres noms, autres axes, autre taille.
# Pour chaque chimère : la fiche est posée sur le modèle de Violet en pose de liaison, l'écart entre
# le lustre et l'os est mis à l'échelle, puis exprimé dans le repère du même os de la chimère. Les deux têtes
# sont superposées (superposer) : d'un jeu à l'autre, la tête n'a ni la même taille ni la même place sur son os. Écrit placement_chimeres.json :
#   fichier.glb -> {"base": [os, x, y, z, qx, qy, qz, qw, echelle (dans l'os)], "types": {"13": [...], ...}}
# Appelé par convertir_lustres_tera.py ; seul : python placer_lustres.py DOSSIER_MODELES_3D
import json
import os
import re
import struct
import sys

import numpy as np

CT = {5120: 'i1', 5121: 'u1', 5122: '<i2', 5123: '<u2', 5125: '<u4', 5126: '<f4'}
NC = {'SCALAR': 1, 'VEC2': 2, 'VEC3': 3, 'VEC4': 4, 'MAT4': 16}


def lire(chemin):
    """({os: matrice de liaison (repère du maillage)}, hauteur, extras, {os: ses sommets, ceux de ses enfants compris})."""
    with open(chemin, 'rb') as f:
        t = f.read(20)
        g = json.loads(f.read(struct.unpack_from('<I', t, 12)[0])); f.read(8); d0 = f.tell()

        def acc(i):
            a = g['accessors'][i]; v = g['bufferViews'][a['bufferView']]; n = NC[a['type']]; dt = np.dtype(CT[a['componentType']])
            f.seek(d0 + v.get('byteOffset', 0) + a.get('byteOffset', 0)); pas = v.get('byteStride') or 0
            if pas and pas != n * dt.itemsize:
                brut = np.frombuffer(f.read(pas * (a['count'] - 1) + n * dt.itemsize), 'u1')
                return np.stack([np.frombuffer(brut[k * pas:k * pas + n * dt.itemsize].tobytes(), dt) for k in range(a['count'])]).astype(np.float64)
            return np.frombuffer(f.read(a['count'] * n * dt.itemsize), dt).reshape(-1, n).astype(np.float64)
        os_, bas, haut = {}, 1e9, -1e9
        parent = {c: i for i, n in enumerate(g['nodes']) for c in n.get('children', [])}
        for s in g.get('skins', []):
            M = acc(s['inverseBindMatrices']).reshape(-1, 4, 4).transpose(0, 2, 1)
            for k, j in enumerate(s['joints']):
                nom = g['nodes'][j].get('name')
                if nom and nom not in os_:
                    try:
                        os_[nom] = np.linalg.inv(M[k])
                    except np.linalg.LinAlgError:
                        pass
        # os non liés (sans poids) : place déduite de leur parent lié
        def local(n):
            if 'matrix' in n:
                return np.array(n['matrix'], float).reshape(4, 4).T
            m = np.eye(4); x, y, z, w = n.get('rotation', (0, 0, 0, 1))
            m[:3, :3] = q_mat((x, y, z, w)) * np.array(n.get('scale', (1, 1, 1)), float); m[:3, 3] = n.get('translation', (0, 0, 0))
            return m
        for i, n in enumerate(g['nodes']):
            nom = n.get('name')
            if not nom or nom in os_ or 'mesh' in n:
                continue
            m, k = local(n), parent.get(i)
            while k is not None and g['nodes'][k].get('name') not in os_:
                m = local(g['nodes'][k]) @ m; k = parent.get(k)
            if k is not None:
                os_[nom] = os_[g['nodes'][k]['name']] @ m
        for n in g['nodes']:
            if 'mesh' not in n or 'skin' not in n:
                continue
            for p in g['meshes'][n['mesh']]['primitives']:
                a = g['accessors'][p['attributes']['POSITION']]
                bas, haut = min(bas, a['min'][1]), max(haut, a['max'][1])
        # sommets de chaque os (celui qui pèse le plus) ; les morceaux cachés au repos ne comptent pas
        siens = {}
        for n in g['nodes']:
            if 'mesh' not in n or 'skin' not in n or (n.get('weights') or g['meshes'][n['mesh']].get('weights') or [0])[0] >= 0.5:
                continue
            noms, vus = [g['nodes'][j].get('name') for j in g['skins'][n['skin']]['joints']], set()
            for p in g['meshes'][n['mesh']]['primitives']:
                a = p['attributes']
                if a['POSITION'] in vus or 'JOINTS_0' not in a or 'WEIGHTS_0' not in a:
                    continue
                vus.add(a['POSITION']); pos, jo, po = acc(a['POSITION']), acc(a['JOINTS_0']).astype(int), acc(a['WEIGHTS_0'])
                fort = jo[np.arange(len(jo)), po.argmax(1)]
                for k in np.unique(fort):
                    siens.setdefault(noms[k], []).append(pos[fort == k])
        rang = {n.get('name'): i for i, n in reversed(list(enumerate(g['nodes'])))}

        def nuage(nom):
            pile, pts = [rang[nom]] if nom in rang else [], []
            while pile:
                i = pile.pop(); pile += g['nodes'][i].get('children', []); pts += siens.get(g['nodes'][i].get('name'), [])
            return np.concatenate(pts) if pts else np.zeros((0, 3))
        return os_, haut - bas, g.get('extras', {}), nuage


def q_mat(q):
    x, y, z, w = q
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


def mat_q(m):
    u, _s, vt = np.linalg.svd(m[:3, :3]); r = u @ vt
    if np.linalg.det(r) < 0:
        r = u @ np.diag([1, 1, -1]) @ vt
    w = np.sqrt(max(0, 1 + r[0, 0] + r[1, 1] + r[2, 2])) / 2
    x = np.sqrt(max(0, 1 + r[0, 0] - r[1, 1] - r[2, 2])) / 2; y = np.sqrt(max(0, 1 - r[0, 0] + r[1, 1] - r[2, 2])) / 2
    z = np.sqrt(max(0, 1 - r[0, 0] - r[1, 1] + r[2, 2])) / 2
    q = np.array([np.copysign(x, r[2, 1] - r[1, 2]), np.copysign(y, r[0, 2] - r[2, 0]), np.copysign(z, r[1, 0] - r[0, 1]), w])
    if w < 1e-4:   # demi-tour : on part de la plus grande composante
        k = int(np.argmax([x, y, z])); v = r[:, k] + np.eye(3)[:, k]; v /= np.linalg.norm(v); q = np.array([v[0], v[1], v[2], 0.0])
    return q / np.linalg.norm(q)


def rot(rx, ry, rz):
    """Rotation du jeu : lacet (y), tangage (x), roulis (z), en degrés (script main.blua)."""
    a, b, c = np.radians([rx, ry, rz])
    X = np.array([[1, 0, 0], [0, np.cos(a), -np.sin(a)], [0, np.sin(a), np.cos(a)]])
    Y = np.array([[np.cos(b), 0, np.sin(b)], [0, 1, 0], [-np.sin(b), 0, np.cos(b)]])
    Z = np.array([[np.cos(c), -np.sin(c), 0], [np.sin(c), np.cos(c), 0], [0, 0, 1]])
    return Y @ X @ Z


def simple(n):
    """Nom d'os comparable d'un jeu à l'autre : left_neck_01 = LNeck1, head_c = HeadC_tr."""
    n = re.sub(r'_tr$', '', n)
    n = re.sub(r'(?i)^(left|l)(?=[_A-Z])', 'l', re.sub(r'(?i)^(right|r)(?=[_A-Z])', 'r', n)).lower()
    return re.sub(r'0+(?=[1-9])', '', re.sub(r'[^a-z0-9]', '', n))


# Doduo et Diamat : la fiche du jeu les accroche au corps (os waist). Posés sur leur tête gauche à la
# demande de l'utilisateur (d'après son souvenir du jeu). Pour revenir à la fiche : vider ce tableau.
TETE_VOULUE = {84: ['left_head', 0.21, 0.0, 0.02, 0.0, -5.0, -90.0, 0.35],
               634: ['left_head', 0.26, 0.0, 0.0, 0.0, 0.0, -90.0, 0.45]}


def rapport_taille(os_v, h_v, os_c, h_c):
    """Taille du modèle de la chimère / modèle de Violet, mesurée sur les os communs (médiane des
    distances entre os), et si cette mesure est sûre. La hauteur du maillage ne sert que de secours :
    morceaux cachés ou en plus."""
    cv, cc = {simple(n): m[:3, 3] for n, m in os_v.items()}, {}
    for n, m in os_c.items():
        if not re.search(r'(?i)eff|_ssc$|origin', n):
            cc.setdefault(simple(n), m[:3, 3])
    com = [n for n in cv if n in cc]
    if len(com) >= 6:
        a, b = np.array([cv[n] for n in com]), np.array([cc[n] for n in com])
        i, j = np.triu_indices(len(com), 1)
        da, db = np.linalg.norm(a[i] - a[j], axis=1), np.linalg.norm(b[i] - b[j], axis=1)
        ok = (da > 0.05 * da.max()) & (db > 1e-9)
        if ok.sum() >= 10:
            r = db[ok] / da[ok]; m = float(np.median(r))
            if (abs(r / m - 1) < 0.05).mean() >= 0.4:   # squelettes comparables (pas une Méga ou un Gigamax)
                return m, True
    return h_c / h_v, False


def meme_os(nom, os_v, os_c, k):
    """Os de la chimère qui correspond à l'os de Violet : même nom, sinon même nom sans casse ni
    « _ », sinon l'os le plus proche en pose de liaison."""
    if nom in os_c:
        return nom
    s = simple(nom)
    c = [n for n in os_c if simple(n) == s]
    if c:
        return c[0]
    p = os_v[nom][:3, 3] * k
    ok = [n for n in os_c if not re.search(r'(?i)eff|_ssc$|origin|mesh|skin', n)]
    return min(ok, key=lambda n: np.linalg.norm(os_c[n][:3, 3] - p)) if ok else None


def modele_violet(dv, nom):
    for n in (nom, nom[:9] + '_00', nom[:6] + '_00_00'):
        if os.path.exists(os.path.join(dv, n + '.glb')):
            return n
    return None


def _voisins(A, B):
    """Pour chaque point de A : (distance, rang) du plus proche de B."""
    d = ((A[:, None] - B[None]) ** 2).sum(-1)
    k = d.argmin(1)
    return np.sqrt(d[np.arange(len(A)), k]), k


def superposer(V, C, k0, fixe=False):
    """Similitude (taille, translation de haut en bas et d'avant en arrière) qui pose au mieux les sommets V du modèle
    de Violet sur les sommets C de la chimère : (taille, translation, écart moyen / taille de C), ou None. fixe : la taille k0 est gardée."""
    if len(V) < 40 or len(C) < 40:
        return None
    alea = np.random.default_rng(0)
    V, C = (X if len(X) <= 450 else X[alea.choice(len(X), 450, replace=False)] for X in (V, C))
    taille = float(np.linalg.norm(np.percentile(C, 97, 0) - np.percentile(C, 3, 0))); meilleur = None
    etendue = lambda X: np.percentile(X, 97, 0) - np.percentile(X, 3, 0)
    r = etendue(C)[[0, 1, 2]] / np.maximum(etendue(V), 1e-9)
    tailles = [k0] if fixe else np.unique(np.round(np.r_[k0, r, np.median(r)], 6))
    bas = lambda X: np.percentile(X, 3, 0)
    # deux départs par taille : les milieux des sommets, puis les bords (nombre de sommets réparti autrement d'un jeu à l'autre)
    for s, t in [(s, t) for s in tailles for t in (np.median(C, 0) - s * np.median(V, 0), bas(C) + etendue(C) / 2 - s * (bas(V) + etendue(V) / 2))]:
        t = t * [0, 1, 1]
        for tour in range(25):
            A = s * V + t
            d1, k1 = _voisins(A, C); d2, k2 = _voisins(C, A)
            b1, b2 = d1 <= np.percentile(d1, 80), d2 <= np.percentile(d2, 80)   # les parties qui n'existent que d'un côté
            P, Q = np.r_[V[b1], V[k2[b2]]], np.r_[C[k1[b1]], C[b2]]
            p0, q0 = P.mean(0) * [0, 1, 1], Q.mean(0) * [0, 1, 1]
            s2 = s if fixe else float(((P - p0) * (Q - q0)).sum() / max(((P - p0) ** 2).sum(), 1e-12)); t = q0 - s2 * p0
            fini = abs(s2 / s - 1) < 1e-4 and not (fixe and tour < 12); s = s2
            if fini or s <= 0:
                break
        e = float(d1[b1].mean() + d2[b2].mean()) / 2 / taille
        if s > 0 and (meilleur is None or e < meilleur[2]):
            meilleur = (s, t, e)
    return meilleur


def sommet(X, O, haut, r):
    """Hauteur de la surface X sous le lustre : le plus haut point à moins de r de son axe."""
    d = X - O; h = d @ haut; L = np.linalg.norm(d - h[:, None] * haut, axis=1)
    return float(h[L < r].max()) if (L < r).sum() >= 3 else None


def placer(fiche, os_v, h_v, os_c, h_c, nuage_v=None, nuage_c=None, memo=None):
    nom, x, y, z, rx, ry, rz, e = fiche
    if nom not in os_v or e <= 0:
        return None
    k, sur = rapport_taille(os_v, h_v, os_c, h_c)
    cible = meme_os(nom, os_v, os_c, k)
    if cible is None:
        return None
    Bv, Bc = os_v[nom], os_c[cible]
    Rv = q_mat(mat_q(Bv)); ev = np.cbrt(abs(np.linalg.det(Bv[:3, :3])))
    ecart = Rv @ np.array([x, y, z]) * ev                       # du squelette vers le lustre, dans le modèle
    P = Bc[:3, 3] + k * ecart
    R = Rv @ rot(rx, ry, rz)
    if nuage_v:
        memo = {} if memo is None else memo
        if (nom, cible) not in memo:
            V, C = nuage_v(nom), nuage_c(cible); m = superposer(V, C, k)
            if m and sur and abs(m[0] / k - 1) > 0.12:            # squelettes comparables : leur rapport l'emporte
                m = superposer(V, C, k, True)
            memo[nom, cible] = (V, C, m)
        V, C, m = memo[nom, cible]
        if m and m[2] < 0.045 and 0.4 < m[0] / k < 2.5:         # têtes comparables : c'est elles qui donnent la taille et la place
            k, O = m[0], Bv[:3, 3] + ecart
            P = m[0] * O + m[1]
            r = 0.3 * e * ev; a, b = sommet(V, O, R[:, 1], r), sommet(C, P, R[:, 1], r * k)
            if a is not None and b is not None and abs(b - a * k) < 0.5 * e * ev * k:
                P = P + R[:, 1] * (b - a * k)                     # posé sur la tête, à la même hauteur que dans Violet
    pl = np.linalg.inv(Bc) @ np.append(P, 1)
    q = mat_q(q_mat(mat_q(Bc)).T @ R)
    return [cible] + [round(float(v), 5) for v in pl[:3]] + [round(float(v), 5) for v in q] + [round(float(e * ev * k / np.cbrt(abs(np.linalg.det(Bc[:3, :3])))), 5)]


def main(racine, fiches, interne, sortie, seulement=None):
    dc, dv = os.path.join(racine, 'final', 'chimere'), os.path.join(racine, 'violet')
    with open(os.path.join(dc, 'index.json'), encoding='utf-8') as f:
        index = json.load(f)
    cache, out = {}, {}
    for fic, x in index.items():
        if seulement and not re.search(seulement, fic):
            continue
        num, forme, sexe = x['pokedex'], x['forme'], 1 if x.get('femelle') else 0
        if num == 1024 and forme == 2:
            continue                                            # réglé par le script du jeu (waist_a)
        try:
            os_c, h_c, ex, n_c = lire(os.path.join(dc, fic))
        except Exception:
            continue
        ch = ex.get('chimere', {})
        noms = [(ch.get(q) or {}).get('fichier', '')[:-4] for q in ('squelette_et_animations', 'maillage_et_textures')]
        src = next((v for v in (modele_violet(dv, n) for n in noms if n) if v), None)
        if src is None or not os_c or h_c <= 0:
            continue
        num = interne.get(src[2:6]) or (num if num < 917 else 0)   # numéro interne du jeu
        cles = ['%04d_%d_%02d' % (num, sexe, forme), '%04d_0_%02d' % (num, forme), '%04d_0_00' % num]
        cle = next((c for c in cles if c in fiches), None)
        if cle is None:
            continue
        if src not in cache:
            try:
                os_v, h_v, _e, n_v = lire(os.path.join(dv, src + '.glb')); cache[src] = (os_v, h_v, n_v)
            except Exception:
                cache[src] = None
        if not cache[src] or cache[src][1] <= 0:
            continue
        f = fiches[cle] if num not in TETE_VOULUE else {'base': TETE_VOULUE[num], 'types': {}}
        (os_v, h_v, n_v), memo = cache[src], {}
        base = placer(f['base'], os_v, h_v, os_c, h_c, n_v, n_c, memo)
        types = {t: placer(v, os_v, h_v, os_c, h_c, n_v, n_c, memo) for t, v in f['types'].items()}
        types = {t: v for t, v in types.items() if v and v != base}
        if base or types:
            out[fic] = {'base': base or next(iter(types.values())), 'types': types}
    with open(sortie, 'w', encoding='utf-8') as f:
        json.dump({'note': 'os, position, quaternion (repere de l os), echelle', 'modeles': out}, f, ensure_ascii=False, separators=(',', ':'))
    return len(out)



def actualiser(racine, refaits):
    """Replace les lustres des seuls modèles qui viennent d'être refabriqués (assembler_chimere.py). Sans cela, un modèle
    passé d'un jeu à l'autre gardait l'ancienne fiche : lustre cent fois trop grand, ou trop petit."""
    d = os.path.join(racine, 'effets', 'lustres_tera'); place = os.path.join(d, 'placement_chimeres.json')
    if not refaits or not os.path.exists(place) or not os.path.exists(os.path.join(d, 'placement_lustres.json')):
        return 0                                                # Téracristal pas encore converti
    with open(os.path.join(d, 'placement_lustres.json'), encoding='utf-8') as f:
        j = json.load(f)
    with open(place, encoding='utf-8') as f:
        tout = json.load(f)
    main(racine, j['pokemon'], j['interne'], place + '.tmp', '^(%s)$' % '|'.join(map(re.escape, refaits)))
    with open(place + '.tmp', encoding='utf-8') as f:
        neufs = json.load(f)['modeles']
    for fic in refaits:
        tout['modeles'].pop(fic, None)
    tout['modeles'].update(neufs)
    with open(place + '.tmp', 'w', encoding='utf-8') as f:
        json.dump(tout, f, ensure_ascii=False, separators=(',', ':'))
    os.replace(place + '.tmp', place)
    return len(neufs)

if __name__ == '__main__':
    d = os.path.join(sys.argv[1], 'effets', 'lustres_tera')
    with open(os.path.join(d, 'placement_lustres.json'), encoding='utf-8') as f_:
        j_ = json.load(f_)
        print(main(sys.argv[1], j_['pokemon'], j_['interne'], os.path.join(d, 'placement_chimeres.json'), sys.argv[2] if len(sys.argv) > 2 else None))
