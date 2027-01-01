# Transfert d'animations d'un modèle à un autre du même Pokémon
# (ex. animations de Légendes Z-A sur le maillage d'Épée / Perle Étincelante).
#
# Pourquoi c'est possible : les squelettes viennent de la même lignée, seuls
# les noms ont changé (« LForeArm » en 8G = « left_arm_02 » en Z-A).
# Comment : pour chaque os retrouvé, on prend le mouvement de l'os source
# PAR RAPPORT À SA POSE DE REPOS, exprimé dans l'espace du monde, et on
# l'applique à la pose de repos de l'os cible. Les longueurs d'os du modèle
# cible sont gardées (pas de déformation), seuls la racine et la taille
# reçoivent aussi le déplacement, mis à l'échelle de la taille du modèle.
# Les os cibles non retrouvés restent au repos ; les os sources en trop
# (paupières de Z-A...) sont ignorés : aucun sommet du modèle cible n'y tient.
#
# Usage : transfert_animations.py CIBLE.glb SOURCE.glb SORTIE.glb [prefixe]
import difflib
import os
import re
import sys
import numpy as np

sys.path.insert(0, __import__('os').path.dirname(__import__('os').path.abspath(__file__)))
import glb  # noqa: E402

N = {'SCALAR': 1, 'VEC2': 2, 'VEC3': 3, 'VEC4': 4}
IPS = 30.0  # images par seconde du rééchantillonnage
RACINES = {'origin', 'waist'}  # os dont le déplacement est aussi transféré


def nom_commun(nom):
    """Nom d'os ramené à la forme de Z-A / Violet (minuscules_avec_tirets)."""
    if '_' in nom or nom.islower():
        return nom.lower()
    s = nom
    m = re.match(r'^([LR])(?=[A-Z])', s)
    cote = ''
    if m:
        cote = 'left_' if m.group(1) == 'L' else 'right_'
        s = s[1:]
    # noms d'os des membres renommés en Z-A
    s = re.sub(r'^ForeArm', 'Arm2', s)
    s = re.sub(r'^Arm(?=\d|$)', 'Arm1', s) if not s.startswith('Arm2') else s
    s = re.sub(r'^Thigh', 'Leg1', s)
    s = re.sub(r'^Leg(?=\d|$)', 'Leg2', s) if not s.startswith('Leg1') else s
    mots = re.findall(r'[A-Z][a-z]*|\d+|[a-z]+', s)
    out = []
    for w in mots:
        out.append('%02d' % int(w) if w.isdigit() else w.lower())
    return cote + '_'.join(out)


def _acc(g, b, i):
    a = g['accessors'][i]
    v = g['bufferViews'][a['bufferView']]
    return np.frombuffer(b, np.float32, a['count'] * N[a['type']],
                         v.get('byteOffset', 0) + a.get('byteOffset', 0)).reshape(a['count'], -1)


def _ajouter(g, b, arr, typ):
    glb.aligner(b)
    entier = {np.dtype(np.uint16): 5123, np.dtype(np.uint32): 5125}.get(arr.dtype)   # indices de triangles
    arr = np.ascontiguousarray(arr, arr.dtype if entier else np.float32)
    g['bufferViews'].append({'buffer': 0, 'byteOffset': len(b), 'byteLength': arr.nbytes})
    b += arr.tobytes()
    acc = {'bufferView': len(g['bufferViews']) - 1, 'componentType': entier or 5126, 'count': len(arr), 'type': typ}
    if typ == 'SCALAR':
        acc['min'] = [float(arr.min())] if not entier else [int(arr.min())]
        acc['max'] = [float(arr.max())] if not entier else [int(arr.max())]
    g['accessors'].append(acc)
    return len(g['accessors']) - 1


# --- quaternions (x, y, z, w), vectorisés sur la 1re dimension -------------
def qmul(a, b):
    ax, ay, az, aw = np.moveaxis(a, -1, 0)
    bx, by, bz, bw = np.moveaxis(b, -1, 0)
    return np.stack([aw * bx + ax * bw + ay * bz - az * by,
                     aw * by - ax * bz + ay * bw + az * bx,
                     aw * bz + ax * by - ay * bx + az * bw,
                     aw * bw - ax * bx - ay * by - az * bz], -1)


def qinv(q):
    return q * np.array([-1, -1, -1, 1.0])


def qrot(q, v):
    p = np.concatenate([v, np.zeros(v.shape[:-1] + (1,))], -1)
    return qmul(qmul(q, p), qinv(q))[..., :3]


def _echantillonner(tt, vv, t, rotation):
    """Valeurs aux instants t (interpolation linéaire, rotations normalisées)."""
    t = np.clip(t, tt[0], tt[-1])
    k = np.clip(np.searchsorted(tt, t, side='right') - 1, 0, len(tt) - 1)
    k2 = np.minimum(k + 1, len(tt) - 1)
    d = np.where(tt[k2] > tt[k], tt[k2] - tt[k], 1)
    u = ((t - tt[k]) / d)[:, None]
    a, c = vv[k], vv[k2]
    if rotation:
        c = np.where((np.sum(a * c, 1) < 0)[:, None], -c, c)
        r = a * (1 - u) + c * u
        return r / np.linalg.norm(r, axis=1, keepdims=True)
    return a * (1 - u) + c * u


class Squelette:
    def __init__(self, g, b):
        self.g, self.b = g, b  # b peut être None : seule la pose de repos sert
        self.parent = {}
        for i, n in enumerate(g['nodes']):
            for c in n.get('children', []):
                self.parent[c] = i
        self.n = len(g['nodes'])
        self.T0 = np.array([n.get('translation', [0, 0, 0]) for n in g['nodes']], float)
        self.R0 = np.array([n.get('rotation', [0, 0, 0, 1]) for n in g['nodes']], float)
        self.S0 = np.array([n.get('scale', [1, 1, 1]) for n in g['nodes']], float)
        self.ordre = []
        vu = set()

        def visite(i):
            if i in vu:
                return
            if i in self.parent:
                visite(self.parent[i])
            vu.add(i)
            self.ordre.append(i)
        for i in range(self.n):
            visite(i)

    def monde(self, R, T, S):
        """Rotations et positions monde (R, T, S : tableaux [images, nœuds, ...])."""
        nb = R.shape[0]
        WR = np.zeros((nb, self.n, 4))
        WT = np.zeros((nb, self.n, 3))
        WS = np.ones((nb, self.n, 3))
        for i in self.ordre:
            p = self.parent.get(i)
            if p is None:
                WR[:, i], WT[:, i], WS[:, i] = R[:, i], T[:, i], S[:, i]
            else:
                WR[:, i] = qmul(WR[:, p], R[:, i])
                WT[:, i] = WT[:, p] + qrot(WR[:, p], WS[:, p] * T[:, i])
                WS[:, i] = WS[:, p] * S[:, i]
        return WR, WT, WS


def _apparier_par_position(gc, gs, ic, is_, communs, seuil=0.1):
    """Os dont le nom ne suit pas la règle (ex. « FeelerA » en 7G, « left_feeler »
    en Z-A ; « LFingerA1 », « left_index_01 ») : on les apparie à l'os source
    libre le plus proche, une fois les deux squelettes ramenés à la même taille
    (positions au repos relatives à la taille, divisées par la hauteur de la tête).
    Automatique : aucune intervention à la main. Les paires retenues sont notées
    dans les extras pour pouvoir les vérifier."""
    def positions(g, idx):
        sq = Squelette(g, None)
        _r, WT, _s = sq.monde(sq.R0[None], sq.T0[None], sq.S0[None])
        WT = WT[0]
        # Ramenés à la même taille par la hauteur de TOUT le squelette (os de
        # peau), posé au sol au centre. Avant : hauteur tête - taille, qui
        # varie d'un jeu à l'autre pour le même Pokémon (Braségali : la taille
        # est 5 cm plus basse dans Perle Étincelante) et faisait rater les
        # doigts, les orteils, le cou.
        js = set()
        for sk in g.get('skins', []):
            js |= set(sk['joints'])
        pts = np.array([WT[v['os']] for v in idx.values() if v['os'] in js]) if js else WT
        if not len(pts):
            pts = WT
        bas = pts.min(0); haut = pts.max(0)
        base = np.array([(bas[0] + haut[0]) / 2, bas[1], (bas[2] + haut[2]) / 2])
        h = float(haut[1] - bas[1]) or 1.0
        return {k: (WT[v['os']] - base) / h for k, v in idx.items()}
    pc, ps = positions(gc, ic), positions(gs, is_)
    joints = set()
    for sk in gc.get('skins', []):
        joints |= set(sk['joints'])
    libres_c = [k for k in ic if k not in communs and ic[k]['os'] in joints
                and not gc['nodes'][ic[k]['os']]['name'].endswith('Skin') and not re.match(r'pm\d{4}', k)]
    utilises = set(communs)
    libres_s = [k for k in is_ if k not in utilises and 'eyelid' not in k
                and not k.startswith(('lod', 'pointlight', 'sorting')) and not re.match(r'pm\d{4}', k)]
    paires = {}
    cand = []
    for kc in libres_c:
        for ks in libres_s:
            if np.sign(round(pc[kc][0], 3)) != np.sign(round(ps[ks][0], 3)):
                continue  # jamais un os gauche sur un os droit
            cand.append((float(np.linalg.norm(pc[kc] - ps[ks])), kc, ks))
    pris = set()
    for d, kc, ks in sorted(cand):
        if d > seuil or kc in paires or ks in pris:
            continue
        paires[kc] = ks
        pris.add(ks)
    return paires


# Os dont le nom trompe, mais trop peu nombreux pour la règle automatique ci-dessous.
# Monorpale : le fourreau (FeelerA1) prenait l'os de l'épée ; les deux bougeaient ensemble et l'épée ne
# sortait jamais. Clé : début du nom du fichier d'animations ; os du maillage -> os du jeu des animations.
LIENS_IMPOSES = {
    # Nymphali : le noeud du ruban de l'oreille suivait un ruban du cou (noms voisins) : noeud écrasé
    'pm0767_00': {'LFeelerA': 'feeler_b', 'LFeelerD': 'feeler_e', 'LFeelerE': 'feeler_f', 'FeelerF': 'feeler_g', 'FeelerI': 'feeler_a',
                  'LFeelerG': 'left_feeler_b', 'RFeelerG': 'right_feeler_b'},
    'pm0744_00': {'FeelerA1': 'feeler_a', 'FeelerA2': 'feeler_b', 'FeelerB1': 'feeler_c_01',
                  'FeelerB2': 'feeler_c_02', 'FeelerB3': 'feeler_d'},
    # Braségali : la flamme du poignet droit suivait l'index (même endroit au repos) : à côté du bras dans les attaques
    'pm0257_00': {'RFeelerA': 'right_feeler', 'LFeelerA': 'left_feeler'},
    # Plumeline Pom-Pom, Hula et Buyo : plusieurs os au même point (coude et manche, taille et jupe) ; le programme prenait
    # le voisin (ailes tordues, plumes de jupe immobiles). Paires trouvées par la place ET les os portés.
    'pm0825_12': {'Hips': 'hips', 'Tail': 'tail', 'LThigh': 'left_leg_01', 'LLeg': 'left_leg_02', 'LFeelerP1': 'left_feeler_a',
                  'LFoot': 'left_foot', 'LToeC1': 'left_foot_index_01', 'LToeC2': 'left_foot_index_02', 'LToeC3': 'left_foot_index_03',
                  'LToeB1': 'left_foot_middle_01', 'LToeB2': 'left_foot_middle_02', 'LToeB3': 'left_foot_middle_03',
                  'LToeA1': 'left_foot_ring_01', 'LToeA2': 'left_foot_ring_02', 'LToeA3': 'left_foot_ring_03',
                  'LToeD': 'left_foot_thumb', 'RThigh': 'right_leg_01', 'RLeg': 'right_leg_02', 'RFeelerP1': 'right_feeler_a',
                  'RFoot': 'right_foot', 'RToeD': 'right_foot_thumb', 'RToeC1': 'right_foot_index_01', 'RToeC2': 'right_foot_index_02',
                  'RToeC3': 'right_foot_index_03', 'RToeA1': 'right_foot_ring_01', 'RToeA2': 'right_foot_ring_02',
                  'RToeA3': 'right_foot_ring_03', 'RToeB1': 'right_foot_middle_01', 'RToeB2': 'right_foot_middle_02',
                  'RToeB3': 'right_foot_middle_03', 'Spine': 'spine', 'FeelerL': 'right_skirt_a', 'FeelerK': 'right_skirt_b',
                  'FeelerF': 'left_skirt_f', 'FeelerD': 'left_skirt_d', 'FeelerJ': 'right_skirt_c', 'RShoulder': 'right_shoulder',
                  'RArm': 'right_wing_a_01', 'RForeArm': 'right_wing_a_02', 'RHand': 'right_wing_a_03', 'RFeelerD': 'right_wing_b_01',
                  'RFeelerF': 'right_wing_d_01', 'RFeelerE': 'right_wing_c_01', 'FeelerE': 'left_skirt_e', 'FeelerC': 'left_skirt_c',
                  'FeelerG': 'right_skirt_f', 'LShoulder': 'left_shoulder', 'LArm': 'left_wing_a_01', 'LForeArm': 'left_wing_a_02',
                  'LHand': 'left_wing_a_03', 'LFeelerD': 'left_wing_b_01', 'LFeelerE': 'left_wing_c_01', 'LFeelerF': 'left_wing_d_01',
                  'FeelerA': 'left_skirt_a', 'FeelerI': 'right_skirt_d', 'FeelerH': 'right_skirt_e', 'FeelerB': 'left_skirt_b',
                  'RFeelerC1': 'right_wing_e_01', 'RFeelerC2': 'right_wing_e_02', 'RFeelerC3': 'right_wing_e_03',
                  'LFeelerC1': 'left_wing_e_01', 'LFeelerC2': 'left_wing_e_02', 'LFeelerC3': 'left_wing_e_03', 'Neck': 'neck',
                  'Head': 'head', 'REar': 'right_ear', 'RootJaw': 'root_jaw', 'LowerJaw': 'lower_jaw', 'UpperJaw': 'upper_jaw',
                  'LEar': 'left_ear'},
    'pm0825_13': {'Hips': 'hips', 'FeelerB': 'root_skirt', 'SkirtE1': 'left_skirt_l', 'SkirtE3': 'left_skirt_n',
                  'SkirtE2': 'left_skirt_m', 'SkirtL1': 'right_skirt_i', 'SkirtL3': 'right_skirt_j', 'SkirtL2': 'right_skirt_k',
                  'SkirtD1': 'left_skirt_i', 'SkirtD2': 'left_skirt_j', 'SkirtD3': 'left_skirt_k', 'SkirtF1': 'left_skirt_o',
                  'SkirtF2': 'left_skirt_p', 'SkirtF3': 'left_skirt_q', 'SkirtM1': 'right_skirt_f', 'SkirtM3': 'right_skirt_g',
                  'SkirtM2': 'right_skirt_h', 'SkirtK1': 'right_skirt_l', 'SkirtK3': 'right_skirt_m', 'SkirtK2': 'right_skirt_n',
                  'SkirtN1': 'right_skirt_c', 'SkirtN2': 'right_skirt_e', 'SkirtN3': 'right_skirt_d', 'SkirtC1': 'left_skirt_f',
                  'SkirtC3': 'left_skirt_h', 'SkirtC2': 'left_skirt_g', 'SkirtB1': 'left_skirt_c', 'SkirtB3': 'left_skirt_e',
                  'SkirtB2': 'left_skirt_d', 'SkirtJ1': 'right_skirt_o', 'SkirtJ3': 'right_skirt_p', 'SkirtJ2': 'right_skirt_q',
                  'SkirtG1': 'left_skirt_r', 'SkirtG2': 'left_skirt_s', 'SkirtG3': 'left_skirt_t', 'SkirtH1': 'skirt_b',
                  'SkirtH2': 'left_skirt_b', 'SkirtH3': 'right_skirt_b', 'SkirtA1': 'skirt_a', 'SkirtA3': 'left_skirt_a',
                  'SkirtA2': 'right_skirt_a', 'SkirtI1': 'right_skirt_r', 'SkirtI2': 'right_skirt_t', 'SkirtI3': 'right_skirt_s',
                  'RThigh': 'right_leg_01', 'RLeg': 'right_leg_02', 'RFoot': 'right_foot', 'RToeA1': 'right_foot_ring_01',
                  'RToeA2': 'right_foot_ring_02', 'RToeA3': 'right_foot_ring_03', 'RToeC1': 'right_foot_index_01',
                  'RToeC2': 'right_foot_index_02', 'RToeC3': 'right_foot_index_03', 'RToeD': 'right_foot_thumb',
                  'RToeB1': 'right_foot_middle_01', 'RToeB2': 'right_foot_middle_02', 'RToeB3': 'right_foot_middle_03',
                  'LThigh': 'left_leg_01', 'LLeg': 'left_leg_02', 'LFoot': 'left_foot', 'LToeB1': 'left_foot_middle_01',
                  'LToeB2': 'left_foot_middle_02', 'LToeB3': 'left_foot_middle_03', 'LToeA1': 'left_foot_ring_01',
                  'LToeA2': 'left_foot_ring_02', 'LToeA3': 'left_foot_ring_03', 'LToeC1': 'left_foot_index_01',
                  'LToeC2': 'left_foot_index_02', 'LToeC3': 'left_foot_index_03', 'LToeD': 'left_foot_thumb', 'Spine': 'spine',
                  'RShoulder': 'right_shoulder', 'RArm': 'right_arm_01', 'RForeArm': 'right_arm_02', 'RHand': 'right_hand',
                  'RFeelerA': 'right_feeler_a', 'RFeelerD1': 'right_feeler_d_01', 'RFeelerD2': 'right_feeler_d_02',
                  'RFeelerC1': 'right_feeler_c_01', 'RFeelerC2': 'right_feeler_c_02', 'RFeelerB1': 'right_feeler_b_01',
                  'RFeelerB2': 'right_feeler_b_02', 'LShoulder': 'left_shoulder', 'LArm': 'left_arm_01', 'LForeArm': 'left_arm_02',
                  'LHand': 'left_hand', 'LFeelerA': 'left_feeler_a', 'LFeelerD1': 'left_feeler_d_01', 'LFeelerD2': 'left_feeler_d_02',
                  'LFeelerC1': 'left_feeler_c_01', 'LFeelerC2': 'left_feeler_c_02', 'LFeelerB1': 'left_feeler_b_01',
                  'LFeelerB2': 'left_feeler_b_02', 'Neck': 'neck', 'Head': 'head', 'RootJaw': 'root_jaw', 'LowerJaw': 'lower_jaw',
                  'UpperJaw': 'upper_jaw', 'FeelerA': 'feeler'},
    'pm0825_14': {'Hips': 'hips', 'Tail1': 'tail_01', 'Tail2': 'tail_02', 'Tail3': 'tail_03', 'Tail4': 'tail_04',
                  'RThigh': 'right_leg_01', 'RLeg': 'right_leg_02', 'RFoot': 'right_foot', 'RToeC1': 'right_foot_index_01',
                  'RToeC2': 'right_foot_index_02', 'RToeC3': 'right_foot_index_03', 'RToeB1': 'right_foot_middle_01',
                  'RToeB2': 'right_foot_middle_02', 'RToeB3': 'right_foot_middle_03', 'RToeD': 'right_foot_thumb',
                  'RToeA1': 'right_foot_ring_01', 'RToeA2': 'right_foot_ring_02', 'RToeA3': 'right_foot_ring_03',
                  'LThigh': 'left_leg_01', 'LLeg': 'left_leg_02', 'LFoot': 'left_foot', 'LToeD': 'left_foot_thumb',
                  'LToeA1': 'left_foot_ring_01', 'LToeA2': 'left_foot_ring_02', 'LToeA3': 'left_foot_ring_03',
                  'LToeC1': 'left_foot_index_01', 'LToeC2': 'left_foot_index_02', 'LToeC3': 'left_foot_index_03',
                  'LToeB1': 'left_foot_middle_01', 'LToeB2': 'left_foot_middle_02', 'LToeB3': 'left_foot_middle_03', 'Spine': 'spine',
                  'RShoulder': 'right_shoulder', 'RArm': 'right_wing_a_01', 'RClothA': 'right_wing_e', 'RForeArm': 'right_wing_a_02',
                  'RClothB': 'right_wing_f', 'RClothC': 'right_wing_g', 'RHand': 'right_wing_a_03', 'RFeelerA': 'right_wing_a_04',
                  'RFingerC': 'right_wing_d', 'RFingerA': 'right_wing_b', 'RFingerB': 'right_wing_c', 'LShoulder': 'left_shoulder',
                  'LArm': 'left_wing_a_01', 'LClothA': 'left_wing_e', 'LForeArm': 'left_wing_a_02', 'LClothB': 'left_wing_f',
                  'LClothC': 'left_wing_g', 'LHand': 'left_wing_a_03', 'LFeelerA': 'left_wing_a_04', 'LFingerA': 'left_wing_b',
                  'LFingerC': 'left_wing_d', 'LFingerB': 'left_wing_c', 'RFeelerB1': 'right_wing_h_01', 'RFeelerB2': 'right_wing_h_02',
                  'RFeelerB3': 'right_wing_h_03', 'LFeelerB1': 'left_wing_h_01', 'LFeelerB2': 'left_wing_h_02',
                  'LFeelerB3': 'left_wing_h_03', 'Neck': 'neck', 'Head': 'head', 'RootJaw': 'root_jaw', 'LowerJaw': 'lower_jaw',
                  'UpperJaw': 'upper_jaw', 'Hair': 'hair_01', 'RHairB1': 'right_hair_a_01', 'RHairB2': 'right_hair_a_02',
                  'RHairC1': 'right_hair_b_01', 'RHairC2': 'right_hair_b_02', 'LHairB1': 'left_hair_a_01', 'LHairB2': 'left_hair_a_02',
                  'LHairC1': 'left_hair_b_01', 'LHairC2': 'left_hair_b_02', 'HairA': 'hair_02'},
}


def _os_renommes(gc, gs, ic, is_):
    """Os dont le NOM trompe : d'un jeu à l'autre, les lettres des os annexes ont été
    décalées (Smogogo : « FeelerB » de Perle Étincelante est à la place de « feeler_e » de
    Violet, « FeelerC » à celle de « feeler_f »...). Le mouvement allait au mauvais os :
    pointes noires étirées, fumée de travers. Quand les deux squelettes se superposent, un
    os mal placé par son nom (écart > 2 % de la taille) prend l'os source qui est
    exactement au même endroit (< 0,3 %). Il en faut au moins trois : un décalage
    systématique, pas un hasard. Renvoie {clé cible: clé source} ou {}."""
    def positions(g, idx):
        sq = Squelette(g, None)
        return sq.monde(sq.R0[None], sq.T0[None], sq.S0[None])[1][0]
    pc, ps = positions(gc, ic), positions(gs, is_)
    joints = set()
    for sk in gc.get('skins', []):
        joints |= set(sk['joints'])
    def utile(k):
        return not re.match(r'pm\d{4}', k) and not k.endswith(('skin', '_tr')) and not k.startswith(('cusanim', 'lod', 'pointlight', 'sorting', 'eff'))
    # os de peau, et os parents sans sommet à eux (braises de Charbi : FeelerA1, sans
    # sommet, emporte FeelerA2)
    parents = {c: i for i, n in enumerate(gc['nodes']) for c in n.get('children', [])}
    porteurs = set(joints)
    for j in joints:
        while j in parents:
            j = parents[j]
            porteurs.add(j)
    cles_c = [k for k in ic if ic[k]['os'] in porteurs and utile(k)]
    cles_s = [k for k in is_ if utile(k)]
    if len(cles_c) < 5 or len(cles_s) < 5:
        return {}
    A = np.array([pc[ic[k]['os']] for k in cles_c]).reshape(-1, 3); B_ = np.array([ps[is_[k]['os']] for k in cles_s])
    memes = [k for k in cles_c if k in is_]
    if len(memes) < 3:
        return {}
    # rapport de taille entre les deux modèles (mètres / centimètres)
    ra = [(np.linalg.norm(pc[ic[k]['os']]), np.linalg.norm(ps[is_[k]['os']])) for k in memes]
    ra = [a / b for a, b in ra if a > 1e-4 and b > 1e-4]
    if not ra:
        return {}
    ech = float(np.median(ra))
    taille = float(np.ptp(A, axis=0).max()) or 1.0
    de_peau = np.array([ic[k]['os'] in joints for k in cles_c])
    def ecarts(e):
        return np.linalg.norm(A[:, None] - B_[None] * e, axis=2) / taille
    # rapport de taille : celui qui superpose le mieux les squelettes (la médiane se
    # trompe justement quand les noms sont décalés)
    ech = max((1.0, 100.0, 0.01, ech), key=lambda e: (ecarts(e).min(1)[de_peau] < 0.003).mean())
    D = ecarts(ech)
    i_s = {k: j for j, k in enumerate(cles_s)}
    # les deux squelettes doivent se superposer (même modèle, autre jeu) : sinon une
    # coïncidence de position ne prouve rien (Méga-Évolution contre forme de base)
    if (D.min(1)[de_peau] < 0.003).mean() < 0.6:
        return {}
    surs = {k for i, k in enumerate(cles_c) if k in i_s and D[i, i_s[k]] <= 0.02}
    libres = {j for k, j in i_s.items() if k not in surs}
    paires = {}
    # os superposés au même point (Dimoclès : trois à la taille) : d'abord celui qui PORTE
    # les mêmes os (descendance aux mêmes endroits), puis même numéro final, puis nom le
    # plus ressemblant
    def descendance(g, idx, cles):
        rang, d = {idx[k]['os']: i for i, k in enumerate(cles)}, []
        for k in cles:
            pile, vus = list(g['nodes'][idx[k]['os']].get('children', [])), []
            while pile:
                n = pile.pop()
                pile += g['nodes'][n].get('children', [])
                if n in rang:
                    vus.append(rang[n])
            d.append(vus)
        return d
    dc, ds_ = descendance(gc, ic, cles_c), descendance(gs, is_, cles_s)
    def porte(i, j):
        a, b = dc[i], ds_[j]
        if not a or not b:
            return float(bool(a) != bool(b))
        m = D[np.ix_(a, b)] < 0.003
        return round(1 - (m.any(1).sum() + m.any(0).sum()) / (len(a) + len(b)), 2)
    numero = lambda k: (re.findall(r'\d+$', k) or ['01'])[0]
    parente = lambda a, b: -round(difflib.SequenceMatcher(None, a, b).ratio(), 3)
    cand = sorted((round(D[i, j], 3), porte(i, j), numero(cles_s[j]) != numero(cles_c[i]), parente(cles_c[i], cles_s[j]), i, j)
                  for i, k in enumerate(cles_c) if k not in surs for j in libres if D[i, j] < 0.003)
    for _d, _p, _f, _n, i, j in cand:
        if cles_c[i] in paires or j not in libres:
            continue
        paires[cles_c[i]] = cles_s[j]
        libres.discard(j)
    decales = [k for k in paires if k in is_ and ic[k]['os'] in joints]
    return paires if len(decales) >= 3 else {}


def _cible_prete(cible, gs, bs):
    """Modèle cible, avec les nœuds et morceaux dont le jeu source a besoin (transfert_prepare)."""
    import transfert_prepare as tp
    gc, bc = glb.lire(cible)
    bc = bytearray(bc)
    faits = tp.detacher(gc, bc, gs, bs, _ajouter)
    tp.ajouter_ssc(gc, gs)
    return gc, bc, faits


def _transferer_local(cible, source, prefixe='za_', garder_originales=True):
    """Version 2 : piste par piste, sans rééchantillonnage.
    Les repères locaux des os sont les mêmes d'un jeu à l'autre (vérifié sur
    Pikachu : 0° d'écart), donc on applique le mouvement local de chaque os
    par rapport à sa pose de repos :
      rotation  = repos_cible x inverse(repos_source) x rotation_source
      position  = repos_cible + (position_source - repos_source) x rapport de taille
      échelle   = repos_cible x échelle_source / repos_source
    Les os « SSC » (qui n'héritent pas de l'échelle du parent) portent leur
    position sur un nœud « nom_ssc » dans les deux jeux : on la lit et on
    l'écrit là, et ce nœud reçoit l'échelle inverse du parent."""
    gs, bs = glb.lire(source)
    gc, bc, _detaches = _cible_prete(cible, gs, bs)
    def index(g):
        d = {}
        for i, n in enumerate(g['nodes']):
            nm = n.get('name', '')
            if 'mesh' in n or not nm:
                continue
            if nm.endswith('_ssc'):
                d.setdefault(nom_commun(nm[:-4]), {})['ssc'] = i
            else:
                d.setdefault(nom_commun(nm), {})['os'] = i
        return {k: v for k, v in d.items() if 'os' in v}
    ic, is_ = index(gc), index(gs)
    imposes = {nom_commun(c): nom_commun(s_) for c, s_ in LIENS_IMPOSES.get(os.path.basename(source)[:9], {}).items()}
    renommes = {c: s_ for c, s_ in imposes.items() if c in ic and s_ in is_} or _os_renommes(gc, gs, ic, is_)
    if renommes:
        # chaque os source prend la clé de l'os cible qui est à sa place ; les autres
        # gardent leur nom, avec un « ~ » si ce nom désigne maintenant un autre os
        pris, neuf = set(renommes.values()), {}
        for k, v in is_.items():
            if k not in pris:
                neuf[k + '~' if k in renommes else k] = v
        for kc, ks in renommes.items():
            neuf[kc] = is_[ks]
        is_ = neuf
    communs = [k for k in ic if k in is_]
    # Variantes de noms entre jeux (Tyranocif : « Spine »/« Neck1 » d'Épée,
    # « spine_01 »/« neck » de Z-A ; Lugia : « Jaw » / « lower_jaw ») : si le
    # nom exact manque, on essaie ces variantes, sans prendre un os déjà pris.
    alias = {'jaw': ['lower_jaw', 'jaw_01'], 'lower_jaw': ['jaw']}
    pris_s = set(communs)
    for kc in list(ic):
        if kc in is_ or kc in pris_s:
            continue
        variantes = [kc + '_01', re.sub(r'_0?1$', '', kc)] + alias.get(kc, [])
        for v in variantes:
            if v != kc and v in is_ and v not in pris_s:
                is_[kc] = is_[v]
                pris_s.add(v)
                communs.append(kc)
                break
    proches = _apparier_par_position(gc, gs, ic, is_, communs)
    for kc, ks in proches.items():
        # même traitement que les noms identiques : on range la source sous la clé cible
        is_[kc] = is_.pop(ks) if ks in is_ else is_[kc]
        communs.append(kc)
    parent_c = {}
    for i, n in enumerate(gc['nodes']):
        for c in n.get('children', []):
            parent_c[c] = i
    parent_s = {}
    for i, n_ in enumerate(gs['nodes']):
        for c_ in n_.get('children', []):
            parent_s[c_] = i
    par_de = {id(gc): parent_c, id(gs): parent_s}
    def _rot_monde(g, i):
        # orientation au repos d'un nœud dans le monde (produit des rotations)
        q = np.array([0, 0, 0, 1.0])
        while i is not None:
            r = np.array(g['nodes'][i].get('rotation', [0, 0, 0, 1]), float)
            q = qmul(r / (np.linalg.norm(r) or 1), q)
            i = par_de[id(g)].get(i)
        return q
    def T0(g, i): return np.array(g['nodes'][i].get('translation', [0, 0, 0]), float)
    def R0(g, i): return np.array(g['nodes'][i].get('rotation', [0, 0, 0, 1]), float)
    def S0(g, i): return np.array(g['nodes'][i].get('scale', [1, 1, 1]), float)
    def pos(idx, k): return idx[k].get('ssc', idx[k]['os'])
    # Échelle au repos de chaque nœud dans le monde. Perle Étincelante règle la taille du
    # Pokémon par l'échelle d'« Origin » (Rayquaza : 0,67), compensée plus bas : une
    # position locale n'y vaut pas la même longueur que dans Violet ou Z-A. Avant
    # (28/12/2026), le déplacement du corps était ajouté sans en tenir compte : 320
    # modèles sur 500 flottaient, s'enfonçaient ou sautaient mal.
    ech_m = {}
    for g_ in (gc, gs):
        sq_ = Squelette(g_, None)
        ech_m[id(g_)] = sq_.monde(sq_.R0[None], sq_.T0[None], sq_.S0[None])[2][0]
    def ech_parent(g, i):
        p_ = par_de[id(g)].get(i)
        return np.ones(3) if p_ is None else ech_m[id(g)][p_]
    # rapport de taille : médiane des rapports de longueur d'os (dans le monde)
    rap = []
    for k in communs:
        a = np.linalg.norm(T0(gc, pos(ic, k)) * ech_parent(gc, pos(ic, k)))
        b = np.linalg.norm(T0(gs, pos(is_, k)) * ech_parent(gs, pos(is_, k)))
        if a > 1e-4 and b > 1e-4:
            rap.append(a / b)
    ech = float(np.median(rap)) if rap else 1.0
    joints_c = set()
    for sk in gc.get('skins', []):
        # les nœuds « ...Skin » et la racine pmXXXX portent le maillage : ce ne sont pas des os animés
        joints_c |= {j for j in sk['joints'] if not gc['nodes'][j].get('name', '').endswith(('_ssc', 'Skin'))
                     and not re.match(r'pm\d{4}', gc['nodes'][j].get('name', ''))}
    noms_c = {ic[k]['os'] for k in communs}
    taux = len(joints_c & noms_c) / max(1, len(joints_c))
    # nœud de la source -> (clé commune, rôle)
    role_s = {}
    for k in communs:
        role_s[is_[k]['os']] = (k, 'os')
        if 'ssc' in is_[k]:
            role_s[is_[k]['ssc']] = (k, 'ssc')
    # os cible -> nœud ssc de ses enfants (pour l'échelle inverse)
    enfants_ssc = {}
    for k, v in ic.items():
        if 'ssc' in v and v['ssc'] in parent_c:
            enfants_ssc.setdefault(parent_c[v['ssc']], []).append(v['ssc'])
    # Visibilité des morceaux (poids de la morph target, 1 = caché) : la
    # source a ses pistes sur SES maillages (Violet : left_openwing_mesh),
    # la cible a les siens (BDSP : LOpenWingSkin). On les relie par le nom
    # normalisé. Avant (23/12/2026), ces pistes étaient perdues : ailes
    # ouvertes de Cornèbre toujours visibles, ou au mauvais moment.
    def _nom_morceau(nm):
        # Épée et UL n'ont qu'un numéro (« pm0753_00_LWingSkin »), les autres jeux deux
        # (« pm0753_00_00_left_wing_mesh ») : avant le 28/12/2026 seul le second cas
        # était reconnu, et 50 modèles gardaient l'aile dépliée au repos (Passerouge...).
        nm = re.sub(r'^pm\d{4}(_\d\d){1,2}_', '', nm or '').lower()
        nm = re.sub(r'(_?mesh|skin)(_lod\d)?$', '', nm)
        nm = re.sub(r'(^|_)left(_|$)', r'\1l\2', nm)
        nm = re.sub(r'(^|_)right(_|$)', r'\1r\2', nm)
        nm = nm.replace('_', '')
        # « LWingClose », « left_closewing », « closed_wing » : même morceau
        for etat in ('closed', 'close', 'open', 'spread', 'pose'):
            if etat in nm:
                return nm.replace(etat, '') + ':' + etat.replace('closed', 'close')
        return nm
    morceaux_c = {}
    for i_, nd_ in enumerate(gc['nodes']):
        if 'mesh' in nd_ and len((gc['meshes'][nd_['mesh']]['primitives'][0].get('targets') or [])) == 1:
            morceaux_c.setdefault(_nom_morceau(nd_.get('name')), i_)
    # Morceaux dont le nom diffère d'un jeu à l'autre (canon / cannon) : reliés par
    # la forme, s'ils occupent la même place au repos (à 4 % de la taille près).
    def _boites(g):
        out, lo, hi = {}, [], []
        for i_, nd_ in enumerate(g['nodes']):
            if 'mesh' in nd_:
                aa = [g['accessors'][p_['attributes']['POSITION']] for p_ in g['meshes'][nd_['mesh']]['primitives']]
                aa = [a_ for a_ in aa if 'min' in a_ and 'max' in a_]
                if not aa:
                    continue
                b_ = np.r_[np.min([a_['min'] for a_ in aa], 0), np.max([a_['max'] for a_ in aa], 0)]
                lo.append(b_[:3]); hi.append(b_[3:])
                if len(g['meshes'][nd_['mesh']]['primitives'][0].get('targets') or []) == 1:
                    out[i_] = b_
        H = float((np.max(hi, 0) - np.min(lo, 0))[1]) if lo else 1.0
        return {k_: v_ / max(H, 1e-9) for k_, v_ in out.items()}
    morceau_de = {}
    boites_c, boites_s = _boites(gc), _boites(gs)
    for n_ in boites_s:
        m_ = morceaux_c.get(_nom_morceau(gs['nodes'][n_].get('name')))
        if m_ is not None:
            morceau_de[n_] = m_
    libres = [c_ for c_ in boites_c if c_ not in morceau_de.values()]
    restes = [n_ for n_ in boites_s if n_ not in morceau_de]
    for d_, n_, c_ in sorted((float(np.abs(boites_s[n_] - boites_c[c_]).max()), n_, c_) for n_ in restes for c_ in libres):
        if d_ < 0.04 and n_ not in morceau_de and c_ not in morceau_de.values():
            morceau_de[n_] = c_
    nouvelles = []
    cache_t = {}
    for an in gs.get('animations', []):
        canaux, samplers = [], []
        def ajoute(inp, vals, typ, noeud, chemin):
            key = (an['name'], inp)
            if key not in cache_t:
                cache_t[key] = _ajouter(gc, bc, _acc(gs, bs, inp).copy(), 'SCALAR')
            samplers.append({'input': cache_t[key], 'output': _ajouter(gc, bc, vals, typ), 'interpolation': 'LINEAR'})
            canaux.append({'sampler': len(samplers) - 1, 'target': {'node': noeud, 'path': chemin}})
        # Échelle SSC sans équivalent dans la cible : Z-A compense l'échelle
        # d'un parent sur le nœud « enfant_ssc » (spine_01 x0.8, spine_02_ssc
        # x1.25). Perle Étincelante n'a pas de SSC : sans reporter ce facteur
        # sur l'os cible, les 0.8 s'empilent et la tête de Pikachu s'écrase.
        fac_ssc = {}
        for c in an['channels']:
            n_, ch_ = c['target']['node'], c['target'].get('path')
            if ch_ == 'scale' and n_ in role_s and role_s[n_][1] == 'ssc' and 'ssc' not in ic[role_s[n_][0]]:
                fac_ssc[role_s[n_][0]] = _acc(gs, bs, an['samplers'][c['sampler']]['output']).astype(float)
        for c in an['channels']:
            n, ch = c['target']['node'], c['target'].get('path')
            if ch == 'weights':
                cible_m = morceau_de.get(n)
                s = an['samplers'][c['sampler']]
                if cible_m is not None:
                    key = (an['name'], s['input'])
                    if key not in cache_t:
                        cache_t[key] = _ajouter(gc, bc, _acc(gs, bs, s['input']).copy(), 'SCALAR')
                    samplers.append({'input': cache_t[key], 'interpolation': 'STEP',
                                     'output': _ajouter(gc, bc, _acc(gs, bs, s['output']).astype(np.float32).reshape(-1, 1), 'SCALAR')})
                    canaux.append({'sampler': len(samplers) - 1, 'target': {'node': cible_m, 'path': 'weights'}})
                continue
            if n not in role_s or ch not in ('translation', 'rotation', 'scale'):
                continue
            k, role = role_s[n]
            s = an['samplers'][c['sampler']]
            v = _acc(gs, bs, s['output']).astype(float)
            os_c, os_s = ic[k]['os'], is_[k]['os']
            if ch == 'rotation' and role == 'os':
                q = qmul(np.repeat(qmul(R0(gc, os_c), qinv(R0(gs, os_s)))[None], len(v), 0), v)
                q /= np.linalg.norm(q, axis=1, keepdims=True)
                ajoute(s['input'], q, 'VEC4', os_c, 'rotation')
            elif ch == 'translation':
                # la position est sur le nœud ssc s'il existe, dans les deux jeux
                if role == 'os' and 'ssc' in is_[k]:
                    continue
                cible_t = pos(ic, k)
                # Le déplacement est exprimé dans le repère de l'os PARENT : on le
                # fait passer du repère (au repos) du parent source à celui du
                # parent cible, comme pour les rotations. Avant (23/12/2026),
                # ajouté tel quel : quand les deux parents ne sont pas orientés
                # pareil, « vers le haut » devenait autre chose (couvercle de
                # Polthégeist, qui suit la tête par ses déplacements, flottait).
                d_ = (v - T0(gs, n)) * ech_parent(gs, n) * ech
                q_ = qmul(qinv(_rot_monde(gc, parent_c.get(cible_t))), _rot_monde(gs, parent_s.get(n)))
                e_c = ech_parent(gc, cible_t)
                t = T0(gc, cible_t) + qrot(np.repeat(q_[None], len(d_), 0), d_) / np.where(np.abs(e_c) < 1e-6, 1, e_c)
                ajoute(s['input'], t, 'VEC3', cible_t, 'translation')
            elif ch == 'scale' and role == 'os':
                sc_ = S0(gc, os_c) * v / np.where(S0(gs, os_s) == 0, 1, S0(gs, os_s))
                if k in fac_ssc:
                    f_ = fac_ssc[k]
                    sc_ = sc_ * (f_ if len(f_) == len(sc_) else f_[:1])
                sc_ = np.where(np.abs(sc_) < 1e-4, 1e-4, sc_)
                ajoute(s['input'], sc_, 'VEC3', os_c, 'scale')
                for e in enfants_ssc.get(os_c, []):
                    ajoute(s['input'], 1 / sc_, 'VEC3', e, 'scale')
        if canaux:
            nouvelles.append({'name': prefixe + an['name'], 'channels': canaux, 'samplers': samplers,
                              'extras': {'transfert': {'source': os.path.basename(source),
                                                       'os_retrouves': round(taux * 100, 1)}}})
    if not garder_originales:
        gc['animations'] = []
    # attente sans code numérique d'abord (« 10000_defaultwait01_loop » de Z-A
    # est faite pour un autre état du Pokémon)
    # attentes d'abord, celle SANS code numérique en 1re (validé par
    # l'utilisateur le 19/12/2026) : Pingoléon de Violet sur terre et non à la
    # nage, Pikachu de Z-A dans son attente normale. Ne pas changer cet ordre
    # sans le lui demander.
    nouvelles.sort(key=lambda a: ('defaultwait01_loop' not in a['name'],
                                  bool(re.search(r'(^|_)\d{4,}_', a['name'])), a['name']))
    gc['animations'] = nouvelles + gc.get('animations', [])
    gc.setdefault('extras', {})['transfert_animations'] = {
        'source': os.path.basename(source), 'os_retrouves_pourcent': round(taux * 100, 1),
        'rapport_de_taille': round(ech, 4), 'morceaux_detaches': _detaches,
        'apparies_par_position': {gc['nodes'][ic[k]['os']]['name']: gs['nodes'][is_[k]['os']]['name'] for k in proches},
        'os_renommes': {gc['nodes'][ic[k]['os']]['name']: gs['nodes'][is_[k]['os']]['name'] for k in renommes},
        'os_cible_sans_correspondance': sorted(gc['nodes'][j]['name'] for j in joints_c if j not in noms_c)}
    liens = {ic[k]['os']: is_[k]['os'] for k in communs}
    return gc, bc, gs, bs, liens, taux, len(nouvelles)


def transferer(cible, source, sortie, prefixe='za_', garder_originales=True):
    """Transfert avec choix du calcul par la mesure (28/12/2026, voir transfert_exact.py) :
    l'ancien (repères locaux), la déformation de la peau, ou les squelettes réalignés.
    Le choix et les écarts mesurés sont notés dans extras.transfert_animations."""
    import transfert_exact as tx
    gc, bc, gs, bs, liens, taux, nb = _transferer_local(cible, source, prefixe, garder_originales)
    info = gc['extras']['transfert_animations']
    faites = {a['name'][len(prefixe):]: a for a in gc['animations'][:nb]}
    if nb:
        X = tx.Transfert(gc, bc, gs, bs, liens)
        if X.valable:
            mode, ecarts = X.choisir(lambda an, t: X.C.pose(faites[an['name']], t) if an['name'] in faites
                                     else X.C.repos[None].repeat(len(t), 0))
            info['calcul'], info['ecarts_mesures'] = mode, ecarts
            info['ecart_au_repos'] = round(min(X.repos, X.repos_aligne), 2)
            if mode != 'ancien':
                gc, bc = _recalculer(X, mode, cible, gc, bc, gs, nb, prefixe)
                noms = lambda g, i: g['nodes'][i].get('name')
                info['liens_changes'] = {noms(gc, i): noms(gs, j) for i, j in X.liens[mode].items() if liens.get(i) != j}
                utiles = {j for j in X.C.joints if not re.search(r'(_ssc|Skin)$|^pm\d{4}', noms(gc, j) or '')}
                taux = len(utiles & set(X.liens[mode])) / max(1, len(utiles))
                info['os_retrouves_pourcent'] = round(taux * 100, 1)
                info['os_cible_sans_correspondance'] = sorted(noms(gc, j) for j in utiles - set(X.liens[mode]))
    gc['buffers'][0]['byteLength'] = len(bc)
    glb.ecrire(sortie, gc, bc, accents=True)
    return taux, nb


def _recalculer(X, mode, cible, ga, ba, gs, nb, prefixe):
    """Repart du fichier de la cible (sans les pistes de l'ancien calcul) et écrit les mêmes
    animations, dans le même ordre, avec les pistes d'os du mode choisi. Les pistes de
    visibilité (weights) de l'ancien calcul sont reprises telles quelles."""
    gc, bc, _detaches = _cible_prete(cible, gs, X.S.b)
    source = {a['name']: a for a in gs.get('animations', [])}
    neuves = []
    for a in ga['animations'][:nb]:
        an = source[a['name'][len(prefixe):]]
        t = X.S.temps(an)
        canaux, samplers = [], []
        entree = _ajouter(gc, bc, t.reshape(-1, 1), 'SCALAR')
        for i, pistes in X.pistes(mode, an, t).items():
            for chemin, repos in (('translation', X.C.T0), ('rotation', X.C.R0), ('scale', X.C.S0)):
                v = pistes.get(chemin)
                if v is None:
                    continue
                tol = 2e-5 if chemin != 'translation' else 2e-5 * max(X.H, 1e-3)
                fixe = np.abs(v - v[0]).max() < tol
                if fixe and min(np.abs(v[0] - repos[i]).max(), np.abs(v[0] + repos[i]).max() if chemin == 'rotation' else 9) < tol:
                    continue        # immobile, à sa place de repos : rien à écrire
                e_ = entree
                if fixe:
                    e_, v = _ajouter(gc, bc, t[[0, -1]].reshape(-1, 1), 'SCALAR'), v[[0, -1]]
                samplers.append({'input': e_, 'output': _ajouter(gc, bc, v, 'VEC4' if chemin == 'rotation' else 'VEC3'),
                                 'interpolation': 'LINEAR'})
                canaux.append({'sampler': len(samplers) - 1, 'target': {'node': i, 'path': chemin}})
        for c in a['channels']:
            if c['target'].get('path') == 'weights':
                s = a['samplers'][c['sampler']]
                samplers.append({'input': _ajouter(gc, bc, _acc(ga, ba, s['input']).copy(), 'SCALAR'), 'interpolation': 'STEP',
                                 'output': _ajouter(gc, bc, _acc(ga, ba, s['output']).copy(), 'SCALAR')})
                canaux.append({'sampler': len(samplers) - 1, 'target': dict(c['target'])})
        if not canaux:              # animation sans aucun mouvement : garder sa durée
            samplers.append({'input': entree, 'output': _ajouter(gc, bc, np.repeat(X.C.T0[:1], len(t), 0), 'VEC3'), 'interpolation': 'LINEAR'})
            canaux.append({'sampler': 0, 'target': {'node': 0, 'path': 'translation'}})
        neuves.append({'name': a['name'], 'channels': canaux, 'samplers': samplers, 'extras': a.get('extras', {})})
    gc['animations'] = neuves + (gc.get('animations', []) if len(ga['animations']) > nb else [])
    gc['extras'] = ga['extras']
    return gc, bc


if __name__ == '__main__':
    t, n = transferer(sys.argv[1], sys.argv[2], sys.argv[3], *(sys.argv[4:5] or ['za_']))
    print(f'{n} animation(s) transferee(s), {t * 100:.0f} % des os retrouves')
