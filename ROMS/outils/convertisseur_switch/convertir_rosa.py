# -*- coding: utf-8 -*-
# Convertit les Pokémon de Rubis Oméga / Saphir Alpha (3DS) en .glb, depuis
# l'archive a/0/0/8 de la romfs. Par défaut seulement Pikachu (n° 25) : ses
# formes « Cosplay » (Rockeur, Lady, Star, Docteur, Catcheur, Cosplayeur)
# n'existent que dans ce jeu ; le reste est déjà converti depuis Ultra-Soleil/Lune.
# Lancé par LANCER.bat ultra.
#
# Organisation de l'archive : fichiers 0 (table : par espèce, premier modèle et
# nombre de formes), 1 et 2 (communs), puis 8 fichiers par modèle à 3 + 8*m :
#   +0 modèle (BCH), +1 animations du visage, +2 textures, +3 textures shiny,
#   +4 textures en plus, +5 animations de combat, +6 Poké Récré, +7 fiche.
# Sortie : <nom interne>.glb et <nom interne>_rare.glb (ex. pm0025_12.glb).
import os
import struct
import sys
import traceback

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
import bch  # noqa: E402
import garc  # noqa: E402
import gfl2  # noqa: E402
import vers_glb_3ds  # noqa: E402

VERSION = 'v1'  # à augmenter pour tout reconvertir
# formes de Pikachu dans ROSA (nom interne -> description, pour le journal)
FORMES = {'pm0025_00': 'Pikachu', 'pm0025_01': 'Pikachu femelle', 'pm0025_12': 'Pikachu Rockeur',
          'pm0025_13': 'Pikachu Lady', 'pm0025_14': 'Pikachu Star', 'pm0025_15': 'Pikachu Docteur',
          'pm0025_16': 'Pikachu Catcheur', 'pm0025_17': 'Pikachu Cosplayeur'}

def animations(g, base, modele):
    pre = modele['nom'] + '_'
    an = []
    an += bch.animations_paquet(g.lire(base + 5), modele['os'], pre, 'combat')
    an += bch.animations_paquet(g.lire(base + 6), modele['os'], pre, 'recre')
    return an

def main():
    archive, sortie = sys.argv[1], sys.argv[2]
    reste = sys.argv[3:]
    sans_anim = '--sans-animations' in reste
    especes = [int(x.split('=')[1]) for x in reste if x.startswith('--espece=')] or [25]
    os.makedirs(sortie, exist_ok=True)
    g = garc.Garc(archive)
    table = g.lire(0)
    n_ok = n_err = 0
    journal = open(os.path.join(sortie, 'journal_conversion.txt'), 'a', encoding='utf-8')
    for s in especes:
        premier, nb = struct.unpack_from('<HB', table, (s - 1) * 4)
        anims_espece = None  # animations de la 1re forme, prêtées aux formes qui n'en ont pas
        for f in range(nb):
            base = 3 + 8 * (premier + f)
            nom = '?'
            try:
                modele = bch.lire_modele(gfl2.paquet(g.lire(base))[0])
                nom = modele['nom']
                temoin = os.path.join(sortie, nom + '.%s%s.ok' % (VERSION, 's' if sans_anim else 'a'))
                if os.path.exists(temoin):
                    print(f'  {nom} : deja fait')
                    continue
                an = []
                if not sans_anim:
                    an = animations(g, base, modele)
                    if anims_espece is None:
                        anims_espece = (base, an)
                    elif not an:
                        # le Pikachu Cosplayeur n'a pas d'animations à lui : il
                        # utilise celles de Pikachu (mêmes os, mêmes noms)
                        an = animations(g, anims_espece[0], modele)
                    an += bch.animations_visage(g.lire(base + 1), modele['os'], nom + '_')
                m = bch.vers_gfl2(modele)
                tex = bch.lire_textures(gfl2.paquet(g.lire(base + 2))[0])
                vers_glb_3ds.ecrire(m, tex, os.path.join(sortie, nom + '.glb'), an)
                rare = g.lire(base + 3)
                if rare[:1] == b'P':
                    tr = bch.lire_textures(gfl2.paquet(rare)[0])
                    if tr:
                        vers_glb_3ds.ecrire(m, dict(tex, **tr), os.path.join(sortie, nom + '_rare.glb'), an)
                open(temoin, 'w').close()
                n_ok += 1
                print(f'  {nom} ({FORMES.get(nom, "forme %d" % f)}) : {len(an)} animation(s)')
            except Exception:
                n_err += 1
                journal.write(f'[ECHEC] {nom} (espece {s}, forme {f})\n{traceback.format_exc()}\n')
                print(f'  {nom} : ECHEC (voir journal_conversion.txt)')
    journal.close()
    print(f'Termine : {n_ok} converti(s), {n_err} echec(s).')
    return 1 if n_err else 0

if __name__ == '__main__':
    sys.exit(main())
