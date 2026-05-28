# InboxPilot — Agent Fleet

> Flotte de 5 agents Python qui automatise la gestion de tes emails :
> **réception → classification → rédaction → validation → envoi**

Tu reçois un email → l'agent le lit, décide s'il nécessite une réponse, rédige un brouillon avec DeepSeek, et te demande ton accord via **Telegram** ou le **dashboard web** avant d'envoyer.

---

## Sommaire

1. [Comment ça marche](#comment-ça-marche)
2. [Prérequis](#prérequis)
3. [Étape 1 — Gmail App Password](#étape-1--gmail-app-password)
4. [Étape 2 — Bot Telegram](#étape-2--bot-telegram)
5. [Étape 3 — Clé API DeepSeek](#étape-3--clé-api-deepseek)
6. [Étape 4 — Configuration `.env`](#étape-4--configuration-env)
7. [Étape 5 — Lancement](#étape-5--lancement)
8. [Utilisation au quotidien](#utilisation-au-quotidien)
9. [Google Calendar (optionnel)](#google-calendar-optionnel)
10. [Personnalisation](#personnalisation)
11. [Coûts estimés](#coûts-estimés)
12. [Dépannage](#dépannage)

---

## Comment ça marche

```
Gmail (All Mail — IMAP)
    │
    ▼
┌─────────────────┐
│  Gmail Watcher   │  Polling toutes les 30s
└────────┬────────┘
         │
         ▼
┌─────────────────┐
│  Classifier      │  DeepSeek — triage (job_offer, client, spam...)
└────────┬────────┘
         │ needs_response?
         ▼
┌─────────────────┐
│  Drafter         │  DeepSeek — rédige la réponse
└────────┬────────┘
         │
         ▼
┌─────────────────┐     ┌──────────────────┐
│  Telegram Bot    │◄───►│  Ton téléphone    │
│  ✅ ✏️ ❌        │     └──────────────────┘
└────────┬────────┘
│  Dashboard Web   │◄───  http://localhost:8080
└────────┬────────┘
         │ approved
         ▼
┌─────────────────┐     ┌──────────────┐
│  Gmail Sender    │────►│  Calendar     │
│  SMTP            │     │  Rappel J+7   │
└─────────────────┘     └──────────────┘
```

Les emails classifiés comme `newsletter`, `spam` ou `other` sont ignorés silencieusement.
Seuls les emails qui demandent une réponse (`job_offer`, `client_request`, `follow_up`, `important`) déclenchent la rédaction.

---

## Prérequis

Avant de commencer, assure-toi d'avoir :

- **Docker** et **Docker Compose** installés ([installer Docker](https://docs.docker.com/get-docker/))
- Un compte **Gmail** avec accès IMAP activé
- Un smartphone avec **Telegram** installé
- ~10 minutes

---

## Étape 1 — Gmail App Password

Gmail ne permet pas d'utiliser ton mot de passe habituel pour les connexions IMAP/SMTP. Il faut créer un **mot de passe d'application** dédié.

1. Va sur [myaccount.google.com/security](https://myaccount.google.com/security)
2. Dans la section **"Comment vous vous connectez à Google"**, clique sur **Validation en deux étapes**
   - Si elle n'est pas activée, active-la maintenant (obligatoire)
3. Reviens sur [myaccount.google.com/security](https://myaccount.google.com/security)
4. Clique sur **Mots de passe des applications** (tu le verras seulement si la 2FA est active)
5. Dans le menu déroulant "Sélectionner une application", choisis **Autre (nom personnalisé)**
6. Saisis `InboxPilot` comme nom, puis clique **Créer**
7. Google affiche un code à **16 caractères** — copie-le immédiatement, il ne sera affiché qu'une fois

> Exemple : `abcd efgh ijkl mnop` → note-le sans les espaces : `abcdefghijklmnop`

---

## Étape 2 — Bot Telegram

Le bot Telegram te notifie quand un email arrive et te permet d'approuver, modifier ou ignorer chaque réponse proposée.

### Créer le bot

1. Ouvre Telegram et recherche **@BotFather**
2. Envoie `/newbot`
3. Choisis un nom affiché (ex : `Mon Assistant Email`)
4. Choisis un nom d'utilisateur unique terminant par `bot` (ex : `monemailbot`)
5. BotFather te donne un **token** de ce format : `123456789:ABCdefGHIjklMNOpqrsTUVwxyz`
   → Copie-le, c'est ta valeur `TELEGRAM_BOT_TOKEN`

### Récupérer ton Chat ID

1. Recherche **@userinfobot** dans Telegram
2. Envoie `/start`
3. Le bot répond avec ton **Id** (un nombre, ex : `123456789`)
   → C'est ta valeur `TELEGRAM_CHAT_ID`

### Activer le bot

Envoie n'importe quel message à ton nouveau bot (sinon il ne pourra pas t'écrire en premier).

---

## Étape 3 — Clé API DeepSeek

DeepSeek est le modèle IA utilisé pour classifier les emails et rédiger les réponses. Il est très bon marché.

1. Va sur [platform.deepseek.com](https://platform.deepseek.com)
2. Crée un compte (ou connecte-toi)
3. Dans ton tableau de bord, va dans **API Keys**
4. Clique **Create new secret key**
5. Copie la clé générée — c'est ta valeur `DEEPSEEK_API_KEY`

> Les nouveaux comptes reçoivent **5 millions de tokens offerts**, soit des mois d'utilisation normale.

---

## Étape 4 — Configuration `.env`

1. Clone ou télécharge le projet, puis entre dans le dossier :
   ```bash
   git clone <url-du-repo> inboxpilot
   cd inboxpilot
   ```

2. Copie le fichier exemple :
   ```bash
   cp .env.example .env
   ```

3. Ouvre `.env` avec ton éditeur :
   ```bash
   nano .env
   # ou : code .env / vim .env
   ```

4. Remplis toutes les variables :

| Variable | Où la trouver | Exemple |
|----------|---------------|---------|
| `DEEPSEEK_API_KEY` | Étape 3 | `sk-xxxxxxxxxxxxxxxx` |
| `GMAIL_ADDRESS` | Ton adresse Gmail | `toi@gmail.com` |
| `GMAIL_APP_PASSWORD` | Étape 1 | `abcdefghijklmnop` |
| `TELEGRAM_BOT_TOKEN` | Étape 2 — BotFather | `123456789:ABCdef...` |
| `TELEGRAM_CHAT_ID` | Étape 2 — @userinfobot | `123456789` |
| `PROFILE_NAME` | Ton nom complet | `Jean Dupont` |
| `PROFILE_TITLE` | Ton titre professionnel | `Développeur Freelance` |
| `PROFILE_SKILLS` | Tes compétences (virgules) | `Python, React, DevOps` |
| `PROFILE_EXPERIENCE` | Résumé court de ton parcours | `5 ans en développement web` |
| `DASHBOARD_SECRET` | Invente un mot de passe | `monmotdepasse123` |

> `DASHBOARD_SECRET` protège l'accès au dashboard web. Choisis n'importe quelle chaîne de caractères.

---

## Étape 5 — Lancement

1. Lance les conteneurs Docker :
   ```bash
   docker compose up -d
   ```

2. Vérifie que tout démarre correctement :
   ```bash
   docker compose logs -f agent
   ```

   Tu dois voir ces lignes (dans les 30 premières secondes) :
   ```
   Telegram bot started
   Dashboard démarré sur http://localhost:8080
   Connected to Gmail (Tous les messages)
   Watching inbox (poll every 30s)...
   ```

3. Sur Telegram, tu dois recevoir le message : **"🤖 Agent fleet en ligne"**

4. Ouvre le dashboard dans ton navigateur : [http://localhost:8080](http://localhost:8080)

L'agent tourne maintenant en arrière-plan et surveille ta boîte mail toutes les 30 secondes.

### Arrêter / Redémarrer

```bash
docker compose down        # Arrêter
docker compose up -d       # Redémarrer
docker compose restart     # Redémarrer sans reconstruire
```

---

## Utilisation au quotidien

### Sur Telegram

Quand un email arrive et nécessite une réponse, tu reçois une notification avec :
- L'expéditeur et le sujet de l'email
- Le contenu du brouillon proposé par DeepSeek

Tu as trois options :

| Bouton | Action |
|--------|--------|
| ✅ **Envoyer** | Envoie immédiatement + crée un rappel calendrier dans 7 jours |
| ✏️ **Modifier** | Tape tes instructions en texte libre, DeepSeek régénère le brouillon |
| ❌ **Ignorer** | Ne répond pas à cet email |

**Exemples d'instructions pour modifier :**
- `"plus formel"`
- `"ajoute que je suis disponible la semaine prochaine"`
- `"traduis en anglais"`
- `"raccourcis, 3 phrases max"`
- `"mentionne que mon tarif est 600€/jour"`

**Commandes disponibles :**
- `/status` — voir l'état du système
- `/pending` — lister les brouillons en attente
- `/cancel` — annuler une modification en cours

### Sur le dashboard web

Même workflow qu'avec Telegram, accessible sur [http://localhost:8080](http://localhost:8080).

Fonctionnalités :
- Statut de l'agent en temps réel
- Brouillons en attente avec aperçu complet de l'email et de la réponse proposée
- Boutons **Envoyer / Modifier / Ignorer** directement depuis le navigateur
- Historique des emails traités (envoyés, ignorés)
- Rafraîchissement automatique toutes les 30 secondes

Les deux interfaces (Telegram + dashboard) sont **synchronisées** : approuver depuis l'une annule l'action dans l'autre.

---

## Catégories d'emails

L'agent classe automatiquement chaque email entrant :

| Catégorie | Ce que c'est | Action |
|-----------|--------------|--------|
| `job_offer` | Offre freelance, recruteur | Rédaction + validation |
| `client_request` | Demande d'un client | Rédaction + validation |
| `follow_up` | Relance d'une candidature | Rédaction + validation |
| `important` | Email nécessitant une réponse | Rédaction + validation |
| `newsletter` | Newsletters, promos | Ignoré silencieusement |
| `spam` | Spam | Ignoré silencieusement |
| `other` | Notifications GitHub, CI/CD, factures | Ignoré silencieusement |

---

## Google Calendar (optionnel)

Quand un email est envoyé, l'agent peut créer automatiquement un rappel de relance à J+7 dans ton Google Calendar.

1. Va sur [console.cloud.google.com](https://console.cloud.google.com)
2. Crée un nouveau projet (ou utilise un existant)
3. Dans **APIs & Services → Bibliothèque**, active l'**API Google Calendar**
4. Va dans **IAM & Admin → Comptes de service**, crée un nouveau compte de service
5. Clique sur le compte créé → onglet **Clés** → **Ajouter une clé** → **JSON**
6. Télécharge le fichier JSON et renomme-le `credentials.json`
7. Place `credentials.json` à la racine du projet
8. Dans Google Calendar, ouvre les paramètres de ton calendrier → **Partager avec des personnes spécifiques** → ajoute l'email du service account (visible dans `credentials.json`, champ `client_email`)
9. Dans `.env`, ajoute :
   ```
   GOOGLE_CALENDAR_ID=ton.calendrier@gmail.com
   ```
10. Redémarre l'agent : `docker compose restart`

---

## Personnalisation

### Adapter le profil

Les variables `PROFILE_*` dans `.env` définissent le contexte que DeepSeek utilise pour rédiger les réponses. Plus elles sont précises, meilleures sont les réponses générées.

```env
PROFILE_NAME=Jean Dupont
PROFILE_TITLE=Développeur Freelance Full-Stack
PROFILE_SKILLS=Python, FastAPI, React, PostgreSQL, Docker, AWS
PROFILE_EXPERIENCE=8 ans d'expérience, spécialisé en architectures API et automatisation
```

### Modifier les prompts

Les comportements de l'IA sont dans :
- [`agents/classifier.py`](agents/classifier.py) — règles de classification et catégories
- [`agents/drafter.py`](agents/drafter.py) — instructions de rédaction et ton

Tu peux y modifier les catégories, le ton des réponses, ajouter des règles métier, etc. Après modification, reconstruis le conteneur :

```bash
docker compose up -d --build
```

### Structure du projet

```
agent-fleet/
├── orchestrator.py          # Point d'entrée — câble tous les agents
├── config.py                # Configuration (variables d'env)
├── models.py                # Modèles de données partagés
├── api.py                   # API REST + dashboard web (FastAPI)
├── agents/
│   ├── gmail_watcher.py     # Agent 1 : écoute IMAP (All Mail)
│   ├── classifier.py        # Agent 2 : triage DeepSeek
│   ├── drafter.py           # Agent 3 : rédaction DeepSeek
│   ├── telegram_bot.py      # Agent 4 : validation humaine Telegram
│   └── sender.py            # Agent 5 : envoi SMTP + Calendar
├── static/
│   └── index.html           # Dashboard web
├── docker-compose.yml
├── Dockerfile
├── requirements.txt
├── .env.example
└── .gitignore
```

---

## Coûts estimés

| Service | Coût | Notes |
|---------|------|-------|
| DeepSeek API | ~0,20 à 1€/mois | ~5-20 emails/jour |
| VPS (optionnel) | ~5€/mois | Scaleway DEV1-S ou Hetzner CX22 |
| Telegram | Gratuit | |
| Gmail SMTP | Gratuit | Quota 500 emails/jour |

---

## Sécurité

- Les credentials ne sont **jamais** dans le code — tout passe par `.env` (exclu du repo via `.gitignore`)
- Le dashboard est protégé par `DASHBOARD_SECRET` (cookie `httponly`)
- Seul ton `TELEGRAM_CHAT_ID` peut interagir avec le bot — les messages d'autres utilisateurs sont ignorés
- Les emails HTML sont échappés avant affichage pour éviter l'injection

---

## Dépannage

**Le bot Telegram ne répond pas**
- Vérifie que tu as envoyé un message au bot avant de lancer l'agent (pour l'activer)
- Vérifie `TELEGRAM_BOT_TOKEN` et `TELEGRAM_CHAT_ID` dans `.env`
- Consulte les logs : `docker compose logs -f agent`

**Gmail : erreur d'authentification**
- L'App Password doit être saisi **sans espaces** (16 caractères)
- Vérifie que la vérification en 2 étapes est bien activée sur ton compte
- Si tes emails sont filtrés par des libellés, pas de problème — l'agent surveille **"Tous les messages"** (All Mail)

**Le dashboard ne charge pas**
- Vérifie que le port 8080 n'est pas déjà utilisé : `lsof -i :8080`
- Essaie `docker compose restart`

**DeepSeek renvoie des erreurs**
- Vérifie ton solde de crédits sur [platform.deepseek.com](https://platform.deepseek.com)
- Vérifie que `DEEPSEEK_API_KEY` est correctement copié dans `.env`
