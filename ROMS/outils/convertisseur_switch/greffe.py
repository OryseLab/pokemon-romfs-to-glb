# -*- coding: utf-8 -*-
# Greffe de morceaux d'un modèle sur un autre (chimères).
#
# Pourquoi : certains effets n'existent qu'en vrais morceaux dans un jeu et
# en effet d'écran (sans texture) dans l'autre. Cosmog d'Épée : ses étoiles
# sont dessinées par un shader d'écran, introuvables dans la ROM ; Violet a
# les mêmes étoiles en petits morceaux cachés dans les nuages (« eff_star »).
# On garde le modèle d'Épée et on y ajoute ces morceaux, sans rien déformer :
#   - position : les deux modèles sont ramenés à la même taille (hauteur du
#     maillage) et posés au même endroit (centre au sol) ;
#   - squelette : chaque os de la source est remplacé par l'os de la cible le
#     plus proche (positions de repos ramenées à la même taille), pour que les
#     étoiles suivent les nuages pendant les animations ;
#   - matériaux et textures copiés tels quels (sans perte).
# Les morceaux greffés sont dessinés après le reste (extras « eclat ») et les
# matériaux qui les entourent laissent voir l'intérieur (« interieur_visible »).
import re
import numpy as np

import transfert_animations as ta
import glb  # noqa: E402

TYPES = {5120: np.int8, 5121: np.uint8, 5122: np.int16, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}
N = {'SCALAR': 1, 'VEC2': 2, 'VEC3': 3, 'VEC4': 4, 'MAT4': 16}


def lire(g, b, i):
    a = g['accessors'][i]
    v = g['bufferViews'][a['bufferView']]
    dt = np.dtype(TYPES[a['componentType']])
    n = N[a['type']]
    o = v.get('byteOffset', 0) + a.get('byteOffset', 0)
    pas = v.get('byteStride') or dt.itemsize * n
    brut = np.frombuffer(bytes(b[o:o + pas * (a['count'] - 1) + dt.itemsize * n]), np.uint8)
    if pas == dt.itemsize * n:
        return brut.view(dt).reshape(a['count'], n).copy()
    lignes = np.lib.stride_tricks.as_strided(brut, (a['count'], dt.itemsize * n), (pas, 1))
    return np.ascontiguousarray(lignes).view(dt).reshape(a['count'], n)


def ecrire(g, b, arr, typ, comp, cible=None, normalise=False):
    glb.aligner(b)
    arr = np.ascontiguousarray(arr, TYPES[comp])
    vue = {'buffer': 0, 'byteOffset': len(b), 'byteLength': arr.nbytes}
    if cible:
        vue['target'] = cible
    g['bufferViews'].append(vue)
    b += arr.tobytes()
    acc = {'bufferView': len(g['bufferViews']) - 1, 'componentType': comp,
           'count': len(arr), 'type': typ}
    if normalise:
        acc['normalized'] = True
    if typ == 'VEC3' and comp == 5126:
        acc['min'] = arr.min(0).tolist()
        acc['max'] = arr.max(0).tolist()
    g['accessors'].append(acc)
    return len(g['accessors']) - 1


def _boite(g, b):
    """Boîte des maillages (positions de repos)."""
    mn, mx = np.full(3, np.inf), np.full(3, -np.inf)
    for me in g['meshes']:
        for p in me['primitives']:
            P = lire(g, b, p['attributes']['POSITION'])
            mn, mx = np.minimum(mn, P.min(0)), np.maximum(mx, P.max(0))
    return mn, mx


def _os_monde(g):
    sq = ta.Squelette(g, None)
    _r, WT, _s = sq.monde(sq.R0[None], sq.T0[None], sq.S0[None])
    return WT[0]


def _os_utiles(g):
    return [j for j in g['skins'][0]['joints']
            if not g['nodes'][j].get('name', '').endswith(('_ssc', 'Skin'))
            and not re.match(r'pm\d{4}', g['nodes'][j].get('name', ''))]


def greffer(gc, bc, chemin_source, materiaux, interieur=(), a_travers=False):
    """Ajoute à (gc, bc) les primitives de chemin_source dont le matériau est
    dans « materiaux ». Retourne les infos de la greffe (pour les extras)."""
    gs, bs = ta.glb.lire(chemin_source)
    mn_c, mx_c = _boite(gc, bc)
    mn_s, mx_s = _boite(gs, bs)
    k = float((mx_c[1] - mn_c[1]) / max(1e-6, mx_s[1] - mn_s[1]))
    pied_c = np.array([(mn_c[0] + mx_c[0]) / 2, mn_c[1], (mn_c[2] + mx_c[2]) / 2])
    pied_s = np.array([(mn_s[0] + mx_s[0]) / 2, mn_s[1], (mn_s[2] + mx_s[2]) / 2])
    place = lambda P: (P - pied_s) * k + pied_c
    # os de la source -> os de la cible le plus proche (même côté)
    WTc, WTs = _os_monde(gc), _os_monde(gs)
    jc = gc['skins'][0]['joints']
    utiles_c = _os_utiles(gc)
    pos_c = np.array([WTc[j] for j in utiles_c])
    js = gs['skins'][0]['joints']
    # 1) même os que le transfert d'animations (nom commun, ou paire trouvée
    #    par position, notée dans les extras) : l'étoile suit exactement le
    #    mouvement de Violet (gonflement des bosses du nuage, échelle 0,6 -> 2).
    #    Avant, l'os le plus proche était pris : il recevait parfois l'animation
    #    d'une autre bosse, et les étoiles sortaient du nuage.
    par_nom = {ta.nom_commun(gc['nodes'][j].get('name', '')): jc.index(j) for j in utiles_c}
    paires = ((gc.get('extras') or {}).get('transfert_animations') or {}).get('apparies_par_position') or {}
    for nom_c, nom_s in paires.items():
        j_c = next((j for j in utiles_c if gc['nodes'][j].get('name') == nom_c), None)
        if j_c is not None:
            par_nom[ta.nom_commun(nom_s)] = jc.index(j_c)
    vers = {}
    for i_s, j in enumerate(js):
        k_s = ta.nom_commun(gs['nodes'][j].get('name', ''))
        if k_s in par_nom:
            vers[i_s] = par_nom[k_s]
            continue
        # 2) sinon, l'os le plus proche (même côté)
        p = place(WTs[j])
        d = np.linalg.norm(pos_c - p, axis=1)
        cote = np.sign(round(float(p[0] - pied_c[0]), 4))
        if cote:
            d = d + 1e3 * (np.sign(np.round(pos_c[:, 0] - pied_c[0], 4)) == -cote)
        vers[i_s] = jc.index(utiles_c[int(np.argmin(d))])
    # matériaux (et leurs textures) copiés une fois
    nv_mat, nv_tex, nv_img, nv_samp = {}, {}, {}, {}
    gc.setdefault('textures', []); gc.setdefault('images', []); gc.setdefault('samplers', [])

    def texture(i):
        if i in nv_tex:
            return nv_tex[i]
        t = dict(gs['textures'][i])
        s_img = t['source']
        if s_img not in nv_img:
            im = dict(gs['images'][s_img])
            v = gs['bufferViews'][im['bufferView']]
            o = v.get('byteOffset', 0)
            data = bytes(bs[o:o + v['byteLength']])
            glb.aligner(bc)
            gc['bufferViews'].append({'buffer': 0, 'byteOffset': len(bc), 'byteLength': len(data)})
            bc.extend(data)
            im['bufferView'] = len(gc['bufferViews']) - 1
            im['name'] = 'greffe_' + im.get('name', '')
            gc['images'].append(im)
            nv_img[s_img] = len(gc['images']) - 1
        t['source'] = nv_img[s_img]
        if 'sampler' in t:
            if t['sampler'] not in nv_samp:
                gc['samplers'].append(dict(gs['samplers'][t['sampler']]))
                nv_samp[t['sampler']] = len(gc['samplers']) - 1
            t['sampler'] = nv_samp[t['sampler']]
        gc['textures'].append(t)
        nv_tex[i] = len(gc['textures']) - 1
        return nv_tex[i]

    def materiau(i):
        if i in nv_mat:
            return nv_mat[i]
        m = json_copie(gs['materials'][i])
        pbr = m.get('pbrMetallicRoughness', {})
        for cle_, d in (('baseColorTexture', pbr), ('metallicRoughnessTexture', pbr), ('emissiveTexture', m),
                        ('normalTexture', m), ('occlusionTexture', m)):
            if cle_ in d:
                d[cle_]['index'] = texture(d[cle_]['index'])
        ex = m.setdefault('extras', {})
        ex.pop('textures_jeu', None)  # textures brutes du jeu : pas recopiées
        intensite = float(((ex.get('parametres_jeu') or {}).get('valeurs') or {}).get('EmissionIntensity') or 1.0)
        ex.setdefault('eclat', {'intensite': intensite,
                                'note': "morceau greffé, vu à travers les matériaux « interieur_visible » : "
                                        "dessiner après eux, en additif"})
        ex['greffe'] = {'source': chemin_source.replace('\\', '/').split('/')[-1]}
        # a_travers : le matériau qui entoure ces morceaux est opaque dans la
        # cible (nuages de Cosmog : le jeu les rendait transparents par un
        # effet d'écran) ; sans cela on ne les verrait jamais. Notre moteur les
        # dessine alors sans test de profondeur.
        if a_travers:
            ex['voir_a_travers'] = True
        for ext in m.get('extensions', {}):
            if ext not in gc.setdefault('extensionsUsed', []):
                gc['extensionsUsed'].append(ext)
        gc['materials'].append(m)
        nv_mat[i] = len(gc['materials']) - 1
        return nv_mat[i]

    ajoutes = []
    for nd in gs['nodes']:
        if 'mesh' not in nd:
            continue
        me = gs['meshes'][nd['mesh']]
        prims = [p for p in me['primitives'] if gs['materials'][p['material']]['name'] in materiaux]
        if not prims:
            continue
        nouvelles = []
        for p in prims:
            at = {}
            for nom_a, i_a in p['attributes'].items():
                a = gs['accessors'][i_a]
                v = lire(gs, bs, i_a)
                if nom_a == 'POSITION':
                    v = place(v.astype(np.float64))
                elif nom_a.startswith('JOINTS'):
                    v = np.vectorize(lambda x: vers.get(int(x), 0))(v) if v.size else v
                    at[nom_a] = ecrire(gc, bc, v, a['type'], 5123 if len(jc) > 255 else a['componentType'], 34962)
                    continue
                at[nom_a] = ecrire(gc, bc, v, a['type'], a['componentType'], 34962, a.get('normalized', False))
            np_ = {'attributes': at, 'material': materiau(p['material'])}
            if 'indices' in p:
                a = gs['accessors'][p['indices']]
                np_['indices'] = ecrire(gc, bc, lire(gs, bs, p['indices']).ravel(), 'SCALAR', a['componentType'], 34963)
            if 'mode' in p:
                np_['mode'] = p['mode']
            nouvelles.append(np_)
        gc['meshes'].append({'name': 'greffe_' + me.get('name', ''), 'primitives': nouvelles})
        noeud = {'name': 'greffe_' + nd.get('name', me.get('name', '')), 'mesh': len(gc['meshes']) - 1}
        if 'skin' in nd:
            noeud['skin'] = 0
        gc['nodes'].append(noeud)
        gc['scenes'][gc.get('scene', 0)]['nodes'].append(len(gc['nodes']) - 1)
        ajoutes.append(noeud['name'])
    # matériaux qui entourent la greffe : on voit à travers
    for m in gc['materials']:
        if m.get('name', '').replace('_shiny', '') in interieur:
            m.setdefault('extras', {})['interieur_visible'] = {'raison': 'greffe : morceaux lumineux dedans'}
    return {'source': chemin_source.replace('\\', '/').split('/')[-1], 'materiaux': list(materiaux),
            'morceaux': ajoutes, 'rapport_de_taille': round(k, 4),
            'os': {gs['nodes'][js[i]]['name']: gc['nodes'][jc[j]]['name'] for i, j in vers.items()}}


def json_copie(x):
    import json
    return json.loads(json.dumps(x))
