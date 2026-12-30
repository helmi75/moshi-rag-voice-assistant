"""Accès SQLite partagé (tenants, réservations, comptes admin, journal des appels).

Migrations : `PRAGMA user_version` sert de compteur ; chaque script de _MIGRATIONS est
appliqué une seule fois, dans l'ordre, et reste idempotent (IF NOT EXISTS) en double
sécurité — une base déjà migrée à la main ne casse pas.
"""
import asyncio
import os
import sqlite3

DB_PATH = os.getenv("DB_PATH", "./data/app.db")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS tenants (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    business_type TEXT NOT NULL DEFAULT 'restaurant',
    phone_number TEXT UNIQUE NOT NULL,
    language TEXT NOT NULL DEFAULT 'fr-FR',
    greeting TEXT,
    knowledge_base TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS reservations (
    id INTEGER PRIMARY KEY,
    tenant_id INTEGER NOT NULL REFERENCES tenants(id),
    customer_name TEXT NOT NULL,
    customer_phone TEXT,
    date TEXT NOT NULL,
    time TEXT NOT NULL,
    party_size INTEGER NOT NULL,
    notes TEXT,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);
"""

# Migrations versionnées (v1 = plateforme admin : comptes + journal des appels).
_MIGRATIONS: list[str] = [
    # v1 — users (super-admin + restaurateurs) et calls (journal des appels).
    """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY,
    email TEXT UNIQUE NOT NULL,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('superadmin', 'restaurateur')),
    tenant_id INTEGER REFERENCES tenants(id) ON DELETE CASCADE,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

CREATE TABLE IF NOT EXISTS calls (
    id INTEGER PRIMARY KEY,
    call_sid TEXT UNIQUE,
    tenant_id INTEGER NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    started_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    ended_at TEXT,
    duration_seconds REAL,
    status TEXT NOT NULL DEFAULT 'in_progress',
    transcript TEXT,
    summary TEXT,
    reservation_id INTEGER REFERENCES reservations(id) ON DELETE SET NULL,
    estimated_cost REAL
);

CREATE INDEX IF NOT EXISTS idx_calls_tenant_started ON calls(tenant_id, started_at);
CREATE INDEX IF NOT EXISTS idx_reservations_tenant ON reservations(tenant_id);
""",
    # v2 — greeting_customized : marque un accueil personnalisé par le restaurateur.
    # seed_demo_tenant réaligne l'accueil du tenant démo sur le défaut à chaque démarrage ;
    # sans ce flag, cela ÉCRASE l'accueil qu'un client a personnalisé dans l'admin.
    """
ALTER TABLE tenants ADD COLUMN greeting_customized INTEGER NOT NULL DEFAULT 0;
""",
    # v3 — caller_number : le numéro de l'appelant, connu dès l'ouverture du stream
    # (customParameters.From) mais jusqu'ici jeté. L'admin ne pouvait donc pas dire QUI
    # avait appelé, sauf si l'appel avait débouché sur une réservation.
    """
ALTER TABLE calls ADD COLUMN caller_number TEXT;
""",
    # v4 — turn_latencies : les blancs ressentis par l'appelant (JSON, en ms), mesurés
    # tour par tour. Sans ça, diagnostiquer une lenteur imposait de lire les journaux
    # du conteneur — qui repartent de zéro à CHAQUE déploiement, donc l'appel qu'on
    # veut analyser a déjà disparu. C'est aussi la seule source honnête pour afficher
    # une latence dans l'admin.
    """
ALTER TABLE calls ADD COLUMN turn_latencies TEXT;
""",
    # v5 — voice : la voix de l'assistante, par établissement. Elle n'existait que comme
    # variable d'environnement globale, donc tout le parc parlait de la même voix. NULL
    # = « la voix par défaut du parc », ce qui laisse MOSHI_TTS_VOICE piloter les
    # établissements qui n'ont rien choisi (cf. voice/voices.py:resolve).
    """
ALTER TABLE tenants ADD COLUMN voice TEXT;
""",
    # v6 — supervision : ardoise clé/valeur du module de supervision. Elle porte les
    # constats qui ne peuvent pas être calculés dans la sonde elle-même (la relève des
    # alertes Twilio, qui exige un appel réseau) et sert accessoirement de test
    # d'écriture réel : lire prouve que la base répond, pas qu'elle accepte encore une
    # réservation — un disque plein laisse passer les SELECT.
    """
CREATE TABLE IF NOT EXISTS supervision (
    cle TEXT PRIMARY KEY,
    valeur TEXT NOT NULL,
    maj_le TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);
""",
    # v7 — plan : la formule commerciale de l'établissement (#31). NULL = la formule par
    # défaut du catalogue, ce qui laisse le parc existant fonctionner sans qu'on ait à
    # lui attribuer un plan avant qu'une facturation existe. Comme pour `voice`, une
    # valeur hors catalogue est ignorée par app/plans.py:resolve — un plafond doit
    # toujours venir d'une formule que quelqu'un a réellement vendue.
    """
ALTER TABLE tenants ADD COLUMN plan TEXT;
""",
    # v8 — cancelled_at : une annulation par téléphone (#33) n'efface pas la ligne, elle
    # l'horodate. Supprimer ferait disparaître la preuve le jour où un client affirme
    # avoir annulé et où le restaurant a gardé la table — c'est précisément le litige
    # qu'une annulation automatisée rend possible. NULL = réservation active ; toute
    # requête qui COMPTE des couverts doit exclure les annulées, sinon la salle paraît
    # pleine alors qu'elle ne l'est pas.
    """
ALTER TABLE reservations ADD COLUMN cancelled_at TEXT;
""",
    # v9 — journal et recording_bytes : de quoi DIAGNOSTIQUER un appel raté (#88).
    #
    # `turn_latencies` (v4) donne une liste d'entiers nus : on sait qu'un blanc a duré
    # 3 s, jamais lequel des étages l'a produit, ni ce que l'appelant avait dit. Les
    # quatre symptômes constatés — blancs, incompréhension, coupures, ton — laissaient
    # donc EXACTEMENT la même trace. `journal` porte la chronologie corrélée : le blanc
    # décomposé par étage, la décision de fin de tour, les interruptions, le texte
    # entendu en regard du texte dit. NULL = appel antérieur à la mesure, ou journal
    # perdu : afficher des zéros à la place serait pire, on affiche « pas de mesure ».
    #
    # `recording_bytes` fait le lien avec les fichiers audio du volume. NULL = pas
    # d'enregistrement (désactivé, disque plein, échec) ; 0 = tenté mais rien écrit.
    # C'est aussi ce que lit la purge pour savoir quels fichiers effacer — sans cette
    # colonne, elle devrait balayer un répertoire, ce qui est plus fragile.
    """
ALTER TABLE calls ADD COLUMN journal TEXT;
ALTER TABLE calls ADD COLUMN recording_bytes INTEGER;
""",
    # v10 — messages : tenir la promesse faite au téléphone.
    #
    # Le prompt demandait déjà de « prendre le message et annoncer un rappel », et
    # l'assistante le disait — dans 5 appels réels sur 10. Mais aucun outil ne
    # l'enregistrait : le message n'existait que dans la transcription, et le
    # restaurateur n'avait AUCUN signal qu'un rappel était attendu. Une candidature
    # perdue est un désagrément ; un client à qui on promet un rappel qui ne viendra
    # jamais est une promesse rompue, et c'est plus grave qu'un blanc de deux secondes.
    #
    # `handled_at` NULL = à traiter. C'est la seule colonne d'état : on ne modélise pas
    # un cycle de vie que personne n'a demandé.
    """
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tenant_id INTEGER NOT NULL,
    call_id INTEGER,
    caller_number TEXT,
    customer_name TEXT,
    subject TEXT NOT NULL,
    details TEXT,
    created_at TEXT NOT NULL,
    handled_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_messages_tenant ON messages(tenant_id, handled_at);
CREATE INDEX IF NOT EXISTS idx_messages_call ON messages(call_id);
""",
    # v11 — opening_hours : les horaires d'ouverture structurés (JSON, app/disponibilite.py).
    #
    # Jusqu'ici check_availability répondait TOUJOURS « disponible » : ni jour de fermeture
    # ni heure de service, seulement la fiche « Horaires » en texte libre relue par le
    # modèle à chaque tour. Une table un lundi de fermeture était possible — promise au
    # client, impossible à honorer. NULL = non renseigné : aucun refus, comme avant, et
    # l'alerte du parc le signale ; c'est ce qui laisse le parc existant fonctionner sans
    # qu'on ait à saisir des horaires avant de déployer.
    """
ALTER TABLE tenants ADD COLUMN opening_hours TEXT;
""",
    # v12 — notify_email : une adresse de notification en plus des comptes restaurateurs
    # (app/notifications.py). Les comptes ont déjà un e-mail ; ce champ sert au gérant qui
    # veut aussi une boîte partagée (salle@…) sans créer un compte pour elle. NULL = rien
    # en plus. Migration séparée de v11 : une migration livrée ne se réécrit pas.
    """
ALTER TABLE tenants ADD COLUMN notify_email TEXT;
""",
    # v13 — index des chemins parcourus PENDANT un appel : le comptage des couverts d'une
    # date (check_availability, salle de contrôle) et la recherche par numéro
    # (find_reservation, nom du dernier passage). Sans eux, SQLite relit toutes les
    # réservations de l'établissement à chaque outil. (tenant_id, date) rend l'ancien
    # index (tenant_id) redondant. calls(caller_number) sert le droit à l'effacement.
    """
CREATE INDEX IF NOT EXISTS idx_reservations_tenant_date ON reservations(tenant_id, date);
CREATE INDEX IF NOT EXISTS idx_reservations_appelant
    ON reservations(tenant_id, customer_phone, date);
CREATE INDEX IF NOT EXISTS idx_calls_appelant ON calls(caller_number);
DROP INDEX IF EXISTS idx_reservations_tenant;
""",
    # v14 — carnet de réservations par établissement (SCRUM-83, app/connecteurs/).
    # booking_provider NULL = le nôtre, comme avant : le parc existant n'a rien à régler.
    # calls.reservation_externe : l'identifiant d'une réservation écrite dans un carnet
    # externe (resOS). reservation_id est une clé étrangère vers NOTRE table : elle
    # refuserait un identifiant qui n'existe pas chez nous. La clé API resOS, elle, n'est
    # PAS ici : elle ouvre toutes les données du restaurant et la base part dans les
    # sauvegardes — elle vit dans le .env (RESOS_API_KEYS).
    """
ALTER TABLE tenants ADD COLUMN booking_provider TEXT;
ALTER TABLE calls ADD COLUMN reservation_externe TEXT;
""",
    # v15 — messages.numero_rappel : le numéro DICTÉ par l'appelant pour être rappelé.
    # Appel 192 (27/09/2026) : numéro masqué, l'assistante a noté « zéro six, quarante-
    # cinq… » à voix haute, mais le message était déjà parti sans lui — l'équipe ne
    # pouvait pas rappeler. Colonne à part, jamais mêlée à caller_number : celui-là vient
    # du réseau et identifie l'appelant ; celui-ci n'est qu'un « rappelez-moi ici ».
    """
ALTER TABLE messages ADD COLUMN numero_rappel TEXT;
""",
    # v16 — bascule sur Mistral (SCRUM-94, décision de Helmi le 28/09/2026) et coût réel
    # par appel (SCRUM-99).
    #
    # Voix : les quatre identifiants du matin passent au nom que leur donne Mistral ; les
    # voix Moshi ne se choisissent plus — NULL = la voix par défaut du parc (Marie neutre).
    #
    # Coût : jusqu'ici un seul chiffre, calculé à la minute avec un GPU à 2 c/min. Un appel
    # en voix Mistral se paie aux caractères, Gemini aux jetons, Twilio à la minute
    # ENTAMÉE : on range les quatre postes, figés au tarif du jour de l'appel, pour que la
    # répartition de l'admin soit une somme et non une seconde estimation. L'historique
    # reçoit la décomposition de la formule qui l'avait chiffré, Deepgram au tarif nova-3
    # (corrigé le 30/08 dans le code, pas dans les appels d'avant), et le total devient la
    # somme de ses postes. Deux rechiffrages :
    #  - les appels en voix Mistral (après le déploiement de 13h50 UTC le 28/09) : 0 GPU,
    #    voix aux caractères dits, Twilio à la minute entamée ;
    #  - les appels du banc d'essai (`CABANC…`) : pas de Twilio, et la durée ACTIVE lue au
    #    journal. Huit d'entre eux (10/09) sont restés connectés sept heures pour ~80 s de
    #    conversation : 80 $ fictifs sur les 97 $ affichés.
    """
UPDATE tenants SET voice = CASE voice
    WHEN 'voxtral/marie-neutre' THEN 'voxtral/fr_marie_neutral'
    WHEN 'voxtral/marie-joyeuse' THEN 'voxtral/fr_marie_happy'
    WHEN 'voxtral/marie-curieuse' THEN 'voxtral/fr_marie_curious'
    WHEN 'voxtral/marie-enthousiaste' THEN 'voxtral/fr_marie_excited'
    ELSE NULL END;
ALTER TABLE calls ADD COLUMN cout_telephonie REAL;
ALTER TABLE calls ADD COLUMN cout_transcription REAL;
ALTER TABLE calls ADD COLUMN cout_comprehension REAL;
ALTER TABLE calls ADD COLUMN cout_voix REAL;
ALTER TABLE calls ADD COLUMN voix_fournisseur TEXT;
UPDATE calls SET
    cout_telephonie = duration_seconds / 60.0 * 0.0085,
    cout_transcription = duration_seconds / 60.0 * 0.0092,
    cout_voix = duration_seconds / 60.0 * 0.02,
    cout_comprehension = 0.0035,
    voix_fournisseur = 'moshi'
  WHERE estimated_cost IS NOT NULL AND duration_seconds IS NOT NULL
    AND started_at < '2026-09-28T13:50:00Z';
UPDATE calls SET
    cout_telephonie = ((CAST(duration_seconds AS INTEGER) + 59) / 60) * 0.01,
    cout_transcription = duration_seconds / 60.0 * 0.0092,
    cout_voix = COALESCE((SELECT SUM(LENGTH(json_extract(value, '$.content')))
                          FROM json_each(calls.transcript)
                          WHERE json_extract(value, '$.role') = 'assistant'), 0) * 0.000016,
    cout_comprehension = 0.0035,
    voix_fournisseur = 'voxtral'
  WHERE estimated_cost IS NOT NULL AND duration_seconds IS NOT NULL
    AND started_at >= '2026-09-28T13:50:00Z';
UPDATE calls SET
    cout_telephonie = 0,
    cout_transcription = MIN(duration_seconds,
        COALESCE(json_extract(journal, '$.evenements[#-1].t_ms') / 1000.0 + 5, duration_seconds))
        / 60.0 * 0.0092,
    cout_voix = MIN(duration_seconds,
        COALESCE(json_extract(journal, '$.evenements[#-1].t_ms') / 1000.0 + 5, duration_seconds))
        / 60.0 * 0.02
  WHERE call_sid LIKE 'CABANC%' AND voix_fournisseur = 'moshi';
UPDATE calls SET estimated_cost =
    cout_telephonie + cout_transcription + cout_voix + cout_comprehension
  WHERE cout_telephonie IS NOT NULL;
""",
    # v17 — ASSISTANTE-118 : en cas de panne, l'appel est renvoyé vers le restaurant.
    #  - `numero_secours` : la ligne qui sonne alors (le fixe, sinon le portable du
    #    gérant). NULL = pas de renvoi possible, on prend un message.
    #  - `secours_motif` : pourquoi l'assistante a passé la main (voix, modèle,
    #    transcription, pipeline, flux) — NULL pour un appel qu'elle a traité.
    #  - `secours_secondes` : la durée de la communication renvoyée, facturée par Twilio
    #    en plus de l'appel reçu.
    """
ALTER TABLE tenants ADD COLUMN numero_secours TEXT;
ALTER TABLE calls ADD COLUMN secours_motif TEXT;
ALTER TABLE calls ADD COLUMN secours_secondes INTEGER;
""",
    # v18 — ASSISTANTE-119 : « Rappelez-moi » sur le site, Marie appelle le numéro laissé.
    #  - `rappels` : une ligne par demande ACCEPTÉE. C'est elle qui tient les plafonds
    #    (par numéro, par jour) : comptés sur le journal des appels, ils laisseraient
    #    faire sonner dix fois un numéro qui ne décroche pas. Une demande refusée
    #    (numéro invalide, plafond atteint) n'est pas écrite : rien à conserver.
    #  - `calls.sortant` : l'appel est parti de chez nous. Twilio le facture au tarif
    #    sortant, deux à quatre fois celui d'un appel reçu.
    """
CREATE TABLE IF NOT EXISTS rappels (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    numero TEXT,
    statut TEXT NOT NULL,
    call_sid TEXT,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);
CREATE INDEX IF NOT EXISTS idx_rappels_date ON rappels(created_at);
ALTER TABLE calls ADD COLUMN sortant INTEGER;
""",
    # v19 — le moteur de l'appel se choisit par établissement, dans l'admin (05/10/2026).
    #  Jusque-là GPT-Live ne servait que les établissements nommés dans le .env
    #  (GPT_LIVE_ETABLISSEMENTS) : un réglage que seul un redéploiement changeait.
    #  NULL = aucun choix enregistré : l'ancien réglage vaut encore (voice/live.py:moteur),
    #  si bien que cette migration ne change le moteur d'aucun établissement.
    """
ALTER TABLE tenants ADD COLUMN moteur_voix TEXT;
""",
    # v20 — ASSISTANTE-185 : formulaire de contact du site. Le message est gardé en base
    #  et lu dans l'admin (/admin/contacts) : l'e-mail n'est qu'une alerte, et le SMTP
    #  peut ne pas être configuré. Aucune adresse IP n'y est stockée.
    """
CREATE TABLE IF NOT EXISTS contacts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    nom TEXT NOT NULL,
    email TEXT NOT NULL,
    telephone TEXT,
    etablissement TEXT,
    message TEXT NOT NULL,
    lu_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_contacts_date ON contacts(created_at);
""",
    # v21 — ASSISTANTE-139 : démonstration personnalisée. Helmi prépare, avant un rendez-vous,
    #  un établissement de démonstration au nom du restaurant démarché, à partir de son site.
    #  `champs` (JSON) porte chaque information avec sa citation-source ; `tenant_id` est
    #  l'établissement créé à la validation. Conservée 30 jours puis effacée (app/rgpd.py).
    """
CREATE TABLE IF NOT EXISTS demonstrations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    nom TEXT NOT NULL,
    ville TEXT NOT NULL,
    site_url TEXT NOT NULL,
    etat TEXT NOT NULL DEFAULT 'a_relire' CHECK (etat IN ('a_relire', 'prete', 'effacee')),
    champs TEXT NOT NULL DEFAULT '{}',
    tenant_id INTEGER,
    validee_at TEXT,
    cout_usd REAL,
    jetons INTEGER
);
CREATE INDEX IF NOT EXISTS idx_demonstrations_date ON demonstrations(created_at);
""",
    # v22 — ASSISTANTE-192 : traces lisibles de la recette d'appels automatique. L'établissement
    #  d'essai est purgé après chaque scénario ; sans cette archive, rien ne reste à relire.
    #  `conversation` est une liste JSON de tours ; `audio` le nom (hexadécimal) du dossier copié
    #  sous RECETTE_ARCHIVE_DIR. Client simulé, voix de synthèse : aucune donnée personnelle.
    #  Conservée 30 jours puis effacée (app/rgpd.py).
    """
CREATE TABLE IF NOT EXISTS recettes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    version TEXT,
    cout REAL NOT NULL DEFAULT 0,
    scenarios INTEGER NOT NULL DEFAULT 0,
    echecs INTEGER NOT NULL DEFAULT 0,
    etage2 INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_recettes_date ON recettes(created_at);
CREATE TABLE IF NOT EXISTS recette_scenarios (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    recette_id INTEGER NOT NULL REFERENCES recettes(id) ON DELETE CASCADE,
    rang INTEGER NOT NULL,
    etage INTEGER,
    moteur TEXT,
    scenario TEXT,
    recette TEXT,
    titre TEXT,
    etat TEXT,
    preuve TEXT,
    cout REAL NOT NULL DEFAULT 0,
    conversation TEXT NOT NULL DEFAULT '[]',
    audio TEXT
);
CREATE INDEX IF NOT EXISTS idx_recette_scenarios_recette ON recette_scenarios(recette_id);
""",
    # v23 — ASSISTANTE-197 : une démonstration ne garde que l'établissement qui porte son numéro
    # (`demo-<id>`). Un identifiant libéré par le parc avait été rendu à l'établissement d'une
    # autre démonstration (préproduction, 19/11/2026). La démonstration revient « à relire ».
    """
UPDATE demonstrations SET tenant_id = NULL, etat = 'a_relire', validee_at = NULL
WHERE tenant_id IS NOT NULL AND NOT EXISTS (
    SELECT 1 FROM tenants t WHERE t.id = demonstrations.tenant_id
                              AND t.phone_number = 'demo-' || demonstrations.id);
""",
    # v24 — ASSISTANTE-154 : SMS de confirmation au client après sa réservation. Éteint
    #  partout (DEFAULT 0) : rien ne change en production tant que le super-admin n'a pas
    #  allumé l'établissement. `sms_expediteur` vide = nom dérivé de celui du restaurant.
    #  `cout_sms` : ce que Twilio a facturé pour cet appel (segments × tarif).
    """
ALTER TABLE tenants ADD COLUMN sms_actif INTEGER NOT NULL DEFAULT 0;
ALTER TABLE tenants ADD COLUMN sms_expediteur TEXT;
ALTER TABLE calls ADD COLUMN cout_sms REAL;
""",
    # v25 — ASSISTANTE-198 : le restaurateur paie ses SMS (0,20 € HT le SMS). Il lui faut un
    #  COMPTE, pas un coût : `cout_sms` est en dollars et suit les segments, la facture suit
    #  les SMS. `sms_plafond` : son plafond mensuel, NULL = aucun. Les SMS déjà partis avant
    #  cette version (un par appel chiffré, envoyés depuis le 23/11) sont repris au compte.
    """
ALTER TABLE tenants ADD COLUMN sms_plafond INTEGER;
ALTER TABLE calls ADD COLUMN sms_envoyes INTEGER;
UPDATE calls SET sms_envoyes = 1 WHERE cout_sms > 0;
""",
    # v26 — ASSISTANTE-204 : resOS est retiré du code, aucun restaurant ne s'en servait
    #  (vérifié le 05/12/2026 en production et en préproduction). Un établissement resté
    #  sur resOS ou sur son faux resOS retombe sur notre carnet. La colonne reste : une
    #  migration livrée ne se défait pas, et `calls.reservation_externe` garde l'historique.
    """
UPDATE tenants SET booking_provider = 'interne'
WHERE booking_provider IN ('resos', 'resos_demo');
""",
    # v27 — ASSISTANTE-208 : commandes à emporter. Éteint partout (DEFAULT 0). Montants en
    #  CENTIMES. Une ligne de commande copie le nom et le prix de la carte : elle ne renvoie
    #  pas au plat, qui peut changer ou disparaître. `numero` : le numéro du jour, en cuisine.
    """
ALTER TABLE tenants ADD COLUMN commandes_actives INTEGER NOT NULL DEFAULT 0;
ALTER TABLE tenants ADD COLUMN commandes_delai_min INTEGER NOT NULL DEFAULT 20;
ALTER TABLE tenants ADD COLUMN commandes_pause INTEGER NOT NULL DEFAULT 0;

CREATE TABLE IF NOT EXISTS carte_articles (
    id INTEGER PRIMARY KEY,
    tenant_id INTEGER NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    categorie TEXT NOT NULL,
    nom TEXT NOT NULL,
    prix INTEGER NOT NULL,
    disponible INTEGER NOT NULL DEFAULT 1,
    position INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_carte_articles_tenant ON carte_articles(tenant_id, position);

CREATE TABLE IF NOT EXISTS carte_options (
    id INTEGER PRIMARY KEY,
    article_id INTEGER NOT NULL REFERENCES carte_articles(id) ON DELETE CASCADE,
    groupe TEXT NOT NULL,
    nom TEXT NOT NULL,
    supplement INTEGER NOT NULL DEFAULT 0,
    obligatoire INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_carte_options_article ON carte_options(article_id);

CREATE TABLE IF NOT EXISTS commandes (
    id INTEGER PRIMARY KEY,
    tenant_id INTEGER NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    call_id INTEGER REFERENCES calls(id) ON DELETE SET NULL,
    numero INTEGER NOT NULL,
    customer_name TEXT NOT NULL,
    customer_phone TEXT,
    numero_rappel TEXT,
    jour TEXT NOT NULL,
    heure TEXT NOT NULL,
    statut TEXT NOT NULL DEFAULT 'nouvelle'
        CHECK (statut IN ('nouvelle', 'en_preparation', 'terminee')),
    total INTEGER NOT NULL,
    notes TEXT,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    en_preparation_at TEXT,
    terminee_at TEXT,
    cancelled_at TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_commandes_jour ON commandes(tenant_id, jour, numero);
CREATE INDEX IF NOT EXISTS idx_commandes_telephone ON commandes(customer_phone);
CREATE INDEX IF NOT EXISTS idx_commandes_appel ON commandes(call_id);

CREATE TABLE IF NOT EXISTS commande_lignes (
    id INTEGER PRIMARY KEY,
    commande_id INTEGER NOT NULL REFERENCES commandes(id) ON DELETE CASCADE,
    nom TEXT NOT NULL,
    quantite INTEGER NOT NULL,
    prix INTEGER NOT NULL,
    options TEXT NOT NULL DEFAULT '',
    note TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_commande_lignes_commande ON commande_lignes(commande_id);
""",
    # v28 — ASSISTANTE-213 : le plan de salle. Positions et dimensions en CENTIMÈTRES. Une
    #  table et un décor n'ont pas de tenant_id : ils le tiennent de leur espace.
    """
CREATE TABLE IF NOT EXISTS salle_espaces (
    id INTEGER PRIMARY KEY,
    tenant_id INTEGER NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    nom TEXT NOT NULL,
    genre TEXT NOT NULL DEFAULT 'salle' CHECK (genre IN ('salle', 'terrasse')),
    largeur INTEGER NOT NULL,
    profondeur INTEGER NOT NULL,
    position INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_salle_espaces_tenant ON salle_espaces(tenant_id, position);

CREATE TABLE IF NOT EXISTS salle_tables (
    id INTEGER PRIMARY KEY,
    espace_id INTEGER NOT NULL REFERENCES salle_espaces(id) ON DELETE CASCADE,
    nom TEXT NOT NULL,
    forme TEXT NOT NULL CHECK (forme IN ('ronde', 'rectangle')),
    places INTEGER NOT NULL,
    x INTEGER NOT NULL,
    y INTEGER NOT NULL,
    rotation INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_salle_tables_espace ON salle_tables(espace_id);

CREATE TABLE IF NOT EXISTS salle_decors (
    id INTEGER PRIMARY KEY,
    espace_id INTEGER NOT NULL REFERENCES salle_espaces(id) ON DELETE CASCADE,
    genre TEXT NOT NULL CHECK (genre IN ('mur', 'bar', 'plante')),
    x INTEGER NOT NULL,
    y INTEGER NOT NULL,
    largeur INTEGER NOT NULL,
    profondeur INTEGER NOT NULL,
    rotation INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_salle_decors_espace ON salle_decors(espace_id);
""",
    # v29 — ASSISTANTE-214 : les réservations sur les tables. Plusieurs tables possibles pour un
    #  grand groupe. Table ou réservation supprimée, le lien part avec elle.
    """
ALTER TABLE tenants ADD COLUMN duree_table_min INTEGER NOT NULL DEFAULT 120;
ALTER TABLE reservations ADD COLUMN installee_at TEXT;
ALTER TABLE reservations ADD COLUMN liberee_at TEXT;
ALTER TABLE salle_tables ADD COLUMN occupee_jusqu_a TEXT;

CREATE TABLE IF NOT EXISTS reservation_tables (
    reservation_id INTEGER NOT NULL REFERENCES reservations(id) ON DELETE CASCADE,
    table_id INTEGER NOT NULL REFERENCES salle_tables(id) ON DELETE CASCADE,
    PRIMARY KEY (reservation_id, table_id)
);
CREATE INDEX IF NOT EXISTS idx_reservation_tables_table ON reservation_tables(table_id);
""",
    # v30 — ASSISTANTE-219 : l'application Android. `session_version` monte à chaque changement de
    #  mot de passe et ferme les sessions ouvertes ; `appareils` : où envoyer les notifications.
    """
ALTER TABLE users ADD COLUMN session_version INTEGER NOT NULL DEFAULT 1;

CREATE TABLE IF NOT EXISTS appareils (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    adresse TEXT NOT NULL UNIQUE,
    empreinte TEXT NOT NULL,
    cle TEXT NOT NULL,
    secret TEXT NOT NULL,
    nom TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    dernier_envoi_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_appareils_compte ON appareils(user_id);
""",
]


# Durabilité des écritures. En mode WAL, `NORMAL` garantit la cohérence de la base
# après un crash du processus ; seule une coupure de courant peut perdre les dernières
# transactions validées. `FULL` (défaut SQLite) impose un fsync par transaction, et
# c'est ce qui coûtait 5 s de préparation à chaque test (12 commits de migrations sur
# un disque Docker). `OFF` n'a de sens que sous pytest, sur une base jetable.
_SYNCHRONOUS_ADMIS = ("OFF", "NORMAL", "FULL", "EXTRA")


def _synchronous() -> str:
    valeur = os.getenv("DB_SYNCHRONOUS", "NORMAL").strip().upper()
    return valeur if valeur in _SYNCHRONOUS_ADMIS else "NORMAL"


def get_conn() -> sqlite3.Connection:
    directory = os.path.dirname(DB_PATH)
    if directory:
        os.makedirs(directory, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    # busy_timeout : le dashboard admin lit pendant qu'un appel écrit — sans ça, SQLite
    # renvoie « database is locked » sous accès concurrent. Le mode WAL, lui, est une
    # propriété du FICHIER, posée une fois par init_db().
    conn.execute("PRAGMA busy_timeout = 5000")
    conn.execute(f"PRAGMA synchronous = {_synchronous()}")
    return conn


async def hors_boucle(fn, *args, **kwargs):
    """Exécute un accès SQLite dans un thread, hors de la boucle d'événements.

    L'admin, la purge et les appels tournent dans le MÊME processus ; Twilio attend une
    trame audio toutes les 20 ms. Un accès qui attend un verrou (`busy_timeout` : jusqu'à
    5 s) depuis la boucle ferait bégayer la voix de tous les appels en cours. Les modules
    d'accès restent synchrones (simples à lire, à tester) ; c'est le site d'appel, quand
    il est dans une coroutine, qui les enveloppe ici."""
    return await asyncio.to_thread(fn, *args, **kwargs)


def init_db() -> None:
    with get_conn() as conn:
        # WAL est persistant dans le fichier : une seule fois suffit, ici. Lecteurs et
        # rédacteur ne se bloquent plus mutuellement.
        conn.execute("PRAGMA journal_mode = WAL")
        conn.executescript(_SCHEMA)
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        for i, script in enumerate(_MIGRATIONS[version:], start=version + 1):
            conn.executescript(script)
            conn.execute(f"PRAGMA user_version = {i}")
