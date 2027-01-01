# -*- coding: utf-8 -*-
"""Transfert d'animations par la DÉFORMATION DE LA PEAU (28/12/2026).

transfert_animations.py traduit le mouvement de chaque os dans son repère local. C'est juste
quand les deux jeux ont les mêmes pivots, les mêmes axes et la même pose de repos. Ce n'est
pas toujours vrai : Perle Étincelante règle la taille par l'échelle d'« Origin » et place le
pivot de la taille ailleurs (corps qui flotte ou tourne autour du mauvais point) ; Z-A a
refait le squelette de Tortank ou de Mackogneur (bras le long du corps au repos au lieu de
bras tendus : l'animation partait d'une autre position).

Deux calculs, dans le monde :
  peau     même modèle dans les deux jeux (les deux peaux se superposent au repos) :
             monde_cible(t) = monde_source(t) x inverse(repos_source) x repos_cible
           La peau de la cible subit exactement la déformation de celle de la source.
  réaligné squelettes différents : chaque os garde sa longueur ; sa pose de repos est d'abord
           tournée pour que sa peau se pose sur celle de la source, puis il suit sa rotation.
Le choix (choisir_mode) est fait par la MESURE : quelques instants de quelques animations,
distance de la peau obtenue à la peau du jeu d'origine. L'ancien calcul est gardé s'il fait
aussi bien.
"""
import os
import re

import numpy as np

TYPES = {5120: '<i1', 5121: '<u1', 5122: '<i2', 5123: '<u2', 5125: '<u4', 5126: '<f4'}
NB = {'SCALAR': 1, 'VEC2': 2, 'VEC3': 3, 'VEC4': 4, 'MAT4': 16}
CLIPS = ('defaultwait01_loop', 'battlewait01_loop', 'walk01_loop', 'attack01', 'rangeattack01', 'roar01')
MEMBRES = re.compile(r'arm|hand|shoulder|leg|thigh|foot|toe|finger|thumb|index|middle|ring|pinky|wing|tail|neck', re.I)
BOUTS = re.compile(r'foot|toe|hand', re.I)
DEBUG = bool(os.environ.get('TRANSFERT_DEBUG'))
FUMEE = re.compile(r'smoke|aura|shadow', re.I)
A_PART = re.compile(r'smoke|fire|aura|eff|shadow', re.I)      # morceaux d'effets : pas mesurés


def mats(q):
    """Quaternions (..., 4) -> matrices (..., 3, 3)."""
    q = np.asarray(q, float)
    q = q / np.maximum(np.linalg.norm(q, axis=-1, keepdims=True), 1e-12)
    x, y, z, w = np.moveaxis(q, -1, 0)
    return np.stack([np.stack([1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y)], -1),
                     np.stack([2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x)], -1),
                     np.stack([2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)], -1)], -2)


def quats(m):
    """Matrices de rotation (n, 3, 3) -> quaternions (n, 4), signe continu."""
    t = np.stack([1 + m[:, 0, 0] - m[:, 1, 1] - m[:, 2, 2], 1 - m[:, 0, 0] + m[:, 1, 1] - m[:, 2, 2],
                  1 - m[:, 0, 0] - m[:, 1, 1] + m[:, 2, 2], 1 + m[:, 0, 0] + m[:, 1, 1] + m[:, 2, 2]], 1)
    k = t.argmax(1)
    s = np.sqrt(np.maximum(t[np.arange(len(m)), k], 1e-12))
    q = np.empty((len(m), 4))
    a, b, c = m[:, 2, 1] - m[:, 1, 2], m[:, 0, 2] - m[:, 2, 0], m[:, 1, 0] - m[:, 0, 1]
    d, e, f = m[:, 0, 1] + m[:, 1, 0], m[:, 0, 2] + m[:, 2, 0], m[:, 1, 2] + m[:, 2, 1]
    s2 = s * s
    cas = [np.stack(x, 1) for x in ((s2, d, e, a), (d, s2, f, b), (e, f, s2, c), (a, b, c, s2))]
    for i in range(4):
        q[k == i] = cas[i][k == i]
    q /= np.linalg.norm(q, axis=1, keepdims=True)
    signe = np.cumprod(np.where((q[1:] * q[:-1]).sum(1) < 0, -1, 1)) if len(q) > 1 else np.ones(0)
    q[1:] *= signe[:, None]
    return q


def rotation_pure(m):
    """Rotation la plus proche de chaque matrice (échelles et cisaillement retirés)."""
    u, _s, v = np.linalg.svd(m)
    d = np.sign(np.linalg.det(u @ v))
    u = u.copy()
    u[..., :, 2] *= d[..., None]
    return u @ v


class Modele:
    def __init__(self, g, b):
        self.g, self.b, self.n = g, b, len(g['nodes'])
        self.parent = {c: i for i, x in enumerate(g['nodes']) for c in x.get('children', [])}
        self.ordre, vus = [], set()

        def visite(i):
            if i in vus:
                return
            if i in self.parent:
                visite(self.parent[i])
            vus.add(i)
            self.ordre.append(i)
        for i in range(self.n):
            visite(i)
        N = g['nodes']
        self.T0 = np.array([x.get('translation', (0, 0, 0)) for x in N], float)
        self.R0 = np.array([x.get('rotation', (0, 0, 0, 1)) for x in N], float)
        self.S0 = np.array([x.get('scale', (1, 1, 1)) for x in N], float)
        self.joints = set()
        for s in g.get('skins', []):
            self.joints |= set(s['joints'])
        self.suites = {}
        self.langues = {}
        self.repos = self.monde(self.T0[None], self.R0[None], self.S0[None])[0]

    def acc(self, k):
        a = self.g['accessors'][k]
        v = self.g['bufferViews'][a['bufferView']]
        n, t = NB[a['type']], np.dtype(TYPES[a['componentType']])
        pas = v.get('byteStride') or t.itemsize * n
        r = np.ndarray((a['count'], n), t, bytes(self.b[v.get('byteOffset', 0):v.get('byteOffset', 0) + v['byteLength']]),
                       a.get('byteOffset', 0), (pas, t.itemsize))
        return r / np.iinfo(t).max if a.get('normalized') else r

    def monde(self, T, R, S):
        L = np.zeros(R.shape[:2] + (4, 4))
        L[..., :3, :3] = mats(R) * S[..., None, :]
        L[..., :3, 3], L[..., 3, 3] = T, 1
        W = np.empty_like(L)
        for i in self.ordre:
            p = self.parent.get(i)
            W[:, i] = L[:, i] if p is None else W[:, p] @ L[:, i]
        return W

    def temps(self, an):
        return np.unique(np.concatenate([self.acc(s['input']).ravel() for s in an['samplers']]).astype(float))

    def pose(self, an, t):
        """Matrices monde de l'animation aux instants t : (instants, nœuds, 4, 4)."""
        T, R, S = (np.repeat(x[None], len(t), 0) for x in (self.T0, self.R0, self.S0))
        for c in an['channels']:
            x = {'translation': T, 'rotation': R, 'scale': S}.get(c['target'].get('path'))
            if x is None:
                continue
            s = an['samplers'][c['sampler']]
            tt, v = self.acc(s['input']).ravel().astype(float), self.acc(s['output']).astype(float)
            if len(tt) == 1 or len(v) == 1:
                x[:, c['target']['node']] = v[0]
                continue
            k = np.clip(np.searchsorted(tt, t, side='right') - 1, 0, len(tt) - 2)
            u = np.clip((t - tt[k]) / np.maximum(tt[k + 1] - tt[k], 1e-9), 0, 1)[:, None]
            a, b = v[k], v[k + 1]
            if x is R:
                b = np.where(((a * b).sum(1) < 0)[:, None], -b, b)
            x[:, c['target']['node']] = a * (1 - u) + b * u
        return self.monde(T, R, S)

    def peau(self, maximum=6000, feu=False):
        """Échantillon de la peau : [(points homogènes, os, poids, matrices de liaison, os du skin)]."""
        out = []
        for nd in self.g['nodes']:
            if 'mesh' not in nd or 'skin' not in nd or 'lod' in nd.get('name', '') or (FUMEE if feu else A_PART).search(nd.get('name', '')):
                continue
            me = self.g['meshes'][nd['mesh']]
            if (me.get('weights') or [0])[0] >= 0.5:
                continue
            sk = self.g['skins'][nd['skin']]
            ib = self.acc(sk['inverseBindMatrices']).astype(float).reshape(-1, 4, 4).transpose(0, 2, 1)
            for p in me['primitives']:
                a = p['attributes']
                if 'JOINTS_0' not in a or 'WEIGHTS_0' not in a:
                    continue
                P = self.acc(a['POSITION']).astype(float)
                out.append((np.c_[P, np.ones(len(P))], self.acc(a['JOINTS_0']).astype(int), self.acc(a['WEIGHTS_0']).astype(float),
                            ib, np.array(sk['joints'])))
        total = sum(len(x[0]) for x in out)
        pas = max(1, total // maximum)
        return [(P[::pas], J[::pas], w[::pas], ib, j) for P, J, w, ib, j in out]


def poser(peau, W):
    """Peau posée par des matrices monde (nœuds, 4, 4)."""
    out = []
    for P, J, w, ib, joints in peau:
        M = W[joints] @ ib
        out.append(np.einsum('nk,nkab,nb->na', w, M[J], P)[:, :3])
    return np.concatenate(out)


try:
    from scipy.spatial import cKDTree as _ARBRE
except ImportError:
    _ARBRE = None


def proches(A, B):
    """Pour chaque point de A : (distance, indice) du plus proche de B."""
    if _ARBRE is not None and len(A) * len(B) > 200000:  # même résultat, plus vite (si scipy est installé)
        return _ARBRE(B).query(A)
    d, k = np.empty(len(A)), np.empty(len(A), int)
    b2 = (B * B).sum(1)
    for i in range(0, len(A), 400):
        a = A[i:i + 400]
        x = (a * a).sum(1)[:, None] + b2[None] - 2 * a @ B.T
        j = x.argmin(1)
        k[i:i + 400], d[i:i + 400] = j, np.sqrt(np.maximum(x[np.arange(len(a)), j], 0))
    return d, k


def rapport(A, B):
    r = float(np.ptp(A, 0).max() / max(np.ptp(B, 0).max(), 1e-9))
    return min((1.0, 100.0, 0.01), key=lambda e: abs(np.log(r / e)))


def poids_os(peau):
    """(points -> os dominant, poids) dans l'ordre de poser()."""
    o, w = [], []
    for _P, J, p, _ib, joints in peau:
        k = p.argmax(1)
        o.append(joints[J[np.arange(len(J)), k]])
        w.append(p[np.arange(len(J)), k])
    return np.concatenate(o), np.concatenate(w)


def voter(C, S, pc, ps, A0, B0, lien, H):
    """Même modèle dans les deux jeux : chaque os de la cible regarde quel os de la source
    tient la même peau. Corrige les os reliés au voisin (poireau de Canarticho de Galar)
    et retrouve ceux dont le nom n'a rien à voir. Un lien par le nom n'est changé que si
    la peau le contredit nettement."""
    oc, wc = poids_os(pc)
    os_, _ = poids_os(ps)
    d, k = proches(A0, B0)
    ok = (d < 0.012 * H) & (wc > 0.4)
    lien = dict(lien)
    for b in np.unique(oc):
        q = ok & (oc == b)
        if q.sum() < 4 or int(b) in C.suites:
            continue
        n, c = np.unique(os_[k[q]], return_counts=True)
        i = c.argmax()
        actuel = c[n == lien.get(b, -1)].sum()
        if c[i] >= 0.6 * q.sum() and actuel < 0.35 * q.sum():
            lien[int(b)] = int(n[i])
    # une suite doit rester dans l'ordre : si la racine a glissé plus loin que le bout (langue
    # de Cupcanaille : 1 -> 3 mais 2 -> 2), le reste se répartit entre la racine et le bout
    place = {j: Q for Q in chaines(S) for j in Q}
    for L in chaines(C):
        Q = place.get(lien.get(L[0]))
        if Q is None or L[0] in C.suites:
            continue
        rang = [Q.index(lien[i]) if lien.get(i) in Q else -1 for i in L]
        if any(b <= a for a, b in zip(rang, rang[1:])) and rang[0] + 1 < len(Q):
            for k, i in enumerate(L):
                lien[i] = Q[rang[0] + int(round(k * (len(Q) - 1 - rang[0]) / (len(L) - 1)))]
    return lien


def tour_x(a):
    c, s = np.cos(a), np.sin(a)
    return np.array([[1, 0, 0], [0, c, -s], [0, s, c]])


def machoires(C, S, lien, ech, H):
    """{os de mâchoire : angle à ajouter}. La bouche est ouverte au repos dans un jeu et fermée
    dans l'autre (Dracaufeu, Tyranocif) : reprise telle quelle, la mâchoire du bas traversait
    le museau. Repère commun : la bouche fermée, prise dans les animations de chaque jeu."""
    if hasattr(C, '_machoires'):
        return C._machoires
    nom = lambda M, i: M.g['nodes'][i].get('name') or ''
    bas = lambda n: re.search('jaw', n, re.I) and not re.search('upper|sub|root', n, re.I)

    def pere(M, i):
        p = M.parent.get(i)
        while p is not None and nom(M, p).endswith('_ssc'):
            p = M.parent.get(p)
        return p

    def fermee(M, i):
        p, r0 = pere(M, i), rotation_pure(M.repos[:, :3, :3])
        a, t = [], []
        for an in M.g.get('animations', []):
            if M is C and not re.match(r'[a-z]{2}\d\d_', an.get('name') or ''):
                continue        # déjà reprise de l'autre jeu : ne dit rien sur ce modèle
            f = M.temps(an)[-1]
            W = M.pose(an, np.linspace(0, f, 5))[:, [p, i]]
            R = rotation_pure(W[..., :3, :3].reshape(-1, 3, 3)).reshape(-1, 2, 3, 3)
            D = np.swapaxes(R[:, 0] @ r0[p].T, 1, 2) @ (R[:, 1] @ r0[i].T)
            a += list(np.arctan2(D[:, 2, 1], D[:, 1, 1]))
            # glissement de la mâchoire dans la tête (Tyranocif : 3 cm vers le haut dans Z-A,
            # rien dans Perle Étincelante : ses crocs du bas passaient devant la lèvre)
            t += list(np.einsum('kji,kj->ki', R[:, 0] @ r0[p].T, W[:, 1, :3, 3] - W[:, 0, :3, 3]) - (M.repos[i][:3, 3] - M.repos[p][:3, 3]))
        if not a:
            return None, None
        x = float(np.percentile(a, 10))
        return x, np.median(np.array(t)[np.abs(np.array(a) - x) < np.radians(4)], 0)
    out = {}
    for i, j in lien.items():
        if not bas(nom(C, i)) or not bas(nom(S, j)) or re.match('[LR][A-Z]|left|right', nom(C, i)):
            continue
        if pere(C, i) is None or pere(S, j) is None or bas(nom(C, pere(C, i))) or bas(nom(S, pere(S, j))):
            continue
        (a, ta), (b, tb) = fermee(C, i), fermee(S, j)
        if DEBUG:
            print('machoire', nom(C, i), nom(S, j), a and round(np.degrees(a)), b and round(np.degrees(b)), flush=True)
        if a is not None and b is not None and abs(a - b) < np.radians(80):
            d = ta - tb * ech
            out[i] = (a - b if abs(a - b) > np.radians(4) else 0.0, d if np.linalg.norm(d) > 0.004 * H else 0 * d)
            if not out[i][0] and not out[i][1].any():
                del out[i]
    C._machoires = out
    return out


def langues(C, S, lien, pc, ps, B0, H):
    """{os de langue : repères}. Une langue sculptée pendante dans un jeu et tendue dans l'autre
    (Cupcanaille) ne se recale pas par la peau : on part de la pose d'attente de chaque jeu et
    on n'ajoute que le mouvement."""
    nom = lambda M, i: M.g['nodes'][i].get('name') or ''
    L = [i for i in C.ordre if i in lien and re.match('tongue', nom(C, i), re.I) and re.match('tongue', nom(S, lien[i]), re.I)]
    if not L:
        return {}
    oc, os_ = poids_os(pc)[0], poids_os(ps)[0]
    ici, la = np.isin(oc, L), np.isin(os_, [j for j in S.joints if re.match('tongue', nom(S, j), re.I)])
    if ici.sum() < 8 or la.sum() < 8 or proches(poser(pc, C.repos)[ici], B0[la])[0].mean() < 0.012 * H:
        return {}
    ac = next((a for m in (r'kw01_wait', r'fi01_wait', r'ba10_wait') for a in C.g.get('animations', []) if re.match(m, a.get('name') or '')), None)
    as_ = next((a for a in S.g.get('animations', []) if re.search(r'defaultwait01_loop$', a.get('name') or '')), None)
    if ac is None or as_ is None:
        return {}
    Wc, Ws = C.pose(ac, np.zeros(1))[0], S.pose(as_, np.zeros(1))[0]
    rel = lambda M, W, h, i: (rotation_pure(W[h][None, :3, :3])[0] @ rotation_pure(M.repos[h][None, :3, :3])[0].T).T @ \
        (rotation_pure(W[i][None, :3, :3])[0] @ rotation_pure(M.repos[i][None, :3, :3])[0].T)
    out = {}
    for i in L:
        h = C.parent.get(i)
        while h is not None and not (h in lien and h not in L):
            h = C.parent.get(h)
        if h is None:
            continue
        out[i] = (h, rel(S, Ws, lien[h], lien[i]).T @ rel(C, Wc, h, i), np.linalg.inv(Wc[C.parent[i]]) @ Wc[i][:, 3])
    if DEBUG:
        print('langue', [nom(C, i) for i in out], flush=True)
    return out


def aligner(C, S, pc, ps, B0, lien, ech, H):
    """Rotation de repos à donner à chaque os de la cible pour poser sa peau sur celle de la
    source : {os: matrice}. Essais : rien, comme le parent, ou tourner l'os vers son enfant ;
    on garde l'essai dont la peau tombe le plus près. De la racine vers les extrémités."""
    enfants = {}
    for i in lien:
        p = C.parent.get(i)
        while p is not None and p not in lien:
            p = C.parent.get(p)
        if p is not None:
            enfants.setdefault(p, []).append(i)
    descend = {i: {i} for i in range(C.n)}
    for i in reversed(C.ordre):
        if i in C.parent:
            descend[C.parent[i]] |= descend[i]
    oc, _w = poids_os(pc)
    q = {}
    W = C.repos.copy()
    I = np.eye(3)

    def tourner(W, i, R):
        """Tourne l'os i et sa descendance autour de son pivot."""
        W = W.copy()
        o = W[i][:3, 3].copy()
        for j in descend[i]:
            W[j][:3, 3] = o + R @ (W[j][:3, 3] - o)
            W[j][:3, :3] = R @ W[j][:3, :3]
        return W
    for i in C.ordre:
        if i not in lien or i not in enfants:
            continue
        j = lien[i]
        ici = np.isin(oc, list(descend[i]))
        if ici.sum() < 6:
            continue
        base = proches(poser(pc, W)[ici], B0)[0].mean()
        mieux, choix = base, None
        essais = []
        nom = (C.g['nodes'][i].get('name') or '') + ' ' + (S.g['nodes'][j].get('name') or '')
        for e in sorted(enfants[i] if MEMBRES.search(nom) else [], key=lambda e: -np.linalg.norm(W[e][:3, 3] - W[i][:3, 3]))[:3]:
            u, v = W[e][:3, 3] - W[i][:3, 3], (S.repos[lien[e]][:3, 3] - S.repos[j][:3, 3]) * ech
            nu, nv = np.linalg.norm(u), np.linalg.norm(v)
            if nu < 0.01 * H or nv < 0.01 * H:
                continue
            u, v = u / nu, v / nv
            c, x = float(u @ v), np.cross(u, v)
            if c > 0.9995:
                continue
            K = np.array([[0, -x[2], x[1]], [x[2], 0, -x[0]], [-x[1], x[0], 0]])
            essais.append(I + K + K @ K / max(1 + c, 1e-6))
        for R in essais:
            X = tourner(W, i, R)
            d = proches(poser(pc, X)[ici], B0)[0].mean()
            if d < 0.85 * mieux - 0.0005 * H:
                mieux, choix = d, X
        if choix is not None:
            W = choix
    # Bouts de membres : pas toujours d'os enfant pour donner la direction (les pieds de
    # Dracaufeu penchaient). On cherche la rotation qui pose la peau de l'os sur celle de
    # l'os de la source.
    os_s, _w = poids_os(ps)
    dessous = {j: {j} for j in range(S.n)}
    for j in reversed(S.ordre):
        if j in S.parent:
            dessous[S.parent[j]] |= dessous[j]
    for i in C.ordre:
        if i not in lien or not BOUTS.search(C.g['nodes'][i].get('name') or ''):
            continue
        ici, la = np.isin(oc, list(descend[i])), np.isin(os_s, list(dessous[lien[i]]))
        if ici.sum() < 12 or la.sum() < 12:
            continue
        A, B = poser(pc, W)[ici], B0[la]
        o = W[i][:3, 3]
        ecart = lambda P: (proches(P, B)[0].mean() + proches(B, P)[0].mean()) / 2
        # le décalage (jambe plus courte) est laissé libre : seule la direction compte ici
        def caler(libre):
            R, d = I, np.zeros(3)
            for _ in range(15):
                P = o + (A - o) @ R.T + d
                k, m = proches(P, B)[1], proches(B, P)[1]
                X, Y = np.concatenate([A, A[m]]), np.concatenate([B[k], B])
                mx, my = X.mean(0), Y.mean(0)
                if libre:
                    U, _s, Vt = np.linalg.svd((X - mx).T @ (Y - my))
                    R = Vt.T @ np.diag([1, 1, np.sign(np.linalg.det(Vt.T @ U.T))]) @ U.T
                d = my - (o + R @ (mx - o))
            return R, ecart(o + (A - o) @ R.T + d)
        avant, (R, apres) = caler(False)[1], caler(True)
        angle = float(np.degrees(np.arccos(np.clip((np.trace(R) - 1) / 2, -1, 1))))
        if DEBUG:
            print('bout', C.g['nodes'][i].get('name'), round(angle), round(avant / H * 1000, 1), round(apres / H * 1000, 1))
        seuil = 0.92 if re.search('foot', C.g['nodes'][i].get('name') or '', re.I) else 0.8
        if 4 < angle < (35 if seuil > 0.9 else 60) and apres < seuil * avant:
            W = tourner(W, i, R)
    for i, (a, _d) in machoires(C, S, lien, ech, H).items():
        p = C.parent[i]
        h = rotation_pure(W[p][None, :3, :3])[0] @ rotation_pure(C.repos[p][None, :3, :3])[0].T
        W = tourner(W, i, h @ tour_x(a) @ h.T)
    for i in lien:
        q[i] = rotation_pure(W[i][None, :3, :3])[0] @ rotation_pure(C.repos[i][None, :3, :3])[0].T
    return q, W


def cote(nom):
    nom = nom or ''
    return 'g' if re.match(r'(L(?=[A-Z])|left_)', nom) else 'd' if re.match(r'(R(?=[A-Z])|right_)', nom) else ''


def relier_restants(C, S, W, lien, ech, H):
    """Os encore seuls, une fois la cible posée comme la source : l'os source libre le plus
    proche, du même côté, sous le même parent (mains et doigts de Mackogneur)."""
    lien, pris = dict(lien), set(lien.values())
    ns = [x.get('name') or '' for x in S.g['nodes']]

    def ancetres(M, i):
        out = []
        while i in M.parent:
            i = M.parent[i]
            out.append(i)
        return out
    libres = [j for j in S.joints if j not in pris and not re.search(r'_ssc$|eyelid|^pm\d|^lod|_roll$|_sub$', ns[j])]
    for i in C.ordre:
        nom = C.g['nodes'][i].get('name') or ''
        if i in lien or i not in C.joints or re.search(r'_ssc$|_tr$|Skin$|^pm\d', nom):
            continue
        a = next((lien[x] for x in ancetres(C, i) if x in lien), None)
        cand = sorted((float(np.linalg.norm(W[i][:3, 3] - S.repos[j][:3, 3] * ech)), j) for j in libres
                      if cote(nom) == cote(ns[j]) and (a is None or a in ancetres(S, j)))
        if cand and cand[0][0] < 0.035 * H:
            lien[i] = cand[0][1]
            libres.remove(cand[0][1])
    return lien


def chaines(M):
    """Suites d'os (queues, rubans, mèches) : [[os de la racine au bout]], 2 os au moins.
    Les pivots sans peau comptent : Perle Étincelante anime « LTailA1..7 » et n'accroche la
    peau qu'à leurs enfants « LTailA1_tr », ou « HairA01..10 » dont la peau suit « LHairC.. »."""
    nom = lambda i: M.g['nodes'][i].get('name') or ''
    base = lambda i: re.sub(r'\d+$', '', nom(i)).lower()
    sert = set()
    for i in reversed(M.ordre):
        if i in M.joints or i in sert:
            sert.add(i)
            if i in M.parent:
                sert.add(M.parent[i])

    def enfants(i):
        out = []
        for c in M.g['nodes'][i].get('children', []):
            out += enfants(c) if nom(c).endswith('_ssc') else [c]
        return [c for c in out if c in sert]
    out, vus = [], set()
    for i in M.ordre:
        if i in vus or i not in sert or not re.search(r'\d$', nom(i)):
            continue
        L = [i]
        while True:
            e = [c for c in enfants(L[-1]) if base(c) == base(i) and re.search(r'\d$', nom(c))]
            if len(e) != 1:
                break
            L.append(e[0])
        vus |= set(L)
        if len(L) >= 2:
            out.append(L)
    return out


def relier_chaines(C, S, lien, ech, H):
    """Suites d'os dont les lettres ou le nombre d'os changent d'un jeu à l'autre (neuf queues de
    Feunard : « LTailA1..7 » de l'un est « left_tail_d_01..07 » de l'autre ; nuage d'Entei :
    10 os contre 8). On apparie les suites entières par leur racine et leur bout, puis les os
    par leur place le long de la suite."""
    lien = dict(lien)
    C.suites = {}
    cc, cs = chaines(C), chaines(S)
    pc = lambda i: C.repos[i][:3, 3]
    ps = lambda j: S.repos[j][:3, 3] * ech
    nom = lambda M, i: M.g['nodes'][i].get('name') or ''
    MEMBRE = re.compile(r'arm|hand|finger|thumb|index|middle|ring|pinky|leg|thigh|foot|toe|spine|neck', re.I)
    cc = [L for L in cc if not MEMBRE.search(nom(C, L[0]))]
    cs = [L for L in cs if not MEMBRE.search(nom(S, L[0]))]
    a_faire = [L for L in cc if len(L) >= 3 and sum(i not in lien for i in L) >= max(1, len(L) // 3)]
    # même nom mais pas le même nombre d'os (langue de Cupcanaille : 2 contre 4) : relier
    # 1 à 1 et 2 à 2 laisserait le bout de la source de côté
    place = {j: Q for Q in cs for j in Q}
    for L in cc:
        Q = place.get(lien.get(L[0]))
        if L not in a_faire and Q and Q[0] == lien[L[0]] and len(Q) != len(L) and max(len(L), len(Q)) >= 3 and \
                np.linalg.norm(pc(L[0]) - ps(Q[0])) < 0.1 * H and np.linalg.norm(pc(L[-1]) - ps(Q[-1])) < 0.12 * H:
            a_faire.append(L)
    if not a_faire or not cs:
        return lien
    # toute la famille (toutes les queues) est réappariée ensemble
    famille = lambda n: re.sub(r'^[LR](?=[A-Z])', '', re.sub(r'[A-Z]?\d+$', '', n))
    fam = {famille(nom(C, L[0])) for L in a_faire}
    a_faire = [L for L in cc if famille(nom(C, L[0])) in fam]
    pris_ailleurs = {lien[i] for L in cc if L not in a_faire for i in L if i in lien}
    cand = []
    for a, L in enumerate(a_faire):
        for b, Q in enumerate(cs):
            if set(Q) & pris_ailleurs:
                continue
            ca, cb = cote(nom(C, L[0])), cote(nom(S, Q[0]))
            if ca != cb and not (cb == '' and abs(pc(L[0])[0]) < 0.03 * H):
                continue
            d = (np.linalg.norm(pc(L[0]) - ps(Q[0])) + np.linalg.norm(pc(L[-1]) - ps(Q[-1]))) / H
            if d < 0.6:
                cand.append((float(d), a, b, ca == cb))

    def feuilles(L):
        """Os de peau sans enfant accrochés à une suite (directement ou par un _ssc)."""
        dedans, out = set(L), []
        for i in L:
            pile = list(C.g['nodes'][i].get('children', []))
            while pile:
                c = pile.pop()
                if c in dedans:
                    continue
                if nom(C, c).endswith('_ssc'):
                    pile += C.g['nodes'][c].get('children', [])
                elif not C.g['nodes'][c].get('children'):
                    out.append(c)
        return out
    faits, pris = set(), set()
    for d, a, b, meme in sorted(cand):
        if a in faits or (b in pris and meme):
            continue
        faits.add(a)
        pris.add(b)
        L, Q = a_faire[a], cs[b]
        for x in feuilles(L):
            lien.pop(x, None)           # l'os de peau suit son pivot
        R, o = np.eye(3), pc(L[0]).copy()
        for k, i in enumerate(L):
            f = k * (len(Q) - 1) / (len(L) - 1)
            m = min(len(Q) - 2, int(f))
            lien[i] = Q[min(len(Q) - 1, int(round(f)))]
            # repos couché sur la suite de la source, longueurs de la cible gardées
            if k:
                o = o + R @ (pc(i) - pc(L[k - 1]))
            if k < len(L) - 1:
                u, v = pc(L[k + 1]) - pc(i), ps(Q[m + 1]) - ps(Q[m])
                u, v = u / max(np.linalg.norm(u), 1e-9), v / max(np.linalg.norm(v), 1e-9)
                c, x = float(u @ v), np.cross(u, v)
                if c > -0.5:
                    K = np.array([[0, -x[2], x[1]], [x[2], 0, -x[0]], [-x[1], x[0], 0]])
                    R = np.eye(3) + K + K @ K / (1 + c)
            A = C.repos[i].copy()
            A[:3, :3], A[:3, 3] = R @ A[:3, :3], o
            C.suites[i] = (Q[m], Q[m + 1], f - m, A)
    return lien


def nettoyer(C, S, lien, ech, H):
    """Modèles différents : un os annexe (canon, col, plume) relié par son seul nom à un os
    placé tout ailleurs n'est pas le même : il suivra son parent."""
    return {i: j for i, j in lien.items() if MEMBRES.search(C.g['nodes'][i].get('name') or '') or i not in C.joints
            or np.linalg.norm(C.repos[i][:3, 3] - S.repos[j][:3, 3] * ech) < 0.12 * H}


def calcul(C, S, lien, ech, mode, an, t, q=None):
    """Matrices monde de la cible aux instants t."""
    Ws = S.pose(an, t)
    Ws[..., :3, 3] *= ech
    R0s = S.repos.copy()
    R0s[:, :3, 3] *= ech
    n = len(t)
    W = np.empty((n, C.n, 4, 4))
    loc0 = {}

    def glisse(i, p):
        return rotation_pure(W[:, p, :3, :3]) @ rotation_pure(C.repos[p][None, :3, :3])[0].T @ tourne[i][1]
    tourne, suit = machoires(C, S, lien, ech, float(np.ptp(C.repos[:, :3, 3], 0).max())), {}
    if mode == 'realigne':
        rs, rs0 = rotation_pure(Ws[..., :3, :3]), rotation_pure(R0s[:, :3, :3])
        rc0 = rotation_pure(C.repos[:, :3, :3])
    for i in C.ordre:
        p = C.parent.get(i)
        L = np.eye(4)
        L[:3, :3], L[:3, 3] = mats(C.R0[i]) * C.S0[i][None, :], C.T0[i]
        if i not in lien:
            W[:, i] = L if p is None else W[:, p] @ L
            if p in suit:
                suit[i] = suit[p]
            continue
        j = lien[i]
        if i in C.langues:
            h, cale, loc = C.langues[i]
            rel = lambda k: rotation_pure(Ws[:, k, :3, :3]) @ rotation_pure(R0s[k][None, :3, :3])[0].T
            G = np.swapaxes(rel(lien[h]), 1, 2) @ rel(j)
            Hc = rotation_pure(W[:, h, :3, :3]) @ rotation_pure(C.repos[h][None, :3, :3])[0].T
            X = np.tile(np.eye(4), (n, 1, 1))
            X[:, :3, :3] = Hc @ G @ cale @ rotation_pure(C.repos[i][None, :3, :3])[0] * np.linalg.norm(C.repos[i, :3, :3], axis=0)[None, None, :]
            X[:, :3, 3] = (W[:, p] @ loc)[:, :3]
            W[:, i] = X
            continue
        if mode == 'peau' and i in C.suites and C.suites[i][0] != C.suites[i][1]:
            a, b, f, A = C.suites[i]    # entre deux os de la suite : moyenne des deux
            W[:, i] = ((1 - f) * (Ws[:, a] @ np.linalg.inv(R0s[a])) + f * (Ws[:, b] @ np.linalg.inv(R0s[b]))) @ A
            continue
        if mode == 'peau':
            W[:, i] = Ws[:, j] @ np.linalg.inv(R0s[j]) @ C.repos[i]
            if i in tourne:
                neuf = Ws[:, j] @ np.linalg.inv(R0s[j]) @ np.block([[tour_x(tourne[i][0]) @ C.repos[i][:3, :3], C.repos[i][:3, 3:]], [np.array([[0, 0, 0, 1.0]])]])
                neuf[:, :3, 3] += glisse(i, p)
                suit[i] = neuf @ np.linalg.inv(W[:, i])
            elif p in suit:             # langue, dents : elles suivent la mâchoire corrigée
                suit[i] = suit[p]
            if i in suit:
                W[:, i] = suit[i] @ W[:, i]
            continue
        # réaligné : longueurs d'os de la cible, rotation de la source
        R = rs[:, j] @ rs0[j].T @ q[i] @ rc0[i]
        ech_os = np.linalg.norm(Ws[:, j, :3, :3], axis=1).mean(1) / max(np.linalg.norm(R0s[j, :3, :3], axis=0).mean(), 1e-9)
        X = np.tile(np.eye(4), (n, 1, 1))
        X[:, :3, :3] = R * (np.linalg.norm(C.repos[i, :3, :3], axis=0)[None, None, :] * ech_os[:, None, None])
        base = L[:3, 3][None].repeat(n, 0) if p is None else (W[:, p] @ L)[:, :3, 3]
        # déplacement propre de l'os dans son parent (corps qui saute, morceaux qui s'écartent)
        a = S.parent.get(j)
        while a is not None and (S.g['nodes'][a].get('name') or '').endswith('_ssc'):
            a = S.parent.get(a)          # le nœud « _ssc » porte la position de l'os lui-même
        if a is None:
            depl = Ws[:, j, :3, 3] - R0s[j, :3, 3]
        else:
            depl = Ws[:, j, :3, 3] - (Ws[:, a] @ np.linalg.inv(R0s[a]) @ np.r_[R0s[j, :3, 3], 1])[:, :3]
        X[:, :3, 3] = base + depl + (glisse(i, p) if i in tourne else 0)
        W[:, i] = X
    return W


def _trs(M):
    """Rotation, échelle, et reste (cisaillement) de chaque matrice 3x3."""
    R = rotation_pure(M)
    S = np.einsum('nji,njk->nik', R, M)[:, [0, 1, 2], [0, 1, 2]]
    S = np.where(np.abs(S) < 1e-4, 1e-4, S)
    return R, S, float(np.abs(M - R * S[:, None, :]).max(initial=0) / max(float(np.abs(M).max(initial=0)), 1e-9))


def vers_local(C, W, touches):
    """Matrices monde -> pistes locales {nœud: {'translation'|'rotation'|'scale': tableau}}.
    Les nœuds « _ssc » (l'os n'hérite pas de l'échelle du parent) reçoivent la position et
    l'échelle inverse du parent ; l'os garde sa rotation et son échelle. Le parent utilisé est
    celui que la visionneuse obtiendra vraiment : une petite perte ne s'ajoute pas d'os en os."""
    out, n = {}, len(W)
    V = np.tile(np.eye(4), (n, C.n, 1, 1))         # monde obtenu avec les pistes écrites
    def poser_(i, T, R, S):
        L = np.tile(np.eye(4), (n, 1, 1))
        L[:, :3, :3] = R * S[:, None, :]
        L[:, :3, 3] = T
        p = C.parent.get(i)
        V[:, i] = L if p is None else V[:, p] @ L
    for i in C.ordre:
        if i not in touches:
            poser_(i, C.T0[i][None], mats(C.R0[i])[None], C.S0[i][None])
            continue
        p = C.parent.get(i)
        ssc = p is not None and (C.g['nodes'][p].get('name') or '').endswith('_ssc')
        gp = C.parent.get(p) if ssc else p
        P = np.tile(np.eye(4), (n, 1, 1)) if gp is None else V[:, gp]
        L = np.linalg.inv(P) @ W[:, i]
        R, S, reste = _trs(L[:, :3, :3])
        if ssc:
            Rn = mats(C.R0[p])
            e = np.ones((n, 3))
            if reste > 1e-3 or np.abs(C.S0[p] - 1).max() > 1e-4:
                e2 = 1 / np.maximum(np.linalg.norm(P[:, :3, :3], axis=1), 1e-6)
                R2, S2, reste2 = _trs(np.linalg.inv(P[:, :3, :3] * e2[:, None, :]) @ W[:, i, :3, :3])
                if reste2 < reste or np.abs(C.S0[p] - 1).max() > 1e-4 and reste2 <= reste + 1e-6:
                    R, S, e = R2, S2, e2
            out[p] = {'translation': L[:, :3, 3], 'scale': e}
            poser_(p, L[:, :3, 3], Rn[None], e)
        d = {'rotation': quats(R), 'scale': S}
        if not ssc:
            d['translation'] = L[:, :3, 3]
        out[i] = d
        poser_(i, C.T0[i][None] if ssc else L[:, :3, 3], R, S)
    return out


def rejouer(C, pistes, n):
    """Matrices monde obtenues avec ces pistes locales (ce que verra la visionneuse)."""
    T, R, S = (np.repeat(x[None], n, 0) for x in (C.T0, C.R0, C.S0))
    for i, d in pistes.items():
        for k, x in (('translation', T), ('rotation', R), ('scale', S)):
            if k in d:
                x[:, i] = d[k]
    return C.monde(T, R, S)


class Transfert:
    """Prépare les deux modes pour un couple (cible, source). lien : {os cible: os source}."""
    def __init__(self, gc, bc, gs, bs, lien):
        self.C, self.S = Modele(gc, bc), Modele(gs, bs)
        self.pc, self.ps = self.C.peau(3000), self.S.peau(9000)
        self.valable = bool(self.pc and self.ps)
        if not self.valable:
            return
        A0, B0 = poser(self.pc, self.C.repos), poser(self.ps, self.S.repos)
        self.ech = rapport(A0, B0)
        self.H = float(np.ptp(A0, 0).max())
        B0 = B0 * self.ech
        self.repos = float(proches(A0, B0)[0].mean() / self.H * 1000)
        C, S, H = self.C, self.S, self.H
        lien = relier_chaines(C, S, lien, self.ech, H)
        self.liens = {'peau': lien}
        if self.repos < 8:
            # les flammes comptent ici (collerette de Typhlosion : os superposés au même point,
            # « FeelerA » d'un jeu est « feeler_b » de l'autre ; seule la peau les distingue)
            pcf, psf = C.peau(6000, True), S.peau(12000, True)
            self.liens['peau'] = voter(C, S, pcf, psf, poser(pcf, C.repos), poser(psf, S.repos) * self.ech, lien, H)
        # squelettes différents : poser, relier ce qui manque, recommencer
        l = lien if self.repos < 8 else nettoyer(C, S, lien, self.ech, H)
        for _ in range(3):
            self.q, W = aligner(C, S, self.pc, self.ps, B0, l, self.ech, H)
            A1 = poser(self.pc, W)
            self.repos_aligne = float(proches(A1, B0)[0].mean() / H * 1000)
            l2 = relier_restants(C, S, W, l, self.ech, H)
            if self.repos_aligne < 8:
                l2 = voter(C, S, self.pc, self.ps, A1, B0, l2, H)
            if l2 == l:
                break
            l = l2
        self.q, _W = aligner(C, S, self.pc, self.ps, B0, l, self.ech, H)
        self.liens['realigne'] = l
        C.langues = langues(C, S, l, self.pc, self.ps, B0, H)

    def pistes(self, mode, an, t):
        l = self.liens[mode]
        W = calcul(self.C, self.S, l, self.ech, mode, an, t, self.q)
        return vers_local(self.C, W, set(l))

    def instants(self):
        """[(animation source, instants)] servant à la mesure."""
        out = []
        for c in CLIPS:
            a = next((a for a in self.S.g.get('animations', []) if a['name'] == c), None) or \
                next((a for a in self.S.g.get('animations', []) if a['name'].endswith(c)), None)
            if a:
                f = self.S.temps(a)[-1]
                out.append((a, np.array([0.2, 0.45, 0.8]) * f))
        return out

    def mesurer(self, W, an, t):
        """Distance moyenne de la peau cible à la peau source, en millièmes de la taille."""
        Ws = self.S.pose(an, t)
        return [float(proches(poser(self.pc, W[k])[::2], poser(self.ps, Ws[k]) * self.ech)[0].mean() / self.H * 1000)
                for k in range(len(t))]

    def choisir(self, ancien):
        """ancien(animation source, instants) -> matrices monde du calcul d'origine.
        -> (mode, {mode: écart moyen})"""
        r = {'ancien': [], 'peau': [], 'realigne': []}
        for an, t in self.instants():
            r['ancien'] += self.mesurer(ancien(an, t), an, t)
            for m in ('peau', 'realigne'):
                r[m] += self.mesurer(rejouer(self.C, self.pistes(m, an, t), len(t)), an, t)
        if not r['ancien']:
            return 'ancien', {}
        e = {k: round(float(np.mean(v)), 2) for k, v in r.items()}
        m = min(('peau', 'realigne'), key=lambda k: e[k])
        # ce qui compte est l'écart AJOUTÉ par le mouvement à celui du repos (deux modèles
        # sculptés différemment ne se superposeront jamais)
        trop = max(0.0, e['ancien'] - min(self.repos, self.repos_aligne))
        return (m if e[m] < e['ancien'] - max(0.3, 0.25 * trop) else 'ancien'), e
