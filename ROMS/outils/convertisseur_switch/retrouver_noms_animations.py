# Retrouve le nom des animations que les convertisseurs ne reconnaissent pas.
#
# Pourquoi : les jeux Switch ne gardent pas le nom des fichiers, seulement
# un « hash » (empreinte FNV-1a 64 bits) du chemin complet. On ne peut donc
# reconnaître une animation qu'en devinant son nom, puis en vérifiant que son
# hash tombe juste. Les listes noms_animations.txt (Épée) et
# codes_animations_trinity.txt (Écarlate/Violet, Z-A) contiennent les noms
# déjà connus ; ce script en essaie des milliers d'autres, fabriqués à partir
# des mots déjà connus (attente, attaque, marche...), et ajoute aux listes
# ceux qui tombent juste. Les conversions suivantes les reconnaîtront.
#
# Usage :
#   retrouver_noms_animations.py epee    DOSSIER_GFPAK
#   retrouver_noms_animations.py trinity DOSSIER_ROMFS
import os
import re
import sys
import time

import numpy as np

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)

P = np.uint64(0x100000001b3)
H0 = 0xcbf29ce484222645

# mots ajoutés à ceux des listes connues (vocabulaire des animations de Game Freak)
MOTS_EN_PLUS = (
    'wait', 'idle', 'defaultwait', 'battlewait', 'defaultidle', 'battleidle', 'walk', 'run', 'dash',
    'swim', 'swimwait', 'swimidle', 'fly', 'flywait', 'hover', 'dive', 'float', 'jump', 'jumpup',
    'jumpdown', 'land', 'fall', 'notice', 'refresh', 'rest', 'sleep', 'drowse', 'yawn', 'look',
    'lookaround', 'turn', 'turn_l', 'turn_r', 'roar', 'glad', 'happy', 'sad', 'angry', 'mad', 'hate',
    'fear', 'surprise', 'question', 'eat', 'drink', 'dig', 'shake', 'spin', 'roll', 'appeal',
    'megaappeal', 'attack', 'rangeattack', 'directionattack', 'charge', 'beam', 'wideuse', 'damage',
    'down', 'faint', 'stun', 'guard', 'dodge', 'hit', 'impact', 'win', 'lose', 'loop', 'gloop',
    'eye', 'mouth', 'blink', 'emote', 'pose', 'change', 'transform', 'evolve', 'capture', 'release',
    'stepout', 'sit', 'stand', 'climb', 'buturi', 'tokusyu', 'damageS', 'respond', 'touch', 'play',
    'move', 'lonely', 'merge', 'tera', 'ride', 'wildshot', 'action',
)
VARIANTES = ('', 'A', 'B', 'C', 'D')
NUMEROS = ('01', '02', '03', '04', '05', '06')
FINS = ('', '_start', '_loop', '_end')


def fnv64(s):
    h = H0
    for c in s.encode():
        h ^= c
        h = (h * 0x100000001b3) & 0xFFFFFFFFFFFFFFFF
    return h


class Candidats:
    """Fins de chemins candidates, préparées une fois pour un calcul de hash rapide."""

    def __init__(self, textes):
        self.textes = list(dict.fromkeys(textes))
        b = [t.encode() for t in self.textes]
        L = max(len(x) for x in b)
        self.lg = np.array([len(x) for x in b], np.int32)
        m = np.zeros((len(b), L), np.uint8)
        for i, x in enumerate(b):
            m[i, :len(x)] = np.frombuffer(x, np.uint8)
        self.m = m

    def hashes(self, debut):
        """hash de debut + chaque candidat : on part de l'état après « debut »
        et on continue caractère par caractère, pour tous les candidats à la fois."""
        h = np.full(len(self.lg), fnv64(debut), np.uint64)
        with np.errstate(over='ignore'):
            for j in range(self.m.shape[1]):
                actif = self.lg > j
                hn = (h ^ self.m[:, j].astype(np.uint64)) * P
                h = np.where(actif, hn, h)
        return h

    def chercher(self, debut, cibles):
        if not cibles:
            return {}
        h = self.hashes(debut)
        c = np.array(sorted(cibles), np.uint64)
        idx = np.nonzero(np.isin(h, c))[0]
        return {int(h[i]): self.textes[i] for i in idx}


def _tiges(courts):
    """« ba20_buturi01 » -> (« ba20_ », « buturi ») ; « defaultwait01_loop » -> (« », « defaultwait »)."""
    cats, tiges = set(), set()
    for c in courts:
        m = re.match(r'^((?:[a-z]{2}\d{2}_)?)(.*?)([A-D]?)(\d{2})(_start|_loop|_end)?$', c)
        if m:
            cats.add(m.group(1))
            tiges.add(m.group(2))
    return cats, tiges


def _ajouter(fichier, lignes):
    """Ajoute des lignes à une liste (copie de sécurité la 1re fois, rien n'est effacé)."""
    if not lignes:
        return
    sauve = fichier + '.avant_recherche.bak'
    if not os.path.exists(sauve):
        open(sauve, 'wb').write(open(fichier, 'rb').read())
    deja = {l.strip() for l in open(fichier, encoding='utf-8')}
    with open(fichier, 'a', encoding='utf-8') as f:
        for l in lignes:
            if l not in deja:
                f.write(l + '\n')
                deja.add(l)


# --------------------------------------------------------------------- Épée
def epee(dossier, filtres=()):
    import gfpak, gfbanm, gfbmdl
    liste = os.path.join(ICI, 'noms_animations.txt')
    modeles = [l.strip() for l in open(liste, encoding='utf-8') if l.strip()]
    courts = [m[len('pmXXXX_00_'):-len('.gfbanm')] for m in modeles if m.endswith('.gfbanm')]
    cats, tiges = _tiges(courts)
    tiges |= set(MOTS_EN_PLUS)
    cats |= {''}
    cand = Candidats(f'{c}{t}{v}{n}{f}.gfbanm' for c in sorted(cats) for t in sorted(tiges)
                     for v in VARIANTES for n in NUMEROS for f in FINS)
    print(f'{len(cand.textes)} noms candidats par dossier')
    archives = sorted(n for n in os.listdir(dossier) if n.lower().endswith('.gfpak'))
    if filtres:  # pour un essai sur quelques Pokémon seulement
        archives = [a for a in archives if any(f in a for f in filtres)]
    trouves, restants, t0 = [], 0, time.time()
    for k, a in enumerate(archives, 1):
        nom = a[:-6]
        try:
            fs = gfpak.lire(os.path.join(dossier, a))
        except Exception:
            continue
        bases = {nom, nom.rsplit('_', 1)[0]}
        for f in fs:
            try:
                m = gfbmdl.lire(f['data'])
                if m['os'] and m['os'][0]['nom']:
                    bases.add(m['os'][0]['nom'])
            except Exception:
                pass
        connus = gfbanm.noms_possibles(modeles, sorted(bases))
        inconnus = set()
        for f in fs:
            if f['hash'] in connus:
                continue
            try:
                if gfbanm.lire(f['data']).get('os'):
                    inconnus.add(f['hash'])
            except Exception:
                pass
        for d in sorted(bases):
            for b in sorted(bases):
                if not inconnus:
                    break
                for h, fin in cand.chercher(f'bin/pokemon/{d}/anm/{b}_', inconnus).items():
                    inconnus.discard(h)
                    ligne = 'pmXXXX_00_' + fin
                    if ligne not in modeles:
                        modeles.append(ligne)
                        trouves.append(ligne)
                        print(f'  trouve : {b}_{fin}')
        restants += len(inconnus)
        if k % 50 == 0 or k == len(archives):
            print(f'  {k}/{len(archives)} archives ({int(time.time() - t0)} s)')
    _ajouter(liste, trouves)
    print(f'Termine : {len(trouves)} nouveau(x) nom(s), {restants} animation(s) encore sans nom.')


# ------------------------------------------------------------ Écarlate / Z-A
def trinity(chemin_romfs, filtres=()):
    import trinity as tri, convertir_trinity as ct
    liste = os.path.join(ICI, 'codes_animations_trinity.txt')
    codes = [l.strip() for l in open(liste, encoding='utf-8') if l.strip()]
    numeros = sorted({c[:5] for c in codes if re.match(r'^\d{5}_', c)})
    _cats, tiges = _tiges(c[6:] for c in codes)
    tiges |= set(MOTS_EN_PLUS)
    # Essayer tous les mots avec tous les numéros serait trop long (des millions
    # de noms par modèle). On essaie, du plus probable au moins probable :
    #  1) chaque code connu avec un autre numéro d'ordre ou une autre fin (_loop...) ;
    #  2) chaque nom connu avec chacun des numéros connus ;
    #  3) les mots en plus avec chacun des numéros connus.
    textes = []
    for c in codes:
        m = re.match(r'^(\d{5})_(.*?)(\d{2})(_start|_loop|_end)?$', c)
        if m:
            textes += [f'{m.group(1)}_{m.group(2)}{n}{f}' for n in NUMEROS for f in FINS]
    courts_connus = sorted({c[6:] for c in codes})
    textes += [f'{n}_{c}' for n in numeros for c in courts_connus]
    textes += [f'{n}_{t}{v}{f}' for n in numeros for t in MOTS_EN_PLUS for v in ('01', '02') for f in FINS]
    cand = Candidats(t + '.tranm' for t in textes)
    print(f'{len(cand.textes)} noms candidats par modele')
    rf = ct.romfs(chemin_romfs)
    pre = ct.prefixe(rf)
    noms = ct.liste_modeles(rf)
    if filtres:
        noms = [n for n in noms if any(f in n for f in filtres)]
    # paquets de chaque modèle (leur nom contient le dossier du modèle)
    paquets = {}
    for i, n in enumerate(rf.noms):
        m = re.search(r'pokemondatapm(\d{4})(pm\1_\d{2}_\d{2})', n)
        if m:
            paquets.setdefault(m.group(2), []).append(i)
    trouves, restants, t0 = [], 0, time.time()
    for k, nom in enumerate(noms, 1):
        dossier = f'{pre}/{nom[:6]}/{nom}'
        b_skl = rf.lire(f'{dossier}/{nom}.trskl')
        os_noms = set()
        if b_skl:
            try:
                os_noms = {o['nom'] for o in tri.lire_squelette(b_skl)[0]}
            except Exception:
                pass
        connus = {fnv64(f'{dossier}/{nom}_{c}.tranm') for c in codes}
        inconnus = set()
        for i in paquets.get(nom, []):
            try:
                p = rf.paquet(i)
            except Exception:
                continue
            for h, d in p.items():
                if h in connus:
                    continue
                try:
                    an = tri.lire_animation(d)
                except Exception:
                    continue
                # une vraie animation anime des os du squelette de ce modèle
                if an['os'] and (not os_noms or set(an['os']) & os_noms):
                    inconnus.add(h)
        for h, fin in cand.chercher(f'{dossier}/{nom}_', inconnus).items():
            inconnus.discard(h)
            code = fin[:-len('.tranm')]
            if code not in codes:
                codes.append(code)
                trouves.append(code)
                print(f'  trouve : {nom}_{code}')
        restants += len(inconnus)
        if k % 50 == 0 or k == len(noms):
            print(f'  {k}/{len(noms)} modeles ({int(time.time() - t0)} s)')
    _ajouter(liste, trouves)
    print(f'Termine : {len(trouves)} nouveau(x) code(s), {restants} animation(s) encore sans nom.')


def main():
    if len(sys.argv) < 3 or sys.argv[1] not in ('epee', 'trinity'):
        print('Usage : retrouver_noms_animations.py epee DOSSIER_GFPAK')
        print('        retrouver_noms_animations.py trinity DOSSIER_ROMFS')
        return 2
    (epee if sys.argv[1] == 'epee' else trinity)(sys.argv[2], sys.argv[3:])
    return 0


if __name__ == '__main__':
    sys.exit(main())
