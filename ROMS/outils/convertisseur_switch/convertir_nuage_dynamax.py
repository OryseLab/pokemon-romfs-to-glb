# -*- coding: utf-8 -*-
# Nuage rouge du Dynamax (Epee finale). Lance par
# LANCER.bat dynamax :
#   python convertir_nuage_dynamax.py ARCHIVE_DU_ROMFS DOSSIER_GLB_EPEE SORTIE
# - ARCHIVE_DU_ROMFS : romfs-epee/bin/archive
#     g_effect/g_effect.gfpak : modele G_poke_Cloud et son animation (5 s)
#     gpokemon/pmXXXX_YY.gfpak : reglages Dynamax de chaque Pokemon ; champ 4 =
#     agrandissement, champ 9 = nuage (os d'attache, decalage, taille)
# - Sortie : nuage_dynamax_epee.glb et nuage_dynamax.json
#   { "6_0": [agrandissement, champ 10, hauteur du modele en metres] }
#   Gigamax (« 6_0_g ») : [..., os, taille, taille_fixe, decalage_y, decalage_z]
#   (taille_fixe = 1 : l'anneau ne grandit pas avec le Pokemon)
import glob
import json
import os
import re
import struct
import sys

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
from PIL import Image  # noqa: E402
import bntx, gfbanm, gfbmdl, gfpak, vers_glb  # noqa: E402


def hauteur(glb):
    """Hauteur du modele en metres (l'en-tete du .glb suffit)."""
    with open(glb, 'rb') as f:
        f.read(12)
        n = struct.unpack('<I4s', f.read(8))[0]
        j = json.loads(f.read(n))
    return max(j['accessors'][p['attributes']['POSITION']]['max'][1] for m in j['meshes'] for p in m['primitives']) / 100


def champs(d):
    """Champs de la table principale (FlatBuffer), lus comme des nombres."""
    r = struct.unpack_from('<I', d, 0)[0]
    v = r - struct.unpack_from('<i', d, r)[0]
    off = struct.unpack_from('<%dH' % ((struct.unpack_from('<H', d, v)[0] - 4) // 2), d, v + 4)
    return [struct.unpack_from('<f', d, r + o)[0] if o else 0.0 for o in off]


def nuage(d):
    """Champ 9 : [os d'attache, taille, taille fixe (0/1), decalage y, decalage z]."""
    def u32(p):
        return struct.unpack_from('<I', d, p)[0]

    def table(p):
        v = p - struct.unpack_from('<i', d, p)[0]
        n = (struct.unpack_from('<H', d, v)[0] - 4) // 2
        return [p + o if o else 0 for o in struct.unpack_from('<%dH' % n, d, v + 4)] + [0] * 5
    f = lambda p, defaut: round(struct.unpack_from('<f', d, p)[0], 3) if p else defaut  # noqa: E731
    p9 = table(u32(0))[9]
    if not p9:
        return []
    t = table(p9 + u32(p9))
    if not t[0]:
        return []
    s = t[0] + u32(t[0])
    os_ = d[s + 4:s + 4 + u32(s)].decode('ascii', 'replace')
    dec = table(t[1] + u32(t[1])) if t[1] else [0] * 5
    return [os_, f(t[2], 1.0), int(bool(t[3] and d[t[3]])), f(dec[1], 0.0), f(dec[2], 0.0)]


def eclairs(archive, sortie):
    """Petits eclairs qui claquent autour des geants : particules « eg_cmn_G_Thunder » (rouges) et « _crw » (bleues,
    Sylveroy) de g_effect.gfpak. -> eclairs_dynamax.json (reglages du jeu et forme du ruban) et eclairs_dynamax.webp"""
    import shutil
    import tempfile
    import particules
    tmp = tempfile.mkdtemp()
    c, doc = particules.Convertisseur('', tmp), {}
    for f in gfpak.lire(os.path.join(archive, 'g_effect', 'g_effect.gfpak')):
        d = bytes(f['data'])
        if d[:4] != b'VFXB' or b'eg_cmn_G_Thunder' not in d:
            continue
        c.effet('e', d)
        e = json.load(open(os.path.join(tmp, 'effets', 'e.json'), encoding='utf-8'))[0]
        doc['bleu' if b'eg_cmn_G_Thunder_crw' in d else 'rouge'] = {k: e[k] for k in (
            'taux', 'tauxH', 'pas', 'pasH', 'creux', 'rayon', 'vie', 'r0', 'rH', 'taille', 'tailleH', 'kT', 'kC0', 'kA0')}
        doc['forme'] = {k: v for k, v in json.load(open(os.path.join(tmp, 'formes', e['forme'] + '.json'))).items() if k in ('i', 'p', 'u0')}
        shutil.copy(os.path.join(tmp, 'textures', e['tex'][0]['f'] + '.webp'), os.path.join(sortie, 'eclairs_dynamax.webp'))
    shutil.rmtree(tmp, ignore_errors=True)
    with open(os.path.join(sortie, 'eclairs_dynamax.json'), 'w') as f:
        json.dump(doc, f, separators=(',', ':'))
    print('eclairs_dynamax :', ', '.join(k for k in doc if k != 'forme'))


def main():
    if len(sys.argv) < 4:
        print('Usage : convertir_nuage_dynamax.py ARCHIVE_DU_ROMFS DOSSIER_GLB_EPEE SORTIE')
        return 2
    archive, glbs, sortie = sys.argv[1:4]
    os.makedirs(sortie, exist_ok=True)
    textures, modele, anim = {}, None, None
    for f in gfpak.lire(os.path.join(archive, 'g_effect', 'g_effect.gfpak')):
        d = f['data']
        if d[:4] == b'BNTX':
            for n, w, h, rgba, _f in bntx.lire(d):
                textures[n] = Image.frombytes('RGBA', (w, h), rgba)
            continue
        for lire in (gfbmdl.lire, gfbanm.lire):
            try:
                x = lire(d)
            except Exception:
                continue
            if modele is None and x.get('maillages'):
                modele = x
            elif anim is None and x.get('os') and x.get('images'):
                anim = x
    vers_glb.ecrire(modele, textures, os.path.join(sortie, 'nuage_dynamax_epee.glb'), animations=[('tourne', anim)])
    # eclairs projetes sur la peau des geants (« EffectTex » du shader Dynamax ; energieDynamax dans la page)
    if 'projection_effect_col' in textures:
        textures['projection_effect_col'].convert('RGB').save(os.path.join(sortie, 'energie_dynamax.png'))
    eclairs(archive, sortie)
    reglages = {}
    # Les fichiers gpokemon portent le numero de PAQUET interne d'Epee, pas
    # celui du Pokedex (pm0904 = Torgamord) : les catalogues du jeu font la
    # correspondance. Avant (23/12/2026), « pm0834 » etait pris pour le n° 834
    # (Torgamord recevait les reglages d'un autre Pokemon) et les Gigamax
    # (pmNNNN_81_00 : leurs propres agrandissement et taille de nuage) etaient
    # ignores. Cles : « n_forme » (Dynamax) et « n_forme_g » (Gigamax).
    import catalogue as af
    cat, cat_g = af.catalogue_epee(os.path.join(os.path.dirname(os.path.abspath(archive)), '..'))
    cat, cat_g = cat or {}, cat_g or {}
    for p in sorted(glob.glob(os.path.join(archive, 'gpokemon', 'pm*.gfpak'))):
        nom = os.path.basename(p)[:-6]
        gigamax = '_81' in nom
        table = cat_g if gigamax else cat
        n_f = table.get(nom) or table.get(nom + '_00')
        if n_f is None and not gigamax:
            m = re.match(r'pm(\d{4})_(\d\d)$', nom)  # ancien nommage, Pokemon de Kanto...
            n_f = (int(m[1]), int(m[2])) if m and int(m[1]) <= 807 else None
        modele_glb = next((x for x in (os.path.join(glbs, nom + '.glb'), os.path.join(glbs, nom + '_00.glb'))
                           if os.path.exists(x)), None)
        if n_f is None or modele_glb is None:
            continue
        fiche = gfpak.lire(p)[-1]['data']
        c = champs(fiche)
        if len(c) < 11 or c[4] <= 0 or c[10] <= 0:
            continue
        h = hauteur(modele_glb)
        if h > 0:
            reglages[f'{n_f[0]}_{n_f[1]}' + ('_g' if gigamax else '')] = [round(c[4], 2), round(c[10], 3), round(h, 3)] + (nuage(fiche) if gigamax else [])
    with open(os.path.join(sortie, 'nuage_dynamax.json'), 'w') as f:
        json.dump(reglages, f, separators=(',', ':'))
    print(f'nuage_dynamax_epee.glb, et reglages de {len(reglages)} Pokemon')
    return 0


if __name__ == '__main__':
    sys.exit(main())
