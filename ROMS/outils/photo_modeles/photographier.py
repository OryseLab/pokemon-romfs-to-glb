# -*- coding: utf-8 -*-
# Photographie tous les modèles 3D (.glb) de image\modeles_3d\ (sous-dossiers
# compris : epee, violet, za, ul, lpa, final\..., final\chimere\)
# pour repérer vite ceux qui ont un défaut après une modification.
# Lancé par LANCER.bat photos :
#   python photographier.py RACINE [filtres] [--refaire] [--paralleles N]
#
# Pour chaque modèle : une planche JPG de 3 vues (face et dos au repos, face
# pendant la 1re animation, à 0,5 s), rangée dans image\photos_modeles\ avec
# les mêmes sous-dossiers que image\modeles_3d\.
# Rapports dans image\photos_modeles\ :
#   - rapport_photos.csv : une ligne par modèle (s'ouvre dans Excel) ;
#   - problemes.txt      : seulement les modèles suspects, avec la raison.
# Relancer ne refait que les modèles nouveaux ou modifiés (--refaire : tout).
# Filtres : morceaux de chemin, ex. « chimere » ou « pm0025 ».
#
# Fonctionnement : un petit serveur web local (sur cet ordinateur seulement)
# sert la page page.html et les .glb ; un Chromium sans fenêtre (Playwright)
# l'affiche avec three.js, comme la visionneuse glTF en ligne, et enregistre
# l'image. Aucune connexion internet n'est utilisée pendant les photos.
import asyncio
import csv
import functools
import http.server
import json
import os
import sys
import threading
import time
import urllib.parse

ICI = os.path.dirname(os.path.abspath(__file__))

# seuils de détection (taille = diagonale de la boîte englobante)
RAPPORT_ANIM_MAX = 3.0   # le modèle grandit plus que ça en animation : sommets qui « explosent »
RAPPORT_ANIM_MIN = 0.2   # il rétrécit plus que ça : modèle écrasé
FOND = (128, 128, 128)   # couleur du fond de la page (#808080)


class Serveur(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):  # pas de messages à chaque fichier servi
        pass


def lancer_serveur(racine):
    gest = functools.partial(Serveur, directory=racine)
    srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), gest)  # port libre choisi par le système
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def image_vide(chemin, nb_vues=3):
    """Vues où rien ne se distingue du fond (modèle invisible, hors cadre, tout noir...)."""
    from PIL import Image
    im = Image.open(chemin).convert('RGB')
    w, h = im.size
    vides = []
    for i in range(nb_vues):
        vue = im.crop((i * w // nb_vues, 0, (i + 1) * w // nb_vues, h)).resize((100, 100))
        b = vue.tobytes()
        autres = sum(1 for j in range(0, len(b), 3) if max(abs(b[j + k] - FOND[k]) for k in range(3)) > 12)
        if autres < 20:  # moins de 0,2 % de l'image
            vides.append(('face repos', 'dos repos', 'face animation')[i])
    return vides


def diagnostic(rap, vides):
    """Liste des problèmes d'un modèle (vide si tout va bien)."""
    pb = []
    if rap is None:
        return ['page bloquée (délai dépassé)']
    pb += [e for e in rap.get('erreurs', [])]
    if rap.get('maillages') == 0:
        pb.append('aucun maillage')
    if rap.get('maillages') and rap.get('taille_repos') is None:
        pb.append('géométrie invalide (taille non calculable)')
    tr, ta = rap.get('taille_repos'), rap.get('taille_anim')
    if tr and ta:
        if ta / tr > RAPPORT_ANIM_MAX:
            pb.append(f'animation « {rap.get("animation_vue")} » : modèle {ta / tr:.1f} fois plus grand (sommets qui partent ?)')
        elif ta / tr < RAPPORT_ANIM_MIN:
            pb.append(f'animation « {rap.get("animation_vue")} » : modèle {tr / ta:.1f} fois plus petit (écrasé ?)')
    if rap.get('maillages') and rap.get('animations') == 0:
        pb.append('aucune animation (avertissement)')
    if vides:
        pb.append('vue sans modèle visible : ' + ', '.join(vides))
    return pb


async def photographier(liste, racine, sortie, url_base, paralleles, etat, avancement):
    from playwright.async_api import async_playwright
    args = []
    if sys.platform.startswith('linux'):  # sans carte graphique (tests)
        args = ['--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader']
    async with async_playwright() as p:
        nav = await p.chromium.launch(args=args)
        file = asyncio.Queue()
        for x in liste:
            file.put_nowait(x)

        async def ouvrier():
            page = await nav.new_page(viewport={'width': 1200, 'height': 400})
            while not file.empty():
                rel = file.get_nowait()
                glb = os.path.join(racine, 'image', 'modeles_3d', rel)
                jpg = os.path.join(sortie, os.path.splitext(rel)[0] + '.jpg')
                os.makedirs(os.path.dirname(jpg), exist_ok=True)
                chemin_web = '/image/modeles_3d/' + rel.replace(os.sep, '/')
                url = url_base + '?f=' + urllib.parse.quote(chemin_web)
                rap = None
                try:
                    await page.goto(url)
                    await page.wait_for_function('window.fini', timeout=120000)
                    rap = await page.evaluate('window.rapport')
                    await page.screenshot(path=jpg, type='jpeg', quality=80)
                except Exception as e:
                    rap = {'erreurs': [f'navigateur : {type(e).__name__}'], 'maillages': None}
                    await page.close()
                    page = await nav.new_page(viewport={'width': 1200, 'height': 400})
                vides = image_vide(jpg) if os.path.exists(jpg) and rap.get('maillages') else []
                etat[rel] = {'mtime': os.path.getmtime(glb), 'rapport': rap, 'problemes': diagnostic(rap, vides)}
                avancement()
            await page.close()

        await asyncio.gather(*[ouvrier() for _ in range(paralleles)])
        await nav.close()


def main():
    if len(sys.argv) < 2:
        print('Usage : photographier.py RACINE [filtres] [--refaire] [--paralleles N]')
        return 2
    racine = os.path.abspath(sys.argv[1])
    args = sys.argv[2:]
    refaire = '--refaire' in args
    paralleles = 4
    if '--paralleles' in args:
        paralleles = max(1, int(args[args.index('--paralleles') + 1]))
    filtres = [a for i, a in enumerate(args) if not a.startswith('--') and not (i and args[i - 1] == '--paralleles')]
    modeles = os.path.join(racine, 'image', 'modeles_3d')
    sortie = os.path.join(racine, 'image', 'photos_modeles')
    os.makedirs(sortie, exist_ok=True)
    # la page doit être servie par le même serveur que les modèles
    rel_page = os.path.relpath(os.path.join(ICI, 'page.html'), racine).replace(os.sep, '/')
    if rel_page.startswith('..'):
        print('photo_modeles doit être dans le dossier', racine)
        return 2

    tous = []
    for d, _sd, fs in os.walk(modeles):
        for f in fs:
            if f.lower().endswith('.glb'):
                tous.append(os.path.relpath(os.path.join(d, f), modeles))
    tous.sort()
    if filtres:
        tous = [t for t in tous if any(x.lower() in t.lower() for x in filtres)]

    chemin_etat = os.path.join(sortie, 'etat_photos.json')
    etat = {}
    if os.path.exists(chemin_etat):
        try:
            etat = json.load(open(chemin_etat, encoding='utf-8'))
        except Exception:
            etat = {}
    # on oublie les modèles qui n'existent plus
    for k in list(etat):
        if not os.path.exists(os.path.join(modeles, k)):
            del etat[k]

    a_faire = [t for t in tous if refaire or t not in etat
               or etat[t].get('mtime') != os.path.getmtime(os.path.join(modeles, t))
               or not os.path.exists(os.path.join(sortie, os.path.splitext(t)[0] + '.jpg'))]
    print(f'{len(tous)} modele(s) trouve(s), {len(a_faire)} a photographier ({paralleles} en parallele).')

    if a_faire:
        srv = lancer_serveur(racine)
        url_base = f'http://127.0.0.1:{srv.server_address[1]}/' + urllib.parse.quote(rel_page)
        t0 = time.time()
        compte = [0]

        def avancement():
            compte[0] += 1
            n = compte[0]
            if n % 25 == 0 or n == len(a_faire):
                print(f'  {n}/{len(a_faire)} ({time.time() - t0:.0f} s)', flush=True)
                json.dump(etat, open(chemin_etat, 'w', encoding='utf-8'), ensure_ascii=False)
        try:
            asyncio.run(photographier(a_faire, racine, sortie, url_base, paralleles, etat, avancement))
        finally:
            srv.shutdown()
            json.dump(etat, open(chemin_etat, 'w', encoding='utf-8'), ensure_ascii=False)

    # rapports (tous les modèles déjà photographiés, pas seulement ceux de ce lancement)
    with open(os.path.join(sortie, 'rapport_photos.csv'), 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.writer(f, delimiter=';')
        w.writerow(['modele', 'photo', 'etat', 'maillages', 'triangles', 'animations', 'animation photographiee',
                    'taille repos', 'taille animation', 'problemes'])
        for k in sorted(etat):
            e = etat[k]; r = e.get('rapport') or {}
            graves = [p for p in e['problemes'] if not p.endswith('(avertissement)')]
            w.writerow([k, os.path.splitext(k)[0] + '.jpg', 'PROBLEME' if graves else ('avertissement' if e['problemes'] else 'ok'),
                        r.get('maillages'), r.get('triangles'), r.get('animations'), r.get('animation_vue'),
                        r.get('taille_repos'), r.get('taille_anim'), ' | '.join(e['problemes'])])
    graves = {k: [p for p in e['problemes'] if not p.endswith('(avertissement)')] for k, e in etat.items()}
    graves = {k: v for k, v in graves.items() if v}
    with open(os.path.join(sortie, 'problemes.txt'), 'w', encoding='utf-8') as f:
        f.write(f'Modeles suspects : {len(graves)} sur {len(etat)} photographies.\n')
        f.write('Photo de chaque modele : image\\photos_modeles\\<meme chemin que le .glb>.jpg\n\n')
        for k in sorted(graves):
            f.write(f'{k}\n')
            for p in graves[k]:
                f.write(f'    - {p}\n')
    print(f'Termine : {len(etat)} modele(s) photographie(s), {len(graves)} suspect(s).')
    print('Voir image\\photos_modeles\\problemes.txt et rapport_photos.csv')
    return 0


if __name__ == '__main__':
    sys.exit(main())
