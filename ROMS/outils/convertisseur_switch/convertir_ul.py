# -*- coding: utf-8 -*-
# Convertit les modèles 3D Pokémon d'Ultra-Soleil/Ultra-Lune (3DS) en .glb,
# directement depuis l'archive a/0/9/4 de la romfs (sans SPICA).
# Lancé par LANCER.bat ultra.
#
# Organisation de l'archive : le fichier 0 est une table (par espèce : premier
# modèle, nombre de formes) ; puis 9 fichiers par modèle :
#   +0 modèle, +1 textures, +2 textures shiny, +3 textures en plus,
#   +4..+7 paquets d'animations, +8 petite fiche.
# Sortie : pmXXXX_YY.glb (normal) et pmXXXX_YY_rare.glb (shiny), XXXX = numéro
# du Pokédex national (identique au numéro d'espèce sur 3DS), YY = forme.
import os
import struct
import sys
import traceback
from memoire import tout_faire

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
import garc  # noqa: E402
import gfl2  # noqa: E402
import gfmotion  # noqa: E402
import texenv  # noqa: E402
import vers_glb_3ds  # noqa: E402
import glb  # noqa: E402

VERSION = 'v1'  # à augmenter pour tout reconvertir
_garc = None

def _archive(chemin):
    # chaque processus ouvre l'archive une seule fois
    global _garc
    if _garc is None:
        _garc = garc.Garc(chemin)
    return _garc

def _animations(g, base, squelette):
    return gfmotion.lire_paquets([g.lire(base + 4 + k) for k in range(4)], squelette)

def _meme_squelette(g, base_espece, modele):
    """On ne prête les animations que si les os portent les mêmes noms (sinon
    une forme au corps différent, Zygarde 10 % par exemple, serait déformée)."""
    try:
        ref = gfl2.lire_modele(gfl2.paquet(g.lire(base_espece))[0])
    except Exception:
        return False
    # les os qui portent le nom du modèle (pm0316_01_HeadSkin...) ou une
    # variante (VriVis01, VriTex12...) changent de nom d'une forme à l'autre
    noms = lambda m: {o['nom'] for o in m['os'] if 'pm' not in o['nom'] and not o['nom'].startswith('Vri')}
    return noms(ref) == noms(modele)

def _renommer_visibilite(anim, modele):
    """Visibilité prêtée par la forme de base : « pm0714_11_FlowerASkin » devient
    « pm0714_14_FlowerASkin » pour la forme qui la reçoit."""
    import re
    propres = [me['nom'] for me in modele['maillages']] + [o['nom'] for o in modele['os']]
    vis = {}
    for cle, v in anim.get('visibilite', {}).items():
        if cle not in propres:
            fin = re.sub(r'^pm\d{4}_\d{2}_', '', cle)
            cands = [n for n in propres if re.match(r'^pm\d{4}_\d{2}_', n) and n.endswith('_' + fin)]
            if len(cands) == 1:
                cle = cands[0]
        vis[cle] = v
    return dict(anim, visibilite=vis)

def _shiny_magearna(sortie, nom, tex):
    """Magearna n'a pas de shiny en 7G (textures shiny identiques). Ses textures
    shiny viennent d'Épée (même découpage, deux fois plus fines), ramenées à la
    taille 7G : pm0882_11_Body1.tga <- pm0882_11_Body_col_rare, etc. Elles passent
    ensuite par les mêmes combineurs que la version normale. Il faut que
    Épée soit converti avant (image\\modeles_3d\\epee). Renvoie None sinon."""
    import fusion_shiny
    from io import BytesIO
    from PIL import Image
    forme = int(nom[7:9])  # pm0801_00 -> pm0882_11 ; pm0801_01 -> pm0882_12
    racine = 'pm0882_1%d' % (forme + 1)
    chemin = os.path.join(os.path.dirname(os.path.normpath(sortie)), 'epee', racine + '_rare.glb')
    if not os.path.exists(chemin):
        return None
    g, b = glb.lire(chemin)
    images = {im.get('name'): i for i, im in enumerate(g.get('images', []))}
    out = {}
    for partie in ('Body', 'Eye'):
        nom_7g = '%s_%s1.tga' % (racine, partie)
        nom_8g = '%s_%s_col_rare' % (racine, partie)
        if nom_7g not in tex or nom_8g not in images:
            return None
        w, h, _ = tex[nom_7g]
        im = Image.open(BytesIO(fusion_shiny._octets_image(g, b, images[nom_8g]))).convert('RGBA')
        out[nom_7g] = (w, h, im.resize((w, h), Image.LANCZOS).tobytes())
    return out

def convertir(args):
    chemin, sortie, nom, base, animations, base_espece = args
    # Magearna avec le shiny d'Épée : témoin à part (refait dès qu'Épée est converti)
    avec_epee = nom.startswith('pm0801_') and os.path.exists(os.path.join(
        os.path.dirname(os.path.normpath(sortie)), 'epee', 'pm0882_1%d_rare.glb' % (int(nom[7:9]) + 1)))
    temoin = os.path.join(sortie, nom + '.%s%s%s.ok' % (VERSION, 'a' if animations else 's', 'e' if avec_epee else ''))
    if os.path.exists(temoin):
        return nom, 'deja', ''
    try:
        g = _archive(chemin)
        pk = gfl2.paquet(g.lire(base))
        if not pk or len(pk[0]) < 16:
            open(temoin, 'w').close()
            return nom, 'vide', ''  # case sans modèle (le jeu réutilise une autre forme)
        modele = gfl2.lire_modele(pk[0])
        modele['shaders'] = texenv.lire_shaders(pk[2:])
        anims = []
        if animations:
            anims = _animations(g, base, modele['os'])
            if base != base_espece and _meme_squelette(g, base_espece, modele):
                # Formes et femelles : le jeu reprend les animations de la forme de
                # base pour celles qu'elles n'ont pas (Spinda femelle, Floette...).
                a_elle = {n for n, _a in anims}
                propres = dict(anims)
                anims = [(n, propres.get(n) or _renommer_visibilite(a, modele))
                         for n, a in _animations(g, base_espece, modele['os'])]
                anims += [(n, a) for n, a in propres.items() if n not in {x for x, _ in anims}]
        ecrits = []
        tex = gfl2.lire_textures(g.lire(base + 1))
        vers_glb_3ds.ecrire(modele, tex, os.path.join(sortie, nom + '.glb'), anims)
        ecrits.append(nom + '.glb')
        # shiny : mêmes noms de textures, autres couleurs ; les textures
        # absentes du paquet shiny (yeux...) restent celles du normal
        rare = gfl2.lire_textures(g.lire(base + 2))
        if avec_epee:
            shiny = _shiny_magearna(sortie, nom, tex)
            if shiny:
                rare = dict(rare, **shiny)
        if rare:
            vers_glb_3ds.ecrire(modele, dict(tex, **rare), os.path.join(sortie, nom + '_rare.glb'), anims)
            ecrits.append(nom + '_rare.glb')
        open(temoin, 'w').close()
        return nom, 'ok', ', '.join(ecrits)
    except Exception:
        return nom, 'echec', traceback.format_exc()

def main():
    archive, sortie = sys.argv[1], sys.argv[2]
    reste = sys.argv[3:]
    animations = '--sans-animations' not in reste
    filtres = [x for x in reste if not x.startswith('--')]
    os.makedirs(sortie, exist_ok=True)
    g = garc.Garc(archive)
    table = g.lire(0)
    travaux = []
    for s in range(1, len(table) // 4 + 1):
        premier, nb, drap = struct.unpack_from('<HBB', table, (s - 1) * 4)
        # au-delà du dernier Pokémon, la table contient des cases vides qui
        # renvoient au modèle 0 (faux Bulbizarre pm1006...) : drapeau à 0
        # n° 808 = modèle factice (œuf, 4 os) : Ultra-Soleil/Lune s'arrête à 807
        if drap == 0 or (premier == 0 and s != 1) or s > 807:
            continue
        for f in range(nb):
            base = 1 + 9 * (premier + f)
            nom = 'pm%04d_%02d' % (s, f)
            if base + 8 >= len(g) or (filtres and not any(x in nom for x in filtres)):
                continue
            travaux.append((archive, sortie, nom, base, animations, 1 + 9 * premier))
    bilan = tout_faire(convertir, travaux, os.path.join(sortie, 'journal_conversion.txt'))
    return 1 if bilan.get('echec') else 0

if __name__ == '__main__':
    sys.exit(main())
