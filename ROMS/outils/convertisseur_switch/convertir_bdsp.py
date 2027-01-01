# -*- coding: utf-8 -*-
# Perle Étincelante / Diamant Étincelant (BDSP) -> glTF (.glb).
#
# Les modèles de BDSP (moteur Unity) reprennent ceux d'Épée/Bouclier : mêmes
# noms de morceaux (FireCore, FireMask...), mêmes réglages de matériaux
# (préfixés d'un « _ » : _Col0Tex, _EmissionMaskUse...), mêmes textures.
# On lit donc les paquets Unity (UnityPy) et on les range dans la MÊME
# structure que gfbmdl.lire (Épée) : vers_glb.ecrire fait le reste, avec
# toutes ses corrections (flammes à masques, aura de Motisma, lueurs...).
#
# Paquets (Data/StreamingAssets/AssetAssistant/Pokemon Database/pokemons) :
#   common/pmNNNN_FF      maillages, textures communes, animations
#   common/pmNNNN_FF_VV   textures de la variante (00 normal, 01 chromatique)
#   battle/pmNNNN_FF_VV   le Pokémon monté (squelette, matériaux)
# Unity compte en main gauche : X est inversé (positions, normales,
# rotations) et l'ordre des sommets des triangles est retourné.
#
# Version 2 : modèle, squelette, matériaux, textures, chromatique et
# animations (bdsp_anim.py).
import math
import os
import sys
import traceback
from memoire import tout_faire

import numpy as np

# Python 3.8 (installé sur ce PC) : la version d'UnityPy que pip y installe
# utilise functools.cache, apparu en Python 3.9. Même chose en plus ancien :
# un cache sans limite.
import functools
if not hasattr(functools, 'cache'):
    functools.cache = functools.lru_cache(maxsize=None)

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
VERSION = 'v1'  # à augmenter pour tout reconvertir
SOUS = os.path.join('Data', 'StreamingAssets', 'AssetAssistant', 'Pokemon Database', 'pokemons')
# Smogo : ses matériaux de fumée (SmokeCore) n'ont aucune texture branchée, alors que les
# images sont dans son paquet. Smogogo utilise les mêmes images dans les mêmes matériaux :
# on reprend son branchement. Avant, fumée jetée (prise pour un effet d'écran).
FUMEE_EMPRUNTEE = {'pm0109': 'pm0110'}
# Volutes intermittentes (vers_glb._boucle_volutes)
VOLUTES = ('pm0109', 'pm0110')
PEAU_UN_OS = False   # attacher aussi les morceaux tenus par un seul os
# noms des textures : Unity -> Épée
SAMPLERS = {'L1Col0Tex': 'LyCol0Tex', 'Mask0Tex': 'Mask0Texture', 'Mask1Tex': 'Mask1Texture'}
COULEURS = {'BaseColor': 'BaseColor0', 'LayerColor': 'LayerColor0'}


def _lineaire(v):
    """Couleur d'un matériau Unity : écrite en sRGB, convertie en lumière linéaire par
    Unity avant le calcul. Épée la range déjà en linéaire (Dracaufeu : 0,032 dans Épée =
    0,196 ici). Avant, lue telle quelle : flammes délavées (saumon au lieu d'orange)."""
    return tuple(x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in (v['r'], v['g'], v['b']))


def _couleurs_rares(chemins):
    """Matériaux « ..._rare » des paquets chromatiques -> {matériau: couleurs n° 1}."""
    import UnityPy
    out = {}
    chemins = [c for c in chemins if os.path.exists(c)]
    for o in (UnityPy.load(*chemins).objects if chemins else []):
        if o.type.name != 'Material':
            continue
        t = o.read_typetree()
        if not t['m_Name'].endswith('_rare'):
            continue
        nom = t['m_Name'].split('-', 1)[-1][:-len('_rare')]
        cs = {k.lstrip('_'): v for k, v in t['m_SavedProperties']['m_Colors']}
        out[nom] = {n + '1': _lineaire(cs[n]) for n in ('BaseColor', 'LayerColor') if n in cs}
    return out


def _brancher_fumee(mod, images, env, d, espece):
    """Voir FUMEE_EMPRUNTEE."""
    autre = FUMEE_EMPRUNTEE.get(espece)
    if not autre:
        return
    import UnityPy
    b = autre + '_00'
    chemins = [os.path.join(d, 'common', b), os.path.join(d, 'common', b + '_00'), os.path.join(d, 'battle', b + '_00')]
    mod2, _im = lire(UnityPy.load(*[c for c in chemins if os.path.exists(c)]), b + '_00')
    modele = {m['nom']: {t['sampler']: (mod2['textures'][t['index']], t['wrap']) for t in m['textures']} for m in mod2['materiaux']}
    propres = {o.read().m_Name: o for o in env.objects if o.type.name == 'Texture2D'}
    for m in mod['materiaux']:
        if not m['nom'].startswith('SmokeCore') or m['nom'] not in modele:
            continue
        deja = {t['sampler']: t for t in m['textures']}
        for s, (n_t, wrap) in modele[m['nom']].items():
            if n_t not in propres or not mod['textures'][deja[s]['index'] if s in deja else 0].startswith('dummy'):
                continue
            if n_t not in mod['textures']:
                mod['textures'].append(n_t)
                images[n_t] = propres[n_t].read().image
            t = {'sampler': s, 'index': mod['textures'].index(n_t), 'wrap': wrap}
            if s in deja:
                deja[s].update(t)
            else:
                m['textures'].append(t)


def _euler(q):
    """Quaternion (x, y, z, w) -> angles (rx, ry, rz) tels que R = Rz.Ry.Rx
    (convention d'Épée, voir vers_glb._mat)."""
    x, y, z, w = q
    n = math.sqrt(x * x + y * y + z * z + w * w) or 1.0
    x, y, z, w = x / n, y / n, z / n, w / n
    m20 = 2 * (x * z - w * y)
    m21 = 2 * (y * z + w * x)
    m22 = 1 - 2 * (x * x + y * y)
    m10 = 2 * (x * y + w * z)
    m00 = 1 - 2 * (y * y + z * z)
    ry = math.asin(max(-1.0, min(1.0, -m20)))
    return (math.atan2(m21, m22), ry, math.atan2(m10, m00))


def _quat_mat(R):
    """Matrice de rotation 3x3 -> quaternion (x, y, z, w)."""
    t = R[0, 0] + R[1, 1] + R[2, 2]
    if t > 0:
        s_ = math.sqrt(t + 1.0) * 2
        q = ((R[2, 1] - R[1, 2]) / s_, (R[0, 2] - R[2, 0]) / s_, (R[1, 0] - R[0, 1]) / s_, 0.25 * s_)
    elif R[0, 0] > R[1, 1] and R[0, 0] > R[2, 2]:
        s_ = math.sqrt(1.0 + R[0, 0] - R[1, 1] - R[2, 2]) * 2
        q = (0.25 * s_, (R[0, 1] + R[1, 0]) / s_, (R[0, 2] + R[2, 0]) / s_, (R[2, 1] - R[1, 2]) / s_)
    elif R[1, 1] > R[2, 2]:
        s_ = math.sqrt(1.0 + R[1, 1] - R[0, 0] - R[2, 2]) * 2
        q = ((R[0, 1] + R[1, 0]) / s_, 0.25 * s_, (R[1, 2] + R[2, 1]) / s_, (R[0, 2] - R[2, 0]) / s_)
    else:
        s_ = math.sqrt(1.0 + R[2, 2] - R[0, 0] - R[1, 1]) * 2
        q = ((R[0, 2] + R[2, 0]) / s_, (R[1, 2] + R[2, 1]) / s_, 0.25 * s_, (R[1, 0] - R[0, 1]) / s_)
    n = math.sqrt(sum(c * c for c in q)) or 1.0
    return tuple(float(c / n) for c in q)


def _nombre(v):
    return int(v) if float(v).is_integer() else float(v)


def lire(env, nom_prefab):
    """Modèle BDSP -> structure de gfbmdl.lire. env : paquets UnityPy chargés."""
    try:
        from UnityPy.helpers.MeshHelper import MeshHandler
    except ImportError:  # anciennes versions d'UnityPy
        from UnityPy.export.MeshExporter import MeshHandler
    objets = {o.path_id: o for o in env.objects}
    # --- squelette : les Transform du Pokémon monté
    trs = [o for o in env.objects if o.type.name == 'Transform']
    t_tree = {o.path_id: o.read_typetree() for o in trs}
    go_nom = {}
    for o in env.objects:
        if o.type.name == 'GameObject':
            go_nom[o.path_id] = o.read_typetree()['m_Name']
    enfants = {}
    racines = []
    for pid, t in t_tree.items():
        p = t['m_Father']['m_PathID']
        if p and p in t_tree:
            enfants.setdefault(p, []).append(pid)
        else:
            racines.append(pid)
    ordre = []

    def visite(pid):
        ordre.append(pid)
        for c in t_tree[pid].get('m_Children', []):
            if c['m_PathID'] in t_tree:
                visite(c['m_PathID'])
    for r in racines:
        visite(r)
    index_os = {pid: i for i, pid in enumerate(ordre)}
    os_ = []
    for pid in ordre:
        t = t_tree[pid]
        p = t['m_Father']['m_PathID']
        q = t['m_LocalRotation']; ps = t['m_LocalPosition']; sc = t['m_LocalScale']
        nom_o = go_nom.get(t['m_GameObject']['m_PathID'], 'os%d' % len(os_))
        # « SSC » (l'os n'hérite pas de l'échelle de son parent) : dans Épée,
        # tous les os sauf la racine, Origin et les repères d'effets « Eff... ».
        # Unity n'a pas ce réglage ; sans lui, une animation qui agrandit un os
        # (Z-A, Violet...) agrandissait aussi tous ses enfants.
        # Exception : l'os posé sur « Origin » (Waist) hérite de son échelle,
        # car Perle Étincelante règle la taille du Pokémon par Origin (Steelix
        # 0,51) ; sans héritage, le corps était deux fois trop grand pour sa
        # peau (anneaux séparés).
        pere = go_nom.get(t_tree[p]['m_GameObject']['m_PathID'], '') if p in t_tree else ''
        ssc = False
        # Retour en arrière (b8) : PAS d'os « SSC ». Perle Étincelante est sous
        # Unity, où chaque os hérite de l'échelle de son parent ; ses propres
        # animations (Drascore, Darkrai, Heatran, Giratina...) sont faites pour
        # ça. Avec la règle d'Épée (b3), leurs os qui grossissent ou rétrécissent
        # ne déformaient plus leurs enfants comme dans le jeu : squelettes cassés.
        os_.append({'nom': nom_o,
                    'skin': False, 'parent': index_os.get(p, -1), 'ssc': ssc,
                    'S': (sc['x'], sc['y'], sc['z']),
                    'R': _euler((q['x'], -q['y'], -q['z'], q['w'])),
                    'Q': (q['x'], -q['y'], -q['z'], q['w']),
                    'T': (-ps['x'], ps['y'], ps['z'])})
    # Pose de liaison (bind pose) : la position des os dans le Pokémon monté
    # n'est PAS toujours celle où la peau a été attachée (Caratroc tourné de
    # 90°, mâchoire de Tyranocif rentrée dans la tête...). La vraie est dans
    # les maillages (m_BindPose = inverse de la matrice monde de chaque os).
    # On recalcule le repos local de chaque os à partir d'elle.
    F = np.diag([-1.0, 1.0, 1.0, 1.0])  # main gauche -> main droite
    import vers_glb as _vg
    # matrices monde du Pokémon monté (avant correction) : la pose de liaison
    # est donnée dans le repère du morceau (SkinnedMeshRenderer), qui n'est
    # pas toujours à l'origine (Steelix : décalé de 2 m, anneaux séparés)
    monde_monte = []
    for o in os_:
        # pose du Pokémon monté, gardée : Unity laisse à cette pose les os
        # qu'une animation ne fait pas bouger (anneaux de Steelix)
        o['monte'] = (o['T'], o['Q'], o['S'])
        par = monde_monte[o['parent']] if o['parent'] >= 0 else np.eye(4)
        monde_monte.append(par @ _vg._mat(o))
    monde_lie = {}
    for ro in [o for o in env.objects if o.type.name == 'SkinnedMeshRenderer']:
        try:
            r_ = ro.read(); me_ = r_.m_Mesh.read()
        except Exception:
            continue
        try:
            tr_ = r_.m_GameObject.read().m_Transform
            i_smr = index_os.get(getattr(tr_, 'path_id', None) or getattr(tr_, 'm_PathID', None))
        except Exception:
            i_smr = None
        W_smr = monde_monte[i_smr] if i_smr is not None else np.eye(4)
        # « TraGroup » : point qui ne sert qu'à trier les morceaux transparents ; la peau n'y est pas décalée
        # (ailes de Coxy sous le ventre).
        k_ = i_smr
        while k_ is not None and k_ >= 0:
            if os_[k_]['nom'].startswith('TraGroup'):
                W_smr = np.eye(4)
                break
            k_ = os_[k_]['parent']
        for b_, bp in zip(r_.m_Bones, me_.m_BindPose):
            i_ = index_os.get(b_.path_id)
            if i_ is None or i_ in monde_lie:
                continue
            M = np.array([[getattr(bp, 'e%d%d' % (r, c)) for c in range(4)] for r in range(4)], np.float64)
            try:
                monde_lie[i_] = W_smr @ (F @ np.linalg.inv(M) @ F)
            except np.linalg.LinAlgError:
                pass
    if monde_lie:
        mondes = []
        for i_, o in enumerate(os_):
            loc = _vg._mat(o)
            par = mondes[o['parent']] if o['parent'] >= 0 else np.eye(4)
            w = monde_lie.get(i_, par @ loc)
            mondes.append(w)
            if i_ in monde_lie:
                l_ = np.linalg.inv(par) @ w
                sc = np.linalg.norm(l_[:3, :3], axis=0)
                sc[sc == 0] = 1
                R_ = l_[:3, :3] / sc
                if np.linalg.det(R_) < 0:
                    # os en miroir (échelle négative, côté gauche/droit) : sans
                    # ce signe, la rotation lue était fausse et la peau se
                    # tordait (pattes d'Heatran, membres « cassés »)
                    sc[0] = -sc[0]
                    R_[:, 0] = -R_[:, 0]
                ry = math.asin(max(-1.0, min(1.0, -R_[2, 0])))
                o['R'] = (math.atan2(R_[2, 1], R_[2, 2]), ry, math.atan2(R_[1, 0], R_[0, 0]))
                o['Q'] = _quat_mat(R_)  # sans perte (pas d'angles d'Euler)
                o['T'] = tuple(float(x) for x in l_[:3, 3])
                o['S'] = tuple(float(x) for x in sc)
    # Os d'aide « trX » de Perle Étincelante (trLArm, trRHand...) : c'est LUI
    # que les animations font tourner, et il porte l'os suivant (LForeArm) ;
    # l'os « X » d'origine n'est qu'un enfant immobile qui tient la peau.
    # Dans Épée et les autres jeux, c'est « X » qui a ce rôle : sans cet
    # échange de noms, les animations de Z-A tournaient l'os d'aide et le
    # bras se cassait (Braségali). Le nom Unity reste noté pour lire les
    # animations du jeu (chemins d'os).
    for o in os_:
        o['nom_unity'] = o['nom']
    noms_ = {o['nom']: i for i, o in enumerate(os_)}
    for i, o in enumerate(os_):
        x = o['nom_unity']
        if x.startswith('tr') and x[2:] in noms_:
            j = noms_[x[2:]]
            if os_[j]['parent'] == i or (os_[j]['parent'] >= 0 and os_[os_[j]['parent']]['parent'] == i):
                o['nom'] = x[2:]
                os_[j]['nom'] = x[2:] + '_tr'
    # --- maillages et matériaux (un SkinnedMeshRenderer par morceau)
    textures_noms = ['dummy_col']
    tex_idx = {'dummy_col': 0}
    images = {}
    materiaux, mat_idx = [], {}
    rendus = [o for o in env.objects if o.type.name == 'SkinnedMeshRenderer']
    os_utilises = set()
    maillages = []

    def materiau(pptr):
        mo = pptr.deref() if hasattr(pptr, 'deref') else pptr.read()
        t = mo.read_typetree() if hasattr(mo, 'read_typetree') else mo
        nom = t['m_Name'].split('-', 1)[-1]
        if nom in mat_idx:
            return mat_idx[nom]
        sp = t['m_SavedProperties']
        fl = {k.lstrip('_'): _nombre(v) for k, v in sp['m_Floats']}
        cols = {COULEURS.get(k.lstrip('_'), k.lstrip('_')):
                (_lineaire(v) if k.lstrip('_') in COULEURS else (v['r'], v['g'], v['b'])) for k, v in sp['m_Colors']}
        cols.update({'BaseColorBrut': (v['r'], v['g'], v['b']) for k, v in sp['m_Colors'] if k == '_BaseColor'})
        texs = []
        for k, v in sp['m_TexEnvs']:
            s = SAMPLERS.get(k.lstrip('_'), k.lstrip('_'))
            pid = v['m_Texture']['m_PathID']
            n_t, wrap = 'dummy_col', (0, 0)
            if pid:
                try:
                    to = v_tex(v['m_Texture'])
                    n_t = to.m_Name
                    ts = to.m_TextureSettings
                    wrap = (int(getattr(ts, 'm_WrapU', 0)), int(getattr(ts, 'm_WrapV', 0)))
                    if n_t not in images:
                        images[n_t] = to.image
                except Exception:
                    n_t = 'dummy_col'
            if n_t not in tex_idx:
                tex_idx[n_t] = len(textures_noms); textures_noms.append(n_t)
            texs.append({'sampler': s, 'index': tex_idx[n_t], 'wrap': wrap})
        reglages = dict(fl)
        # échelle / décalage de texture : Unity les range avec la texture
        # (m_Scale, m_Offset) ; Épée dans ColorUVScaleU... (corps en miroir x2)
        for k, v in sp['m_TexEnvs']:
            pre = {'_Col0Tex': 'Color', '_L1Col0Tex': 'Layer1'}.get(k)
            if pre:
                reglages[pre + 'UVScaleU'] = float(v['m_Scale']['x']); reglages[pre + 'UVScaleV'] = float(v['m_Scale']['y'])
                reglages[pre + 'UVTranslateU'] = float(v['m_Offset']['x']); reglages[pre + 'UVTranslateV'] = float(v['m_Offset']['y'])
        if nom.endswith('Eye') and reglages.get('ColorUVScaleU') == 1 and reglages.get('Layer1UVScaleU') == 2:
            # Rondoudou et Grodoudou : le jeu a oublié l'échelle x2 de la planche d'yeux (l'iris
            # et Épée l'ont). On ne voyait que la moitié du contour : œil coupé, pas rond.
            reglages['ColorUVScaleU'] = 2.0
        reglages['DepthWrite'] = int(fl.get('ZWrite', 1))
        if fl.get('DstBlend') == 1 and not reglages['DepthWrite']:
            # lueur ajoutée (mode 2 d'Unity = mode 5 d'Épée) : lave de Volcaropod, contours de Wattouat. Avant :
            # transparence ordinaire, elle recouvrait tout le corps.
            reglages['BlendMode'] = 5
        reglages['Layer1UvIdx'] = int(fl.get('Layer1UvIndex', 0))
        mots = (t.get('m_ShaderKeywords') or '').split()
        if 'USE_LAYER1' in mots:
            reglages['Layer1Enable'] = 1
        if 'Mask' in nom and any(x['sampler'].startswith('Mask0') for x in texs):
            # masque de flamme : jamais dessiné (Épée : SkipMainRendering)
            reglages['SkipMainRendering'] = 1
            reglages['FireMaskPathEnable'] = 1
        # calcul des deux masques et jeux d'UV : mots-clés Unity (Épée : MaskCalcMode...)
        reglages['MaskCalcMode'] = 1 if 'MASK_CALC_MODE_MULTIPLY' in mots else 0
        reglages['ColorMask0UvIndex'] = 1 if 'MASK_FIRST_UV_ONE' in mots else 0
        reglages['ColorMask1UvIndex'] = 1 if 'MASK_SECOND_UV_ONE' in mots else 0
        if 'DiscardValue' in fl:
            reglages['DiscardValuie'] = fl['DiscardValue']  # orthographe d'Épée
        materiaux.append({'nom': nom, 'textures': texs, 'switch': reglages, 'val': reglages,
                          'col': cols, 'common_sw': reglages, 'common_int': reglages,
                          'jeu': {'unity': t['m_Name'], 'mots_cles': mots}})
        mat_idx[nom] = len(materiaux) - 1
        return mat_idx[nom]

    def v_tex(pptr_dict):
        # pointeur vers une texture, peut-être dans un autre paquet
        for o in env.objects:
            if o.path_id == pptr_dict['m_PathID'] and o.type.name == 'Texture2D':
                return o.read()
        raise KeyError(pptr_dict['m_PathID'])

    for ro in rendus:
        r = ro.read()
        # « ...(Depth) » : double invisible d'un morceau transparent (profondeur seule, matériau du
        # paquet Dpr\shaders). Le morceau visible est à côté. Sans ce tri, 60 modèles échouaient (Coxy, Insécateur...).
        if r.m_GameObject.read().m_Name.endswith('(Depth)'):
            continue
        me_o = r.m_Mesh.read()
        h = MeshHandler(me_o); h.process()
        n = h.m_VertexCount
        v = {}
        P = np.asarray(h.m_Vertices, np.float32).reshape(n, 3)
        P[:, 0] *= -1
        v['POS'] = P
        if h.m_Normals is not None and len(h.m_Normals):
            N = np.asarray(h.m_Normals, np.float32).reshape(n, 3); N[:, 0] *= -1
            v['NRM'] = np.c_[N, np.zeros(n, np.float32)]
        else:
            v['NRM'] = np.c_[np.zeros((n, 3), np.float32), np.zeros(n, np.float32)]
        for k in range(4):
            uv = getattr(h, 'm_UV%d' % k, None)
            if uv is not None and len(uv):
                # même convention que l'UV d'Épée (origine en bas)
                v['UV%d' % k] = np.asarray(uv, np.float32).reshape(n, -1)[:, :2]
        if h.m_Colors is not None and len(h.m_Colors):
            v['COL0'] = np.asarray(h.m_Colors, np.float32).reshape(n, 4)
        os_r = [b.path_id for b in r.m_Bones]
        if h.m_BoneWeights is not None and len(h.m_BoneWeights) and os_r:
            J = np.asarray(h.m_BoneIndices, np.int64).reshape(n, -1)
            W = np.asarray(h.m_BoneWeights, np.float32).reshape(n, -1)
            if J.shape[1] < 4:   # montre du héros : deux os par sommet seulement
                J, W = (np.pad(q, ((0, 0), (0, 4 - q.shape[1]))) for q in (J, W))
            glob = np.array([index_os.get(p, 0) for p in os_r])
            v['JOINTS_OS'] = glob[np.clip(J, 0, len(glob) - 1)]
            v['WEIGHTS'] = W
            os_utilises |= set(int(x) for x in np.unique(v['JOINTS_OS'][W > 0]))
        elif PEAU_UN_OS and os_r and os_r[0] in index_os:
            # morceau tenu par un seul os, sans poids écrits : sans ça, il flottait
            v['JOINTS_OS'] = np.full((n, 4), index_os[os_r[0]])
            v['WEIGHTS'] = np.tile(np.array([1, 0, 0, 0], np.float32), (n, 1))
            os_utilises.add(index_os[os_r[0]])
        polys = []
        tris = h.get_triangles()
        for i_s, tri in enumerate(tris):
            if i_s >= len(r.m_Materials):
                break
            ind = np.asarray(tri, np.int64).reshape(-1, 3)[:, [0, 2, 1]].ravel()  # main gauche -> droite
            polys.append((materiau(r.m_Materials[i_s]), ind))
        go = r.m_GameObject.read()
        og = next((i for i, o in enumerate(os_) if o['nom_unity'] == go.m_Name), 0)
        maillages.append({'v': v, 'polys': polys, 'os_groupe': og, 'nom': go.m_Name})
    # os de peau : dans l'ordre du squelette ; JOINTS = rang parmi eux
    os_skin = sorted(os_utilises)
    for i in os_skin:
        os_[i]['skin'] = True
    rang = {o: k for k, o in enumerate(os_skin)}
    for me in maillages:
        if 'JOINTS_OS' in me['v']:
            me['v']['JOINTS'] = np.vectorize(lambda x: rang.get(int(x), 0))(me['v'].pop('JOINTS_OS')).astype(np.float32)
    # Calques transparents : dessinés dans l'ordre du fichier (même centre, pas de profondeur). D'abord les calques
    # pleins, du plus grand au plus petit (blanc de l'œil de Paras puis pupille ; tête de Morphéo, fond, visage), et
    # les vitres et reflets en dernier.
    def rang_calque(me):
        ind = np.concatenate([i_ for _m, i_ in me['polys']]).reshape(-1, 3)
        P = me['v']['POS'][:, :3]; T_ = P[ind]; pts = P[ind.ravel()]
        c = (pts.min(0) + pts.max(0)) / 2
        nrm_ = np.cross(T_[:, 1] - T_[:, 0], T_[:, 2] - T_[:, 0])
        if ((nrm_ * (T_.mean(1) - c)).sum(1) < 0).mean() > .98:
            # paroi vue seulement de l'intérieur : sa face arrière ne doit pas cacher ce qu'elle contient
            for m_, _i in me['polys']:
                materiaux[m_]['val']['CullMode'] = 0
        if all(materiaux[m_]['val'].get('DepthWrite', 1) for m_, _i in me['polys']):
            return (0, 0, 0.0)
        a_ = []
        for m_, i_ in me['polys']:
            mt_ = materiaux[m_]
            nom_ = next((textures_noms[x['index']] for x in mt_['textures'] if x['sampler'] == SAMPLERS.get('Col0Tex', 'Col0Tex')), None)
            if nom_ not in images or 'UV0' not in me['v']:
                continue
            im_ = np.asarray(images[nom_].convert('RGBA'))[..., 3]; h_, l_ = im_.shape
            uv = me['v']['UV0'][np.asarray(i_).reshape(-1, 3)].mean(1)
            u = np.abs((uv[:, 0] * mt_['val'].get('ColorUVScaleU', 1) + 1) % 2 - 1)
            w = (uv[:, 1] * mt_['val'].get('ColorUVScaleV', 1)) % 1
            a_.append(im_[((1 - w) * (h_ - 1)).astype(int), (u * (l_ - 1)).astype(int)])
        plein = bool(a_) and np.concatenate(a_).mean() > 225
        return (1, 0 if plein else 1, -round(float(np.ptp(pts, axis=0).max()), 4))
    rangs = {id(me): rang_calque(me) for me in maillages}
    maillages.sort(key=lambda me: rangs[id(me)])
    # la visionneuse lit cet ordre (parametres_jeu.calque) : three.js, lui, trie par la distance du centre
    for k_, r_ in enumerate(sorted({r for r in rangs.values() if r[0]}), 1):
        for me in maillages:
            if rangs[id(me)] == r_:
                for m_, _i in me['polys']:
                    materiaux[m_]['jeu'].setdefault('calque', k_)
    return {'os': os_, 'maillages': maillages, 'materiaux': materiaux, 'textures': textures_noms,
            'taille_bouffees': 1.0}, images  # fumées : modèle en mètres (Épée : en centimètres)


def convertir(tache):
    racine, sortie, base, variantes = tache
    import UnityPy
    import vers_glb
    nom = base
    try:
        temoin = os.path.join(sortie, nom + '_00.%s.ok' % VERSION)
        if os.path.exists(temoin):
            return nom, 'deja', None
        d = os.path.join(racine, SOUS)
        fichiers = [os.path.join(d, 'common', base), os.path.join(d, 'common', base + '_00'),
                    os.path.join(d, 'battle', base + '_00')]
        # textures rangées dans le paquet d'une autre forme du même Pokémon
        # (Kangourex : la mère prend celles de « pm0115_51 ») : on charge aussi
        # les paquets communs de ses autres formes (normales, pas chromatiques)
        espece = base.split('_')[0]
        for f_ in sorted(os.listdir(os.path.join(d, 'common'))):
            if f_.startswith(espece + '_') and not f_.endswith('_01') and os.path.join(d, 'common', f_) not in fichiers:
                fichiers.append(os.path.join(d, 'common', f_))
        env = UnityPy.load(*[f for f in fichiers if os.path.exists(f)])
        mod, images = lire(env, base + '_00')
        _brancher_fumee(mod, images, env, d, espece)
        mod['volutes'] = espece in VOLUTES
        textures = {k: im.convert('RGBA') for k, im in images.items()}
        # chromatique : mêmes noms de textures, variante « _01 »
        f_r = os.path.join(d, 'common', base + '_01')
        rare = {}
        if '01' in variantes and os.path.exists(f_r):
            env_r = UnityPy.load(f_r)
            for o in env_r.objects:
                if o.type.name == 'Texture2D':
                    t = o.read()
                    # BDSP les nomme déjà « ..._rare » (pm0392_00_00_BodyA_col_rare)
                    cle = t.m_Name.replace(base + '_01', base + '_00')
                    rare[cle if cle.endswith('_rare') else cle + '_rare'] = t.image.convert('RGBA')
            couleurs_r = _couleurs_rares([f_r, os.path.join(d, 'battle', base + '_01')])
            for mt_ in mod['materiaux']:
                mt_['col'].update(couleurs_r.get(mt_['nom'], {}))
        # animations : paquet commun + paquets « animations » de combat et du
        # terrain (mêmes noms qu'Épée : ba10_waitA01, kw01_wait01...)
        import bdsp_anim
        noms_os = bdsp_anim.chemins_os(mod['os'])
        animations, vus = [], set()
        # boucle « loop01 » (paquet de combat) : défilement permanent des flammes, joué par
        # le jeu par-dessus tout. L'axe X d'Unity est inversé : U change de signe.
        mod['boucles_feu'] = []
        for o in env.objects:
            if o.type.name != 'AnimationClip':
                continue
            t = o.read_typetree()
            if 'loop' not in t['m_Name']:
                continue
            try:
                an = bdsp_anim.lire_clip(t, noms_os)
            except Exception:
                continue
            for pistes_m in an['materiaux'].values():
                for k_, (im_, v_) in list(pistes_m.items()):
                    if k_.endswith('U'):
                        pistes_m[k_] = (im_, -v_)
            mod['boucles_feu'].append((t['m_Name'], an))
        for f_a in (os.path.join(d, 'common', base), os.path.join(d, 'battle', 'animations', base),
                    os.path.join(d, 'field', 'animations', base)):
            if not os.path.exists(f_a):
                continue
            for o in UnityPy.load(f_a).objects:
                if o.type.name != 'AnimationClip':
                    continue
                t = o.read_typetree()
                court = t['m_Name']
                for pre in (base + '_00_', base + '_01_', base + '_'):
                    if court.startswith(pre):
                        court = court[len(pre):]
                        break
                if court in vus:
                    continue
                try:
                    an = bdsp_anim.lire_clip(t, noms_os)
                except Exception:
                    continue
                if an['os']:
                    # os sans piste dans ce clip : pose du Pokémon monté (comme
                    # Unity), pas la pose de liaison
                    for o_ in mod['os']:
                        if 'monte' not in o_ or o_['nom'].startswith(('CusAnim', 'Eff')) or o_['parent'] < 0:
                            continue
                        T_, R_, S_ = o_['monte']
                        p_ = an['os'].setdefault(o_['nom'], {})
                        im0 = np.array([0.0], np.float32)
                        if 'T' not in p_ and np.abs(np.subtract(T_, o_['T'])).max() > 1e-5:
                            p_['T'] = (im0, np.array([T_], np.float32))
                        if 'R' not in p_ and np.abs(np.subtract(R_, o_['Q'])).max() > 1e-5:
                            p_['R'] = (im0, np.array([R_], np.float32))
                        if 'S' not in p_ and np.abs(np.subtract(S_, o_['S'])).max() > 1e-5:
                            p_['S'] = (im0, np.array([S_], np.float32))
                        if not p_:
                            an['os'].pop(o_['nom'])
                    vus.add(court); animations.append((court, an))
        animations.sort(key=lambda a: (a[0] != 'ba10_waitA01', a[0]))
        chemin = os.path.join(sortie, nom + '_00.glb')
        vers_glb.ecrire(mod, textures, chemin, animations=animations)
        if rare:
            textures.update(rare)
            vers_glb.ecrire(mod, textures, os.path.join(sortie, nom + '_00_rare.glb'), '_rare', animations=animations)
        open(temoin, 'w').close()
        return nom, 'ok', None
    except Exception:
        return nom, 'echec', traceback.format_exc()


def main():
    racine, sortie = os.path.abspath(sys.argv[1]), os.path.abspath(sys.argv[2])
    filtres = [a for a in sys.argv[3:] if not a.startswith('--')]
    os.makedirs(sortie, exist_ok=True)
    d = os.path.join(racine, SOUS, 'battle')
    bases = {}
    for f in sorted(os.listdir(d)):
        p = f.split('_')
        if len(p) == 3 and f.startswith('pm'):
            bases.setdefault('_'.join(p[:2]), []).append(p[2])
    taches = [(racine, sortie, b, v) for b, v in sorted(bases.items())
              if not filtres or any(x in b for x in filtres)]
    bilan = tout_faire(convertir, taches, os.path.join(sortie, 'journal_conversion.txt'))
    return 1 if bilan.get('echec') else 0


if __name__ == '__main__':
    sys.exit(main())
