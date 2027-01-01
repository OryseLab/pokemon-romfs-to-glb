# -*- coding: utf-8 -*-
# Fusionne <nom>.glb (normal) et <nom>_rare.glb (shiny) en un seul .glb.
# Le maillage, le squelette et les animations sont identiques entre les deux :
# on les garde une seule fois et on ajoute seulement les textures shiny, avec
# l'extension officielle glTF « KHR_materials_variants » (variantes « normal »
# et « shiny »). Les visionneuses qui ne la connaissent pas affichent la normale.
import copy
import glb

def _octets_image(g, binaire, i_img):
    bv = g['bufferViews'][g['images'][i_img]['bufferView']]
    o = bv.get('byteOffset', 0)
    return bytes(binaire[o:o + bv['byteLength']])

def _textures_materiau(mt):
    """Toutes les références de texture d'un matériau : [(chemin, dict)]."""
    out = []
    def fouille(x, chemin):
        # aussi dans les listes : textures du jeu rangées dans « extras »
        # (« jeuTexture »), pour que la version shiny ait les siennes
        if isinstance(x, dict):
            if 'index' in x and isinstance(x['index'], int) and chemin and str(chemin[-1]).endswith('Texture'):
                out.append((tuple(chemin), x))
            for k, v in x.items():
                fouille(v, chemin + [k])
        elif isinstance(x, list):
            for i, v in enumerate(x):
                fouille(v, chemin + [i])
    fouille(mt, [])
    return out

def _reglages(mt):
    """Réglages d'un matériau qui changent sa couleur sans changer d'image : couleurs
    des flammes et des auras (« feu », « aura ») et facteur de couleur."""
    ex, pbr = mt.get('extras') or {}, mt.get('pbrMetallicRoughness') or {}
    return {('extras', 'feu'): ex.get('feu'), ('extras', 'aura'): ex.get('aura'), ('extras', 'coulee'): ex.get('coulee'),
            ('pbrMetallicRoughness', 'baseColorFactor'): pbr.get('baseColorFactor')}

def structure(g):
    """Empreinte de la structure (pour vérifier que les deux fichiers vont ensemble)."""
    return (len(g.get('materials', [])), len(g.get('meshes', [])), len(g.get('nodes', [])),
            [len(m['primitives']) for m in g.get('meshes', [])],
            [[p.get('material') for p in m['primitives']] for m in g.get('meshes', [])],
            [[c for c, _ in _textures_materiau(mt)] for mt in g.get('materials', [])])

def fusionner(chemin_normal, chemin_rare, chemin_sortie, textures_rare=None):
    """Écrit le .glb fusionné. textures_rare : (g, binaire) d'un autre fichier
    déjà lu, sinon on lit chemin_rare. Renvoie le nombre de matériaux shiny
    (0 = textures shiny identiques, fichier écrit sans variante)."""
    g, binaire = glb.lire(chemin_normal)
    gr, br = textures_rare or glb.lire(chemin_rare)
    if structure(g) != structure(gr):
        raise ValueError('le modele normal et le shiny ne correspondent pas')
    imgs_ajoutees = {}   # octets -> indice d'image dans le fichier final
    deja = {}            # octets des images du normal -> indice
    for i in range(len(g.get('images', []))):
        deja.setdefault(_octets_image(g, binaire, i), i)
    shiny_de = {}        # matériau normal -> matériau shiny
    for i_m, (mt, mtr) in enumerate(zip(g.get('materials', []), gr.get('materials', []))):
        refs, refs_r = _textures_materiau(mt), _textures_materiau(mtr)
        nouveau = copy.deepcopy(mt)
        change = False
        for (chemin, ref), (_c, ref_r) in zip(refs, refs_r):
            ir = gr['textures'][ref_r['index']]['source']
            oct_r = _octets_image(gr, br, ir)
            i_norm = g['textures'][ref['index']]['source']
            if oct_r == _octets_image(g, binaire, i_norm):
                continue
            change = True
            if oct_r in deja:
                i_img = deja[oct_r]
            elif oct_r in imgs_ajoutees:
                i_img = imgs_ajoutees[oct_r]
            else:
                glb.aligner(binaire)
                g['bufferViews'].append({'buffer': 0, 'byteOffset': len(binaire), 'byteLength': len(oct_r)})
                binaire += oct_r
                im = dict(gr['images'][ir]); im['bufferView'] = len(g['bufferViews']) - 1
                g['images'].append(im)
                i_img = imgs_ajoutees[oct_r] = len(g['images']) - 1
            # nouvelle texture : même échantillonneur (répétition miroir...) que la normale
            tex = dict(g['textures'][ref['index']]); tex['source'] = i_img
            g['textures'].append(tex)
            cible = nouveau
            for k in chemin:
                cible = cible[k]
            cible['index'] = len(g['textures']) - 1
        # couleurs sans image : avant, seules les images différentes faisaient une
        # version chromatique (flammes du Sulfura de Galar chromatique restées roses)
        normal, r_rare = _reglages(mt), _reglages(mtr)
        for chemin, valeur in r_rare.items():
            if valeur == normal[chemin]:
                continue
            change = True
            cible = nouveau
            for k in chemin[:-1]:
                cible = cible.setdefault(k, {})
            if valeur is None:
                cible.pop(chemin[-1], None)
            else:
                cible[chemin[-1]] = valeur
        if change:
            nouveau['name'] = (mt.get('name') or 'materiau%d' % i_m) + '_shiny'
            g['materials'].append(nouveau)
            shiny_de[i_m] = len(g['materials']) - 1
    if shiny_de:
        g.setdefault('extensionsUsed', [])
        if 'KHR_materials_variants' not in g['extensionsUsed']:
            g['extensionsUsed'].append('KHR_materials_variants')
        g.setdefault('extensions', {})['KHR_materials_variants'] = {
            'variants': [{'name': 'normal'}, {'name': 'shiny'}]}
        for m in g['meshes']:
            for p in m['primitives']:
                im = p.get('material')
                if im in shiny_de:
                    p.setdefault('extensions', {})['KHR_materials_variants'] = {'mappings': [
                        {'material': im, 'variants': [0]}, {'material': shiny_de[im], 'variants': [1]}]}
    glb.ecrire(chemin_sortie, g, binaire, accents=True)
    return len(shiny_de)
