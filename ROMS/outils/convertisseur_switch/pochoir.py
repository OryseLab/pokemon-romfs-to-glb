# -*- coding: utf-8 -*-
# Flammes des modèles 3DS (Ultra-Soleil/Lune, Saphir Alpha) : « pochoir ».
#
# Dans le jeu, une flamme est faite de deux maillages :
#   - un CŒUR (FireCore...) dessiné d'une couleur bidon (vert olive), qui
#     écrit une valeur N dans le tampon de pochoir (stencil) de l'écran ;
#   - une ENVELOPPE (FireSten...), plus grande, qui porte la vraie couleur de
#     la flamme mais n'est dessinée QUE là où le pochoir vaut N, c'est-à-dire
#     dans la silhouette du cœur.
# Le joueur voit donc la forme du cœur avec l'apparence de l'enveloppe.
# Le glTF ne connaît pas le pochoir : sans ce module, l'enveloppe entière était
# dessinée, opaque, et cachait le corps (grosses ailes blanches de Sulfura).
#
# Ici : chaque cœur prend le matériau de son enveloppe (même valeur N), avec
# les coordonnées de texture et la couleur des sommets relevées au point le
# plus proche de l'enveloppe ; l'enveloppe est retirée. Le squelette du cœur
# ne change pas. Les réglages viennent des registres du GPU lus par gfl2.py
# (0x105 test de pochoir, 0x106 opérations).
import numpy as np
from vers_glb import coque_inversee

TOUJOURS, EGAL = 1, 2     # fonctions de test du pochoir (PICA200)
REMPLACER = 2             # opération quand le test de profondeur passe

# attributs de sommets du GPU (voir gfl2.py) : 0 position, 3 couleur, 4-6 UV
POS, COULEUR, UVS = 0, 3, (4, 5, 6)


def _role(mt):
    """'tampon' (écrit N), 'enveloppe' (dessinée où pochoir == N) ou None."""
    p = (mt.get('ops') or {}).get('pochoir')
    if not p or not p.get('actif'):
        return None, None
    op = (mt.get('ops') or {}).get('pochoir_op') or (0, 0, 0)
    if p['fonction'] == TOUJOURS and op[2] == REMPLACER:
        return 'tampon', p['reference']
    if p['fonction'] == EGAL:
        return 'enveloppe', p['reference']
    return None, None


def _plus_proches(points, tri):
    """Pour chaque point : indice du triangle le plus proche et coordonnées
    barycentriques du point projeté (méthode de C. Ericson)."""
    a, b, c = tri[:, 0], tri[:, 1], tri[:, 2]
    p = points[:, None, :]
    ab, ac, ap = b - a, c - a, p - a
    d1 = (ab * ap).sum(-1); d2 = (ac * ap).sum(-1)
    bp = p - b; d3 = (ab * bp).sum(-1); d4 = (ac * bp).sum(-1)
    cp = p - c; d5 = (ab * cp).sum(-1); d6 = (ac * cp).sum(-1)
    va = d3 * d6 - d5 * d4; vb = d5 * d2 - d1 * d6; vc = d1 * d4 - d3 * d2
    den = np.where(np.abs(va + vb + vc) < 1e-12, 1e-12, va + vb + vc)
    v = vb / den; w = vc / den
    # cas des bords et des sommets
    def bary(u_, v_, w_):
        return np.stack([u_, v_, w_], -1)
    res = bary(1 - v - w, v, w)
    z = np.zeros_like(d1); o = np.ones_like(d1)
    m = (d1 <= 0) & (d2 <= 0); res[m] = bary(o, z, z)[m]
    m = (d3 >= 0) & (d4 <= d3); res[m] = bary(z, o, z)[m]
    m = (d6 >= 0) & (d5 <= d6); res[m] = bary(z, z, o)[m]
    t = np.clip(d1 / np.where(np.abs(d1 - d3) < 1e-12, 1e-12, d1 - d3), 0, 1)
    m = (vc <= 0) & (d1 >= 0) & (d3 <= 0); res[m] = bary(1 - t, t, z)[m]
    t = np.clip(d2 / np.where(np.abs(d2 - d6) < 1e-12, 1e-12, d2 - d6), 0, 1)
    m = (vb <= 0) & (d2 >= 0) & (d6 <= 0); res[m] = bary(1 - t, z, t)[m]
    t = np.clip((d4 - d3) / np.where(np.abs((d4 - d3) + (d5 - d6)) < 1e-12, 1e-12, (d4 - d3) + (d5 - d6)), 0, 1)
    m = (va <= 0) & ((d4 - d3) >= 0) & ((d5 - d6) >= 0); res[m] = bary(z, 1 - t, t)[m]
    proj = res[..., 0:1] * a + res[..., 1:2] * b + res[..., 2:3] * c
    dist = ((proj - p) ** 2).sum(-1)
    k = dist.argmin(1)
    return k, res[np.arange(len(points)), k]


def _bidon(mt, textures):
    """Vrai si le matériau n'a pas de vraie texture (vide « Dummy », ou toute
    petite image d'une couleur) : c'est un pur tampon que le joueur ne voit
    pas (cœur vert olive de Sulfura, sphère de Fantominus). Un tampon qui a
    une vraie texture (corps et yeux de Fantominus) garde son apparence."""
    for u in mt.get('unites', []):
        nom = u['texture']
        if nom.lower().startswith('dummy') or nom.lower().endswith('nor.tga'):
            continue
        if textures is None:
            return False
        if nom not in textures:
            # texture commune absente du paquet du Pokémon (« FireCoreA1.tga »
            # de Simiabraz) : elle ne peut pas donner d'apparence, le jeu en
            # tire seulement la silhouette du cœur. Avant, ce cœur était pris
            # pour un vrai morceau et l'enveloppe entière restait affichée
            # (grosse boule rose et jaune sur la tête).
            continue
        w, h = textures[nom][:2]
        if w * h > 64:
            return False
    return True


def appliquer(m, textures=None):
    """Remplace chaque paire cœur + enveloppe par le cœur habillé de
    l'enveloppe. Modifie le modèle sur place ; renvoie la liste des
    changements (pour les « extras » du .glb). textures : {nom: (largeur,
    hauteur, ...)} pour reconnaître les tampons sans vraie texture."""
    roles = {nom: _role(mt) for nom, mt in m['materiaux'].items()}
    env_par_ref = {}
    for me in m['maillages']:
        for sm in me['sous']:
            r, n = roles.get(sm['materiau'], (None, None))
            if r == 'enveloppe':
                env_par_ref.setdefault(n, []).append(sm)
    if not env_par_ref:
        return []
    changes = []
    enveloppes_utilisees = set()
    # Gaz qui ENTOURE tout le corps (Fantominus) : le jeu montre l'enveloppe
    # derrière la tête (test de profondeur). Reporter son apparence sur le
    # tampon faisait passer le gaz devant le visage. Ici l'enveloppe est
    # gardée, en coque inversée (comme le halo de Motisma), et les tampons
    # sans vraie texture de même valeur, jamais visibles, sont retirés.
    def _boite(sm_):
        p_ = np.asarray(sm_['v'][POS], np.float64)[:, :3]
        return p_.min(0), p_.max(0)
    corps = [sm_ for me_ in m['maillages'] for sm_ in me_['sous']
             if roles.get(sm_['materiau'], (None, None))[0] is None]
    gaz_refs, tampons_retires = set(), set()
    for n_, envs in env_par_ref.items():
        for env in envs:
            e0, e1 = _boite(env)
            if corps and all((_boite(c)[0] >= e0).all() and (_boite(c)[1] <= e1).all() for c in corps):
                gaz_refs.add(n_)
                env['indices'] = coque_inversee(env['v'][POS], env['indices'])
                m['materiaux'][env['materiau']]['sans_ombre'] = True
                changes.append({'gaz_coque_inversee': env['materiau'], 'pochoir': n_})
    for me_ in m['maillages']:
        for sm_ in me_['sous']:
            r_, n_ = roles.get(sm_['materiau'], (None, None))
            # tampons du gaz : silhouette sans texture (FireCore) et filaments
            # (FireGeom, dont la couleur sortait kaki) ; ils n'écrivent pas la
            # profondeur, contrairement au corps et aux yeux qui tracent aussi
            # le pochoir et restent
            ecrit = (m['materiaux'][sm_['materiau']].get('ops') or {}).get('ecrit_profondeur', True)
            if r_ == 'tampon' and n_ in gaz_refs and (not ecrit or _bidon(m['materiaux'][sm_['materiau']], textures)):
                tampons_retires.add(id(sm_))
    for me in m['maillages']:
        for sm in me['sous']:
            r, n = roles.get(sm['materiau'], (None, None))
            if r != 'tampon' or n not in env_par_ref or n in gaz_refs \
                    or not _bidon(m['materiaux'][sm['materiau']], textures):
                continue
            pts = np.asarray(sm['v'][POS], np.float64)
            # parmi les enveloppes de même valeur, celle qui est la plus proche
            # du cœur (A1 et A2 ont parfois la même valeur, une par aile)
            meilleur = None
            for env in env_par_ref[n]:
                ep = np.asarray(env['v'][POS], np.float64)
                tri = ep[np.asarray(env['indices']).reshape(-1, 3)]
                k, bc = _plus_proches(pts, tri)
                proj = (bc[:, :, None] * tri[k]).sum(1)
                ecart = float(np.sqrt(((proj - pts) ** 2).sum(-1)).mean())
                if meilleur is None or ecart < meilleur[0]:
                    meilleur = (ecart, env, k, bc)
            _e, env, k, bc = meilleur
            idx = np.asarray(env['indices']).reshape(-1, 3)[k]
            for att in (COULEUR,) + UVS:
                if att in env['v'] and att in sm['v']:
                    val = np.asarray(env['v'][att], np.float64)
                    sm['v'][att] = (bc[:, :, None] * val[idx]).sum(1).astype(np.asarray(sm['v'][att]).dtype)
                elif att in env['v']:
                    val = np.asarray(env['v'][att], np.float64)
                    sm['v'][att] = (bc[:, :, None] * val[idx]).sum(1).astype(np.float32)
            changes.append({'coeur': sm['materiau'], 'apparence_de': env['materiau'], 'pochoir': n,
                            'ecart_moyen': round(_e, 3)})
            sm['materiau'] = env['materiau']
            # la couleur de l'enveloppe est calculée dans le jeu sans éclairage
            m['materiaux'][env['materiau']]['sans_ombre'] = True
            enveloppes_utilisees.add(id(env))
    # les enveloppes reprises par un cœur disparaissent (le jeu ne les montre
    # que dans la silhouette du cœur)
    for me in m['maillages']:
        me['sous'] = [sm for sm in me['sous'] if id(sm) not in enveloppes_utilisees and id(sm) not in tampons_retires]
    m['maillages'] = [me for me in m['maillages'] if me['sous']]
    return changes
