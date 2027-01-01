# -*- coding: utf-8 -*-
"""Lumières que le jeu change pendant une animation (.tracm de Violet, Z-A et Légendes Arceus) : joues de Pohmotte qui
s'allument à l'attaque, yeux des Pokémon « de Fer » qui s'éteignent quand ils dorment, lave de Primo-Groudon plus vive...

Le jeu calcule la lumière de chaque couche à l'écran ; nos images sont déjà assemblées. Pour chaque matière qui change,
on cherche dans toutes les animations l'état le plus éloigné du repos (et un deuxième s'il ne va pas dans le même sens),
on fabrique ses images avec le même programme que celles du repos (vers_glb_trinity), et on écrit la part de chaque état
au fil du temps. La page mélange (eclairages3D) ; les autres visionneuses montrent le repos."""
import numpy as np

SEUIL = 0.05
# Déjà réglés à part : œil et fissures de Méga-Darkrai (bascules3D), perles de Méga-Pharamp (règle lumiere_attaque).
A_PART = {'pm0491_51_00': None, 'pm0181_51_00': {'body_b_01'}}
# Voile blanc et ombres que le jeu ne montre pas ainsi au repos : lumière dosée à la main (annotations « lueur_en_combat »)
CRISTAL = ('FresnelEffect',)

def uniforme(mt):
    """Matière sans carte de lumière : « EmissionColor x EmissionIntensity » éclaire toute sa surface (cristaux des
    Méga-Évolutions, diamant de Dialga). Les écrans des Pokémon du Futur ont leurs couches, pas cette lumière."""
    s = mt['shader']
    return (not any('Unlit' in x or 'InsideEmission' in x for x in s) and mt['options'].get('EnableEmissionColorMap') != 'True'
            and (any(x in s for x in CRISTAL) or not mt['f'].get('EmissionIntensity')))

def _utiles(mt, images):
    """Réglages qui comptent pour cette matière : {(réglage, composante ou None)}."""
    U, lym = set(), images.get(mt['textures'].get('LayerMaskMap', {}).get('fichier'))
    plat = any('Unlit' in s for s in mt['shader'])
    if lym is not None:
        for k, c in enumerate(lym.convert('RGBA').split(), 1):
            if c.getextrema()[1] > 8:
                U.update(('BaseColorLayer%d' % k, i) for i in range(3))
                if not plat:
                    U.add(('EmissionIntensityLayer%d' % k, None)); U.update(('EmissionColorLayer%d' % k, i) for i in range(3))
                    # opacité du calque : c'est elle qui éteint les yeux et l'écran de Têtes, Épine, Garde et Vert-de-Fer
                    if (mt['f'].get('EmissionIntensityLayer%d' % k) or 0) > 0.5:
                        U.add(('LayerMaskScale%d' % k, None))
        if mt.get('sixieme_calque') and not plat:
            U.add(('EmissionIntensityLayer5', None)); U.update(('EmissionColorLayer5', i) for i in range(3))
    elif any('FresnelEffect' in s for s in mt['shader']):
        U.update(('BaseColorLayer1', i) for i in range(3))
    if plat or uniforme(mt) or mt['options'].get('EnableEmissionColorMap') == 'True':
        U.add(('EmissionIntensity', None))
    if uniforme(mt) or mt['options'].get('EnableEmissionColorMap') == 'True':
        U.update(('EmissionColor', i) for i in range(3))
    return U

def _repos(mt, cle):
    r, i = cle
    if i is None:
        return float(mt['f'].get(r, 1 if r.startswith('LayerMaskScale') else 0) or 0)
    c = mt['f4'].get(r)
    return None if c is None else float(c[i])

def _pistes(cm, nom, U):
    """{réglage: [(image, valeur)]} d'une matière dans une animation."""
    P = {}
    for r, v in (cm.get('valeurs', {}).get(nom) or {}).items():
        if (r, None) in U and v:
            P[(r, None)] = v
    for r, can in (cm.get('materiaux', {}).get(nom) or {}).items():
        for i in range(3):
            if (r, i) in U and can[i]:
                P[(r, i)] = can[i]
    return P

def _vecteur(val, cles, mt):
    """Lumières (couleur x intensité) et couleurs d'un état, bornées comme dans l'image (0 à 1)."""
    g = lambda r, i=None: val.get((r, i), _repos(mt, (r, i)))
    out = []
    for r in sorted({c[0] for c in cles}):
        if r.startswith('LayerMaskScale'):
            out.append(min(1.0, g(r) or 0))
        elif r.startswith(('EmissionIntensity', 'EmissionColor')):
            n = r.replace('EmissionIntensity', '').replace('EmissionColor', '')
            i_ = g('EmissionIntensity' + n) or 0
            if any('Unlit' in s for s in mt['shader']):
                out.append(i_)
            else:
                out += [min(1.0, (g('EmissionColor' + n, k) if g('EmissionColor' + n, k) is not None else 1.0) * i_) for k in range(3)]
        else:
            out += [g(r, k) for k in range(3) if g(r, k) is not None]
    return np.array(out, np.float64)

def _parts(d, B):
    """Part de chaque état (0 à 1, somme au plus 1) qui retrouve le mieux l'écart d."""
    if len(B) == 1:
        return [float(np.clip(d @ B[0] / (B[0] @ B[0]), 0, 1))]
    a = np.linalg.lstsq(np.array(B).T, d, rcond=None)[0]
    if min(a) < 0:
        k = int(np.argmin(a)); a = np.zeros(2); a[1 - k] = np.clip(d @ B[1 - k] / (B[1 - k] @ B[1 - k]), 0, 1)
    a = np.clip(a, 0, 1)
    return [float(x) for x in a / max(1.0, a.sum())]

def chercher(nom, mats, images, animations, annot):
    """Pose les pistes dans les animations (extras « eclairages ») ; renvoie {matière: [état, ...]}, un état étant
    {(réglage, composante): valeur}."""
    if nom in A_PART and A_PART[nom] is None:
        return {}
    sortie = {}
    for mat, mt in mats.items():
        if mat in A_PART.get(nom, ()) or mat in annot.get('lueur_en_combat', []) or mat in annot.get('opacite_animee', {}):
            continue
        mt = dict(mt, sixieme_calque=mat in annot.get('sixieme_calque', []))
        U = _utiles(mt, images); toutes = []
        for _n, an in animations:
            P = _pistes(an.get('cm') or {}, mat, U)
            P = {c: v for c, v in P.items() if _repos(mt, c) is not None}
            if P:
                toutes.append((an, P))
        # il faut une matière dont la lumière bouge vraiment dans une animation (une valeur fixe n'est qu'un réglage)
        bouge = {c for _a, P in toutes for c, v in P.items() if max(b for _, b in v) - min(b for _, b in v) > SEUIL}
        if not bouge:
            continue
        cles = {c for _a, P in toutes for c in P if c in bouge or any(abs(b - _repos(mt, c)) > SEUIL for _, b in P[c])}
        v0 = _vecteur({}, cles, mt); pts = []
        for an, P in toutes:
            T = sorted({a for c, p in P.items() if c in cles for a, _ in p}) or [0.0]
            ips = float((an.get('cm') or {}).get('ips') or 60); L = []
            for a in T:
                val = {c: float(np.interp(a, [x for x, _ in p], [y for _, y in p])) for c, p in P.items() if c in cles}
                L.append((round(a / ips, 4), val, _vecteur(val, cles, mt) - v0))
            pts.append((an, L))
        tous = [(d, val) for _a, L in pts for _t, val, d in L]
        d1, e1 = max(tous, key=lambda x: float(x[0] @ x[0]))
        if float(np.abs(d1).max()) < SEUIL:
            continue
        B, E = [d1], [e1]
        d2, e2 = max(tous, key=lambda x: float(np.sum((x[0] - _parts(x[0], B)[0] * d1) ** 2)))
        if float(np.abs(d2 - _parts(d2, B)[0] * d1).max()) > 0.2:
            B.append(d2); E.append(e2)
        for an, L in pts:
            v = [_parts(d, B) for _t, _v, d in L]
            if max(max(x) for x in v) < 0.02:
                continue
            t = [x[0] for x in L]
            garde = [i for i in range(len(t)) if i in (0, len(t) - 1) or max(abs(v[i][k] - v[i - 1][k]) + abs(v[i][k] - v[i + 1][k]) for k in range(len(B))) > 0.004]
            an.setdefault('extras_page', {}).setdefault('eclairages', {})[mat] = {'t': [t[i] for i in garde], 'v': [[round(x, 4) for x in v[i]] for i in garde]}
        sortie[mat] = E
    return sortie

def poser(etats, mats, normaux):
    """Attache les états aux matières (« normaux » : matières de la version normale). En chromatique, une couleur propre
    au chromatique n'est pas remplacée par celle de la version normale."""
    for mat, E in etats.items():
        if mat not in mats:
            continue
        mt, L = mats[mat], []
        for e in E:
            f, f4 = {}, {}      # seulement ce qui change : le reste suit la matière (couleurs corrigées sur HOME comprises)
            for (r, i), x in e.items():
                if i is None:
                    f[r] = x
                elif r in mt['f4'] and (mats is normaux or max(abs(a - b) for a, b in zip(mt['f4'][r][:3], normaux[mat]['f4'].get(r, mt['f4'][r])[:3])) < 0.02):
                    f4.setdefault(r, list(mt['f4'][r]))[i] = x
            L.append({'f': f, 'f4': f4, 'teinte': any(k.startswith('BaseColor') for k, _i in e)})
        mt['eclairages'] = L

def images_etat(mt, etat, V, images):
    """(couleur ou None, lumière, assombrir) d'un état. « assombrir » : l'alpha de la lumière dit de combien la matière
    s'allume en plus du repos ; là, sa couleur s'efface devant la lumière (sinon, sur du blanc, on ne verrait rien)."""
    from PIL import Image
    m2 = dict(mt, f=dict(mt['f'], **etat['f']), f4=dict(mt['f4'], **etat['f4'])); m2.pop('eclairages', None)
    lerp = mt['options'].get('EnableLerpBaseColorEmission') == 'True'      # le jeu met déjà la lumière à la place de la couleur
    plat = any('Unlit' in x for x in mt['shader'])
    couleur = V.couleur_base(m2, images).convert('RGB') if lerp or plat or etat['teinte'] else None
    etat = m2
    if plat:
        k = float(etat['f'].get('EmissionIntensity', 1) or 0) / max(float(mt['f'].get('EmissionIntensity', 1) or 1), 1e-3)
        a = np.clip((np.asarray(couleur).astype(np.float32) / 255) ** 2.2 * k, 0, 1) ** (1 / 2.2)
        return Image.fromarray((a * 255).astype(np.uint8), 'RGB'), None, False
    e0, e1 = V._lumiere(mt, images), V._lumiere(m2, images)
    if uniforme(mt) and e1 is None:
        gain = float(etat['f'].get('EmissionIntensity', 0) or 0) - float(mt['f'].get('EmissionIntensity', 0) or 0)
        if gain > 0.01:
            c = np.clip(np.array(etat['f4'].get('EmissionColor', (1, 1, 1))[:3], np.float32) * gain, 0, 1) ** (1 / 2.2)
            return couleur, Image.new('RGBA', (4, 4), tuple(int(x * 255) for x in c) + (255,)), False
    if e1 is None:
        return couleur, Image.new('RGBA', (4, 4), (0, 0, 0, 0)), True
    h, w = e1.shape[:2]
    e0 = np.zeros_like(e1) if e0 is None else V._taille(e0, w, h)
    plus = np.clip((np.clip(e1, 0, 1) - np.clip(e0, 0, 1)).max(-1), 0, 1)
    im = np.dstack([np.clip(e1, 0, 1) ** (1 / 2.2), np.ones((h, w), np.float32) if lerp else plus])
    return couleur, Image.fromarray((im * 255).astype(np.uint8), 'RGBA'), not lerp
