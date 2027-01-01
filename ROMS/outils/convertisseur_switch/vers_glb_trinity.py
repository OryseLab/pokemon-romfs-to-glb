# Écriture .glb pour les modèles Trinity (Écarlate/Violet, Légendes Z-A).
# Même principe que vers_glb.py (Épée) : squelette, peau, textures.
import eclairages
import pickle
import os
import sys
import numpy as np
from PIL import Image, ImageDraw
from vers_glb import _Bin, _quat_euler, _mat, coque_inversee
import glb  # noqa: E402

# répétition Trinity -> glTF (0 répéter, 1 bloquer, 6/7 miroir)
# 1 = REPETER (cristaux des Mega, repetes 8 fois ; yeux de Ho-Oh), et non « bord etire » ; 6 = miroir
WRAP = {0: 10497, 1: 10497, 6: 33648, 7: 33648}

def _json_sur(x):
    """Valeurs numpy / tuples -> types JSON simples (pour les « extras »)."""
    if isinstance(x, dict):
        return {str(k): _json_sur(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_json_sur(v) for v in x]
    if isinstance(x, np.generic):
        return x.item()
    if isinstance(x, float) and x != x:
        return None
    return x

def _vague(mt):
    """Flammes de Méga-Rayquaza : la découpe est dans l'alpha de la couleur (bord dentelé qui défile),
    et l'« OpacityMap » n'est PAS une opacité : c'est le masque du 5e calque de couleur (vague orange,
    lue sur UV1 x UVScaleOffset5, qui défile aussi). Prise pour une opacité, elle remplaçait les dents
    par de grosses plaques unies."""
    return _decoupe(mt) and bool(mt['f4'].get('BaseColorLayer5')) and bool(mt['f4'].get('UVScaleOffset5')) \
        and 'BaseColorMap' in mt['textures']

def _planche(pistes, ips, mt):
    """Planche d'images (Méga-Heatran : 4 x 4 images de lave) : la boucle du jeu avance d'une case en U à chaque image et
    d'une case en V à chaque ligne. Ordre vérifié sur l'image : de gauche à droite puis de haut en bas (deux images
    voisines s'y ressemblent le plus) ; le jeu lit donc à « U - décalage »."""
    gu, gv = (int(mt['f'].get('InsideEmissionParallaxIntensityMapLattice' + c, 1) or 1) for c in 'UV')
    v = pistes[3]
    if gu * gv < 4 or len(v) < 3:
        return None
    if any(abs(x[1] * gv - round(x[1] * gv)) > 0.02 for x in v):
        return None  # défilement continu, pas une planche
    fin = next((x[0] for x in v[1:] if abs(x[1]) < 1e-3), v[-1][0])
    return {'cases': [gu, gv], 'duree': round((fin - v[0][0]) / ips, 4)}

def _piste_decalage(pistes, ips):
    """Décalage d'une texture au fil de la boucle : {t, du, dv} (sens de l'image : U soustrait, V ajouté), sans les clés
    inutiles. None s'il ne bouge pas."""
    u, v = pistes[2], pistes[3]
    if max(np.ptp([x[1] for x in q]) if len(q) else 0 for q in (u, v)) < 0.05:
        return None
    t = sorted({x[0] for x in u} | {x[0] for x in v})
    lit = lambda q: np.interp(t, [x[0] for x in q], [x[1] for x in q])
    du, dv = -lit(u), lit(v)
    garde = [0]
    for i in range(1, len(t) - 1):           # une clé sur la ligne entre ses voisines ne sert à rien
        a = garde[-1]
        k = (t[i] - t[a]) / (t[i + 1] - t[a])
        if max(abs(x[a] + (x[i + 1] - x[a]) * k - x[i]) for x in (du, dv)) > 2e-3:
            garde.append(i)
    garde.append(len(t) - 1)
    return {'t': [round(t[i] / ips, 4) for i in garde], 'du': [round(float(du[i]), 4) for i in garde], 'dv': [round(float(dv[i]), 4) for i in garde]}

def _bandes(mt, images):
    """Grotadmorv d'Alola : (couleur sans les calques 1 à 4, bandes de couleur, lumière des bandes). Le masque des calques se
    lit sur le 2e jeu de coordonnées et glisse ; le 5e calque (traits bleus, « OpacityMap1 ») reste sur la peau. Avant :
    bandes lues avec les coordonnées de la peau (taches au hasard), immobiles, et pas de traits bleus."""
    lym = images[mt['textures']['LayerMaskMap']['fichier']].convert('RGBA')
    m = np.stack([np.asarray(c) for c in lym.split()], -1).astype(np.float32) / 255
    c, e = np.ones(m.shape[:2] + (3,), np.float32), np.zeros(m.shape[:2] + (3,), np.float32)
    for k in range(4):
        w = np.clip(m[..., k] * mt['f'].get('LayerMaskScale%d' % (k + 1), 1.0), 0, 1)[..., None]
        ck, ek = mt['f4'].get('BaseColorLayer%d' % (k + 1)), mt['f4'].get('EmissionColorLayer%d' % (k + 1))
        if ck is not None:
            c = c * (1 - w) + np.array(ck[:3], np.float32) * w
        if ek is not None:
            e = e * (1 - w) + np.array(ek[:3], np.float32) * float(mt['f'].get('EmissionIntensityLayer%d' % (k + 1), 0) or 0) * w
    im = lambda x: Image.fromarray((np.clip(x, 0, 1) ** (1 / 2.2) * 255).astype(np.uint8), 'RGB')
    return im(c), (im(e) if e.max() > 1e-3 else None)

def _tours(pistes, ips):
    """Défilement continu d'une matière : tours par seconde (U, V de l'image). Les retours à zéro de la
    boucle ne comptent pas. Comme pour les yeux d'Épée, le jeu lit la texture à « V - décalage » : dans
    l'image (V compté depuis le haut) le décalage s'ajoute, sans changer de signe. Avec le signe inverse,
    les flammes de Méga-Rayquaza couraient de l'arrière vers l'avant."""
    out = []
    for x_ in pistes[2:4]:
        t = sum(b[1] - a[1] for a, b in zip(x_, x_[1:]) if abs(b[1] - a[1]) < 0.5)
        d = (x_[-1][0] - x_[0][0]) / ips if len(x_) > 1 else 0
        out.append(round(t) / d if d and abs(t) > 0.4 else 0.0)
    return [round(out[0], 5), round(out[1], 5)]

def _decoupe(mt):
    """Matériau découpé par une texture d'opacité (flammes de Méga-Rayquaza...)."""
    return 'OpacityMap' in mt['textures'] and mt['options'].get('EnableAlphaTest') == 'True'

def _avec_opacite(mt, img, images):
    # le canal rouge de l'« OpacityMap » devient la transparence de l'image
    op = images.get(mt['textures']['OpacityMap'].get('fichier'))
    if op is None:
        return img
    taille = (max(img.size[0], op.size[0]), max(img.size[1], op.size[1]))
    img = img.convert('RGBA').resize(taille, Image.BILINEAR)
    a = op.convert('RGBA').split()[0].resize(taille, Image.BILINEAR)
    op1 = images.get(mt['textures'].get('OpacityMap1', {}).get('fichier'))
    if op1 is not None and mt['options'].get('EnableOpacityMap1') == 'True':
        # 2e masque (yeux LED des Pokémon du Futur : ovales des pupilles),
        # mêmes UV que le 1er
        a_ = np.asarray(a).astype(np.float32) / 255
        # Le 2e masque a ses propres coordonnées : UV × UVScaleOffset1. Roue-de-Fer
        # (yeux en 2×4 cases animées) : ×2 et ×4, ses pupilles tombaient à
        # côté quand on le lisait avec les coordonnées du 1er masque.
        so1 = mt['f4'].get('UVScaleOffset1') or (1, 1, 0, 0)
        r1 = np.asarray(op1.convert('RGBA').split()[0]).astype(np.float32) / 255
        hh, ww = a_.shape
        u = (np.arange(ww) + 0.5) / ww
        vg = 1 - (np.arange(hh) + 0.5) / hh  # V du jeu (origine en bas)
        u1 = (u * so1[0] + so1[2]) % 1.0
        v1 = (vg * so1[1] + so1[3]) % 1.0
        cx = np.minimum((u1 * r1.shape[1]).astype(int), r1.shape[1] - 1)
        cy = np.minimum(((1 - v1) * r1.shape[0]).astype(int), r1.shape[0] - 1)
        p_ = r1[cy][:, cx].copy()
        for c_ in mt.get('sans_pupille', ()):      # œil fermé ou plissé : le jeu retire la pupille (LayerMaskScale1 = 0)
            lg, ht, l_, k_ = ww // 2, hh // 4, c_ // 2, c_ % 2
            p_[l_ * ht:(l_ + 1) * ht, k_ * lg:(k_ + 1) * lg] = 0
        # la pupille est un trou noir dans l'anneau de points (vérifié sur les
        # images officielles de Hotte-de-Fer)
        a_ = a_ * (1 - p_)
        a = Image.fromarray((a_ * 255).astype(np.uint8), 'L')
    img.putalpha(a)
    return img

def _reflet(mt, images, taille):
    """Reflet blanc des yeux d'Écarlate/Violet : le jeu le calcule avec la lumière sur le bombé
    de la pupille (« NormalMap1 », eye2_nrm) ; taille = « RoughnessHighlight ». Image fixe : le
    point du bombé tourné vers une lumière placée un peu au-dessus. Avant, le canal A du masque
    servait de reflet : yeux blancs (Flotte-Mèche) ou sans aucun éclat (Pohm, Axoloto)."""
    f = mt['f']
    rh = float(f.get('RoughnessHighlight', 0) or 0)
    nm = images.get(mt['textures'].get('NormalMap1', {}).get('fichier'))
    if nm is None or mt['options'].get('EnableHighlight') != 'True' or rh < 0.2 or not float(f.get('EmissionIntensityLayer5', 1) or 0) > 0:
        return None
    # Olivado : pupille blanche déjà peinte et lumineuse (calque 2), reflet réglé tout à fait mat (1) : le jeu n'en
    # montre aucun. Avant, un grand halo gris couvrait l'œil.
    if rh > 0.99 and any(min((mt['f4'].get('BaseColorLayer%d' % k) or (0,))[:3]) > 0.5 and (f.get('EmissionIntensityLayer%d' % k) or 0) >= 1
                         for k in (2, 3, 4)):
        return None
    n = np.asarray(nm.convert('RGB')).astype(np.float32) / 127.5 - 1
    x, y = n[..., 0], n[..., 1]
    # le vide = le plat qui touche le bord de l'image. Avant (31/12/2026), le milieu du bombé, plat lui
    # aussi, était pris pour du vide : un petit carré découpé dans le reflet (Pohm, Pohmotte).
    p_ = Image.fromarray((((np.abs(x) < 0.02) & (np.abs(y) < 0.02)) * 255).astype(np.uint8), 'L').copy()
    for c_ in ((0, 0), (p_.width - 1, 0), (0, p_.height - 1), (p_.width - 1, p_.height - 1)):
        if p_.getpixel(c_) == 255:
            ImageDraw.floodfill(p_, c_, 128)
    plat = np.asarray(p_) == 128
    if (~plat).mean() < 0.002:
        return None
    haut = float(np.percentile(y[~plat], 98))
    if haut < 0.05:
        return None
    # bombé lissé (l'image compressée donnait un bord en escalier), son contour mis de côté
    def flou(q, r=max(1, p_.width // 64)):
        for _ in range(2):
            for axe in (0, 1):
                q = sum(np.roll(q, k, axe) for k in range(-r, r + 1)) / (2 * r + 1)
        return q.astype(np.float32)
    plein = (~plat).astype(np.float32)
    poids = np.maximum(flou(plein), 1e-3)
    x, y = flou(x * plein) / poids, flou(y * plein) / poids
    z = np.sqrt(np.clip(1 - x * x - y * y, 0, 1))
    H = np.array([0, 0.4 * haut, 1.0]); H /= np.linalg.norm(H)
    d = np.arccos(np.clip(x * H[0] + y * H[1] + z * H[2], -1, 1))
    d[poids < 0.97] = 9
    rayon = 0.55 * rh * min(1.0, haut / 0.7)
    r_ = np.clip((rayon - d) / (0.25 * rayon) + 0.5, 0, 1).astype(np.float32)
    return np.asarray(Image.fromarray(r_, 'F').resize(taille, Image.BOX if taille[0] < nm.width else Image.BILINEAR))

def _sixieme_calque(mt, images, taille):
    """Masque du 6e calque de couleur (« OpacityMap1 » + BaseColorLayer5), pour les matières où il est fixe et
    posé sur les mêmes coordonnées que la couleur (annotation « sixieme_calque ») : blanc au milieu de la
    bouche de Zygarde Parfait, hexagone bleu de sa cape, bout de langue du Zygarde 10 %."""
    im = images.get(mt['textures'].get('OpacityMap1', {}).get('fichier')) if mt.get('sixieme_calque') else None
    if im is None:
        return None
    m_ = np.asarray(im.convert('RGBA').split()[0].resize(taille, Image.BILINEAR)).astype(np.float32) / 255
    return np.clip(m_ * float(mt['f'].get('LayerMaskScale5', 1.0)), 0, 1)[..., None]

def _une_fois(calcul):
    """Le normal et le chromatique ont beaucoup de matières en commun : même matière, mêmes images -> même résultat."""
    faits = {}

    def appel(mt, images):
        vues = [images.get(t['fichier']) for t in mt['textures'].values()]
        cle = pickle.dumps(mt) + repr([id(x) for x in vues]).encode()
        if cle not in faits:
            if len(faits) > 60:
                faits.clear()
            faits[cle] = (calcul(mt, images), vues)     # « vues » gardées : leur id ne peut pas resservir
        r = faits[cle][0]
        return None if r is None else r.copy()
    return appel


@_une_fois
def couleur_base(mt, images):
    """Image de couleur finale d'un matériau : texture « alb » multipliée par
    les couleurs de calques (LayerMaskMap : un masque par canal R,G,B,A)."""
    tx = mt['textures']
    alb = images.get(tx.get('BaseColorMap', {}).get('fichier'))
    lym = images.get(tx.get('LayerMaskMap', {}).get('fichier'))
    if alb is None:
        c = mt['f4'].get('BaseColor') or mt['f4'].get('BaseColorLayer1') or (0.8, 0.8, 0.8, 1)
        alb = Image.new('RGBA', (4, 4), tuple(int(max(0, min(1, x)) ** (1 / 2.2) * 255) for x in c[:3]) + (255,))
    # Texture à UN canal (masques « white_msk »... en BC4) : le décodeur la
    # rend en (R, 0, 0). Comme couleur de base, c'est un gris : on recopie R.
    # Sans ça, les yeux de Méga-Heatran (white_msk x calques orange)
    # sortaient rouge vif.
    a_ = np.asarray(alb.convert('RGBA'))
    if str(tx.get('BaseColorMap', {}).get('fichier', '')).endswith('_msk.bntx') \
            and a_[..., 0].any() and not a_[..., 1].any() and not a_[..., 2].any():
        r_ = alb.convert('RGBA').split()
        alb = Image.merge('RGBA', (r_[0], r_[0], r_[0], r_[3]))
    if lym is None:
        if any('FresnelEffect' in s_ for s_ in mt['shader']) and not mt.get('cristal_reflets'):
            # Cristaux de Méga-Diancie, glace de Méga-Crabominable : texture
            # teintée par BaseColorLayer1 (dosée par LayerMaskScale1). Le reflet
            # selon l'angle de vue (BaseColorMap1) est fait par la visionneuse.
            c1 = mt['f4'].get('BaseColorLayer1')
            if c1 is not None:
                k_ = float(mt['f'].get('LayerMaskScale1', 1.0) or 0)
                te = np.array([1 + (x - 1) * k_ for x in c1[:3]], np.float32)
                a2 = np.asarray(alb.convert('RGBA')).astype(np.float32) / 255
                a2[..., :3] = np.clip((a2[..., :3] ** 2.2) * te, 0, 1) ** (1 / 2.2)
                alb = Image.fromarray((a2 * 255).astype(np.uint8), 'RGBA')
        return _base_vers_lumiere(mt, images, alb)
    # on travaille à la plus grande des deux tailles (le masque peut être plus
    # fin que la texture : joues de Pikachu dans Z-A)
    taille = (max(alb.size[0], lym.size[0]), max(alb.size[1], lym.size[1]))
    # Le jeu colorie à l'écran : ses contours restent nets de près (cœurs d'Amovénus). Une petite image se
    # voyait en escaliers : on colorie en plus grand quand le masque a un dessin (jamais au-delà de 1024).
    if any(e_[0] != e_[1] for e_ in lym.convert('RGBA').getextrema()):
        while max(taille) <= 512:
            taille = (taille[0] * 2, taille[1] * 2)
    a = np.asarray(alb.convert('RGBA').resize(taille, Image.BILINEAR)).astype(np.float32) / 255
    # canal par canal : redimensionner une image RGBA mettrait à zéro les
    # couleurs là où l'alpha vaut 0 (or chaque canal est un masque séparé)
    canaux = lym.convert('RGBA').split()
    m = np.stack([np.asarray(c.resize(taille, Image.BILINEAR)) for c in canaux], -1).astype(np.float32) / 255
    lin = a[..., :3] ** 2.2
    # couleur des calques : on part de blanc et chaque calque remplace la
    # couleur là où son masque est actif ; le résultat multiplie la texture
    c = np.ones_like(lin)
    poids = []
    oeil = any('Eye' in x for x in mt['shader'])
    for k in range(4):
        ck = mt['f4'].get('BaseColorLayer%d' % (k + 1))
        if ck is None:
            continue
        if oeil and k == 3 and 'EmissionColorLayer5' in mt['f4'] and 'HighlightMaskMap' not in tx:
            # yeux d'Écarlate/Violet : le canal A est un vrai calque de couleur (collier de
            # Flotte-Mèche, pupilles fendues...). Il ne sert au reflet que sans couleur n° 4.
            if 'BaseColorLayer4' not in mt['f4']:
                continue
        s_ = mt['f'].get('LayerMaskScale%d' % (k + 1), 1.0)
        w = np.clip(m[..., k] * s_, 0, 1)[..., None]
        c = c * (1 - w) + np.array(ck[:3], np.float32) * w
        poids.append((w, np.array(ck[:3], np.float32)))
    # Au bord de deux calques (moitié-moitié), poser les couleurs l'une après l'autre laissait un quart de
    # blanc : liseré clair autour des dessins (cœurs d'Amovénus, tête de Dogrino). Il ne reste de blanc que là où les
    # masques ne couvrent pas ; le surplus revient aux couleurs présentes. Un calque seul ne change pas.
    if len(poids) > 1:
        som = sum(w for w, _k in poids)
        reste = np.prod([1 - w for w, _k in poids], axis=0) - np.clip(1 - som, 0, 1)
        c = c + reste * (sum(w * k_ for w, k_ in poids) / np.maximum(som, 1e-3) - 1)
    w5 = _sixieme_calque(mt, images, taille)
    if w5 is not None:
        c = c * (1 - w5) + np.array(mt['f4']['BaseColorLayer5'][:3], np.float32) * w5
    if mt.get('masques_complementaires'):
        # Méga-Rayquaza : les masques des calques se complètent (somme = 1), chaque couleur compte pour
        # sa part. L'un après l'autre, un reste de blanc rosissait l'orange des flammes (mesuré sur HOME)
        # et bordait d'un liseré clair les motifs noirs du cou.
        ks = [k for k in range(4) if mt['f4'].get('BaseColorLayer%d' % (k + 1))]
        w = np.stack([np.clip(m[..., k] * mt['f'].get('LayerMaskScale%d' % (k + 1), 1.0), 0, 1) for k in ks], -1)
        som = w.sum(-1, keepdims=True)
        w = w / np.maximum(som, 0.05)
        c = sum(np.array(mt['f4']['BaseColorLayer%d' % (k + 1)][:3], np.float32) * w[..., i:i + 1] for i, k in enumerate(ks))
        c = np.where(som < 0.05, 1.0, c)
        if mt['masques_complementaires'] == 'corps':
            # corps : les masques se recouvrent (bordures jaunes sur le vert) ; calques l'un sur l'autre
            # comme d'habitude, mais en partant de ce mélange au lieu du blanc (plus de liseré)
            for i, k in enumerate(ks):
                w_ = np.clip(m[..., k] * mt['f'].get('LayerMaskScale%d' % (k + 1), 1.0), 0, 1)[..., None]
                c = c * (1 - w_) + np.array(mt['f4']['BaseColorLayer%d' % (k + 1)][:3], np.float32) * w_
    lin = lin * c
    # Reflet blanc des yeux (pupille brillante) : calque 5 du jeu, lumineux.
    # Violet : son masque est le canal A du LayerMaskMap ; Z-A : la texture
    # « HighlightMaskMap » (canal R). Sans lui, les yeux paraissent tout noirs.
    c5 = mt['f4'].get('EmissionColorLayer5')
    if c5 is not None:
        hl = None
        if 'HighlightMaskMap' in tx and images.get(tx['HighlightMaskMap'].get('fichier')) is not None:
            hm = images[tx['HighlightMaskMap']['fichier']].convert('RGBA').split()[0]
            hl = np.asarray(hm.resize(taille, Image.BILINEAR)).astype(np.float32) / 255
        elif oeil and 'BaseColorLayer4' not in mt['f4']:
            hl = m[..., 3]
        elif oeil:
            hl = _reflet(mt, images, taille)
        if hl is not None:
            coul = np.clip(np.array(c5[:3], np.float32) * max(1.0, mt['f'].get('EmissionIntensityLayer5', 1.0)), 0, 1)
            lin = lin * (1 - hl[..., None]) + coul * hl[..., None]
    a[..., :3] = np.clip(lin, 0, 1) ** (1 / 2.2)
    return _base_vers_lumiere(mt, images, Image.fromarray((a * 255).astype(np.uint8), 'RGBA'))

@_une_fois
def _lumiere(mt, images):
    """Lumière propre d'un matériau, en couleurs linéaires (tableau H×W×3),
    ou None. Deux sources dans le jeu, qui s'additionnent :
    - les calques du LayerMaskMap : « EmissionColorLayerN × EmissionIntensityLayerN »
      là où le masque N est actif (flammes de Malvalame, écrans des Pokémon
      du Futur...) ;
    - une texture de lumière entière, « EmissionColorMap » × EmissionColor ×
      EmissionIntensity (rouge de Roue-de-Fer, qui sortait éteint).
    Yeux compris : faible d'habitude (éclat de l'iris, 0,2), forte chez les
    Pokémon robots (yeux LED : 1,5). Seul le canal A des yeux de Violet est
    sauté : il sert au reflet blanc, déjà fait dans couleur_base."""
    oeil = any('Eye' in s_ for s_ in mt['shader'])
    tx = mt['textures']
    e = None
    lym = images.get(tx.get('LayerMaskMap', {}).get('fichier'))
    if lym is not None:
        calques = []
        for k in range(4):
            if oeil and k == 3 and 'EmissionColorLayer5' in mt['f4'] and 'HighlightMaskMap' not in tx and 'BaseColorLayer4' not in mt['f4']:
                continue
            c = mt['f4'].get('EmissionColorLayer%d' % (k + 1))
            i = mt['f'].get('EmissionIntensityLayer%d' % (k + 1), 0) or 0
            if c is not None and i > 0 and max(c[:3]) > 0:
                calques.append((k, np.array(c[:3], np.float32) * i))
        if calques:
            canaux = lym.convert('RGBA').split()
            e = np.zeros(lym.size[::-1] + (3,), np.float32)
            for k, coul in calques:
                s_ = mt['f'].get('LayerMaskScale%d' % (k + 1), 1.0)
                w = np.clip(np.asarray(canaux[k]).astype(np.float32) / 255 * s_, 0, 1)[..., None]
                e = e * (1 - w) + w * coul if mt.get('lumieres_recouvertes') else e + w * coul
            w5 = _sixieme_calque(mt, images, lym.size)
            c5, i5 = mt['f4'].get('EmissionColorLayer5'), float(mt['f'].get('EmissionIntensityLayer5', 0) or 0)
            if w5 is not None and c5 is not None and i5 > 0:
                e = e * (1 - w5) + w5 * np.array(c5[:3], np.float32) * i5
    carte = images.get(tx.get('EmissionColorMap', {}).get('fichier'))
    if carte is not None and mt['options'].get('EnableEmissionColorMap') == 'True':
        c_ = np.array((mt['f4'].get('EmissionColor') or (1, 1, 1, 1))[:3], np.float32)
        i_ = float(mt['f'].get('EmissionIntensity', 1) or 0)
        lin = (np.asarray(carte.convert('RGB')).astype(np.float32) / 255) ** 2.2 * c_ * i_
        if e is None:
            e = lin
        else:
            e = e + _taille(lin, e.shape[1], e.shape[0])
    if e is None or e.max() <= 1e-3:
        return None
    return e

def _taille(t, w, h):
    """Redimensionne un tableau H×W(×c) au plus proche (masques, lumière)."""
    if t.shape[0] == h and t.shape[1] == w:
        return t
    ys = (np.arange(h) * t.shape[0] / h).astype(int)
    xs = (np.arange(w) * t.shape[1] / w).astype(int)
    return t[ys][:, xs]

def _points_etoiles(mt, images, maillages, nom, w, h):
    """Points blancs des Pokémon du Futur (shader « InsideEmissionParallax »),
    placés comme dans le jeu : la texture d'étoiles commune (pm_particle_msk)
    est lue avec le 2e jeu de coordonnées (UV1), pas avec celui de la couleur.
    On reporte chaque triangle de l'UV1 vers l'image de lumière (UV0). Avant,
    les étoiles étaient posées en grille dans l'UV0 et tombaient souvent hors
    des zones lumineuses (Paume-de-Fer, Garde-de-Fer, Chef-de-Fer...).
    Renvoie un tableau H×W (0..1) ou None."""
    if not any('InsideEmissionParallax' in s_ for s_ in mt['shader']):
        return None
    pt = images.get(mt['textures'].get('InsideEmissionParallaxIntensityMap', {}).get('fichier'))
    if pt is None:
        return None
    # en COULEUR (linéaire) : points blancs des Pokémon du Futur (inchangés),
    # lave orange et jaune de Méga-Heatran (avant : canal rouge seul, ajouté
    # en blanc -> taches rose pâle)
    P = (np.asarray(pt.convert('RGB')).astype(np.float32) / 255) ** 2.2
    ph, pw = P.shape[:2]
    so = mt['f4'].get('UVScaleOffset') or (1, 1, 0, 0)
    so1 = mt['f4'].get('UVScaleOffsetInsideEmissionParallaxIntensity') or (1, 1, 0, 0)
    sortie = np.zeros((h, w, 3), np.float32)
    for me in maillages:
        v = me['v']
        if 'UV1' not in v or 'UV' not in v:
            continue
        for nom_m, faces in me['polys']:
            if nom_m != nom or len(faces) == 0:
                continue
            f = np.asarray(faces).reshape(-1, 3)
            uv = v['UV'][:, :2].astype(np.float64) * np.array(so[:2]) + np.array(so[2:4])
            case = np.floor(uv[np.unique(f)].min(0) + 1e-4)  # même « case » que uv_pour
            rep = (mt['textures'].get('BaseColorMap') or {}).get('wrap', (0, 0))
            case = np.array([c - c % 2 if WRAP.get(r_) == 33648 else c for c, r_ in zip(case, rep)])
            uv = uv - case
            for k_, r_ in enumerate(rep):          # case retournée : même pixel que la visionneuse
                if WRAP.get(r_) == 33648 and uv[np.unique(f), k_].min() > 1 - 1e-4:
                    uv[:, k_] = 2 - uv[:, k_]
            px = np.stack([uv[:, 0] * w, (1 - uv[:, 1]) * h], 1)
            u1 = v['UV1'][:, :2].astype(np.float64) * np.array(so1[:2]) + np.array(so1[2:4])
            for t in f:
                A, B_, C = px[t]
                x0, x1 = int(max(0, np.floor(min(A[0], B_[0], C[0])))), int(min(w - 1, np.ceil(max(A[0], B_[0], C[0]))))
                y0, y1 = int(max(0, np.floor(min(A[1], B_[1], C[1])))), int(min(h - 1, np.ceil(max(A[1], B_[1], C[1]))))
                if x1 < x0 or y1 < y0:
                    continue
                xs, ys = np.meshgrid(np.arange(x0, x1 + 1) + 0.5, np.arange(y0, y1 + 1) + 0.5)
                d = (B_[1] - C[1]) * (A[0] - C[0]) + (C[0] - B_[0]) * (A[1] - C[1])
                if abs(d) < 1e-12:
                    continue
                l1 = ((B_[1] - C[1]) * (xs - C[0]) + (C[0] - B_[0]) * (ys - C[1])) / d
                l2 = ((C[1] - A[1]) * (xs - C[0]) + (A[0] - C[0]) * (ys - C[1])) / d
                l3 = 1 - l1 - l2
                dedans = (l1 >= -1e-3) & (l2 >= -1e-3) & (l3 >= -1e-3)
                if not dedans.any():
                    continue
                uu = l1 * u1[t[0], 0] + l2 * u1[t[1], 0] + l3 * u1[t[2], 0]
                vv = l1 * u1[t[0], 1] + l2 * u1[t[1], 1] + l3 * u1[t[2], 1]
                cx = ((uu % 1.0) * pw).astype(int) % pw
                cy = (((1 - vv) % 1.0) * ph).astype(int) % ph
                val = np.where(dedans[..., None], P[cy, cx], 0)
                blk = sortie[y0:y1 + 1, x0:x1 + 1]
                np.maximum(blk, val, out=blk)
    return sortie if sortie.max() > 0 else None

def couleur_emission(mt, images, lum=None, points=None):
    """Image (sRGB) de la lumière d'un matériau, avec ses points blancs
    éventuels, ou None. Les couleurs du jeu dépassent souvent 1 (bleu 10) :
    on les borne à 1, ce qui garde la teinte."""
    e = _lumiere(mt, images) if lum is None else lum
    if e is None:
        return None
    if points is not None:
        brille = (e.max(-1) > 0.05).astype(np.float32)
        e = e + points * (brille * float(mt['f'].get('InsideEmissionParallaxIntensity', 1) or 1))[..., None]
    e = np.clip(e, 0, 1) ** (1 / 2.2)
    return Image.fromarray((e * 255).astype(np.uint8), 'RGB')

def _base_vers_lumiere(mt, images, img):
    """Option « EnableLerpBaseColorEmission » : là où le matériau brille, le
    jeu REMPLACE la couleur de base par celle de la lumière (écrans de
    Têtes-de-Fer). Sans ça, la lumière bleue s'ajoutait à une base blanche :
    écran délavé, pas assez lumineux."""
    if mt['options'].get('EnableLerpBaseColorEmission') != 'True' or mt.get('lueur_en_combat'):
        return img
    e = _lumiere(mt, images)
    if e is None:
        return img
    a = np.asarray(img.convert('RGBA')).astype(np.float32) / 255
    h, w = a.shape[:2]
    e = _taille(e, w, h)
    poids = np.clip(e.max(-1), 0, 1)[..., None]
    if mt.get('lumieres_recouvertes'):       # Malvalame, Carmadura : sous une couche lumineuse, il ne reste rien de la couleur (ni éclairage en plus)
        lym = images[mt['textures']['LayerMaskMap']['fichier']].convert('RGBA').split()
        poids = np.zeros(e.shape[:2] + (1,), np.float32)
        for k, c_ in enumerate(lym, 1):
            if (mt['f'].get('EmissionIntensityLayer%d' % k) or 0) > 0:
                w_ = _taille(np.asarray(c_).astype(np.float32)[..., None] / 255, w, h) * (mt['f'].get('LayerMaskScale%d' % k, 1.0) or 0)
                poids = 1 - (1 - poids) * (1 - np.clip(w_ * mt['f']['EmissionIntensityLayer%d' % k], 0, 1))
    # écran à points (Têtes-de-Fer) : la lumière seule, comme sur le tour des yeux ; éclairée en plus, la face était plus claire
    coul = 0 if mt.get('ecran_a_points') or mt.get('lumieres_recouvertes') else np.clip(e, 0, 1) ** (1 / 2.2)
    a[..., :3] = a[..., :3] * (1 - poids) + coul * poids
    return Image.fromarray((a * 255).astype(np.uint8), 'RGBA')

def _tournee_dedans(pos, faces):
    P, F = np.asarray(pos, np.float64), np.asarray(faces).reshape(-1, 3)
    n_ = np.cross(P[F[:, 1]] - P[F[:, 0]], P[F[:, 2]] - P[F[:, 0]])
    c = P[np.unique(F)]
    m = P[F].mean(1) - (c.max(0) + c.min(0)) / 2
    return len(F) >= 12 and float(np.mean((n_ * m).sum(1) > 0)) < 0.15


def ecrire(os_, rig, maillages, mats, images, chemin, animations=()):
    """animations : [(nom, {'ips', 'os': {os: {'S','R','T'}}, 'visibilite': {maillage: (images, 0/1)}})]"""
    B = _Bin()
    g = {'asset': {'version': '2.0', 'generator': 'romfs-vers-glb trinity'},
         'scene': 0, 'scenes': [{'nodes': []}], 'nodes': [], 'meshes': [],
         'materials': [], 'textures': [], 'images': [], 'samplers': []}
    n = len(os_)
    # Comme dans Épée : les os déformants n'héritent pas de l'échelle du
    # parent (colonne écrasée à 80 % pendant l'attente de Pikachu...). Nœud
    # intermédiaire « _ssc » : translation de l'os + échelle inverse du parent.
    def parent_ok(i):
        p = os_[i]['parent']
        return 0 <= p < n and p != i
    comp = {}
    for o in os_:
        g['nodes'].append({'name': o['nom'], 'rotation': _quat_euler(*o['R']), 'scale': list(o['S'])})
    for i, o in enumerate(os_):
        if o.get('ssc') and parent_ok(i):
            sp = os_[o['parent']]['S']
            g['nodes'].append({'name': o['nom'] + '_ssc', 'translation': list(o['T']),
                               'scale': [1 / x if x else 1 for x in sp], 'children': [i]})
            comp[i] = len(g['nodes']) - 1
        else:
            g['nodes'][i]['translation'] = list(o['T'])
    for i, o in enumerate(os_):
        haut = comp.get(i, i)
        if parent_ok(i):
            g['nodes'][o['parent']].setdefault('children', []).append(haut)
        else:
            g['scenes'][0]['nodes'].append(haut)
    monde = [None] * n
    def w(i):
        if monde[i] is None:
            o = os_[i]
            M = _mat(o)
            if parent_ok(i):
                if i in comp:
                    sp = os_[o['parent']]['S']
                    C = np.diag([1 / x if x else 1 for x in sp] + [1])
                    L = M.copy(); L[:3, 3] = 0
                    T = np.eye(4); T[:3, 3] = o['T']
                    M = T @ C @ L
                monde[i] = w(o['parent']) @ M
            else:
                monde[i] = M
        return monde[i]
    joints = [rig[k] for k in sorted(rig)]
    pos_joint = {k: j for j, k in enumerate(sorted(rig))}
    if joints:                      # objet rigide (accessoire) : pas de peau
        ibm = np.stack([np.linalg.inv(w(i)).T for i in joints]).astype(np.float32).reshape(-1, 16)
        g['skins'] = [{'joints': joints, 'inverseBindMatrices': B.accesseur(ibm, 'MAT4')}]
    # réglages relevés à la main (annotations_affichage.json, comme pour Épée)
    annot = glb.annotations(os.path.basename(chemin)[:-4].replace('_rare', ''))
    if annot.get('montres_au_repos'):
        # flammes de Typhlosion de Hisui : toujours allumées (demande de l'utilisateur, et HOME)
        animations = [(n_, dict(an_, visibilite={k: v for k, v in (an_.get('visibilite') or {}).items()
                                                 if k not in annot['montres_au_repos']})) for n_, an_ in animations]
    coulees = {}
    for _n, an_ in animations:
        for nom_, pistes_ in (an_.get('materiaux') or {}).items():
            p_ = pistes_.get('UVScaleOffset5')
            if not p_ or nom_ in coulees:
                continue
            tours = [(x_[-1][1] - x_[0][1]) if len(x_) > 1 else 0.0 for x_ in p_[2:4]]
            if max(map(abs, tours)) > 0.4:
                duree = max(x_[-1][0] for x_ in p_[2:4] if len(x_) > 1) / float(an_.get('ips_cm') or 60)
                # un nombre entier de tours, en tours par seconde ; V lu à « V - décalage » : il s'ajoute (voir _tours)
                coulees[nom_] = {'vitesse': [round(round(tours[0]) / duree, 5), round(round(tours[1]) / duree, 5)]}
    # Boucle permanente du jeu (« loop01 ») : planche de lave, flammes qui défilent, bandes de couleur
    planches, feux, bandes = {}, {}, {}
    for _n, an_ in animations:
        ips_ = float(an_.get('ips_cm') or 60)
        for nom_, pi_ in (an_.get('materiaux') or {}).items():
            if nom_ not in mats:
                continue
            x_ = pi_.get('UVScaleOffsetInsideEmissionParallaxIntensity')
            if x_ and nom_ not in planches:
                pl_ = _planche(x_, ips_, mats[nom_])
                if pl_:
                    planches[nom_] = pl_
            if nom_ not in feux and not os.path.basename(chemin).startswith('pm1015_') and (any('Unlit' in q_ for q_ in mats[nom_]['shader']) or nom_ in annot.get('poussee_par_sommet', [])) and mats[nom_]['options'].get('EnableDisplacementMap') == 'True':
                # flammes : la couleur (UVScaleOffset) et la déformation (UVScaleOffset3) défilent chacune à sa vitesse
                v0, v3 = ([-t_[0], t_[1]] for t_ in (_tours(pi_[c_], ips_) if pi_.get(c_) else [0.0, 0.0] for c_ in ('UVScaleOffset', 'UVScaleOffset3')))
                if any(v0) or any(v3):
                    feux[nom_] = (v0, v3, [float(q_) for q_ in (mats[nom_]['f4'].get('UVScaleOffset3') or (1, 1))[:2]])
            x_ = pi_.get('UVScaleOffsetLayerMask')
            if x_ and nom_ not in bandes and mats[nom_]['options'].get('EnableLayerMaskUVTransform') == 'True':
                b_ = _piste_decalage(x_, ips_)
                if b_:
                    bandes[nom_] = b_
    for nom_ in annot.get('lumieres_recouvertes', []):
        if nom_ in mats:
            mats[nom_] = dict(mats[nom_], lumieres_recouvertes=True)
    for nom_ in annot.get('cristal_reflets', []):
        if nom_ in mats:
            mats[nom_] = dict(mats[nom_], cristal_reflets=True)
    # Gemme de Méga-Staross : le jeu baisse aussi sa lumière du repos (gros coup : elle vacille ; étourdi : elle pulse ; K.O. : éteinte).
    for nom_ in annot.get('extinction', []):
        r_ = float((mats.get(nom_) or {'f': {}})['f'].get('EmissionIntensity', 0) or 0)
        for _n, an_ in animations if r_ else ():
            cm_ = an_.get('cm') or {}
            p_ = ((cm_.get('valeurs') or {}).get(nom_) or {}).get('EmissionIntensity')
            if p_ and min(y_ for _t, y_ in p_) < r_ * 0.98:
                ips_ = float(cm_.get('ips') or 60)
                an_.setdefault('extras_page', {}).setdefault('extinction', {})[nom_] = {
                    't': [round(t_ / ips_, 4) for t_, _y in p_], 'v': [round(min(1.0, max(0.0, 1 - y_ / r_)), 4) for _t, y_ in p_]}
    for n_ in feux:      # couleurs des flammes : chaque calque pour sa part (sinon un reste de blanc les pâlit : Méga-Braségali)
        if 'LayerMaskMap' in mats[n_]['textures'] and any('Unlit' in q_ for q_ in mats[n_]['shader']):
            mats[n_] = dict(mats[n_], masques_complementaires='flammes')
    # Méga-Rayquaza : défilement de l'image de base (dents) et de la vague de couleur
    vagues, defile = {n_ for n_, m_ in mats.items() if _vague(m_)}, {}
    if vagues:
        for _n, an_ in animations:
            for nom_, pistes_ in (an_.get('materiaux') or {}).items():
                if nom_ in mats and any('Unlit' in s_ for s_ in mats[nom_]['shader']) and nom_ not in defile:
                    d_ = {c_: _tours(pistes_[c_], float(an_.get('ips_cm') or 60)) for c_ in ('UVScaleOffset', 'UVScaleOffset5') if pistes_.get(c_)}
                    if any(any(x_) for x_ in d_.values()):
                        defile[nom_] = d_
        for n_ in list(mats):
            if n_ not in vagues and 'LayerMaskMap' in mats[n_]['textures'] and not any('Eye' in s_ for s_ in mats[n_]['shader']):
                mats[n_] = dict(mats[n_], masques_complementaires='flammes' if n_ in defile else 'corps')
    # couleurs de couche corrigées sur l'image HOME (Primo-Kyogre : bleu saphir), hors chromatique
    if '_rare' not in os.path.basename(chemin):
        for nom_, coul_ in annot.get('couleurs_couches', {}).items():
            if nom_ in mats:
                mats[nom_] = dict(mats[nom_], f4=dict(mats[nom_]['f4'], **coul_))
    for nom_ in annot.get('sixieme_calque', []):
        if nom_ in mats:
            mats[nom_] = dict(mats[nom_], sixieme_calque=True)
    for nom_ in annot.get('lueur_en_combat', []):
        if nom_ in mats:
            mats[nom_] = dict(mats[nom_], lueur_en_combat=True)
    # matériaux
    idx_mat = {}
    samp = {}
    img_octets = {}
    mats_etoiles = set()
    for nom, mt in mats.items():
        img = couleur_base(mt, images)
        lum = _lumiere(mt, images)
        if lum is not None and any('InsideEmissionParallax' in s_ for s_ in mt['shader']):
            # masque de calques minuscule (32×32 chez Roue-de-Fer, Garde-de-Fer...) :
            # trop petit pour un ciel d'étoiles, on agrandit l'image de lumière
            cote = max(1024, img.size[0], img.size[1], lum.shape[0], lum.shape[1])
            lum = _taille(lum, cote, cote)
        points = _points_etoiles(mt, images, maillages, nom, lum.shape[1], lum.shape[0]) if lum is not None else None
        emission_sans_points = None
        # Œil transparent (Blend) dessiné par sa planche de paupière : la
        # planche est opaque (la paupière, couleur de la peau) sauf aux formes
        # (spirales de Théffroyable et ses autres expressions), qui sont des
        # trous : l'œil (couleur des calques) n'est visible qu'à travers eux,
        # donc alpha de l'œil = 1 - alpha de « UpperEyelidColorMap ».
        # Avant : texture de base unie et opaque -> aplat jaune sur la peau.
        # Les yeux opaques (Violet, la planche y sert de paupière) ne changent pas.
        paup = images.get(mt['textures'].get('UpperEyelidColorMap', {}).get('fichier'))
        if (paup is not None and paup.mode in ('RGBA', 'LA') and mt['alpha'] not in ('Opaque', '')
                and img.convert('RGBA').getchannel('A').getextrema()[0] == 255
                and paup.getchannel('A').getextrema()[0] < 128):
            img = img.convert('RGBA').resize(paup.size, Image.NEAREST)
            trou = paup.getchannel('A').point(lambda x: 255 - x)
            c7 = mt['f4'].get('BaseColorLayer7')  # couleur de la paupière
            if c7 is not None:
                # paupière opaque (elle couvre le creux de l'orbite, sinon un
                # cadre plus foncé restait autour des yeux), œil dans les trous
                # la planche a ses propres couleurs (n° 1001 : orbite grise), teintées par le jeu ;
                # avant, une couleur unie, souvent blanche, couvrait la moitié de l'œil
                p_ = (np.asarray(paup.convert('RGB')).astype(np.float32) / 255) ** 2.2 * np.clip(np.array(c7[:3], np.float32), 0, 1)
                pau = Image.fromarray((p_ ** (1 / 2.2) * 255).astype(np.uint8), 'RGB').convert('RGBA')
                img = Image.composite(img, pau, trou)
                img.putalpha(255)
                if lum is not None:     # l'œil ne brille pas à travers sa paupière
                    t_ = np.asarray(trou).astype(np.float32)[..., None] / 255
                    lum = _taille(lum, paup.size[0], paup.size[1]) * t_
            else:
                img.putalpha(trou)
        decoupe = _decoupe(mt)
        if decoupe or ('OpacityMap' in mt['textures'] and mt['options'].get('EnableOpacityMap') == 'True'
                       and mt['alpha'] not in ('Opaque', '')):
            # Opacité aussi pour les matériaux mélangés (Blend) : yeux LED des
            # Pokémon du Futur. Avant, seule la découpe l'utilisait et ces yeux
            # sortaient en ovale plein, sans points ni pupilles.
            if nom in vagues:
                a_ = images[mt['textures']['BaseColorMap']['fichier']].convert('RGBA').getchannel('A')
                img = img.convert('RGBA').resize(a_.size, Image.BILINEAR)
                img.putalpha(a_)
            else:
                img = _avec_opacite(mt, img, images)
        # Découpe par l'alpha de la couleur (pas d'« OpacityMap ») : planche
        # d'étoiles de Cosmog (eff_star, AlphaTest + DiscardValue). Avant,
        # l'alpha était perdu et les étoiles sortaient en carrés blancs cachés.
        if not decoupe and mt['options'].get('EnableAlphaTest') == 'True' and 'OpacityMap' not in mt['textures']:
            alb = images.get(mt['textures'].get('BaseColorMap', {}).get('fichier'))
            seuil = float(mt['f'].get('DiscardValue', 0.5) or 0.5)
            if alb is not None and alb.mode in ('RGBA', 'LA') and alb.getchannel('A').getextrema()[0] < seuil * 255:
                img = img.convert('RGBA')
                img.putalpha(alb.getchannel('A').resize(img.size, Image.BILINEAR))
                decoupe = True
        # « Add » : lueur additive du jeu (plaques de Zygarde, yeux d'Hexagel, arcs de Cresselia).
        # Avant, découpe nette à 0,5 : plaques et lueurs absentes.
        additif = mt['alpha'] == 'Add'
        if additif:
            a_ = np.asarray(img.convert('RGBA')).astype(np.float32) / 255
            c_ = a_[..., :3] * a_[..., 3:]
            if lum is not None and not any('Unlit' in x for x in mt['shader']):
                l_ = np.clip(_taille(lum, img.size[0], img.size[1]), 0, 1) ** (1 / 2.2)
                # facettes de Zygarde : le dessin des alvéoles est l'alpha de la couleur
                c_ = l_ * a_[..., 3:] if nom in annot.get('opacite_animee', {}) else np.maximum(c_, l_)
            k_ = c_.max(-1, keepdims=True)
            img = Image.fromarray((np.dstack([c_ / np.maximum(k_, 1e-3), k_]) * 255).clip(0, 255).astype(np.uint8), 'RGBA')
            decoupe, lum, points = False, None, None
        transp = decoupe or mt['alpha'] not in ('Opaque', '')
        # sans perte ; sans canal alpha si le matériau est opaque
        g['images'].append({'name': nom, 'mimeType': 'image/png', 'bufferView': B.vue(glb.png(img if transp else img.convert('RGB')))})
        wr = mt['textures'].get('BaseColorMap', {}).get('wrap', (0, 0))
        if wr not in samp:
            g['samplers'].append({'wrapS': WRAP.get(wr[0], 10497), 'wrapT': WRAP.get(wr[1], 10497),
                                  'magFilter': 9729, 'minFilter': 9987})
            samp[wr] = len(g['samplers']) - 1
        g['textures'].append({'source': len(g['images']) - 1, 'sampler': samp[wr]})
        m = {'name': nom, 'doubleSided': 'smoke' not in nom.lower() or nom in annot.get('pas_un_gaz', []),  # gaz : coque inversée, une face
             'pbrMetallicRoughness': {'metallicFactor': 0.0, 'roughnessFactor': 0.8,
                                      'baseColorTexture': {'index': len(g['textures']) - 1}}}
        if any('FresnelEffect' in s_ for s_ in mt['shader']) and mt['f'].get('Roughness') is not None:
            # surface brillante du jeu (cristaux, glace) au lieu de 0,8 (mat)
            m['pbrMetallicRoughness']['roughnessFactor'] = max(0.15, float(mt['f']['Roughness']))
        if mt.get('cristal_reflets'):      # boules de Méga-Rayquaza : couleur propre du jeu (le reste est joué par la page, cristalReflets3D)
            m['pbrMetallicRoughness']['baseColorFactor'] = [float(x) for x in mt['f4']['BaseColor'][:3]] + [1.0]
        if nom in annot.get('eclat', {}):  # peau de rubis / saphir (MetallicLayer1 du jeu, 0,75)
            m['pbrMetallicRoughness'].update(annot['eclat'][nom])
        if decoupe:
            # forme découpée par l'opacité, au seuil du jeu (DiscardValue)
            m['alphaMode'] = 'MASK'
            m['alphaCutoff'] = float(mt['f'].get('DiscardValue', 0.5) or 0.5)
        elif transp:
            m['alphaMode'] = 'BLEND' if (additif or 'Transparent' in mt['alpha'] or 'Blend' in mt['alpha']) else 'MASK'
        # Opacité globale du matériau : le jeu la prend dans l'alpha de la
        # couleur « BaseColor » (carapace de cristal de Terapagos : 0,2), pas
        # dans la texture. Sans elle, le cristal sortait opaque.
        alpha_mat = float((mt.get('f4') or {}).get('BaseColor', (1, 1, 1, 1))[3] or 0)
        # (lueur additive à 0 : éteinte au repos, voile blanc de Zygarde 50 %)
        if m.get('alphaMode') == 'BLEND' and (0 < alpha_mat < 0.999 or (additif and alpha_mat <= 0)):
            m['pbrMetallicRoughness']['baseColorFactor'] = [1.0, 1.0, 1.0, alpha_mat]
        if nom in annot.get('opacite_animee', {}):
            # lueur dont l'opacité vient des animations (facettes et œil de Zygarde)
            m['pbrMetallicRoughness']['baseColorFactor'] = [1.0, 1.0, 1.0, 1.0]
            m.setdefault('extras', {})['opacite_au_repos'] = float(annot['opacite_animee'][nom])
        op_ = (annot.get('opacites') or {}).get(nom)
        if op_ is not None:
            m['alphaMode'] = 'BLEND'
            m['pbrMetallicRoughness']['baseColorFactor'] = [1.0, 1.0, 1.0, float(op_)]
        if additif or any('Unlit' in x for x in mt['shader']):
            # flammes (Salamèche...) : shader « Unlit » = lumineux, sans ombre
            m['extensions'] = {'KHR_materials_unlit': {}}
            m['emissiveTexture'] = {'index': len(g['textures']) - 1}
            m['emissiveFactor'] = [1.0, 1.0, 1.0]
            if 'KHR_materials_unlit' not in g.setdefault('extensionsUsed', []):
                g['extensionsUsed'].append('KHR_materials_unlit')
        elif lum is not None:
            # lumière du jeu -> texture d'émission (mêmes UV que la base), avec
            # les points blancs immobiles pour les visionneuses ordinaires
            im_e = couleur_emission(mt, images, lum, points)
            if mt.get('lueur_en_combat'):
                # facettes éteintes au repos : la lumière garde son masque (alpha), la page la dose
                im_e.putalpha(Image.fromarray((np.clip(lum.max(-1), 0, 1) * 255).astype(np.uint8), 'L').resize(im_e.size))
                m.setdefault('extras', {}).update(lumiere_melange=True, emission_au_repos={'valeur': 0.0})
            g['images'].append({'name': nom + '_emission', 'mimeType': 'image/png', 'bufferView': B.vue(glb.png(im_e))})
            g['textures'].append({'source': len(g['images']) - 1, 'sampler': samp[wr]})
            m['emissiveTexture'] = {'index': len(g['textures']) - 1}
            m['emissiveFactor'] = [0.0, 0.0, 0.0] if mt.get('lueur_en_combat') else [1.0, 1.0, 1.0]
            if points is not None:
                # la même sans les points : la visionneuse la prend et anime les points
                f_e = glb.png(couleur_emission(mt, images, lum, None))
                g['images'].append({'name': nom + '_emission_sans_points', 'mimeType': 'image/png',
                                    'bufferView': B.vue(f_e)})
                g['textures'].append({'source': len(g['images']) - 1, 'sampler': samp[wr]})
                emission_sans_points = len(g['textures']) - 1
        if 'DisplacementMap' in mt['textures'] and mt['options'].get('EnableDisplacementMap') == 'True':
            # Ondulation (flammes de Méga-Rayquaza...) : le jeu déforme et fait
            # défiler la texture en continu dans son shader. Aucun format de
            # fichier ne garde ça : on le signale pour la visionneuse.
            m['extras'] = {'effet': 'ondulation',
                           'hauteur': float(mt['f'].get('DisplacementHeight', 0) or 0)}
        # Toutes les textures du jeu pour ce matériau (normal map, rugosité,
        # masques de couleur, opacité...), en PNG sans perte, avec leurs
        # réglages : rangées dans « extras », que les visionneuses ignorent.
        cartes = []
        for role, t in mt['textures'].items():
            im = images.get(t.get('fichier'))
            if im is None:
                continue
            f = glb.png((im if np.asarray(im)[..., 3].min() < 255 else im.convert('RGB')))
            data = f
            if data not in img_octets:
                g['images'].append({'name': t['fichier'].split('/')[-1], 'mimeType': 'image/png', 'bufferView': B.vue(data)})
                img_octets[data] = len(g['images']) - 1
            wr_t = tuple(t.get('wrap', (0, 0)))
            if wr_t not in samp:
                g['samplers'].append({'wrapS': WRAP.get(wr_t[0], 10497), 'wrapT': WRAP.get(wr_t[1], 10497),
                                      'magFilter': 9729, 'minFilter': 9987})
                samp[wr_t] = len(g['samplers']) - 1
            g['textures'].append({'source': img_octets[data], 'sampler': samp[wr_t]})
            cartes.append({'role': role, 'nom': t.get('fichier'), 'repetition': list(wr_t),
                           'jeuTexture': {'index': len(g['textures']) - 1}})
        ex = m.setdefault('extras', {})
        if mt.get('cristal_reflets'):
            v_ = lambda r_, d_: round(float(mt['f'].get(r_, d_)), 4)
            # pendant les attaques à distance, le jeu multiplie cette lueur (x 5 pour Méga-Rayquaza)
            forte = max([y_ for _n, an_ in animations for _t, y_ in (((an_.get('cm') or {}).get('valeurs') or {}).get(nom) or {}).get('EmissionIntensityLayer1') or []] or [0])
            ex['cristal'] = {'attaque': round(float(forte) / max(v_('EmissionIntensityLayer1', 1), 1e-3), 3) or 1, 'lueur': [round(float(x) * v_('EmissionIntensityLayer1', 1), 4) for x in mt['f4']['BaseColorLayer1'][:3]],
                             'fresnel': [v_('FresnelAlphaMin', 1), v_('FresnelAlphaMax', 0), v_('FresnelAngleBias', 0)],
                             'metal': v_('Metallic', 0), 'reflets': v_('LocalSpecularProbeIntensity', 1)}
        if mt.get('lueur_ouverte'):    # la même chose, en ne touchant que les parties qui s'allument (alpha de l'image)
            im_l = images[mt['textures']['LayerMaskMap']['fichier']].convert('RGBA')
            e_, a_ = np.zeros(im_l.size[::-1] + (3,), np.float32), np.zeros(im_l.size[::-1] + (1,), np.float32)
            for k_, canal in enumerate(im_l.split(), 1):
                if 'EmissionIntensityLayer%d' % k_ in mt['lueur_ouverte']:
                    w_ = np.asarray(canal).astype(np.float32)[..., None] / 255
                    e_ += w_ * np.array(mt['f4']['EmissionColorLayer%d' % k_][:3], np.float32) * mt['lueur_ouverte']['EmissionIntensityLayer%d' % k_]
                    a_ += w_
            moy = e_.sum((0, 1)) / max(float(a_.sum()), 1e-6)
            c_ = np.where(a_ > 0.01, e_ / np.maximum(a_, 0.01), moy)      # hors des parties : même teinte, pas de bord noir
            c_ = np.dstack([np.clip(c_, 0, 1) ** (1 / 2.2), np.clip(a_, 0, 1)])
            f = glb.png(Image.fromarray((c_ * 255).astype(np.uint8), 'RGBA'))
            g['images'].append({'name': nom + '_ouvert', 'mimeType': 'image/png', 'bufferView': B.vue(f)})
            g['textures'].append({'source': len(g['images']) - 1, 'sampler': samp[wr]})
            ex['bascule'] = {'jeuTexture': {'index': len(g['textures']) - 1}, 'lumiere': True}
        if mt.get('oeil_ouvert'):      # seconde image, vers laquelle la page passe pendant l'attaque (bascules3D)
            f = glb.png(couleur_emission(dict(mt, f4=dict(mt['f4'], **mt['oeil_ouvert'])), images))
            g['images'].append({'name': nom + '_ouvert', 'mimeType': 'image/png', 'bufferView': B.vue(f)})
            g['textures'].append({'source': len(g['images']) - 1, 'sampler': samp[wr]})
            ex['bascule'] = {'jeuTexture': {'index': len(g['textures']) - 1}, 'lumiere': True}
        if mt.get('eclairages'):       # états de lumière des animations (eclairages.py), mélangés par la page (eclairages3D)
            ex['eclairages'] = []
            for k_e, etat in enumerate(mt['eclairages']):
                c_, l_, fond = eclairages.images_etat(mt, etat, sys.modules[__name__], images)
                E_ = {'assombrir': fond}
                for cle_, x_ in (('couleur', c_), ('lumiere', l_)):
                    if x_ is None:
                        continue
                    data = glb.png(x_)
                    if data not in img_octets:
                        g['images'].append({'name': nom + '_eclairage', 'mimeType': 'image/png', 'bufferView': B.vue(data)})
                        img_octets[data] = len(g['images']) - 1
                    g['textures'].append({'source': img_octets[data], 'sampler': samp[wr]})
                    E_[cle_] = {'jeuTexture': {'index': len(g['textures']) - 1}}
                if nom in annot.get('lueur_attaque', []):      # cristaux : lueur du bord multipliée dans cet état (EmissionIntensityLayer1)
                    mieux = (0.0, 1.0)
                    for _n, an_ in animations:
                        p_ = ((an_.get('extras_page') or {}).get('eclairages') or {}).get(nom)
                        y_ = (((an_.get('cm') or {}).get('valeurs') or {}).get(nom) or {}).get('EmissionIntensityLayer1')
                        if p_ and y_:
                            ips_ = float((an_.get('cm') or {}).get('ips') or 60)
                            for t_, v_e in zip(p_['t'], p_['v']):
                                if v_e[k_e] > mieux[0]:
                                    mieux = (v_e[k_e], float(np.interp(t_ * ips_, [a_ for a_, _b in y_], [b_ for _a, b_ in y_])))
                    repos_ = float(mt['f'].get('EmissionIntensityLayer1', 1) or 1)
                    if mieux[0] and abs(mieux[1] / repos_ - 1) > 0.02:
                        E_['lueur'] = round(mieux[1] / repos_, 3)
                ex['eclairages'].append(E_)
        if cartes:
            ex['textures_jeu'] = cartes
        # Blocs de lave de Primo-Groudon : 5e calque (« OpacityMap1 », lu sur UV1) que la boucle du jeu
        # fait couler (« UVScaleOffset5 »). Rejoué par la page (coulees3D).
        c_op = next((c_ for c_ in cartes if c_['role'] == 'OpacityMap1'), None)
        if c_op and mt['f4'].get('BaseColorLayer5') and nom in coulees:
            ex['coulee'] = dict(coulees[nom], texture=c_op['jeuTexture']['index'],
                                couleur=[round(float(x), 4) for x in mt['f4']['BaseColorLayer5'][:3]])
        if nom in defile and any(defile[nom].get('UVScaleOffset', ())):
            ex['defilement'] = {'vitesse': defile[nom]['UVScaleOffset']}
        if nom in feux and nom in annot.get('poussee_par_sommet', []):
            if any(feux[nom][0]) and 'defilement' not in ex:
                ex['defilement'] = {'vitesse': feux[nom][0]}
            ex['ondulation'] = {'vitesse': feux[nom][1], 'echelle': feux[nom][2]}
        elif nom in feux and 'defilement' not in ex:
            v0, v3, e3 = feux[nom]
            if any(v0):
                ex['defilement'] = {'vitesse': v0}
            ex['ondulation'] = {'vitesse': v3, 'echelle': e3}
        if nom in bandes:
            im_b = _bandes(mt, images)
            ex['bandes'] = dict(bandes[nom])
            samp_b = samp.get((0, 0))
            if samp_b is None:
                g['samplers'].append({'wrapS': 10497, 'wrapT': 10497, 'magFilter': 9729, 'minFilter': 9987})
                samp_b = samp[(0, 0)] = len(g['samplers']) - 1
            for cle_, x_ in (('texture', im_b[0]), ('lumiere', im_b[1])):
                if x_ is None:
                    continue
                f = glb.png(x_)
                g['images'].append({'name': nom + '_bandes_' + cle_, 'mimeType': 'image/png', 'bufferView': B.vue(f)})
                g['textures'].append({'source': len(g['images']) - 1, 'sampler': samp_b})
                ex['bandes'][cle_] = len(g['textures']) - 1
            c_al = next((c_ for c_ in cartes if c_['role'] == 'BaseColorMap'), None)
            if c_al:
                ex['bandes']['peau'] = c_al['jeuTexture']['index']
            if c_op and mt['f4'].get('BaseColorLayer5'):
                ex['bandes'].update(traits=c_op['jeuTexture']['index'], couleur_traits=[round(float(x), 4) for x in mt['f4']['BaseColorLayer5'][:3]])
        if nom in vagues:
            c_op = next(c_ for c_ in cartes if c_['role'] == 'OpacityMap')
            ex['coulee'] = {'vitesse': defile.get(nom, {}).get('UVScaleOffset5', [0.0, 0.0]), 'texture': c_op['jeuTexture']['index'],
                            'couleur': [round(min(1.0, float(x)), 4) for x in mt['f4']['BaseColorLayer5'][:3]],
                            # même dosage que la vague des autres flammes (« beam_a » : 188/256 au plus fort,
                            # ici 239/255, même courbe) ; HOME montre un orange identique partout
                            'force': 0.785}
        if additif:
            ex['melange'] = 'additif'
        if mt['options'].get('EnableMGUpwordNoise') == 'True':
            # brume rose qui monte du sol (Méga-Ectoplasma) : calculée par le jeu, rejouée par la page
            ex['bruit_montant'] = {'couleur': [float(x) for x in (mt['f4'].get('NoiseBaseColor') or (1, 0.04, 0.2, 1))[:3]],
                                   'bas': 0.0, 'haut': float(mt['f'].get('NoiseFadeEnd', 0.85) or 0.85),
                                   'force': 1.0, 'echelle': 6.0 * float(mt['f'].get('NoiseScale', 0.6) or 0.6)}
        ex['parametres_jeu'] = _json_sur({'shaders': mt.get('shader'), 'options': mt.get('options'),
                                          'valeurs': mt.get('f'), 'couleurs': mt.get('f4'), 'alpha': mt.get('alpha')})
        # Nuage de Cosmog : shader « TransparentInner », presque opaque (alpha
        # de Fresnel 0,9 -> 1) ; les étoiles placées DEDANS (Unlit, intensité
        # 10) se voient à travers parce qu'elles brillent 10 fois plus fort.
        # Notre moteur : le nuage n'écrit pas la profondeur et les éclats sont
        # dessinés après lui, en additif.
        if any('TransparentInner' in s_ for s_ in mt['shader']):
            ex['interieur_visible'] = {'alpha_fresnel': [float(mt['f'].get('FresnelAlphaMin', 1) or 0),
                                                         float(mt['f'].get('FresnelAlphaMax', 1) or 0)]}
            if nom in annot.get('coeur_cache', []):   # boule pleine ; une attaque la rend transparente (FresnelAlphaMin animé)
                bas = [y_ for _n, an_ in animations for _t, y_ in (((an_.get('cm') or {}).get('valeurs') or {}).get(nom) or {}).get('FresnelAlphaMin') or []]
                ex['coeur_cache'] = {'attaque': round(float(min(bas or [1])), 3)}
        # (pas les flammes opaques de Légendes Arceus, intensité 5 : en additif, celles de Typhlosion étaient délavées)
        if any('Unlit' in s_ for s_ in mt['shader']) and ex.get('effet') != 'ondulation' and float(mt['f'].get('EmissionIntensity', 0) or 0) > 1:
            ex['eclat'] = {'intensite': float(mt['f']['EmissionIntensity']),
                           'note': "lumière vue à travers un matériau « interieur_visible » : dessiner après lui, en additif"}
        if 'smoke' in nom.lower() and nom not in annot.get('pas_un_gaz', []) and mt['options'].get('EnableDisplacementMap') == 'True':
            # Volutes du gaz (Fantominus...) : dans le jeu, le shader déforme la
            # boule avec cette carte qui défile ; le mouvement ne suit pas le
            # squelette. Le glTF garde la boule d'origine (non déformée).
            ex['effet_gaz'] = _json_sur({
                'anime': True,
                'independant_du_squelette': True,
                'coque_inversee': True,
                'deplacement_role': 'DisplacementMap',
                'deplacement_texture': (mt['textures'].get('DisplacementMap') or {}).get('fichier'),
                'deplacement_hauteur': mt['f'].get('DisplacementHeight', 0),
                'uv_deplacement': 'UV1 du jeu (2e jeu de coordonnees)',
                'uv_echelle_decalage': mt['f4'].get('UVScaleOffset3'),
                # rendu du jeu = boule CREUSÉE par la carte + coque inversée
                # (vérifié sur les images officielles de Fantominus), la
                # sphère ondulant en plus
                'deplacement_sens': 'vers_l_interieur',
                'ondulation_sphere': True,
                'note': 'creuser : rentrer chaque sommet le long de sa normale de hauteur x carte, '
                        'faire defiler la carte dans le temps (ondulation de la sphere), '
                        'dessiner seulement les faces interieures (coque inversee, deja dans le glTF)'})
        if any('InsideEmissionParallax' in s for s in mt['shader']):
            # Points blancs des Pokémon du Futur : dans le jeu ils DÉFILENT sous
            # la surface lumineuse. Le glTF ne garde que la 1re case, immobile,
            # incrustée dans l'émission ; voici de quoi refaire l'animation dans
            # notre moteur : texture d'étoiles (grille lu × lv de cases à faire
            # défiler), intensité, profondeur apparente (parallaxe).
            f_ = mt['f']
            ex['effet_etoiles'] = _json_sur({
                'anime': True,
                'texture_role': 'InsideEmissionParallaxIntensityMap',
                'texture': (mt['textures'].get('InsideEmissionParallaxIntensityMap') or {}).get('fichier'),
                'carte_profondeur_role': 'ParallaxMap',
                'grille': [f_.get('InsideEmissionParallaxIntensityMapLatticeU', 4), f_.get('InsideEmissionParallaxIntensityMapLatticeV', 4)],
                'intensite': f_.get('InsideEmissionParallaxIntensity', 1),
                'profondeur': f_.get('InsideEmissionParallaxHeight', 0),
                'decalage': f_.get('InsideEmissionParallaxOffset', 0),
                'marge_bords': f_.get('InsideEmissionParallaxIntensityMapRangeAvoidEdge', 0),
                'fresnel': [f_.get('InsideEmissionParallaxF0', 1), f_.get('InsideEmissionParallaxF90', 0)],
                'uv_echelle_decalage': mt['f4'].get('UVScaleOffsetInsideEmissionParallaxIntensity'),
                'uv_points': 'TEXCOORD_1',
                'emission_sans_points': {'index': emission_sans_points} if emission_sans_points is not None else None,
                'note': 'emissiveTexture = lumiere + points immobiles ; pour animer : prendre '
                        'emission_sans_points et ajouter la texture d etoiles lue en TEXCOORD_1, qui defile'})
            if nom in planches:
                ex['effet_etoiles']['planche'] = planches[nom]
            mats_etoiles.add(nom)
        g['materials'].append(m)
        idx_mat[nom] = len(g['materials']) - 1
    verre = any('TransparentInner' in s_ for mt in mats.values() for s_ in mt['shader'])
    dedans = {}
    # morceaux escamotables (visibilité animée) et cachés au repos
    escamotables, caches_repos, mesh_noeud = set(), set(), {}
    for nom_a, an_ in animations:
        for k, (im, bits) in an_.get('visibilite', {}).items():
            if len(set(int(x) for x in bits)) > 1 or (len(bits) and bits[0] == 0):
                escamotables.add(k)
    attente = next((an_ for nom_a, an_ in animations if 'defaultwait' in nom_a), None)
    for k, (im, bits) in (attente or {}).get('visibilite', {}).items():
        if len(bits) and bits[0] == 0:
            caches_repos.add(k)
    # maillages
    for me in maillages:
        v = me['v']
        pos = v['POS'][:, :3].astype(np.float32)
        # Gaz (Fantominus, Smogo, Smogogo, Entei) : la forme du maillage n'est
        # PAS modifiée. Dans le jeu, les volutes viennent de textures animées
        # (carte de déplacement qui défile) et vacillent indépendamment du
        # squelette : réglages dans les extras (« effet_gaz »), à refaire dans
        # notre moteur. Seul le sens des faces change (coque inversée, plus bas).
        nrm = v['NRM'][:, :3].astype(np.float32)
        nn = np.linalg.norm(nrm, axis=1, keepdims=True); nn[nn == 0] = 1
        att = {'POSITION': B.accesseur(pos, 'VEC3', 34962, minmax=True),
               'NORMAL': B.accesseur((nrm / nn).astype(np.float32), 'VEC3', 34962)}
        uv_cache = {}
        def source_uv(nom_m, faces):
            """Jeu de coordonnées de la couleur : « UV », sauf pour un matériau à
            calques (LayerMaskMap) qui demande deux jeux (NumRequiredUV 2), dont
            la texture de base est unie (4 pixels au plus) et dont l'UV couvre
            bien moins d'image que l'UV1 : son masque de calques se lit alors
            avec l'UV1. Cas trouvé le 23/12/2026 : plaque du visage du masque
            Téra d'Ogerpon (pm1120_11_99_gemmask : UV = bande de 0,09 de haut,
            UV1 = tout le visage) ; lue en UV, elle sortait unie."""
            mt = mats.get(nom_m, {})
            tx = mt.get('textures', {})
            if 'UV1' not in v or 'LayerMaskMap' not in tx or str((mt.get('options') or {}).get('NumRequiredUV', '1')) != '2':
                return 'UV'
            alb = images.get(tx.get('BaseColorMap', {}).get('fichier'))
            if alb is not None and max(alb.size) > 4:
                return 'UV'
            idx = np.unique(faces)
            e0 = np.ptp(v['UV'][idx, :2].astype(np.float64), axis=0)
            e1 = np.ptp(v['UV1'][idx, :2].astype(np.float64), axis=0)
            return 'UV1' if e0[0] * e0[1] < 0.25 * e1[0] * e1[1] else 'UV'

        def uv_pour(nom_m, faces):
            # Chaque matériau utilise sa propre « case » d'UV (V entre 1 et 2,
            # entre 2 et 3...) avec des textures bloquées aux bords : on ramène
            # la case à 0..1. Puis « UVScaleOffset » du matériau ; le mode
            # miroir du glTF fait le reste (comme dans Épée).
            so = tuple(mats.get(nom_m, {}).get('f4', {}).get('UVScaleOffset') or (1, 1, 0, 0))
            src = source_uv(nom_m, faces)
            uvf = v[src][np.unique(faces), :2].astype(np.float64) * np.array(so[:2]) + np.array(so[2:4])
            # case calculée APRÈS l'échelle (joues de Pikachu Z-A : V 2,5..3 ×2)
            case = tuple(np.floor(uvf.min(0) + 1e-4).astype(int)) if len(uvf) else (0, 0)
            # Répétition en MIROIR : une case sur deux est retournée ; on ne retire que des
            # paires. Avant, l'aile gauche de Méga-Roucarnage (case 1) lisait la case 0.
            rep = (mats.get(nom_m, {}).get('textures') or {}).get('BaseColorMap', {}).get('wrap', (0, 0))
            case = tuple(int(c - c % 2) if WRAP.get(r_) == 33648 else int(c) for c, r_ in zip(case, rep))
            cle = so + case + (src,)
            if cle not in uv_cache:
                uv = v[src][:, :2].astype(np.float64) * np.array(so[:2]) + np.array(so[2:4]) - np.array(case, np.float64)
                uv[:, 1] = 1.0 - uv[:, 1]  # origine en bas -> en haut
                uv_cache[cle] = B.accesseur(uv.astype(np.float32), 'VEC2', 34962)
            return uv_cache[cle]
        if 'JOINTS' in v and 'WEIGHTS' in v:
            j = v['JOINTS'].astype(np.int64)
            j = np.vectorize(lambda x: pos_joint.get(int(x), 0))(j).astype(np.uint16)
            wt = v['WEIGHTS'].astype(np.float32)
            s = wt.sum(1, keepdims=True); s[s == 0] = 1
            att['JOINTS_0'] = B.accesseur(j, 'VEC4', 34962)
            att['WEIGHTS_0'] = B.accesseur((wt / s).astype(np.float32), 'VEC4', 34962)
        prims = []
        for nom_m, faces in me['polys']:
            if len(faces) == 0:
                continue
            a_ = dict(att)
            if 'UV' in v:
                a_['TEXCOORD_0'] = uv_pour(nom_m, faces)
            if nom_m in mats_etoiles and 'UV1' in v:
                # coordonnées des points blancs (UV1 du jeu, échelle du jeu)
                so1 = mats[nom_m]['f4'].get('UVScaleOffsetInsideEmissionParallaxIntensity') or (1, 1, 0, 0)
                cle1 = ('uv1',) + tuple(so1)
                if cle1 not in uv_cache:
                    u1 = v['UV1'][:, :2].astype(np.float64) * np.array(so1[:2]) + np.array(so1[2:4])
                    u1[:, 1] = 1.0 - u1[:, 1]
                    uv_cache[cle1] = B.accesseur(u1.astype(np.float32), 'VEC2', 34962)
                a_['TEXCOORD_1'] = uv_cache[cle1]
            if (nom_m in coulees or nom_m in bandes) and 'UV1' in v:
                if 'uv1_coulee' not in uv_cache:
                    u1 = v['UV1'][:, :2].astype(np.float64).copy()
                    u1[:, 1] = 1.0 - u1[:, 1]
                    uv_cache['uv1_coulee'] = B.accesseur(u1.astype(np.float32), 'VEC2', 34962)
                a_['TEXCOORD_1'] = uv_cache['uv1_coulee']
            if nom_m in vagues and 'UV1' in v:
                so5 = mats[nom_m]['f4']['UVScaleOffset5']
                u1 = v['UV1'][:, :2].astype(np.float64) * np.array(so5[:2])
                u1[:, 1] = 1.0 - u1[:, 1]
                a_['TEXCOORD_1'] = B.accesseur(u1.astype(np.float32), 'VEC2', 34962)
            if nom_m in annot.get('poussee_par_sommet', []) and 'COL' in v:
                # flammes : le jeu lit la carte de déformation sur UV1 et la dose par la couleur du sommet (0 : ne bouge pas).
                # Sans elles, les morceaux cousus étaient poussés différemment et le maillage s'ouvrait.
                so3 = mats[nom_m]['f4'].get('UVScaleOffset3') or (1, 1, 0, 0)
                u3 = v['UV1' if 'UV1' in v and str(mats[nom_m]['options'].get('NumRequiredUV')) == '2' else 'UV'][:, :2].astype(np.float64) * np.array(so3[:2]) + np.array(so3[2:4])
                a_['_POUSSEE'] = B.accesseur(np.c_[u3[:, 0], 1.0 - u3[:, 1], v['COL'][:, 0]].astype(np.float32), 'VEC3', 34962)
            if 'smoke' in nom_m.lower() and nom_m not in annot.get('pas_un_gaz', []):     # (Berasca : enveloppe opaque de sa boule)
                # coque inversée : seules les faces du fond du nuage sont
                # dessinées, la tête reste toujours devant (comparé aux images
                # officielles de Fantominus)
                faces = coque_inversee(pos, faces)
            p = {'attributes': a_, 'indices': B.accesseur(faces.astype(np.uint32), 'SCALAR', 34963)}
            if nom_m in idx_mat:
                p['material'] = idx_mat[nom_m]
                if verre and g['materials'][idx_mat[nom_m]].get('doubleSided') and _tournee_dedans(pos, faces):
                    # paroi intérieure d'une coque de verre (corne de Germéclat) : le jeu ne
                    # dessine que sa face du fond. Vue des deux côtés, elle cachait les yeux.
                    if nom_m not in dedans:
                        g['materials'].append(dict(g['materials'][idx_mat[nom_m]], name=nom_m + '_interieur', doubleSided=False))
                        dedans[nom_m] = len(g['materials']) - 1
                    p['material'] = dedans[nom_m]
            prims.append(p)
        if not prims:
            continue
        mesh_ = {'name': me['nom'], 'primitives': prims}
        cles = {me['nom'], me.get('forme', '')}
        if cles & escamotables:
            # morceau qui apparaît/disparaît : morph target qui le ramasse en
            # un point (poids 1 = caché), animable dans toutes les visionneuses
            # Chaque sommet va sur la position de repos de son os principal :
            # il reste collé à son os quand le squelette bouge. Avant, tout
            # allait sur un seul point que le squelette étirait ensuite en
            # ruban (même défaut que Lézargus en 8G).
            if 'JOINTS' in v and 'WEIGHTS' in v:
                jj = np.vectorize(lambda x: pos_joint.get(int(x), 0))(v['JOINTS'].astype(np.int64))
                dom = jj[np.arange(len(jj)), v['WEIGHTS'].astype(np.float32).argmax(1)]
                origines = np.array([w(joints[k])[:3, 3] for k in range(len(joints))], np.float32)
                delta = (origines[dom] - pos).astype(np.float32)
            else:
                delta = (pos.mean(0, keepdims=True) - pos).astype(np.float32)
            acc_d = B.accesseur(delta, 'VEC3', minmax=True)
            for pr in prims:
                pr['targets'] = [{'POSITION': acc_d}]
            mesh_['weights'] = [1.0 if cles & caches_repos else 0.0]
        g['meshes'].append(mesh_)
        porteur = next((i for i, o in enumerate(os_) if o['nom'] == me['nom']), None)
        if not joints and porteur is not None:
            g['nodes'][porteur]['mesh'] = len(g['meshes']) - 1
            continue
        g['nodes'].append({'name': me['nom'], 'mesh': len(g['meshes']) - 1, 'skin': 0})
        g['scenes'][0]['nodes'].append(len(g['nodes']) - 1)
        for c_ in cles:
            mesh_noeud[c_] = len(g['nodes']) - 1
    noeud = {o['nom']: i for i, o in enumerate(os_)}
    anims = []
    for nom_anim, an in animations:
        canaux, samplers, temps = [], [], {}
        ips = float(an.get('ips') or 30)
        def entree(images):
            k = images.tobytes()
            if k not in temps:
                temps[k] = B.accesseur((images / ips).astype(np.float32).reshape(-1, 1), 'SCALAR', minmax=True)
            return temps[k]
        for nom_os, pistes in an['os'].items():
            if nom_os not in noeud:
                continue
            i_os = noeud[nom_os]
            for cle_p, chemin_p, typ in (('T', 'translation', 'VEC3'), ('R', 'rotation', 'VEC4'), ('S', 'scale', 'VEC3')):
                pv = pistes.get(cle_p)
                if pv is None or len(pv[0]) == 0:
                    continue
                images, vals = pv[0], pv[1].copy()
                if cle_p == 'S':
                    # Échelle 0 (morceau qui « disparaît », ex. Magearna qui se
                    # replie en Poké Ball) : on met un tout petit nombre à la
                    # place, sinon l'échelle inverse des os enfants « SSC »
                    # serait impossible (1/0) et les enfants censés rester
                    # visibles (oreilles de la Poké Ball) disparaîtraient aussi.
                    petit = np.abs(vals) < 1e-4
                    vals[petit] = np.where(vals[petit] < 0, -1e-4, 1e-4)
                if cle_p == 'R':
                    for k in range(1, len(vals)):
                        if np.dot(vals[k], vals[k - 1]) < 0:
                            vals[k] = -vals[k]
                    nv = np.linalg.norm(vals, axis=1, keepdims=True); nv[nv == 0] = 1
                    vals = vals / nv
                samplers.append({'input': entree(images), 'interpolation': 'LINEAR',
                                 'output': B.accesseur(vals.astype(np.float32), typ)})
                cible = comp.get(i_os, i_os) if cle_p == 'T' else i_os
                canaux.append({'sampler': len(samplers) - 1, 'target': {'node': cible, 'path': chemin_p}})
                if cle_p == 'S':
                    inv = (1 / np.where(vals == 0, 1, vals)).astype(np.float32)
                    acc_inv = None
                    for e, ci in comp.items():
                        if os_[e]['parent'] == i_os:
                            if acc_inv is None:
                                samplers.append({'input': entree(images), 'interpolation': 'LINEAR',
                                                 'output': B.accesseur(inv, 'VEC3')})
                                acc_inv = len(samplers) - 1
                            canaux.append({'sampler': acc_inv, 'target': {'node': ci, 'path': 'scale'}})
        # visibilité (poids de morph, 1 = caché), en marches
        faits = set()
        for k, ni in mesh_noeud.items():
            if k not in escamotables or ni in faits:
                continue
            faits.add(ni)
            im, bits = an.get('visibilite', {}).get(k, (np.array([0.0], np.float32), np.array([1])))
            samplers.append({'input': entree(np.asarray(im, np.float32)), 'interpolation': 'STEP',
                             'output': B.accesseur((1 - np.asarray(bits)).astype(np.float32).reshape(-1, 1), 'SCALAR')})
            canaux.append({'sampler': len(samplers) - 1, 'target': {'node': ni, 'path': 'weights'}})
        if canaux:
            anims.append({'name': nom_anim, 'channels': canaux, 'samplers': samplers})
            if an.get('etats'):
                anims[-1]['extras'] = {'etats': an['etats']}
            if an.get('extras_page'):
                anims[-1]['extras'] = an['extras_page']
    if anims:
        g['animations'] = anims
    perm = next((an_['permanentes'] for _n, an_ in animations if an_.get('permanentes')), None)
    if perm:
        g.setdefault('extras', {})['textures_animees_permanentes'] = perm
    g.update(buffers=[], bufferViews=B.vues, accessors=B.acc)
    glb.ecrire(chemin, g, B.buf.getvalue())
