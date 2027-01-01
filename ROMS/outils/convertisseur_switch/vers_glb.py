# Écriture d'un .glb (glTF 2.0 binaire) à partir d'un modèle .gfbmdl décodé.
import io
import os
import math
import numpy as np
from PIL import Image
import glb  # noqa: E402

# Mode de répétition Game Freak -> glTF (0 répéter, 1 bloquer, 2 miroir)
WRAP = {0: 10497, 1: 33071, 2: 33648}
SENS_TANGENTE = -1.0  # sens qui donnait le moins de coutures aux essais

def _quat_euler(rx, ry, rz):
    # Rotation = Rz * Ry * Rx (angles en radians), convertie en quaternion x,y,z,w
    cx, sx = math.cos(rx / 2), math.sin(rx / 2)
    cy, sy = math.cos(ry / 2), math.sin(ry / 2)
    cz, sz = math.cos(rz / 2), math.sin(rz / 2)
    return [sx * cy * cz - cx * sy * sz, cx * sy * cz + sx * cy * sz,
            cx * cy * sz - sx * sy * cz, cx * cy * cz + sx * sy * sz]

def _mat_quat(q):
    x, y, z, w = q
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y)],
                     [2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x)],
                     [2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)]])

def _mat(o):
    if o.get('Q') is not None:
        # rotation donnée en quaternion (Perle Étincelante) : pas d'angles
        # d'Euler, qui perdent un axe à ±90° (blocage de cardan)
        M = np.eye(4)
        M[:3, :3] = _mat_quat(o['Q']) @ np.diag(o['S'])
        M[:3, 3] = o['T']
        return M
    rx, ry, rz = o['R']
    Rx = np.array([[1, 0, 0], [0, math.cos(rx), -math.sin(rx)], [0, math.sin(rx), math.cos(rx)]])
    Ry = np.array([[math.cos(ry), 0, math.sin(ry)], [0, 1, 0], [-math.sin(ry), 0, math.cos(ry)]])
    Rz = np.array([[math.cos(rz), -math.sin(rz), 0], [math.sin(rz), math.cos(rz), 0], [0, 0, 1]])
    M = np.eye(4)
    M[:3, :3] = Rz @ Ry @ Rx @ np.diag(o['S'])
    M[:3, 3] = o['T']
    return M

class _Bin:
    def __init__(s):
        s.buf = io.BytesIO(); s.vues = []; s.acc = []
    def vue(s, data, cible=None):
        while s.buf.tell() % 4: s.buf.write(b'\0')
        off = s.buf.tell(); s.buf.write(data)
        v = {'buffer': 0, 'byteOffset': off, 'byteLength': len(data)}
        if cible: v['target'] = cible
        s.vues.append(v); return len(s.vues) - 1
    def accesseur(s, a, typ, cible=None, minmax=False, norm=False):
        ct = {np.float32: 5126, np.uint16: 5123, np.uint8: 5121, np.uint32: 5125}[a.dtype.type]
        d = {'bufferView': s.vue(np.ascontiguousarray(a).tobytes(), cible), 'componentType': ct,
             'count': int(a.shape[0]), 'type': typ}
        if norm: d['normalized'] = True
        if minmax:
            d['min'] = a.min(0).tolist(); d['max'] = a.max(0).tolist()
        s.acc.append(d); return len(s.acc) - 1

def _a_transparence(textures, nom):
    """Vrai si l'image a de vrais pixels transparents (canal alpha pas tout à 255)."""
    im = textures.get(nom)
    if im is None or im.mode not in ('RGBA', 'LA', 'PA', 'P'):
        return False
    a = np.asarray(im.convert('RGBA'))[..., 3]
    return bool((a < 250).any())


def json_sur(x):
    """Valeurs numpy / tuples -> types JSON simples (pour les « extras »)."""
    if isinstance(x, dict):
        return {str(k): json_sur(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [json_sur(v) for v in x]
    if isinstance(x, np.ndarray):
        return json_sur(x.tolist())
    if isinstance(x, np.generic):
        return x.item()
    if isinstance(x, float) and not np.isfinite(x):
        return None
    return x

def _image(img, opaque=False):
    # Toujours en PNG : aucune perte de qualité ajoutée (demande de
    # l'utilisateur, le JPEG dégradait les textures). Une image opaque est
    # enregistrée sans canal alpha (RGB), ce qui l'allège sans rien perdre.
    return glb.png(img.convert('RGB') if opaque or np.asarray(img)[..., 3].min() == 255 else img), 'image/png'

_UV = ('ColorUVScaleU', 'ColorUVScaleV', 'ColorBaseU', 'ColorBaseV', 'ColorUVTranslateU', 'ColorUVTranslateV')
_DEF = {'ColorUVScaleU': 1, 'ColorUVScaleV': 1}

def _additif(img, premultiplie):
    """Lueur additive du jeu (la couleur s'ajoute à ce qui est derrière) : le
    glTF ne sait pas additionner. Approximation : transparence = luminosité
    (noir = invisible), couleur ramenée à sa teinte pleine."""
    a = np.asarray(img.convert('RGBA')).astype(np.float32) / 255
    if premultiplie:
        # « Prémultipliée » selon le matériau, mais encore claire là où l'alpha
        # est nul : elle ne l'est pas (éclairs de Regieleki, jaunes partout,
        # forme dans l'alpha). Sans ce test, l'alpha était ignoré : planches
        # jaunes pleines au lieu des éclairs.
        trou = a[..., 3] < 0.1
        if trou.mean() > 0.05 and a[..., :3][trou].max(-1).mean() > 0.3:
            premultiplie = False
    rgb = a[..., :3] if premultiplie else a[..., :3] * a[..., 3:4]
    alpha = rgb.max(-1, keepdims=True)
    rgb_n = np.where(alpha > 1e-4, rgb / np.maximum(alpha, 1e-4), 0)
    return Image.fromarray((np.concatenate([rgb_n, alpha], -1) * 255 + 0.5).astype(np.uint8), 'RGBA')

def _flamme(textures, noms, val, c0, c1, seuil=0.15):
    """Flamme d'Épée : valeur = (bruit0 + bruit1) x (1 - dégradé) + dégradé
    (même calcul que l'enveloppe des flammes 3DS) ; elle dose le passage de
    BaseColor0 (rouge) à LayerColor0 (jaune), et les pixels sous le seuil
    sont jetés (le jeu indique DiscardValue 0,85, soit 1 - 0,15) : la flamme
    est découpée en mèches et laisse voir le corps. None si un bruit manque."""
    if any(noms.get(k, 'dummy').lower().startswith('dummy') or noms.get(k) not in textures
           for k in ('LerpTex', 'Blend0Tex', 'Blend1Tex')):
        return None
    lerp = np.asarray(textures[noms['LerpTex']].convert('L')).astype(np.float32) / 255
    h, w = lerp.shape
    yy, xx = np.mgrid[0:h, 0:w]

    def bruit(k):
        b = np.asarray(textures[noms[k]].convert('L')).astype(np.float32) / 255
        su = float(val.get(k[:6] + 'UVScaleU', 1) or 1); sv = float(val.get(k[:6] + 'UVScaleV', 1) or 1)
        return b[((yy * sv * b.shape[0] / h).astype(int)) % b.shape[0], ((xx * su * b.shape[1] / w).astype(int)) % b.shape[1]]
    v = np.clip((bruit('Blend0Tex') + bruit('Blend1Tex')) * (1 - lerp) + lerp, 0, 1)[..., None]
    rgb = ((c0 * (1 - v) + c1 * v) ** (1 / 2.2)).clip(0, 1)
    alpha = (v >= seuil).astype(np.float32)
    return Image.fromarray((np.concatenate([rgb, alpha], -1) * 255 + 0.5).astype(np.uint8), 'RGBA')

def _expressions(mod, an, ips, couches=(), seulement=False):
    """{matériau: {'t': [s], 'du': [...], 'dv': [...]}} : décalage de texture
    par rapport à la pose de repos (déjà intégrée aux UV du .glb)."""
    out = {}
    noms_mat = {mt['nom']: mt for mt in mod['materiaux']}
    for nom_m, pistes in an.get('materiaux', {}).items():
        mt = noms_mat.get(nom_m)
        if mt is None:
            continue
        if seulement and nom_m not in couches:
            continue
        if nom_m in couches:
            # couleur donnée par la 2e couche (sable de Dunaconda Gigamax) : ce sont ses pistes
            pistes = {k.replace('Layer1UV', 'ColorUV').replace('Layer1Base', 'ColorBase'): p
                      for k, p in pistes.items() if k.startswith(('Layer1UV', 'Layer1Base'))}
            mt = {'val': {k: mt['val'].get(k.replace('ColorUV', 'Layer1UV').replace('ColorBase', 'Layer1Base'), _DEF.get(k, 0)) for k in _UV}}
        repos = {k: mt['val'].get(k, _DEF.get(k, 0)) for k in _UV}
        utiles = {k: pistes[k] for k in _UV if k in pistes}
        if not utiles:
            continue
        temps = np.unique(np.concatenate([p[0] for p in utiles.values()]))
        def valeur(k):
            if k not in utiles:
                return np.full(len(temps), repos[k], np.float64)
            t_, v_ = utiles[k]
            # « marche » : l'expression change d'un coup, comme dans le jeu
            idx = np.clip(np.searchsorted(t_, temps, side='right') - 1, 0, len(v_) - 1)
            return v_[idx].astype(np.float64)
        du = valeur('ColorBaseU') + valeur('ColorUVTranslateU') - repos['ColorBaseU'] - repos['ColorUVTranslateU']
        dv = -(valeur('ColorBaseV') + valeur('ColorUVTranslateV') - repos['ColorBaseV'] - repos['ColorUVTranslateV'])
        # Épée : même formule pour toutes les matières (planches de regards et de bouches à 2 colonnes x
        # 4 rangées, joues de Pikachu, eau, éclairs...). Une échelle animée garde son calcul à elle, plus bas.
        echelle_fixe = all(np.ptp(pistes[k_][1]) < 1e-3 for k_ in ('ColorUVScaleU', 'ColorUVScaleV') if k_ in pistes)
        if (mod.get('regards_epee') and echelle_fixe) or nom_m in mod.get('decalages_exacts', ()):
            # formule du jeu : U = échelle x (u + décalage), V = échelle x (v - décalage). Relevée sur les
            # clignements (V 0,25 = œil à moitié fermé) et sur Cosmovum (étoiles vers le noyau)
            du = valeur('ColorBaseU') - repos['ColorBaseU'] \
                + (valeur('ColorUVTranslateU') - repos['ColorUVTranslateU']) * (repos['ColorUVScaleU'] or 1)
            dv = -(valeur('ColorBaseV') - repos['ColorBaseV']) \
                + (valeur('ColorUVTranslateV') - repos['ColorUVTranslateV']) * (repos['ColorUVScaleV'] or 1)
        # échelle de la texture (reflets des ailes de Lunala), rapportée à celle du repos ; l'axe V
        # du glTF part du haut, d'où le décalage en plus
        ru = valeur('ColorUVScaleU') / (repos['ColorUVScaleU'] or 1)
        rv = valeur('ColorUVScaleV') / (repos['ColorUVScaleV'] or 1)
        agrandit = np.abs(ru - 1).max() > 1e-3 or np.abs(rv - 1).max() > 1e-3
        if np.abs(du).max() < 1e-4 and np.abs(dv).max() < 1e-4 and not agrandit:
            continue
        if agrandit:
            if np.ptp(ru) > 1e-3 or np.ptp(rv) > 1e-3:
                # échelle qui bouge (Pleine Lune de Lunala) : le jeu calcule échelle x (UV - décalage), le
                # décalage est donc le centre de l'agrandissement (0,11 = milieu des ailes). Ajouté après
                # coup, le halo partait vers le bas et n'atteignait jamais le bout des ailes.
                su_, sv_ = valeur('ColorUVScaleU'), valeur('ColorUVScaleV')
                du, dv = -du * su_, -dv * sv_
            dv = dv + 1 - rv
        out[nom_m] = {'t': [round(float(x) / ips, 4) for x in temps],
                      'du': [round(float(x), 4) for x in du], 'dv': [round(float(x), 4) for x in dv]}
        if agrandit:
            out[nom_m].update(su=[round(float(x), 4) for x in ru], sv=[round(float(x), 4) for x in rv])
    return out

def _couleur(mt, nom, rare, defaut):
    """Couleur d'une flamme (« BaseColor » ou « LayerColor »). Le jeu en range deux :
    n° 0 = normal, n° 1 = chromatique ; son modèle chromatique met ColorLerpValue à 1,
    ce qui fait prendre la n° 1. Avant, toujours la n° 0 : flammes roses sur le
    Sulfura de Galar chromatique (orange), orange sur le Ponyta chromatique (bleu)."""
    col = mt.get('col') or {}
    return (col.get(nom + '1') if rare else None) or col.get(nom + '0') or defaut

def _defilement(boucles, nom_mat):
    """Mouvement réel des textures d'une flamme, lu dans les animations du jeu :
    {'Mask0': [u, v, duree], ...} (Mask0, Mask1, Blend0, Blend1). duree 0 :
    défilement continu, u et v en tours par seconde ; duree > 0 : planche
    d'images (8 cases de Sulfura), u et v = pas ajouté toutes les « duree »
    secondes. Le jeu lit la texture en « uv - décalage » : les pistes
    sont donc données telles quelles, avec leur signe (Sulfura de Galar défile à
    l'envers des autres parce que ses UV sont tournés). On garde la boucle la plus longue."""
    choix = {}
    for _nom, an in boucles:
        pistes = (an.get('materiaux') or {}).get(nom_mat)
        if not pistes:
            continue
        ips = float(an.get('ips') or 30)
        for pre in ('Mask0', 'Mask1', 'Blend0', 'Blend1'):
            r, longueur = [0.0, 0.0, 0.0], 0
            for axe, lettre in enumerate('UV'):
                p = pistes.get(pre + 'UVTranslate' + lettre)
                if p is None and pre == 'Mask0':  # masques de fumée : « transU »
                    p = pistes.get('trans' + lettre, pistes.get('Trans' + lettre))
                if p is None or len(p[1]) < 4 or np.ptp(p[1]) < 1e-3:
                    continue
                t, v = np.asarray(p[0], np.float64), np.asarray(p[1], np.float64)
                n = min(len(t), len(v)); t, v = t[:n], v[:n]
                dt, dv = np.diff(t), np.diff(v)
                # retour au début de la boucle (-1,975) = même pas que les autres (0,025)
                dv = np.where(dt < 1.5, dv - np.round(dv), dv)
                bouge = np.abs(dv) > 1e-5
                if not bouge.any():
                    continue
                # Planche d'images : valeurs posées sur des cases de 1/8. Perle Étincelante
                # adoucit les sauts (-0,093 entre 0 et -0,125) : on compte alors les
                # retours au début, 8 cases à chaque fois.
                brut = np.diff(v)
                retours = int((np.abs(brut) > 0.6).sum())
                sur_case = np.abs(v * 8 - np.round(v * 8)) < 0.02
                if pre.startswith('Mask') and lettre == 'U' and sur_case.mean() > 0.5 and retours:
                    pas = float(np.median(brut[(np.abs(brut) > 1e-3) & (np.abs(brut) < 0.6)]))
                    r[axe] = 0.125 if pas > 0 else -0.125
                    quand = t[1:][np.abs(brut) > 0.6]
                    if len(quand) > 1:
                        r[2] = float(quand[-1] - quand[0]) / (len(quand) - 1) / 8 / ips
                    else:
                        r[2] = float(t[-1] - t[0]) / 8 / ips
                    longueur = max(longueur, n)
                    continue
                if bouge.mean() > 0.6:
                    vit_ = dv[bouge] / dt[bouge]
                    med = float(np.median(vit_))
                    # mouvement joué une seule fois (flamme de Tritox qui s'allume pendant une
                    # attaque) : pas régulier, ce n'est pas un défilement permanent
                    if (np.abs(vit_ - med) < 0.25 * abs(med) + 1e-3).mean() < 0.7:
                        continue
                    r[axe] = med * ips
                else:
                    continue
                longueur = max(longueur, n)
            if longueur > choix.get(pre, (0,))[0]:
                choix[pre] = (longueur, [round(x, 5) for x in r])
    return {k: r for k, (_l, r) in choix.items()}

def _boucle_volutes(mod, noeud_maille):
    """Boucle permanente « loop01 » de Smogo et Smogogo (13 s, jouée par le jeu
    par-dessus toutes les animations) : les volutes gonflent par moments (échelle
    des os 0,05 -> 1,3) et leurs morceaux s'affichent ou se cachent. Rangée dans les
    extras du fichier, jouée par la visionneuse (volutes3D)."""
    an = next((a for _n, a in (mod.get('boucles_feu') or []) if a.get('os')), None)
    if an is None:
        return None
    ips = float(an.get('ips') or 30)

    def alleger(im, v, tol):
        """Garde les images utiles : l'interpolation entre elles reste à « tol » près."""
        garde = [0]; i = 0
        while i < len(im) - 1:
            j = i + 1
            while j + 1 < len(im):
                k = np.arange(i + 1, j + 1)
                u = ((im[k] - im[i]) / (im[j + 1] - im[i]))[:, None]
                if np.abs(v[i] * (1 - u) + v[j + 1] * u - v[k]).max() > tol:
                    break
                j += 1
            garde.append(j); i = j
        return garde
    os_b = {}
    for nom, p in an['os'].items():
        s = p.get('S')
        if s is None or np.ptp(np.asarray(s[1]), axis=0).max() < 1e-2:
            continue
        im, v = np.asarray(s[0], np.float64), np.asarray(s[1], np.float64)
        g_ = alleger(im, v, 0.01)
        os_b[nom] = {'t': [round(float(im[k]) / ips, 3) for k in g_], 's': [[round(float(x), 3) for x in v[k]] for k in g_]}
    # os qui portent les volutes : ceux dont l'échelle descend presque à zéro
    fumees = sorted(n for n, q in os_b.items() if min(min(x) for x in q['s']) < 0.2)
    if not fumees:
        return None
    vis = {}
    for nom, (im, bits) in (an.get('visibilite') or {}).items():
        if 'Smoke' not in nom or nom not in noeud_maille:
            continue
        im, bits = np.asarray(im, np.float64), np.asarray(bits)
        k = np.r_[True, bits[1:] != bits[:-1]]
        vis[nom] = {'t': [round(float(x) / ips, 3) for x in im[k]], 'v': [int(x) for x in bits[k]]}
    return {'duree': round((an['images'] - 1) / ips, 3), 'os': os_b, 'vis': vis, 'fumees': fumees}

def _effet_ecran(mod, mt):
    """Matériau « flamme » sans aucune vraie texture (que des « dummy ») : le jeu
    le dessine avec un effet d'écran (fumée/nébuleuse du cœur de Cosmovum).
    Cuit, il donnerait une forme blanche opaque qui cache tout : on l'enlève."""
    noms = {t['sampler']: mod['textures'][t['index']] for t in mt['textures']
            if 0 <= t['index'] < len(mod['textures'])}
    if 'LerpTex' not in noms:
        return False
    return all(noms.get(k, 'dummy').startswith('dummy') for k in ('LerpTex', 'Blend0Tex', 'Blend1Tex'))

def coque_inversee(pos, faces):
    """Faces d'une boule tournées vers l'INTÉRIEUR (coque inversée) : seul
    le fond de la boule est alors visible et ce qu'elle entoure reste devant
    (gaz de Fantominus, halo de Motisma). On mesure le sens réel des faces
    (Épée : déjà inversées dans le jeu ; Violet : à l'endroit) et on ne les
    retourne que si elles regardent vers l'extérieur."""
    f = np.asarray(faces).reshape(-1, 3)
    if not len(f):
        return np.asarray(faces)
    p = np.asarray(pos, np.float64)[:, :3]
    a, b, c = p[f[:, 0]], p[f[:, 1]], p[f[:, 2]]
    n = np.cross(b - a, c - a)
    centre = p[np.unique(f)].mean(0)
    dehors = (n * ((a + b + c) / 3 - centre)).sum(1).sum() > 0
    return (f[:, ::-1] if dehors else f).ravel()

def _gaz(mt):
    """Gaz d'Épée (SmokeCore de Fantominus) : boule de gaz à motif bruité,
    comme les flammes (LerpTex), mais que le jeu montre AUTOUR de la tête."""
    return 'Smoke' in mt['nom'] and any(t['sampler'] == 'LerpTex' for t in mt['textures'])

def _masque_gaz(mod, mt):
    """Masque d'un gaz ou d'une fumée (SmokeMask de Fantominus, Smogogo, Chartor...) :
    index du matériau SmokeCore qu'il découpe, sinon None. Le jeu ne dessine jamais le
    masque : il marque la zone de l'écran où le gaz se voit."""
    if 'SmokeMask' not in mt['nom'] or not mt['common_sw'].get('SkipMainRendering'):
        return None
    coeur = mt['nom'].replace('SmokeMask', 'SmokeCore')
    return next((i for i, m_ in enumerate(mod['materiaux']) if m_['nom'] == coeur and _gaz(m_)
                 and not _effet_ecran(mod, m_)), None)

def _aura(mod):
    """Aura de Motisma (Épée) : « FireCore » est un effet d'écran (sans
    texture) de couleur BaseColor0, et les masques « FireMask »
    (FireMaskPathEnable, jamais dessinés) donnent sa forme : une coque un peu
    plus grande que le corps, dont seul le bord dépasse. Comme en 7G (pochoir)
    : on dessine les masques en coque inversée, de la couleur de l'aura.
    Retourne l'index du matériau d'aura, ou None."""
    mats = mod['materiaux']
    if not any(m_['common_sw'].get('FireMaskPathEnable') and m_['common_sw'].get('SkipMainRendering') for m_ in mats):
        return None
    for i, m_ in enumerate(mats):
        if 'Fire' in m_['nom'] and _effet_ecran(mod, m_) and 'BaseColor0' in (m_.get('col') or {}):
            return i
    return None

def _masques_flammes(mod):
    """Flammes d'Épée avec masque (Scolocendre...) : les maillages FireMask
    (SkipMainRendering, texture Mask0) ne sont jamais dessinés, ils marquent
    la zone de l'écran où la flamme FireCore a le droit d'apparaître. Le
    joueur voit donc la forme du masque (plus fine) avec l'apparence de la
    flamme. Comme pour les pochoirs 3DS (pochoir.py) : chaque masque prend
    le matériau de la flamme la plus proche, avec ses coordonnées de texture
    relevées au point le plus proche ; la flamme entière est retirée (elle
    était deux fois trop épaisse). Sans effet au 2e appel (shiny)."""
    import pochoir
    mats = mod['materiaux']

    def masque(mt):
        return mt['common_sw'].get('SkipMainRendering') and any(t['sampler'].startswith('Mask0') for t in mt['textures'])
    # Le gaz de Fantominus (SmokeCore, mêmes masques) n'est PAS reporté sur
    # ses masques : les plaques passaient devant le visage. Il est gardé
    # entier et dessiné en coque inversée (voir _gaz), comme en 9G.
    flammes = [(me, k, np.asarray(ind)) for me in mod['maillages'] for k, ind in me['polys']
               if k < len(mats) and any(t['sampler'] == 'LerpTex' for t in mats[k]['textures'])
               and not _effet_ecran(mod, mats[k]) and not _gaz(mats[k])]
    if not flammes:
        return
    utilisees = set()
    for me in mod['maillages']:
        polys = []
        for k, ind in me['polys']:
            if k < len(mats) and masque(mats[k]):
                ind = np.asarray(ind)
                sommets = np.unique(ind)
                pts = np.asarray(me['v']['POS'], np.float64)[sommets, :3]
                meilleur = None
                for me2, k2, ind2 in flammes:
                    tri = np.asarray(me2['v']['POS'], np.float64)[ind2.reshape(-1, 3), :3]
                    i_t, bc = pochoir._plus_proches(pts, tri)
                    proj = (bc[:, :, None] * tri[i_t]).sum(1)
                    ecart = float(np.sqrt(((proj - pts) ** 2).sum(-1)).mean())
                    if meilleur is None or ecart < meilleur[0]:
                        meilleur = (ecart, me2, k2, ind2, i_t, bc)
                _e, me2, k2, ind2, i_t, bc = meilleur
                coins = ind2.reshape(-1, 3)[i_t]
                # UV propre du masque, avant d'être remplacé par celui de la
                # flamme : il porte la SILHOUETTE des mèches (Mask0Texture).
                if 'UV0' in me['v'] and 'uv0_masque' not in me:
                    me['uv0_masque'] = np.array(me['v']['UV0'], np.float64, copy=True)
                    if 'UV1' in me['v']:  # masques lus sur le 2e jeu d'UV (Sulfura de Galar)
                        me['uv1_masque'] = np.array(me['v']['UV1'], np.float64, copy=True)
                me.setdefault('masques_flamme', {})[k2] = k
                for cle, val in me2['v'].items():
                    if not cle.startswith('UV'):
                        continue
                    val = np.asarray(val, np.float64)
                    if cle not in me['v']:
                        me['v'][cle] = np.zeros((len(me['v']['POS']), val.shape[1]), np.float32)
                    dest = np.array(me['v'][cle], dtype=np.float32, copy=True)
                    dest[sommets] = (bc[:, :, None] * val[coins]).sum(1)
                    me['v'][cle] = dest
                utilisees.add((id(me2), k2))
                polys.append((k2, ind))
            else:
                polys.append((k, ind))
        me['polys'] = polys
    for me in mod['maillages']:
        me['polys'] = [(k, ind) for k, ind in me['polys']
                       if not ((id(me), k) in utilisees and any(m_ is me and k_ == k and i_ is not None
                                                                 and np.array_equal(np.asarray(ind), i_)
                                                                 for m_, k_, i_ in flammes))]

def ecrire(mod, textures, chemin, suffixe_tex='', animations=(), relief=False):
    """textures : nom -> PIL.Image. suffixe_tex='_rare' pour la version shiny.
    animations : [(nom, anim lue par gfbanm.lire)]. relief : ajoute la normal map."""
    _masques_flammes(mod)
    # État de repos du Pokémon : l'attente HORS combat d'abord (fi01_wait01,
    # kw01_wait01), sinon l'attente de combat. Xerneas : hors combat = mode
    # paisible (bois colorés cachés, taches éteintes) ; en combat = mode
    # déchaîné. Avant, l'attente de combat donnait l'état de repos et les
    # chimères, qui jouent les attentes d'un autre jeu, mélangeaient les modes.
    if 'attente' in mod:
        noms_repos = [mod['attente']]  # modèles 3DS : leur propre attente
    else:
        noms_repos = ['fi01_wait01', 'kw01_wait01', 'ba10_waitA01']
    # Annotations faites à la main (annotations_affichage.json) : morceaux
    # cachés au repos et animations où ils apparaissent (taches de Xerneas).
    nom_modele = os.path.basename(chemin)[:-4].replace('_rare', '')
    annot = glb.annotations(nom_modele)
    if annot:
        apparait = annot.get('apparaissent_pendant', {})
        animations = list(animations)
        for nom_a, an in animations:
            vis_ = an.setdefault('visibilite', {})
            for morceau in annot.get('caches_au_repos', []):
                # l'annotation prime sur ce que disent les animations (Saphir
                # Alpha les montre partout : lueur des joues du Catcheur)
                montre = any(nom_a.startswith(x) for x in apparait.get(morceau, []))
                vis_[morceau] = (np.array([0.0], np.float32), np.array([1 if montre else 0]))
            for morceau in annot.get('montres_au_repos', []):
                # toujours visible (étoiles de Cosmovum : le jeu ne les montre
                # que dans « loop01 », qu'il joue en permanence par-dessus)
                vis_[morceau] = (np.array([0.0], np.float32), np.array([1]))
            # os dont on ignore l'échelle animée (piques d'Armulys/Blindalys :
            # le jeu les rétracte à 10 % hors des attaques)
            for pre in annot.get('echelles_ignorees', []):
                for nom_o, pistes_o in an.get('os', {}).items():
                    if nom_o.startswith(pre) and 'S' in pistes_o:
                        pistes_o.pop('S')
    # Réglages relevés à la main sur les images officielles (HOME), quand les fichiers du jeu
    # ne donnent pas l'état affiché : lumière au repos (yeux d'Araqua, Scolocendre Gigamax),
    # 2e couche décalée pendant certaines animations (Marshadow énervé).
    # Réglage d'un matériau faux dans le fichier du jeu (« valeurs ») : remplacé, y compris dans les animations.
    for mt in mod['materiaux']:
        if mt['nom'] in annot.get('valeurs', {}):
            regl = annot['valeurs'][mt['nom']]
            ecart = {k: v - float(mt['val'].get(k, 0) or 0) for k, v in regl.items()}
            mt['val'] = dict(mt['val'], **regl)
            # les animations redonnent la même valeur en absolu : même correction
            animations = [(nom_a, dict(an, materiaux={k: ({q: ((w[0], np.asarray(w[1]) + ecart[q]) if q in ecart else w)
                                                          for q, w in v.items()} if k == mt['nom'] else v)
                                                      for k, v in (an.get('materiaux') or {}).items()}))
                          for nom_a, an in animations]
    if annot.get('lumieres') or annot.get('couches_decalees'):
        animations = [(nom_a, dict(an, materiaux={k: dict(v) for k, v in (an.get('materiaux') or {}).items()})) for nom_a, an in animations]
        fixe = lambda x: (np.array([0.0, 1.0], np.float32), np.array([float(x)] * 2, np.float32))
        for nom_a, an in animations:
            for nom_m, c in annot.get('lumieres', {}).items():
                plein = any(nom_a.startswith(x) for x in c.get('pleine_pendant', []))
                an['materiaux'].setdefault(nom_m, {})['EmissionMaskVal'] = fixe(1 if plein else c['repos'])
            for nom_m, c in annot.get('couches_decalees', {}).items():
                if any(nom_a.startswith(x) for x in c['pendant']):
                    an['materiaux'].setdefault(nom_m, {})['Layer1UVTranslateV'] = fixe(c['dv'])
    dispo_ = {nom_a: an for nom_a, an in animations}
    # animations où chercher le défilement des flammes (Perle Étincelante : boucles à part)
    boucles_feu = list(animations) + list(mod.get('boucles_feu') or [])
    nom_repos = next((x for x in noms_repos if x in dispo_), None)
    an_repos = dispo_.get(nom_repos) if nom_repos else None
    # Calques additifs que le jeu fait apparaître et disparaître par leur opacité (ConstantAlpha) :
    # losanges et poitrail d'Yveltal pendant Mort-Ailes, 3e œil de Solgaleo, étoiles de Cosmovum.
    # Seuls comptent ceux dont l'opacité change, dans une animation ou d'une animation à l'autre.
    opaques_mobiles = set()
    for mt_ in mod['materiaux']:
        if (mt_.get('common_int') or {}).get('BlendMode') != 5:
            continue
        vals_ = []
        for _na, an in animations:
            try:
                vals_ += [float(x) for x in np.ravel(np.asarray(an['materiaux'][mt_['nom']]['ConstantAlpha'][1], np.float64))]
            except Exception:
                continue
        if vals_ and max(vals_) - min(vals_) > 1e-3:
            opaques_mobiles.add(mt_['nom'])

    def repos(nom_mat, cle):
        """Valeur d'un réglage de matériau à la 1re image de l'attente de repos."""
        piste = ((an_repos or {}).get('materiaux') or {}).get(nom_mat, {}).get(cle)
        try:
            vals = np.asarray(piste[1], np.float64)
            return float(vals[0]) if len(vals) else None
        except Exception:
            return None
    B = _Bin()
    g = {'asset': {'version': '2.0', 'generator': 'romfs-vers-glb gfbmdl'},
         'scene': 0, 'scenes': [{'nodes': []}], 'nodes': [], 'meshes': [],
         'materials': [], 'textures': [], 'images': [], 'samplers': []}
    # --- squelette ---
    # Les os « SSC » n'héritent pas de l'échelle du parent (le jeu écrase par
    # exemple la colonne à 80 % sans déformer les bras). Le glTF ne connaît pas
    # ce réglage : on insère entre le parent et l'os un nœud « _ssc » qui porte
    # la translation de l'os et l'échelle inverse du parent. L'os, lui, ne garde
    # que sa rotation et son échelle. Résultat identique au jeu.
    os_ = mod['os']
    n_os = len(os_)
    def parent_ok(i):
        p = os_[i]['parent']
        return 0 <= p < n_os and p != i
    comp = {}  # os -> index du nœud de compensation
    for i, o in enumerate(os_):
        g['nodes'].append({'name': o['nom'], 'rotation': list(o['Q']) if o.get('Q') is not None else _quat_euler(*o['R']),
                           'scale': list(o['S'])})
    for i, o in enumerate(os_):
        if o.get('ssc') and parent_ok(i):
            sp = os_[o['parent']]['S']
            g['nodes'].append({'name': o['nom'] + '_ssc', 'translation': list(o['T']),
                               'scale': [1 / v if v else 1 for v in sp], 'children': [i]})
            comp[i] = len(g['nodes']) - 1
        else:
            g['nodes'][i]['translation'] = list(o['T'])
    for i, o in enumerate(os_):
        haut = comp.get(i, i)
        if parent_ok(i):
            g['nodes'][o['parent']].setdefault('children', []).append(haut)
        else:
            g['scenes'][0]['nodes'].append(haut)
    # matrice « monde » de chaque os au repos (même calcul que le glTF)
    monde = [None] * n_os
    def mondial(i, pile=()):
        if monde[i] is None:
            o = os_[i]
            M = _mat(o)
            if parent_ok(i) and o['parent'] not in pile + (i,):
                if i in comp:
                    sp = os_[o['parent']]['S']
                    C = np.diag([1 / v if v else 1 for v in sp] + [1])
                    L = M.copy(); L[:3, 3] = 0
                    T = np.eye(4); T[:3, 3] = o['T']
                    M = T @ C @ L
                monde[i] = mondial(o['parent'], pile + (i,)) @ M
            else:
                monde[i] = M
        return monde[i]
    for i in range(n_os):
        mondial(i)
    os_skin = [i for i, o in enumerate(os_) if o['skin']]
    skin = None
    if os_skin:
        ibm = np.stack([np.linalg.inv(monde[i]).T for i in os_skin]).astype(np.float32).reshape(-1, 16)
        g['skins'] = [{'joints': os_skin, 'inverseBindMatrices': B.accesseur(ibm, 'MAT4')}]
        skin = 0
    # --- textures : une image par nom, un échantillonneur par couple de modes ---
    img_idx, tex_idx, samp_idx, img_octets = {}, {}, {}, {}
    def image_relief(nom):
        # la carte de relief du jeu garde X et Y dans R et G ; on recalcule Z
        # (toujours vers l'extérieur) pour obtenir une normal map glTF standard
        cle = ('relief', nom)
        if cle not in img_idx:
            a = np.asarray(textures[nom].convert('RGBA')).astype(np.float32)
            x = a[..., 0] / 127.5 - 1; y = a[..., 1] / 127.5 - 1
            z = np.sqrt(np.clip(1 - x * x - y * y, 0, 1))
            n = np.stack([a[..., 0], a[..., 1], z * 127.5 + 127.5], -1).clip(0, 255).astype(np.uint8)
            f = glb.png(Image.fromarray(n, 'RGB'))  # sans perte
            g['images'].append({'name': nom + '_relief', 'mimeType': 'image/png', 'bufferView': B.vue(f)})
            img_idx[cle] = len(g['images']) - 1
        return img_idx[cle]

    def texture(nom, wrap, opaque, relief_=False, additif=0):
        nom_r = nom + suffixe_tex if (nom + suffixe_tex) in textures else nom
        if nom_r not in textures: return None
        cle_img = ('relief', nom_r) if relief_ else (('additif', nom_r, additif) if additif else (nom_r, opaque))
        if relief_:
            image_relief(nom_r)
        elif cle_img not in img_idx:
            # additif : 1 = couleur x alpha, 2 = déjà prémultipliée par le jeu
            data, mime = _image(_additif(textures[nom_r], additif == 2) if additif else textures[nom_r], opaque)
            if data in img_octets:  # même image déjà stockée : on la réutilise
                img_idx[cle_img] = img_octets[data]
            else:
                g['images'].append({'name': nom_r, 'mimeType': mime, 'bufferView': B.vue(data)})
                img_idx[cle_img] = img_octets[data] = len(g['images']) - 1
        if wrap not in samp_idx:
            g['samplers'].append({'wrapS': WRAP.get(wrap[0], 10497), 'wrapT': WRAP.get(wrap[1], 10497),
                                  'magFilter': 9729, 'minFilter': 9987})
            samp_idx[wrap] = len(g['samplers']) - 1
        k = (nom_r, wrap, opaque, relief_, additif)
        if k not in tex_idx:
            g['textures'].append({'source': img_idx[cle_img], 'sampler': samp_idx[wrap]})
            tex_idx[k] = len(g['textures']) - 1
        return tex_idx[k]
    def lumiere_masquee(mt, ly, val, sur=None):
        """Texture d'émission d'un matériau lumineux (« Inc ») : la 2e couche
        (lumière émise, lue avec les coordonnées de couche : U × Layer1UVScaleU...)
        multipliée par le canal R du masque de lumière (EmissionMaskTex, lu avec
        les coordonnées de base). Sans le masque, tout le corps de Xerneas
        s'allumait en crème ; seuls les bois et quelques lignes le doivent.
        Image posée sur les coordonnées du masque (UV brut, voir le maillage)."""
        def img_(t):
            if not t or not 0 <= t['index'] < len(mod['textures']):
                return None
            n_ = mod['textures'][t['index']]
            n_ = n_ + suffixe_tex if (n_ + suffixe_tex) in textures else n_
            return textures.get(n_)
        lyc = img_(ly)
        if lyc is None:
            return None
        t_msk = next((t for t in mt['textures'] if t['sampler'] == 'EmissionMaskTex'), None)
        msk = img_(t_msk)
        su, sv = float(val.get('Layer1UVScaleU', 1) or 1), float(val.get('Layer1UVScaleV', 1) or 1)
        # la 2e couche se décale AVANT sa répétition (éclat du poitrail d'Yveltal : centré ainsi)
        bu = float(val.get('Layer1BaseU', 0) or 0) + float(val.get('Layer1UVTranslateU', 0) or 0) * su
        bv = float(val.get('Layer1BaseV', 0) or 0) + float(val.get('Layer1UVTranslateV', 0) or 0) * sv
        # Le masque se lit avec les coordonnées de la COULEUR (ColorUVScale...), pas avec l'UV
        # brut : vérifié le 28/12/2026 sur 136 matériaux, 126 contours coïncident ainsi et
        # aucun avec l'UV brut. Avant : lumière en morceaux décalés (gants de Mackogneur
        # Gigamax, yeux, flammes Gigamax). Chaque texture garde aussi sa répétition (miroir).
        cu, cv = float(val.get('ColorUVScaleU', 1) or 1), float(val.get('ColorUVScaleV', 1) or 1)
        du = float(val.get('ColorBaseU', 0) or 0) + float(val.get('ColorUVTranslateU', 0) or 0)
        dv = float(val.get('ColorBaseV', 0) or 0) + float(val.get('ColorUVTranslateV', 0) or 0)

        def plier(x, mode):
            if mode == 2:                                  # miroir
                x = np.mod(x, 2.0)
                return np.where(x > 1, 2 - x, x)
            return np.clip(x, 0, 0.999999) if mode == 1 else np.mod(x, 1.0)
        L = np.asarray(lyc.convert('RGB')).astype(np.float32) / 255
        lh, lw = L.shape[:2]
        mw, mh = msk.size if msk is not None else (1, 1)
        W = int(min(2048, max(mw * max(1, round(abs(cu))), lw * max(1, round(abs(su))))))
        H = int(min(2048, max(mh * max(1, round(abs(cv))), lh * max(1, round(abs(sv))))))
        u = (np.arange(W) + 0.5) / W
        vg = 1 - (np.arange(H) + 0.5) / H                 # V du jeu (origine en bas)
        rl, rm = tuple(ly['wrap']), tuple(t_msk['wrap']) if t_msk else (0, 0)
        # case calculée dans l'image (V vers le bas), comme la visionneuse
        xl = np.minimum((plier(u * su + bu, rl[0]) * lw).astype(int), lw - 1)
        yl = np.minimum((plier(1 - (vg * sv + bv), rl[1]) * lh).astype(int), lh - 1)
        E = L[yl][:, xl]
        # Dans le jeu, la lumière REMPLACE la base (mélange dosé par masque × EmissionMaskVal),
        # elle ne s'y ajoute pas : voile laiteux d'Astronelle, de Skelénox, Solgaleo orange...
        # Le masque part dans l'alpha de l'image ; la page l'utilise pour effacer la base.
        # Exception (SwitchPriority : flammes de Dracaufeu Gigamax) : ajoutée.
        # Les surfaces translucides (BlendMode 5) gardent l'addition, jugée juste jusqu'ici.
        troue = np.asarray(lyc.convert('RGBA').getchannel('A')).astype(np.float32) / 255
        troue = troue if troue.min() < 0.5 else None     # couche à trous (corps d'Éthernatos Infinimax)
        melange = not mt['common_int'].get('BlendMode', 0) and (troue is not None or not mt['switch'].get('SwitchPriority'))
        A_ = np.ones(E.shape[:2], np.float32)
        if melange and troue is not None:
            # la page mélange en lumière linéaire : l'image, elle, est en sRGB (sinon assombrie deux fois :
            # flammes verdâtres du ballon de Pyrobut Gigamax)
            E = E * (troue[yl][:, xl] ** (1 / 2.2))[..., None]
        if msk is not None:
            M = np.asarray(msk.convert('RGBA').split()[0]).astype(np.float32) / 255
            xm = np.minimum((plier(u * cu + du, rm[0]) * mw).astype(int), mw - 1)
            ym = np.minimum((plier(1 - (vg * cv + dv), rm[1]) * mh).astype(int), mh - 1)
            A_ = M[ym][:, xm]
            E = E * A_[..., None]
        if sur is not None:
            # couleur finale sans lumière : la couche posée sur la base, dosée par le masque
            b_ = img_(sur)
            if b_ is None:
                return None
            b_ = np.asarray(b_.convert('RGBA')).astype(np.float32) / 255
            xb = np.minimum((plier(u * cu + du, tuple(sur['wrap'])[0]) * b_.shape[1]).astype(int), b_.shape[1] - 1)
            yb = np.minimum((plier(1 - (vg * cv + dv), tuple(sur['wrap'])[1]) * b_.shape[0]).astype(int), b_.shape[0] - 1)
            b_ = b_[yb][:, xb]
            E = E + b_[..., :3] * (1 - A_[..., None])
            A_, melange = b_[..., 3], bool(mt['common_int'].get('BlendMode', 0))
        elif melange:
            mats_melange.add(mt['nom'])
            if troue is not None:
                A_ = A_ * troue[yl][:, xl]
        # au-delà de 0..1 : l'image se répète, retournée si la texture est en miroir et que
        # la case couvre un nombre impair de motifs
        rep = tuple(2 if m_ == 2 and round(abs(e_)) % 2 == 1 else 0 for m_, e_ in zip(rm, (cu, cv)))
        im_l = Image.fromarray((np.dstack([E, A_]) * 255).astype(np.uint8), 'RGBA') if melange else Image.fromarray((E * 255).astype(np.uint8), 'RGB')
        g['images'].append({'name': mt['nom'] + ('_lumiere' if sur is None else '_calque'), 'mimeType': 'image/png', 'bufferView': B.vue(glb.png(im_l))})
        if rep not in samp_idx:
            g['samplers'].append({'wrapS': WRAP.get(rep[0], 10497), 'wrapT': WRAP.get(rep[1], 10497), 'magFilter': 9729, 'minFilter': 9987})
            samp_idx[rep] = len(g['samplers']) - 1
        g['textures'].append({'source': len(g['images']) - 1, 'sampler': samp_idx[rep]})
        return len(g['textures']) - 1
    # --- matériaux : couleur de base seulement pour cette première version ---
    iris_mat = {}
    calques_lumiere = set()  # matériaux dont la 2e couche est la lumière (TEXCOORD_2)  # index glTF du matériau des yeux -> index du matériau iris
    couches_defilent = set()  # couches de lumière dont l'image peut glisser (pistes Layer1UV)
    mats_melange = set()  # la lumière remplace la base au lieu de s'y ajouter
    lumiere_uv1 = set()   # couche de lumière lue avec le 2e jeu de coordonnées
    couleur_sommets = {}  # lueur : couleur de la 2e couche posée sur les sommets
    couches_couleur = set()  # matériaux dont la 2e couche EST la couleur (TEXCOORD_0 = ses coordonnées)
    calque_dessus = set()  # matériaux dont la 2e couche se dessine par-dessus (et non dessous)
    index_gltf = []  # index Game Freak -> index glTF (des matériaux iris s'intercalent)
    i_aura = _aura(mod)
    flamme_rgba = {}      # nom de flamme -> image cuite (couleur des mèches)
    feu_info = {}         # nom de flamme -> réglages de la flamme animée (couleurs, échelles des bruits)
    mats_masque = {}      # (flamme, masque) -> index glTF du matériau « mèches »
    for mt in mod['materiaux']:
        index_gltf.append(len(g['materials']))
        m = {'name': mt['nom'], 'pbrMetallicRoughness': {'metallicFactor': 0.0, 'roughnessFactor': 0.8}}
        m['pbrMetallicRoughness'].update(annot.get('eclat', {}).get(mt['nom'], {}))  # rubis, saphir
        # un matériau sans transparence n'a pas besoin du canal alpha :
        # l'image est alors stockée en PNG sans canal alpha (plus léger, sans perte).
        transp = bool(mt['common_sw'].get('TextureAlphaTestEnable') or mt['common_sw'].get('DiscardEnable')
                      or mt['common_int'].get('BlendMode', 0))
        if mt['nom'] in annot.get('coques_inversees', []):
            # boules emboîtées de l'œil de Skelénox : on ne garde que le fond de chacune, la plus
            # petite passe devant (cercles concentriques, comme dans HOME)
            transp = False
            mt = dict(mt, common_int=dict(mt['common_int'], BlendMode=0))
        col = next((t for t in mt['textures'] if t['sampler'] == 'Col0Tex'), None)
        lerp = next((t for t in mt['textures'] if t['sampler'] == 'LerpTex'), None)
        if lerp and 0 <= lerp['index'] < len(mod['textures']) and mod['textures'][lerp['index']] in textures:
            # Flamme (Salamèche, Ponyta...) : le jeu la calcule avec un shader à
            # lui (dégradé LerpTex entre BaseColor0 et LayerColor0, plus un bruit
            # animé). On cuit le dégradé en une texture lumineuse, sans ombre.
            nom_f = mod['textures'][lerp['index']]
            cle_f = ('feu', nom_f, mt['nom'])
            if cle_f not in img_idx:
                l = np.asarray(textures[nom_f].convert('L')).astype(np.float32)[..., None] / 255
                c0 = np.array(_couleur(mt, 'BaseColor', suffixe_tex == '_rare', (1, 0.2, 0)), np.float32)
                c1 = np.array(_couleur(mt, 'LayerColor', suffixe_tex == '_rare', (1, 0.8, 0)), np.float32)
                noms_f = {t['sampler']: mod['textures'][t['index']] for t in mt['textures']
                          if 0 <= t['index'] < len(mod['textures'])}
                img_f = _flamme(textures, noms_f, mt['val'], c0, c1)
                flamme_rgba[mt['nom']] = (np.asarray(img_f.convert('RGBA')) if img_f is not None else None)
                # réglages de la flamme animée, dans un format commun à Épée et Diamant/Perle
                # (la page refait le calcul du jeu à chaque image ; textures : textures_jeu)
                ech = lambda k: [float(mt['val'].get(k + 'UVScaleU', 1) or 1), float(mt['val'].get(k + 'UVScaleV', 1) or 1)]
                feu_info[mt['nom']] = {'c0': [round(float(x), 4) for x in c0], 'c1': [round(float(x), 4) for x in c1],
                                       'e0': ech('Blend0'), 'e1': ech('Blend1')}
                vit = _defilement(boucles_feu, mt['nom'])
                if vit:
                    feu_info[mt['nom']]['vit'] = vit
                if img_f is None:
                    rgb = ((c0 * (1 - l) + c1 * l) ** (1 / 2.2) * 255).clip(0, 255).astype(np.uint8)
                    img_f = Image.fromarray(rgb, 'RGB')
                g['images'].append({'name': nom_f + '_flamme', 'mimeType': 'image/png', 'bufferView': B.vue(glb.png(img_f))})
                img_idx[cle_f] = len(g['images']) - 1
                if (1, 1) not in samp_idx:
                    g['samplers'].append({'wrapS': 33071, 'wrapT': 33071, 'magFilter': 9729, 'minFilter': 9729})
                    samp_idx[(1, 1)] = len(g['samplers']) - 1
                g['textures'].append({'source': img_idx[cle_f], 'sampler': samp_idx[(1, 1)]})
                tex_idx[cle_f] = len(g['textures']) - 1
            ti_f = tex_idx[cle_f]
            m['pbrMetallicRoughness']['baseColorTexture'] = {'index': ti_f}
            m['emissiveTexture'] = {'index': ti_f}
            m['emissiveFactor'] = [1.0, 1.0, 1.0]
            m['extras'] = {'flamme': True}
            if mt['nom'] in feu_info:
                m['extras']['feu'] = feu_info[mt['nom']]
            col = None
        # lueur additive d'Épée (BlendMode 5 : cône d'Astronelle Gigamax, ailes de
        # Papilusion Gigamax, crinière de Ponyta de Galar...) ; les modèles 3DS
        # ont leur propre réglage « lumineux »
        additif = 0
        # Mode 5 : deux familles, séparées par l'écriture de profondeur.
        # - Ne l'écrit pas (DepthWrite 0) : vraie lueur additive (cône
        #   d'Astronelle Gigamax, lueur « Glow » de Cablifère...).
        # - L'écrit (DepthWrite 1) : surface éclairée à transparence normale,
        #   tirée de l'alpha de la texture (prismes de Necrozma, corps de
        #   Zéroïde, coques d'Éthernatos, cellule de Spiritomb, ailes
        #   d'insectes). Les rendre additives les blanchissait et laissait
        #   passer toute la lumière du décor.
        coque = mt['common_int'].get('BlendMode', 0) == 5 and bool(mt['common_sw'].get('DepthWrite'))
        # Calque qui MULTIPLIE la texture (LayerCalcMulti : yeux et bouche de
        # Charmilly) : ce n'est pas une lueur. Mélange normal et dessin gardé ;
        # avant, bandes de couleur en lumière additive (yeux sans pupille).
        multiplie = bool(mt['common_sw'].get('LayerCalcMulti'))
        if mt['common_int'].get('BlendMode', 0) == 5 and not mt.get('lumineux') and not coque and not multiplie:
            additif = 2 if mt['common_int'].get('PreMultiplieMode', 0) else 1
            if mt['nom'] in annot.get('melange_normal', []):
                additif, mt = 0, dict(mt, sans_ombre=True)   # halo trop blanc sur fond clair (Cresselia)
        # Verre (pm0945...) : même mélange additif, mais sans masque d'émission
        # et avec reflets (sphere map). Le jeu l'éclaire comme le reste du
        # corps : c'est un verre qui reflète, pas une lampe. Le rendre sans
        # ombre et en émission le faisait briller comme une source de lumière.
        verre = bool(additif) and not mt['switch'].get('EmissionMaskUse', 0) \
            and mt['switch'].get('SphereMapEnable', 0)
        # Matériaux « Inc » (plaques rouges d'Éthernatos, corps de Papilusion
        # Gigamax...) : déclarés opaques, mais le shader du jeu laisse voir ce
        # qu'il y a dedans. Pas de 2e couche opaque dessous (elle cachait
        # l'intérieur) : la couche du jeu devient translucide (0,6, réglé à
        # l'œil sur les images du jeu, aucun réglage du jeu ne le donne).
        # Les lueurs additives (sans ombre) ne sont pas concernées.
        # « Inc » n'est PAS une transparence : ces matériaux sont opaques dans
        # le jeu (mode 0) et portent un masque de lumière. L'ancienne règle les
        # rendait translucides (corps de Necrozma, bois de Xerneas, parties
        # blanches de Cablifère) : retirée.
        inc = False
        # Lueur à 2 couches (crâne de Solgaleo / Lunala) : la couche 1
        # (« LyCol0Tex », les étoiles) recouvre la texture de base (les traits
        # de vitesse) tant que « Layer1OverLerpValue » vaut 1. Le jeu la garde
        # à 1 au repos et la descend à 0 pendant certaines attaques : c'est
        # donc la couche 1 qu'on voit normalement. L'autre texture et la piste
        # d'animation partent dans les extras pour notre moteur.
        ly1 = next((t for t in mt['textures'] if t['sampler'] == 'LyCol0Tex'), None)
        col_sous = None
        if (additif and col and ly1 and mt['switch'].get('Layer1Enable')
                and 0 <= ly1['index'] < len(mod['textures'])
                and 'dummy' not in mod['textures'][ly1['index']]):
            r_ = repos(mt['nom'], 'Layer1OverLerpValue')
            if r_ is None:
                r_ = (mt.get('val') or {}).get('Layer1OverLerpValue', 1.0)
            t_c = mod['textures'][col['index']] if 0 <= col['index'] < len(mod['textures']) else None
            if (r_ >= 0.5 and mt['nom'] in annot.get('couleurs_par_sommet', []) and t_c in textures and mod['textures'][ly1['index']] in textures
                    and _a_transparence(textures, t_c) and not _a_transparence(textures, mod['textures'][ly1['index']])):
                # la base donne la FORME (alpha), la couche la COULEUR, avec d'autres coordonnées
                # (taches du dos de Xerneas) : couleur posée sur les sommets, forme en texture.
                # Avant : la couche entière, lue au mauvais endroit, en carrés flous.
                couleur_sommets[mt['nom']] = ly1
            elif r_ >= 0.5:
                col_sous, col = col, ly1
        if col and 0 <= col['index'] < len(mod['textures']):
            ti = texture(mod['textures'][col['index']], tuple(col['wrap']), not transp, additif=additif)
            if ti is not None:
                m['pbrMetallicRoughness']['baseColorTexture'] = {'index': ti}
        if col_sous is not None:
            ti_s = texture(mod['textures'][col_sous['index']], tuple(col_sous['wrap']), not transp, additif=additif)
            if ti_s is not None:
                m.setdefault('extras', {})['couche_sous_calque'] = {
                    'texture': ti_s,
                    'note': "visible quand la piste « melange_calques » de l'animation descend vers 0 (1 = calque seul)"}
        # 2e couche OPAQUE posée sur une base opaque (sans masque de lumière) : c'est elle la
        # couleur (Dunaconda Gigamax : la base n'est qu'une image vide ; tête et écharpe de
        # Marshadow, restées blanches). « LayerCalcMulti » : la base (ici les traits des
        # volutes) MULTIPLIE la couche ; elle part dans les extras, la page fait le produit.
        t_ly = mod['textures'][ly1['index']] if ly1 and 0 <= ly1['index'] < len(mod['textures']) else None
        if (t_ly and col and col_sous is None and mt['switch'].get('Layer1Enable') and not mt['switch'].get('EmissionMaskUse')
                and not mt['switch'].get('SwitchPriority') and not mt['common_int'].get('BlendMode', 0) and not transp
                and 'dummy' not in t_ly and float((mt.get('val') or {}).get('Layer1OverLerpValue', 1) or 0) >= 0.5
                and t_ly in textures and not _a_transparence(textures, t_ly)):
            ti = texture(t_ly, tuple(ly1['wrap']), True)
            if multiplie:
                m.setdefault('extras', {})['couche_multipliee'] = {'texture': m['pbrMetallicRoughness']['baseColorTexture']['index'],
                                                                   'texCoord': 2 if relief else 1}
            m['pbrMetallicRoughness']['baseColorTexture'] = {'index': ti}
            couches_couleur.add(mt['nom'])
        nor = next((t for t in mt['textures'] if t['sampler'] == 'NormalMapTex'), None)
        if relief and nor and mt['switch'].get('NormalMapEnable') and 0 <= nor['index'] < len(mod['textures']):
            ti = texture(mod['textures'][nor['index']], tuple(nor['wrap']), True, True)
            if ti is not None:
                m['normalTexture'] = {'index': ti, 'texCoord': 1}
        if mt['common_int'].get('BlendMode', 0):
            m['alphaMode'] = 'BLEND'
        if verre:
            # surface lisse et non métallique : les reflets restent ceux d'un verre
            m['pbrMetallicRoughness']['metallicFactor'] = 0.0
            m['pbrMetallicRoughness']['roughnessFactor'] = 0.2
        elif (mt.get('lumineux') or additif) and 'baseColorTexture' in m['pbrMetallicRoughness']:
            # lueur (mélange additif du jeu) : lumineuse et sans ombre
            m['emissiveTexture'] = dict(m['pbrMetallicRoughness']['baseColorTexture'])
            m['emissiveFactor'] = [1.0, 1.0, 1.0]
            # lueur atténuée au repos (Cablifère : 0,35), éteinte à 0
            v_repos = repos(mt['nom'], 'EmissionMaskVal') if mt['switch'].get('EmissionMaskUse') else None
            if mt['nom'] in opaques_mobiles:
                v_repos = None   # dosée par son opacité (« opacites ») : éteinte deux fois, elle s'allumait en
                                 # noir (3e œil de Solgaleo et de Lunala, jamais visible)
            if v_repos is not None and v_repos < 0.999:
                f_ = max(0.0, v_repos)
                m['emissiveFactor'] = [f_, f_, f_]
                m['pbrMetallicRoughness']['baseColorFactor'] = [f_, f_, f_, 1.0]
            a_c = (mt.get('val') or {}).get('ConstantAlpha', 1)
            if (mt.get('jeu') or {}).get('unity') and a_c < 0.999 and mt['nom'] not in opaques_mobiles:
                # Perle Étincelante : force fixe de la lueur (0,5 pour Limagma et Volcaropod)
                f_ = [x * float(a_c) for x in m['emissiveFactor']]
                m['emissiveFactor'] = f_
                m['pbrMetallicRoughness']['baseColorFactor'] = f_ + [1.0]
            m.setdefault('extensions', {})['KHR_materials_unlit'] = {}
            if 'KHR_materials_unlit' not in g.setdefault('extensionsUsed', []):
                g['extensionsUsed'].append('KHR_materials_unlit')
        elif mt.get('sans_ombre') and 'baseColorTexture' in m['pbrMetallicRoughness']:
            # flamme 3DS (couleur calculée sans éclairage dans le jeu) : sans ombre
            m.setdefault('extensions', {})['KHR_materials_unlit'] = {}
            if 'KHR_materials_unlit' not in g.setdefault('extensionsUsed', []):
                g['extensionsUsed'].append('KHR_materials_unlit')
            if transp and not mt['common_int'].get('BlendMode', 0):
                m['alphaMode'] = 'MASK'
        elif transp and not mt['common_int'].get('BlendMode', 0):
            # découpe (test alpha) seulement si le jeu ne demande pas un vrai
            # mélange : avant, MASK remplaçait BLEND et les parties translucides
            # (cristaux des bras de Necrozma...) devenaient des découpes nettes
            m['alphaMode'] = 'MASK'
        # Faces cachées (convention d'Épée) : 0 = faces arrière cachées (une
        # seule face visible, cas de presque tous les matériaux), 2 = les deux
        # faces visibles (plans fins : flammes, FireMask). Avant, 0 était lu
        # comme « deux faces » : la face intérieure des coques (Cell_Back de
        # Nucléos, Tutankafer...) se voyait aussi de l'extérieur.
        # Perle Étincelante (Unity) : CullMode 2 = faces arrière cachées. Sur un calque transparent, dessiner les deux
        # faces montrait le fond de la bulle par-dessus le visage (Morphéo, pupilles de Paras).
        if mt['common_int'].get('CullMode', 0) == 2 and not (
                m.get('alphaMode') == 'BLEND' and (mt.get('jeu') or {}).get('unity')):
            m['doubleSided'] = True
        # Toutes les textures du jeu pour ce matériau (relief, masques, lueurs,
        # reflets...), en PNG sans perte, avec leurs réglages : rangées dans
        # « extras », que les visionneuses ignorent (le rendu ne change pas).
        # Elles servent à qui veut refaire les effets du jeu dans son moteur.
        cartes = []
        for t in mt['textures']:
            if not 0 <= t.get('index', -1) < len(mod['textures']):
                continue
            ti = texture(mod['textures'][t['index']], tuple(t.get('wrap', (0, 0))), False)
            if ti is None:
                continue
            c = {'role': t.get('sampler'), 'nom': mod['textures'][t['index']], 'jeuTexture': {'index': ti}}
            for k in ('unite', 'repetition', 'echelle', 'rotation', 'translation', 'mapping', 'source_uv'):
                if k in t:
                    c[k] = t[k]
            cartes.append(c)
        ex = m.setdefault('extras', {})
        if additif or mt.get('lumineux'):
            # mélange additif du jeu : une visionneuse qui le sait (three.js :
            # AdditiveBlending, sans écriture de profondeur) le reproduit
            # exactement ; sinon, transparence = luminosité (approché)
            ex['melange'] = 'additif'
        if verre:
            ex['verre'] = True
        if coque:
            ex['coque'] = True  # transparence normale éclairée (voir plus haut)
        if mt['switch'].get('EmissionMaskUse') and repos(mt['nom'], 'EmissionMaskVal') is not None:
            # lumière au repos (0 = éteinte) ; les attaques la rallument
            ex['emission_au_repos'] = {'valeur': repos(mt['nom'], 'EmissionMaskVal'), 'animation': nom_repos}
        if mt['nom'] in opaques_mobiles:
            o_r = repos(mt['nom'], 'ConstantAlpha')
            ex['opacite_au_repos'] = round(min(1.0, max(0.0, 1.0 if o_r is None else o_r)), 4)
            if additif:
                ex.pop('emission_au_repos', None)   # lueur dosée par l'opacité seule
        if inc and 'baseColorTexture' in m['pbrMetallicRoughness']:
            m['alphaMode'] = 'BLEND'
            m['pbrMetallicRoughness']['baseColorFactor'] = [1.0, 1.0, 1.0, 0.6]
            ex['translucide'] = True
        if mt['nom'] in annot.get('opacites', {}):
            m['alphaMode'] = 'BLEND'
            m['pbrMetallicRoughness']['baseColorFactor'] = [1.0, 1.0, 1.0, float(annot['opacites'][mt['nom']])]
        if mt['nom'] in annot.get('bruit_montant', {}):
            ex['bruit_montant'] = annot['bruit_montant'][mt['nom']]
        if cartes:
            ex['textures_jeu'] = json_sur(cartes)
        ex['parametres_jeu'] = json_sur(mt.get('jeu') or {k: mt.get(k) for k in ('switch', 'val', 'col', 'common_sw', 'common_int')
                                                         if mt.get(k)})
        if i_aura is not None and mt is mod['materiaux'][i_aura]:
            # aura de Motisma : couleur unie et lumineuse (pas de texture dans le jeu)
            # aura de Motisma : couleur normale validée par l'utilisateur (ne pas la changer) ;
            # chromatique : la couleur n° 1 du jeu, celle de ses bras (avant : restée bleue)
            brut = (mt['col'].get('BaseColor1') if suffixe_tex == '_rare' else None) or mt['col'].get('BaseColorBrut')
            c_a = [float(x) for x in (brut or mt['col']['BaseColor0'])][:3]
            m = {'name': mt['nom'], 'pbrMetallicRoughness': {'metallicFactor': 0.0, 'roughnessFactor': 1.0,
                                                             'baseColorFactor': c_a + [1.0]},
                 'extensions': {'KHR_materials_unlit': {}},
                 'extras': {'aura': {'couleur': c_a, 'contour': json_sur(mt['col'].get('OutLineCol')),
                                     'note': "effet d'écran du jeu ; forme = masques FireMask en coque inversée"},
                            'parametres_jeu': ex.get('parametres_jeu')}}
            if 'KHR_materials_unlit' not in g.setdefault('extensionsUsed', []):
                g['extensionsUsed'].append('KHR_materials_unlit')
        i_gaz = _masque_gaz(mod, mt)
        if i_gaz is not None:
            m['pbrMetallicRoughness'] = {'metallicFactor': 0.0, 'roughnessFactor': 1.0, 'baseColorFactor': [1.0, 1.0, 1.0, 0.0]}
            m.update(alphaMode='MASK', alphaCutoff=0.5, doubleSided=True)
            ex['gaz_masque'] = {'coeur': mod['materiaux'][i_gaz]['nom'], 'vit': _defilement(boucles_feu, mt['nom']),
                                'calcul': int(mt['common_int'].get('MaskCalcMode', 0) or 0)}
        g['materials'].append(m)
        # Yeux en deux couches (Bulbizarre, Tortank Gigamax...) : l'iris est
        # une 2e texture (« LyCol0Tex ») placée sous la texture des yeux, qui
        # est trouée (transparente) là où l'iris doit se voir. On crée un
        # matériau « _iris » dessiné dessous, et le matériau d'origine devient
        # semi-transparent pour laisser voir l'iris par les trous.
        ly = next((t for t in mt['textures'] if t['sampler'] == 'LyCol0Tex'), None)
        # 2e couche éteinte au repos (EmissionMaskVal 0 : taches de Xerneas en
        # mode paisible, parties lumineuses de Necrozma) : pas posée.
        couche_eteinte = bool(mt['switch'].get('EmissionMaskUse')) and repos(mt['nom'], 'EmissionMaskVal') == 0
        # Matériaux lumineux (« Inc ») : masque de lumière + 2e couche. Dans le
        # shader d'Épée, cette 2e couche est la LUMIÈRE émise, pas une couleur
        # posée dessous (bois crème et pointes colorées de Xerneas déchaîné,
        # qui brillent). Elle devient la texture d'émission, avec ses propres
        # coordonnées (TEXCOORD_1), à l'intensité de repos du jeu (0 : éteinte,
        # Necrozma au repos ; notre moteur la rallume pendant les attaques).
        lumiere_calque = bool(mt['switch'].get('EmissionMaskUse') and mt['switch'].get('Layer1Enable')
                              and ly and 0 <= ly['index'] < len(mod['textures'])
                              and not mod['textures'][ly['index']].startswith('dummy') and not additif)
        if lumiere_calque:
            uv1_l = not mt['common_int'].get('BlendMode', 0) and mt['common_int'].get('Layer1UvIdx', 0) == 1 and any('UV1' in me_['v'] for me_ in mod['maillages'])
            if uv1_l:
                # la couche a ses propres coordonnées (anneaux des yeux d'Astronelle) : elle reste
                # telle quelle, et la page lit le masque à part (coordonnées de la couleur)
                t_m = next((t for t in mt['textures'] if t['sampler'] == 'EmissionMaskTex'), None)
                n_l = mod['textures'][ly['index']]
                ti_l = texture(n_l, tuple(ly['wrap']), True) if n_l in textures else None
                ti_m = texture(mod['textures'][t_m['index']], tuple(t_m['wrap']), True) if t_m and 0 <= t_m['index'] < len(mod['textures']) else None
                if ti_l is not None and ti_m is not None:
                    m.setdefault('extras', {})['masque_lumiere'] = {'texture': ti_m, 'note': 'canal R, coordonnées de la couleur'}
                    lumiere_uv1.add(mt['nom'])
                    if not mt['switch'].get('SwitchPriority'):
                        mats_melange.add(mt['nom'])
            else:
                ti_l = lumiere_masquee(mt, ly, mt.get('val') or {})
            if ti_l is not None:
                v_l = repos(mt['nom'], 'EmissionMaskVal')
                if v_l is None:
                    # aucune animation ne la règle (Perle Étincelante) : valeur
                    # du matériau. Avant : 1 (allumée), lignes de Dialga et de
                    # Kyogre bleu vif partout alors que le jeu les éteint (0)
                    v_l = float((mt.get('val') or {}).get('EmissionMaskVal', 1.0) if 'EmissionMaskVal' in (mt.get('val') or {}) else 1.0)
                v_l = max(0.0, min(1.0, v_l))
                # coordonnées de la couche : n° 1 (n° 2 si le relief prend le 1)
                m['emissiveTexture'] = {'index': ti_l, 'texCoord': 2 if relief else 1}  # coordonnées du masque
                m['emissiveFactor'] = [v_l, v_l, v_l]
                calques_lumiere.add(mt['nom'])
                t_m = next((t for t in mt['textures'] if t['sampler'] == 'EmissionMaskTex'), None)
                n_m = mod['textures'][t_m['index']] if t_m and 0 <= t_m['index'] < len(mod['textures']) else None
                if uv1_l or (n_m in textures and textures[n_m].convert('RGBA').getchannel('R').getextrema()[0] >= 242):
                    couches_defilent.add(mt['nom'])     # masque plein : la couche peut glisser seule
                if mt['nom'] in mats_melange:
                    m.setdefault('extras', {})['lumiere_melange'] = True
                elif v_l == 0 and mt['switch'].get('SwitchPriority') and not uv1_l:
                    # couche prioritaire dont la lumière est éteinte (crinière de Ponyta de Galar) :
                    # elle reste la couleur, simplement sans briller
                    ti_b = lumiere_masquee(mt, ly, mt.get('val') or {}, sur=col)
                    if ti_b is not None:
                        m['pbrMetallicRoughness']['baseColorTexture'] = {'index': ti_b, 'texCoord': 2 if relief else 1}
                if not mt['common_int'].get('BlendMode', 0):
                    m.pop('alphaMode', None)  # opaque comme dans le jeu
            else:
                lumiere_calque = False
        if (mt['switch'].get('Layer1Enable') and ly and 0 <= ly['index'] < len(mod['textures']) and not couche_eteinte
                and not lumiere_calque and mt['nom'] not in couches_couleur
                and not mod['textures'][ly['index']].startswith('dummy')):
            nom_col = mod['textures'][col['index']] if col and 0 <= col['index'] < len(mod['textures']) else None
            # Deux façons de superposer la 2e couche selon le modèle :
            # - Bulbizarre : la texture des yeux est trouée, l'iris (opaque) se voit dessous ;
            # - Houlographe Gigamax : la base est opaque et c'est la 2e couche qui
            #   porte la transparence (yeux et bouche de braise) : elle va dessus.
            dessus = (nom_col is not None and not _a_transparence(textures, nom_col + suffixe_tex if (nom_col + suffixe_tex) in textures else nom_col)
                      and _a_transparence(textures, mod['textures'][ly['index']]))
            # - Limagma de Perle Étincelante : œil transparent (sans profondeur) ET pupille trouée : elle va dessus.
            jeu_ = mt.get('jeu') or {}
            if not dessus and not additif and jeu_.get('unity') and jeu_.get('calque') and _a_transparence(textures, mod['textures'][ly['index']]):
                dessus = True
            ti_l = texture(mod['textures'][ly['index']], tuple(ly['wrap']), not dessus)
            if ti_l is not None and dessus:
                mi_iris = {'name': mt['nom'] + '_calque', 'doubleSided': m.get('doubleSided', False), 'alphaMode': 'BLEND',
                           'pbrMetallicRoughness': {'metallicFactor': 0.0, 'roughnessFactor': 0.8,
                                                    'baseColorTexture': {'index': ti_l}}}
                if jeu_.get('calque'):
                    mi_iris['extras'] = {'parametres_jeu': {'calque': jeu_['calque'] + 0.5}}
                # la base reste opaque (sauf si le jeu la mélange lui-même)
                if not mt['common_int'].get('BlendMode', 0):
                    m.pop('alphaMode', None)
                g['materials'].append(mi_iris)
                iris_mat[len(g['materials']) - 2] = len(g['materials']) - 1
                calque_dessus.add(len(g['materials']) - 2)
            elif ti_l is not None and not inc and not additif and not (multiplie and mt['common_int'].get('BlendMode', 0) == 5):
                # (calque MULTIPLIÉ de Charmilly : la 2e couche n'est qu'une couleur ;
                # posée dessous en opaque, elle cachait la peau par une bande rose)
                # (lueur additive : pas de 2e couche opaque dessous, elle
                # dessinait le carré de couleur autour des taches de Xerneas)
                g['materials'].append({'name': mt['nom'] + '_iris', 'doubleSided': m.get('doubleSided', False),
                                       'pbrMetallicRoughness': {'metallicFactor': 0.0, 'roughnessFactor': 0.8,
                                                                'baseColorTexture': {'index': ti_l}}})
                iris_mat[len(g['materials']) - 2] = len(g['materials']) - 1
                if col and 0 <= col['index'] < len(mod['textures']):
                    ti = texture(mod['textures'][col['index']], tuple(col['wrap']), False)
                    if ti is not None:
                        m['pbrMetallicRoughness']['baseColorTexture'] = {'index': ti}
                m['alphaMode'] = 'BLEND'
    # morceaux qui apparaissent/disparaissent (lianes, flammes de la bouche...)
    escamotables = set()
    for _n, an_ in animations:
        escamotables |= set(an_.get('visibilite', {}))
    # Perle Étincelante : textures qui défilent sans arrêt (boucle « loop01 » du paquet de combat) : lave de Limagma et
    # de Volcaropod, vase de Tadmorv. Gardées à la racine du fichier, comme les flammes 3DS ; les flammes ont leur calcul.
    noms_mat_ = {m_['name'] for m_ in g['materials']}
    for nom_b, an_b in (mod.get('boucles_feu') or []) if any((m_.get('jeu') or {}).get('unity') for m_ in mod['materiaux']) else []:
        mats_b = {}
        for nom_m, pi_ in (an_b.get('materiaux') or {}).items():
            # l'axe U a été retourné pour les flammes : ici on reprend le signe du jeu
            mats_b[nom_m] = {k_: ((t_, -np.asarray(v_)) if k_.endswith('U') else (t_, v_)) for k_, (t_, v_) in pi_.items()}
        exacts_ = mod.get('decalages_exacts', ())
        mod['decalages_exacts'] = set(exacts_) | set(mats_b)
        sous_ = {m_['name'] for m_ in g['materials'] if (m_.get('extras') or {}).get('couche_sous_calque')} | set(couches_couleur)
        base_ = _expressions(mod, {'materiaux': {k_: v_ for k_, v_ in mats_b.items() if k_ not in sous_}}, float(an_b.get('ips') or 30))
        calq_ = _expressions(mod, {'materiaux': mats_b}, float(an_b.get('ips') or 30), set(mats_b), True)
        mod['decalages_exacts'] = exacts_
        perm_ = {k_: v_ for k_, v_ in base_.items() if k_ in noms_mat_}
        for k_, v_ in calq_.items():
            for cible in ((k_,) if k_ in sous_ else (k_ + '_iris', k_ + '_calque')):
                if cible in noms_mat_:
                    perm_[cible] = v_
        for k_, v_ in perm_.items():
            g.setdefault('extras', {}).setdefault('textures_animees_permanentes', {}).setdefault(k_, dict(v_, animation=nom_b))
    mesh_noeud = {}
    # morceaux cachés au repos : ceux que l'animation d'attente cache dès la 1re image
    caches_repos = set()
    attente = an_repos  # même état de repos que les matériaux (voir début)
    for nom_g, (im, bits) in (attente or {}).get('visibilite', {}).items():
        if len(bits) and bits[0] == 0:
            caches_repos.add(nom_g)
    def meches(me, v, mat_i, k_masque, faces, att, cle):
        """Flamme d'Épée vue à travers son masque (Ponyta, Galopa, Sulfura) :
        dans le jeu, la flamme n'apparaît que dans la silhouette des mèches
        (Mask0Texture du masque, lue avec l'UV propre du masque) et prend les
        couleurs de la flamme. Avant, le masque prenait seulement l'apparence
        de la flamme, sans ses mèches : des plaques orange pleines.
        Couleur : celle de la flamme cuite, relevée à chaque sommet (COLOR_0).
        Forme : texture blanche dont l'alpha est la silhouette (MASK)."""
        mt_f, mt_m = mod['materiaux'][mat_i], mod['materiaux'][k_masque]
        t_m = next((t for t in mt_m['textures'] if t['sampler'] == 'Mask0Texture'), None)
        n_m = mod['textures'][t_m['index']] if t_m and 0 <= t_m['index'] < len(mod['textures']) else None
        img = flamme_rgba.get(mt_f['nom'])
        if n_m not in textures or img is None:
            return index_gltf[mat_i], att
        cle_mm = (mt_f['nom'], mt_m['nom'], n_m)
        if cle_mm not in mats_masque:
            a_ = np.asarray(textures[n_m].convert('RGBA'))[..., 0]
            rgba = np.dstack([np.full(a_.shape, 255, np.uint8)] * 3 + [a_])
            f_ = glb.png(Image.fromarray(rgba, 'RGBA'))
            g['images'].append({'name': n_m + '_meches', 'mimeType': 'image/png', 'bufferView': B.vue(f_)})
            w_ = tuple(t_m['wrap'])
            if w_ not in samp_idx:
                g['samplers'].append({'wrapS': WRAP.get(w_[0], 10497), 'wrapT': WRAP.get(w_[1], 10497),
                                      'magFilter': 9729, 'minFilter': 9987})
                samp_idx[w_] = len(g['samplers']) - 1
            g['textures'].append({'source': len(g['images']) - 1, 'sampler': samp_idx[w_]})
            seuil = float(mt_m['val'].get('DiscardValuie', 0.85) or 0.85)
            # calcul des deux masques : 0 = ajoutés (étincelles détachées), 1 = multipliés
            infos = {'calcul': int(mt_m['common_int'].get('MaskCalcMode', 0) or 0)}
            vit_m = _defilement(boucles_feu, mt_m['nom'])
            if vit_m:
                infos['vit'] = vit_m
            g['materials'].append({'name': mt_f['nom'] + '_' + mt_m['nom'], 'doubleSided': True,
                                   'pbrMetallicRoughness': {'metallicFactor': 0.0, 'roughnessFactor': 1.0,
                                                            'baseColorTexture': {'index': len(g['textures']) - 1,
                                                                                 'texCoord': 1}},
                                   'alphaMode': 'MASK', 'alphaCutoff': 0.5,
                                   'extensions': {'KHR_materials_unlit': {}},
                                   'extras': {'flamme': True, 'feu': feu_info.get(mt_f['nom']), 'meches': {'masque': mt_m['nom'], 'flamme': mt_f['nom'],
                                                                        'seuil_jeu': round(seuil, 3), **infos}}})
            if 'KHR_materials_unlit' not in g.setdefault('extensionsUsed', []):
                g['extensionsUsed'].append('KHR_materials_unlit')
            mats_masque[cle_mm] = len(g['materials']) - 1
        # couleur de la flamme à chaque sommet (UV de la flamme, déjà transformé)
        su, sv, bu, bv, tu, tv = cle[1:]
        uvf = np.asarray(v[cle[0]], np.float64)[:, :2]
        uf = uvf[:, 0] * su + bu + tu
        vf = 1.0 - (uvf[:, 1] * sv + bv + tv)
        h_, w_ = img.shape[:2]
        x_ = (np.clip(uf % 1.0, 0, 0.9999) * w_).astype(int)
        y_ = (np.clip(vf % 1.0, 0, 0.9999) * h_).astype(int)
        c_ = img[y_, x_, :3].astype(np.float32) / 255
        c_ = np.c_[c_ ** 2.2, np.ones(len(c_), np.float32)].astype(np.float32)  # linéaire, comme le glTF
        def uv_masque(k):
            # UV d'un masque (0 ou 1) au repos : jeu d'UV choisi par le jeu, échelle, décalage.
            # Avant, toujours UV0 : mauvaise silhouette (Sulfura de Galar, Malamandre, Tritox)
            i_uv = mt_m['common_int'].get('ColorMask%dUvIndex' % k, 0) or 0
            src = me.get('uv1_masque') if i_uv == 1 else None
            src = me['uv0_masque'] if src is None else src
            r = lambda c, d: float(mt_m['val'].get('Mask%dUV%s' % (k, c), d) or 0)
            u = src[:, 0] * (r('ScaleU', 1) or 1) - r('TranslateU', 0)
            v_ = src[:, 1] * (r('ScaleV', 1) or 1) - r('TranslateV', 0)
            return np.c_[u, 1.0 - v_].astype(np.float32)
        uvm = uv_masque(0)
        att = dict(att)
        uvm1 = uv_masque(1)
        if not np.array_equal(uvm, uvm1):
            att['TEXCOORD_3'] = B.accesseur(uvm1, 'VEC2', 34962)
        att['COLOR_0'] = B.accesseur(c_, 'VEC4', 34962)
        att['TEXCOORD_1'] = B.accesseur(uvm.astype(np.float32), 'VEC2', 34962)
        # place de chaque sommet dans la flamme (sans le modulo) : la page refait le calcul
        # du jeu à chaque image et fait glisser les deux bruits (flamme animée, pas figée)
        att['TEXCOORD_2'] = B.accesseur(np.c_[uf, vf].astype(np.float32), 'VEC2', 34962)
        return mats_masque[cle_mm], att

    # --- maillages : un sous-maillage par matériau ; l'UV est transformé ici ---
    for mi_, me in enumerate(mod['maillages']):
        v = me['v']
        if skin is not None and 'JOINTS' not in v:
            # Morceau rigide, sans poids (« Yuka », le trou sous Ectoplasma Gigamax) : il suit
            # l'os de son groupe. Avant, écrit « avec squelette » mais sans poids : fichier
            # refusé en entier par three.js, pas de modèle du tout.
            i_ = me.get('os_groupe', 0)
            M_ = monde[i_] if 0 <= i_ < n_os else np.eye(4)
            while 0 <= i_ < n_os and i_ not in os_skin:
                i_ = os_[i_]['parent']
            k_ = os_skin.index(i_) if i_ in os_skin else 0
            v = dict(v)
            v['POS'] = v['POS'][:, :3] @ M_[:3, :3].T + M_[:3, 3]
            v['NRM'] = v['NRM'][:, :3] @ M_[:3, :3].T
            v['JOINTS'] = np.tile(np.array([[k_, 0, 0, 0]], np.float32), (len(v['POS']), 1))
            v['WEIGHTS'] = np.tile(np.array([[1, 0, 0, 0]], np.float32), (len(v['POS']), 1))
            me['v'] = v
        pos = v['POS'][:, :3].astype(np.float32)
        nrm = v['NRM'][:, :3].astype(np.float32)
        n = np.linalg.norm(nrm, axis=1, keepdims=True); n[n == 0] = 1
        nrm = (nrm / n).astype(np.float32)
        # position, normale et poids sont communs à tous les sous-maillages :
        # on ne les écrit qu'une fois (sinon le fichier grossit pour rien).
        commun = {'POSITION': B.accesseur(pos, 'VEC3', 34962, minmax=True),
                  'NORMAL': B.accesseur(nrm, 'VEC3', 34962)}
        if relief and 'TAN' in v:
            # tangentes du jeu (le sens est donné par SENS_TANGENTE) : sans elles
            # la normal map fait des coutures visibles au milieu du visage
            t_ = v['TAN'][:, :3].astype(np.float32)
            nt = np.linalg.norm(t_, axis=1, keepdims=True); nt[nt == 0] = 1
            t4 = np.c_[t_ / nt, np.full(len(t_), SENS_TANGENTE, np.float32)].astype(np.float32)
            commun['TANGENT'] = B.accesseur(t4, 'VEC4', 34962)
        if skin is not None and 'JOINTS' in v and 'WEIGHTS' in v:
            j = np.clip(v['JOINTS'].astype(np.int64), 0, len(os_skin) - 1).astype(np.uint16)
            w = v['WEIGHTS'].astype(np.float32)
            s_ = w.sum(1, keepdims=True); s_[s_ == 0] = 1
            commun['JOINTS_0'] = B.accesseur(j, 'VEC4', 34962)
            commun['WEIGHTS_0'] = B.accesseur((w / s_).astype(np.float32), 'VEC4', 34962)
        uvs = {}
        prims = []
        for mat_i, faces in me['polys']:
            mt = mod['materiaux'][mat_i]; val = mt['val']
            de_masque = (i_aura is not None and bool(mt['common_sw'].get('FireMaskPathEnable'))
                         and bool(mt['common_sw'].get('SkipMainRendering')))
            if de_masque:
                # masque de l'aura de Motisma : dessiné, en coque inversée
                mat_i = i_aura; mt = mod['materiaux'][mat_i]; val = mt['val']
                faces = coque_inversee(me['v']['POS'], faces)
            elif _masque_gaz(mod, mt) is not None:
                # Masque de gaz : gardé, invisible partout sauf pour la visionneuse (gaz3D), qui
                # s'en sert de pochoir. Les bouffées sont des panneaux d'1 cm que le jeu
                # agrandit face à la caméra ; leur vraie taille est dans la couleur des
                # sommets (shader d'Épée : (2 x RV - 1) x B x 100 cm). Avant, masque jeté :
                # boule de gaz lisse, ou plaques devant le visage.
                att = dict(commun)
                uv = np.asarray(v['UV0'], np.float64)[:, :2]
                att['TEXCOORD_0'] = B.accesseur(np.c_[uv[:, 0], 1.0 - uv[:, 1]].astype(np.float32), 'VEC2', 34962)
                coul = v.get('COL0')
                if coul is None:
                    ecart = np.zeros((len(pos), 2), np.float32)
                else:
                    coul = np.asarray(coul, np.float64) / 255.0
                    ecart = ((2 * coul[:, :2] - 1) * coul[:, 2:3] * mod.get('taille_bouffees', 100.0)).astype(np.float32)
                att['TEXCOORD_1'] = B.accesseur(ecart, 'VEC2', 34962)
                prims.append({'attributes': att, 'material': index_gltf[mat_i],
                              'indices': B.accesseur(faces.astype(np.uint16), 'SCALAR', 34963)})
                continue
            elif mt['common_sw'].get('SkipMainRendering') or mt['nom'] == 'Yuka':
                # « Yuka » (sol) : boîte sans texture sous le terrain, invisible en combat
                continue  # morceau qui sert seulement de masque dans le jeu : jamais affiché
            if _effet_ecran(mod, mt) and not de_masque:
                continue  # effet calculé à l'écran par le jeu (cœur de Cosmovum) : impossible à cuire
            if _gaz(mt) or mt['nom'] in annot.get('coques_inversees', []):
                # coque inversée : seul le fond de la boule de gaz est dessiné,
                # la tête reste toujours devant (comme le halo de Motisma)
                faces = coque_inversee(me['v']['POS'], faces)
            # le shader du jeu applique échelle + décalage à l'UV de la couleur ;
            # on le fait une fois ici, et le mode miroir du glTF fait le reste.
            # Le jeu choisit le jeu d'UV de la couleur (ColorMapUvIndex) : Éthernatos
            # Infinimax peint son corps avec le 2e (UV1) ; lire UV0 donnait des zones blanches.
            uv_c = 'UV%d' % mt['common_int'].get('ColorMapUvIndex', 0)
            uv_c = uv_c if uv_c in v else 'UV0'
            cle_base = None
            if mt['nom'] in couches_couleur:
                # la couleur vient de la 2e couche : ses coordonnées passent en premier
                if mt['common_sw'].get('LayerCalcMulti'):
                    cle_base = (uv_c,) + tuple(val.get(k, d) for k, d in (('ColorUVScaleU', 1), ('ColorUVScaleV', 1),
                                ('ColorBaseU', 0), ('ColorBaseV', 0), ('ColorUVTranslateU', 0), ('ColorUVTranslateV', 0)))
                uv_c = 'UV%d' % mt['common_int'].get('Layer1UvIdx', 0)
                uv_c = uv_c if uv_c in v else 'UV0'
                val = {k.replace('Layer1UV', 'ColorUV').replace('Layer1Base', 'ColorBase'): x for k, x in val.items()
                       if k.startswith(('Layer1UV', 'Layer1Base'))}
            cle = (uv_c,) + tuple(val.get(k, d) for k, d in (('ColorUVScaleU', 1), ('ColorUVScaleV', 1),
                        ('ColorBaseU', 0), ('ColorBaseV', 0), ('ColorUVTranslateU', 0), ('ColorUVTranslateV', 0)))
            for cle_ in (cle, cle_base):
                if cle_ is None or cle_ in uvs:
                    continue
                su, sv, bu, bv, tu, tv = cle_[1:]
                uv = v[cle_[0]][:, :2].astype(np.float64).copy()
                uv[:, 0] = uv[:, 0] * su + bu + tu
                uv[:, 1] = 1.0 - (uv[:, 1] * sv + bv + tv)  # origine en bas (jeu) -> en haut (glTF)
                uvs[cle_] = B.accesseur(uv.astype(np.float32), 'VEC2', 34962)
            att = dict(commun, TEXCOORD_0=uvs[cle])
            if cle_base is not None:
                att['TEXCOORD_2' if relief else 'TEXCOORD_1'] = uvs[cle_base]
            if relief:
                cle_n = ('nor', val.get('NormalMapUVScaleU', 1), val.get('NormalMapUVScaleV', 1))
                if cle_n not in uvs:
                    uv = v['UV0'][:, :2].astype(np.float64).copy()
                    uv[:, 0] *= cle_n[1]
                    uv[:, 1] = 1.0 - uv[:, 1] * cle_n[2]
                    uvs[cle_n] = B.accesseur(uv.astype(np.float32), 'VEC2', 34962)
                att['TEXCOORD_1'] = uvs[cle_n]
            mg = index_gltf[mat_i]
            if mt.get('masque_vue') is not None:
                # Blanc de l'œil de Paras et d'Aéromite : transparent là où il regarde la
                # caméra, ce qui laisse voir la boule noire du dessous. Le masque est projeté
                # selon la vue : la page le recalcule (extras « masque_vue ») ; ici, valeur
                # par sommet pour une vue de face, pour les visionneuses ordinaires.
                M_ = mt['masque_vue']
                q_ = np.clip(((nrm[:, :2] * 0.5 + 0.5) * (np.array(M_.shape[::-1]) - 1)), 0, np.array(M_.shape[::-1]) - 1).astype(int)
                a_ = np.where(nrm[:, 2] > 0, M_[M_.shape[0] - 1 - q_[:, 1], q_[:, 0]] / 255.0, 1.0)
                att = dict(att, COLOR_0=B.accesseur(np.c_[np.ones((len(a_), 3)), a_].astype(np.float32), 'VEC4', 34962))
            k_masque = (me.get('masques_flamme') or {}).get(mat_i)
            if k_masque is not None and 'uv0_masque' in me:
                mg, att = meches(me, v, mat_i, k_masque, faces, att, cle)
            if mt['nom'] in couleur_sommets and 'UV1' in v:
                l_ = couleur_sommets[mt['nom']]
                n_l = mod['textures'][l_['index']]
                n_l = n_l + suffixe_tex if (n_l + suffixe_tex) in textures else n_l
                L_ = np.asarray(textures[n_l].convert('RGB')).astype(np.float32) / 255
                x_ = lambda k, d=0: float(val.get('Layer1' + k, d) or d)
                u_ = v['UV1'][:, 0] * x_('UVScaleU', 1) + x_('BaseU') + x_('UVTranslateU')
                w_ = 1 - (v['UV1'][:, 1] * x_('UVScaleV', 1) + x_('BaseV') + x_('UVTranslateV'))
                pli = lambda a, m_: np.where(np.mod(a, 2) > 1, 2 - np.mod(a, 2), np.mod(a, 2)) if m_ == 2 else np.clip(a, 0, 1) if m_ == 1 else np.mod(a, 1)
                c_ = L_[np.minimum((pli(w_, l_['wrap'][1]) * L_.shape[0]).astype(int), L_.shape[0] - 1),
                        np.minimum((pli(u_, l_['wrap'][0]) * L_.shape[1]).astype(int), L_.shape[1] - 1)]
                att = dict(att, COLOR_0=B.accesseur(np.c_[c_ ** 2.2, np.ones(len(c_))].astype(np.float32), 'VEC4', 34962))
            if mt['nom'] in calques_lumiere:
                # coordonnées du masque de lumière : UV brut (n° choisi par le jeu).
                # Couleur peinte sur le 2e jeu d'UV (Éthernatos Infinimax) : la
                # couche de lumière suit la couleur, pas le masque. Avant
                # (23/12/2026), lue sur le 1er : le rectangle lavande de la
                # texture de lave couvrait le long bras (bande blanche) au lieu
                # de ne faire que de fines bagues claires.
                uv_m = 'UV%d' % (1 if mt['common_int'].get('ColorMapUvIndex', 0) == 1
                                 else mt['switch'].get('SwitchEmissionMaskTexUV', 0))
                if mt['nom'] in annot.get('lumiere_sur_la_couche', []):
                    # Pyrobut Gigamax : le visage de la boule (la couche) se lit sur le 1er jeu, les flammes sur le 2e
                    uv_m = 'UV%d' % mt['common_int'].get('Layer1UvIdx', 0)
                uv_m = uv_m if uv_m in v else 'UV0'
                cle_m = ('masque', uv_m)
                if cle_m not in uvs:
                    uv = v[uv_m][:, :2].astype(np.float64).copy()
                    uv[:, 1] = 1.0 - uv[:, 1]
                    uvs[cle_m] = B.accesseur(uv.astype(np.float32), 'VEC2', 34962)
                if mt['nom'] in lumiere_uv1 and 'UV1' in v:
                    cle_m = ('ly', 'UV1') + tuple(val.get(k, d) for k, d in (('Layer1UVScaleU', 1), ('Layer1UVScaleV', 1),
                             ('Layer1BaseU', 0), ('Layer1BaseV', 0), ('Layer1UVTranslateU', 0), ('Layer1UVTranslateV', 0)))
                    if cle_m not in uvs:
                        su, sv, bu, bv, tu, tv = cle_m[2:]
                        uv = v['UV1'][:, :2].astype(np.float64).copy()
                        uv[:, 0] = (uv[:, 0] + tu) * su + bu   # le jeu décale avant de répéter
                        uv[:, 1] = 1.0 - ((uv[:, 1] + tv) * sv + bv)
                        uvs[cle_m] = B.accesseur(uv.astype(np.float32), 'VEC2', 34962)
                att = dict(att, **{'TEXCOORD_2' if relief else 'TEXCOORD_1': uvs[cle_m]})
            if mg in iris_mat:
                uv_l = 'UV%d' % mt['common_int'].get('Layer1UvIdx', 0)
                uv_l = uv_l if uv_l in v else 'UV0'
                cle_l = ('ly', uv_l) + tuple(val.get(k, d) for k, d in (('Layer1UVScaleU', 1), ('Layer1UVScaleV', 1),
                        ('Layer1BaseU', 0), ('Layer1BaseV', 0), ('Layer1UVTranslateU', 0), ('Layer1UVTranslateV', 0)))
                if cle_l not in uvs:
                    su, sv, bu, bv, tu, tv = cle_l[2:]
                    uv = v[uv_l][:, :2].astype(np.float64).copy()
                    uv[:, 0] = (uv[:, 0] + tu) * su + bu   # le jeu décale avant de répéter
                    uv[:, 1] = 1.0 - ((uv[:, 1] + tv) * sv + bv)
                    uvs[cle_l] = B.accesseur(uv.astype(np.float32), 'VEC2', 34962)
                p_l = {'attributes': dict(commun, TEXCOORD_0=uvs[cle_l]), 'material': iris_mat[mg],
                       'indices': B.accesseur(faces.astype(np.uint16), 'SCALAR', 34963)}
                if mg not in calque_dessus:
                    prims.append(p_l)
            prims.append({'attributes': att, 'material': mg,
                          'indices': B.accesseur(faces.astype(np.uint16), 'SCALAR', 34963)})
            if mg in iris_mat and mg in calque_dessus:
                prims.append(p_l)
        if not prims:
            continue
        og = me.get('os_groupe', 0)
        # les modèles 3DS nomment eux-mêmes leurs morceaux (la visibilité s'y réfère)
        nom_g = me.get('nom') or (os_[og]['nom'] if 0 <= og < n_os else 'mesh%d' % mi_)
        mesh_ = {'name': nom_g, 'primitives': prims}
        if nom_g in annot.get('caches_au_repos', []):
            # pour notre moteur : quand ce morceau doit apparaître
            mesh_['extras'] = {'cache_au_repos': True,
                               'apparait_pendant': annot.get('apparaissent_pendant', {}).get(nom_g, []),
                               'note': annot.get('note', '')}
        if nom_g in escamotables:
            # Cacher un morceau : le glTF n'a pas de « visible » animable, mais
            # toutes les visionneuses savent animer une « morph target ». On en
            # ajoute une qui ramasse le morceau en un point (poids 1 = caché).
            # Ça marche partout, y compris dans gltf-viewer.
            # Chaque sommet va sur la position de repos de son os principal :
            # après le squelette, il reste collé à son os et le morceau se
            # réduit à presque rien même quand les os bougent beaucoup. Avant,
            # tout allait sur un seul point de la pose de repos, que le
            # squelette étirait ensuite (ruban le long de la queue enroulée de
            # Lézargus pendant l'attente, nageoires censées être rentrées).
            if skin is not None and 'JOINTS' in v and 'WEIGHTS' in v:
                jj = np.clip(v['JOINTS'].astype(np.int64), 0, len(os_skin) - 1)
                dom = jj[np.arange(len(jj)), v['WEIGHTS'].astype(np.float32).argmax(1)]
                origines = np.array([monde[os_skin[k]][:3, 3] for k in range(len(os_skin))], np.float32)
                delta = (origines[dom] - pos).astype(np.float32)
            else:
                delta = (pos.mean(0, keepdims=True) - pos).astype(np.float32)
            acc_d = B.accesseur(delta, 'VEC3', minmax=True)
            for pr in prims:
                pr['targets'] = [{'POSITION': acc_d}]
            mesh_['weights'] = [1.0 if nom_g in caches_repos else 0.0]
        g['meshes'].append(mesh_)
        nd = {'name': nom_g, 'mesh': len(g['meshes']) - 1}
        if skin is not None: nd['skin'] = skin
        g['nodes'].append(nd); g['scenes'][0]['nodes'].append(len(g['nodes']) - 1)
        mesh_noeud[nom_g] = len(g['nodes']) - 1
    # --- animations : une par fichier .gfbanm, pistes par os (nom identique) ---
    noeud = {o['nom']: i for i, o in enumerate(os_)}
    anims = []
    attente_ = next((a_ for n_, a_ in animations if n_ == 'ba10_waitA01'), None)
    mod = dict(mod, decalages_exacts=annot.get('decalages_exacts', ()))
    for nom_anim, an in animations:
        if annot.get('os_comme_attente') and attente_ and nom_anim.startswith('sans_nom') and len(an['os']) > 10:
            # attaque signature filmée de près : le jeu n'y donne aucune consigne à ces os (griffes de
            # Solgaleo, repliées partout ailleurs) ; ils gardent leur état de l'attente
            plus = {n_: {k_: None if p_ is None else (p_[0][:1], p_[1][:1]) for k_, p_ in attente_['os'][n_].items()}
                    for n_ in annot['os_comme_attente'] if n_ in attente_['os']}
            an = dict(an, os=dict(an['os'], **plus))
        canaux, samplers, temps_cache = [], [], {}
        ips = float(an['ips'] or 30)
        for nom_os, pistes in an['os'].items():
            if nom_os not in noeud:
                continue
            for cle_p, chemin_p, typ in (('T', 'translation', 'VEC3'), ('R', 'rotation', 'VEC4'), ('S', 'scale', 'VEC3')):
                pv = pistes.get(cle_p)
                if pv is None or len(pv[0]) == 0:
                    continue
                images, vals = pv
                vals = vals.copy()
                if cle_p == 'S':
                    # Échelle 0 (morceau qui « disparaît », ex. Magearna qui se
                    # replie en Poké Ball) : on met un tout petit nombre à la
                    # place, sinon l'échelle inverse des os enfants « SSC »
                    # serait impossible (1/0) et les enfants censés rester
                    # visibles (oreilles de la Poké Ball) disparaîtraient aussi.
                    petit = np.abs(vals) < 1e-4
                    vals[petit] = np.where(vals[petit] < 0, -1e-4, 1e-4)
                if cle_p == 'R':
                    # même orientation qu'à l'image précédente (évite les sauts)
                    for k in range(1, len(vals)):
                        if np.dot(vals[k], vals[k - 1]) < 0:
                            vals[k] = -vals[k]
                    n_ = np.linalg.norm(vals, axis=1, keepdims=True); n_[n_ == 0] = 1
                    vals = vals / n_
                cle_t = images.tobytes()
                if cle_t not in temps_cache:
                    t = (images / ips).astype(np.float32).reshape(-1, 1)
                    temps_cache[cle_t] = B.accesseur(t, 'SCALAR', minmax=True)
                samplers.append({'input': temps_cache[cle_t], 'interpolation': 'LINEAR',
                                 'output': B.accesseur(vals.astype(np.float32), typ)})
                i_os = noeud[nom_os]
                cible = comp.get(i_os, i_os) if cle_p == 'T' else i_os
                canaux.append({'sampler': len(samplers) - 1, 'target': {'node': cible, 'path': chemin_p}})
                if cle_p == 'S':
                    # les enfants « SSC » annulent cette échelle
                    inv = np.where(vals == 0, 1, 1 / np.where(vals == 0, 1, vals)).astype(np.float32)
                    acc_inv = None
                    for e, ci in comp.items():
                        if os_[e]['parent'] == i_os:
                            if acc_inv is None:
                                samplers.append({'input': temps_cache[cle_t], 'interpolation': 'LINEAR',
                                                 'output': B.accesseur(inv, 'VEC3')})
                                acc_inv = len(samplers) - 1
                            canaux.append({'sampler': acc_inv, 'target': {'node': ci, 'path': 'scale'}})
        # expressions (yeux, bouche) : le jeu déplace la zone de texture
        # affichée. Le glTF de base ne sait pas l'animer ; on range le décalage
        # à appliquer (texture.offset) dans « extras », lu par la visionneuse.
        expr = _expressions(mod, an, ips, couches_couleur)
        for nom_m, (t0_, t1_) in (annot.get('cases_essai') or {}).items():
            # défilé de toutes les cases (dont une vide, rouge) au début des attaques signatures de Solgaleo
            # et de Lunala : une image chacune, sans rapport avec l'expression ; visage de repos à la place
            if expr and nom_anim.startswith('sans_nom') and nom_m in expr:
                e_ = expr[nom_m]
                for i_, t_ in enumerate(e_['t']):
                    if t0_ <= t_ <= t1_:
                        e_['du'][i_] = e_['dv'][i_] = 0.0
        for nom_m, pr_ in (annot.get('prolonge') or {}).items():
            # Pleine Lune de Lunala : le jeu coupe la caméra à 3,3 s et remet le halo à zéro ; vu d'un seul
            # tenant, il s'éteignait d'un coup. Il est gardé jusqu'à la fermeture du 3e œil, puis se referme.
            if expr and nom_anim.startswith('sans_nom') and nom_m in expr and expr[nom_m].get('su'):
                e_ = expr[nom_m]
                k_ = max(i_ for i_, t_ in enumerate(e_['t']) if t_ <= pr_['depuis'])
                r_ = {c_: e_[c_][:k_ + 1] for c_ in e_}
                r_['t'] = r_['t'] + [pr_['jusqua']]
                n_ = 10
                for c_ in ('du', 'dv', 'su', 'sv'):
                    plein, vide = e_[c_][k_], e_[c_][0]
                    r_[c_] = r_[c_] + [plein] + [round(plein + (vide - plein) * (i_ / n_) ** 2, 4) for i_ in range(1, n_ + 1)]
                r_['t'] += [round(pr_['jusqua'] + pr_['fermeture'] * i_ / n_, 4) for i_ in range(1, n_ + 1)]
                expr[nom_m] = r_
        if expr and an.get('permanente'):
            # défilement joué en continu (flammes 3DS) : à la racine du fichier, comme les
            # chimères (« textures_animees_permanentes »), même si l'animation n'a aucun os
            perm_ = g.setdefault('extras', {}).setdefault('textures_animees_permanentes', {})
            for nom_m, piste in expr.items():
                perm_.setdefault(nom_m, dict(piste, animation=nom_anim))
        # visibilité : poids de la morph target (1 caché, 0 visible), en
        # « STEP » (apparition franche). Sans piste dans le jeu = visible ; on
        # l'écrit quand même pour annuler l'état laissé par l'animation précédente.
        vis = {}
        # animation de visage seule (clignement, bouche : aucun os, aucune
        # visibilité à elle) : elle ne doit pas remettre à zéro les morceaux,
        # sinon, jouée avec l'animation du corps, elle annule ce que celle-ci montre
        visage_seul = not an.get('os') and not an.get('visibilite')
        for nom_g, ni in ({} if visage_seul else mesh_noeud).items():
            if nom_g not in escamotables:
                continue
            im, bits = an.get('visibilite', {}).get(nom_g, (np.array([0.0], np.float32), np.array([1])))
            t = (np.asarray(im, np.float32) / ips).reshape(-1, 1)
            samplers.append({'input': B.accesseur(t, 'SCALAR', minmax=True), 'interpolation': 'STEP',
                             'output': B.accesseur((1 - np.asarray(bits)).astype(np.float32).reshape(-1, 1), 'SCALAR')})
            canaux.append({'sampler': len(samplers) - 1, 'target': {'node': ni, 'path': 'weights'}})
        if canaux:
            a_ = {'name': nom_anim, 'channels': canaux, 'samplers': samplers}
            ex = {}
            if expr:
                ex['expressions'] = expr
            # défilement de la couche de lumière (flammes de la boule de Pyrobut Gigamax)
            expr_l = _expressions(mod, an, ips, couches_defilent, True)
            for nom_m, piste in expr_l.items():
                # l'image de lumière couvre déjà toutes les répétitions de la couche : le décalage se compte dans cette
                # image (iris de Scolocendre Gigamax, couche répétée 4 fois : le losange sortait de l'œil)
                if nom_m not in lumiere_uv1 and 'su' not in piste:
                    v_ = next((m_['val'] for m_ in mod['materiaux'] if m_['nom'] == nom_m), None) or {}
                    for axe_, k_ in (('du', 'Layer1UVScaleU'), ('dv', 'Layer1UVScaleV')):
                        piste[axe_] = [round(x_ / (float(v_.get(k_, 1) or 1)), 4) for x_ in piste[axe_]]
                ex.setdefault('expressions', {})[nom_m + '#lumiere'] = piste
            # Lumière des matériaux au fil de l'animation (EmissionMaskVal) :
            # Xerneas allume ses bois crème en combat (mode déchaîné), Necrozma
            # ses parties lumineuses pendant ses attaques. Le glTF ne sait pas
            # animer l'émission : on range la courbe dans « extras », lue par
            # la visionneuse (0 = éteinte, 1 = pleine lumière).
            lum = {}
            lueurs_opacite = {m_['name'] for m_ in g['materials'] if 'opacite_au_repos' in m_.get('extras', {})
                              and m_['extras'].get('melange') == 'additif'}
            for nom_m, pistes_m in (an.get('materiaux') or {}).items():
                pm = pistes_m.get('EmissionMaskVal')
                # calque additif dosé par son opacité (voir « opacites » plus bas) : pas deux fois
                if nom_m in opaques_mobiles and nom_m in lueurs_opacite:
                    continue
                try:
                    im_m, vals_m = np.asarray(pm[0], np.float64), np.asarray(pm[1], np.float64)
                except Exception:
                    continue
                if not len(vals_m):
                    continue
                if len(im_m) != len(vals_m):
                    im_m = np.arange(len(vals_m), dtype=np.float64)
                lum[nom_m] = {'t': [round(float(x) / ips, 4) for x in im_m], 'v': [round(float(x), 4) for x in vals_m]}
            if lum:
                ex['lumieres'] = lum
            # opacité des calques qui apparaissent et disparaissent
            opa = {}
            for nom_m in opaques_mobiles:
                try:
                    im_m, vals_m = [np.asarray(x_, np.float64).ravel() for x_ in an['materiaux'][nom_m]['ConstantAlpha'][:2]]
                except Exception:
                    continue
                if not len(vals_m):
                    continue
                if len(im_m) != len(vals_m):
                    im_m = np.arange(len(vals_m), dtype=np.float64)
                opa[nom_m] = {'t': [round(float(x) / ips, 4) for x in im_m], 'v': [round(float(x), 4) for x in vals_m]}
            if opa:
                ex['opacites'] = opa
            # mélange calque / base (Layer1OverLerpValue) quand il bouge
            mel = {}
            for nom_m, pistes_m in (an.get('materiaux') or {}).items():
                try:
                    im_m = np.asarray(pistes_m['Layer1OverLerpValue'][0], np.float64)
                    vals_m = np.asarray(pistes_m['Layer1OverLerpValue'][1], np.float64)
                except Exception:
                    continue
                if not len(vals_m) or vals_m.max() - vals_m.min() < 1e-3:
                    continue
                if len(im_m) != len(vals_m):
                    im_m = np.arange(len(vals_m), dtype=np.float64)
                mel[nom_m] = {'t': [round(float(x) / ips, 4) for x in im_m], 'v': [round(float(x), 4) for x in vals_m]}
            if mel:
                ex['melange_calques'] = mel
            if ex:
                a_['extras'] = ex
            anims.append(a_)
    if anims:
        g['animations'] = anims
    if mod.get('volutes'):
        boucle = _boucle_volutes(mod, mesh_noeud)
        if boucle:
            g.setdefault('extras', {})['boucle_volutes'] = boucle

    # --- assemblage du .glb ---
    g.update(buffers=[], bufferViews=B.vues, accessors=B.acc)
    for k in ('textures', 'images', 'samplers'):
        if not g[k]: del g[k]
    glb.ecrire(chemin, g, B.buf.getvalue())
