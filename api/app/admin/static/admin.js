// Comportements sans script en ligne.
//
// Les filtres se soumettaient par `onchange="this.form.submit()"` en attribut. La CSP
// range ces attributs avec le script en ligne : les autoriser imposerait
// `script-src 'unsafe-inline'`, ce qui rendrait la CSP à peu près inutile — or c'est
// précisément elle qui protège l'admin si un nom d'établissement ou une note de
// réservation contenait un jour du balisage.
document.addEventListener("change", (event) => {
  const champ = event.target;
  if (champ instanceof Element && champ.hasAttribute("data-autosubmit")) {
    champ.form?.submit();
  }
});

// Une saisie refusée (HTTP 422) ou un conflit (HTTP 409 : la base a changé entre-temps,
// « Ce que l'IA sait ») revient avec le fragment et son message d'erreur : htmx 1.9
// n'affiche pas les réponses 4xx par défaut, et la ligne resterait figée sans dire
// pourquoi l'enregistrement n'a pas eu lieu.
document.addEventListener("htmx:beforeSwap", (event) => {
  if (event.detail.xhr.status === 422 || event.detail.xhr.status === 409) {
    event.detail.shouldSwap = true;
    event.detail.isError = false;
  }
});

// Réservations : sur un téléphone, la grille du mois est illisible — la vue du jour
// s'ouvre d'elle-même, tant qu'aucune vue n'a été choisie (SCRUM-112).
if (document.querySelector("[data-vue-implicite]")
    && window.matchMedia("(max-width: 640px)").matches) {
  const adresse = new URL(window.location.href);
  adresse.searchParams.set("vue", "jour");
  window.location.replace(adresse.toString());
}

// Page « Voix & accueil » : le lecteur fait entendre la voix SÉLECTIONNÉE dans la liste,
// avant même de l'enregistrer. L'adresse de l'extrait est portée par l'option.
document.addEventListener("change", (event) => {
  const liste = event.target;
  if (!(liste instanceof HTMLSelectElement) || !liste.dataset.extraitCible) return;
  const lecteur = document.getElementById(liste.dataset.extraitCible);
  const adresse = liste.selectedOptions[0]?.dataset.extrait;
  if (lecteur instanceof HTMLAudioElement && adresse) {
    lecteur.pause();
    lecteur.src = adresse;
  }
});

// Thème (ASSISTANTE-114) : la page bascule au clic, sans attendre le serveur ; la requête
// htmx du formulaire ne fait que retenir le choix. Sans htmx, le formulaire part et la
// page revient déjà dans le bon thème.
function appliquerTheme(formulaire, valeur) {
  const racine = document.documentElement;
  if (valeur === "auto") racine.removeAttribute("data-theme");
  else racine.setAttribute("data-theme", valeur);
  document.querySelector('meta[name="color-scheme"]')
    ?.setAttribute("content", valeur === "auto" ? "light dark" : valeur);
  for (const bouton of formulaire.querySelectorAll("button[value]")) {
    bouton.setAttribute("aria-pressed", String(bouton.value === valeur));
  }
}

document.addEventListener("click", (event) => {
  const bouton = event.target instanceof Element
    ? event.target.closest(".theme-choix button[value]") : null;
  if (!bouton) return;
  bouton.form.dataset.avant = document.documentElement.getAttribute("data-theme") || "auto";
  appliquerTheme(bouton.form, bouton.value);
});

// Le choix n'a pas pu être retenu (session expirée, jeton périmé, réseau coupé) : la page
// revient au thème d'avant, au lieu d'afficher un thème que la page suivante aurait perdu
// sans rien dire.
for (const echec of ["htmx:responseError", "htmx:sendError", "htmx:timeout"]) {
  document.addEventListener(echec, (event) => {
    const formulaire = event.target instanceof Element
      ? event.target.closest(".theme-choix") : null;
    if (formulaire?.dataset.avant) appliquerTheme(formulaire, formulaire.dataset.avant);
  });
}

// Graphiques (ASSISTANTE-115) : au survol, au toucher ou au clavier, une bulle donne la
// date et la valeur de la barre — un jour sans activité compris. Le texte vient des
// attributs data-* posés par charts.py et entre par textContent : jamais du balisage.
const bulle = document.createElement("div");
bulle.className = "viz-bulle";
bulle.setAttribute("role", "tooltip");
bulle.hidden = true;
const bulleValeur = document.createElement("strong");
const bulleQuand = document.createElement("span");
bulle.append(bulleValeur, bulleQuand);
document.body.append(bulle);

function barreVisee(event) {
  return event.target instanceof Element ? event.target.closest(".viz-barre") : null;
}

function montrerBulle(barre) {
  // Le <title> du SVG est le repli quand ce script ne tourne pas : ici, il ferait une
  // seconde infobulle, celle du navigateur, par-dessus la nôtre.
  barre.querySelector("title")?.remove();
  bulleValeur.textContent = barre.dataset.valeur || "";
  bulleQuand.textContent = barre.dataset.quand || "";
  bulle.hidden = false;
  // Au-dessus de la barre ; au-dessus de la ligne de base pour un jour à zéro ; en
  // dessous si le haut de l'écran manque.
  const colonne = barre.getBoundingClientRect();
  const marque = barre.querySelector(".viz-marque");
  const sommet = marque ? marque.getBoundingClientRect().top : colonne.bottom;
  const taille = bulle.getBoundingClientRect();
  const gauche = Math.min(Math.max(8, colonne.left + colonne.width / 2 - taille.width / 2),
                          window.innerWidth - taille.width - 8);
  let haut = sommet - taille.height - 10;
  if (haut < 8) haut = colonne.bottom + 10;
  bulle.style.left = `${gauche}px`;
  bulle.style.top = `${haut}px`;
}

function cacherBulle() {
  bulle.hidden = true;
}

document.addEventListener("pointerover", (event) => {
  const barre = barreVisee(event);
  if (barre) montrerBulle(barre);
  else if (!bulle.hidden) cacherBulle();
});
document.addEventListener("pointerout", (event) => {
  // La souris quitte la fenêtre. Au doigt, ce même événement suit CHAQUE levée du doigt :
  // la bulle se refermait aussitôt posée — elle reste jusqu'au toucher suivant ailleurs.
  if (event.pointerType === "mouse" && !event.relatedTarget) cacherBulle();
});
document.addEventListener("focusin", (event) => {
  const barre = barreVisee(event);
  if (barre) montrerBulle(barre);
});
document.addEventListener("focusout", (event) => {
  if (barreVisee(event)) cacherBulle();
});
window.addEventListener("scroll", cacherBulle, { passive: true });

// Au clavier, un graphique est UN arrêt de tabulation (le dernier jour) : les flèches
// parcourent les jours, au lieu de trente arrêts par graphique.
document.addEventListener("keydown", (event) => {
  const barre = barreVisee(event);
  if (!barre || !barre.ownerSVGElement) return;
  const barres = [...barre.ownerSVGElement.querySelectorAll(".viz-barre")];
  const i = barres.indexOf(barre);
  const cible = barres[{ ArrowLeft: i - 1, ArrowRight: i + 1, Home: 0,
                         End: barres.length - 1 }[event.key]];
  if (!cible) return;
  event.preventDefault();
  barre.setAttribute("tabindex", "-1");
  cible.setAttribute("tabindex", "0");
  cible.focus();
});

// Sur un téléphone, un graphique de trente jours défile dans sa carte (admin.css,
// `.viz-dense`) : on l'amène sur le jour le plus récent, celui qu'on vient y lire. Les
// graphiques arrivent par htmx, d'où le second branchement.
function allerAuDernierJour(racine) {
  racine.querySelectorAll(".viz-dense .chart-block").forEach((cadre) => {
    cadre.scrollLeft = cadre.scrollWidth;
  });
}
allerAuDernierJour(document);
document.addEventListener("htmx:afterSwap", (event) => {
  if (event.target instanceof Element) allerAuDernierJour(event.target);
});

// Menu du téléphone : le bouton aux trois barres déroule la navigation et la referme.
// L'état est porté par `data-ouvert` sur la barre (la feuille de style fait le reste) et
// par `aria-expanded` sur le bouton. Échap et un toucher hors de la barre referment.
function basculerMenu(ouvrir) {
  const barre = document.querySelector(".sidebar");
  const bouton = document.querySelector("[data-menu]");
  if (!barre || !bouton) return;
  barre.toggleAttribute("data-ouvert", ouvrir);
  bouton.setAttribute("aria-expanded", ouvrir ? "true" : "false");
}
document.addEventListener("click", (event) => {
  const barre = document.querySelector(".sidebar");
  if (!barre || !(event.target instanceof Element)) return;
  if (event.target.closest("[data-menu]")) {
    basculerMenu(!barre.hasAttribute("data-ouvert"));
  } else if (barre.hasAttribute("data-ouvert") && !event.target.closest(".sidebar")) {
    basculerMenu(false);
  }
});
document.addEventListener("keydown", (event) => {
  const barre = document.querySelector(".sidebar");
  if (event.key !== "Escape" || !barre || !barre.hasAttribute("data-ouvert")) return;
  basculerMenu(false);
  document.querySelector("[data-menu]")?.focus();
});

// Appels, sur téléphone : la page tient en une colonne, et la fiche tombait sous les
// vingt-cinq lignes de la liste. Sous 900 px (le seuil de la feuille de style), le nœud de
// la fiche est glissé juste sous la ligne ouverte, puis la ligne est amenée en haut de
// l'écran. Au-dessus, ou sans appel ouvert, il retrouve sa place dans `.split`. Le nœud est
// déplacé, pas copié : `#call-pane` reste unique. Sans script, l'ancre du lien suffit.
const ecranEtroit = window.matchMedia("(max-width: 900px)");

function placerLaFiche(faireDefiler) {
  const fiche = document.getElementById("call-pane");
  const vue = document.getElementById("calls-view");
  if (!fiche || !vue) return;
  const ligne = vue.querySelector('a.card-row[aria-current="true"]');
  // Sans `open=` dans l'adresse, c'est le serveur qui a ouvert l'appel le plus récent :
  // personne n'a rien touché, la liste reste en tête et la fiche à sa place.
  const choisi = new URLSearchParams(window.location.search).has("open");
  if (ecranEtroit.matches && ligne && choisi) {
    if (ligne.nextElementSibling !== fiche) ligne.after(fiche);
    if (faireDefiler) {
      const calme = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
      ligne.scrollIntoView({ block: "start", behavior: calme ? "auto" : "smooth" });
    }
  } else if (fiche.parentElement !== vue) {
    vue.append(fiche);
  }
}
placerLaFiche(true);
document.addEventListener("htmx:afterSettle", () => placerLaFiche(true));
// Le bouton retour ne passe pas par `afterSettle` quand htmx relit la page au serveur.
document.addEventListener("htmx:historyRestore", () => placerLaFiche(false));
ecranEtroit.addEventListener("change", () => placerLaFiche(false));

// Écran des commandes (ASSISTANTE-209). Le tableau se recharge seul ; ce bloc s'occupe de ce
// que le serveur ne peut pas faire : le son, l'écran allumé, le glisser-déposer, et surtout
// dire quand l'écran n'est PLUS à jour — figé sans le dire, il ferait rater des commandes.
const ecranCommandes = document.getElementById("ecran-commandes");
if (ecranCommandes) {
  const FIGE_APRES_MS = 12000;   // quatre rechargements manqués
  const coupe = document.getElementById("ecran-coupe");
  const session = document.getElementById("ecran-session");
  let dernierRecu = Date.now();
  let doigtPose = false;
  let carteEnMain = null;
  let audio = null;
  let veille = null;

  const nouvelles = () => [...document.querySelectorAll('[data-etape="nouvelle"] [data-commande]')]
    .map((carte) => carte.dataset.commande);
  const connues = new Set(nouvelles());

  // Deux notes synthétisées : aucun fichier à charger, donc rien qui manque hors connexion.
  function sonner(frequences) {
    if (!audio) return;
    frequences.forEach((frequence, i) => {
      const note = audio.createOscillator();
      const volume = audio.createGain();
      const debut = audio.currentTime + i * 0.22;
      note.frequency.value = frequence;
      volume.gain.setValueAtTime(0.0001, debut);
      volume.gain.exponentialRampToValueAtTime(0.5, debut + 0.02);
      volume.gain.exponentialRampToValueAtTime(0.0001, debut + 0.2);
      note.connect(volume).connect(audio.destination);
      note.start(debut);
      note.stop(debut + 0.21);
    });
  }

  async function garderAllume() {
    try {
      veille = await navigator.wakeLock?.request("screen");
    } catch { veille = null; }   // refusé (batterie faible) : l'écran s'éteindra, sans plus
  }

  function montrer(bandeau, visible) {
    if (bandeau.hidden === !visible) return;
    bandeau.hidden = !visible;
    if (visible) sonner([440, 330, 440, 330]);
  }

  ecranCommandes.addEventListener("click", (event) => {
    const bouton = event.target instanceof Element ? event.target.closest("button") : null;
    if (bouton?.hasAttribute("data-son")) {
      if (audio) { audio.close(); audio = null; }
      else { audio = new AudioContext(); sonner([660, 880]); garderAllume(); }
      bouton.setAttribute("aria-pressed", String(Boolean(audio)));
      bouton.textContent = audio ? "Couper le son" : "Activer le son";
    } else if (bouton?.hasAttribute("data-plein-ecran")) {
      const plein = document.body.classList.toggle("plein-ecran");
      if (plein) { document.documentElement.requestFullscreen?.().catch(() => {}); garderAllume(); }
      else if (document.fullscreenElement) document.exitFullscreen();
      bouton.setAttribute("aria-pressed", String(plein));
      bouton.textContent = plein ? "Quitter le plein écran" : "Plein écran";
    }
  });
  // Le navigateur relâche la veille quand l'onglet passe derrière, et peut suspendre le son.
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState !== "visible") return;
    dernierRecu = Date.now();   // au réveil, laisser le temps d'un rechargement avant l'alarme
    if (veille) garderAllume();
    audio?.resume();
  });

  // Échap quitte le plein écran sans passer par le bouton.
  document.addEventListener("fullscreenchange", () => {
    const bouton = ecranCommandes.querySelector('[data-plein-ecran][aria-pressed="true"]');
    if (!document.fullscreenElement && bouton) bouton.click();
  });

  // La confirmation d'une annulation, sans figer la page. Le tableau peut se recharger
  // pendant la question : la demande part donc du tableau, pas du bouton qui n'existe plus.
  const question = document.getElementById("ecran-confirmer");
  let aConfirmer = null;
  document.addEventListener("htmx:confirm", (event) => {
    const bouton = event.detail.elt;
    if (!bouton.hasAttribute("hx-confirm") || !ecranCommandes.contains(bouton)) return;
    event.preventDefault();
    aConfirmer = { adresse: bouton.getAttribute("hx-post"),
                   valeurs: JSON.parse(bouton.getAttribute("hx-vals")) };
    document.getElementById("ecran-confirmer-texte").textContent = bouton.getAttribute("hx-confirm");
    question.showModal();
  });
  question.addEventListener("click", (event) => {
    const bouton = event.target instanceof Element ? event.target.closest("button") : null;
    if (!bouton) return;
    if (bouton.hasAttribute("data-confirmer") && aConfirmer) agir(aConfirmer.adresse, aConfirmer.valeurs);
    question.close();
  });
  function agir(adresse, valeurs) {
    // `htmx.ajax` ne lit pas le `hx-sync` d'un bouton : on libère le tableau d'abord.
    window.htmx.trigger("#tableau", "htmx:abort");
    window.htmx.ajax("POST", adresse, { target: "#tableau", swap: "outerHTML", values: valeurs });
  }

  // Une action qui n'aboutit pas (jeton périmé, serveur en erreur, réseau) doit se voir : le
  // tableau, lui, continue de se recharger comme si de rien n'était.
  const refus = document.getElementById("ecran-refus");
  for (const echec of ["htmx:responseError", "htmx:sendError", "htmx:timeout"]) {
    document.addEventListener(echec, (event) => {
      if (event.detail.requestConfig?.verb === "post" && event.detail.xhr.status !== 401) montrer(refus, true);
    });
  }

  document.addEventListener("pointerdown", () => { doigtPose = true; });
  for (const fin of ["pointerup", "pointercancel"]) {
    // Le clic suit la levée du doigt : on attend qu'il soit passé.
    document.addEventListener(fin, () => setTimeout(() => { doigtPose = false; }, 50));
  }

  const estRechargement = (event) => event.detail.requestConfig?.verb === "get"
    && event.detail.elt?.id === "tableau";

  document.addEventListener("htmx:beforeOnLoad", (event) => {
    // Session expirée : htmx partirait sur la page de connexion sans rien dire.
    if (event.detail.xhr.status !== 401) return;
    event.preventDefault();
    montrer(session, true);
  });
  document.addEventListener("htmx:beforeSwap", (event) => {
    // Un remplacement retenu ne compte pas : retenu trop longtemps, le bandeau le dira.
    if (estRechargement(event) && (doigtPose || carteEnMain)) event.detail.shouldSwap = false;
    else if (event.detail.xhr.status === 200) dernierRecu = Date.now();
  });
  document.addEventListener("htmx:afterSwap", (event) => {
    if (event.detail.requestConfig?.verb === "post") montrer(refus, false);
    if (carteEnMain && !carteEnMain.isConnected) lacher();   // remplacée en plein glisser
    const presentes = nouvelles();
    if (presentes.some((id) => !connues.has(id))) sonner([660, 880, 660, 880]);
    presentes.forEach((id) => connues.add(id));
  });
  setInterval(() => {
    montrer(coupe, session.hidden && Date.now() - dernierRecu > FIGE_APRES_MS);
  }, 1000);

  // Glisser-déposer, à la souris. Au doigt, ce sont les boutons.
  const colonneSous = (event) => (carteEnMain && event.target instanceof Element
    ? event.target.closest(".tableau-colonne") : null);
  const eteindre = () => document.querySelectorAll(".depot")
    .forEach((colonne) => colonne.classList.remove("depot"));
  function lacher() {
    carteEnMain?.classList.remove("en-main");
    carteEnMain = null;
    doigtPose = false;   // un glisser se termine sans « pointerup »
    eteindre();
  }
  document.addEventListener("dragstart", (event) => {
    carteEnMain = event.target instanceof Element ? event.target.closest(".commande") : null;
    if (!carteEnMain) return;
    event.dataTransfer.effectAllowed = "move";
    event.dataTransfer.setData("text/plain", carteEnMain.dataset.commande);
    carteEnMain.classList.add("en-main");
  });
  document.addEventListener("dragover", (event) => {
    const colonne = colonneSous(event);
    eteindre();
    if (!colonne) return;
    event.preventDefault();
    colonne.classList.add("depot");
  });
  document.addEventListener("drop", (event) => {
    const colonne = colonneSous(event);
    if (!colonne) return;
    event.preventDefault();
    const { etapeVue: de, adresse } = carteEnMain.dataset;
    const vers = colonne.dataset.etape;
    if (de !== vers) agir(adresse, { de, vers });
    // La réponse remplace la carte tenue : son « dragend » n'arriverait jamais jusqu'ici, et
    // plus aucun rechargement ne passerait.
    lacher();
  });
  document.addEventListener("dragend", lacher);
}

// Application installée et notifications (ASSISTANTE-219). La permission se demande au toucher
// du bouton, jamais à l'ouverture : un refus est définitif pour le navigateur.
async function empreinteDe(adresse) {
  const octets = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(adresse));
  return [...new Uint8Array(octets)].map((o) => o.toString(16).padStart(2, "0")).join("").slice(0, 16);
}

async function preparerNotifications() {
  const carte = document.getElementById("ce-telephone");
  const formulaire = carte?.querySelector("form");
  const dire = (texte) => { if (carte) carte.querySelector("[data-etat]").textContent = texte; };
  if (!("serviceWorker" in navigator)) {
    dire("Ce navigateur ne sait pas recevoir de notifications. Ouvrez Helmane avec Chrome.");
    return;
  }
  await navigator.serviceWorker.register("/admin/sw.js", { scope: "/admin/" });
  const service = await navigator.serviceWorker.ready;
  if (!service.pushManager) {
    dire("Sur iPhone, ajoutez d'abord Helmane à l'écran d'accueil, puis ouvrez-la depuis là.");
    return;
  }
  const abonnement = await service.pushManager.getSubscription();
  const empreinte = abonnement ? await empreinteDe(abonnement.endpoint) : null;

  // La déconnexion dit au serveur quel téléphone cesse de recevoir.
  const sortie = document.querySelector('form[action="/admin/logout"]');
  if (sortie && empreinte) {
    const champ = document.createElement("input");
    Object.assign(champ, { type: "hidden", name: "appareil", value: empreinte });
    sortie.append(champ);
  }
  if (!carte) return;

  const ligne = empreinte && document.querySelector(`[data-appareil="${empreinte}"]`);
  if (ligne) {
    ligne.querySelector("[data-ici]").hidden = false;
    dire("Les notifications sont activées ici.");
    return;
  }
  if (Notification.permission === "denied") {
    dire("Les notifications sont bloquées. Autorisez-les pour Helmane dans les réglages du téléphone, puis revenez ici.");
    return;
  }
  dire("Les notifications ne sont pas activées ici.");
  formulaire.hidden = false;
  formulaire.addEventListener("submit", async (event) => {
    event.preventDefault();
    const bouton = formulaire.querySelector("button");
    bouton.disabled = true;
    try {
      if (await Notification.requestPermission() !== "granted") {
        dire("Vous avez refusé les notifications. Pour changer d'avis : réglages du téléphone, Helmane, Notifications.");
        return;
      }
      // Un abonnement resté d'avant (déconnexion, clé changée) serait rendu tel quel.
      await abonnement?.unsubscribe();
      const brut = atob(carte.dataset.cle.replaceAll("-", "+").replaceAll("_", "/"));
      const neuf = (await service.pushManager.subscribe({
        userVisibleOnly: true,
        applicationServerKey: Uint8Array.from(brut, (c) => c.charCodeAt(0)),
      })).toJSON();
      formulaire.elements.adresse.value = neuf.endpoint;
      formulaire.elements.cle.value = neuf.keys.p256dh;
      formulaire.elements.secret.value = neuf.keys.auth;
      formulaire.submit();
    } catch {
      dire("L'activation a échoué. Vérifiez le réseau, puis réessayez.");
    } finally {
      bouton.disabled = false;
    }
  });
}
preparerNotifications().catch(() => {
  const etat = document.querySelector("#ce-telephone [data-etat]");
  if (etat) etat.textContent = "Impossible de préparer les notifications. Rechargez la page.";
});
