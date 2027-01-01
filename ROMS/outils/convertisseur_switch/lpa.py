# -*- coding: utf-8 -*-
# Lecture du romfs de Légendes Pokémon : Arceus (romfs-LPA) avec la même
# interface que trpak.Romfs (Violet/Z-A), pour que convertir_trinity.py
# convertisse ses modèles sans autre changement.
#
# Les modèles sont du même format Trinity que Violet et Z-A (.trmdl, .trskl,
# .trmtr, .tranm, .tracm...). Seul l'emballage change :
#   - une archive .gfpak par modèle : bin/archive/pokemon/pm0025_00_00.gfpak,
#     compressée en Oodle (gfpak.py) ;
#   - fichiers rangés dans bin/pokemon/pm0025/pm0025_00_00/mdl/ (modèle,
#     textures) et .../anm/ (animations) ; l'archive ne garde que le hash
#     (fnv64) du chemin complet.
# convertir_trinity.py demande les fichiers sans mdl/ ni anm/ : on essaie
# donc le chemin tel quel, puis avec mdl/, puis avec anm/.
import os
import re

import gfpak
from trpak import fnv64


class RomfsLPA:
    lpa = True  # convertir_trinity.py s'en sert pour les chemins propres à LPA

    def __init__(self, dossier_romfs):
        self.racine = dossier_romfs
        self.base = os.path.join(dossier_romfs, 'bin', 'archive', 'pokemon')
        # un nom de modèle par archive (pokeconfig.gfpak n'est pas un modèle)
        self.noms = sorted(n[:-len('.gfpak')] for n in os.listdir(self.base)
                           if re.match(r'^pm\d{4}_\d{2}_\d{2}\.gfpak$', n))
        self._cache = (None, {})  # une seule archive gardée en mémoire à la fois

    def _paquet(self, modele):
        if self._cache[0] != modele:
            p = os.path.join(self.base, modele + '.gfpak')
            fichiers = gfpak.lire(p) if os.path.exists(p) else []
            self._cache = (modele, {f['hash']: f['data'] for f in fichiers})
        return self._cache[1]

    def lire(self, chemin):
        chemin = os.path.normpath(chemin).replace('\\', '/')
        m = re.match(r'^bin/pokemon/(pm\d{4})/(pm\d{4}_\d{2}_\d{2})/(.+)$', chemin)
        if not m:
            # fichier rangé à part dans le romfs (catalogue des modèles...)
            p = os.path.join(self.racine, *chemin.split('/'))
            if os.path.isfile(p):
                with open(p, 'rb') as f:
                    return f.read()
            return None
        fichiers = self._paquet(m.group(2))
        dossier, reste = f'bin/pokemon/{m.group(1)}/{m.group(2)}/', m.group(3)
        for essai in (reste, 'mdl/' + reste, 'anm/' + reste):
            d = fichiers.get(fnv64(dossier + essai))
            if d is not None:
                return d
        return None
