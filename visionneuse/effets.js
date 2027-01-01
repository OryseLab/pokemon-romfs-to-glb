// effets.js : tout ce qu'un fichier .glb ne sait pas jouer seul.
// Fonctions reprises telles quelles du projet d'origine (three.js 0.170) : flammes, gaz, reflets,
// paupières, étoiles, coques transparentes, Téracristal, nuage du Dynamax. La théorie et les formules
// sont dans docs/SHADERS.md ; les consignes lues ici (« extras » du .glb) sont écrites par les convertisseurs.
//
// Usage :  v = { THREE, loader, renderer, scene, camera, mixer, objet, gltf, fichier, morceaux, tempsEtoiles: { value: 0 } }
//          voir index.html, fonction affiche().
// Aucun modèle ni texture n'est contenu ici.
window.EFFETS = (() => {
'use strict';
// --- ce que la visionneuse règle ---
let RACINE = '../';                                   // dossier qui contient image/modeles_3d
let DOSSIER_CHIMERES = '', DOSSIER_LUSTRES = '', DOSSIER_EFFETS = '';
function racine(r) {
  RACINE = r;
  DOSSIER_CHIMERES = r + 'image/modeles_3d/final/chimere/';
  DOSSIER_EFFETS = r + 'image/modeles_3d/effets/';
  DOSSIER_LUSTRES = DOSSIER_EFFETS + 'lustres_tera/';
}
// Dossier des effets choisi après coup : oublier les essais ratés
function oublie() { LUSTRES_TERA.clear(); MASQUES_TERA.clear(); REGLAGES_TERA = PLACEMENT_LUSTRES = NUAGE = ECLAIRS_DYN = ENERGIE_DYN = null; for (const k of ['effets', 'images', 'formes']) CBT_FX[k] = {}; }
racine(RACINE);
let peauTera = true;                                  // peau de cristal (gourmande) ; sinon la couronne seule
let VUE3D = null, JETON3D = 0, INDEX_BRUT_CHIMERES = {};
const CBT = { v: null, pokes: [null] };               // place du Pokémon Dynamax (cbtNuage)
const cbtInfoEspece = (espece) => espece;             // ici : déjà [numéro, forme, Gigamax]
const eclairageSimple3D = () => {}, peau10G3D = () => {}, posePlateau3D = () => {}, lieAuSol3D = () => false;

// Occlusion ambiante de Violet, Z-A et Arceus : ombre douce des creux, peinte par le jeu (AOMap ou OcclusionMap, canal rouge).
// Comme dans tout rendu de ce type, elle n'assombrit que la lumière ambiante, pas celle du soleil.
async function occlusion3D(v, gltf, active) {
  const mats = new Set();
  gltf.scene.traverse((o) => { if (o.isMesh) for (const mt of [].concat(o.material)) if (mt && mt.isMeshStandardMaterial) mats.add(mt); });
  for (const mt of mats) {
    const ud = mt.userData || {}, c = (ud.textures_jeu || []).find((x) => /^(AOMap|OcclusionMap)$/.test(x.role) && x.jeuTexture);
    if (!c || /white|dummy/i.test(c.nom || '') || /eye|iris/i.test(mt.name || '')) continue;
    if (active && !mt.aoMap) {
      let t; try { t = await gltf.parser.getDependency('texture', c.jeuTexture.index); } catch (err) { continue; }
      t = t.clone(); t.colorSpace = v.THREE.NoColorSpace; t.needsUpdate = true;
      if (mt.map) { t.channel = mt.map.channel; t.repeat.copy(mt.map.repeat); t.offset.copy(mt.map.offset); }
      const val = (ud.parametres_jeu || {}).valeurs || {};
      mt.aoMap = t; mt.aoMapIntensity = val.OcclusionStrength ?? 1; mt.needsUpdate = true;
    } else if (!active && mt.aoMap) { mt.aoMap.dispose(); mt.aoMap = null; mt.needsUpdate = true; }
  }
}
let INDEX_CHIMERES = null;  // promesse : « n°_forme » -> fichier .glb
function indexChimeres() {
  if (!INDEX_CHIMERES) {
    INDEX_CHIMERES = fetch(DOSSIER_CHIMERES + 'index.json', { cache: 'no-store' })
      .then((r) => (r.ok ? r.json() : {}))
      .then((j) => {
        INDEX_BRUT_CHIMERES = j || {};
        const t = {};
        // Toutes les formes : « 0006_0 » -> 0006_Dracaufeu.glb, « 0006_1 » ->
        // 0006_Dracaufeu_f01.glb (Méga X)... Les numéros de forme des chimères
        // sont ceux des jeux, rangés comme FORMES[n] dans la visionneuse.
        for (const [f, e] of Object.entries(j || {})) {
          if (!e || e.etat !== 'ok') continue;
          // femelle (différence mâle/femelle) : « 0003_femelle » -> 0003_Florizarre_femelle.glb
          // femelle d'une forme (Farfuret de Hisui) : « 0215_1_femelle »
          if (e.femelle) { const cf = e.pokedex + (e.forme ? '_' + e.forme : '') + '_femelle'; if (!t[cf]) t[cf] = f; continue; }
          // Gigamax : « 0025_0_g » -> 0025_Pikachu_gmax.glb
          const cle = e.pokedex + '_' + (e.forme || 0) + (e.gigamax ? '_g' : '');
          if (!t[cle]) t[cle] = f;
        }
        return t;
      })
      .catch(() => ({}));
  }
  return INDEX_CHIMERES;
}
// Ectoplasma Gigamax sort du sol : son modèle est ouvert dessous (il n'a pas de bas). Le plateau reste
// toujours là et la caméra ne descend pas sous l'horizontale.
// Taupikeau, Triopikeau : enterrés aussi, mais leur modèle est complet. La caméra reste libre : vue par-dessous, le
// plateau s'efface comme pour les autres et la partie enterrée apparaît en même temps.
const camLibre3D = (v) => /^096[01]_/.test(v.fichier || '');
// Place le plateau : au sol du jeu (y = 0) ; un Pokémon qui flotte reste au-dessus, mais pas trop loin pour l'image.
// Où se tient le Pokémon : l'origine du modèle, que le jeu place entre ses pieds. Le milieu de la boîte, lui, est tiré
// par la queue (Mewtwo se retrouvait au bord du plateau). Origine hors du corps : milieu de la boîte.
function pieds3D(boite) {
  const c = boite.min.clone().add(boite.max).multiplyScalar(0.5);
  if (boite.min.x < 0 && boite.max.x > 0) c.x = 0;
  if (boite.min.z < 0 && boite.max.z > 0) c.z = 0;
  return c;
}
// Taille du corps, sans ce qui dépasse d'un seul côté (queue, cou). Elle règle À LA FOIS le plateau et le recul de la
// caméra : le plateau garde donc la même taille à l'écran pour tous, et une longue queue n'éloigne plus personne.
function corps3D(v, boite) {
  const c = pieds3D(boite), x0 = c.x - boite.min.x, x1 = boite.max.x - c.x, z0 = c.z - boite.min.z, z1 = boite.max.z - c.z;
  if (/^096[01]_/.test(v.fichier || '')) return 2.3 * Math.max(x0, x1, z0, z1);   // Taupikeau, Triopikeau : la motte tient en entier dessus
  return Math.max(boite.max.y - boite.min.y, 2 * Math.min(x0, x1), 1.2 * Math.min(z0, z1), 0.9 * z1);   // la profondeur se voit peu de face
}
// Ectoplasma Gigamax : très large et ouvert dessous, il garde son cadrage et son grand plateau d'origine
// (mesurés sur la boîte entière) : le plateau doit couvrir tout le bas du modèle.
const cadreEntier3D = (v) => lieAuSol3D(v) && !camLibre3D(v);
// Marche, course, nage... : le Pokémon reste sur place, comme sur un tapis roulant. Le jeu fait avancer tout
// le squelette ; on mesure cette avance une fois par animation et on la retire du modèle entier : chaque os
// garde son mouvement. Une attaque qui part et revient n'avance pas au total : elle n'est pas touchée.
const MOTIF_AVANCE = /walk|run|dash|sprint|swim|fly|float|move|loop/i;
function actionPrincipale3D(v) {                            // l'animation choisie, sans les boucles de fond (flammes, yeux...)
  const vives = new Set(v.boucles || []); if (v.vie && v.vie.idle) vives.add(v.vie.idle);   // attente vivante (vie3D) : l'attente reste la principale
  return v.mixer && v.mixer._actions.find((x) => !vives.has(x) && x.enabled && (x.isRunning() || (x.paused && x.clampWhenFinished)));
}
function tapisRoulant3D(v) {
  if (!v.mixer || !v.objet) return;
  const a = actionPrincipale3D(v);
  if (!a) return;
  const P = v.objet.position, T = v.THREE;
  if (!v.tapis || v.tapis.action !== a || v.tapis.objet !== v.objet) v.tapis = mesureTapis3D(v, a);
  const m = v.tapis;
  if (!m.net) { P.set(0, 0, 0); return; }
  const u = Math.min(1, Math.max(0, a.time / m.duree));
  let q = u;                                                // boucle : avance régulière, le balancement est gardé
  if (m.suivi) {                                            // départ ou arrêt : vitesse variable, on suit l'avance réelle
    const x = u * (m.suivi.length - 1), i = Math.min(m.suivi.length - 2, Math.floor(x));
    q = m.suivi[i] + (m.suivi[i + 1] - m.suivi[i]) * (x - i);
  }
  const d = new T.Vector3(m.net.x, m.net.y, m.net.z).multiplyScalar(-q).applyQuaternion(v.objet.quaternion).multiply(v.objet.scale);
  P.copy(d);
}
function mesureTapis3D(v, a) {
  const clip = a.getClip(), rien = { action: a, objet: v.objet, net: null, duree: clip.duration || 1 };
  if (!MOTIF_AVANCE.test(clip.name) || !(clip.duration > 0.05) || !v.cadrage) return rien;
  const T = v.THREE, os = new Set(), t0 = a.time;
  v.objet.traverse((o) => { if (o.isSkinnedMesh) for (const b of o.skeleton.bones) os.add(b); });
  if (!os.size) return rien;
  v.objet.position.set(0, 0, 0);
  const p = new T.Vector3(), lieu = (t) => {                // place moyenne de tous les os, dans le repère du modèle
    a.time = t; v.mixer.update(0); v.objet.updateMatrixWorld(true);
    const s = new T.Vector3(); for (const b of os) s.add(p.setFromMatrixPosition(b.matrixWorld));
    return v.objet.worldToLocal(s.divideScalar(os.size));
  };
  const N = 24, L = []; for (let i = 0; i <= N; i++) L.push(lieu(clip.duration * Math.min(i / N, 0.9995)));
  a.time = t0; v.mixer.update(0);
  const change = /_(start|end)$|[a-z][AC]\d+$|_wait|wait_/.test(clip.name), net = L[N].clone().sub(L[0]); if (change) net.y = 0;
  if (net.length() < 0.12 * v.cadrage.taille / (v.objet.scale.x || 1)) return rien;
  // _start / _end, « run_wait » : vitesse qui change ; sinon le cycle se referme et l'avance est régulière
  const n2 = net.lengthSq();
  return Object.assign(rien, { net, suivi: change ? L.map((x) => x.sub(L[0]).dot(net) / n2) : null });
}
// Morceau caché (poids de sa morph target >= 0,5) : on ne le dessine plus.
// Les convertisseurs le « ramassent » sur ses os, mais un morceau porté par
// plusieurs os laissait un tas de triangles (pied de Melmetal : bas du
// corps qui ne sert que pendant deux animations). Le jeu, lui, ne le
// dessine pas du tout.
// Xerneas (extras « etat » et « vers » de ses animations) : passage d'un état à l'autre en cours ?
const passageEtat3D = (v) => !!(v.clipEtat && (v.clipEtat.vers || (v.clipEtat.etat === 'passage' && /loop01_loop$/.test(v.clipEtat.nom_dans_le_jeu || ''))));
function visibilite3D(v) {
  // Xerneas : bois simples ou déchaînés selon son état (forme choisie, ou loop01), quelle que soit
  // l'animation ; loop01 montre les deux pendant le passage.
  if (v.etat && !passageEtat3D(v)) for (const o of v.morceaux || []) {
    const calme = /HornASkin/.test(o.name), dech = /HornInc|BackInc/.test(o.name);
    if (calme || dech) o.morphTargetInfluences[0] = calme === (v.etat === 'calme') ? 0 : 1;
  }
  for (const o of v.morceaux || []) o.visible = o.morphTargetInfluences[0] < 0.5;
  volutes3D(v);
}
// Volutes de Smogo et Smogogo : le jeu joue en permanence, par-dessus chaque animation, une
// boucle de 13 s (« loop01 ») qui fait gonfler puis disparaître les nuages : on les voit
// par moments. Données : extras « boucle_volutes » du .glb (vers_glb.py). Quand l'animation
// montre elle-même ses volutes (rugissement, attaque spéciale, sommeil...), elle a la main.
function volutes3D(v) {
  const js = v.gltf && v.gltf.parser && v.gltf.parser.json, B = js && js.extras && js.extras.boucle_volutes;
  if (!B || !v.mixer || !v.objet) return;
  let V = v.volutes;
  if (!V || V.objet !== v.objet || V.B !== B) {   // B : le fichier change un instant avant l'objet affiché
    const os = new Map(), mailles = new Map();
    v.objet.traverse((o) => {
      if (B.os[o.name]) os.set(o.name, o);
      if (o.isMesh) for (const k of Object.keys(B.vis)) if (o.name === k || o.name.startsWith(k + '_')) mailles.set(k, o);
    });
    V = v.volutes = { objet: v.objet, B, os, mailles, maitre: new Map(), repos: new Map([...os].map(([k, o]) => [k, o.scale.clone()])) };
  }
  const act = v.mixer._actions.find((a) => a.isRunning() || a.isScheduled()) || v.mixer._actions.find((a) => a.enabled && a.getEffectiveWeight() > 0);
  const clip = act && act.getClip();
  if (!clip) return;
  if (!V.maitre.has(clip)) {
    // l'animation montre-t-elle des volutes gonflées ?
    const montre = clip.tracks.some((t) => /Smoke/.test(t.name) && t.name.endsWith('.morphTargetInfluences') && Math.min(...t.values) < 0.5);
    const grand = B.fumees.some((n) => { const t = clip.tracks.find((x) => x.name === n + '.scale'); return !t || Math.max(...t.values) > 0.3; });
    V.maitre.set(clip, montre && grand);
  }
  // départ de chaque volute : son os passe d'un coup de « minuscule » à « gonflé »
  const G = GAZ_VOLUTES.get(v.gltf.scene);
  const departs = (t, s) => { const L = []; for (let i = 1; i < t.length; i++) if (s[i] > 0.4 && s[i - 1] < 0.3) L.push(t[i]); return L; };
  if (G) {
    const main = V.maitre.get(clip), cle = main ? clip : B;
    if (!V.departs) V.departs = new Map();
    if (!V.departs.has(cle)) V.departs.set(cle, B.fumees.map((n) => {
      if (!main) return departs(B.os[n].t, B.os[n].s.map((q) => q[0]));
      const t = clip.tracks.find((q) => q.name === n + '.scale');
      return t ? departs(t.times, Array.from(t.times, (_, i) => t.values[i * 3])) : [];
    }));
    const x0 = main ? act.time : ((v.tempsEtoiles && v.tempsEtoiles.value) || 0) % B.duree;
    V.departs.get(cle).forEach((L, i) => { let d = 0; for (const q of L) if (q <= x0 + 1e-3) d = q; G[i].value = x0 - d; });
  }
  if (V.maitre.get(clip)) {
    // os que cette animation ne règle pas : taille de repos (sinon, celle laissée par la boucle)
    for (const [nom, o] of V.os) if (!clip.tracks.some((t) => t.name === nom + '.scale')) o.scale.copy(V.repos.get(nom));
    return;
  }
  const x = ((v.tempsEtoiles && v.tempsEtoiles.value) || 0) % B.duree;
  for (const [nom, o] of V.os) {
    const q = B.os[nom], n = q.t.length;
    let a = 0, b = n - 1;
    while (b - a > 1) { const m = (a + b) >> 1; if (q.t[m] <= x) a = m; else b = m; }
    let k = n > 1 ? Math.min(1, Math.max(0, (x - q.t[a]) / ((q.t[b] - q.t[a]) || 1))) : 0;
    // Smogo : un nuage arrivé au bout s'efface d'un coup et repart de zéro ; en suivant le passage de l'un à
    // l'autre, on le voyait reculer vers le corps
    if (k > 0 && q.s[b][0] < q.s[a][0] * 0.3 && /^0109_/.test(v.fichier || '')) k = 1;
    o.scale.set(...[0, 1, 2].map((i) => q.s[a][i] + (q.s[b][i] - q.s[a][i]) * k));
  }
  for (const [nom, o] of V.mailles) {
    const q = B.vis[nom];
    // Smogogo : la fumée A sort des bouches, pendant les cris et les attaques seulement. La boucle la dit visible, l'animation
    // la cache : c'est l'animation qui a raison (sinon une bouffée restait entre les têtes, coupée par le corps).
    // La coque (SmokeCoreA) reste : sans bouffée, rien n'en est dessiné, et la caméra se règle sur elle.
    if (/Smoke(Geom|Mask)ASkin$/.test(nom) && q.v.every(Boolean)) continue;
    let i = 0;
    while (i + 1 < q.t.length && q.t[i + 1] <= x) i++;
    o.visible = !!q.v[i];
    if (o.morphTargetInfluences) o.morphTargetInfluences[0] = q.v[i] ? 0 : 1;
  }
}
const CODES_TERA = { 'Normal': '00_normal', 'Combat': '01_combat', 'Vol': '02_vol', 'Poison': '03_poison',
  'Sol': '04_sol', 'Roche': '05_roche', 'Insecte': '06_insecte', 'Spectre': '07_spectre', 'Acier': '08_acier',
  'Feu': '09_feu', 'Eau': '10_eau', 'Plante': '11_plante', 'Électrik': '12_electrik', 'Psy': '13_psy',
  'Glace': '14_glace', 'Dragon': '15_dragon', 'Ténèbres': '16_tenebres', 'Fée': '17_fee', 'Stellaire': '99_stellaire' };
let REGLAGES_TERA = null;
const LARGEUR_COURONNE = 0.8;      // diamètre de la couronne / largeur de la tête (estimation)
const ENFONCEMENT_COURONNE = 0.3;  // part de la couronne enfoncée sous le dessus de la tête
function reglagesTera(v) {
  if (!REGLAGES_TERA) REGLAGES_TERA = (async () => {
    const j = await fetch(DOSSIER_LUSTRES + 'teracristal.json', { cache: 'no-store' }).then((r) => (r.ok ? r.json() : null)).catch(() => null);
    let nrm = null;
    try {
      nrm = await new v.THREE.TextureLoader().loadAsync(DOSSIER_LUSTRES + 'facettes_nrm.png');
      nrm.wrapS = nrm.wrapT = v.THREE.RepeatWrapping;
    } catch (e) { nrm = null; }
    return { j, nrm };
  })();
  return REGLAGES_TERA;
}
const LUSTRES_TERA = new Map();
function chargeLustre3D(v, code) {
  if (!LUSTRES_TERA.has(code)) {
    const fic = code.startsWith('__masque_') ? 'masque_tera_ogerpon_' + code.slice(9) : 'lustre_tera_' + code;
    LUSTRES_TERA.set(code, fetch(DOSSIER_LUSTRES + fic + '.glb', { cache: 'no-store' })
      .then((r) => { if (!r.ok) throw new Error(r.status); return r.arrayBuffer(); })
      .then((buf) => v.loader.parseAsync(buf, DOSSIER_LUSTRES))
      .then(async (g) => { await spheres3D(v, g); return g; }));
  }
  return LUSTRES_TERA.get(code);
}
// Peau du Téracristal, traduite du shader du jeu (pokemon_effect.bnsh de Violet, variante « NormalOffset » des jewel_mNN,
// désassemblée le 31/12/2026). Le Pokémon est d'abord dessiné normalement, OPAQUE ; le cristal est une couche par-dessus :
//   x = 1 - N.V ; F = 0,04 + 0,96 x^6 ; lueur = 10 x EmissionColor x x^0,6 x 2 x 0,2 F (EmissionFresnelColor 0,2) ;
//   cristal = couleur x 0,4 (JewelBaseColorBrightness) + lueur + reflets ;
//   part du cristal = 0,3 + 0,5 (1 - max(N.V - 0,6 ; 0))^5 (FresnelAlphaMin 0,3, Max 0,8, FresnelAngleBias 0,6) ;
//   le reste = l'image déjà dessinée (donc le Pokémon), déviée par chaque facette (indice 1,333, épaisseur 0,4).
// Pas dans la ROM : la carte des facettes (NormalMap1, répétée x 3), introuvable ; triangles réglés sur les vidéos. Le reflet
// du décor (cubemap du lieu) est remplacé par trois lumières fixes, et l'exposition de l'écran (0,09) est réglée sur les vidéos.
const TERA_SCENE = { value: null }, TERA_ECRAN = { value: { x: 1, y: 1 } };
const TERA_HALO = { value: 0 }, TERA_TEMPS = { value: 0 }, COUCHE_HALO = 9;
const TERA_GLSL = `
  uniform vec3 uLueur; uniform float uTeraHalo; uniform float uTeraTemps; uniform sampler2D uTeraScene; uniform vec2 uTeraEcran; uniform float uTeraEp, uTeraForce; varying vec2 vTeraPx;
  vec3 teraHalo = vec3(0.0);
  float teraH(vec3 p) { p = fract(p * 0.1031 + 0.137); p += dot(p, p.yzx + 33.33); return fract((p.x + p.y) * p.z); }
  // grille de tétraèdres : coupée par la peau, elle donne des triangles
  vec3 teraFacette(vec3 p) {
    p += 0.45 * sin(p.yzx * 1.25 + vec3(1.0, 2.0, 3.0));
    vec3 s = floor(p + dot(p, vec3(1.0 / 3.0))), x = p - s + dot(s, vec3(1.0 / 6.0)), g = step(x.yzx, x.xyz), l = 1.0 - g;
    vec3 k = s * 3.0 + min(g, l.zxy) + 2.0 * max(g, l.zxy);
    return vec3(teraH(k), teraH(k + 17.3), teraH(k + 41.7));
  }
  vec3 teraArc(float t) { return clamp(abs(fract(t + vec3(0.0, 0.67, 0.33)) * 6.0 - 3.0) - 1.0, 0.0, 1.0); }
  // décor vu à travers la pierre (couleur linéaire prémultipliée, opacité)
  vec4 teraDecor(vec3 V, vec3 f) {
    vec3 d = refract(-V, dot(f, V) < 0.0 ? -f : f, 0.75) + V;
    vec2 ici = gl_FragCoord.xy / uTeraEcran;
    vec4 e = texture2D(uTeraScene, clamp(ici + d.xy * uTeraEp * vTeraPx * gl_FragCoord.w, 0.002, 0.998));
    if (e.a < 0.5) e = texture2D(uTeraScene, ici);
    return vec4(pow(e.rgb, vec3(2.2)), e.a);
  }
  float teraFresnel(float x) { return 0.04 + 0.96 * pow(x, 6.0); }
  // lueur du type : très au-dessus de 1 dans le jeu, ramenée à l'écran en gardant sa teinte puis en virant au blanc
  vec3 teraLueur(float x, float force) { vec3 e = uLueur * uTeraForce * teraFresnel(x) * pow(max(x, 1e-4), 0.6) * force; return 1.0 - exp(-e * 0.09); }
  float teraReflet(vec3 r) {
    return pow(max(dot(r, normalize(vec3(-0.35, 0.8, 0.5))), 0.0), 7.0) + 0.7 * pow(max(dot(r, normalize(vec3(0.75, 0.15, 0.6))), 0.0), 14.0)
      + 0.4 * pow(max(dot(r, normalize(vec3(-0.8, -0.35, 0.4))), 0.0), 10.0);
  }`;
function materiauTera3D(v, mt, p) {
  const THREE = v.THREE;
  const m = new THREE.MeshPhongMaterial({
    map: mt.map || null, color: mt.color ? mt.color.clone() : new THREE.Color(1, 1, 1), side: mt.side, shininess: 60,
    transparent: true, alphaTest: mt.alphaTest || 0,
  });
  const plein = p.seul ? 1 : 0.8;                       // « seul » : rien n'est dessiné dessous (masque d'Ogerpon)
  m.blending = THREE.NoBlending; m.depthWrite = !!p.seul; m.side = mt.side;
  m.polygonOffset = !p.seul; m.polygonOffsetFactor = -1; m.polygonOffsetUnits = -2;
  // iris posé sur l'œil (couche transparente) : son cristal garde sa découpe et se dessine après celui de l'œil
  const calque = !!mt.transparent && !p.seul;
  if (calque) { m.blending = THREE.NormalBlending; m.opacity = mt.opacity; m.polygonOffsetFactor = -2; m.polygonOffsetUnits = -4; }
  m.onBeforeCompile = (sh) => {
    Object.assign(sh.uniforms, { uLueur: { value: p.lueur }, uTeraHalo: TERA_HALO, uTeraTemps: TERA_TEMPS, uTeraEch: { value: p.ech || 1 }, uTeraPlein: { value: plein }, uTeraScene: TERA_SCENE, uTeraEcran: TERA_ECRAN, uTeraEp: { value: p.ep || 0.1 }, uTeraForce: { value: p.force || 72 }, uTeraArc: { value: /^body_a/.test(mt.name || '') ? 0.95 : 0.38 } });
    if (v.terapagosStellaire && !/^body_a/.test(mt.name || '')) sh.uniforms.uTeraEp = { value: (p.ep || 0.1) * 0.1 };   // lignes de la carapace et yeux nets, comme dans la vidéo
    if (v.terapagosStellaire) { teraSonde3D(THREE); sh.uniforms.uSonde = TERA_SONDE; }
    sh.vertexShader = sh.vertexShader.replace('#include <common>', '#include <common>\nvarying vec3 vTeraP; varying vec2 vTeraPx;')
      .replace('#include <begin_vertex>', '#include <begin_vertex>\nvTeraP = position; vTeraPx = 0.5 * vec2(projectionMatrix[0][0], projectionMatrix[1][1]);');
    sh.fragmentShader = sh.fragmentShader
      .replace('#include <common>', '#include <common>\nvarying vec3 vTeraP; uniform float uTeraEch, uTeraPlein; uniform samplerCube uSonde; uniform float uTeraArc; vec3 teraSonde(vec3 d) { d = (vec4(d, 0.0) * viewMatrix).xyz; vec3 q = textureCube(uSonde, vec3(d.x, d.y, -d.z)).rgb; q *= q; q *= q; q *= q; return q * 2048.0; }' + TERA_GLSL)
      .replace('#include <map_fragment>', '#include <map_fragment>\n' + ((mt.userData && mt.userData.teinteCape) || ''))
      .replace('#include <opaque_fragment>', `{
        vec3 V = normalize(vViewPosition), n = normalize(normal), h = teraFacette(vTeraP * uTeraEch);
        vec3 f = normalize(n + (h - 0.5) * ${v.terapagosStellaire && !/^body_a/.test(mt.name || '') ? '0.3' : '1.15'}), refl = reflect(-V, f);
        float fz = 1.0 - clamp(abs(dot(n, V)), 0.0, 1.0), ff = 1.0 - clamp(abs(dot(f, V)), 0.0, 1.0);
        vec3 c = diffuseColor.rgb;
        float x = 1.0 - clamp(abs(dot(f, V)), 0.0, 1.0); x = mix(fz, x, 0.35);
        vec3 lum = teraLueur(x, 1.0);
        float jour = 0.05 + 2.4 * pow(max(dot(f, normalize(vec3(-0.3, 0.75, 0.6))), 0.0), 2.2), eclat = teraReflet(refl);
        vec3 cristal = c * (0.4 + 0.6 * jour) + mix(vec3(1.0), c, 0.3) * eclat * 2.4 + lum;
        ${!v.terapagosStellaire ? '' : /^body_a/.test(mt.name || '')
          ? 'cristal = c * (0.3 + 0.3 * jour) + vec3(0.95, 0.8, 0.95) * (1.0 - exp(-teraSonde(refl) * 0.13)) * 2.1; lum = pow(lum, vec3(3.0)) * vec3(3.2, 2.7, 3.3); cristal += lum;'
          : 'cristal = c * vec3(0.3, 0.4, 0.5) + (1.0 - exp(-teraSonde(refl) * 0.0008)) * 0.8; lum = pow(lum, vec3(2.4)) * vec3(2.6, 2.5, 2.8); cristal += lum;'}
        float k = 0.3 + 0.5 * pow(1.0 - max(1.0 - x - 0.6, 0.0), 5.0);
        ${p.seul ? `#ifdef USE_MAP
          vec3 dessous = diffuse * texture2D(map, vMapUv + (h.xy - 0.5) * 0.04).rgb;
        #else
          vec3 dessous = c;
        #endif
        outgoingLight = mix(dessous * (0.55 + 0.5 * jour), cristal, k) + totalEmissiveRadiance; diffuseColor.a = 1.0;` : `vec4 dec = teraDecor(V, f);
        outgoingLight = mix(${calque ? 'c' : 'dec.rgb'}, cristal, k);${calque ? '' : ' diffuseColor.a = 1.0;'}`}
        vec3 brille = vec3(0.0);
        ${v.terapagosStellaire ? `{                         // lumières de l'image de reflets, décomposées en rouge, vert et bleu (écarts calés sur la vidéo)
          vec3 b = normalize(mix(normalize(vNormal), f, 0.2)), pur = vec3(0.0);
          for (int j = 0; j < 5; j++) {                      // rayon entré dans le cristal, renvoyé par une des faces du fond, puis ressorti
            float t = float(j) * 2.4; vec3 pente = vec3(cos(t), sin(t), 0.0) * (0.25 + 0.17 * float(j)), e;
            for (int i = 0; i < 3; i++) {
              float ior = 1.15 + float(i) * 0.17;
              vec3 a1 = refract(-V, b, 1.0 / ior), fond = normalize(b - 2.0 * dot(b, a1) * a1 + pente);
              e[i] = 1.0 - exp(-dot(teraSonde(reflect(a1, fond)), vec3(0.3333)) * 0.22);
            }
            pur += smoothstep(vec3(0.15), vec3(1.0), e - min(e.r, min(e.g, e.b)) * 0.95);
          }
          pur = min(pur, vec3(1.0));
          outgoingLight = outgoingLight * (1.0 - 0.6 * uTeraArc * max(pur.r, max(pur.g, pur.b))) + pur * uTeraArc;
          brille = pur * 0.2 + lum * 0.4;
        }` : ''}
        teraHalo = lum * k + brille;
      }
      #include <opaque_fragment>`)
      .replace('#include <dithering_fragment>', '#include <dithering_fragment>\nif (uTeraHalo > 0.5) gl_FragColor = vec4(teraHalo, 1.0);');
  };
  const cleCape = (mt.userData && mt.userData.cleCape) || '';
  m.customProgramCacheKey = () => 'tera3' + cleCape + (p.seul ? 's' : calque ? 'i' : '') + (v.terapagosStellaire ? 't' + (/^body_a/.test(mt.name || '') ? 'a' : '') : '');
  return m;
}
// Le masque Téra porte la MÊME peau de cristal que le corps (materiauTera3D) : vernis, facettes,
// irisation, bord lumineux du type. Réglages à lui : couleurs un peu plus franches, bord lumineux
// surtout de sa propre couleur (celui du type teintait en brun le masque gris de la Pierre), et facettes
// moins marquées sur le visage pour garder ses traits lisibles.
function cristalMasque3D(v, mt, p, visage) {
  const m = materiauTera3D(v, mt, Object.assign({}, p, { bord: p.bord.clone().multiplyScalar(0.2), relief: p.relief * (visage ? 0.6 : 0.85) }));
  m.name = mt.name;
  m.emissive.setRGB(0.12, 0.12, 0.12); m.emissiveMap = mt.map || null;   // lueur propre des couleurs du masque
  const avant = m.onBeforeCompile;
  m.onBeforeCompile = (sh, rendu) => {
    avant(sh, rendu);
    sh.fragmentShader = sh.fragmentShader.replace('#include <map_fragment>',
      '#include <map_fragment>\n{ float gr = dot(diffuseColor.rgb, vec3(0.299, 0.587, 0.114)); diffuseColor.rgb = max(mix(vec3(gr), diffuseColor.rgb, 1.35), 0.0) * 0.85; }')
      .replace('#include <opaque_fragment>', '{ float fm = 1.0 - clamp(abs(dot(normalize(normal), normalize(vViewPosition))), 0.0, 1.0);\n  outgoingLight += diffuseColor.rgb * pow(fm, 2.0) * 0.9; }\n#include <opaque_fragment>');
  };
  m.customProgramCacheKey = () => 'teraMasque';
  return m;
}
// Corolle et volutes derrière le masque (« body_c », shader Standard du jeu) : PAS du cristal. Matière mate de la couleur du
// type, avec un bord lumineux (EmissionColor, FresnelPower 1,5, de 0,03 à 1) ; vidéo de Violet, 01/01/2027.
function corolleTera3D(v, mt, coeur) {
  const T = v.THREE, pj = (mt.userData && mt.userData.parametres_jeu) || {}, e = (pj.couleurs && pj.couleurs.EmissionColor) || [0.8, 0.8, 0.8];
  const m = new T.MeshPhongMaterial({ map: mt.map || null, color: mt.color ? mt.color.clone() : new T.Color(1, 1, 1), side: T.FrontSide, shininess: 1 });
  m.name = mt.name;
  m.onBeforeCompile = (sh) => {
    Object.assign(sh.uniforms, { uTeraHalo: TERA_HALO, uBordC: { value: new T.Vector3(e[0], e[1], e[2]) } });
    sh.fragmentShader = sh.fragmentShader.replace('#include <common>', '#include <common>\nuniform float uTeraHalo; uniform vec3 uBordC; vec3 teraHalo = vec3(0.0);')
      .replace('#include <opaque_fragment>', `{
        vec3 n = normalize(normal), V = normalize(vViewPosition);
        float f = pow(1.0 - clamp(abs(dot(n, V)), 0.0, 1.0), 1.5), jour = 0.5 + 0.5 * dot(n, normalize(vec3(-0.25, 0.85, 0.45)));
        outgoingLight = mix(diffuseColor.rgb, uBordC, 0.3) * (0.32 + 0.42 * jour) + uBordC * (0.03 + 0.97 * f) * 0.5;
        ${coeur ? 'outgoingLight = mix(uBordC, vec3(1.0), 0.8) * (0.8 + 0.3 * f);' : ''}   // petite fleur blanche au centre, vue de derrière
        teraHalo = ${coeur ? 'outgoingLight * 0.5' : 'uBordC * f * 0.22'};
      }
      #include <opaque_fragment>`)
      .replace('#include <dithering_fragment>', '#include <dithering_fragment>\nif (uTeraHalo > 0.5) gl_FragColor = vec4(teraHalo, 1.0);');
  };
  m.customProgramCacheKey = () => 'teraCorolle' + (coeur ? 'c' : '');
  return m;
}
// ---------- Masque Téra d'Ogerpon ----------
// Violet ajoute au masque d'Ogerpon téracristallisé un autre modèle :
// pm1120_11_99 (Turquoise, Plante), 12_99 (Puits, Eau), 13_99 (Fourneau, Feu),
// 14_99 (Fondation, Roche), dans image/modeles_3d/violet (non assemblés en
// chimère). Pièces : gemmask (plaque derrière le visage), gem (couronne de
// cristal, nuanceur FresnelEffect du jeu, rendu par fresnel3D) et fxgrass
// (volutes). Il est ACCROCHÉ à la tête d'Ogerpon : son « waist » est à 2,0 m de
// haut et 1,6 m devant, sa couronne monte à 3,5 m (Ogerpon : 1,74 m). L'échelle
// d'accroche n'est pas dans les fichiers : la plaque (gemmask, faite pour être
// derrière le visage) est posée au centre du masque classique, le tout réduit à
// OGERPON_ECHELLE_TERA (relevé sur l'image officielle : couronne et volutes =
// ~2,6 fois la largeur du visage). Il suit la tête ; animation battle_loop01
// au rythme de celle d'Ogerpon.
const OGERPON_MASQUE_TERA = { 'Plante': '11', 'Eau': '12', 'Feu': '13', 'Roche': '14' };
const MASQUES_TERA = new Map();
function chargeMasqueOgerpon3D(v, f) {
  if (!MASQUES_TERA.has(f)) {
    MASQUES_TERA.set(f, fetch(f, { cache: 'no-store' }).then((r) => { if (!r.ok) throw new Error(r.status); return r.arrayBuffer(); })
      .then((b) => v.loader.parseAsync(b, RACINE + 'image/modeles_3d/violet/'))
      // même traitement que les modèles du Pokédex : FresnelEffect du jeu
      // (cristal de la couronne) et reflets, lus dans les extras du convertisseur
      .then(async (g2) => { await spheres3D(v, g2); await fresnel3D(v, g2); return g2; }));
  }
  return MASQUES_TERA.get(f);
}
async function masqueTeraOgerpon3D(v, k, p, jeton) {
  const THREE = v.THREE, objet = v.objet;
  const f = RACINE + 'image/modeles_3d/violet/pm1120_' + k + '_99.glb';
  chargeMasqueOgerpon3D(v, f);
  let g;
  try { g = await MASQUES_TERA.get(f); } catch (e) { MASQUES_TERA.delete(f); return false; }
  if (jeton !== JETON3D || v.objet !== objet) return true;
  // texture du corps et du masque en forme Téra (body_a_alb du dossier
  // pm1120_1X_99, citée par aucun de ses matériaux, exportée en PNG par
  // convertir_trinity.py v27) : couronne turquoise, visage orange avec les
  // dents... Elle remplace celle de body_a_01 d'Ogerpon, sous la
  // peau cristal (comme le jeu)
  const fTex = RACINE + 'image/modeles_3d/violet/pm1120_' + k + '_99_body_a_alb.png';
  if (!MASQUES_TERA.has(fTex)) {
    MASQUES_TERA.set(fTex, new THREE.TextureLoader().loadAsync(fTex).then((t) => { t.flipY = false; t.colorSpace = THREE.SRGBColorSpace; return t; }));
  }
  let texTera = null;
  try { texTera = await MASQUES_TERA.get(fTex); } catch (e) { MASQUES_TERA.delete(fTex); }
  if (jeton !== JETON3D || v.objet !== objet) return true;
  if (false && texTera) objet.traverse((o) => {  // non : les masques classiques n'apparaissent jamais en forme Téra
    if (!o.isMesh) return;
    const orig = o.userData.matAvantTera || o.material;
    const nm = ((Array.isArray(orig) ? orig[0] : orig) || {}).name || '';
    // le masque (body_b, même disposition que la texture Téra) ; sa coque de
    // cristal irisé body_d (FresnelEffect) reste par-dessus
    if (!/^body_b_0\d/.test(nm) || Array.isArray(o.material)) return;
    if (!o.userData.matAvantTera) o.userData.matAvantTera = o.material;
    const m2 = o.material === o.userData.matAvantTera ? o.material.clone() : o.material;
    const t = texTera.clone();
    if (m2.map) { t.wrapS = m2.map.wrapS; t.wrapT = m2.map.wrapT; t.repeat.copy(m2.map.repeat); t.offset.copy(m2.map.offset); t.channel = m2.map.channel; }
    t.needsUpdate = true;
    if (o.material !== o.userData.matAvantTera && o.material.isMeshPhysicalMaterial) {
      // sous la peau cristal : couleurs du jeu à pleine force (le cristal de la
      // peau les mélange avec du blanc ; l'image officielle garde le visage vif)
      const base = o.userData.matAvantTera.clone();
      base.map = t;
      o.material = materiauTera3D(v, base, Object.assign({}, p, { lum: 1 }));
      return;
    }
    m2.map = t; m2.needsUpdate = true;
    o.material = m2;
  });
  // les masques classiques n'apparaissent JAMAIS en forme Téra (body_b et sa
  // coque body_d cachés) : le masque Téra est un autre modèle, rangé dans les
  // effets ej_NN_mask (masque_tera_ogerpon_1X.glb, convertir_lustres_tera.py),
  // posé à la place de l'os root_feeler du modèle Téra
  if (!MASQUES_TERA.has('invisible')) MASQUES_TERA.set('invisible', Promise.resolve(new THREE.MeshBasicMaterial({ visible: false })));
  const invisible = await MASQUES_TERA.get('invisible');
  objet.traverse((o) => {
    if (!o.isMesh) return;
    const orig = o.userData.matAvantTera || o.material;
    const nm = ((Array.isArray(orig) ? orig[0] : orig) || {}).name || '';
    if (!/^body_[bd]_0\d/.test(nm)) return;
    if (!o.userData.matAvantTera) o.userData.matAvantTera = o.material;
    o.material = invisible;
  });
  const m = g.scene;
  m.traverse((o) => {
    if (!o.isMesh) return;
    o.frustumCulled = false;
    const nm = (o.material && o.material.name) || '';
    // le jeu n'affiche que l'endroit des faces ; la conversion a tout mis en
    // double face, et l'envers de la nappe des volutes cachait le visage
    if (o.material) o.material.side = THREE.FrontSide;
    // cristaux (gem, body_b) : brillants, ils émettent de la lumière
    if (/^body_b/.test(nm) && o.material && o.material.emissive) {
      o.material = o.material.clone();
      o.material.emissive.setRGB(0.55, 0.55, 0.6);
      if (o.material.map) o.material.emissiveMap = o.material.map;
    }
    // corolle, volutes et plaque : mates (corolleTera3D) ; seuls le devant du masque et le corps sont en cristal
    if (/^body_c/.test(nm)) {
      if (!o.userData.matJeu) o.userData.matJeu = o.material;
      o.material = corolleTera3D(v, o.userData.matJeu, /gemmask/.test(o.name)); o.renderOrder = 0;
      o.layers.enable(COUCHE_HALO);
    }
  });
  let masque = null;
  try { masque = await chargeLustre3D(v, '__masque_' + k); } catch (e) { masque = null; }
  if (jeton !== JETON3D || v.objet !== objet) return true;
  if (masque) {
    // déjà calé dans le repère du modèle Téra (sur ses cornes, par le convertisseur).
    // Partie non organique : peau cristal de couleur NEUTRE (le masque donne la couleur)
    // L'effet du jeu contient le masque en deux versions superposées : à facettes (le cristal) et
    // lisse. Les deux ensemble se mélangeaient (voile, bords noirs) : on garde les facettes.
    if (!masque.scene.userData.trie) {
      const L = [];
      masque.scene.traverse((o) => { if (o.isMesh) L.push(o); });
      L.sort((a, b) => b.geometry.attributes.position.count - a.geometry.attributes.position.count);
      L.slice(1).forEach((o) => o.removeFromParent());
      // facettes du masque : larges, une dizaine sur sa largeur (vidéo)
      L[0].geometry.computeBoundingBox();
      const tm = L[0].geometry.boundingBox.getSize(new THREE.Vector3());
      L[0].material = cristalMasque3D(v, L[0].material, Object.assign({}, p, { seul: true, force: p.force * 0.4, ech: 5.5 / Math.max(tm.x, tm.y, tm.z, 1e-6), ep: 0.3 }), true);
      L[0].layers.enable(COUCHE_HALO);
      L[0].frustumCulled = false;
      masque.scene.userData.trie = true;
    }
    const mq = masque.scene.clone(true), decor = saisitDecor3D(v);
    mq.traverse((o) => { if (o.isMesh) o.onBeforeRender = decor; });
    // Le masque suit l'os root_feeler, comme les cornes, les gemmes et le devant de la couronne.
    // Posé à côté, il restait immobile pendant qu'elles bougeaient : deux moitiés séparées.
    let peau = null;
    m.traverse((o) => { if (!peau && o.isSkinnedMesh) peau = o; });
    const io = peau ? peau.skeleton.bones.findIndex((b) => /^root_feeler/.test(b.name)) : -1;
    if (g.masquePose) g.masquePose.removeFromParent();
    g.masquePose = mq;
    if (io >= 0) {
      mq.matrixAutoUpdate = false;
      mq.matrix.copy(peau.skeleton.boneInverses[io]);
      peau.skeleton.bones[io].add(mq);
    } else m.add(mq);
  }
  m.matrixAutoUpdate = false;
  objet.add(m);
  if (v.teraFx && !v.teraFx.masque) { v.teraFx.masque = true; v.teraFx.rayon *= 1.4; }
  // accroche : plaque du modèle Téra -> centre du masque classique (repère d'Ogerpon)
  objet.updateMatrixWorld(true);
  const inv = new THREE.Matrix4().copy(objet.matrixWorld).invert();
  const bMasque = new THREE.Box3();
  objet.traverse((o) => {
    if (!o.isMesh || o.parent === m || m.getObjectById(o.id)) return;
    // matière d'origine : le masque classique vient d'être rendu invisible (matière sans nom) ; lu
    // sur la matière affichée, il n'était jamais trouvé et le masque Téra se posait dans le vide
    const mo = o.userData.matAvantTera || o.material;
    const nm = ((Array.isArray(mo) ? mo[0] : mo) || {}).name || '';
    if (/^body_b_0\d/.test(nm)) bMasque.expandByObject(o);
  });
  const centre = bMasque.isEmpty() ? new THREE.Vector3(0, 1.37, 1.22) : bMasque.getCenter(new THREE.Vector3()).applyMatrix4(inv);
  let plaque = new THREE.Vector3(0, 1.37, 1.22);
  m.traverse((o) => {
    if (o.isMesh && /gemmask/.test(o.name)) { o.geometry.computeBoundingBox(); plaque = o.geometry.boundingBox.getCenter(new THREE.Vector3()); }
  });
  // Comme dans le jeu : le masque Téra a déjà sa taille et sa place (même origine qu'Ogerpon, 1,2 m devant lui). Il
  // flotte devant et cache tout sauf les jambes. Avant : réduit à 52 % et collé à la place du masque classique.
  const pose = new THREE.Matrix4(), tete = null, tete0 = null;
  m.matrix.copy(pose);
  const mixer = g.animations.length ? new THREE.AnimationMixer(m) : null;
  let action = null;
  if (mixer) {
    const clip = g.animations.find((a) => /^battle_loop01/.test(a.name)) || g.animations.find((a) => /loop/.test(a.name)) || g.animations[0];
    action = mixer.clipAction(clip);
    action.play();
  }
  v.masqueTera = { objet: m, mixer, action, pose, tete, tete0 };
  majMasqueTera3D(v, 0);
  // le masque Téra est bien plus grand qu'Ogerpon : cadre refait avec lui
  if (!v.combat) { const bt = boite3D(THREE, objet); if (!bt.isEmpty()) placeCamera3D(v, bt); }
  return true;
}
function majMasqueTera3D(v, dt) {
  const M = v.masqueTera;
  if (!M) return;
  if (M.mixer) {
  // même instant que l'animation d'Ogerpon (même durée de boucle dans le jeu)
  const a = v.mixer && v.mixer._actions.find((x) => x.isRunning());
  if (a && M.action) {
    const d = M.action.getClip().duration || 1;
    M.action.time = (a.time / (a.getClip().duration || 1)) * d;
    M.mixer.update(0);
  } else M.mixer.update(dt);
  }
  // suit la tête : (tête maintenant) x (tête à l'accroche)^-1 x pose
  if (M.tete && M.tete0) {
    v.objet.updateMatrixWorld(true);
    const T = v.THREE, maint = new T.Matrix4().copy(v.objet.matrixWorld).invert().multiply(M.tete.matrixWorld);
    M.objet.matrix.copy(maint.multiply(new T.Matrix4().copy(M.tete0).invert()).multiply(M.pose));
    M.objet.matrixWorldNeedsUpdate = true;
  }
}
// Diamètre de la couronne ordinaire (Feu 0,66, Psy 0,80) dans les fichiers du jeu. Celle du Stellaire
// fait 1,34, à la MÊME échelle : la ramener au diamètre des autres rendait tout le lustre minuscule.
const LARGEUR_COURONNE_JEU = 0.72;   // le même diviseur pour les 19 types : le jeu les met à la même échelle
// Fiches du jeu (world/data/gem de Violet), transposées sur le squelette de chaque modèle de la
// bibliothèque par placer_lustres.py : os, position, quaternion, échelle dans le repère de l'os, pour
// chacun des 19 types. Sans fiche (Pokémon absent d'Écarlate et Violet) : place calculée sur la tête.
// Terapagos Stellaire : os waist_a (le corps), droit, sans l'anneau de gemmes.
let PLACEMENT_LUSTRES = null;
async function ficheLustre3D(v, code) {
  const r2 = Math.SQRT1_2;
  if (v.terapagosStellaire) {
    const o = v.objet && v.objet.getObjectByName('waist_a');
    return o ? { os: o, pos: [0.16, 0, 0], rot: [0, 0, -r2, r2], echelle: 0.3, vertical: true } : null;
  }
  if (!v.fichier) return null;
  if (!PLACEMENT_LUSTRES) PLACEMENT_LUSTRES = fetch(DOSSIER_LUSTRES + 'placement_chimeres.json', { cache: 'no-store' })
    .then((r) => (r.ok ? r.json() : null)).catch(() => null);
  const j = await PLACEMENT_LUSTRES;
  const f = j && j.modeles && j.modeles[String(v.fichier).split('/').pop()];
  if (!f) return null;
  const x = (f.types && f.types[String(+code.slice(0, 2))]) || f.base;
  const os = x && v.objet && v.objet.getObjectByName(x[0]);
  return os ? { os, pos: x.slice(1, 4), rot: x.slice(4, 8), echelle: x[8], vertical: false } : null;
}
// Couche de cristal (reflets à facettes et bord lumineux seuls, ajoutés à l'image) posée sur un
// maillage qui garde sa matière : Terapagos Stellaire, dont la carapace éclaire par elle-même
function coucheCristal3D(v, o, p) {
  const T = v.THREE;
  const m = new T.MeshPhysicalMaterial({ color: 0x000000, roughness: 0.15, metalness: 0, clearcoat: 1, clearcoatRoughness: 0.05,
    iridescence: 0.8, iridescenceIOR: 1.3, iridescenceThicknessRange: [200, 600],
    normalMap: p.nrm, normalScale: new T.Vector2(p.relief, p.relief), side: T.FrontSide,
    transparent: true, opacity: 0.45, depthWrite: false, blending: T.AdditiveBlending, polygonOffset: true, polygonOffsetFactor: -1, polygonOffsetUnits: -1 });
  m.name = 'couche_tera';
  m.onBeforeCompile = (sh) => {
    sh.uniforms.uLueur = { value: p.bord };
    sh.fragmentShader = sh.fragmentShader.replace('#include <common>', '#include <common>\nuniform vec3 uLueur;')
      .replace('#include <opaque_fragment>', '{ float fz = 1.0 - clamp(abs(dot(normalize(normal), normalize(vViewPosition))), 0.0, 1.0);\n'
        + '  outgoingLight += uLueur * pow(fz, 2.2); }\n#include <opaque_fragment>');
  };
  m.customProgramCacheKey = () => 'coucheTera';
  const c = o.clone(false);
  c.material = m; c.userData = { coucheTera: true }; c.name = 'couche_tera';
  c.position.set(0, 0, 0); c.quaternion.identity(); c.scale.set(1, 1, 1); c.updateMatrix();
  if (o.morphTargetInfluences) c.morphTargetInfluences = o.morphTargetInfluences;
  c.renderOrder = (o.renderOrder || 0) - 1; c.frustumCulled = false;
  o.add(c);  // enfant du maillage : caché avec lui
}
// Réglages du cristal d'un type (teracristal.json) : couleurs, reflets, facettes
async function cristalTera3D(v, code) {
  const THREE = v.THREE;
  const { j, nrm } = await reglagesTera(v);
  const reg = (j && j.types && j.types[code]) || { f: {}, f4: {} };
  const f = reg.f || {}, f4 = reg.f4 || {};
  const em = (f4.EmissionColor || [10, 10, 10]).slice(0, 3), mx = Math.max(em[0], em[1], em[2], 1e-6);
  const lueur = new THREE.Color(em[0] / mx, em[1] / mx, em[2] / mx);
  const fc = f4.EmissionFresnelColor || [0.2, 0.2, 0.2];
  const force = (f.EmissionColorFresnel != null ? f.EmissionColorFresnel : 6) * (fc[0] + fc[1] + fc[2]) / 3;
  const bord = (fc[0] >= 0.99 ? new THREE.Color(1, 1, 1) : lueur.clone()).multiplyScalar(Math.min(force, 2));
  if (v.terapagosStellaire) bord.multiplyScalar(0.3);  // bord blanc du Stellaire : il délavait le bleu de la carapace
  if (nrm) { const r = (f4.UVScaleOffsetNormal || [3, 3])[0]; nrm.repeat.set(r, r); }
  const p = { lueur, bord, nrm, ior: f.IndexOfRefraction || 1.333, epaisseur: f.Thickness || 0.4,
    relief: Math.min(f.NormalHeight || 1.3, 1.5) * 0.6, biais: f.FresnelAngleBias != null ? f.FresnelAngleBias : 0.6,
    lum: Math.min((f.JewelBaseColorBrightness || 0.4) + 0.3, 1), force: mx * 20 * (fc[0] + fc[1] + fc[2]) / 3 };   // EmissionIntensity 10, mélange « overlay » x 2
  return p;
}
// Lustre : mêmes tranches brûlantes, frange arc-en-ciel et halo que la peau (les matières d'un lustre ne servent qu'à lui)
function lustreBrille3D(v, o, p) {
  const m = o.material;
  if (!m || m.isShaderMaterial || m.userData.teraBrille || /^(core_icon|eye|iris)/.test(m.name || '')) return;
  m.userData.teraBrille = true; m.userData.teraEp = { value: 0.1 };
  const av = Object.prototype.hasOwnProperty.call(m, 'onBeforeCompile') ? m.onBeforeCompile : null;
  const cl = Object.prototype.hasOwnProperty.call(m, 'customProgramCacheKey') ? m.customProgramCacheKey() : '';
  m.onBeforeCompile = function (sh, r) {
    if (av) av.call(this, sh, r);
    Object.assign(sh.uniforms, { uLueur: { value: p.lueur }, uTeraHalo: TERA_HALO, uTeraTemps: TERA_TEMPS, uTeraScene: TERA_SCENE, uTeraEcran: TERA_ECRAN, uTeraEp: m.userData.teraEp, uTeraForce: { value: p.force || 72 } });
    sh.vertexShader = sh.vertexShader.replace('#include <common>', '#include <common>\nvarying vec2 vTeraPx;')
      .replace('#include <begin_vertex>', '#include <begin_vertex>\nvTeraPx = 0.5 * vec2(projectionMatrix[0][0], projectionMatrix[1][1]);');
    sh.fragmentShader = sh.fragmentShader.replace('#include <common>', '#include <common>' + TERA_GLSL)
      .replace('#include <opaque_fragment>', `{
        vec3 V = normalize(vViewPosition), n = normalize(vNormal);
        float fz = 1.0 - clamp(abs(dot(n, V)), 0.0, 1.0), eclat = teraReflet(reflect(-V, n));
        vec3 iris = teraArc(fz * 2.2 + n.x * 0.7 + 0.05 * uTeraTemps) * smoothstep(0.25, 0.8, fz) * 0.3, lum = teraLueur(fz, 0.55);
        // « ura » du jeu : palette x reflet sphérique (déjà dans outgoingLight), puis bord coloré (fresnel) et bord arc-en-ciel (fresnel_prism)
        vec3 c = diffuseColor.rgb;
        outgoingLight = c * 0.35 + outgoingLight * 0.6 + iris * (0.3 + c) + lum;
        teraHalo = lum * 0.8 + c * uLueur * 0.1;
        ${v.terapagosStellaire ? `{                          // ej_crown99 : corps bleu profond, bord cyan (fresnel_green 0 ; 0,718 ; 1)
          float bord = pow(fz, 4.5);
          outgoingLight = pow(c, vec3(1.9, 1.5, 1.1)) * vec3(0.66, 0.78, 0.84) + vec3(0.45, 0.7, 1.0) * eclat * 0.3 + vec3(0.08, 0.62, 0.95) * bord * 1.3 + iris * 0.4;
          teraHalo = vec3(0.1, 0.6, 0.9) * bord * 0.9 + outgoingLight * 0.08;
        }` : ''}
      }
      #include <opaque_fragment>`)
      .replace('#include <dithering_fragment>', '#include <dithering_fragment>\nif (uTeraHalo > 0.5) gl_FragColor = vec4(teraHalo, 1.0);');
  };
  m.customProgramCacheKey = () => cl + '|teraLustre' + (v.terapagosStellaire ? 't' : '');
  m.needsUpdate = true;
}
// Le décor déjà dessiné (sol) est copié juste avant le premier cristal de chaque image : c'est lui qu'on voit à travers
function saisitDecor3D(v) {
  const T = v.THREE;
  return (R) => {
    if (TERA_HALO.value || R.getRenderTarget() || R.decorTera === R.info.render.frame) return;
    R.decorTera = R.info.render.frame;
    const D = R.getDrawingBufferSize(new T.Vector2());
    let t = R.imageTera;
    if (!t || t.image.width !== D.x || t.image.height !== D.y) { if (t) t.dispose(); t = R.imageTera = new T.FramebufferTexture(D.x, D.y); t.minFilter = t.magFilter = T.LinearFilter; }
    R.copyFramebufferToTexture(t);
    TERA_SCENE.value = t; TERA_ECRAN.value = D;
  };
}
// Terapagos Stellaire (vidéo de Violet, 01/01/2027) : chaque pièce garde sa matière, avec la même lumière que la peau de
// cristal. Socle : violet profond, facettes blanc-rosé, taches arc-en-ciel qui glissent dedans ; partout, tranches blanches et halo.
const TERA_STELLAIRES = new WeakSet();
// Socle (body_a, shader FresnelEffect) : reflète l'image que le jeu range avec le modèle (LocalSpecularProbe x 1,5 :
// pm1130_13_00_body_a_specular_prb, extraite par convertir_effets_tera.py). Par-dessus, tout le corps porte la couche jewel_m99.
const TERA_SONDE = { value: null };
function teraSonde3D(T) {
  if (TERA_SONDE.value) return;
  const t = TERA_SONDE.value = new T.CubeTexture([]); t.colorSpace = T.NoColorSpace; t.generateMipmaps = false; t.minFilter = t.magFilter = T.LinearFilter;
  const vide = document.createElement('canvas'); vide.width = vide.height = 1; t.images = [vide, vide, vide, vide, vide, vide]; t.needsUpdate = true;
  const im = new Image();
  im.onload = () => { t.dispose(); t.images = [0, 1, 2, 3, 4, 5].map((i) => { const c = document.createElement('canvas'); c.width = c.height = 128; c.getContext('2d').drawImage(im, -128 * i, 0); return c; }); t.needsUpdate = true; };
  im.src = RACINE + 'image/modeles_3d/effets/particules/textures/sv_pm1130_13_00_body_a_specular_prb.png';
}
function stellaireBrille3D(v, o, p) {
  teraSonde3D(v.THREE);
  for (const m of [].concat(o.material)) {
    if (!m || m.isShaderMaterial || TERA_STELLAIRES.has(m)) continue;
    TERA_STELLAIRES.add(m);
    const nom = (m.name || '').replace(/_shiny$/, ''), plat = !!m.isMeshBasicMaterial, socle = nom === 'body_a', gemme = nom === 'body_b_01', peau = nom === 'body_d' || nom === 'body_e';
    if (!plat && !socle && !gemme && !peau) continue;
    const av = Object.prototype.hasOwnProperty.call(m, 'onBeforeCompile') ? m.onBeforeCompile : null;
    const cl = Object.prototype.hasOwnProperty.call(m, 'customProgramCacheKey') ? m.customProgramCacheKey() : '';
    m.onBeforeCompile = function (sh, rd) {
      if (av) av.call(this, sh, rd);
      Object.assign(sh.uniforms, { uLueur: { value: p.lueur }, uTeraHalo: TERA_HALO, uTeraTemps: TERA_TEMPS, uTeraScene: TERA_SCENE, uTeraEcran: TERA_ECRAN, uTeraEp: { value: p.ep || 0.1 }, uTeraForce: { value: p.force || 72 }, uSonde: TERA_SONDE });
      sh.vertexShader = sh.vertexShader.replace('#include <common>', '#include <common>\nvarying vec2 vTeraPx;')
        .replace('#include <begin_vertex>', '#include <begin_vertex>\nvTeraPx = 0.5 * vec2(projectionMatrix[0][0], projectionMatrix[1][1]);');
      sh.fragmentShader = sh.fragmentShader.replace('#include <common>', '#include <common>\nuniform samplerCube uSonde;' + TERA_GLSL)
        .replace('#include <opaque_fragment>', plat ? 'teraHalo = outgoingLight * 0.35;\n#include <opaque_fragment>' : `{
          vec3 V = normalize(vViewPosition), n = normalize(normal), refl = inverseTransformDirection(reflect(-V, n), viewMatrix);
          float x = 1.0 - clamp(abs(dot(n, V)), 0.0, 1.0);
          ${socle ? `vec3 s = textureCube(uSonde, vec3(refl.x, refl.y, -refl.z)).rgb; s *= s; s *= s; s *= s * 2048.0;
          outgoingLight = diffuseColor.rgb * vec3(0.34, 0.2, 0.42) + 1.0 - exp(-s * 1.5 * 0.15 * (0.04 + 0.96 * pow(x, 5.0)));` : peau ? `outgoingLight = diffuseColor.rgb * mix(vec3(0.5, 0.74, 0.92), vec3(0.3, 0.34, 0.68), smoothstep(0.35, 1.0, min(diffuseColor.r, min(diffuseColor.g, diffuseColor.b)))) + vec3(0.035, 0.0, 0.05);   // sa propre couleur, à l'exposition de la vidéo
          teraHalo = vec3(0.0);` : `vec3 lum = teraLueur(x, 1.0);
          outgoingLight = outgoingLight * 1.55 + lum; diffuseColor.a = max(clamp(diffuseColor.a * 1.9, 0.0, 1.0), max(lum.r, max(lum.g, lum.b)));
          teraHalo = lum * 1.1 + outgoingLight * 0.16;`}
        }
        #include <opaque_fragment>`)
        .replace('#include <dithering_fragment>', '#include <dithering_fragment>\nif (uTeraHalo > 0.5) gl_FragColor = vec4(teraHalo, 1.0);');
    };
    m.customProgramCacheKey = () => cl + '|teraStellaire3' + (plat ? 'p' : socle ? 's' : peau ? 'c' : 'g');
    m.needsUpdate = true;
  }
}
// Effets permanents du jeu (effect/battle_ej/ej_NN, convertir_effets_tera.py) : ej_crown (étoiles « kira_body », lueur
// « root_glow », poussières « dust_cross »), ej_parts (bulles, pierres, feuilles... de chaque type), joués par le moteur de
// particules du jeu avec les réglages du fichier ; ej_prism (trois décalques au sol), dessiné par solTera3D.
const cbtT = () => (CBT.v && CBT.v.T) || VUE3D.THREE;
// ej_prism : décalques que le jeu projette sur le terrain (12 m, 5 m et 12 m de large), coordonnées tournantes autour du Pokémon.
//   core01 : lueur du type (cpt_3_flow0614 x 2, dégradé, cercle) ; core04 : éclat qui tourne (flash0602s et flash0202s), en
//   fondu de 100 images ; tubu01 : éclats arc-en-ciel, deux fois la même image (cpt_3_prism0601, 4 et 10 tours) qui glissent l'une sur l'autre.
function solTera3D(T, E, im) {
  const e = (n) => E.find((x) => x.nom.startsWith(n)) || { c0: [1, 1, 1], c1: [1, 1, 1] }, col = (a) => new T.Vector3(a[0], a[1], a[2]);
  const m = new T.Mesh(new T.PlaneGeometry(12, 12), new T.ShaderMaterial({ transparent: true, depthWrite: false, side: T.DoubleSide,
    blending: T.CustomBlending, blendSrc: T.OneFactor, blendDst: T.OneFactor, blendSrcAlpha: T.OneFactor, blendDstAlpha: T.OneMinusSrcAlphaFactor,
    polygonOffset: true, polygonOffsetFactor: -2, polygonOffsetUnits: -8,
    uniforms: { t: { value: 0 }, flow: { value: im.flow }, prism: { value: im.prism }, f6: { value: im.f6 }, f2: { value: im.f2 }, cercle: { value: im.cercle },
      cType: { value: col(e('core01').c0) }, c4: { value: col(e('core04').c1) }, c40: { value: col(e('core04').c0) }, uTeraHalo: TERA_HALO },
    vertexShader: 'varying vec2 p; void main() { p = position.xy; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }',
    fragmentShader: `uniform sampler2D flow, prism, f6, f2, cercle; uniform float t; uniform vec3 cType, c4, c40; varying vec2 p;
      vec2 tourne(vec2 u, float a) { float c = cos(a), s = sin(a); return mat2(c, s, -s, c) * u; }
      void main() {
        float r = length(p) / 6.0; if (r > 1.0) discard;
        float a = atan(p.y, p.x) / 6.28318 + 0.5; vec2 dx = dFdx(p), dy = dFdy(p); float flou = max(length(dx), length(dy)) / 6.0;
        vec3 c = vec3(0.0);
        vec3 fl = textureLod(flow, vec2(a * 2.0, r * 2.0), log2(1.0 + flou * 512.0)).rgb;                          // core01
        float rond = texture2D(cercle, clamp(abs(p) / 6.0 * -1.0 + 1.0, 0.0, 1.0)).r;
        fl = pow(fl, vec3(2.2));
        c += cType * (fl * 1.6 + 0.10) * exp(-r * r * 26.0) * 0.9;
        float fondu = fract(t / 100.0), k = smoothstep(0.0, 0.25, fondu) * smoothstep(1.0, 0.63, fondu);            // core04
        vec2 q = p / 5.0;
        if (max(abs(q.x), abs(q.y)) < 0.5) {
          float s0 = texture2D(f6, tourne(q, 0.01396 * t) + 0.5).r, s1 = texture2D(f2, q + 0.5).r, s2 = texture2D(f6, tourne(q, -0.00873 * t) + 0.5).r;
          float e = clamp((s0 + s2) * s1 * 0.7, 0.0, 1.0);
          c += mix(c4, c40, e * e) * e * k * 0.8;
        }
        float n = log2(1.0 + flou * 256.0 * 3.0);                                                                      // tubu01
        vec3 p1 = textureLod(prism, vec2(a * 4.0 - 0.0001 * t, r + 0.0005 * t), n).rgb, p2 = textureLod(prism, vec2(a * 10.0, r + 0.0001 * t), n).rgb;
        p1 = pow(p1, vec3(2.2)); p2 = pow(p2, vec3(2.2));          // images rangées en sRGB
        c += (p2 * 0.3 + p1 * p2 * 30.0) * smoothstep(0.85, 0.45, r) * smoothstep(0.05, 0.14, r);
        gl_FragColor = vec4(c, 1.0);
        #include <colorspace_fragment>
        gl_FragColor.a = max(gl_FragColor.r, max(gl_FragColor.g, gl_FragColor.b));
      }` }));
  m.rotation.x = -Math.PI / 2; m.renderOrder = -5; m.frustumCulled = false;
  return m;
}
// Charge et installe les effets du type ; « _mask » : versions d'Ogerpon
async function teraEffets3D(v, F, code) {
  const T = v.THREE, n = code.slice(0, 2), sfx = v.ogerpon && v.teraForce && ['05', '09', '10', '11'].includes(n) ? '_mask' : '';
  const [prism, parts, crown] = await Promise.all(['prism', 'parts', 'crown'].map((q) => cbtFxEffet('sv_ej_' + q + n + sfx)));
  if (v.teraFx !== F) return;
  for (const e of [...parts, ...crown]) for (const t of e.tex) if (t && !t.an[3] && !t.teraOk) { t.teraOk = true; t.uv = t.uv.slice(); t.uv[8] = t.uv[9] = 1; }   // échelle inutilisée par le jeu ici
  const im = {}, de = (E, i, f) => { const e = E.find((x) => x.nom.startsWith(i)); const k = e ? e.tex.findIndex((t) => t && t.f.endsWith(f)) : -1; return k < 0 ? null : e.images[k]; };
  im.flow = de(prism, 'core01', 'flow0614'); im.cercle = de(prism, 'core01', 'circle0901s'); im.prism = de(prism, 'tubu01', 'prism0601');
  im.f6 = de(prism, 'core04', 'flash0602s'); im.f2 = de(prism, 'core04', 'flash0202s');
  if (Object.values(im).every(Boolean)) { F.dalle = solTera3D(T, prism, im); F.sol.add(F.dalle); }
  // les pièces du lustre sont déjà dans son modèle : on ne garde ici que ses particules
  // et l'anneau blanc scintillant du lustre Roche (cpm_ej_rock_ring_particle, seul type qui en a un)
  // couleurs du fichier données pour l'exposition du jeu (pierres dorées et lumineuses dans la vidéo)
  for (const e of parts) if (e.forme && !e.teraLum) { e.teraLum = true; for (const k of ['c0', 'c1']) if (Math.max(...e[k].slice(0, 3)) <= 1) e[k] = e[k].map((x, i) => (i < 3 ? x * 6 : x)); }
  const pose = (nom, E, ou) => { const x = { nom, ou, em: E.map((e, i) => cbtFxEmetteur(e, i)) }; for (const s of x.em) { s.maille.visible = !cbtFxCache(nom, s.e); s.maille.material.uniforms.sol.value = 0.001; F.sol0.add(s.maille); } F.jeux.push(x); };
  pose('sv_ej_parts' + n, parts, 'pied');
  pose('sv_ej_crown' + n, crown.filter((e) => (!e.forme || e.forme.endsWith('_ring_particle')) && !/^dust/.test(e.nom)), 'lustre')   // « dust » : jamais visible en attente dans les vidéos;
}
function joueTera3D(v, F, dt) {
  const T = v.THREE;
  if (!F.jeux.length) return;
  if (!CBT_FX.V) { const n = () => new T.Vector3(); CBT_FX.V = { x: n(), y: n(), z: n(), o: n(), w: n(), u: n(), f: n(), M: new T.Matrix4(), R: new T.Matrix4(), eu: new T.Euler(), couche: new T.Matrix4().makeRotationX(-Math.PI / 2) }; }
  const V = CBT_FX.V, L = (v.lustre && v.lustre.objet) || (v.masqueTera && v.masqueTera.objet);
  F.reste = Math.min(6, (F.reste || 0) + dt * CBT_FX_TEMPS);
  const pas = Math.floor(F.reste); F.reste -= pas;
  for (const x of F.jeux) {
    const vu = F.sol.visible && (x.ou === 'pied' || (L && L.visible));
    for (const s of x.em) s.maille.visible = vu && !cbtFxCache(x.nom, s.e);
    if (!vu) continue;
    if (!x.base) x.base = new T.Matrix4();
    if (x.ou === 'pied') x.base.makeScale(F.k1, F.k1, F.k1).setPosition(F.sol.position); else { L.updateWorldMatrix(true, false); x.base.copy(L.matrixWorld); }
    for (const s of x.em) {
      const e = s.e;
      if (!s.E) {
        s.h = [0, 1, 2].map(() => cbtH() * 2 - 1); s.E = new T.Matrix4();
        s.R = new T.Matrix4().makeRotationFromEuler(V.eu.set(e.rot[0] + e.rotH[0] * s.h[0], e.rot[1] + e.rotH[1] * s.h[1], e.rot[2] + e.rotH[2] * s.h[2], 'ZYX'));
        s.E.copy(s.R).scale(V.x.set(...e.ech)).setPosition(e.pos[0], e.pos[1], e.pos[2]);
      }
      s.base = x.base;
    }
    for (let i = 0; i < pas; i++) for (const s of x.em) cbtFxPas(s, s.base, x);
    for (const s of x.em) cbtFxDessine(s, s.base, v.camera, V);
  }
  if (F.dalle) F.dalle.material.uniforms.t.value += dt * CBT_FX_TEMPS;
}
function retireTeraFx(v) {
  if (!v || !v.teraFx) return;
  const F = v.teraFx, L = v.scene.userData.teras;
  v.scene.remove(F.sol); v.scene.remove(F.sol0);
  if (F.dalle) { F.dalle.geometry.dispose(); F.dalle.material.dispose(); }
  for (const x of F.jeux) for (const s of x.em) { s.maille.dispose(); s.maille.material.dispose(); }
  if (L) L.delete(v);
  v.teraFx = null;
}
// Pose le sol et déclare la vue : le rendu ajoutera le halo
function poseTeraFx(v, p, code) {
  const T = v.THREE, sc = v.scene, b = boite3D(T, v.objet);
  retireTeraFx(v);
  if (b.isEmpty()) return;
  const sol = new T.Group(), sol0 = new T.Group(), t = b.getSize(new T.Vector3()), pied = v.objet.getWorldPosition(new T.Vector3());
  // tailles du jeu, en mètres, pour un Pokémon d'environ 1,8 m ; plus grandes pour un plus grand (réglé sur les vidéos)
  const k1 = v.combat ? Math.max(1, t.y / 1.8) : Math.max(t.y / 1.8, Math.max(t.x, t.z) / 3);
  const F = v.teraFx = { sol, sol0, jeux: [], k1, dy: v.combat ? null : b.min.y - pied.y, rayon: k1, ech: v.objet.getWorldScale(new T.Vector3()).y || 1 };
  sc.add(sol); sc.add(sol0);
  teraEffets3D(v, F, code).catch(() => {});
  (sc.userData.teras || (sc.userData.teras = new Set())).add(v);
  // les lampes éclairent aussi la passe du halo : même nombre de lampes, donc mêmes programmes
  sc.traverse((o) => { if (o.isLight) o.layers.enable(COUCHE_HALO); });
  majTeraFx(v, 0);
}
function majTeraFx(v, dt) {
  const F = v.teraFx;
  if (!F || !v.objet) return;
  const T = v.THREE, w = v.objet.getWorldPosition(F.w || (F.w = new T.Vector3())), k = (v.objet.getWorldScale(F.k || (F.k = new T.Vector3())).y || 0) / F.ech;
  TERA_TEMPS.value += dt / Math.max(1, (v.scene.userData.teras || { size: 1 }).size);
  let vu = v.objet.visible; for (let o = v.objet; o; o = o.parent) if (!o.visible) vu = false;
  F.sol.visible = vu && k > 0.02;
  F.sol.position.set(w.x, F.dy === null ? 0.01 : w.y + F.dy * k + 0.004 * F.k1, w.z);
  F.sol.scale.setScalar(Math.max(1e-4, F.rayon * k));
  joueTera3D(v, F, dt);
}
// Rendu d'une vue avec le halo du Téracristal : ce qui brille est redessiné seul, au tiers de la taille, flouté sur quatre
// paliers puis ajouté à l'image. Sans Pokémon téracristallisé, c'est le rendu ordinaire, sans rien de plus.
// Ce qui est devant un cristal doit cacher aussi son halo : avant de le dessiner, tout ce qui est opaque (autre Pokémon, sol) est posé dans la profondeur, sans couleur. Un seul dessin très simple par objet, à la taille réduite du halo.
const COUCHE_CACHE = 10, TERA_CACHES = new WeakMap();
function cachesTera3D(T, scene) {
  const L = [], cache = (m) => {
    let c = TERA_CACHES.get(m);
    if (!c) TERA_CACHES.set(m, c = new T.MeshBasicMaterial({ colorWrite: false, toneMapped: false, fog: false }));
    const t = m.alphaTest > 0 ? m.map || null : null;
    if (c.map !== t) { c.map = t; c.needsUpdate = true; }
    c.alphaTest = t ? m.alphaTest : 0; c.side = m.side; c.opacity = m.opacity;
    return c;
  };
  scene.traverseVisible((o) => {
    if (!o.isMesh || o.layers.isEnabled(COUCHE_HALO)) return;
    const M = [].concat(o.material);
    if (!M.length || !M.every((m) => m && m.visible && m.depthWrite && m.depthTest && !m.isShaderMaterial && (!m.transparent || m.alphaTest > 0))) return;
    L.push([o, o.material, o.onBeforeRender, o.layers.mask]);
    o.material = Array.isArray(o.material) ? M.map(cache) : cache(M[0]); o.onBeforeRender = () => {}; o.layers.enable(COUCHE_CACHE);
  });
  return () => { for (const [o, m, f, k] of L) { o.material = m; o.onBeforeRender = f; o.layers.mask = k; } };
}
function renduTera3D(R, scene, camera) {
  R.render(scene, camera);
  const L = scene.userData.teras;
  if (!L || !L.size) return;
  const T = L.values().next().value.THREE, D = R.getDrawingBufferSize(new T.Vector2());
  const w = Math.max(8, Math.round(D.x / 3)), h = Math.max(8, Math.round(D.y / 3));
  let H = R.haloTera;
  if (!H) {
    const cible = (z) => new T.WebGLRenderTarget(8, 8, { type: T.HalfFloatType, depthBuffer: z, generateMipmaps: false });
    const mat = (frag, plus) => new T.ShaderMaterial({ depthTest: false, depthWrite: false, transparent: true, toneMapped: false, blending: plus ? T.CustomBlending : T.NoBlending,
      blendSrc: T.OneFactor, blendDst: plus === 2 ? T.OneMinusSrcColorFactor : T.OneFactor, blendSrcAlpha: T.OneFactor, blendDstAlpha: plus === 2 ? T.OneMinusSrcAlphaFactor : T.OneFactor,
      uniforms: { im: { value: null }, pas: { value: new T.Vector2() } }, vertexShader: 'varying vec2 u; void main() { u = uv; gl_Position = vec4(position.xy, 0.0, 1.0); }',
      fragmentShader: 'uniform sampler2D im; uniform vec2 pas; varying vec2 u; vec3 l(float x, float y) { return texture2D(im, u + vec2(x, y) * pas).rgb; }\nvoid main() {' + frag + '}' });
    H = R.haloTera = { R: [cible(true), cible(false), cible(false), cible(false), cible(false)], cam: new T.OrthographicCamera(-1, 1, 1, -1, 0, 1), sc: new T.Scene(),
      bas: mat('gl_FragColor = vec4(min(vec3(8.0), (l(0., 0.) * 4. + l(-1., -1.) + l(1., -1.) + l(-1., 1.) + l(1., 1.)) / 8.), 1.0);'),
      haut: mat('gl_FragColor = vec4((l(-2., 0.) + l(2., 0.) + l(0., 2.) + l(0., -2.) + 2. * (l(-1., 1.) + l(1., 1.) + l(-1., -1.) + l(1., -1.))) / 12. * 0.82, 1.0);', 1),
      fin: mat('vec3 c = l(0., 0.); c = 1.0 - exp(-c * 0.3); c = pow(c, vec3(0.8)); gl_FragColor = vec4(c, max(c.r, max(c.g, c.b)));', 2) };
    const q = H.q = new T.Mesh(new T.PlaneGeometry(2, 2), H.bas); q.frustumCulled = false; H.sc.add(q);
  }
  if (H.w !== w || H.h !== h) { H.w = w; H.h = h; H.R.forEach((c, i) => c.setSize(Math.max(2, w >> i), Math.max(2, h >> i))); }
  const masque = camera.layers.mask, fond = scene.background, avant = R.getRenderTarget(), auto = R.autoClear, clair = R.getClearColor(new T.Color()), alpha = R.getClearAlpha(), ombres = R.shadowMap.autoUpdate;
  TERA_HALO.value = 1; camera.layers.set(COUCHE_HALO); scene.background = null; R.shadowMap.autoUpdate = false;
  R.setClearColor(0x000000, 0); R.autoClear = true;
  try {
    R.setRenderTarget(H.R[0]);
    const rend = cachesTera3D(T, scene);
    try { camera.layers.set(COUCHE_CACHE); R.render(scene, camera); } finally { rend(); camera.layers.set(COUCHE_HALO); }
    R.autoClear = false; R.render(scene, camera); R.autoClear = true;
    const passe = (m, de, vers) => { H.q.material = m; m.uniforms.im.value = de.texture; m.uniforms.pas.value.set(1 / de.width, 1 / de.height); R.setRenderTarget(vers); R.render(H.sc, H.cam); };
    for (let i = 1; i < H.R.length; i++) passe(H.bas, H.R[i - 1], H.R[i]);
    R.autoClear = false;
    for (let i = H.R.length - 1; i > 0; i--) passe(H.haut, H.R[i], H.R[i - 1]);
    passe(H.fin, H.R[0], avant);
  } finally {
    TERA_HALO.value = 0; camera.layers.mask = masque; scene.background = fond; R.shadowMap.autoUpdate = ombres;
    R.setRenderTarget(avant); R.setClearColor(clair, alpha); R.autoClear = auto;
  }
}
async function tera3D(v) {
  const THREE = v.THREE, objet = v.objet;
  if (!objet) return;
  retireTeraFx(v);
  // retour à la peau normale, et lustre retiré
  objet.traverse((o) => { if (o.isMesh && o.userData.matAvantTera) { o.material = o.userData.matAvantTera; delete o.userData.matAvantTera; o.layers.disable(COUCHE_HALO); if (o.userData.teraDecor) { delete o.onBeforeRender; delete o.userData.teraDecor; } } });
  const vieux = []; objet.traverse((o) => { if (o.userData.coucheTera) vieux.push(o); }); vieux.forEach((o) => o.removeFromParent());
  if (v.lustre) { v.scene.remove(v.lustre.objet); v.lustre = null; }
  if (v.masqueTera) { v.masqueTera.objet.removeFromParent(); v.masqueTera = null; }
  const type = typeTera3D(v);
  const code = CODES_TERA[type];
  if (!code) return;
  const jeton = JETON3D, objetVise = objet;
  const p = await cristalTera3D(v, code);
  if (jeton !== JETON3D || v.objet !== objetVise || typeTera3D(v) !== type) return;
  const faits = new Map(), couches = [], cristaux = [];
  // taille des facettes : une douzaine sur la plus grande dimension du modèle
  const bF = new THREE.Box3(), bG = new THREE.Vector3();
  objet.traverse((o) => { if (o.isMesh && o.visible && o.geometry) { if (!o.geometry.boundingBox) o.geometry.computeBoundingBox(); bF.union(o.geometry.boundingBox); } });
  const decor = saisitDecor3D(v), hT = boite3D(THREE, objet); p.ep = hT.isEmpty() ? 0.1 : 0.3 * (hT.max.y - hT.min.y);
  if (!bF.isEmpty()) { bF.getSize(bG); p.ech = 10.5 / Math.max(bG.x, bG.y, bG.z, 1e-6); }
  // Ogerpon téracristallisé et Terapagos Stellaire ont toujours leur peau de cristal, au Pokédex
  // comme en combat (demande de l'utilisateur) ; le masque Téra d'Ogerpon a en plus la sienne
  // (voir masqueTeraOgerpon3D)
  if (peauTera || v.teraForce || v.terapagosStellaire) objet.traverse((o) => {
    if (!o.isMesh || !o.visible) return;
    if (estGaz3D(o)) return;  // fumée de Fantominus, Smogogo... : reste une fumée
    // Terapagos Stellaire : ses gemmes, leur verre, leurs symboles, ses paillettes et ses yeux restent tels quels ;
    // le reste garde sa matière (sa lumière bleue) sous une couche de facettes ajoutée par-dessus
    if (v.terapagosStellaire) {
      stellaireBrille3D(v, o, p); o.layers.enable(COUCHE_HALO);
      if ([].concat(o.material).every((m) => m && /eye/.test(m.name || ''))) { o.renderOrder = 13; return; }   // yeux dessinés par-dessus le cristal
      if ([].concat(o.material).some((m) => m && (m.isMeshBasicMaterial || /^body_b/.test(m.name || '')))) { o.renderOrder = 13 + (/^body_b_01/.test(([].concat(o.material)[0] || {}).name || '') ? 1 : 0); return; }   // paillettes, symboles, gemmes
    }
    // le Pokémon garde sa peau, dessinée normalement ; le cristal est une copie du maillage par-dessus
    const mats = [].concat(o.material), nm = (mats[0] || {}).name || '';
    if (mats.every((m) => !m || m.visible === false || (m.transparent && !/iris|eye|pupil/i.test(m.name || '')))) return;   // verres... : vus à travers la couche
    if (v.ogerpon && v.teraForce && /^body_[bd]_0\d/.test(nm)) return;                   // masque classique, caché
    const un = (mt) => { if (!mt) return mt; if (!faits.has(mt)) faits.set(mt, materiauTera3D(v, mt, p)); return faits.get(mt); };
    cristaux.push([o, Array.isArray(o.material) ? o.material.map(un) : un(o.material)]);
  });
  for (const [o, m] of cristaux) {
    const c = o.clone(false);
    c.material = m; c.userData = { coucheTera: true }; c.name = 'couche_tera';
    c.position.set(0, 0, 0); c.quaternion.identity(); c.scale.set(1, 1, 1); c.updateMatrix();
    if (o.morphTargetInfluences) c.morphTargetInfluences = o.morphTargetInfluences;
    const iris = [].concat(o.material).every((x) => !x || x.transparent);
    c.renderOrder = iris ? 13 : 12; c.frustumCulled = false; if (!iris) c.layers.enable(COUCHE_HALO); c.onBeforeRender = decor;
    o.add(c);
  }
  poseTeraFx(v, p, code);
  for (const o of couches) coucheCristal3D(v, o, p);
  // lustre sur la tête
  // Ogerpon en forme Téra : modèle pm1120_1X_99 de Violet ajouté au masque
  // classique (couronne de cristal, volutes, plaque) ; pas de lustre
  if (v.ogerpon && v.teraForce && OGERPON_MASQUE_TERA[type] && await masqueTeraOgerpon3D(v, OGERPON_MASQUE_TERA[type], p, jeton)) return;
  // (après le masque Téra d'Ogerpon : placé avant, il l'empêchait de s'afficher au Pokédex)
  if (v.sansLustre) return;
  let g, couronne = false;
  // Ogerpon : couronne de cristal de son masque (ej_transform_endNN_mask) si elle est convertie
  if (v.ogerpon && ['05', '09', '10', '11'].includes(code.slice(0, 2))) {
    try { g = await chargeLustre3D(v, code.slice(0, 2) + '_ogerpon'); couronne = true; } catch (e) { g = null; }
  }
  if (!g) { try { g = await chargeLustre3D(v, code); } catch (e) { return; } }
  if (jeton !== JETON3D || v.objet !== objetVise || typeTera3D(v) !== type) return;
  // combat : une copie, le lustre chargé est partagé avec le Pokédex et l'autre camp
  const lustre = v.combat ? g.scene.clone(true) : g.scene;
  // Taille et hauteur calées sur la TÊTE du Pokémon (avant : 75 % puis
  // 100 % de sa hauteur et le point EffOverHead01 + une hausse fixe ;
  // trop petit ou trop grand, et lustre qui traversait la tête ou
  // lévitait selon les Pokémon). On mesure les sommets portés par l'os de
  // la tête (et ses os enfants) dans la pose affichée :
  // - diamètre de la couronne = LARGEUR_COURONNE x largeur de la tête ;
  // - base de la couronne posée sur le dessus de la tête, enfoncée de
  //   ENFONCEMENT_COURONNE x sa hauteur (comme une vraie couronne).
  lustre.scale.setScalar(1); lustre.position.set(0, 0, 0); lustre.quaternion.identity();
  lustre.updateMatrixWorld(true);
  const nCour = lustre.getObjectByName('couronne') || lustre;
  const bC = new THREE.Box3().setFromObject(nCour);
  const largC = Math.max(bC.max.x - bC.min.x, bC.max.z - bC.min.z, 1e-6);
  const hautC = Math.max(bC.max.y - bC.min.y, 1e-6);
  const bM = boite3D(THREE, objet);
  // Pokémon à plusieurs têtes : une seule porte la couronne. HeadA (Dodrio : celle du milieu,
  // la plus haute), head_a (Scovilain : la tête du haut ; Compagnol et Famignol : la souris
  // du milieu), LHead (Doduo, Diamat : têtes jumelles, la gauche). Sans cela, la couronne
  // se posait au centre du modèle, entre les têtes, sur rien.
  const tete = ['Head', 'head', 'head_01', 'HeadA', 'head_a', 'LHead'].map((n) => objet.getObjectByName(n)).find(Boolean) ||
    // Sorbouboul : aucun os de tête ; la couronne se pose sur la volute de crème de sa tête sans cigare russe
    (objet.getObjectByName('LHair1') && objet.getObjectByName('RHair1')) ||
    (objet.getObjectByName('EffOverHead01') || {}).parent || null;
  const qBase = new THREE.Quaternion().setFromEuler(new THREE.Euler(0, objet.rotation.y, 0));
  const m = tete ? mesureTete3D(THREE, objet, tete, qBase) : null;
  if (m && tete.name === 'RHair1') {   // la volute est bien plus étroite que la tête : couronne élargie, enfoncée jusqu'au premier plateau de crème
    m.dessus.y -= m.largeur * 0.75; m.largeur *= 3.2;
  }
  let echelle, ancre;
  const hM = bM.isEmpty() ? 1 : bM.max.y - bM.min.y;
  const bTout = new THREE.Box3().setFromObject(lustre);
  const hTout = Math.max(bTout.max.y - bTout.min.y, 1e-6);
  if (m) {
    // plafond : jamais plus haut que le Pokémon (tête = tout le corps chez
    // Munja, crinière de Ponyta...)
    echelle = Math.min(LARGEUR_COURONNE * m.largeur / largC, hM / hTout);
    ancre = m.dessus;
  } else {  // pas de tête mesurable : sommet de la boîte du modèle
    echelle = 0.35 * hM / hautC;
    ancre = new THREE.Vector3((bM.min.x + bM.max.x) / 2, bM.max.y, (bM.min.z + bM.max.z) / 2);
  }
  // lustre Stellaire : sa couronne n'a pas les proportions des 18 autres
  // (environ 2 fois plus large pour un cœur plus gros) ; il sortait 1,75 fois trop grand
  // (même échelle que les autres types : on la calcule avec le diamètre d'une couronne ordinaire)
  if (m) echelle = Math.min(LARGEUR_COURONNE * m.largeur / LARGEUR_COURONNE_JEU, 1.6 * hM / hTout);
  // fiche du jeu, quand le squelette a l'os demandé ; écartée si l'échelle trouvée est absurde
  let fiche = await ficheLustre3D(v, code);
  if (jeton !== JETON3D || v.objet !== objetVise || typeTera3D(v) !== type) return;
  if (fiche) {
    objet.updateMatrixWorld(true);
    const eMonde = fiche.echelle * Math.cbrt(Math.abs(fiche.os.matrixWorld.determinant()));
    if (!(eMonde > 0) || !isFinite(eMonde)) fiche = null;
    else echelle = eMonde;
  }
  // origine du lustre, dans son axe : base de couronne à l'ancre moins
  // l'enfoncement (bC.min.y : bas de la couronne dans le repère du lustre)
  let leve = (ENFONCEMENT_COURONNE * -hautC - bC.min.y) * echelle;
  if (couronne) {
    // couronne d'Ogerpon : centrée sur le masque (body_b), ~2,3 x sa largeur
    // (relevé sur les images du jeu) ; le modèle est recentré sur son milieu
    const bMasque = new THREE.Box3();
    objet.traverse((o) => {
      if (!o.isMesh || !o.visible) return;
      const nm = ((Array.isArray(o.material) ? o.material[0] : o.material) || {}).name || '';
      if (/^body_b_0\d/.test(nm)) bMasque.expandByObject(o);
    });
    if (!bMasque.isEmpty()) {
      const t = bMasque.getSize(new THREE.Vector3());
      echelle = 2.3 * Math.max(t.x, t.z * 0.5) / largC;
      ancre = bMasque.getCenter(new THREE.Vector3());
      leve = 0;
    }
  }
  // Terapagos Stellaire : couronne centrée sur la grosse écaille blanche du dos (sommet du
  // modèle, au milieu), pas sur la tête ; sa partie qui tourne (cristaux) est cachée
  lustre.traverse((o) => { if (o.name === 'coeur') o.visible = !v.terapagosStellaire; });  // anneau de gemmes : Terapagos a le sien
  if (v.terapagosStellaire && !fiche) {
    objet.updateMatrixWorld(true);
    const bW = new THREE.Box3().setFromObject(objet);  // repère de la scène (bM est celui du modèle)
    ancre = new THREE.Vector3((bW.min.x + bW.max.x) / 2, bW.max.y, (bW.min.z + bW.max.z) / 2);
    // posée SUR l'écaille blanche (maillage « foundation », matériau body_a) : rayon vertical au
    // centre ; la touffe verte (body_e) et la boîte montaient plus haut -> couronne en lévitation
    const rayon = new THREE.Raycaster(ancre.clone().add(new THREE.Vector3(0, 2, 0)), new THREE.Vector3(0, -1, 0));
    const coup = rayon.intersectObject(objet, true).find((h) => /foundation/i.test(h.object.name) || /^body_a/.test(((Array.isArray(h.object.material) ? h.object.material[0] : h.object.material) || {}).name || ''));
    if (coup) ancre.y = coup.point.y;
    echelle *= 3; leve *= 3;  // 3 fois plus grande sur ce dos très large (l'enfoncement suit)
    leve += (2 / 3) * hTout * echelle;  // remontée de 2/3 de sa hauteur : posée sur l'écaille, pas dedans
    const tournants = new Set();
    for (const a of g.animations || []) for (const t of a.tracks) tournants.add(t.name.split('.')[0]);
    lustre.traverse((o) => { if (tournants.has(o.name) || tournants.has(o.uuid)) o.visible = false; });
  }
  lustre.scale.setScalar(echelle);
  lustre.traverse((o) => {
    if (!o.isMesh) return;
    const decalque = /^(core_icon|eye1)/.test((o.material && o.material.name) || '');  // symboles des gemmes, yeux : par-dessus le cristal
    o.renderOrder = decalque ? 21 : 20;
  });  // après le Pokémon et ses parties translucides
  // tranches brûlantes et halo ; les étoiles viennent d'ej_crown (teraEffets3D)
  const saisit = saisitDecor3D(v);
  lustre.traverse((o) => { if (o.isMesh && o.name !== 'etoile_tera') { lustreBrille3D(v, o, p); if (o.material.userData.teraBrille) { o.material.userData.teraEp.value = 0.12 * hTout * echelle; o.layers.enable(COUCHE_HALO); o.onBeforeRender = saisit; } } });
  const os = fiche ? fiche.os : v.terapagosStellaire ? null : tete;
  const mixer = g.animations && g.animations.length ? new THREE.AnimationMixer(lustre) : null;
  if (mixer) mixer.clipAction(g.animations[0]).play();
  v.scene.add(lustre);
  // Référence : l'os dans la POSE DE REPOS du squelette (tête droite) ; le
  // lustre penche avec la tête (pas comme le nuage Dynamax).
  // (sans fiche : la pose d'attente affichée sert de référence, le lustre part donc droit ; la pose de
  // liaison le faisait pencher dès que l'attente baissait la tête)
  const qDepart = os ? os.getWorldQuaternion(new THREE.Quaternion()) : null;
  // ancre fixée dans le repère de l'os de la tête : elle suit la tête
  const ancreOs = os ? os.worldToLocal(ancre.clone()) : null;
  // sans os : place gardée dans le repère du Pokémon (il glisse ensuite jusqu'à sa place sur le terrain)
  const ancreLoc = os ? null : objet.worldToLocal(ancre.clone());
  v.lustre = { objet: lustre, mixer, os, qDepart, ancre, ancreOs, ancreLoc, leve };
  lustre.traverse((o) => {
    if (!o.isMesh || !o.material || o.material.name !== 'iris_verre') return;
    o.material = o.material.clone(); o.material.depthWrite = true; v.lustre.iris = o.material;  // à lui : deux Psy en combat
  });
  lustre.traverse((o) => {  // pupille : violet foncé mat, sans reflet (il la rendait blanche de face)
    if (o.isMesh && o.material && /^eye_center/.test(o.material.name || '')) {
      const m2 = new THREE.MeshBasicMaterial({ color: 0x46087f, side: THREE.DoubleSide }); m2.name = o.material.name; o.material = m2;
    }
  });
  if (fiche) {
    v.lustre.fiche = { pos: new THREE.Vector3(...fiche.pos), vertical: fiche.vertical,
      rot: new THREE.Quaternion(...fiche.rot).normalize() };
  }
  majLustre3D(v, 0);
  // cadrage : le Pokémon et son lustre
  const boite = bM.clone().union(new THREE.Box3().setFromObject(lustre));
  if (!boite.isEmpty() && !v.combat) placeCamera3D(v, boite);  // la caméra du combat reste la sienne
}
// Chaque image : le lustre suit le point eff_overhead01 du modèle
// (EffOverHead01 dans les chimères ; confirmé par l'utilisateur), en
// position ET en rotation, en synchro avec l'animation (comme en jeu).
// Il part droit, tourné comme le Pokémon, puis reçoit chaque mouvement de
// l'os depuis sa pose de départ (rotation relative) : les axes internes de
// l'os ne le penchent pas. (En raid, le jeu le garde fixe à l'écran quand
// la caméra libre bouge : astuce de mise en scène, sans objet ici.)
// Anneau du Stellaire animé.
// Lustre Psy : la pupille ne se voit à travers l'iris que de face ; de côté l'iris est opaque
function irisPsy3D(v, L) {
  if (!v.camera) return;
  const T = v.THREE, avant = new T.Vector3(0, 0, 1).applyQuaternion(L.objet.quaternion);
  const oeil = v.camera.getWorldPosition(new T.Vector3()).sub(L.objet.position).normalize();
  const t = T.MathUtils.smoothstep(Math.abs(avant.dot(oeil)), 0.75, 0.97);
  L.iris.opacity = 1 - 0.6 * t;
}
function majLustre3D(v, dt) {
  const L = v.lustre;
  if (!L || !v.objet) return;
  if (L.mixer) L.mixer.update(dt);
  const THREE = v.THREE;
  if (L.iris) irisPsy3D(v, L);
  // fiche du jeu : place et inclinaison données dans le repère de l'os
  if (L.fiche) {
    L.os.updateWorldMatrix(true, false);
    L.objet.position.copy(L.fiche.pos).applyMatrix4(L.os.matrixWorld);
    if (L.fiche.vertical) L.objet.quaternion.setFromEuler(new THREE.Euler(0, v.objet.rotation.y, 0));
    else L.objet.quaternion.copy(L.os.getWorldQuaternion(new THREE.Quaternion())).multiply(L.fiche.rot);
    return;
  }
  // Météno : couronne qui suit la POSITION de l'os de la tête (sa petite boucle en 8) mais
  // jamais sa rotation : l'écart os -> sommet du Pokémon est relevé une fois, sans rotation,
  // puis ajouté à la position de l'os ; la couronne reste droite
  if (v.lustreVertical) {
    const os = L.os || v.objet;
    const posOs = os.getWorldPosition(new THREE.Vector3());
    if (!L.decalFixe) {
      v.objet.updateMatrixWorld(true);
      const b = new THREE.Box3().setFromObject(v.objet);
      const sommet = new THREE.Vector3((b.min.x + b.max.x) / 2, b.max.y, (b.min.z + b.max.z) / 2);
      L.decalFixe = sommet.sub(posOs);
      L.echelleDecal = v.objet.getWorldScale(new THREE.Vector3()).y || 1;
    }
    const f = (v.objet.getWorldScale(new THREE.Vector3()).y || 1) / L.echelleDecal;  // suit le rétrécissement
    L.objet.position.copy(posOs).add(L.decalFixe.clone().multiplyScalar(f));
    L.objet.quaternion.copy(new THREE.Quaternion().setFromEuler(new THREE.Euler(0, v.objet.rotation.y, 0)));
    if (L.leve) L.objet.position.add(new THREE.Vector3(0, L.leve * f, 0));
    return;
  }
  if (L.os && L.ancreOs) L.objet.position.copy(L.os.localToWorld(L.ancreOs.clone()));
  else if (L.ancreLoc) L.objet.position.copy(v.objet.localToWorld(L.ancreLoc.clone()));
  else L.objet.position.copy(L.ancre);
  const qBase = new THREE.Quaternion().setFromEuler(new THREE.Euler(0, v.objet.rotation.y, 0));
  if (L.os && L.qDepart && !v.lustreVertical) {  // Météno : couronne toujours droite, comme en Dynamax
    // Inclinaison seule de la tête depuis la pose de repos : où l'axe
    // vertical du repos se retrouve maintenant. La rotation autour de cet
    // axe est ignorée (elle tournait le lustre de 45° : angle de 3/4).
    const delta = L.os.getWorldQuaternion(new THREE.Quaternion()).multiply(L.qDepart.clone().invert());
    const haut = new THREE.Vector3(0, 1, 0);
    const incl = new THREE.Quaternion().setFromUnitVectors(haut, haut.clone().applyQuaternion(delta));
    L.objet.quaternion.copy(incl.multiply(qBase));
  } else {
    L.objet.quaternion.copy(qBase);
  }
  if (L.leve) L.objet.position.add(new THREE.Vector3(0, L.leve, 0).applyQuaternion(L.objet.quaternion));
}
// Sommets portés par la tête (os de la tête et ses os enfants, poids > 0,5),
// dans la pose affichée. Repère du Pokémon (tourné de qBase) : largeur =
// plus grande étendue horizontale, dessus = point le plus haut, au centre
// horizontal de la tête. null si trop peu de sommets.
function mesureTete3D(THREE, objet, tete, qBase) {
  const ens = new Set();
  tete.traverse((b) => ens.add(b));
  const inv = qBase.clone().invert();
  const p = new THREE.Vector3();
  const pts = [];
  objet.updateMatrixWorld(true);
  objet.traverse((o) => {
    if (!o.isSkinnedMesh || !o.visible || !o.geometry.attributes.skinIndex) return;
    let cache = false;
    for (let x = o; x; x = x.parent) if (x.visible === false) cache = true;
    if (cache) return;
    const si = o.geometry.attributes.skinIndex, sw = o.geometry.attributes.skinWeight;
    const os_ = o.skeleton.bones.map((b) => ens.has(b));
    if (!os_.some(Boolean)) return;
    o.skeleton.update();
    const nb = o.geometry.attributes.position.count, pas = Math.max(1, Math.floor(nb / 6000));
    for (let i = 0; i < nb; i += pas) {
      let w = 0;
      for (let k = 0; k < 4; k++) if (os_[si.getComponent(i, k)]) w += sw.getComponent(i, k);
      if (w <= 0.5) continue;
      o.getVertexPosition(i, p);
      pts.push(p.clone().applyMatrix4(o.matrixWorld));
    }
  });
  if (pts.length < 20) return null;
  const loc = pts.map((q) => q.clone().applyQuaternion(inv));
  const b = new THREE.Box3().setFromPoints(loc);
  // largeur centrale (10 % à 90 % des sommets) : la crinière, les plumes
  // ou les mèches portées par l'os de la tête ne gonflent pas la mesure
  const etendue = (vals) => { vals.sort((x, y) => x - y); const n = vals.length;
    return vals[Math.floor(n * 0.9)] - vals[Math.floor(n * 0.1)]; };
  const largeur = Math.max(etendue(loc.map((q) => q.x)), etendue(loc.map((q) => q.z)));
  // dessus : 85 % des sommets (pas le bout des flammes de la crinière de
  // Ponyta ni d'une mèche), au centre horizontal de la tête
  const ys = loc.map((q) => q.y).sort((x, y) => x - y);
  const dessus = new THREE.Vector3((b.min.x + b.max.x) / 2, ys[Math.floor(ys.length * 0.85)], (b.min.z + b.max.z) / 2).applyQuaternion(qBase);
  return { largeur, dessus };
}
// ---------- Mémoire vidéo : tout envoyer à l'avance ----------
// Une image ou un programme de rendu part normalement vers la carte graphique au moment du premier dessin :
// c'était le gel de l'écran à chaque apparition. On les envoie ici petit à petit, sans bloquer l'affichage.
let SOUFFLE_3D = 0;
async function souffle3D() {                                 // rend la main à la page toutes les 6 ms de travail
  if (performance.now() - SOUFFLE_3D < 6) return;
  await new Promise((r) => setTimeout(r));
  SOUFFLE_3D = performance.now();
}
async function images3D(rendu, objet) {
  const vues = new Set();
  objet.traverse((o) => {
    for (const m of o.isMesh ? (Array.isArray(o.material) ? o.material : [o.material]) : []) {
      if (!m) continue;
      for (const t of Object.values(m)) if (t && t.isTexture) vues.add(t);
      for (const u of Object.values(m.uniforms || {})) if (u && u.value && u.value.isTexture) vues.add(u.value);
    }
  });
  for (const t of vues) {
    if (!t.image || t.isRenderTargetTexture) continue;
    try { rendu.initTexture(t); } catch (e) { /* elle partira au premier dessin */ }
    await souffle3D();
  }
}
function libere3D(objet) {
  objet.traverse((o) => {
    if (!o.isMesh) return;
    o.geometry.dispose();
    for (const m of Array.isArray(o.material) ? o.material : [o.material]) {
      if (!m) continue;
      for (const t of Object.values(m)) if (t && t.isTexture) t.dispose();
      m.dispose();
    }
  });
}
// Œil de Paras et d'Aéromite (3DS) : le blanc est transparent là où il regarde la caméra,
// ce qui montre la boule noire du dessous. Le jeu projette le masque selon la vue.
async function oeilProjete3D(v, gltf) {
  const L = [];
  gltf.scene.traverse((o) => { if (o.isMesh && !Array.isArray(o.material)) L.push(o); });
  for (const o of L) {
    const mt = o.material, ud = (mt && mt.userData) || {};
    const c = (ud.textures_jeu || []).find((x) => x.mapping === 2 && /ParasMask/.test(x.nom || '') && x.jeuTexture);
    if (!c || mt.oeilPret) continue;
    let t;
    try { t = await gltf.parser.getDependency('texture', c.jeuTexture.index); } catch (err) { continue; }
    if (!t || mt.oeilPret) continue;
    const avant = mt.onBeforeCompile;
    mt.onBeforeCompile = function (sh, r) {
      if (avant) avant.call(this, sh, r);
      sh.uniforms.uOeil = { value: t };
      sh.vertexShader = sh.vertexShader.replace('#include <common>', '#include <common>\nvarying vec3 vOeil;')
        .replace('#include <project_vertex>', '#include <project_vertex>\nvec3 nOeil = normal;\n#ifdef USE_SKINNING\nnOeil = (bindMatrixInverse * (skinWeight.x * boneMatX + skinWeight.y * boneMatY + skinWeight.z * boneMatZ + skinWeight.w * boneMatW) * bindMatrix * vec4(nOeil, 0.0)).xyz;\n#endif\nvOeil = normalize(normalMatrix * nOeil);');
      sh.fragmentShader = sh.fragmentShader.replace('#include <common>', '#include <common>\nuniform sampler2D uOeil; varying vec3 vOeil;')
        .replace('#include <color_fragment>', '#include <color_fragment>\n{ vec3 n = normalize(vOeil); diffuseColor.a = texture2D(uOeil, vec2(n.x, -n.y) * 0.5 + 0.5).r; }');
    };
    mt.customProgramCacheKey = () => 'oeil' + mt.uuid;
    mt.vertexColors = false; mt.transparent = true; mt.depthWrite = false;
    mt.oeilPret = true; mt.needsUpdate = true;
  }
}
// Variante normale ou « shiny » (extension KHR_materials_variants).
// Deux couches de couleur d'Épée que le glTF ne sait pas décrire :
//  - « lumiere_melange » : la lumière REMPLACE la base là où le masque (alpha de
//    l'image d'émission) le demande, elle ne s'y ajoute pas (voile laiteux
//    d'Astronelle et de Skelénox, Solgaleo orange) ;
//  - « couche_multipliee » : 2e texture qui multiplie la couleur (volutes de Marshadow).
// Éthernatos Infinimax (« couches_glissantes », Épée) : un marbré FIXE (LyCol0Tex, 2e coordonnées) et, par-dessus,
// une planche qui ne contient que des traits blancs (Col0Tex, son alpha) ; elle seule glisse, un tour en 50 s
// (ColorUVTranslateV de loop01, posé sur « map » par textures3D). Le corps s'éclaire lui-même, avec un liseré clair ;
// « ajout » : couleur ajoutée au marbré, dosée par l'animation (L1AddColor0Val, pistes « ajouts »).
async function couchesGlissantes3D(v, gltf, mats) {
  const T = v.THREE;
  for (const mt of mats) {
    const c = (mt.userData || {}).couches_glissantes;
    if (!c || mt.ajoutCouche) continue;
    let traits, fond;
    try { [traits, fond] = await Promise.all([c.dessus, c.dessous].map((i) => gltf.parser.getDependency('texture', i).then((t) => t.clone()))); } catch (e) { continue; }
    for (const t of [traits, fond]) { t.colorSpace = T.SRGBColorSpace; t.channel = 0; t.offset.set(0, 0); t.repeat.set(1, 1); t.needsUpdate = true; }
    const dose = mt.ajoutCouche = { value: 0 }, v3 = (a) => `vec3(${a.map((x) => (+x).toFixed(4)).join(', ')})`;
    mt.map = traits;
    mt.onBeforeCompile = (sh) => {
      sh.uniforms.uFondC = { value: fond }; sh.uniforms.uDoseC = dose;
      sh.vertexShader = sh.vertexShader.replace('#include <common>', '#include <common>\n#ifndef USE_UV1\nattribute vec2 uv1;\n#endif\nvarying vec2 vUvFond;')
        .replace('#include <uv_vertex>', `#include <uv_vertex>\nvUvFond = uv1 * vec2(${c.echelle.map((x) => (+x).toFixed(3)).join(', ')});`);
      sh.fragmentShader = sh.fragmentShader.replace('#include <common>', '#include <common>\nuniform sampler2D uFondC; uniform float uDoseC; varying vec2 vUvFond;')
        .replace('#include <map_fragment>', `vec3 corpsC = min(texture2D(uFondC, vUvFond).rgb * ${v3(c.teinte || [1, 1, 1])} + ${v3(c.ajout)} * uDoseC, vec3(1.0));\n`
          + (c.traits ? '{ vec4 tr = texture2D(map, vMapUv); corpsC = mix(corpsC, tr.rgb, tr.a); }\n' : '') + 'diffuseColor.rgb = vec3(0.0);')
        .replace('#include <emissivemap_fragment>', `float bordC = clamp(pow(1.0 - clamp(dot(normalize(vNormal), normalize(vViewPosition)), 0.0, 1.0), 8.0) * 8.0, 0.0, 1.0);\ntotalEmissiveRadiance = mix(corpsC, ${v3(c.bord)}, bordC * 0.8);`);
    };
    mt.customProgramCacheKey = () => 'couchesGlissantes' + !!c.traits + c.ajout.join();
    mt.roughness = 1; mt.needsUpdate = true;
  }
}
async function couches3D(v, gltf) {
  const T = v.THREE, mats = new Set();
  gltf.scene.traverse((o) => { if (o.isMesh) for (const mt of Array.isArray(o.material) ? o.material : [o.material]) if (mt) mats.add(mt); });
  await couchesGlissantes3D(v, gltf, mats);
  for (const mt of mats) {
    // base cachée sous la couche (« couche_sous_calque ») : visible quand « melange_calques » descend
    const sous = mt.userData && mt.userData.couche_sous_calque;
    if (sous && mt.map && !mt.melangeCalques) {
      let ts = null;
      try { ts = await gltf.parser.getDependency('texture', sous.texture); } catch (e) { ts = null; }
      if (ts && !mt.melangeCalques) {
        const u = { value: 1 }, av = Object.prototype.hasOwnProperty.call(mt, 'onBeforeCompile') ? mt.onBeforeCompile : null;
        const cl = Object.prototype.hasOwnProperty.call(mt, 'customProgramCacheKey') ? mt.customProgramCacheKey() : '';
        mt.melangeCalques = u;
        mt.onBeforeCompile = function (sh, r) {
          if (av) av.call(this, sh, r);
          sh.uniforms.uSousCalque = { value: ts }; sh.uniforms.uMelangeC = u;
          sh.fragmentShader = sh.fragmentShader.replace('#include <common>', '#include <common>\nuniform sampler2D uSousCalque; uniform float uMelangeC;')
            .replace('#include <map_fragment>', 'diffuseColor *= mix(texture2D(uSousCalque, vMapUv), texture2D(map, vMapUv), uMelangeC);');
        };
        mt.customProgramCacheKey = () => cl + '|sousCalque';
        mt.needsUpdate = true;
      }
    }
    const ud = mt.userData || {}, cm = ud.couche_multipliee, lum = (ud.lumiere_melange || ud.masque_lumiere) && mt.emissiveMap;
    if (mt.couchesPretes || (!cm && !lum)) continue;
    let t2 = null, tm = null;
    if (lum && ud.masque_lumiere) {   // couche lue sur le 2e jeu de coordonnées : masque à part
      try { tm = await gltf.parser.getDependency('texture', ud.masque_lumiere.texture); } catch (e) { continue; }
    }
    if (cm) {
      try { t2 = (await gltf.parser.getDependency('texture', cm.texture)).clone(); } catch (e) { continue; }
      t2.colorSpace = T.SRGBColorSpace; t2.channel = cm.texCoord || 1; t2.needsUpdate = true;
      if (!mt.emissiveMap) { mt.emissiveMap = t2; mt.emissive = new T.Color(0, 0, 0); }
    }
    const avant = Object.prototype.hasOwnProperty.call(mt, 'onBeforeCompile') ? mt.onBeforeCompile : null;
    const cle = Object.prototype.hasOwnProperty.call(mt, 'customProgramCacheKey') ? mt.customProgramCacheKey() : '';
    mt.onBeforeCompile = function (sh, r) {
      if (avant) avant.call(this, sh, r);
      if (tm) {
        sh.uniforms.uMasqueL = { value: tm };
        sh.fragmentShader = sh.fragmentShader.replace('#include <common>', '#include <common>\nuniform sampler2D uMasqueL;');
      }
      sh.fragmentShader = sh.fragmentShader.replace('#include <emissivemap_fragment>', tm
        ? '{ float m = texture2D(uMasqueL, vMapUv).r;\n' + (ud.lumiere_melange ? '  diffuseColor.rgb *= 1.0 - clamp(m * emissive.r, 0.0, 1.0);\n' : '') + '  totalEmissiveRadiance *= m * texture2D(emissiveMap, vEmissiveMapUv).rgb; }'
        : t2
        ? 'diffuseColor.rgb *= texture2D(emissiveMap, vEmissiveMapUv).rgb; totalEmissiveRadiance = vec3(0.0);'
        : '#ifdef USE_EMISSIVEMAP\n{ vec4 coucheL = texture2D(emissiveMap, vEmissiveMapUv);\n  diffuseColor.rgb *= 1.0 - clamp(coucheL.a * emissive.r, 0.0, 1.0); }\n#endif\n#include <emissivemap_fragment>');
    };
    mt.customProgramCacheKey = () => cle + (t2 ? '|multiplie' : tm ? '|melangeMasque' + !!ud.lumiere_melange : '|melange');
    mt.couchesPretes = true; mt.needsUpdate = true;
  }
}
// Blocs de lave qui coulent dans les sillons de Primo-Groudon (« coulee ») : texture du jeu, vitesse
// et sens de sa boucle.
async function coulees3D(v, gltf) {
  const T = v.THREE, mats = new Set();
  gltf.scene.traverse((o) => { if (o.isMesh) for (const mt of Array.isArray(o.material) ? o.material : [o.material]) if (mt) mats.add(mt); });
  for (const mt of mats) {
    const c = mt.userData && mt.userData.coulee;
    if (!c || mt.couleePrete) continue;
    let t;
    try { t = (await gltf.parser.getDependency('texture', c.texture)).clone(); } catch (e) { continue; }
    if (mt.couleePrete) continue;
    t.wrapS = t.wrapT = T.RepeatWrapping; t.colorSpace = T.NoColorSpace; t.needsUpdate = true;
    if (!v.tempsEtoiles) v.tempsEtoiles = { value: 0 };
    const avant = Object.prototype.hasOwnProperty.call(mt, 'onBeforeCompile') ? mt.onBeforeCompile : null;
    const cle = Object.prototype.hasOwnProperty.call(mt, 'customProgramCacheKey') ? mt.customProgramCacheKey() : '';
    const n = (x) => (+x).toFixed(5);
    mt.onBeforeCompile = function (sh, r) {
      if (avant) avant.call(this, sh, r);
      sh.uniforms.uCoulee = { value: t }; sh.uniforms.uTCoulee = v.tempsEtoiles;
      sh.vertexShader = sh.vertexShader.replace('#include <common>', '#include <common>\n#ifndef USE_UV1\nattribute vec2 uv1;\n#endif\nvarying vec2 vCoulee;')
        .replace('#include <begin_vertex>', '#include <begin_vertex>\nvCoulee = uv1;');
      sh.fragmentShader = sh.fragmentShader.replace('#include <common>', '#include <common>\nuniform sampler2D uCoulee; uniform float uTCoulee; varying vec2 vCoulee;')
        .replace('#include <emissivemap_fragment>', '#include <emissivemap_fragment>\n{ float bloc = texture2D(uCoulee, vCoulee + fract(vec2(' + c.vitesse.map(n).join(', ') + ') * uTCoulee)).r * ' + n(c.force || 1) + ';\n'
          + '  vec3 lave = vec3(' + c.couleur.map(n).join(', ') + ');\n  diffuseColor.rgb = mix(diffuseColor.rgb, lave, bloc); totalEmissiveRadiance = mix(totalEmissiveRadiance, lave, bloc); }');
      if (mt.isMeshBasicMaterial) sh.fragmentShader = sh.fragmentShader.replace('#include <alphatest_fragment>',  // sans ombre : pas d'émission
        '{ float bloc = texture2D(uCoulee, vCoulee + fract(vec2(' + c.vitesse.map(n).join(', ') + ') * uTCoulee)).r * ' + n(c.force || 1) + ';\n'
          + '  diffuseColor.rgb = mix(diffuseColor.rgb, vec3(' + c.couleur.map(n).join(', ') + '), bloc); }\n#include <alphatest_fragment>');
    };
    mt.customProgramCacheKey = () => cle + '|coulee';
    mt.couleePrete = true; mt.needsUpdate = true;
  }
}
// Bandes de couleur qui glissent sur la peau (« bandes » : Grotadmorv d'Alola, de strate en strate) : lues sur le 2e jeu
// de coordonnées, décalées par la boucle du jeu ; les traits bleus du 5e calque restent en place.
async function bandes3D(v, gltf) {
  const T = v.THREE, mats = new Set();
  gltf.scene.traverse((o) => { if (o.isMesh) for (const mt of Array.isArray(o.material) ? o.material : [o.material]) if (mt) mats.add(mt); });
  for (const mt of mats) {
    const b = mt.userData && mt.userData.bandes;
    if (!b || mt.bandesPretes) continue;
    const lis = async (i, coul) => {
      if (i === undefined) return null;
      const t = (await gltf.parser.getDependency('texture', i)).clone();
      t.colorSpace = coul ? T.SRGBColorSpace : T.NoColorSpace; t.needsUpdate = true; return t;
    };
    let c, l, p, x;
    try { [c, l, p, x] = await Promise.all([lis(b.texture, true), lis(b.lumiere, true), lis(b.peau, true), lis(b.traits, false)]); } catch (e) { continue; }
    if (mt.bandesPretes) continue;
    c.wrapS = c.wrapT = T.RepeatWrapping; if (l) l.wrapS = l.wrapT = T.RepeatWrapping;
    if (p) { p.wrapS = mt.map.wrapS; p.wrapT = mt.map.wrapT; mt.map = p; }
    // la courbe du jeu, rangée dans une petite image lue selon le temps
    const N = 512, d = new Float32Array(N * 4), fin = b.t[b.t.length - 1];
    for (let i = 0; i < N; i++) {
      const t = (i / N) * fin; let k = 0;
      while (k < b.t.length - 2 && b.t[k + 1] <= t) k++;
      const r = (t - b.t[k]) / Math.max(1e-6, b.t[k + 1] - b.t[k]);
      d[i * 4] = b.du[k] + (b.du[k + 1] - b.du[k]) * r; d[i * 4 + 1] = b.dv[k] + (b.dv[k + 1] - b.dv[k]) * r;
    }
    const courbe = new T.DataTexture(d, N, 1, T.RGBAFormat, T.FloatType); courbe.needsUpdate = true;
    if (!v.tempsEtoiles) v.tempsEtoiles = { value: 0 };
    mt.emissiveMap = null; mt.emissive.setRGB(0, 0, 0);
    const f3 = (q) => 'vec3(' + q.map((y) => (+y).toFixed(4)).join(', ') + ')';
    mt.onBeforeCompile = (sh) => {
      Object.assign(sh.uniforms, { uBandes: { value: c }, uCourbeB: { value: courbe }, uTBandes: v.tempsEtoiles });
      if (l) sh.uniforms.uLumB = { value: l };
      if (x) sh.uniforms.uTraitsB = { value: x };
      sh.vertexShader = sh.vertexShader.replace('#include <common>', '#include <common>\n#ifndef USE_UV1\nattribute vec2 uv1;\n#endif\nvarying vec2 vBandes;')
        .replace('#include <begin_vertex>', '#include <begin_vertex>\nvBandes = uv1;');
      sh.fragmentShader = sh.fragmentShader.replace('#include <common>', '#include <common>\nuniform sampler2D uBandes, uCourbeB' + (l ? ', uLumB' : '') + (x ? ', uTraitsB' : '') + ';\nuniform float uTBandes; varying vec2 vBandes;')
        .replace('#include <emissivemap_fragment>', `#include <emissivemap_fragment>\n{ vec2 uvB = vBandes + texture2D(uCourbeB, vec2(fract(uTBandes / ${fin.toFixed(4)}), 0.5)).xy;\n`
          + (x ? '  float tr = texture2D(uTraitsB, vMapUv).r;\n' : '  float tr = 0.0;\n')
          + `  diffuseColor.rgb *= mix(texture2D(uBandes, uvB).rgb, ${f3(b.couleur_traits || [0, 0, 0])}, tr);\n`
          + (l ? '  totalEmissiveRadiance += texture2D(uLumB, uvB).rgb * (1.0 - tr);\n' : '') + '}');
    };
    mt.customProgramCacheKey = () => 'bandes' + !!l + !!x + fin;
    mt.bandesPretes = true; mt.needsUpdate = true;
  }
}
// Image de base qui défile en continu (« defilement », tours par seconde, boucle du jeu) : bord
// dentelé et couleurs des flammes de Méga-Rayquaza.
function defilements3D(v, gltf) {
  gltf.scene.traverse((o) => {
    if (!o.isMesh) return;
    for (const mt of Array.isArray(o.material) ? o.material : [o.material]) {
      const d = mt && mt.userData && mt.userData.defilement;
      if (!d || !mt.map || mt.defilePret) continue;
      if (!v.tempsEtoiles) v.tempsEtoiles = { value: 0 };
      mt.map = mt.map.clone(); mt.map.wrapS = mt.map.wrapT = v.THREE.RepeatWrapping; mt.map.needsUpdate = true;
      const avant = Object.prototype.hasOwnProperty.call(mt, 'onBeforeCompile') ? mt.onBeforeCompile : null;
      const cle = Object.prototype.hasOwnProperty.call(mt, 'customProgramCacheKey') ? mt.customProgramCacheKey() : '';
      const n = (x) => (+x).toFixed(5);
      mt.onBeforeCompile = function (sh, r) {
        if (avant) avant.call(this, sh, r);
        sh.uniforms.uTDefile = v.tempsEtoiles;
        sh.fragmentShader = sh.fragmentShader.replace('#include <common>', '#include <common>\nuniform float uTDefile;')
          .replace('#include <map_fragment>', '#ifdef USE_MAP\ndiffuseColor *= texture2D(map, vMapUv + fract(vec2(' + d.vitesse.map(n).join(', ') + ') * uTDefile));\n#endif');
      };
      mt.customProgramCacheKey = () => cle + '|defile' + d.vitesse.join();
      mt.defilePret = true; mt.needsUpdate = true;
    }
  });
}
// Brume rose qui monte du sol (Méga-Ectoplasma et Ectoplasma Gigamax) : « bruit_montant ».
function brume3D(v, gltf) {
  gltf.scene.traverse((o) => {
    if (!o.isMesh) return;
    for (const mt of Array.isArray(o.material) ? o.material : [o.material]) {
      const b = mt && mt.userData && mt.userData.bruit_montant;
      if (!b || mt.brumePrete) continue;
      if (!v.tempsEtoiles) v.tempsEtoiles = { value: 0 };
      const avant = Object.prototype.hasOwnProperty.call(mt, 'onBeforeCompile') ? mt.onBeforeCompile : null;
      const cle = Object.prototype.hasOwnProperty.call(mt, 'customProgramCacheKey') ? mt.customProgramCacheKey() : '';
      const n = (x) => (+x).toFixed(4);
      mt.onBeforeCompile = function (sh, r) {
        if (avant) avant.call(this, sh, r);
        sh.uniforms.uTBrume = v.tempsEtoiles;
        sh.vertexShader = sh.vertexShader.replace('#include <common>', '#include <common>\nvarying vec3 vBrume;')
          .replace('#include <project_vertex>', '#include <project_vertex>\nvBrume = transformed;');
        sh.fragmentShader = sh.fragmentShader.replace('#include <common>', '#include <common>\nvarying vec3 vBrume;\nuniform float uTBrume;\n'
          + 'float hB(vec3 p) { p = fract(p * 0.3183 + 0.1); p *= 17.0; return fract(p.x * p.y * p.z * (p.x + p.y + p.z)); }\n'
          + 'float bB(vec3 x) { vec3 i = floor(x), f = fract(x); f = f * f * (3.0 - 2.0 * f);\n'
          + '  return mix(mix(mix(hB(i), hB(i + vec3(1,0,0)), f.x), mix(hB(i + vec3(0,1,0)), hB(i + vec3(1,1,0)), f.x), f.y),\n'
          + '    mix(mix(hB(i + vec3(0,0,1)), hB(i + vec3(1,0,1)), f.x), mix(hB(i + vec3(0,1,1)), hB(i + vec3(1,1,1)), f.x), f.y), f.z); }')
          .replace('#include <opaque_fragment>', '{ float hautB = clamp((vBrume.y - (' + n(b.bas) + ')) / ' + n(b.haut - b.bas) + ', 0.0, 1.0);\n'
            + '  vec3 pB = vBrume * ' + n(b.echelle) + ' - vec3(0.0, uTBrume * 0.35, 0.0);\n'
            + '  float nB = bB(pB) * 0.6 + bB(pB * 2.1) * 0.4;\n'
            + '  float aB = smoothstep(0.0, 1.0, (1.0 - hautB) * 1.35 + (nB - 0.5) * 1.1 - 0.3) * ' + n(b.force) + ';\n'
            + '  float lB = 0.55 + 0.45 * clamp(dot(outgoingLight, vec3(0.6)) * 3.0, 0.0, 1.0);\n'
            + '  outgoingLight = mix(outgoingLight, vec3(' + b.couleur.map(n).join(', ') + ') * lB, aB); }\n#include <opaque_fragment>');
      };
      mt.customProgramCacheKey = () => cle + '|brume' + JSON.stringify(b);
      mt.brumePrete = true; mt.needsUpdate = true;
    }
  });
}
// Verre des Pokémon du Futur (Têtes-de-Fer...) : presque invisible de face, opaque au bord
// (« alpha_fresnel » [face, bord] des convertisseurs). Sans ça, il assombrissait les écrans.
function verreFresnel3D(v, gltf) {
  gltf.scene.traverse((o) => {
    if (!o.isMesh) return;
    for (const mt of Array.isArray(o.material) ? o.material : [o.material]) {
      const f = mt && mt.userData && mt.userData.interieur_visible && mt.userData.interieur_visible.alpha_fresnel;
      if (!f || mt.verrePret || !(f[0] < 0.6 && f[1] > f[0]) || !mt.transparent) continue;
      const avant = Object.prototype.hasOwnProperty.call(mt, 'onBeforeCompile') ? mt.onBeforeCompile : null;
      const cle = Object.prototype.hasOwnProperty.call(mt, 'customProgramCacheKey') ? mt.customProgramCacheKey() : '';
      const a0 = (+f[0]).toFixed(3), a1 = (+f[1]).toFixed(3);
      mt.onBeforeCompile = function (sh, r) {
        if (avant) avant.call(this, sh, r);
        sh.fragmentShader = sh.fragmentShader.replace('#include <opaque_fragment>',
          '{ float bordV = pow(1.0 - clamp(abs(dot(normalize(vNormal), normalize(vViewPosition))), 0.0, 1.0), 2.0);\n  diffuseColor.a *= mix(' + a0 + ', ' + a1 + ', bordV); }\n#include <opaque_fragment>');
      };
      mt.customProgramCacheKey = () => cle + '|verre' + a0 + a1;
      mt.verrePret = true; mt.needsUpdate = true;
    }
  });
}
// Terapagos (Violet) : la lueur bleue de la carapace Téracristal ne brille qu'au bord
// (« EnableFresnelEmission » du jeu), et la vitre posée dessus AJOUTE son reflet (alpha prémultiplié) :
// en transparence ordinaire, elle ternissait les symboles.
function carapace3D(v, gltf) {
  const T = v.THREE;
  gltf.scene.traverse((o) => {
    if (!o.isMesh) return;
    const vitre = /^pm1130_1[23]_00_glass_mesh/.test(o.name) || /^pm1130_1[23]_00_glass_mesh/.test((o.parent && o.parent.name) || '');
    if (vitre && o.material && !Array.isArray(o.material) && !o.material.vitreCarapace) {
      const base = o.material;
      if (!base.vitreClone) {
        const c = base.clone();
        c.blending = T.AdditiveBlending; c.transparent = true; c.depthWrite = false; c.vitreCarapace = true;
        base.vitreClone = c;
      }
      o.material = base.vitreClone;
    }
    for (const mt of Array.isArray(o.material) ? o.material : [o.material]) {
      const j = mt && mt.userData && mt.userData.parametres_jeu, op = j && j.options, f = j && j.valeurs;
      if (!op || op.EnableFresnelEmission !== 'True' || mt.lueurBord || !mt.emissiveMap) continue;
      const avant = Object.prototype.hasOwnProperty.call(mt, 'onBeforeCompile') ? mt.onBeforeCompile : null;
      const cle = Object.prototype.hasOwnProperty.call(mt, 'customProgramCacheKey') ? mt.customProgramCacheKey() : '';
      const n = (x) => Number(x || 0).toFixed(3);
      mt.onBeforeCompile = function (sh, r) {
        if (avant) avant.call(this, sh, r);
        sh.fragmentShader = sh.fragmentShader.replace('#include <emissivemap_fragment>',
          '#include <emissivemap_fragment>\n{ float bF = clamp(1.0 - abs(dot(normalize(vNormal), normalize(vViewPosition))) + ' + n(f.FresnelAngleBias)
          + ', 0.0, 1.0);\n  totalEmissiveRadiance *= mix(' + n(f.FresnelAlphaMin) + ', ' + n(f.FresnelAlphaMax) + ', pow(bF, ' + n(f.FresnelPower) + ')); }');
      };
      mt.customProgramCacheKey = () => cle + '|lueurBord';
      mt.lueurBord = true; mt.needsUpdate = true;
    }
  });
}
async function variante3D(v, gltf, nom) {
  const ext = gltf.parser.json.extensions && gltf.parser.json.extensions.KHR_materials_variants;
  const iv = ext ? ext.variants.findIndex((x) => x.name === nom) : -1;
  const attentes = [];
  gltf.scene.traverse((o) => {
    if (!o.isMesh) return;
    if (!o.userData.matOrigine) o.userData.matOrigine = o.material;
    const m = o.userData.gltfExtensions && o.userData.gltfExtensions.KHR_materials_variants;
    const lien = m && iv >= 0 ? m.mappings.find((x) => x.variants.includes(iv)) : null;
    if (!lien) { o.material = o.userData.matOrigine; return; }
    attentes.push(gltf.parser.getDependency('material', lien.material).then((mt) => { o.material = mt; }));
  });
  await Promise.all(attentes);
  await etoiles3D(v, gltf);
  await flammes3D(v, gltf); await shuriken3D(v, gltf);
  await ondulations3D(v, gltf);
  peau10G3D(v, gltf);
  eclairageSimple3D(v, gltf);
  tachesSpinda3D(v, gltf);
  await spheres3D(v, gltf);
  await fresnel3D(v, gltf);
  carapace3D(v, gltf);
  yeuxInsectes3D(v, gltf);
  coques3D(v, gltf);
  await gaz3D(v, gltf);
  await oeilProjete3D(v, gltf);
  await couches3D(v, gltf);
  laveSansCouture3D(v, gltf);
  await coulees3D(v, gltf);
  await bandes3D(v, gltf);
  defilements3D(v, gltf);
  verreFresnel3D(v, gltf);
  brume3D(v, gltf);
  lumierePaupieres3D(v, gltf);
  // Morceaux cachés et lueurs du jeu (extras des convertisseurs), comme la
  // page des photos : mélange additif pour les lueurs.
  gltf.scene.traverse((o) => {
    if (o.userData && o.userData.visible === false) o.visible = false;
    if (!o.isMesh) return;
    // Maillage animé : three.js calcule sa boîte englobante au repos et ne
    // dessine plus le morceau quand l'animation l'emmène hors de cette boîte
    // (canon de Méga-Zygarde dans rangeattack02_end). On le dessine toujours.
    if (o.isSkinnedMesh) o.frustumCulled = false;
    for (const mt of Array.isArray(o.material) ? o.material : [o.material]) {
      if (mt && mt.userData && mt.userData.melange === 'additif') {
        mt.blending = v.THREE.AdditiveBlending; mt.transparent = true; mt.depthWrite = false;
      }
      // Nuage de Cosmog (« interieur_visible ») : il n'écrit pas la
      // profondeur, et les éclats (étoiles placées dedans) sont dessinés
      // après lui, en additif, pour se voir à travers comme dans le jeu.
      if (mt && mt.userData && mt.userData.interieur_visible) {
        mt.depthWrite = !!mt.userData.coeur_cache; o.renderOrder = mt.userData.coeur_cache ? 0.5 : Math.max(o.renderOrder, 1);
      }
      if (mt && mt.userData && mt.userData.eclat) {
        mt.blending = v.THREE.AdditiveBlending; mt.transparent = true; mt.depthWrite = false;
        o.renderOrder = Math.max(o.renderOrder, 2);
        // morceau greffé dans un matériau opaque (étoiles de Cosmog sur le
        // modèle d'Épée) : visible à travers, comme dans le jeu
        if (mt.userData.voir_a_travers) mt.depthTest = false;
        // pas de découpe nette à 0,5 : elle ne laissait que le cœur des
        // étoiles à 4 branches (des losanges). En additif, l'alpha de la
        // texture dose déjà la lumière : les branches fines restent visibles.
        if (mt.alphaTest > 0.02) { mt.alphaTest = 0.02; mt.needsUpdate = true; }
      }
      if (mt && oeilPlein3D(mt)) mt.depthWrite = true;
    }
  });
}
// Yeux que le jeu déclare transparents alors que leur image est pleine (Terapagos, beaucoup de Pokémon de
// Violet) : sans profondeur écrite, l'œil d'en face se dessinait par-dessus l'œil visible sous certains angles.
function oeilPlein3D(mt) {
  if (!mt.transparent || mt.depthWrite || mt.opacity < 1 || mt.blending !== 1 || !/^([lr]_)?eye(_|$)/i.test(mt.name || '') || /calque/.test(mt.name)) return false;
  const u = mt.userData || {}, im = mt.map && mt.map.image;
  if (u.melange || u.eclat || u.interieur_visible || !im || !im.width) return false;
  const t = mt.map.userData;
  if (t.pleine === undefined) {
    try {
      const c = document.createElement('canvas'); c.width = c.height = 64;
      const x = c.getContext('2d', { willReadFrequently: true }); x.drawImage(im, 0, 0, 64, 64);
      const d = x.getImageData(0, 0, 64, 64).data; t.pleine = true;
      for (let i = 3; i < d.length; i += 4) if (d[i] < 235) { t.pleine = false; break; }
    } catch (e) { t.pleine = false; }
  }
  return t.pleine;
}
// Textures animées (consignes « expressions » des convertisseurs : yeux,
// bouche, motifs qui défilent comme le corps d'Éthernatos). Pour chaque
// matériau, un décalage de texture (du, dv) au fil du temps (t, en s),
// appliqué à texture.offset. Deux sources :
//  - l'animation jouée (ses « extras », suivent son temps) ;
//  - « textures_animees_permanentes » du fichier (chimères : animations de
//    texture du jeu du maillage, jouées en boucle en continu).
function pistesTextures3D(v, gltf, action) {
  const json = gltf.parser.json;
  const parNom = new Map();  // nom de matériau -> matériaux affichés
  gltf.scene.traverse((o) => {
    if (!o.isMesh) return;
    for (const mt of Array.isArray(o.material) ? o.material : [o.material]) {
      if (!mt) continue;
      // matériau chromatique « X_shiny » : mêmes consignes que « X »
      const nom = (mt.name || '').replace(/_shiny$/, '');
      if (!parNom.has(nom)) parNom.set(nom, new Set());
      parNom.get(nom).add(mt);
    }
  });
  // Nouvelle animation : les yeux et la bouche reviennent d'abord au repos.
  // Sans ça, une animation sans piste d'expression (celles de Z-A ou de
  // Violet dans une chimère) gardait la dernière case jouée (œil fermé...).
  if (v.texturesDecalees) for (const tex of v.texturesDecalees) { tex.offset.set(0, 0); tex.repeat.set(1, 1); }
  // lumière et mélange de couches : retour au repos aussi (3e œil de Solgaleo et Lunala éteint,
  // étoiles en points et non en traînées)
  for (const L of parNom.values()) for (const mt of L) {
    const e = mt.userData && mt.userData.emission_au_repos;
    if (e && mt.isMeshBasicMaterial) mt.color.setScalar(e.valeur);
    // éclat allumé par l'animation d'avant (attaques de Volcanion) : éteint, sinon il restait allumé pour de bon
    if (mt.lumiereRepos && !v.etat) mt.emissive.copy(mt.lumiereRepos);
    if (mt.melangeCalques) mt.melangeCalques.value = 1;
    if (mt.ajoutCouche) mt.ajoutCouche.value = 0;
    if (mt.bascule) mt.bascule.bascule.value = mt.bascule.eclat.value = 0;
    if (mt.eclairages) mt.eclairages.value.set(0, 0);
    if (mt.extinction) mt.extinction.value = 0;
    if (mt.paupieres) { mt.paupieres.haut.value.fromArray(mt.paupieres.repos[0]); mt.paupieres.bas.value.fromArray(mt.paupieres.repos[1]); }
    // calque qui n'apparaît que dans certaines animations (losanges et poitrail d'Yveltal)
    if (mt.userData && mt.userData.opacite_au_repos !== undefined) opaciteCalque3D(mt, mt.userData.opacite_au_repos);
  }
  const iAnim = gltf.animations.indexOf(action && action.getClip());
  const defAnim = iAnim >= 0 && json.animations ? json.animations[iAnim] : null;
  const regard = (defAnim && defAnim.extras && defAnim.extras.regard) || null;   // cases posées par regards.py
  // case d'yeux de l'attente du jeu du maillage (« visage_au_repos » : Mushana, yeux fermés)
  const reposBdsp = (((json.extras || {}).chimere || {}).maillage_et_textures || {}).jeu === 'bdsp';   // rangées comptées dans l'autre sens
  const miroirs = new Set();   // images lues en partie à gauche de 0, avec répétition miroir
  const imageDe = (mt) => mt && mt.map && (mt.map.source || mt.map.image);
  if (reposBdsp || /^BDSP_/.test((action && action.getClip().name) || '')) gltf.scene.traverse((o) => {
    const mt = o.isMesh && (Array.isArray(o.material) ? o.material.find((x) => x && x.map) : o.material);
    if (!mt || !mt.map || mt.map.wrapS !== v.THREE.MirroredRepeatWrapping) return;
    const g = o.geometry, u = g.attributes.uv, ix = g.index;
    if (g.userData.uMin === undefined) {
      let m = 9; if (u) for (let i = 0, n = ix ? ix.count : u.count; i < n; i++) m = Math.min(m, u.getX(ix ? ix.getX(i) : i));
      g.userData.uMin = m;
    }
    if (g.userData.uMin < -0.05) miroirs.add(imageDe(mt));
  });
  const enMiroirBDSP = (mats) => mats.some((mt) => miroirs.has(imageDe(mt)));
  for (const [nom, d] of Object.entries((json.extras && json.extras.visage_au_repos) || {})) {
    for (const mt of parNom.get(nom) || []) for (const cle of ['map', 'emissiveMap', 'alphaMap']) {
      const tex = mt[cle];
      if (!tex || tex.channel > 0) continue;
      if (!v.texturesDecalees) v.texturesDecalees = new Set();
      v.texturesDecalees.add(tex); tex.offset.set(reposBdsp && enMiroirBDSP([mt]) ? d[0] * 2 : d[0], reposBdsp ? -d[1] : d[1]);
    }
  }
  const pistes = [];
  const ajoute = (expr, mode) => {
    for (const [nom, p] of Object.entries(expr || {})) {
      // « Matériau#lumiere » : seule la couche de lumière glisse (boule de feu de Pyrobut Gigamax)
      const [nomM, lum] = nom.split('#');
      const mats = parNom.get(nomM);
      if (!mats || !p || !p.t || !p.t.length) continue;
      // l'animation jouée a sa propre piste pour ce matériau : elle remplace la boucle permanente
      if (mode === 'permanent' && enAction.has(nom)) continue;
      // piste « à cases » si presque toutes ses valeurs tombent sur la grille
      // (un motif qui défile, comme le corps d'Éthernatos, n'y tombe pas)
      const vals = [...(p.du || []), ...(p.dv || [])];
      const cases = vals.length > 0 && vals.filter(surGrille3D).length >= 0.8 * vals.length;
      // image répétée qui revient de 0,95 à 0 : le tour se termine à 1 ; sinon elle rembobinait à toute vitesse (étincelles de Pyrobut)
      const suite = (L, w) => {
        if (cases || !L || mode !== 'permanent' || ![...mats].every((mt) => mt.map && mt.map[w] === v.THREE.RepeatWrapping)) return L;
        let k = 0; return L.map((x, i) => { if (i && L[i - 1] - x > 0.75) k++; else if (i && x - L[i - 1] > 0.75) k--; return x + k; });
      };
      // bande de 8 images jouée image par image (étoiles de Lokhlass Gigamax) : on saute d'une case à
      // l'autre ; en glissant, on voyait deux demi-étoiles à chaque changement
      const huit = !cases && !p.su && vals.length > 2 && vals.every((x) => Math.abs(x * 8 - Math.round(x * 8)) < 1e-3)
        && (p.du || p.dv).filter((x, i, l) => i && x === l[i - 1]).length > 0.5 * p.t.length;
      // Perle Étincelante : sur une planche lue en miroir (œil ou demi-bouche de l'autre côté : u négatif), une
      // colonne vaut 1 et non 0,5 (Épée écrit bien 1). À 0,5, les deux yeux étaient dessinés à l'envers et la
      // bouche mélangeait deux cases (Hélédelle, Carapuce, Méditikka... environ 500 modèles).
      // et les rangées se comptent dans l'autre sens : « content » tombait sur la case rouge, jamais utilisée par le jeu
      const bdsp = mode === 'action' && cases && (regard && regard.materiaux.includes(nom) ? regard.cases === 'BDSP' : /^BDSP_/.test((action && action.getClip().name) || '')), sens = bdsp ? -1 : 1;
      const col = bdsp && enMiroirBDSP([...mats]) ? 2 : 1;
      pistes.push({ mats: [...mats], t: p.t, du: (huit ? p.du : suite(p.du, 'wrapS') || []).map((x) => x * col), dv: (huit ? p.dv : suite(p.dv, 'wrapT') || []).map((x) => x * sens), su: p.su, sv: p.sv, mode, huit, cases: cases && !p.su, couche: lum === 'lumiere' });
    }
  };
  v.clipEtat = (defAnim && defAnim.extras) || null;
  const enAction = new Set(Object.keys((defAnim && defAnim.extras && defAnim.extras.expressions) || {}));
  ajoute(defAnim && defAnim.extras && defAnim.extras.expressions, 'action');
  // « melange_calques » : 1 = la couche (étoiles en points), 0 = la base dessous (étoiles
  // filantes) ; attaques signatures de Solgaleo et Lunala
  for (const [nom, p] of Object.entries((defAnim && defAnim.extras && defAnim.extras.melange_calques) || {})) {
    const mats = [...(parNom.get(nom) || [])].filter((mt) => mt.melangeCalques);
    if (mats.length && p && p.t && p.v && p.v.length) pistes.push({ mats, t: p.t, v: p.v, mode: 'action', melange: true });
  }
  // couleur ajoutée au marbré d'Éthernatos Infinimax (couchesGlissantes3D)
  for (const [nom, p] of Object.entries((defAnim && defAnim.extras && defAnim.extras.ajouts) || {})) {
    const mats = [...(parNom.get(nom) || [])].filter((mt) => mt.ajoutCouche);
    if (mats.length && p && p.t && p.v && p.v.length) pistes.push({ mats, t: p.t, v: p.v, mode: 'action', ajout: true });
  }
  // couleurs animées des jeux 3DS (bascules3D)
  for (const quoi of ['bascule', 'eclat']) for (const [nom, p] of Object.entries((defAnim && defAnim.extras && defAnim.extras[quoi + 's']) || {})) {
    const mats = parNom.get(nom);
    if (mats && p && p.t && p.v && p.v.length) pistes.push({ mats: [...mats], t: p.t, v: p.v, mode: 'action', couleur3DS: quoi });
  }
  // lumières de Violet, Z-A et Arceus qui changent (eclairages3D) : v = part de chaque état
  for (const [nom, p] of Object.entries((defAnim && defAnim.extras && defAnim.extras.eclairages) || {})) {
    const mats = [...(parNom.get(nom) || []), ...(parNom.get(nom + '_interieur') || [])].filter((mt) => mt.eclairages);   // « _interieur » : face du dedans (collerettes de Têtes-de-Fer)
    if (mats.length && p && p.t && p.v && p.v.length) pistes.push({ mats, t: p.t, c: p.v[0].map((_, k) => p.v.map((x) => x[k])), mode: 'action', eclairage: true });
  }
  // gemme de Méga-Staross : 0 = lumière du repos, 1 = éteinte (K.O., étourdi)
  for (const [nom, p] of Object.entries((defAnim && defAnim.extras && defAnim.extras.extinction) || {})) {
    const mats = [...(parNom.get(nom) || [])].filter((mt) => mt.extinction);
    if (mats.length && p && p.t && p.v && p.v.length) pistes.push({ mats, t: p.t, v: p.v, mode: 'action', extinction: true });
  }
  // paupières qui se ferment (paupieres3D) : v = [haut u, haut v, bas u, bas v]
  for (const [nom, p] of Object.entries((defAnim && defAnim.extras && defAnim.extras.paupieres) || {})) {
    const mats = [...(parNom.get(nom) || [])].filter((mt) => mt.paupieres);
    if (mats.length && p && p.t && p.v && p.v.length) pistes.push({ mats, t: p.t, c: [0, 1, 2, 3].map((k) => p.v.map((x) => x[k])), mode: 'action', paupiere: true });
  }
  // Lumière des matériaux au fil de l'animation (« lumieres » : EmissionMaskVal
  // d'Épée). Xerneas : bois crème allumés en combat, éteints au repos.
  for (const [nom, p] of Object.entries((defAnim && defAnim.extras && defAnim.extras.lumieres) || {})) {
    const mats = parNom.get(nom);
    if (mats && p && p.t && p.v && p.v.length) pistes.push({ mats: [...mats], t: p.t, v: p.v, mode: 'action', lumiere: true });
  }
  // Opacité des calques au fil de l'animation (« opacites » : ConstantAlpha d'Épée)
  for (const [nom, p] of Object.entries((defAnim && defAnim.extras && defAnim.extras.opacites) || {})) {
    const mats = parNom.get(nom);
    if (mats && p && p.t && p.v && p.v.length) pistes.push({ mats: [...mats], t: p.t, v: p.v, mode: 'action', opacite: true });
  }
  ajoute(json.extras && json.extras.textures_animees_permanentes, 'permanent');
  // défilement permanent : il continue d'une animation à l'autre (le feu du ballon de Pyrobut sautait à chaque changement)
  v.textures = { pistes, action, temps: v.textures && v.textures.gltf === gltf ? v.textures.temps : 0, gltf };
  // planches d'yeux : cases ouvertes, mi-closes et fermées, dans le sens de la page (cligne3D)
  const cl = json.extras && json.extras.clignement, Y = [];
  for (const [nom, c] of Object.entries((cl && cl.yeux) || {})) {
    const mats = [...(parNom.get(nom) || [])], b = cl.cases === 'BDSP', k = b && enMiroirBDSP(mats) ? 2 : 1;
    const f = (d) => [d[0] * k, b ? -d[1] : d[1]];
    if (mats.length) Y.push({ mats, mi: f(c.mi), ferme: f(c.ferme), ouverts: c.ouverts.map(f) });
  }
  prepareClignement3D(v, gltf, json, action, Y, parNom);
  // Yeux qui brillent (Tortank Gigamax...) : le masque de lumière d'Épée est lu sur les coordonnées de la couleur. Il change
  // donc de case avec la paupière ; laissé en place, l'œil restait allumé par-dessus la paupière fermée.
  v.lumieresSuivies = [];
  const aLumiere = new Set(gltf.animations.flatMap((_, i) => Object.keys((((json.animations || [])[i] || {}).extras || {}).expressions || {})).filter((n) => n.endsWith('#lumiere')).map((n) => n.slice(0, -8)));
  for (const [nom, L] of parNom) for (const mt of L) {
    const u = mt.userData || {}, r = (u.parametres_jeu || {}).val || {}, e = mt.emissiveMap;
    if (/eye/i.test(nom) && !aLumiere.has(nom) && mt.map && e && e.channel > 0 && !(mt.map.channel > 0) && r.ColorUVScaleU && r.ColorUVScaleV
      && (u.textures_jeu || []).some((t) => t.role === 'EmissionMaskTex')) v.lumieresSuivies.push([e, mt.map, r.ColorUVScaleU, r.ColorUVScaleV]);
  }
}
// Clignement des yeux (« eye01 »). Comme « loop01 », le jeu le joue à part, par-dessus les autres animations et sans se
// caler sur elles, à intervalles irréguliers : aucune attente ne cligne d'elle-même. Vraies paupières (os de Z-A,
// Violet, Arceus) : leur mouvement s'ajoute à la pose. Planche d'yeux : mi-clos, fermé, mi-clos, puis l'œil d'avant.
// Seulement dans les animations calmes, et jamais quand l'animation ferme déjà les yeux elle-même.
const CLIGNE_CALME = /wait|idle|walk|run|turn|step|battle_|move[AC]|respond|combat_00|recre_00|paquet3_0[023]/i, CLIGNE_NON = /sleep|drowse|rest|stun|down|eye01|mouth01/i;
function prepareClignement3D(v, gltf, json, action, yeux, parNom) {
  finClignement3D(v);
  const clip = action && action.getClip();
  v.cligne = null;
  // Animation sans piste pour les paupières (battlewait01_loop de Méga-Dracaufeu Y) : elles gardaient la dernière pose
  // reçue, fermée si l'on avait changé d'animation pendant un clignement. On les remet à la pose du fichier.
  const yeux01 = gltf.animations.find((c) => /(^|_)eye01$/.test(c.name)), liens = gltf.parser.associations;
  if (clip && yeux01) {
    const PB = v.THREE.PropertyBinding, siennes = new Set(clip.tracks.map((t) => t.name)), cles = { position: 'translation', quaternion: 'rotation', scale: 'scale' };
    for (const tr of yeux01.tracks) {
      const p = PB.parseTrackName(tr.name);
      if (siennes.has(tr.name) || !/lid|eye/i.test(p.nodeName) || !cles[p.propertyName]) continue;
      const n = PB.findNode(gltf.scene, p.nodeName), l = n && liens && liens.get(n), d = l && l.nodes !== undefined && json.nodes[l.nodes];
      if (!d || d.matrix) continue;
      n[p.propertyName].fromArray(d[cles[p.propertyName]] || (p.propertyName === 'quaternion' ? [0, 0, 0, 1] : p.propertyName === 'scale' ? [1, 1, 1] : [0, 0, 0]));
    }
  }
  if (!clip || !CLIGNE_CALME.test(clip.name) || CLIGNE_NON.test(clip.name)) return;
  const pres = (a, b) => Math.abs(a[0] - b[0]) < 0.02 && Math.abs(a[1] - b[1]) < 0.02;
  // l'animation ferme déjà les yeux : elle a son propre clignement
  for (const p of v.textures.pistes) if (p.cases && p.mode === 'action') {
    const y = yeux.find((q) => q.mats.some((m) => p.mats.includes(m)));
    if (y && p.t.some((_, i) => pres([p.du[i] || 0, p.dv[i] || 0], y.ferme))) return;
  }
  const L = { yeux, os: [], uv: [], duree: 1 / 3, t: -1, attente: 0.8 + Math.random() * 3 };
  if (!yeux.length) {
    const pre = (/^([A-Z]+_(?:nage_|vol_|terre_|eau_)?)/.exec(clip.name) || ['', ''])[1];
    const L0 = gltf.animations.filter((c) => /(^|_)eye01$/.test(c.name));
    const ref = L0.find((c) => c.name.startsWith(pre)) || L0[0];
    if (!ref || ref.duration > 1.5) return;
    L.duree = ref.duration;
    const bouge = (tr, seuil) => { const n = tr.getValueSize(); for (let k = n; k < tr.values.length; k++) if (Math.abs(tr.values[k] - tr.values[k % n]) > seuil) return true; return false; };
    const PB = v.THREE.PropertyBinding, tours = new Map(clip.tracks.map((t) => [t.name, t]));
    let paup = 0, closes = 0;      // Berasca : paupières fermées dans presque toutes ses animations ; « eye01 » part des yeux ouverts et les lui ouvrait
    const angle = (a, i, b, j) => 2 * Math.acos(Math.min(1, Math.abs(a[i] * b[j] + a[i + 1] * b[j + 1] + a[i + 2] * b[j + 2] + a[i + 3] * b[j + 3])));
    for (const tr of ref.tracks) {
      const p = PB.parseTrackName(tr.name);
      if (!/lid|eye/i.test(p.nodeName) || !['position', 'quaternion', 'scale'].includes(p.propertyName) || !bouge(tr, 1e-3)) continue;
      const n = PB.findNode(gltf.scene, p.nodeName);
      if (!n) continue;
      const t2 = tours.get(tr.name);
      if (p.propertyName === 'quaternion' && t2 && bouge(t2, 0.04)) return;   // paupières déjà animées
      if (p.propertyName === 'quaternion' && t2) {
        let loin = 0, k = 0;
        for (let q = 4; q < tr.values.length; q += 4) { const d = angle(tr.values, q, tr.values, 0); if (d > loin) { loin = d; k = q; } }
        if (loin > 0.05) { paup++; if (angle(t2.values, 0, tr.values, k) < loin * 0.2) closes++; }
      }
      const i = tr.createInterpolant(new Float32Array(tr.getValueSize()));
      L.os.push({ n, quoi: p.propertyName, i, d0: n[p.propertyName].clone().fromArray(tr.values.slice(0, tr.getValueSize())), d: n[p.propertyName].clone(), avant: null, ecrit: null });
    }
    // yeux sans os : la paupière est une couche de la texture (paupieres3D)
    const def = (json.animations || [])[gltf.animations.indexOf(ref)];
    for (const [nom, p] of Object.entries((def && def.extras && def.extras.paupieres) || {})) {
      const mats = [...(parNom.get(nom) || [])].filter((m) => m.paupieres);
      if (mats.length && p.t && p.v && p.v.length && !v.textures.pistes.some((q) => q.paupiere)) L.uv.push({ mats, t: p.t, c: [0, 1, 2, 3].map((k) => p.v.map((x) => x[k])) });
    }
    if (!L.os.length && !L.uv.length) return;
    if (paup && closes * 2 > paup) return;      // yeux déjà fermés : rien à cligner
  }
  v.cligne = L;
}
// rend aux yeux leur état d'avant le clignement, sauf si l'animation y a écrit entre-temps
function finClignement3D(v) {
  const L = v.cligne;
  if (!L) return;
  for (const o of L.os) if (o.ecrit) { if (o.n[o.quoi].equals(o.ecrit)) o.n[o.quoi].copy(o.avant); o.ecrit = null; }
  for (const y of L.yeux) if (y.mis) { for (const [tex, d] of y.mis) if (tex.offset.x === y.pose[0] && tex.offset.y === y.pose[1]) tex.offset.set(d[0], d[1]); y.mis = null; }
  for (const y of L.uv) if (y.mis) { for (const mt of y.mats) { mt.paupieres.haut.value.fromArray(mt.paupieres.repos[0]); mt.paupieres.bas.value.fromArray(mt.paupieres.repos[1]); } y.mis = false; }
}
function cligne3D(v, dt) {
  const L = v.cligne;
  if (!L) return;
  finClignement3D(v);
  if (L.t < 0) { if ((L.attente -= dt) > 0) return; L.t = 0; } else L.t += dt;
  if (L.t >= L.duree) {                                      // une fois sur six, deux clignements de suite
    L.t = -1; L.attente = Math.random() < 0.12 ? 0.08 : 1.2 + Math.random() * 3.3; return;   // 1,6 s entre deux dans la vidéo du jeu
  }
  const x = L.t / L.duree, mi = (x > 0.15 && x < 0.3) || (x >= 0.65 && x < 0.8), ferme = x >= 0.3 && x < 0.65;
  if (mi || ferme) for (const y of L.yeux) {
    const pose = mi ? y.mi : y.ferme;
    for (const mt of y.mats) for (const cle of ['map', 'emissiveMap', 'alphaMap']) {
      const tex = mt[cle];
      if (!tex || tex.channel > 0 || (y.mis && y.mis.has(tex))) continue;
      if (!y.ouverts.some((o) => Math.abs(o[0] - tex.offset.x) < 0.02 && Math.abs(o[1] - tex.offset.y) < 0.02)) continue;   // œil fermé, joie... : on n'y touche pas
      if (!y.mis) y.mis = new Map();
      y.mis.set(tex, [tex.offset.x, tex.offset.y]); y.pose = pose; tex.offset.set(pose[0], pose[1]);
      if (!v.texturesDecalees) v.texturesDecalees = new Set();
      v.texturesDecalees.add(tex);
    }
  }
  for (const o of L.os) {
    const c = o.n[o.quoi]; o.avant = c.clone(); o.d.fromArray(o.i.evaluate(L.t));
    if (o.quoi === 'quaternion') c.multiply(o.d0.clone().invert().multiply(o.d));
    else if (o.quoi === 'position') c.add(o.d).sub(o.d0);
    else c.multiply(o.d).divide(o.d0);
    o.ecrit = c.clone();
  }
  for (const y of L.uv) { y.mis = true; for (const mt of y.mats) y.c.forEach((val, k) => { if (val[0] !== null) (k < 2 ? mt.paupieres.haut : mt.paupieres.bas).value.setComponent(k % 2 + 2, valeurPiste3D(y.t, val, L.t)); }); }
}
// Planche d'expressions (yeux, bouche) : on change de case d'un coup, sans
// glisser entre deux cases, et les valeurs de transition (Perle Étincelante
// les échantillonne : 0,3726 entre 0 et 0,5) sont sautées : on garde la
// dernière valeur « sur la grille » (multiple de 1/12 : cases de 1/2, 1/3,
// 1/4, 1/6 ; une grille au 1/24 prenait 0,3726 pour 3/8).
const surGrille3D = (x) => Math.abs(x * 12 - Math.round(x * 12)) < 0.024;
function valeurCase3D(t, val, x) {
  const n = Math.min(t.length, val.length);
  let r = n ? val[0] : 0;
  for (let i = 0; i < n && t[i] <= x + 1e-6; i++) if (surGrille3D(val[i])) r = val[i];
  return r;
}
function valeurPas3D(t, val, x) {
  let r = val.length ? val[0] : 0;
  for (let i = 0; i < Math.min(t.length, val.length) && t[i] <= x + 1e-6; i++) r = val[i];
  return r;
}
function valeurPiste3D(t, val, x) {
  if (!val.length) return 0;
  if (x <= t[0]) return val[0];
  const n = Math.min(t.length, val.length);
  if (x >= t[n - 1]) return val[n - 1];
  let a = 0, b = n - 1;
  while (b - a > 1) { const m = (a + b) >> 1; if (t[m] <= x) a = m; else b = m; }
  const k = (x - t[a]) / ((t[b] - t[a]) || 1);
  return val[a] + (val[b] - val[a]) * k;
}
// Opacité d'un calque (0 = invisible) ; la coque « pleine » (sans mélange) s'efface d'un bloc
function opaciteCalque3D(mt, a) {
  if (mt.opaciteBase === undefined) mt.opaciteBase = mt.opacity;
  a = Math.min(1, Math.max(0, a));
  mt.transparent = true; mt.opacity = mt.opaciteBase * a; mt.visible = a > 0.004;
}
// Mouvement permanent (« loop01 » : engrenages de Méga-Magearna, rubans de Suicune, portée de
// Lokhlass Gigamax, éclats de Méga-Steelix). Le jeu le joue sans arrêt, à sa propre vitesse, par-dessus
// l'animation en cours. Chaque animation dit quels os elle laisse libres (« mouvement_permanent »).
// une ou deux boucles du jeu en même temps (loop01 et loop02 d'Éthernatos Infinimax : 100 s et 6 s)
function mouvement3D(v, dt) {
  boucleMouvement3D(v, dt, 'mouvement', v.clipEtat && v.clipEtat.mouvement_permanent);
  if (v.mouvement2 || (v.clipEtat && v.clipEtat.mouvement_permanent_2)) boucleMouvement3D(v, dt, 'mouvement2', v.clipEtat && v.clipEtat.mouvement_permanent_2);
}
function boucleMouvement3D(v, dt, ou, e) {
  const g = v.gltf;
  if (!g || !g.animations || !v.mixer || !v.THREE) return;
  let L = v[ou];
  const racine = v.mixer.getRoot();
  if (!L || L.racine !== racine) L = v[ou] = { racine, t: 0, clips: new Map(), poids: new Map(), neuf: true };
  L.t += dt;
  if (!e || !e.os || !e.os.length) { L.poids.clear(); L.neuf = false; return; }
  const PB = v.THREE.PropertyBinding;
  let pistes = L.clips.get(e.boucle);
  if (!pistes) {
    const clip = g.animations.find((c) => c.name === e.boucle);
    pistes = [];
    for (const tr of (clip ? clip.tracks : [])) {
      const p = PB.parseTrackName(tr.name), n = PB.findNode(racine, p.nodeName);
      if (!n || !['position', 'quaternion', 'scale'].includes(p.propertyName)) continue;
      // seulement ce qui bouge : la boucle de Méga-Amphinobi garde aussi une taille figée à 0 (shuriken disparu)
      const pas = tr.getValueSize(); let bouge = false;
      for (let k = pas; k < tr.values.length && !bouge; k++) bouge = Math.abs(tr.values[k] - tr.values[k % pas]) > 1e-3;
      if (!bouge) continue;
      pistes.push({ n, nom: n.name, quoi: p.propertyName, duree: clip.duration, i: tr.createInterpolant(new Float32Array(tr.getValueSize())), tampon: n[p.propertyName].clone() });
    }
    L.clips.set(e.boucle, pistes);
  }
  if (L.liste !== e.os) { L.liste = e.os; L.libres = new Set(e.os.map((x) => PB.sanitizeNodeName(x))); }
  for (const nom of L.poids.keys()) if (!L.libres.has(nom)) L.poids.delete(nom);
  const vus = new Set();
  for (const p of pistes) {
    if (!L.libres.has(p.nom)) continue;
    let w = L.poids.get(p.nom);
    if (w === undefined) w = L.neuf ? 1 : 0;
    if (!vus.has(p.nom)) { vus.add(p.nom); w = Math.min(1, w + dt / 0.35); L.poids.set(p.nom, w); }  // raccord en douceur
    p.tampon.fromArray(p.i.evaluate(L.t % p.duree));
    const cible = p.n[p.quoi];
    if (w >= 1) cible.copy(p.tampon); else if (p.quoi === 'quaternion') cible.slerp(p.tampon, w); else cible.lerp(p.tampon, w);
  }
  L.neuf = false;
}
function textures3D(v, dt) {
  if (!v.fige) mouvement3D(v, dt);
  pistesVivantes3D(v, dt);
  if (!v.fige) cligne3D(v, dt);
  for (const [e, c, su, sv] of v.lumieresSuivies || []) e.offset.set(c.offset.x / su, c.offset.y / sv);
  majLumierePaupieres3D(v);
}
function pistesVivantes3D(v, dt) {
  const tx = v.textures;
  if (!tx || !tx.pistes.length) return;
  tx.temps += dt;
  for (const p of tx.pistes) {
    const fin = p.t[p.t.length - 1] || 1;
    const x = p.mode === 'action' && tx.action ? tx.action.time : tx.temps % fin;
    if (p.lumiere) {
      const l = Math.max(0, valeurPiste3D(p.t, p.v, x));
      for (const mt of p.mats) {
        if (mt.emissive && !mt.lumiereRepos) mt.lumiereRepos = mt.emissive.clone();
        // perles de Méga-Pharamp : allumées seulement pendant les attaques et les rugissements
        const cl = mt.userData.lumiere_couleur;
        if (cl && mt.emissive) { mt.emissive.setRGB(cl[0] * l, cl[1] * l, cl[2] * l); continue; }
        if (mt.emissiveMap && mt.emissive) mt.emissive.setScalar(v.etat && !passageEtat3D(v) && (mt.userData.emission_au_repos || {}).valeur === 0 ? (v.etat === 'dechaine' ? 1 : 0) : l);
        else if (mt.isMeshBasicMaterial && mt.userData.emission_au_repos) mt.color.setScalar(l);
      }
      continue;
    }
    if (p.opacite) {
      const muet = v.etat === 'calme' && !passageEtat3D(v);  // taches du dos de Xerneas : déchaîné seulement
      for (const mt of p.mats) opaciteCalque3D(mt, muet ? 0 : valeurPiste3D(p.t, p.v, x));
      continue;
    }
    if (p.paupiere) {
      for (const mt of p.mats) p.c.forEach((val, k) => {
        if (val[0] !== null) (k < 2 ? mt.paupieres.haut : mt.paupieres.bas).value.setComponent(k % 2 + 2, valeurPiste3D(p.t, val, x));
      });
      continue;
    }
    if (p.extinction) {
      for (const mt of p.mats) mt.extinction.value = valeurPiste3D(p.t, p.v, x);
      continue;
    }
    if (p.eclairage) {
      for (const mt of p.mats) p.c.forEach((val, k) => mt.eclairages.value.setComponent(k, valeurPiste3D(p.t, val, x)));
      continue;
    }
    if (p.couleur3DS) {
      for (const mt of p.mats) if (mt.bascule) mt.bascule[p.couleur3DS].value = valeurPiste3D(p.t, p.v, x);
      continue;
    }
    if (p.ajout) {
      for (const mt of p.mats) mt.ajoutCouche.value = valeurPiste3D(p.t, p.v, x);
      continue;
    }
    if (p.melange) {
      for (const mt of p.mats) mt.melangeCalques.value = valeurPiste3D(p.t, p.v, x);
      continue;
    }
    const du = p.huit ? valeurPas3D(p.t, p.du, x) : p.cases ? valeurCase3D(p.t, p.du, x) : valeurPiste3D(p.t, p.du, x);
    const dv = p.huit ? valeurPas3D(p.t, p.dv, x) : p.cases ? valeurCase3D(p.t, p.dv, x) : valeurPiste3D(p.t, p.dv, x);
    for (const mt of p.mats) {
      for (const cle of ['map', 'emissiveMap', 'alphaMap']) {
        const tex = mt[cle];
        if (!tex) continue;
        // texture sur les 2e coordonnées (couche lumineuse posée sur l'UV
        // brut : visage de Pyrobut Gigamax) : elle reste en place, seules
        // les flammes de la base défilent
        if (p.couche ? cle !== 'emissiveMap' : tex.channel > 0) continue;
        // le motif doit se répéter pour défiler sans laisser de vide ; une
        // répétition MIROIR du jeu est gardée : demi-bouche / demi-œil dont
        // l'autre moitié est la même case retournée (Rondoudou...). La forcer
        // en répétition simple montrait une autre case, souvent la rouge.
        const T_ = v.THREE;
        if (tex.wrapS === T_.ClampToEdgeWrapping || tex.wrapT === T_.ClampToEdgeWrapping) {
          if (tex.wrapS === T_.ClampToEdgeWrapping) tex.wrapS = T_.RepeatWrapping;
          if (tex.wrapT === T_.ClampToEdgeWrapping) tex.wrapT = T_.RepeatWrapping;
          tex.needsUpdate = true;
        }
        if (!v.texturesDecalees) v.texturesDecalees = new Set();
        v.texturesDecalees.add(tex);
        tex.offset.set(du, dv);
        if (p.su) tex.repeat.set(valeurPiste3D(p.t, p.su, x), valeurPiste3D(p.t, p.sv, x));
      }
    }
  }
}
// Flammes d'Épée animées (Sulfura, Ponyta, Galopa, Dracaufeu...). Le jeu calcule la flamme
// à chaque image (PokeFireCoreShader) : valeur = (bruit0 + bruit1) x (1 - dégradé) + dégradé,
// qui fait passer la couleur de BaseColor0 à LayerColor0 ; les deux bruits (Blend0Tex,
// Blend1Tex) glissent de la racine vers le bout, à des vitesses différentes. Ils se raccordent
// haut/bas : la boucle est sans fin et sans saut. Le convertisseur cuisait une image figée ;
// tout ce qu'il faut est déjà dans le .glb (textures, échelles, couleurs). Les mèches (flamme
// vue à travers le masque) gardent leur forme et lisent la place de la flamme en TEXCOORD_2
// (v35 du convertisseur ; sans elle, l'ancienne couleur figée reste).
// Défilements : ceux du jeu (« feu.vit » et « meches.vit », Épée v36, Diamant/Perle b14), propres à
// chaque flamme, avec leur sens (Sulfura de Galar : inverse des autres) : [u, v, durée]. Durée 0 =
// continu, en tours par seconde ; sinon planche d'images, un pas toutes les « durée » secondes
// (ailes de Sulfura : 8 silhouettes qui alternent). Le masque a deux images : Mask0 (silhouette)
// et Mask1, ajoutée (étincelles qui se détachent) ou multipliée (bord découpé) selon « calcul ».
// Vitesses ci-dessous : seulement pour un ancien fichier sans ces données.
const FLAMME_VITESSE = [0.55, 0.3];  // défilement des deux bruits (tours de texture par seconde)
const FLAMME_SENS = 1;               // 1 : de la racine vers le bout ; -1 pour l'autre sens
const FLAMME_SEUIL = 0.15;           // flamme seule : en dessous, découpée (mèches du jeu)
const FEU_MASQUES = new WeakMap();   // masque animé de chaque mèche de flamme : la peau du Dynamax le suit (cbtAuraDynamax)
async function flammes3D(v, gltf) {
  if (!v.tempsEtoiles) v.tempsEtoiles = { value: 0 };
  const json = gltf.parser.json, parNom = new Map((json.materials || []).map((m) => [m.name, m]));
  const mailles = [];
  gltf.scene.traverse((o) => { if (o.isMesh) mailles.push(o); });
  for (const o of mailles) {
    for (const mt of Array.isArray(o.material) ? o.material : [o.material]) {
      const ud = mt && mt.userData;
      if (!ud || ud.flammePrete || !ud.flamme) continue;
      const meches = !!ud.meches;
      if (meches && !o.geometry.attributes.uv2) continue;            // ancien fichier : couleur figée
      const src = meches ? parNom.get(ud.meches.flamme) : { extras: ud };
      const ex = src && src.extras, cartes = (ex && ex.textures_jeu) || [];
      const carte = (role) => cartes.find((c) => c.role === role && c.jeuTexture);
      const cL = carte('LerpTex'), c0 = carte('Blend0Tex'), c1 = carte('Blend1Tex');
      const pj = (ex && ex.parametres_jeu) || {}, val = pj.val || {}, col = pj.col || {};
      // réglages communs écrits par le convertisseur (Épée v35, Diamant/Perle b13) : prioritaires
      const F = ud.feu || (ex && ex.feu) || null;
      if (!cL || !c0 || !c1 || /^dummy/i.test(c0.nom || '') || /^dummy/i.test(c1.nom || '')) continue;
      let tL, t0, t1;
      try {
        [tL, t0, t1] = await Promise.all([cL, c0, c1].map((c) => gltf.parser.getDependency('texture', c.jeuTexture.index)));
      } catch (err) { continue; }
      const T = v.THREE;
      for (const t of [t0, t1]) { t.wrapS = t.wrapT = T.RepeatWrapping; t.needsUpdate = true; }
      const vec = (a, d) => (Array.isArray(a) ? `vec3(${a.slice(0, 3).map((x) => (+x).toFixed(4)).join(',')})` : d);
      const e = (k, d) => (+(val[k] ?? d) || d).toFixed(4);
      const v2 = (a) => `vec2(${(+a[0]).toFixed(4)}, ${(+a[1]).toFixed(4)})`;
      const ech0 = F && F.e0 ? v2(F.e0) : `vec2(${e('Blend0UVScaleU', 1)}, ${e('Blend0UVScaleV', 1)})`;
      const ech1 = F && F.e1 ? v2(F.e1) : `vec2(${e('Blend1UVScaleU', 1)}, ${e('Blend1UVScaleV', 1)})`;
      const coulA = vec(F ? F.c0 : col.BaseColor0, 'vec3(1.0,0.2,0.0)'), coulB = vec(F ? F.c1 : col.LayerColor0, 'vec3(1.0,0.8,0.0)');
      // décalage d'une texture au temps présent : le jeu lit « uv - décalage » (V vers le haut,
      // donc + dans l'image) ; fract : les textures se répètent, la précision reste bonne
      const decale = (d) => {
        if (!d || (!d[0] && !d[1])) return 'vec2(0.0)';
        const pas = `vec2(${(-d[0]).toFixed(5)}, ${(+d[1]).toFixed(5)})`;
        return d[2] > 0 ? `fract(${pas} * floor(uTempsFeu / ${(+d[2]).toFixed(5)} + 0.001))` : `fract(${pas} * uTempsFeu)`;
      };
      const vit = F && F.vit, sansVit = (i) => [0, FLAMME_SENS * FLAMME_VITESSE[i], 0];
      const dec0 = decale(vit ? vit.Blend0 : sansVit(0)), dec1 = decale(vit ? vit.Blend1 : sansVit(1));
      // les deux masques des mèches
      const M = meches && ud.meches.calcul !== undefined ? ud.meches : null;
      let tM0 = null, tM1 = null;
      if (M) {
        const mq = parNom.get(M.masque), cm = (mq && mq.extras && mq.extras.textures_jeu) || [];
        const lisM = async (role) => {
          const c = cm.find((x) => x.role === role && x.jeuTexture && !/^dummy/i.test(x.nom || ''));
          try { return c ? await gltf.parser.getDependency('texture', c.jeuTexture.index) : null; } catch (err) { return null; }
        };
        tM0 = await lisM('Mask0Texture'); tM1 = await lisM('Mask1Texture');
      }
      const attM1 = o.geometry.attributes.uv3 ? 'uv3' : 'uv1';
      const mv = (M && M.vit) || {};
      if (tM0) FEU_MASQUES.set(mt, { t0: tM0, t1: tM1, temps: v.tempsEtoiles, uv: attM1, d0: decale(mv.Mask0), d1: decale(mv.Mask1), produit: M.calcul === 1 });
      // Fantominus, Smogo, Smogogo : l'image fait le tour de la boule de gaz et se resserrait en un point aux deux
      // bouts. On la pose par trois côtés (face, profil, dessus), fondus entre eux : plus de point ni de couture.
      const boule = !meches && /^pm0(092|109|110)_00.*SmokeCore/.test(pj.unity || '');
      let centre = null;
      if (boule) { o.geometry.computeBoundingBox(); centre = o.geometry.boundingBox.getCenter(new T.Vector3()); }
      const lisFeu = (n, ech, dec) => (!boule ? `texture2D(uFeu${n}, vUvFeu * ${ech} + ${dec}).r`
        : `(texture2D(uFeu${n}, vec2(d.x, -d.y) * ${ech} * tour + ${dec}).r * p.z + texture2D(uFeu${n}, vec2(d.z, -d.y) * ${ech} * tour + ${dec} + 0.37).r * p.x`
          + ` + texture2D(uFeu${n}, vec2(d.x, d.z) * ${ech} * tour + ${dec} + 0.71).r * p.y)`);
      mt.onBeforeCompile = (sh) => {
        if (boule) sh.uniforms.uCentreFeu = { value: centre };
        Object.assign(sh.uniforms, { uFeuL: { value: tL }, uFeu0: { value: t0 }, uFeu1: { value: t1 }, uTempsFeu: v.tempsEtoiles });
        if (tM0) Object.assign(sh.uniforms, { uMasque0: { value: tM0 }, uMasque1: { value: tM1 || tM0 } });
        sh.vertexShader = sh.vertexShader
          .replace('#include <common>', '#include <common>\n#ifndef USE_UV2\nattribute vec2 uv2;\n#endif\nvarying vec2 vUvFeu;' +
            (tM0 ? '\n#ifndef USE_UV1\nattribute vec2 uv1;\n#endif\n#ifndef USE_UV3\nattribute vec2 uv3;\n#endif\nvarying vec2 vUvM0, vUvM1;' : ''))
          .replace('#include <common>', '#include <common>' + (boule ? '\nuniform vec3 uCentreFeu; varying vec3 vDirFeu;' : ''))
          .replace('#include <uv_vertex>', `#include <uv_vertex>\n${boule ? 'vDirFeu = position - uCentreFeu;' : ''}vUvFeu = ${meches ? 'uv2' : 'uv'};` + (tM0 ? `\nvUvM0 = uv1; vUvM1 = ${attM1};` : ''));
        sh.fragmentShader = sh.fragmentShader
          .replace('#include <common>', '#include <common>\nuniform sampler2D uFeuL, uFeu0, uFeu1; uniform float uTempsFeu; varying vec2 vUvFeu;' + (boule ? ' varying vec3 vDirFeu;' : '') +
            (tM0 ? '\nuniform sampler2D uMasque0, uMasque1; varying vec2 vUvM0, vUvM1;' : ''))
          .replace('#include <color_fragment>', '#include <color_fragment>\n{\n' +
            (boule ? '  vec3 d = normalize(vDirFeu), p = pow(abs(d), vec3(4.0)); p /= p.x + p.y + p.z; const vec2 tour = vec2(0.159, 0.318);\n' : '') +
            '  float L = texture2D(uFeuL, vUvFeu).r;\n' +
            `  float b0 = ${lisFeu(0, ech0, dec0)};\n` +
            `  float b1 = ${lisFeu(1, ech1, dec1)};\n` +
            '  float vf = clamp((b0 + b1) * (1.0 - L) + L, 0.0, 1.0);\n' +
            `  diffuseColor.rgb = mix(${coulA}, ${coulB}, vf);\n` +
            (tM0 ? `  float m0 = texture2D(uMasque0, vUvM0 + ${decale(mv.Mask0)}).r;\n` +
              (tM1 ? `  float m1 = texture2D(uMasque1, vUvM1 + ${decale(mv.Mask1)}).r;\n  diffuseColor.a = ${M.calcul === 1 ? 'm0 * m1' : 'max(m0, m1)'};\n`
                : '  diffuseColor.a = m0;\n') : '') +
            (meches ? '' : `  diffuseColor.a = step(${FLAMME_SEUIL.toFixed(3)}, vf);\n`) + '}');
        if (boule) sh.fragmentShader = sh.fragmentShader.replace('#include <emissivemap_fragment>', 'totalEmissiveRadiance = diffuseColor.rgb;');   // la lumière venait d'une image figée
        // fumée de Chartor : couleur du jeu telle quelle (éclairée en plus de sa lumière, elle devenait blanche)
        if (/^pm0324/.test(pj.unity || '')) sh.fragmentShader = sh.fragmentShader.replace('#include <emissivemap_fragment>', 'totalEmissiveRadiance = diffuseColor.rgb; diffuseColor.rgb = vec3(0.0);');
      };
      mt.customProgramCacheKey = () => 'flamme' + (meches ? 'M' : '') + mt.uuid;
      if (!meches) { mt.alphaTest = 0.5; mt.transparent = false; }
      mt.vertexColors = false;
      ud.flammePrete = true;
      mt.needsUpdate = true;
    }
  }
}
// Shuriken d'eau d'Amphinobi Sacha (Ultra-Lune, « gekkougasatoshi ») : le jeu mélange une eau rayée qui
// défile, un bleu uni (masque en escalier) et une image de reflet lue selon l'angle de vue. Le fichier ne
// montrait que l'image figée : bleu uni et terne.
async function shuriken3D(v, gltf) {
  if (!v.tempsEtoiles) v.tempsEtoiles = { value: 0 };
  const mats = new Set();
  gltf.scene.traverse((o) => { if (o.isMesh) for (const mt of Array.isArray(o.material) ? o.material : [o.material]) if (mt) mats.add(mt); });
  for (const mt of mats) {
    const ud = mt.userData || {};
    if (ud.shurikenPret || (ud.parametres_jeu || {}).shader !== 'PDC_pm_gekkougasatoshiALW') continue;
    const un = (n) => (ud.textures_jeu || []).find((x) => x.role === 'Unite' + n && x.jeuTexture);
    if (!un(0) || !un(1) || !un(2)) continue;
    let t;
    try { t = await Promise.all([0, 1, 2].map((n) => gltf.parser.getDependency('texture', un(n).jeuTexture.index))); } catch (err) { continue; }
    mt.onBeforeCompile = (sh) => {
      Object.assign(sh.uniforms, { uEau: { value: t[0] }, uEauReflet: { value: t[1] }, uEauMasque: { value: t[2] }, uTempsEau: v.tempsEtoiles });
      sh.vertexShader = sh.vertexShader.replace('#include <common>', '#include <common>\nvarying vec2 vUvEau;')
        .replace('#include <uv_vertex>', '#include <uv_vertex>\nvUvEau = uv;');
      sh.fragmentShader = sh.fragmentShader
        .replace('#include <common>', '#include <common>\nuniform sampler2D uEau, uEauReflet, uEauMasque; uniform float uTempsEau; varying vec2 vUvEau;')
        .replace('#include <emissivemap_fragment>', `{
vec3 nE = normalize(normal);
vec3 eau = pow(texture2D(uEau, vUvEau * vec2(4.0, 2.0) + vec2(0.0, fract(uTempsEau * 0.5))).rgb, vec3(1.0));
vec3 c = mix(vec3(0.0704, 0.4179, 0.6867), eau, 0.6 + 0.4 * texture2D(uEauMasque, vUvEau * 2.0).a);
vec3 r = texture2D(uEauReflet, vec2(nE.x * 0.5 + 0.5, 0.5 - nE.y * 0.5)).rgb;
float bord = pow(1.0 - abs(nE.z), 2.0);
totalEmissiveRadiance = c * (vec3(0.65, 0.86, 0.84) + bord) * (0.75 + r) + vec3(0.74, 0.93, 0.49) * bord * 0.25;
diffuseColor.rgb = vec3(0.0);
}`);
    };
    mt.customProgramCacheKey = () => 'shuriken' + mt.uuid;
    ud.shurikenPret = true;
    mt.needsUpdate = true;
  }
}
// Yeux de Ninjask et de Vibraninf (Épée) : un verre coloré par-dessus la pupille. Dessiné en additif, il
// donnait un œil blanc ou délavé. Comme sur HOME : verre teinté, puis la pupille et son éclat par-dessus.
function yeuxInsectes3D(v, gltf) {
  const T = v.THREE;
  gltf.scene.traverse((o) => {
    const mt = o.isMesh && !Array.isArray(o.material) && o.material, ud = (mt && mt.userData) || {};
    const c = ud.textures_jeu && ud.textures_jeu[0], n = mt && (mt.name || '').replace(/_shiny$/, '');
    const de = c && (/^pm0(291|329)_/.exec(c.nom || '') || [])[1];
    if (!de || !/^(Bug0[012]|BodyA|BodyAVibraba|BodyBBug)$/.test(n)) return;
    if (n === 'Bug00' || n === 'BodyAVibraba') {
      o.renderOrder = 5;
      if (ud.verreOeil) return;
      ud.verreOeil = true; delete ud.melange; delete ud.coque;
      Object.assign(mt, { transparent: true, blending: T.NormalBlending, depthWrite: false, opacity: 0.88 });
      if (mt.color) { mt.color.setScalar(1); mt.emissiveMap = mt.map; mt.emissive.setRGB(...(de === '291' ? [0.9, 0.22, 0.45] : [0.2, 0.85, 0.05])); }
      mt.needsUpdate = true;
    } else if (n !== 'Bug02') { delete ud.coque; mt.transparent = true; o.renderOrder = 6; if (n === 'Bug01' && mt.emissive) { mt.emissiveMap = mt.map; mt.emissive.setRGB(0.5, 0.3, 0.35); } }
  });
}
// Lave animée de Limagma et de Volcaropod : le jeu la plaque sur les coordonnées du corps, dont les coutures (milieu
// du pied, cou, tête) coupaient le motif, écrasé en un point au sommet du crâne et sous le pied. Ici, le même motif,
// qui défile à la même vitesse, est projeté dans l'espace selon les trois axes du corps au repos : aucune couture.
// Ici la hauteur compte vers le haut, dans l'image vers le bas : décalage vertical retourné, la lave monte comme dans le jeu.
function laveSansCouture3D(v, gltf) {
  const mats = new Set();
  gltf.scene.traverse((o) => { if (o.isMesh) for (const mt of Array.isArray(o.material) ? o.material : [o.material]) if (mt) mats.add(mt); });
  for (const mt of mats) {
    const ud = mt.userData || {}, n = /^pm02(18_00_00-BodyInc|19_00_00-BodyAInc)$/.exec((ud.parametres_jeu || {}).unity || '');
    if (!n || ud.lavePrete || !mt.map) continue;
    const avant = Object.prototype.hasOwnProperty.call(mt, 'onBeforeCompile') ? mt.onBeforeCompile : null;
    const cle = Object.prototype.hasOwnProperty.call(mt, 'customProgramCacheKey') ? mt.customProgramCacheKey() : '';
    const ech = n[1].startsWith('18') ? '0.90' : '0.78';   // même finesse de motif que dans le jeu
    mt.onBeforeCompile = function (sh, r) {
      if (avant) avant.call(this, sh, r);
      sh.vertexShader = sh.vertexShader.replace('#include <common>', '#include <common>\nvarying vec3 vPosLave, vNorLave; varying vec2 vDecLave;')
        .replace('#include <begin_vertex>', '#include <begin_vertex>\nvPosLave = position; vNorLave = normal; vDecLave = mapTransform[2].xy * vec2(1.0, -1.0);');
      sh.fragmentShader = sh.fragmentShader.replace('#include <common>', `#include <common>
varying vec3 vPosLave, vNorLave; varying vec2 vDecLave;
vec4 lave3(sampler2D t) {
vec3 p = vPosLave * ${ech}, w = pow(abs(normalize(vNorLave)), vec3(4.0)); w /= w.x + w.y + w.z;
return texture2D(t, p.zy + vDecLave) * w.x + texture2D(t, p.xz + vDecLave) * w.y + texture2D(t, p.xy + vDecLave) * w.z;
}`).replace('#include <map_fragment>', 'diffuseColor *= lave3(map);').replace('texture2D(map, vMapUv)', 'lave3(map)')
        .replace('#include <emissivemap_fragment>', 'totalEmissiveRadiance *= lave3(emissiveMap).rgb;');
    };
    mt.customProgramCacheKey = () => cle + '|lave' + ech;
    ud.lavePrete = true; mt.needsUpdate = true;
  }
}
// Taches de Spinda : les 4 octets de sa VIP (constante de chiffrement) placent ses 4 taches : oreille gauche, oreille
// droite, visage gauche, visage droit (à l'écran), du plus petit octet au plus grand. Positions : table du jeu, dans
// le .glb (« taches_spinda », Perle Étincelante). Lecture normale (Violet, HOME...) ; Diamant/Perle lisent les octets à
// l'envers (bug connu du jeu) : même Spinda, autres taches.
const SPINDA_VIP = 0x6A475844;
let spindaVip = SPINDA_VIP;
// Chaque tache est un vrai rond posé sur la peau au repos, autour du point donné par la table : dessinée avec les
// coordonnées de texture, elle était coupée net par les coutures des oreilles. Les spirales passent par-dessus.
function tachesSpinda3D(v, gltf) {
  const d = (gltf.parser.json.extras || {}).taches_spinda, T = v.THREE;
  if (!d) return;
  gltf.scene.traverse((o) => {
    const mt = o.isMesh && !Array.isArray(o.material) && o.material, n = (mt && mt.name || '').replace(/_shiny$/, '');
    if (n === 'Line' || n === 'Mouth') { o.renderOrder = 6; mt.depthWrite = false; mt.polygonOffset = true; mt.polygonOffsetFactor = -4; mt.polygonOffsetUnits = -4; return; }
    const m = /^([ABCD])Patch$/.exec(n);
    if (!m || !mt.map) return;
    o.renderOrder = 5; mt.depthWrite = false;
    const octet = ((v.vipSpinda ?? spindaVip) >>> (8 * 'ABCD'.indexOf(m[1]))) & 255, p = d.positions[m[1] + 'Patch'];
    // centre de la tache dans les coordonnées du fichier (échelle comprise, origine en haut)
    const cu = d.echelle * p[octet * 2] + 0.5, cv = 0.5 - d.echelle * p[octet * 2 + 1];
    const g = o.geometry, P = g.attributes.position, N = g.attributes.normal, U = g.attributes.uv, I = g.index;
    let mieux = null;
    for (let k = 0; k < I.count; k += 3) {
      const a = I.getX(k), b = I.getX(k + 1), c = I.getX(k + 2);
      const ax = U.getX(a), ay = U.getY(a), e1x = U.getX(b) - ax, e1y = U.getY(b) - ay, e2x = U.getX(c) - ax, e2y = U.getY(c) - ay;
      const det = e1x * e2y - e2x * e1y;
      if (Math.abs(det) < 1e-9) continue;
      const s = ((cu - ax) * e2y - e2x * (cv - ay)) / det, t = (e1x * (cv - ay) - (cu - ax) * e1y) / det;
      const hors = Math.max(0, -s, -t, s + t - 1) * Math.sqrt(Math.abs(det));   // écart au triangle, en coordonnées de texture
      if (!mieux || hors < mieux.hors) mieux = { hors, a, b, c, s, t, det };
      if (hors === 0) break;
    }
    if (!mieux) return;
    const pt = (A, i) => new T.Vector3().fromBufferAttribute(A, i);
    const pa = pt(P, mieux.a), v1 = pt(P, mieux.b).sub(pa), v2 = pt(P, mieux.c).sub(pa);
    const centre = pa.clone().addScaledVector(v1, mieux.s).addScaledVector(v2, mieux.t);
    const normale = pt(N, mieux.a).add(pt(N, mieux.b)).add(pt(N, mieux.c)).normalize();
    const tache = mt.userData.tache || (mt.userData.tache = { c: { value: new T.Vector3() }, n: { value: new T.Vector3() }, r: { value: 1 } });
    tache.c.value.copy(centre); tache.n.value.copy(normale); tache.r.value = /[AB]/.test(m[1]) ? 0.105 : 0.115;
    if (mt.userData.tachePrete) return;
    mt.userData.tachePrete = true; mt.transparent = true; mt.alphaTest = 0;
    mt.onBeforeCompile = (sh) => {
      Object.assign(sh.uniforms, { uTacheC: tache.c, uTacheN: tache.n, uTacheR: tache.r });
      sh.vertexShader = sh.vertexShader.replace('#include <common>', '#include <common>\nvarying vec3 vPosT, vNorT;')
        .replace('#include <begin_vertex>', '#include <begin_vertex>\nvPosT = position; vNorT = normal;');
      sh.fragmentShader = sh.fragmentShader.replace('#include <common>', '#include <common>\nvarying vec3 vPosT, vNorT; uniform vec3 uTacheC, uTacheN; uniform float uTacheR;')
        .replace('#include <map_fragment>', `diffuseColor *= vec4(texture2D(map, vec2(0.5)).rgb, 1.0);
diffuseColor.a = (1.0 - smoothstep(0.96, 1.02, distance(vPosT, uTacheC) / uTacheR)) * step(-0.1, dot(normalize(vNorT), uTacheN));
if (diffuseColor.a < 0.01) discard;`);
    };
    mt.customProgramCacheKey = () => 'tacheSpinda';
    mt.needsUpdate = true;
  });
}
// Gaz et fumées d'Épée et de Diamant/Perle (Fantominus, Smogogo, Chartor...). Le jeu dessine une
// grande coque de gaz (SmokeCore), mais ne la montre qu'à travers un masque (SmokeMask) : un
// volume autour du corps, plus des bouffées toujours tournées vers la caméra, qui changent
// d'image 15 fois par seconde (planche de 8) : c'est ce qui déchire le bord du nuage. On fait
// pareil avec le pochoir : le masque, invisible, marque l'écran ; le gaz n'est dessiné que là. Seul le fond
// de la coque est dessiné : le visage reste toujours devant.
// uv = image du masque, uv1 = écart de chaque coin de bouffée (unités du modèle), écrits par
// vers_glb.py (extras « gaz_masque »). Pochoir : bit 1 = coques3D, bits 2 à 128 = un par gaz.
const matsDe3D = (o) => (Array.isArray(o.material) ? o.material : [o.material]).filter(Boolean);
const estGaz3D = (o) => o.isMesh && matsDe3D(o).some((mt) => mt.userData && (mt.userData.gaz_masque || mt.userData.gazCoeur));
// Smogo et Smogogo : horloge de chaque volute (0 = le nuage sort du trou), réglée par volutes3D.
const GAZ_VOLUTES = new WeakMap();
async function gaz3D(v, gltf) {
  const T = v.THREE, masques = [], bits = new Map();
  const jets = ((gltf.parser.json.extras || {}).boucle_volutes || {}).fumees;
  if (jets && !GAZ_VOLUTES.has(gltf.scene)) GAZ_VOLUTES.set(gltf.scene, jets.map(() => ({ value: 0 })));
  // seules les bouffées B00 / B01 sont des volutes ; la fumée A de Smogogo (bouches) reste derrière le corps
  const volute = (mt) => !!jets && /B0\d/.test((mt && mt.name) || '');
  const horloge = (mt) => { const m = jets && /B0(\d)/.exec(mt.name || ''); return (m && GAZ_VOLUTES.get(gltf.scene)[+m[1]]) || v.tempsEtoiles; };
  if (!v.tempsEtoiles) v.tempsEtoiles = { value: 0 };
  gltf.scene.traverse((o) => { if (o.isMesh && !Array.isArray(o.material) && o.material && o.material.userData.gaz_masque) masques.push(o); });
  if (!masques.length) return;
  for (const o of masques) {
    const mt = o.material, G = mt.userData.gaz_masque;
    if (!bits.has(G.coeur)) bits.set(G.coeur, 2 << Math.min(bits.size, 6));
    const bit = bits.get(G.coeur);
    // volutes de Smogo : c'est la bouffée elle-même qui passe devant ou derrière le corps (le fond de la coque de
    // gaz, lui, est toujours derrière : une volute entre la caméra et le Pokémon disparaissait)
    Object.assign(mt, { colorWrite: false, depthWrite: false, depthTest: volute(mt), side: T.DoubleSide, stencilWrite: true, stencilRef: bit,
      stencilFuncMask: 255, stencilWriteMask: bit, stencilFunc: T.AlwaysStencilFunc, stencilZPass: T.ReplaceStencilOp });
    o.renderOrder = 3; o.frustumCulled = false;
    if (mt.userData.gazPret) continue;
    const lis = async (role) => {
      const c = (mt.userData.textures_jeu || []).find((x) => x.role === role && x.jeuTexture && !/^dummy/i.test(x.nom || ''));
      try { return c ? await gltf.parser.getDependency('texture', c.jeuTexture.index) : null; } catch (err) { return null; }
    };
    const t0 = await lis('Mask0Texture'), t1 = await lis('Mask1Texture');
    if (!t0) continue;
    const dec = (d) => (!d ? 'vec2(0.0)' : d[2] > 0
      // volutes : l'image recule d'une case à la fois. Le jet part plein, quitte le trou et rejoint la bouffée qui gonfle
      ? `fract(vec2(${(volute(mt) ? +d[0] : -d[0]).toFixed(5)}, ${(+d[1]).toFixed(5)}) * floor(uTempsGaz / ${(+d[2]).toFixed(5)} + 0.001))`
      : `fract(vec2(${(-d[0]).toFixed(5)}, ${(+d[1]).toFixed(5)}) * uTempsGaz)`);
    const vit = G.vit || {};
    mt.onBeforeCompile = (sh) => {
      Object.assign(sh.uniforms, { uGaz0: { value: t0 }, uGaz1: { value: t1 || t0 }, uTempsGaz: horloge(mt) });
      sh.vertexShader = sh.vertexShader
        .replace('#include <common>', '#include <common>\n#ifndef USE_UV1\nattribute vec2 uv1;\n#endif\nvarying vec2 vUvGaz;')
        .replace('#include <project_vertex>', '#include <project_vertex>\nvUvGaz = uv;\n' +
          'mvPosition.xy += uv1 * length(modelMatrix[0].xyz);\ngl_Position = projectionMatrix * mvPosition;');
      sh.fragmentShader = sh.fragmentShader
        .replace('#include <common>', '#include <common>\nuniform sampler2D uGaz0, uGaz1; uniform float uTempsGaz; varying vec2 vUvGaz;')
        .replace('#include <color_fragment>', `#include <color_fragment>\n{ float g0 = texture2D(uGaz0, vUvGaz + ${dec(vit.Mask0)}).r;\n` +
          (t1 ? `  float g1 = texture2D(uGaz1, vUvGaz + ${dec(vit.Mask1)}).r;\n  diffuseColor.a = ${G.calcul === 1 ? 'g0 * g1' : 'max(g0, g1)'}; }` : '  diffuseColor.a = g0; }'));
    };
    mt.customProgramCacheKey = () => 'gaz' + mt.uuid;
    mt.userData.gazPret = true;
    mt.needsUpdate = true;
  }
  gltf.scene.traverse((o) => {
    if (!o.isMesh || Array.isArray(o.material) || !o.material) return;
    const mt = o.material, bit = bits.get((mt.name || '').replace(/_shiny$/, ''));
    if (!bit || mt.userData.gaz_masque) return;
    Object.assign(mt, { stencilWrite: true, stencilRef: bit, stencilFuncMask: bit, stencilWriteMask: bit,
      stencilFunc: T.EqualStencilFunc, stencilZPass: T.KeepStencilOp });
    mt.userData.gazCoeur = true;
    if (volute(mt)) mt.depthTest = false;                          // déjà trié par la bouffée
    // Chartor : le nuage du dessus est plein ; vu de dessus, il doit cacher la carapace (et pas l'inverse)
    if (/^pm0324.*SmokeCoreA/.test(((mt.userData.parametres_jeu || {}).unity) || '')) mt.side = T.DoubleSide;
    o.renderOrder = 4; o.frustumCulled = false;
  });
}
// Flammes de Violet, Légendes Arceus et Z-A (shader « Unlit » + DisplacementMap, extras
// « effet: ondulation ») : le jeu fait défiler une texture de déformation qui décale l'image
// de la flamme, d'où ses ondulations. Texture répétée : défilement sans fin ni saut.
const ONDULATION_VITESSE = [0.0, 0.6];  // défilement de la déformation (tours par seconde)
const ONDULATION_FORCE = 1.0;           // x hauteur du jeu (DisplacementHeight)
// Flamigator : flammes en plusieurs panneaux cousus (Zorua et Zoroark de Hisui : ondulation
// coupée, leur fourrure semblait gonfler et dégonfler ; elle suit seulement ses os). Aux coutures, les
// sommets superposés ont chacun leur normale et leur image : poussés chacun de leur côté, la
// peau s'ouvrait. Ici, ils partagent la même normale et le même point de la carte, et ceux qui
// touchent une autre matière ne bougent pas. (Les fichiers ne sont pas modifiés.)
function coutures3D(v, gltf) {
  const T = v.THREE, L = [], C = new Map();
  gltf.scene.traverse((o) => { if (o.isMesh && !Array.isArray(o.material) && /^pm1015_00_00/.test(o.name + (o.parent ? '|' + o.parent.name : '')) && o.geometry.index) L.push(o); });
  if (!L.length) return new Set();
  const cle = (P, i) => Math.round(P.getX(i) * 2e4) + ',' + Math.round(P.getY(i) * 2e4) + ',' + Math.round(P.getZ(i) * 2e4);
  for (const o of L) {
    const g = o.geometry, P = g.attributes.position, N = g.attributes.normal, U = g.attributes.uv;
    for (const i of new Set(g.index.array)) {
      const k = cle(P, i); let c = C.get(k);
      if (!c) C.set(k, c = { n: new T.Vector3(), u: U.getX(i), v: U.getY(i), m: o.material.name, poids: 1 });
      c.n.add(new T.Vector3().fromBufferAttribute(N, i));
      if (c.m !== o.material.name) c.poids = 0;
    }
  }
  for (const c of C.values()) { if (c.n.lengthSq() < 1e-6) c.poids = 0; else c.n.normalize(); }
  const faits = new Set();
  for (const o of L) {
    if ((o.material.userData || {}).effet !== 'ondulation') continue;
    const g = o.geometry = o.geometry.clone(), P = g.attributes.position, a = new Float32Array(P.count * 3), b = new Float32Array(P.count * 2);
    for (const i of new Set(g.index.array)) { const c = C.get(cle(P, i)); a.set([c.n.x * c.poids, c.n.y * c.poids, c.n.z * c.poids], i * 3); b.set([c.u, c.v], i * 2); }
    g.setAttribute('aCoutureN', new T.BufferAttribute(a, 3)); g.setAttribute('aCoutureUv', new T.BufferAttribute(b, 2));
    faits.add(o.material);
  }
  return faits;
}
// Terapagos Stellaire : 36 petites étoiles dans un seul maillage. La carte de déformation passait au travers de chacune :
// une moitié gonflait, puis l'autre. Chaque étoile lit maintenant un seul point (son centre) et change de taille en entier.
function etoilesEntieres3D(v, gltf) {
  const T = v.THREE, faites = new Set();
  gltf.scene.traverse((o) => {
    if (!o.isMesh || Array.isArray(o.material) || !/^pm1130_13_00_glitter/.test(o.name)) return;
    if (!o.geometry.index) return;
    const g = o.geometry = o.geometry.clone(), P = g.attributes.position, U = g.attributes.uv, I = g.index.array, lieux = new Map(), pere = [];
    const rang = []; for (let i = 0; i < P.count; i++) { const k = [P.getX(i), P.getY(i), P.getZ(i)].map((x) => Math.round(x * 1e4)).join(); if (!lieux.has(k)) { lieux.set(k, pere.length); pere.push(pere.length); } rang.push(lieux.get(k)); }
    const chef = (a) => { while (pere[a] !== a) a = pere[a] = pere[pere[a]]; return a; };
    for (let i = 0; i < I.length; i += 3) { const a = chef(rang[I[i]]); pere[chef(rang[I[i + 1]])] = a; pere[chef(rang[I[i + 2]])] = a; }
    const S = new Map();
    for (let i = 0; i < P.count; i++) { const k = chef(rang[i]); let s = S.get(k); if (!s) S.set(k, s = [0, 0, 0, 0, 0, 0]); s[0] += P.getX(i); s[1] += P.getY(i); s[2] += P.getZ(i); s[3] += U.getX(i); s[4] += U.getY(i); s[5]++; }
    const c = new Float32Array(P.count * 3), u = new Float32Array(P.count * 2);
    for (let i = 0; i < P.count; i++) { const s = S.get(chef(rang[i])); c.set([s[0] / s[5], s[1] / s[5], s[2] / s[5]], i * 3); u.set([s[3] / s[5], s[4] / s[5]], i * 2); }
    g.setAttribute('aCentre', new T.BufferAttribute(c, 3)); g.setAttribute('aCentreUv', new T.BufferAttribute(u, 2));
    faites.add(o.material);
  });
  return faites;
}
const ETOILE_GONFLE = 0.35;   // taille en plus au plus fort (part de l'étoile)
async function ondulations3D(v, gltf) {
  if (!v.tempsEtoiles) v.tempsEtoiles = { value: 0 };
  const mats = new Set();
  gltf.scene.traverse((o) => { if (o.isMesh) for (const mt of Array.isArray(o.material) ? o.material : [o.material]) if (mt) mats.add(mt); });
  let fourrure = false;
  gltf.scene.traverse((o) => { if (/^pm057[01]_00_41/.test(o.name)) fourrure = true; });
  if (fourrure) return;
  const cousues = [...mats].some((m) => (m.userData || {}).effet === 'ondulation' && !m.userData.ondulationPrete) ? coutures3D(v, gltf) : new Set();
  const etoiles = etoilesEntieres3D(v, gltf);
  // Malvalame, Carmadura : le fichier donne, par sommet, le point de la carte (UV1) et la part de mouvement (0 : fixe).
  const dosees = new Set();
  gltf.scene.traverse((o) => { if (o.isMesh && o.geometry.attributes._poussee) for (const m of [].concat(o.material)) dosees.add(m); });
  for (const mt of mats) {
    const ud = mt.userData || {};
    if (ud.ondulationPrete || ud.effet !== 'ondulation' || !mt.map) continue;
    const c = (ud.textures_jeu || []).find((x) => x.role === 'DisplacementMap' && x.jeuTexture);
    if (!c) continue;
    let td;
    try { td = await gltf.parser.getDependency('texture', c.jeuTexture.index); } catch (err) { continue; }
    td.wrapS = td.wrapT = v.THREE.RepeatWrapping; td.needsUpdate = true;
    const h = ((+ud.hauteur || 0.05) * ONDULATION_FORCE).toFixed(4);
    const od = ud.ondulation || {}, vo = od.vitesse || ONDULATION_VITESSE, eo = od.echelle || [1, 1];   // vitesse du jeu si le fichier la donne
    const vit = `vec2(${(+vo[0]).toFixed(3)}, ${(+vo[1]).toFixed(3)})`, ech = `vec2(${(+eo[0]).toFixed(3)}, ${(+eo[1]).toFixed(3)})`;
    mt.onBeforeCompile = (sh) => {
      sh.uniforms.uOndule = { value: td };
      sh.uniforms.uTempsOndule = v.tempsEtoiles;
      // Carte à un seul canal (vérifié sur les 40 matières) : c'est une HAUTEUR, elle pousse la
      // surface le long de sa normale (flammes qui ondulent, éclats de Terapagos qui
      // grossissent et rétrécissent). Avant, elle glissait la texture, avec un décalage fixe :
      // symboles des cristaux de Terapagos décentrés vers un coin.
      sh.vertexShader = sh.vertexShader
        .replace('#include <common>', '#include <common>\nuniform sampler2D uOndule; uniform float uTempsOndule;' + (cousues.has(mt) ? ' attribute vec3 aCoutureN; attribute vec2 aCoutureUv;' : ''))
        .replace('#include <begin_vertex>', `#include <begin_vertex>\ntransformed += ${cousues.has(mt) ? 'aCoutureN' : 'normalize(normal)'} * texture2D(uOndule, ${cousues.has(mt) ? 'aCoutureUv' : 'uv'} * ${ech} + ${vit} * uTempsOndule).r * ${h};`);
      if (dosees.has(mt)) sh.vertexShader = sh.vertexShader
        .replace(/transformed \+= normalize\(normal\)[^;]*;/, `transformed += normalize(normal) * texture2D(uOndule, _poussee.xy + ${vit} * uTempsOndule).r * ${h} * _poussee.z;`)
        .replace('uniform sampler2D uOndule;', 'uniform sampler2D uOndule; attribute vec3 _poussee;');
      if (etoiles.has(mt)) sh.vertexShader = sh.vertexShader
        .replace(/transformed \+= normalize\(normal\)[^;]*;/, `transformed = aCentre + (position - aCentre) * (1.0 + ${ETOILE_GONFLE.toFixed(2)} * texture2D(uOndule, aCentreUv * ${ech} + ${vit} * uTempsOndule).r);`)
        .replace('uniform sampler2D uOndule;', 'uniform sampler2D uOndule; attribute vec3 aCentre; attribute vec2 aCentreUv;');
      // Méga-Rayquaza : les flammes des mâchoires (« beam_a ») sont des plaques jaunes unies ; la même
      // carte, qui défile, y fait courir la 2e couleur du jeu (orange, comme sur HOME).
      if (/^beam_a/.test(mt.name || '') && !ud.defilement) {  // (fichiers convertis avant la v31)
        sh.vertexShader = sh.vertexShader.replace('#include <common>', '#include <common>\nvarying vec2 vOndule;')
          .replace('#include <begin_vertex>', '#include <begin_vertex>\nvOndule = uv;');
        sh.fragmentShader = sh.fragmentShader
          .replace('#include <common>', '#include <common>\nuniform sampler2D uOndule; uniform float uTempsOndule; varying vec2 vOndule;')
          .replace('#include <color_fragment>', `#include <color_fragment>\ndiffuseColor.rgb = mix(diffuseColor.rgb, vec3(1.0, 0.371, 0.258), 0.75 * smoothstep(0.15, 0.6, texture2D(uOndule, vOndule + ${vit} * uTempsOndule).r));`);
      }
    };
    mt.customProgramCacheKey = () => 'ondule' + mt.uuid;
    ud.ondulationPrete = true;
    mt.needsUpdate = true;
  }
}
// Points blancs animés des Pokémon du Futur (extras « effet_etoiles » du
// convertisseur). Le fichier montre des points immobiles ; ici on reprend
// la lumière sans points et on y ajoute la texture d'étoiles du jeu, lue en
// TEXCOORD_1 comme dans le jeu, qui défile sur deux couches à des vitesses
// différentes (effet de profondeur), seulement là où le matériau brille.
async function etoiles3D(v, gltf) {
  if (!v.tempsEtoiles) v.tempsEtoiles = { value: 0 };
  const mats = new Set();
  gltf.scene.traverse((o) => {
    if (o.isMesh) for (const mt of Array.isArray(o.material) ? o.material : [o.material]) if (mt) mats.add(mt);
  });
  for (const mt of mats) {
    const e = mt.userData && mt.userData.effet_etoiles;
    if (!e || mt.userData.etoilesPretes || !e.emission_sans_points) continue;
    const cartes = mt.userData.textures_jeu || [];
    const c = cartes.find((x) => x.role === (e.texture_role || 'InsideEmissionParallaxIntensityMap'));
    if (!c || !c.jeuTexture) continue;
    let sans, etoiles;
    try {
      [sans, etoiles] = await Promise.all([
        gltf.parser.getDependency('texture', e.emission_sans_points.index),
        gltf.parser.getDependency('texture', c.jeuTexture.index)]);
    } catch (err) { continue; }
    sans.colorSpace = v.THREE.SRGBColorSpace;
    etoiles.wrapS = etoiles.wrapT = v.THREE.RepeatWrapping;
    etoiles.colorSpace = v.THREE.SRGBColorSpace;  // texture en couleur (lave)
    etoiles.needsUpdate = true;
    mt.emissiveMap = sans;
    const intensite = +e.intensite || 1;
    const pl = e.planche;   // planche d'images (lave de Méga-Heatran, 16 images) : jouée case par case, comme le jeu
    if (pl) {
      const [gu, gv] = pl.cases, nb = gu * gv, f = (x) => (+x).toFixed(5);
      mt.onBeforeCompile = (sh) => {
        sh.uniforms.uEtoiles = { value: etoiles }; sh.uniforms.uTempsEtoiles = v.tempsEtoiles;
        sh.vertexShader = sh.vertexShader
          .replace('#include <common>', '#include <common>\n#ifndef USE_UV1\nattribute vec2 uv1;\n#endif\nvarying vec2 vUvEtoiles;')
          .replace('#include <uv_vertex>', '#include <uv_vertex>\nvUvEtoiles = uv1;');
        sh.fragmentShader = sh.fragmentShader
          .replace('#include <common>', '#include <common>\nuniform sampler2D uEtoiles;\nuniform float uTempsEtoiles;\nvarying vec2 vUvEtoiles;\n'
            + `vec3 imageLave(float i) { return texture2D(uEtoiles, vUvEtoiles + vec2(mod(i, ${f(gu)}) / ${f(gu)}, floor(i / ${f(gu)}) / ${f(gv)})).rgb; }`)
          .replace('#include <emissivemap_fragment>', '#include <emissivemap_fragment>\n' +
            `{ float i = fract(uTempsEtoiles / ${f(pl.duree)}) * ${f(nb)}, a = floor(i);\n` +
            `  vec3 lave = mix(imageLave(a), imageLave(mod(a + 1.0, ${f(nb)})), smoothstep(0.0, 1.0, i - a)) * ${f(intensite)};\n` +
            '#ifdef ECLAIRAGES\n  lave *= eclPoints;\n#endif\n' +
            '  float la = clamp(max(lave.r, max(lave.g, lave.b)) * 2.0, 0.0, 1.0);\n' +
            '  diffuseColor.rgb *= 1.0 - la; totalEmissiveRadiance = totalEmissiveRadiance * (1.0 - la) + lave; }');
      };
      mt.customProgramCacheKey = () => 'planche' + nb + '_' + pl.duree;
      mt.userData.etoilesPretes = true; mt.needsUpdate = true;
      continue;
    }
    mt.onBeforeCompile = (sh) => {
      sh.uniforms.uEtoiles = { value: etoiles };
      sh.uniforms.uTempsEtoiles = v.tempsEtoiles;
      sh.vertexShader = sh.vertexShader
        .replace('#include <common>', '#include <common>\n#ifndef USE_UV1\nattribute vec2 uv1;\n#endif\nvarying vec2 vUvEtoiles;')
        .replace('#include <uv_vertex>', '#include <uv_vertex>\nvUvEtoiles = uv1;');
      sh.fragmentShader = sh.fragmentShader
        .replace('#include <common>', '#include <common>\nuniform sampler2D uEtoiles;\nuniform float uTempsEtoiles;\nvarying vec2 vUvEtoiles;')
        .replace('#include <emissivemap_fragment>', '#include <emissivemap_fragment>\n' +
          '{ float brille = step(0.05, max(totalEmissiveRadiance.r, max(totalEmissiveRadiance.g, totalEmissiveRadiance.b)));\n' +
          // couleur de la texture, pas seulement son canal rouge : points
          // blancs des Pokémon du Futur (inchangés), mais lave orange et
          // jaune de Méga-Heatran (avant : ajoutée en blanc, taches roses)
          '  vec3 p1 = texture2D(uEtoiles, vUvEtoiles + vec2(0.0, uTempsEtoiles * 0.03)).rgb;\n' +
          '  vec3 p2 = texture2D(uEtoiles, vUvEtoiles * 1.37 + vec2(0.31, uTempsEtoiles * 0.05)).rgb * 0.6;\n' +
          '  totalEmissiveRadiance += max(p1, p2) * brille * ' + intensite.toFixed(3) + '; }');
    };
    mt.customProgramCacheKey = () => 'etoiles';
    mt.userData.etoilesPretes = true;
    mt.needsUpdate = true;
  }
}
// Reflets métalliques (« sphere map » du jeu : matériaux « Env » de
// Melmetal, Magearna...). Le jeu lit une image de reflet selon la normale
// vue de la caméra et l'AJOUTE à la couleur (images noires à reflets
// clairs), teintée par SphereMapColor x SphereMapColorVal. Les fichiers
// gardent l'image (textures_jeu, rôle SphereMapTex) : sans elle, la peau
// de Melmetal sortait mate.
// Gemmes de Pikachu Lady (Saphir Alpha, « CommonDia ») : le jeu superpose deux images, la couleur de la
// gemme (planche du costume, « BodyA1 », lue à l'échelle 2 x 1) et un reflet taillé (« CommonDia_Env »,
// noir et blanc, lu selon l'angle de vue). Le fichier n'avait gardé que le reflet : gemme toute blanche.
async function gemmes3D(v, gltf, mats) {
  const T = v.THREE;
  let couleur = null;
  for (const mt of mats) {
    const c = ((mt.userData || {}).textures_jeu || []).find((x) => /_BodyA1$/.test(x.nom || '') && x.jeuTexture);
    if (c) { couleur = c; break; }
  }
  if (!couleur) return;
  for (const mt of mats) {
    const c = ((mt.userData || {}).textures_jeu || []).find((x) => /_CommonDia_Env$/.test(x.nom || '') && x.jeuTexture);
    if (!c || mt.userData.gemmePrete) continue;
    let base, refl;
    try {
      base = (await gltf.parser.getDependency('texture', couleur.jeuTexture.index)).clone();
      refl = (await gltf.parser.getDependency('texture', c.jeuTexture.index)).clone();
    } catch (e) { continue; }
    base.colorSpace = T.SRGBColorSpace; base.wrapS = base.wrapT = T.RepeatWrapping; base.repeat.set(2, 1); base.needsUpdate = true;
    refl.colorSpace = T.NoColorSpace; refl.wrapS = refl.wrapT = T.ClampToEdgeWrapping; refl.needsUpdate = true;
    mt.map = base; mt.roughness = 0.25; mt.flatShading = true;
    mt.onBeforeCompile = (sh) => {
      sh.uniforms.uReflet = { value: refl };
      sh.fragmentShader = sh.fragmentShader.replace('#include <common>', '#include <common>\nuniform sampler2D uReflet;')
        .replace('#include <opaque_fragment>',
          '{ vec3 nG = normalize(normal); float r = texture2D(uReflet, vec2(nG.x * 0.5 + 0.5, 0.5 - nG.y * 0.5)).r;\n' +
          '  outgoingLight = outgoingLight * mix(0.6, 1.0, r) + diffuseColor.rgb * 0.45 * r; }\n#include <opaque_fragment>');
    };
    mt.customProgramCacheKey = () => 'gemme';
    mt.userData.gemmePrete = true; mt.needsUpdate = true;
  }
}
// Couleurs animées d'Ultra-Soleil / Ultra-Lune (« bascule » et « eclat », écrits par correctifs.py) :
// la texture affichée passe à une seconde (parties dorées d'Ultra-Necrozma qui noircissent au KO,
// zébrures de Zéblitz qui s'allument), et le corps peut briller le temps d'une attaque. Les courbes
// sont dans les « extras » de chaque animation ; jouées par textures3D.
async function bascules3D(v, gltf, mats) {
  const T = v.THREE;
  for (const mt of mats) {
    const ud = mt.userData || {}, b = ud.bascule && ud.bascule.jeuTexture;
    if (mt.bascule || !mt.map || (!b && !ud.eclat_3ds)) continue;
    const u = { bascule: { value: 0 }, eclat: { value: 0 } };
    mt.bascule = u;
    let t2 = null;
    if (b) {
      try { t2 = (await gltf.parser.getDependency('texture', b.index)).clone(); } catch (e) { t2 = null; }
      if (t2) { t2.colorSpace = T.SRGBColorSpace; t2.wrapS = mt.map.wrapS; t2.wrapT = mt.map.wrapT; t2.needsUpdate = true; }
    }
    const av = Object.prototype.hasOwnProperty.call(mt, 'onBeforeCompile') ? mt.onBeforeCompile : null;
    const cl = Object.prototype.hasOwnProperty.call(mt, 'customProgramCacheKey') ? mt.customProgramCacheKey() : '';
    const force = (+(ud.eclat_3ds || 0)).toFixed(2);
    mt.onBeforeCompile = function (sh, r) {
      if (av) av.call(this, sh, r);
      sh.uniforms.uBascT = { value: t2 || mt.map }; sh.uniforms.uBasc = u.bascule; sh.uniforms.uEclat = u.eclat;
      sh.fragmentShader = sh.fragmentShader
        .replace('#include <common>', '#include <common>\nuniform sampler2D uBascT; uniform float uBasc; uniform float uEclat;')
        .replace('#include <map_fragment>', b && ud.bascule.lumiere   // l'alpha de la seconde image dit quelles parties s'allument (fissures de Méga-Darkrai)
          ? 'vec4 cBasc = texture2D(uBascT, vMapUv); { vec4 cMap = texture2D(map, vMapUv); diffuseColor *= vec4(mix(cMap.rgb, cBasc.rgb, uBasc * cBasc.a), cMap.a); }'
          : 'diffuseColor *= mix(texture2D(map, vMapUv), texture2D(uBascT, vMapUv), uBasc);')
        .replace('#include <emissivemap_fragment>', '#include <emissivemap_fragment>\n' + (ud.eclat_3ds ? 'totalEmissiveRadiance *= 1.0 - uBasc;' : '')
          + (b && ud.bascule.lumiere ? 'totalEmissiveRadiance = mix(totalEmissiveRadiance, cBasc.rgb * cBasc.a, uBasc);' : ''))   // œil de Méga-Darkrai
        .replace('#include <opaque_fragment>', 'outgoingLight += diffuseColor.rgb * uEclat * ' + force + ';\n#include <opaque_fragment>');
    };
    mt.customProgramCacheKey = () => cl + '|bascule' + force + (ud.eclat_3ds ? 'e' : '') + (b && ud.bascule.lumiere ? 'l' : '');
    mt.needsUpdate = true;
  }
}
// Lumières que le jeu change pendant une animation (Violet, Z-A, Arceus ; eclairages.py) : coussinets de Pohmotte allumés
// à l'attaque, yeux des Pokémon « de Fer » éteints au sommeil, lave de Primo-Groudon plus vive. Le fichier donne un ou
// deux états (couleur, lumière) et, dans chaque animation, la part de chacun ; ici on mélange avec le repos.
// Boules rouges de Méga-Rayquaza (shader FresnelEffect de Z-A, extras « cristal ») : couleur propre, image de reflets du modèle
// (LocalSpecularProbe), et lueur orangée dosée par l'angle de vue (faible de face, pleine au bord). Pendant les attaques à
// distance, le jeu multiplie cette lueur par 5 en même temps qu'il allume la lumière rose (mt.eclairages).
async function cristalReflets3D(v, gltf, mats) {
  const T = v.THREE;
  for (const mt of mats) {
    const ud = mt.userData || {}, c = ud.cristal, s = c && (ud.textures_jeu || []).find((x) => x.role === 'LocalSpecularProbe' && x.jeuTexture);
    if (!s || mt.cristalPret || !mt.map) continue;
    let t;
    try { t = await gltf.parser.getDependency('texture', s.jeuTexture.index); } catch (e) { continue; }
    if (!t || !t.image) continue;
    const cube = new T.CubeTexture([0, 1, 2, 3, 4, 5].map((i) => { const k = document.createElement('canvas'); k.width = k.height = 128; k.getContext('2d').drawImage(t.image, -128 * i, 0); return k; }));
    cube.colorSpace = T.NoColorSpace; cube.generateMipmaps = false; cube.minFilter = cube.magFilter = T.LinearFilter; cube.needsUpdate = true;
    mt.cristalPret = true;
    const av = Object.prototype.hasOwnProperty.call(mt, 'onBeforeCompile') ? mt.onBeforeCompile : null;
    const cl = Object.prototype.hasOwnProperty.call(mt, 'customProgramCacheKey') ? mt.customProgramCacheKey() : '';
    const part = mt.eclairages || { value: new T.Vector2(0, 0) }, n = (x) => (+x).toFixed(4);
    mt.onBeforeCompile = function (sh, rd) {
      if (av) av.call(this, sh, rd);
      Object.assign(sh.uniforms, { uCriSonde: { value: cube }, uCriP: part });
      sh.fragmentShader = sh.fragmentShader.replace('#include <common>', '#include <common>\nuniform samplerCube uCriSonde; uniform vec2 uCriP;')
        .replace('#include <opaque_fragment>', `{
          vec3 V = normalize(vViewPosition), N = normalize(normal), d = inverseTransformDirection(reflect(-V, N), viewMatrix);
          float nv = clamp(abs(dot(N, V)), 0.0, 1.0), a = mix(${n(c.fresnel[0])}, ${n(c.fresnel[1])}, pow(1.0 - max(nv - ${n(c.fresnel[2])}, 0.0), 5.0));
          vec3 q = textureCube(uCriSonde, vec3(d.x, d.y, -d.z)).rgb; q *= q; q *= q; q *= q * 2048.0;
          vec3 f0 = mix(vec3(0.04), diffuseColor.rgb, ${n(c.metal)}), fr = f0 + (1.0 - f0) * pow(1.0 - nv, 5.0);
          vec3 grain = texture2D(map, vMapUv).rgb, lueur = grain * vec3(${c.lueur.map(n).join(', ')}) * (1.0 + ${n((c.attaque || 1) - 1)} * uCriP.x) * (1.0 - a);
          outgoingLight += diffuseColor.rgb * 0.45 + totalEmissiveRadiance * (a - 1.0) + 1.0 - exp(-lueur * 1.2) + 1.0 - exp(-q * fr * ${n(c.reflets * 0.5)});
        }
        #include <opaque_fragment>`);
    };
    mt.customProgramCacheKey = () => cl + '|cristal' + [c.attaque, c.metal, c.reflets, ...c.fresnel, ...c.lueur].join();
    mt.needsUpdate = true;
  }
}
// Boule de Berasca (extras « coeur_cache ») : pleine en temps normal, elle devient transparente pendant l'attaque qui allume
// son cœur (FresnelAlphaMin du jeu : 1, puis 0,2).
function coeurCache3D(mats) {
  for (const mt of mats) {
    const c = (mt.userData || {}).coeur_cache;
    if (!c || mt.coeurPret || !mt.eclairages) continue;
    mt.coeurPret = true;
    const av = Object.prototype.hasOwnProperty.call(mt, 'onBeforeCompile') ? mt.onBeforeCompile : null;
    const cl = Object.prototype.hasOwnProperty.call(mt, 'customProgramCacheKey') ? mt.customProgramCacheKey() : '', part = mt.eclairages;
    mt.onBeforeCompile = function (sh, rd) {
      if (av) av.call(this, sh, rd);
      sh.uniforms.uCoeurP = part;
      sh.fragmentShader = sh.fragmentShader.replace('#include <common>', '#include <common>\nuniform vec2 uCoeurP;')
        .replace('#include <opaque_fragment>', 'diffuseColor.a = mix(1.0, ' + (+c.attaque).toFixed(3) + ', clamp(uCoeurP.x + uCoeurP.y, 0.0, 1.0));\n#include <opaque_fragment>');
    };
    mt.customProgramCacheKey = () => cl + '|coeur' + c.attaque;
    mt.needsUpdate = true;
  }
}
async function eclairages3D(v, gltf, mats) {
  const T = v.THREE;
  for (const mt of mats) {
    const L = (mt.userData || {}).eclairages;
    if (mt.eclairages || !mt.map || !Array.isArray(L) || !L.length) continue;
    const u = { value: new T.Vector2(0, 0) }, U = { uEclP: u };
    mt.eclairages = u;
    const plate = !!mt.isMeshBasicMaterial;
    let decl = 'uniform vec2 uEclP;', coul = '', lum = '', fond = '', eteint = '';
    for (let k = 0; k < Math.min(2, L.length); k++) for (const cle of ['couleur', 'lumiere']) {
      const r = L[k][cle] && L[k][cle].jeuTexture, n = (cle === 'couleur' ? 'uEclC' : 'uEclL') + k, a = 'uEclP.' + 'xy'[k];
      if (!r || (plate && cle === 'lumiere')) continue;
      let t;
      try { t = (await gltf.parser.getDependency('texture', r.index)).clone(); } catch (e) { continue; }
      t.colorSpace = T.SRGBColorSpace; t.wrapS = mt.map.wrapS; t.wrapT = mt.map.wrapT; t.needsUpdate = true;
      U[n] = { value: t }; decl += ' uniform sampler2D ' + n + ';';
      if (cle === 'couleur') coul += 'cE += ' + a + ' * texture2D(' + n + ', vMapUv).rgb; pE += ' + a + ';\n';
      else {
        lum += '{ vec4 qE = texture2D(' + n + ', vMapUv); lE += ' + a + ' * qE.rgb; lP += ' + a + '; }\n';
        if (L[k].assombrir && t.image && t.image.width <= 4) eteint += ' - ' + a;     // tout s'éteint : les points blancs aussi (etoiles3D)
        else if (L[k].assombrir) fond += 'fE += ' + a + ' * texture2D(' + n + ', vMapUv).a;\n';
      }
    }
    const av = Object.prototype.hasOwnProperty.call(mt, 'onBeforeCompile') ? mt.onBeforeCompile : null;
    const cl = Object.prototype.hasOwnProperty.call(mt, 'customProgramCacheKey') ? mt.customProgramCacheKey() : '';
    const voile = (mt.userData || {}).paupieres ? ' * paupVoile' : '';      // rien ne brille à travers une paupière fermée
    mt.onBeforeCompile = function (sh, r) {
      if (av) av.call(this, sh, r);
      Object.assign(sh.uniforms, U);
      sh.fragmentShader = sh.fragmentShader
        .replace('#include <common>', '#include <common>\n#define ECLAIRAGES\nfloat eclPoints = 1.0;\n' + decl)
        .replace('#include <map_fragment>', '#include <map_fragment>\n' + (eteint ? 'eclPoints = max(0.0, 1.0' + eteint + ');\n' : '')
          + (coul ? '{ vec3 cE = vec3(0.0); float pE = 0.0;\n' + coul + 'diffuseColor.rgb = mix(diffuseColor.rgb, diffuse * cE / max(pE, 1e-4), ' + (eteint ? '1.0 - pow(1.0 - min(pE, 1.0), 3.0)' : 'min(pE, 1.0)') + voile + '); }\n' : '')
          + (fond ? '{ float fE = 0.0;\n' + fond + 'diffuseColor.rgb *= 1.0 - min(fE, 1.0)' + voile + '; }\n' : ''))
        .replace('#include <emissivemap_fragment>', '#include <emissivemap_fragment>\n'
          + (lum ? '{ vec3 lE = vec3(0.0); float lP = 0.0;\n' + lum + 'totalEmissiveRadiance = totalEmissiveRadiance * (1.0 - min(lP, 1.0)) + lE' + voile + '; }\n' : ''));
    };
    mt.customProgramCacheKey = () => cl + '|eclairages' + decl.length + eteint + (fond ? 'f' + fond.length : '') + (voile ? 'p' : '');
    mt.needsUpdate = true;
  }
}
// Paupières de Violet (Dofin, Superdofin, Pomdorochi, Zapétrel...) : deux planches (haut, bas) que le jeu
// fait glisser sur l'œil. Le fichier donne l'œil nu, les planches, leur place au repos (relevées) et les
// pistes de chaque animation (clignements) ; sans la page, l'œil du fichier a déjà ses paupières au repos.
async function paupieres3D(v, gltf, mats) {
  const T = v.THREE;
  for (const mt of mats) {
    const p = (mt.userData || {}).paupieres;
    if (!p || !p.oeil || !p.haut || mt.paupieres || !mt.map) continue;
    const prend = async (i, srgb) => {
      const t = (await gltf.parser.getDependency('texture', i)).clone();
      if (srgb) t.colorSpace = T.SRGBColorSpace;
      t.needsUpdate = true; return t;
    };
    let nu, lueur = null, haut, bas = null;
    try {
      nu = await prend(p.oeil.index, true); haut = await prend(p.haut.jeuTexture.index, true);
      if (p.bas) bas = await prend(p.bas.jeuTexture.index, true);
      if (p.lueur && mt.emissiveMap) lueur = await prend(p.lueur.index, true);
    } catch (err) { continue; }
    for (const t of [haut, bas]) if (t) { t.wrapS = t.wrapT = T.ClampToEdgeWrapping; t.generateMipmaps = false; t.minFilter = T.LinearFilter; }
    const u = mt.paupieres = { haut: { value: new T.Vector4(...p.haut.uv) }, bas: { value: new T.Vector4(...(p.bas ? p.bas.uv : [1, 1, 0, 0])) }, repos: [p.haut.uv, p.bas ? p.bas.uv : [1, 1, 0, 0]] };
    mt.map = nu; if (lueur) mt.emissiveMap = lueur;
    const teinte = (x) => new T.Vector3(...((x && x.teinte) || [1, 1, 1]));
    const av = Object.prototype.hasOwnProperty.call(mt, 'onBeforeCompile') ? mt.onBeforeCompile : null;
    const cl = Object.prototype.hasOwnProperty.call(mt, 'customProgramCacheKey') ? mt.customProgramCacheKey() : '';
    mt.onBeforeCompile = function (sh, r) {
      if (av) av.call(this, sh, r);
      Object.assign(sh.uniforms, { uPauH: { value: haut }, uPauHuv: u.haut, uPauHc: { value: teinte(p.haut) }, uPauB: { value: bas || haut }, uPauBuv: u.bas, uPauBc: { value: teinte(p.bas) } });
      const pose = (n) => `{ vec4 q = texture2D(uPau${n}, vMapUv * uPau${n}uv.xy + uPau${n}uv.zw); diffuseColor.rgb = mix(diffuseColor.rgb, q.rgb * uPau${n}c, q.a); paupVoile *= 1.0 - q.a; }\n`;
      sh.fragmentShader = sh.fragmentShader
        .replace('#include <common>', '#include <common>\nuniform sampler2D uPauH, uPauB; uniform vec4 uPauHuv, uPauBuv; uniform vec3 uPauHc, uPauBc;')
        .replace('#include <map_fragment>', '#include <map_fragment>\nfloat paupVoile = 1.0;\n' + pose('H') + (bas ? pose('B') : ''))
        .replace('#include <emissivemap_fragment>', '#include <emissivemap_fragment>\ntotalEmissiveRadiance *= paupVoile;');
    };
    mt.customProgramCacheKey = () => cl + '|paupieres' + (bas ? 2 : 1);
    mt.needsUpdate = true;
  }
}
// Paupières en os (Poussacha, Chochodile...) : l'œil ouvert, elles sont repliées et leur peau regarde vers le bas.
// En se fermant, elles se déplient sans que leurs normales suivent : la lumière les croyait à l'ombre, presque
// noires. On calcule une fois les normales de la paupière fermée (animation « eye01 »), rangées dans le repère
// de la tête, et la lumière passe de l'une à l'autre à mesure que l'œil se ferme. Le maillage ne change pas.
const NORMALES_PAUPIERES = new WeakMap();
function normalesPaupieres3D(v, gltf) {
  const T = v.THREE, sc = gltf.scene;
  if (NORMALES_PAUPIERES.has(sc)) return;
  NORMALES_PAUPIERES.set(sc, null);
  const est = (b) => /eyelid/i.test(b.name), corps = [];
  sc.traverse((o) => { if (o.isSkinnedMesh && o.skeleton.bones.some(est) && o.geometry.attributes.normal && o.geometry.index) corps.push(o); });
  const ref = corps.length && gltf.animations.find((c) => /(^|_)eye01$/.test(c.name) && c.duration < 1.5 && c.tracks.some((t) => /eyelid/i.test(t.name)));
  if (!ref) return;
  const PB = T.PropertyBinding, os = [], suivi = [];
  let pic = 0, max = 0;
  for (const tr of ref.tracks) {
    const p = PB.parseTrackName(tr.name), n = PB.findNode(sc, p.nodeName);
    if (!n || !['position', 'quaternion', 'scale'].includes(p.propertyName)) continue;
    os.push({ n, quoi: p.propertyName, tr });
    if (p.propertyName !== 'quaternion' || !/eyelid/i.test(p.nodeName)) continue;
    const a = new T.Quaternion().fromArray(tr.values, 0), b = new T.Quaternion();
    let m = 0, k0 = 0;
    for (let k = 1; k < tr.times.length; k++) { const d = a.angleTo(b.fromArray(tr.values, k * 4)); if (d > m) { m = d; k0 = k; } }
    if (m > 0.08) suivi.push({ n, a, angle: m });
    if (m > max) { max = m; pic = tr.times[k0]; }
  }
  if (!suivi.length) return;
  suivi.sort((x, y) => y.angle - x.angle); suivi.length = Math.min(8, suivi.length);
  // pose « yeux fermés », le temps du calcul
  const garde = os.map((o) => o.n[o.quoi].clone());
  for (const o of os) o.n[o.quoi].fromArray(o.tr.createInterpolant(new Float32Array(o.tr.getValueSize())).evaluate(pic));
  sc.updateMatrixWorld(true);
  const ferme = { value: 0 }, faites = new Map();
  for (const o of corps) {
    const g = o.geometry, B = o.skeleton.bones, si = g.attributes.skinIndex, sw = g.attributes.skinWeight, ix = g.index, pos = g.attributes.position;
    o.skeleton.update();
    if (faites.has(g)) continue;
    const n = pos.count, W = new Float32Array(n);
    for (let i = 0; i < n; i++) for (let k = 0; k < 4; k++) if (est(B[si.getComponent(i, k)])) W[i] += sw.getComponent(i, k);
    if (!W.some((x) => x > 0.5)) continue;
    let tete = B.find(est); while (tete && est(tete)) tete = tete.parent;
    const h = B.indexOf(tete);
    if (h < 0) continue;
    const P = new Map(), pt = (i) => { let q = P.get(i); if (!q) { q = o.applyBoneTransform(i, new T.Vector3().fromBufferAttribute(pos, i)); P.set(i, q); } return q; };
    const cle = (i) => pos.getX(i).toFixed(6) + ',' + pos.getY(i).toFixed(6) + ',' + pos.getZ(i).toFixed(6);
    const N = new Map(), e1 = new T.Vector3(), e2 = new T.Vector3(), prises = new Set();
    const fin = g.drawRange.count === Infinity ? ix.count : Math.min(ix.count, g.drawRange.start + g.drawRange.count);
    for (let t = g.drawRange.start; t + 2 < fin; t += 3) {
      const a = ix.getX(t), b = ix.getX(t + 1), c = ix.getX(t + 2);
      if (W[a] + W[b] + W[c] < 0.01) continue;
      const id = [a, b, c].sort((x, y) => x - y).join(); if (prises.has(id)) continue; prises.add(id);
      e1.subVectors(pt(b), pt(a)); e2.subVectors(pt(c), pt(a)); e1.cross(e2);
      for (const i of [a, b, c]) { const k = cle(i); let s = N.get(k); if (!s) N.set(k, s = new T.Vector3()); s.add(e1); }
    }
    // repère de la tête : la normale suivra la tête, plus la paupière
    const M = new T.Matrix4().multiplyMatrices(o.bindMatrixInverse, new T.Matrix4().multiplyMatrices(B[h].matrixWorld, o.skeleton.boneInverses[h])).multiply(o.bindMatrix);
    const inv = new T.Matrix3().setFromMatrix4(M).invert(), L = new Float32Array(n * 3), w = new Float32Array(n), t = new T.Vector3();
    // Dans le jeu (vidéo de Poussacha), la paupière fermée a exactement la lumière du visage autour d'elle, sans bord ni
    // ombre : on prolonge donc l'arrondi du visage sur elle (normale = fonction affine de la position,
    // calée sur la peau autour, qui ne bouge pas avec elle).
    const lids = [], peau = [], nor = g.attributes.normal, boite = new T.Box3();
    for (let i = 0; i < n; i++) if (W[i] > 0.01 && N.has(cle(i))) { lids.push(i); boite.expandByPoint(pt(i)); }
    if (!lids.length) continue;
    // le bord de l'orbite, creusé, fait la même ombre : deux rangs de peau autour suivent aussi, de moins en moins
    const part = new Map(lids.map((i) => [cle(i), Math.min(1, W[i] * 3)]));
    for (const force of [0.35]) {
      const autour = new Set();
      for (let k = 0; k + 2 < ix.count; k += 3) { const c = [0, 1, 2].map((q) => cle(ix.getX(k + q))); if (c.some((q) => part.has(q))) for (const q of c) if (!part.has(q)) autour.add(q); }
      for (const q of autour) part.set(q, force);
    }
    const vifs = new Set(); for (let k = 0; k < ix.count; k++) vifs.add(ix.getX(k));
    const zone = [...vifs].filter((i) => part.has(cle(i)));
    const centre = new T.Vector3(); let vers = new T.Vector3();
    for (const i of lids) vers.add(t.copy(N.get(cle(i))).applyMatrix3(inv));   // sens « devant l'œil »
    vers.normalize(); boite.getCenter(centre); boite.expandByScalar(boite.getSize(t).y * 0.8);
    for (const i of vifs) {
      if (part.has(cle(i)) || !boite.containsPoint(pt(i))) continue;
      t.fromBufferAttribute(nor, i); if (t.dot(vers) > 0.2) peau.push([pt(i), t.clone()]);
    }
    if (peau.length < 20) continue;
    // moindres carrés : S.X = R, avec q = (x, y, z, 1) centré et réduit
    const ech = boite.getSize(new T.Vector3()).length() || 1, S = Array.from({ length: 4 }, () => new Float64Array(7));
    const coord = (p) => [(p.x - centre.x) / ech, (p.y - centre.y) / ech, (p.z - centre.z) / ech, 1];
    for (const [q, m] of peau) { const c = coord(q), r = [m.x, m.y, m.z]; for (let a = 0; a < 4; a++) { for (let b = 0; b < 4; b++) S[a][b] += c[a] * c[b]; for (let b = 0; b < 3; b++) S[a][4 + b] += c[a] * r[b]; } }
    for (let a = 0; a < 3; a++) S[a][a] += peau.length * 1e-3;
    for (let a = 0; a < 4; a++) { const d = S[a][a] || 1; for (let b = a; b < 7; b++) S[a][b] /= d; for (let e = 0; e < 4; e++) if (e !== a) { const f = S[e][a]; for (let b = a; b < 7; b++) S[e][b] -= f * S[a][b]; } }
    const s = new T.Vector3();
    for (const i of zone) {
      const c = coord(pt(i)), v3 = [0, 0, 0];
      for (let a = 0; a < 4; a++) for (let b = 0; b < 3; b++) v3[b] += c[a] * S[a][4 + b];
      s.fromArray(v3); if (s.lengthSq() < 1e-8) continue;
      s.normalize().toArray(L, i * 3); w[i] = part.get(cle(i));
    }
    g.setAttribute('normalePaupiere', new T.BufferAttribute(L, 3)); g.setAttribute('partPaupiere', new T.BufferAttribute(w, 1));
    faites.set(g, h);
  }
  os.forEach((o, k) => o.n[o.quoi].copy(garde[k]));
  sc.updateMatrixWorld(true);
  for (const o of corps) o.skeleton.update();
  if (faites.size) NORMALES_PAUPIERES.set(sc, { ferme, suivi, faites, corps });
}
function lumierePaupieres3D(v, gltf) {
  normalesPaupieres3D(v, gltf);
  const L = NORMALES_PAUPIERES.get(gltf.scene);
  if (!L) return;
  for (const o of L.corps) {
    const h = L.faites.get(o.geometry);
    if (h === undefined) continue;
    for (const mt of Array.isArray(o.material) ? o.material : [o.material]) {
      if (!mt || mt.isMeshBasicMaterial || mt.lumierePaupieres) continue;
      mt.lumierePaupieres = true;
      const av = Object.prototype.hasOwnProperty.call(mt, 'onBeforeCompile') ? mt.onBeforeCompile : null;
      const cl = Object.prototype.hasOwnProperty.call(mt, 'customProgramCacheKey') ? mt.customProgramCacheKey : null;
      mt.onBeforeCompile = function (sh, r) {
        if (av) av.call(this, sh, r);
        sh.uniforms.uPaupFermee = L.ferme;
        sh.vertexShader = sh.vertexShader
          .replace('#include <common>', '#include <common>\nattribute vec3 normalePaupiere; attribute float partPaupiere; uniform float uPaupFermee;')
          .replace('#include <skinnormal_vertex>', `#include <skinnormal_vertex>
#ifdef USE_SKINNING
if (partPaupiere * uPaupFermee > 0.001) objectNormal = mix(normalize(objectNormal), normalize((bindMatrixInverse * getBoneMatrix(${h}.0) * bindMatrix * vec4(normalePaupiere, 0.0)).xyz), partPaupiere * uPaupFermee);
#endif`);
      };
      mt.customProgramCacheKey = function () { return (cl ? cl.call(this) : '') + '|normPaup' + h; };
      mt.needsUpdate = true;
    }
  }
}
function majLumierePaupieres3D(v) {
  const L = v.gltf && NORMALES_PAUPIERES.get(v.gltf.scene);
  if (!L) return;
  let s = 0;
  for (const o of L.suivi) s += Math.min(1, o.a.angleTo(o.n.quaternion) / o.angle);
  s = Math.min(1, 3 * s / L.suivi.length); L.ferme.value = s * s * (3 - 2 * s);
}
async function spheres3D(v, gltf) {
  const mats = new Set();
  gltf.scene.traverse((o) => {
    if (o.isMesh) for (const mt of Array.isArray(o.material) ? o.material : [o.material]) if (mt) mats.add(mt);
  });
  await gemmes3D(v, gltf, mats);
  await bascules3D(v, gltf, mats);
  await eclairages3D(v, gltf, mats);
  await cristalReflets3D(v, gltf, mats);
  coeurCache3D(mats);
  await paupieres3D(v, gltf, mats);
  for (const mt of mats) {
    const ud = mt.userData || {};
    if (ud.spherePrete || ud.etoilesPretes) continue;
    const pj = ud.parametres_jeu;
    // perles de Spoink et de Groret (Perle Étincelante : pas d'interrupteur dans le fichier)
    if (!pj || typeof pj !== 'object' || !((pj.switch && pj.switch.SphereMapEnable) || /^pm032[56]_/.test(pj.unity || ''))) continue;
    const c = (ud.textures_jeu || []).find((x) => x.role === 'SphereMapTex');
    if (!c || !c.jeuTexture || /dummy/i.test(c.nom || '')) continue;
    let tex;
    try { tex = await gltf.parser.getDependency('texture', c.jeuTexture.index); } catch (err) { continue; }
    tex = tex.clone();
    tex.colorSpace = v.THREE.SRGBColorSpace;
    tex.wrapS = tex.wrapT = v.THREE.ClampToEdgeWrapping;
    tex.needsUpdate = true;
    const col = (pj.col && pj.col.SphereMapColor) || [1, 1, 1];
    const f = (pj.val && pj.val.SphereMapColorVal != null) ? +pj.val.SphereMapColorVal : 1;
    const teinte = new v.THREE.Color(col[0] * f, col[1] * f, col[2] * f);
    // Matière sans éclairage (halos de Câblifère : lueur bleue projetée sur une sphère autour de chaque
    // attache) : three n'y calcule pas la normale, on la transmet nous-mêmes.
    const plate = !!mt.isMeshBasicMaterial;
    // halo : image de base vide, seule la lueur compte ; sa force suit l'animation (0,35 au repos, 1 en
    // attaque). Un peu plus fort que la valeur brute : le jeu ajoute un flou lumineux par-dessus.
    let halo = plate && ud.melange === 'additif' && !!mt.map;
    if (halo) try {
      const c8 = document.createElement('canvas'); c8.width = c8.height = 8;
      const x8 = c8.getContext('2d'); x8.drawImage(mt.map.image, 0, 0, 8, 8);
      halo = !x8.getImageData(0, 0, 8, 8).data.some((o) => o);
    } catch (e) { halo = false; }
    if (halo) teinte.set(col[0], col[1], col[2]).multiplyScalar(1.6);
    const avantS = Object.prototype.hasOwnProperty.call(mt, 'onBeforeCompile') ? mt.onBeforeCompile : null;
    const cleS = Object.prototype.hasOwnProperty.call(mt, 'customProgramCacheKey') ? mt.customProgramCacheKey() : '';
    mt.onBeforeCompile = function (sh, r) {
      if (avantS) avantS.call(this, sh, r);  // calques déjà posés (muscles de Mouscoto) : gardés
      if (plate) {
        sh.vertexShader = sh.vertexShader.replace('#include <common>', '#include <common>\nvarying vec3 vNormaleS;')
          .replace('#include <fog_vertex>', '#if defined( USE_SKINNING ) || defined( USE_ENVMAP )\nvNormaleS = transformedNormal;\n#else\nvNormaleS = normalMatrix * normal;\n#endif\n#include <fog_vertex>');
        sh.fragmentShader = sh.fragmentShader.replace('#include <common>', '#include <common>\nvarying vec3 vNormaleS;');
      }
      sh.uniforms.uSphere = { value: tex };
      sh.uniforms.uSphereCol = { value: teinte };
      sh.fragmentShader = sh.fragmentShader
        .replace('#include <common>', '#include <common>\nuniform sampler2D uSphere;\nuniform vec3 uSphereCol;')
        .replace('#include <opaque_fragment>',
          '{ vec3 nS = normalize(' + (plate ? 'vNormaleS' : 'normal') + ');\n' +
          '  outgoingLight += texture2D(uSphere, vec2(nS.x * 0.5 + 0.5, 0.5 - nS.y * 0.5)).rgb * uSphereCol' + (halo ? ' * diffuse.r;\n  // opacité = lumière du halo : noir = invisible (sinon, disques noirs sur le fond transparent)\n  diffuseColor.a = clamp(max(outgoingLight.r, max(outgoingLight.g, outgoingLight.b)), 0.0, 1.0); outgoingLight /= max(diffuseColor.a, 1e-3); }\n' : ';' + (/^sphere_0772a/.test(c.nom || '') ? ' outgoingLight += diffuseColor.rgb * 0.55;' : '') + ' }\n') +   // cristaux de Diancie : le jeu éteint leur lumière au repos, mais les éclaire par les reflets de son décor (comme Méga-Diancie, fresnel3D)
          '#include <opaque_fragment>');
    };
    mt.customProgramCacheKey = () => cleS + (plate ? '|spherePlate' : /^sphere_0772a/.test(c.nom || '') ? '|sphereDiamant' : '|sphere');
    // reflet brillant (cristaux de Diancie, métal de Melmetal) : le
    // convertisseur met tout en rugosité 0,8 (mat)
    if (mt.roughness !== undefined) mt.roughness = 0.3;
    mt.userData.spherePrete = true;
    mt.needsUpdate = true;
  }
}
// Shader « FresnelEffect » de Z-A (cristaux de Méga-Diancie, poings de
// glace de Méga-Crabominable) : couleur = BaseColorMap teintée par
// BaseColorLayer1 ; l'image fresnel (BaseColorMap1 : gemme taillée, glace)
// est lue selon l'angle de vue, comme un reflet, et mélangée entre
// FresnelAlphaMax (bords) et FresnelAlphaMin (face) ; rugosité du jeu.
// Le convertisseur rendait ces matériaux blancs et mats.
// Couleurs CHROMATIQUES de ces cristaux, lues dans les matériaux _rare de Z-A. La fusion normal +
// chromatique gardait celles du normal (gemme de Méga-Staross chromatique rouge au lieu de bleue).
// Clé : matériau | couleur normale ; sans effet dès que le fichier contient lui-même les bonnes.
const FRESNEL_CHROMATIQUE = {"body_c|0.521,0.026,0.048":{"BaseColor":[0.0408,0.0971,0.716],"BaseColorLayer1":[0.1021,0.5917,0.672],"EmissionColor":[0.0408,0.0971,0.716]},"body_b_01|0.896,0.021,0.037":{"BaseColor":[0.0561,0.1413,0.8388],"BaseColorLayer1":[0.215,0.25,1.0],"EmissionColor":[0.215,0.25,1.0]},"eye|0.791,0.000,0.070":{"BaseColor":[0.2423,0.5583,0.162],"BaseColorLayer1":[0.2423,0.5583,0.162]},"body_b_01|0.791,0.000,0.070":{"BaseColor":[0.2423,0.5583,0.162],"BaseColorLayer1":[0.2423,0.5583,0.162]},"body_b_03|0.138,0.533,0.076":{"BaseColor":[0.8714,0.2159,0.0648],"BaseColorLayer1":[0.8714,0.2159,0.0648]},"body_b_04|0.973,0.694,0.018":{"BaseColor":[0.1559,0.1559,0.159],"BaseColorLayer1":[0.1559,0.1559,0.159]},"body_b_02|0.000,0.356,0.761":{"BaseColor":[0.8308,0.6105,0.3763],"BaseColorLayer1":[0.8308,0.6105,0.3763]},"body_b_02|0.000,0.337,0.554":{"BaseColor":[0.0493,0.3905,0.5303],"BaseColorLayer1":[0.0493,0.3905,0.5303]},"body_b_01|0.710,0.471,0.135":{"BaseColor":[0.5542,0.3003,0.0548],"BaseColorLayer1":[0.5542,0.3003,0.0548]},"body_b_02|0.033,0.462,0.807":{"BaseColor":[0.1845,0.4287,0.584],"BaseColorLayer1":[0.1845,0.4287,0.584]},"body_a_00|0.286,0.289,0.325":{"FresnelAlphaMin":0.9,"BaseColor":[0.5473,0.65,0.65],"BaseColorLayer1":[0.5473,0.65,0.65]},"body_a_02|0.033,0.462,0.807":{"BaseColor":[0.1845,0.4287,0.584],"BaseColorLayer1":[0.1845,0.4287,0.584]},"body_b_01|0.672,0.768,0.839":{"BaseColor":[0.4508,0.5711,0.7991],"BaseColorLayer1":[0.4508,0.5711,0.7991]},"body_a_01|0.246,0.571,0.823":{"BaseColor":[0.2462,0.5711,0.8228],"BaseColorLayer1":[0.2462,0.5711,0.8228]}};
async function fresnel3D(v, gltf) {
  const T = v.THREE;
  const mats = new Set();
  gltf.scene.traverse((o) => {
    if (o.isMesh) for (const mt of Array.isArray(o.material) ? o.material : [o.material]) if (mt) mats.add(mt);
  });
  for (const mt of mats) {
    const ud = mt.userData || {};
    const pj = ud.parametres_jeu;
    if (ud.fresnelPret || !pj || typeof pj !== 'object') continue;
    if (!(pj.shaders || []).includes('FresnelEffect') || ud.cristal) continue;   // « cristal » : déjà fait par cristalReflets3D
    if (ud.os_cuit) { ud.fresnelPret = true; continue; }  // os et fissures déjà dans l'image du modèle (Méga-Oniglali)
    const cartes = ud.textures_jeu || [];
    const carte = (r) => cartes.find((x) => x.role === r && x.jeuTexture);
    const val = { ...(pj.valeurs || {}) }, coul = { ...(pj.couleurs || {}) };
    if (/_shiny$/.test(mt.name || '')) {
      const c = FRESNEL_CHROMATIQUE[mt.name.replace(/_shiny$/, '') + '|' +
        (coul.BaseColor || []).slice(0, 3).map((x) => x.toFixed(3)).join(',')];
      for (const k in c || {}) (Array.isArray(c[k]) ? coul : val)[k] = c[k];
    }
    const charge = async (c) => {
      if (!c) return null;
      try { const x = (await gltf.parser.getDependency('texture', c.jeuTexture.index)).clone();
        x.colorSpace = T.SRGBColorSpace; x.needsUpdate = true; return x; } catch (e) { return null; }
    };
    const base = await charge(carte('BaseColorMap'));
    const fres = await charge(carte('BaseColorMap1'));
    if (base) { base.wrapS = base.wrapT = T.RepeatWrapping; mt.map = base; }
    const c1 = coul.BaseColorLayer1 || [1, 1, 1];
    const k = val.LayerMaskScale1 != null ? +val.LayerMaskScale1 : 1;
    const teinte = new T.Color(1 + (c1[0] - 1) * k, 1 + (c1[1] - 1) * k, 1 + (c1[2] - 1) * k);
    // Méga-Ténéfix : son grand rubis est translucide et rose vif (HOME) ; en transparence, la teinte brute sort trop sombre
    if (/^pm0302_51/.test((carte('BaseColorMap') || {}).nom || '') && /^body_b_01$/.test(mt.name || '')) { teinte.setRGB(1, 0.07, 0.2); mt.depthWrite = false; }
    // deux teintes dans le jeu : BaseColor pour le fond, BaseColorLayer1 pour le reflet (gemme rouge de
    // Méga-Staross, boule arc-en-ciel de Méga-Dracolosse). Réservé à ces deux-là : les autres cristaux ont
    // été réglés et validés avec une seule teinte.
    const cle_ = ((carte('BaseColorMap') || {}).nom || '') + ' ' + ((carte('BaseColorMap1') || {}).nom || '');
    const deuxTeintes = /pm0(121|149|181)_51/.test(cle_) && coul.BaseColor;
    mt.color = deuxTeintes ? new T.Color(...coul.BaseColor.slice(0, 3)) : teinte;
    if (val.Roughness != null && mt.roughness !== undefined) mt.roughness = Math.max(0.15, +val.Roughness);
    // Méga-Oniglali : ici la 2e image n'est pas un reflet mais un masque du crâne (« rim_msk »), dessiné
    // sur les coordonnées du corps (parallaxe nulle). Enroulé comme un reflet, il donnait des marbrures
    // de métal liquide. Posé à plat : os blanc (EmissionColor), fissures sombres.
    const nomF = (carte('BaseColorMap1') || {}).nom || '';
    const plat = /_rim_msk/.test(nomF) && !((coul.ParallaxUVIntensity || [0])[0]);
    if (fres && plat) {
      fres.colorSpace = T.NoColorSpace; fres.wrapS = fres.wrapT = T.RepeatWrapping;
      const os_ = new T.Color(...(coul.EmissionColor || [1, 1, 1]).slice(0, 3));
      const aMin = val.FresnelAlphaMin != null ? +val.FresnelAlphaMin : 0.5;
      mt.onBeforeCompile = (sh) => {
        sh.uniforms.uFres = { value: fres }; sh.uniforms.uOs = { value: os_ };
        sh.fragmentShader = sh.fragmentShader
          .replace('#include <common>', '#include <common>\nuniform sampler2D uFres;\nuniform vec3 uOs;')
          .replace('#include <map_fragment>', '#include <map_fragment>\n' +
            'diffuseColor.rgb = mix(diffuseColor.rgb, uOs * texture2D(map, vMapUv).rgb, texture2D(uFres, vMapUv).r * ' + aMin.toFixed(3) + ');');
      };
      mt.customProgramCacheKey = () => 'fresnelPlat';
    } else if (fres) {
      const glaceOni = /^pm0362_51_00_fresnel_alb/.test(nomF);
      fres.wrapS = fres.wrapT = T.ClampToEdgeWrapping;
      // Terapagos (forme Normale) : l'étoile blanche du dessus de la carapace. Le reflet vert, à 80 %, la
      // recouvrait et la fondait dans la carapace : il n'en reste qu'un voile.
      const etoile = /^body_a_02(_shiny)?$/.test(mt.name || '') && /pm1130_11_/.test(cle_);
      const aMin = etoile ? 0.12 : val.FresnelAlphaMin != null ? +val.FresnelAlphaMin : 0.5;
      const aMax = etoile ? 0.12 : val.FresnelAlphaMax != null ? +val.FresnelAlphaMax : 0;
      const biais = val.FresnelAngleBias != null ? +val.FresnelAngleBias : 0.5;
      // Lumière des animations (eclairages3D) : ce nuanceur la remplaçait et elle ne s'affichait jamais (Méga-Alakazam, Méga-Staross,
      // Méga-Dracolosse, Méga-Diancie, Zygarde 10 %, Terapagos). Elle passe d'abord ; « lueur » : le jeu multiplie aussi le reflet.
      const ecl = mt.eclairages && Object.prototype.hasOwnProperty.call(mt, 'onBeforeCompile') ? mt.onBeforeCompile : null, cleE = ecl ? mt.customProgramCacheKey() : '';
      const forte = ecl ? (ud.eclairages || []).slice(0, 2).map((e, i) => (e.lueur ? ' + ' + (e.lueur - 1).toFixed(3) + ' * uEclP.' + 'xy'[i] : '')).join('') : '';
      const nomE = (mt.name || '').replace(/_shiny$/, ''), ext = (gltf.parser.json.animations || []).some((a) => a.extras && a.extras.extinction && a.extras.extinction[nomE]);
      if (ext) mt.extinction = { value: 0 };
      mt.onBeforeCompile = (sh, rd) => {
        if (ecl) ecl.call(mt, sh, rd);
        if (ext) sh.uniforms.uEteinte = mt.extinction;
        sh.uniforms.uFres = { value: fres };
        sh.uniforms.uFresTeinte = { value: deuxTeintes ? teinte.clone().multiplyScalar(+(val.EmissionIntensityLayer1 || 1)) : teinte };
        sh.fragmentShader = sh.fragmentShader
          .replace('#include <common>', '#include <common>\nuniform sampler2D uFres;\nuniform vec3 uFresTeinte;')
          .replace('#include <map_fragment>', '#include <map_fragment>\n' +
            '{ vec3 nF = normalize(vNormal); vec3 vF = normalize(vViewPosition);\n' +
            '  float face = pow(clamp(dot(nF, vF), 0.0, 1.0), ' + (biais * 2).toFixed(3) + ');\n' +
            '  float a = mix(' + aMax.toFixed(3) + ', ' + aMin.toFixed(3) + ', face);\n' +
            '  vec3 f = texture2D(uFres, vec2(nF.x * 0.5 + 0.5, 0.5 - nF.y * 0.5)).rgb * uFresTeinte' + (forte ? ' * max(0.0, 1.0' + forte + ')' : '') + ';\n' +
            // Méga-Oniglali : son image de glace est toute blanche ; posée telle quelle, elle effaçait les fissures de
            // la corne. Elle prend le dessin du corps, et la glace reçoit un éclat qui bouge avec la vue (métal 0,5)
            (glaceOni ? '  f *= pow(texture2D(map, vMapUv).rgb, vec3(2.5));\n' : '') +
            '  diffuseColor.rgb = mix(diffuseColor.rgb, f, a);' +
            (glaceOni ? '\n  vec3 hF = normalize(vec3(-0.35, 0.65, 0.7)); float eF = pow(max(dot(nF, hF), 0.0), 14.0), bF = pow(1.0 - clamp(dot(nF, vF), 0.0, 1.0), 2.5);\n' +
              '  diffuseColor.rgb += vec3(0.35, 0.75, 0.85) * eF * 0.75 + vec3(0.1, 0.55, 0.7) * bF * 0.55;' : '') + ' }')
          // cristaux lumineux (Méga-Diancie aussi éclatante que Diancie) : le jeu y ajoute les
          // reflets de son décor, absents ici
          .replace('#include <opaque_fragment>', 'outgoingLight += diffuseColor.rgb * ' + (deuxTeintes ? (0.3 * (val.EmissionIntensityLayer1 || 1)).toFixed(2) : '0.55') + (ext ? ' * (1.0 - uEteinte)' : '') + ';\n#include <opaque_fragment>');
        // éteinte : reflet moitié moins fort et couleur à 70 % (EmissionIntensityLayer1 2 puis 1, BaseColorMapSaturation 1 puis 0,7)
        if (ext) sh.fragmentShader = sh.fragmentShader.replace('#include <common>', '#include <common>\nuniform float uEteinte;')
          .replace('* uFresTeinte', '* uFresTeinte * (1.0 - 0.5 * uEteinte)')
          .replace('diffuseColor.rgb = mix(diffuseColor.rgb, f, a);', 'diffuseColor.rgb = mix(diffuseColor.rgb, f, a); diffuseColor.rgb = mix(diffuseColor.rgb, vec3(dot(diffuseColor.rgb, vec3(0.299, 0.587, 0.114))), 0.3 * uEteinte);');
      };
      // programme à part pour l'étoile : sinon three.js reprend celui de la carapace, avec ses réglages
      mt.customProgramCacheKey = () => (etoile ? 'fresnelEtoile' : glaceOni ? 'fresnelOni' : 'fresnel') + (ecl ? cleE + forte + (deuxTeintes ? '2' : '') : '') + (ext ? 'e' : '');
    }
    mt.userData.fresnelPret = true;
    mt.needsUpdate = true;
  }
}
const CELLULE = /^BodyUniran_Cell_/;   // Nucléos, Méios, Symbios : une seule épaisseur
const CORPS_PLEIN = 1.4;   // Spiritomb : rose du sprite HOME
// Coques (extras « coque » des convertisseurs : cellule de Spiritomb,
// prismes de Necrozma, corps de Zéroïde, coques d'Éthernatos...). Dans le
// jeu, une coque laisse voir l'intérieur du Pokémon mais jamais le décor
// derrière lui. Pochoir : toutes les autres parties du Pokémon marquent leur
// place (1) ; la coque est dessinée deux fois sur sa propre géométrie :
//  - opaque là où rien du Pokémon n'est derrière elle (pochoir ≠ 1) ;
//  - transparente, comme le fichier, par-dessus les parties marquées (= 1).
//  - une seule épaisseur : la profondeur de la coque est posée d'abord, puis seule sa face la plus
//    proche est peinte. Un doigt de Symbios devant son corps ne s'additionne plus avec lui.
//    Seulement pour ces cellules et Spiritomb : ailleurs (Vibraninf, Mélancolux), les lueurs s'éteignaient.
// Leurs lueurs passent après les coques et ne marquent pas le pochoir : selon l'angle, le tri de
// three.js les dessinait avant, et tout changeait de luminosité (Spiritomb).
function coques3D(v, gltf) {
  const T = v.THREE;
  const base3D = (o) => (Array.isArray(o.material) ? o.userData.matCoque : o.material);
  const fond3D = (mt) => { const f = new T.MeshBasicMaterial({ colorWrite: false, transparent: true, side: mt.side }); f.name = 'profondeur'; return f; };
  const calques3D = (o, base, L) => {
    const g = o.geometry, n = g.index ? g.index.count : g.attributes.position.count;
    g.clearGroups(); L.forEach((_m, i) => g.addGroup(0, n, i));
    o.userData.matCoque = base; o.material = L;
  };
  const fait3D = (o, b) => o.userData.matCoque === b && Array.isArray(o.material);   // la variante repose le matériau simple
  let aCoque = false, corps = null;
  gltf.scene.traverse((o) => {
    const b = o.isMesh && base3D(o), u = b && !Array.isArray(b) && b.userData;
    if (!u || !u.coque) return;
    aCoque = true;
    // coque que le jeu garde invisible (Spiritomb) : elle ne sert qu'à donner le fond du corps
    const j = u.parametres_jeu, val = j && j.val;
    if (/ura(_shiny)?$/.test(b.name) && val && val.ConstantAlpha === 0) corps = b;
  });
  gltf.scene.traverse((o) => {
    if (!o.isMesh) return;
    const b0 = base3D(o), u0 = b0 && !Array.isArray(b0) && b0.userData;
    // calques transparents de Perle Étincelante : ordre écrit par le convertisseur (Paras, Morphéo...)
    if (u0 && u0.parametres_jeu && u0.parametres_jeu.calque) o.renderOrder = Math.max(o.renderOrder, u0.parametres_jeu.calque / 100);
    if (corps && b0 && b0.name === corps.name) {           // fond du corps : profondeur seule
      if (!fait3D(o, b0)) { const f = fond3D(b0); f.transparent = false; calques3D(o, b0, [f]); }
      o.renderOrder = 2; return;
    }
    if (corps && b0 && b0.name === corps.name.replace('ura', '')) {   // le corps : plein, sans lueur
      if (!fait3D(o, b0)) {
        const m = corps.clone(); m.userData = {}; m.name = b0.name; m.transparent = false; m.depthWrite = false; m.color.setScalar(CORPS_PLEIN);
        calques3D(o, b0, [m]);
      }
      o.renderOrder = 1; return;
    }
    if (corps && b0 && /Ide00(_shiny)?$/.test(b0.name) && u0.coque) {   // son bras, dans la clé de voûte : plein aussi
      if (!fait3D(o, b0)) { const m = b0.clone(); m.userData = {}; m.transparent = false; m.depthWrite = true; m.color.setScalar(CORPS_PLEIN); calques3D(o, b0, [m]); }
      return;
    }
    if (corps && u0 && u0.coque) o.renderOrder = 3;
    if (aCoque && u0 && u0.melange === 'additif' && CELLULE.test(b0.name)) {
      o.renderOrder = Math.max(o.renderOrder, 1);
      b0.stencilWrite = false;
      if (u0.verre) {
        if (!fait3D(o, b0)) { b0.blending = T.AdditiveBlending; b0.transparent = true; calques3D(o, b0, [fond3D(b0), b0]); }
        return;
      }
      if (o.userData.matCoque) { o.material = b0; o.geometry.clearGroups(); delete o.userData.matCoque; }
      return;
    }
    // matériau du moment : celui que la variante vient de poser, sinon celui
    // que la coque a déjà doublé
    const base = Array.isArray(o.material) ? o.userData.matCoque : o.material;
    if (Array.isArray(base)) return;
    const coque = base && base.userData && base.userData.coque;
    if (!coque) {
      if (o.userData.matCoque) { o.material = o.userData.matCoque; o.geometry.clearGroups(); delete o.userData.matCoque; }
      for (const mt of Array.isArray(o.material) ? o.material : [o.material]) {
        if (!mt) continue;
        mt.stencilWrite = true; mt.stencilRef = 1;
        mt.stencilFunc = T.AlwaysStencilFunc; mt.stencilZPass = T.ReplaceStencilOp;
      }
      return;
    }
    // variante (normale ou chromatique) déjà faite pour ce matériau ?
    if (o.userData.matCoque === base && Array.isArray(o.material)) return;
    // calque qui apparaît par son opacité (Yveltal) : il se pose sur le corps, sans remplir de vide
    if (base.userData.opacite_au_repos !== undefined) {
      base.transparent = true; base.depthWrite = false;
      base.stencilWrite = true; base.stencilRef = 1;
      base.stencilFunc = T.AlwaysStencilFunc; base.stencilZPass = T.KeepStencilOp;
      return;
    }
    const plein = base.clone();
    plein.transparent = true;          // dessinée après les parties opaques
    plein.blending = T.NoBlending;      // opaque : le décor ne passe pas
    plein.depthWrite = true;
    plein.stencilWrite = true; plein.stencilRef = 1;
    plein.stencilFunc = T.NotEqualStencilFunc; plein.stencilFuncMask = 1;  // les autres bits : gaz3D
    plein.stencilZPass = T.KeepStencilOp;
    // « coque_alpha » (Corayôme) : sans ça, la partie pleine laissait le fond de l'écran s'ajouter : trop blanche
    if (base.userData.coque_alpha) plein.opacity = 1 / base.userData.coque_alpha;
    const voile = base.clone();
    voile.transparent = true;
    voile.depthWrite = false;
    voile.stencilWrite = true; voile.stencilRef = 1;
    voile.stencilFunc = T.EqualStencilFunc; voile.stencilFuncMask = 1;
    voile.stencilZPass = T.KeepStencilOp;
    // couronne de Sylveroy : sa profondeur aussi, sinon la peau Dynamax des pointes blanches passait à travers son bord
    const couronne = /^Body[BD]Inc(_shiny)?$/.test(base.name) && /^pm0986_/.test(((base.userData.textures_jeu || [])[0] || {}).nom || '');
    calques3D(o, base, corps || couronne || base.userData.coque_alpha || CELLULE.test(base.name) ? [fond3D(base), plein, voile] : [plein, voile]);
  });
}
// Cadre la caméra sur le Pokémon (pose d'attente, os compris).
function cadre3D(v, objet, action) {
  const THREE = v.THREE;
  // Sur toute l'animation d'attente (5 instants) : certains Pokémon s'y
  // déplacent beaucoup (Éthernatos) et sortaient du cadre.
  const duree = action ? action.getClip().duration : 0;
  const boite = new THREE.Box3();
  for (let k = 0; k < (duree > 0 ? 5 : 1); k++) {
    if (duree > 0) v.mixer.setTime(duree * k / 5);
    boite.union(boite3D(THREE, objet));
  }
  if (duree > 0) v.mixer.setTime(0);
  if (boite.isEmpty()) return;
  placeCamera3D(v, boite);
}
// Boîte des sommets réellement posés (os et morceaux cachés compris) :
// celle de three.js ignorait la pose et faisait un cadre 3 fois trop grand
// (Éthernatos). Un sommet sur quelques-uns suffit.
function boite3D(THREE, objet) {
  objet.updateMatrixWorld(true);
  const boite = new THREE.Box3();
  const p = new THREE.Vector3();
  objet.traverse((o) => {
    if (!o.isMesh || !o.visible || !o.geometry.attributes.position || o.userData.estAura) return;   // peau du Dynamax : la même forme, déjà comptée
    let cache = false;
    for (let x = o; x; x = x.parent) if (x.visible === false) cache = true;
    if (cache) return;
    if (o.isSkinnedMesh) o.skeleton.update();
    const nb = o.geometry.attributes.position.count;
    const pas = Math.max(1, Math.floor(nb / 4000));
    for (let i = 0; i < nb; i += pas) {
      o.getVertexPosition(i, p);  // repère du maillage, os et morphs appliqués
      p.applyMatrix4(o.matrixWorld);
      boite.expandByPoint(p);
    }
  });
  return boite;
}
function placeCamera3D(v, boite) {
  const THREE = v.THREE;
  // Mimiqui : les deux formes ont le même corps à la même échelle, mais la démasquée, tête tombée, est bien moins haute
  // et la caméra se rapprochait. Les deux prennent le cadre de la déguisée : seul le déguisement change à l'écran.
  if (v === VUE3D && /^0778_/.test(v.fichier || '')) { boite.min.set(-16.038, -0.004, -29.581); boite.max.set(33.918, 51.416, 16.475); }
  if (v === VUE3D && lieAuSol3D(v)) boite.min.y = Math.max(0, boite.min.y);   // cadré sur ce qui sort du sol
  const centre = boite.getCenter(new THREE.Vector3());
  const dim = boite.getSize(new THREE.Vector3());
  // Largeur et hauteur à l'écran, plus la moitié de la profondeur : les
  // parties les plus proches (tête d'Éthernatos tendue vers l'avant)
  // grossissent en perspective et doivent rentrer aussi.
  let demi = Math.max(dim.x, dim.y) / 2, fond = dim.z / 2, monte = dim.y;
  if (v === VUE3D && !cadreEntier3D(v)) {                   // Pokédex : centré sur le Pokémon, recul proportionnel au plateau
    const p = pieds3D(boite); centre.x = p.x; centre.z = p.z;
    monte = corps3D(v, boite); demi = monte / 2; fond = 0.3 * monte;
  }
  const dist = (demi / Math.tan(THREE.MathUtils.degToRad(v.camera.fov / 2)) + fond) * 1.08;
  v.camera.near = dist / 100;
  v.camera.far = dist * 100;
  v.camera.position.set(centre.x, centre.y + monte * 0.08, centre.z + dist);
  v.camera.lookAt(centre);
  v.camera.updateProjectionMatrix();
  v.cadrage = { centre, position: v.camera.position.clone(), taille: Math.max(dim.x, dim.y, dim.z) };  // lu par placeVue3D
  if (v === VUE3D) posePlateau3D(v, boite);
}
// Charmilly : 63 formes (9 laits x 7 sucres, rangées par lait) mais 9
// fichiers seulement, un par lait (paquets pm0925_11..19 d'Épée : couleur
// de la crème et des yeux). Le sucre n'est pas un fichier : le modèle
// contient les 7 sucres, chacun avec ses yeux et sa ligne de bouche, et 9
// bouches (une par lait) ; le jeu n'en montre qu'un de chaque.
const CHARMILLY_SUCRES = ['Strawberry', 'Blueberry', 'Heart', 'Star', 'Clover', 'Flower', 'Ribbon'];
const CHARMILLY_BOUCHES = ['Cream', 'Pink', 'Green', 'Blue', 'Yellow', 'White', 'CreamPink', 'Brown', 'MultiColor'];
function formeFichier3D(n, forme) {
  if (n === 1017 && forme >= 4 && forme <= 7) return forme - 4;  // Ogerpon téracristal
  if (n === 716) return 0;  // Xerneas paisible et déchaîné : un seul fichier, bois éteints ou allumés
  return n === 869 ? Math.floor(forme / 7) : forme;
}
// Ogerpon téracristallisé (formes 4 à 7) : le jeu n'a pas de modèle à part
// (paquets pm1120_15_00..18_00 : icônes, réglages et points d'effet
// seulement) ; il reprend le modèle du masque avec la peau de cristal du
// type du masque : Turquoise Plante, Fontaine Eau, Foyer Feu, Roc Roche.
// Pas de lustre (supposé : le masque se cristallise à sa place).
const OGERPON_TERA = ['Plante', 'Eau', 'Feu', 'Roche'];
function teraForce3D(n, forme) {
  return n === 1017 && forme >= 4 && forme <= 7 ? OGERPON_TERA[forme - 4] : '';
}
// v.teraCombat : Pokémon du moteur de combat (type pris pendant le combat)
function typeTera3D(v) { return (v && v.teraCombat) || (v && v.teraForce) || (v && v.terapagosStellaire ? 'Stellaire' : ''); }  // Terapagos Stellaire : lustre toujours là (jeu, HOME)
//  // Pokédex : plus de choix libre
// Masque téracristal d'Ogerpon : 2e partie du maillage du masque
// (body_b_mesh), matériau « body_d_0N » (texture de cristal irisé à
// facettes body_d_alb + relief body_d_nrm), à la fin du modèle Violet.
// C'est une couche d'éclats de cristal posée PAR-DESSUS le masque normal
// (body_b), qui reste affiché. Affichée sur les 8 formes : elle porte l'étoile du
// front, le blanc des yeux, les larmes et les dents (vérifié sur les sprites HOME).
// Couleur de la CAPE d'Ogerpon selon le masque (sprites HOME : verte,
// bleue, rouge, gris foncé). Elle n'est dans aucune donnée du modèle
// (textures, matériau, animations de matériau identiques pour les 4
// formes) : le jeu l'applique lui-même selon l'objet tenu. On la refait en
// décalant la teinte de la cape (matériau body_a_02) : [décalage de teinte
// en tours, facteur de saturation, facteur de luminosité].
// Trois pans dans la texture (vert, vert olive, vert pâle) ; leur couleur pour chaque masque, relevée sur les
// sprites HOME. (Avant : un seul décalage de teinte, qui donnait du violet et du rose au Fourneau.)
const CAPES_OGERPON = [null, [[0, 112, 208], [56, 200, 240], [190, 204, 224]], [[200, 48, 38], [142, 28, 34], [226, 200, 64]], [[84, 100, 112], [48, 48, 48], [116, 122, 122]]];
// matériau d'origine de chaque cape (table à part : three.js copie
// userData en JSON au clonage, une référence au matériau y bouclerait)
const CAPE_ORIGINES = new WeakMap();
function capeOgerpon3D(racine, masque) {
  const lin = (x) => Math.pow(x / 255, 2.2), ton = (c, ref) => `vec3(${c.map((x) => lin(x).toFixed(4)).join(', ')}) * (mx / ${ref.toFixed(3)})`;
  const r = CAPES_OGERPON[masque];
  racine.traverse((o) => {
    if (!o.isMesh) return;
    const mats = Array.isArray(o.material) ? o.material : [o.material];
    mats.forEach((mt, i) => {
      if (!mt || !/^body_a_02/.test(mt.name || '')) return;
      const base = CAPE_ORIGINES.get(mt) || mt;
      let m2 = base;
      if (r) {
        m2 = base.clone();
        CAPE_ORIGINES.set(m2, base);
        // gardée en texte : la peau Téracristal remplace le matériau et doit la réappliquer
        // (sans cela, la cape redevenait verte sous les quatre masques Téra)
        m2.userData.teinteCape = '{ vec3 c = diffuseColor.rgb; float mx = max(c.r, max(c.g, c.b)), mn = min(c.r, min(c.g, c.b)), d = mx - mn;\n' +
            '  float h = 0.0; if (d > 1e-5) { h = mx == c.r ? mod((c.g - c.b) / d, 6.0) : mx == c.g ? (c.b - c.r) / d + 2.0 : (c.r - c.g) / d + 4.0; h /= 6.0; }\n' +
            '  float s = mx > 0.0 ? d / mx : 0.0;\n' +
            // pâle : peu saturé ; olive : teinte tirant vers le jaune ; l'éclairage de la texture est gardé (mx)
            '  float pale = 1.0 - smoothstep(0.74, 0.86, s), olive = (1.0 - pale) * (1.0 - smoothstep(0.312, 0.335, h));\n' +
            '  // capuchon et coutures (gris) : laissés tels quels\n  diffuseColor.rgb = mix(diffuseColor.rgb, ' + ton(r[0], 0.376) + ' * (1.0 - pale - olive) + ' + ton(r[1], 0.262) + ' * olive + ' + ton(r[2], 0.783) + ' * pale, smoothstep(0.28, 0.5, s)); }';
        m2.userData.cleCape = 'cape' + masque;
        const glsl = m2.userData.teinteCape;
        m2.onBeforeCompile = (sh) => {
          sh.fragmentShader = sh.fragmentShader.replace('#include <map_fragment>', '#include <map_fragment>\n' + glsl);
        };
        m2.customProgramCacheKey = () => 'cape' + masque;
      }
      if (Array.isArray(o.material)) o.material[i] = m2; else o.material = m2;
    });
  });
}
function masqueOgerpon3D(racine, tera) {
  racine.traverse((o) => {
    if (!o.isMesh) return;
    const nm = ((Array.isArray(o.material) ? o.material[0] : o.material) || {}).name || '';
    // éclats irisés du masque (étoile du front, blanc des yeux, larmes, dents) : les
    // sprites HOME les montrent aussi HORS Téra. En Téra, le masque entier est remplacé.
    if (/^body_d_0\d/.test(nm)) o.visible = true;
  });
}
// Méga-Nigirigon : disposition des trois Nigirigon écrite dans les fichiers
// par l'assembleur (POSES_FORMES de assembler_chimere.py, une chimère par forme).
// Couleur des yeux selon le sucre : bandes de la texture « Eye_lyc » du jeu,
// dans l'ordre des sucres (Fraise rouge ... Ruban violet).
const CHARMILLY_YEUX = ['#f46279', '#0074c8', '#e9869a', '#fce121', '#478c2c', '#ec7723', '#b287ba'];
// ligne de bouche (« MouthLine_lyc ») : une bande par sucre, même ordre
const CHARMILLY_LIGNE = ['#e66b80', '#2c90cd', '#de8fa1', '#e6d726', '#5da63e', '#e68a39', '#c89dcd'];
// ombre de bouche (« MouthSdw_lyc ») : teintes des laits, rangées comme
// CHARMILLY_BOUCHES (Vanille et Mélange Ruby : le rose ; Salé : bleu-blanc)
const CHARMILLY_OMBRE = ['#ecc7de', '#ecc7de', '#c0e0b8', '#aad7e1', '#ece591', '#c3dae6', '#ecc7de', '#e1ca9c', '#e3dda5'];
async function morceauxDeForme3D(n, forme, objet, gltf) {
  if (n !== 869) return;
  const sucre = CHARMILLY_SUCRES[forme % 7], bouche = CHARMILLY_BOUCHES[Math.floor(forme / 7)] || 'Cream';
  // three.js renomme en « _1 » les maillages qui portent le nom d'un autre nœud
  const reS = new RegExp('_(' + CHARMILLY_SUCRES.join('|') + ')(Eye|MouthLine)?Skin(_\\d+)?$');
  const reB = new RegExp('_(' + CHARMILLY_BOUCHES.join('|') + ')MouthSkin(_\\d+)?$');
  const yeux = [];
  objet.traverse((o) => {
    const s = reS.exec(o.name || ''), b = reB.exec(o.name || '');
    if (s) { o.visible = s[1] === sucre; if ((s[2] === 'Eye' || s[2] === 'MouthLine') && o.isMesh) yeux.push(o); }
    else if (b) { o.visible = b[1] === bouche; if (o.isMesh) yeux.push(o); }
  });
  // Œil, ligne et ombre de bouche : dessin « Col0Tex » (planche de formes,
  // avec alpha) MULTIPLIÉ par une couleur (LayerCalcMulti) : celle du sucre
  // pour l'œil et la ligne de bouche, celle du lait pour l'ombre. Le
  // convertisseur les prenait pour des lueurs à deux couches : bandes de
  // couleur en lumière additive (yeux sans pupille, rectangle blanc).
  if (!gltf) return;
  for (const o of yeux) {
    // couche de couleur opaque « _iris » des fichiers d'Épée v33 à v35 : elle cachait la peau
    // autour des yeux et de la bouche (bande rose). La couleur est déjà appliquée ci-dessous.
    if (!Array.isArray(o.material) && /_iris(_shiny)?$/.test((o.material && o.material.name) || '')) { o.visible = false; continue; }
    for (const mt of Array.isArray(o.material) ? o.material : [o.material]) {
      if (!mt) continue;
      if (!mt.userData.oeilCharmilly) {
        const c = (mt.userData.textures_jeu || []).find((x) => x.role === 'Col0Tex' && x.jeuTexture);
        if (!c) continue;
        try {
          const tex = (await gltf.parser.getDependency('texture', c.jeuTexture.index)).clone();
          tex.colorSpace = THREE_SRGB(mt);
          // répétition : celle du jeu (échantillonneur du fichier)
          tex.needsUpdate = true;
          mt.map = tex;
        } catch (e) { continue; }
        mt.emissiveMap = null;
        mt.userData.oeilCharmilly = true;
      }
      mt.blending = 1;  // mélange normal, pas additif
      mt.transparent = true;
      mt.depthWrite = false;
      const nm = (mt.name || '').replace(/_shiny$/, '');
      const coul = nm === 'AMouth' ? CHARMILLY_OMBRE[Math.floor(forme / 7)] : nm === 'BMouth' ? CHARMILLY_LIGNE[forme % 7] : CHARMILLY_YEUX[forme % 7];
      if (mt.color && coul) mt.color.set(coul);
      mt.needsUpdate = true;
    }
  }
}
const THREE_SRGB = () => 'srgb';
// Comme dans le jeu, le Pokémon ne glisse pas sur le terrain : il disparaît
// et réapparaît en grandissant à sa nouvelle place.
// Sans os « EffGcloud01 » (modèles 7G, 9G, Z-A) : le nuage du Dynamax
// s'accroche à l'os de la tête, mais pas à son pivot, qui est parfois au
// milieu du corps (Fort-Ivoire). Le point voulu est au-dessus des yeux, au
// sommet du crâne (cornes et oreilles comprises) ; il est gardé dans le repère
// de l'os, donc il suit ses mouvements. Plusieurs têtes : le milieu. Pas de
// tête (Foretress, Hurle-Queue...) : l'os du corps.
function cbtTete(p) {
  const T = p.THREE, objet = p.objet, os = [], yeux = [];
  objet.updateMatrixWorld(true);
  objet.traverse((o) => {
    if (!o.isBone) return;
    if (/^head(_[a-d])?(_0?1)?$/i.test(o.name)) os.push(o);
    if (/eye/i.test(o.name) && !/brow/i.test(o.name)) yeux.push(o.getWorldPosition(new T.Vector3()));
  });
  if (!os.length) objet.traverse((o) => { if (o.isBone && !os.length && /^(waist|spine)$/i.test(o.name)) os.push(o); });
  if (!os.length) return null;
  const siens = new Set();
  for (const o of os) o.traverse((x) => siens.add(x));
  const points = [];
  objet.traverse((o) => {
    if (!o.isSkinnedMesh) return;
    for (let x = o; x; x = x.parent) if (x.visible === false) return;
    o.skeleton.update();
    const j = o.geometry.attributes.skinIndex, w = o.geometry.attributes.skinWeight, n = j.count, pas = Math.max(1, Math.floor(n / 4000));
    for (let i = 0; i < n; i += pas) {
      let k = 0;
      for (let c = 1; c < 4; c++) if (w.getComponent(i, c) > w.getComponent(i, k)) k = c;
      if (siens.has(o.skeleton.bones[j.getComponent(i, k)])) points.push(o.getVertexPosition(i, new T.Vector3()).applyMatrix4(o.matrixWorld));
    }
  });
  if (!points.length) return null;
  const milieu = (l) => l.reduce((m, q) => m.add(q), new T.Vector3()).divideScalar(l.length);
  const centre = milieu(yeux.length ? yeux : points);
  // sommet pris près des yeux seulement (d'avant en arrière), pas sur le dos
  const pres = points.filter((q) => Math.abs(q.z - centre.z) < 0.2 * p.largeBase);
  const haut = (pres.length ? pres : points).reduce((y, q) => Math.max(y, q.y), -Infinity);
  const point = new T.Vector3(centre.x, haut, centre.z);
  return os.map((o) => ({ os: o, local: o.worldToLocal(point.clone()) }));
}
// Peau du Dynamax / Gigamax, calée sur deux captures d'Épée (Torgamord et Pyrobut Gigamax) : la peau garde ses couleurs.
// Une lumière rose s'AJOUTE sur les bords (violette vers le haut, saumon vers le bas), le dessus prend une ombre bleu
// nuit (le jeu éclaire les géants par en dessous), et un trait rouge souligne les contours. Les courants d'énergie viennent
// du shader du jeu (energieDynamax). Coques posées sur chaque maillage (même géométrie, mêmes os). Bleu pour Sylveroi (n° 898).
const CBT_AURA_DYN = { rouge: { trait: [0.80, 0.012, 0.10], haut: [1.0, 0.07, 0.55], bas: [1.0, 0.20, 0.32], ombre: [0.006, 0.014, 0.075] },
  bleu: { trait: [0.02, 0.10, 0.75], haut: [0.18, 0.30, 1.0], bas: [0.10, 0.55, 1.0], ombre: [0.006, 0.012, 0.13] }, temps: { value: 0 } };
// Énergie du Dynamax : formule du shader d'Épée, laissée en clair dans l'archive de chaque géant (gpokemon/pmXXXX.gfpak) :
//   couleur x (1 + EffectColor01 x (1 - 2,25 x N.y) x éclairs)
// EffectColor01 = magenta (1, 0, 1) ; éclairs = « projection_effect_col » (g_effect.gfpak), projetée sur l'écran 8 x 5 fois
// et glissée selon l'angle de vue (Sin01). Passe à part : elle multiplie ce qui est déjà dessiné.
// La vitesse n'est pas dans les fichiers (réglée par le programme du jeu) : Sin01 avance doucement.
let ENERGIE_DYN = null;
function energieDynamax(T, bleu) {
  if (!ENERGIE_DYN) {
    ENERGIE_DYN = new T.TextureLoader().load(DOSSIER_EFFETS + 'energie_dynamax.png', undefined, undefined, () => {});
    ENERGIE_DYN.wrapS = ENERGIE_DYN.wrapT = T.RepeatWrapping; ENERGIE_DYN.colorSpace = T.SRGBColorSpace; ENERGIE_DYN.anisotropy = 4;
  }
  const m = new T.MeshBasicMaterial({ color: 0x000000, transparent: true, depthWrite: false, blending: T.CustomBlending, blendSrc: T.DstColorFactor, blendDst: T.OneFactor, blendSrcAlpha: T.ZeroFactor, blendDstAlpha: T.OneFactor });
  m.onBeforeCompile = (sh) => {
    Object.assign(sh.uniforms, { uTemps: CBT_AURA_DYN.temps, uEclairs: { value: ENERGIE_DYN } });
    sh.vertexShader = sh.vertexShader.replace('#include <common>', '#include <common>\nvarying vec3 vNormE; varying vec3 vVueE; varying vec4 vEcranE;')
      .replace('#include <project_vertex>', `#include <project_vertex>
#ifdef USE_SKINNING
  vNormE = normalMatrix * objectNormal;
#else
  vNormE = normalMatrix * normal;
#endif
vVueE = -mvPosition.xyz; vEcranE = gl_Position;`);
    sh.fragmentShader = sh.fragmentShader.replace('#include <common>', '#include <common>\nuniform float uTemps; uniform sampler2D uEclairs; varying vec3 vNormE; varying vec3 vVueE; varying vec4 vEcranE;')
      .replace('#include <colorspace_fragment>', `
vec3 nE = normalize(vNormE); float vE = clamp(dot(nE, normalize(vVueE)), 0.0, 1.0);
vec2 eE = vEcranE.xy / vEcranE.w * 0.5 + 0.5, dE = vec2(dFdx(eE.x), dFdy(eE.y));
vec2 uvE = vec2(eE.x * 4.5 * abs(dE.y / max(abs(dE.x), 1e-7)), eE.y * 5.0 + vE * vE * (vE + sin(4.0 + uTemps * 0.35)));
vec3 forceE = clamp(${bleu ? 'vec3(0.0, 0.45, 1.0)' : 'vec3(1.0, 0.0, 1.0)'} * (1.0 - 2.25 * inverseTransformDirection(nE, viewMatrix).y), 0.0, 1.0) * texture2D(uEclairs, uvE).rgb;
gl_FragColor = vec4(pow(1.0 + forceE, vec3(0.4545)) - 1.0, 1.0);   // l'image est déjà en sRGB : même produit qu'en lumière linéaire`);
  };
  m.customProgramCacheKey = () => 'energieDyn' + (bleu ? 'b' : 'r');
  return m;
}
function cbtAuraDynamax(p, oui) {
  if (!p || !p.objet) return;
  if (p.auraDyn) { for (const m of p.auraDyn) m.removeFromParent(); p.auraDyn = null; }
  if (!oui) return;
  const T = p.THREE, num = (p.info || cbtInfoEspece(p.espece) || [0])[0];   // info : Pokédex
  const C = num === 898 ? CBT_AURA_DYN.bleu : CBT_AURA_DYN.rouge, c = C.trait, v3 = (l) => 'vec3(' + l.map((x) => x.toFixed(4)).join(',') + ')';
  // mélange « prémultiplié » : la couleur s'ajoute, l'alpha assombrit ce qu'il y a dessous
  const habille = (mat, force) => {
    Object.assign(mat, { transparent: true, depthWrite: false, blending: T.CustomBlending, blendSrc: T.OneFactor, blendDst: T.OneMinusSrcAlphaFactor, blendSrcAlpha: T.ZeroFactor, blendDstAlpha: T.OneFactor });
    mat.onBeforeCompile = (sh) => {
      sh.uniforms.uTemps = CBT_AURA_DYN.temps;
      sh.vertexShader = sh.vertexShader.replace('#include <common>', '#include <common>\nvarying vec3 vNormAura;\nvarying vec3 vVueAura;')
        .replace('#include <project_vertex>', '#include <project_vertex>\n  vNormAura = normalize(normalMatrix * objectNormal);\n  vVueAura = -mvPosition.xyz;');
      sh.fragmentShader = sh.fragmentShader.replace('#include <common>', `#include <common>
uniform float uTemps; varying vec3 vNormAura; varying vec3 vVueAura;`)
        .replace('#include <opaque_fragment>', `
vec3 nA = normalize(vNormAura), vA = normalize(vVueAura); if (dot(nA, vA) < 0.0) nA = -nA;
float bordA = 1.0 - clamp(dot(nA, vA), 0.0, 1.0), hautA = inverseTransformDirection(nA, viewMatrix).y;
float lueurA = (0.85 * smoothstep(0.42, 1.0, bordA) + 0.35 * pow(bordA, 6.0)) * (0.94 + 0.06 * sin(uTemps * 3.0)) * ${force.toFixed(2)};
float ombreA = smoothstep(0.05, 0.75, hautA) * 0.62 * (1.0 - smoothstep(0.55, 0.9, bordA)) * ${force < 1 ? '0.0' : '1.0'};
outgoingLight = mix(${v3(C.bas)}, ${v3(C.haut)}, smoothstep(-0.5, 0.45, hautA)) * lueurA + ${v3(C.ombre)} * ombreA;
diffuseColor.a = clamp(ombreA + 0.85 * lueurA, 0.0, 1.0);
#include <opaque_fragment>`);
    };
    return mat;
  };
  const cle = num === 898 ? 'b' : 'r', energie = energieDynamax(T, num === 898);
  const mat = habille(new T.MeshBasicMaterial({ color: 0x000000 }), 1), matFeu = habille(new T.MeshBasicMaterial({ color: 0x000000 }), 0.12);  // boule de feu de Pyrobut : presque rien
  mat.customProgramCacheKey = () => 'auraDyn' + cle; matFeu.customProgramCacheKey = () => 'auraDynFeu' + cle;
  // trait rouge des contours : la même forme retournée, élargie d'un pixel et demi à l'écran
  const trait = new T.MeshBasicMaterial({ color: new T.Color(c[0], c[1], c[2]), side: T.BackSide });
  trait.onBeforeCompile = (sh) => {
    sh.uniforms.uEcranA = { value: p.ecranAura = p.ecranAura || new T.Vector2(900, 900) };
    sh.vertexShader = sh.vertexShader.replace('#include <common>', '#include <common>\nuniform vec2 uEcranA;')
      // MeshBasicMaterial ne calcule la normale que pour les maillages à os
      .replace('#include <project_vertex>', `#include <project_vertex>
#ifdef USE_SKINNING
  vec3 nT = objectNormal;
#else
  vec3 nT = normal;
#endif
vec2 eT = (projectionMatrix * vec4(normalize(normalMatrix * nT), 0.0)).xy;
gl_Position.xy += normalize(eT + 1e-6) * 3.0 / uEcranA * gl_Position.w;
gl_Position.z += 0.0004 * gl_Position.w;`);
  };
  trait.customProgramCacheKey = () => 'auraDynTrait';
  // matière découpée (grains de poussière autour de l'anneau de Dunaconda : image presque toute transparente) : la peau
  // rouge suit la même découpe ; sinon elle remplissait tout le support, un grand disque rouge plein
  // Flammes (Scolocendre, Pyrobut...) : même masque animé que la flamme. Rouge plein sur un liseré de quelques pixels
  // autour, à peine teinté dedans, comme sur HOME.
  const peauFeu = (m, F) => {
    const f = new T.MeshBasicMaterial({ color: 0x000000, transparent: true, depthWrite: false, side: T.DoubleSide });
    f.onBeforeCompile = (sh) => {
      Object.assign(sh.uniforms, { uCouleur: { value: new T.Color(c[0], c[1], c[2]) }, uMasque0: { value: F.t0 }, uMasque1: { value: F.t1 || F.t0 }, uTempsFeu: F.temps });
      sh.vertexShader = sh.vertexShader.replace('#include <common>', '#include <common>\n#ifndef USE_UV1\nattribute vec2 uv1;\n#endif\n#ifndef USE_UV3\nattribute vec2 uv3;\n#endif\nvarying vec2 vUvM0, vUvM1;')
        .replace('#include <uv_vertex>', `#include <uv_vertex>\nvUvM0 = uv1; vUvM1 = ${F.uv};`);
      const g = (u) => `texture2DGradEXT(uMasque${u}, m${u}, gx${u}, gy${u}).r`;
      sh.fragmentShader = sh.fragmentShader.replace('#include <common>', `#include <common>
uniform vec3 uCouleur; uniform sampler2D uMasque0, uMasque1; uniform float uTempsFeu; varying vec2 vUvM0, vUvM1;
float masqueFeu(vec2 e, vec2 gx0, vec2 gy0, vec2 gx1, vec2 gy1) {
vec2 p0 = vUvM0 + gx0 * e.x + gy0 * e.y, p1 = vUvM1 + gx1 * e.x + gy1 * e.y;
// au bord du ruban, la case voisine de l'image n'est pas la flamme : elle dessinait un second contour
if (floor(p0) != floor(vUvM0)${F.t1 ? ' || floor(p1) != floor(vUvM1)' : ''}) return 0.0;
vec2 m0 = p0 + ${F.d0}, m1 = p1 + ${F.d1};
return ${F.t1 ? (F.produit ? g(0) + ' * ' + g(1) : `max(${g(0)}, ${g(1)})`) : g(0)};
}`).replace('#include <opaque_fragment>', `
vec2 gx0 = dFdx(vUvM0), gy0 = dFdy(vUvM0), gx1 = dFdx(vUvM1), gy1 = dFdy(vUvM1);
float dedans = step(${(m.alphaTest || 0.5).toFixed(3)}, masqueFeu(vec2(0.0), gx0, gy0, gx1, gy1)), autour = 0.0;
for (int i = 0; i < 12; i++) { float a = float(i) * 0.5236; autour = max(autour, masqueFeu(vec2(cos(a), sin(a)) * 1.8, gx0, gy0, gx1, gy1)); }
if (max(dedans, step(${(m.alphaTest || 0.5).toFixed(3)}, autour)) < 0.5) discard;
outgoingLight = uCouleur; diffuseColor.a = mix(0.95, 0.03, dedans);
#include <opaque_fragment>`);
    };
    f.customProgramCacheKey = () => 'auraFeu' + m.uuid;
    return f;
  };
  // couronne de Sylveroy : translucide, elle s'allume (rugissement, attaques) ; bord lumineux, mais pas l'ombre du dessus
  const matCouronne = habille(new T.MeshBasicMaterial({ color: 0x000000 }), 0.8);
  matCouronne.customProgramCacheKey = () => 'auraDynCouronne' + cle;
  const decoupes = new Map(), peauDe = (o) => {
    const m = (num === 898 && o.userData.matCoque) || (Array.isArray(o.material) ? o.material[0] : o.material);
    if (num === 898 && m && (m.userData || {}).coque && /^Body[BD]Inc/.test(m.name || '')) return matCouronne;
    if (m && FEU_MASQUES.has(m)) {
      if (!decoupes.has(m)) decoupes.set(m, peauFeu(m, FEU_MASQUES.get(m)));
      return decoupes.get(m);
    }
    const uf = (m && m.userData) || {};
    const feu = !!m && (/^fire/i.test(m.name || '') || uf.flamme || uf.feu || uf.meches || (m.emissiveMap && (uf.lumiere_melange || (uf.coque && num !== 898))));
    if (feu && !(m.alphaTest > 0 && m.map)) return matFeu;   // le feu éclaire par lui-même : pas d'ombre
    if (!m || !(m.alphaTest > 0) || !m.map) return mat;
    if (!decoupes.has(m)) {
      const d = habille(new T.MeshBasicMaterial({ color: 0x000000, map: m.map, alphaTest: m.alphaTest, side: m.side }), feu ? 0.12 : 1);
      d.customProgramCacheKey = () => 'auraDynDecoupe' + cle + (feu ? 'F' : '');
      decoupes.set(m, d);
    }
    return decoupes.get(m);
  };
  p.auraDyn = [];
  const cibles = [];
  // Une seule couche de peau (et d'énergie) par pixel. Un œil est dessiné en deux fois au même endroit (l'iris, puis l'œil
  // troué par-dessus) : la peau s'y posait deux fois, d'où un rectangle plus foncé autour. Pochoir : le premier passage
  // marque le pixel, les suivants sont refusés. Bits 4-5 : peau ; 6-7 : énergie ; valeur par camp (deux géants en combat).
  const camp = ((p.cote || 0) % 3) + 1;
  const gaz = new Set();                                       // le gaz (gaz3D) prend les bits 1 et suivants, un par nuage
  p.objet.traverse((o) => { if (o.isMesh && !Array.isArray(o.material) && o.material && o.material.userData.gaz_masque) gaz.add(o.material.userData.gaz_masque.coeur); });
  const uneFois = (m, bit) => {
    if (!m || m.userData.uneFois || gaz.size > 3) return m;
    m.userData.uneFois = true; m.stencilWrite = true; m.stencilRef = camp << bit; m.stencilFuncMask = m.stencilWriteMask = 3 << bit;
    m.stencilFunc = T.NotEqualStencilFunc; m.stencilFail = m.stencilZFail = T.KeepStencilOp; m.stencilZPass = T.ReplaceStencilOp;
    return m;
  };
  uneFois(energie, 6);
  // Pas de peau sur les lumières (matières additives : portée et étoiles de Lokhlass, dont la fiche
  // du jeu n'a pas de couleur Dynamax) : elle les doublait et teintait tout leur carré. Ses cristaux
  // restent blancs aussi, comme dans les raids.
  const lumiere = (o) => { const m = Array.isArray(o.material) ? o.material[0] : o.material, u = (m && m.userData) || {}, c = (u.parametres_jeu || {}).col;
    return !!m && ((m.blending === T.AdditiveBlending && !!c && !c.EffectColor01) || (num === 131 && /^BodyF/.test(m.name || ''))); };
  // intérieur vu à travers une fenêtre (pistil de la couronne de Sylveroy) : la peau est sur la coque, pas dedans. Elle
  // dessinait un second contour dans la couronne et cachait le pistil.
  const dedans = (o) => /_interieur(_shiny)?$/.test(((Array.isArray(o.material) ? o.material[0] : o.material) || {}).name || '');
  p.objet.traverse((o) => { if (o.isMesh && !o.userData.estAura && !estGaz3D(o) && !lumiere(o) && !dedans(o)) cibles.push(o); });
  p.objet.traverse((o) => { if (o.isMesh && !o.userData.estAura && lumiere(o)) o.renderOrder = 6; });  // dessinées après la peau, sinon elle les couvrait
  for (const o of cibles) {
    let m;
    if (o.isSkinnedMesh) {
      m = new T.SkinnedMesh(o.geometry, uneFois(peauDe(o), 4));
      m.bind(o.skeleton, o.bindMatrix);
      m.bindMode = o.bindMode;
      m.position.copy(o.position); m.quaternion.copy(o.quaternion); m.scale.copy(o.scale);
      o.parent.add(m);
    } else { m = new T.Mesh(o.geometry, uneFois(peauDe(o), 4)); o.add(m); }
    // pièces déformées par « morph targets » (cornes, coquilles, chaînes de Pêchaminus...) :
    // la coque partage leurs poids, sinon elle gardait la forme de départ du fichier
    if (o.morphTargetInfluences) { m.morphTargetInfluences = o.morphTargetInfluences; m.morphTargetDictionary = o.morphTargetDictionary; }
    m.userData.estAura = true; m.renderOrder = 5; m.frustumCulled = false;
    m.onBeforeRender = () => { m.visible = o.visible; };
    p.auraDyn.push(m);
    const mo = (num === 898 && o.userData.matCoque) || (Array.isArray(o.material) ? o.material[0] : o.material);
    if (mo && (!mo.transparent || (num === 898 && (mo.userData || {}).coque && /^Body[BD]Inc/.test(mo.name || ''))) && !(mo.alphaTest > 0) && !FEU_MASQUES.has(mo) && mo.side !== T.BackSide) {   // trait : peau pleine seulement
      const l = m.clone(); l.material = trait;
      if (o.isSkinnedMesh) l.bind(o.skeleton, o.bindMatrix);
      if (o.morphTargetInfluences) { l.morphTargetInfluences = o.morphTargetInfluences; l.morphTargetDictionary = o.morphTargetDictionary; }
      if (energie.map !== undefined) {
        const e = l.clone(); e.material = energie;
        if (o.isSkinnedMesh) e.bind(o.skeleton, o.bindMatrix);
        if (o.morphTargetInfluences) { e.morphTargetInfluences = o.morphTargetInfluences; e.morphTargetDictionary = o.morphTargetDictionary; }
        e.renderOrder = 5.5; e.onBeforeRender = () => { e.visible = o.visible; };
        m.parent.add(e); p.auraDyn.push(e);
      }
      l.renderOrder = 0;
      l.onBeforeRender = (rd) => { rd.getDrawingBufferSize(p.ecranAura = p.ecranAura || new T.Vector2()); l.visible = o.visible; };
      m.parent.add(l); p.auraDyn.push(l);
    }
  }
}
// Ordre de confiance (22/12/2026) : les animations du jeu du modèle, faites
// pour son squelette, puis Épée et BDSP. Celles de Légendes Z-A passent en
// dernier : transférées sur un autre squelette, elles se déforment
// (Dracaufeu : 66,7 % des os retrouvés).
// Animations « loop01 » / « loop02 » (Magearna Couleur du Passé Méga, Terapagos Téracristal
// et Stellaire, Éthernatos et Éthernatos Infinimax...) : des parties du Pokémon qui bougent
// en continu (anneaux, cristaux, cœur). Le jeu les joue EN MÊME TEMPS que l'attente et les
// autres gestes : lancées une fois, en boucle, jamais arrêtées par un geste.
const MOTIF_BOUCLE_VIVANTE = /(^|_)loop0[12](_loop)?$/i;
// Seuls les os que l'attente n'anime PAS sont gardés dans la boucle : chez Méga-Amphinobi,
// « loop01 » reprend tout le corps ; superposée à l'attente, elle additionnait les échelles de
// ses os à compensation d'échelle et le squelette s'étirait à l'infini (modèle invisible).
function bouclesVivantes3D(mixer, animations, THREE, fichier, attente) {
  const actions = [];
  const pris = new Set(((attente && attente.tracks) || []).map((t) => t.name.split('.')[0]));
  // Terapagos Stellaire (1024_..._f02) : loop01 = tour complet de la couronne de cristaux en 11,7 s ;
  // loop02 n'en fait qu'un dixième, très vite, et saute à chaque reprise
  const seule = /^1024_.*_f02/.test(fichier || '') ? /loop01/i : null;
  for (const clip of animations || []) {
    if (!MOTIF_BOUCLE_VIVANTE.test(clip.name) || (seule && !seule.test(clip.name))) continue;
    // On ne garde que les pistes qui BOUGENT : une piste figée de la boucle (ex. l'échelle 0,0001
    // de l'os du shuriken de Méga-Amphinobi) écraserait la pose de repos et cacherait la pièce.
    const bouge = (t) => { const n = t.getValueSize(), v = t.values; for (let i = n; i < v.length; i++) if (Math.abs(v[i] - v[i % n]) > 1e-4) return true; return false; };
    const pistes = clip.tracks.filter((t) => !pris.has(t.name.split('.')[0]) && bouge(t));
    if (!pistes.length) continue;  // la boucle ne touche que des os déjà animés par l'attente
    const seul = pistes.length === clip.tracks.length ? clip : new THREE.AnimationClip(clip.name + '_seul', clip.duration, pistes);
    const a = mixer.clipAction(seul);
    a.setLoop(THREE.LoopRepeat, Infinity); a.setEffectiveWeight(1); a.play();
    actions.push(a);
  }
  return actions;
}
// un « stopAllAction » du Pokédex (rugissement, onglet Animations) arrête aussi les boucles
function relanceBoucles3D(v) { for (const a of (v && v.boucles) || []) a.reset().play(); }
// ---------- Nuage du Dynamax ----------
// Modèle et animation d'Épée finale : trois volutes qui tournent au-dessus de
// la tête, accrochées à l'os « EffGcloud01 » que les modèles 8G (Épée, BDSP)
// ont pour cela. Les autres (Z-A, Violet, Ultra-Lune...) ne l'ont pas : os de
// la tête (cbtTete). La taille de chaque nuage vient des réglages du jeu.
// Calé sur les images données par l'utilisateur (Dracaufeu dans Pokémon GO,
// Pikachu en raid 8G) : l'anneau tourne au ras des cornes ou des oreilles.
let NUAGE = null;  // promesse : { gltf (données brutes), reglages }
function cbtNuageDonnees() {
  if (!NUAGE) NUAGE = Promise.all([
    fetch(DOSSIER_EFFETS + 'nuage_dynamax_epee.glb', { cache: 'no-store' }).then((r) => { if (!r.ok) throw new Error('404'); return r.arrayBuffer(); }),
    fetch(DOSSIER_EFFETS + 'nuage_dynamax.json', { cache: 'no-store' }).then((r) => (r.ok ? r.json() : {})).catch(() => ({}))]);
  return NUAGE;
}
// Gigamax : la fiche du jeu donne l'os d'attache, la taille et le décalage de chaque nuage
// (nuage_dynamax.json : [agrandissement, -, hauteur, os, taille, taille fixe, y, z]). L'anneau
// grandit avec le Pokémon, sauf « taille fixe ». Échelle commune du nuage : 0,075 (calée sur
// des captures de raids : Mackogneur, Dracaufeu, Tortank, Torgamord, Astronelle, Pikachu).
const CBT_NUAGE_ECHELLE = 0.075;
// Deux captures d'Épée données par l'utilisateur : [agrandissement, hauteur] en plus de la fiche du jeu
const CBT_NUAGE_CAPTURES = { 12: [0.33, 1], 815: [0.48, 1], 834: [1, 0.76, true], 879: [1, 0.47], 841: [2.3, 1.5], 842: [2.3, 1.5], 861: [1, 1, false], 858: [0.56, 0.5, false, 0.5] };   // true : l'anneau suit l'os du jeu, penché de 43° (parallèle au renflement du cou de Torgamord) ; false : toujours à plat (Angoliath, dont l'os penche) ; 4e nombre : avancée vers l'avant (Sorcilence)
const CBT_NUAGE_CORPS = new Set([774]); // suivent le corps, pas la tête (Méteno)
const CBT_NUAGE_CORPS_ECHELLE = 2;      // Méteno : posé sur le corps, son nuage sortait 2 fois trop petit
// Petits éclairs des géants : particules « eg_cmn_G_Thunder » d'Épée (g_effect.gfpak ; bleues pour Sylveroy), réglages du
// jeu dans eclairs_dynamax.json. Toutes les 1 à 41 images, 2 à 4 rubans naissent sur une sphère autour du corps, couchés
// le long de sa surface ; ils s'étirent, changent quatre fois de dessin et meurent en 16 images (60 par seconde).
let ECLAIRS_DYN = null;
function eclairsDonnees(T) {
  if (!ECLAIRS_DYN) ECLAIRS_DYN = Promise.all([
    fetch(DOSSIER_EFFETS + 'eclairs_dynamax.json', { cache: 'no-store' }).then((r) => { if (!r.ok) throw new Error('404'); return r.json(); }),
    new T.TextureLoader().loadAsync(DOSSIER_EFFETS + 'eclairs_dynamax.webp')]).then(([d, image]) => {
    image.flipY = false; image.wrapS = image.wrapT = T.ClampToEdgeWrapping;
    const forme = new T.BufferGeometry();
    forme.setAttribute('position', new T.BufferAttribute(new Float32Array(d.forme.p), 3));
    forme.setAttribute('uv', new T.BufferAttribute(new Float32Array(d.forme.u0), 2));
    forme.setIndex(d.forme.i);
    return { d, image, forme };
  });
  return ECLAIRS_DYN;
}
async function eclairsDynamax(p, v, bleu) {
  const T = v.T || v.THREE, { d, image, forme } = await eclairsDonnees(T);
  if (!p.nuage) return;
  const groupe = new T.Group(), libres = [];
  for (let k = 0; k < 14; k++) {
    const m = new T.Mesh(forme, new T.ShaderMaterial({
      uniforms: { image: { value: image }, zone: { value: new T.Vector4() }, teinte: { value: new T.Vector3() }, opacite: { value: 1 } },
      vertexShader: 'uniform vec4 zone; varying vec2 vU; void main() { vU = zone.xy + uv * zone.zw; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }',
      // cœur blanc, bord teinté, comme sur la vidéo du jeu
      fragmentShader: `uniform sampler2D image; uniform vec3 teinte; uniform float opacite; varying vec2 vU;
        void main() { float a = texture2D(image, vU).a; if (a * opacite < 0.02) discard;
          gl_FragColor = vec4(mix(teinte, vec3(1.0, 0.93, 1.0), smoothstep(0.35, 0.85, a)), smoothstep(0.0, 0.5, a) * opacite);
          #include <colorspace_fragment>
        }`,
      transparent: true, depthWrite: false, side: T.DoubleSide }));
    m.visible = false; m.frustumCulled = false; m.renderOrder = 7; groupe.add(m); libres.push(m);
  }
  p.nuage.eclairs = { groupe, e: d[bleu ? 'bleu' : 'rouge'] || d.rouge, t: 0, prochain: 0 };
  v.scene.add(groupe);
}
function animeEclairs(p, dt) {
  const E = p.nuage.eclairs, e = E.e, T = p.THREE, H = Math.random;
  const haut = p.hautBase * p.taille, large = p.largeBase * p.taille;
  // sphère du jeu : 10 m de rayon pour un géant entier ; la moitié de sa hauteur, mesuré sur la vidéo (Pyrobut)
  const R = 0.52 * Math.max(haut, 0.75 * large), k = 1.5 * R / e.rayon[0];   // longueur : 15 % de la hauteur, idem
  E.t += dt * 60;
  if (dt > 0 && E.t >= E.prochain && p.nuage.age >= 1) {
    E.prochain = E.t + 1 + e.pas + H() * e.pasH;
    const n = Math.max(1, Math.round(e.taux * (1 - H() * e.tauxH / 100)));
    for (const m of E.groupe.children.filter((x) => !x.visible).slice(0, n)) {
      const a = H() * 2 * Math.PI, y = 1 - 2 * H(), q = Math.sqrt(1 - y * y), r = R * Math.cbrt(H() * (1 - (1 - e.creux) ** 3) + (1 - e.creux) ** 3);
      const X = new T.Vector3(), Y = new T.Vector3(Math.sin(a), 0, Math.cos(a)), Z = new T.Vector3();   // le ruban tourne le dos au corps
      X.set(0, 1, 0).cross(Y); Z.copy(X).cross(Y);
      m.quaternion.setFromRotationMatrix(new T.Matrix4().makeBasis(X, Y, Z))
        .multiply(new T.Quaternion().setFromEuler(new T.Euler(...e.r0.map((x, i) => (x + e.rH[i] * (H() - 0.5)) * (H() < 0.5 ? -1 : 1)))));
      const h = H(), base = e.taille.map((x, i) => x * (1 - h * e.tailleH[i] / 100)), U = H() < 0.5, V = H() < 0.5;
      m.userData = { ne: E.t, lieu: new T.Vector3(Math.sin(a) * q * r, y * r, Math.cos(a) * q * r).divideScalar(R), base, U, V };
      m.material.uniforms.teinte.value.fromArray(e.kC0[Math.floor(H() * e.kC0.length)]);
      m.visible = true;
    }
  }
  for (const m of E.groupe.children) {
    if (!m.visible) continue;
    const q = m.userData, x = (E.t - q.ne) / e.vie;
    if (x >= 1 || !(R > 0)) { m.visible = false; continue; }
    const [a, b] = e.kT, c = Math.min(3, Math.floor(x * 4)), u = m.material.uniforms, A = e.kA0;
    m.position.copy(q.lieu).multiplyScalar(R).add(p.groupe.position); m.position.y += p.milieu === undefined ? haut / 2 : p.milieu;
    m.scale.set(...[0, 1, 2].map((i) => Math.max(1e-6, q.base[i] * (a[i] + (b[i] - a[i]) * x) * k)));
    u.zone.value.set((c + (q.U ? 1 : 0)) / 4, q.V ? 1 : 0, (q.U ? -1 : 1) / 4, q.V ? -1 : 1);
    u.opacite.value = x < A[1][1] ? 1 : 1 - (x - A[1][1]) / (1 - A[1][1]);
  }
}
async function cbtNuage(p, v = CBT.v) {                      // v : la vue du Pokédex a la sienne
  const T = v.T;
  if ((p.info || cbtInfoEspece(p.espece) || [0])[0] === 890) return;   // Éthernatos Infinimax n'a pas de nuage
  const [octets, reglages] = await cbtNuageDonnees();
  const gltf = await v.loader.parseAsync(octets, '');
  if (!p.geant || p.nuage || (v === CBT.v ? CBT.pokes[p.cote] : v.geantVue) !== p) return;  // fini entre-temps
  // Sylveroy (toutes ses formes) : nuage bleu roi, la teinte rouge tournée de -135°
  const bleu = (p.info || cbtInfoEspece(p.espece) || [0])[0] === 898, mat = bleu ? 'matNuageBleu' : 'matNuage';
  if (!v[mat]) {
    // deux tons nets, comme en jeu : dessus rouge sombre, dessous rouge vif (éclairé par en dessous), liseré rose
    const [sombre, vif, bord] = bleu ? ['0.010, 0.020, 0.16', '0.0, 0.085, 1.0', '0.10, 0.40, 1.0'] : ['0.185, 0.0075, 0.0065', '1.0, 0.0, 0.0095', '1.0, 0.004, 0.17'];
    v[mat] = new T.MeshLambertMaterial({ color: 0xffffff });
    v[mat].customProgramCacheKey = () => mat;
    v[mat].onBeforeCompile = (sh) => {
      sh.fragmentShader = sh.fragmentShader.replace('#include <opaque_fragment>',
        'float bord = 1.0 - clamp(dot(normalize(vViewPosition), normal), 0.0, 1.0);\n' +
        'float dessus = smoothstep(-0.02, 0.14, inverseTransformDirection(normal, viewMatrix).y);\n' +
        `outgoingLight = mix(mix(vec3(${vif}), vec3(${sombre}), dessus), vec3(${bord}), smoothstep(0.70, 0.95, bord) * 0.9);\n#include <opaque_fragment>`);
    };
  }
  gltf.scene.traverse((o) => { if (o.isMesh) { o.material = v[mat]; o.frustumCulled = false; } });
  const groupe = new T.Group();
  groupe.add(gltf.scene);
  const mixer = new T.AnimationMixer(gltf.scene);
  mixer.clipAction(gltf.animations[0]).play();
  const [num, forme, gmax] = p.info || cbtInfoEspece(p.espece) || [0, 0, 0];
  // Gigamax : ses propres réglages (« n_forme_g » : fichiers _81_00 d'Épée)
  const rg = gmax ? reglages[num + '_' + forme + '_g'] || reglages[num + '_0_g'] : null;
  const r = rg || reglages[num + '_' + forme] || reglages[num + '_0'];
  // agrandissement de la visionneuse / agrandissement du jeu (modèles en m ou en cm)
  const enMetres = r ? (Math.abs(Math.log(p.brut / r[2])) < Math.abs(Math.log(p.brut / 100 / r[2])) ? 1 : 0.01) : 1;
  const os = (n) => (p.objet ? p.objet.getObjectByName(n) : null);
  // Gigamax : taille du jeu, pas de plafond. Dynamax : ancien calcul, plafonné.
  const fiche = rg && rg[3] ? { os: rg[3], taille: CBT_NUAGE_ECHELLE * rg[4] / (rg[5] ? rg[0] : 1), haut: CBT_NUAGE_ECHELLE * rg[4] * (rg[6] || 0) * 0.01 * p.ech / enMetres, avant: CBT_NUAGE_ECHELLE * rg[4] * (rg[7] || 0) * 0.01 * p.ech / enMetres } : null;
  if (fiche && CBT_NUAGE_CAPTURES[num]) { fiche.taille *= CBT_NUAGE_CAPTURES[num][0]; fiche.haut *= CBT_NUAGE_CAPTURES[num][1]; fiche.avant *= CBT_NUAGE_CAPTURES[num][3] ?? 1; }
  const taille = !r ? 0 : fiche ? fiche.taille * p.ech / enMetres : r[1] * p.ech / enMetres / r[0];
  // Méteno : l'os du nuage est porté par la tête, qui tourne en 8 ; le nuage suit le corps,
  // posé au-dessus comme une auréole, sans tourner (comme sa couronne téra).
  const corps = CBT_NUAGE_CORPS.has(num);
  p.nuage = { suitOs: !!(fiche && (CBT_NUAGE_CAPTURES[num] || [])[2]), plat: !!rg && (CBT_NUAGE_CAPTURES[num] || [])[2] === false, groupe, mixer, os: corps ? null : (fiche && os(fiche.os)) || os('EffGcloud01'), crane: corps || fiche ? null : os('EffOverHead01'), taille, gigamax: !!rg, corps, fiche };
  v.scene.add(groupe);
  eclairsDynamax(p, v, bleu).catch(() => {});                // fichier absent : sans éclairs
}
function cbtAnimeNuage(p, dt, dtVrai = dt) {
  const n = p.nuage, T = p.THREE;
  if (!n) return;
  if (!p.geant || p.but === 0) { cbtOteNuage(p); return; }
  const haut = p.hautBase * p.taille;
  const but = new T.Vector3(p.groupe.position.x, haut, p.groupe.position.z);
  if (n.os) {
    n.os.getWorldPosition(but);
    if (n.crane) { const c = n.crane.getWorldPosition(new T.Vector3()); if (c.y < but.y) but.y = c.y + (but.y - c.y) * 0.35; }
    // décalage de la fiche du jeu : le long de l'os quand il pointe vers le haut (tête, cou,
    // buste : axe X), sinon à la verticale ; puis vers l'avant
    if (n.fiche && (n.fiche.haut || n.fiche.avant)) {
      const droit = p.groupe.getWorldQuaternion(new T.Quaternion()), axe = new T.Vector3(1, 0, 0).applyQuaternion(n.os.getWorldQuaternion(new T.Quaternion()));
      if (axe.y < 0.5) axe.set(0, 1, 0);
      but.addScaledVector(axe, n.fiche.haut * p.taille).add(new T.Vector3(0, 0, n.fiche.avant * p.taille).applyQuaternion(droit));
    }
  }
  if (!n.os && p.tete && !n.corps) {
    but.set(0, 0, 0);
    for (const t of p.tete) but.add(t.os.localToWorld(t.local.clone()));
    but.divideScalar(p.tete.length);
  }
  // suit la tête sans retard (le lissage le faisait traîner derrière chaque mouvement)
  n.groupe.position.copy(but);
  n.pret = true;
  // Orientation : l'anneau reste à plat au-dessus de la tête. L'os
  // « EffGcloud01 » n'est pas tourné pareil partout (X vers le haut ou à
  // l'horizontale selon les modèles) : le suivre couchait le nuage de Sylveroy,
  // Goupix, Gardevoir... Seuls les Gigamax dont l'os est vraiment penché (10 à
  // 60°, comme Torgamord : 47° vers l'avant) gardent un anneau incliné.
  if (n.penche === undefined) {
    const y = p.nuageDroit ? new T.Vector3(1, 0, 0).applyQuaternion(p.nuageDroit).y : 1;
    n.penche = n.gigamax && !n.plat && y < 0.985 && y > 0.5 && (!(n.fiche && n.fiche.os !== 'EffGcloud01') || n.suitOs);
  }
  if (n.os && n.penche) {
    // Il suit la tête pendant l'attente seulement : pendant un geste
    // (rugissement, attaque, réception), la tête bascule et le nuage se
    // retrouvait à la verticale ; il garde alors son inclinaison de repos.
    const calme = !p.nuageDroit || (p.action && p.action.getClip() === p.gltf.animations[p.repos] && p.action.getEffectiveWeight() > 0.95);
    const voulu = calme ? n.os.getWorldQuaternion(new T.Quaternion()) : p.groupe.getWorldQuaternion(new T.Quaternion()).multiply(p.nuageDroit);
    const q = n.q ? n.q.slerp(voulu, Math.min(1, dt * 3)) : (n.q = voulu.clone());
    if (!n.qFix) n.qFix = new T.Quaternion().setFromAxisAngle(new T.Vector3(0, 0, 1), -Math.PI / 2);  // Y -> X
    n.groupe.quaternion.copy(q).multiply(n.qFix);
  }
  // rayon du modèle : 10,5 m ; Dynamax : jamais plus large que sur les images
  // de référence ; Gigamax : taille du jeu, sans plafond
  const large = Math.max(haut, 0.6 * p.largeBase * p.taille) * 0.31 / 10.5;
  const ech = n.taille ? (n.gigamax ? n.taille * p.taille : Math.min(n.taille * p.taille, large)) : large * 0.75;
  n.age = (n.age || 0) + dt;  // il se forme en une seconde
  const forme = 1 - (1 - Math.min(1, n.age)) ** 3;
  n.groupe.scale.setScalar(Math.max(0.0001, 0.01 * ech * forme * (n.corps ? CBT_NUAGE_CORPS_ECHELLE : 1)));  // cm
  if (n.eclairs) animeEclairs(p, dtVrai);
  n.mixer.update(dt / 10);  // un tour en 5 s dans le fichier, 50 s voulues
}
function cbtOteNuage(p) {
  if (!p || !p.nuage) return;
  p.nuage.groupe.removeFromParent();
  if (p.nuage.eclairs) { p.nuage.eclairs.groupe.removeFromParent(); for (const m of p.nuage.eclairs.groupe.children) m.material.dispose(); }
  p.nuage.groupe.traverse((o) => { if (o.isMesh) o.geometry.dispose(); });
  p.nuage = null;
}
// ---------- Particules du jeu (Téracristal) ----------
// Réglages écrits par convertir_effets_tera.py. Le jeu compte en images (60 par seconde) et en centimètres.
const CBT_FX = { parts: null, effets: {}, images: {}, formes: {}, modeles: {}, lectures: [] };
const CBT_FX_TEMPS = 60;
const CBT_FX_DOSSIER = () => DOSSIER_EFFETS + 'particules/';
async function cbtFxJson(f) {
  const r = await fetch(CBT_FX_DOSSIER() + f + '.json', f === 'partitions' ? { cache: 'no-store' } : undefined);
  if (!r.ok) throw new Error(f);
  return r.json();
}
function cbtFxImage(t) {
  const T = cbtT(), cle = t.f + t.bord.join('');
  if (!CBT_FX.images[cle]) {
    CBT_FX.images[cle] = new Promise((fin) => {
      new T.TextureLoader().load(CBT_FX_DOSSIER() + 'textures/' + encodeURIComponent(t.f) + '.webp', (x) => {
        const b = [T.MirroredRepeatWrapping, T.RepeatWrapping, T.ClampToEdgeWrapping, T.ClampToEdgeWrapping];
        x.flipY = false; x.wrapS = b[t.bord[0]]; x.wrapT = b[t.bord[1]]; x.generateMipmaps = true;
        fin(x);
      }, undefined, () => fin(null));
    });
  }
  return CBT_FX.images[cle];
}
function cbtFxForme(nom) {
  if (!CBT_FX.formes[nom]) {
    CBT_FX.formes[nom] = cbtFxJson('formes/' + encodeURIComponent(nom)).then((f) => {
      const T = cbtT(), n = f.p.length / 3, a = {};
      a.position = new T.BufferAttribute(new Float32Array(f.p), 3);
      a.uv = new T.BufferAttribute(new Float32Array(f.u0 || n * 2), 2);
      a.uv1 = new T.BufferAttribute(new Float32Array(f.u1 || f.u0 || n * 2), 2);
      a.couleur = new T.BufferAttribute(f.c0 ? new Float32Array(f.c0) : new Float32Array(n * 4).fill(1), 4);
      return { a, n, index: new T.BufferAttribute(new Uint32Array(f.i), 1), p: f.p, no: f.n0 };
    }).catch(() => null);
  }
  return CBT_FX.formes[nom];
}
function cbtFxEffet(nom) {
  if (!CBT_FX.effets[nom]) {
    CBT_FX.effets[nom] = cbtFxJson('effets/' + encodeURIComponent(nom)).then((l) => Promise.all(l.map(async (e) => {
      // Cœur hexagonal de l'orbe Téracristal : émis une seule fois à l'image 0 (vie 300) ; « suit 1 »
      // le figeait là où il était né. Il doit suivre l'orbe jusqu'à sa disparition, à sa taille.
      if (nom === 'sv_ej_transform01_ball_core') { e.suit = 0; e.taille = e.taille.map((x) => x * CBT_TERA_COEUR); }
      e.images = await Promise.all(e.tex.map((t) => (t ? cbtFxImage(t) : null)));
      e.geo = e.forme ? await cbtFxForme(e.forme) : null;
      e.geoVol = e.volForme ? await cbtFxForme(e.volForme) : null;
      return e;
    }))).catch(() => []);
  }
  return CBT_FX.effets[nom];
}
// Formes pleines dans le jeu : l'aragonite de la téracristallisation n'est pas transparente.
// Sa teinte est la 2e image (color0005, blanc bleuté) ; bijou et glace n'y ajoutent que des reflets,
// et l'arc-en-ciel animé (2e couleur) qu'une légère irisation.
const CBT_FX_OPAQUES = /^sv_upm_ej_transform01_crystal01$/;
// Plateau de l'aragonite (disque « bg_back » de crystal_ground01) : même matière cristal.
const cbtFxCristal = (e) => CBT_FX_OPAQUES.test(e.forme || '') || (e.nom === 'bg_back' && e.forme === 'sv_upm_ej_transform01_circle01');
// Une matière par émetteur : jusqu'à trois images mélangées, deux couleurs.
function cbtFxMatiere(e) {
  const T = cbtT(), c = e.comb, op = (a, b, m) => [`${a} * ${b}`, `${a} + ${b}`, `${a} - ${b}`][m] || `${a} * ${b}`;
  const im = e.images, dev = e.nuanceur === 2 && im[0] && (im[1] || im[2]);
  // canaux : 0 = ceux de l'image, 1 = rouge seul (opacité) ou plein (couleur), 2 = plein
  const rgb = (k) => (c[8 + k] ? 'vec3(1.)' : `s${k}.rgb`), alpha = (k) => [`s${k}.a`, `s${k}.r`, '1.'][c[11 + k]] || `s${k}.a`;
  let f = '', debut = true;
  [0, 1, 2].forEach((k) => {
    if (!im[k]) return;
    const uv = dev && k ? `vUv${k} + dev` : `vUv${k}`;
    f += `vec4 s${k} = texture2D(t${k}, ${uv});\n`;
    if (dev && !k) { f += 'vec2 dev = (s0.rg * 2. - 1.) * deform * vP.x;\n'; return; }
    const cb = k === 1 ? c[2] : c[3], ab = k === 1 ? c[5] : c[6];
    f += debut ? `t = ${rgb(k)}; a = ${alpha(k)};\n` : `t = ${op('t', rgb(k), cb)}; a = ${op('a', alpha(k), ab)};\n`;
    debut = false;
  });
  if (e.geo) f += `t = ${op('t', 'vCoul.rgb', c[4])}; a = ${op('a', 'vCoul.a', c[7])};\n`;
  f += 't = clamp(t, 0., 4.); a = clamp(a, 0., 1.);\n';
  // Mode 3 (Violet, cristaux téra) : la 2e couleur n'est qu'un reflet irisé, pesé par son alpha et
  // posé dans les creux de l'image ; ajoutée pleine, elle teintait toute l'aragonite en vert.
  f += ['vec3 r = v0.rgb;', 'vec3 r = t * v0.rgb;', 'vec3 r = mix(v1.rgb, v0.rgb, clamp(t, 0., 1.));', 'vec3 r = t * v0.rgb + v1.rgb * v1.a * (1. - clamp(t, 0., 1.));'][c[0]] || 'vec3 r = t * v0.rgb;';
  f += ['a *= v0.a;', 'a = clamp((a - (1. - min(v0.a, 1.))) * max(v1.a, 1.), 0., 1.);', 'a *= v0.a * v1.a;', 'a = clamp(a - (1. - min(v0.a, 1.)), 0., 1.) * v1.a;',
    'a = clamp((a - (1. - min(v0.a, 1.))) * 4., 0., 1.) * v1.a;'][c[1]] || 'a *= v0.a;';
  const m = new T.ShaderMaterial({
    uniforms: { t0: { value: im[0] }, t1: { value: im[1] }, t2: { value: im[2] }, deform: { value: new T.Vector2(...e.deform) }, voile: { value: 1 }, sol: { value: 0.3 } },
    vertexShader: `attribute vec4 couleur, i0, i1, iU0, iU1, iU2; attribute vec4 iR; attribute vec2 uv1;
      varying vec2 vUv0, vUv1, vUv2; varying vec4 v0, v1, vCoul; varying vec2 vP; varying float vH;
      vec2 place(vec2 u, vec4 d, float r) { u -= .5; float c = cos(r), s = sin(r); return mat2(c, s, -s, c) * u * d.zw + d.xy; }
      void main() {
        vUv0 = place(${e.tex[0] && e.tex[0].an[8] ? 'uv1' : 'uv'}, iU0, iR.x); vUv1 = place(${e.tex[1] && e.tex[1].an[8] ? 'uv1' : 'uv'}, iU1, iR.y); vUv2 = place(${e.tex[2] && e.tex[2].an[8] ? 'uv1' : 'uv'}, iU2, iR.z);
        v0 = i0; v1 = i1; vCoul = couleur; vP = vec2(iR.w, 0.);
        vec4 m = instanceMatrix * vec4(position, 1.); vH = m.y; gl_Position = projectionMatrix * viewMatrix * m;
      }`,
    fragmentShader: `uniform sampler2D t0, t1, t2; uniform vec2 deform; uniform float voile, sol;
      varying vec2 vUv0, vUv1, vUv2; varying vec4 v0, v1, vCoul; varying vec2 vP; varying float vH;
      void main() {
        vec3 t = vec3(1.); float a = 1.;
        ${f}
        ${cbtFxCristal(e) && im[1] ? 'r = s1.rgb * (.85 + .5 * s0.r) + vec3(.55) * (s0.r * s0.a + ' + (im[2] ? 's2.r * s2.a' : '0.') + ') + v1.rgb * v1.a * .25; a = 1.;' : cbtFxCristal(e) ? 'a = 1.;' : ''}
        a *= voile; ${!e.geo && e.face !== 3 && e.face !== 4 ? 'a *= smoothstep(0., sol, vH);' : ''} if (a < .004) discard;
        ${e.melange === 4 ? 'r *= a;' : ''}
        gl_FragColor = vec4(max(r, 0.), a);
        #include <colorspace_fragment>
        ${e.melange === 3 ? 'gl_FragColor.rgb = mix(vec3(1.), gl_FragColor.rgb, a);' : ''}
      }`,
    transparent: true, depthWrite: cbtFxCristal(e), depthTest: !!e.profondeur, toneMapped: false,
    polygonOffset: true, polygonOffsetFactor: -2, polygonOffsetUnits: -8,  // passe devant la pelouse quand il est posé dessus
    // formes de Z-A « gsk » (coque de la primo-résurgence) : faces tournées à l'inverse des autres,
    // la couche « front » s'affichait à l'intérieur et ne cachait pas Kyogre et Groudon
    side: !e.geo || !e.cotes ? T.DoubleSide : (e.cotes === 1) !== (/^za_upm_gsk_/.test(e.forme || '') || CBT_FX_OPAQUES.test(e.forme || '')) ? T.BackSide : T.FrontSide });
  if (e.melange === 1) { m.blending = T.CustomBlending; m.blendSrc = T.SrcAlphaFactor; m.blendDst = T.OneFactor; }
  else if (e.melange === 2) { m.blending = T.CustomBlending; m.blendEquation = T.ReverseSubtractEquation; m.blendSrc = T.SrcAlphaFactor; m.blendDst = T.OneFactor; }
  else if (e.melange === 3) { m.blending = T.CustomBlending; m.blendSrc = T.ZeroFactor; m.blendDst = T.SrcColorFactor; }           // assombrit (multiplie)
  else if (e.melange === 4) { m.blending = T.CustomBlending; m.blendSrc = T.OneMinusDstColorFactor; m.blendDst = T.OneFactor; }  // éclaircit (écran)
  m.blendSrcAlpha = T.ZeroFactor; m.blendDstAlpha = T.OneFactor;
  if (!e.melange || e.melange > 4) { m.blending = T.CustomBlending; m.blendSrc = T.SrcAlphaFactor; m.blendDst = T.OneMinusSrcAlphaFactor; }
  return m;
}
// valeur d'une suite de clés [v..., temps] au temps x
function cbtFxCle(k, x, n, sortie) {
  let i = 0;
  while (i < k.length && k[i][n] <= x) i++;
  if (i === 0 || i === k.length) { const a = k[i ? i - 1 : 0]; for (let j = 0; j < n; j++) sortie[j] = a[j]; return sortie; }
  const a = k[i - 1], b = k[i], r = (x - a[n]) / (b[n] - a[n] || 1);
  for (let j = 0; j < n; j++) sortie[j] = a[j] + (b[j] - a[j]) * r;
  return sortie;
}
function cbtFxAnim(e, nom, t, n, defaut) {
  const a = e.anim && e.anim[nom];
  return a ? cbtFxCle(a.k, a.n ? t % a.n : t, 3, [0, 0, 0]).slice(0, n) : defaut;
}
const CBT_FX_MAX = 260;
function cbtFxEmetteur(e, ordre) {
  const T = cbtT(), g = new T.InstancedBufferGeometry(), n = Math.min(CBT_FX_MAX, e.pere !== undefined ? 200 : CBT_FX_MAX);
  if (e.geo) {
    for (const k in e.geo.a) g.setAttribute(k, e.geo.a[k]);
    if (e.pivot) g.setAttribute('position', e.geo.a.position.clone().applyMatrix4(new T.Matrix4().makeTranslation(e.centre[0] / 2, e.centre[1] / 2, 0)));  // 9G : point d'attache
    g.setIndex(e.geo.index);
  }
  else {
    const [cx, cy] = e.centre, q = [-0.5, 0.5, 0.5, 0.5, 0.5, -0.5, -0.5, -0.5], p = [];
    for (let i = 0; i < 4; i++) p.push(q[2 * i] + cx, q[2 * i + 1] + cy, 0);
    g.setAttribute('position', new T.BufferAttribute(new Float32Array(p), 3));
    const uv = new T.BufferAttribute(new Float32Array([0, 0, 1, 0, 1, 1, 0, 1]), 2);
    g.setAttribute('uv', uv); g.setAttribute('uv1', uv);
    g.setAttribute('couleur', new T.BufferAttribute(new Float32Array(16).fill(1), 4));
    g.setIndex([0, 3, 2, 0, 2, 1]);
  }
  const s = { e, t: 0, l: [], reste: 0, prochain: e.debut, arret: false, taux: 0 };
  for (const a of ['i0', 'i1', 'iU0', 'iU1', 'iU2', 'iR']) g.setAttribute(a, s[a] = new T.InstancedBufferAttribute(new Float32Array(n * 4), 4).setUsage(T.DynamicDrawUsage));
  s.maille = new T.InstancedMesh(g, cbtFxMatiere(e), n);
  s.maille.count = 0; s.maille.frustumCulled = false; s.maille.renderOrder = 50 + ordre; s.max = n;
  return s;
}
const cbtH = Math.random;
// Place et direction de départ d'une particule, selon la forme de l'émetteur.
function cbtFxDepart(e, i, n) {
  const [ax, ay, a0] = e.arc, [rx, ry, rz] = e.rayon, reg = (e.vol === 2 || e.vol === 5 || e.vol === 6 || e.vol === 13);
  const an = a0 + ax * ((reg ? i / Math.max(n, 1) : cbtH()) - 0.5), s = Math.sin(an), c = Math.cos(an), plein = (d) => Math.pow(cbtH() * (1 - (1 - e.creux) ** d) + (1 - e.creux) ** d, 1 / d);
  switch (e.vol) {
    case 1: case 2: return [[s * rx, 0, c * rz], [s, 0, c]];
    case 3: { const r = plein(2); return [[s * rx * r, 0, c * rz * r], [s, 0, c]]; }
    case 4: case 5: case 6: case 7: {
      const h = 1 - cbtH() * (1 - Math.cos(ay || Math.PI)), q = Math.sqrt(Math.max(0, 1 - h * h)), r = e.vol === 7 ? plein(3) : 1;
      return [[s * q * rx * r, h * ry * r, c * q * rz * r], [s * q, h, c * q]];
    }
    case 8: case 9: { const r = e.vol === 9 ? plein(2) : 1; return [[s * rx * r, (cbtH() * 2 - 1) * ry, c * rz * r], [s, 0, c]]; }
    case 10: case 11: case 14: { const p = [rx, e.vol === 14 ? 0 : ry, rz].map((r) => (cbtH() * 2 - 1) * r), m = Math.hypot(...p) || 1; return [p, p.map((x) => x / m)]; }
    case 12: case 13: { const u = reg ? (n > 1 ? i / (n - 1) : 0.5) : cbtH(); return [[0, 0, (u - 0.5) * e.ligneL + e.ligneC], [0, 1, 0]]; }
    case 15: if (e.geoVol) {
      const k = Math.floor(cbtH() * e.geoVol.n) * 3, g = e.geoVol;
      return [[g.p[k] * rx, g.p[k + 1] * ry, g.p[k + 2] * rz], g.no ? [g.no[k], g.no[k + 1], g.no[k + 2]] : [0, 1, 0]];
    }
  }
  const h = 2 * cbtH() - 1, q = Math.sqrt(1 - h * h), z = cbtH() * 6.2832;
  return [[0, 0, 0], [q * Math.sin(z), h, q * Math.cos(z)]];
}
function cbtFxNait(s, base, i, n, depuis) {
  const e = s.e, [pos, nor] = cbtFxDepart(e, i, n), T = cbtT(), fo = cbtFxAnim(e, 'EASS', s.t, 3, null);
  if (fo) for (let k = 0; k < 3; k++) pos[k] *= fo[k];
  if (s.l.length >= s.max) return;
  const fort = 1 - cbtH() * e.vitH / 100, vv = cbtFxAnim(e, 'EAOV', s.t, 1, [e.rayonne])[0], vd = cbtFxAnim(e, 'EADV', s.t, 1, [e.vit])[0];
  const dir = new T.Vector3(...e.dir);
  if (e.angle > 0) {
    const l = dir.length() || 1, w = new T.Vector3(cbtH() - 0.5, cbtH() - 0.5, cbtH() - 0.5).cross(dir).normalize();
    dir.applyAxisAngle(w, cbtH() * e.angle * Math.PI / 180).setLength(l);
  }
  const m = Math.hypot(pos[0], pos[2]), cx = m > 1e-4 ? pos[0] / m : nor[0], cz = m > 1e-4 ? pos[2] / m : nor[2];
  const v = [0, 1, 2].map((k) => (nor[k] * vv + dir.getComponent(k) * vd + (k === 0 ? cx : k === 2 ? cz : 0) * e.cote + (cbtH() * 2 - 1) * e.diff[k]) * fort);
  // la particule naît dans le repère de l'émetteur, puis suit la piste : un
  // émetteur qui monte laisse une colonne derrière lui
  const lieu = new T.Vector3(...pos).applyMatrix4(s.E).toArray(), va = new T.Vector3(...v), vl = va.length();
  if (vl) va.transformDirection(s.R).setLength(vl).toArray(v);
  const q = { p: lieu.map((x, k) => x + (cbtH() * 2 - 1) * e.dispersion), v, t: 0, h: Array.from({ length: 14 }, cbtH),
    R: s.R, taille: cbtFxAnim(e, 'EASL', s.t, 3, e.taille), vie: Math.max(1, cbtFxAnim(e, 'EAPL', s.t, 1, [e.vie])[0] * (1 - cbtH() * e.vieH / 100)), base: null, sens: e.rSens.map((x) => (x && cbtH() < 0.5 ? -1 : 1)) };
  q.g = e.grav;
  if (!e.gravMonde) { const g = new T.Vector3(...e.grav), l = g.length(); if (l) q.g = g.transformDirection(s.R).setLength(l).toArray(); }
  else {                               // pesanteur du monde ramenée dans le repère de l'émetteur
    const r = new T.Matrix3().setFromMatrix4(base), g = new T.Vector3(...e.grav), l = g.length();
    if (l) q.g = g.applyMatrix3(r.transpose()).setLength(l).toArray();
  }
  if (depuis) q.base = depuis;
  else if (e.suit === 1) q.base = base.clone();
  else if (e.suit === 2) { q.base = base.clone(); q.suit = true; }
  s.l.push(q);
}
// Une image du jeu (1/60 s) pour un émetteur.
function cbtFxPas(s, base, effet) {
  const e = s.e;
  const finit = e.coup && s.t >= e.debut + e.duree;
  // Légendes Arceus (Jugement) : chaque particule mère a sa propre horloge, qui
  // part à sa naissance (un nuage et un anneau à chaque impact, une lueur par tir)
  if (e.pere !== undefined && effet.nom.startsWith('la_')) {
    for (const pere of effet.em[e.pere].l) {
      if (!pere.m) continue;
      const h = (pere.horloges = pere.horloges || new Map()).get(s) || { t: 0, prochain: e.debut, reste: 0 };
      pere.horloges.set(s, h);
      if (!(e.coup && h.t >= e.debut + e.duree) && h.t >= h.prochain) {
        h.prochain = h.t + 1 + e.pas + Math.round(cbtH() * e.pasH);
        h.reste += Math.max(0, cbtFxAnim(e, 'EATR', h.t, 1, [e.taux])[0] * (1 - cbtH() * e.tauxH / 100));
        const n = Math.floor(h.reste + 1e-6), b = base.clone();
        h.reste -= n;
        b.elements[12] = pere.m[0]; b.elements[13] = pere.m[1]; b.elements[14] = pere.m[2];
        for (let i = 0; i < n; i++) cbtFxNait(s, base, i, n, b);
      }
      h.t++;
    }
  } else if (!s.arret && !finit && s.t >= s.prochain) {
    s.prochain = s.t + 1 + e.pas + Math.round(cbtH() * e.pasH);
    const nb = cbtFxAnim(e, 'EATR', s.t, 1, [e.taux])[0] * (1 - cbtH() * e.tauxH / 100);
    s.reste += Math.max(0, nb);
    const n = Math.floor(s.reste + 1e-6);
    s.reste -= n;
    const peres = e.pere === undefined ? [null] : effet.em[e.pere].l.filter((q) => q.m);
    for (const pere of peres) for (let i = 0; i < n; i++) {
      let b = null;
      if (pere) { b = base.clone(); b.elements[12] = pere.m[0]; b.elements[13] = pere.m[1]; b.elements[14] = pere.m[2]; }
      cbtFxNait(s, base, i, n, b);
    }
  }
  for (const q of s.l) {
    for (let k = 0; k < 3; k++) { q.p[k] += q.v[k]; q.v[k] = q.v[k] * e.air + q.g[k]; }
    if (e.remous) for (let k = 0; k < 3; k++) q.p[k] += e.remous[k] * 0.045 * Math.sin(q.t * (0.05 + 0.07 * q.h[k]) + 6.28 * q.h[k + 3]);
    if (e.aimant) for (let k = 0; k < 3; k++) q.p[k] += (e.aimant[k] - q.p[k]) * e.aimant[4];
    if (e.tourne) {
      const [w, axe] = e.tourne, i = [1, 2, 0][axe] , j = [2, 0, 1][axe], c = Math.cos(w), d = Math.sin(w), a = q.p[i], b = q.p[j];
      q.p[i] = a * c - b * d; q.p[j] = a * d + b * c;
    }
    q.t++;
  }
  if (!e.infini) s.l = s.l.filter((q) => q.t < q.vie);
  s.t++;
}
// Remplit les tableaux envoyés à la carte graphique.
function cbtFxDessine(s, base, camera, V) {
  const e = s.e, m = s.maille, l = s.l, { x, y, z, o, w, u, f, M, eu } = V, C = [0, 0, 0];
  // les plus vieilles d'abord, comme le jeu
  for (let i = 0; i < l.length; i++) {
    const q = l[i], B = q.base || base, vie = e.infini ? 0 : q.t / q.vie, el = B.elements;
    o.set(...q.p).applyMatrix4(B);
    if (q.suit) o.set(o.x + base.elements[12] - el[12], o.y + base.elements[13] - el[13], o.z + base.elements[14] - el[14]);
    q.m = [o.x, o.y, o.z];
    const bt = e.boucle || C, ph = (k, n) => (bt[k] ? ((q.t % bt[k]) / bt[k]) : vie);
    const k = e.kT.length > 1 ? cbtFxCle(e.kT, ph(4), 3, [1, 1, 1]) : [1, 1, 1], bt3 = q.taille;
    const t = [0, 1, 2].map((j) => bt3[j] * (1 - q.h[6] * e.tailleH[j] / 100) * k[j]);
    if (s.etire) for (let j = 0; j < 3; j++) t[j] *= s.etire[j];
    const r = [0, 1, 2].map((j) => (e.r0[j] + e.rH[j] * (q.h[7 + j] - 0.5) + (e.rV[j] + e.rVH[j] * (q.h[10 + j] - 0.5)) * q.t) * q.sens[j]);
    const gx = Math.hypot(el[0], el[1], el[2]), gy = Math.hypot(el[4], el[5], el[6]), gz = Math.hypot(el[8], el[9], el[10]);
    const plan = e.face === 3 || e.face === 4;
    if (plan || (e.geo && e.face !== 5 && e.face !== 6)) {     // posé dans l'espace de l'émetteur
      eu.set(r[0], r[1], r[2], 'XYZ'); M.makeRotationFromEuler(eu);
      // type 4 : couché. Une forme 3D garde ses propres mesures (la hauteur devient la longueur du rayon)
      if (e.face === 4 && e.geo) M.multiply(V.couche);
      M.scale(x.set(...t));
      if (e.face === 4 && !e.geo) M.multiply(V.couche);
      M.premultiply(q.R).premultiply(V.R.copy(B).setPosition(0, 0, 0));
    } else {
      if (e.face === 5 || e.face === 6) {                      // allongé dans le sens du mouvement
        y.set(...q.v);
        if (y.lengthSq() < 1e-12) y.set(0, 1, 0);
        y.transformDirection(B);
        if (e.face === 6 || e.geo) x.set(0, 1, 0).cross(y); else x.copy(y).cross(w.copy(camera.position).sub(o));
        if (x.lengthSq() < 1e-8) x.set(1, 0, 0);
        x.normalize(); z.copy(x).cross(y).normalize();
      } else if (e.face === 2) { y.set(0, 1, 0); x.copy(y).cross(w.copy(camera.position).sub(o)).normalize(); z.copy(x).cross(y); }
      else { x.setFromMatrixColumn(camera.matrixWorld, 0); y.setFromMatrixColumn(camera.matrixWorld, 1); z.setFromMatrixColumn(camera.matrixWorld, 2); }
      if (r[2] && e.face < 5) { u.copy(x); const c = Math.cos(r[2]), d = Math.sin(r[2]); x.multiplyScalar(c).addScaledVector(y, d); y.multiplyScalar(c).addScaledVector(u, -d); }
      M.makeBasis(x.multiplyScalar(t[0] * gx), y.multiplyScalar(t[1] * gy), z.multiplyScalar(t[2] * gz));
      if (e.face === 6 && (r[0] || r[1] || r[2])) { eu.set(r[0], r[1], r[2], 'XYZ'); M.multiply(V.R.makeRotationFromEuler(eu)); }
    }
    M.setPosition(o);
    m.setMatrixAt(i, M);
    // couleurs et opacités
    const cle = (ty, ks, c, j) => {
      if (!ks.length || !ty) return j & 1 ? [c[3]] : c;
      if (ty === 1 || ty === 3) return ks[Math.floor(q.h[j] * ks.length) % ks.length];
      return cbtFxCle(ks, ph(j), j & 1 ? 1 : 3, [0, 0, 0]);
    };
    const c0 = cle(e.typ[0], e.kC0, e.c0, 0), a0 = cle(e.typ[2], e.kA0, e.c0, 1), c1 = cle(e.typ[1], e.kC1, e.c1, 2), a1 = cle(e.typ[3], e.kA1, e.c1, 3);
    const m0 = cbtFxAnim(e, 'EAC0', s.t, 3, null), m1 = cbtFxAnim(e, 'EAC1', s.t, 3, null), n0 = cbtFxAnim(e, 'EAA0', s.t, 1, [1])[0], n1 = cbtFxAnim(e, 'EAA1', s.t, 1, [1])[0];
    s.i0.setXYZW(i, c0[0] * (m0 ? m0[0] : 1), c0[1] * (m0 ? m0[1] : 1), c0[2] * (m0 ? m0[2] : 1), a0[0] * n0);
    s.i1.setXYZW(i, c1[0] * (m1 ? m1[0] : 1), c1[1] * (m1 ? m1[1] : 1), c1[2] * (m1 ? m1[2] : 1), a1[0] * n1);
    // images : défilement, taille, rotation, case de la planche
    const rot = [0, 0, 0];
    for (let j = 0; j < 3; j++) {
      const tx = e.tex[j];
      if (!tx) continue;
      const [an, sx, sr, se, rep, iu, iv] = tx.an, U = tx.uv, h = q.h[j], h2 = q.h[j + 3], di = tx.div;
      let gX = se || U[8] ? U[8] + U[6] * q.t + U[10] * (h - 0.5) : 1, gY = se || U[9] ? U[9] + U[7] * q.t + U[11] * (h - 0.5) : 1;
      const ox = sx ? U[2] + U[0] * q.t + U[4] * h : 0, oy = sx ? U[3] + U[1] * q.t + U[5] * h2 : 0;
      rot[j] = sr ? U[13] + U[12] * q.t + U[14] * h : 0;
      if (rep & 1) gX *= 2; if (rep & 2) gY *= 2;
      let cx = 0.5 * (rep & 1 ? 2 : 1) + ox, cy = 0.5 * (rep & 2 ? 2 : 1) + oy;
      if (iu && h < 0.5) gX = -gX; if (iv && h2 < 0.5) gY = -gY;
      let nx = 0, ny = 0, dx = 1, dy = 1;
      if (di[0] * di[1] > 1) {
        const n = tx.im.length;
        let c = 0;
        if (an === 1) c = Math.min(n - 1, Math.floor(vie * n));
        else if (an === 2) c = Math.min(n - 1, Math.floor(q.t / (tx.freq || 1)));
        else if (an === 3) c = Math.floor(q.t / (tx.freq || 1) + (tx.an[7] ? h * n : 0)) % n;
        else if (an === 4) c = Math.floor(h * n) % n;
        c = tx.im[c] || 0; dx = di[0]; dy = di[1]; nx = c % dx; ny = Math.floor(c / dx);
      }
      s['iU' + j].setXYZW(i, (cx + nx) / dx, (cy + ny) / dy, gX / dx, gY / dy);
    }
    const kp = e.kP.length > 1 ? cbtFxCle(e.kP, vie, 1, [1])[0] : 1;
    s.iR.setXYZW(i, rot[0], rot[1], rot[2], kp);
  }
  m.count = l.length;
  if (!l.length) return;
  m.instanceMatrix.needsUpdate = true;
  for (const a of ['i0', 'i1', 'iU0', 'iU1', 'iU2', 'iR']) s[a].needsUpdate = true;
}
const CBT_FX_VOILES = new Set(['ul_em000_c00_at_start01_root|00_base01_add', 'ul_em000_c00_at_start01_root|00_base02_add', 'ul_ee034_under01|zimen', 'ul_ee034_charge|sub_kem01', 'ul_ee034_charge|nor_kem02',
  'ew063_beam_01|glow', 'ew063_beam_02|glow_prim1', 'ew063_beam_02|ring_smoke', 'ew100_df_pre01|grow_nor', 'ew100_df_pre01|base02_sub',
  'ew416_bulletBody|glow', 'ew436_smoke|smoke_out_Copy1', 'ew459_ryuuhai|hide',
  'ew539_ring|light_nor', 'ew549_field|haikei', 'ew616_blk_rocks|rock_black_Copy1', 'ew616_blk_rocks|rock_black', 'ew616_blk_rocks_scr|rock_black', 'ew705_aura|surface_R', 'ew705_aura|surface_B_Copy1', 'ew705_aura|surface_B_Copy2',
  'ew705_dorm_2|surface_R', 'ew705_dorm_2|surface_B_Copy1', 'ew705_dorm_2|surface_B', 'ew713_sun|light1_center_alp', 'ew713_at_beam|light1_center_alp_Copy1',
  'ew720_shock|flash_hit', 'ew782_hit01|black', 'ul_ez_2_727_c13_explode|center_Copy1_Copy1', 'ul_ez_2_727_c13_explode|back_moya', 'ew782_hit_main|glow_flor', 'ew815_sand_mass|smoke', 'sv_ew0840_at_slash|oya', 'sv_ew0874_bullet|bullet']);
// 9G : ombres projetées sur le décor et ondulations de l'air, faites pour le rendu de Violet
// (téracristallisation : obon = disque noir de 30 m de la cinématique, un mur ici ; bg_back est
//  le plateau fissuré sur lequel pousse l'aragonite : il reste affiché)
// (Légendes Arceus : « Light » = source de lumière, « oya » = parent sans image : des carrés blancs ici)
const CBT_FX_VOILES_9G = /^la_ew449_\w+\|(HIT_)?(up_)?oya$|^la_[^|]*\|Light(_|$|\d)|^(sv|za|la)_[^|]*\|(decal|dist(_|$|ortion))|^sv_ej_transform01_[^|]*\|(bg_(?!back$)|obon$)/;
// pas d'image ni de forme : un parent invisible, qui ne fait que porter d'autres particules
const cbtFxCache = (nom, e) => e.nuanceur === 1 || (!e.geo && !e.images.some(Boolean)) || CBT_FX_VOILES.has(nom + '|' + e.nom) || CBT_FX_VOILES_9G.test(nom + '|' + e.nom);
const CBT_TERA_COEUR = 0.25;  // taille du cœur hexagonal : celle du bijou au centre de l'orbe

return { racine, oublie, occlusion3D, boite3D, tapisRoulant3D, variante3D, majTeraFx, renduTera3D, pistesTextures3D, textures3D, visibilite3D, cadre3D, bouclesVivantes3D, relanceBoucles3D, tera3D, majLustre3D, majMasqueTera3D, morceauxDeForme3D, masqueOgerpon3D, capeOgerpon3D, teraForce3D, formeFichier3D, images3D, libere3D, indexChimeres, cbtNuage, cbtAnimeNuage, cbtOteNuage, cbtTete, cbtAuraDynamax, CBT_AURA_DYN, CODES_TERA, CBT,
  peau: (oui) => { peauTera = !!oui; }, nouveauModele: () => ++JETON3D };
})();
