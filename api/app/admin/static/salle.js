// Plan de salle (ASSISTANTE-213) : le dessin de la liste que le serveur a rendue.
//
// La liste (`#plan`) est la seule source : positions, noms et places se lisent dans ses
// attributs data-*. Glisser une table envoie sa position au serveur, qui rend le plan de
// nouveau ; le dessin est alors refait depuis cette réponse, jamais depuis ce qu'on espérait.
//
// Une image n'est calculée que lorsque quelque chose bouge : une tablette posée en salle
// toute la soirée ne doit pas chauffer pour un dessin immobile.
import {
  AmbientLight, BoxGeometry, BufferAttribute, BufferGeometry, CylinderGeometry, DirectionalLight, Group, Mesh,
  MeshLambertMaterial,
  OrthographicCamera, PCFShadowMap, Plane, Raycaster, Scene, SphereGeometry, Vector2, Vector3, WebGLRenderer,
} from "./three-0.188.0.min.js";

const CM = 0.01;                 // la scène est en mètres
const PAS = 10;                  // une table se pose tous les 10 cm
const VUES = { relief: new Vector3(0.42, 1, 0.95), plat: new Vector3(0, 1, 0) };
const cadre = document.createElement("div");
let rendu = null;
let scene = null;
let camera = null;
let objets = [];                 // { groupe, etiquette, cle, x, y, hauteur }
let vue = "relief";
let choisi = null;
let prevu = false;
let prise = null;                // l'objet tenu : { objet, doigt, ecart, depart, bouge }

try {
  vue = localStorage.getItem("salle-vue") === "plat" ? "plat" : "relief";
} catch { /* stockage refusé : la vue par défaut */ }

try {
  rendu = new WebGLRenderer({ antialias: true, alpha: true });
  rendu.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  rendu.shadowMap.enabled = true;
  rendu.shadowMap.type = PCFShadowMap;
  cadre.append(rendu.domElement);
  cadre.setAttribute("aria-hidden", "true");   // la liste, à côté, dit la même chose
} catch { rendu = null; }        // pas de 3D ici : la liste reste, avec les mêmes gestes

const plan = () => document.getElementById("plan");
const service = plan()?.dataset.mode === "service";
const nombre = (element, champ) => Number(element.dataset[champ]) || 0;

function boite(groupe, [l, h, p], [x, y, z], matiere) {
  const bloc = new Mesh(new BoxGeometry(l, h, p), matiere);
  bloc.position.set(x, y, z);
  bloc.castShadow = bloc.receiveShadow = true;
  groupe.add(bloc);
  return bloc;
}

function chaise(groupe, x, z, angle, bois) {
  const siege = new Group();
  boite(siege, [0.4, 0.05, 0.4], [0, 0.45, 0], bois);
  boite(siege, [0.4, 0.42, 0.05], [0, 0.68, 0.18], bois);
  for (const cote of [-0.17, 0.17]) {
    for (const fond of [-0.17, 0.17]) boite(siege, [0.04, 0.45, 0.04], [cote, 0.22, fond], bois);
  }
  siege.position.set(x, 0, z);
  siege.rotation.y = angle;
  groupe.add(siege);
}

// Une chaise fait six morceaux : soixante tables en demandaient plus de mille à la carte
// graphique à chaque image. Fondus par matière, il en reste deux par table.
function fondre(groupe) {
  groupe.updateMatrixWorld(true);
  const parMatiere = new Map();
  groupe.traverse((noeud) => {
    if (!noeud.isMesh) return;
    const forme = noeud.geometry.toNonIndexed().applyMatrix4(noeud.matrixWorld);
    noeud.geometry.dispose();
    parMatiere.set(noeud.material, [...(parMatiere.get(noeud.material) ?? []), forme]);
  });
  groupe.clear();
  for (const [matiere, formes] of parMatiere) {
    const fondue = new BufferGeometry();
    for (const champ of ["position", "normal"]) {
      const suite = new Float32Array(formes.reduce((n, f) => n + f.attributes[champ].array.length, 0));
      let debut = 0;
      for (const f of formes) { suite.set(f.attributes[champ].array, debut); debut += f.attributes[champ].array.length; }
      fondue.setAttribute(champ, new BufferAttribute(suite, 3));
    }
    formes.forEach((f) => f.dispose());
    const bloc = new Mesh(fondue, matiere);
    bloc.castShadow = bloc.receiveShadow = true;
    groupe.add(bloc);
  }
}

function dessinerTable(groupe, donnees, matieres) {
  const places = nombre(donnees, "places");
  if (donnees.dataset.forme === "ronde") {
    // Assez de tour pour 60 cm par personne.
    const rayon = Math.max(0.35, (places * 0.6) / (2 * Math.PI));
    const plateau = new Mesh(new CylinderGeometry(rayon, rayon, 0.05, 40), matieres.table);
    plateau.position.y = 0.75;
    plateau.castShadow = plateau.receiveShadow = true;
    groupe.add(plateau);
    for (let i = 0; i < places; i += 1) {
      const angle = (i / places) * 2 * Math.PI;
      chaise(groupe, Math.sin(angle) * (rayon + 0.22), Math.cos(angle) * (rayon + 0.22), angle, matieres.bois);
    }
  } else {
    const devant = Math.ceil(places / 2);
    const longueur = Math.max(0.7, devant * 0.65);
    boite(groupe, [longueur, 0.05, 0.75], [0, 0.75, 0], matieres.table);
    for (let i = 0; i < places; i += 1) {
      const rang = i < devant ? i : i - devant;
      const total = i < devant ? devant : places - devant;
      const x = (rang - (total - 1) / 2) * 0.65;
      if (i < devant) chaise(groupe, x, 0.58, 0, matieres.bois);
      else chaise(groupe, x, -0.58, Math.PI, matieres.bois);
    }
  }
  boite(groupe, [0.1, 0.72, 0.1], [0, 0.36, 0], matieres.bois);
  return 1.05;
}

function dessinerDecor(groupe, donnees, matieres) {
  const l = nombre(donnees, "largeur") * CM;
  const p = nombre(donnees, "profondeur") * CM;
  if (donnees.dataset.genre === "plante") {
    boite(groupe, [l * 0.6, 0.35, p * 0.6], [0, 0.175, 0], matieres.bois);
    const feuilles = new Mesh(new SphereGeometry(Math.max(l, p) / 2, 16, 12), matieres.plante);
    feuilles.position.y = 0.35 + Math.max(l, p) / 2.4;
    feuilles.castShadow = true;
    groupe.add(feuilles);
    return 1.2;
  }
  const hauteur = donnees.dataset.genre === "bar" ? 1.1 : 1.3;
  boite(groupe, [l, hauteur, p], [0, hauteur / 2, 0], donnees.dataset.genre === "bar" ? matieres.bois : matieres.mur);
  return hauteur;
}

function etiqueter(donnees) {
  if (!donnees.dataset.nom) return null;
  const etiquette = document.createElement("div");
  etiquette.className = "salle-etiquette";
  const places = document.createElement("small");
  places.textContent = donnees.dataset.detail || `${donnees.dataset.places} pl.`;
  if (donnees.dataset.etat) etiquette.dataset.etat = donnees.dataset.etat;
  etiquette.append(donnees.dataset.nom, places);   // du texte, jamais du balisage
  cadre.append(etiquette);
  return etiquette;
}

function vider() {
  scene?.traverse((noeud) => { noeud.geometry?.dispose(); noeud.material?.dispose(); noeud.dispose?.(); });   // et la carte d'ombre du soleil
  objets.forEach((objet) => objet.etiquette?.remove());
  objets = [];
}

const taille = new ResizeObserver(() => { if (scene && cadre.isConnected) { cadrer(); redessiner(); } });

function construire() {
  const section = plan();
  const place = document.getElementById("dessin");
  if (!rendu || !section || !place) return;
  prise = null;
  vider();
  place.replaceChildren(cadre);
  taille.disconnect();
  taille.observe(place);
  section.querySelector(".salle-vues").hidden = false;
  const teinte = getComputedStyle(place);
  const matiere = (nom) => new MeshLambertMaterial({ color: teinte.getPropertyValue(`--salle-${nom}`).trim() });
  const etats = { libre: matiere("libre"), reservee: matiere("reservee"), occupee: matiere("occupee") };
  const matieres = { table: matiere("table"), bois: matiere("bois"), mur: matiere("mur"), plante: matiere("plante") };
  const l = nombre(section, "largeur") * CM;
  const p = nombre(section, "profondeur") * CM;
  const dehors = section.dataset.genre === "terrasse";

  scene = new Scene();
  scene.add(new AmbientLight(0xffffff, 1.9));
  const soleil = new DirectionalLight(0xffffff, 1.7);
  const portee = Math.max(l, p);
  soleil.position.set(l / 2 - portee * 0.5, portee * 1.2, p / 2 + portee * 0.35);
  soleil.target.position.set(l / 2, 0, p / 2);
  soleil.castShadow = true;
  soleil.shadow.mapSize.set(2048, 2048);
  Object.assign(soleil.shadow.camera, { left: -portee, right: portee, top: portee, bottom: -portee, far: portee * 4 });
  scene.add(soleil, soleil.target);

  const sol = boite(scene, [l + 0.2, 0.1, p + 0.2], [l / 2, -0.05, p / 2], matiere(dehors ? "sol-dehors" : "sol"));
  sol.castShadow = false;
  if (dehors) {
    for (let x = 0.4; x < l; x += 1.2) {
      boite(scene, [0.9, 0.35, 0.3], [Math.min(x + 0.1, l - 0.45), 0.175, -0.05], matieres.bois);
      boite(scene, [0.85, 0.35, 0.28], [Math.min(x + 0.1, l - 0.45), 0.5, -0.05], matieres.plante);
    }
  } else {
    boite(scene, [l + 0.2, 1.3, 0.1], [l / 2, 0.65, -0.05], matieres.mur);
    boite(scene, [0.1, 1.3, p + 0.1], [-0.05, 0.65, p / 2], matieres.mur);
  }

  for (const donnees of section.querySelectorAll("[data-objet]")) {
    const groupe = new Group();
    const table = donnees.dataset.objet.startsWith("tables-");
    const hauteur = table ? dessinerTable(groupe, donnees, { ...matieres, table: etats[donnees.dataset.etat] ?? matieres.table })
      : dessinerDecor(groupe, donnees, matieres);
    fondre(groupe);
    groupe.rotation.y = (-nombre(donnees, "rotation") * Math.PI) / 180;
    const objet = { groupe, hauteur, etiquette: etiqueter(donnees), cle: donnees.dataset.objet,
                    x: nombre(donnees, "x"), y: nombre(donnees, "y") };
    groupe.position.set(objet.x * CM, 0, objet.y * CM);
    groupe.traverse((noeud) => { noeud.userData.objet = objet; });
    scene.add(groupe);
    objets.push(objet);
  }
  choisi = section.querySelector("[data-objet][open]")?.dataset.objet ?? null;
  montrerLaVue();
}

// La caméra cadre l'espace entier, quelles que soient ses proportions et celles de l'écran.
function cadrer() {
  const section = plan();
  const l = nombre(section, "largeur") * CM;
  const p = nombre(section, "profondeur") * CM;
  const centre = new Vector3(l / 2, 0, p / 2);
  camera = new OrthographicCamera(-1, 1, 1, -1, 0.1, 400);
  camera.up.set(0, vue === "plat" ? 0 : 1, vue === "plat" ? -1 : 0);
  camera.position.copy(VUES[vue]).normalize().multiplyScalar(100).add(centre);
  camera.lookAt(centre);
  camera.updateMatrixWorld();
  let [gauche, droite, bas, haut] = [Infinity, -Infinity, Infinity, -Infinity];
  for (const x of [-0.2, l + 0.2]) {
    for (const y of [0, 1.5]) {
      for (const z of [-0.2, p + 0.2]) {
        const coin = new Vector3(x, y, z).applyMatrix4(camera.matrixWorldInverse);
        gauche = Math.min(gauche, coin.x); droite = Math.max(droite, coin.x);
        bas = Math.min(bas, coin.y); haut = Math.max(haut, coin.y);
      }
    }
  }
  const largeur = cadre.parentElement.clientWidth;
  const hauteur = cadre.parentElement.clientHeight;
  rendu.setSize(largeur, hauteur);
  const demi = Math.max((haut - bas) / 2, ((droite - gauche) / 2) * (hauteur / largeur)) * 1.04;
  const [mx, my] = [(gauche + droite) / 2, (bas + haut) / 2];
  camera.top = my + demi;
  camera.bottom = my - demi;
  camera.left = mx - demi * (largeur / hauteur);
  camera.right = mx + demi * (largeur / hauteur);
  camera.updateProjectionMatrix();
  // Une grande salle sur un petit écran : le nom seul, sinon les étiquettes se couvrent.
  cadre.classList.toggle("serre", hauteur / (2 * demi) < 48);
}

function montrerLaVue() {
  for (const bouton of plan().querySelectorAll("[data-vue-salle]")) {
    bouton.setAttribute("aria-pressed", String(bouton.dataset.vueSalle === vue));
  }
  cadrer();
  redessiner();
}

function redessiner() {
  if (prevu) return;
  prevu = true;
  requestAnimationFrame(() => {
    prevu = false;
    if (!scene || !cadre.isConnected) return;
    rendu.render(scene, camera);
    const { clientWidth: largeur, clientHeight: hauteur } = rendu.domElement;
    for (const objet of objets) {
      if (!objet.etiquette) continue;
      const point = objet.groupe.position.clone().setY(vue === "plat" ? 0.8 : objet.hauteur).project(camera);
      const x = ((point.x + 1) / 2) * largeur;
      const y = ((1 - point.y) / 2) * hauteur;
      objet.etiquette.style.transform = `translate(${x}px, ${y}px) translate(-50%, ${vue === "plat" ? "-50%" : "-100%"})`;
      objet.etiquette.classList.toggle("choisie", objet.cle === choisi);
    }
  });
}

const rayon = new Raycaster();
const plancher = new Plane(new Vector3(0, 1, 0), 0);

function viser(event) {
  const zone = rendu.domElement.getBoundingClientRect();
  rayon.setFromCamera(new Vector2(((event.clientX - zone.left) / zone.width) * 2 - 1,
                                  1 - ((event.clientY - zone.top) / zone.height) * 2), camera);
}
function objetVise(event) {
  viser(event);
  return rayon.intersectObjects(objets.map((o) => o.groupe), true)[0]?.object.userData.objet ?? null;
}
function pointAuSol(event) {
  viser(event);
  return rayon.ray.intersectPlane(plancher, new Vector3());
}

function choisir(cle) {
  choisi = cle;
  const fiche = plan().querySelector(`[data-objet="${cle}"]`);
  if (fiche) {
    fiche.open = true;
    fiche.scrollIntoView({ block: "nearest" });
  }
  redessiner();
}

if (rendu) {
  const toile = rendu.domElement;
  toile.addEventListener("pointerdown", (event) => {
    if (service || prise || event.button !== 0) return;
    const objet = objetVise(event);
    const sol = objet && pointAuSol(event);
    if (!sol) return;
    prise = { objet, doigt: event.pointerId, bouge: false, depart: [event.clientX, event.clientY],
              ecart: [objet.x * CM - sol.x, objet.y * CM - sol.z] };
    toile.setPointerCapture(event.pointerId);
  });
  // Au doigt, le navigateur ferait défiler la page : on ne le retient que sur une table.
  toile.addEventListener("touchstart", (event) => {
    if (!service && event.touches.length === 1 && objetVise(event.touches[0])) event.preventDefault();
  }, { passive: false });
  toile.addEventListener("pointermove", (event) => {
    if (!prise) {
      if (event.pointerType === "mouse") toile.style.cursor = objetVise(event) ? (service ? "pointer" : "grab") : "";
      return;
    }
    if (event.pointerId !== prise.doigt) return;   // un deuxième doigt posé sur l'écran
    const [x0, y0] = prise.depart;
    if (!prise.bouge && Math.hypot(event.clientX - x0, event.clientY - y0) < 6) return;
    prise.bouge = true;
    const sol = pointAuSol(event);
    if (!sol) return;
    const section = plan();
    const poser = (metres, champ) => Math.max(0, Math.min(nombre(section, champ), Math.round(metres / CM / PAS) * PAS));
    prise.x = poser(sol.x + prise.ecart[0], "largeur");
    prise.y = poser(sol.z + prise.ecart[1], "profondeur");
    prise.objet.groupe.position.set(prise.x * CM, 0, prise.y * CM);
    redessiner();
  });
  toile.addEventListener("pointerup", (event) => {
    if (event.pointerId !== prise?.doigt) return;
    const { objet, bouge, x, y } = prise;
    prise = null;
    if (!bouge) { choisir(objet.cle); return; }
    if (x === undefined) return;
    window.htmx.ajax("POST", `${plan().dataset.base}/${objet.cle.replace("-", "/")}/position`,
      { source: plan(), target: "#plan", swap: "outerHTML", values: { x, y } });
  });
  // En service on touche, on ne glisse pas. Au clic et non à la levée du doigt : ouvrir la fiche fait
  // défiler la page, et le clic qui suit tomberait sur un de ses boutons (vu sur un écran de téléphone).
  toile.addEventListener("click", (event) => {
    if (!service) return;
    // L'étiquette d'abord : sur un téléphone, elle est plus grande que la table qu'elle nomme.
    const objet = objets.find((o) => {
      const zone = o.etiquette?.getBoundingClientRect();
      return zone && event.clientX >= zone.left && event.clientX <= zone.right
        && event.clientY >= zone.top && event.clientY <= zone.bottom;
    }) ?? objetVise(event);
    if (objet?.cle.startsWith("tables-")) choisir(objet.cle);
  });
  toile.addEventListener("pointercancel", (event) => {
    if (event.pointerId !== prise?.doigt) return;
    prise.objet.groupe.position.set(prise.objet.x * CM, 0, prise.objet.y * CM);
    prise = null;
    redessiner();
  });

  document.addEventListener("click", (event) => {
    const bouton = event.target instanceof Element ? event.target.closest("[data-vue-salle]") : null;
    if (!bouton) return;
    vue = bouton.dataset.vueSalle;
    try { localStorage.setItem("salle-vue", vue); } catch { /* tant pis : le choix vaut pour cette page */ }
    montrerLaVue();
  });
  // `toggle` ne remonte pas : écouté en capture, puisque la liste est remplacée à chaque écriture.
  document.addEventListener("toggle", (event) => {
    const fiche = event.target;
    if (!(fiche instanceof HTMLDetailsElement) || !fiche.dataset.objet) return;
    if (fiche.open) choisi = fiche.dataset.objet;
    else if (choisi === fiche.dataset.objet) choisi = null;
    redessiner();
  }, true);
  document.addEventListener("htmx:afterSwap", (event) => {
    // Un refus ne rend que son message : la table glissée revient où elle est vraiment.
    if (["plan", "salle-refus"].includes(event.detail.target?.id)) construire();
  });
  // Une tablette mise en veille peut perdre sa carte graphique : au retour, le dessin serait vide.
  toile.addEventListener("webglcontextrestored", redessiner);
  construire();
}

// Un geste qui n'a pas été enregistré doit se voir, et la table revenir où elle est vraiment.
const echec = document.getElementById("salle-echec");
for (const nom of ["htmx:responseError", "htmx:sendError", "htmx:timeout"]) {
  document.addEventListener(nom, (event) => {
    if (service && event.detail.requestConfig?.verb === "get") return;   // le bandeau de coupure le dira
    echec.hidden = false;
    construire();
  });
}
document.addEventListener("htmx:afterSwap", () => {
  echec.hidden = true;
  // Recharger la page doit montrer le même étage.
  window.history.replaceState(window.history.state, "", plan()?.dataset.adresse || window.location.pathname);
});

// --- Service : l'écran se tient à jour tout seul (ASSISTANTE-214) ---------------------------
if (service) {
  const FIGE_APRES_MS = 35000;      // trois rechargements manqués
  const REFUS_LU_MS = 15000;        // un refus reste affiché le temps d'être lu
  const DOIGT_OUBLIE_MS = 10000;    // une levée du doigt jamais reçue ne fige pas l'écran
  const CHOIX_OUBLIE_MS = 90000;    // un choix de table laissé ouvert ne fige pas l'écran
  const coupe = document.getElementById("salle-coupe");
  let recu = Date.now();
  let dernier = "";                 // la dernière réponse posée : identique, on ne redessine rien
  let choixDepuis = 0;              // 0 = personne ne choisit de table
  let refusA = 0;
  let reglageA = 0;                 // dernière frappe dans le jour ou l'heure
  let doigtDepuis = 0;              // 0 = aucun doigt posé
  let ficheDemandee = null;
  const estAuto = (event) => event.detail.requestConfig?.path?.includes("auto=1");

  document.addEventListener("pointerdown", (event) => { if (event.button === 0) doigtDepuis = Date.now(); });
  // Le clic suit la levée du doigt : on attend qu'il soit passé.
  for (const fin of ["pointerup", "pointercancel"]) {
    document.addEventListener(fin, () => setTimeout(() => { doigtDepuis = 0; }, 50));
  }
  document.addEventListener("input", (event) => {
    if (event.target.closest?.(".salle-choix")) choixDepuis = Date.now();
    if (event.target.closest?.(".salle-quand")) reglageA = Date.now();
  });
  document.addEventListener("htmx:configRequest", (event) => {
    if (!event.detail.path.includes("auto=1")) {
      event.detail.timeout = 0;     // hérité du rechargement : un geste lent n'est pas un geste perdu
      return;
    }
    ficheDemandee = plan().querySelector("details[data-objet][open]")?.dataset.objet ?? null;
    if (ficheDemandee) event.detail.parameters.ouvert = ficheDemandee;
  });
  document.addEventListener("htmx:beforeOnLoad", (event) => {
    if (event.detail.xhr.status !== 401 || !estAuto(event)) return;
    event.preventDefault();         // sinon l'écran partirait sur la page de connexion sans rien dire
    coupe.hidden = false;
    recu = 0;
  });
  document.addEventListener("htmx:beforeSwap", (event) => {
    const { xhr, target } = event.detail;
    if (target?.id?.startsWith("choix-")) { if (xhr.status === 200) choixDepuis = Date.now(); return; }
    if (xhr.status === 409 || xhr.status === 422) {
      refusA = Date.now();
      dernier = "";                 // le rechargement suivant effacera le message, même si rien n'a changé
    }
    if (target?.id !== "plan") return;
    if (estAuto(event)) {
      if (xhr.status !== 200) return;
      recu = Date.now();
      const ouverte = plan().querySelector("details[data-objet][open]")?.dataset.objet ?? null;
      const choisit = choixDepuis && Date.now() - choixDepuis < CHOIX_OUBLIE_MS;
      const regle = Date.now() - reglageA < 5000 || Date.now() - refusA < REFUS_LU_MS;
      if (Date.now() - doigtDepuis < DOIGT_OUBLIE_MS || choisit || regle || ouverte !== ficheDemandee || xhr.responseText === dernier) {
        event.detail.shouldSwap = false;
        return;
      }
    }
    recu = Date.now();
    choixDepuis = 0;
    dernier = xhr.responseText;
  });
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "visible" && recu) recu = Date.now();   // au réveil, laisser un rechargement
  });
  setInterval(() => { coupe.hidden = Date.now() - recu < FIGE_APRES_MS; }, 1000);
}

// En dernier : un rechargement retenu ci-dessus laisse la page, donc ses fiches, telles quelles.
// Une seule fiche ouverte par groupe : le plan qui arrive, posé avant que l'ancien ne parte, se
// verrait refermer la sienne, et le clavier perdrait sa place.
document.addEventListener("htmx:beforeSwap", (event) => {
  if (event.detail.target?.id !== "plan" || !event.detail.shouldSwap) return;
  for (const fiche of plan().querySelectorAll("details[name]")) fiche.removeAttribute("name");
});
