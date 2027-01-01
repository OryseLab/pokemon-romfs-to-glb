# -*- coding: utf-8 -*-
"""Effets qui accompagnent un Pokémon téracristallisé : lumière et éclats au sol, bulles, pierres ou étincelles de chaque
type, étoiles du lustre. Tout vient de la romfs de Violet (effect/battle_ej/ej_NN) ; la visionneuse les joue.

    python convertir_effets_tera.py <romfs-violet/arc> <sortie>
"""
import glob
import json
import os
import sys
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from particules import Convertisseur  # noqa: E402
from trpak import Romfs, fichiers_paquet, fnv64  # noqa: E402

CODES = ['%02d' % i for i in range(18)] + ['99']


class Dossier:
    """Mêmes appels que Romfs, pour un dossier de paquets .trpak déjà extraits."""
    def __init__(self, dossier):
        self.f = {}
        for p in sorted(glob.glob(os.path.join(dossier, '*.trpak'))):
            with open(p, 'rb') as f:
                self.f.update(fichiers_paquet(f.read()))

    def existe(self, chemin):
        return fnv64(chemin) in self.f

    def lire(self, chemin):
        return self.f.get(fnv64(chemin))


def ouvre(chemin):
    for d in (chemin, os.path.join(chemin, 'arc')):
        if os.path.exists(os.path.join(d, 'data.trpfd')):
            return Romfs(d)
    return Dossier(chemin)


def corrige(sortie, nom):
    """Fumées éclairées de Violet : la 2e image (circle0001_m) est un relief pour la
    lumière et la 3e une ondulation ; ce ne sont pas des couleurs. Seule la 1re se voit."""
    p = os.path.join(sortie, 'effets', nom + '.json')
    with open(p, encoding='utf-8') as f:
        l = json.load(f)
    change = False
    for e in l:
        if e['nuanceur'] == 2 and e['tex'][1] and e['tex'][1]['f'].endswith('circle0001_m'):
            e['nuanceur'], e['tex'][1], e['tex'][2], change = 0, None, None, True
            e['comb'][0] = 2                               # creux de la fumée : 2e couleur
        if e.get('forme') and any(e['centre']):            # le point d'attache décale aussi les formes 3D
            e['pivot'] = change = 1
    if change:
        with open(p, 'w', encoding='utf-8') as f:
            json.dump(l, f, ensure_ascii=False, separators=(',', ':'))


def permanents(rf, c, sortie):
    """Effets qui accompagnent un Pokemon TANT QU'IL EST teracristallise (effect/battle_ej/ej_NN) : ej_prism (lumiere et eclats
    arc-en-ciel au sol), ej_parts (bulles, pierres...), ej_crown (etoiles et lueur du lustre), ej_core ; versions « _mask »
    d'Ogerpon et « _trtl » de Terapagos. Joues par la visionneuse (teraEffets3D)."""
    faits, base = [], 'effect/battle_ej/'
    for code in CODES:
        for suffixe in ('', '_mask', '_trtl'):
            for quoi in ('prism', 'parts', 'core', 'crown'):
                for chemin in ('%sej_%s%s/ej_%s%s%s.ptcl' % (base, code, suffixe, quoi, code, suffixe),):
                    d = rf.lire(chemin)
                    nom = 'sv_ej_%s%s%s' % (quoi, code, suffixe)
                    if not d or nom in faits:
                        continue
                    try:
                        if c.effet(nom, bytes(d)):
                            corrige(sortie, nom)
                            faits.append(nom)
                    except Exception:
                        journal(sortie, 'permanent %s : %s' % (nom, traceback.format_exc()))
    c.ecrit('tera_permanents.json', faits)
    print('Teracristal : %d effets permanents.' % len(faits), flush=True)


def reflets(rf, sortie):
    """Image de reflets propre a Terapagos Stellaire (LocalSpecularProbe de la matiere body_a : 6 faces 128 x 128, RGBA 16 bits
    flottants), que le jeu multiplie par 1,5 sur son socle. Rangee en PNG : 6 faces cote a cote, valeur = 2048 x (octet/255)^8."""
    import struct
    import numpy as np
    from PIL import Image
    from bntx import _dedans
    nom = 'pm1130_13_00_body_a_specular_prb'
    b = rf.lire('pokemon/data/pm1130/pm1130_13_00/%s.bntx' % nom)
    if not b:
        return
    b = bytes(b)
    p = struct.unpack_from('<Q', b, struct.unpack_from('<Q', b, 0x28)[0])[0]
    m0 = struct.unpack_from('<q', b, struct.unpack_from('<q', b, p + 0x70)[0])[0]
    faces = [np.frombuffer(_dedans(b[m0 + i * 131072:m0 + (i + 1) * 131072], 128, 128, 8, 16), '<f2').reshape(128, 128, 4)[..., :3]
             for i in range(6)]
    v = np.clip(np.concatenate(faces, 1).astype(np.float32) / 2048.0, 0, 1) ** 0.125
    Image.fromarray((v * 255 + 0.5).astype(np.uint8)).save(os.path.join(sortie, 'textures', 'sv_' + nom + '.png'))
    print('Terapagos Stellaire : image de reflets du socle.', flush=True)


def journal(sortie, texte):
    """Garde la trace d'une erreur : la fenêtre se ferme, le fichier reste."""
    try:
        with open(os.path.join(sortie, 'journal_effets_tera.txt'), 'a', encoding='utf-8') as f:
            f.write(texte + '\n')
    except OSError:
        pass


def main(a):
    if len(a) < 2:
        print(__doc__)
        return 1
    rf, sortie = ouvre(a[0]), a[1]
    c = Convertisseur('', sortie)
    c.prefixe = 'sv_'
    permanents(rf, c, sortie)
    reflets(rf, sortie)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
