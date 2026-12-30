// L'application installée (ASSISTANTE-219) : affiche les notifications, et une page claire
// quand il n'y a pas de réseau. AUCUNE page n'est gardée sur le téléphone : elles portent des
// noms et des numéros de clients.
const HORS_LIGNE = `<!doctype html><html lang="fr"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Pas de réseau — Helmane</title>
<body style="margin:0;min-height:100vh;display:grid;place-content:center;gap:1rem;padding:1.5rem;
text-align:center;font-family:system-ui,sans-serif;background:#22130A;color:#FFF3E2">
<h1 style="margin:0">Pas de réseau</h1><p style="margin:0">Marie continue de répondre au téléphone.</p>
<p style="margin:0"><a href="" style="color:#FFC65C">Réessayer</a></p>`;

self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (event) => event.waitUntil(self.clients.claim()));

self.addEventListener("fetch", (event) => {
  // Un formulaire envoyé sans réseau garde l'erreur du navigateur, qui sait le renvoyer.
  if (event.request.mode !== "navigate" || event.request.method !== "GET") return;
  event.respondWith(fetch(event.request).catch(() => new Response(HORS_LIGNE, {
    status: 503, headers: { "Content-Type": "text/html; charset=utf-8" } })));
});

self.addEventListener("push", (event) => {
  const recu = event.data?.json() ?? {};
  event.waitUntil(self.registration.showNotification(recu.titre || "Helmane", {
    body: recu.texte || "",
    icon: "/admin/static/icone-192.png",
    badge: "/admin/static/badge-96.png",
    lang: "fr",
    data: { chemin: recu.chemin },
  }));
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  // Jamais ailleurs que dans l'admin, quoi que dise le message.
  const cible = new URL(event.notification.data?.chemin || "/admin/", self.location.origin);
  const adresse = cible.origin === self.location.origin && cible.pathname.startsWith("/admin/")
    ? cible.href : `${self.location.origin}/admin/`;
  event.waitUntil((async () => {
    const [ouverte] = await self.clients.matchAll({ type: "window" });
    if (!ouverte) return self.clients.openWindow(adresse);
    await ouverte.focus();
    return ouverte.navigate(adresse);
  })());
});
