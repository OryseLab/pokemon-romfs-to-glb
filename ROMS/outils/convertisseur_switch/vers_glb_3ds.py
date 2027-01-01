# Écriture .glb des modèles 3DS : on traduit le modèle GFL2 dans la même
# structure que les modèles d'Épée, puis on réutilise vers_glb.py (squelette,
# peau, textures en miroir, animations, visibilité...).
import numpy as np
from PIL import Image
import gfl2
import vers_glb

# répétition 3DS (0 bord, 1 bord coloré, 2 répéter, 3 miroir) -> codes Épée
_WRAP = {0: 1, 1: 1, 2: 0, 3: 2}

def _uv_maya(echelle, rot, trans):
    """Transformation de texture « Maya » de la 3DS (formule de SPICA) traduite
    en échelle + décalage, la forme qu'attend vers_glb (u' = u·échelle + décalage).
    La rotation est presque toujours nulle chez les Pokémon : seul son effet
    sur le décalage est gardé."""
    sx, sy = echelle
    sa, ca = np.sin(rot), np.cos(rot)
    return {'ColorUVScaleU': sx, 'ColorUVScaleV': sy,
            'ColorUVTranslateU': sx * ((0.5 * sa - 0.5 * ca) + 0.5 - trans[0]),
            'ColorUVTranslateV': sy * ((-0.5 * sa - 0.5 * ca) + 0.5 - trans[1])}

def _transfo(u):
    return (tuple(np.round(u['echelle'], 4)), round(float(u['rotation']), 4),
            tuple(np.round(u['translation'], 4)), tuple(u['wrap']))

def _maya_affine(u):
    """(sx, sy, tx, ty) : u' = sx·(u − tx), v' = sy·(v − ty) (rotation nulle)."""
    (sx, sy), (tx, ty) = u['echelle'], u['translation']
    return sx, sy, tx, ty

def _replier(x, mode):
    """Coordonnée de texture -> [0, 1) selon la répétition 3DS (3 miroir, 2 répéter, sinon bord)."""
    if mode == 3:
        r = np.mod(x, 2.0)
        return np.where(r > 1, 2 - r, r)
    if mode == 2:
        return np.mod(x, 1.0)
    return np.clip(x, 0, 1)

def _reechantillonner(a_k, u_k, u_p, forme, emprise, decalages):
    """Texture d'une unité placée autrement (masque de l'œil...), recopiée dans
    l'espace de la texture principale : pour chaque pixel de la principale, on
    cherche le point du maillage (UV d'origine, dans l'emprise du matériau) qui
    l'affiche, pour la position de repos et chaque décalage animé, puis on lit
    l'autre texture à cet endroit. Pixels jamais affichés : valeur neutre (1)."""
    h, w = forme
    sx, sy, tx0, ty0 = _maya_affine(u_p)
    (umin, vmin), (umax, vmax) = emprise
    mu = 0.02 * max(umax - umin, 1e-3); mv = 0.02 * max(vmax - vmin, 1e-3)
    fu = (np.arange(w) + 0.5) / w
    fv = 1 - (np.arange(h) + 0.5) / h          # ligne 0 = haut de l'image
    FU, FV = np.meshgrid(fu, fv)
    U = np.full(forme, np.nan); V = np.full(forme, np.nan)
    def candidats(f, mode):
        if mode == 3:
            return [2 * n + f for n in range(-8, 8)] + [2 * n + 2 - f for n in range(-8, 8)]
        if mode == 2:
            return [n + f for n in range(-16, 16)]
        return [f]
    for tx, ty in decalages:
        for cu in candidats(FU, u_p['wrap'][0]):
            ru = cu / sx + tx if sx else np.full(forme, np.nan)
            ok_u = (ru >= umin - mu) & (ru <= umax + mu)
            if not ok_u.any():
                continue
            for cv in candidats(FV, u_p['wrap'][1]):
                rv = cv / sy + ty if sy else np.full(forme, np.nan)
                ok = ok_u & (rv >= vmin - mv) & (rv <= vmax + mv) & np.isnan(U)
                if ok.any():
                    U[ok] = ru[ok]; V[ok] = rv[ok]
    sxk, syk, txk, tyk = _maya_affine(u_k)
    hk, wk = a_k.shape[:2]
    out = np.ones(forme + (4,), np.float32)
    trouve = ~np.isnan(U)
    # seuls les pixels qui ont une position sont calculés (évite les
    # avertissements « invalid value encountered in cast » sur les autres)
    su = _replier(sxk * (U[trouve] - txk), u_k['wrap'][0])
    sv = _replier(syk * (V[trouve] - tyk), u_k['wrap'][1])
    col = np.clip((su * wk).astype(int), 0, wk - 1)
    lig = np.clip(((1 - sv) * hk).astype(int), 0, hk - 1)
    out[trouve] = a_k[lig, col].astype(np.float32) / 255
    return out

def _par_second_uv(a_k, u_k, u_p, forme, m, nom_m):
    """Texture posée sur les 2es coordonnées (rayures de Grotadmorv d'Alola), recopiée dans l'espace de la texture
    principale en suivant chaque triangle. None si le dépliage principal ne s'y prête pas."""
    h, w = forme
    a_uv = {0: gfl2.UV0, 1: gfl2.UV0 + 1, 2: gfl2.UV0 + 2}
    kp, kk = a_uv.get(u_p.get('source_uv', 0)), a_uv.get(u_k.get('source_uv', 0))
    if kp is None or kk is None or u_p['rotation'] or u_k['rotation']:
        return None
    sx, sy, tx, ty = _maya_affine(u_p)
    sxk, syk, txk, tyk = _maya_affine(u_k)
    som, pris = np.zeros(forme + (4,), np.float32), np.zeros(forme, bool)
    hk, wk = a_k.shape[:2]
    for me in m['maillages']:
        for sm in me['sous']:
            if sm['materiau'] != nom_m or not len(sm['indices']) or kp not in sm['v'] or kk not in sm['v']:
                continue
            P = sm['v'][kp][:, :2].astype(float)
            Q = sm['v'][kk][:, :2].astype(float)
            X = np.stack([sx * (P[:, 0] - tx) * w, (1 - sy * (P[:, 1] - ty)) * h], 1)
            for t in np.asarray(sm['indices']).reshape(-1, 3):
                A, B, C = X[t]
                # même case de répétition que le triangle
                d0 = np.floor(X[t].mean(0) / (w, h)) * (w, h)
                A, B, C = A - d0, B - d0, C - d0
                x0, y0 = np.maximum(np.floor(np.minimum(np.minimum(A, B), C)).astype(int) - 1, 0)
                x1, y1 = np.maximum(np.maximum(A, B), C)
                x1, y1 = min(int(x1) + 2, w), min(int(y1) + 2, h)
                aire = (B[0] - A[0]) * (C[1] - A[1]) - (B[1] - A[1]) * (C[0] - A[0])
                if x1 <= x0 or y1 <= y0 or abs(aire) < 1e-9:
                    continue
                gx, gy = np.meshgrid(np.arange(x0, x1) + .5, np.arange(y0, y1) + .5)
                b = ((gx - A[0]) * (C[1] - A[1]) - (gy - A[1]) * (C[0] - A[0])) / aire
                c = ((B[0] - A[0]) * (gy - A[1]) - (B[1] - A[1]) * (gx - A[0])) / aire
                marge = 1.0 / max(abs(aire) ** .5, 1.0)          # déborde d'un pixel : pas de couture
                ok = (b >= -marge) & (c >= -marge) & (b + c <= 1 + marge)
                dedans = (b >= 0) & (c >= 0) & (b + c <= 1)
                ok &= dedans | ~pris[y0:y1, x0:x1]
                if not ok.any():
                    continue
                q = Q[t[0]] * (1 - b - c)[ok][:, None] + Q[t[1]] * b[ok][:, None] + Q[t[2]] * c[ok][:, None]
                su = _replier(sxk * (q[:, 0] - txk), u_k['wrap'][0])
                sv = _replier(syk * (q[:, 1] - tyk), u_k['wrap'][1])
                L_, C_ = gy[ok].astype(int), gx[ok].astype(int)
                som[L_, C_] = a_k[np.clip(((1 - sv) * hk).astype(int), 0, hk - 1), np.clip((su * wk).astype(int), 0, wk - 1)] / 255.
                pris[L_, C_] = True
    if not pris.any():
        return None
    for _ in range(6):                                       # bords des îlots : couleur du voisin
        for ax, pas in ((0, 1), (0, -1), (1, 1), (1, -1)):
            v, d = np.roll(pris, pas, ax), np.roll(som, pas, ax)
            n = v & ~pris
            som[n] = d[n]
            pris |= n
    som[~pris] = 1.0
    return som

def _emprise(m, nom_m):
    """Rectangle des UV d'origine des sommets qui utilisent ce matériau."""
    pts = []
    for me in m['maillages']:
        for sm in me['sous']:
            if sm['materiau'] == nom_m and gfl2.UV0 in sm['v'] and len(sm['indices']):
                pts.append(sm['v'][gfl2.UV0][np.unique(sm['indices']), :2])
    if not pts:
        return None
    p = np.concatenate(pts)
    return (p.min(0), p.max(0))

def cuire(m, textures_brutes, animations=()):
    """Applique les combineurs (TexEnv) de chaque matériau : la texture de
    couleur du .glb devient celle que le jeu affiche (avant éclairage).
    Renvoie les textures, complétées des textures « cuites ». Chaque matériau
    reçoit 'principale' (unité dont on garde la transformation d'UV) et
    'texture_finale'."""
    import texenv
    shaders = m.get('shaders') or {}
    tex = dict(textures_brutes)
    cache = {}
    def tableau(nom):
        if nom not in cache:
            w, h, b = textures_brutes[nom]
            cache[nom] = np.frombuffer(b, np.uint8).reshape(h, w, 4)
        return cache[nom]
    # couleur des sommets de chaque matériau, quand elle est constante
    # (attribut 3 du GPU) : sert au calcul exact des enveloppes de flammes
    couleurs_sommets = {}
    for me in m.get('maillages', []):
        for sm in me['sous']:
            c = sm['v'].get(3) if isinstance(sm.get('v'), dict) else None
            if c is not None and len(c):
                couleurs_sommets.setdefault(sm['materiau'], []).append(np.asarray(c, np.float32))
    # Réservé aux enveloppes à pochoir (flammes, fumée) : ailleurs, la couleur
    # des sommets reste mise de côté comme avant (sinon les lignes lumineuses
    # de Méga-Rayquaza, alpha des sommets 0,05, devenaient invisibles).
    import pochoir
    enveloppes = {n for n, mt_ in m['materiaux'].items() if pochoir._role(mt_)[0] == 'enveloppe'}
    primaires = {}
    for nom_m, cs in couleurs_sommets.items():
        c = np.concatenate(cs)
        if nom_m in enveloppes and np.ptp(c, 0).max() < 1e-3:
            primaires[nom_m] = c[0]
    for nom_m, mt in m['materiaux'].items():
        unites = {u['unite']: u for u in mt['unites']}
        mt['principale'] = mt['unites'][0]['unite'] if mt['unites'] else 0
        mt['texture_finale'] = mt['unites'][0]['texture'] if mt['unites'] else None
        # les modèles BCH (Saphir Alpha) n'ont pas de shader GFL2 : rien à cuire
        sh = shaders.get(mt.get('frag')) or shaders.get(mt.get('shader'))
        if sh is None:
            continue
        try:
            # 1) quelles unités servent vraiment à la couleur ?
            essai = {k: np.full((1, 1, 4), 0.5, np.float32) for k in unites}
            _r, utilisees, en_couleur = texenv.evaluer(sh, mt['constantes'], mt['assign'], essai, (1, 1),
                                                       primaires.get(nom_m))
            spatiales = [k for k in utilisees if unites[k]['texture'] in textures_brutes
                         and not unites[k]['texture'].lower().startswith('dummy')
                         and tableau(unites[k]['texture']).shape[0] * tableau(unites[k]['texture']).shape[1] > 64]
            # texture principale : la plus fine de celles qui donnent la couleur
            # (jamais une normal map « Nor », qui ne sert qu'à l'éclairage)
            candidates = [k for k in spatiales if k in en_couleur and 'nor' not in unites[k]['texture'].lower()]
            if not candidates and nom_m in enveloppes:
                # textures qui ne servent qu'au dosage (alpha) entre des couleurs
                # constantes (enveloppes de flammes : orange <-> jaune) : elles
                # dessinent quand même la couleur, on les garde en entier
                candidates = [k for k in spatiales if 'nor' not in unites[k]['texture'].lower()]
            if candidates:
                p = max(candidates, key=lambda k: tableau(unites[k]['texture']).size)
            else:
                p = mt['principale']
            ref = tableau(unites[p]['texture']) if p in unites and unites[p]['texture'] in textures_brutes else None
            forme = ref.shape[:2] if ref is not None and p in candidates else (4, 4)
            emprise = _emprise(m, nom_m)
            # positions de la texture principale : repos + décalages des animations
            # (expressions), pour que le masque suive chaque position
            u_p = unites.get(p)
            decalages = []
            if u_p is not None:
                decalages.append(tuple(u_p['translation']))
                for _n, an in animations:
                    pis = an.get('materiaux', {}).get(nom_m, {})
                    tu = pis.get('TU%d' % p, pis.get('TU') if p == 0 else None)
                    tv = pis.get('TV%d' % p, pis.get('TV') if p == 0 else None)
                    if tu is None and tv is None:
                        continue
                    xs = np.round(tu[1], 4) if tu is not None else [u_p['translation'][0]]
                    ys = np.round(tv[1], 4) if tv is not None else [u_p['translation'][1]]
                    n_ = max(len(xs), len(ys))
                    for i in range(n_):
                        d = (float(xs[min(i, len(xs) - 1)]), float(ys[min(i, len(ys) - 1)]))
                        if d not in decalages:
                            decalages.append(d)
            # 2) toutes les textures à la même taille ; une texture placée autrement
            #    (autre échelle/décalage) est remplacée par sa couleur moyenne
            entrees = {}
            for k in utilisees:
                nom_t = unites[k]['texture']
                if nom_t not in textures_brutes:
                    continue
                a = tableau(nom_t)
                if k in spatiales and p in candidates and _transfo(unites[k]) == _transfo(unites[p]):
                    if a.shape[:2] != forme:
                        a = np.asarray(Image.fromarray(a, 'RGBA').resize((forme[1], forme[0]), Image.BILINEAR))
                    entrees[k] = a.astype(np.float32) / 255
                elif (k in spatiales and p in candidates and emprise is not None
                      and unites[k].get('mapping', 0) == 0 and unites[p].get('mapping', 0) == 0
                      and unites[k].get('source_uv', 0) == unites[p].get('source_uv', 0)):
                    # texture placée autrement (masque qui découpe l'iris à la forme
                    # de l'œil...) : recopiée point par point dans l'espace de la principale
                    entrees[k] = _reechantillonner(a, unites[k], unites[p], forme, emprise, decalages)
                elif (k in spatiales and p in candidates and k in en_couleur and 'nor' not in nom_t.lower() and len(decalages) <= 1
                      and unites[k].get('mapping', 0) == 0 and unites[p].get('mapping', 0) == 0
                      and unites[k].get('source_uv', 0) != unites[p].get('source_uv', 0)
                      and _par_second_uv(a, unites[k], unites[p], forme, m, nom_m) is not None):
                    entrees[k] = _par_second_uv(a, unites[k], unites[p], forme, m, nom_m)
                else:
                    # texture placée autrement et sans emprise connue : on prend sa
                    # couleur moyenne, et un alpha neutre (1) : c'est souvent un
                    # masque (« EyeNor » qui découpe l'iris de Bulbizarre) dont la
                    # moyenne rendrait tout transparent. Normal map : neutre aussi.
                    moy = a.reshape(-1, 4).mean(0) / 255
                    if 'nor' in nom_t.lower():
                        moy = np.ones(4)
                    moy[3] = 1.0
                    entrees[k] = np.broadcast_to(moy, forme + (4,)).astype(np.float32)
            res, _u, _c = texenv.evaluer(sh, mt['constantes'], mt['assign'], entrees, forme, primaires.get(nom_m))
            res8 = (res * 255 + 0.5).astype(np.uint8)
            if ref is not None and p in candidates and ref.shape == res8.shape and \
                    np.abs(ref.astype(int) - res8).max() <= 2:
                mt['principale'] = p; mt['texture_finale'] = unites[p]['texture']
                continue  # le jeu affiche la texture telle quelle
            nom_c = '%s__%s' % (unites[p]['texture'] if p in unites else 'couleur', nom_m)
            tex[nom_c] = (forme[1], forme[0], res8.tobytes())
            mt['principale'] = p if p in unites else mt['principale']
            mt['texture_finale'] = nom_c
        except Exception as e:
            print('   cuisson impossible pour %s : %s' % (nom_m, e))
    # Mélange additif (lueurs : plaques de Zygarde, effets « Inc ») : le glTF ne
    # sait pas additionner. Approximation : matériau lumineux (sans ombre), dont
    # la transparence vaut la luminosité (noir = invisible, comme une lueur).
    for nom_m, mt in m['materiaux'].items():
        f = (mt.get('ops') or {}).get('fonction_melange', (1, 0))
        nom_t = mt.get('texture_finale')
        if f[1] == 1 and f != (0, 1) and nom_t in tex:
            w, h, b = tex[nom_t]
            a = np.frombuffer(b, np.uint8).reshape(h, w, 4).astype(np.float32) / 255
            rgb = a[..., :3] * (a[..., 3:4] if f[0] == 6 else 1)   # SrcAlpha × couleur
            alpha = rgb.max(-1, keepdims=True)
            rgb_n = np.where(alpha > 1e-4, rgb / np.maximum(alpha, 1e-4), 0)
            res = (np.concatenate([rgb_n, alpha], -1) * 255 + 0.5).astype(np.uint8)
            nom_l = nom_t + '__lumiere'
            tex[nom_l] = (w, h, res.tobytes())
            mt['texture_finale'] = nom_l
            mt['lumineux'] = True
    # Mélange multiplicatif (couleur de l'image déjà dessinée × texture : bave de Tadmorv) : le glTF ne sait pas
    # multiplier. Un voile noir dont l'opacité vaut ce que la texture retire donne le même assombrissement.
    for nom_m, mt in m['materiaux'].items():
        nom_t = mt.get('texture_finale')
        if (mt.get('ops') or {}).get('fonction_melange') in ((4, 0), (0, 2)) and nom_t in tex:
            w, h, b = tex[nom_t]
            a = np.frombuffer(b, np.uint8).reshape(h, w, 4)
            res = np.zeros_like(a)
            res[..., 3] = 255 - a[..., :3].astype(float).mean(-1)
            tex[nom_t + '__multiplie'] = (w, h, res.tobytes())
            mt['texture_finale'], mt['multiplie'] = nom_t + '__multiplie', True
    # alpha réellement présent dans la texture finale : un matériau déclaré
    # transparent mais entièrement opaque (corps d'Ectoplasma) reste opaque,
    # sinon les visionneuses le trient mal (morceaux qui passent devant)
    for mt in m['materiaux'].values():
        nom_t = mt.get('texture_finale')
        if nom_t in tex:
            w, h, b = tex[nom_t]
            mt['alpha_opaque'] = int(np.frombuffer(b, np.uint8).reshape(-1, 4)[:, 3].min()) >= 250
        # Masque projeté selon la vue (« ...ParasMask », Paras et Aéromite) : c'est lui, et non
        # la texture, qui rend le blanc de l'œil transparent. Remplacé avant par « opaque ».
        for u in mt['unites']:
            if u.get('mapping', 0) == 2 and 'Mask' in u['texture'] and u['texture'] in textures_brutes \
                    and (mt.get('ops') or {}).get('fonction_melange') == (6, 7):
                w, h, b = textures_brutes[u['texture']]
                mt['masque_vue'] = np.frombuffer(b, np.uint8).reshape(h, w, 4)[..., 0]
                mt['alpha_opaque'] = False
    return tex

def anims_vers_epee(m, animations):
    """Les pistes de défilement (yeux, bouche) du jeu 3DS donnent la translation
    brute ; on la convertit en décalage comme pour la pose de repos."""
    out = []
    for nom, an in animations:
        mats = {}
        for nom_m, p in an['materiaux'].items():
            mt = m['materiaux'].get(nom_m)
            if mt is None or not mt['unites']:
                continue
            k = mt.get('principale', mt['unites'][0]['unite'])
            # Flammes (FireCore, FireSten) : la texture affichée est calculée à partir de
            # plusieurs unités, et l'unité « principale » n'a pas de piste. Le jeu fait glisser
            # les unités 0 et 1 : on prend la première unité qui bouge (sinon tout était perdu).
            if not any(('TU%d' % k) in p or ('TV%d' % k) in p for _ in [0]):
                # Jamais l'unité du RELIEF (« ..EyeNor.tga ») : elle a son propre décalage. Prise pour
                # la couleur, elle glissait pupilles et contour d'un quart de texture (Coxy, Gruikui,
                # Feunnec, Grenousse, Vipélierre... dans une partie de leurs animations).
                k = next((u['unite'] for u in sorted(mt['unites'], key=lambda u: u['unite'])
                          if 'Nor' not in str(u.get('texture') or '') and (('TU%d' % u['unite']) in p or ('TV%d' % u['unite']) in p)), k)
            u0 = next((u for u in mt['unites'] if u['unite'] == k), mt['unites'][0])
            p = {'TU': p.get('TU%d' % k, p.get('TU') if k == 0 else None),
                 'TV': p.get('TV%d' % k, p.get('TV') if k == 0 else None)}
            p = {c: v for c, v in p.items() if v is not None}
            v = {}
            if 'TU' in p:
                t, x = p['TU']
                v['ColorUVTranslateU'] = (t, np.array([_uv_maya(u0['echelle'], u0['rotation'], (xx, 0))['ColorUVTranslateU'] for xx in x], np.float32))
            if 'TV' in p:
                t, x = p['TV']
                v['ColorUVTranslateV'] = (t, np.array([_uv_maya(u0['echelle'], u0['rotation'], (0, xx))['ColorUVTranslateV'] for xx in x], np.float32))
            if v:
                mats[nom_m] = v
        # Animation de flamme du jeu (200 images, aucune piste d'os, seulement le défilement
        # des matériaux de flamme) : le jeu la joue en boucle par-dessus tout le reste.
        # Jamais les yeux ni la bouche, quel que soit le début du nom (« AEye », « LIris ») : l'animation
        # sans os qui passe toutes leurs cases en revue tournait sans arrêt (Grenousse, Croâporal,
        # Lucario, Baudrive... : blanc des yeux jaune remplacé par la case « yeux fermés »).
        corps_ = {n_: v_ for n_, v_ in mats.items() if not any(x_ in n_.lower() for x_ in ('eye', 'iris', 'mouth'))}
        perm = not an.get('os') and bool(corps_)
        if perm:
            mats = corps_
        out.append((nom, dict(an, materiaux=mats, permanente=perm)))
    return out

def vers_mod(m):
    os_ = [dict(o, skin=True) for o in m['os']]
    noms_tex, mats, index_mat = [], [], {}
    def tex(nom):
        if nom not in noms_tex:
            noms_tex.append(nom)
        return noms_tex.index(nom)
    for nom, mt in m['materiaux'].items():
        k = mt.get('principale')
        u0 = next((u for u in mt['unites'] if u['unite'] == k), mt['unites'][0] if mt['unites'] else None)
        textures, val = [], {}
        if u0:
            textures.append({'sampler': 'Col0Tex', 'index': tex(mt.get('texture_finale') or u0['texture']),
                             'wrap': (_WRAP.get(u0['wrap'][0], 0), _WRAP.get(u0['wrap'][1], 0))})
            val = _uv_maya(u0['echelle'], u0['rotation'], u0['translation'])
        index_mat[nom] = len(mats)
        # toutes les unités de texture du jeu (gardées dans « extras » du .glb)
        for u in mt['unites']:
            textures.append({'sampler': 'Unite%d' % u['unite'], 'index': tex(u['texture']),
                             'wrap': (_WRAP.get(u['wrap'][0], 0), _WRAP.get(u['wrap'][1], 0)),
                             'unite': u['unite'], 'echelle': u['echelle'], 'rotation': u['rotation'],
                             'translation': u['translation'], 'mapping': u.get('mapping', 0),
                             'source_uv': u.get('source_uv', 0)})
        # transparence et faces cachées, d'après les réglages du GPU du matériau :
        # mélange SrcAlpha/1-SrcAlpha ou additif -> transparent ; test alpha -> découpé
        ops = mt.get('ops') or {}
        sw, it = {}, {}
        if mt.get('alpha_opaque'):
            pass  # aucune transparence dans la texture : rendu opaque
        elif ops.get('fonction_melange', (1, 0)) in ((6, 7), (6, 1), (4, 1), (1, 1)) or mt.get('multiplie'):
            it['BlendMode'] = 1
        elif ops.get('alpha_test'):
            sw['TextureAlphaTestEnable'] = True
        # GPU 3DS : 0 aucune face cachée, 2 faces arrière cachées ; traduit dans
        # la convention d'Épée lue par vers_glb.py (2 = deux faces, 0 = une seule)
        it['CullMode'] = 2 if ops.get('culling', 2) == 0 else 0
        sh = (m.get('shaders') or {}).get(mt.get('frag')) or (m.get('shaders') or {}).get(mt.get('shader'))
        jeu = {'shader': mt.get('shader'), 'shader_fragment': mt.get('frag'),
               'couleurs_constantes': mt.get('constantes'), 'attribution_constantes': mt.get('assign'),
               'rendu': mt.get('ops'), 'texture_couleur_calculee': mt.get('texture_finale')}
        if sh:
            # étapes des combineurs (TexEnv) du GPU 3DS, telles que dans le jeu
            jeu['combineurs'] = {'etapes': sh[0], 'maj_tampon': sh[1], 'couleur_tampon': sh[2]}
        if mt.get('lumineux'):
            it['BlendMode'] = 1   # lueur : toujours transparente là où elle est sombre
        mats.append({'nom': nom, 'masque_vue': mt.get('masque_vue'), 'textures': textures, 'switch': {}, 'val': val, 'col': {},
                     'common_sw': sw, 'common_int': it, 'jeu': jeu, 'lumineux': mt.get('lumineux', False),
                     'sans_ombre': mt.get('sans_ombre', False)})
    maillages = []
    for me in m['maillages']:
        # tous les sous-maillages d'un morceau dans un seul maillage : la
        # visibilité animée cache le morceau entier (fleur de Magearna...)
        morceaux = []
        for sm in me['sous']:
            v = sm['v']
            if gfl2.POS not in v or len(sm['indices']) == 0:
                continue
            n = len(v[gfl2.POS])
            pal = sm['palette'] or [0]
            j = v.get(gfl2.BIDX, np.zeros((n, 4), np.float32)).astype(np.int64)
            w = v.get(gfl2.BWGT, np.tile([[1, 0, 0, 0]], (n, 1))).astype(np.float32)
            if j.shape[1] < 4: j = np.pad(j, ((0, 0), (0, 4 - j.shape[1])))
            if w.shape[1] < 4: w = np.pad(w, ((0, 0), (0, 4 - w.shape[1])))
            # index de la palette du sous-maillage -> numéro d'os du squelette
            valide = (j >= 0) & (j < len(pal))
            jg = np.where(valide, np.array(pal)[np.clip(j, 0, len(pal) - 1)], 0)
            w = np.where(valide, w, 0)
            vv = {'POS': v[gfl2.POS][:, :3], 'NRM': v.get(gfl2.NRM, np.tile([[0, 1, 0]], (n, 1)))[:, :3],
                  'UV0': v.get(gfl2.UV0, np.zeros((n, 2), np.float32))[:, :2],
                  'JOINTS': jg.astype(np.float32), 'WEIGHTS': w}
            mi = index_mat.get(sm['materiau'], 0)
            morceaux.append((vv, mi, sm['indices']))
        if not morceaux:
            continue
        vv = {k: np.concatenate([mc[0][k] for mc in morceaux]).astype(np.float32) for k in morceaux[0][0]}
        polys, dec = [], 0
        for v_, mi, ind in morceaux:
            polys.append((mi, (ind + dec).astype(np.uint32)))
            dec += len(v_['POS'])
        if dec > 65535:
            raise ValueError('morceau trop gros pour des index 16 bits')
        maillages.append({'v': vv, 'polys': [(mi, f.astype(np.uint16)) for mi, f in polys],
                          'os_groupe': 0, 'nom': me['nom']})
    # pose de repos : la 1re animation de combat (attente)
    return {'textures': noms_tex, 'materiaux': mats, 'maillages': maillages, 'os': os_,
            'attente': 'combat_00'}

def ecrire(m, textures_brutes, chemin, animations=()):
    # flammes et effets à pochoir (cœur + enveloppe) : voir pochoir.py.
    # Appelé ici car il faut la taille des textures ; sans effet au 2e appel
    # (shiny), le modèle étant déjà transformé.
    import pochoir
    ch = pochoir.appliquer(m, textures_brutes)
    if ch:
        m['pochoirs'] = ch
    textures_brutes = cuire(m, textures_brutes, animations)
    mod = vers_mod(m)
    # pose de repos : la 1re animation (l'attente de combat)
    if animations:
        mod['attente'] = animations[0][0]
    imgs = {nom: Image.frombytes('RGBA', (w, h), rgba) for nom, (w, h, rgba) in textures_brutes.items()}
    vers_glb.ecrire(mod, imgs, chemin, animations=anims_vers_epee(m, animations))
