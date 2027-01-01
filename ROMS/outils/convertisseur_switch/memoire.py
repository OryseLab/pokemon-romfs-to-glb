# -*- coding: utf-8 -*-
# Nombre de conversions à lancer en même temps, selon les cœurs du processeur ET
# la mémoire libre. Avant : un modèle par cœur, sans regarder la mémoire ; avec
# d'autres programmes ouverts, le PC en manquait (MemoryError, 49 modèles de
# Légendes Z-A en échec le 23/12/2026). Utilisé par convertir_trinity, _gfpak,
# _ul, _bdsp et assembler_chimere.
import os
import sys
import time

GO = 1024 ** 3


def memoire_libre():
    """Mémoire encore utilisable, en octets (None si inconnue)."""
    try:
        if sys.platform == 'win32':
            import ctypes

            class Etat(ctypes.Structure):
                _fields_ = [('taille', ctypes.c_ulong), ('charge', ctypes.c_ulong)] + [
                    (n, ctypes.c_ulonglong) for n in ('phys', 'phys_libre', 'page', 'page_libre',
                                                      'virt', 'virt_libre', 'virt_ext')]
            e = Etat()
            e.taille = ctypes.sizeof(Etat)
            if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(e)):
                return None
            # page_libre = ce que Windows accepte encore de promettre : c'est
            # quand il n'en reste plus que Python annonce MemoryError
            return min(e.phys_libre, e.page_libre)
        for ligne in open('/proc/meminfo'):
            if ligne.startswith('MemAvailable:'):
                return int(ligne.split()[1]) * 1024
    except Exception:
        pass
    return None


def nb_processus(go_par_modele=0.7, reserve_go=1.0):
    coeurs = max(1, (os.cpu_count() or 2) - 1)
    libre = memoire_libre()
    if libre is None:
        return min(coeurs, 4)
    n = max(1, min(coeurs, int((libre - reserve_go * GO) / (go_par_modele * GO))))
    print(f'Memoire libre : {libre / GO:.1f} Go -> {n} conversion(s) en meme temps', flush=True)
    return n


def convertir_tout(fonction, taches, chunksize=1):
    """Comme Pool.imap_unordered, mais les modèles qui ont manqué de mémoire sont
    refaits à la fin, un par un. « fonction » renvoie (nom, etat, info)."""
    from multiprocessing import Pool
    a_refaire = []
    with Pool(nb_processus()) as pool:
        for tache, r in pool.imap_unordered(_appel, [(fonction, t) for t in taches], chunksize=chunksize):
            if r[1] == 'echec' and 'MemoryError' in str(r[2]):
                a_refaire.append(tache)
            else:
                yield r
    if a_refaire:
        print(f'  Memoire insuffisante pour {len(a_refaire)} modele(s) : repris un par un...', flush=True)
        with Pool(1, maxtasksperchild=4) as pool:
            for _t, r in pool.imap(_appel, [(fonction, t) for t in a_refaire]):
                yield r


def _appel(x):
    fonction, tache = x
    return tache, fonction(tache)


def tout_faire(fonction, taches, journal, pas=25, chunksize=1, fait=None):
    """Lance « fonction » sur chaque tâche, affiche l'avancement et note les échecs dans « journal ».
    Renvoie {état: nombre}. « fait » reçoit (nom, état, info) de chaque modèle terminé."""
    t0, bilan = time.time(), {}
    print(f'{len(taches)} modele(s) a faire', flush=True)
    os.makedirs(os.path.dirname(journal), exist_ok=True)
    with open(journal, 'w', encoding='utf-8') as j:
        for i, (nom, etat, info) in enumerate(convertir_tout(fonction, taches, chunksize), 1):
            bilan[etat] = bilan.get(etat, 0) + 1
            if etat == 'echec':
                j.write(f'[ECHEC] {nom}\n{info}\n'); j.flush()
                print(f'  ECHEC {nom} (voir {os.path.basename(journal)})', flush=True)
            if fait:
                fait(nom, etat, info, j)
            if i % pas == 0 or i == len(taches):
                print(f'  {i}/{len(taches)} ({time.time() - t0:.0f} s)', flush=True)
    noms = {'ok': 'fait(s)', 'deja': 'deja a jour', 'vide': 'sans modele', 'echec': 'echec(s)'}
    print('Termine : ' + ', '.join(f'{bilan.get(k, 0)} {x}' for k, x in noms.items()) + '.', flush=True)
    return bilan
