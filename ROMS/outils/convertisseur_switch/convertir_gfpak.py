# -*- coding: utf-8 -*-
# Convertit les archives Pokémon .gfpak (Épée/Bouclier) en .glb, sans passer
# par Switch Toolbox ni par le .dae (qui perd le réglage « miroir » des textures).
# Lancé par LANCER.bat epee :
#   python convertir_gfpak.py DOSSIER_GFPAK DOSSIER_SORTIE
# Pour chaque modèle on écrit <nom>.glb (normal) et <nom>_rare.glb (shiny)
# quand l'archive contient des textures « _rare ».
# Options : --toutes-animations, --sans-animations, --avec-relief, et des
# morceaux de noms d'archives pour n'en convertir que certaines (ex. pm0025).
import os
import sys
import traceback
from memoire import tout_faire

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
from PIL import Image  # noqa: E402
import gfpak, gfbmdl, bntx, vers_glb, gfbanm  # noqa: E402
import glb  # noqa: E402

# modèles de noms d'animations, confirmés par l'empreinte d'un fichier d'Épée : servent à retrouver
# le nom de chaque animation, que l'archive ne garde que sous forme de hash
MODELES_ANIM = [l.strip() for l in open(os.path.join(ICI, 'noms_animations.txt'), encoding='utf-8') if l.strip()]
# animations gardées par défaut : les plus utiles pour la visionneuse, sans faire
# exploser la taille des fichiers (--toutes-animations pour tout garder)
# fi01_wait01 / kw01_wait01 : attentes hors combat, elles donnent l'état de
# repos (vers_glb.ecrire : mode paisible de Xerneas...)
ESSENTIELLES = ('fi01_wait01', 'kw01_wait01', 'ba10_waitA01', 'ba02_roar01', 'ba20_buturi01', 'ba21_tokusyu01', 'ba30_damageS01',
                'ba41_down01', 'kw32_happyA01', 'kw21_sleepA01', 'fi20_walk01', 'fi21_run01')

VERSION = 'v1'  # à augmenter pour tout reconvertir


def convertir(args):
    chemin, sortie, mode_anim, relief = args
    nom_archive = os.path.splitext(os.path.basename(chemin))[0]
    try:
        # témoin : rien à refaire si les .glb sont plus récents que l'archive (il dépend du mode d'animations)
        temoin = os.path.join(sortie, nom_archive + f'.{VERSION}{mode_anim[0]}.ok')
        if os.path.exists(temoin) and os.path.getmtime(temoin) >= os.path.getmtime(chemin):
            return (nom_archive, 'deja', [])
        fichiers = gfpak.lire(chemin)
        textures, modeles = {}, {}
        for f in fichiers:
            d = f['data']
            if d[:4] == b'BNTX':
                for nom, w, h, rgba, _fmt in bntx.lire(d):
                    textures[nom] = Image.frombytes('RGBA', (w, h), rgba)
        for f in fichiers:
            d = f['data']
            if d[:4] == b'BNTX' or len(d) < 64:
                continue
            try:
                m = gfbmdl.lire(d)
            except Exception:
                continue  # animation, shader... : pas un modèle
            if not (m['maillages'] and m['materiaux'] and m['os']):
                continue
            nom = m['os'][0]['nom'] or nom_archive
            modeles.setdefault(nom, m)  # un seul modèle par nom
        # animations : on reconnaît les fichiers par leur nom (hash du chemin)
        bases = {nom_archive, nom_archive.rsplit('_', 1)[0]} | set(modeles)
        noms = gfbanm.noms_possibles(MODELES_ANIM, sorted(bases)) if mode_anim != 'aucune' else {}
        animations = []
        for f in fichiers:
            # fichiers séparés : le nom est connu ; archive : retrouvé par le hash
            nom_f = f.get('nom') or noms.get(f['hash'])
            if not nom_f and mode_anim == 'toutes':
                # Animation dont le nom n'a pas été retrouvé (voir
                # retrouver_noms_animations.py) : gardée quand même, sous son
                # empreinte, pour ne rien perdre. Les autres fichiers (modèle,
                # textures...) échouent à la lecture et sont ignorés.
                try:
                    an_ = gfbanm.lire(f['data'])
                except Exception:
                    continue
                if an_.get('os'):
                    animations.append(('sans_nom_%016x' % f['hash'], an_))
                continue
            if not nom_f or not nom_f.endswith('.gfbanm'):
                continue
            court = nom_f[:-len('.gfbanm')]
            for b_ in sorted(bases, key=len, reverse=True):  # le préfixe le plus long d'abord
                if court.startswith(b_ + '_'):
                    court = court[len(b_) + 1:]
                    break
            if mode_anim == 'essentielles' and court not in ESSENTIELLES:
                continue
            try:
                animations.append((court, gfbanm.lire(f['data'])))
            except Exception:
                pass  # une animation illisible ne bloque pas le modèle
        animations.sort(key=lambda a: (a[0] != 'ba10_waitA01', a[0]))  # l'attente en premier
        ecrits = []
        for nom_modele, m in modeles.items():
            # le fichier porte le nom de l'ARCHIVE (unique : pm0025_18 = une forme
            # précise) ; si une archive contient plusieurs modèles, on ajoute
            # le nom du modèle pour ne rien écraser.
            nom = nom_archive if len(modeles) == 1 else f'{nom_archive}__{nom_modele}'
            cible = os.path.join(sortie, nom + '.glb')
            # Ectoplasma Gigamax : le calque du dessous (fumée) est décalé de 0,25 sous le vrai œil ; il
            # laissait voir la case rouge vide de la planche. Aligné sur l'œil.
            for nom_m, base_u in glb.annotations(nom).get('calque_oeil_aligne', {}).items():
                for mt in m['materiaux']:
                    if mt['nom'] == nom_m:
                        mt['val']['ColorBaseU'] = base_u
                for _n, an in animations:
                    (an.get('materiaux') or {}).get(nom_m, {}).pop('ColorBaseU', None)
            m['regards_epee'] = True   # cases d'yeux et de bouche : formule exacte du jeu (vers_glb._expressions)
            vers_glb.ecrire(m, textures, cible, animations=animations, relief=relief)
            ecrits.append(nom + '.glb')
            noms_tex = {m['textures'][t['index']] for mt in m['materiaux'] for t in mt['textures']
                        if 0 <= t['index'] < len(m['textures'])}
            if any(t + '_rare' in textures for t in noms_tex):
                vers_glb.ecrire(m, textures, os.path.join(sortie, nom + '_rare.glb'), '_rare',
                                animations=animations, relief=relief)
                ecrits.append(nom + '_rare.glb')
        open(temoin, 'w').write('\n'.join(ecrits))
        return (nom_archive, 'ok' if ecrits else 'vide', ecrits)
    except Exception as e:
        return (nom_archive, 'echec', [f'{type(e).__name__}: {e}', traceback.format_exc(limit=2)])

def main():
    if len(sys.argv) < 3:
        print('Usage : convertir_gfpak.py DOSSIER_GFPAK DOSSIER_SORTIE'); return 2
    entree, sortie = sys.argv[1], sys.argv[2]
    options = [a for a in sys.argv[3:] if a.startswith('--')]
    # --sans-animations l'emporte (lancer.py ajoute --toutes-animations par défaut)
    mode_anim = 'aucune' if '--sans-animations' in options else (
        'toutes' if '--toutes-animations' in options else 'essentielles')
    # relief (normal map) désactivé par défaut : aux essais il laisse une
    # couture au milieu du visage ; --avec-relief pour l'activer quand même
    relief = '--avec-relief' in options
    os.makedirs(sortie, exist_ok=True)
    archives = sorted(os.path.join(entree, n) for n in os.listdir(entree) if n.lower().endswith('.gfpak'))
    # option : ne convertir que certaines archives (ex. pm0025)
    filtres = [a for a in sys.argv[3:] if not a.startswith('--')]
    if filtres:
        archives = [a for a in archives if any(f in os.path.basename(a) for f in filtres)]
    bilan = tout_faire(convertir, [(a, sortie, mode_anim, relief) for a in archives], os.path.join(sortie, 'journal_conversion.txt'))
    return 1 if bilan.get('echec') else 0

if __name__ == '__main__':
    sys.exit(main())
