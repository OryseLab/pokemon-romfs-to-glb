# -*- coding: utf-8 -*-
"""Catalogues des jeux : dossier du modèle -> n° du Pokédex et forme. Les numéros de fichiers ne suivent pas
toujours le Pokédex (Magearna = pm0882_11 ; pm0801 = Vorastérie)."""
import os

def catalogue(chemin_romfs):
    """Catalogue d'un jeu Trinity : dossier du modèle -> (n° Pokédex, forme, sexe).
    Les numéros de dossier ne suivent pas toujours le Pokédex (Magearna = pm0882
    dans Z-A, pm0801 = Vorastérie dans Violet)."""
    import convertir_trinity as ct
    rf = ct.romfs(chemin_romfs)
    cat_ = ct.racine(rf.lire(ct.prefixe(rf).replace('/data', '') + '/catalog/catalog/poke_resource_table.trpmcatalog'))
    table = {}
    for e in cat_.vtab(1):
        si = e.tab(0)
        s = e.s_(1) or ''
        if si is None or '/' not in s:
            continue
        table.setdefault(s.split('/')[1], (si.sc(0, 'H'), si.sc(1, 'H'), si.sc(2, 'B')))
    # Le catalogue donne le n° INTERNE du jeu : identique au Pokédex national
    # jusqu'au n° 905, différent pour la 9e génération (interne 1024 = Pomdorochi
    # n° 1012, Terapagos = interne 1021). La table des Pokémon du jeu
    # (personal_array) donne la correspondance interne -> national.
    nat = {}
    try:
        for e in ct.racine(rf.lire('avalon/data/personal_array.bin')).vtab(0):
            interne, forme, national, _x = e.st(0, '4H')
            if forme == 0:
                nat[interne] = national
    except Exception as ex:
        print('  table interne -> Pokedex illisible :', ex)
    return {d: (nat.get(i, i), f, s_) for d, (i, f, s_) in table.items()}

def catalogue_epee(chemin_romfs):
    """Catalogues d'Épée : paquet (pm0901_00_00...) -> (n° Pokédex, forme).
    Le 2e catalogue (gpoke) liste les Gigamax."""
    import fb
    if not chemin_romfs:
        return None, None
    tables = []
    for nom in ('poke_resource_table', 'gpoke_resource_table'):
        p = os.path.join(chemin_romfs, 'bin', 'pokemon', 'table', nom + '.gfbpmcatalog')
        if not os.path.exists(p):
            return None, None
        t = {}
        for e in fb.racine(open(p, 'rb').read()).vtab(1):
            si = e.tab(0)
            paquet = os.path.basename(e.s_(3) or '')
            if si is not None and paquet.endswith('.gfpak'):
                t.setdefault(paquet[:-6], (si.sc(0, 'H'), si.sc(1, 'H')))
        tables.append(t)
    return tables[0], tables[1]
