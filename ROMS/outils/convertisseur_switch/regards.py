#!/usr/bin/env python3
"""Regards : traduit les expressions du visage d'un jeu à l'autre.

Perle, Épée, Ultra-Lune et Saphir Alpha dessinent les yeux et la bouche sur une planche de 8 cases (2 colonnes, 4 rangées)
et chaque animation dit quelle case montrer, quand. Z-A, Violet et Arceus ferment de vraies paupières (des os) et
ouvrent de vraies mâchoires. Une animation de Z-A posée sur un maillage de Perle n'avait donc plus aucun regard.

Pour chaque animation transférée, image par image :
  1. on lit les paupières (et la mâchoire) de l'animation d'origine. L'unité est le clignement du même Pokémon
     (« eye01 ») : 1 = œil fermé ; ce qui n'est pas un clignement est une grimace (joie, douleur, colère) ;
  2. le contexte (roar01, glad01, damage01...) et les poses types du Pokémon disent laquelle ;
  3. on écrit la case correspondante, avec les valeurs que le jeu du maillage emploie lui-même pour elle.
Si le jeu d'origine n'a pas de paupières à lire, le regard vient de l'animation de même contexte du jeu du maillage,
étirée à la bonne durée.

Cases des yeux : 0 neutre, 1 sérieux (colère), 2 mi-clos, 3 joie, 4 fermé, 5 peine, 6 douleur. 7 (rouge) : jamais.
8 : le visage au repos du Pokémon (en général la case 0 ; Sorbouboul a une tête qui sourit au repos).
"""
import re, collections
import numpy as np
import glb  # noqa: E402

VERSION = 2
IPS = 30.0
REPOS = 8
PLANCHES = {'bdsp': 'BDSP', 'epee': 'SWSH', 'ul': 'USUM', 'rosa': 'ORAS'}
OEIL, BOUCHE = re.compile(r'Eye|(^|_)eye'), re.compile(r'mouth', re.I)
EXCLUS = re.compile(r'#|spc|iris|hilight|inc$', re.I)
PAUPIERE, MACHOIRE = re.compile(r'eyelid', re.I), re.compile(r'jaw|mouth|(^|_)lip', re.I)
# contexte : (motif des animations récentes, animations des jeux à planche, regard attendu)
CONTEXTES = [
    ('douleur', r'damage', r'ba30_damageS01|combat_16', 6),
    ('ko', r'down01_(start|loop|end)', r'ba41_down01|combat_17', 6),
    ('etourdi', r'stun', None, 6),
    ('joie', r'glad|(?<!mega)appeal', r'kw32_happy[ABC]01|recre_1[1236]', 3),
    ('refus', r'hate', r'kw30_hate01|recre_09', 1),
    ('cri', r'roar|megaappeal', r'ba02_roar01|combat_0[35]', 1),
    ('distance', r'rangeattack|wildshot|charge', r'ba21_tokusyu0\d|combat_12', 1),
    ('attaque', r'attack|wildbool', r'ba20_buturi0\d|combat_08', 1),
    ('sommeil', r'sleep', r'kw20_drowseB01|recre_05', 4),
    ('repos', r'rest', None, None),
    ('repas', r'eat', r'kw50_eat[ABC]01|recre_2[234]', None),
    ('garde', r'battle|search|notice', None, None),
    ('calme', r'', None, None),
]


def contexte(nom):
    return next(c for c in CONTEXTES if re.search(c[1], nom))


class Lecteur:
    def __init__(self, g, binaire):
        self.g, self.b, self.cache = g, binaire, {}
        self.noms = [n.get('name', '') for n in g['nodes']]

    def lis(self, i):
        if i not in self.cache:
            a = self.g['accessors'][i]
            v = self.g['bufferViews'][a['bufferView']]
            typ = {5126: '<f4', 5123: '<u2', 5122: '<i2', 5121: 'u1', 5120: 'i1'}[a['componentType']]
            c = {'SCALAR': 1, 'VEC2': 2, 'VEC3': 3, 'VEC4': 4}[a['type']]
            x = np.frombuffer(self.b, typ, a['count'] * c, v.get('byteOffset', 0) + a.get('byteOffset', 0)).reshape(-1, c).astype(float)
            self.cache[i] = x / {5122: 32767., 5123: 65535., 5120: 127., 5121: 255.}[a['componentType']] if a.get('normalized') else x
        return self.cache[i]

    def duree(self, an):
        return max(float(self.lis(s['input'])[-1, 0]) for s in an['samplers'])

    def tours(self, an, motif):
        """{os: (temps, rotations)} des os dont le nom répond au motif."""
        r = {}
        for c in an['channels']:
            n = self.noms[c['target']['node']]
            if c['target']['path'] == 'rotation' and motif.search(n) and not n.endswith('_ssc'):
                s = an['samplers'][c['sampler']]
                r[n] = (self.lis(s['input'])[:, 0], self.lis(s['output']))
        return r


def _ech(t, q, T):
    i = np.clip(np.searchsorted(t, T + 1e-5, side='right') - 1, 0, len(t) - 1)
    j = np.minimum(i + 1, len(t) - 1)
    d = t[j] - t[i]
    w = np.clip(np.where(d > 0, (T - t[i]) / np.where(d > 0, d, 1), 0), 0, 1)[:, None]
    a, b = q[i], q[j]
    return a * (1 - w) + b * np.where((a * b).sum(1, keepdims=True) < 0, -1, 1) * w


class Visage:
    """Paupières et mâchoire d'un modèle de Z-A, de Violet ou d'Arceus."""

    def __init__(self, g, binaire):
        self.L = Lecteur(g, binaire)
        self.anims = {a['name']: a for a in g.get('animations', [])}
        ref = self._trouve('eye01')
        self.cotes, self.repos = {}, {}
        if ref:
            P = self.L.tours(ref, PAUPIERE)
            self.repos = {n: q[0] for n, (t, q) in P.items()}
            for cote, m in (('', ''), ('g', r'^left'), ('d', r'^right')):
                os_ = [n for n in P if re.search(m, n)]
                X = self._ecarts(ref, os_)
                if X.size and np.abs(X).max() > 0.02:
                    F = X[np.linalg.norm(X, axis=1).argmax()]
                    self.cotes[cote] = [os_, F, float(np.linalg.norm(F)), {}, np.zeros(len(F))]
            # l'attente du Pokémon est son visage neutre (une tête de Sorbouboul sourit, Mushana dort)
            att = self._trouve('defaultwait01_loop')
            if att:
                W, avant = self.L.tours(att, PAUPIERE), dict(self.repos)
                for n, r0 in list(self.repos.items()):
                    q = np.median(W[n][1], 0) if n in W else r0
                    self.repos[n] = q / max(np.linalg.norm(q), 1e-9) * (1 if q @ r0 >= 0 else -1)
                for c in self.cotes.values():              # écart entre l'attente et l'œil ouvert du clignement
                    c[4] = np.concatenate([self.repos[n] - avant[n] for n in c[0]])
        for cote, c in self.cotes.items():        # poses types : joie et douleur du Pokémon
            for quoi, nom in (('joie', 'glad01'), ('douleur', 'damage01')):
                a = self._trouve(nom)
                if a:
                    X = self._ecarts(a, c[0])
                    N = np.linalg.norm(X, axis=1)
                    if N.max() > 0.3 * c[2]:
                        Y = np.median(X[N > 0.8 * N.max()], axis=0)
                        s = Y @ c[1] / c[2] ** 2
                        if np.linalg.norm(Y - s * c[1]) > 0.3 * c[2]:   # sinon c'est un simple œil fermé
                            c[3][quoi] = Y / np.linalg.norm(Y)
        calme = self._trouve('defaultwait01_loop') or next(iter(self.anims.values()), None)
        self.bouche_repos, self.bouche_max = {}, 0.0
        if calme:
            essais = [a for a in map(self._trouve, ('roar01', 'attack01', 'rangeattack01', 'glad01', 'damage01')) if a]
            pose = {n: np.median(q, 0) for n, (t, q) in self.L.tours(calme, MACHOIRE).items()}
            for a in essais:                               # os immobile dans l'attente : pas de piste, sa pose est celle du squelette
                for n in self.L.tours(a, MACHOIRE):
                    self.bouche_repos[n] = pose[n] if n in pose else np.array(g['nodes'][self.L.noms.index(n)].get('rotation', [0, 0, 0, 1.]), float)
            self.bouche_max = max([float(self._ouverture(a).max()) for a in essais] or [0.0])

    def _trouve(self, nom):
        return self.anims.get(nom) or next((a for n, a in self.anims.items() if re.search(r'(^|_)%s$' % nom, n)), None)

    def temps(self, an):
        return np.arange(int(round(self.L.duree(an) * IPS)) + 1) / IPS

    def _ecarts(self, an, os_, repos=None):
        repos = self.repos if repos is None else repos
        T, P, X = self.temps(an), self.L.tours(an, re.compile('')) if not os_ else self.L.tours(an, re.compile('^(%s)$' % '|'.join(map(re.escape, os_)))), []
        for n in os_:
            r = repos[n]
            x = _ech(*P[n], T) if n in P else np.repeat(r[None], len(T), 0)
            X.append(x * np.where((x * r).sum(1, keepdims=True) < 0, -1, 1) - r)
        return np.concatenate(X, 1) if X else np.zeros((len(T), 0))

    def _ouverture(self, an):
        X = self._ecarts(an, list(self.bouche_repos), self.bouche_repos)
        return np.linalg.norm(X, axis=1) if X.shape[1] else np.zeros(len(X))

    def ouverte(self, an):
        """Bouche ouverte, image par image (None : rien à lire)."""
        if self.bouche_max < 0.08:
            return None
        return self._ouverture(an) > max(0.35 * self.bouche_max, 0.06)

    def regard(self, an, ctx, cote):
        """Case de la planche, image par image (None : pas de paupières)."""
        c = self.cotes.get(cote) or self.cotes.get('')
        if not c:
            return None
        X = self._ecarts(an, c[0])
        s = X @ c[1] / c[2] ** 2
        r = np.linalg.norm(X - s[:, None] * c[1], axis=1) / c[2]
        X0 = X + c[4]
        s0 = X0 @ c[1] / c[2] ** 2
        r0 = np.linalg.norm(X0 - s0[:, None] * c[1], axis=1) / c[2]
        N = np.linalg.norm(X, axis=1)
        pareil = {k: (X @ v) / np.maximum(N, 1e-9) > 0.93 for k, v in c[3].items()}
        non = np.zeros(len(X), bool)
        joie, mal = pareil.get('joie', non) & (N > .5 * c[2]), pareil.get('douleur', non) & (N > .5 * c[2])
        actif, ferme = np.maximum(s, r) >= 0.2, (s0 >= 0.7) & (r0 < 0.35)
        o = np.full(len(X), REPOS)
        nom = ctx[0]
        if nom == 'joie':
            o[actif] = 2
            o[(s > .45) | (r > .4) | joie] = 3
        elif nom in ('douleur', 'ko', 'etourdi'):
            o[actif] = 2
            o[(s > .35) | (r > .35) | mal] = 6
        elif nom in ('sommeil', 'repos'):
            o[s > .25] = 2
            o[s > .6] = 4
        elif nom in ('cri', 'attaque', 'distance', 'refus', 'garde'):
            o[actif] = 1
            o[(s0 > .45) & (r0 < .35)] = 2
            o[(s0 > .6) & (r0 >= .35)] = 6
            o[mal] = 6
            o[joie & ~mal] = 3
            o[ferme] = 4
        else:
            o[s > .3] = 2
            o[mal] = 6
            o[joie] = 3
            o[ferme] = 4
        rouvre = (s < -.6) & (r < .5)                      # il dormait dans son attente : les yeux s'ouvrent
        o[rouvre] = 1 if nom in ('cri', 'attaque', 'distance') else 0
        # une image de colère collée à un clignement : c'est la paupière qui descend
        k = 0
        while k < len(o):
            f = k
            while f < len(o) and o[f] == o[k]:
                f += 1
            av, ap = o[k - 1] if k else -1, o[f] if f < len(o) else -1
            if o[k] == 1 and f - k <= 2 and 4 in (av, ap) and {av, ap} & {REPOS, 2}:
                o[k:f] = 2
            k = f
        return o


class Planche:
    """Planche d'yeux ou de bouche : valeurs que le jeu du maillage donne à chaque case."""

    def __init__(self, mat, prefixe, natives, repos):
        self.mat, self.sens = mat, -1 if prefixe == 'BDSP' else 1
        vues = collections.defaultdict(collections.Counter)
        self.suites = {}                                   # animation du jeu -> (temps, cases)
        for nom, p in natives.items():
            T, C = [], []
            for t, u, v in zip(p['t'], p.get('du') or [0] * len(p['t']), p.get('dv') or [0] * len(p['t'])):
                if abs(u * 2 - round(u * 2)) > .02 or abs(v * 4 - round(v * 4)) > .02:
                    continue
                c = self.case(u, v)
                vues[c][(round(float(u), 3), round(float(v), 3))] += 1
                T.append(float(t)); C.append(c)
            if T:
                self.suites[nom] = (np.array(T), np.array(C), float(p['t'][-1]))
        col = collections.Counter(d[0] for c in vues for d in vues[c].elements() if c % 2)
        self.col = col.most_common(1)[0][0] if col else (0.5 if prefixe == 'BDSP' else 1.0)
        self.val = {c: vues[c].most_common(1)[0][0] if vues.get(c) else (self.col * (c % 2), self.sens * 0.25 * (c // 2)) for c in range(7)}
        # visage au repos propre au Pokémon (Mushana dort, une tête de Sorbouboul sourit)
        debuts = collections.Counter(int(C[0]) for k, (T, C, f) in self.suites.items() if not k.endswith('01') or 'eye' not in k)
        naturel = debuts.most_common(1)[0][0] if debuts and not OEIL.search(mat) else 0
        self.val[REPOS] = tuple(repos) if repos else self.val.get(naturel, self.val[0])
        self.base = naturel if naturel != 7 and not OEIL.search(mat) else self.case(*self.val[REPOS])
        self.force = self.base != self.case(*self.val[REPOS])
        self.bonne = len(vues) >= 2

    def case(self, u, v):
        return (0 if abs(u) < .1 else 1) + 2 * (int(round(v * 4 * self.sens)) % 4)

    def lit(self, nom, f):
        """Case du jeu à la fraction f de l'animation."""
        T, C, fin = self.suites[nom]
        c = int(C[max(0, np.searchsorted(T, f * fin + 1e-6, side='right') - 1)])
        return REPOS if c in (7, self.base) else c

    def habitude(self, motif):
        """Regard que le jeu du maillage donne à ce Pokémon dans ce contexte (hors repos et clignements)."""
        N = collections.Counter()
        for k, (T, C, fin) in self.suites.items():
            if motif and re.search(motif, k):
                for c, d in zip(C, np.diff(np.append(T, fin))):
                    if c not in (2, 4, 7, self.base):
                        N[int(c)] += float(d)
        return N.most_common(1)[0][0] if N else None

    def piste(self, T, C):
        t, u, v = [], [], []
        for k in range(len(C)):
            if k in (0, len(C) - 1) or C[k] != C[k - 1] or C[k] != C[k + 1]:
                a, b = self.val[int(C[k])]
                t.append(round(float(T[k]), 4)); u.append(a); v.append(b)
        return {'t': t, 'du': u, 'dv': v}


def _plage(nom, n, regard, f0=.35, f1=.5):
    """Regard tenu : vient pendant « _start », tient pendant « _loop », s'en va pendant « _end »."""
    x = np.arange(n) / max(n - 1, 1)
    o = np.full(n, REPOS)
    if nom.endswith('_start'):
        o[x >= f0] = regard
    elif nom.endswith('_end'):
        o[x <= f1] = regard
    elif nom.endswith('_loop'):
        o[:] = regard
    else:
        o[(x >= .12) & (x <= .75)] = regard
    return o


def _du_jeu(pl, ctx, nom, n):
    """Regard de l'animation de même contexte du jeu du maillage, étiré à n images."""
    if not ctx[2] or re.search(r'_(start|loop|end)$', nom):
        return None
    L = sorted(k for k in pl.suites if re.search(ctx[2], k))
    if not L:
        return None
    # « joie » : la variante longue (B), les autres dans l'ordre
    k = next((x for x in L if re.search(r'happyB|recre_12|01$', x)), L[0])
    return np.array([pl.lit(k, i / max(n - 1, 1)) for i in range(n)])


def appliquer(g, sources):
    """g : glTF de la chimère. sources : {(jeu, nom de fichier): chemin} des modèles qui ont donné leurs animations.
    Renvoie le nombre de pistes ajoutées."""
    ch = (g.get('extras') or {}).get('chimere') or {}
    pref = PLANCHES.get((ch.get('maillage_et_textures') or {}).get('jeu'))
    if not pref:
        return 0
    repos = g['extras'].get('visage_au_repos') or {}
    natives = collections.defaultdict(dict)
    for an in g.get('animations', []):
        ex = an.get('extras') or {}
        if ex.get('jeu') == pref and 'transfert' not in ex:
            for m, p in (ex.get('expressions') or {}).items():
                if (OEIL.search(m) or BOUCHE.search(m)) and not EXCLUS.search(m) and p.get('t') and not p.get('su'):
                    natives[m][ex['nom_dans_le_jeu']] = p
    pl = {m: Planche(m, pref, d, repos.get(m)) for m, d in natives.items()}
    pl = {m: p for m, p in pl.items() if p.bonne}
    yeux = [m for m in pl if OEIL.search(m)]
    bouches = [m for m in pl if not OEIL.search(m)]
    if not pl:
        return 0
    if yeux:
        g['extras']['clignement'] = {'cases': pref, 'yeux': {m: {'mi': pl[m].val[2], 'ferme': pl[m].val[4], 'ouverts': [pl[m].val[c] for c in (0, 1, 5)]} for m in yeux}}
    # quelles bouches vont avec quel regard, dans quel contexte
    joint = {}
    for b in bouches:
        J = collections.Counter()
        for k, (T, C, fin) in pl[b].suites.items():
            if k.endswith(('eye01', 'mouth01')):
                continue
            c = next((x[0] for x in CONTEXTES if x[2] and re.search(x[2], k)), None)
            o = next((pl[y].suites[k] for y in yeux if k in pl[y].suites), None)
            for t, q in zip(T, C):
                e = int(o[1][max(0, np.searchsorted(o[0], t + 1e-6, side='right') - 1)]) if o else 0
                if q != 7:
                    J[c, e, int(q)] += 1                     # e : case réelle des yeux
        joint[b] = J

    def bouche_pour(b, ctx, oeil=None, ouverte=True):
        ferme = pl[b].case(*pl[b].val[REPOS])
        for f in ((lambda k: k[0] == ctx and (oeil is None or k[1] == oeil)), (lambda k: k[0] == ctx), (lambda k: k[0] == 'cri'), (lambda k: True)):
            S = collections.Counter()
            for k, v in joint[b].items():
                if f(k) and not (ouverte and k[2] == ferme):
                    S[k[2]] += v
            if S:
                c = S.most_common(1)[0][0]
                return REPOS if c == ferme else c
        return REPOS

    visages, faits = {}, 0
    for an in g.get('animations', []):
        ex = an.get('extras') or {}
        tr = ex.get('transfert')
        chemin = sources.get((ex.get('jeu'), (tr or {}).get('source')))
        if not chemin:
            continue
        if chemin not in visages:
            visages[chemin] = Visage(*glb.lire(chemin))
        V, nom = visages[chemin], ex.get('nom_dans_le_jeu', '')
        src = V.anims.get(nom)
        if not src or nom.endswith('loop01'):
            continue
        deja, neuf = ex.get('expressions') or {}, {}
        es = {m: p for m, p in ((src.get('extras') or {}).get('expressions') or {}).items() if '#' not in m}
        T = V.temps(src)
        n = len(T)
        court = re.sub(r'^\d{5}_', '', nom)
        ctx = contexte(court)
        jeu_source = ex.get('jeu')
        dernier = None
        for m in yeux:
            # l'autre jeu a lui aussi une planche (animation de Perle sur un maillage d'Ultra-Lune) : même case
            if jeu_source in PLANCHES.values():
                p = es.get(m) or next((q for k, q in es.items() if OEIL.search(k) and not EXCLUS.search(k)), None)
                q = Planche(m, jeu_source, {'x': p}, None) if p else None
                if not q or not q.suites:
                    continue
                o = np.array([q.lit('x', i / max(n - 1, 1)) for i in range(n)])
            else:
                cote = 'g' if re.match(r'(L|l_)(Eye|eye)', m) else 'd' if re.match(r'(R|r_)(Eye|eye)', m) else ''
                o = V.regard(src, ctx, cote)
                lu = o is not None
                o = o if lu else np.full(n, REPOS)
                attendu = ctx[3]
                if ctx[0] == 'refus' and (o == 4).mean() > .25:
                    attendu = None                           # il refuse en gardant les yeux fermés (Carapuce)
                if attendu and not np.isin(o, {1: (1, 5, 6), 3: (3,), 4: (4,), 6: (6,)}[attendu]).any():
                    d = _du_jeu(pl[m], ctx, court, n)
                    if d is None and attendu == 4:
                        d = _plage(court, n, 4, .7, .3)
                        d = np.where(d == REPOS, _plage(court, n, 2, .4, .5), d)
                    if d is None:
                        d = _plage(court, n, attendu)
                    o = np.where(o == REPOS, d, o)
                if attendu in (3, 6):                        # ce Pokémon a peut-être son propre visage de joie ou de douleur
                    h = pl[m].habitude(ctx[2])
                    if h is not None:
                        o[o == attendu] = h
            dernier = o
            if m not in deja and (o != REPOS).any():
                neuf[m] = pl[m].piste(T, o)
        for b in bouches:
            if b in deja:
                continue
            if jeu_source in PLANCHES.values():
                p = es.get(b)
                q = Planche(b, jeu_source, {'x': p}, None) if p else None
                if not q or not q.suites:
                    continue
                o = np.array([q.lit('x', i / max(n - 1, 1)) for i in range(n)])
            else:
                w = V.ouverte(src)
                if w is None:
                    o = _du_jeu(pl[b], ctx, court, n)
                    if o is None:
                        continue
                else:
                    e = dernier if dernier is not None else np.full(n, REPOS)
                    o = np.where(w, bouche_pour(b, ctx[0]), REPOS)
                    if ctx[0] in ('douleur', 'ko', 'sommeil'):   # bouche crispée ou endormie, même fermée
                        for k in set(e[~w]) & {4, 6}:
                            o[~w & (e == k)] = bouche_pour(b, ctx[0], k, False)
            if (o != REPOS).any():
                neuf[b] = pl[b].piste(T, o)
        if neuf:
            ex['expressions'] = dict(deja, **neuf)
            ex['regard'] = {'v': VERSION, 'cases': pref, 'materiaux': sorted(neuf)}
            faits += len(neuf)
    return faits


def retirer(g):
    """Enlève les pistes posées par une version précédente."""
    for an in g.get('animations', []):
        ex = an.get('extras') or {}
        for m in (ex.pop('regard', None) or {}).get('materiaux', []):
            (ex.get('expressions') or {}).pop(m, None)
        if ex.get('expressions') == {}:
            del ex['expressions']
    (g.get('extras') or {}).pop('clignement', None)


def poser(chemin, sources, sortie=None):
    """(Re)pose les regards d'une chimère déjà fabriquée, sans la refaire. Renvoie le nombre de pistes."""
    g, b = glb.lire(chemin)
    retirer(g)
    jeux = dict(PLANCHES, za='ZA', violet='SV', lpa='LPA')
    S = {}
    for s in sources:                                      # le même nom de fichier existe dans plusieurs jeux
        d = re.split(r'[\\/]', s)
        S[jeux.get(d[-2]), d[-1]] = s
    n = appliquer(g, S)
    g['extras']['chimere']['regards'] = VERSION
    glb.ecrire(sortie or chemin, g, b, accents=True)
    return n
