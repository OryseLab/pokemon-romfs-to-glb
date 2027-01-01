# -*- coding: utf-8 -*-
"""Un seul point d'entrée pour convertir les modèles de Pokémon.

    python lancer.py                    menu
    python lancer.py tout               toute la bibliothèque, dans l'ordre
    python lancer.py tout 146 658       toute la chaîne pour ces numéros du Pokédex seulement
    python lancer.py epee pm0025        une étape, avec un nom de modèle du jeu
    python lancer.py chimeres 25 658    la dernière étape seule, pour ces numéros
    python lancer.py voir               visionneuse (http://localhost:8765/visionneuse/)
    python lancer.py voir C:\\Pokemon    visionneuse, avec la bibliothèque (image/modeles_3d) d'un autre dossier
    python lancer.py verifier           ce qui manque pour chaque étape

Rien n'est refait deux fois : chaque convertisseur saute ce qui est à jour.
Un jeu absent de ROMS est sauté. Marche sous Windows et Linux."""
import base64
import functools
import glob
import http.server
import json
import importlib.util
import os
import subprocess
import sys
import webbrowser

RACINE = os.path.dirname(os.path.abspath(__file__))
ROMS = os.path.join(RACINE, 'ROMS')
CONV = os.path.join(ROMS, 'outils', 'convertisseur_switch')
MOD = os.path.join(RACINE, 'image', 'modeles_3d')
MODULES = {'numpy': 'numpy', 'PIL': 'pillow', 'lz4': 'lz4', 'texture2ddecoder': 'texture2ddecoder', 'ooz': 'pyooz',
           'openpyxl': 'openpyxl', 'UnityPy': 'UnityPy', 'scipy': 'scipy'}


class Manque(Exception):
    """Il manque un jeu ou une étape précédente : l'étape est sautée, ce n'est pas une erreur."""


def rom(*morceaux):
    """Chemin dans ROMS ; Manque si le jeu n'y est pas."""
    p = os.path.join(ROMS, *morceaux)
    if not os.path.exists(p): raise Manque('absent : ROMS' + os.sep + os.path.join(*morceaux))
    return p


def rom_3ds(jeu, *archive):
    """Romfs 3DS : directement dans le dossier du jeu, ou dans son sous-dossier (numéro de titre)."""
    for d in [os.path.join(ROMS, jeu)] + sorted(glob.glob(os.path.join(ROMS, jeu, '*'))):
        if os.path.exists(os.path.join(d, *archive)): return d
    raise Manque('absent : %s dans ROMS%s%s' % ('/'.join(archive), os.sep, jeu))


def py(script, *args, dossier=CONV):
    """Lance un convertisseur ; vrai si tout s'est bien passé."""
    print('  >', os.path.basename(script), *[os.path.relpath(a, RACINE) if os.path.isabs(str(a)) and str(a).startswith(RACINE) else a for a in args], flush=True)
    return subprocess.call([sys.executable, os.path.join(dossier, script), *map(str, args)]) == 0


def noms_animations(jeu, *args):
    """Les jeux Switch ne gardent qu'une empreinte du nom des animations : recherche faite une seule fois."""
    temoin = os.path.join(CONV, 'recherche_noms_%s.ok' % jeu)
    if not os.path.exists(temoin) and py('retrouver_noms_animations.py', *args): open(temoin, 'w').close()


# --------------------------------------------------------------- les modèles, jeu par jeu
def epee(f):
    e = rom('romfs-epee', 'bin', 'archive', 'pokemon'); noms_animations('epee', 'epee', e)
    return py('convertir_gfpak.py', e, os.path.join(MOD, 'epee'), '--toutes-animations', *f)


def _trinity(dossier, sortie, f):
    rom(dossier, 'arc', 'data.trpfs'); noms_animations(dossier[6:], 'trinity', os.path.join(ROMS, dossier))
    return py('convertir_trinity.py', os.path.join(ROMS, dossier), os.path.join(MOD, sortie), '--toutes-animations', *f)


def violet(f): return _trinity('romfs-violet', 'violet', f)
def za(f): return _trinity('romfs-ZA', 'za', f)


def arceus(f):
    rom('romfs-LPA', 'bin', 'archive', 'pokemon')
    return py('convertir_trinity.py', os.path.join(ROMS, 'romfs-LPA'), os.path.join(MOD, 'lpa'), '--toutes-animations', *f)


def ultra(f):
    d = rom_3ds('romfs-UL', 'a', '0', '9', '4')
    return py('convertir_ul.py', os.path.join(d, 'a', '0', '9', '4'), os.path.join(MOD, 'ul'), *f)


def saphir(f):
    d = rom_3ds('romfs-SA', 'a', '0', '0', '8')
    return py('convertir_rosa.py', os.path.join(d, 'a', '0', '0', '8'), os.path.join(MOD, 'rosa'), *f)


def perle(f):
    rom('romfs-SP', 'Data', 'StreamingAssets')
    return py('convertir_bdsp.py', os.path.join(ROMS, 'romfs-SP'), os.path.join(MOD, 'bdsp'), *f)


# --------------------------------------------------------------- la bibliothèque
def chimeres(f): return py('assembler_chimere.py', RACINE, *f)          # les corrections par Pokémon en font partie


# --------------------------------------------------------------- Téracristal et Dynamax
OGERPON = ['pm1120_%d_99' % k for k in (11, 12, 13, 14)]


def tera(f):
    rom('romfs-violet', 'arc', 'data.trpfd'); arc = os.path.join(ROMS, 'romfs-violet', 'arc')
    ok = py('convertir_lustres_tera.py', arc, os.path.join(MOD, 'effets'))          # 19 lustres, peau de cristal, place de chacun
    if not os.path.exists(os.path.join(MOD, 'effets', 'particules', 'tera_permanents.json')):    # lumière au sol, éclats et bulles de chaque type
        ok &= py('convertir_effets_tera.py', arc, os.path.join(MOD, 'effets', 'particules'))
    return py('convertir_trinity.py', os.path.join(ROMS, 'romfs-violet'), os.path.join(MOD, 'violet'), *OGERPON, '--toutes-animations') and ok


def dynamax(f):
    rom('romfs-epee', 'bin', 'archive', 'g_effect')
    return py('convertir_nuage_dynamax.py', os.path.join(ROMS, 'romfs-epee', 'bin', 'archive'), os.path.join(MOD, 'epee'), os.path.join(MOD, 'effets'))


# --------------------------------------------------------------- contrôle
def photos(f):
    if importlib.util.find_spec('playwright') is None:
        subprocess.check_call([sys.executable, '-m', 'pip', 'install', '--user', '--quiet', 'playwright'])
    subprocess.check_call([sys.executable, '-m', 'playwright', 'install', 'chromium'])
    return py('photographier.py', RACINE, *f, dossier=os.path.join(ROMS, 'outils', 'photo_modeles'))


def paquet_effets(ou):
    """Lustres, masques et nuage réunis dans effets/visionneuse_effets.js : la visionneuse le charge seule, même ouverte par
    double-clic. Données du jeu : ce fichier reste dans image/, jamais dans le dépôt."""
    d = os.path.join(ou, 'image', 'modeles_3d', 'effets'); s = os.path.join(d, 'visionneuse_effets.js'); l = os.path.join(d, 'lustres_tera')
    L = [p for m in ('nuage_dynamax*', 'eclairs_dynamax.*', 'energie_dynamax.png') for p in glob.glob(os.path.join(d, m))]
    L += [p for m in ('lustre_tera_*.glb', 'masque_tera_*.glb', 'teracristal.json', 'facettes_nrm.png', 'placement_chimeres.json') for p in glob.glob(os.path.join(l, m))]
    # effets du Téracristal au sol et autour du lustre : réglages, images et petites formes
    at = os.path.join(d, 'particules'); dit = set()
    for p in [p for m in ('prism', 'parts', 'crown') for p in glob.glob(os.path.join(at, 'effets', 'sv_ej_%s*.json' % m))]:
        L.append(p)
        with open(p, encoding='utf-8') as f: e = json.load(f)
        for x in e:
            dit |= {os.path.join(at, 'textures', t['f'] + '.webp') for t in x.get('tex', []) if t} | {os.path.join(at, 'formes', x[k] + '.json') for k in ('forme', 'volForme') if x.get(k)}
    L += [p for p in sorted(dit) + [os.path.join(at, 'textures', 'sv_pm1130_13_00_body_a_specular_prb.png')] if os.path.exists(p)]
    if not L or os.path.exists(s) and os.path.getmtime(s) >= max(map(os.path.getmtime, L)): return
    with open(s + '.tmp', 'w', encoding='ascii') as f:
        f.write('window.EFFETS_LOCAUX = {\n')
        for p in sorted(L):
            with open(p, 'rb') as g: f.write('%s: "%s",\n' % (json.dumps(os.path.relpath(p, os.path.dirname(d)).replace(os.sep, '/')), base64.b64encode(g.read()).decode()))
        f.write('};\n')
    os.replace(s + '.tmp', s); print('Effets de la visionneuse réunis :', os.path.relpath(s, ou))


def voir(f, port=8765):
    """Petit serveur local : la page peut alors lire la bibliothèque. Visible de cet ordinateur seulement."""
    # bibliothèque : dossier demandé, sinon celui-ci, sinon le dossier au-dessus
    ou = next((d for d in [' '.join(f)] * bool(f) + [RACINE, os.path.dirname(RACINE)] if os.path.isdir(os.path.join(d, 'image', 'modeles_3d'))), RACINE)
    print('Bibliothèque :', os.path.join(ou, 'image', 'modeles_3d') if os.path.isdir(os.path.join(ou, 'image')) else 'aucune pour l\'instant')

    paquet_effets(ou)

    class S(http.server.SimpleHTTPRequestHandler):
        def translate_path(self, chemin):
            p = super().translate_path(chemin)
            image = os.path.join(RACINE, 'image')
            return os.path.join(ou, 'image') + p[len(image):] if p == image or p.startswith(image + os.sep) else p

        extensions_map = dict(http.server.SimpleHTTPRequestHandler.extensions_map, **{'.js': 'text/javascript', '.glb': 'model/gltf-binary'})
        def log_message(self, *a): pass
        def end_headers(self):
            self.send_header('Cache-Control', 'no-cache'); super().end_headers()   # un modèle refait se voit tout de suite
    with http.server.ThreadingHTTPServer(('127.0.0.1', port), functools.partial(S, directory=RACINE)) as h:
        url = 'http://localhost:%d/visionneuse/' % port
        print('Visionneuse :', url, '(Ctrl+C pour arrêter)'); webbrowser.open(url)
        try: h.serve_forever()
        except KeyboardInterrupt: pass
    return True


def verifier(f):
    print('Python', sys.version.split()[0])
    for m, p in MODULES.items(): print('  %-18s %s' % (p, 'ok' if importlib.util.find_spec(m) else 'à installer (automatique au premier lancement)'))
    for d, t in (('romfs-epee', 'Épée / Bouclier'), ('romfs-violet', 'Écarlate / Violet'), ('romfs-ZA', 'Légendes Z-A'), ('romfs-LPA', 'Légendes Arceus'),
                 ('romfs-SP', 'Diamant Étincelant / Perle Scintillante'), ('romfs-UL', 'Ultra-Soleil / Ultra-Lune'), ('romfs-SA', 'Saphir Alpha')):
        print('  ROMS/%-18s %-8s %s' % (d, 'présent' if os.path.isdir(os.path.join(ROMS, d)) else 'absent', t))
    return True


ETAPES = [  # nom, fonction, dans « tout », explication
    ('epee', epee, 1, 'modèles d\'Épée / Bouclier'), ('violet', violet, 1, 'modèles d\'Écarlate / Violet'), ('za', za, 1, 'modèles de Légendes Z-A'),
    ('arceus', arceus, 1, 'modèles de Légendes Arceus'), ('ultra', ultra, 1, 'modèles d\'Ultra-Soleil / Ultra-Lune'), ('saphir', saphir, 1, 'Pikachu Cosplayeur (Saphir Alpha)'),
    ('perle', perle, 1, 'modèles de Diamant Étincelant / Perle Scintillante'), 
    ('chimeres', chimeres, 1, 'bibliothèque : le meilleur maillage, les meilleures animations, les corrections'),
    ('tera', tera, 1, 'Téracristal : lustres, cristal, masques d\'Ogerpon'), ('dynamax', dynamax, 1, 'nuage rouge du Dynamax'),
    ('photos', photos, 0, 'photographie tous les modèles, signale les suspects'),
    ('voir', voir, 0, 'visionneuse'), ('verifier', verifier, 0, 'ce qui est présent, ce qui manque')]
SANS_MODULES = {'voir', 'verifier'}


def bibliotheques():
    manque = [p for m, p in MODULES.items() if importlib.util.find_spec(m) is None]
    if manque:
        print('Installation des bibliothèques :', ', '.join(manque), flush=True)
        if subprocess.call([sys.executable, '-m', 'pip', 'install', '--user', '--quiet', *manque]):
            sys.exit('L\'installation a échoué : vérifie la connexion internet, ou lance  pip install -r requirements.txt')


JEUX = {'epee': ('epee', 'epee_gmax'), 'violet': ('violet',), 'za': ('za',), 'arceus': ('lpa',), 'ultra': ('ul',), 'saphir': ('rosa',), 'perle': ('bdsp',)}


def noms_des_numeros(numeros):
    """Étape -> modèles de ces numéros, d'après ce qui est déjà converti ; rien encore : « pm » + numéro."""
    sys.path.insert(0, CONV)
    import assembler_chimere
    dispo = assembler_chimere.sources(RACINE); noms = {}
    for etape, jeux in JEUX.items():
        t = {os.path.basename(a)[:-4] for j in jeux for (n, _f), (a, _b) in dispo[j].items() if n in numeros}
        if etape == 'perle': t = {x[:9] for x in t}
        noms[etape] = sorted(t) or ['pm%04d' % n for n in sorted(numeros)]
    return noms


def lance(noms, filtres):
    if set(noms) - SANS_MODULES: bibliotheques()
    # numéros du Pokédex -> noms de modèles de chaque jeu (ils ne suivent pas toujours le Pokédex)
    numeros = {int(x) for x in filtres if x.isdigit()}; modeles = [x for x in filtres if not x.isdigit()]
    par_jeu = noms_des_numeros(numeros) if numeros and set(noms) & set(JEUX) else {}
    bilan = []
    for n, fn, _t, texte in ETAPES:
        if n not in noms: continue
        if n not in SANS_MODULES: print('\n=== %s : %s' % (n, texte), flush=True)
        try: bilan.append((n, 'ok' if fn(par_jeu[n] + modeles if n in par_jeu else filtres) else 'ERREURS (voir plus haut et les journaux dans image/modeles_3d)'))
        except Manque as m: print('  sauté,', m); bilan.append((n, 'sauté'))
    if {'tera', 'dynamax', 'chimeres'} & set(noms): paquet_effets(RACINE)
    if len(bilan) > 1:
        print('\nBilan'); [print('  %-12s %s' % x) for x in bilan]
    return 1 if any(b.startswith('ERREURS') for _n, b in bilan) else 0


def main(args):
    if hasattr(sys.stdout, 'reconfigure'): sys.stdout.reconfigure(errors='replace')
    connus = [e[0] for e in ETAPES]
    if not args:
        print('Que veux-tu faire ?\n   0  tout : la bibliothèque complète (plusieurs heures)')
        for k, (n, _f, _t, x) in enumerate(ETAPES, 1): print('  %2d  %-11s %s' % (k, n, x))
        try: r = input('\nNuméro ou nom (Entrée pour quitter) : ').split()
        except EOFError: r = []
        if not r: return 0
        args = [('tout' if r[0] == '0' else connus[int(r[0]) - 1]) if r[0].isdigit() and int(r[0]) <= len(connus) else r[0]] + r[1:]
    if args[0] in ('-h', '--help', 'aide'): print(__doc__); return 0
    if args[0] == 'tout': return lance({e[0] for e in ETAPES if e[2]}, args[1:])
    if args[0] not in connus: print('Étape inconnue : %s\nÉtapes : tout, %s' % (args[0], ', '.join(connus))); return 2
    return lance({args[0]}, args[1:])


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
