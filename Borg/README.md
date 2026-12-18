# borgHelper

Script Python 3 d'aide à la gestion des sauvegardes [BorgBackup](https://www.borgbackup.org/).  
Centralise la configuration de plusieurs dépôts/serveurs dans un fichier INI et expose des commandes haut niveau.  
Utilisable comme CLI ou comme **librairie Python** — voir [LIBRARY.md](LIBRARY.md).

> Fonctionnement interne et schémas de base de données → [TECHNICAL.md](TECHNICAL.md)

---

## Prérequis

- Python 3 — vérifié de **3.10 à 3.14** (1.0.182 : CodecSelfTest complet sous chaque version) ; versions antérieures non vérifiées
- `borg` 1.2 ou plus dans le PATH (`borg compact`, `extract --numeric-ids`). borg 1.4 : codes de sortie hérités demandés à
  chaque lancement (`BORG_EXIT_CODES=legacy`, 1.0.195 / borgHelperWWW 1.31.11) — un `BORG_EXIT_CODES=modern` de
  l'environnement est sans effet. Seul borgHelperWWW était exposé avant (il copie son environnement vers le borg des
  téléchargements) ; la CLI ne l'était que par un wrapper `BORG_EXE` ou l'environnement distant d'un Bkp `SSH_REMFO` (part
  défensive). Bkp distant (`SSH_REMFO`) : le borg distant ne reçoit la variable que par `ssh -o SendEnv BORG_*`, si son sshd
  l'accepte (`AcceptEnv`) — ou, depuis 1.0.213, dans la commande distante avec `SSH_ENV = commande`. Hors couverture : un
  wrapper `BORG_EXE` qui force lui-même `modern`, un environnement distant qui force `modern`, ou un sshd qui refuse `BORG_*`
  avec `SSH_ENV = sendenv` (défaut)
- `prettytable` (`pip install prettytable`) — requis pour `Report` et les commandes d'index
- `sentry-sdk` — facultatif : seulement si un DSN Sentry est configuré (voir « Sentry ») ; vérifié avec 2.71 (Python 3.11 à 3.14)
  et 1.4.3 (Python 3.10)

---

## Installation

```bash
cp borgHelper /usr/local/bin/borgHelper
chmod +x /usr/local/bin/borgHelper
```

---

## Docker

`docker-compose.yml` (à la racine du dépôt) est un **exemple** qui lance `borgHelperWWW` dans un conteneur `python:3.13-slim`
(voir « `borgHelperWWW` — API HTTP »). Il n'y a pas d'image à construire : au démarrage de chaque conteneur créé, la commande
installe `openssh-client` et `tzdata` (apt, seulement si ssh manque), `prettytable` (pip), télécharge borg, puis copie
`borgHelper`, l'UI, le service worker et Chart.js dans `/opt/borghelper` et lance la **version autonome** de `dist/`
(bibliothèque standard seule, aucun fastapi/uvicorn à installer). Réseau requis à la création du conteneur ; un simple `restart`
ne réinstalle rien.

- **Chemins hôte à adapter** : le dépôt Borg (monté en lecture seule sur `/app`), le dossier de configuration (`/config`, lecture seule)
  et les dépôts borg (`/repos/…`) ; les clés SSH des dépôts distants sont un exemple laissé en commentaire.
- **Configuration** : dans le dossier de config, `borghelperrc` (le rc) et `borghelperwww.conf` (modèle : `borghelperwww.conf.example`,
  avec `cfgfile = /config/borghelperrc` et une `api_key` longue et aléatoire), **en `chmod 600`** (passphrase et clé d'API en clair).
  Dans le rc, utiliser les chemins vus du conteneur : `CACHE_DIR = /data/cache` (volume persistant `borghelper-data`) et
  `BORG_REPO = /repos/…`.
- **Port** : publié sur `127.0.0.1:8000` seulement (pas de TLS : un reverse proxy devant pour une exposition réseau).
  Interface : `http://127.0.0.1:8000/`, santé : `/healthz` (sans clé).
- **borg 1.4.5** : binaire autonome officiel des mainteneurs (méthode « Standalone Binary » de la documentation de borg),
  choisi selon l'architecture (x86_64 ou aarch64), téléchargé dans `/data/borg-bin` puis **vérifié par sha256 épinglé** avant
  installation dans `/usr/local/bin/borg` ; un fichier invalide est supprimé et le démarrage échoue. Version et sha256 sont les
  variables `BORG_VERSION`, `BORG_SHA256_X86_64` et `BORG_SHA256_AARCH64` du service, à mettre à jour ensemble depuis la page de
  release. La signature OpenPGP n'est pas vérifiée. Ce binaire se décompresse dans `/tmp` : le `/tmp` du conteneur doit être
  exécutable et avoir environ 100 Mo libres.
- **Dépôts borg montés, jamais copiés** : une copie garde le même ID de dépôt et fausse le cache et `security` de borg
  (`~/.cache/borg`, `~/.config/borg`, gardés dans deux volumes persistants).
- **Python 3.13, pas 3.14** : la version autonome de `dist/` ne fonctionne pas sous 3.14.

---

## Fichier de configuration

Par défaut : `~/.borghelperrc`  
Surchargeable avec `-C /autre/chemin`.

Format INI — une section par dépôt enregistré :

```ini
[mon-serveur]
BORG_REPO        = user@repo01:/mnt/borg/mon-serveur
BORG_PASSPHRASE  = motdepasse-du-repo
SER_NAME         = mon-serveur.domaine.com
SER_LOGIN        = root
GLOB_ARCH        = mon-serveur-root-*
MOUNTPOINT       = /mnt/borg/mon-serveur

# Rétention (au moins une clef requise pour Prune)
KEEP_DAILY       = 7
KEEP_WEEKLY      = 4
KEEP_MONTHLY     = 6
KEEP_YEARLY      = 2

# Backup
EXCLUDE          = --exclude /proc --exclude /sys --exclude /dev --exclude /tmp --exclude /run
# exclusions complémentaires optionnelles
EXCLUDE_NEXT     = --exclude /var/cache
# partie centrale du nom d'archive
BORG_ARCHNAME    = root
# chemins sauvegardés (1.0.163 : plusieurs, séparés par des espaces ; guillemets pour un chemin qui en contient)
#   BORG_ROOTBKP = /etc /home "/srv/mes documents"
# Chemin absent au Bkp : [WARN] (et « borgHelper_missing_roots » dans le JSON), les autres sont sauvegardés ; aucun
# présent ou valeur illisible (guillemet non fermé) : Bkp refusé (code 2, enregistré en échec) ; vide : « / ». Une valeur qui
# désigne telle quelle un chemin existant reste entière (rc d'avant : espace sans guillemets). Bkp tiré (SSH_REMFO ou
# BKP_PULL = direct, borg distant) : rien de vérifié ici, la valeur passe telle quelle et le shell distant la découpe
# (guillemets compris).
BORG_ROOTBKP     = /

# Affichage rapport
# alerte si dernière sauvegarde > N heures (défaut 25) : serveur en erreur dans Report, et
# notification push « sauvegarde en retard » (borgHelperWWW >= 1.24.0, type Échec)
# <= 0 : Report marque toujours le serveur en retard, mais borgHelperWWW (>= 1.37.0) n'envoie AUCUNE alerte de retard (push ni Sentry)
MAX_AGE_BKP      = 25
# Alertes Sentry opérationnelles (borgHelper >= 1.0.132, désactivées par défaut ; voir « Sentry » plus bas) :
#   bkp_error : sauvegarde en échec (ou bloquée au-delà du délai du watcher de borgHelperWWW : processus disparu, ou Bkp non prouvé vivant — pas un Bkp prouvé vivant)
#   overdue   : dernière sauvegarde plus vieille que MAX_AGE_BKP (détectée par borgHelperWWW, rappel à
#               chaque période supplémentaire)
#   storage   : stockage presque plein (borgHelper >= 1.0.209, au franchissement de STORAGE_ALERT / STORAGE_ALERT_DAYS)
#   long      : Bkp VIVANT en cours depuis plus de 4 x BKP_STATUS_TIMEOUT (borgHelper >= 1.0.228 + borgHelperWWW >= 1.39.0, niveau warning, une fois par Bkp ;
#               ni un échec ni un retard — sans abonné push, c'est le seul signal d'un Bkp bloqué mais vivant)
#   prune_error : Prune en échec (code ≠ 0 ; le code 1 de borg reste un succès), refusé (KEEP_*/GLOB_ARCH absents, dépôt absent) ou interrompu (borgHelper >= 1.0.232) ; échec et refus :
#               envoyés par borgHelper (CLI et cron sans WWW), interrompu : par le watcher de borgHelperWWW >= 1.41.0 seulement (sans WWW : aucune alerte)
# liste séparée par des virgules, ou all ; utilisable dans [DEFAULT] pour tous les serveurs
SENTRY_ALERTS    = bkp_error,overdue
# Délai au-delà duquel un Bkp démarré mais jamais fini est tenu pour interrompu (borgHelper >= 1.0.155,
# borgHelperWWW >= 1.28.4) : Status « probablement interrompu », /access bkp_running false, échec notifié par le
# watcher (définitif : la vraie fin d'un Bkp plus long n'est plus notifiée). borgHelper >= 1.0.228 : un Bkp dont le
# processus vit encore (marqueur vivant dans CACHE_DIR, processus PROUVÉ un « borgHelper … Bkp » par /proc/<pid>/cmdline)
# n'est JAMAIS tenu pour interrompu : « en cours … (au-delà du délai) », /access bkp_running true, ni échec ni Sentry ; le délai ne juge que
# le Bkp dont le processus a disparu (ou n'est pas prouvé : PID repris, autre espace de PID, marqueur illisible, Bkp lancé par la bibliothèque
# `bh.backup()`, binaire renommé hors du lanceur de borgHelperWWW, `/proc` masqué par hidepid : voir « marqueur vivant = en cours »). borgHelperWWW >= 1.39.0 :
# un Bkp vivant en cours depuis plus de 4 x ce délai (24 h par défaut) est notifié UNE fois « anormalement long » (push, type
# « échec / retard », pas un échec ; et Sentry `long` si SENTRY_ALERTS le contient). SECONDES, ou suffixe s/m/h (12h,
# pas 12 : contrairement à MAX_AGE_BKP, un nombre seul est en secondes). [WARN] si invalide ou < 300 s.
# Défaut : variable BORGHELPERWWW_BKP_STATUS_TIMEOUT, sinon 6 h ; utilisable dans [DEFAULT] (vide dans la section du
# nick : [DEFAULT] ignoré, la variable s'applique). À poser aussi dans le rc de borgHelperWWW s'il en a un dédié.
# BKP_STATUS_TIMEOUT = 12h
# Pause des notifications push de ce serveur (borgHelperWWW >= 1.27.2), ex. pendant une maintenance :
# relu à chaque envoi, sans redémarrage ; journal seulement. Une alerte « en retard » n'est pas perdue :
# elle part à la reprise si le retard persiste. Ne touche pas Sentry (SENTRY_ALERTS).
PUSH_MUTE        = false
# nombre de sauvegardes affichées dans Report
DISPLAY_BKP      = 5

# SSH avancé (Bkp tiré : borg lancé SUR la machine sauvegardée SER_NAME, par ssh — voir « Bkp tiré : trois modes »)
# BORG_REPO vu par le borg du Bkp (le client) ; BORG_REPO ci-dessus reste celui des lectures, Index, Prune (ici)
SSH_REPO         = repo01:/mnt/borg/mon-serveur
# tunnel inverse SSH (Bkp tiré par tunnel)
SSH_REMFO        = 8022:localhost:22
SSH_KEY          = /root/.ssh/id_borg
# Mode du Bkp tiré (borgHelper >= 1.0.218) : tunnel (défaut avec SSH_REMFO) ou direct (ssh SANS -R, le borg du client joint
# SSH_REPO lui-même ; SSH_REMFO interdite, SSH_REPO obligatoire) ; absente : comportement d'avant. Sans SSH_REMFO ni
# BKP_PULL, SSH_REPO seul ne lance PAS borg sur SER_NAME : borg tourne ici avec BORG_REPO=SSH_REPO.
# BKP_PULL       = direct
# Variables BORG_* du borg distant (borgHelper >= 1.0.213, Bkp tiré — SSH_REMFO ou BKP_PULL = direct — seulement ; utilisable dans [DEFAULT]) :
# sendenv  (défaut) : `ssh -o SendEnv BORG_*` — reçues seulement si le sshd du serveur sauvegardé les accepte (AcceptEnv BORG_*)
# commande : dans la commande distante (`exec env BORG_X=… borg …`, valeurs citées), pour un sshd sans AcceptEnv ;
#            BORG_PASSPHRASE jamais dans une ligne de commande : envoyée sur l'entrée de ssh, lue par le shell distant ;
#            les AUTRES valeurs BORG_* (BORG_REPO, BORG_RSH…) deviennent visibles dans `ps` : aucun secret dedans
# autre valeur : [ERREUR], code 2, rien lancé. Voir « Variables BORG_* d'un Bkp tiré » ci-dessous
# SSH_ENV        = commande
# Bkp tiré sans `Host` dans le ~/.ssh/config du client (borgHelper >= 1.0.216, SSH_REMFO requis, sans SSH_REPO ni BORG_RSH) :
# BORG_REPO et BORG_RSH du borg du client construits ici, toujours dans la commande distante (clé d'hôte épinglée,
# OpenSSH >= 8.5 sur le client).
# Voir « Bkp tiré : BORG_REPO et BORG_RSH du client construits » ci-dessous
# SSH_REPO_USER  = borg
# SSH_REPO_KEY   = /root/.ssh/id_borg_repo
# SSH_REPO_HOSTKEY = ssh-ed25519 AAAA…   (cible du tunnel autre que cette machine seulement)
# Client injoignable au Bkp tiré (borgHelper >= 1.0.217) : « client absent », code 1, ni push ni Sentry — voir
# « Bkp tiré : client absent » ci-dessous

# Nom de l'hôte de stockage (borgHelper >= 1.0.208, commande Storage) : remplace celui tiré de BORG_REPO
# (user@hôte[:port], cible du tunnel SSH_REMFO, point de montage d'un dépôt local)
# STORAGE        = baie1
# Place libre et alertes (borgHelper >= 1.0.209, mesure à la fin de chaque Bkp ; voir Storage) — utilisables dans [DEFAULT] :
# capacité déclarée du stockage, utilisée quand ni df local ni df par ssh ne répondent (serveur borg serve seul) :
# libre = capacité - taille des dépôts du stockage, affichée « ~ »
# STORAGE_SIZE   = 2T
# alerte au premier seuil atteint : nombre seul de 1 à 100 = % occupé (défaut 90), ou place libre AVEC unité (50G) ;
# off : éteint ; autre valeur : [WARN] et 90
# STORAGE_ALERT  = 90
# jours restants (place libre / croissance mensuelle du stockage, mesurée sur 7 jours au moins), défaut 30 ; 0 : éteint
# STORAGE_ALERT_DAYS = 30

# Identifiant SQLite (optionnel — surcharge le nick dans le nom des fichiers DB)
# -> borghelperrc-mon-serveur-home-cache.db / -diff.db / -history.db
DB_NAME          = mon-serveur-home

# Désactiver l'indexation pour ce dépôt (Search/FileHist/DuIdx non disponibles)
NOIDX            = 1

# Filtres d'indexation
# Plusieurs patterns séparés par espaces sur une ligne,
# ou multiligne avec indentation (syntaxe INI standard) :
#
#   IDX_EXCLUDE = /tmp /proc /sys
#       /var/lib/docker
#       /home/*/.cache/*
#       *.pyc *.o *.log
#
# Préfixe plain : /home/, /etc  → startswith (rapide)
# Pattern glob  : *.bak, /home/*/.bash_history  → fnmatch (* matche tout y compris /)
#
# Logique : IDX_INCLUDE (liste blanche) ET IDX_EXCLUDE (liste noire) sont cumulatifs.
# Un chemin est indexé si : (aucun INCLUDE défini OU matche un INCLUDE)
#                        ET (aucun EXCLUDE défini OU ne matche aucun EXCLUDE)
# liste blanche — seuls ces chemins indexés
IDX_INCLUDE      = /etc /home /root
# liste noire (valeur multiligne : lignes de continuation indentées)
IDX_EXCLUDE      = /proc /sys /tmp /var/log
    /var/lib/docker /home/*/.cache
    *.bak *.pyc /home/*/.bash_history

# Parallélisation de l'indexation (nombre de borg diff simultanés, défaut 4)
IDX_WORKERS      = 4

# Limiter la taille de diff_index : conserver seulement les N dernières paires indexées
# Non défini = pas de limite (tout l'historique conservé)
DIFF_KEEP        = 30

# Rétention des historiques, en mois (défaut 13 : une vue annuelle complète pour repérer les motifs
# saisonniers). Défaut 13 si absent, non numérique ou < 1. S'applique à :
#  - repo_stats (taille du dépôt dans le temps) : purgé à chaque écriture (fin de Bkp/Prune réel, relevé d'Index),
#    sauf la plus récente des mesures expirées (1.0.192) : mesure de base du gain d'un premier Prune ;
#  - séries des graphiques (RepoHistory/ArchiveHistory, depuis 1.0.127) : bornées à cette durée à
#    l'affichage — les statistiques par archive restent en base tant que l'archive existe (Report,
#    Historique complet) ; quand elle disparaît, sa ligne de graphique est figée dans history.db et
#    reste affichée (marquée supprimée) jusqu'à cette durée (1.0.140) ;
#  - bkp_status (suivi des sauvegardes pour les notifications, depuis 1.0.127) : purgé au démarrage
#    d'une sauvegarde.
STATS_RETENTION_MONTHS = 13

# Clef explicite (keyfile mode, utile si plusieurs nicks partagent le même dépôt)
BORG_KEY_FILE    = /root/.config/borg/keys/abcdef123456

# Chemin de l'exécutable borg (défaut : 'borg' dans le PATH)
BORG_EXE                    = /usr/local/bin/borg1

# Borg divers
BORG_REMOTE_PATH            = borg1
BORG_RSH                    = ssh -p 2222
BORG_SHOW_SYSINFO           = no
BORG_RELOCATED_REPO_ACCESS_IS_OK = yes

# Autorisation par groupes (facultatif) — non interprété par borgHelper lui-même (ignoré par la CLI),
# reconnu uniquement par borgHelperWWW quand l'autorisation par groupes y est activée (voir sa propre
# section « Autorisation par groupes »). Listes de noms de groupes séparés par des virgules,
# hiérarchiques (admin ⊇ écriture ⊇ lecture — pas besoin de répéter un groupe dans les trois clefs).
# ⚠️ Un commentaire va toujours sur sa propre ligne, jamais après une valeur : configparser ne le
# coupe pas, il ferait partie du nom de groupe (qui ne correspondrait alors jamais).
# Un tier donne accès à TOUTES les sauvegardes du nick (équivalent d'un accès racine).
# GROUPS_ADMIN : Prune/DelBkp/IdxPurge/Init/Key/Login sur ce nick
GROUPS_ADMIN     = ops-admins
# GROUPS_WRITE : Bkp/Index/Restore/CacheClean (+ lecture)
GROUPS_WRITE     = ops-admins,ops-writers
# GROUPS_READ : tout le reste (+ téléchargements)
GROUPS_READ      = ops-admins,ops-writers,ops-readers

# Périmètre de chemin par groupe (facultatif). Syntaxe :
# 'groupe:/chemin/a|/chemin/b, groupe2:/chemin/c' — ':' sépare groupe et chemin(s), '|' sépare
# plusieurs chemins pour un même groupe, ',' sépare les groupes. Ces trois caractères sont donc
# réservés : un nom de groupe ou un chemin qui en contient fait échouer le chargement de la
# config avec une erreur explicite (jamais un résultat silencieusement mal découpé).
#
# Deux usages selon que le groupe a déjà un tier ci-dessus ou non :
#   - groupe AVEC tier (ops-readers) : restriction — il ne voit plus que ce chemin. Un groupe à
#     tier absent de GROUPS_PATHS garde un accès chemin illimité (ops-admins, ops-writers).
#   - groupe SANS tier (borgHelperWWW ≥ 1.20.0, accès direct) : dba-lecture et dba ne sont dans
#     aucun GROUPS_ADMIN/WRITE/READ — être cité ici leur donne directement la LECTURE de ces
#     chemins seulement (arborescence, recherche, historique), sans téléchargement.
GROUPS_PATHS     = ops-readers:/var/www/client-x, dba-lecture:/opt/backups/mysql, dba:/opt/backups/mysql

# Périmètre de RESTAURATION/téléchargement (facultatif, même syntaxe) — Restore/RestorePerms/
# DownloadFile/DownloadTar :
#   - groupe AVEC tier : absent d'ici, il reprend son entrée GROUPS_PATHS (lecture et
#     restauration identiques) ; présent (ops-readers), ce périmètre remplace le sien pour la
#     restauration seulement.
#   - groupe SANS tier : seul moyen de télécharger (aucun repli sur GROUPS_PATHS). dba peut
#     télécharger les dumps MySQL et PostgreSQL (et donc aussi parcourir /opt/backups/postgresql) ;
#     dba-lecture, absent d'ici, ne télécharge rien. Jamais POST /restore/Bkp/Prune (tier requis).
GROUPS_PATHS_RESTORE = ops-readers:/var/www/client-x/archives, dba:/opt/backups/mysql|/opt/backups/postgresql
```

Le nickname (nom de section) sert d'identifiant partout avec `-n`.

**Permissions.** `Login` crée `~/.borghelperrc` en `0600` (il contient des passphrases). Un rc existant n'est
jamais modifié, mais un avertissement (une fois, sur stderr) est émis à sa lecture si le groupe ou les autres y ont
accès. Le répertoire de cache est créé en `0700` et les bases `.db` en `0600` ; les fichiers/répertoires existants
sont laissés tels quels.

**Chiffrement des bases.** Deux clés optionnelles, globales (`[DEFAULT]`) ou par nick (la valeur du nick l'emporte) :

```ini
[DEFAULT]
# true par défaut ; false/no/off/0 pour désactiver (globalement ou pour un seul nick)
DB_ENCRYPT = true
# light | standard (défaut) | strong — coût de dérivation de la clé
DB_KDF     = standard
```

`DB_ENCRYPT=true` (défaut) : depuis 1.0.168, une base **neuve** (`diff.db`, `cache.db`) créée par `Bkp`/`Index`/
`Diff`/`Report` (cache de `borg info`) — `Prune` ne crée plus une base absente depuis 1.0.200 — est chiffrée dès sa création
quand la passphrase est disponible — sauf pour une base partagée (`DB_NAME` sur ce nick, ou autre nick dont le `DB_NAME`
désigne ce nick : en clair, comme avant). Base née d'une passphrase fausse et encore sans aucun chemin : le créateur
suivant, avec la bonne passphrase, lui pose une nouvelle clé ;
d'ici là (1.0.169), les lectures la voient vide (« Index vide — lancez Index »), sans `DbKeyError`.
`DbEncrypt -y`/`DbDecrypt -y` mettent aussi `cache.db` dans le mode voulu quand `diff.db` y est déjà. Une base **existante** en clair reste `plain` tant qu'on n'a pas lancé `DbEncrypt`
dessus (elle ne le devient pas toute seule — pas de migration implicite). Si une base reste `plain` alors que `DB_ENCRYPT` est actif et qu'une passphrase est disponible,
`borgHelper` avertit une fois par base (par invocation, sur stderr) et cite la commande à lancer. `DbEncrypt`/
`DbDecrypt`/`DbRekey`/`DbStatus` (voir [Commandes](#commandes)) basculent le mode d'une base réelle. La clé de
chiffrement est dérivée de `BORG_PASSPHRASE`. `DbRekey` ré-enveloppe la DEK existante avec un sel/nonce frais
(et le `DB_KDF` courant du nick, s'il a changé) — la DEK ne change pas et aucune ligne de donnée n'est touchée ; c'est
une rotation de l'enveloppe, PAS un mécanisme de changement de `BORG_PASSPHRASE` (celui-ci exigerait de connaître
simultanément l'ancienne et la nouvelle passphrase — hors périmètre de cette commande). Changer `BORG_PASSPHRASE`
dans le fichier de conf d'un nick dont la base est déjà chiffrée la rend illisible (`DbKeyError`) : ne le faites pas
sans avoir d'abord `DbDecrypt`é, et passez `DB_ENCRYPT=false` le temps du changement (sinon une base recréée entre-temps
naîtrait chiffrée avec l'ancienne passphrase). `DB_ENCRYPT=false`
pour un nick fait refuser `DbEncrypt` dessus explicitement (déchiffrer avec `DbDecrypt` reste toujours permis).
`borgHelper -c CodecSelfTest` vérifie le codec, la migration et ses refus sur des bases temporaires.

Répertoire de cache configurable via la clé `CACHE_DIR` dans la section `[DEFAULT]` — comme toute clef
INI, `GROUPS_ADMIN`/`GROUPS_WRITE`/`GROUPS_READ` supportent aussi ce repli sur `[DEFAULT]` (politique
par défaut pour tous les nicks qui ne les surchargent pas individuellement) :

```ini
[DEFAULT]
CACHE_DIR = /data/borgcache
# défaut : tout le monde peut au moins lire
GROUPS_READ = ops-readers,ops-writers,ops-admins
```

### Bkp tiré : trois modes (`BKP_PULL`, 1.0.218)

Où tourne le `borg create` d'un Bkp, et comment il joint le dépôt :

| Mode | rc | ssh lancé par borgHelper | borg du Bkp | Dépôt vu par ce borg |
|---|---|---|---|---|
| **local** | ni `SSH_REMFO` ni `BKP_PULL` | aucun | ICI | `BORG_REPO`, ou `SSH_REPO` s'il est posé |
| **tiré, tunnel** | `SSH_REMFO` (`BKP_PULL` absente ou `tunnel`) | `ssh … -R <SSH_REMFO> … SER_LOGIN@SER_NAME` | sur `SER_NAME` | par le tunnel inverse : `SSH_REPO = ssh://…@localhost:<port>/…`, ou construit (`SSH_REPO_USER`) |
| **tiré, direct** | `BKP_PULL = direct` + `SSH_REPO` | `ssh … SER_LOGIN@SER_NAME`, **sans `-R`** | sur `SER_NAME` | `SSH_REPO`, joint directement par le client |

Dans les trois modes, `BORG_REPO` reste le dépôt vu par CE serveur : lectures, Index de fin, Prune, Report, BkpReconcile.

> **Client à IP flottante, derrière un NAT ou un bastion** (personne ne peut appeler le client) : voir [Bkp tiré : client à IP flottante,
derrière NAT ou bastion](#bkp-tiré--client-à-ip-flottante-derrière-nat-ou-bastion) — configurations complètes (le client déclenche
son Bkp, ou tunnel inverse permanent), comptes du client, garde de la clé du pull.

**`SSH_REPO` seul** (sans `SSH_REMFO` ni `BKP_PULL`) ne lance PAS borg sur `SER_NAME` : borg tourne ici avec
`BORG_REPO=SSH_REPO` (comportement inchangé, à l'identique ; l'ancien exemple de `docs/borghelperrc.example` laissait croire le
contraire).

**`BKP_PULL = direct`** (décision de l'utilisateur, Q7 de l'étude du chantier « Bkp tiré ») : pour un client qui voit le serveur de
dépôts (même réseau, VPN, `ProxyJump` dans SA config ssh) — pas de tunnel à ouvrir, pas de port de rendez-vous.

```ini
[portable1]
; dépôt vu par CE serveur (lectures, Index, Prune)
BORG_REPO        = /srv/borg/portable1
BKP_PULL         = direct
; dépôt vu par le borg du CLIENT, qu'il joint lui-même
SSH_REPO         = ssh://borg@depot.example.org/srv/borg/portable1
SER_NAME         = portable1
SER_LOGIN        = root
; facultatif : clé d'hôte du dépôt épinglée par le serveur (sinon : config ssh et known_hosts du client)
; SSH_REPO_HOSTKEY = ssh-ed25519 AAAA…
; SSH_REPO_KEY     = /root/.ssh/id_borg_repo
```

- **Clé `BKP_PULL`** (section du nick ou `[DEFAULT]`, casse et espaces de la VALEUR ignorés) : absente ou vide = comportement d'avant
  1.0.218 à l'identique (argv de ssh et environnement transmis) ; `tunnel` = le défaut explicite (exige `SSH_REMFO` non vide) ;
  `direct`. Le NOM s'écrit en majuscules : une clé `bkp_pull`, `Bkp_Pull`… (section ou `[DEFAULT]`) est refusée (code 2, « clé
  « bkp_pull » : s'écrit BKP_PULL … ») au lieu d'être ignorée en silence (le Bkp deviendrait local). **`[DEFAULT]`** : `BKP_PULL`
  y vaut pour TOUS les nicks — un nick local sans `SSH_REPO` est alors refusé (`direct sans SSH_REPO`), un nick sans `SSH_REMFO`
  aussi avec `tunnel` ; `BKP_PULL =` vide dans la section rend à ce nick la règle d'avant.
- **ssh vers le client** en `direct` : le même que le tunnel (`SER_LOGIN@SER_NAME`, `SSH_KEY`, `SSH_ENV`, options du pull de la
  1.0.217 : `BatchMode`, `ConnectTimeout=30`, `ServerAlive*`), **sans `-R`**.
- **`BORG_REPO` du client** = `SSH_REPO`, TOUJOURS dans la commande distante (`exec env BORG_REPO=<valeur citée> … <BORG_EXE> create
  …`), en `SSH_ENV = sendenv` aussi (comme les valeurs construites de la 1.0.216 : un `AcceptEnv` qui ne l'accepte pas ne le perd
  pas), et dans l'environnement transmis (`SendEnv`) comme avant. Visible dans `ps` des deux machines : un `SSH_REPO` à
  identifiants possibles ou de forme non ssh — `ssh://u:mdp@…`, `u:mdp@h:/r`, `sftp://…`, `s3:…`, rclone, borg 2, et aussi un `@` ou
  un `=` DANS LE CHEMIN (`ssh://borg@depot/srv/root@srv1`, `borg@depot:/srv/a=b` : forme prise pour des identifiants) — est ACCEPTÉ
  avec un `[WARN]` par nick et par Bkp (1.0.233, décision de l'utilisateur ; avant : refusé) qui dit le schéma seul, jamais la
  valeur ni le mot de passe ; formes sans avertissement : `ssh://[user@]hôte[:port]/chemin`, scp `[user@]hôte:/chemin` ; à marqueur
  `{…}` ou à caractère de contrôle (plusieurs lignes, tabulation) : refusé (comme la 1.0.216) ; chemin local (`/srv/…`) : accepté avec
  un `[WARN]` (le borg du CLIENT écrit sur SON disque).
- **Clé à commande forcée côté client** : en `direct`, la commande distante commence TOUJOURS par `exec env …` (`sendenv` compris,
  contrairement au tunnel sans `SSH_REPO_USER`) — une commande forcée qui n'accepte que `borg …` la refuse ; une commande qui
  exécute `SSH_ORIGINAL_COMMAND` par un shell la garde (voir la 1.0.216).
- **`BORG_RSH` du client** : celui du rc s'il est non vide (section du nick ou `[DEFAULT]` ; `BORG_RSH =` vide = absente ; revue 1,
  décision de l'utilisateur : comme le construit, dans la commande distante `exec env` ET en `--rsh` de `borg create`, en `sendenv`
  comme en `commande` — un `AcceptEnv` qui le refuse ne le perd pas ; rien construit ; posé avec `SSH_REPO_HOSTKEY` : IGNORÉ pour ce
  Bkp, `SSH_REPO_HOSTKEY` gagne — `[WARN]`, 1.0.233 ; avant : refus).
  **Visible dans `ps`** des deux machines (argv, `sendenv` compris) : aucun secret dedans (`sshpass -p …` interdit). Un `BORG_RSH`
  de `[DEFAULT]` — souvent l'identité de CE serveur pour joindre ses dépôts (`ssh -i /root/.ssh/id_depot`) — part aussi au client
  en `--rsh` : le poser dans les sections qui en ont besoin, pas dans `[DEFAULT]`, si ce n'est pas celui du client (avec
  `SSH_REPO_HOSTKEY`, il est ignoré pour ce Bkp). Si `SSH_REPO_HOSTKEY` est posée (elle prime sur le `BORG_RSH` du rc) : construit comme en 1.0.216
  (`ssh -o BatchMode=yes -o StrictHostKeyChecking=yes -o UserKnownHostsFile=/dev/null -o GlobalKnownHostsFile=/dev/null -o
  HostKeyAlias=borghelper-<nick> -o KnownHostsCommand=… [-o IdentitiesOnly=yes -i <SSH_REPO_KEY>]`, dans la commande distante et
  en `--rsh` de `borg create` ; OpenSSH ≥ 8.5 sur le client), clés de `SSH_REPO_HOSTKEY` seulement (jamais `/etc/ssh` : aucun
  tunnel vers cette machine) ; sinon **aucun** : le ssh du client utilise sa propre config (`~/.ssh/config`, `known_hosts`, clés)
  — borgHelper n'ajoute aucun TOFU (choix noté, validé par l'utilisateur le 2026-11-12). `SSH_REPO_KEY` sans `SSH_REPO_HOSTKEY` :
  ignorée (aussi avec le `BORG_RSH` du rc ; Status le dit).
- **Comme le tunnel** : `SSH_ENV` (`sendenv`/`commande`), client absent (`[ABSENT]`, code 1), `BORG_ROOTBKP` passé tel quel (le shell
  distant le découpe), nom d'archive résolu sur le client (`{fqdn}` du client ; `BORG_ARCHNAME = ::nom` pour un nom fixe),
  commentaire `borgHelper run <id>` cité, aucun chemin vérifié ici. Version du borg côté serveur : `—` et `[WARN] … version non
  mesurable d'ici` (le dépôt est joint par le client, pas par ici). Storage (place libre) et BkpReconcile : comme `SSH_REPO` —
  le dépôt écrit au Bkp n'est pas forcément `BORG_REPO` : jamais de verrou ni de df lus sur un `BORG_REPO` local (BkpReconcile
  « non vérifiable », place par df ssh de `BORG_REPO` ou `STORAGE_SIZE`). borgHelperWWW : bouton ▶ Backup et sonde du client
  (`/access` `bkp_pull`, `GET /bkp/probe`) comme pour un nick tiré par tunnel.
- **Refus avant tout lancement** (`[ERREUR] <nick>: … — rien lancé`, code 2, Bkp « error », ni ssh ni `borg create` ni `borg list`
  de la dernière archive) : `BKP_PULL inconnu (« … » ; attendu : tunnel ou direct)` ; `BKP_PULL = direct avec SSH_REMFO : conflit
  (direct = sans tunnel -R) — retirer SSH_REMFO, ou BKP_PULL = tunnel` ; `BKP_PULL = direct sans SSH_REPO (dépôt joint par le borg
  du client) — poser SSH_REPO = ssh://…` ; `BKP_PULL = tunnel sans SSH_REMFO (tunnel inverse -R) — poser SSH_REMFO, ou BKP_PULL =
  direct` ; clé `bkp_pull` (autre casse) ; `SSH_REPO à marqueur {…} ou sur plusieurs lignes — dépôt du client inconnu` (aussi
  une tabulation) ; jamais `BORG_RSH =` vide dans la section pour « l'ôter » : un `BORG_RSH` vide est passé tel quel aux borg de CE
  serveur — Index, lectures, Prune — qui échouent (il est tenu pour absent par le Bkp tiré) ; en `direct` épinglé : `clé d'hôte du dépôt mal
  formée (SSH_REPO_HOSTKEY)`, `SSH_REPO_KEY contient « % » ou « ${ » …`. Une `BKP_PULL` refusée l'est avant `SSH_ENV` (une
  `SSH_ENV` inconnue n'est dite qu'avec une `BKP_PULL` valide). Message de conflit `direct` + `SSH_REMFO` : « … retirer SSH_REMFO
  (ou la vider dans la section si elle vient de [DEFAULT]) … ». « % » mal formé dans `BKP_PULL` : `rc illisible`, code 2, rien lancé.
- **Visible** : `Status` (« Bkp tiré direct (sans tunnel), borg du client : … » ; voir Status), trace `-d` (préfixe `exec env`).
- Mesuré au bac (borg 1.2.6, OpenSSH 8.9) : vrai sshd de test servant le dépôt en `borg serve --restrict-to-path`, ssh du pull
  simulé (exécution locale), vrai ssh et vrai borg côté client — archives créées en `sendenv` épinglé, `commande` sans `BORG_RSH`,
  `sendenv` sans `BORG_RSH`, `sendenv` avec `BORG_RSH` du rc (perdu par l'environnement, reçu par la commande et `--rsh`) ; clé épinglée étrangère : « Host key verification failed. », échec.

### Bkp tiré : comment remplir `SSH_REPO`, `SSH_REPO_KEY`, `SSH_REPO_HOSTKEY`, `BORG_RSH`, `BKP_PULL`, `SSH_REMFO` (1.0.233)

Six clés (plus `SSH_REPO_USER` pour le tunnel construit, ci-dessous), deux questions : **qui joint le dépôt** (le client par un tunnel
de CE serveur, ou directement) et **comment le client vérifie la clé du dépôt**. Les règles du tableau valent pour le mode **direct** ;
les limites du **tunnel** sont dites après les exemples.

| Clé | Quoi mettre | Mode |
|---|---|---|
| `BKP_PULL` | `direct` (le client joint le dépôt lui-même) ou `tunnel` (le client joint le dépôt par un tunnel inverse `-R` ouvert par CE serveur) ; absente ou vide : `tunnel` si `SSH_REMFO` est posée, sinon Bkp local | les deux |
| `SSH_REMFO` | le tunnel inverse `port:hôte:port` (`2222:localhost:22`) ; vide ou absente en `direct` (posée : conflit, refus) | `tunnel` |
| `SSH_REPO` | le dépôt tel que le **client** le voit : `ssh://utilisateur@hôte[:port]/chemin` (ou scp `utilisateur@hôte:/chemin`) ; en `tunnel`, `ssh://…@localhost:<port du -R>/…` à la main (ou construit par `SSH_REPO_USER`, qui exige alors `SSH_REPO` absente) | `direct` : requis |
| `SSH_REPO_KEY` | clé privée DU CLIENT utilisée pour joindre le dépôt (`/root/.ssh/id_borg`) ; en `direct`, n'a d'effet qu'avec `SSH_REPO_HOSTKEY` (sinon ignorée, Status le dit) ; en `tunnel` construit, utilisée aussi | `direct` épinglé, `tunnel` construit |
| `SSH_REPO_HOSTKEY` | clé publique du serveur de dépôt (`ssh-ed25519 AAAA…`, une ligne `known_hosts` sans l'hôte, ou plusieurs) : borgHelper construit alors le `BORG_RSH` du client avec cette clé épinglée (OpenSSH ≥ 8.5 sur le client) ; en `tunnel` construit : clés de CE serveur (`/etc/ssh`) à défaut | `direct`, `tunnel` construit |
| `BORG_RSH` | commande ssh complète du client (`ssh -i /root/.ssh/id_borg -o …`), visible dans `ps` : aucun secret dedans ; **ignoré** (`[WARN]`) si `SSH_REPO_HOSTKEY` est posée | `direct` |

Quatre exemples, du plus sûr au plus ouvert. Dans les exemples 1 à 3, **ce serveur EST `depot.example.org`** : `BORG_REPO` est le
chemin local du dépôt vu d'ici, `SSH_REPO` le même dépôt vu du client (URL ssh) ; si le dépôt est sur une autre machine, `BORG_REPO` y
est l'URL ssh vue d'ici et `SSH_REPO` l'URL vue du client :

```ini
; 1. direct, clé d'hôte épinglée par le serveur (le client n'a rien à configurer pour la clé d'hôte)
[portable1]
BORG_REPO        = /srv/borg/portable1
BKP_PULL         = direct
SSH_REPO         = ssh://borg@depot.example.org/srv/borg/portable1
SSH_REPO_HOSTKEY = ssh-ed25519 AAAAC3Nza…
SSH_REPO_KEY     = /root/.ssh/id_borg
SER_NAME         = portable1
SER_LOGIN        = root

; 2. direct, config ssh du client (known_hosts, ~/.ssh/config, ProxyJump du client) : ni HOSTKEY ni BORG_RSH
[portable2]
BORG_REPO = /srv/borg/portable2
BKP_PULL  = direct
SSH_REPO  = ssh://borg@depot.example.org/srv/borg/portable2
SER_NAME  = portable2
SER_LOGIN = root

; 3. direct, BORG_RSH du rc : transmis tel quel (commande distante et --rsh) ; sans SSH_REPO_HOSTKEY
[portable3]
BORG_REPO = /srv/borg/portable3
BKP_PULL  = direct
SSH_REPO  = ssh://borg@depot.example.org/srv/borg/portable3
BORG_RSH  = ssh -i /root/.ssh/id_borg -o StrictHostKeyChecking=yes
SER_NAME  = portable3
SER_LOGIN = root

; 4. tunnel : le client joint le dépôt de CE serveur par le -R ouvert ici (ni SSH_REPO ni BORG_RSH : borgHelper construit
;    BORG_REPO = ssh://borg@127.0.0.1:2222/srv/borg/portable4 et le BORG_RSH épinglé sur les clés ssh de CE serveur)
[portable4]
BORG_REPO        = /srv/borg/portable4
BKP_PULL         = tunnel
SSH_REMFO        = 2222:localhost:22
SSH_REPO_USER    = borg
; facultatif : clés d'hôte de ce serveur ailleurs que /etc/ssh ; SSH_REPO_KEY = clé du client
; SSH_REPO_HOSTKEY = ssh-ed25519 AAAAC3Nza…
SER_NAME         = portable4
SER_LOGIN        = root
```

**Limites du tunnel** : la construction (`SSH_REPO_USER`) est inactive — rien n'est construit, aucun `[WARN]` — dès que `SSH_REPO` OU
`BORG_RSH` figure dans le rc du nick, même vide (un `BORG_RSH =` vide dans la section ne rend donc PAS la construction ; il la désactive) ;
le `BORG_RSH` du rc n'y est jamais « ignoré » au profit de `SSH_REPO_HOSTKEY` (cette règle est propre au mode `direct`) ; un `SSH_REPO`
à identifiants en tunnel garde le comportement d'avant 1.0.233.


Avertissements (`[WARN]` sur stderr, sans effet sur le code de sortie du Bkp, un par nick et par Bkp ; le Bkp lancé peut ensuite
échouer pour une autre raison) : `SSH_REPO (<schéma>) : identifiants possibles ou forme non ssh` pour une valeur à identifiants ou non
ssh (`ssh://u:mdp@…`, `sftp://…`, `s3:…`) — jamais la valeur citée ; elle passe en clair dans la commande du borg du client, donc dans
`ps` **des deux machines** (celle de ce serveur, via l'argv du ssh, et celle du client) ; partout ailleurs borgHelper la remplace par son
schéma seul — trace `-d`, erreurs de borg relayées (CLI, borgHelperWWW), JSON du Bkp (`repository.location`), Sentry — et masque aussi
le mot de passe seul (forme d'URL et percent-décodée, trois caractères au moins) ; préférer `ssh://utilisateur@hôte/chemin` et une clé ssh ;
`BORG_RSH du rc ignoré pour le Bkp tiré — SSH_REPO_HOSTKEY posée` (le `BORG_RSH` du rc reste utilisé par tous les autres borg de ce
serveur : Index, Prune…). Un `[DEFAULT]` qui pose `BORG_RSH` pour ce serveur reste donc sans danger avec un nick épinglé.

### Variables BORG_* d'un Bkp tiré (`SSH_ENV`, 1.0.213)

Un Bkp tiré (`SSH_REMFO`, ou `BKP_PULL = direct` en 1.0.218 : borgHelper lance borg SUR le serveur sauvegardé, par ssh) doit faire parvenir à ce borg distant ses
variables `BORG_*` : `BORG_REPO` (ou `SSH_REPO`, qui le remplace), `BORG_PASSPHRASE`, `BORG_REMOTE_PATH`, `BORG_RSH`… du rc, et
`BORG_EXIT_CODES=legacy`. Clé `SSH_ENV` (section du nick ou `[DEFAULT]`, lue seulement pour un Bkp tiré ; nom en MAJUSCULES,
comme toute clé du rc : `ssh_env = commande` est ignorée sans message) :

- `sendenv` (défaut, clé absente ou vide — comportement d'avant 1.0.213, à l'identique) : `ssh -o SendEnv BORG_* …` ; les
  variables n'arrivent que si le sshd du serveur sauvegardé les accepte (`AcceptEnv BORG_*` dans son `sshd_config`). Sinon
  borg distant ne les reçoit pas (mesuré : `borg create` sans dépôt -> « usage: … », Bkp en échec, code 2).
- `commande` : pour un sshd qui refuse l'environnement (`AcceptEnv` absent, non modifiable). `ssh -T …` (jamais de terminal,
  même avec `RequestTTY` dans `ssh_config` : pas d'écho de la passphrase), plus de `-o SendEnv` ; la commande distante devient
  `IFS= read -r BORG_PASSPHRASE || exit 2; export BORG_PASSPHRASE; exec env BORG_X=<valeur> … <BORG_EXE> <arguments>`
  (chaque valeur citée pour le shell distant). `BORG_PASSPHRASE` n'apparaît JAMAIS dans une ligne de commande (ni `ps` local, ni
  `ps` distant) : borgHelper l'écrit sur l'entrée standard de ssh, le shell distant la lit (une ligne) et l'exporte ; entrée
  fermée sans rien (`StdinNull` dans `ssh_config`, interruption) : le shell distant sort en code 2, borg n'est pas lancé (jamais
  une passphrase vide) ; sans passphrase dans le rc (ni `-P`) : aucune lecture. Les variables `BORG_*` ne sont plus dans
  l'environnement du ssh local. Casse et espaces autour de la valeur ignorés (`Commande` = `commande`).
- **Attention, valeurs visibles** : en `commande`, les autres valeurs `BORG_*` (`BORG_REPO`, `BORG_REMOTE_PATH`, `BORG_RSH`,
  `BORG_KEY_FILE`…) passent dans l'argv du ssh local et du shell distant — lisibles par TOUS les utilisateurs des deux machines
  (`ps`, `/proc/*/cmdline`), alors que l'environnement ne l'était que par le propriétaire. Aucun secret dans ces clés (par ex. un
  `BORG_RSH` en `sshpass -p …`) avec `commande`.

Limites de `commande` :
- shell du compte distant POSIX (`sh`, `bash`, `dash`, `ksh`, `zsh` — pas `csh` ni `fish`) et non restreint (`rbash` interdit
  `exec` : le Bkp échoue) ;
- une clé à commande forcée (`command="…"` dans `authorized_keys`) : sshd exécute la commande forcée à la place de la commande
  envoyée. Un `command="borg …"` nu ne reçoit pas le préfixe (borg ne reçoit rien) : rester en `sendenv` (avec `AcceptEnv`). Un garde
  qui accepte `exec env …` et la lecture de la passphrase sur l'entrée, comme le garde de [TECHNICAL.md](TECHNICAL.md#bkp-tiré--garde-de-la-clé-du-pull-et-mesures-story-120),
  convient (mesuré) ;
- `BORG_EXE` en `sudo borg` : `sudo` (env_reset) retire les `BORG_*`, comme en `sendenv` — `commande` ne contourne pas sudo ;
  `BORG_EXE` de plusieurs mots (`sudo -n borg`) : valable dans la commande distante seulement — les lectures locales du serveur (Index…)
  le lancent comme UN seul argument (`FileNotFoundError`) : un script d'un mot, chemin absolu, voir
  [comptes du pull](#comptes-du-pull-sur-le-client) ;
  `BORG_EXE` dont le premier mot contient un `=` : pris par `env` pour une affectation (le Bkp échoue) ;
- passphrase contenant un saut de ligne, ou non encodable en UTF-8 (octets invalides donnés par `-P` ou
  `BORGHELPERC_RUNTIME_PASSPHRASE`) : refusée (`[ERREUR] <nick>: BORG_PASSPHRASE contient un saut de ligne …` ou
  `… non encodable en UTF-8 …`, code 2, Bkp « error », ssh jamais lancé — la valeur n'est jamais affichée) ;
- `SSH_ENV` inconnue : `[ERREUR] <nick>: SSH_ENV inconnu (« … » ; attendu : sendenv ou commande) — rien lancé`, code 2, Bkp
  « error » ;
- ces refus viennent au même moment que celui d'un `BORG_ROOTBKP` illisible : après l'attente d'un Index en cours et le
  rapprochement d'un Bkp tué précédent (qui peut lancer un `borg list` local) ; « rien lancé » = ni ssh ni `borg create`.

Avec `-d`, la passphrase est masquée (`***`) dans la trace, en `commande` comme en `sendenv` (1.0.215 ; avant, en clair en
`sendenv` et pour tout borg local).

### Bkp tiré : `BORG_REPO` et `BORG_RSH` du client construits (`SSH_REPO_USER`, 1.0.216)

Dans un Bkp tiré, le borg du client rejoint le dépôt par le tunnel inverse `SSH_REMFO` (port du client -> sshd de la cible du
tunnel). Avant 1.0.216, il fallait pour cela un `SSH_REPO = ssh://…@localhost:8022/…` et un `Host` dans le `~/.ssh/config` de
CHAQUE client (port, clé, clé d'hôte). Avec `SSH_REPO_USER`, borgHelper construit lui-même, depuis le rc du serveur, le
`BORG_REPO` et le `BORG_RSH` du borg du client, et les met TOUJOURS dans la commande distante, avant borg :
`exec env BORG_REPO=<valeur citée> BORG_RSH=<valeur citée> <BORG_EXE> create --comment … --rsh <BORG_RSH cité> …` — en
`SSH_ENV = sendenv` aussi (décision de l'utilisateur) : ni un `AcceptEnv` qui n'accepte pas `BORG_RSH`, ni un `export BORG_RSH=…`
du shell du compte client ne peuvent les perdre ou les remplacer ; `--rsh` (argument de `borg create`, borg ≥ 1.1 ; mesuré avec
borg 1.2.6, valeur citée telle que le shell distant la redécoupe) garde l'épinglage même quand l'environnement est vidé APRÈS le
préfixe (`BORG_EXE = sudo borg`, voir plus bas). La passphrase et les autres `BORG_*` restent transmises comme avant (`SendEnv`
en `sendenv`, entrée de ssh et préfixe en `commande`). Rien à configurer côté ssh du client.

```ini
[portable1]
; dépôt vu par CE serveur (lectures, Index, Prune) — son chemin sert aussi au client
BORG_REPO        = /srv/borg/portable1
SSH_REMFO        = 8022:localhost:22
SER_NAME         = portable1
SER_LOGIN        = root
; compte du dépôt (borg serve) sur la cible du tunnel
SSH_REPO_USER    = borg
; clé privée SUR LE CLIENT (facultative : sans elle, identités par défaut du compte du client)
SSH_REPO_KEY     = /root/.ssh/id_borg_repo
; cible du tunnel autre que cette machine (ex. 8022:nas:22) : sa ou ses clés publiques d'hôte, séparées par « , »
; ou une par ligne (lignes de suite indentées)
; SSH_REPO_HOSTKEY = ssh-ed25519 AAAA…, ecdsa-sha2-nistp256 AAAA…
```

- **Activation** : Bkp tiré par tunnel (`SSH_REMFO` non vide ; `BKP_PULL = direct` : jamais, voir « Bkp tiré : trois modes »)
  ET `SSH_REPO_USER` non vide ET ni `SSH_REPO` ni `BORG_RSH` dans le rc du nick
  — section du nick OU `[DEFAULT]` : un `BORG_RSH` posé dans `[DEFAULT]` pour d'autres nicks (ssh direct) coupe la construction
  pour TOUS les nicks tirés (rien construit, aucun message). Un rc qui a déjà `SSH_REPO` ou `BORG_RSH` est gardé tel quel ; sans
  `SSH_REPO_USER`, comportement de 1.0.215 à l'identique (argv de ssh, environnement transmis). Bkp local : rien construit.
- **`BORG_REPO` du client** : `ssh://<SSH_REPO_USER>@<hôte>:<port>/<chemin>` — port = port écouté de `SSH_REMFO` (`8022` ;
  chiffres ASCII, 1 à 65535, sinon refus « illisible ») ; hôte = `127.0.0.1` pour `8022:…`, `*`, `localhost` ou une adresse non
  spécifiée (`0.0.0.0`, `::`), sinon l'adresse d'écoute explicite si c'est une IP (`[::1]:8022:…` ; IPv6 avec zone `%…`, nom
  d'hôte : refus) ; port de la cible (`…:22`) : même règle que le port écouté. Une adresse d'écoute explicite autre que
  `127.0.0.1`/`::1` (ex. `127.0.0.2:8022:…`) n'est honorée par le sshd du client qu'avec `GatewayPorts clientspecified` ; sinon
  il écoute sur le bouclage et la connexion à l'adresse construite échoue (déduit des sources d'OpenSSH, non mesuré). Chemin = `BORG_REPO` du serveur s'il est un chemin absolu (`file://` retiré : `file:///srv/x` -> `/srv/x` ;
  `/srv/borg/portable1` -> `ssh://borg@127.0.0.1:8022/srv/borg/portable1`), ou la partie chemin de son URL `ssh://` telle quelle
  (`ssh://u@nas/~/r` -> `…:8022/~/r` : `~` est alors le dossier personnel de `SSH_REPO_USER` sur la cible, pas celui de `u` —
  déduit : borg serve tourne sous ce compte).
  Mesuré (borg 1.2.6) : `borg create` du client par cette URL et ce `BORG_RSH`, à travers un vrai sshd en
  `borg serve --restrict-to-path`.
- **`BORG_RSH` du client** : `ssh -o BatchMode=yes -o StrictHostKeyChecking=yes -o UserKnownHostsFile=/dev/null
  -o GlobalKnownHostsFile=/dev/null -o HostKeyAlias=borghelper-<nick> -o KnownHostsCommand=… [-o IdentitiesOnly=yes -i
  <SSH_REPO_KEY>]` (chaque élément cité pour le découpage de borg ; alias en minuscules, caractères hors `a-z 0-9 . _ -`
  remplacés par `_`). `SSH_REPO_KEY` : `~` développé par ssh sur le client (déduit des sources d'OpenSSH, `tilde_expand_filename`,
  non mesuré) ; chemin relatif : résolu depuis le dossier courant du borg du client, en pratique le dossier personnel de
  `SER_LOGIN` (déduit, non mesuré) ; fichier absent sur le client : ssh l'ignore (« Identity file … not accessible ») et retombe sur les identités par
  défaut du compte (`~/.ssh/id_*`), malgré `IdentitiesOnly=yes` (mesuré avec OpenSSH 8.9).
- **Clé d'hôte épinglée par le serveur** (jamais de TOFU : ni `accept-new` ni `StrictHostKeyChecking=no`) : la
  `KnownHostsCommand` (`/bin/sh -c 'for l do echo "$l"; done' sh '<alias> <type> <clé>' …`) donne à ssh la ou les clés
  attendues, une ligne par clé ; aucun fichier `known_hosts` n'est lu ni écrit sur le client. Clés : `SSH_REPO_HOSTKEY` si
  posée (`<type> <base64>[ commentaire]`, plusieurs séparées par `,` ou un saut de ligne — chaque ligne est une clé, jamais la
  suite d'un commentaire ; une `,` dans un commentaire est gardée ; refusées : deux clés sur une ligne sans séparateur, mot de
  commentaire qui commence comme un vrai type OpenSSH (`ssh-rsa`, `ssh-dss`, `ssh-ed25519`, `ssh-ed448`, `ssh-xmss`,
  `ecdsa-sha2-`, `sk-ssh`, `sk-ecdsa`, casse ignorée — `rsa-key-…` de PuTTYgen ou `ssh-gw` restent des commentaires), base64 qui ne se réécrit pas à
  l'identique, clé tronquée, certificat `*-cert-*`) ; sinon, tunnel vers CETTE machine (`localhost`, `127.0.0.1`, `::1`, son nom) : chaque
  `/etc/ssh/ssh_host_*_key.pub` du serveur. Autre clé présentée : ssh refuse (« Host key verification failed. », code 255,
  mesuré). **Épingler TOUTES les clés d'hôte du sshd cible** : mesuré (OpenSSH 8.9), une clé d'un type que le sshd présente mais
  absente de la liste fait échouer ssh (« Host key … has changed ») dès qu'une autre clé est épinglée ; une clé en trop d'un
  type qu'il ne présente pas est sans effet. Poser `SSH_REPO_HOSTKEY` (prioritaire) quand le sshd de cette machine qui reçoit le
  tunnel n'est pas celui de `/etc/ssh` (autre port), ou qu'un de ses `HostKey` est hors du motif `/etc/ssh/ssh_host_*_key.pub`.
  `SSH_REPO_HOSTKEY` dans `[DEFAULT]` s'applique à TOUS les nicks tirés, ceux dont le tunnel vise cette machine compris (ils
  épinglent alors cette clé à la place de `/etc/ssh` : échec à l'exécution si ce n'est pas la leur).
- **OpenSSH ≥ 8.5 sur le client** (`KnownHostsCommand`). Plus ancien : le Bkp échoue ; une sortie de borg contenant
  `Bad configuration option: knownhostscommand` (casse ignorée ; forme DÉDUITE, non mesurée sur un OpenSSH < 8.5) ajoute la
  ligne `[ERREUR] <nick>: OpenSSH ≥ 8.5 requis sur le client (KnownHostsCommand)`.
- **Shell du compte client** : la commande distante commence par `exec env …` — shell POSIX non restreint, comme pour
  `SSH_ENV = commande`. Valeurs visibles dans `ps` des deux machines : aucun secret dedans.
- **`BORG_EXE = sudo borg`** sur le client : `env_reset` de sudo retire ce que le préfixe vient de poser ; `--rsh` garde
  l'épinglage (mesuré au bac : environnement vidé sauf `PATH`, `LC_ALL`, `BORG_PASSPHRASE`, `BORG_REPO`, archive créée par ssh,
  clé étrangère refusée), mais `env_keep` doit garder `BORG_REPO` (et `BORG_PASSPHRASE`), sinon borg échoue, fermé (« repository
  not specified » — déduit) ; sans variable de langue UTF-8, borg 1.2.6 échoue sur une passphrase non ASCII (UnicodeEncodeError,
  mesuré — le `env_keep` par défaut de sudo garde les variables de langue). `BORG_EXE` de plusieurs mots : voir [les trois comptes du pull](#comptes-du-pull-sur-le-client)
  (un script d'un mot, chemin absolu, sur les deux machines). **Commande forcée côté client** (`command="…"` dans `authorized_keys`) : un garde
  qui accepte `exec env …` et les valeurs entre apostrophes est donné et mesuré dans
  [TECHNICAL.md](TECHNICAL.md#bkp-tiré--garde-de-la-clé-du-pull-et-mesures-story-120) (mise en place : [client à IP flottante](#bkp-tiré--client-à-ip-flottante-derrière-nat-ou-bastion)) ; une commande qui exécute
  `SSH_ORIGINAL_COMMAND` par un shell garde tout ; (déduit, non mesuré :) un garde qui ne relance que la partie `borg …` perd le préfixe (`BORG_REPO`
  et `BORG_RSH` ne viennent plus que de `SendEnv`) mais garde `--rsh` : l'épinglage tient, `BORG_REPO` doit alors arriver par
  `AcceptEnv` ; un garde qui refuse `exec env`, les apostrophes ou `$` refuse la commande (Bkp en échec).
- **Refus avant tout lancement** (`[ERREUR] <nick>: … — rien lancé`, code 2, Bkp « error ») : « rien lancé » = ni ssh vers le
  client ni `borg create`, et pas non plus le `borg list` de la dernière archive ; seul le rapprochement d'un Bkp tué
  précédent peut encore lancer un `borg list` local, comme pour les refus de `SSH_ENV`. Motifs : `SSH_REMFO` illisible (socket
  unix, champs manquants, port écouté ou port de la cible à 0, hors plage ou non ASCII) ou adresse d'écoute ni IP ni `localhost` ; `BORG_REPO` relatif,
  `hôte:chemin`, à marqueur `{…}` ou sur plusieurs lignes ; `SSH_REPO_USER` invalide (lettres, chiffres, `.`, `_`, `-`
  seulement) ; `SSH_REPO_KEY` avec `%` ou `${` (mesuré pour `%` : `ssh -i` ne l'accepte ni seul, « unknown key », ni doublé ;
  `${` : même développement, déduit) ; aucune clé d'hôte (cible distante sans `SSH_REPO_HOSTKEY`, `/etc/ssh` sans clé publique),
  clé de `SSH_REPO_HOSTKEY` mal formée : `clé d'hôte de la cible du tunnel inconnue (SSH_REPO_HOSTKEY)` ; fichier de `/etc/ssh`
  illisible ou mal formé : `clé d'hôte de la cible du tunnel illisible ou mal formée (/etc/ssh/…) — ou poser SSH_REPO_HOSTKEY`.
- **Migration depuis `SSH_REPO`** : passer d'un `SSH_REPO = ssh://…@localhost:8022/…` (ou d'un alias `Host`) à
  `SSH_REPO_USER` change l'emplacement du dépôt vu par le borg du client (`ssh://borg@127.0.0.1:8022/…`). borg 1.2 le remarque
  (« … was previously located at … ») et demande confirmation ; sans terminal, le premier Bkp s'arrête (« Aborting »). Poser
  `BORG_RELOCATED_REPO_ACCESS_IS_OK = yes` le temps du premier Bkp (transmise comme les autres `BORG_*` : `AcceptEnv` en
  `sendenv`), puis la retirer. Mesuré (borg 1.2.6, emplacement changé, entrée fermée) : « Do you want to continue? [yN]
  Aborting. », code 2.
- **Visible** : `Status` montre les valeurs construites telles que borg les recevra (`Bkp tiré, borg du client : BORG_REPO=…`
  puis `BORG_RSH=…` ; JSON `bkp_pull`), ou le refus ; la trace `-d` du Bkp les montre aussi (environnement, préfixe `exec env`
  et `--rsh` de la commande). Aucun secret dedans (clés publiques, chemin de la clé privée du client).
- Le `ssh` du client lit toujours son `ssh_config` (`/etc/ssh/ssh_config`, `~/.ssh/config`) : les options données ici
  l'emportent ; un `ProxyJump` ou `ProxyCommand` d'un `Host *` s'appliquerait aussi (règle d'OpenSSH, non mesuré ici :
  à éviter pour `127.0.0.1`).

### Bkp tiré : client absent (1.0.217)

Un client de Bkp tiré (portable, client derrière NAT dont le tunnel n'est pas monté) peut être injoignable au moment du Bkp.
Décision de l'utilisateur : c'est un état « **client absent** », ni échec ni succès — seul le retard (`MAX_AGE_BKP` : Report en
alerte, notification « sauvegarde en retard », Sentry `overdue`) alerte s'il dure.

- **Options du ssh du pull** (toujours, Bkp tiré seulement) : `-o BatchMode=yes -o ConnectTimeout=30 -o ServerAliveInterval=30
  -o ServerAliveCountMax=6`, juste avant `<SER_LOGIN>@<SER_NAME>` (après `-A -o VisualHostKey=no -o
  StrictHostKeyChecking=accept-new`). Elles l'emportent sur `~/.ssh/config` (la ligne de commande passe avant). `BatchMode` : jamais
  d'invite (mot de passe, phrase de clé : un Bkp de cron ou de borgHelperWWW ne peut pas répondre — une clé à phrase de passe sans
  agent échoue, comme avant sans terminal). `ConnectTimeout=30` : client injoignable par délai -> sortie en 30 s (mesuré, connexion
  TCP et bannière). `ServerAlive*` : client mis en veille ou coupé PENDANT le Bkp -> ssh sort en ~3 min 30 (mesuré : 6 × 30 s sans
  réponse, « Timeout, server … not responding. ») au lieu d'attendre le keepalive TCP (heures) ; c'est un **échec** (borg avait
  démarré). Une coupure de moins de ~3 min ne tue pas le Bkp.
- **Critère** (mesuré, OpenSSH 8.9, `work/s118/messages.md`) : ssh sorti en **255**, **aucune** ligne `--log-json` de borg reçue
  (borg n'a jamais démarré) ni sortie, et **toutes** les lignes de stderr de ssh reconnues « réseau » :
  - `ssh: connect to host <h> port <n>: Connection refused | Connection timed out | No route to host | Network is unreachable` ;
  - `ssh: Could not resolve hostname <h>: Name or service not known | Temporary failure in name resolution` ;
  - coupure avant l'échange de clés, deux lignes finales : `kex_exchange_identification: Connection closed by remote host` (ou
    `read: Connection reset by peer`) puis `Connection closed|reset by <h> port <n>` ; `Connection timed out during banner
    exchange` puis `Connection to <h> port <n> timed out` ;
  - avant elles seulement (saut `ProxyJump`/`ProxyCommand -W` vers un client absent) : `channel <n>: open failed: connect failed:
    <erreur réseau ou de nom>`, `stdio forwarding failed`, `Warning: Permanently added '…' (…) to the list of known hosts.`.
  - **Saut** (revues 1 et 2, mesuré) : une paire finale `closed`/`reset` qui vise `UNKNOWN port 65535` (ssh à travers
    `ProxyJump`/`ProxyCommand`) n'est « absent » que si une ligne réseau reconnue la précède (`ssh: connect to host <saut> …`,
    `channel N: open failed: connect failed: …`). Un saut SILENCIEUX (`ProxyCommand ssh -q …`, `LogLevel QUIET` pour le bastion)
    donne cette paire nue pour une authentification refusée, une clé d'hôte changée au saut, une cible fermée et un saut fermé :
    **échec** (jamais un échec masqué ; un client fermé derrière un saut silencieux est alors signalé en échec). Délai derrière un
    saut — cible qui ne répond pas derrière un saut joignable, tunnel mort sur le bastion (son sshd écoute encore le port de
    rendez-vous, le client est en veille), bastion muet : le `ConnectTimeout` du pull borne l'échange de bannière (sortie en 30 s),
    `Connection timed out during banner exchange` + `Connection to UNKNOWN port 65535 timed out` -> **absent** (« délai dépassé » ;
    les échecs silencieux d'un saut, mesurés, ne donnent jamais `timed out` ; seule autre voie connue : une invite interactive au
    saut — `BatchMode` n'atteint pas le ssh du saut d'un `ProxyJump` (mesuré) ; ce qui protège est l'absence de terminal (cron ;
    borgHelperWWW lance le Bkp en `setsid`) ; un Bkp lancé à la main dans un terminal avec une invite au saut (clé d'hôte, mot de
    passe, phrase de clé) sans réponse en 30 s, ou un saut qui attend une touche FIDO, finit « absent »). **Sonde** (décision de
    l'utilisateur, revue 3) : cette paire `timed out` donne `inconnu` (bouton actif, aucun message) — les 3 s de la sonde couvrent
    aussi la connexion au saut, un bastion lent n'est pas un client absent ; le Bkp (30 s) garde « absent ».
  - **`ProxyJump`** (mesuré, OpenSSH 8.9) : le ssh du saut ne reçoit que `-l -p -F -W` — ni `BatchMode`, ni `ConnectTimeout`, ni
    `-i` de la ligne de commande : les poser dans le `ssh_config` du compte, `Host <bastion>` (`BatchMode yes`, `ConnectTimeout`,
    `IdentityFile`, `UserKnownHostsFile`).
  - **Non reconnus, donc échec** (côté sûr, non mesurés ou mesurés autrement) : bannière (`Banner`) d'un bastion, `LogLevel
    DEBUG`/`VERBOSE` dans `~/.ssh/config`, « Warning: Permanently added the … host key for IP address … » (`CheckHostIP`),
    `No address associated with hostname` (EAI_NODATA, nom DynDNS retiré), OpenSSH 7.x (`ssh_exchange_identification: …`),
    messages musl/BSD, `nc` en ProxyCommand. Limite (revue 2, déduit) : une `ProxyCommand` de repli (`ssh -W … b1 || ssh -q -W …
    b2`) dont b1 est injoignable (ligne réseau) et b2 refuse silencieusement l'authentification donne « absent » — la preuve réseau
    de b1 couvre l'échec muet de b2 ; à éviter, ou sans `-q` sur b2. `-o LogLevel=ERROR` n'est pas posé : mesuré, il retire des lignes d'échec
    (« Unable to negotiate … », « Timeout, server … not responding. ») et la dernière ligne derrière un saut.

  Tout le reste est un **échec** (push « échec », Sentry `bkp_error`, comme en 1.0.216) : clé d'hôte changée (« Host key
  verification failed. »), authentification refusée (« Permission denied (publickey). », aussi celle d'un saut), option invalide,
  algorithme refusé (« Unable to negotiate … »), route interdite (« … port 22: Permission denied »), fichier `SSH_KEY` absent
  (« Warning: Identity file … »), coupure après l'échange de clés, client en veille pendant le Bkp, borg démarré puis coupé, et
  tout message inconnu (autre version d'OpenSSH, autre langue). Bkp non tiré (ni `SSH_REMFO` ni `BKP_PULL = direct`) : jamais absent. Les messages
  d'erreur système de ssh restent en anglais même sous `LC_ALL=fr_FR.UTF-8` (mesuré).
- **Effets** : `[ABSENT] <nick>: client injoignable (ssh : <dernière ligne de ssh>) — Bkp reporté, pas un échec` (stderr), code
  **1**, `bkp_status.result = 'absent'` (ligne fermée) ; ni notification push de fin (ni « échec » ni « succès » : le watcher de
  borgHelperWWW ≥ 1.35.0 réclame la ligne sans rien envoyer), ni Sentry `bkp_error`, ni Index de fin, ni mesure de place (aucune
  archive) ; `index-pending` inchangé (le prochain Bkp réussi relancera l'Index). Pas de JSON sur stdout. `-n ALL` : un nick absent
  vaut 1, le total reste le pire des codes. Un Bkp absent ne compte pas comme « Bkp précédent en erreur » (Report) et n'est
  jamais « le Bkp précédent » : un échec d'avant reste vu (revue 1). Écriture de `absent` refusée (SQLite) : `[WARN] <nick>: fin
  « absent » non enregistrée …` — le filet ferme alors la ligne en échec (notification d'échec possible).
- **Push de DÉBUT** (décision de l'utilisateur) : gardé tel quel — envoyé si l'abonnement le demande (`notify_start`), avant la
  connexion ssh ; un Bkp absent n'a aucun push de FIN.
- **Versions** : borgHelper ≥ 1.0.217 avec un borgHelperWWW < 1.35.0 -> le watcher d'avant envoie un push « échec » pour une fin
  `absent` (tout non-succès) : mettre les deux à jour ensemble.
- **Retard d'un nick sans aucun Bkp réussi** (borgHelperWWW ≥ 1.35.0) : nouveau nick tiré dont chaque Bkp trouve le client absent
  (nom ou port faux) et qui n'a AUCUN Bkp réussi dans `bkp_status` — l'alerte de retard (push « en retard », Sentry `overdue`) part
  quand la PREMIÈRE tentative absente a plus de `MAX_AGE_BKP` heures, puis les rappels habituels ; texte « Aucune sauvegarde —
  client absent depuis X » (notification, SW ≥ 1.5.0 : charge `no_backup` ; Sentry). Un nick qui a un Bkp réussi n'est jamais
  concerné (diff.db absente, illisible ou vide : rien, comme avant).
- **Status / Report** : tant que le dernier Bkp fini du nick est un absent (plus récent que la dernière fin succès ou échec) —
  Status « `Client absent au dernier Bkp : tentative à HH:MM (XhYYmin) — client injoignable, Bkp reporté (pas un échec)` », JSON
  `bkp_absent: {attempted_at}` (début de la tentative, UTC, forme de `started_at`), sinon `null` ; Report (et `-o`) : colonne
  « reste » suffixée « 🔌 client absent (tentative à …) », JSON `client_absent: {attempted_at, depuis}` — sans alerte ni code
  changé : la dernière archive et `MAX_AGE_BKP` restent l'alerte.
- **borgHelperWWW / interface** (WWW ≥ 1.35.0, UI ≥ 1.28.0) : `/access` dit `bkp_pull` par nick ; pour un nick tiré dont
  l'appelant peut lancer un Bkp, l'interface demande `GET /bkp/probe` (sonde ssh : même destination, clé et options que le Bkp,
  `ConnectTimeout=3`, commande `true`, ni `SendEnv` ni `-R` ; résultat gardé 30 s par nick, une sonde à la fois par nick, 8 s au
  plus). Client absent : badge gris « 🔌 client absent » et bouton « ▶ Backup » grisé (info-bulle : dernière ligne de ssh) ;
  joignable (tout code ≠ 255 : une commande forcée qui refuse `true` répond quand même) ou inconnu (autre 255 :
  authentification, clé d'hôte ; sonde sans réponse) : bouton actif. Page détail d'un serveur (décision de l'utilisateur) :
  l'action « Lancer un backup » et son bouton Exécuter sont grisés de même (sonde du seul nick ouvert, à l'ouverture de la page). Un « inconnu »
  sur 255 (authentification refusée…) est gardé 10 min, pas 30 s : une sonde en échec d'authentification toutes les 30 s ferait
  bannir le serveur par le client (fail2ban, `PerSourcePenalties`), et les Bkp suivants verraient ce bannissement comme un client
  absent. Avec `--workers N`, sondes et résultats gardés sont propres à chaque processus (jusqu'à N sondes par nick et par période,
  badge qui peut différer d'une relecture à l'autre). Voir [Endpoints](#endpoints).

### Bkp tiré : client à IP flottante, derrière NAT ou bastion

Un client dont l'adresse change (portable, poste derrière une box ou un NAT) ne peut pas être appelé par le serveur, alors que le
Bkp tiré ouvre un `ssh` DU serveur VERS le client : c'est le client qui doit ouvrir la connexion. Deux montages, sans rien d'autre
à installer que borgHelper ≥ 1.0.218 ; le Bkp reste lancé et suivi par le serveur (`bkp_status`, notifications, Sentry, Index de fin) :

| | **A — le client déclenche** | **B — tunnel inverse permanent** |
|---|---|---|
| Convient à | portable, poste rarement en ligne | poste toujours allumé, derrière un NAT ou à IP changeante |
| Sur le client | un minuteur systemd lance un `ssh` le temps du Bkp | un `ssh -N` permanent (unité systemd `Restart=always`) |
| Qui lance le Bkp | le client (le serveur ne le lance pas : étape 7) | le serveur : cron de borgHelper, bouton ▶ Backup |
| Rendez-vous | port du client sur S, ouvert le temps du Bkp | port du client sur S ou sur un bastion B, ouvert en permanence |

Un VPN (WireGuard, Tailscale) rend ces montages inutiles. `BKP_PULL = direct` (voir [trois
modes](#bkp-tiré--trois-modes-bkp_pull-10218)) ne supprime que le tunnel `8022` du pull : un client à IP flottante garde le
rendez-vous (port `2201`) de l'option A ou B.

Les configurations ont été mesurées sur un banc de test (OpenSSH 8.9p1, borg 1.2.6, borgHelper 1.0.219). Le garde, les formes de
commande, les mesures, leurs limites et leurs preuves (hors dépôt, sous `_bmad-output`) sont dans
[TECHNICAL.md](TECHNICAL.md#bkp-tiré--garde-de-la-clé-du-pull-et-mesures-story-120). Ce que le banc n'a pas pu mesurer (pas de root)
est marqué « non vérifié » ; « déduit » = tiré du code ou de la documentation, non mesuré.

**Noms de l'exemple** : S = `bksrv.example.org`, le serveur qui exécute borgHelper et borgHelperWWW (compte `root`, dépôts sous
`/srv/borg`) ; C = le client `portable1` ; B = `bastion.example.org` (variante bastion). Port du client sur le rendez-vous :
**2201** (un par client) ; port du tunnel du pull sur C : **8022** (`SSH_REMFO = 8022:localhost:22`). Chemin de borg, le MÊME
partout (S, C, commande `serve`, rc, garde, scripts) : `/usr/local/bin/borg` — à remplacer partout par `command -v borg` ; si borg
n'est pas au même endroit sur S et sur C, créer un lien (`ln -s "$(command -v borg)" /usr/local/bin/borg`) sur la machine qui diffère. Aucune
clé réelle : `ssh-ed25519 AAAA…`.

#### Prérequis

- S : borgHelper ≥ 1.0.218, OpenSSH ≥ 7.8 (`permitlisten`), borg à `/usr/local/bin/borg`.
- C : OpenSSH ≥ 8.5 (`KnownHostsCommand` du `BORG_RSH` construit), borg 1.2 ou plus à `/usr/local/bin/borg` (version compatible avec
  le `borg serve` de S), accès `root`, systemd pour les unités (sinon cron ou autre superviseur).
- B (variante bastion) : OpenSSH ≥ 7.8. Option A : `sudo` sur S.

#### 1. Comptes et clés

Une clé par rôle, jamais réutilisée ; seules les parties publiques (`.pub`) changent de machine.

| Clé | Créée sur | Autorisée sur | Permet |
|---|---|---|---|
| `id_bh_pull` (`SSH_KEY`) | S | C, commande forcée = le garde | lancer `borg create` sur C et ouvrir `-R 8022` |
| `id_borg_repo` (`SSH_REPO_KEY`) | C | S, commande forcée `borg serve` | écrire dans UN dépôt |
| `id_trigger` (A) | C | S, compte `bhtrigger`, commande forcée | lancer le Bkp de CE nick, ouvrir `-R 2201` |
| `id_tunnel` (B) | C | S ou B, compte `bhtunnel` sans shell | ouvrir `-R 2201` |
| `id_bh_jump` (B par un bastion) | S | B, compte `bhjump` sans shell | joindre le seul port du tunnel |

```sh
# sur S
install -d -m 700 /root/.ssh
ssh-keygen -t ed25519 -N '' -C bksrv-pull -f /root/.ssh/id_bh_pull
ssh-keygen -t ed25519 -N '' -C bksrv-jump -f /root/.ssh/id_bh_jump          # variante bastion seulement
useradd -m -s /bin/sh bhtrigger                                              # option A : shell /bin/sh OBLIGATOIRE
useradd -m -s /usr/sbin/nologin bhtunnel                                     # option B (sur S, ou sur B pour un bastion)
# sur B (variante bastion) : useradd -m -s /usr/sbin/nologin bhtunnel ; useradd -m -s /usr/sbin/nologin bhjump
# sur C
install -d -m 700 /etc/borghelper /root/.ssh
ssh-keygen -t ed25519 -N '' -C portable1-repo    -f /root/.ssh/id_borg_repo
ssh-keygen -t ed25519 -N '' -C portable1-trigger -f /etc/borghelper/id_trigger   # option A
ssh-keygen -t ed25519 -N '' -C portable1-tunnel  -f /etc/borghelper/id_tunnel    # option B
```

Sur S (et B), pour chaque compte créé (`bhtrigger` : sshd lance la commande forcée par son shell, un compte en `nologin` ne
déclenche rien) :
`install -d -m 700 -o <compte> -g <compte> /home/<compte>/.ssh && install -m 600 -o <compte> -g <compte> /dev/null /home/<compte>/.ssh/authorized_keys`
(non vérifié : le banc n'a qu'un compte et tourne avec `StrictModes no`).

#### 2. Dépôt

`borg create` du client écrit par `borg serve` ; `Init`, `Index`, `Prune` et son `compact` agissent en local sur S, en `root`. Les
deux doivent être le MÊME propriétaire : borg crée le dépôt en `0700` (mesuré), un autre compte n'y entre plus. Retenu : dépôt à
`root`, `borg serve` sous `root` par une clé à commande forcée (mesuré avec un compte unique ; `PermitRootLogin forced-commands-only`
sur S : non vérifié).

```sh
install -d -m 700 /srv/borg && /usr/local/bin/borg init -e repokey /srv/borg/portable1    # ou borgHelper -c Init -n portable1 (étape 4)
```

`borg init` demande la passphrase : celle qui sera le `BORG_PASSPHRASE` du rc (étape 4).

`/root/.ssh/authorized_keys` de S, avec la clé `id_borg_repo.pub` de C :

```
from="127.0.0.1,::1",restrict,command="/usr/local/bin/borg serve --restrict-to-repository /srv/borg/portable1 --append-only" ssh-ed25519 AAAA… portable1-repo
```

et dans `/etc/ssh/sshd_config` de S `PermitRootLogin forced-commands-only` (effet GLOBAL : plus d'autre accès root par mot de passe
ni par clé sans commande forcée), puis `sshd -t && systemctl reload ssh`.

- `from="127.0.0.1,::1"` convient au tunnel (le borg de C arrive par le tunnel `8022`, donc depuis S). Pour `BKP_PULL = direct`, le
  borg de C joint S directement : retirer `from=` (l'adresse de C est flottante) et s'en tenir à `--restrict-to-repository`.
- `--append-only` n'interdit pas `borg delete` à un client (mesuré) : surveiller les archives (`Report`, `MAX_AGE_BKP`).
- Un compte `borg` distinct de `root` : NON TRAITÉ. Symptôme attendu (déduit) : après un `Init`, un `Index` ou un `compact` lancés en
  `root`, le Bkp du client échoue sur un refus d'accès ; remède probable : `chown -R borg: /srv/borg/portable1`.

#### 3. Côté client C

**Le garde** : copier le script de [TECHNICAL.md](TECHNICAL.md#bkp-tiré--garde-de-la-clé-du-pull-et-mesures-story-120) dans
`/usr/local/sbin/borg-pull-guard` (`root:root`, `0755`), `BORG_CMD` = `/usr/local/bin/borg` = `BORG_EXE` du rc (étape 4). Il
n'exécute que le `borg create` de borgHelper, avec une liste blanche d'options ; `BORG_ROOTBKP` doit lister des chemins EXPLICITES
(le garde ne développe pas les motifs `*`). Un `EXCLUDE` ou un `BORG_RSH` inhabituel du rc se déclare dans les listes en tête du
script (TECHNICAL.md). Après une mise à jour de borgHelper sur S, refaire le premier test (étape 6).

`/root/.ssh/authorized_keys` de C — la clé `id_bh_pull.pub` de S ; le sshd de C voit `127.0.0.1` comme source (le pull arrive par le
tunnel) :

```
from="127.0.0.1,::1",restrict,port-forwarding,permitlisten="8022",command="/usr/local/sbin/borg-pull-guard" ssh-ed25519 AAAA… bksrv-pull
```

Nick en `BKP_PULL = direct` (pas de `-R 8022`) : même ligne sans `port-forwarding` ni `permitlisten`.

`/etc/ssh/sshd_config` de C : directives globales AVANT tout `Match` existant, bloc `Match` en FIN de fichier ; puis
`sshd -t && systemctl reload ssh` (`sshd` sur certaines distributions) :

```
PermitRootLogin forced-commands-only
ClientAliveInterval 30
ClientAliveCountMax 4
# fin du fichier
Match Address 127.0.0.1,::1 User root
    AllowTcpForwarding remote
    AcceptEnv BORG_PASSPHRASE BORG_REPO BORG_EXIT_CODES
    # SetEnv PATH=/usr/local/bin:/usr/bin:/bin    # si les sessions de sshd ne trouvent pas ssh ou env
```

- `PermitRootLogin forced-commands-only` : global, coupe aussi les accès root par mot de passe ou par clé sans commande forcée (non
  vérifié : pas de root au banc).
- `AcceptEnv` ne sert qu'avec `SSH_ENV = sendenv` (défaut). Avec `SSH_ENV = commande`, tout passe par la commande distante :
  `AcceptEnv` est inutile. Après un changement d'emplacement du dépôt, ajouter le temps du premier Bkp
  `BORG_RELOCATED_REPO_ACCESS_IS_OK` (migration : [Bkp tiré : `BORG_REPO` et `BORG_RSH` du client
  construits](#bkp-tiré--borg_repo-et-borg_rsh-du-client-construits-ssh_repo_user-10216)).
- Les deux autres directives (`ClientAlive*`, `AllowTcpForwarding remote`) ferment des défauts mesurés : voir TECHNICAL.md.

**Clés d'hôte de C pour S** (relevées ici, enregistrées sur S à l'étape 4, avant le premier Bkp). Sur C :
`for f in /etc/ssh/ssh_host_*_key.pub; do echo "portable1 $(cut -d' ' -f1,2 "$f")"; done`, et noter les empreintes
(`ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub`).

#### 4. Côté serveur S

`/root/.borghelperrc` :

```ini
[portable1]
; lectures, Index, Prune : le dépôt local de S
BORG_REPO          = /srv/borg/portable1
BORG_PASSPHRASE    = …
; chemin de borg : le MÊME sur S et sur C, identique à BORG_CMD du garde
BORG_EXE           = /usr/local/bin/borg
; alias de /root/.ssh/config (ci-dessous) : jamais un nom DNS
SER_NAME           = portable1-pull
; compte du pull SUR LE CLIENT (root, ou bhpull : « Comptes du pull »)
SER_LOGIN          = root
SSH_KEY            = /root/.ssh/id_bh_pull
; tunnel du pull : le borg du client rejoint le dépôt par 127.0.0.1:8022
SSH_REMFO          = 8022:localhost:22
; compte du dépôt sur S et clé privée SUR LE CLIENT (lue par le ssh du borg de C)
SSH_REPO_USER      = root
SSH_REPO_KEY       = /root/.ssh/id_borg_repo
; nom d'archive fixe : le {fqdn} d'un portable change avec le réseau
BORG_ARCHNAME      = ::portable1-root
GLOB_ARCH          = portable1-root-*
; chemins EXPLICITES (pas de motif *) ; le shell distant découpe ces valeurs
BORG_ROOTBKP       = /etc /home /root
EXCLUDE            = --exclude-caches --exclude-if-present .nobackup --exclude 'sh:/home/*/.cache'
; alerte de retard (heures) : seul signal d'un client parti longtemps
MAX_AGE_BKP        = 48
```

- **Tunnel : ne pas poser `BORG_RSH` ni `SSH_REPO`, dans la section ou dans `[DEFAULT]`** : ils désactivent EN SILENCE la
  construction de `BORG_REPO`/`BORG_RSH` du client (mesuré : `Status` n'affiche plus la ligne « Bkp tiré, borg du client »). Avec
  `BORG_RSH` seul, le borg du client reçoit le chemin local de S (déduit : il échoue) ; avec `SSH_REPO`, il reçoit sa valeur.
- `BKP_PULL = direct` : `SSH_REPO` obligatoire, `SSH_REMFO` interdite (voir [trois modes](#bkp-tiré--trois-modes-bkp_pull-10218)).
- `BORG_KEY_FILE` du rc s'applique aussi au borg du client ; le garde la refuse tant qu'elle n'est pas ajoutée à `ENV_OK`, et elle
  exige `SSH_ENV = commande`. `BORG_REMOTE_PATH` : le garde la refuse toujours (comme `--remote-path` ; une seule forme de borg
  du client : `BORG_CMD`) — voir TECHNICAL.md.
- Clé d'hôte du sshd qui reçoit le tunnel `8022` : S lui-même -> lue dans `/etc/ssh/ssh_host_*_key.pub` ; sinon
  `SSH_REPO_HOSTKEY = ssh-ed25519 AAAA…, ecdsa-sha2-nistp256 AAAA…`.

`/root/.ssh/config` de S (lu par le ssh du pull ; borgHelper pose déjà `BatchMode`, `ConnectTimeout=30` et `ServerAlive*`) :

```
Host portable1-pull
    HostName 127.0.0.1
    Port 2201
    HostKeyAlias portable1
    UserKnownHostsFile /root/.ssh/known_hosts_clients
    IdentitiesOnly yes
    ExitOnForwardFailure yes
```

**`/root/.ssh/known_hosts_clients` : à remplir avant le premier Bkp** avec les lignes relevées sur C (étape 3), empreintes comparées
(`ssh-keygen -lf /root/.ssh/known_hosts_clients` sur S). Vide, la première clé vue sur le port 2201 serait acceptée (borgHelper
impose `StrictHostKeyChecking=accept-new`) ; une clé étrangère enregistrée fait échouer le Bkp. Une seule des clés de C suffit.

`borgHelperWWW` lance borgHelper sous SON compte. Pour ces nicks il doit tourner en `root` (dépôt `0700`, `SSH_KEY` et
`known_hosts_clients` sous `/root/.ssh`) ; un compte de service est NON TRAITÉ — symptôme attendu (déduit) : Index de fin et lectures
refusés sur le dépôt.

`/etc/ssh/sshd_config` de S : `ClientAliveInterval 30`, `ClientAliveCountMax 4`, `GatewayPorts no` (défaut). Un sshd de S exposé :
`PasswordAuthentication no`, `bhtrigger` / `bhtunnel` ajoutés à un éventuel `AllowUsers`, port ouvert au pare-feu.

#### 5. Option A ou B

##### Option A — le client déclenche son Bkp

Sur S, `/etc/ssh/sshd_config` (bloc `Match` en fin de fichier ; `sshd -t && systemctl reload ssh`) :

```
Match User bhtrigger
    AllowTcpForwarding remote
    AllowAgentForwarding no
    X11Forwarding no
    PermitTTY no
```

`/home/bhtrigger/.ssh/authorized_keys` — une ligne par client, avec `id_trigger.pub` :

```
restrict,port-forwarding,permitlisten="2201",command="sudo -n -H /usr/local/bin/borgHelper -C /root/.borghelperrc -c Bkp -n portable1 >>/home/bhtrigger/trigger.log 2>&1" ssh-ed25519 AAAA… portable1-trigger
```

`visudo -f /etc/sudoers.d/bhtrigger` (non vérifié : pas de `sudo` réel au banc ; si `requiretty` : ajouter
`Defaults:bhtrigger !requiretty`) :

```
bhtrigger ALL=(root) NOPASSWD: /usr/local/bin/borgHelper -C /root/.borghelperrc -c Bkp -n portable1
```

`/etc/logrotate.d/borghelper-trigger` (non vérifié) :

```
/home/bhtrigger/trigger.log {
    weekly
    rotate 8
    compress
    missingok
    su bhtrigger bhtrigger
}
```

- `-H` et `-C` explicite : le rc et `CACHE_DIR` par défaut dépendent du dossier personnel. Le `PATH` de `sudo` doit trouver `ssh` (non
  vérifié).
- **Garder les deux redirections `>>… 2>&1`** : une sortie laissée sur la session fermée par une coupure pendant l'Index de fin fait
  enregistrer le Bkp en échec alors que l'archive existe ; avec `2>>` seul, l'impression finale lève un `BrokenPipeError`
  (détails et mesures : TECHNICAL.md). Le client ne voit que le code de sortie ; le détail est dans `trigger.log`.
- Toute connexion de cette clé lance le Bkp de CE nick ; la commande envoyée par le client est ignorée.

Sur C, `/etc/borghelper/ssh_config` :

```
Host bksrv-trigger
    HostName bksrv.example.org
    User bhtrigger
    IdentityFile /etc/borghelper/id_trigger
    IdentitiesOnly yes
    RemoteForward 127.0.0.1:2201 127.0.0.1:22
    ExitOnForwardFailure yes
    ServerAliveInterval 30
    ServerAliveCountMax 4
    BatchMode yes
    RequestTTY no
    StrictHostKeyChecking yes
    UserKnownHostsFile /etc/borghelper/known_hosts
```

`/etc/borghelper/known_hosts` : une ligne `bksrv.example.org ssh-ed25519 AAAA…` (`ssh-keyscan -t ed25519 bksrv.example.org`), gardée si
son empreinte (`ssh-keygen -lf <fichier>`) est celle de `/etc/ssh/ssh_host_ed25519_key.pub` lue sur S.

- **Garder l'adresse explicite de `RemoteForward 127.0.0.1:2201`** : sans elle, sshd écoute en IPv4 ET IPv6 et
  `ExitOnForwardFailure` ne voit pas un port IPv4 déjà pris (TECHNICAL.md).
- C doit joindre S directement ; derrière un bastion, option B (variante bastion).

Unités sur C (`systemctl daemon-reload` ; ne PAS activer le minuteur avant l'étape 7) :

```ini
# /etc/systemd/system/borghelper-trigger.service
[Unit]
Description=Demande de sauvegarde borgHelper à bksrv
Wants=network-online.target
After=network-online.target

[Service]
Type=oneshot
ExecStart=/usr/bin/ssh -F /etc/borghelper/ssh_config bksrv-trigger
```

```ini
# /etc/systemd/system/borghelper-trigger.timer
[Unit]
Description=Sauvegarde borgHelper quotidienne (déclenchée par le client)

[Timer]
OnCalendar=daily
RandomizedDelaySec=1h
Persistent=true

[Install]
WantedBy=timers.target
```

`Persistent=true` ne rattrape qu'un minuteur manqué machine éteinte : un portable réveillé sans réseau voit son déclenchement échouer
(code 255) et attend le lendemain. Pour réessayer : `Restart=on-failure`, `RestartSec=15min`, `RestartPreventExitStatus=1 2` dans
`[Service]` (non vérifié ; syntaxe vérifiée par `systemd-analyze verify`).

##### Option B — tunnel inverse permanent

Sur S (ou B pour un bastion), `/etc/ssh/sshd_config` (`Match` en fin de fichier, `ClientAlive*` et `GatewayPorts no` comme à l'étape 4 ;
`sshd -t && systemctl reload ssh`) :

```
Match User bhtunnel
    AllowTcpForwarding remote
    AllowAgentForwarding no
    X11Forwarding no
    PermitTTY no
    ForceCommand /usr/sbin/nologin
```

`/home/bhtunnel/.ssh/authorized_keys` : `restrict,port-forwarding,permitlisten="2201" ssh-ed25519 AAAA… portable1-tunnel` (`id_tunnel.pub`).

Sur C, `/etc/borghelper/ssh_config` (même `known_hosts` que l'option A) :

```
Host bksrv-tunnel
    HostName bksrv.example.org
    User bhtunnel
    IdentityFile /etc/borghelper/id_tunnel
    IdentitiesOnly yes
    RemoteForward 127.0.0.1:2201 127.0.0.1:22
    ExitOnForwardFailure yes
    ServerAliveInterval 30
    ServerAliveCountMax 4
    BatchMode yes
    StrictHostKeyChecking yes
    UserKnownHostsFile /etc/borghelper/known_hosts
```

```ini
# /etc/systemd/system/borghelper-tunnel.service   (systemctl daemon-reload ; systemctl start borghelper-tunnel.service)
[Unit]
Description=Tunnel inverse vers bksrv (sauvegarde borgHelper)
Wants=network-online.target
After=network-online.target

[Service]
ExecStart=/usr/bin/ssh -NT -F /etc/borghelper/ssh_config bksrv-tunnel
Restart=always
RestartSec=30

[Install]
WantedBy=multi-user.target
```

Un tunnel mort sans fermeture TCP (veille, changement d'IP) garde le port 2201 sur S un peu plus de 2 min : le nouveau tunnel échoue
puis repart tout seul (`Restart=always`) ; un Bkp lancé par S entre-temps finit `[ABSENT]` après 30 s.

**Variante : rendez-vous sur un bastion B** (S ne joint pas C, mais joint B). Quatre changements :

1. Sur B : le bloc sshd `bhtunnel` ci-dessus (avec `ClientAlive*`, `GatewayPorts no`) et un compte `bhjump` ; `sshd -t && systemctl reload ssh` :

   ```
   Match User bhjump
       AllowTcpForwarding local
       AllowAgentForwarding no
       X11Forwarding no
       PermitTTY no
       ForceCommand /usr/sbin/nologin
   ```

   `/home/bhjump/.ssh/authorized_keys` : `restrict,port-forwarding,permitopen="127.0.0.1:2201" ssh-ed25519 AAAA… bksrv-jump` (`id_bh_jump.pub` de S).
2. Sur C, le tunnel aboutit sur B : `HostName bastion.example.org` dans `/etc/borghelper/ssh_config`, et la clé d'hôte de B dans
   `/etc/borghelper/known_hosts` (`bastion.example.org ssh-ed25519 AAAA…`, empreinte comparée comme pour S). Un bastion par client.
3. Sur S, `/root/.ssh/config` — le `Host bastion…` est indispensable (le ssh du saut ne reçoit ni `BatchMode`, ni la clé de la
   ligne de commande) :

   ```
   Host bastion.example.org
       User bhjump
       IdentityFile /root/.ssh/id_bh_jump
       IdentitiesOnly yes
       HostKeyAlias bastion.example.org
       UserKnownHostsFile /root/.ssh/known_hosts_bastion
       StrictHostKeyChecking yes
       BatchMode yes
       ConnectTimeout 10

   Host portable1-pull
       HostName 127.0.0.1
       Port 2201
       ProxyJump bastion.example.org
       HostKeyAlias portable1
       UserKnownHostsFile /root/.ssh/known_hosts_clients
       IdentitiesOnly yes
       ExitOnForwardFailure yes
   ```

4. `/root/.ssh/known_hosts_bastion` : `bastion.example.org ssh-ed25519 AAAA…` (relevé sur B, empreinte comparée).

**Plusieurs clients** : une ligne par client, avec son port (2201, 2202…) et son nick, dans CHACUN de ces fichiers :
`authorized_keys` de `bhtrigger` ou `bhtunnel` (`permitlisten`), sudoers (option A), `/root/.ssh/config` de S (un `Host <client>-pull`,
son `Port`, son `HostKeyAlias`), `known_hosts_clients`, et un `[nick]` du rc. Une même clé jamais sur deux lignes.

#### 6. Premier test

1. Option B : `systemctl start borghelper-tunnel.service` sur C. Option A : sur C, `ssh -N -F /etc/borghelper/ssh_config bksrv-trigger`
   (avec `-N`, aucun Bkp ne part) ; l'arrêter (Ctrl-C) avant le point 3. Sur S : `ss -ltn 'sport = :2201'` liste `127.0.0.1:2201`.
2. Sur S :
   `ssh -T -o BatchMode=yes -o StrictHostKeyChecking=yes -i /root/.ssh/id_bh_pull <SER_LOGIN>@portable1-pull`
   doit répondre **`borg-pull-guard: refusé (commande vide)`, code 126** : tunnel, clé d'hôte (`known_hosts_clients` rempli — sinon
   `Host key verification failed`), `from=` et garde sont en place. Autre message : « Dépannage ».
3. Option B : `borgHelper -c Bkp -n portable1` sur S. Option A : `systemctl start borghelper-trigger.service` sur C (le service, pas
   le minuteur). Puis sur S `borgHelper -c Status -n portable1` (`BORG_REPO` et `BORG_RSH` tels que le borg du client les reçoit) et
   `borgHelper -c Report`.

#### 7. Activation

- Option B : `systemctl enable --now borghelper-tunnel.service` sur C ; le Bkp part du cron de S ou du bouton ▶ Backup. Un client
  absent donne `[ABSENT]` (code 1, ni échec ni notification de fin) ; `Bkp -n ALL` rend le pire des codes du lot.
- Option A : `systemctl enable --now borghelper-trigger.timer` sur C. **Ne pas mettre ce nick dans le cron de S** (`-n a,b` sans lui) :
  sans tunnel il finirait toujours `[ABSENT]`, code 1. Le bouton ▶ Backup de borgHelperWWW reste grisé hors d'un Bkp. Le garde
  refuse en silence la sonde de borgHelperWWW (commande `true`) : aucune ligne du garde dans `journalctl -t borg-pull-guard`.
- `MAX_AGE_BKP` reste l'alerte d'un client absent trop longtemps.

#### Comptes du pull sur le client

Trois façons de donner à `borg create` le droit de tout lire sur C : **1. `root`** (défaut, ci-dessus : le plus simple, le plus puissant,
un défaut du garde donne root sur C) ; **2. compte dédié `bhpull` + sudo** ; **3. compte dédié `bhpull` + capacités** (non vérifié).
Les modes 2 et 3 changent le compte, la clé du dépôt, le `Match` de C, le rc de S et `BORG_EXE` (un mot, chemin absolu, présent sur
S ET sur C : plusieurs mots cassent les lectures locales du serveur) : la liste complète, les scripts et le sudoers sont dans
[TECHNICAL.md](TECHNICAL.md#comptes-du-pull-sur-le-client-modes-1-2-et-3).

#### Dépannage

| Symptôme | Machine | Où regarder | Message attendu et cause |
|---|---|---|---|
| `[ABSENT] … Connection refused`, code 1 | S | `ss -ltn 'sport = :2201'` ; sur C `journalctl -u borghelper-tunnel` | rien n'écoute 2201 : tunnel non monté (B) ou client hors ligne (A) |
| `[ABSENT] … Connection closed by UNKNOWN port 65535` (bastion) | S, B | `ss -ltn` sur B ; `journalctl -u borghelper-tunnel` sur C | tunnel absent sur le bastion |
| `[ABSENT] … timed out` (après 30 s) | S, C | idem | tunnel mort sans fermeture TCP : attendre ≈ 3 min (`ClientAlive*` ≈ 150 s, puis la reprise de l'unité : `RestartSec=30`) |
| `Error: remote port forwarding failed for listen port 2201` (255) | C | `journalctl -u borghelper-trigger` ou `-tunnel` | port déjà tenu (tunnel précédent non libéré, autre client, 2e déclenchement pendant un Bkp) ou `permitlisten` différent |
| `Error: remote port forwarding failed for listen port 8022`, Bkp en échec | S (sortie du Bkp) | `authorized_keys` de la clé du pull sur C | `permitlisten="8022"` absent ou autre, `port-forwarding` manquant, 8022 déjà pris sur C |
| `REMOTE HOST IDENTIFICATION HAS CHANGED`, `Host key verification failed.` | S | `known_hosts_clients` | clé d'hôte de C changée, ou autre processus sur 2201 |
| `borg-pull-guard: refusé (commande (…))`, code 126 | C | `journalctl -t borg-pull-guard` | `BORG_CMD` du garde ≠ `BORG_EXE` du rc |
| `borg-pull-guard: refusé (…)` autre | C | idem, sortie du Bkp sur S | option, variable ou forme hors des listes : `EXCLUDE`/`BORG_RSH` du rc, borgHelper mis à jour : TECHNICAL.md |
| `Permission denied (publickey)` | C | journal de sshd : « not from a permitted host » = `from=` | clé ou source refusée |
| `NoPassphraseFailure` / « Enter passphrase for key » | C | `sshd_config` : `AcceptEnv` | `AcceptEnv BORG_PASSPHRASE …` absent (ou `SSH_ENV = commande`) |
| option A : le déclencheur ne lance rien | S | `/home/bhtrigger/trigger.log`, sudoers, shell de `bhtrigger` | compte en `nologin`, sudoers absent ou autre ligne |
| `[WARN] indexation post-backup échouée … No such file` ; `Index` : `FileNotFoundError` | S | `BORG_EXE` du rc | `BORG_EXE` de plusieurs mots |
| Bkp en échec, `Status` sans ligne « Bkp tiré, borg du client » | S | rc, `[DEFAULT]` compris | `BORG_RSH` ou `SSH_REPO` posé : construction désactivée |
| Bkp en échec, accès refusé au dépôt | S | propriétaire de `/srv/borg/portable1` | voir étape 2 (déduit) |
| refus du garde à intervalle régulier | C | `journalctl -t borg-pull-guard` | pas la sonde de borgHelperWWW (refusée en silence) : un autre appelant |

Limites du garde, points non vérifiés et preuves : [TECHNICAL.md](TECHNICAL.md#bkp-tiré--garde-de-la-clé-du-pull-et-mesures-story-120).

### Dépôts borg externes (1.0.142)

Un dépôt dont les archives sont créées **hors borgHelper** (autre outil, `borg create` à la main) se déclare avec
`EXTERNAL = true`. borgHelper le construit et le suit depuis le dépôt seul, par `Index` (et sa ligne cron par
tranches) ; il est listé, exploré, cherché, comparé, tracé en graphique et surveillé (`MAX_AGE_BKP`, notification
« dépassé », alerte Sentry `overdue`) comme les autres. borgHelper n'y crée jamais d'archive.

```ini
[autre-outil]
EXTERNAL         = true
# BORG_REPO : local ou ssh://, même accès borg qu'aujourd'hui
BORG_REPO        = user@repo01:/mnt/borg/autre-outil
BORG_PASSPHRASE  = motdepasse-du-repo
# GLOB_ARCH facultatif : absent = toutes les archives du dépôt
# GLOB_ARCH      = srv-*
# EXTERNAL_OPS : défaut read,restore ; parmi read, restore, prune, delete — bkp jamais permis
# EXTERNAL_OPS   = read,restore
# KEEP_* : exigé seulement si prune figure dans EXTERNAL_OPS
# KEEP_DAILY     = 7
MAX_AGE_BKP      = 25
```

- Aucune clé de Bkp n'est exigée (`SER_NAME`, `SER_LOGIN`, `BORG_ARCHNAME`, `BORG_ROOTBKP`, `EXCLUDE*`, `SSH_*`,
  `MOUNTPOINT`). Sans `MOUNTPOINT`, `Mount`/`UMount` répondent par un message (code 3), `Stats` l'indique.
- `EXTERNAL`, `EXTERNAL_OPS` et `GLOB_ARCH` se mettent dans la section du dépôt, jamais dans `[DEFAULT]` (ils
  s'appliqueraient à tous les nicks). `EXTERNAL` n'accepte que true/yes/on/1 ou false/no/off/0 (sinon code 2).
- **Opérations permises** : lecture (listes, exploration, recherche, rapports, `Index`, `Mount`, `Key`, maintenance
  des bases) toujours ; `Restore` par défaut ; `Prune` et `DelBkp` seulement si `EXTERNAL_OPS` les liste ; `Bkp`,
  `Init` et `Login` jamais. Une opération refusée sort avec le **code 4**, sans lancer borg. Avec `-n ALL`, les nicks
  où elle est refusée sont écartés (une ligne d'information), les autres continuent — un cron `Bkp -n ALL` sauvegarde
  les nicks internes un par un (depuis 1.0.167 ; voir [`Bkp`](#bkp)). Une liste explicite (`-n int,ext`) contenant un nick refusé sort avec le code 4 avant tout
  traitement, nick permis compris. `Restore -L` (liste des droits) est une lecture.
- `Prune -n ALL` ne s'arrête pas au premier nick refusé par sa configuration (`GLOB_ARCH` ou `KEEP_*` absent) :
  message, puis nick suivant.
- Mesures prises au Bkp (C/E, taille dédupliquée à la création) : absentes pour un dépôt externe (`null`, trous dans
  les graphiques) ; la taille du dépôt dans le temps vient des points relevés par `Index`.
- `Prune` d'un nick **interne** sans `GLOB_ARCH` est refusé (il porterait sur toutes les archives du dépôt, celles
  des autres hôtes comprises) ; sur un nick externe, il porte volontairement sur tout le dépôt.
- `demo.borghelperrc` contient une section `demo-externe` (commandes de remplissage en commentaire).

### Conversion depuis borgmatic (`borgmatic2borghelper`)

Script à part (`borgmatic2borghelper`, sa propre version, PyYAML requis — paquet `python3-yaml`) : lit une ou plusieurs
configurations borgmatic (format 1.7 à sections `location:`/`storage:`/`retention:`/…, ou 1.8+ à plat) et produit les
sections `.borghelperrc` correspondantes. **N'écrit jamais dans un rc existant.**

```bash
borgmatic2borghelper /etc/borgmatic/config.yaml                 # aperçu : sections rc sur stdout
borgmatic2borghelper -o ~/nouveau.borghelperrc /etc/borgmatic.d/*.yaml   # rc NEUF, 0600 ; refus si le fichier existe
borgmatic2borghelper -e -p bm- /etc/borgmatic/config.yaml       # nicks externes (EXTERNAL = true), préfixés « bm- »
borgmatic2borghelper --selftest                                 # auto-test (dossier temporaire)
```

- Un nick par dépôt (`repositories`, chaînes ou objets) : son `label`, sinon le nom du fichier sans `.yaml` ; dépôts
  suivants sans label ou nom déjà pris : `-2`, `-3`… ; `-p` préfixe les noms.
- Par défaut, nick **interne** (sauvegardé par borgHelper) : `BORG_REPO`, `BORG_PASSPHRASE` (`encryption_passphrase`),
  `BORG_RSH` (`ssh_command`), `BORG_REMOTE_PATH`, `BORG_EXE` (`local_path`), `BORG_ROOTBKP` (`source_directories`,
  guillemets si besoin), `EXCLUDE` (`exclude_patterns`, `exclude_from`, `patterns`, `patterns_from`,
  `exclude_if_present`, `exclude_caches`, `keep_exclude_tags`, `exclude_nodump`, `one_file_system`), `KEEP_HOURLY` à
  `KEEP_YEARLY`, `SER_NAME` (cette machine), `SER_LOGIN` (utilisateur courant).
- Noms d'archives : le début d'`archive_name_format` jusqu'à `{now…}` donne `BORG_ARCHNAME = ::<début>` (défaut
  borgmatic `{hostname}-{now…}` -> `::{hostname}`) et `GLOB_ARCH` (marqueurs `{hostname}` — nom court, comme borg —,
  `{fqdn}`, `{user}` résolus **sur la machine qui lance la conversion**) : les archives de borgmatic et celles de
  borgHelper restent dans le même motif. `match_archives` (`sh:` ou sans préfixe) ou `prefix` priment pour `GLOB_ARCH`.
  Les deux formats de nom se trient différemment (`…T12:00:00.123` / `…T1230…`) : à la transition, un snapshot complet
  peut être refait une fois.
- `-e` : nick **externe** (`EXTERNAL = true`, borgmatic continue de sauvegarder ; ni `BORG_ROOTBKP`, ni `EXCLUDE`).
- Tout ce qui n'a pas d'équivalent est nommé sur stderr (`[NON CONVERTI]`, avec sa section d'origine en 1.7) :
  `encryption_passcommand` (borgHelper lit `BORG_PASSPHRASE` seule), passphrase en `${VARIABLE}`, `checks`, hooks et
  commandes, `keep_within`/`keep_minutely`…, motif ou exclusion contenant un espace (`EXCLUDE` est découpé sur les
  espaces), valeur contenant `${VARIABLE}`, `{credential …}` ou commençant par `~` (développés par borgmatic, pas par
  borgHelper), valeur non textuelle (YAML : `on`, `yes`, `no`, `12:30` sont lus comme booléens ou nombres par PyYAML, pas
  par borgmatic — mettre entre guillemets), clés d'un dépôt autres que `path`/`label`, motif dans `source_directories`,
  aucune exclusion (`EXCLUDE` exigé par Bkp). Racines imbriquées : la plus haute seule (comme borgmatic). `constants:`
  est appliqué ; `!include` et dépôt contenant `${…}` refusés (code 2).
- `%` doublé dans les valeurs (le rc est lu avec interpolation). Relire le résultat avant usage : les passphrases y sont
  en clair.

### Sentry

DSN lu dans `BORGHELPERC_SENTRY_DSN`, sinon dans le fichier désigné par `BORGHELPERC_SENTRY_FILE`, sinon dans
`/usr/local/etc/borghelper-sentry` (première ligne) ; absent ou vide = Sentry désactivé (le module n'est même pas importé,
1.0.182). DSN configuré mais module `sentry_sdk` absent de l'interpréteur : jamais de plantage — `[WARN] Sentry désactivé :
module sentry_sdk absent (DSN configuré) — erreurs et alertes non envoyées` une fois sur stderr, la commande continue
normalement (1.0.182) ; de même pour un DSN invalide (`… initialisation impossible (BadDsn) …`), une installation cassée
(`… import de sentry_sdk impossible (dépendance urllib3 absente) …`) ou un fichier DSN non UTF-8 (`… fichier DSN illisible …`).
Lancée par borgHelperWWW (reconnue à `BORGHELPERC_NO_CLEANUP_NOTICE=1` ou `BORGHELPER_VIA=http`), la CLI se tait : le serveur le
dit une fois dans son propre journal, à sa première alerte. Depuis 1.0.132, Sentry ne reçoit que :

- les **erreurs logicielles** (exception non prévue, bug) — plus aucune trace de performance (auparavant une par
  invocation, donc une par clic de l'interface web) ; les erreurs de données ou de configuration (passphrase fausse,
  base altérée…) affichent un message et ne partent pas ; fichier de conf illisible (1.0.212) : un message masqué
  `rc illisible, ligne N : nature` (voir « Codes de sortie de l'aide et des arguments »). Filet (1.0.212) : dans tout texte
  envoyé, une ligne de fichier ou une valeur recopiée par `configparser` (`[line 3]: …`, `line: 1` puis la ligne, `found: …`,
  `variable reference …`, `interpolation key …`, `Raw value: …`) est masquée jusqu'à la fin de la ligne (`'[redacted]'` — sentry_sdk
  tronque les longs textes avant le filtre : jamais un guillemet fermant attendu) ; la ligne de commande jointe par sentry_sdk
  (`sys.argv`, CLI et borgHelperWWW) ne garde que les noms d'options : toute valeur (passphrase de `-P` ou de Login `-p`, clé
  d'API `-K`/`--api-key`, chemin de `-C`, nom de commande) devient `[redacted]`, même une valeur qui commence par `-` ;
- les **alertes opérationnelles** demandées par `SENTRY_ALERTS` (par serveur ou dans `[DEFAULT]`) : `bkp_error` —
  sauvegarde en échec, envoyée par borgHelper à la fin du `Bkp`, ou sauvegarde dont le processus a disparu (ou n'est pas prouvé vivant, voir `BKP_STATUS_TIMEOUT`) constatée par borgHelperWWW au-delà du délai (jamais un Bkp prouvé vivant) ;
  `overdue` — dernière sauvegarde plus vieille que `MAX_AGE_BKP`, constatée par le watcher de borgHelperWWW (qui doit
  donc tourner), une alerte au franchissement puis un rappel à chaque période supplémentaire, indépendamment des
  notifications push ; `storage` (1.0.209) — stockage presque plein, envoyée par borgHelper à la fin du `Bkp` qui franchit le
  seuil, une fois par franchissement et par stockage (étiquette `nick` = identité du stockage, empreinte de son nom — jamais
  son nom, qui peut être un chemin ; le nom est dans le message) ; `long` (1.0.228 + borgHelperWWW 1.39.0, story 122) — Bkp vivant en cours depuis plus de
  4 x `BKP_STATUS_TIMEOUT`, par le watcher de borgHelperWWW, une fois par Bkp, niveau `warning` (ni un échec ni un retard), indépendamment du push. Événements de
  niveau `error` (`warning` pour `long`), étiquetés `alert`/`nick`, regroupés par (type, serveur). `all` = tous. `prune_error`
  (1.0.232, story 125b) — Prune en échec ou refusé (envoyé par borgHelper à la fin du `Prune`, CLI, cron ou `POST /prune`) ou interrompu
  (tué avant sa fin : délai de `POST /prune`, kill ; constaté par le watcher de borgHelperWWW seulement — sans WWW, aucune alerte), une
  alerte par Prune.

Chemins et passphrase sont masqués dans tout ce qui part (voir TECHNICAL.md, AD-15).

---

## Utilisation

```
borgHelper -c <commande> [options]
borgHelper -h               # aide globale : commandes regroupées par type d'action
borgHelper -H <commande>    # fiche d'une commande : syntaxe, options, description, exemples
borgHelper -v               # version
```

Aide (1.0.206) — `-h` liste les 38 commandes (1.0.208 : + Storage ; 1.0.234 : + Depot), une ligne chacune, en sept groupes : **SAUVEGARDE** (Init, Bkp, Prune ⚡,
DelBkp ⚡, Key, BkpReconcile), **CONSULTATION ET RESTAURATION** (Stats, LstBkp, LstBkpFls, DiffBkp, Mount, UMount, Restore),
**INDEX ET RECHERCHE** (Index, Search, FileHist, TreeHist, TreeFind, DuIdx, IdxTop, DiffTop), **RAPPORTS ET ÉTAT** (Report,
Status, RepoHistory, ArchiveHistory, Storage, Depot), **BASES LOCALES** (CacheInfo, CacheClean, IdxPurge ⚡, BorgCleanup, DbStatus, DbEncrypt,
DbDecrypt, DbRekey), **CONNEXION** (Login), **DIAGNOSTIC** (CodecSelfTest, PerfBench) ; ⚡ = la commande supprime des
données. `-H <commande>` affiche sa fiche : syntaxe, options (une par ligne), description, 2 à 4 exemples commentés. Nom
insensible à la casse ; les anciens noms `ListBkp`, `ListBkpFiles`, `listbkpfls` sont acceptés. `-h` et une fiche
s'affichent sur stdout (`borgHelper -H Index | less`) ; les erreurs, et l'aide globale montrée faute de `-c`, sur stderr.

Erreur d'arguments (option manquante, refusée par la commande, valeur invalide — `-N`/`-p` non entiers, DiffBkp `-b` à
plus de deux archives, motif de CodecSelfTest… —, argument en trop), toujours vérifiée avant toute écriture (Login ne
touche plus au fichier de conf : `-p`, `-r`, noms `-n`/`-s` — ni `ALL`, ni liste — et fichier `-k` vérifiés avant ; aucun
dossier de cache créé ; DelBkp `-b` vide ou blanc refusé, aussi par la bibliothèque) :

```
[ERREUR] Restore : -f <chemin> obligatoire  [borgHelper v1.0.206]
  syntaxe : borgHelper -c Restore [-n nick] [-b archive|last] -f chemin (-w dest | -W dest | -L)
  détail : borgHelper -H Restore
```

Codes de sortie de l'aide et des arguments : `-h`, `-H <commande connue>` -> 0 ; `-H` inconnu (`[ERREUR] pas de fiche pour
<nom>` + liste des fiches), erreur d'arguments, `-c` inconnu (`[ERREUR] commande inconnue : <nom>`, renvoi vers `-h`) ou
absent (aide globale) -> 2. Avant 1.0.206, toute aide et toute erreur d'arguments sortaient en 1 (getopt invalide et
argument parasite compris). CodecSelfTest et PerfBench refusent aussi les options qui ne sont pas les leurs.

Nick inconnu du rc (1.0.227, story 97) : **une seule règle pour toutes les commandes** qui acceptent `-n` — le nick de `-n` (ou, sans
`-n`, le nom de la machine) est comparé aux nicks du fichier de conf avant toute commande, tout dossier de cache et toute écriture :
inconnu -> une ligne par nick inconnu sur stderr, **code 2** (la commande n'a rien fait), stdout vide (même avec `-j`) :

```
[ERREUR] nzz : nick inconnu du rc (nicks : n1, n2)  [borgHelper v1.0.227]
```

Liste `-n n1,nzz` : refus entier, `n1` n'est pas traité (faute de frappe = rien lancé). Un nick est « connu » s'il est une section du
fichier de conf — ni `DEFAULT`, ni une section `_…` (réservées), ni `ALL` ; une section à clé `ALL` (écartée de `-n ALL`) reste un nick par son nom
pour la CLI (en bibliothèque, `Storage` et `BkpReconcile` la disent encore « inconnue du rc », code 1 : comportement d'avant, inchangé). Un nom de
section à virgule (`[web,old]`) est UN nom, jamais deux. `-n ALL` n'est jamais concerné (nicks lus dans le fichier), mais `ALL` ne se
combine avec aucun autre élément (`-n n1,ALL`, `-n ALL,` : erreur d'arguments, code 2, « -n : ALL ne se combine avec aucun autre élément ») ;
`Stats` et `Storage` sans `-n` traitent tous les nicks, sans refus. Fichier de conf sans aucun nick : `(nicks : aucun)` ; fichier de
conf absent ou qui n'est pas un fichier ordinaire (tube, `-C <(…)`) : traité comme avant, sans refus (chaque commande le dit). Exceptions : `Login` (`-n` nomme le nick qu'il crée) et `CacheClean` (qui supprime
les entrées de cache d'un nick retiré du fichier de conf) ; `BorgCleanup` n'a pas `-n`. Une erreur d'arguments (option refusée, `-f`
manquant, `-j` avec plusieurs nicks) passe avant. **`-n ''` et éléments vides** (`-n n1,`, `-n ,n1`) : refusés (`[ERREUR] '' : nick inconnu du rc …`),
sauf pour `Storage` et `BkpReconcile`, qui ignorent les éléments vides À CÔTÉ d'un nom (`-n n1,,n2`) et nettoient « a, b » — mais une valeur
réduite à rien (`-n ''`, `-n ','`, `-n ' '`) y est refusée aussi (avant : `Storage` « Aucun dépôt. » en code 0, `BkpReconcile -n ''` traitait tous
les nicks ; revue 3) ; avant, `-n ''` valait « tous les nicks » pour
`Status`, `CacheInfo`, `DbStatus`, `DbEncrypt`, `DbDecrypt` et `DbRekey`, et `Status` ignorait une virgule finale (choix de l'utilisateur : refus, comme
toute faute de frappe). Un nom vide, blanc, à espace de bord (`' n1'`, `'n1 '`) ou à caractère non imprimable (saut de ligne) est affiché entre
apostrophes (`repr`) : l'espace fautif se voit et le nom ne forge jamais une ligne. Avec un fichier de conf en droits larges, le `[WARN] … accessible au
groupe/autres` (une fois par processus) précède la ligne `[ERREUR]`. Avant 1.0.227, cinq comportements selon la commande : « Ce serveur est inconnu »
(code 3 : Bkp, Index, Prune — après « Prunning nzz... » —, DiffBkp, Key, Report, Init, Mount, UMount, DelBkp, Restore), comme un nick sans
base (code 0 : Status, Search, FileHist, TreeHist, TreeFind, DuIdx, IdxTop, DiffTop, RepoHistory, ArchiveHistory, DbStatus, DbEncrypt,
DbDecrypt, CacheInfo, IdxPurge), « Aucune archive indexée en base » (code 1 : LstBkp, LstBkpFls), « diff.db absent » (code 1 : DbRekey), « pas trouvé dans <rc> » (Stats)
ou « nick inconnu du rc » (code 1 : Storage, BkpReconcile) ; `Index -n nzz` écrivait en plus `<cache>/<rc>-nzz-index-last.json` pour un
nick qui n'existe pas, et une faute de frappe dans un cron (`Status`, `Search`) sortait en code 0. Un nick retiré du fichier de conf ne
se consulte donc plus (`Status`, `LstBkp`… sur ses bases restées dans le cache) : le remettre dans le fichier de conf, ou `BorgCleanup`
pour retirer ses restes (choix de l'utilisateur). borgHelperWWW (1.38.0) : le code 2 donne `400` avec `exitcode` 2 et la ligne dans `stderr` — les
routes de lecture qui répondaient `200` (code 0) pour un nick inconnu répondent maintenant `400` (accepté par l'utilisateur) ; **la liste
`(nicks : …)` n'est jamais relayée** (jamais les nicks d'un autre groupe) : WWW pose `BORGHELPERC_NO_NICK_LIST=1` sur chaque borgHelper qu'il lance
(la CLI écrit alors `[ERREUR] nzz : nick inconnu du rc` sans liste ; comme `BORGHELPERC_NO_CLEANUP_NOTICE`), et retire la liste du stderr relayé
en seconde barrière (lignes `[ERREUR] … nick inconnu du rc` seulement, jamais le stdout) — la CLI en terminal la garde ; WWW ne passe à la CLI que les noms qu'elle a contrôlés : un nom vide, à espace de bord (`nick=%20n1`, `nick=n1,`), `DEFAULT` ou section `_…`
est un nick inconnu (`403` avec groupes, `404 Nick inconnu` sans, avant tout lancement — `/index` et `/bkp` compris : plus de « lancé » suivi d'un refus
muet de l'enfant détaché ; téléchargements compris : `nick=DEFAULT` ne contourne pas `EXTERNAL_OPS`) ; `CacheClean` exempté de la règle de la CLI (`/cacheclean` :
un nom mal formé donne `404` avant la CLI ; `nick=` vide aussi en mode `-C` sans groupes — avec groupes, il est d'abord contrôlé comme `ALL`
(`403` possible) ; avant, la CLI était lancée sans `-n`, donc sur le nom de la machine) ; un nick
retiré du rc n'est jamais resservi depuis le cache de réponses de WWW (la CLI est relancée et refuse : `400`). Les sections de rc que l'API ne peut
pas adresser (`[ web ]` : espace de bord ; `[a,b]` : virgule ; `[ALL]`) ne sont jamais mises dans une liste explicite de WWW (`ALL` en mode dossier,
`/storage`, `/access`, recalcul de la page de garde, watcher) : écartées avec un `[WARN]` au journal (jamais nettoyées : la CLI refuserait toute la
liste) ; la page de garde les montre en carte « ⚠ nom de section inutilisable » (jamais lancées). En mode `-C`, `nick=ALL` (ou la valeur par défaut
`ALL` d'une route) passe `-n ALL` à la CLI, qui, elle, traite `[ web ]` : avec des groupes, ses droits sont contrôlés comme ceux des autres
sections (`403` sans droit, rien lancé), son périmètre compte, et elle est suivie par les empreintes du cache, `/cacheinfo` et `/cacheclean` ;
`/stats` sans `nick` applique les droits réels de chaque section affichée. Un refus sur un nom tiré du rc (`nick=ALL`, `ALL` par défaut,
`nick=` vide, sections de `/stats` sans `nick`) répond `403 Groupe insuffisant pour au moins une section du rc — …`, sans nommer la section
(décision de l'utilisateur, revue 4) ; un nick demandé explicitement reste nommé. Une section à virgule (`[a,b]`) : la CLI découpe `-n ALL`
aux virgules (`a` et `b`, qui ne sont pas des sections) ; avec des groupes, `nick=ALL` (et `ALL` par défaut) répond donc `403` à tout le monde,
admin compris, comme avant 1.38.0 — renommer la section ; `/stats` sans `nick` la lit entière. Le contrôle lit le rc tel que WWW le voit :
une section AJOUTÉE entre ce contrôle et la lecture de l'enfant (fenêtre : jusqu'à 5 s par le mémo du rc, sinon le temps de démarrage de
l'enfant) serait traitée par `-n ALL` sans contrôle de ses droits (section neuve : ni archive ni base). Le filtre `nick=` de `/frontpage`
rogne les espaces : la carte d'une section `[ web ]` n'apparaît que dans la page entière. Une
section retirée du rc entre la lecture de WWW et celle de l'enfant fait refuser la liste entière (course acceptée) : la fenêtre va jusqu'à 5 s
quand le `stat` du rc ne change pas (mémo du rc, 1.0.224 : rc sur un système de fichiers réseau dont le client garde les attributs), quelques
millisecondes sinon.

Fichier de conf illisible (1.0.212) : lu une fois avant toute commande (après les arguments ; CodecSelfTest et PerfBench, qui
ne le lisent pas, exceptés) — ligne sans `=`, clé avant la première section, section en double, clé en double dans une section
(la CLI compare les clés sans tenir compte de la casse : `BORG_REPO` et `borg_repo` sont la même clé), encodage invalide, BOM,
fichier sans droit de lecture, dossier, dossier parent non traversable : une seule ligne, code 2 (la commande n'a rien fait) :

```
[ERREUR] ~/.borghelperrc illisible, ligne 3 : « clé = valeur » attendu  [borgHelper v1.0.212]
[ERREUR] /etc/borg/rc illisible : permission refusée  [borgHelper v1.0.212]
```

Jamais le contenu de la ligne fautive (une ligne `BORG_PASSPHRASE secret` sans `=` en est une), ni la valeur, ni une clé, ni un
nom de section. Natures : `« clé = valeur » attendu`, `« [section] » attendu avant la première clé`, `section en double`, `clé en
double dans sa section`, `ligne indentée après une clé sans valeur` (Python 3.13+), `BOM UTF-8 en tête du fichier (l'enregistrer
sans BOM)`, `encodage invalide (<encodage> attendu)` (encodage de lecture de configparser, celui de la locale : `utf-8` en
général), `permission refusée`, `est un dossier`, `opération non permise`, `erreur d'entrée-sortie` ; autre cas : le message du
système ou le nom de l'erreur. Un fichier rendu illisible pendant une longue commande (Bkp, Index, `-n ALL`) par une erreur de
syntaxe arrête la commande avec la même ligne ; s'il devient indécodable et que l'erreur remonte à la CLI, de même (le rc est
relu pour le vérifier ; une boucle de Bkp la dit comme une autre erreur du nick) ; s'il perd ses droits
de lecture, configparser le lit vide (les lectures suivantes disent « Ce serveur est inconnu ») ; une erreur de syntaxe rencontrée
à l'ouverture d'une base chiffrée vaut « passphrase absente » (limites connues).

Valeur à `%` mal formée (`BORG_PASSPHRASE=ab%cd`, `%(x)s`, `%(` ouvert ; référence circulaire `%(BORG_PASSPHRASE)s`) : elle ne se voit
qu'à la lecture de cette valeur et ne concerne qu'**un** nick (décision de l'utilisateur du 2026-10-22) — `[ERREUR] n2 : rc illisible
: « % » à doubler dans BORG_PASSPHRASE` (ou `référence %(…)s circulaire dans BORG_PASSPHRASE`), les autres nicks sont traités
(Bkp, Index, Prune, Report et Report -o — ligne du nick « ⚠ rc illisible : … » —, DbEncrypt, DbDecrypt, DbRekey, DbStatus, Key,
CacheClean, IdxPurge, Status — `Erreur :` du nick, `error` en `-j` —, lecteurs multi-nicks), code de la commande = le pire (2 pour
ces commandes ; 1 pour Status et les lecteurs, comme leurs autres erreurs par nick, même si tous leurs nicks échouent). Jamais la valeur ni le fragment que configparser cite (`found: '%cd'`, `Raw value: '…'`). Sentry (DSN configuré) :
**un** message par exécution, `rc illisible, ligne 3 : « clé = valeur » attendu` ou `rc illisible, « % » à doubler dans
BORG_PASSPHRASE` (niveau error, empreinte `borghelper-rc-illisible`), jamais le chemin ni le contenu d'une ligne — un Bkp de cron
arrêté par un rc illisible ne passe pas inaperçu. Lancée par borgHelperWWW, la CLI n'en envoie pas (sinon un par requête) :
borgHelperWWW écrit la ligne une fois dans son journal (`[WARN] borgHelper lancé : [ERREUR] …`). Avant : trace Python, code 1, dont la dernière ligne recopiait la ligne brute du rc ou la valeur
(sur stderr, donc dans les journaux cron, et vers Sentry) ; un rc sans droit de lecture, un dossier ou un rc derrière un dossier
non traversable était lu vide (« Ce serveur est inconnu », code 3 ; Status, DbStatus, Storage, IdxTop en code 0 ou 1 sur un rc
vide). Un rc absent reste traité comme avant.

borgHelperWWW (1.34.1) sur un fichier de conf illisible : au démarrage (`-C`, `--conf`, valeur à `%` d'un réglage de
`borghelperwww.conf` ou de `[_borgHelperWWW]` comprise), même ligne `[ERREUR] <fichier> illisible…` et arrêt ; rc devenu illisible pendant que le serveur tourne : les routes qui lancent borgHelper relaient sa ligne `[ERREUR]`,
une action (`/bkp`, `/prune`, `/init`, `/restore`, `/delbkp`) répond `500` « `<nick> : configuration illisible (ligne N : nature)
— action refusée` », une lecture du rc dans le serveur répond `500` « Internal Server Error » (inchangé) avec une seule ligne au
journal (`[ERREUR] rc illisible pendant GET /api/lstbkp (<rc>) : ligne 5 : …`) ; le watcher et le mode dossier (maître ou rc listé
illisible) disent « ligne N : nature ». Jamais la ligne du rc dans une réponse ni au journal ; avant : texte de configparser ou
trace complète.

borgHelperWWW (inchangé) : quatre routes peuvent tomber dans une erreur d'arguments — `DELETE /delbkp` (`bid=last`, ou
`bid` vide : avant, `borg delete ::` visait le dépôt entier, arrêté par la seule question de borg), `/diffbkp` avec une
virgule dans un `bid` (`-b a,b,c` ; avant : trace Python, code 1), `/repohistory` et `/archivehistory` sur plusieurs nicks.
Elles répondent toujours 400 ; le corps porte désormais `exitcode` 2 et le nouveau message, et les deux routes d'historique
ne mettent plus cette erreur en cache.

Options communes :

| Option | Description |
|--------|-------------|
| `-n <nickname>` | Dépôt cible (défaut : hostname) ; nick absent du fichier de conf, ou liste `a,b` qui en contient un : refus, code 2 (« Nick inconnu du rc », 1.0.227) |
| `-n ALL` | Tous les dépôts du fichier de conf |
| `-d` | Mode debug (cumulable : `-dd`) — trace sans secret (1.0.215) : `BORG_PASSPHRASE`, `BORG_NEW_PASSPHRASE`, `BORG_PASSCOMMAND` et `BORGHELPERC_RUNTIME_PASSPHRASE` affichées `***`, et leurs valeurs remplacées par `***` partout dans la trace ; une passphrase très courte masque aussi d'autres mots, et pas seulement dans la trace : sous `-d`, aussi dans le JSON de Report sur stdout, les messages de borg affichés et le message d'échec d'Index (`index-last.json`) ; restent visibles : les identifiants dans l'URL de `BORG_REPO` et les valeurs de `BORG_RSH` (ex. `sshpass -p …`) |
| `-C <fichier>` | Fichier de conf alternatif |
| `-P <passphrase>` | Complète/supplante `BORG_PASSPHRASE` du fichier de conf pour cet appel |

Variable d'environnement `BORGHELPERC_RUNTIME_PASSPHRASE` : valeur par défaut de `-P` — préférable sur une machine partagée car invisible dans `ps aux` (contrairement à `-P`, qui apparaît en clair dans la liste des processus).
La passphrase de `-P` ou de la variable est passée à borg telle quelle, `%` compris (1.0.194 ; avant, un `%` faisait planter la commande ou changeait la passphrase — ne plus doubler les `%`).

---

## Commandes

### `Stats`
Affiche l'état de montage de chaque dépôt enregistré.

```bash
borgHelper -c Stats
borgHelper -c Stats -n mon-serveur
```

---

### `Login`
Enregistre un dépôt dans `~/.borghelperrc`. Importe optionnellement une clef borg.

```bash
borgHelper -c Login -n mon-serveur -s mon-serveur.domaine.com \
           -p motdepasse -r user@repo:/mnt/borg/srv
borgHelper -c Login -n mon-serveur -p motdepasse -r /mnt/borg/local -k /root/borg.key
```

| Option | Description |
|--------|-------------|
| `-n` | Nickname (section INI) |
| `-s` | Nom du serveur (SER_NAME) |
| `-p` | Passphrase |
| `-r` | Chemin du dépôt |
| `-m` | Mountpoint (défaut : `/mnt/borg/<nick>`) |
| `-k` | Fichier de clef à importer |

---

### `Bkp`
Lance une sauvegarde selon la configuration du dépôt.  
Par défaut, indexe automatiquement la nouvelle archive dans le SQLite juste après la sauvegarde :
`borg diff` avec l'archive précédente (`diff_index`), puis snapshot incrémental (borgHelper ≥ 1.0.116 —
auparavant, les changements étaient déduits de `borg create --list`, qui prenait chaque répertoire pour
un fichier supprimé et ne voyait aucune suppression réelle, voir CHANGELOG).

```bash
borgHelper -c Bkp -n mon-serveur        # backup + indexation automatique
borgHelper -c Bkp -n mon-serveur -I     # backup seul, sans indexation
```

Nécessite : `EXCLUDE`, `SER_LOGIN`, `SER_NAME`.  
Code retour 0 si succès ou warnings, 2 si erreur borg, 1 si le client d'un Bkp tiré est absent (`[ABSENT]`, 1.0.217 — voir
[Bkp tiré : client absent](#bkp-tiré--client-absent-10217)).  
Client à IP flottante ou derrière NAT : [Bkp tiré : client à IP flottante, derrière NAT ou
bastion](#bkp-tiré--client-à-ip-flottante-derrière-nat-ou-bastion).

Plusieurs nicks (`-n ALL`, `-n a,b` ; 1.0.167) : un Bkp après l'autre, dans l'ordre du fichier de conf pour `-n ALL`,
dans l'ordre donné pour une liste (dépôts externes écartés) ; un nick en échec n'arrête pas les suivants ; Ctrl-C arrête tout. Code retour : le pire des
nicks (un client absent vaut 1 : `-n ALL` avec un client absent et des Bkp réussis rend 1, jamais 2). Sortie : l'objet JSON
de chaque nick, à la suite (même forme qu'un nick seul). Avant 1.0.167, plusieurs
nicks internes donnaient « Ce serveur est inconnu » (code 3) sans aucune sauvegarde.

**Chaîner des commandes (1.0.230, story 125a).** `-c A,B` lance plusieurs commandes l'une après l'autre, **nick par nick** (`Bkp a`, `Prune a`,
`Bkp b`, `Prune b`…) ; chaque commande prend et rend ses verrous comme si elle était seule (aucun verrou n'est tenu d'une commande à l'autre).

```bash
borgHelper -c Bkp,Prune -n mon-serveur            # sauvegarde puis élagage
borgHelper -c Bkp,Prune -n ALL                    # a : Bkp puis Prune ; b : Bkp puis Prune…
borgHelper -c Bkp,Prune --continuer -n ALL        # Prune lancé même si le Bkp a échoué
borgHelper -c Bkp,Prune,Stats -I -n mon-serveur   # -I va au Bkp seul (Prune et Stats ne l'acceptent pas)
```

- **Arrêt** : la commande suivante ne part que si la précédente sort en 0 (un Bkp en 1 — client absent — ou en 2 laisse le Prune « non lancé », dit) ;
  `--continuer` les lance toutes. Code de sortie : celui de la commande en échec ; avec `--continuer`, le pire. `-n ALL` / liste : l'échec d'un nick n'arrête
  que la chaîne de ce nick, le code final est le pire des nicks.
- **Sortie** : celle de chaque commande, à la suite (le JSON du Bkp, puis `Prunning a...` du Prune sur stdout) : stdout d'une chaîne, ou d'un Bkp dont `AFTER_BKP` est posée,
  n'est plus un objet JSON unique (`--sans-suite` ou `-c Bkp` sans suite : inchangé). `-I` va au Bkp seul : il ne retire pas un Index placé dans la chaîne, et `-c Bkp,Index`
  indexe deux fois (l'Index de fin du Bkp, puis celui de la chaîne ; avec `-I` : une fois).
- **Bilan** sur stderr, une ligne par nick : `Chaîne a : Bkp ok ; Prune non lancé (Bkp sorti en 2)`. Chaque commande garde sa sortie (JSON du Bkp, `Prunning a...`).
- **Validation complète AVANT le premier lancement** (aucun borg, aucune base ouverte en écriture ; code 2) : commandes connues ; refusées dans une chaîne :
  Login, Mount, Restore, DelBkp, IdxPurge, BorgCleanup, Key, Init, DbEncrypt, DbDecrypt, DbRekey, CodecSelfTest, PerfBench ; options (ci-dessous) ;
  options obligatoires de chaque commande ; nick inconnu du rc ; autorité PAR commande et par nick, jugée avant `BorgHelper()` (aucun dossier de cache ni base
  créés sur un refus ; dépôt externe : nick nommé -> code 4, sous `-n ALL` la chaîne de ce nick est écartée, dit) ; une commande n'apparaît qu'une fois
  (`-c Bkp,Bkp` refusé) ; `Storage` et `Stats` (sortie multi-nicks) refusés dans une chaîne à plusieurs nicks (`-n ALL` à plusieurs nicks, liste) — les lancer seuls ;
  `-j` d'IdxTop/DiffTop/RepoHistory/ArchiveHistory : un seul nick, par commande ; même règle pour une suite `AFTER_BKP` et pour une chaîne sans `-n` qui contient Stats ou
  Storage (ils viseraient alors tous les nicks) ; préconditions du rc de Prune (`GLOB_ARCH` sauf dépôt externe, une clé `KEEP_*`) vérifiées avant tout lancement, en chaîne
  et pour `AFTER_BKP` (sinon Prune échouerait en code 3 après le Bkp, à chaque passage) : nick nommé seul = refus avant lancement (code 2) ; sous `-n ALL` ou liste,
  seule la chaîne du nick fautif est écartée (dit), les autres tournent, code final >= 2. Sous `-n ALL` sans aucun nick au rc : le message et le code de la 1re commande seule.
- **Options** : chacune va aux commandes de la chaîne qui l'acceptent ; refusée si aucune ne l'accepte, ou si la lettre a deux sens dans la chaîne
  (`-b` : une archive — LstBkpFls —, une paire — DiffTop —, une ou deux — DiffBkp — ou un début de plage / de période — Index, Search, FileHist, TreeHist, DuIdx ; `-f` : motif — Search —,
  chemin exact — FileHist —, préfixe de dossier — TreeHist, TreeFind — ou filtre de résumé — DuIdx ; `-N` : Report / IdxTop, DiffTop ; deux sens différents dans la même chaîne = refus). Tranche d'Index (`-t`, `-T`, `-b`, `-B`, `--rebuild`) refusée dans une chaîne
  de plusieurs commandes (priorité basse du processus entier, irréversible). `--sans-suite` sans Bkp dans la chaîne : refusé ; `--sans-suite` dans une chaîne qui contient un Bkp, ou `--continuer` avec un Bkp seul sans `AFTER_BKP` :
  acceptés, sans effet (aucun refus de plus). Abréviations : `--continuer` et `--sans-suite` ne s'abrègent qu'au-delà de ce qui touche une option existante
  (`--co`, `--sans-s`) ; `--c` (= `--creux`), `--sa`, `--sans` (= `--sans-ecraser`) et `--s` (ambigu) sont inchangées.
- **`AFTER_BKP`** (clé du rc, section du nick ou `[DEFAULT]`) : `AFTER_BKP = Prune` (liste, ex. `Prune,Index`) — commandes enchaînées après un Bkp **seul**
  sorti en 0, mêmes règles que la chaîne (arrêt au premier échec, `--continuer`, bilan, options du Bkp réparties). Ignorée sous une chaîne explicite et sous
  **`--sans-suite`** ; valeur vide dans la section = annule celle de `[DEFAULT]`. Valeur invalide (commande inconnue ou refusée en chaîne, élément vide,
  caractère de contrôle, doublon, `Bkp` dans la liste, suite dont une option obligatoire manque, clé écrite `After_Bkp`) : `[ERREUR] <nick>: AFTER_BKP … — Bkp refusé,
  rien lancé`, code 2 (ce nick seul, les autres nicks d'une liste sont sauvegardés). **Sous `--sans-suite`** (donc tout Bkp de borgHelperWWW) `AFTER_BKP` n'est ni appliquée
  ni refusée : tout problème (valeur, « % » mal formé, option obligatoire manquante, Stats/Storage, précondition de Prune) = `[WARN]`, le Bkp part. Un nick sans suite garde, même si un autre nick en a une, le chemin et les messages d'un Bkp seul.
- **borgHelperWWW** passe `--sans-suite` à tout Bkp qu'il lance (1.40.0), seulement si le programme qu'il lance (`BORGHELPER_BIN`) est >= 1.0.230 (suffixe `rc1` toléré ; version illisible : journal une fois, option passée si `-H Bkp` la cite, sinon le Bkp est refusé, code 503) : la suite `AFTER_BKP` n'est jamais enchaînée depuis HTTP ; depuis 1.42.0 (story 125c) la case « puis Prune » de ▶ Backup (`POST /bkp?prune=true`) lance
  `-c Bkp,Prune` si l'appelant y a droit (voir `POST /bkp` ci-dessous), jamais une autre commande d'`AFTER_BKP`. Mélange de versions : un borgHelperWWW < 1.40.0 avec un borgHelper >= 1.0.230 appliquerait `AFTER_BKP` aux Bkp lancés par WWW (Prune invisible) ;
  un borgHelperWWW 1.40.0 avec un borgHelper < 1.0.230 n'ajoute pas l'option (inconnue des anciens : code 2) et se comporte comme avant.

> `-I` désactive toute écriture de changements/snapshot et l'appel automatique à `Index` — utile si l'indexation est gérée séparément (les statistiques de l'archive et la taille du dépôt restent enregistrées).

> **Priorité sur Index :** `Bkp` est prioritaire sur `Index` à tout moment — même si `Index` est en cours à n'importe quelle étape :
> - Si `Index` démarre alors que `Bkp` est déjà actif → annulation immédiate avant même le premier `borg diff`.
> - Si `Bkp` démarre pendant un `Index` → les `borg diff` actifs reçoivent SIGTERM, puis SIGKILL de ce qui reste de leur arbre de processus 5 s après, `Index` s'arrête complètement (borg info et indexsnap inclus).
> - Dans les deux cas, `Index` pose un flag de reprise (`index-pending.lock`) : `Bkp` le détecte en fin d'exécution et relance automatiquement `Index` complet.

**Sortie stdout (JSON)** — stdout ne contient que ce JSON, imprimé à la fin (après l'indexation ; ses
messages partent sur stderr). Si exit 0, le JSON borg est enrichi de deux clefs borgHelper, calculées à
partir du vrai `borg diff` de la paire (types de changement borg : `added`, `modified`, `removed`,
`added directory`, `removed directory`, `ctime`, `mode`...). Absentes si la paire n'est pas indexée
(première archive, `-I`, `NOIDX=1`, Index post-Bkp interrompu) :

**Fichiers modifiés pendant la sauvegarde / erreurs de lecture** (borgHelper ≥ 1.0.117) : `borg create`
tourne avec `--list --filter CE` — seuls deux statuts sont retenus, jamais utilisés comme un diff :
`C` (fichier modifié *pendant* sa lecture : copie possiblement incohérente — base de données, journal
actif…) et `E` (erreur de lecture : fichier non ou partiellement sauvegardé). Signalés par un `[WARN]`
récapitulatif sur stderr (100 chemins au plus, compteur exact), dans le JSON de sortie
(`borgHelper_backup_warnings`: `{changed_during_backup: {count, paths}, read_errors: {count, paths}}`),
et enregistrés par archive (`archive_stats`) : exposés par `ArchiveHistory -j` et visibles dans le
graphique « Fichiers modifiés par archive » de l'interface web. Actif aussi avec `-I`.

```json
{
  "archive": {
    "name": "mon-serveur-root-2026-06-05T020004",
    "start": "2026-06-05T02:00:04.000000",
    "duration": 42.3,
    "stats": { "nfiles": 183241, "original_size": 9871234560, "...": "..." }
  },
  "cache": { "...": "..." },
  "borgHelper_file_counts": {
    "added": 12,
    "modified": 3,
    "removed": 1
  }
}
```

`borgHelper_file_counts` compte **par nom** (une ligne de `borg diff` par nom) : avec des liens physiques, il peut différer
des comptes par inode de Report, IdxTop, DiffTop et ArchiveHistory (1.0.211), calculés à l'Index d'après le snapshot.

Depuis 1.0.226, l'Index de fin d'un Bkp réussi rattrape aussi les paires sans comptes par inode gardés (paires d'avant 1.0.211, valeurs périmées par la
rétention, snapshot purgé, `--rebuild`, valeurs que `IdxPurge` rend périmées) : après l'Index de fin (reprise `index-pending` comprise), sous le tour d'Index que le Bkp tient déjà et **avant** la fermeture de sa ligne `bkp_status` — la fin du Bkp
(statut, notification, page de garde) vient donc au plus ~15 s (+ la paire en cours, + une attente SQLite éventuelle) plus tard. Les plus récentes d'abord, la base seule (aucun borg) ;
arrêt avant chaque archive (la première comprise : « gardés pour 0 paire(s) ») si un Bkp/Restore/Prune/DelBkp d'un autre processus arrive ou si un Report est déjà en cours — un Report lancé
pendant la passe voit le Bkp en cours, lit la base seule et ne l'arrête pas. Le budget est vérifié après chaque archive : une au moins, sauf arrêt demandé avant la première. Reste-t-il un arriéré :
`<nick>: comptes par inode gardés pour N paire(s), M au prochain Bkp ou Index` sur stderr. Code de sortie, JSON et résultat inchangés ; ni `-I`, ni Bkp en échec, ni Index de fin occupé
ou en erreur ne rattrapent. Le Bkp ne répare pas (`repair`) : les liens d'une base chiffrée par DbEncrypt 1.0.209 demandent toujours un `Index -n <nick>` simple. L'arriéré diminue à chaque Bkp réussi jusqu'à zéro, sans `Index` lancé à part ; un Report ne recalcule alors plus ces paires à la volée.

En mode debug (`-d`), `borgHelper_files` s'ajoute avec la liste complète des fichiers touchés.

Depuis 1.0.209, la fin du Bkp mesure aussi la place libre du stockage du nick (df local, df par ssh, sinon capacité déclarée
`STORAGE_SIZE` ; budget de 10 s, ~11 s dans le pire cas, jamais un échec du Bkp) : `borgHelper_storage` (`storage`, `source`, `free`, `size`, `used`,
`pct`, `days_left`, `measured_at`, `approx`, `reason`, `quota`, `alert` — le dépôt dépasse son seuil —, `alert_sent`) — voir [Place libre et
alertes](#place-libre-et-alertes-10209).

---

### `Prune`
Supprime les anciennes archives selon les règles `KEEP_*`.  
**Opération destructive.**

```bash
borgHelper -c Prune -n mon-serveur
borgHelper -c Prune -n ALL
```

Requiert au moins une clef `KEEP_*` dans la conf. Chaînable après un Bkp : `-c Bkp,Prune` ou `AFTER_BKP = Prune` (voir [`Bkp`](#bkp)).  
**Résultat du dernier Prune** (1.0.232) : `Prune` écrit `CACHE_DIR/<conf>-<nick>-prune-last.json` (0600, jetable) : `state` (`running` au départ, y compris pour un refus ; puis
`ok`, `error`, `refused`, `interrupted`), `code`, `cmd`, `message` (≤ 500 caractères), `gain` (avant − après, ou `null` + `gain_unknown`), `last_ok`, `last_failure`, heures de début et de fin
(ISO avec décalage), `via` (`cli`, `http`) ; lu par `/access` (`prune_last`, `prune_running`), l'UI et le watcher de borgHelperWWW ; alerte Sentry `prune_error` pour un échec ou un refus.
Un nick absent du rc n'enregistre rien.  
Attend qu'un `Index` en cours se mette en pause (1.0.141), enchaîne automatiquement `borg compact`, invalide le cache SQLite, et retire des bases les archives disparues
(rapprochement, voir `Index`) — leurs lignes de graphique restent affichées pendant `STATS_RETENTION_MONTHS`.
Met aussi à jour le schéma de `cache.db`/`diff.db` si nécessaire avant toute opération (comme `Bkp`/`Index`)
— voir [Schéma de base de données](TECHNICAL.md#migrations-diffdb--table-de-correspondance-version--action) ; base existante
illisible : arrêt avant tout appel borg, comme avant. Depuis 1.0.200, un nick sans `diff.db` ni `cache.db` les garde absentes
(avant : créées vides avant le premier appel borg, même en échec) ; une base existante est traitée comme avant (sa
migration peut créer `history.db`) ; une base supprimée pendant le court instant entre le test et la mise à jour peut être
recréée. Le gain n'est enregistré dans `history.db` qu'après un `borg prune` et un `borg compact` réussis (code 0 ou 1) :
borg en échec -> aucune mesure d'après, aucune ligne `prune`, aucune base créée (avant : gain « prune » enregistré, et `history.db` créée, si `borg info`
répondait encore). Depuis 1.0.231, le `borg info` d'**avant** est lancé même si `borg prune` échoue ensuite (il précède `borg prune`) : sans effet écrit, au plus un `[WARN]`.  
**Gain du Prune** (1.0.231, story 101) : un `borg info --json` du dépôt est aussi lancé **avant** `borg prune` (sous le verrou de priorité, jamais en `--dry-run`) ;
son `unique_csize` est rangé sur la même ligne `repo_stats` `op='prune'` (colonne `before_unique_csize`) — gain = avant − après, propre au Prune
(avant : « mesure précédente du nick − mesure du Prune », négative sur un dépôt partagé par plusieurs nicks, pour un nick externe ou après un Bkp non mesuré).
Mesure d'avant en échec : `[WARN]` sur stderr, `before_unique_csize` NULL (gain inconnu), le Prune continue et son code est inchangé.
**Coût** : un `borg info --json` de plus par Prune réel — mesuré 0,88 s (médiane de 7 essais, dépôt local du bac, borg 1.2.6) pour un Prune complet de 3,9 s ; dépôt distant (ssh) : non mesuré (un aller-retour de plus). Limites : le verrou de priorité est par nick — un Bkp d'un autre nick du dépôt peut passer entre les deux mesures (avant < après : l'UI affiche une croix « gain inconnu (Bkp concurrent ?) », jamais une barre négative ; données brutes rangées telles que mesurées) ; le gain inclut ce que libère le `compact` de ce passage (segments laissés par un autre nick, p. ex. un Prune d'un autre nick sans compact) ; coût sur dépôt distant (ssh) et après désynchronisation du cache borg : non mesuré. Un Bkp concurrent d'un autre nick plus petit que ce que le Prune libère n'est pas détecté : le gain est alors sous-estimé, sans croix (seul avant < après est signalé). Un `borg info` qui sort en code 1 (avertissement) ajoute une ligne `[WARN]`, avant et/ou après le Prune.

---

### `Report`
Rapport sur l'état des sauvegardes — texte (prettytable) ou HTML.

```bash
borgHelper -c Report -n mon-serveur
borgHelper -c Report -n ALL
borgHelper -c Report -n ALL -l              # sortie HTML
borgHelper -c Report -n mon-serveur -N 5    # 5 dernières archives (surcharge DISPLAY_BKP)
borgHelper -c Report -n ALL -j             # sortie JSON
borgHelper -c Report -n ALL -o             # mode offline : même résumé que Report, toutes machines (même sans index), aucun appel borg
borgHelper -c Report -n ALL -o -j          # offline + JSON
borgHelper -c Report -n ALL -o -N 10       # offline + 10 dernières archives
borgHelper -c Report -n ALL --summary      # résumé seul (1.0.225) : le tableau de tête, sans listes de sauvegardes, hors ligne
borgHelper -c Report -n ALL --summary -j   # résumé seul en JSON : {borghelper_version, summary, raw}
```

**`--summary`** (1.0.225) : la ligne de résumé de chaque nick — celle de la dernière archive, avec la précédente pour le delta de taille —
sans la liste des sauvegardes. **Toujours hors ligne** (diff.db et history.db seules, jamais borg), avec ou sans `-o` ; `-N` est sans effet.
En texte, c'est le premier tableau de `Report -o`, ligne pour ligne ; `-l` : sa table de tête ; **codes de sortie et lignes d'état (stderr)
identiques à ceux de `Report -o` pour ce qui concerne la dernière archive**, avec deux écarts voulus : une erreur de lecture propre aux
archives plus anciennes (que `--summary` ne lit pas) n'apparaît que dans `Report -o`, et une `DISPLAY_BKP` illisible fait échouer `Report -o`
(après le résumé) mais pas `--summary`. Les comptes de modifications ne lisent que la dernière paire d'archives : bien moins de lectures et de
calcul que `Report -o` quand les archives sont nombreuses (page de garde, supervision). En `-j`, `summary` est exactement celui de
`Report -o -j` (mêmes clés, mêmes valeurs, même `XX%nb / taille`), et `raw` donne, pour chaque nick à ligne ordinaire, les valeurs brutes
dont un appelant a besoin pour refaire « depuis » et le retard plus tard sans relancer le rapport :

```json
{"borghelper_version": "1.0.225",
 "summary": {"mon-serveur": {"nom": "mon-serveur", "date derniere": "2026/11/24 03:12:08", "depuis": "2.00 h", "duree": "5.50 min",
                             "derniere": "7.00 MB (+1%)", "taille": "123.46 MB", "recuperable": "", "reste": "1000.00 MB",
                             "modifications": "50%nb / 6.24 KB"},
             "Totaux": {"duree": "5.50 min", "derniere": "7.00 MB", "taille": "123.46 MB", "recuperable": "0.00 B", "nom": "Totaux"}},
 "raw": {"mon-serveur": {"archive": "mon-serveur-2026-11-24T03:12:08", "last_date": "2026-11-24T03:12:08.000000",
                         "max_age_bkp": 25.0, "depuis_h": 2.0}}}
```

`raw.last_date` : date ISO de la dernière archive ; `raw.max_age_bkp` : `MAX_AGE_BKP` effectif du nick (heures ; défaut 25 ; **`null`** pour `inf`
et `nan` — NaN et Infinity ne sont pas du JSON : jamais en retard, l'appelant passe `float('inf')` — ; `-inf` (toujours en retard) devient `-1e308`) ; `raw.depuis_h` : le « depuis » à l'instant du calcul. Pas d'entrée
`raw` pour un nick sans archive, sans base, en erreur ou à base illisible, ni quand la dernière archive n'a pas de date (sa ligne de `summary` est servie
telle quelle). En Python (`import borgHelper`) : `report_age_mark(ligne, nick, depuis_h, max_age_bkp, htrep=False, errhost=None)` — `depuis_h` vient
de `d2DateNSince(raw['last_date'])['since']` — pose « depuis » (`%.2f h`) et la marque `***` de retard exactement comme le rapport ; en HTML (`htrep`),
`errhost` (liste) est obligatoire (`ValueError` sinon).

Options longues : `--s` seul est ambigu entre `--sans-ecraser` (Restore) et `--summary` : refusé (« option --s ambiguë … : --sans-ecraser ou --summary »,
code 2). `--su` suffit pour `--summary` ; `--sa` est `--sans-ecraser` (Restore : refusé par Report, « réservé à Restore »). Toute option longue ambiguë
dit désormais ses candidates (`--h` : « --help ou --history »).

Code retour 1 si un dépôt dépasse `MAX_AGE_BKP` heures depuis la dernière sauvegarde, ou (1.0.209) si le dépôt d'un nick dépasse
le seuil d'alerte de son stockage (« ⚠ stockage presque plein » dans `reste`, nick en alerte `***`, ligne rouge en HTML — voir
[Place libre et alertes](#place-libre-et-alertes-10209)) ; un cron qui alerte sur le code de Report le voit donc aussi.  
Code retour 2 si un dépôt est inaccessible.

Client absent (1.0.217, Bkp tiré — voir « Bkp tiré : client absent ») : tant que le dernier Bkp fini du nick a trouvé son client
injoignable (plus récent que la dernière fin succès ou échec), la colonne `reste` est suffixée `— 🔌 client absent (tentative à
HH:MM (XhYYmin))` (ou seule si vide) et, en JSON, la ligne porte `"client_absent": {"attempted_at": "2026-11-11 10:00:00",
"depuis": "…"}` (début de la tentative, UTC). Ni alerte ni code changé : la dernière archive et `MAX_AGE_BKP` restent la règle.
Un Bkp absent n'est jamais un « Bkp précédent en erreur » ni « le précédent » (revue 1 : sauté, un échec d'avant reste vu).
Mêmes règles avec `-o`.

Report pendant un Bkp (1.0.183) : un nick dont le Bkp tourne — marqueur du Bkp vivant dans `CACHE_DIR`
(`<prefix>-<nick>-bkp.lock.<run_id>`, posé par le Bkp dès son début, retiré à sa fin, Index de fin compris) et sa ligne
`bkp_status` ouverte, plus récente que `BKP_STATUS_TIMEOUT` — est tiré de la base, sans borg ni attente, en ligne comme en
`-o`. Sa colonne `reste` garde sa valeur (espace libre, `⚠ dépôt absent`) suivie de `— ⏳ Bkp en cours depuis HH:MM
(XhYYmin)` (heure locale de début, durée écoulée) ; avant sa ligne `bkp_status`, quand le Bkp attend qu'un Index extérieur
se mette en pause (jusqu'à 120 s) : `— ⏳ Bkp en attente de l'Index depuis …`. L'historique est rendu ; stderr dit `<nick> :
Bkp en cours depuis … — rapport tiré de la base, borg non interrogé` ; en JSON, la ligne porte aussi `"bkp_en_cours":
{"started_at": "2026-10-05T05:08:14Z", "depuis": "…", "precedent_en_erreur": false, "en_attente": false, "orphelin": false,
"sans_suivi": false}` (début en UTC ; `orphelin` : 1.0.184 ; `sans_suivi` : 1.0.196).
Un autre nick du même dépôt (`BORG_REPO`) est aussi tiré de la base pendant ce Bkp : `— ⏳ Bkp de <nick> en cours sur le
dépôt depuis …`, JSON `"bkp_voisin": {"nick", "started_at", "depuis", "en_attente", "orphelin", "sans_suivi"}`, sans alerte de
ce fait.

Codes pendant un Bkp : alerte (`***`, code 1) si le Bkp précédent a échoué — fini en erreur (un Bkp concurrent refusé sur
le verrou du dépôt compte) ou jamais fini sans être encore vivant (tué) : `… — Bkp précédent en erreur` dans `reste` ;
« précédent » = le dernier Bkp démarré AVANT celui en cours (en attente de l'Index : la dernière ligne du nick) ; aussi
code 1 si la dernière archive dépasse `MAX_AGE_BKP` ou s'il n'y a aucune archive ; dépôt absent ou base illisible : code
2, comme avant (avec la mention) ; sinon code 0. Avant : `borg info` échouait sur le verrou du dépôt (`*** ERREUR nick`,
« Failed to create/acquire the lock », code 2, aucun historique). Inchangé : Bkp tué (marqueur mort, retiré au Report
suivant) ; Bkp tué dont le `borg create` tient encore le dépôt : voir 1.0.184 ci-dessous. (Prune et DelBkp en cours tiennent le verrou
EXCLUSIF du dépôt : depuis 1.0.228 Report retombe sur la base, voir « Report sur un dépôt occupé » plus bas — avant : ERREUR, code 2. Restore — `borg extract`,
verrou PARTAGÉ : mesuré sur borg 1.2.6, `lock.roster` `{"shared": […]}` pendant un extract, `borg info` répond — ne bloque pas Report, qui interroge borg comme avant.)
**1.0.228 : marqueur vivant = en cours** — un Bkp dont le marqueur vit (processus PROUVÉ : `/proc/<pid>/cmdline` est celui d'un `borgHelper … Bkp` ; PID
repris par un autre programme, autre espace de PID, marqueur illisible, Bkp lancé par la bibliothèque `bh.backup()` (argv de l'appelant), binaire renommé hors du
lanceur de borgHelperWWW (nom de base sans « borgHelper »), `/proc` masqué (hidepid) pour le processus d'un autre compte : règle du délai d'avant, échec à 6 h) reste « en cours » au-delà de `BKP_STATUS_TIMEOUT` (avant : sa ligne
périmée était écartée, Report interrogeait borg et échouait sur le verrou du dépôt) : `— ⏳ Bkp en cours depuis HH:MM (XhYYmin) (au-delà du
délai)`, stderr `… (au-delà du délai) — rapport tiré de la base, borg non interrogé`, JSON `"au_dela_du_delai": true` dans `bkp_en_cours` et
`bkp_voisin` (clé présente seulement alors). `BKP_STATUS_TIMEOUT` ne dit « probablement interrompu » (Status) que si le marqueur est mort ou absent.
`history.db` illisible alors qu'un marqueur vit (`bkp_status` indisponible) : Bkp en cours daté par le marqueur, « (suivi bkp_status
indisponible) », au lieu de borg et du code 2 (les erreurs de lecture seules ; la règle du Bkp précédent n'est pas appliquée et dite : `[WARN] <nick>: Bkp
précédent non vérifié (suivi bkp_status illisible)` ; un marqueur plus vieux que le délai n'y compte que s'il est prouvé ; Status, strict : inchangé —
rien sur le Bkp, et « Opération prioritaire en cours (Restore, Prune ou DelBkp) » si le Bkp tient son verrou). **Bkp en cours sans archive en base** (décision 8 de la revue 3, qui remplace « premier Bkp ») : nick sans archive en base pendant son Bkp :
`aucune archive en base — Bkp en cours depuis HH:MM`, sans le conseil « lancez : borgHelper -c Index » (l'Index attend la fin du Bkp) ; code de sortie inchangé (1).
Jamais « premier Bkp » : la base seule ne prouve pas que le dépôt est vide (base régénérable effacée ou neuve après un déplacement de `CACHE_DIR`, `history.db` et `diff.db`
créées par le Bkp lui-même sur un dépôt déjà plein), et borg n'est pas interrogé pendant le Bkp. Voisin et Bkp interrompu (borg create orphelin) : texte d'avant. Limites : borgHelperWWW garde `/report?offline=true` en cache 5 min ;
depuis borgHelperWWW 1.31.3, un marqueur de Bkp qui apparaît (tout nick, voisin compris), un borgHelper tué ou un changement
des détenteurs du verrou d'un dépôt local renouvellent la réponse au premier appel suivant (avant : jusqu'à 5 min de retard) ;
depuis borgHelperWWW 1.31.13, un détenteur tué dont le PID est repris par un autre processus aussi (avant : « borg create
encore actif » resservi jusqu'à 5 min).
1.0.196 : si le Bkp ne peut écrire sa ligne `bkp_status` (`[WARN] store_bkp_status_start a échoué`), il le signale à côté de
son marqueur (`<marqueur>.sans-suivi`) et reste vu en cours : `— ⏳ Bkp en cours depuis HH:MM (XhYYmin) (suivi bkp_status
indisponible)` (début = date du marqueur ; JSON `"sans_suivi": true` dans `bkp_en_cours` — `false` sinon — et `bkp_voisin`) ;
avant : « en attente de l'Index » jusqu'à sa fin. Sans ligne, ce Bkp n'est jamais soumis à `BKP_STATUS_TIMEOUT` : son
marqueur vivant prouve le processus, et aucune ligne périmée ne pourrait dire « Bkp sans fin … » à sa place (Status nommerait
une autre opération prioritaire, `/access` le dirait fini pendant que borg tourne). Trace impossible à écrire : `[WARN]
<nick>: trace sans-suivi non écrite`, Bkp vu « en attente de l'Index ». Chaque marqueur vivant est rapproché de SA ligne
`bkp_status` : un Bkp vivant reste vu même si la ligne restée ouverte d'un Bkp tué plus récent existe (avant 1.0.196 : rien,
et Report interrogeait borg, qui butait sur le verrou du dépôt) ; deux Bkp vivants (en cours, sans suivi ou en attente de
l'Index) : le plus récent par sa date de début.

Report sur un dépôt occupé par un processus que Report ne reconnaît pas (1.0.228) : Bkp lancé avec un autre `CACHE_DIR` ou un autre nom de
rc (donc un autre préfixe de marqueurs — cas courant : le Bkp de root en cron, Report d'un autre compte), marqueur absent, Prune, Index extérieur.
`borg info` échoue sur le verrou du dépôt (msgid `LockTimeout` de `--log-json`, ou le texte « Failed to create/acquire the lock … (timeout) »,
mesurés sur borg 1.2.6 ; un autre échec de verrou — droits, disque — n'en est pas un) : Report retombe sur la base POUR CE NICK
(`prep_report_from_db`, comme pendant un Bkp reconnu) au lieu de la ligne `ERREUR` et du code 2. La colonne `reste` est suffixée `— ⏳ dépôt
occupé (Bkp ou autre opération) — rapport tiré de la base (index du JJ/MM HH:MM)` — la date du dernier Index de la base (décision 9 de la revue 3 : une base d'un autre
`CACHE_DIR` peut dater de semaines, et `MAX_AGE_BKP` est jugé sur elle ; la PLUS RÉCENTE de deux sources, aucune ne suffisant seule : `finished_at` de l'Index « ok » de `index-last.json` (écrit par la seule commande `Index`) et `MAX(indexed_at)` de `diff.db`
(aussi écrite par l'Index de fin d'un Bkp, qui n'écrit pas `index-last.json` ; un Index sans archive nouvelle n'écrit pas `indexed_at`) ; aucune des deux : « (date du dernier Index inconnue) ») ; stderr dit la même chose (`<nick> : dépôt occupé (…) — rapport tiré de la base (index du JJ/MM HH:MM)`) ;
JSON : champ booléen `"depot_occupe": true` dans la ligne du nick (absent sinon) et, date connue, `"depot_occupe_index": "<ISO local>"`. Code selon les règles ordinaires (`MAX_AGE_BKP`,
stockage, aucune archive : 1 ; jamais 2 pour ce seul motif). Aucune archive en base (base présente, vide) : `aucune archive en base — dépôt occupé` (texte seul : « aucune archive » n'est pas vérifié contre une trace d'archive du dépôt, borg étant occupé).
Base absente (`diff.db` jamais créée) ou illisible : la ligne `ERREUR` d'avant, avec la cause du verrou ET celle de la base. Texte, `-j`, `-l`,
`-n ALL` (chaque nick décide pour lui-même) ; avec `-o`, rien ne change (déjà base seule). Toute AUTRE erreur de borg : inchangée. Le message
d'avant l'appel (« Bkp/Restore en cours — borg info sera mis en attente du verrou ») promettait une attente qui n'existait pas (aucun
`--lock-wait`) : il annonce maintenant le repli (`… si le dépôt est occupé : dépôt occupé (Bkp ou autre opération) — rapport tiré de la base (index du JJ/MM HH:MM)`) ; quand un verrou de priorité connu (`priority.lock` : Bkp, Prune ou DelBkp — Restore le pose aussi, mais son `borg extract` tient un verrou PARTAGÉ et ne peut pas être la cause d'un « (timeout) ») est là, l'annonce n'est
dite qu'UNE fois et stderr garde le message de borg SANS le conseil `borg break-lock` (le détenteur est connu).
`borgHelperWWW` `/report` relaie : HTTP 200 si le code est 0, 400 pour tout code non nul (règle existante : l'alerte, code 1, aussi).
Verrou orphelin (revue de la story 122, décision de l'utilisateur) : borg ne casse automatiquement que les verrous périmés de SON hôte — un verrou laissé
par un autre nom d'hôte (Bkp en conteneur tué, dépôt sur NFS partagé) reste jusqu'à `borg break-lock` et donnerait un « dépôt occupé » permanent.
Le repli est gardé, code inchangé, mais stderr garde la cause exacte de borg et le remède : `<nick> : borg : Failed to create/acquire the lock
<chemin>/lock.exclusive (timeout). — s'il persiste : borg break-lock (si aucun borg ne tourne)` et, pour un dépôt LOCAL, l'âge du verrou (`; verrou du
dépôt posé il y a 5h02`, mtime de `lock.exclusive`). Repli impossible (base absente ou illisible) : UNE ligne `[ERREUR]` (cause de la base d'abord) ; le message de borg
entier est dans cette `[ERREUR]` (base absente) ou sur une ligne à part, non `[ERREUR]`, `<nick> : borg : <message> — s'il persiste : borg break-lock (si aucun
borg ne tourne)` (base illisible, dont l'`[ERREUR]` est déjà dite par la base) ; la colonne `reste` dit la cause de la base entière puis « dépôt verrouillé (timeout), repli impossible » ; l'annonce « rapport tiré de la base » n'est
dite qu'après le succès de la lecture de la base. Mesuré sur borg 1.2.6 (sortie brute : `work/s122/log-json-lock.txt`) : le texte de borg sans `--log-json`
(celui de Report), ou, avec `--log-json`, une ligne JSON de `msgid` `LockTimeout` — même message, code 2.
Bkp anormalement long (borgHelperWWW >= 1.39.0, décision de l'utilisateur) : un Bkp dont le processus vit n'est plus jamais « bloqué » ni « échec » à 6 h,
mais il n'est pas silencieux : au-delà de 4 x `BKP_STATUS_TIMEOUT` (24 h par défaut ; clé rc du nick), le watcher envoie UNE notification push par Bkp,
« ⏳ Bkp anormalement long — <nick> : Bkp <nick> en cours depuis X h (anormalement long). Vérifier qu'il n'est pas bloqué. » (événement `long`, type
d'abonnement « échec / retard », page Notifications de l'UI), ni ligne réclamée. Décision 7 de la revue 3 : en plus du push, et SANS abonné push, un événement Sentry « Bkp anormalement long — <nick> : en cours depuis X h » (niveau
`warning`, ni un échec ni un retard : type `long`, à activer par `SENTRY_ALERTS=long` ou `all` ; regroupé par nick ; UNE fois par run, `run_id` en extra). Un Bkp dont le processus a disparu reste traité en échec au délai.
Une seule notification (push) et un seul événement Sentry par Bkp (décision de l'utilisateur) : un Bkp vivant bloqué pendant des jours ne reçoit pas de rappel, et, tant qu'il vit, il suspend
aussi l'alerte de retard `MAX_AGE_BKP` (push) et son Sentry `overdue` (décision de l'utilisateur). Limites : la preuve du Bkp vivant lit `/proc/<pid>/cmdline` ; le délai d'avant s'applique (échec et Sentry à `BKP_STATUS_TIMEOUT`) à un Bkp
lancé par la bibliothèque (`bh.backup()`, argv de l'appelant, jamais un `borgHelper -c Bkp`), à un binaire renommé hors du lanceur de borgHelperWWW (nom de
base sans « borgHelper »), et quand `/proc` est masqué (`hidepid`) pour le processus d'un autre compte.

Report pendant un borg orphelin (1.0.184) : si borgHelper a été tué (SIGKILL, OOM) pendant un Bkp, son `borg create` continue
seul et garde le verrou du dépôt jusqu'à sa fin. Le Bkp passe à son `borg create` son identifiant et son PID
(`BORGHELPER_BKP_RUN`, `BORGHELPER_BKP_PID`) ; Report reconnaît ce borg — détenteur du verrou (`lock.roster`) du dépôt local,
en `create`, dont le borgHelper n'est plus vivant, rattaché par son identifiant à la ligne `bkp_status` ouverte du nick — et tire
le nick de la base, en ligne comme en `-o` : `— ⏳ Bkp interrompu, borg create encore actif depuis HH:MM (XhYYmin)` (heure de
début du Bkp) dans `reste`, nick en alerte (`***`, code 1), JSON `"bkp_en_cours": {…, "orphelin": true}` ; un autre nick du même
dépôt : `— ⏳ Bkp de <nick> interrompu, borg create encore actif sur le dépôt depuis …`, `"bkp_voisin": {…, "orphelin": true}`,
sans alerte de ce fait. Avant : en ligne `Failed to create/acquire the lock`, code 2 ; `-o` code 0, rien sur le Bkp (code 1
désormais). Jamais pris pour cet orphelin : un `borg create` lancé à la main, par cron ou par borgmatic, celui d'un Bkp vivant
ou d'un autre Bkp, un borg d'Index, de Restore ou de Prune. 1.0.198 : le `borg create` qui ne tient pas encore le verrou
(démarrage du chargeur, attente du verrou) est cet orphelin aussi (cherché dans `/proc` seulement s'il existe une ligne
`bkp_status` ouverte non périmée, sans marqueur de Bkp vivant). Environnement illisible (Report sous un autre compte que le
Bkp) : le create est reconnu par son argv — `--comment "borgHelper run <run_id>"`, run de 32 caractères hexadécimaux —
seulement s'il tourne sous root (Bkp par root/cron) ou sous le compte propriétaire du dossier du dépôt local (tout
utilisateur peut écrire cet argv ; le falsifier exige d'être root ou ce propriétaire), son borgHelper étant tenu pour mort
faute de marqueur de Bkp vivant de ce run. Limites (comportement d'avant) : Bkp lancé par une version < 1.0.184 (< 1.0.185
pour un autre compte : pas de commentaire) ; Bkp sous un troisième compte, ni root ni propriétaire du dépôt (environnement
illisible, argv ignoré) — dépôt d'un groupe partagé (dossier setgid écrit par plusieurs comptes) compris : tout compte autre
que le propriétaire du dossier en est un ; `/proc` en `hidepid` (argv illisible) ; `BORG_EXE` qui vide l'environnement ; dépôt non local
(`hôte:chemin`, `{…}`, relatif, `~`, `file://`, `SSH_REPO`, `SSH_REMFO`) ; borg 2 ; ligne au-delà de
`BKP_STATUS_TIMEOUT`. Après la fin de l'orphelin, l'archive existe mais le Bkp reste « jamais fini » (pas d'Index) : le Bkp
suivant le compte comme précédent en erreur (1.0.185 : rapproché par l'Index s'il porte le commentaire de son run). Cache de
5 min de borgHelperWWW (`/report?offline=true`), renouvelé au premier appel après la fin de l'orphelin (dépôt local) depuis
borgHelperWWW 1.31.3, et depuis 1.31.13 même si son PID a été repris entre-temps par un autre processus. Status (1.0.186) dit
la même chose (voir [`Status`](#status)).

Bkp tué dont le borg a fini (1.0.185) : chaque archive porte le commentaire `borgHelper run <run_id>` (visible dans `borg
list`/`borg info`). À chaque Index et au début de chaque Bkp, la ligne `bkp_status` d'un Bkp tué (borgHelper arrêté, aucun borg
de ce Bkp encore vivant sur un dépôt local) dont l'archive porte ce commentaire est fermée en succès, à l'heure de fin de
l'archive : `<nick> : Bkp interrompu <8 premiers car. du run_id> rapproché — archive <nom> écrite, ligne fermée en succès`. Le Bkp
suivant ne voit donc plus « Bkp précédent en erreur ». Si ce rapprochement passe avant `BKP_STATUS_TIMEOUT`, la notification de
fin dit « succès » (sans compteurs d'avertissements) ; sinon l'échec (et l'alerte Sentry) déjà notifié reste, et l'historique dit
succès. Depuis borgHelperWWW 1.31.8, le watcher le lance lui-même dès qu'un Bkp tué est interrompu (voir
[`BkpReconcile`](#bkpreconcile) et les notifications de fin) : il n'attend plus un Index. Seules les lignes encore ouvertes
(aucun Bkp réussi depuis) sont examinées : un `borg list` en plus (qui lit chaque
archive) tant qu'il y en a une — au début du Bkp suivant et dans son Index de fin au plus —, aucun sinon ; s'il échoue :
`[WARN] … rapprochement impossible … — réessayé au prochain Index` (tant qu'aucun Bkp ne réussit d'ici là ; aussi tant que le
borg d'un Bkp tué tient le dépôt). Archives d'avant 1.0.185 : pas de commentaire, pas de rapprochement. 1.0.187 : l'archive
rapprochée est dite comme telle — Status `borg : inconnue (Bkp interrompu, archive rapprochée)`, Report et UI colonne borg
`— (rapprochée)`, JSON `reconciled` (Status `last_backup`, ArchiveHistory) ; ses versions de borg et compteurs
d'avertissements restent inconnus (le Bkp tué n'a rien relevé).

Dépôt local introuvable (disque démonté, chemin faux ; 1.0.167) : colonne `reste` = `⚠ dépôt absent`, nick en
alerte (`*** nick`, rouge en HTML), code 2 ; archives affichées en hors ligne (avant : aucune archive du nick dans
`Report -o`). Un dépôt présent mais illisible (droits) n'est jamais dit absent.

`diff.db` corrompue (1.0.171) : `Report -o` affiche le nick en erreur (`*** nick`) avec le message réel (« ⚠ DB corrompue
… »), code 2 — jamais « diff.db absent — lancez Index » ; base sans droits : « DB illisible … ne PAS supprimer le fichier ».
Plusieurs nicks : code de sortie = le pire des nicks.

Plusieurs nicks (1.0.166) : la base d'un nick tenue par un autre processus (migration, Index) est lue telle quelle,
sans message, après 2 s d'attente au plus par base (Report direct : `diff.db` et `cache.db`, soit ~4 s par nick occupé) ;
une base illisible ne donne qu'une ligne `*** nick ⚠ <message réel>` (`*** ERREUR nick` en direct ; code 2 ; 1.0.168 : par exemple
`⚠ DB corrompue : …/rc-nick-diff.db -> database disk image is malformed …`, avant `⚠ base illisible (voir message)`),
en direct comme hors ligne — les autres dépôts s'affichent toujours (liste des machines de borgHelperWWW comprise). Même attente bornée pour
`Status`. 1.0.201 : même attente pour `history.db` quand un lecteur migre une `diff.db` d'avant 1.0.139 — `history.db`
(ou `diff.db`) tenue par un autre processus : 2 s au plus, base lue telle quelle (sans les mesures d'avant 1.0.139), une
ligne sur stderr « `[WARN] <base>: mesures d'avant 1.0.139 pas encore migrées (history.db occupée) — réponse sans elles,
migration à la prochaine ouverture` » (`diff.db occupée` selon la base ; `<base>` = nom de la base : le nick, ou `DB_NAME` pour
une base partagée), code de sortie inchangé ; migration à un appel suivant (avant : 60 s puis « [ERREUR] DB occupée :
…-history.db », code 2). Index, Bkp et Prune : inchangés (60 s ; muets). borgHelperWWW 1.31.16 relaie cette ligne (stderr) et ne met jamais
une telle réponse en cache.

En texte seulement (ni `-j` ni `-l`), en ligne de commande, une ligne finale signale les restes à nettoyer sur la
machine (1.0.160) : « Nettoyage possible : N entrée(s) borg de dépôts disparus (taille), … — aperçu : borgHelper -c
BorgCleanup ». Jamais dans `GET /report` (borgHelperWWW pose `BORGHELPERC_NO_CLEANUP_NOTICE`). Voir
[`BorgCleanup`](#borgcleanup).

**Variation de taille** — colonne `size_delta` : pourcentage de variation de `original_size` par rapport à l'archive précédente (`+11%`, `-5%`, `—` pour la première). `original_size` est stable dans le temps (indépendant de la déduplication inter-archives). Dans le résumé (ligne par hôte), ce delta de la dernière archive est aussi affiché entre parenthèses dans la colonne `derniere` — ex. `1.37 GB (+11%)`.

**Statistiques de mouvement** (si l'index SQLite est disponible) — colonne `modifications` :

| Contexte | `modifications` | Exemple |
|----------|----------------|---------|
| Résumé (par hôte) | `XX%nb / Y.YY GB` | `3%nb / 1.37 GB` |
| Détail (par archive) | `XX%nb / Y.YY GB` | `5%nb / 890 MB` |

Formule (identique résumé et détail) :
- `added`, `modified`, `removed` : **fichiers ordinaires** seulement (1.0.162), comme `nfiles` de borg — répertoires,
  liens, fifo et entrées `ctime`/`mtime` d'un répertoire dont le contenu change ne comptent pas ; fichiers exclus de
  l'indexation compris ; un `chmod` seul compte comme modifié (borg le signale ainsi)
- dénominateur = état précédent = `nfiles − added + removed` (100%) — égal au `nfiles` de l'archive précédente
- `XX%nb` = `100 × (modified + removed) / précédent` — % de fichiers modifiés ou supprimés. Avant 1.0.162, les
  comptes incluaient répertoires et liens : pourcentage surestimé dès qu'un répertoire changeait (mesuré : 200 %nb au
  lieu de 100 %nb)
- un fichier devenu lien, répertoire ou fifo (ou l'inverse) compte comme supprimé ou ajouté (1.0.163 : borg ne donne
  qu'un changement de `mode`, scindé à l'Index en suppression de l'ancien type et ajout du nouveau ; taille comptée 0,
  inconnue) ; paires indexées avant 1.0.163 : non comptées — `Index -F` refait les paires gardées (`DIFF_KEEP`) et le
  dernier snapshot, pas les comptes déjà figés
- liens physiques comptés **par inode**, comme `nfiles` (1.0.211) : `borg diff` donne une ligne par nom, `nfiles` un
  fichier par inode — les seconds noms d'un lien physique (mode `h…` dans le snapshot de l'archive) sont écartés des
  ajouts et modifications et des suppressions. Identité d'inode **exacte** (décision 5) : le snapshot garde, pour chaque
  second nom, son nom principal (`linktarget` de `borg list`) ; un inode = un nom principal dans chaque archive, les noms
  d'une paire sont regroupés par inode et comptés une fois : maître supprimé dont un autre nom reste (borg en fait le
  maître) : aucune suppression ; nouveau nom passé maître : aucun ajout ; fichier relié à un autre inode (`ln -f`,
  déduplication) : son ancien inode supprimé ; lien cassé par remplacement : nouvel inode ajouté — résultat indépendant de
  l'ordre du répertoire. Mesuré, borg 1.2.6 : paire modifiée comptée 21 %nb au lieu de 28 %nb. borg signale `modified`
  (+0/−0) au nom maître d'un inode dont le nombre de liens change (nom ajouté ou retiré) : compté modifié, comme un `chmod`
- `~XX%nb` (1.0.211, décisions 4 et 5) : résultat **incertain** — un snapshot nécessaire manque (nouvelle archive : ajouts
  ou modifications ; ancienne : suppressions ou noms gardés ; purgé au-delà d'`IDX_SNAP_KEEP`, `NOIDX`, sentinelle absente
  d'une écriture interrompue), un nom manque dans un snapshot présent, ou la version d'un nom de la paire n'a pas de mode
  (snapshot d'avant la colonne) ou pas de nom principal valide (second nom d'un snapshot d'avant 1.0.211, ou nom principal
  périmé écrit par un binaire plus ancien : il ne mène à aucun fichier de la même archive) **et** un lien physique a été vu
  sur un chemin de la paire (dans le snapshot de l'une de ses deux archives), ou un lien a été vu dans le nick et les
  comptes contredisent `nfiles` (ajoutés −
  supprimés ≠ `nfiles` nouveau − ancien). Un dépôt sans lien physique n'a jamais `~` (mesuré : un dépôt indexé par `Index`
  seul n'a pas de snapshot de l'archive qui précède sa première paire). Comptes alors par nom pour ce qui manque ; un
  snapshot d'avant 1.0.211 le reste jusqu'à sa sortie de rétention (`Index --rebuild` refait ceux des archives gardées ;
  le dernier est refait une fois par l'auto-réparation du premier Index). Snapshot d'une archive de la paire
  absent (par exemple les deux purgés) : `~` dès qu'un lien physique figure dans un snapshot quelconque du nick (décision
  4), même si ses comptes s'accordent avec `nfiles` ; nick sans aucun lien : pas de `~`. Fichiers exclus de l'indexation : toujours par
  nom (comptes sans chemin) ; `ArchiveHistory -j` le dit par `files_approx`
- limites : les exclus d'un `IdxPurge`
  antérieur à 1.0.162 peuvent compter d'anciens répertoires comme fichiers supprimés (pas de taille par ligne pour les
  distinguer). `DiffBkp`, `DiffTop` et `IdxTop` comptent, eux, des entrées (répertoires et liens compris)
- `Y.YY GB` = taille absolue lisible (`added_sz + modified_sz + removed_sz`), **pas** un pourcentage — `—` si nulle

- `—` si l'archive n'est pas encore indexée

**Version de borg** (1.0.165) — colonne `borg` du détail par archive (texte, HTML, JSON ; UI 1.20.0 : historiques court
et complet) : version du borg qui a **créé** l'archive, suivie de `/ srv X` quand le borg qui a **reçu** les données
est connu et différent (`1.2.6`, `1.2.6 / srv 1.2.4`), `—` si inconnue. borg n'enregistre aucune version (ni dans
l'archive, ni dans le dépôt, et `borg serve` ne transmet pas la sienne : mesuré, borg 1.2.6) : borgHelper la relève
lui-même **au Bkp** — archives créées hors borgHelper (dépôts externes) ou avant 1.0.165 : `—`. 1.0.187 : archive d'un
Bkp tué rapprochée par l'Index ou au début du Bkp suivant (son borg create avait fini, voir Index) : `— (rapprochée)` — versions inconnues, le Bkp
n'ayant rien relevé (archives rapprochées avant 1.0.187 : `—`).
- Créateur : message `borgbackup version X` de `borg create --show-version` (Bkp local comme distant `SSH_REMFO`, où
  c'est le borg de la machine sauvegardée) — aucune connexion de plus.
- Serveur, selon le mode :
  - tunnel inverse `SSH_REMFO` vers cette machine (`port:localhost:22`, `127.0.0.1`, `::1`, son nom) : le `borg serve`
    tourne ici -> `<BORG_REMOTE_PATH|borg> --version` en local ; tunnel vers une autre machine : `—` et `[WARN]` ;
  - Bkp tiré direct (`BKP_PULL = direct`, 1.0.218) : le borg du client a joint `SSH_REPO` lui-même, rien ne passe par ici ->
    `—` et `[WARN] <nick>: version de borg côté serveur inconnue (Bkp tiré direct (BKP_PULL = direct, sans tunnel) : borg du
    dépôt joint par le client, version non mesurable d'ici)` ;
  - dépôt ssh direct (`user@hôte:…`, `ssh://…`, IPv6 entre crochets) : `<BORG_RSH|ssh> [-p port] hôte
    <BORG_REMOTE_PATH|borg> --version`, avec l'environnement du borg du Bkp (sans agent ssh), entrée fermée, sans
    terminal (jamais d'invite de mot de passe), `BatchMode`/`ControlMaster=no` pour ssh, 15 s ; une clé à commande
    forcée (`command="borg serve …"` dans `authorized_keys`) lance `borg serve`, dont la réponse porte la version
    (`Borg 1.2.6: Got connection close…`, mesuré) : lue quand même ;
  - dépôt local (chemin, `file://`) : celle du créateur.
- Réponse sans numéro : `—` en silence ; échec (code d'erreur, délai, exécutable absent) : `—` et `[WARN]` ; jamais
  d'échec du Bkp ni de mesure perdue. JSON du Bkp : `borgHelper_borg_versions` `{archive, server}`.

**Mode offline** (`-o`) — rapport sans appel borg, depuis `diff.db` uniquement :
- `nfiles` et tailles par archive disponibles si `archive_stats` est peuplée (après `Bkp` ou `Index`)
- `taille` (taille dédupliquée du dépôt entier) disponible si `repo_stats` est peuplée (après `Bkp` ou `Prune` réel — dernière mesure par date `updated_at`, `id` en départage, quel que soit son type)
- `reste` (espace disponible) alimenté via `df` local — non disponible pour les dépôts distants SSH
- `recuperable` toujours indisponible hors ligne (nécessite `borg prune --dry-run`)
- Combinable avec `-j`, `-l`, `-N <n>`

---

### `LstBkp`
Liste les archives disponibles — lecture base uniquement, pas d'appel `borg` (rapide).

```bash
borgHelper -c LstBkp -n mon-serveur
```

Nécessite `archive_stats` peuplée (`Bkp` ou `Index`). Sinon : "Aucune archive indexée en base".

---

### `LstBkpFls`
Liste les fichiers d'une archive — lecture base uniquement, pas d'appel `borg` (rapide).

```bash
borgHelper -c LstBkpFls -n mon-serveur
borgHelper -c LstBkpFls -n mon-serveur -b mon-serveur-root-2025-04-02T213004
borgHelper -c LstBkpFls -n mon-serveur -j   # JSON : {nick,archive,files:[chemin,...]}
```

Lit le snapshot de l'archive (rempli par Bkp et Index ; seules les `IDX_SNAP_KEEP` archives les plus récentes en ont
un, purge automatique). Archive sans snapshot : « Aucun snapshot pour <archive> dans la base (seules les IDX_SNAP_KEEP
archives les plus récentes en ont un) » ; snapshot vide : « Aucun fichier dans le snapshot de <archive> (archive vide ou
chemins exclus par IDX_INCLUDE/IDX_EXCLUDE) » ; archive absente de toute table d'archives de la base : « Archive <archive>
inconnue de la base (voir LstBkp) » ; archive dans la fenêtre gardée mais sans snapshot : « Aucun snapshot pour <archive>
dans la base (jamais fait ou sauté — Index --rebuild refait ceux des IDX_SNAP_KEEP archives les plus récentes) » (le
message de rétention ci-dessus seulement pour une archive plus ancienne que la fenêtre) ; base absente : « Aucune archive
indexée en base — lancer 'index' ou 'bkp'. » ; nick `NOIDX=1` : « <nick>: indexation désactivée (NOIDX=1) » — code 1, `{"error": "..."}` avec `-j`. Avant 1.0.207 : « Aucun fichier
indexé pour <archive> — lancer 'indexsnap' », conseil faux (`Index -S` ne refait que la dernière archive).

---

### `DiffBkp`
Différences entre deux archives — un fichier par ligne.

```bash
borgHelper -c DiffBkp -n mon-serveur                          # 2 dernières archives
borgHelper -c DiffBkp -n mon-serveur -b archive-ancienne      # vs dernière
borgHelper -c DiffBkp -n mon-serveur -b archive-1,archive-2   # entre deux précises
borgHelper -c DiffBkp -n mon-serveur -j   # JSON : {archive_old,archive_new,entries:[...],n_add,n_rem,n_mod}
```

Première colonne : `+` ajouté, `-` supprimé, `=` présent dans les deux archives (modifié, permissions, type).  
La taille est affichée en fin de ligne : taille finale pour `+`, initiale pour `-`, `avant → après` pour `=`.

```
mon-serveur-root-2026-06-04T020001 → mon-serveur-root-2026-06-05T020001
+ /etc/newfile                    42.3 KB
- /var/log/oldlog                 1.2 MB
= /etc/nginx/nginx.conf           8.5 KB → 9.1 KB
= /etc/hosts                      [C]

+ 1  - 1  = 2
```

Source : index SQLite si la paire est indexée, sinon `borg diff` + stockage automatique.

Moins de deux archives dans le dépôt : `<nick>: <n> archive(s) dans le dépôt, 2 nécessaire(s)` sur stderr, code 3 ; avec `-j`
(1.0.193) : `{"error": "<nick>: <n> archive(s) dans le dépôt, 2 nécessaire(s)"}` seul sur stdout, rien sur stderr, code 3
(avant : stdout vide), comme les autres erreurs de `DiffBkp -j`.

---

### `Restore`
Restaure un fichier ou une arborescence depuis une archive.

```bash
borgHelper -c Restore -n mon-serveur -b archive-id \
           -f etc/nginx/nginx.conf -w /tmp/restauration
borgHelper -c Restore -n mon-serveur -f etc/nginx/nginx.conf \
           -w /tmp/restauration          # archive auto depuis SQLite
borgHelper -c Restore -n mon-serveur -f 'etc/nginx/*.conf' \
           -w /tmp/backup.tar            # glob → tar avec arborescence
borgHelper -c Restore -n mon-serveur -f 'home/user/*.log' \
           -W /tmp/logs.tgz             # glob → tgz plat
borgHelper -c Restore -n mon-serveur -f 'etc/nginx/*.conf' -L          # liste les droits
borgHelper -c Restore -n mon-serveur -f 'home/user' -w - | tar -tvf -  # tar vers stdout
borgHelper -c Restore -n mon-serveur -f 'home/user' -w - \
           | ssh autre "tar -xf - -C /restore"                          # pipe vers hôte distant
borgHelper -c Restore -n mon-serveur -f 'home/user' -w /tmp/r --fidele  # mode fidèle (xattr, ACL) — sans protection
```

| Option | Description |
|--------|-------------|
| `-b` | Nom de l'archive — si absent : dernière archive SQLite contenant `-f` |
| `-f` | Chemin exact ou glob (`*`, `?`) — glob réellement fonctionnel depuis 1.0.122 ; style shell de borg : `*` ne franchit pas `/`, `**` si (`'home/*/*.log'`, `'var/**/*.conf'`) |
| `-w <dest>` | Restauration avec sous-répertoires (répertoire ou `.tar`/`.tgz`) ; 1.0.173 : répertoire absent créé (comme `-W` ; retiré s'il reste vide après un échec de borg) ; destination vide, qui n'est pas un répertoire, non traversable, ou création impossible : `[ERREUR] destination … : …`, code 3, avant tout appel à borg (avant : trace Python). Cible `.tar` : son dossier doit exister |
| `-w -` | Tar non-compressé vers stdout (pipeable) |
| `-W <dest>` | Restauration plate — fichiers à la racine ; 1.0.173 : mêmes refus que `-w`, code 3 (avant : trace Python vers un fichier ou sans droits) ; 1.0.221 (mode sûr) : deux fichiers de même nom dans la sélection ne s'écrasent plus — chacun est rangé sous son dossier parent, `[WARN]` (voir « Existants et collisions ») |
| `-W -` | Tar plat non-compressé vers stdout |
| `-L` | Affiche droits/propriétaires sans restaurer |
| `--liens-en-dossiers` | (1.0.214, mode sûr) lien de l'archive qui a des éléments dessous : remplacé par un vrai dossier, éléments écrits dedans |
| `--sans-ecraser` | (1.0.221, mode sûr, vers un dossier) les fichiers existants **différents** sont gardés au lieu d'être remplacés : `[WARN] N fichiers existants gardés` + liste, code 1 ; refusé avec `--fidele` ou vers un tar/stdout (code 2) |
| `--fidele` | (1.0.214) mode fidèle : `borg extract` brut, comme 1.0.212 — attributs étendus et ACL restaurés, **aucune protection** ; CLI seulement |
| `--creux` | (1.0.214) avec `--fidele` seulement (sinon refus, code 2) : `borg extract --sparse` — fichiers creux restaurés creux ; un fichier préalloué (fichier d'échange) ou de zéros écrits revient creux aussi |
| `--par-nom` | (1.0.214) propriétaires par NOM de l'archive, cherché sur la machine (numérique si inconnu) ; défaut : uid/gid numériques de l'archive (comme `--numeric-ids`) ; en `--fidele` : `--numeric-ids` retiré de `borg extract` |

**Deux modes (1.0.214, story 114).** Par défaut, **mode sûr** : `borg export-tar <archive> - <sélection>` lu en flux (jamais de
tar intermédiaire, mémoire bornée quelle que soit la taille des fichiers), chaque entrée écrite par borgHelper :

- chemin normalisé (« ./ » retiré) ; chemin absolu, avec « .. » ou un composant vide : sauté, `[WARN]` ;
- dossiers parents ouverts un par un depuis la destination, jamais à travers un lien : élément sous un **lien de l'archive**
  (racines imbriquées d'un Bkp : `home` lien puis `home/u/…`) -> le lien est créé tel quel, les éléments dessous sautés et listés
  sous lui (« `home/… (N éléments)` »), le `[WARN]` propose `--liens-en-dossiers` ; élément sous un lien **déjà présent** dans
  la destination : sauté (même avec l'option), le lien gardé ;
- **zones protégées** (story 99, décisions 1, 4, 6, 11) contrôlées au moment d'écrire, par chemin et par identité (st_dev,
  st_ino : lien physique du rc, montage bind) : dossier des bases (`CACHE_DIR`, et toute clé `CACHE_DIR` de section), dépôt borg
  LOCAL et clé `BORG_KEY_FILE` de **chaque** nick du rc utilisé, dossiers de borg (`~/.cache/borg`, `~/.config/borg` du compte et
  de `HOME` ; clés `BORG_BASE_DIR`/`BORG_CACHE_DIR`/`BORG_CONFIG_DIR`/`BORG_SECURITY_DIR`/`BORG_KEYS_DIR` du rc), le rc lui-même —
  tout ce qui tombe dessous est **sauté** (jamais un refus, fichier neuf compris), le reste restauré ; destination dans une zone,
  par son chemin ou par identité (elle ou un dossier existant au-dessus d'elle : montage bind de CACHE_DIR…) : aucun borg lancé,
  rien créé, `[WARN] rien restauré : destination dans une zone protégée (<zone>)`, code 1 — dit en tête, avant toute sélection
  d'archive (`borg list`) et tout verrou, sans avis ni commande `--fidele` ; fichier `.tar`/`.tgz` de sortie dans une zone (chemin
  ou identité : lien physique du rc) : refus, code 3, avant borg ; stdout jamais concerné ; dépôt et clé relatifs : sous le dossier
  courant ; clés `BORG_*_DIR` du rc : le borg lancé par borgHelper ne les reçoit pas (story 100) — les deux lectures sont protégées,
  `<dossier courant>/<valeur>` et la valeur avec `~` développé ; nick du rc illisible : `[WARN] zones du nick X inconnues (…)`, la
  restauration continue sans ses zones ; clé illisible (`%` mal formé) ou à octet NUL : `[WARN] zones du nick X : <CLÉ> …`, cette
  clé seule ignorée ;
- fichier écrit sous un nom temporaire voisin (`.<nom>.bhr<hasard>`, `O_EXCL|O_NOFOLLOW`), propriétaire (root seulement), droits
  (setuid compris), date, puis renommé : jamais de fichier à moitié écrit sous son nom final ; liens symboliques, fifo, liens
  physiques (liés au premier nom restauré) créés de même ; dossiers : droits et dates posés en fin de flux ; un dossier vide
  existant à la place d'un fichier est remplacé, un dossier non vide jamais (sauté) ; fichier existant : remplacé et dit, ou laissé
  s'il est identique, ou gardé avec `--sans-ecraser` (voir « Existants et collisions ») ;
- lien physique dont le premier nom n'est pas restauré (zone, lien) : second nom écrit comme fichier **indépendant** avec le
  contenu de l'archive (une seconde lecture, `borg export-tar` de ces seuls chemins), `[WARN] lien physique rompu` ;
- `-W` (à plat), `.tar`/`.tgz` et stdout : écrits **directement** depuis le flux (plus de dossier temporaire ni d'extraction) ;
  à plat, un lien de l'archive est recréé comme lien (avant : `-W` copiait le fichier visé, même hors de l'archive) ; nouveau
  `.tar`/`.tgz` écrit sous un nom temporaire puis renommé (`.tar` existant : copie complétée puis renommée ; illisible ou
  compressé : `[ERREUR] <tar> : tar existant illisible (…) — rien écrit`, code 3, avant borg ; **vide** : fichier ordinaire de
  0 octet, tenu pour absent, ses droits gardés — `.tar` comme `.tgz` ; tout autre objet à ce nom (fifo, dossier…) : `[ERREUR] <tar> :
  pas un fichier ordinaire — rien écrit`, code 3 ; lien cassé : remplacé par le tar, comme avant) — rien laissé si borg échoue,
  ni sur Ctrl-C/SIGTERM ; zones relues juste avant
  d'écrire le fichier (une zone apparue depuis le début du Restore est vue) ; la **fin du tar** n'est écrite que si le flux et borg
  ont réussi : sur stdout, un flux coupé (borg en échec, Ctrl-C, SIGTERM) livre les membres déjà complets ; coupé **entre deux
  membres**, borgHelper ajoute un en-tête `././@LongLink` (nom long GNU, 8 Gio annoncés) que tout lecteur rejette sans rien créer
  (GNU tar « Unexpected EOF in archive », code 2 ; tarfile « empty header ») ; coupé **dans un membre**, rien n'est ajouté (le
  contenu manquant suffit : un en-tête écrit là serait lu comme contenu d'un membre de 512 octets au plus) —, `[ERREUR] flux
  interrompu : tar de stdout tronqué (sans fin d'archive)`, code 2 ; la coupe est faite **après** l'arrêt de borg et sans jamais
  attendre : lecteur figé (tube plein) ou parti, elle est abandonnée et le reste de stdout jeté — SIGTERM sort alors en 143 en
  quelques secondes, borg arrêté (avant : bloqué indéfiniment, verrou du dépôt gardé) ; lecteur parti (`| head`) : code 0, comme
  1.0.212 ;
- **SIGTERM** (délai de borgHelperWWW, arrêt d'un service) pendant un Restore en mode sûr lancé par la CLI : traité comme Ctrl-C
  — temporaires retirés, borg arrêté, `[INTERRUPTED] Restore arrêté (SIGTERM).`, **code 143**, aussi pendant la sélection de
  l'archive (`borg list`) ; seulement si SIGTERM a son action par défaut (un SIG_IGN hérité est respecté : SIGTERM reste ignoré) ;
  un second SIGTERM, ou un SIGTERM après un Ctrl-C, n'interrompt pas le nettoyage (ignoré dès son entrée) ; SIGTERM reçu pendant
  la sortie d'un Restore fini : son code gardé (jamais celui d'une sortie interne déjà rattrapée) ; la bibliothèque
  (`BorgHelper.restore()`) ne pose aucun gestionnaire ;
- sélection vide (aucun élément) : `Rien restauré : aucun élément de la sélection (<dest> non créé s'il n'existait pas)`, code de
  borg ; seconde lecture des liens physiques où borg réémet le second nom en lien vers le premier (sauté) : listé sauté
  (`lien physique : premier nom indisponible`) ;
- nom d'archive passé à borg tel quel (accolades doublées : `{…}` n'est jamais un marqueur de borg ; `-L` compris), `-b` vide
  refusé (code 2). Même règle (1.0.220) pour **tout** nom d'archive donné à borg — `Mount`, `DiffBkp`, `Index` (paires, snapshots,
  statistiques), et `borgHelperWWW` `/download/file`, `/download/tar` : `-b '{hostname}-x'` sans archive de
  ce nom littéral -> « Archive … does not exist », code 2, rien restauré, monté ni calculé (avant : `Mount` montait, `DiffBkp`
  comparait l'archive réelle `<hôte>-x`) ; une archive nommée `a{x}` (créée par `borg create ::a{{x}}`) est joignable (avant :
  `Mount`, `DiffBkp` et l'`Index` de sa paire : « Invalid placeholder »).

Avis **toujours** affiché sur stderr en mode sûr (code inchangé) : `mode sûr : attributs étendus et ACL non restaurés (--fidele
pour les restaurer)` suivi de la commande `--fidele` complète à taper (`  mode fidèle (aucune protection des bases, du dépôt et du
rc) : …`). **Perdus en mode sûr** (mesuré, borg 1.2.6 : le tar d'export-tar n'a aucun en-tête PAX) : attributs étendus (`user.*`,
donc `security.capability`), ACL, creux des fichiers ; dates à la seconde (format tar GNU). Mesuré identique à `--fidele`
(`work/s114`, compte ordinaire) : contenu, droits, setuid, dates des fichiers, dossiers et liens, liens symboliques, liens
physiques, fifo, noms non UTF-8, fichier de 600 Mo (mémoire de borgHelper inchangée). **Non mesuré (décidé sur le code, pas de
mesure en root)** : propriétaires étrangers (chown numérique, ou par nom avec `--par-nom`), capacités, périphériques bloc et
caractère (recréés par mknod en root ; compte ordinaire : sautés, `[WARN]`).

**Existants et collisions** (1.0.221, story 113 ; mode sûr, vers un dossier). Un fichier **déjà présent** à la destination :

- **différent** de celui de l'archive (type, taille, date à la seconde ou droits, ou lien symbolique à une autre cible) : **remplacé** —
  restaurer, c'est revenir à la version de l'archive (même en lecture seule 0444 : remplacé, droits de l'archive ; écriture atomique,
  un existant n'est jamais détruit à moitié) — et dit : `[WARN] N fichiers existants remplacés` (`1 fichier existant remplacé`) puis la
  liste des chemins (de destination ; 50 au plus, puis `… et N autres`), **code 0** ; un fichier remplacé par un dossier et le second
  nom d'un lien physique y sont comptés, un dossier vide remplacé par un fichier est dit à part (`[WARN] N dossiers existants
  remplacés`, voir plus bas) ;
- **identique** (même type, taille, date à la seconde, droits ; lien symbolique : même cible ; comparé par `lstat`, sans suivre de
  lien) : ni réécrit (même inode, même date) ni dit — relancer une restauration ne produit aucun avertissement ; il compte parmi les
  éléments restaurés (`Restauré dans <dest> : N éléments`) ; en root, uid/gid de l'archive aussi comparés (le mode sûr les pose) ;
  un lien symbolique identique est tenu pour un lien créé par cette restauration (`--liens-en-dossiers` le convertit à la relance) ;
  second nom d'un lien physique déjà présent comme fichier ordinaire identique au premier nom (non lié) : laissé. Limites : le
  **contenu** n'est pas lu (même taille, date à la seconde et droits = identique) ; attributs étendus et ACL non comparés ; sur un
  système de fichiers qui arrondit les dates (exFAT, vfat : 2 s) ou fixe les droits au montage, un existant n'est jamais identique :
  il est remplacé et dit à chaque restauration ;
- **`--sans-ecraser`** : les existants différents sont **gardés** (rien n'est ouvert en écriture, droits et date d'un dossier présent
  non plus) : `[WARN] N fichiers existants gardés` + liste, **code 1** ; les fichiers absents sont restaurés, les identiques laissés.
  Refusé (code 2) avec `--fidele` et vers un tar/stdout, sans objet avec `-L`. Avec `--liens-en-dossiers`, un lien symbolique déjà
  présent n'est jamais remplacé par un dossier (ses éléments dessous sont sautés, code 1). La commande `--fidele` proposée à chaque
  Restore est alors annotée « écrase les existants » : le mode fidèle ne garde rien ;
- **`-W` (à plat)** : avant d'écrire, borgHelper lit la liste de la sélection — le **snapshot** de l'archive si elle est indexée et
  que la sélection est un chemin exact (aucun appel borg ; refusé si le rc a `IDX_INCLUDE`/`IDX_EXCLUDE`, si des exclus sont
  enregistrés pour le nick ou si la colonne des droits manque : le snapshot ne serait pas complet), sinon un **`borg list`** de
  plus (joker, archive non indexée, ou chemin exact sans snapshot : même pour un seul fichier) de cette seule sélection, lu en
  flux. Le snapshot est aussi refusé si `-f` n'est pas canonique (`./etc`, `etc/../etc` ; `//etc` est accepté : borg et la base le normalisent de même), commence par un style de motif
  (`re:`, `sh:`, `fm:`, `pp:`, `pf:`), si le nick a le moindre exclu enregistré (`snap_excluded_stats`) ou si la lecture ne rend
  aucune ligne. Dès qu'au moins deux fichiers de la sélection ont le même nom, `[WARN] collisions de noms : fichiers rangés sous leur dossier parent` (code 0) et **chaque** fichier est écrit sous son
  dossier parent (`etc/a/config`, `etc/b/config`, `etc/c/other` -> `a/config`, `b/config`, `c/other`) ; si ce chemin collisionne
  encore, on remonte d'un niveau pour les fichiers concernés (`x/a/log`, `y/a/log` -> `x/a/log`, `y/a/log`). Sans collision :
  fichiers à la racine, comme avant. Les noms sous `*/log/*` (exclus de la sélection) ne comptent pas. Liste indisponible
  (`borg list` en échec) : `[WARN] collisions non vérifiables : le dernier de même nom gagne`, code 1, fichiers à la racine (avec
  `--sans-ecraser` : `[WARN] collisions non vérifiables : le premier de même nom est gardé`, le doublon non écrit). Un dossier existant remplacé par un fichier, ou gardé (`--sans-ecraser`), est dit à part : `[WARN] N dossiers existants remplacés|gardés`.
  Vers un `.tar`/`.tgz`/stdout, mêmes noms rangés dans le tar (avant : les membres homonymes restaient dans le tar, la perte avait
  lieu à l'extraction) ; `-W -` : `[WARN]` sur stderr. **Collision imprévue** (la liste ne l'avait pas vue : snapshot périmé — archive
  supprimée puis recréée sous le même nom) : le doublon n'est **pas écrit** (jamais d'écrasement silencieux), `[WARN] collision de noms
  imprévue : N fichiers non écrits` + liste des chemins de l'archive, code 1, aussi vers un tar (où un lien physique dont le premier
  nom a été écarté n'est pas émis non plus : il aurait lié l'homonyme). Un **même chemin d'archive** rendu deux fois par borg
  (racines imbriquées, `BORG_ROOTBKP` : `/etc` et `/etc/ssh`) n'est pas une collision : le dernier remplace sans rien dire, comme avant.
  `borg list` rend « ? » à la place de chaque octet non UTF-8 d'un nom : la liste et les noms du flux sont comparés sous cette même
  forme (un « ? » légitime, `page?id=1`, n'empêche donc rien), le rangement garde les vrais octets ; deux noms distincts de même forme
  sont rangés par précaution. Les `[WARN]` de rangement sont dits après l'export. Mémoire : un chemin par nom distinct, plus les chemins
  des noms en collision.

**Mode fidèle** (`--fidele`, CLI seulement — jamais sous borgHelperWWW) : `borg extract` brut de 1.0.212 (dans la destination pour
`-w`, dans un dossier temporaire pour `-W` et le tar), avis `mode fidèle : aucune protection des bases, du dépôt et du rc` ; aucune
liste, aucune exclusion : une archive qui contient le dossier des bases, le rc ou un lien vers eux les écrase. Les règles de « Existants
et collisions » ne s'y appliquent pas (décision 5 de la story 113) : comportement de borg — existants remplacés sans rien dire, `-W` :
le dernier fichier de même nom gagne. Limite connue :
archive à racines imbriquées restaurée en `-W` ou en tar — borg suit dans le dossier temporaire les liens qu'il vient d'y créer.

Codes : 0 tout restauré (existants remplacés compris) ; 1 éléments sautés, existants gardés (`--sans-ecraser`), doublons de nom non écrits (collision imprévue), collisions non vérifiables (ou avertissement de borg) ; 2 erreur d'arguments (`--creux` sans `--fidele`,
`--liens-en-dossiers` ou `--sans-ecraser` avec `--fidele` ou vers un tar/stdout, `--par-nom` vers un tar/stdout en mode sûr, option
longue avec `-L`, `-b` vide), ou **flux interrompu** (borg en échec ou tué, réseau, disque plein ; seconde lecture des liens physiques comprise) :
fichiers déjà finis gardés, aucun temporaire, `[ERREUR] flux interrompu après « <dernier élément> » : N éléments restaurés
(fichiers finis gardés) — <cause>` ; 3 destination inutilisable, fichier tar dans une zone ou écriture du tar impossible.
Fin (vers un dossier) : les `[WARN]` de rangement et de collisions non vérifiables d'un `-W`, `Restauré dans <dest> : N éléments` (`-w` aussi, 1.0.214), puis, dans cet ordre, `N fichiers existants remplacés`, `N dossiers existants remplacés`, `N fichiers existants gardés`, `N dossiers existants gardés`, `collision de noms imprévue : N fichiers non écrits` et un `[WARN] N éléments sautés : <raison>` par raison (vers un tar : les `[WARN]` de rangement et de collision imprévue sortent avant `Restauré dans`)
(zone, lien, chemin non normalisé, dossier non vide, périphérique, erreur d'écriture) et la liste des chemins — 50 au plus par
raison, puis `… et N autres` ; caractères non imprimables d'un nom (saut de ligne, séquence ANSI, C1, U+2028…) écrits `\xNN`/`\uNNNN`,
octet non UTF-8 `\xNN`.

**Limites du mode sûr** (revue 1) : mémoire proportionnelle au nombre de dossiers, de liens et de fichiers écrits (un entier ou
une chaîne par élément, pour les dates des dossiers et les liens physiques) — jamais au contenu ; sortie tar/stdout : l'archive est
reproduite telle quelle, liens compris — un lien de l'archive suivi d'éléments dessous (racines imbriquées) reste dans le tar, et
un outil qui l'extrait sans précaution (busybox, `tarfile` sans filtre, `tar -C /` en root) peut écrire à travers ce lien ; pas de
`fsync` avant le renommage : « jamais un fichier à moitié écrit » vaut pour un arrêt du processus, pas pour une coupure de courant ;
les droits d'un fifo ou d'un périphérique sont posés sur son nom temporaire en suivant un lien : un tiers qui écrit dans la
destination pendant la restauration pourrait y substituer un lien (course). Signaux (revue 3) : SIGHUP n'est pas converti (le
processus meurt à son action par défaut, un temporaire peut rester) ; un signal reçu entre la création d'un temporaire et le relevé
de son identité peut laisser ce temporaire (jamais le fichier d'un autre : seul un nom dont borgHelper a noté l'identité est
retiré) ; un SIGTERM reçu pendant la sortie de la CLI, après le nettoyage (gestionnaire par défaut remis), termine le processus par
le signal lui-même (code -15 pour un parent Python, 143 pour un shell) au lieu de `sys.exit(143)`. Revue 4 : une zone apparue
après le début du Restore (vue à la relecture juste avant l'écriture) est dite APRÈS l'avis et la commande `--fidele` (cas rare) ;
stdout abandonné (lecteur figé ou parti) : un tube resté plein peut finir sur un membre complet sans marqueur — le lecteur, qui ne
lit plus, ne le verra pas ; code 120 de Python après une coupe sur tube cassé : évité (reste de stdout jeté vers /dev/null ;
`| head -c 1000` mesuré : code 0, aucune « Exception ignored »).

> **Priorité sur Index :** `Restore` pose un lock sur le dépôt borg et attend la fin des `borg diff` actifs — même comportement que `Bkp`, même portée inter-nicks.

---

### `Mount` / `UMount`
Monte/démonte les archives via FUSE.  
**Le dépôt ne peut pas être sauvegardé tant qu'il est monté.**

```bash
borgHelper -c Mount -n mon-serveur               # toutes les archives
borgHelper -c Mount -n mon-serveur -b last       # dernière archive
borgHelper -c Mount -n mon-serveur -b archive-id
borgHelper -c UMount -n mon-serveur
```

---

### `Key`
Exporte la clef du dépôt en format papier.

```bash
borgHelper -c Key -n mon-serveur
borgHelper -c Key -n ALL
```

---

### `DelBkp`
Supprime une archive précise. **Opération destructive.**

```bash
borgHelper -c DelBkp -n mon-serveur -b archive-id
```

`-b last` est refusé (nom exact attendu, code 2) ; depuis 1.0.206 un nom d'archive qui contient « last » est accepté
(avant : refusé).

Archive **absente du dépôt** (1.0.220 ; avant : code 0, rien dit, `borg compact` lancé quand même) :
`[ERREUR] <nick> : archive absente du dépôt : <nom>`, **code 1**, pas de `borg compact` — un `cron` qui supprime une archive
inexistante le voit ; les bases sont tout de même rapprochées (une archive supprimée hors borgHelper, encore listée, en est retirée). Le nom est littéral : `-b '{hostname}-x'` ne vise jamais l'archive que borg
désignerait par ce marqueur.

Opération prioritaire (1.0.142) : un `Index` en cours se met en pause, comme pour `Prune`.

L'archive supprimée quitte aussitôt les bases (rapports, historique, explorateur) : même rapprochement qu'après
`Prune` (1.0.145 ; avant, il fallait attendre le prochain `Index`). Si un autre Bkp, Restore ou Prune tourne sur le même
dépôt, ou si le rapprochement échoue (avertissement, jamais un échec de `DelBkp`), il est fait au prochain `Index`.

### Dépôt absent ou borg en échec (1.0.172)

`DiffBkp`, `Restore`, `Mount`, `Key`, `DelBkp`, `Prune` : dépôt local introuvable (disque démonté, chemin faux) ->
`<nick>: ⚠ dépôt absent (<BORG_REPO>)`, code 2, borg jamais lancé, aucune base créée (comme `Report`, 1.0.167) ; autre
échec de borg (passphrase, ssh, dépôt distant) -> `<nick>: borg <commande> a échoué : <message de borg>`, code 2 (DelBkp,
Prune, Mount : code de borg ; Restore avec `-b` : « nick: borg export-tar a échoué : … » en mode sûr (1.0.214, code 2), « nick: borg
extract a échoué : … » avec `--fidele` (depuis 1.0.175) ; code 1 de borg = avertissement,
Key et Mount affichent leur résultat). `DiffBkp -j` : `{"error": "…"}` seul sur stdout. `BORG_REPO` avec marqueur borg
(`{hostname}`…) : jamais dit absent (Report compris). Avant : trace Python (DiffBkp, Restore sans
`-b`, Mount `-b last`), dictionnaire brut (DelBkp, Prune, Mount), rien du tout et code 0 (Key). `Key` et `Prune` sur
plusieurs nicks : code de sortie = le pire des nicks.
Plantage de borg (1.0.174) : le message donne l'exception (`… a échoué : Local Exception; ValueError: …`), sans la trace
ni le bandeau `Platform:`/`Borg:`… de borg. 1.0.175 : à **chaque** site — Restore (`-w`, `-W`, tar), ListPerms, Bkp, Umount,
Login (`key import`), Init (code de borg : dépôt existant -> 2), DiffBkp et Index (`borg diff`) ; en code 0/1, les lignes de
borg restent affichées (trace réduite, bandeau écarté). Erreur SQLite réelle d'un lecteur (base corrompue, verrouillée au-delà
du délai) : `[ERREUR] SQLite error (<base>): …` sur stderr, sortie partielle ; base absente : silencieux. **Code 1 (1.0.178)** :
Search, FileHist, TreeHist, TreeFind, DuIdx, IdxTop, DiffTop, ArchiveHistory, RepoHistory, CacheInfo, LstBkp, LstBkpFls
sortent en **1** quand ils ont rencontré une erreur SQLite réelle, un nick arrêté parmi plusieurs (base occupée, passphrase
absente…) ou un chemin illisible — données des autres nicks et lignes partielles toujours affichées (en-tête de base altéré :
`DbTamperError`, code 2 ; LstBkpFls sur un chemin illisible : 3) ; `-j` : l'erreur est dans
le JSON **et** sur stderr (avant : code 0, JSON seul) ; LstBkp/LstBkpFls : message `[ERREUR]` au lieu d'une trace Python.
Status, Bkp, Index, Prune, Restore, DiffBkp : codes inchangés (Status : code 1 d'un nick en erreur depuis 1.0.193, voir
[`Status`](#status)). **1.0.200** : même ligne `[ERREUR] SQLite error (<base>): …` pour les lectures dont l'échec fait
seulement refaire du travail — archive déjà dans le snapshot, statistiques d'archive connues (Index, Bkp), état de
construction, marqueurs de `db_meta` (Index, Status) — une fois par base et par processus ; les marqueurs de `db_meta`, relus
en boucle par borgHelperWWW, ont leur propre marque : une ligne par épisode d'erreur (une lecture réussie, une base ou une
table absente le terminent). Travail refait comme avant, codes d'Index et de Bkp inchangés (Status : code 1, sa règle
depuis 1.0.193 pour toute `[ERREUR]` d'un lecteur — fantôme dont `db_meta` est illisible) ; avant : muet ; table absente :
toujours silencieux. Snapshot dont l'état est illisible : Index le saute sans rien supprimer, il est refait à un Index
suivant (avant : snapshot valide supprimé puis refait). Base supprimée pendant une de ces lectures ou pendant la mise à jour
de schéma d'un lecteur (après son ouverture) : lue comme absente, sans message ni code 1 (avant : « [ERREUR] SQLite error …
disk I/O error » ; « DB corrompue … Supprimez le fichier », code 1, pour la mise à jour de schéma).
**1.0.179** : « Index vide pour X — lancez Index »
(nick jamais indexé) est un `[WARN]` (code 0 ; avant : marqué `[ERREUR]` en code 0) ; quand une lecture a échoué, Search,
FileHist et DuIdx disent « Aucun résultat dans les bases lisibles (erreurs ci-dessus). » (et équivalents) au lieu de
« Aucun résultat. » (DuIdx `-j` : `{}`, inchangé) ; RepoHistory/ArchiveHistory sur un dossier de cache non traversable :
l'erreur réelle et code 1, texte comme `-j` (avant : « diff.db absent » ou « disponible via -j », code 0) ; ArchiveHistory :
une base en migration, sans passphrase ou à l'en-tête altéré pendant la lecture des comptes de modifications est dite (avant :
comptes vides, code 0) ; Report (et `-o`) : ligne du nick gardée, Modifs « — », `[ERREUR] <nick>: comptes de modifications
illisibles — …` et code 1 (décision de l'utilisateur ; avant : « — » en code 0).
Report en ligne : `borg prune --dry-run` en échec -> récupérable « — » (JSON `null`) et `[WARN] … récupérable inconnu`. Login
(CLI, `POST /login`) : nom de serveur/nick — lettres, chiffres, `.`, `_`, `-`, ni `ALL` ni `DEFAULT` (code 2 / 400).
**Code 1 de borg (avertissement) — 1.0.176** : sur les lectures (Index, Report, DiffBkp, Mount `-b last`, Restore/ListPerms sans
`-b`, CacheClean, rapprochement après Prune/DelBkp), sortie utilisée et avertissements affichés
`[WARN] <nick>: borg <commande> : <ligne>` (stderr, 5 lignes au plus puis leur nombre), code de la commande inchangé ; DelBkp
en code 1 : archive supprimée, compact et rapprochement faits, code 0 (avant : « a échoué ») ; Prune : `borg prune`/`borg compact`
en code 1 -> avertissements, code 0 (avant : compact « a échoué », code 1). Code ≥ 2, borg tué, ou code 1 sans sortie là où une
sortie est attendue (`borg diff` de DiffBkp, snapshot) : échec. Restore, ListPerms, Mount, Key, Init, Umount, Login : code de borg.
Codes **hérités** de borg (0, 1, 2 et plus) : depuis 1.0.195, demandés à chaque borg lancé (`BORG_EXIT_CODES=legacy` ; borg
distant d'un Bkp tiré (`SSH_REMFO` ou `BKP_PULL = direct`) : par `SendEnv BORG_*`, seulement si son sshd l'accepte, ou dans la commande distante avec
`SSH_ENV = commande`, 1.0.213) — défensif côté CLI (la variable
n'y arrivait que par un wrapper `BORG_EXE` ou l'environnement distant) : borg 1.4 en codes modernes (avertissements 100-127,
erreurs 3-99) donne les mêmes résultats et codes que borg 1.2. **Bkp** : `borg create` tué (OOM, `kill`)
ou en code 2 sans ligne ERROR -> `[ERREUR] <nick>: borg create a échoué : …`, code 2, `bkp_status` « error » (avant : succès).
Lecteurs annexes (1.0.176) : notifications du watcher, alerte « en retard », Restore/ListPerms sans `-b`, IdxTop/DiffTop,
RepoHistory/ArchiveHistory `-j` — même `[ERREUR] SQLite error` ; DiffBkp sur une base illisible : `[ERREUR] … non vérifiable`,
code 2, rien calculé (une paire réinsérée doublait ses lignes).

---

### `Init`
Initialise un nouveau dépôt borg (chiffrement `repokey`).

```bash
borgHelper -c Init -n mon-serveur
```

---

### `Index`
Indexe les diffs entre archives consécutives dans `diff.db`.  
Incrémental — paires déjà traitées ignorées. Met à jour le snapshot de la dernière archive à la fin.

```bash
borgHelper -c Index -n mon-serveur           # diffs + snapshot
borgHelper -c Index -n ALL
borgHelper -c Index -n mon-serveur -F        # force la réindexation complète
borgHelper -c Index -n mon-serveur -S        # snapshot seul
borgHelper -c Index -n mon-serveur -S -F     # force le snapshot seul (borg list complet)
borgHelper -c Index -n mon-serveur -A <archive>  # indexe uniquement la paire terminant par <archive>
borgHelper -c Index -n ALL -t 20m            # tranche de 20 min par nick (ligne cron conseillée, horaire)
borgHelper -c Index -n mon-serveur -T diff -b 2026-09-01   # diffs seuls, archives depuis le 1er septembre
borgHelper -c Index -n mon-serveur --rebuild -t 20m        # reconstruction dans un fichier fantôme (1.0.143)
```

| Option | Description |
|--------|-------------|
| `-F` | Supprime et recalcule toutes les paires existantes (snapshot : force `borg list` complet) |
| `-S` | Snapshot seul — indexe uniquement le listing de la dernière archive |
| `-A <archive>` | Restreint l'indexation à la paire dont `archive_new` correspond à `<archive>` |
| `-t <durée>` | Tranche (1.0.141) : budget par nick — `90`, `90s`, `5m`, `1h` |
| `-T <natures>` | Tranche : parmi `stats,snap,diff` (défaut : les trois) |
| `--rebuild` | Reconstruction dans un fichier fantôme (1.0.143) : tranche qui crée ou poursuit `<diff.db>.rebuild` ; avec `-F`, repart de zéro |
| `-b` / `-B` | Tranche : période — nom d'archive, date `AAAA-MM-JJ[THH:MM:SS]` (borne haute : toute la journée incluse) ou `ALL` (sans borne) ; toute autre valeur est refusée — restreint stats et diffs |

**Index par tranches** (borgHelper ≥ 1.0.141) : `-t`, `-T`, `-b` ou `-B` (jamais avec `-F`, `-S` ou `-A`)
construisent ou complètent la base par petits morceaux, pensés pour une ligne cron. Ordre (1.0.146) : snapshot de la
dernière archive (explorable dès la première tranche), statistiques des archives (un `borg info` par archive, la plus
récente d'abord), puis diffs du plus récent au plus ancien. À l'échéance, le `borg` en cours est tué et son morceau
jeté ; les morceaux finis ne sont jamais refaits : le lancement suivant reprend. La tranche tourne en priorité basse
(`nice` 10, `ionice` idle). Choisir un budget qui couvre le `borg list` du début de chaque tranche, puis le snapshot
de la dernière archive (un `borg list` complet de l'archive la première fois : c'est la première unité, rien d'autre
n'avance tant qu'il ne tient pas dans le budget), un `borg info` ou un `borg diff` de deux archives consécutives,
sinon rien n'aboutit (un avertissement le signale). L'avancement (`partielle` / `terminée`, paires,
statistiques, snapshot) s'affiche en fin de tranche et dans `Status`. `-S` passe aussi par le verrou et la pause.

**Reconstruction dans un fichier fantôme** (borgHelper ≥ 1.0.143) : `Index --rebuild` reconstruit la base d'un nick
dans `<conf>-<nick>-diff.db.rebuild` (même `CACHE_DIR`, `0600`) pendant que l'ancienne base reste servie — CLI et
borgHelperWWW continuent de lire l'ancienne, sans changement. Il lance une première tranche (`-t` facultatif) ; ensuite,
toute tranche (`Index` avec `-t`, `-T`, `-b` ou `-B`, comme la ligne cron conseillée `Index -n ALL -t 20m`) fait d'abord l'incrémental de la base servie, puis avance le
fantôme avec le budget restant, dans le même ordre (snapshot, statistiques, diffs récents d'abord), puis, en dernier
(1.0.207), les snapshots des archives plus anciennes que la rétention garde. Quand il est
complet, il remplace la base servie d'un coup, après avoir vérifié par un `borg list` que rien n'est arrivé entre-temps.
Un Bkp, Restore, Prune ou Report met la reconstruction en pause comme tout Index ; pendant la bascule, il l'annule
(base servie intacte, fantôme gardé, nouvel essai à la tranche suivante). L'Index sans option et celui de fin de Bkp ne
touchent jamais au fantôme : une ligne cron `Index` **sans option** ne fait pas avancer la reconstruction.

```bash
borgHelper -c Index -n mon-serveur --rebuild -t 20m   # démarre (ou poursuit)
# cron existant, inchangé : 0 * * * * borgHelper -c Index -n ALL -t 20m   -> poursuit puis bascule
borgHelper -c Index -n mon-serveur --rebuild -F       # jette le fantôme et repart de zéro
borgHelper -c Status -n mon-serveur                   # « Reconstruction (fantôme) en cours : 3/6 paires… »
```

- Refusé (code 3, rien créé) : moins de 2,2 × la taille de la base servie de libre (le fantôme, puis le WAL de la
  bascule), `diff.db` partagée entre plusieurs nicks par `DB_NAME` (la supprimer puis relancer `Index`), base en cours
  de `DbEncrypt`/`DbDecrypt`, base servie ou son en-tête illisible. Pendant une tranche ordinaire, le même refus laisse
  la base servie avancer et affiche « reconstruction suspendue ».
- `borg list` vide (`GLOB_ARCH` erroné, dépôt vidé) : le fantôme n'est ni avancé ni basculé.
- Rapprochement de la base servie reporté pendant la tranche : le fantôme avance mais ne bascule pas — « `<nick>: bascule
  reportée (rapprochement de la base servie reporté) — fantôme gardé, nouvel essai à la prochaine tranche` » (1.0.202).
  Cas reportés : base servie occupée par un autre processus, opération prioritaire en cours, `borg list` du dépôt entier
  en échec ou interrompu, figeage des lignes de graphique en échec. Une base servie occupée reporte même sans archive
  disparue, son état étant inconnu ; les autres cas ne se présentent que lorsqu'il y a quelque chose à retirer, une
  archive supprimée hors borgHelper par exemple. Une `history.db` illisible ou corrompue fait échouer le figeage : pas de
  bascule tant qu'elle n'est pas réparée, les valeurs des archives disparues restant dans la base servie. À l'inverse, une
  base servie illisible, corrompue ou chiffrée sans clé ne reporte jamais : la reconstruction est là pour la remplacer.
  La tranche suivante fige d'abord les archives disparues, avec leurs valeurs, puis bascule. Avant 1.0.202, la bascule
  perdait ces lignes.
- Tranche limitée par `-T` ou `-b/-B` (une borne autre que `ALL`) : le fantôme n'avance que dans ces limites ; il ne
  devient complet et ne bascule que lorsque le reste a été couvert (par d'autres tranches, limitées ou non). Un
  avertissement le signale (1.0.148). La ligne cron conseillée n'a pas de limite.
- Base chiffrée : le fantôme reprend l'en-tête de la base servie (même clé). Un `DbEncrypt`/`DbDecrypt`/`DbRekey`
  lancé entre deux tranches fait jeter le fantôme, qui repart de zéro.
- `IDX_EXCLUDE`/`IDX_INCLUDE` : déjà appliqués par `Index` ; la purge d'`IdxPurge` passe aussi sur le fantôme juste
  avant la bascule (lignes indexées avant un changement de motif).
- Abandonner : hors de tout `Index` en cours, supprimer `<diff.db>.rebuild` et ses `-wal`/`-shm` (jamais servis) ; un
  fantôme supprimé pendant une tranche est abandonné par celle-ci. Base servie absente : `--rebuild` la construit
  directement, sans fantôme.
- Snapshots (1.0.207) : la reconstruction refait le snapshot de chaque archive que la rétention garde (`IDX_SNAP_KEEP`,
  défaut : somme des `KEEP_*`, sinon 10 — les mêmes archives que la purge des snapshots garde), avec les règles `IDX_*`
  actuelles, en dernier dans l'ordre de la tranche : snapshot de la dernière archive, statistiques, diffs, puis snapshots
  des archives anciennes de la plus récente à la plus ancienne (un `borg list` complet par archive ; `-T snap` les
  comprend, `-T stats`/`diff` non ; `-b/-B` les restreint comme les statistiques). À l'échéance, le `borg list` en cours
  est tué et rien n'est écrit pour cette archive ; les archives déjà faites ne sont jamais refaites. Tant qu'il en
  manque, le fantôme reste partiel : pas de bascule, `Status` « Reconstruction (fantôme) en cours », `snapshot: false`
  dans `Status -j` ; la ligne de fin de tranche les compte (« snapshots 2/5 »). Même chose pour la construction directe
  d'une base absente par `--rebuild` (`Status` : « Construction partielle : …, snapshot à faire »), poursuivie par tout
  `Index` de la base (`-t`, sans option ; jamais l'Index d'un Bkp, qui ne la déclare pas complète non plus) jusqu'à ce
  qu'elle soit complète ; pendant qu'un fantôme existe, seul le fantôme fait ces snapshots (tout Index). Marqueur
  illisible : `[WARN]`, ni snapshots anciens ni état de construction écrit jusqu'au prochain Index ; marqueur non écrit :
  `[ERREUR]`, construction arrêtée. `borg list` d'une archive
  ancienne tué hors échéance (signal, code 143 d'un SIGTERM, code 1 sans sortie) ou en échec (erreur de borg) : snapshots
  anciens arrêtés pour la tranche, nouvel essai à la suivante ; au 3e échec ou arrêt consécutif de la même archive (même
  nom, même date), elle est sautée sans bloquer la bascule : « `[WARN] <nick>: snapshot de <archive> sauté pour cette
  reconstruction (3e échec ou arrêt consécutif de borg list : <cause>) — Index --rebuild -F pour la reprendre de zéro` »
  (`DB_NAME` partagé, où `-F` est refusé : « supprimer la base puis relancer Index --rebuild … »). `Index --rebuild -F`
  repart d'un fantôme neuf et réessaie toutes les archives. L'échéance de la tranche ne compte jamais. `IDX_SNAP_KEEP`
  Un snapshot non gardé après son unité ou une erreur d'`indexsnap` comptent comme un échec. `IDX_SNAP_KEEP`
  ou `KEEP_*` invalide : un `[ERREUR]`, snapshots anciens et purge sautés (diffs et statistiques faits), reconstruction
  jamais complète tant qu'il n'est pas corrigé. Avant 1.0.207, seule la dernière archive retrouvait son snapshot : `LstBkpFls -b <archive
  ancienne>` n'avait plus rien, et le choix d'archive de `Restore` sans `-b` (dernière archive de la base qui contient le
  fichier) lit ces mêmes snapshots.
  L'`Index` sans `--rebuild` est inchangé (snapshot de la dernière archive). `history.db` (mesures) n'est jamais touchée.

**`DIFF_KEEP`** (corrigé en 1.0.141, pour tout Index) : seules les N paires les plus récentes sont calculées et gardées.
Avant, chaque Index recalculait les paires purgées au précédent, et la paire gardée changeait d'un Index à l'autre.
Avant 1.0.140, cette purge laissait les exclus (`diff_excluded_stats`) de la paire retirée : Report, ArchiveHistory et IdxTop
(qui somment les exclus du nick sans regarder les paires) en tiraient des comptages partiels (`files_added: 7` au lieu de
`null`, « Exclus » d'IdxTop gonflés, archive listée dans « Inchangés par archive »), et `DiffTop -b <paire purgée>` affichait ses
exclus. Depuis 1.0.201, l'Index retire ces exclus orphelins : les comptages sont corrigés au prochain Index (les commandes de
lecture, elles, ne retirent rien). Lecture seule s'il n'y en a pas ; base occupée, illisible ou chiffrée sans clé :
`[WARN] <nick>: exclus orphelins (paires purgées avant 1.0.140) non retirés (…) — nouvel essai au prochain Index`, l'Index
continue.

Types d'événements : `added`, `removed`, `modified`, `C` (permissions), `B` (lien cassé), `T` (type changé).

**Statistiques des graphiques** (borgHelper ≥ 1.0.114) : chaque `Index` — y compris `NOIDX=1` (les
chemins ne sont alors pas indexés) ou moins de 2 archives — met aussi à jour les données des
graphiques d'évolution de borgHelperWWW :
- statistiques des archives qui n'en ont pas encore (archives antérieures à cette fonctionnalité, ou
  créées hors borgHelper) — `borg info` n'est lancé que s'il en manque (`-F` : toutes). Pour ces
  archives, la taille dédupliquée est celle d'aujourd'hui (données propres à l'archive), pas celle
  mesurée lors de sa création ;
- un point de taille du dépôt (`op='index'`), seulement si elle a changé depuis le dernier point
  (jamais de doublon juste après un `Bkp`).

Le snapshot (`-S`) est **incrémental par défaut** : si un snapshot précédent et le diff correspondant existent, il en part, retire les chemins supprimés et relit par `borg list` chaque chemin changé (ajouté, modifié, droits, propriétaire, date, changement de type — 1.0.164 ; avant, seuls les ajouts étaient relus). Fallback vers `borg list` complet si : pas de snapshot précédent, diff absent, > 5 000 chemins changés, ou erreur borg. `-F` force le `borg list` complet.

**Un snapshot par archive, exact (1.0.164)** : chaque archive garde la taille, la date, le type, les droits et le
propriétaire qu'avaient ses fichiers — un fichier inchangé n'est stocké qu'une fois pour toutes les archives où il est
identique. Avant, une seule ligne par chemin, mise à jour à chaque snapshot : `LstBkpFls`, `Search`, `FileHist` ou
`DuIdx` sur une archive plus ancienne lisaient l'état actuel d'un chemin encore présent (ils lisent la vue par archive). La base passe au schéma 11
automatiquement (mesuré : 3 s pour un million de chemins, sans passphrase) ; les snapshots déjà faits gardent leurs valeurs partagées, seuls
les suivants sont exacts. Un borgHelper antérieur à 1.0.164 refuse ensuite la base (la supprimer et relancer `Index`
pour revenir en arrière). En base chiffrée, le snapshot incrémental perdait les fichiers ajoutés (corrigé).

**Archives supprimées hors borgHelper** (1.0.140) : chaque `Index` rapproche les bases de la liste `borg list` qu'il
obtient déjà (un `borg list` du dépôt entier en plus seulement pour un nick à `GLOB_ARCH` dont une archive manque, voir
Périmètre ci-dessous). Une archive disparue du dépôt — `borg prune`/`borg delete` bruts, `DelBkp` —
est retirée des diffs, snapshots, statistiques et mesures : `TreeHist`, `FileHist`,
`Search` et la restauration ne la proposent plus. Sa ligne de graphique est d'abord figée dans `history.db`, pour que
les graphiques par archive couvrent `STATS_RETENTION_MONTHS` (13 mois) même avec une rétention d'archives de quelques
semaines. Une liste d'archives vide (`GLOB_ARCH` erroné, dépôt vidé) ne retire rien et affiche un avertissement.
Relevé du dépôt entier (1.0.229) : chaque `Index` (NOIDX compris : ces données sont celles de la page Dépôt, pas de l'index de chemins) fait aussi, après son travail propre, UN `borg list` du dépôt entier sans motif (coût : un `borg list` de plus) et range
nom, date et commentaire de chaque archive dans la `history.db` du nick (support de la future page Dépôt) ; les archives hors de tout `GLOB_ARCH`
du rc sont mesurées par un `borg info` chacune (au plus 20 par appel, reprises sans borg d'un autre nick du même rc, jamais dans un Index de fin de Bkp ;
les archives d'un nick d'un AUTRE rc sur le même dépôt comptent comme étrangères et sont mesurées aussi). Un relevé en échec n'échoue pas l'Index et ne
retire rien. Nouvelle ligne de sortie de l'Index (relayée par borgHelperWWW) : `<nick>: tailles de N archive(s) hors GLOB_ARCH enregistrées (page Dépôt)`.
`Storage -j` : chaque dépôt porte `repo_key` (empreinte du dépôt, 24 hexa).
Aucune écriture quand rien n'a disparu. Le premier `Index` de 1.0.140 retire aussi, une fois, les lignes de diff
orphelines laissées par l'ancien nettoyage (archive du milieu supprimée : doublons, archive absente proposée).

**Périmètre du nick** (1.0.146) : `GLOB_ARCH` désigne les archives de la machine dans un dépôt que plusieurs machines
peuvent partager. Une archive sortie du motif mais encore présente dans le dépôt appartient à une autre machine : elle
quitte la base du nick (diffs, snapshots, statistiques ; reconstruits si l'on revient à l'ancien motif) **sans aucune
écriture dans `history.db`** — ni ligne de graphique figée, ni mesure retirée (« N archive(s) hors GLOB_ARCH (autre
machine) retirée(s) de la base — history.db inchangée »). Pour les distinguer d'une vraie disparition, un `borg list`
du dépôt entier est lancé, seulement quand une archive a quitté la liste filtrée (et jamais pour un nick sans
`GLOB_ARCH`) ; s'il échoue ou est interrompu, le rapprochement est reporté. Les lignes figées à tort avant 1.0.146
restent en place.
⚠️ Restreindre ou renommer `GLOB_ARCH` au point d'exclure des archives de **ce** nick les traite aussi en « autre
machine » : elles quittent ses rapports et ses graphiques sans y être figées, leurs mesures restent dans `history.db`
(message « connue(s) seulement par leurs mesures… GLOB_ARCH exclut-il des archives de ce nick ? », et un `borg list`
complet à chaque passe tant que le motif les exclut). Revenir à l'ancien motif les reconstruit.
`Index` ne compacte jamais `diff.db` : si le dépôt est élagué par `borg prune` hors borgHelper, lancer `IdxPurge` de
temps en temps pour rendre la place libérée (le `Prune` de borgHelper compacte lui-même).

> **Pause et reprise automatiques** (1.0.141) : si `Bkp`, `Restore`, `Prune` ou `Report` démarre pendant `Index`
> (quelle que soit l'étape : diffs, statistiques, snapshot), le `borg` en cours est tué et `Index` se met en pause en
> une seconde environ (quelques secondes si une écriture SQL est en cours) — l'opération prioritaire ne l'attend plus. Il attend la fin de l'opération (Index de fin de Bkp
> compris), puis reprend seul là où il en était : ce qui était fini est gardé, la nouvelle archive est prise en compte.
> Un seul `Index` à la fois par dépôt : un second (un cron, par exemple) s'arrête aussitôt avec « Index déjà en cours ».
> Une tranche (`-t`) compte la pause dans son budget et sort à l'échéance ; le cron suivant reprend.
> Depuis 1.0.145, les `borg diff` en cours sont arrêtés par SIGTERM (borg rend lui-même son verrou de dépôt), SIGKILL
> après 5 s seulement (1.0.180 : 5 s pour que borg ET son arbre sortent, puis SIGKILL de l'arbre restant et attente de sa fin —
> une tranche peut ainsi dépasser son budget d'environ 20 s au plus ; 1.0.181 : un borg diff tué au SIGKILL est dit,
> `[WARN] <nick>: borg diff <a> → <b> arrêté par SIGKILL — verrou de dépôt possiblement resté` ; un borg diff lancé alors que
> l'arrêt était déjà demandé voit sa sortie lue pendant l'attente : il sort proprement au SIGTERM au lieu de finir au SIGKILL,
> et ses `_MEI*` sont retirés) ; plus aucun `borg break-lock`, qui cassait aussi le verrou d'un `borg create` externe, d'un
> `borg mount` ou d'un autre hôte. L'Index attend la fin de **toutes** les opérations prioritaires du dépôt : un
> Restore qui finit pendant un Bkp ne le fait plus reprendre à côté du Bkp.

**Code de sortie** (1.0.145) : le pire rendu sur les nicks traités — `0` (fini, rien à faire, Index déjà en cours,
échéance, pause), `1` (erreur : période `-b`/`-B` refusée…), `2` (`borg list` en échec ou dépôt local absent, 1.0.175 :
avant 1), `3` (`--rebuild` refusé). Une
ligne cron voit donc une tranche qui n'a pas pu démarrer. Un `borg diff` ou `borg info` en échec au milieu d'une passe
reste un avertissement (unité refaite au passage suivant), sans changer le code. Plusieurs nicks (`-n a,b`, `ALL`, 1.0.176) :
un nick qui s'arrête (base corrompue, exception) n'empêche plus les suivants — son message, son `index_last`, code = le pire.
Base d'index illisible (verrou au-delà du délai, 1.0.176) : la paire est laissée à la passe suivante, jamais recalculée en double.

**Résultat du dernier Index** (1.0.149) : après chaque nick, `Index` écrit son résultat dans
`CACHE_DIR/<conf>-<nick>-index-last.json` (0600) : `outcome` (`ok`, `error`, `refused`, `busy` = « Index déjà en
cours », `deadline` = échéance atteinte pendant l'attente), `code`, heures de début et de fin (ISO avec décalage),
`via` (`http` pour un Index lancé par `POST /index`, sinon `cli`) et les dernières lignes d'erreur. `code` = code de
sortie du processus (1.0.177 : erreur de base chiffrée 2, borg tué par le signal N 256−N, SIGKILL 247, Ctrl-C 130 ; avant : 1 et le code négatif). Seul le dernier
passage est gardé, mais un `busy`/`deadline` reporte l'échec précédent (`last_failure`) jusqu'au prochain `ok` ;
fichier jetable. L'Index de fin de Bkp n'écrit rien. borgHelperWWW le montre (`GET /access`, badge « ⚠ Index en échec ») : un Index cron ou détaché en
échec n'est plus invisible.

---

### `Search`
Cherche par nom de fichier dans l'index des diffs et dans le snapshot.

```bash
borgHelper -c Search -f passwd -n mon-serveur
borgHelper -c Search -f '*.conf' -n ALL
borgHelper -c Search -f 'etc/nginx*' -n mon-serveur   # chemins de l'index sans / initial
borgHelper -c Search -f passwd -n mon-serveur -j   # JSON : {nick:[{date,archive,type,path,size_before,size_after},...]}
```

Plage : `-b <archive>` (depuis), `-B <archive>` (jusqu'à), `-b ALL` (tout), sans les deux (dernière paire).

Le motif porte sur le chemin complet ; sans `*`/`?`, sous-chaîne implicite. La comparaison ignore la casse des lettres ASCII
(`%`/`_` restent des jokers LIKE) ; résultats triés par date puis par chemin (ordre octet UTF-8).

Plusieurs nicks (1.0.167 ; même règle pour `FileHist`, `TreeHist`, `TreeFind`, `DuIdx`, `IdxTop`, `DiffTop`) : un nick
dont la base est inutilisable (passphrase fausse ou absente, base illisible, migration de chiffrement en cours, schéma
plus récent) n'arrête plus la commande — ligne `[ERREUR]` sur stderr avec le message réel, `{nick: {"error": "…"}}`
en JSON (DuIdx : totaux des autres nicks seulement, l'échec n'est que sur stderr), code 1 (1.0.178 ; avant : 0, y compris
quand l'autre nick répond « Index vide »). Nick seul, ou tous en échec : comme avant (erreur du premier nick, code 2 pour
une base chiffrée inutilisable).

---

### `FileHist`
Historique complet des changements pour un chemin exact.

```bash
borgHelper -c FileHist -f /etc/nginx/nginx.conf -n mon-serveur
borgHelper -c FileHist -f /var/lib/postgresql -n ALL
borgHelper -c FileHist -f /etc/nginx/nginx.conf -n mon-serveur -j   # JSON : {nick:[{date,archive_before,archive_after,type,size_before,size_after},...]}
```

`-f` est une égalité exacte, sensible à la casse ; un `/` initial/final ou un `//` interne est normalisé avant comparaison
(`FileHist -f /etc/passwd` et `FileHist -f etc/passwd` trouvent la même entrée).

---

### `TreeHist`
Contenu **direct** d'un répertoire (racine entière si `-f` omis) — jamais le contenu d'un
sous-répertoire — en **un seul tableau** : le répertoire courant lui-même apparaît en `.`, puis ses
enfants immédiats. Liste **toujours l'intégralité** du contenu (dernier snapshot indexé), comme un
`ls` enrichi, y compris les entrées sans événement dans la plage demandée (présentes, inchangées) —
plus les enfants directs supprimés depuis mais toujours récupérables (voir plus bas).

Colonnes : `nom`, `genre` (répertoire / fichier / lien symbolique / fifo / socket / périph. bloc ou
caractère — type réel stocké par borg), `droits` (ls-style, ex. `drwxr-xr-x`), `propriétaire`
(`user:group (uid:gid)`, ex. `root:root (0:0)`) — **droits et propriétaire sont le dernier état connu**,
pas forcément celui de l'archive sélectionnée dans `-b`/`-B` (sauf archive épinglée avec son snapshot, voir plus bas) —, type d'événement
(`added`/`modified`/`removed`/…), archive, date. `aucun événement dans la plage` si l'entrée n'a pas
bougé sur la période demandée ; genre/droits/propriétaire `inconnu (réindexer)`/`—` si l'entrée a été
snapshotée avant l'ajout de ces colonnes — réindexer (`Index -F -S`) pour les peupler.

**Un sous-répertoire affiche un événement dès qu'un changement a eu lieu n'importe où dans sa
sous-arborescence** (fichier ajouté/modifié/supprimé à n'importe quelle profondeur en dessous) — sans en
lister le détail (pas de contenu de sous-répertoire, juste les types/archives/dates distincts concernés).
Un fichier, lui, n'affiche que ses propres événements.

`added`/`removed` sur un répertoire ne concernent **que son entrée à lui** (ex. `added directory` /
`removed directory` quand il est réellement créé/supprimé). Un mouvement interne quelconque — même un
simple `added` ou `removed` d'un fichier niché en dessous — remonte en `modified` générique, jamais en
`added`/`removed` emprunté à un descendant.

Pour descendre dans un sous-répertoire, relancer `TreeHist` avec `-f` pointant dessus.

**Lecture (depuis 1.0.222, story 126)** : un clic ne lit que le dossier demandé — ses enfants directs sont trouvés par saut d'index dans le
snapshot, sans parcourir l'archive entière (sur une archive de 791 000 entrées : à chaud 0,2-0,5 s au lieu de 5-7 s ; à froid 40 Mo lus au plus au lieu de 1,1 Go et plus) ; `FileHist`
lit une recherche par archive snapshotée. Sorties inchangées. En `-j`, la variable d'environnement `BORGHELPERC_JSON_COMPACT=1` (posée par borgHelperWWW) donne un JSON
sur une ligne, sans indentation (même contenu) ; sans elle, ou avec une autre valeur, la sortie reste indentée. Détail : TECHNICAL « Exploration par saut d'index ».

**Archive épinglée (`-b X -B X`, bouton « Explorer » d'une archive de l'UI ; depuis 1.0.219)** : la vue d'une archive montre le
**contenu de cette archive** quand son snapshot est en base (`IDX_SNAP_KEEP` dernières archives) : entrées, type, droits et
propriétaire de X (champ JSON `archive` = X ; texte : « (snapshot X) ») ; une entrée ajoutée après X n'y figure pas, une entrée
supprimée après X y est présente (avec les événements de X), et seule une entrée dont le dernier événement **à la date de X** est une
suppression y est marquée supprimée. Avant 1.0.219 la vue listait le contenu du **dernier** snapshot filtré par la date de X : les ajouts
postérieurs s'affichaient comme présents, les suppressions postérieures comme « supprimées ». Archive X **sans** snapshot en base
(au-delà de `IDX_SNAP_KEEP`) : **aucune liste, aucun borg** — message `contenu de X non indexé — snapshots gardés : les N derniers
(IDX_SNAP_KEEP) ; LstBkpFls / Restore pour le lire` (texte ; JSON `{"error": …}`, comme « aucun snapshot »). Archive X **inconnue de l'index**
(sauvegarde récente que l'Index n'a pas encore vue, ou faute de frappe) : `X pas encore indexée — lancez Index (ou attendez l'Index de fin de Bkp)` — même texte
pour une archive connue (`archive_stats`, `diff_index`) mais sans snapshot **plus récente que le dernier snapshot** (ou quand il n'y en a aucun) : elle n'est pas
encore indexée, elle n'est pas sortie de la rétention ; une archive connue **plus ancienne** que le dernier snapshot garde le message `IDX_SNAP_KEEP`. Snapshot présent mais
date de X introuvable (`archive_snapshot`, `archive_stats` et `diff_index` sans date) : `date de X inconnue — relancer Index`. Les événements de la vue
épinglée sont ceux de la paire dont X est l'archive récente (`archive_new = X`) : la plus ancienne archive n'en a aucun.

**Préfixe (`-f`) sensible à la casse et littéral** (depuis 1.0.101, aussi pour `TreeFind -f`, `DuIdx -f 'préfixe/*'`,
`IdxPurge -x préfixe`) : `-f /Etc` ne trouve pas `/etc`, et `%`/`_` n'y sont pas des jokers (un dossier `a%b` n'inclut jamais
son frère `aXYZb`). Auparavant la comparaison ignorait la casse ASCII.

**Base chiffrée — vérification limitée au niveau affiché** (depuis 1.0.121) : `TreeHist` ne décode, et donc ne
vérifie, que le répertoire listé et ses enfants directs, plus chaque chemin de toute la sous-arborescence —
l'explorateur ne paie plus le coût d'un sous-arbre entier pour afficher quelques entrées. Une altération de la
base sur un chemin plus profond n'est signalée qu'en descendant jusqu'à lui (ou par `TreeFind`/`Search`, qui
vérifient tout). Sans effet sur une base non chiffrée.

**Fichiers/répertoires supprimés** : les enfants directs supprimés depuis (mais toujours
récupérables — l'archive de dernière présence existe encore) apparaissent aussi, marqués
distinctement (colonne `type`=`supprimé`, colonne `archive`=archive à restaurer). Un répertoire
entièrement supprimé reste explorable : `TreeHist` dessus affiche son ancien contenu au lieu d'une
erreur. Un chemin réajouté depuis sa suppression réapparaît normalement, sans marque. JSON (`-j`) :
ces entrées portent `"deleted":true,"last_seen_archive":"<archive>"` en plus des clés habituelles
(`mode`/`owner` à `null` ; `genre`/`is_dir` = vrai type — répertoire, lien symbolique, fifo, périphérique — depuis
1.0.126, auparavant seuls les fichiers supprimés apparaissaient) ; les entrées non
supprimées gardent une forme JSON strictement inchangée.

**Changements entre deux sauvegardes (`-X`, depuis 1.0.133)** : seules les entrées qui ont changé **après** `-b` (exclue :
c'est l'état de départ) et **jusqu'à** `-B` (incluse) — fichier ajouté, modifié ou supprimé (type réel : fichier,
répertoire, lien, fifo…), répertoire dès qu'un changement a eu lieu n'importe où en dessous. Une entrée supprimée dans la
plage est marquée `supprimé` (JSON : `deleted`, `last_seen_archive` = archive à restaurer). Sans `-b` : depuis le début ;
sans `-B` : jusqu'à la dernière archive. Source : l'index des différences (`Index`) — une paire non indexée n'y figure pas.

```bash
borgHelper -c TreeHist -n mon-serveur                        # contenu direct de la racine
borgHelper -c TreeHist -f /etc -n mon-serveur -b srv-2026-09-01 -B srv-2026-09-27 -X   # ce qui a changé sous /etc
borgHelper -c TreeHist -f /etc -n mon-serveur -b ALL          # contenu direct de /etc, tout l'historique
borgHelper -c TreeHist -f /var/lib/docker -n ALL -b ALL
```

Plage : `-b <archive>` (depuis), `-B <archive>` (jusqu'à), `-b ALL` (tout), sans les deux (dernière
paire indexée seulement — comme `Search`). Une entrée présente mais sans événement dans cette plage
affiche `aucun événement dans la plage` plutôt que d'être omise. La détection des entrées
**supprimées** est indépendante de `-b`/`-B` — la garantie de récupérabilité ne dépend pas de la plage
consultée, elle apparaît identiquement quel que soit `-b`/`-B`.

Genre/droits/propriétaire `inconnu (réindexer)`/`—` : entrée snapshotée avant l'ajout des colonnes
`type`/`mode`/`owner`. Se répare tout seul au **prochain `Bkp`** (indexation automatique activée) :
`IndexSnap` détecte une colonne manquante et force un resnapshot complet cette fois-là (message
« type/mode/propriétaire manquant… auto-réparation »), puis revient à l'incrémental normal ensuite. Pour
forcer immédiatement sans attendre un backup : `Index -F -S`.

---

### `TreeFind`
Recherche **récursive par nom** (pas le chemin complet) sous un préfixe (racine entière si omis), dans
le **dernier snapshot connu** — comme `TreeHist`, mais récursif et filtré par motif — plus les chemins
supprimés depuis mais toujours récupérables (voir plus bas ; c'est le seul historique consulté, pas
un remplacement de `Search`).

```bash
borgHelper -c TreeFind -n mon-serveur -m '*.log'                   # toute l'arborescence
borgHelper -c TreeFind -n mon-serveur -f /var/log -m 'error*'      # sous un préfixe précis
borgHelper -c TreeFind -n mon-serveur -m backup                    # sous-chaîne implicite (sans *)
borgHelper -c TreeFind -n mon-serveur -m '*.ko' -j                 # JSON
```

Motif minimal (`-m`) : `*` = n'importe quelle suite de caractères, `.` reste **littéral** (pas de sens
spécial) ; sans `*` (ni `?`) dans le motif, sous-chaîne implicite (comme `Search`). Comparaison sur le
**nom** de l'entrée uniquement (dernier segment du chemin), **insensible à la casse** (`casefold`,
correct aussi pour les caractères accentués — `-m 'error*'` trouve `ERROR.log` comme `Error.LOG`).

Le préfixe (`-f`) est sensible à la casse et littéral (`%`/`_` n'y sont pas des jokers) ; un `/` initial/final ou un `//`
interne est normalisé avant comparaison — voir la note dans `TreeHist` ci-dessus.

Colonnes (mode texte) : `nom`, `genre`, `chemin` (complet), `droits`, `propriétaire`, `état` — dernier
état connu, même limitation que `TreeHist`. JSON (`-j`) :
`{nick:{archive,scope,pattern,matches:[{name,full_path,parent,is_dir,genre,mode,owner}]}}` — `parent`
est le répertoire contenant l'entrée, pratique pour y naviguer directement (utilisé par l'explorateur
de l'interface web).

**Fichiers/répertoires supprimés** : recherchés récursivement sous le préfixe comme les chemins
présents (même filtre de motif), et inclus dans `matches` même s'ils ne sont plus dans le dernier
snapshot — tant qu'ils restent récupérables (archive de dernière présence encore existante). Colonne
`état` en mode texte (`supprimé (<archive>)`) ; en JSON, `"deleted":true,"last_seen_archive":"<archive>"`
en plus des clés habituelles (`mode`/`owner` à `null`).

---

### `DuIdx`
Résumé `du -sh`-like depuis le SQLite.

```bash
borgHelper -c DuIdx -n mon-serveur                         # résumé global par type
borgHelper -c DuIdx -f '*' -n mon-serveur                  # détail par répertoire racine
borgHelper -c DuIdx -f 'home/*' -n mon-serveur             # détail sous home/
borgHelper -c DuIdx -f 'home/*_old' -n mon-serveur         # seulement les home/…_old (depuis 1.0.125)
borgHelper -c DuIdx -f 'home/*/.cache' -n mon-serveur      # un .cache par utilisateur (depuis 1.0.125)
borgHelper -c DuIdx -f '*.log' -n ALL                      # résumé global sur les .log
borgHelper -c DuIdx -f '*' -s présent:desc -n mon-serveur  # trié par taille présent desc
borgHelper -c DuIdx -f '*' -j -n mon-serveur               # sortie JSON
borgHelper -c DuIdx -n mon-serveur -R                      # sortie brute, une ligne JSON par chemin
```

Le préfixe (`-f 'préfixe/*'`) est sensible à la casse et littéral (`%`/`_` n'y sont pas des jokers) ; un `/`
initial/final ou un `//` interne y est normalisé avant comparaison. **Motif groupé complet** (depuis 1.0.125) : chaque
composant du motif filtre le composant de même rang du chemin (`*` et `?` ne franchissent jamais `/`) et le
regroupement se fait à la profondeur du motif — `home/*_old`, `home/*/.cache`, `var/lib/*/data/*` sont honorés.
Auparavant, tout ce qui suivait le dernier `/*` était ignoré sans prévenir (`home/*_old` agissait comme `home/*`). Le motif de nom (`-f motif` sans `/*`) reste
insensible à la casse ASCII, comme `Search`.

`-R` (Story 1.4) : mode brut, une ligne `{chemin,type,taille}` par chemin, **jamais groupée** —
distinct de `-j` qui reste le mode groupé historique (JSON `rows`/`total` par arborescence ou par
type, format inchangé). Usage interne : `borgHelperWWW` s'en sert pour filtrer par périmètre de
chemin puis regrouper lui-même sur les seules lignes en périmètre (voir « Autorisation par
groupes » plus haut) ; utile aussi en CLI pour post-traiter les données par-chemin soi-même.

---

### `IdxTop`
Top N arborescences du `diff_index` par nombre d'entrées — diagnostic d'un `diff.db` volumineux.

```bash
borgHelper -c IdxTop -n mon-serveur           # top 20, profondeur 3
borgHelper -c IdxTop -n mon-serveur -N 10     # top 10
borgHelper -c IdxTop -n mon-serveur -p 4      # profondeur 4
borgHelper -c IdxTop -n mon-serveur -j        # sortie brute, une ligne JSON par chemin
```

| Option | Description |
|--------|-------------|
| `-N <n>` | Nombre de lignes affichées (défaut : 20) |
| `-p <n>` | Profondeur de regroupement des chemins (défaut : 3) |
| `-j` | Sortie brute (Story 1.4) : une ligne `{chemin,taille}` par chemin, **sans** regroupement/top-N ni les figures Exclus/Inchangés — `-N`/`-p` sont ignorés dans ce mode. Usage interne (`borgHelperWWW` filtre par périmètre puis regroupe/classe lui-même). |

Parcours en streaming (batchs 50 000 lignes) — fonctionne sur les grosses bases sans surcharge mémoire.

Affiche également le total des entrées **exclues** par `IDX_EXCLUDE` (stockées dans `diff_excluded_stats`) :

```
Indexés : 142 350 entrées · 1.2 GB
Exclus  :  18 200 entrées · 3.4 GB (IDX_* / IdxPurge) — +5 000 · -200 · =13 000
```

Le détail `+ajoutés · -supprimés · =modifiés` est affiché sur la même ligne. Seuls les types présents sont affichés. Les fichiers inchangés ne peuvent pas être comptés (`borg diff` ne les liste pas).

Si `IDX_EXCLUDE` est vide ou qu'aucun fichier n'a été filtré, la ligne Exclus est omise.

Affiche également les fichiers **inchangés par archive** avant le tableau :

```
Inchangés par archive :
  archive-2024-01-01 : 95 000 (97%) / 98 000 fichiers
  archive-2024-01-02 : 96 200 (96%) / 100 000 fichiers
```

Calcul : `nfiles − added_total − modified_total` (indexés + exclus). `nfiles` de borg ne compte que les fichiers ordinaires (ni répertoires, ni liens, ni fifos) : seuls les types exacts `added` et `modified` (fichiers) sont retranchés, jamais les répertoires, liens ni entrées `ctime`/`mtime` d'un répertoire (1.0.156, même calcul que DiffTop ; IdxTop cumule toutes les paires qui aboutissent à l'archive, DiffTop une seule paire — valeurs égales quand une seule paire y aboutit). Le détail « Exclus » compte toutes les entrées ; « Inchangés », seulement les fichiers. Liens physiques (1.0.211) : comptés **par inode**, comme `nfiles` — identité exacte d'après le nom principal de chaque second nom gardé dans le snapshot (décision 5) : les noms d'un même inode ne sont retranchés qu'une fois, quel que soit l'ordre du répertoire ; avant, chaque nom avait sa ligne `added`/`modified` et « Inchangés » était sous-estimé (mesuré : 10 au lieu de 11 sur 15 pour une paire modifiée). Résultat incertain (snapshot de l'archive nouvelle absent avec des ajouts ou modifications, ou de l'ancienne avec des noms gardés ; nom absent d'un snapshot présent ; version sans mode ou second nom sans nom principal valide — snapshot d'avant 1.0.211, nom principal hors du périmètre indexé ou périmé — **et** lien vu sur un chemin de la paire, ou snapshot absent et lien vu dans le nick, ou lien vu dans le nick et comptes contraires à `nfiles`) : calcul par nom de ce qui manque, marqué `~` devant le nombre (`~10 (66%) / 15 fichiers`) — jamais sur un dépôt sans lien physique ; les exclus restent comptés par nom. Un lien ou un répertoire remplacé par un fichier compte comme ajouté (1.0.163 : borg ne donne qu'un changement de `mode`, scindé à l'Index ; une paire indexée avant 1.0.163 garde sa seule ligne `mode` — ce fichier y compte comme inchangé, `Index -F` refait les paires gardées). Limites (mesurées sur borg 1.2.6) : borg signale `modified` (+0/−0) dès que le ctime d'un fichier change (droits, propriétaire, dates, même `touch -a`, nombre de liens physiques) — un tel fichier compte comme **modifié** ; tous les anciens noms d'un inode supprimés et un nouveau nom, passé maître, ajouté dans la même archive : un ajouté et un supprimé — rien ne relie ces noms sans nom gardé ; dans un inode relié à d'autres par un changement de rôle, une ligne modifiée d'un nom compte au plus un inode modifié par inode gardé. Coût (décision 6) : la correction par inode est calculée par l'Index (et donc le Bkp ; jamais par IdxPurge, décision 7) et gardée en base ; Report, IdxTop, DiffTop, ArchiveHistory et borgHelperWWW la relisent — presque le même coût qu'avant 1.0.211. Une valeur absente ou périmée (paire purgée, snapshot refait, purgé ou écrit plus tard, base reconstruite, écriture d'un binaire plus ancien) est calculée à la lecture sans être écrite jusqu'à la passe d'un `Index -n <nick>` simple (ou d'une tranche `Index -t` qui finit avant son échéance) ou celle de l'Index de fin d'un Bkp réussi (1.0.226 : sa paire d'abord, puis l'arriéré, après la reprise `index-pending`) : 15 s de calcul au plus par passe, les plus récentes d'abord ; jamais par une tranche arrivée à son échéance (aucune). Mesuré le 2026-10-21, avant les derniers correctifs de la revue et la décision 7 (`work/s88/cost/h1.out`, `h2.out`, `i1.out`, `i2.out`) : arbre de type rsnapshot (400 000 fichiers par snapshot, 80 % de liens, 570 000 lignes touchées) — Report -o, IdxTop, DiffTop, figeage : 0,55 / 1,21 / 0,46 / 0,17 s avec les valeurs gardées (1.0.209 : 0,58 / 1,12 / 0,46 / 0,13 s), 9,8 / 10,5 / 1,5 / 9,3 s à la volée ; écrivain 1,17 s par paire nouvelle, 12,74 s pour 11 (remesuré sur le code actuel, `q2.out`) ; base de 1 Go à 2 % de liens : 0,63 / 1,64 / 0,52 / 0,24 s gardées (1.0.209 : 0,59 / 1,55 / 0,50 / 0,19 s), 1,20 / 2,23 / 0,61 / 0,80 s à la volée, écrivain 0,14 s par paire, 1,65 s pour 11 (`q1.out`) ; auto-réparation : 0,04 / 0,11 s (attributs NULL) plus, une fois après la mise à jour, 0,32 / 0,14 s (seconds noms du snapshot précédent non marqué). Seules les archives présentes dans `archive_stats` (avec `nfiles` non nul) et dans `diff_index` ou ses exclus sont affichées.

---

### `RepoHistory` / `ArchiveHistory`
Historique brut, colonnes brutes, pour un seul nick à la fois avec `-j` — destiné à l'API (`borgHelperWWW`
`/repohistory`/`/archivehistory`), source des graphiques d'évolution des sauvegardes. Aucune métrique
dérivée (gain Prune, % dédup) n'est calculée ici — uniquement les valeurs telles que stockées.

```bash
borgHelper -c RepoHistory -n mon-serveur -j       # historique repo_stats (taille du dépôt), JSON brut
borgHelper -c ArchiveHistory -n mon-serveur -j    # historique archive_stats (par archive), JSON brut
```

| Option | Description |
|--------|-------------|
| `-n <nick>` | Avec `-j` : un seul nick — jamais `nick=a,b` ni `ALL` sur plusieurs nicks configurés (erreur d'arguments, code 2) ; sans `-j`, plusieurs nicks acceptés |
| `-j` | Sortie JSON `{borghelper_version,nick,rows:[...]}` (`RepoHistory` : `+ baseline`, 1.0.192) — sans `-j` : message court, pas de crash (mode texte non destiné à un usage interactif élaboré) |

`RepoHistory -j` : une ligne par événement `repo_stats` (`id`,`op` (`'bkp'|'prune'|'index'`),`unique_csize`,
`total_size`,`total_csize`,`updated_at`), ordonnées par `updated_at` croissant, `id` en départage (story 106 ; avant : par `id`). `updated_at` est en **UTC** (`datetime('now')` de
SQLite), contrairement à `archive_date` d'`ArchiveHistory` (heure locale de borg). `history.db` sans table `repo_stats` (fichier vide,
en-tête seul, vue seule) : `rows: []` (1.0.176 ; avant : `{"error": … no such table}`).
Depuis 1.0.192 : `baseline` — dernière mesure d'avant la fenêtre `STATS_RETENTION_MONTHS` (la plus récente par `updated_at`, `id` en départage — story 106), même forme
qu'une ligne de `rows`, **hors** `rows` ; `null` s'il n'y en a pas (aucune mesure, ou toutes dans la fenêtre). Depuis 1.0.231 chaque ligne porte aussi
`before_unique_csize` : `unique_csize` du dépôt mesuré **avant** `borg prune` (ligne `op='prune'` faite par 1.0.231 ou plus) ; `null` partout ailleurs (autres opérations, Prune
d'avant, mesure d'avant en échec) — gain du Prune = `before_unique_csize − unique_csize` quand elle existe. La purge à
l'écriture la garde (une seule par nick). Elle sert à chiffrer le gain d'un Prune qui ouvre la fenêtre (l'UI ne la dessine
jamais) ; rien n'est calculé côté serveur.

```json
{"borghelper_version": "1.0.192", "nick": "srv", "rows": [{"id": 9, "op": "prune", "unique_csize": 76324, "total_size": 75000,
 "total_csize": 75129, "updated_at": "2026-10-09 13:51:55"}],
 "baseline": {"id": 8, "op": "bkp", "unique_csize": 77444, "total_size": 125000, "total_csize": 125215, "updated_at": "2026-09-08 13:51:49"}}
```

`ArchiveHistory -j` : une ligne par archive de `archive_stats` (`archive`,`archive_date`,`duration`,
`original_size`,`compressed_size`,`deduplicated_size`,`nfiles`), ordonnées par `archive_date`.
Depuis 1.0.115, en plus : `files_added`/`files_modified`/`files_removed` — nombre de fichiers ajoutés,
modifiés et supprimés par rapport à l'archive précédente, même source que la colonne « Modifs » de `Report`
(fichiers exclus de l'indexation compris) ; fichiers ordinaires seulement depuis 1.0.162 (répertoires, liens et
entrées `ctime`/`mtime` de répertoires comptés avant) — les lignes figées d'archives déjà purgées gardent leurs
anciennes valeurs (série mixte sur ce passé) ; `null` si cette paire
d'archives n'est pas indexée (première archive, purgée par `DIFF_KEEP`, `NOIDX=1`, Index pas encore
passé). `files_approx` (1.0.211) : `true` quand ces comptes sont incertains (liens physiques sans snapshot : `~` de
Report), aussi figé avec la ligne d'une archive purgée ; `null` quand les comptes le sont, et pour une ligne figée avant
1.0.211 (ses comptes, par nom, sans marque) ; l'UI ne l'affiche pas. Et `changed_during_backup`/`read_errors` (1.0.117) : fichiers modifiés pendant la sauvegarde /
erreurs de lecture, relevés par le Bkp — `null` si inconnus (archive antérieure, ou statistiques
rattrapées par Index).
Depuis 1.0.165 : `borg_version` / `borg_server_version` — versions de borg relevées au Bkp (créateur de l'archive,
borg qui a reçu les données ; voir `Report`, « Version de borg ») — `null` si inconnues (archive créée hors borgHelper
ou avant 1.0.165, ligne figée).
Depuis 1.0.187 : `reconciled` (booléen) — `true` = archive d'un Bkp tué rapprochée (Index, ou début du Bkp suivant ;
versions et `changed_during_backup`/`read_errors` alors `null` : le Bkp n'a rien relevé) ; `false` = aucune marque : archive
normale ou externe, mais aussi archive rapprochée avant 1.0.187 et ligne figée (`pruned`) — `false` ne prouve pas qu'elle
ne l'a pas été.
Depuis 1.0.140 : `pruned` (booléen) sur chaque ligne. `true` = archive disparue du dépôt, ligne figée dans
`history.db` au moment de sa disparition et gardée `STATS_RETENTION_MONTHS` (graphiques sur 13 mois même avec une
rétention d'archives courte) — jamais restaurable. Pour une archive présente dont la paire précédente a été retirée
(archive précédente disparue, `DIFF_KEEP`), `files_*` reprend les comptages figés au lieu de `null`.

`diff.db` jamais indexé : `{'error':'diff.db absent pour <nick>'}`, jamais une exception (même
comportement que `IdxTop -j`). `diff.db` sans table `archive_stats` (1.0.193) : `rows` sans archive vivante — les lignes figées
(`pruned`) de `history.db` restent —, code 0, aucune ligne `[ERREUR]`, comme `RepoHistory` sans `repo_stats` (avant :
`{"error": "… no such table: archive_stats"}`). Colonne absente (schéma abîmé) : `{"error": "… no such column: …"}`, inchangé.

---

### `BkpReconcile`
Rapproche les Bkp tués (1.0.189) : même règle que l'Index (ligne `bkp_status` ouverte, aucun Bkp vivant ni `borg create`
orphelin de ce run, archive « `borgHelper run <run_id>` » -> ligne fermée en succès), sans lancer d'Index — un `borg list` par nick
qui a un candidat, aucun sinon ; ce `borg list` cède à une opération prioritaire du nick qui démarre (Bkp, Restore, Prune — comme
l'Index : nick alors non vérifié). Sans `-n` : nick = nom de la machine (comme les autres commandes) ; `-n a,b` (espaces et
doublons ignorés). Lancée par le watcher de borgHelperWWW (fin d'un Bkp tué) ; utilisable à la main ; pas d'endpoint HTTP.

```bash
borgHelper -c BkpReconcile -n mon-serveur        # texte : une ligne par ligne ouverte (fermé, absent, vivant, orphelin…)
borgHelper -c BkpReconcile -n ALL -j             # [{nick, verified, runs: {run_id: état}}]
```

États : `fermé` (archive du run écrite, ligne fermée en succès), `absent` (vérifié : aucune archive de ce run), `vivant` (Bkp
vivant), `orphelin` (son `borg create` vit encore, qu'il ait pris le verrou ou non ; environnement lisible : variable
`BORGHELPER_BKP_RUN` ; 1.0.198, environnement illisible : argv `--comment "borgHelper run <run_id>"`, create de root ou du
propriétaire du dossier du dépôt local seulement), `fin illisible`, `erreur de base`, `non fermé` (fermeture refusée, ou déjà
faite par un autre rapprochement), `non vérifié` (`borg list` en échec ou arrêté, dépôt local absent), `non vérifiable` (dépôt
distant, aucune archive de ce run et aucun `borg create` de ce run vu sur cette machine — jamais dit `absent`), `passphrase
absente` (1.0.199 : `borg list` refusé faute de passphrase — rc sans `BORG_PASSPHRASE`, passphrase donnée seulement à la requête
par `-P` ou `X-Borg-Passphrase` ; reconnu au message propre de borg, mesuré sur borg 1.2.6 (« can not acquire a passphrase »)
et 1.4.5 (« Cannot acquire a passphrase ») — un autre message retombe sur `non vérifié`, réessayé comme avant ; dépôt non
chiffré ou clé sans passphrase : jamais, le `borg list` réussit). Dépôt distant :
un `borg create` du run qui tourne ICI avec un environnement lisible (`SSH_REPO`, `ssh://…`) est dit `orphelin` ; celui qui
tourne sur une autre machine (`SSH_REMFO`, `BKP_PULL = direct`) ou sous un autre compte n'est pas vu (pas de voie argv sans
dépôt local).
Texte : une ligne « `<nick> : Bkp <8 premiers caractères du run> — <état>` » par ligne `bkp_status` ouverte (Bkp interrompu ou
vivant ; « `aucun Bkp interrompu` » sinon). Nick non vérifié : avec des lignes ouvertes, « `vérification impossible (borg list
ou dépôt) — réessayer` » en plus (1.0.199, passphrase absente : « `vérification impossible (passphrase borg absente)` », les
sources d'une passphrase étant dites par le `[WARN]`) ; sans ligne ouverte, « `<nick> : vérification impossible` » seule.
Nick inconnu du rc (faute
de frappe, ou nom de la machine sans `-n`) : refusé avant la commande en CLI (1.0.227 : `[ERREUR] <nick> : nick inconnu du rc (nicks : …)`,
code 2, voir « Nick inconnu du rc ») ; la bibliothèque garde sa ligne unique « `<nick> : nick inconnu du rc` », à sa place dans
l'ordre de la demande (aussi avec `-j`, sur stderr, code 1). Code 0 :
chaque nick vérifié ; 1 : vérification impossible (`borg list` en échec ou arrêté, dépôt local absent — `[WARN]` de borg dit ;
base illisible — `[WARN] <nick> : base illisible (…)` ; passphrase absente — `[WARN] <nick> : rapprochement impossible —
passphrase borg absente : la donner par …` qui cite `BORG_PASSPHRASE` dans le rc (ou `POST /login` de borgHelperWWW),
`BORGHELPERC_RUNTIME_PASSPHRASE` dans l'environnement du serveur, `-P` en CLI, `X-Borg-Passphrase` en HTTP, sans « réessayé » ;
à l'Index et au début d'un Bkp, même
`[WARN]` suivi de « réessayé au prochain Index » : l'Index réessaie), rc sans nick (nick inconnu du rc : code 2 en CLI, 1 en bibliothèque). Passphrase fausse
(`-P` erroné) : `non vérifié`, comme avant. `BkpReconcile -P` à la main n'avance la fin que si l'archive du run existe (ligne
fermée en succès, notifiée au passage suivant) ; s'il conclut `absent`, l'avis d'échec n'arrive qu'au délai
`BKP_STATUS_TIMEOUT` : le watcher a gardé ce run comme traité. Une ligne `absent` reste ouverte
(décision de l'utilisateur) : seul le watcher notifie l'échec ; Status et `/access` la disent interrompue jusqu'au délai
`BKP_STATUS_TIMEOUT`, et une archive de ce run arrivée ensuite (un `borg create` passé inaperçu) est encore rapprochée en succès.

### `Status`
État rapide (dernier backup connu, Bkp en cours, opération prioritaire en cours) par nick — **100%
local, jamais d'appel `borg`** (contrairement à `LstBkp`/`GetLastBkp` qui interrogent le dépôt en
direct) : rapide, fonctionne hors ligne, ne bloque jamais sur un dépôt distant injoignable.

```bash
borgHelper -c Status -n mon-serveur          # un seul nick, texte
borgHelper -c Status -n a,b                  # plusieurs nicks
borgHelper -c Status -n ALL -j               # tous les nicks configurés, JSON
```

| Option | Description |
|--------|-------------|
| `-n <nick1,nick2>` / `-n ALL` | Un ou plusieurs nicks nativement (contrairement à `RepoHistory`/`ArchiveHistory`, qui rejettent le multi-nick avec `-j`) — c'est le cas d'usage principal de `Status` |
| `-j` | Sortie JSON — toujours une **liste**, même à un seul nick : `[{nick,last_backup,bkp_running,bkp_interrupted,bkp_stale,bkp_absent,priority_op_running,build,rebuild}, ...]` — `rebuild` (1.0.143) : état du fichier fantôme (`build_state`), `null` sans reconstruction ; `bkp_pull` (1.0.216, nick à Bkp tiré construit seulement) : `{BORG_REPO,BORG_RSH}` construits pour le borg du client, ou `{error}` (refus du Bkp) ; `bkp_absent` (1.0.217) : `{attempted_at}` si le dernier Bkp fini a trouvé le client absent, sinon `null` |

En texte, en ligne de commande, une ligne finale signale les restes à nettoyer sur la machine, comme `Report`
(1.0.160 ; JSON inchangé ; jamais via borgHelperWWW) — voir [`BorgCleanup`](#borgcleanup).

Code de sortie (1.0.193) : **1** dès qu'un nick demandé finit en erreur — `last_backup` porte `error` (base illisible,
corrompue ou verrouillée au-delà du délai de 2 s des lecteurs, passphrase absente, base en migration) ou le nick a levé une exception (champ `error`) —, ou quand une lecture a dit une
erreur SQLite réelle pendant l'appel (`[ERREUR] SQLite error …` sur stderr : `history.db` corrompue ou verrouillée, par exemple —
le dernier backup reste affiché), texte comme `-j` ; la notice de nettoyage reste écrite ; l'état
de tous les nicks est toujours écrit (sorties inchangées). Sinon 0 (nick jamais indexé compris). Avant : 0 toujours — un cron
ne voyait pas une base corrompue.

Par nick :
- **Dernier backup connu** : archive + date depuis `archive_stats` (déjà indexée localement) + âge
  lisible (« il y a 3h12 ») ; « aucune archive indexée » si le nick n'a jamais été indexé. Ligne suivante (1.0.165) :
  `borg : 1.2.6` (ou `1.2.6 / srv 1.2.4`, `—`), versions relevées au Bkp de cette archive ; JSON : `last_backup`
  porte `borg_version` et `borg_server_version`. 1.0.187 : archive d'un Bkp tué rapprochée par l'Index :
  `borg : inconnue (Bkp interrompu, archive rapprochée)` ; JSON `last_backup.reconciled` (booléen ; absent, comme
  `borg_version`, quand `last_backup` porte `error`).
- **Bkp en cours** (1.0.186 : comme Report — marqueur de Bkp vivant, borg create orphelin) : Bkp vivant « Bkp en cours
  depuis HH:MM (XhYYmin) » ; marqueur sans ligne encore « Bkp en attente de l'Index depuis … » ; borgHelper tué, son `borg
  create` encore actif « Bkp interrompu (borgHelper arrêté), borg create encore actif depuis … » (1.0.198 : aussi avant qu'il
  ne tienne le verrou du dépôt ; environnement illisible : seulement un create de root ou du propriétaire du dépôt, reconnu
  par son argv — comme Report) ; ligne `bkp_status` non
  terminée sans rien de vivant « Bkp interrompu depuis … — aucun processus ; fermé au prochain Index si son archive existe »
  (dépôt distant — `hôte:chemin`, `{…}`, `SSH_REPO`, `SSH_REMFO` —, où un borg orphelin ne se voit pas : « — borgHelper
  arrêté, borg non vérifiable (dépôt distant) ; … ») — Report, lui, ne dit rien dans ce cas. Ligne d'un autre run que le Bkp
  vivant ou en attente : dite aussi, sous la sienne (1.0.196 : un Bkp vivant derrière la ligne restée ouverte d'un Bkp tué
  plus récent est « en cours », la ligne tuée « interrompu » — avant : seulement « interrompu »). Ligne `bkp_status` que le Bkp
  n'a pu écrire (1.0.196) : « Bkp en cours depuis … (suivi bkp_status indisponible) », début = date du marqueur, jamais soumis
  au délai (marqueur vivant), JSON `bkp_running.sans_suivi` `true` (`false` sinon). La ligne d'un run dont le marqueur vit
  n'est jamais « Bkp interrompu … — aucun processus » (`bkp_interrupted`, 1.0.196), même quand un autre Bkp vivant, plus
  récent, est celui affiché ; périmée SANS marqueur vivant, elle reste « Bkp sans fin … probablement interrompu » (`bkp_stale`) ; AVEC un
  marqueur vivant dont le processus est PROUVÉ un `borgHelper … Bkp` (1.0.228, décision de l'utilisateur ; un marqueur vivant d'un programme étranger reste « probablement interrompu ») c'est « Bkp en cours depuis … (au-delà du délai) », JSON `bkp_running.au_dela_du_delai`
  `true` (clé présente seulement alors), `bkp_stale` `null` — le délai ne sert plus qu'au Bkp dont le processus a disparu. Lecture
  impossible (marqueurs, base) : rien sur le Bkp. Status retire
  au passage les marqueurs de processus morts, comme Report (avant 1.0.186 : « Bkp en cours » pour toute ligne non
  terminée). Démarrée depuis plus que le délai du nick (1.0.154) et sans marqueur vivant : « Bkp sans fin depuis HH:MM (XhYYmin) — probablement
  interrompu (délai 6 h dépassé) », jamais « en cours » (date affichée au-delà de 24 h). Seule la dernière ligne du nick
  compte : un Bkp tué suivi d'autres Bkp n'est plus affiché (1.0.155 : effacé seulement par un Bkp plus récent réussi ;
  un Bkp vivant suivi d'un Bkp arrêté en échec par le verrou du dépôt reste « en cours »). Délai (1.0.155) : clé rc
  `BKP_STATUS_TIMEOUT` du nick ou de `[DEFAULT]` (secondes, ou `90s`/`5m`/`12h`), sinon la variable
  `BORGHELPERWWW_BKP_STATUS_TIMEOUT`, sinon 6 h — le même que `/access` et le watcher à condition qu'ils lisent le même
  rc (`-C` et `BORGHELPERWWW_CFGFILE`), ou que les deux rc portent la même clé. La variable se lit dans l'environnement
  de chaque processus : préférer la clé rc.
- **Opération prioritaire en cours** : si un autre processus tient le verrou prioritaire (`priority.lock.<pid>`) et qu'aucun Bkp vivant ou en attente n'est détecté (un Bkp interrompu, orphelin compris, ne la masque pas),
  « Opération prioritaire en cours (Restore, Prune ou DelBkp) » (« Bkp peut-être toujours actif, … » si un Bkp sans fin au-delà du délai, ou interrompu sur un dépôt distant, est affiché) — **ambiguïté assumée**, `priority.lock` ne
  distingue pas laquelle le tient. Si un Bkp est aussi détecté, pas de message redondant (le
  Bkp lui-même tient ce lock).
- **Bkp tiré construit** (1.0.216, `SSH_REPO_USER` — voir « Bkp tiré : `BORG_REPO` et `BORG_RSH` du client construits ») :
  `Bkp tiré, borg du client : BORG_REPO=…` puis `BORG_RSH=…`, tels que borg les recevra ; refus du Bkp : `Bkp tiré : <motif> —
  Bkp refusé` (code de sortie inchangé). Autres nicks : rien (JSON : pas de clé `bkp_pull`).
- **Bkp tiré direct** (1.0.218, `BKP_PULL = direct` — voir « Bkp tiré : trois modes ») : `Bkp tiré direct (sans tunnel), borg
  du client : BORG_REPO=<SSH_REPO>` puis `BORG_RSH=<construit>` (épinglé, `SSH_REPO_HOSTKEY`), `BORG_RSH du rc (dans la commande
  distante et en --rsh)` (valeur jamais affichée) ou `BORG_RSH : aucun (ssh du client avec sa propre config et son known_hosts)` (suivi
  de ` — SSH_REPO_KEY ignorée sans SSH_REPO_HOSTKEY` si elle est posée, ou de ` — BORG_RSH du rc ignoré (SSH_REPO_HOSTKEY posée)` quand
  `SSH_REPO_HOSTKEY` gagne sur un `BORG_RSH` du rc) ; JSON `bkp_pull: {mode: "direct", BORG_REPO, BORG_RSH
  (construit ou null), rsh: "construit"|"rc"|"client"[, ignored: ["SSH_REPO_KEY"] ou ["BORG_RSH"]]}`. Un `SSH_REPO` à identifiants ou non ssh montre
  son schéma seul (`ssh://…`), jamais le mot de passe ; `SSH_REPO_HOSTKEY` + `BORG_RSH` du rc : `construit` (le `BORG_RSH` du rc est
  ignoré). `BKP_PULL` refusée (clé d'une autre casse) : `Bkp tiré : <motif> — Bkp refusé` (JSON `{error}`). Sans `BKP_PULL` :
  comme avant.
- **Client absent** (1.0.217, Bkp tiré — voir « Bkp tiré : client absent ») : dernier Bkp fini du nick en `absent`, plus récent
  que la dernière fin succès ou échec -> « Client absent au dernier Bkp : tentative à HH:MM (XhYYmin) — client injoignable, Bkp
  reporté (pas un échec) » (JSON `bkp_absent: {attempted_at}`) ; code de sortie inchangé. Lecture impossible : rien (`null`).

En JSON : `last_backup` est `{archive,date}` ou `null` ; `bkp_running` est `{started_at,en_attente,orphelin,sans_suivi}`
(1.0.186 :
drapeaux de `bkp_en_cours` de Report ; `sans_suivi` : 1.0.196 ; avant : `{started_at}`) ou `null` ; `bkp_interrupted`
(1.0.186) est `{started_at,verifie}` pour
une ligne non terminée non périmée sans rien de vivant (`verifie` : `false` pour un dépôt distant), sinon `null` ; `bkp_stale`
(1.0.154) est `{started_at,timeout_s}` (`timeout_s` 1.0.155 : délai du nick) pour un Bkp sans fin au-delà du délai (alors `bkp_running` vaut `null`), sinon `null` ;
`priority_op_running` est un booléen brut (reflète `priority.lock`, indépendamment de `bkp_running` —
c'est au consommateur de corréler les deux, comme pour l'affichage texte). `build` (1.0.141) : état de construction
de la base, `{state:'partial'|'complete', pairs_done, pairs_total, archives_total, stats_done, snapshot, updated_at}` écrit par les
tranches d'Index ; `{state:'complete'}` pour une base jamais construite par tranches. En texte, une ligne
« Construction partielle : X/Y paires, statistiques A/B » tant qu'elle n'est pas finie ; `null` si le nick est en
erreur (champ `error`). Base chiffrée sans passphrase ou en migration (1.0.145) : `last_backup` porte l'erreur, `build`
vaut `null`, mais `bkp_running`, `rebuild` et `priority_op_running` (lisibles sans clé) restent renseignés.

---

### `Storage`
Vue par hôte de stockage (1.0.208) : les dépôts des nicks regroupés par machine qui les porte, leur taille cumulée et leur
croissance — **sans jamais lancer borg ni ssh** (mesures de `history.db`, `df` pour un dépôt local). Depuis 1.0.209 : la place
libre de chaque stockage, mesurée à la fin du dernier Bkp, et l'alerte « ⚠ stockage presque plein » (voir
[Place libre et alertes](#place-libre-et-alertes-10209)).

```bash
borgHelper -c Storage                        # tous les nicks du fichier de conf, texte
borgHelper -c Storage -n a,b -j              # JSON
```

| Option | Description |
|--------|-------------|
| `-n <nick1,nick2>` / `-n ALL` | Nicks comptés (sans `-n` : `ALL`, tous les nicks du fichier de conf — contrairement aux autres commandes) |
| `-j` | Sortie JSON sur stdout (texte : stderr) |

**Stockage d'un nick** :
- dépôt ssh (`ssh://[user@]hôte[:port]/chemin`, `[user@]hôte:chemin`, IPv6 entre crochets) : `user@hôte[:port]` — hôte en
  minuscules, port lu comme un nombre (`022` = `22`), 22 omis (comme absent). Un compte différent ou un port différent fait un autre stockage, et un utilisateur
  implicite (`nas:/r`, sans `user@`) est son propre stockage, distinct de `moi@nas` même si ssh s'y connecte sous ce compte
  (décision de l'utilisateur : le stockage est `user@hôte`) ;
- tunnel inverse (`BORG_REPO = ssh://[user@]localhost:<p>/…` avec `SSH_REMFO` qui ouvre ce port `<p>`, 22 si absent) : la
  **cible** du tunnel (`9:nas:22` -> `nas`), avec l'utilisateur du dépôt et le port de la cible (`bk@nas:2200`) — jamais
  « localhost » (une cible ou un dépôt ssh de cette machine prend son nom ; cette machine = `localhost…`, `ip6-…`, 127.0.0.0/8
  aussi en `::ffff:…` ou en forme courte `127.1`, `0.0.0.0`, `::`, point final ignoré, son nom, son nom court, et son fqdn pour
  un nom à point — le DNS inverse n'est interrogé que dans ce dernier cas, 2 s au plus) ; `SSH_REMFO` d'un autre port : dépôt ssh de cette
  machine, pas un tunnel ; `SSH_REMFO` illisible : « `tunnel non résolu (<nick>)` », propre au nick (jamais réuni à un autre) ;
- dépôt local : « `local <point de montage>` » — chemin réel (liens résolus, `~` développé), ouvert d'abord (un montage autofs
  se monte, comme pour « ⚠ dépôt absent » de Report ; dépôt absent : aucun `df`), puis `df --output=target`, par un enfant
  (`python -I`, dossier courant `/`, environnement réduit à `PATH` et `LC_ALL=C`) dans sa propre session, tué avec borgHelper ;
  seul un dossier est ouvert (un lien vers un périphérique ou un fichier n'est jamais ouvert : « `local ? (<chemin>)` », aucun
  `df`) et `df` est lancé sur ce dossier même (« `point de montage non lu (dossier inaccessible)` » s'il ne peut y entrer) : 10 s au plus par chemin, 30 s pour tout l'appel (comptées dès le premier dépôt local ;
  tous les dépôts locaux sont résolus avant toute lecture de base), groupe tué au délai, sortie relue 2 s au plus ensuite (jamais
  attendu au-delà). Ce qui a expiré n'est plus essayé pendant l'appel : le point de montage du chemin réel, ou le chemin exact
  quand le chemin réel n'a pas pu être lu (lien vers un montage figé), quand le montage est `/` ou de type autofs ; un dépôt dont
  le chemin réel tombe dessous (lien) arrête aussitôt son enfant. Si le `df` reste vivant après sa mise à mort (bloqué en état D),
  cette clé et le PID de ce `df` avec son heure de démarrage sont notés dans `CACHE_DIR` (`<préfixe du rc>-storage-df-bloque.json`,
  verrou `.lock` pris sans attendre plus de 2 s, écriture atomique ; marque relue sans suivre de lien, fichier ordinaire de
  64 Kio au plus, clés qui se réduisent à `/` écartées) : tant que ce PID vit avec la même heure de démarrage (jamais un PID
  réutilisé ; `/proc` refusé ou masqué — hidepid — : la marque est gardée tant que le PID existe), aucun appel ne relance de `df` dessous (chemin écrit et chemin réel) ; la marque disparaît avec
  lui. Un dépôt dont le montage ne répond pas : « `local ? (<chemin>)` » et l'erreur du nick « `montage <m> ne répond pas (df
  bloqué)` » (« `; marque non écrite (CACHE_DIR)` » si elle n'a pas pu être notée) ; délai coupé par la fin de l'échéance :
  « `point de montage non lu (délai de Storage épuisé)` », rien retenu ; `df` introuvable, en échec (sans `--output`, code ≠ 0)
  ou enfant impossible à lancer : « `point de montage non lu (…)` ». Montage inconnu (dépôt absent, disque démonté, marqueur
  `{…}`) : « `local ? (<chemin>)` » ; forme scp dont le chemin commence par `//` (`u@h://r`) : chemin local, comme pour borg 1 ;
- clé `STORAGE = nom` du nick (ou de `[DEFAULT]`) : ce nom, quelle que soit la forme du dépôt (une forme borg 2 y est rangée,
  citée par son seul schéma, `sftp://…`) ;
- toute forme autre que les formes strictes de borg 1 — `ssh://[user@]hôte[:port]/chemin`, `[user@]hôte:chemin` (un seul `@`,
  ni `=` ni `::`), chemin local, `file://` — : `xxx://` autre que `ssh://` (`sftp://`, `s3://`…, que borg 1 refuse aussi),
  `s3:`/`b2:` qui portent des identifiants (`s3:CLÉ:SECRET@https://…`), chaîne de connexion `rclone::…,secret=…`,
  `ssh://user:mot_de_passe@…` (borg 1 lit l'utilisateur sans « : »), `user:mot_de_passe@hôte:/r`, valeur sur plusieurs lignes
  (une ligne indentée qui suit `BORG_REPO` en fait partie pour configparser) — sans `STORAGE` : erreur du nick « `forme de BORG_REPO non reconnue (borg 2 ?) : sftp://…` » (`s3:…`, `ssh://…`) —
  le schéma seul — `ssh`, `file`, `sftp`, `s3`, `b2`, `rclone`, `http`, `https`, `rest`, `socket` ; tout autre premier mot, ou
  une valeur sur plusieurs lignes : « `…` » —, jamais l'URL ni un secret, en texte comme en JSON ; avec `STORAGE` : rangée sous ce nom, citée par son schéma
  seul, identifiée par une empreinte de l'URL sans ses identifiants (`…@` après le schéma ; `,clé=valeur` d'un `rclone:`). `s3:/r` ou `rclone:x` (sans `@`) restent des dépôts ssh
  (hôte `s3`, `rclone`), comme pour borg 1.

**Dépôt** : deux nicks sur le même `BORG_REPO` ne comptent qu'une fois (les deux sont listés) — y compris sous plusieurs
écritures du même chemin (`ssh://h/./r`, `ssh://h/~/r`, `h:r`, `h:~/r`, `h:./r` sont un même dépôt relatif au dossier personnel,
dont la racine s'écrit `ssh://h/~`, `h:~` ou `h:` ; `ssh://h/~u/r` et `h:~u/r` un même dépôt chez `u` ; `ssh://h/r`, `ssh://h//r` et `h:/r` un même dépôt absolu ; « / » doublés
et final ignorés ; dépôt local : chemin réel). Mesures d'un dépôt partagé : la dernière la plus récente, la première la plus
ancienne de ses nicks. Les chemins et étiquettes non UTF-8 sont échappés (`\xff`).

**Taille** d'un stockage = somme des dernières mesures (`unique_csize` de `repo_stats`, prises en fin de Bkp, de Prune et au
relevé d'Index ; première et dernière par date, `updated_at`) de ses dépôts distincts. **Croissance** = cette somme − somme des
premières mesures des mêmes dépôts ; **durée couverte** = de la plus ancienne première mesure à la plus récente dernière ;
**moyenne par mois** = somme des rythmes des dépôts dont les mesures couvrent au moins un jour, chacun = sa croissance / sa
propre durée, ramenée à un mois de 30,4375 jours (un dépôt mesuré depuis la veille et qui grossit vite n'est pas dilué sur la
durée d'un autre) ; `null` sans un tel dépôt. Ce n'est donc pas la croissance totale divisée par la durée couverte : dans
l'exemple ci-dessous, `r1` gagne 40 B en 90 jours (13,5 B/mois) et `r2` 300 B en 59 jours (154,8 B/mois), soit 168 B/mois, alors
que 340 B sur 90 jours donneraient 115 B/mois. La première mesure est la plus ancienne gardée par la purge de
`STATS_RETENTION_MONTHS` (elle garde la plus récente des mesures expirées). Dépôt jamais mesuré : listé, taille « — ».

Texte : une ligne par stockage, une par dépôt :

```
backup@nas — 3 dépôts, taille 1.44 KB, croissance +340.00 B depuis le 2026-01-01 (90 j ; +168.00 B/mois)
  backup@nas:/r2 [sC] : 1.30 KB (mesurée le 2026-04-01)
  backup@nas:/r3 [sN] : — (aucune mesure)
  backup@nas:r1 [sA, sB] : 140.00 B (mesurée le 2026-04-01)
```

JSON (tailles en octets, dates UTC de `repo_stats`) :

```json
{"borghelper_version": "1.0.208", "storages": [{"storage": "backup@nas", "named": false, "nicks": ["sA", "sB", "sC"],
  "repos": [{"repo": "backup@nas:r1", "repo_id": "backup@nas|r1", "kind": "ssh", "named": false, "nicks": ["sA", "sB"],
             "size": 140, "measured_at": "2026-04-01 00:00:00", "first_size": 100, "first_at": "2026-01-01 00:00:00",
             "repo_key": "3f2a9c1d7e5b4a60c8d1e2f3"}, …],
  "measured_repos": 2, "size": 1440, "first_size": 1100, "growth": 340, "first_at": "2026-01-01 00:00:00",
  "last_at": "2026-04-01 00:00:00", "days": 90.0, "growth_per_month": 168}],
 "errors": {"srv": "BORG_REPO absent du rc"}}
```

Depuis 1.0.209, chaque dépôt porte `space` (sa dernière place mesurée, voir ci-dessous — sans étiquette ni occupation du système
de fichiers ; `null` : jamais mesuré) et `alert` (il dépasse le seuil d'un de ses nicks) ; chaque stockage, `alert` (l'un de ses dépôts) et `space` (son dépôt le plus plein). Le texte
ajoute « — ⚠ stockage presque plein » à la ligne du stockage et, sous chaque dépôt mesuré,
`    place : 92 % occupé, 150.00 GB libres, ~12 j restants (df ssh, 2026-10-20 14:03)` (ou
`    place inconnue depuis 2026-10-20 14:03 (df ssh : refusé (code 2 …)) — dernière mesure connue : …`).

`kind` : `ssh`, `tunnel` ou `local` (accès au dépôt) ; `named` : nom posé par `STORAGE` (du stockage, et de chaque dépôt) ;
`repo` : une des écritures du dépôt (la plus petite) ; `kind` `autre` : forme borg 2 rangée par `STORAGE`. Code 1 dès qu'un
nick est en erreur — inconnu du rc (`DEFAULT` et les sections `_…` compris ; bibliothèque : la CLI refuse d'abord tout nick de `-n` inconnu, code 2, 1.0.227), `BORG_REPO` absent ou de forme borg 2 sans
`STORAGE` (nick non placé), rc illisible (`*` : « `Fichier <rc> absent` », ou le type de l'erreur de lecture — `ParsingError`,
`DuplicateOptionError (clé X)`, `PermissionError (Permission denied)` —, jamais la ligne ni la valeur fautive ; aucun nick lu ;
`-n ALL` de même : développé par Storage après ce contrôle ; en CLI, depuis 1.0.212, un rc illisible arrête la commande avant
Storage — `[ERREUR] <rc> illisible, …`, code 2, voir « Codes de sortie de l'aide et des arguments » —, `*` reste la forme de la
bibliothèque), montage qui ne répond pas ou non lu, `history.db` ou `diff.db` illisible (corrompue,
verrouillée au-delà de 2 s : nick placé, sans mesure, « `diff.db illisible` » pour la seconde ; une base partagée par `DB_NAME`
n'est attendue qu'une fois par appel), mesures d'avant 1.0.139 encore dans la
`diff.db` (Storage ne migre jamais : « mesures d'avant 1.0.139 pas encore migrées … `borgHelper -c Status -n <nick>` », une
lecture ordinaire les migre) —, les autres affichés (`[ERREUR] <nick> : <message>` en texte, `errors` en JSON).

borgHelperWWW : `GET /storage` (lecture, sans `nick`) ne compte que les nicks que l'appelant peut lire (autorisation par
groupes). Droits d'un nick illisibles (`GROUPS_PATHS` devenu ambigu, section illisible) : ce nick n'est ni compté ni nommé ; la
réponse porte seulement `errors["*"]` = « `droits illisibles : un ou plusieurs nicks omis (détail : journal du serveur)` », le
nick et l'erreur vont au journal du serveur (`[WARN] /storage : …` ; erreur de lecture d'un rc : son type et son numéro de
ligne seuls, jamais la ligne), jamais une 500 ; une section dont le nom n'est pas un nick valide (`[ALL]`…) n'est jamais lancée ; plusieurs avis sur la même clé sont
réunis (`… ; …`), jamais écrasés. Mode dossier : un borgHelper par rc, une
seule vue pour tous (même dépôt servi par deux rc : compté une fois), noms `préfixe:nick` (étiquette et identité d'un
« tunnel non résolu » comprises) ; un rc en échec (délai, lancement refusé ou impossible, sortie illisible) :
`errors["<préfixe>:*"]` (mode `-C` : `errors["*"]`), la vue des autres rc gardée ; fichier de conf illisible, absent ou refusé
(rc listé par le maître compris) : de même, « `fichier de conf illisible (détail : journal du serveur)` » — avec l'autorisation par groupes, jamais le nom de ce rc : l'erreur
générique ci-dessus (ses nicks sont omis) ; nicks d'un rc lus une fois par requête. Un `?nick=` passé à `/storage` est ignoré
(jamais un 403 qui nommerait un nick). Un conseil « `borgHelper -c …` » d'une erreur
vise le rc du nick (`borgHelper -C <rc préfixe> -c Status -n <nick nu>`). UI : bloc **Stockages** au-dessus de la liste des serveurs, erreurs dessous.
**Facette F5** (borgHelperWWW ≥ 1.37.0) : la vue d'un ensemble de nicks lisibles est gardée sous l'empreinte de ces nicks (bases, rc, binaire) — 2e appel sans
relance de `borgHelper` ; elle n'est jamais gardée si elle porte une erreur (code 1, `stderr`, périmètre en erreur) ; chaque appelant a **sa** vue (l'ensemble de
SES nicks lisibles), jamais celle d'un autre ; **en mémoire seulement, 5 min** (refaite à la requête suivante) ; ensembles demandés dans les 10 dernières minutes rafraîchis en fond par le watcher
SEULEMENT quand l'empreinte de leurs nicks change (jamais de lancement sans lecteur).

### `Depot`
Archives vivantes de chaque dépôt (1.0.234, story 123b) — **sans jamais lancer borg, ssh ni df** : le relevé du dépôt entier fait à chaque Index
(`repo_archive`, 1.0.229) et les mesures des nicks. Destinée à `GET /repo` de borgHelperWWW (page Dépôt de l'UI).

```bash
borgHelper -c Depot                          # tous les nicks que -n ALL énumère (section à clé ALL exclue, comme le relevé 123a) : un dépôt par ligne (texte)
borgHelper -c Depot -n a -j                  # JSON : archives du dépôt de a, nicks du rc qui les couvrent, mesures
borgHelper -c Depot -n ALL -N a,b -j         # tous les dépôts, mesures (diff.db) des seuls nicks a et b
```

| Option | Description |
|--------|-------------|
| `-n <nick1,nick2>` / `-n ALL` | Nicks dont les dépôts sont rendus (sans `-n` : `ALL`, comme `Storage`) ; `ALL` = tous les nicks que `-n ALL` énumère (section à clé `ALL` exclue, comme le relevé 123a), mais une section à clé `ALL` se nomme (`-n sx`) ; la couverture (`covered`) est toujours calculée avec TOUS les nicks du rc |
| `-N <nicks>` | Nicks dont la `diff.db` est lue (défaut : ceux de `-n` ; `-N ''` : aucune — durée et ajoutés/modifiés/supprimés absents ; sans `-j` ni `-N` : aucune) ; un nom inconnu du rc est une erreur (comme `-n`) |
| `-j` | JSON `{borghelper_version, wild, repos:[{repo_key, scanned_at, nicks:[{nick, state, pattern, stat}], archives:[…]}], errors}` |

Un dépôt = un `repo_key` (l'empreinte de `Storage -j`). `scanned_at` : relevé le plus récent des nicks du rc qui le portent ; une archive absente de CE
relevé est retirée (revue 123a #34) ; tailles manquantes reprises d'une autre copie à `archive_time` égal. `nicks[].state` : `ok`, `encrypted` (base chiffrée,
passphrase absente du rc : jamais une exception ; ses mesures ne sont pas lues), `error` (base illisible, passphrase fausse) ; `pattern` : GLOB_ARCH développé
(`null` : couvre tout — nick sans filtre, motif ininterprétable, tunnel non résolu). Par archive : `covered_by` (nicks du rc dont le motif la couvre), `covered`
(`false` : « sans nick » dans ce rc ; `wild` : un nick du rc d'identité illisible couvre tout), `own` (mesures du premier nick mesuré qui la couvre : durée,
`files_added/modified/removed/approx`, tailles de création) et `dedup_kind` (`creation`, `today` : « unique aujourd'hui » : taille du relevé, non mesurée à la création — archive couverte ou non —, `null`).
Nick de `-n` inconnu : code 2 en CLI (code 1 par la bibliothèque, comme `-N` inconnu) ; `error` d'un nick **ou d'un nick du même dépôt** (history.db illisible : `survey_error`, nick nommé dont l'identité du dépôt est illisible) : code 1, les autres rendus. `dedup_kind` `today` : archive que le motif d'aucun nick ne couvre ; `creation` : taille de création du nick.

---


#### Place libre et alertes (1.0.209)

La place libre de chaque **dépôt** est **mesurée à la fin de chaque Bkp** du nick (après la mesure de taille du dépôt et l'Index
de fin, tous verrous rendus : un Restore, un Prune ou un Index en pause n'attend jamais la mesure ; après la fin enregistrée du
Bkp — le push de fin ne l'attend jamais, un Ctrl-C pendant elle ne change ni le résultat ni le code — et, en échec, l'alerte
`bkp_error` ; JSON de sortie imprimé ensuite — un SIGTERM pendant la mesure, arrêt systemd ou délai de borgHelperWWW, laisse
un Bkp déjà enregistré « success » sortir en 143 sans JSON) et gardée dans `history.db` (table `storage_space`,
purgée comme `repo_stats`). Storage, Report, borgHelperWWW (`/storage`) et l'UI lisent la dernière mesure : **jamais de ssh ni de
borg à l'affichage**. Source, dans cet ordre :

1. **df local** quand le dépôt est sur cette machine : dépôt local (sauf avec `SSH_REPO` ou `SSH_REMFO` : le dépôt écrit au Bkp
   n'est alors pas forcément `BORG_REPO` — borg du Bkp sur `SER_NAME` en Bkp tiré, ou borg local qui écrit `SSH_REPO`), hôte ssh qui est cette machine sur le port 22 (un autre port — redirection `-L`, conteneur, VM — est un
   autre système : mesuré par ssh), ou contre-tunnel (`SSH_REMFO` dont la cible est cette machine, port 22, ex. `8022:localhost:22`
   : le borg distant revient se connecter ici ; chemin relatif ou `~u` lu dans le dossier personnel de l'utilisateur du dépôt).
   Dossier illisible ici ou utilisateur inconnu ici (dépôt d'un autre compte) : mesuré par ssh ;
2. sinon **df par ssh** : `<BORG_RSH|ssh> -o BatchMode=yes -o ConnectTimeout=4 -o ControlMaster=no -o ControlPath=none [-p port]
   [user@]hôte "sh -c '…df --output=avail,size,used -B1 -- <chemin> 2>/dev/null || df -P -k -- <chemin>'"` (`timeout 5 df` quand
   `timeout 5 true` marche à distance ; un df bloqué sur NFS peut survivre au `timeout`, mais ssh est tué à 6 s, et avec borgHelper) — options placées juste après
   l'exécutable ssh de `BORG_RSH` (qui ne peut pas les défaire), même utilisateur, hôte et port que `BORG_REPO` (tunnel : ceux de
   sa cible), chemin cité pour le shell distant (relatif : dans le dossier personnel distant), repli `df -P` pour un df sans
   `--output` (BusyBox, FreeBSD), 6 s au plus ; un serveur borg à clé forcée (`borg serve --restrict-to-path`) le refuse en ~1 s
   (code 2) ;
3. sinon **capacité déclarée** `STORAGE_SIZE` (clé de nick ou `[DEFAULT]`, `2T`, `500G` ; base 1000, `TiB` : 1024 ; une par
   stockage — la plus petite de ses nicks — ; 0 ou illisible : `[WARN]`, écartée) : libre = capacité − taille mesurée des dépôts du
   stockage, affichée « `~` » — jamais à la place d'un df de moins de 7 jours du même dépôt, quel que soit le nick qui l'a mesuré ;
4. sinon **place inconnue**, avec la raison des sources écartées (« `df ssh : refusé (code 2 : clé à commande forcée, borg
   serve ?)` », « `df ssh : pas de réponse en 6 s` », « `STORAGE_SIZE absent` »…). Une taille de système de fichiers nulle, ou
   occupé + libre nuls (FUSE, rclone), compte comme inconnue.

`% occupé` = occupé / (occupé + libre), comme `df`. Le quota borg (`storage_quota`) n'est lu que pour un dépôt de cette machine,
dans son fichier `config` (`borg config` refuse un dépôt distant) : il borne la place (libre = min(libre, quota − taille du
dépôt), taille = min(taille, quota)) et donc l'alerte. La mesure tient dans un budget de 10 s, tout compris (nom de la machine 1 s au
plus, résolution de son propre dépôt 5 s au plus, ~1 s gardée pour Sentry) ; pire cas réel ~11 s (marque « Sentry envoyé »
0,5 s, planchers de 0,1 s des attentes SQLite) :
seules les bases des nicks du même stockage sont lues ; les autres nicks ne sont lus que par leur section du rc, leurs dépôts
locaux résolus par un enfant borné (3 s au plus, sans ouverture — jamais d'accès disque non borné dans borgHelper : un NFS figé
d'un autre nick ne bloque rien) ; `~` d'un dépôt LOCAL n'est jamais développé (borg non plus : `BORG_REPO=~/r` est le dossier
`<dossier courant>/~/r`) ; `~` d'un dépôt ssh de cette machine est le dossier du compte de connexion ; la mesure est gardée sous
l'identité résolue du dépôt (deux chemins vers le même dépôt par un lien : un seul dépôt ; mesure non résolue : la dernière
identité résolue) et sous son chemin écrit, par lequel Storage et Report la retrouvent sans rien résoudre ; attentes et écriture bornées ; elle n'en change jamais le code (erreur : `[WARN] <nick>: place du stockage non mesurée (…)`). Le JSON du Bkp la donne dans `borgHelper_storage`.

**Alerte** — par stockage, une seule pour plusieurs nicks : chaque dépôt est évalué sur sa dernière mesure avec les seuils de
chacun de ses nicks ; le stockage est en alerte dès qu'un dépôt dépasse, réarmé quand aucun ne dépasse (un second disque sous le
seuil ne réarme rien). Premier critère atteint :
- `STORAGE_ALERT` : nombre seul de 1 à 100 = % occupé (défaut `90` ; « `90%` » ou « `90%%` » aussi), ou place libre minimale
  avec unité (`50G`) ; `off` : éteint ; toute autre valeur : `[WARN]` et 90 % ;
- `STORAGE_ALERT_DAYS` : jours restants = place libre du dépôt / croissance mensuelle du stockage — celle de ses seuls dépôts
  mesurés depuis au moins 7 jours ; défaut 30 ; `0` ou `off` : éteint ; croissance nulle, négative ou inconnue : inactif.

Un nick dont tous les critères sont éteints n'est ni cité ni notifié. L'alerte part **au franchissement** : `[WARN] Stockage
backup@nas presque plein : 92 % occupé, 150.00 GB libres, ~12 j restants (df ssh, 2026-10-20 14:03) — nicks a, b` (nicks du dépôt
trop plein) sur stderr du Bkp, Sentry si `SENTRY_ALERTS` contient `storage` (ou `all` ; étiquette Sentry = identité du stockage,
jamais son étiquette ; budget de la mesure épuisé ou envoi raté : `[WARN]` une fois, envoyé à la mesure suivante ; Sentry
inutilisable — `sentry_sdk` absent, initialisation ratée — : rien gardé dû) et push par borgHelperWWW
(une fois par franchissement et par abonné, voir plus bas). Une place inconnue ne change rien ; le JSON du Bkp dit `alert` tant
que le nick est cité. Tant qu'un dépôt dépasse, « ⚠ stockage presque plein » est affiché par Storage, l'UI et Report ; une mesure devenue
inconnue montre « place inconnue depuis <date> » et la dernière mesure connue (Storage, UI, Report). État par stockage dans
`CACHE_DIR/<préfixe du rc>-storage-alert.json` (partagé par les nicks du rc ; illisible : jamais réécrit, dit).

**Report** : la colonne `reste` d'un dépôt distant (vide avant 1.0.209) donne la dernière place mesurée de son dépôt courant
(« `~1.00 TB` » si déduite de la capacité déclarée ; mesure devenue inconnue : la dernière connue suivie de « `(place inconnue
depuis <date>, dernière mesure connue du <date>)` » ; jamais mesurée ou `BORG_REPO` changé depuis : vide ; `STORAGE` renommé :
gardée). Dépôt au-dessus de son
seuil : « ` — ⚠ stockage presque plein` » dans `reste`, nick en alerte (`***`, ligne rouge en HTML) et **code 1** ; `-j` : champ
`stockage` de la ligne (`storage`, `source`, `free`, `size`, `pct`, `measured_at`, `approx`, `quota`, `unknown_since`,
`last_known`, `alert`).

### `IdxPurge`
Supprime rétroactivement des entrées de `diff_index`, purge les snapshots anciens et compacte le `diff.db`.

```bash
borgHelper -c IdxPurge -n mon-serveur -D              # dry-run selon IDX_EXCLUDE/IDX_INCLUDE
borgHelper -c IdxPurge -n mon-serveur                 # purge selon IDX_EXCLUDE/IDX_INCLUDE
borgHelper -c IdxPurge -n mon-serveur -x var/log      # purge un préfixe explicite (sans / initial : un / ne cible rien)
borgHelper -c IdxPurge -n mon-serveur -x '*/node_modules/*'  # purge un glob
```

| Option | Description |
|--------|-------------|
| `-x <pattern>` | Pattern explicite : préfixe (sensible à la casse, littéral) ou glob avec `*?[` |
| `-D` | Dry-run — affiche le volume sans supprimer |

Le préfixe (`-x`, et chaque entrée non-glob de `IDX_INCLUDE`/`IDX_EXCLUDE`) est sensible à la casse et littéral
(`%`/`_` non-jokers). **Non normalisé, contrairement aux autres commandes** : un `/` initial ne cible jamais rien (les
chemins stockés n'ont jamais de `/` initial), comportement volontairement préservé pour cette commande destructive.

Sans `-x`, lit `IDX_EXCLUDE`/`IDX_INCLUDE` depuis la configuration du nick et purge tout ce qui serait exclu à l'indexation.

**Purge automatique des snapshots :** en fin d'opération, `IdxPurge` purge aussi les snapshots (`archive_snapshot`) au-delà du seuil `IDX_SNAP_KEEP` — les plus anciens par date d'archive (1.0.207 ; avant, par nom : une dernière archive au nom plus petit était purgée aussitôt), jamais celui de la dernière archive ; un snapshot sans aucune date connue est gardé (hors compte), ainsi que celui de l'archive la plus récente connue des statistiques. Valeur invalide : `[ERREUR]`, purge des snapshots sautée, code 1. Si `IDX_SNAP_KEEP` n'est pas défini, le seuil est calculé comme `sum(KEEP_DAILY + KEEP_WEEKLY + KEEP_MONTHLY + KEEP_YEARLY + KEEP_HOURLY)`, ou 10 si aucune règle KEEP_* n'est configurée. Le dry-run `-D` affiche également les snapshots qui seraient purgés.

Les entrées supprimées rejoignent les exclus de leur paire (`diff_excluded_stats`, nombre et taille par type de changement, 1.0.154) : `modifications` de Report, ArchiveHistory et IdxTop sont inchangés par la purge (les fichiers purgés y comptent comme exclus — seule exception, un fichier `modified` dont la taille après vaut 0 compte alors sa taille avant, comme un exclu de l'Index ; 1.0.211 : l'écart entre comptes par nom et par inode des seules lignes purgées est rangé sous `added hardlink`, `modified hardlink` ou `removed hardlink`, hors comptes, tailles dans leur famille, ou ajouté au type compté (inode supprimé sans ligne) ; limite : deux noms d'un même inode séparés par le motif de purge (l'un purgé, l'autre gardé) ; la marque `~` d'une paire peut tomber avec ses dernières lignes indexées ; un binaire d'avant 1.0.211 ne compte pas ces types — ses comptes d'une paire purgée baissent d'autant ; IdxPurge ne recalcule pas la correction gardée des paires touchées — Report, IdxTop, DiffTop et ArchiveHistory la calculent à la lecture, mêmes comptes, jusqu'à ce que la refasse un `Index -n <nick>` simple (ou une tranche `Index -t` qui finit avant son échéance) ou un Bkp réussi (1.0.226, dans son Index de fin), 15 s de calcul par passe — jamais une tranche arrivée à son échéance ; mesuré, `work/s88/cost/q1.out`, `q2.out` : IdxPurge 8,4 -> 8,2 s à 2 % de liens, 5,5 -> 14,5 s sur un arbre de type rsnapshot à 80 % de liens ; lecture d'ici là : Report -o 0,43 / 0,70 s après une purge qui retire 96 % des lignes, mais 1,20 / 9,8 s — `h1.out`/`h2.out` — après une purge de peu de lignes qui touche toutes les paires), une paire entièrement vidée n'est pas prise pour une paire vide à tort, et DiffTop comme IdxTop affichent encore ses exclus (« IDX_* / IdxPurge », 1.0.155 pour IdxTop : plus de « diff_index vide » s'il reste des exclus). Détail des exclus par familles, comme Report (1.0.155) : `+` tous les ajouts (fichiers, répertoires, liens…), `-` toutes les suppressions, `=` tout le reste (`modified`, `changed link`, `mode`…) — la somme vaut le total.

Limite (bases d'avant 1.0.116 seulement, mesurée en 1.0.202) : une paire écrite sans tailles par un Bkp d'avant 1.0.116
puis entièrement vidée par `IdxPurge -x` garde ses exclus avec une taille 0 — lue par IdxTop, DiffTop et la moitié
« taille » des `modifications` de Report et ArchiveHistory ; elle n'est jamais refaite — la refaire ferait revenir les
entrées que `-x` a purgées.

Après suppression, `IdxPurge` recalcule `diff_indexed_pairs.entry_count` et compacte le fichier via `VACUUM INTO` (dans le même répertoire, évite les problèmes de `/tmp` plein). Si le compactage échoue ou est reporté, les entrées sont quand même supprimées (message `[WARN] compactage impossible` ou `[WARN] compactage reporté : <raison>`) ; relancer `IdxPurge` plus tard, ou la procédure manuelle de LIBRARY.md.

Le compactage laisse la base en mode WAL (1.0.137) et ne remplace plus jamais le fichier sous les processus qui l'ont ouvert (1.0.138) : il est reporté, base intacte, si un Bkp/Restore/Prune est en cours ou démarre, si la base est modifiée pendant la copie, ou si elle reste verrouillée en écriture par un autre processus. Pendant la recopie finale (bascule, mesurée sur le SSD NVMe
du poste de test : 699 Mo en 5,5 s), les autres écrivains de `diff.db` attendent : depuis 1.0.205, Index,
DbEncrypt, DbDecrypt et DbRekey attendent jusqu'à 60 s (les écritures de Bkp et DiffBkp réessaient jusqu'à 300 s) au lieu
d'échouer en « database is locked » au bout de 5 s ; exceptions voulues, sans perte : la révision des paires vides et le retrait
des exclus orphelins de l'Index n'attendent que 2 s, puis sont reportés à l'Index suivant ([WARN]) ; une commande de lecture qui
ferait en passant une mise à jour de schéma n'attend que 2 s, ne l'écrit pas et lit la base telle quelle ; le contrôle périodique de la vue par
borgHelperWWW n'attend que 2 s et réessaie à sa passe suivante, sans message (à la 3e passe verrouillée de suite pour un
nick : son `[WARN]` habituel « contrôle de schéma impossible », une fois). Si une base est
momentanément verrouillée par un autre processus,
borgHelper affiche `[ERREUR] DB occupée : … réessayer plus tard (ne PAS supprimer le fichier)`. Seul `[ERREUR] DB corrompue : …` invite
à supprimer le fichier pour reconstruire. Supprimée pendant qu'un Index, un Bkp ou borgHelperWWW la tenait encore ouverte,
une `diff.db` ou une `cache.db` ne peut pas être recréée tout de suite : `[ERREUR] DB : … recréée alors qu'un autre processus tenait encore
l'ancienne ouverte` (1.0.169) — attendre la fin de ce processus, puis relancer ; ne rien supprimer de plus.

**Conseil de fin (story 112) :** `IdxPurge` ne recalcule pas lui-même les comptes par inode des paires touchées (leurs valeurs
gardées deviennent périmées : Report et IdxTop les calculent à la volée, plus lentement sur un dépôt à beaucoup de liens physiques,
jusqu'à un `Index -n <nick>` simple ou un Bkp réussi (1.0.226) — pas une tranche à échéance — qui les refait). Si CETTE purge (lignes de `diff_index`
ou snapshots) a rendu périmée au moins une valeur gardée, sa **dernière ligne**, par nick, est :
`  <nick>: lancer Index pour recalculer les comptes (borgHelper -c Index -n <nick>)`. Rien en `-D`, rien quand il n'y a rien à purger,
rien si les valeurs périmées l'étaient déjà avant la purge, rien dans la purge interne d'une reconstruction (`Index --rebuild`). Avec
borgHelperWWW, `POST /idxpurge` relaie cette ligne telle quelle dans le `stderr` de sa réponse (l'UI l'affiche).

> **Workflow recommandé :**  
> `IdxTop` → identifier les arborescences volumineuses → ajouter à `IDX_EXCLUDE` dans borghelperrc → `IdxPurge` (sans `-x`) pour purger l'historique existant.

---

### `DiffTop`
Top N arborescences par nombre de changements sur une paire d'archives — diagnostic rapide après un backup.

```bash
borgHelper -c DiffTop -n mon-serveur                         # top 10, profondeur 3, dernière paire indexée
borgHelper -c DiffTop -n mon-serveur -N 5                    # top 5
borgHelper -c DiffTop -n mon-serveur -p 4                    # profondeur 4
borgHelper -c DiffTop -n mon-serveur -b archive-old,archive-new  # paire explicite
borgHelper -c DiffTop -n mon-serveur -j                      # sortie brute, une ligne JSON par chemin
```

| Option | Description |
|--------|-------------|
| `-N <n>` | Nombre de lignes affichées (défaut : 10) |
| `-p <n>` | Profondeur de regroupement (défaut : 3) |
| `-b <old,new>` | Paire d'archives explicite (défaut : dernière paire indexée) |
| `-j` | Sortie brute (Story 1.4) : une ligne `{chemin,type,taille_avant,taille_apres}` par chemin, **sans** regroupement/top-N ni les figures Exclus/Inchangés — `-N`/`-p` sont ignorés dans ce mode. Usage interne (`borgHelperWWW` filtre par périmètre puis regroupe/classe lui-même). |

Colonnes : `total (nb+%)` · `+nb` · `+taille` · `-nb` · `-taille` · `=nb` · `taille`.  
Trié par total. Source : `diff_index` — aucun appel borg, résultat immédiat si la paire est indexée.

Affiche également le total des entrées **exclues** par `IDX_EXCLUDE` pour cette paire, avec détail `+ajoutés · -supprimés · =modifiés` sur la même ligne.

Affiche enfin le nombre de fichiers **inchangés**, calculé depuis les index :

```
Indexés  : 3 200 changements · 450 MB
Exclus   :   800 entrées · 1.2 GB (IDX_* / IdxPurge) — +300 · -50 · =450
Inchangés: 96 000 (97%) sur 99 500 fichiers dans archive-new
```

Calcul : `nfiles_new − added_total − modified_total` (indexés + exclus), en fichiers ordinaires comme `nfiles` : types exacts `added` et `modified` seulement (1.0.156 ; avant, les répertoires ajoutés, liens changés et entrées `ctime` de répertoires indexés étaient aussi retranchés — « Inchangés » sous-estimé, et différent d'IdxTop). Le tableau et le détail des exclus comptent toutes les entrées ; « Inchangés », seulement les fichiers. Mêmes règles qu'IdxTop (1.0.211 : liens physiques par inode, `~` devant le nombre quand le résultat est incertain ; fichier dont le ctime change compté modifié ; paire indexée avant 1.0.163 : un fichier qui remplace un lien ou un répertoire y compte comme inchangé). Ligne omise si `archive_stats` ne contient pas `nfiles` pour l'archive cible.

---

### `DbEncrypt` / `DbDecrypt`

Chiffre (ou déchiffre) les chemins d'un `diff.db` réel, en place, table par table (`snapshot_file` puis
`diff_index` — `archive_snapshot` n'a pas de colonne `path` propre, rien à y migrer directement), par lots
transactionnels reprenables après interruption. `cache.db` est purgé et recréé directement dans le mode
cible (jamais migré ligne à ligne : c'est un cache, reconstructible par un simple appel borg).

```bash
borgHelper -c DbEncrypt -n mon-serveur -D    # dry-run : tables/lignes/espace, rien changé
borgHelper -c DbEncrypt -n mon-serveur -y    # exécution réelle
borgHelper -c DbDecrypt -n mon-serveur -D    # symétrique
borgHelper -c DbDecrypt -n mon-serveur -y
```

| Option | Description |
|--------|-------------|
| `-D` | Dry-run — rapporte les tables/lignes/espace estimé, ne change rien (1.0.171 : pas même une migration de schéma ; base ancienne lue telle quelle, « ? » pour une table pas encore créée ; base corrompue, occupée ou d'un schéma plus récent : même arrêt qu'avec `-y`. Limite : des trames WAL d'un processus tué sont reportées par SQLite à la fermeture, contenu identique) |
| `-y` | Exécute réellement (convention `IdxPurge` : ni `-D` ni `-y` → refus explicite, rien changé) |

`DbEncrypt` refuse (code de sortie non nul, rien changé) si `DB_ENCRYPT=false` pour ce nick, si une opération
est déjà en cours (`Bkp`/`Restore`/`Report`/`Index`), ou si l'espace disque libre est insuffisant. `DbDecrypt`
n'a pas ce contrôle `DB_ENCRYPT` : déchiffrer reste toujours permis. Une migration interrompue (crash, kill)
reprend automatiquement au point où elle s'est arrêtée au prochain lancement de la **même** commande sur le
même nick — la DEK n'est jamais régénérée, aucune ligne n'est perdue ni dupliquée. Avant le tout dernier
commit, un échantillon de lignes migrées est relu et son aller-retour vérifié ; le commit final n'a lieu
qu'après cette validation. Erreur SQLite pendant la migration (1.0.212 : verrou tenu par un autre processus au-delà du délai,
disque plein, E/S), code 2 comme les autres arrêts de DbEncrypt/DbDecrypt — avant : trace Python, code 1 :

- pendant les lots (diff.db tenue au-delà de 60 s entre deux lots) : `[ERREUR] <nick>: OperationalError: database is locked —
  DbEncrypt interrompu, aucun lot partiel écrit : relancer DbEncrypt -y pour reprendre au dernier lot validé` ; chaque lot
  (lignes et curseur) est une transaction, la relance reprend au curseur ;
- diff.db tenue **avant** le départ (au-delà de 60 s) : `[ERREUR] <nick>: DbModeError: <nick>: en-tête verrouillé (database is
  locked) — relancer`, rien changé (comme avant 1.0.212) ; autre erreur SQLite à l'ouverture, à la lecture de l'en-tête ou aux
  comptes avant le départ : `[ERREUR] <nick>: OperationalError: … — DbEncrypt non commencé, rien changé : relancer DbEncrypt` ;
  base corrompue ou occupée trouvée par le contrôle de schéma : message `DB corrompue` / `DB occupée`, **code 1** (inchangé) ;
- phase cache.db (diff.db déjà dans le mode cible, cache.db tenue au-delà de 5 s, aussi sur les relances « déjà chiffrée » et
  diff.db absente) : `[ERREUR] <nick>: OperationalError: database is locked — DbEncrypt interrompu, diff.db déjà chiffrée (siv1),
  cache.db pas encore dans le mode cible : relancer DbEncrypt -y pour reprendre`.

### `DbRekey`

Ré-enveloppe la DEK existante d'un `diff.db` chiffré avec une nouvelle KEK (nouveau sel, nouveau nonce, `DB_KDF`
courant du nick) — **aucune ligne de donnée n'est touchée** (opération quasi instantanée, même sur une grosse base).

```bash
borgHelper -c DbRekey -n mon-serveur -y
```

Refuse (rien changé) si la base n'est pas déjà `siv1` (rien à re-clé). Ce n'est **pas** un mécanisme de
changement de `BORG_PASSPHRASE` — voir la note sur `DbRekey` plus haut ([Chiffrement des bases](#fichier-de-configuration)).
`borgHelperWWW` ≥ 1.26.4 prend en compte un `DbRekey`, `DbEncrypt` ou `DbDecrypt` exécuté en CLI **sans
redémarrage** (il relit l'en-tête de chiffrement de la base à chaque usage). Versions antérieures : redémarrer son
process — faute de quoi, après un `DbEncrypt`, son cache de périmètre continuait d'écrire ce nick en clair.

### `history.db` : la seule base à sauvegarder (1.0.139)

Chaque nick a trois bases dans `CACHE_DIR` : `cache.db` et `diff.db` se reconstruisent depuis le dépôt borg (on peut
les supprimer), mais `<conf>-<nick>-history.db` garde ce qu'aucun appel borg ne redonne : l'historique des tailles du
dépôt (graphiques, gain de Prune), le suivi des sauvegardes (notifications) et, par archive, les compteurs C/E et la
taille dédupliquée mesurés au Bkp, et (1.0.140) les lignes de graphique figées des archives disparues. Elle est créée
automatiquement à la mise à jour (migration depuis `diff.db`).

- **La sauvegarder** : `CACHE_DIR` (par défaut `~/.cache/borghelper`) est souvent exclu des sauvegardes. Copie cohérente
  (WAL compris) : `python3 -c 'import sqlite3,sys; sqlite3.connect(sys.argv[1]).execute("VACUUM INTO ?",(sys.argv[2],))' <history.db> <copie>`.
- **Pas de retour arrière** : une `diff.db` migrée est refusée par les versions antérieures. Arrêter les anciens
  processus (Bkp, borgHelperWWW) avant la mise à jour ; pour revenir en arrière, restaurer une copie de `diff.db`
  d'avant la mise à jour (les mesures écrites depuis dans `history.db` seront ignorées par l'ancienne version).
- `history.db` est toujours en clair (aucun nom de fichier) ; `RepoHistory` la lit donc même sans passphrase.

### `DbStatus`

```bash
borgHelper -c DbStatus -n mon-serveur
borgHelper -c DbStatus -n ALL
```

Affiche le mode (`plain`/`siv1`/`migrating`) de `cache.db` et de `diff.db` pour chaque nick, puis `history.db`
(toujours `plain` : elle ne contient aucun chemin). Ne lit que
l'en-tête (`db_meta.enc_header`) : aucune passphrase n'est nécessaire pour simplement connaître le mode d'une
base chiffrée. Si une base reste `plain` alors que `DB_ENCRYPT` est actif et qu'une passphrase est
disponible, avertit (comme `_open_db`, une fois par base et par invocation) et cite la commande `DbEncrypt`.
Base inexistante, vide ou sans table : `absent` ; base corrompue, verrouillée ou sans droits : `illisible (<erreur SQLite>)`
(1.0.171, `history.db` comprise). Code de sortie 0 dans tous les cas (affichage d'état).

### `BorgCleanup`

```bash
borgHelper -c BorgCleanup                    # aperçu : rien n'est supprimé
borgHelper -c BorgCleanup -D                 # aperçu explicite (comme IdxPurge -D) ; l'emporte sur -y
borgHelper -c BorgCleanup -y                 # retire entrées borg (sécurité, cache) et fichiers régénérables
borgHelper -c BorgCleanup -y --keys --history   # retire aussi les clés et les historiques mesurés
```

Avec `-y`, confirmation lue sur l'entrée standard : « o » pour supprimer ; avec `--keys` ou `--history`, taper en plus
« oui » (perte définitive). Sans réponse (entrée fermée, cron) : rien supprimé, code 2. Question et bilan comptent en
**éléments** (1.0.162) : une entrée borg (sécurité et cache d'un même dépôt), un fichier borgHelper ; clés et historiques
à part — ex. « Supprimer 9 élément(s) » puis « 9 élément(s) retiré(s) », ou « 2 élément(s) retiré(s) (+ 2 clé(s),
1 historique(s)) ». Une entrée déjà réduite à sa clé (ou à son entrée de dépôt non chiffré) ne compte qu'avec `--keys`.

Restes laissés sur la machine (1.0.160), repérés **sans appel `borg`** et **seulement supprimés par cette commande,
avec `-y`** — jamais par `borgHelperWWW` ni l'interface :

- **borg**, dans le dossier personnel de l'utilisateur qui lance borgHelper (celui qu'utilise borg lancé par
  borgHelper, sans `HOME`) : entrées `~/.config/borg/security/<id>` et caches `~/.cache/borg/<id>` d'un dépôt
  **local** dont le chemin n'existe plus et qu'aucun `BORG_REPO` du rc ne désigne (un disque démonté configuré n'est
  jamais proposé ; un chemin inaccessible compte comme présent ; un dépôt distant, jamais). Les clés
  `~/.config/borg/keys` de ces dépôts (mode keyfile) sont listées à part : **leur suppression est irréversible** (le
  dépôt, s'il existe encore ailleurs, devient illisible) — seulement avec `--keys` ; sans `--keys`, l'entrée qui porte
  l'emplacement du dépôt est gardée avec la clé.
- **borg, ancien dépôt recréé au même chemin** (1.0.161) : entrée d'un dépôt local **présent** (configuré ou non) dont
  l'identifiant n'est plus celui du dépôt qui s'y trouve (`id` de la section `[repository]` de `<dépôt>/config`, lu sans
  borg). Listée à part dans l'aperçu (« disque en rotation ? »), **jamais dans la notice** (deux disques montés tour à
  tour au même chemin la rallumeraient à chaque rotation). Config absente, illisible, sans identifiant valide ou qui ne
  répond pas en 2 s : jamais proposée. L'identifiant est relu juste avant la suppression : ancien disque remis
  entre-temps, dépôt parti ou illisible, gardé. Un disque en rotation chiffré monté à ce chemin retrouve seul son entrée
  et son cache (borg les recrée ; coût : resynchronisation du cache) ; **sa clé (mode keyfile), si elle est retirée
  avec `--keys`, est perdue** : dépôt illisible.
- **Dépôt non chiffré** (1.0.161 ; `key-type` 2 `none`, 6 et 7 `authenticated`) : sans son entrée de sécurité, borg
  lancé sans terminal (cron) **refuse** ce dépôt s'il existe encore (« Do you want to continue? [yN] Aborting », code 2 ;
  mesuré, borg 1.2.6). L'entrée est donc gardée comme une clé : `-y` ne retire que son cache (sans effet mesuré), puis
  elle sort de la notice ; retirée seulement avec `-y --keys` et « oui ».
- **borgHelper**, dans `CACHE_DIR` : bases, `index-last.json`, `prune-last.json` et verrous morts de nicks retirés du rc — seulement si
  **aucun** nick actuel ne les produit (dépôts et `DB_NAME` partagés gardés ; verrou tenu par un processus vivant
  jamais proposé, ni aucun fichier de ce nick tant que le verrou vit). `history.db` (historique mesuré, non
  régénérable) : seulement avec `--history`. rc sans nick ou illisible : rien proposé.

Chaque emplacement et chaque verrou sont revérifiés juste avant la suppression (dépôt réapparu, verrou repris :
gardés). Un chemin inaccessible, ou dont l'état ne répond pas en 2 s (montage réseau bloqué), compte comme présent.
Code 1 si une suppression échoue. `Status`, `Report` (texte, CLI) et l'interface (bandeau sur la page des serveurs)
signalent ces restes ; une entrée réduite à une clé gardée (et à ce qui porte son emplacement) n'y est plus comptée,
mais reste dans l'aperçu.

Variables d'environnement : `BORGHELPERC_CLEANUP_HOME` (autre dossier personnel à scruter ; les selftests y mettent
un dossier vide), `BORGHELPERC_NO_CLEANUP_NOTICE` (pas de notice ; posée par borgHelperWWW pour ses appels — `=1` coupe
aussi le `[WARN] Sentry désactivé`, voir « Sentry », 1.0.182).

Limite : un autre rc dont le nom commence par celui-ci et qui partage `CACHE_DIR` verrait ses fichiers proposés — lire
l'aperçu avant `-y`.

---

### `CodecSelfTest`

```bash
borgHelper -c CodecSelfTest
borgHelper -c CodecSelfTest -f 'tranche|surveillance'   # un groupe seulement (1.0.147) : run PARTIEL
borgHelper -c CodecSelfTest -l -f fantôme               # noms des contrôles sélectionnés, rien exécuté
borgHelper -c CodecSelfTest -f '=HMAC-SHA256 (RFC 4231 cas 1)'   # ce contrôle seul (1.0.178) : nom exact, casse respectée
```

**Par groupe** (1.0.147) : `-f <motif>` n'exécute que les contrôles dont le nom correspond (expression régulière, sans
casse). Le bilan l'annonce : « run PARTIEL (filtre …, N contrôle(s) écarté(s)) : le run complet reste exigé avant
commit ». Code de sortie 2 si le motif est invalide, vide ou ne sélectionne rien, 1 si un contrôle échoue. `-l` affiche
les noms sans exécuter les contrôles — pour choisir un motif : seul le code commun hors contrôles tourne (~2 s, dans un
dossier `borghelper-selftest-*` retiré à la fin : base d'en-tête `t.db`, bases `tamper.db`, `hugekdf.db`, `garbage.db`, `q0.db`,
`bkpstatus-history.db`, bases des contrôles de requêtes `qcache/` et d'historique `rhist/`, d'où des `[WARN] … base non
chiffrée` possibles) ; ni contrôle, ni décor d'un contrôle (`_pre`, 1.0.204). Sous `-f`, les décors `_pre` dont dépendent les
contrôles suivants tournent même si leur contrôle est écarté ; un décor en échec y donne une ligne « DÉCOR EN ÉCHEC <nom>
(décor _pre exécuté hors sélection : …) », hors des totaux, et le code de sortie 1 — aussi quand `-f` ne sélectionne rien
(« aucun contrôle ne correspond » ET la ligne, code 1 au lieu de 2) (1.0.204).
Les contrôles d'un même groupe partagent un dépôt de test que les précédents modifient (archives ajoutées, bases déjà
construites) : viser un groupe entier plutôt qu'un contrôle isolé, et relancer le run complet en cas d'échec — le bilan
le rappelle. Ne jamais lancer deux `CodecSelfTest` en même temps : les contrôles de minutage échouent sous charge.
**Nom exact** (1.0.178) : `-f '=<nom>'` sélectionne le contrôle de ce nom entier, casse respectée, sans échappement (les
parenthèses et `+` des noms sont pris tels quels) — pour prouver qu'un contrôle tourne seul, quand son nom est le début d'un
autre ou n'en diffère que par la casse ; `-l -f '=<nom>'` vérifie la sélection. Sans `=` : expression régulière, inchangé.

**Fichiers temporaires** (1.0.151) : en fin de run (même en échec ou filtré, pas avec `-l`), les `_MEI*` (~60 Mo
chacun, dans `/tmp` ou `TMPDIR`) laissés par les borg tués pendant le run sont retirés : seulement ceux apparus pendant
le run, à l'utilisateur courant, utilisés par aucun processus et dont rien (arborescence comprise) n'a changé depuis
10 s (15 s d'attente au plus pour un plus récent). Une ligne
`/tmp/_MEI* : N orphelin(s) du run retiré(s)` le signale ; bilan et code de sortie inchangés.

**Isolation** (1.0.161) : un crochet d'audit Python relève, pendant le run et dans les borgHelper qu'il lance, les
accès aux vrais dossiers de l'utilisateur — `~/.config/borg`, `~/.cache/borg`, `~/.borghelperrc` (jamais lu par le
selftest : tout usage du `CACHE_DIR` d'un vrai rc passe par sa lecture), `~/.cache/borghelper`, dossiers `XDG_*`/`BORG_*`
de borg — par ouverture, liste, création, suppression, renommage, `chmod`/`chown`/`utime`/`truncate`, lien, base
SQLite. Le dernier contrôle, « isolation des selftests », échoue en listant ces accès (fonction et ligne) ; des témoins
(un appel voué à l'échec par évènement et par dossier, dans ce processus et dans un enfant) prouvent à chaque run que
le crochet voit tout ce qu'il doit voir. Non couverts : `stat` et `exists` (pas d'évènement d'audit), copies
`shutil` hors ouverture, borg lui-même (isolé par son wrapper, garde « vrai borg »). Run filtré (`-f`) : le contrôle ne
couvre que les contrôles lancés, et seulement s'il est lui-même sélectionné.

Auto-test du codec de chiffrement des chemins (vecteurs officiels HMAC/PBKDF2/scrypt, aller-retour, rejets
`DbCodecError`/`DbKeyError`/`DbTamperError`, versions de schéma, `DB_ENCRYPT`/`DB_KDF`, permissions) et des requêtes de
chemin : mêmes résultats sur une base `plain` et sur une base chiffrée pour `TreeHist`, `TreeFind`, `Search`, `FileHist`,
`DuIdx`, `IdxTop`, `DiffTop`, `ListBkpFiles`, `IdxPurge` et le périmètre RBAC, plans d'exécution sur les index de chemin.
Vérifie aussi l'écriture (story 3) : aller-retour `store_diff_entries`/`store_archive_snapshot` sur une base chiffrée
temporaire, `DbModeError` levée (et non avalée) quand le mode change sous une transaction ouverte, et qu'un nick jamais
indexé ne crée aucun schéma de base via les commandes de lecture (`ensure_diff_db`/`ensure_cache_db(create=False)`).
Vérifie aussi le cache `cachejsonboexlm` (story 4) : `cacheJsonBoexWithLM` sur un nick dont le `cache.db` est chiffré
— `details` chiffré au repos, hit servi sans second appel borg, ligne altérée traitée comme un cache miss (borg
rappelé) plutôt que comme une exception.
Vérifie enfin la migration (story 5) : `DbEncrypt`/`DbDecrypt` aller simple et aller-retour sur une base temporaire
(chemins et `TreeHist` identiques avant/après), interruption simulée à mi-lots puis reprise (aucune perte ni
duplication), les trois refus (`DB_ENCRYPT=false`, verrou d'opération en cours, espace disque insuffisant simulé),
`DbRekey` (DEK inchangée, enveloppe renouvelée) et son refus sur une base `plain`, et l'avertissement AD-6 émis une
fois par base.
Vérifie enfin (1.0.136), si `borg` est installé, la capture de la taille du dépôt par un Bkp puis un Prune **réels**
sur un dépôt borg jetable. Sans borg, chaque contrôle sur un vrai borg est sauté sous son propre nom (`SKIP`, compté au
bilan ; `-f` le montre, `-l` le liste).
Contrôles sur un vrai borg isolés (1.0.158) : ni le cache, ni la sécurité, ni les clés, ni la configuration borg de
l'utilisateur ne sont touchés, même avec `BORG_CACHE_DIR`, `BORG_SECURITY_DIR`, `BORG_CONFIG_DIR`, `BORG_KEYS_DIR` ou
`BORG_BASE_DIR` exportés (variables `BORG_*` retirées, dossier borg propre à chaque famille de contrôles ; 1.0.195 :
`BORG_EXIT_CODES=legacy` forcé, comme pour tout borg lancé par borgHelper) ; chaque
contrôle échoue s'il laisse une entrée dans le dossier borg de l'utilisateur. Les runs d'avant 1.0.158 ont pu laisser
des entrées dans `~/.config/borg/security` et `~/.cache/borg` (fichier `location` sous `/tmp/borghelper-selftest-*`) :
sans valeur, supprimables.
Travaille uniquement sur des bases temporaires : aucune vraie base ni aucun vrai rc n'est lu. Une ligne `OK`/`FAIL` par
contrôle ; code de sortie non nul au moindre échec.

---

### `PerfBench`

```bash
borgHelper -c PerfBench
borgHelper -c PerfBench -n 500000
borgHelper -c PerfBench -K
```

Génère un jeu de données synthétique réaliste (`INSERT`/`executemany` directs — jamais de vrai `borg backup`, bien trop
lent pour représenter plusieurs Go) sur des bases temporaires `plain` et chiffrée, puis chronomètre `TreeHist` (racine
et sous-répertoire profond), `TreeFind`, `Search`, `DuIdx -R`, `IdxTop`, `DiffTop`, `_find_last_archive_with_file` et
`IdxPurge -D` dans les deux modes, ainsi que le mémo de décodage (`DbCodec._memo`, passe froide vs mémoïsée). Imprime
un tableau de durées et signale toute mesure dépassant 1 s (seuil de jugement documenté dans TECHNICAL.md).

`-n <taille>` : nombre de lignes `diff_index` visé par mode (défaut 250 000, voir TECHNICAL.md pour la justification
de cet ordre de grandeur). `-K` : ajoute le coût KDF par niveau (`light`/`standard`/`strong`) et une mesure réelle
`DbEncrypt`/`DbDecrypt` — sur un jeu réduit dédié (30 000 lignes) si `-n` n'est pas donné explicitement, pour rester
rapide (« plus lent, optionnel ») ; `-n` donné explicitement (même combiné à `-K`) gouverne aussi cette mesure.

Code de sortie non nul si une mesure a levé une exception (comme `CodecSelfTest`, sinon 0 — y compris quand une
mesure dépasse le seuil de jugement, qui n'est qu'un signal imprimé, pas un échec).

Comme `CodecSelfTest`, travaille uniquement sur des bases temporaires (aucune vraie base ni vrai rc), nettoyées en fin
d'exécution même en cas d'erreur. Chiffres de référence et sites confirmés problématiques : TECHNICAL.md, section
« Mesures PerfBench ».

### `CacheInfo` / `CacheClean`

```bash
borgHelper -c CacheInfo
borgHelper -c CacheInfo -n mon-serveur
borgHelper -c CacheClean
borgHelper -c CacheClean -n mon-serveur
```

`CacheClean` vérifie le `last_modified` courant et supprime les entrées périmées ou pour des nicks absents de la conf.

---

## `borgHelperWWW` — API HTTP

`borgHelperWWW` expose borgHelper en API REST (FastAPI + Swagger). Il s'appuie sur `borgHelper` en
sous-processus (via `python3 borgHelper -C <conf> -c <commande> ...`) — pas d'appel direct aux classes
Python, donc aucun changement de comportement par rapport au CLI.

Toutes les commandes sont exposées **sauf `Mount`/`UMount`** (accès FUSE local, sans objet en HTTP).

### Prérequis

```bash
pip install fastapi uvicorn pydantic   # vérifié (1.31.4) : fastapi 0.63 + pydantic 1.8 + starlette 0.18 + uvicorn 0.15
                                       # (paquets Ubuntu, Python 3.10) et fastapi 0.142.2 + pydantic 2.13.5 + starlette 1.7.0
                                       # + uvicorn 0.54.0 (Python 3.14) ; + httpx (0.28.1) pour --selftest seulement (TestClient)
apt install python3-aiohttp python3-requests python3-cryptography  # OPTIONNEL (notifications push,
    # spec-notifications-push) : dépendances de pywebpush, toutes dans les dépôts apt Ubuntu.
    # `cryptography` est en plus importée et utilisée directement par borgHelperWWW (sérialisation de
    # la clé publique VAPID en format X962 non compressé) — pas seulement transitive.
```

`pywebpush`/`py_vapid`/`http_ece` eux-mêmes ne sont des paquets d'aucun dépôt apt (PyPI-only) —
**vendorisés** dans `vendor/` (`spec-push-vendoring`, voir `vendor/README.md`), donc **aucun `pip
install`/venv requis pour eux** : un `git pull` suffit une fois `python3-aiohttp`/`python3-requests`/
`python3-cryptography` installés via apt ci-dessus. Absents (apt non fait) : `borgHelperWWW` démarre
et fonctionne quand même (y compris `/push/subscribe` en CRUD), seul l'envoi push réel est désactivé
(avertissement au démarrage).

`borgHelperWWW.py` (symlink vers `borgHelperWWW`, même principe que `borgHelper.py`) doit être présent
à côté du script : `uvicorn borgHelperWWW:app` importe le module par son nom et échoue sans l'extension
`.py` ("Could not import module"). Inutile pour `python3 borgHelperWWW` en exécution directe.

### Configuration

Quatre façons de configurer, cumulables — par ordre de priorité (la première présente l'emporte) :

1. **Option CLI** (`python3 borgHelperWWW ...` en exécution directe uniquement — sous
   `uvicorn borgHelperWWW:app`, uvicorn possède seul `sys.argv`)
2. **Variable d'environnement** `BORGHELPERWWW_*` (marche dans les deux modes de lancement)
3. **Fichier de conf** `BORGHELPERWWW_CONF` / `--conf` (ini, un seul fichier pour tous les réglages
   ci-dessous — voir [`borghelperwww.conf.example`](borghelperwww.conf.example) ; comble uniquement
   ce qui n'est pas déjà réglé par une option CLI ou une variable d'environnement)
4. **Section `[_borgHelperWWW]` du `.borghelperrc`** dédié à l'API (`-C`/`BORGHELPERWWW_CFGFILE`
   ci-dessous ; mode dossier : celle du **maître** seulement) — dernier repli, même jeu de clés que le fichier de conf ci-dessus (`groups_header`,
   `api_key`, `host`, `port`, etc., en minuscule). Permet un déploiement à **fichier unique** : pas
   besoin de `borghelperwww.conf` séparé si tout tient dans le `.borghelperrc` déjà là pour la CLI.
   Préfixe `_` **réservé** : `borgHelper` (CLI) ignore silencieusement toute section dont le nom
   commence par `_` lors de l'énumération des nicks (`-n ALL`, `Stats` sans argument...) — jamais
   traitée comme un nick réel.

⚠️ **Jamais une clé `BORGHELPERWWW_*` nue dans `[DEFAULT]`** de `.borghelperrc` (ce fichier est lu par
`borgHelper`, CLI, réglages par nick) — silencieusement ignorée par `borgHelperWWW` (aucune erreur).
Piège réel constaté : `BORGHELPERWWW_GROUPS_HEADER` ainsi posé laisse le RBAC désactivé sans le savoir
(accès total pour tout `X-API-Key` valide). `borgHelperWWW` avertit (`[WARN]` au démarrage) si une clé
`BORGHELPERWWW_*` traîne dans `[DEFAULT]` — utiliser `[_borgHelperWWW]` (clés en minuscule, sans
préfixe `BORGHELPERWWW_`, point 4 ci-dessus) à la place.

⚠️ **Un commentaire va toujours sur sa propre ligne**, jamais après une valeur sur la même ligne —
`configparser` ne le coupe jamais (piège réel constaté : une valeur `groups_header` corrompue par un
commentaire collé a fait planter toute requête RBAC). `borgHelperWWW` refuse de démarrer si
`groups_header` n'est pas un nom de header HTTP valide (RFC 7230), plutôt que de planter sur la
première requête — voir `docs/borghelperrc.example`.

| Variable d'environnement | Option CLI | Clé fichier de conf | Rôle |
|---------------------------|------------|----------------------|------|
| `BORGHELPERWWW_CONF` | `--conf` | — | Fichier de conf ini (voir ci-dessus) |
| `BORGHELPERWWW_CFGFILE` | `-C`, `--cfgfile` | `cfgfile` | **Requis** (par un des trois moyens), sauf en mode dossier. `.borghelperrc` dédié à l'API (distinct de celui de l'admin CLI) |
| `BORGHELPERWWW_CFGDIR` | `--cfgdir` | `cfgdir` | **Mode dossier** (≥ 1.32.0) : dossier des `.borghelperrc` servis par UN borgHelperWWW — avec `--master`, exclusif de `-C` (voir [Mode dossier](#mode-dossier-plusieurs-borghelperrc)) |
| `BORGHELPERWWW_MASTER` | `--master` | `master` | Mode dossier : rc maître, relatif à `--cfgdir` (ou absolu dedans) — seul lu pour `[_borgHelperWWW]`, porte la liste des rc servis |
| `BORGHELPERWWW_API_KEY` | `-K`, `--api-key` | `api_key` | Clé partagée attendue dans le header `X-API-Key` — absente : **générée aléatoirement** au démarrage (voir ci-dessous) |
| `BORGHELPERWWW_BORGHELPER_BIN` | `--borghelper-bin` | `borghelper_bin` | Chemin du script `borgHelper` (défaut : à côté de `borgHelperWWW`) |
| `BORGHELPERWWW_UI_FILE` | `--ui-file` | `ui_file` | Chemin de `borgHelperWWW_ui.html` (défaut : à côté de `borgHelperWWW`) |
| `BORGHELPERWWW_TIMEOUT` | `--timeout` | `timeout` | Timeout en secondes par commande (défaut 3600 ; 0 = illimité) ; `/download/*` : inactivité maximale de borg (1.31.0) ; au délai (1.31.1) : borgHelper ET son borg arrêtés (SIGTERM au groupe, SIGKILL 10 s après), 504 — toute commande passée à borgHelper (Report, Prune, DelBkp, Init, Key, `/restore`…) : un `/restore` plus long que ce délai est arrêté (fichiers partiels) ; avant : borg continuait seul. Arrêt du serveur : signal relayé aux commandes en cours (2e signal : SIGKILL). 1.31.2 : la fin d'un arrêt est le groupe VIDE (avant : un enfant de borg qui ignorait SIGTERM survivait, SIGKILL jamais envoyé) — 504 en général 10 s après le délai dans ce cas (30 s au plus) ; borgHelper sorti sans délai (tué, OOM, arrêt du serveur) en laissant son borg : restes arrêtés (SIGTERM, 10 s, SIGKILL) avant la réponse, ligne `[WARN]` au journal. 1.31.9 : après un arrêt de ce groupe (délai, restes après sortie, 1er signal d'arrêt du serveur relayé), les `/tmp/_MEI*` (~57 Mo, extraction PyInstaller) du borg arrêté sont retirés, comme pour les téléchargements — avant, un borg figé (SIGKILL) ou arrêté pendant son démarrage en laissait un à chaque 504 ; seuls ceux de ce borg, relevés juste avant chaque signal, et s'ils ne sont plus utilisés (borgHelper 1.0.191 : seul un dossier au nom PyInstaller, `_MEI` + 6 caractères, dans un dossier temporaire du processus — plus les dossiers de données d'un `borg extract` ailleurs ; les purges par motif de borgHelper ne retirent plus un nom hors de ce motif). Limites : arrêt forcé du serveur (2e signal, atexit) non couvert (le serveur sort, rien n'est relevé ni retiré) ; serveur lancé sous un uvicorn externe (`uvicorn borgHelperWWW:app`) : le 1er signal n'est pas relayé aux commandes (seul le SIGKILL d'atexit) — non couvert ; relevé ponctuel — un chargeur saisi entre deux fichiers de son extraction (ni fichier ouvert ni mappage à cet instant) échappe ; un membre qui survit au SIGKILL (état D) garde son dossier, jamais repris ensuite ; extraction jamais relevée si le TMPDIR de borg est relatif, si borg est construit avec un `runtime_tmpdir` PyInstaller, ou si son environnement est illisible alors qu'il a son propre TMPDIR ; une restauration dont un chemin devient enfant direct d'un dossier temporaire et porte un nom au motif (`dest=/` avec `tmp/_MEIxxxxxx` dans l'archive) reste relevée, donc retirée si elle n'est plus utilisée |
| `BORGHELPERWWW_HOST` | `--host` | `host` | Bind — adresse (défaut `127.0.0.1`) |
| `BORGHELPERWWW_PORT` | `--port` | `port` | Bind — port (défaut `8000`) |
| `BORGHELPERWWW_TRUSTED_PROXIES` | `--trusted-proxies` | `trusted_proxies` | IP/CIDR des reverse proxies de confiance, séparées par des virgules, ou `*` pour toutes (défaut `127.0.0.1`) — IP du navigateur dans le journal des requêtes, dans les deux modes de lancement (voir ci-dessous) |
| `BORGHELPERWWW_ALLOW_DESTRUCTIVE` | `--allow-destructive`, `--no-allow-destructive` | `allow_destructive` | Autorise `Prune`/`DelBkp` (destruction de sauvegardes) — **interdit par défaut** (voir ci-dessous) |
| `BORGHELPERWWW_ALLOW_DOWNLOADS` | `--allow-downloads`, `--no-downloads` | `allow_downloads` | Autorise `/download/file` et `/download/tar` (vue d'une restauration) — **autorisé par défaut** (voir ci-dessous) |
| `BORGHELPERWWW_RESTORE_ROOT` | `--restore-root` | `restore_root` | Racine de restauration de `POST /restore` : la destination `where` en est un sous-dossier — **absente : `POST /restore` refusé** (≥ 1.29.0, voir ci-dessous) |
| `BORGHELPERWWW_API_PREFIX` | `--api-prefix` | `api_prefix` | Préfixe de toutes les routes API — défaut `/api` (voir ci-dessous) |
| `BORGHELPERWWW_GROUPS_HEADER` | `--groups-header` | `groups_header` | Header HTTP contenant les groupes de l'utilisateur (reverse proxy OIDC) — absent : **désactivé** (voir ci-dessous) |
| `BORGHELPERWWW_USER_HEADER` | `--user-header` | `user_header` | Header HTTP portant l'email/le nom de l'utilisateur (reverse proxy) — journalisé et enregistré avec les abonnements aux notifications (≥ 1.25.0) |
| `BORGHELPERWWW_REQUIRE_USER` | `--require-user` / `--no-require-user` | `require_user` | Refuse (403) les requêtes sans ce header, sauf `/healthz` — défaut non ; exige `user_header` |
| `BORGHELPERWWW_SCOPE_CACHE_DB` | `--scope-cache-db` | `scope_cache_db` | Chemin du fichier SQLite du cache de réponses **filtrées** par périmètre (Story 1.5) — défaut : co-localisé avec `cache.db`/`diff.db` (voir [Cache de réponses](#cache-de-réponses)) |
| `BORGHELPERWWW_PAGECACHE_DB` | `--pagecache-db` | `pagecache_db` | Chemin du fichier SQLite des **facettes de la page de garde** (≥ 1.37.0, voir [Page de garde : `/frontpage`](#page-de-garde--frontpage)) : une ligne de résumé par nick, validée par l'empreinte des bases du nick, recalculée en fond — défaut `<dossier de cache>/<préfixe>-pagecache.db`, à côté de `scopecache.db` ; créé en mode 600 ; **pur cache reconstructible** (fichier illisible, corrompu ou d'un schéma plus récent : message au démarrage, facettes gardées en mémoire seulement, jamais d'arrêt ; le supprimer le reconstruit) |
| `BORGHELPERWWW_PYCACHE_DIR` | `--pycache-dir` | `pycache_dir` | Dossier du **cache de bytecode** de borgHelper (≥ 1.36.0) : chaque borgHelper lancé par le serveur y charge son code compilé au lieu de recompiler ses 2,8 Mo (~0,6-0,8 s par commande, voir TECHNICAL.md « Exploration rapide de TreeHist ») — défaut `<dossier de cache>/<préfixe>-pycache`, à côté de `scopecache.db` ; créé en mode 700, propriétaire = le compte du serveur ; inutilisable : lancement normal sans cache (`[WARN]` une fois) |
| `BORGHELPERWWW_BKP_WATCHER_INTERVAL` | — | — | Intervalle (secondes) d'interrogation `bkp_status` par le watcher — défaut 30 (voir `POST /bkp` asynchrone ci-dessus) |
| `BORGHELPERWWW_PUSH_DISABLED` | — | — | `1` : **suspend l'envoi** de toutes les notifications push (1.27.2) — détection et journal inchangés, `POST /push/test` en `503`, bandeau sur la page Notifications ; lu au démarrage. Par serveur et sans redémarrage : `PUSH_MUTE = true` dans le rc |
| `BORGHELPERWWW_SCHEMA_CHECK_INTERVAL` | — | — | Intervalle (secondes, défaut 3600, min. 60) du contrôle périodique des bases (1.26.6) : structure de la vue `archive_snapshot_v` de chaque serveur, remise à jour si elle diffère ; `[WARN] … redémarrer borgHelperWWW` si borgHelper a été mis à jour sur disque depuis le démarrage (rien n'est alors modifié) |
| `BORGHELPERWWW_BKP_STATUS_TIMEOUT` | — | — | Délai (secondes, ou suffixe `s`/`m`/`h` depuis 1.28.4) avant qu'une sauvegarde démarrée mais jamais terminée soit traitée comme un échec (AD-7) — défaut 21600 (6h). Lu aussi par `borgHelper -c Status` (1.0.154), dans son propre environnement : au-delà, « probablement interrompu » — **sauf si le marqueur du Bkp vit ET que son processus est prouvé un `borgHelper … Bkp`** (borgHelper 1.0.228 : « en cours … (au-delà du délai) », ni échec ni Sentry tant que le processus vit ; le watcher ne voit que les marqueurs de son `CACHE_DIR` et du même nom de rc : un Bkp d'un autre compte reste jugé au délai). La clé rc `BKP_STATUS_TIMEOUT` du nick ou de `[DEFAULT]` l'emporte (1.28.4 / 1.0.155) |
| `BORGHELPERWWW_PUSH_DB` | `--push-db` | `push_db` | Chemin du fichier SQLite **dédié** aux clés VAPID et abonnements push (Story 2a, `spec-notifications-push`, AD-6 — jamais `scopecache.db`) — défaut : co-localisé avec `cache.db`/`diff.db` (voir [Notifications push](#notifications-push)) |
| `BORGHELPERWWW_PUSH_PREFS` | `--push-prefs` | `push_prefs` | Fichier **JSON** des préférences de notification par abonné (début/fin, nicks suivis, expiration — `spec-push-ui-prefs-json`), éditable à la main — défaut : à côté de `push.db` (`<prefixe>-push-prefs.json`) |
| `BORGHELPERWWW_PUSH_DEFAULT_EXPIRY_DAYS` | — | — | Durée d'expiration par défaut (jours) d'un abonnement push quand `expires_in_days` est absent de `POST /push/subscribe` — défaut 30, repli sur 30 si valeur invalide/négative |
| `BORGHELPERWWW_PUSH_VAPID_SUB` | — | — | Contact (`vapid_claims['sub']`, ex. `mailto:...`) requis par le protocole Web Push (RFC 8292) pour l'envoi réel (Story 2b) — défaut générique `mailto:admin@example.invalid`, à définir en production. Valeur qui n'est ni `mailto:adresse` ni `https://…` : `[WARN]` au démarrage (1.26.3), les services push la refuseraient |

Le serveur refuse de démarrer si le fichier de conf `.borghelperrc` (`cfgfile`) est absent (aucun des
trois moyens ne l'a fourni), sauf en mode dossier (`cfgdir` + `master`, exclusifs de `cfgfile` — la ligne
de commande choisit le mode : un `-C` écarte un mode dossier venu de l'environnement, et inversement ;
un fichier de conf ne donne jamais un mode quand l'environnement ou la ligne de commande en ont choisi un). La clé API, elle, n'est **pas requise** : si absente partout,
`borgHelperWWW` en génère une aléatoirement (`secrets.token_urlsafe(32)`) et l'affiche sur **stderr** au
démarrage — pratique en dev/démo, mais cette clé est **perdue au redémarrage** (pas persistée) : pour
une clé stable, la fournir explicitement.

```bash
# Un seul fichier de conf pour tout borgHelperWWW
cp borghelperwww.conf.example /etc/borghelperwww.conf
$EDITOR /etc/borghelperwww.conf          # cfgfile, api_key, host, port, …
python3 borgHelperWWW --conf /etc/borghelperwww.conf
# ou, pour uvicorn externe / systemd (fonctionne aussi en exécution directe) :
export BORGHELPERWWW_CONF=/etc/borghelperwww.conf
uvicorn borgHelperWWW:app --host 0.0.0.0 --port 8000 --workers 2
```

Arrêt sous uvicorn externe : sans option, un téléchargement dont le client ne lit plus garde le serveur et son borg vivants
jusqu'au SIGKILL ou à la fermeture du client (voir « Arrêt » plus bas). Variante, si la version d'uvicorn la connaît (absente
d'uvicorn 0.15, la pile Python 3.10 vérifiée — le serveur refuserait de démarrer ; mesurée sous uvicorn 0.54, un seul worker) :
`--timeout-graceful-shutdown N` borne l'arrêt à N secondes, mais coupe alors **toute** requête encore en cours : téléchargement
sain tronqué, `/restore`, Prune, DelBkp… arrêtés par le SIGKILL de fin (résultat partiel, `/tmp/_MEI*` et entrée de verrou
`lock.roster` du dépôt possibles — l'entrée d'un borg mort est retirée par le borg suivant, mesuré sous borg 1.2.6). Choisir N au-delà de la plus longue
opération attendue ; sous systemd, `TimeoutStopSec=` doit dépasser N (sinon le SIGKILL de systemd arrive avant).

#### Mode dossier (plusieurs `.borghelperrc`)

≥ 1.32.0 : un seul borgHelperWWW pour plusieurs `.borghelperrc` (la CLI borgHelper garde un seul `-C`) :

```bash
python3 borgHelperWWW --cfgdir /etc/borghelper --master web.rc
```

Le **maître** est un des rc du dossier. Lui seul est lu pour `[_borgHelperWWW]` (la section d'un autre rc
est ignorée, `[WARN]` au démarrage) ; il liste les rc servis, **maître compris**, une ligne
`fichier = préfixe` (chemin relatif au dossier, sous-dossier permis) :

```ini
; /etc/borghelper/web.rc (maître)
[_borgHelperWWW]
groups_header = X-Groups

[_borgHelperWWW_rc]
web.rc = web
mail.rc = mail
clients/c1.rc = c1
```

- **Noms** : en mode dossier, tout nick est exposé `préfixe:nick` — API (`nick=web:db`, `ALL`, listes
  `web:db,mail:db`), `/access`, abonnements push, caches, UI (groupée par fichier de conf — UI ≥ 1.25.0, voir
  [Interface web](#interface-web) —, `/serveur/web%3Adb`). Un même
  nick dans deux rc est donc permis (`web:db`, `mail:db`). Préfixe : mêmes caractères qu'un nick
  (lettres, chiffres, `.`, `_`, `-`, début lettre ou chiffre ; ni `ALL` ni `DEFAULT`).
- **Isolement** : chaque borgHelper lancé reçoit le `-C` du rc de son nick et le nick **nu** ; toute
  lecture de base passe par ce rc (dossier, préfixe, `DB_NAME`, passphrase). Une requête sur des nicks de
  plusieurs rc (`ALL` compris) lance un borgHelper par rc (les nicks nus de ce rc ; `/stats` sans `nick` : chaque
  rc sans `-n`, comme `borgHelper -c Stats`), l'un après
  l'autre (`timeout` par rc) : sortie JSON réunie aux noms exposés (Report : résumés et archives ; DuIdx :
  recalcul des lignes brutes, erreurs de chaque rc gardées dans `error`, aucune ligne : `{}`), texte
  concaténé sous `── préfixe ──` (le texte de borgHelper garde les nicks nus) ; code de sortie = le plus
  grand. Réponse JSON demandée : toujours du JSON — la sortie non JSON d'un rc passe dans `stderr` sous son
  préfixe (appelant à périmètre restreint : jamais relayée, `[ERREUR]` seul) ; une même clé de valeurs
  différentes est gardée sous `préfixe:clé`. Limite : `Totaux` de Report = somme des Totaux **affichés**
  de chaque rc (2 décimales, base 1000), réarrondie à 2 décimales : écart au plus 0,005 unité affichée par
  rc, plus 0,005 de l'unité du total. Limite : DuIdx `json` sur plusieurs rc lit en mémoire les lignes
  brutes (`-R`, une par fichier indexé) de chaque rc avant le recalcul — sur de gros index, un appel par
  rc (`nick=préfixe:…`) coûte moins. `ALL` (ou `nick` absent) est développé une fois par requête : chaque
  borgHelper reçoit la liste **explicite** des nicks contrôlés (jamais `-n ALL`, que l'enfant relirait),
  moins, comme la CLI, ceux dont l'opération n'est pas permise (dépôt externe : écarté, dit dans
  `stderr`). `X-Borg-Passphrase` sur des nicks de plusieurs rc : `400` (jamais la passphrase d'un hôte
  transmise aux autres). Délai dépassé sur un rc après d'autres : leurs sorties gardées, `[ERREUR]` dans
  `stderr`, code 124 (400) ; rc suivants non lancés. Lancement détaché (`/bkp`, `/index`) refusé sur un rc :
  `500`, les rc lancés dits dans `stdout` (ne pas les relancer). Au lancement, le `CACHE_DIR` lu dans le rc
  doit être celui de la liste servie (rc modifié sous une liste refusée) : sinon `503`, `[WARN]`.
- **Un seul fichier de conf par requête** (décision 11) : Report HTML (`html=true`), RepoHistory,
  ArchiveHistory, LstBkpFls, DiffBkp, IdxTop/DiffTop en JSON sur des nicks de plusieurs rc -> `400` « un seul
  fichier de conf par requête pour cette commande » (rien lancé).
- **Chemin d'un rc jamais exposé** : borgHelper le cite parfois (droits du rc, « pas trouvé dans … ») —
  remplacé par `<rc préfixe>` dans `stderr`, dans le seul message de `stdout` qui le cite (« … pas trouvé
  dans <rc> » ; jamais les données : un chemin d'archive reste intact) et dans le détail d'une erreur de
  configuration (rc devenu illisible : `500` « configuration illisible », comme en mode `-C` ; depuis 1.34.1 le détail dit
  « ligne N : nature », jamais le texte de `configparser` qui recopiait la ligne brute du rc ; de même pour les lignes du journal
  — maître ou rc listé illisible, watcher, démarrage). Les
  conseils de commande de `stderr` (« borgHelper -c Index -n db », « … DbEncrypt … ») deviennent
  « borgHelper -C <rc préfixe> -c … » ; badge « base non chiffrée » de l'UI (1.24.3) : même forme, nick nu.
- **Nick inconnu** : `web:zzz` (préfixe servi) -> réponse de borgHelper pour un nick inconnu de ce rc (depuis 1.0.227 : `400`, `exitcode` 2, ligne
  `[ERREUR] zzz : nick inconnu du rc` — sans la liste des nicks, comme toute réponse HTTP) ; nom sans préfixe, préfixe inconnu, `préfixe:ALL`, liste vide (`nick=,`) ou `nick=` vide (seul un `nick`
  **absent** prend la valeur par défaut de la route — avant : `nick=` vide visait tous les nicks de tous les rc) -> `404 Nick inconnu`
  (`403` quand les groupes sont actifs, comme tout nick inconnu). `POST /login` : `nickname=préfixe:nick`
  obligatoire (préfixe servi), écrit dans le rc du préfixe ; droit admin lu dans le `[DEFAULT]` de ce rc.
- **Notifications push** : le nom d'un hôte est celui de la page web (`web:db` ; nu en mode `-C`).
- **Groupes, périmètres** : `GROUPS_*`, `GROUPS_PATHS*` lus dans le rc du nick, comme avant.
- **Bases propres à WWW** (`scopecache.db`, `push.db`, préférences push) : dossier et préfixe du maître
  (options et variables inchangées).
- **CACHE_DIR distinct par rc, obligatoire** : borgHelper résout la passphrase d'une base par son dossier
  — deux rc au même `CACHE_DIR` se liraient l'un l'autre (et BorgCleanup de l'un verrait les bases de
  l'autre comme des nicks retirés).
- **Démarrage refusé** (`[ERREUR]`) : rc listé absent ou illisible, préfixe en double ou invalide, fichier
  absolu, hors du dossier ou listé deux fois (lien vers un fichier listé compris), maître absent de sa
  liste, section `[_borgHelperWWW_rc]` absente, `CACHE_DIR` partagé ou inutilisable (non créable), `-C` avec
  `--cfgdir`, `--cfgdir` sans `--master`, dossier ou maître introuvable, maître hors du dossier,
  `BORGHELPERC_RUNTIME_PASSPHRASE` dans l'environnement (elle serait remise au borgHelper de chaque rc :
  passphrase dans chaque rc, ou `X-Borg-Passphrase` par requête). `--selftest` exige `-C`. Variable de mode
  vide = absente (`BORGHELPERWWW_CFGFILE` vide face au seul `cfgfile` du fichier de conf : jamais comblée,
  comme ≤ 1.31.19).
- **Liens symboliques** : un rc listé par un lien garde le nom du lien pour `-C` et le préfixe de ses bases
  (comme la CLI) ; le fichier réel ne sert qu'au confinement dans le dossier et aux doublons.
- **À chaud** (sans redémarrage, requête suivante) : maître et rc listés relus quand ils changent (date,
  taille, inode, signature prise avant la lecture : une écriture pendant la relecture est revue ensuite) —
  rc ajouté, retiré ou modifié pris en compte. Liste devenue invalide (dont `CACHE_DIR` non créable) :
  `[WARN]` une fois, ancienne liste gardée, aucun nettoyage d'abonnement tant qu'elle l'est. rc listé
  devenu absent ou illisible : `[WARN]` une fois, ses nicks absents des listes (jamais une erreur) ; ses
  abonnements push sont gardés (jamais retirés par le nettoyage horaire).
- **Préfixe réattribué** à un autre fichier dans le maître (décision 10) : le fichier de chaque préfixe
  (chemin réel relatif au dossier : un dossier déplacé ne change rien) est mémorisé à côté des préférences
  push (`<préférences sans .json>-rc-files.json`) ; s'il change, les abonnements et alertes de retard de
  ce préfixe sont **suspendus** (rien envoyé, jamais les événements du nouvel hôte ; ses hôtes ignorés à
  l'abonnement et au PATCH — jamais un `409` —, gardés avec leurs réglages dans un abonnement existant :
  synchro, réabonnement ; `/access` : `suspended_prefixes`, `prefix_suspended` par nick, pour les seuls nicks
  que l'appelant peut lire), `[WARN]` une fois.
  Mémoire illisible ou verrou impossible : doute — tout préfixe non prouvé inchangé dans ce processus est
  suspendu, la mémoire n'est jamais réécrite ; écriture en échec : jamais une erreur des requêtes, réessayée
  toutes les 30 s. Reprise
  : remettre l'ancien fichier, ou retirer la ligne du préfixe de la mémoire (vu à la requête suivante ; le
  nouveau fichier est alors accepté).
- **Passage du mode `-C` au mode dossier** (décisions 7 et 9) : au démarrage, un nick nu d'un abonnement push
  (et d'une alerte de retard déjà envoyée) est rattaché au **maître** seulement — `préfixe-du-maître:nick`,
  si le maître a ce nick (écriture atomique, jamais une perte), **une seule fois** par `push.db` (marque dans
  `db_meta`, posée seulement si les préférences ont été lues : illisibles, réessayé au démarrage suivant ; nom
  nu encore présent ensuite — abonnement pris en mode `-C` entre-temps — : `[WARN]` à chaque démarrage) ;
  sinon `[WARN]` une fois, laissé tel quel —
  sans effet, jamais retiré par le watcher, **jamais rattaché à l'homonyme d'un autre rc** (autre hôte) ;
  se réabonner depuis la page Notifications. Limite : un `push.db` explicite repris avec un **autre** maître
  que l'ancien rc `-C` est rattaché à ce maître sans pouvoir le vérifier. Retour au mode `-C` : les noms `préfixe:nick` ne sont jamais
  retirés par le nettoyage horaire. Aucune autre « portée » persistée par nick (une seule clé API, sans
  portée).
- `/access` : nettoyage possible (`borg_cleanup`) = fichiers borgHelper de chaque rc ; entrées borg que
  **aucun** rc servi ne reconnaît (aucune si un rc listé est indisponible ou si la liste est invalide : doute).
- `/access` : `rc_order` (≥ 1.32.1, mode dossier seulement — absent en mode `-C`, réponse inchangée) = préfixes dans
  l'ordre des lignes `[_borgHelperWWW_rc]` du maître (relu à chaud), restreints à ceux dont l'appelant peut lire au
  moins un nick (même ensemble que `suspended_prefixes`) ; ordre des groupes de l'UI. Ne cache rien de plus : `nicks`
  liste déjà tout nick exposé, ceux sans droit compris (`level: "none"`). Ex. `"rc_order": ["web", "mail"]`.
- Limite : les conseils de commande de `stdout` (Report, lignes d'erreur) gardent la forme sans `-C`.

#### Préfixe des routes API

Toutes les routes API métier (voir [Endpoints](#endpoints) ci-dessous) sont montées sous un préfixe
configurable — **`/api` par défaut** (`GET /lstbkp` devient `GET /api/lstbkp`, etc.). Restent
**toujours accessibles sans préfixe**, quel que soit `api_prefix` — c'est la condition pour que la page
web puisse se charger et apprendre ce préfixe avant de savoir où se trouve le reste de l'API :

- `GET /` (la page web elle-même) et ses adresses partageables `GET /serveur/…`, `/explorer/…`,
  `/historique/…`, `/notifications` (même page — voir [Interface web](#interface-web))
- `GET /version` (versions + postures de sécurité, y compris `api_prefix` — la page web lit cette
  valeur au chargement et l'utilise pour tous ses appels API ultérieurs)
- `GET /healthz` (liveness — un superviseur/orchestrateur n'a pas à connaître `api_prefix`)
- `GET /docs`, `GET /openapi.json` (natifs FastAPI — listent automatiquement les routes avec leur
  préfixe effectif)

`BORGHELPERWWW_API_PREFIX`/`--api-prefix`/`api_prefix` accepte une valeur vide ou `/` pour désactiver
le préfixe (routes à la racine, comportement d'avant l'introduction de ce réglage) :

```bash
python3 borgHelperWWW -C /etc/borghelperrc-www --api-prefix /api/v1   # préfixe personnalisé
python3 borgHelperWWW -C /etc/borghelperrc-www --api-prefix ''        # aucun préfixe
```

#### Actions destructrices et téléchargements — postures par défaut

Deux réglages de sécurité au démarrage, affichés sur **stderr** au lancement (avec leur état effectif) :

- **`Prune`/`DelBkp`** (destruction de sauvegardes — irréversible) : **interdits par défaut**
  (`BORGHELPERWWW_ALLOW_DESTRUCTIVE`/`allow_destructive` = `false`). Toute requête `POST /prune` ou
  `DELETE /delbkp` reçoit `403 Forbidden` tant que ce réglage n'est pas explicitement mis à `true`
  (`--allow-destructive`, `BORGHELPERWWW_ALLOW_DESTRUCTIVE=1`, ou `allow_destructive = true` dans le
  fichier de conf). Les autres actions de mutation (`Bkp`, `Index`, `Restore`, `Init`, `IdxPurge`,
  `CacheClean`, `Login`) ne sont **pas** concernées par ce réglage.
- **`/download/file` et `/download/tar`** (téléchargement en vue d'une restauration, streaming
  binaire direct) : **autorisés par défaut** (`BORGHELPERWWW_ALLOW_DOWNLOADS`/`allow_downloads` =
  `true`). Les désactiver (`--no-downloads`, `BORGHELPERWWW_ALLOW_DOWNLOADS=0`, ou
  `allow_downloads = false`) fait répondre `403 Forbidden` à ces deux routes — utile pour une instance
  en lecture seule (rapports/exploration uniquement, aucune extraction de données possible) tout en
  gardant `POST /restore` (écrit sur le disque du serveur borgHelperWWW, pas un téléchargement
  navigateur) inchangé par ce réglage.

Les deux réglages sont indépendants l'un de l'autre et des permissions habituelles (`X-API-Key`,
`X-Borg-Passphrase`) — ils s'y ajoutent, ils ne les remplacent pas.

**`POST /restore` — racine de restauration (≥ 1.29.0)** : il n'écrit que sous `BORGHELPERWWW_RESTORE_ROOT`
(`--restore-root`, `restore_root`). **Sans racine configurée, ou racine introuvable : `403`** (restauration sur le
serveur désactivée ; l'UI masque « Restaurer »). `where` est relatif à la racine (`sous/dossier`, `.` = la racine) ; un
chemin absolu est accepté s'il est à l'intérieur ; il est résolu (liens et `..` suivis) et doit y rester : `../x`, un
absolu hors racine ou un lien qui sort -> `403` ; vide -> `400` ; **dossier existant non vide -> `409`** (un lien laissé
dessous par une restauration précédente ferait écrire borg hors de la racine : restaurer dans un dossier absent ou vide) —
tout refus avant de lancer borgHelper, qui reçoit le chemin résolu. Racine `/` : démarrage refusé ; racine relative :
résolue depuis le répertoire de lancement. Limite : un lien posé dans la racine entre ce contrôle et l'extraction, par
quelqu'un qui peut y écrire. `/version` donne `restore_enabled` (faux si la racine est introuvable), `/access` la racine
(`restore_root`, à qui peut restaurer sur au moins un nick).
**Mode sûr seul (borgHelperWWW ≥ 1.34.2, borgHelper ≥ 1.0.214)** : `POST /restore` lance toujours Restore en mode sûr (jamais
`--fidele`, `--creux`, `--liens-en-dossiers`) ; avis et `[WARN]` de Restore relayés dans `stderr` (codes et statuts HTTP
inchangés : 0 -> 200, éléments sautés, code 1 -> 400 ; 1.0.221, story 113 : `[WARN] N fichiers existants remplacés` et `[WARN] collisions de
noms : fichiers rangés sous leur dossier parent` d'un `flat=true` relayés de même, code 0 -> 200 ; `--sans-ecraser` n'est pas passé : l'option n'existe qu'en CLI, et une
destination non vide est déjà refusée par le `409` ci-dessus ; `flat=true` avec une liste de la sélection indisponible, ou une collision imprévue (doublon non écrit) : code 1, donc `400`, alors que les autres fichiers sont écrits (liste indisponible : dernier de même nom gagnant) ; après un `[WARN]` de collisions, `cli.fidele` aplatit sans rangement et écrase : à ne pas copier pour retrouver ce résultat). La réponse ajoute `cli` = `{"sur": "…", "fidele": "…"}` : les commandes
CLI équivalentes, complètes et copiables (borgHelper exécuté par ce serveur, `-C` du rc du nick — mode dossier : rc du préfixe,
nick nu —, archive exacte : `bid` ou celle que Restore a choisie — `bid=last` compris —, chemin demandé et destination résolue,
cités pour le shell ; borgHelper précédé de l'interpréteur qui le lance, comme le serveur), jamais de passphrase ; la ligne
`--fidele` de l'avis dans `stderr` est la même ; en-têtes de la réponse gardés ; `bid=last` sans ligne « Archive sélectionnée » :
`-b last` gardé. `ftor`, `bid` ou `where` à caractère de contrôle (saut de ligne, C0, C1 dont U+0085, U+2028/2029) : `400` ;
espaces Unicode (U+00A0, U+202F des captures d'écran macOS) et ZWJ acceptés. L'UI les affiche sous le résultat, avec un bouton « 📋 Copier » chacune.
S'y ajoutent `X-API-Key` et le périmètre de chemin par groupes (`require_path_in_scope`, voir « Autorisation par
groupes » ci-dessous) ; `ALLOW_DESTRUCTIVE`/`ALLOW_DOWNLOADS` ne le couvrent pas.

#### Autorisation par groupes (reverse proxy OIDC/auth_request)

Cas d'usage : un reverse proxy (nginx `auth_request`, oauth2-proxy…) authentifie l'utilisateur par
OIDC et transmet ses groupes dans un header HTTP (ex. `X-Groups: ops-admins,ops-readers`, liste
séparée par des virgules). `borgHelperWWW` peut vérifier ces groupes pour n'autoriser, **par nick**,
que les actions correspondant au niveau d'accès de l'utilisateur — **complémentaire** à `X-API-Key`
(jamais un remplacement : `X-API-Key` reste requis sur toutes les routes, que l'autorisation par
groupes soit activée ou non).

**Désactivée par défaut** — `BORGHELPERWWW_GROUPS_HEADER`/`--groups-header`/`groups_header` absent :
comportement inchangé, seule `X-API-Key` fait foi. Une fois activée (nom du header à lire, ex.
`X-Groups`) :

- Chaque nick porte trois listes de groupes dans son `.borghelperrc` — **`GROUPS_ADMIN`**,
  **`GROUPS_WRITE`**, **`GROUPS_READ`** (comma-séparées, repli sur `[DEFAULT]` comme toute autre
  clef — voir plus haut). **Hiérarchiques** : appartenir à un groupe de `GROUPS_ADMIN` donne aussi
  accès écriture et lecture sur ce nick ; `GROUPS_WRITE` donne aussi accès lecture — pas besoin de
  répéter un même groupe dans les trois listes.
- Chaque route est classée : **lecture** (`Stats`, `LstBkp`, `LstBkpFls`, `Report`, `DiffBkp`,
  `Search`, `FileHist`, `TreeHist`, `TreeFind`, `DuIdx`, `CacheInfo`, `IdxTop`, `DiffTop`,
  `Restore -L`, `/download/file`, `/download/tar`), **écriture** (`Bkp`, `Index`, `Restore`,
  `CacheClean`), **admin** (`Prune`, `DelBkp`, `IdxPurge`, `Init`, `Key`). `Login` est un cas
  particulier : accès admin requis sur le nick visé s'il existe déjà (mise à jour), ou sur la section
  `[DEFAULT]` s'il s'agit d'en créer un nouveau (aucune section propre où lire une politique).
- **Plusieurs nicks en un appel** (`nick=ALL` ou `nick=a,b,c`) : *fail-closed* — la requête entière est
  refusée (`403`, nommant le premier nick en cause) si le niveau requis manque pour **au moins un**
  des nicks visés, jamais de filtrage silencieux d'une partie de la liste.
- Header absent ou vide sur une requête donnée (alors que l'autorisation par groupes est active) :
  aucun groupe ⇒ aucun accès (`403` sur toute route porteuse d'un nick).
- **`nick` absent** (≥ 1.32.0, **correctif de sécurité**, mode `-C` compris) : une route dont `nick` a une
  valeur par défaut (`/stats`, `/report`, `/cacheinfo`, `/cacheclean`, `/idxtop`, `/difftop`, `/idxpurge` :
  tous les nicks) est contrôlée comme `nick=ALL`. Avant (≤ 1.31.19, mesuré) : contrôle sauté — un groupe
  sans aucun droit lisait les données de tous les nicks et `/cacheclean`/`/idxpurge` agissaient. `/stats`
  sans `nick` : chaque section que `borgHelper -c Stats` affiche est contrôlée (une section portant une clé
  `ALL` comprise, que `ALL` ne liste pas).
- **Route à un nick, appelant à périmètre restreint** (≥ 1.32.0, **correctif de sécurité**, mode `-C` compris)
  : LstBkpFls, DiffBkp, Restore, Restore -L, téléchargements — `nick` doit nommer **exactement un** nick :
  `ALL`, vide, liste ou doublon -> `400`, rien lancé ; espaces autour, élément vide (`n1,`), `DEFAULT`, `_…` -> `403` (nom mal formé = nick inconnu, niveau 0
  au contrôle des groupes, avant la route ; 1.38.0). Avant : périmètre lu sur la chaîne brute
  (vu comme « illimité ») ; en mode dossier, le nom nettoyé était ensuite lancé.
- **Interface web — nicks sans aucun droit invisibles** : le comportement *fail-closed* ci-dessus
  refuserait en bloc `GET /report?nick=ALL` (utilisé par la liste des serveurs) dès qu'**un seul** nick
  configuré est inaccessible à l'utilisateur — inutilisable pour un affichage multi-nick. L'interface
  web contourne ceci côté client, sans toucher à la logique *fail-closed* elle-même : elle appelle
  d'abord `GET /access` (voir [Endpoints](#endpoints)), n'envoie ensuite `GET /report` qu'avec la liste
  **explicite** des nicks où elle a un droit de lecture au moins (jamais `nick=ALL`), et affiche « Aucun
  serveur accessible avec vos droits actuels. » si cette liste est vide. Un nick sans aucun droit
  n'apparaît ainsi jamais dans la liste des serveurs ni dans la navigation rapide, exactement comme s'il
  n'existait pas pour cet utilisateur — et reste bien entendu inaccessible en accès direct (la requête
  `403` habituelle, `nick` étant explicite).
- **Badges de sécurité personnalisés** : les trois badges de l'en-tête (voir
  [Endpoints](#endpoints)) sont d'abord calculés à partir des seuls réglages globaux
  `allow_destructive`/`allow_downloads` (avant connexion), puis affinés après connexion avec le
  résultat de `/access` — **🔒 Destructions désactivées** tient compte de l'accès admin réel de
  l'utilisateur (pas seulement `allow_destructive`), **🚫 Téléchargements désactivés** de son accès à au
  moins un nick, et **⚠️ Tout autorisé** exige en plus d'être admin sur la **totalité** des nicks
  configurés — un badge ne minimise donc jamais le niveau de restriction réellement subi par
  l'utilisateur connecté.

**Périmètre de chemin par groupe (`GROUPS_PATHS` / `GROUPS_PATHS_RESTORE`, `spec-groups-paths-restore`)**
: depuis borgHelperWWW 1.18.7, le périmètre de chemin est **scindé lecture/restauration** —
`GROUPS_PATHS` régit la lecture (`Search`/`FileHist`/`TreeHist`/`TreeFind`/`DiffBkp`/`LstBkpFls`/
`DuIdx`/`IdxTop`/`DiffTop`), `GROUPS_PATHS_RESTORE` régit la restauration/téléchargement
(`Restore`/`RestorePerms`/`DownloadFile`/`DownloadTar`) — **même syntaxe exacte** pour les deux clefs.
Un groupe sans entrée dans `GROUPS_PATHS_RESTORE` reprend son entrée `GROUPS_PATHS` (repli **par
groupe**, rétro-compatible : une config qui n'utilise que `GROUPS_PATHS`, comme avant cette scission,
restreint la restauration de la même façon que la lecture). Le reste de cette section décrit
`GROUPS_PATHS` — `GROUPS_PATHS_RESTORE` suit exactement les mêmes règles, sur sa propre clef.

Navigation (borgHelperWWW ≥ 1.19.1) : dans l'arborescence de l'UI (`/treehist`), les répertoires
**parents** d'un périmètre (ex. `opt` et `opt/backups` pour `groupe:/opt/backups/mysql`) restent
affichés, marqués « accès partiel », pour pouvoir descendre jusqu'au périmètre — nom seul, sans
droits/propriétaire/historique, sans téléchargement, et sans aucun de leurs autres enfants. Les autres
commandes (Search/TreeFind/rapports/restauration) restent strictement limitées au périmètre.

**Accès direct par périmètre (borgHelperWWW ≥ 1.20.0)** — pas besoin de donner d'abord un tier
(`GROUPS_ADMIN`/`GROUPS_WRITE`/`GROUPS_READ` = accès à *tout* le nick) puis de le restreindre : un
groupe cité **uniquement** dans `GROUPS_PATHS` et/ou `GROUPS_PATHS_RESTORE` reçoit directement un accès
borné à ses chemins :

| Groupe cité dans | Lire (arborescence, Search/TreeFind, historique, Report...) | Télécharger fichier/`.tar`, consulter les droits |
|---|---|---|
| `GROUPS_PATHS` seul | ses chemins `GROUPS_PATHS` | **non** (aucun repli) |
| `GROUPS_PATHS_RESTORE` seul | ses chemins `GROUPS_PATHS_RESTORE` | ses chemins `GROUPS_PATHS_RESTORE` |
| les deux | union des deux | ses chemins `GROUPS_PATHS_RESTORE` |

Niveau équivalent à la lecture, jamais au-delà : `POST /restore` (écriture sur le disque du serveur),
`Bkp`, `Index`, `Prune`... restent réservés à `GROUPS_WRITE`/`GROUPS_ADMIN`. Comme `GROUPS_READ`, il
voit aussi la liste des archives et les stats globales du dépôt. `GET /access` renvoie `level:"read"`
et un `restore_scope` vide (`[]`) pour un groupe `GROUPS_PATHS` seul ; l'UI masque alors les boutons de
téléchargement (le serveur refuse de toute façon).

Pour un groupe qui **a** un tier, `GROUPS_PATHS` reste un raffinement orthogonal —
il ne fait jamais qu'un nick est accordé, seulement *quelle partie* de ce nick l'est. Un groupe
absent de `GROUPS_PATHS` conserve un accès chemin illimité dans la limite du tier qu'il détient
déjà (comportement rétro-compatible : c'est déjà ce qui se passe aujourd'hui pour un groupe
absent de `GROUPS_ADMIN/WRITE/READ`). Résolution strictement par nick (mêmes conventions que
`_effective_level` : lecture via `cfgread(nick)`, repli natif `[DEFAULT]`), la plus permissive
gagne : si **au moins un** des groupes correspondants de l'appelant (ceux qui lui donnent déjà un
tier sur ce nick) est absent de `GROUPS_PATHS`, le périmètre est **illimité** quels que soient ses
autres groupes ; sinon le périmètre est l'**union** des préfixes de tous ses groupes scopés
correspondants, canonicalisée (`/` final retiré, doublons éliminés, tout préfixe déjà couvert par
un préfixe plus large gardé retiré — la racine `/` absorbe alors tout le reste). Voir
[Fichier de configuration](#fichier-de-configuration) pour la syntaxe exacte de la clef.

Story 1.1 **résout et expose** ce périmètre (voir `GET /access` ci-dessous). Depuis la Story 1.3,
il est aussi **appliqué** — en filtrage a posteriori — sur six des neuf commandes de lecture
concernées : `Search`, `FileHist`, `LstBkpFls`, `DiffBkp`, `TreeHist`, `TreeFind`. Principe : dès
qu'**au moins un** nick de la requête porte un périmètre restreint, `borgHelperWWW` appelle
`borgHelper` en interne avec `-j` (même si le client n'a rien demandé de spécial), retire du JSON
obtenu les lignes/chemins hors périmètre, et répond avec ce JSON — **la réponse devient alors
JSON même sans `?json=true`** (`TreeHist`/`TreeFind`) et même si le client n'a jamais eu la
possibilité de le demander (`Search`/`FileHist`/`LstBkpFls`/`DiffBkp`, qui ne gagnent aucun
paramètre `?json=` dans cette story). `DiffBkp` recalcule en plus `n_add`/`n_rem`/`n_mod` à partir
des entrées filtrées, jamais depuis le compte non filtré. Un appelant **sans aucune restriction**
sur les nicks demandés (admin, ou autorisation par groupes désactivée) ne voit **aucun**
changement de format : texte par défaut, JSON seulement sur demande explicite là où c'était déjà
possible — exactement comme avant cette story.

Depuis la Story 1.4, `DuIdx`/`IdxTop`/`DiffTop` (agrégats disque/top-N par chemin) sont filtrés eux
aussi — mais pas par simple retrait de lignes comme les six commandes ci-dessus : ces trois
commandes **groupent/agrègent déjà** (en Python, voire en SQL pour `DuIdx`) **avant** de produire
leur JSON existant, donc filtrer ce JSON après coup serait incorrect (une frontière de périmètre
peut tomber au milieu d'un groupe déjà constitué). `borgHelper` expose donc, en plus de son mode
groupé existant, un mode **brut** ungroupé, une ligne JSON par chemin — `-R` pour `DuIdx` (dont le
`-j` existant reste le mode groupé historique, inchangé) ; `-j` pour `IdxTop`/`DiffTop`, qui
n'avaient aucun mode JSON avant cette story. Quand l'appelant est scopé, `borgHelperWWW` demande ce
mode brut, retire les lignes hors périmètre, puis **recalcule lui-même** le regroupement/tri/top-N
à partir des lignes filtrées — jamais un total/classement transmis depuis le calcul non filtré puis
partiellement masqué. `DuIdx`/`IdxTop`/`DiffTop` sont traités **mono-nick** pour le périmètre (comme
`LstBkpFls`/`DiffBkp` en Story 1.3) : `nick=ALL`/plusieurs nicks chez un appelant scopé est refusé
(`400`, aucune donnée) plutôt que de tenter un regroupement inter-nicks que cette story ne construit
pas pour ces trois commandes. Les figures « Exclus » (`IDX_EXCLUDE`) et « Inchangés par archive »
(dérivées de `nfiles`, sans colonne de chemin) sont des figures **portant sur le nick entier** — non
scopables correctement — et sont donc **omises** de la réponse pour tout appelant scopé, jamais
approximées. Une paire d'archives (`DiffTop`) sans la moindre ligne dans le périmètre renvoie un
résultat vide (`rows: []`), jamais une erreur. Un appelant sans restriction ne voit, comme pour les
six autres commandes, **aucun** changement de format.

**`Restore`/`Restore -L`/`/download/file`/`/download/tar` (Epic 2, Story 2.1) : garde PRÉ-appel,
jamais un filtrage a posteriori.** Ces quatre routes écrivent sur le disque du serveur
(`POST /restore`) ou streament des octets directement (`/download/*`, qui appellent `borg`
directement, en contournant `borgHelper`) — un filtre après coup serait déjà trop tard, l'action
ayant eu lieu avant qu'un filtre ne puisse s'appliquer. `require_path_in_scope(request, nick, path)`
réutilise telle quelle la même résolution de périmètre (`_resolve_path_scope`/`_path_in_scope`) que
les commandes ci-dessus, mais tranche AVANT tout appel `borg`/`borgHelper` : chemin hors périmètre
⇒ aucun appel sur le chemin demandé, jamais (depuis 1.27.5 : la commande tourne sur un leurre, voir ci-dessous).

Sur un chemin hors périmètre, chaque route répond **exactement comme pour un chemin qui n'existe pas** —
**jamais un `403` distinct** : un `403` permettrait à l'appelant de distinguer « hors périmètre » de « n'existe pas »
par le seul code de statut, ce qui confirmerait indirectement qu'un chemin existe quelque part dans l'archive même si
l'appelant n'a pas le droit de le voir (voir [Codes retour](#codes-retour)). Depuis borgHelperWWW 1.27.5, cette réponse
n'est plus une imitation écrite à la main : la **vraie commande** est exécutée sur un **leurre** garanti inexistant (nom
aléatoire, joker conservé si le chemin en contient un), puis le leurre est remplacé par le chemin demandé dans le texte
renvoyé. Résultat identique par construction — texte, code de sortie, contenu téléchargé (`404` « introuvable » depuis 1.30.2, ou `.tar` vide),
nom de fichier, **et temps de réponse** — quelles que soient les versions de borg et de borgHelper ; rien n'est
extrait. Auparavant l'imitation avait dérivé : pour un joker, code 1 et « never matched » alors que la vraie réponse
est code 0 sans ce message, et elle était instantanée. Contrôlé par `push_selftest` sur le dépôt de démo (quatre
routes, avec et sans joker).

`GET /download/tar` sans `prefix` (export de l'archive entière) est traité comme hors périmètre pour
tout appelant dont le périmètre résolu ne couvre pas déjà l'ensemble de l'arborescence (`prefix` omis
⇒ chemin racine, `''`, comparé au périmètre comme n'importe quel autre chemin) — un export non borné
ne peut être « dans le périmètre » d'un périmètre qui ne couvre pas tout. Cas particulier : un groupe
explicitement configuré avec `GROUPS_PATHS = groupe:/` (périmètre racine) obtient légitimement
l'export complet — `/` absorbe tout par construction (`_canonicalize_scope`, Story 1.1), c'est
l'équivalent délibéré d'un accès illimité, pas un contournement. Un appelant **sans aucune
restriction** (admin, groupe absent de `GROUPS_PATHS`, ou autorisation par groupes désactivée) ne
voit **aucun** changement — export complet toujours disponible, exactement comme avant cette story.

`Bkp/Index/Prune/DelBkp/Init/Key/IdxPurge/Stats` n'ont pas de notion de sous-chemin et ne sont jamais
concernés.

⚠️ **Chemins stockés sans `/` initial, préfixes `GROUPS_PATHS` avec un `/` initial** : vérifié
contre le dépôt réel (`borg create /lib/modules` stocke des chemins d'archive `lib/modules/...`,
jamais `/lib/modules/...`), alors que `GROUPS_PATHS` s'écrit **avec** un `/` initial (exemple
Story 1.1 : `GROUPS_PATHS = ops-readers:/lib/modules/6.8.0-generic`). La fonction de comparaison
partagée (`_path_in_scope`, AD-7 — segments de chemin complets, jamais sous-chaîne) normalise ce
décalage en retirant le `/` initial des préfixes de périmètre avant de comparer — sans cette
normalisation, toute comparaison scopée échoue silencieusement et un appelant scopé n'obtient
jamais aucun résultat, pour aucun nick (trouvé en investigation d'implémentation, avant tout
déploiement — fail-closed, jamais une fuite, mais un vrai bug fonctionnel).

⚠️ **`GROUPS_PATHS` est relu, et donc revalidé, à chaque appel** — `.borghelperrc` est revalidé à
chaque appel (`cfgread()` fait un `stat` : un rc modifié est relu ; l'analyse n'est gardée que pour un état inchangé du fichier et
au plus 5 s — rc sur NFS/CIFS/sshfs : modification vue avec 5 s de retard au plus, plus le cache d'attributs du client). Une valeur
`GROUPS_PATHS` rendue ambiguë (séparateur réservé dans un nom de groupe ou un chemin) **pendant que
le process tourne** échoue donc bruyamment dès le prochain appel qui résout un périmètre pour ce
nick — `500` non catché, jamais une réponse silencieusement dégradée. Depuis 1.20.0 (accès direct
par périmètre), **pour tout appelant** de ce nick, même sans tier : `GROUPS_PATHS` doit être lu pour
savoir s'il y figure. La
validation faite une fois au démarrage (`_validate_groups_paths_startup()`) n'est qu'un fail-fast
pour le cas courant (faute de frappe détectée avant que le service ne serve du trafic), pas le seul
point de contrôle. `GET /access` n'est donc **plus inconditionnellement `200` pour un appel
authentifié qui détient un tier sur le nick concerné** — voir sa propre description plus bas.

⚠️ Le header n'est vérifié que pour sa **valeur**, jamais pour sa **provenance** — ce mécanisme
suppose que `borgHelperWWW` n'est atteignable **que** via le reverse proxy de confiance qui pose ce
header (bind sur `127.0.0.1` + reverse proxy sur la même machine, ou pare-feu équivalent), exactement
la même hypothèse que pour `X-Forwarded-For` (voir section suivante). Un accès direct au port de
`borgHelperWWW`, en contournant le reverse proxy, permettrait de forger n'importe quelle valeur de ce
header.

`GET /version` renvoie `groups_auth_enabled` (booléen — jamais le nom du header ni les groupes eux-mêmes).

#### Derrière un reverse proxy — IP du navigateur et utilisateur dans les logs

**Journal des requêtes** (borgHelperWWW ≥ 1.25.0) : une ligne par requête sur stderr, produite par
borgHelperWWW lui-même (plus le journal d'accès d'uvicorn, désactivé en exécution directe) :

```
[req] 203.0.113.9 alice@example.org "POST /api/login?servername=x&repo=u@h:r&repo_passphrase=***" 200 213ms
       │           │                  │                                                         │   └ durée (suivie d'une issue pour un téléchargement, voir plus bas)
       │           │                  │                                                         └ statut (499 : client parti avant la réponse)
       │           │                  └ requête — paramètres sensibles masqués (passphrase, clé, secret, token)
       │           └ utilisateur (header BORGHELPERWWW_USER_HEADER), « - » si absent/non configuré
       └ IP du navigateur
```

**Téléchargements** (`/download/*`, borgHelperWWW ≥ 1.31.10) : la ligne est écrite à la **fin réelle du transfert** — durée
totale, pas celle de l'en-tête — et dit l'issue quand le flux n'est pas complet. Autres routes : ligne écrite à la réponse,
comme avant.

```
[req] 127.0.0.1 - "GET /api/download/file?nick=dl&path=d/gros.bin" 200 61234ms
[req] 127.0.0.1 - "GET /api/download/file?nick=dl&path=d/gros.bin" 200 3021ms (client parti)
[req] 127.0.0.1 - "GET /api/download/file?nick=dl&path=d/gros.bin" 200 3044ms (flux coupé)
[req] 127.0.0.1 - "GET /api/download/file?nick=dl&path=d/gros.bin" 499 1012ms (client parti avant la réponse)
```

| Fin de ligne | Signification |
|---|---|
| (rien) | téléchargement complet |
| ` (client parti)` | le client a fermé la connexion en cours de transfert ; c'est aussi l'issue par défaut d'un transfert non fini qu'aucune autre règle ne classe |
| ` (flux coupé)` | borg en échec en cours d'envoi, chien de garde d'inactivité (borg arrêté, ou données restées non lues), arrêt du serveur pendant l'envoi, erreur inattendue pendant l'envoi — fin de transfert jamais envoyée |
| ` (client parti avant la réponse)`, statut 499 | client parti avant l'en-tête : rien envoyé, aucune trace (avant 1.31.10 : sous Starlette 0.18 `500` et une trace `RuntimeError: No response returned.` ; sous 1.7 `200 …`). Le départ est sondé au relais de l'en-tête : la sonde peut consommer un `http.disconnect`, qu'uvicorn (seul serveur pris en charge) redonne à chaque lecture |

Ordre et moment : quand le corps du téléchargement constate l'échec de borg (ou une erreur pendant l'envoi), son `[ERREUR]`
vient AVANT la ligne `[req]` ; pour les autres lignes du même téléchargement (`[ERREUR]` du chien de garde d'inactivité,
`[WARN]` d'abandon), l'ordre n'est pas garanti. La ligne arrive tard pour un client qui cesse de lire (jusqu'au chien de
garde) ; elle manque si le processus est tué avant la fin du transfert, ou si la requête est annulée entre la fin de la route
et le début de la réponse. Derrière un proxy qui parle HTTP/1.0 à borgHelperWWW (nginx ancien sans
`proxy_http_version 1.1`, ou `proxy_http_version 1.0` — voir l'encadré « Reverse proxy » de `/download/file`), le client peut
toujours voir un flux coupé comme complet, même si la ligne dit ` (flux coupé)`.

**IP du navigateur** : si la connexion vient d'un reverse proxy listé dans
`BORGHELPERWWW_TRUSTED_PROXIES` / `--trusted-proxies` / `trusted_proxies` (IP ou CIDR séparés par des
virgules, `*` = toutes ; défaut `127.0.0.1`, proxy sur la même machine), l'IP journalisée est lue dans
`X-Forwarded-For`, parcouru de droite à gauche en sautant les proxies de confiance : la première IP non
fiable est le navigateur (jamais la plus à gauche d'emblée, qu'un client peut forger). Une connexion qui
ne vient pas d'un proxy de confiance est journalisée avec son IP réelle, `X-Forwarded-For` ignoré.
Élargir `trusted_proxies` à l'IP réelle du reverse proxy s'il n'écoute pas sur `127.0.0.1` (conteneur,
load-balancer distant…) ; `*` à réserver aux réseaux fermés. **Même comportement dans les deux modes de
lancement** : ce réglage est lu par borgHelperWWW lui-même, y compris sous `uvicorn borgHelperWWW:app`
(avant 1.25.0 il était sans effet dans ce mode). Sous uvicorn externe, ajouter `--no-access-log` pour ne
pas doubler chaque ligne avec le journal d'uvicorn.

```bash
# reverse proxy sur un hôte distinct (10.0.0.5)
BORGHELPERWWW_TRUSTED_PROXIES=10.0.0.5 uvicorn borgHelperWWW:app --host 0.0.0.0 --port 8000 --workers 2 --no-access-log
```

**Identité de l'utilisateur** : `BORGHELPERWWW_USER_HEADER` / `--user-header` / `user_header` = nom du
header dans lequel le reverse proxy (OIDC, `auth_request`…) transmet l'email ou le nom de l'utilisateur
(ex. `X-Email`, `X-Forwarded-User`). S'il est configuré et présent, sa valeur est journalisée avec chaque
requête et enregistrée avec les abonnements aux notifications (champ `user` du fichier JSON des
préférences, mis à jour à chaque abonnement ou modification, conservé si le header manque) — pour savoir
qui reçoit quoi et accompagner les utilisateurs. Caractères de contrôle retirés, 256 caractères max.
`BORGHELPERWWW_REQUIRE_USER` / `--require-user` / `require_user = true` : **refuse (403)** toute requête
sans ce header (sauf `/healthz`, pour la supervision) ; exige `user_header` (sinon borgHelperWWW refuse
de démarrer). ⚠️ Comme `groups_header` : le reverse proxy doit être la seule voie d'accès et **écraser**
tout header de même nom envoyé par le navigateur — sinon n'importe qui peut s'attribuer une identité.
C'est une identification, pas une authentification (qui reste `X-API-Key` + groupes).

Détail de la résolution : voir [TECHNICAL.md](TECHNICAL.md), section « borgHelperWWW — IP client réelle
derrière un reverse proxy ».

- **`uvicorn borgHelperWWW:app`** : uvicorn importe le module et possède seul `sys.argv` — seules les
  variables d'environnement sont lues, pas d'options CLI possibles ici.
- **`python3 borgHelperWWW ...`** : les options CLI ci-dessus sont prioritaires sur les variables
  d'environnement déjà présentes.

### Lancement

```bash
# Via options CLI (exécution directe uniquement)
python3 borgHelperWWW -C /etc/borghelperrc-www -K "$(openssl rand -hex 32)" --host 0.0.0.0 --port 8000

# Via variables d'environnement (marche dans les deux modes)
export BORGHELPERWWW_CFGFILE=/etc/borghelperrc-www
export BORGHELPERWWW_API_KEY=$(openssl rand -hex 32)
python3 borgHelperWWW                      # dev, uvicorn intégré
# ou en prod :
uvicorn borgHelperWWW:app --host 0.0.0.0 --port 8000 --workers 2
```

Swagger interactif : `http://<host>:<port>/docs` — également accessible via un lien dans le pied de
page de l'interface web (visible sur toutes les pages, y compris la page de connexion).

### Interface web

`http://<host>:<port>/` — page unique (SPA, HTML/CSS/JS vanilla, aucune dépendance externe, servie par
`borgHelperWWW_ui.html`, obligatoirement à côté du script). Titre **borgHelperWWW**, lien vers `/`,
répété dans l'en-tête et le pied de page — visible sur toutes les pages.

1. **Connexion** : saisie de la clé `X-API-Key`. Vérifiée par `GET /access` (UI ≥ 1.29.0 ; avant : un `Report` hors-ligne jeté) —
   401 : « Clé API invalide. », erreur réseau : le message de la requête ; la page s'ouvre aussitôt, sans attendre la liste.
   Conservée en `sessionStorage` (effacée à la fermeture de l'onglet, jamais persistée sur disque). Bouton
   **Serveurs** dans l'en-tête (à côté de **Déconnexion**), visible sur toutes les pages sauf
   Connexion et Serveurs elle-même, pour revenir directement à la liste des serveurs.
2. **Serveurs** : liste des nicks avec un rapport sommaire hors-ligne (aucune passphrase requise pour
   cette liste — lecture SQLite uniquement). **Affichage progressif** (UI ≥ 1.29.0) : un seul `GET /access` et un seul
   `GET /frontpage` (UI ≥ 1.30.0 ; avant : `GET /report`) par chargement — jamais un appel par carte ; le serveur ne lance **aucun**
   `Report` à l'affichage quand ses facettes sont valides (voir [Page de garde : `/frontpage`](#page-de-garde--frontpage)). Les **cartes** (nom, badges connus de `/access` : Bkp en cours, base non chiffrée, client absent…) sont dessinées dès
   la réponse de `/access`, avec « ⏳ » à la place de la ligne ; la **ligne** (dernière, depuis, durée, taille, récupérable,
   espace restant, modifs) et les badges qui en dépendent (retard, erreur `***`) arrivent avec la réponse de `/frontpage`, **sur
   place** (un clic ou un groupe déplié pendant l'attente ne sont pas perdus ; `aria-busy` sur la liste pendant l'attente). Un rapport
   partiel est dessiné et dit : « Serveurs absents du rapport : X, Y » (nicks lisibles de `/access` absents de la réponse de `/frontpage`) et les lignes
   `[ERREUR]` du `stderr` (délai d'un fichier de conf du mode dossier…), une ligne chacune, à la suite des autres messages (« Serveur inconnu… »,
   « droits/périmètre indisponibles ») ; jamais les `[WARN]` ni les lignes d'état (« Bkp en cours », base non chiffrée…), ordinaires même en
   code 1 ou 2. Le
   `/access` de l'ouverture de la page (ou de la connexion) est réutilisé par la liste ; **Rafraîchir** (et le bouton
   **Serveurs**) rejoue `/access`, `/frontpage` et `/storage` (il relit les facettes : le serveur ne recalcule que ce qui a changé).
   **Carte en recalcul** (UI ≥ 1.30.0) : l'état de chaque nick est `ok` (ligne à jour, sans marque), `stale` (les bases du nick ont changé : la ligne
   **précédente** reste affichée, marquée « ⏳ », jusqu'à son remplacement) ou `pending` (pas encore de ligne : « ⏳ état en cours de chargement… »).
   Tant qu'une carte n'est pas `ok`, la page relit `GET /frontpage?nick=…` (ces nicks seuls) **toutes les 2 s, au plus 60 s** ; au-delà, un message
   « Mise à jour en cours côté serveur (X, Y) — cliquez sur Rafraîchir » (jamais en boucle ; effacé quand la relecture repart). Un nick dont le **Bkp est vivant** n'est pas relu
   (sa ligne ne peut pas être refaite avant la fin du Bkp) ni compté dans les 60 s : sa carte dit « ⏳ Bkp en cours : ligne mise à jour à sa fin » et il est relu à la fin du Bkp. La
   relecture s'arrête dès qu'une autre page s'affiche, qu'un nouveau chargement commence ou à la déconnexion. Ligne de **liens rapides** au-dessus de la liste (un par
   serveur) : clic → défilement direct vers la carte de ce serveur (utile quand la liste est longue).
   Nom en **rouge** (lien ET titre de la carte) si `Report` remonte une erreur pour ce serveur (`nom`
   préfixé par `***` — diff.db absent, dernière sauvegarde plus ancienne que `MAX_AGE_BKP`, ou erreur
   SQLite). Bouton **+ Nouveau serveur** pour `Login`. Pas de saisie de
   passphrase sur cette page — juste un badge indiquant si elle est déjà enregistrée pour la session ou
   non ; à renseigner sur la page du serveur concerné. Bouton **▶ Backup** sur chaque carte serveur pour
   lancer un `Bkp` immédiat (confirmation avant lancement ; utilise la passphrase de session si
   enregistrée, sinon celle du `.borghelperrc` si présente — avertissement sinon) ; la liste se
   rafraîchit automatiquement une fois terminé. Bouton **🗂 Explorer** juste à côté pour accéder
   directement à l'explorateur d'arborescence de ce serveur, sans passer par la page de détail.
   Plus de tableau des 10 dernières sauvegardes sous chaque carte (UI ≥ 1.29.0, story 104 : il coûtait un `Report`
   par carte à chaque chargement) : bouton **📜 Historique complet** juste à côté pour ouvrir la vue Historique (point 5)
   de ce serveur (toutes les archives, graphiques, actions) ; la page du serveur est inchangée. Fin d'un Bkp vu par la
   relecture de `/access` (toutes les 30 s) : la ligne de la carte est rechargée (`/frontpage?nick=` du nick ; ligne précédente marquée « ⏳ » si son recalcul n'est pas fait).
   Badge **🔓 base non chiffrée** (UI ≥ 1.17.0) sur la carte et la page d'un serveur dont une base (`diff.db`,
   `cache.db`) est restée en clair alors que `DB_ENCRYPT` est actif et qu'une passphrase est disponible — noms de
   fichiers en clair sur disque ; la bulle donne la commande `DbEncrypt`. Aucun badge pour une base chiffrée ni pour
   `DB_ENCRYPT=false` volontaire. Source : champ `db_plain` de `GET /access`.
   **Mode dossier** (UI ≥ 1.25.0, borgHelperWWW ≥ 1.32.1, `rc_order` de `GET /access`) : un titre par fichier de conf
   (préfixe), ses cartes dessous ; groupes dans l'ordre des lignes `[_borgHelperWWW_rc]` du maître (un préfixe absent de
   cet ordre ensuite, trié), nicks triés par nom dans chaque groupe. Carte titrée du nick **nu** (`db`) ; nom complet
   `préfixe:nick` en infobulle, dans les boutons, les liens et l'adresse (`/serveur/web%3Adb`), et sur la page du
   serveur. Clic sur le titre d'un groupe (un bouton : Entrée/Espace au clavier) : replié/déplié — replié, il montre le nombre de serveurs
   et **⚠ erreur** si l'un d'eux est en erreur ; état gardé par navigateur (`localStorage`), tout déplié par défaut ou
   si le stockage est indisponible (préfixes qui ne sont plus affichés : oubliés) ; un lien rapide vers une carte d'un
   groupe replié le déplie à l'écran seulement (replié de nouveau au chargement suivant). Liens rapides groupés
   de même (« web : db · front │ mail : db · imap ») ; page **🔔 Notifications** : un sous-titre par fichier de conf,
   nicks nus dessous (nom sans préfixe resté dans un ancien abonnement : sous « (sans préfixe) », en dernier). Liste des serveurs et liens
   rapides : un groupe n'apparaît que si l'appelant peut lire au moins un de ses nicks ; Notifications, une fois abonné :
   portée figée de l'abonnement (un préfixe qu'on ne lit plus y garde son sous-titre). Mode `-C` : rien ne
   change (aucun titre, aucun préfixe).
   Bloc **Stockages** (UI ≥ 1.26.0, borgHelperWWW ≥ 1.33.0) au-dessus de la liste : une ligne par hôte de stockage
   (dépôts, taille, croissance, par mois, depuis la première mesure et durée en jours) et une par dépôt (nicks, taille, date
   de mesure ou « aucune mesure »), erreurs par nick (ou par fichier de conf en échec, `préfixe:*`) dessous — `GET /storage`, seulement les nicks que l'appelant peut lire
   (mode dossier : une seule vue, noms `préfixe:nick`) ; masqué face à un serveur plus ancien. Voir [`Storage`](#storage).
   Page **📦 Dépôt** (UI ≥ 1.35.0, borgHelperWWW ≥ 1.43.0, borgHelper ≥ 1.0.234 ; `/depot/<id>`, id = `repo_key` de `/storage`, jamais l'hôte ni le chemin) :
   lien « 📦 Dépôt » sous chaque dépôt de Stockages, sur les cartes et sur la page d'un serveur (posés après `/storage`, absents face à un borgHelper plus
   ancien). Contenu : fraîcheur (« Relevé du … » — « Aucun relevé : il sera fait au prochain Index »), une ligne par nick lisible (archives, plus ancienne et plus
   récente, dernier Bkp, dernier Prune avec son gain mesuré — d'après `/access`, aucun graphique —, tailles ; « base chiffrée : passphrase absente du rc »),
   totaux du dépôt (taille dédupliquée, ratio, croissance, place) **seulement pour qui lit tous les nicks du dépôt**, filtre par nick, tableau de toutes les
   archives vivantes (nom, nick, date, durée, tailles, fichiers, ajoutés/modifiés/supprimés, origine, commentaire) triable au clic (`aria-sort`, clavier), 50 par
   page, `†` = taille « unique aujourd'hui » (non mesurée à la création : archive hors de tout nick, ou d'un nick sans mesure) ; archives **sans nick** (aucun nick d'aucun fichier de conf servi ne les couvre :
   borgmatic, à la main) visibles et filtrables par l'**admin de tous les nicks du dépôt** seulement (sans groupes : tout le monde). Noms d'archive et
   commentaires échappés. Voir [`Depot`](#depot) et `GET /repo`.
   UI ≥ 1.27.0 (borgHelperWWW ≥ 1.34.0, borgHelper ≥ 1.0.209) : « ⚠ stockage presque plein » sous un stockage en alerte et,
   sous chaque dépôt mesuré, ligne « Place : 92 % occupé, 150.00 GB libres sur 1.88 TB, ~12 j restants — df ssh, 2026-10-20
   12:03 UTC » (« ~ » : capacité déclarée ; place inconnue : « depuis », sa raison et la dernière mesure connue) ; la carte d'un
   serveur montre `reste` tel que Report le donne (place mesurée d'un dépôt distant, ⚠ — carte en rouge).
   Bandeau **🧹 Nettoyage possible sur le serveur** (UI ≥ 1.19.5) quand la machine garde des restes de dépôts borg
   disparus ou de nicks retirés : nombres et tailles seulement, avec la commande `borgHelper -c BorgCleanup` —
   l'interface ne supprime rien. Source : champ `borg_cleanup` de `GET /access` (borgHelperWWW ≥ 1.28.5 ; `null` s'il
   n'y a rien, ou pour un appelant sans droit admin quand les groupes sont actifs ; recalculé au plus toutes les 5 min ;
   masqué si `/access` échoue).
3. **Détail d'un serveur** : champ **BORG_PASSPHRASE** à enregistrer pour la session (`sessionStorage`,
   par nick) — c'est ici, et seulement ici, qu'elle se saisit. Envoyée en `X-Borg-Passphrase` pour les
   actions qui en ont besoin (repérées par 🔑) ; les actions destructives (`Prune`, `DelBkp`, `Restore`,
   `IdxPurge`, `Init`) demandent une confirmation avant exécution. Le résultat brut (`exitcode`, `stdout`,
   `stderr`) s'affiche tel quel. Bouton **🗂 Explorer l'arborescence** dans le bandeau du serveur.
   En haut de cette page, de l'explorateur et de l'Historique complet (UI ≥ 1.13.4), une étiquette
   **🖥 nom du serveur** rappelle le serveur en cours ; retour à la liste par le bouton **Serveurs** de
   l'en-tête (plus de bouton « ← Serveurs » / « ← Retour au serveur »).
4. **Explorateur d'arborescence** (`TreeHist -j`) : navigation façon gestionnaire de fichiers. Colonnes
   **Droits** (ls-style, `drwxr-xr-x`…) et **Propriétaire** (`user:group (uid:gid)`) affichées pour
   chaque entrée — dernier état connu. Chaque navigation (clic sur un dossier, sur le fil d'Ariane, sur
   Explorer) affiche une **animation de chargement** le temps de la réponse ; un numéro de séquence
   protège contre l'API lente : une réponse arrivée après qu'une navigation plus récente a eu lieu est
   **ignorée** (jamais affichée), pour ne jamais montrer le contenu d'un autre répertoire ou d'un autre
   serveur que celui affiché à l'écran. Même protection sur la liste des serveurs et sur l'Historique
   complet.
   - **Fichiers/répertoires supprimés** : listés eux aussi (badge « supprimé »), tant qu'ils restent
     récupérables. Cliquer sur un fichier supprimé, ou en télécharger un depuis la recherche, ouvre la
     fenêtre de téléchargement avec l'archive de dernière présence **présélectionnée** (plutôt que
     « dernière archive », qui échouerait — le fichier n'y est plus). Un dossier entièrement supprimé
     reste explorable normalement (son ancien contenu s'affiche).
   - **Clic sur un dossier** : l'ouvre (contenu direct, comme `TreeHist -f <dossier>`).
   - **Notice « Droits et propriétaire »** sous l'explorateur (UI ≥ 1.16.1), visible dans tous les modes :
     en vue **épinglée** (UI ≥ 1.28.1) : ceux de l'archive affichée ; dans les autres vues : le dernier état connu (plus
     récente sauvegarde indexée contenant l'entrée), pas forcément celui des sauvegardes comparées ; inconnus (—) pour
     une entrée supprimée ; droits exacts d'une autre sauvegarde : téléchargement `.tar` « préserve les droits d'accès ».
     La boîte de téléchargement d'une entrée en vue épinglée présélectionne l'archive affichée.
   - **Affichage « Changements entre deux sauvegardes »** (UI ≥ 1.16.0) : sélecteur au-dessus de la liste, puis deux
     listes d'archives — « Depuis » (état de départ, exclue) et « Jusqu'à » (incluse). Seules les entrées ajoutées,
     modifiées ou supprimées entre les deux s'affichent (`TreeHist -X`) ; un dossier apparaît dès qu'un changement a
     eu lieu en dessous, et on y descend en restant dans ce mode. Par défaut : de l'avant-dernière à la dernière
     sauvegarde. Raccourci : bouton **🔀 Changements** de l'Historique complet (depuis la sauvegarde précédente jusqu'à
     celle-là). Téléchargement d'une entrée supprimée : archive de dernière présence présélectionnée.
   - **Clic droit sur un dossier** : télécharge un `.tar` de cette arborescence, à une archive
     choisissable dans une liste déroulante (`borg export-tar`, streamé directement au navigateur).
   - **Clic sur un fichier** : le télécharge, à une archive choisissable (streamé directement, jamais
     écrit sur le disque du serveur borgHelperWWW). Deux formats au choix : **brut** (`borg extract
     --stdout`, par défaut — contenu seul, pas de métadonnées) ou **.tar** (case à cocher « préserve les
     droits d'accès » — `borg export-tar` sur ce seul fichier, conserve mode/propriétaire/date comme dans
     l'archive borg). La liste déroulante ne propose **que les archives où ce fichier a réellement
     changé** (`added`/`modified` — `removed` exclu, `TreeHist -j -b ALL` sur son historique complet),
     pas toutes les archives du dépôt.
   - Sans archive choisie : la dernière disponible. Le `.tar` d'un dossier (clic droit), lui, propose
     toutes les archives — un instantané complet n'a pas de notion de « mouvement » à filtrer.
   - **Commande `borgHelper` équivalente** affichée systématiquement dans la fenêtre de téléchargement
     (fichier ou dossier, brut ou tar) : `Restore -n <nick> -f <chemin> -w <destination> [-b <archive>]`
     — extraction disque classique avec droits préservés (`borg extract` réel, contrairement au
     téléchargement brut navigateur) ; mise à jour en direct selon l'archive sélectionnée.
   - **Recherche** (`TreeFind -j`) : champ texte au-dessus du tableau — recherche **récursive par nom**
     à partir du répertoire actuellement affiché (motif minimal `*`/`.`, comme la commande CLI ;
     Entrée ou bouton **🔍 Rechercher** pour lancer). Résultats en liste (chemin complet, droits,
     propriétaire), chacun avec un bouton **📂 Aller au dossier** (navigue directement dans
     l'explorateur — le répertoire lui-même pour un dossier trouvé, son parent pour un fichier) et un
     bouton **⬇ Télécharger** (même fenêtre de téléchargement que ci-dessus). Bouton **✕ Revenir à
     l'explorateur** pour effacer la recherche ; toute navigation normale (dossier, fil d'Ariane)
     l'efface aussi automatiquement.
   - **Erreurs** (UI ≥ 1.24.1) : la raison donnée par borgHelper (stderr) ou par le serveur (refus `403` : son message),
     sinon « exitcode <n> » (explorateur et recherche, erreur de borgHelper sans stderr), sinon « HTTP <code> » ; le
     tableau et les entrées du répertoire précédent sont effacés. Même message (« Erreur : … ») sur la liste des
     serveurs, l'erreur de droits/périmètre (`/access` en 5xx), l'Historique complet et ses graphiques (la carte n'a plus de bloc d'historique : UI ≥ 1.29.0).
     Le refus `require_user` (« Identité utilisateur absente … ») survient quand l'en-tête utilisateur manque aux appels
     d'API : proxy d'authentification qui l'injecte sur la page mais pas sur `/api/…`, ou session du proxy expirée.
5. **Historique complet** (bouton **📜 Historique complet** sur la page Serveurs) : toutes les archives
   indexées en base pour ce serveur (`Report -o -j`, sans limite `-N`) : durée, tailles, nb fichiers,
   modifications, version de borg, plus une colonne **Actions** par archive :
   - **🗂 Explorer** : ouvre l'explorateur d'arborescence (point 4) **épinglé sur cette archive** —
     seuls les événements propres à cette sauvegarde sont affichés (`TreeHist -b <archive> -B
     <archive>`), pas ceux des autres archives. Depuis borgHelper 1.0.219, quand le snapshot de cette archive est
     en base (les `IDX_SNAP_KEEP` dernières), la vue montre **le contenu de cette archive** (entrées, droits,
     propriétaire) ; sans snapshot : un message « contenu de X non indexé… » ou, archive pas encore vue par l'Index, « X pas encore indexée… » (aucune liste).
   - **🗑 Supprimer** (`DelBkp`) : supprime définitivement cette archive — confirmation, 🔑 passphrase.
   - Bouton **⚡ Lancer Prune** en haut de la vue (portée sur tout le dépôt, pas une archive précise,
     selon `KEEP_*` de la conf) — confirmation, 🔑 passphrase.
   - Au-dessus du tableau (UI ≥ 1.12.1), une carte **Évolution** avec trois graphiques Chart.js
     (chargés via `/repohistory`/`/archivehistory`) : taille du dépôt dans le temps
     (`unique_csize`/`total_size`/`total_csize`, un point par Bkp, Prune ou Index), gain Prune (delta
     calculé côté navigateur, jamais stocké), métriques par archive dans le temps
     (`original_size`/`compressed_size`/`deduplicated_size` — cliquer sur `original_size` et `compressed_size`
     dans la légende les masque et recadre l'axe sur la taille dédupliquée), et — UI ≥ 1.13.0 — deux graphiques
     par archive : **fichiers modifiés** (barres empilées ajoutés/modifiés/supprimés), **durée de
     sauvegarde** (UI 1.19.4 : le bargraphe « taille dédupliquée par archive », doublon de la courbe
     précédente, est retiré). Une archive sans valeur reste vide, jamais comptée à
     zéro. UI ≥ 1.18.0 (borgHelper ≥ 1.0.140) : les archives supprimées du dépôt restent dans ces
     graphiques par archive pendant `STATS_RETENTION_MONTHS`, atténuées, infobulle « (supprimée) ». Nick sans historique ou sans Prune :
     message à la place du graphique concerné — un `Index` complète les données manquantes.
     **Chart.js embarqué** (borgHelperWWW ≥ 1.22.0) : copie locale `vendor/chartjs/`, servie par
     borgHelperWWW sur `/static/chart.umd.min.js` — aucun accès Internet requis côté navigateur. Si
     elle est absente du déploiement (`[WARN]` au démarrage), l'UI se replie sur le CDN
     (`cdn.jsdelivr.net`) ; ni l'une ni l'autre : message à la place des graphiques, le reste de la
     page reste fonctionnel. Même empreinte d'intégrité (SRI) vérifiée dans les deux cas.
     **Axe temporel réel** (UI ≥ 1.24.0) : sur les cinq graphiques, chaque point ou barre est placé à sa date — l'espacement
     suit le temps (Bkp à J, J+1, J+10 : écarts de 1 et 9 jours), plus des intervalles égaux par catégorie. Dates en heure
     locale du navigateur, en ISO : infobulle « 2026-10-04 10:46 », graduations selon l'échelle (« 2026-10-04 »,
     « 2026-10 », « 2026-10-04 10:00 »). `updated_at` est en UTC, `archive_date` en heure locale de l'hôte de borgHelper,
     lue dans le fuseau du navigateur : les heures des deux familles de graphiques concordent quand navigateur et hôte
     partagent le même fuseau (sinon, les dates par archive sont décalées de l'écart entre les deux). **Même échelle temporelle sur toute la page** (UI ≥ 1.31.0) : les cinq graphiques partagent le même axe X, de la date la plus ancienne à la plus récente
     de l'ensemble des données de la page (historique de taille du dépôt et archives confondus, plus une petite marge aux deux bouts) — un graphique à l'historique
     plus court est tassé à droite, une même date tombe au même endroit sur les cinq (axe Y de largeur fixe commune, zone de tracé identique ; écart mesuré ≤ 1 px
     à 800 px de large, marqueurs des extrémités visibles à 800 et 360 px). Une source en
     erreur ou sans ligne ne compte pas ; un graphique sans donnée garde son message ; masquer une série par la légende ne recadre que l'axe Y ; une seule date
     sur la page, à la minute près (étendue < 60 s) : un jour centré sur le milieu de la plage, pour les cinq. Plage recalculée à chaque chargement. Ligne à date illisible : hors de
     l'axe et de la plage, le graphique reste dessiné. Barres de largeur fixe (8 px). Adaptateur de dates écrit dans l'UI : aucune dépendance ni ressource externe en plus.
     **Premier Prune** (UI ≥ 1.24.0, borgHelper ≥ 1.0.192) : un Prune sans mesure précédente dans la fenêtre a désormais son
     gain, tiré de `baseline` de `RepoHistory` ; sans aucune mesure antérieure (`baseline` nulle, ou borgHelper plus ancien),
     il est marqué d'une croix sans barre, infobulle et ligne sous le graphique « gain inconnu : aucune mesure précédente ».
     **Gain d'un Prune** (UI ≥ 1.32.0, story 101) : `before_unique_csize − unique_csize` quand la ligne porte la mesure d'avant (borgHelper ≥ 1.0.231 : jamais négatif sur un
     dépôt partagé) ; avant < après (Bkp concurrent d'un autre nick entre les deux mesures) : croix sans barre « gain inconnu (Bkp concurrent ?) » ; ligne ancienne : calcul d'avant (mesure précédente − Prune), mais un résultat négatif devient une croix sans barre « gain inconnu (Bkp d'un autre nick ?) ». La légende des croix est générique (« gain inconnu »), la cause précise est dans l'infobulle et la ligne sous le graphique.

**Icône du site** (borgHelperWWW ≥ 1.22.0) : un fichier `favicon.ico` posé à côté de
`borgHelperWWW_ui.html` (sinon à côté de `borgHelperWWW`) est servi sur `/favicon.ico`, sans clé API —
pris en compte immédiatement, sans redémarrage. Absent : `404`, comme avant.

**Adresses partageables** (borgHelperWWW ≥ 1.26.0, UI ≥ 1.14.0) : l'adresse du navigateur suit la page
affichée — on peut la recharger, utiliser Précédent/Suivant, ou l'envoyer à un collègue pour lui
montrer exactement ce dont on parle.

| Adresse | Page |
|---|---|
| `/` | Liste des serveurs |
| `/serveur/<nick>` | Détail d'un serveur |
| `/explorer/<nick>` | Explorateur, racine |
| `/explorer/<nick>/<chemin…>` | Explorateur, répertoire `<chemin>` |
| `/explorer/<nick>/<chemin…>?archive=<nom>` | Explorateur épinglé sur une archive (depuis l'Historique) |
| `/explorer/<nick>/<chemin…>?depuis=<A>&jusqua=<B>` | Explorateur, changements entre deux sauvegardes (UI ≥ 1.16.0) |
| `/historique/<nick>` | Historique complet |
| `/notifications` | Réglages des notifications |

- Bouton **🔗 Copier le lien** à côté de l'étiquette du serveur (détail, explorateur, historique) :
  copie l'adresse dans le presse-papier (« ✅ Lien copié ») ; si le navigateur le refuse (page en HTTP
  hors `localhost`…), l'adresse s'affiche dans une fenêtre pour être copiée à la main.
- **Le lien ne dispense pas de se connecter** : la clé API reste par onglet. Sans session, la page de
  connexion s'affiche puis, une fois connecté, la page visée — l'adresse est conservée entre-temps.
- **Le lien n'accorde aucun droit** : ceux du destinataire s'appliquent (`GROUPS_*`, `GROUPS_PATHS`). Un
  serveur inconnu ou hors de ses droits renvoie à la liste avec le même message dans les deux cas —
  « Serveur inconnu ou inaccessible avec vos droits : `<nick>` » — sans révéler si ce serveur existe.
- Adresse inconnue (`/xyz`, `/explorer` sans serveur…) ouverte dans un navigateur : liste des serveurs,
  adresse remplacée par `/`. Un client API (curl…) reçoit toujours le `404` JSON habituel.
- **Titre de l'onglet** (UI ≥ 1.15.0) propre à chaque page, le plus précis d'abord — `🖥 <nick>`,
  `🗂 <nick>:/<chemin> [@ <archive>]`, `📜 <nick> — Historique`, `Serveurs`, `🔔 Notifications`,
  `Connexion` (suivi de « — borgHelperWWW ») : onglets, favoris et menu de Précédent/Suivant
  distinguent les pages.
- Non reflétés dans l'adresse : la recherche de l'explorateur et l'action ouverte dans la page détail.
- L'interface doit être publiée à la racine du site (pas sous un sous-chemin `https://host/borg/…`).
- Test de l'UI (Node, sans dépendance) : `node borgHelperWWW_ui_test.js` — routeur, badges, fin de Bkp, actions et
  graphiques de la page Historique (tous construits, séries de la courbe des tailles, archives supprimées atténuées,
  message sans données, bloc HTML de chaque graphique, chargements qui se croisent, rechargement, réponses en erreur,
  bibliothèque absente), messages d'erreur de l'explorateur et des autres pages (refus 403 du serveur, JSON illisible).
  À lancer après toute modification de ces parties de
  `borgHelperWWW_ui.html`. Inutile au déploiement.

Cette page HTML elle-même n'est pas protégée par `X-API-Key` (elle ne contient aucun secret — la clé et
les passphrases ne sont saisies et envoyées que depuis le navigateur, via `fetch()`) ; c'est l'API qui
reste la seule frontière de sécurité. En conséquence, servir `borgHelperWWW` derrière HTTPS est fortement
recommandé dès que le navigateur n'est pas sur `localhost` : la clé API et les passphrases transitent en
clair sur le réseau sinon.

### Page de garde : `/frontpage`

`GET /frontpage` (borgHelperWWW ≥ 1.37.0, UI ≥ 1.30.0 ; lecture ; `/report` est inchangé) sert la liste des serveurs **sans lancer de `Report`** : une
**facette** par nick — sa ligne de résumé, calculée en fond par `borgHelper -c Report -n <nicks> -o -j --summary` (borgHelper ≥ 1.0.225) — gardée en mémoire et
dans `<préfixe>-pagecache.db`, valable tant que l'**empreinte du nick** ne change pas (`diff.db`, `history.db`, leur `-wal` non vide, inode ; réglages du nick et de
`[DEFAULT]` — clés secrètes : leur seule **présence**, jamais la valeur ; version, date et taille du binaire borgHelper ; **citation de ce nick** par l'état d'alerte des stockages,
jamais la date du fichier : le Bkp d'un autre nick ne renouvelle pas cette ligne). Un Bkp, un Index, un Prune, un DelBkp, un IdxPurge,
un DbEncrypt, une reconstruction ou une édition du rc change l'empreinte du seul nick concerné : **seule sa ligne** est recalculée (un sous-processus `nice` par rc et par
lot de 10 nicks, jamais pendant un Bkp ni un Index de ce nick) ; filet de 24 h pour ce qu'aucune empreinte ne verrait, facette d'erreur refaite toutes les 5 min (1 h pour
« passphrase absente » : rien ne change sans l'administrateur).

```
GET /api/frontpage[?nick=a,b]      (X-API-Key ; ETag / If-None-Match -> 304 ; Cache-Control: private, no-cache)
{ "borghelper_version": "1.0.225",
  "nicks": { "<nick>": { "state": "ok" | "stale" | "pending",
                         "computed_at": "2026-11-24T16:41:27Z" | null,
                         "row": { "nom", "date derniere", "depuis", "duree", "derniere", "taille", "recuperable", "reste", "modifications" } | null,
                         "live": { "presence": "ok"|"absent"|"?", "bkp_running": bool|null, "bkp_detail": … } } },
  "errors": [ "[ERREUR] <nick>: …" ] }
```

- **`state`** : `ok` — ligne à jour (empreinte courante) ; `stale` — ligne de l'empreinte **précédente**, recalcul en cours ou en attente (l'UI la marque « ⏳ ») ;
  `pending` — aucune ligne encore (`row` null ; serveur tout juste démarré sans `pagecache.db`, nick neuf). Un nick **non calculable** (Bkp vivant, `index-running.lock`
  tenu) reste `stale`/`pending` jusqu'à la fin du Bkp/Index. Facettes valides : **aucun sous-processus** à l'affichage.
- **`errors`** : toujours des lignes `[ERREUR] <nick>: …` (la cause, sans chemin) — erreur d'un nick (facette d'erreur : sa ligne « *** nick » + « ⚠ cause »), **et** erreurs de
  périmètre : fichier de conf illisible (`[ERREUR] fichier de conf illisible (détail : journal du serveur)`), droits illisibles. L'UI les affiche, et distingue « liste indisponible »
  (erreur du serveur) de « aucun serveur déclaré ».
- **Heure et état vivant, au service** (jamais dans la facette) : « depuis » et la marque de retard (`***` devant `nom`) par `report_age_mark` de borgHelper sur la date brute de
  la dernière archive et le `MAX_AGE_BKP` du nick (`raw` de `Report --summary`) — justes à chaque affichage, sans recalcul ; dépôt **local** : « ⚠ dépôt absent » (et `nom`
  « *** nick ») et **place libre** (`statvfs`, comme `df`) vivants, sauf quota (`min(df, quota − taille)`), dépôt distant et dépôt à chemin inconnu (marqueur `{…}` : texte et marque de la
  facette gardés tels quels, préfixe exact de la marque compris) ; Bkp du nick en cours : mention « ⏳ Bkp en cours depuis … » par la fonction de Report. Le Bkp d'un **voisin** du même dépôt n'est pas porté
  par cette liste (badge de `/access`) : la ligne est rangée sans sa mention. Les sondes du dépôt local sont **bornées** : une sonde de montage par dossier parent des dépôts (mémorisée 5 s),
  au plus 3 sondes figées attendues par requête (sondes du dépôt lui-même comprises : dépôt monté par dépôt) — un montage figé ne bloque jamais la LISTE (« présent, place inconnue »).
- **Droits** : seuls les nicks que l'appelant peut **lire** sont servis ou nommés (`nick=` d'un autre : ignoré, jamais un 403 ; `nick=` vide : aucun nick) ; un accès **direct par périmètre de
  chemins** (`GROUPS_PATHS`) vaut lecture du nick, comme pour `/report` et `/storage` (la ligne résume le nick entier) ; la facette d'un nick ne porte aucun chemin de fichier ni adresse de dépôt
  (liste blanche de champs ; chemins, URL et préfixes du nick des messages d'erreur expurgés) ni clé d'API ni passphrase (l'empreinte du rc ne garde que la présence des clés `*PASS*`, `*KEY*`,
  `*SECRET*`, `*TOKEN*`, `*DSN*`) ; la passphrase d'une requête (`X-Borg-Passphrase`) n'y entre jamais : un nick dont la passphrase n'est fournie que par requête n'a, dans cette liste, que la ligne
  calculée SANS passphrase (la liste d'avant n'en envoyait aucune non plus : sa ligne « ⚠ … passphrase absente » est une facette d'erreur espacée à 1 h) — jamais de facette partagée dérivée d'un
  secret de requête ; sa page et ses routes gardent leur comportement. Sans clé d'API : 401, sans aucun nom de nick.
- **Noms de nick** : tous les noms de section que `/access` expose sont servis (y compris ceux d'avant la règle de nom 1.0.175 : espace, accent, « @ »), sauf `ALL`, `DEFAULT` et « Totaux »
  EXACTS (le CLI ne réserve que ces écritures : `all`, `All`, `default` sont des nicks ; « Totaux » n'est jamais traité comme une ligne de nick) ; un nom qui casserait `-n a,b,c` (« : », tiret initial,
  caractère de contrôle ; depuis 1.38.0 aussi virgule et espace de bord, `[a,b]`, `[ web ]`, dans les deux modes — la liste des sections est lue section par section,
  jamais éclatée ni rognée) n'est jamais lancé : sa carte porte une ligne d'erreur dite (« nom de section du rc inutilisable … »). `/storage` garde sa règle stricte.
- **Recalcul** : délai propre à chaque lancement — **300 s**, indépendant de `BORGHELPERWWW_TIMEOUT` (jamais infini), temps total d'un lot borné à 600 s, bail renouvelé avant chaque lancement. Un lot de plus d'un
  nick dont la sortie est inexploitable (rc invalide d'un nick) est **relancé par dichotomie** : les nicks sains sont rangés, seul le fautif reçoit une facette d'erreur (sa ligne, son `[ERREUR]`), refaite après
  5 min. Un **délai** ne bissecte pas : chaque nick local du lot est sondé, les nicks au dépôt figé sont écartés SANS sous-processus, les autres relancés une fois ; un nick dont le dernier essai a échoué
  au lancement est ensuite relancé SEUL, après une sonde de son dépôt : figé, il n'est PAS lancé (aucun sous-processus, sa ligne reste servie « ⏳ », nouvel essai dans 5 min). Un montage figé coûte donc
  au plus UN délai de 300 s au fil de recalcul, une fois, jamais un lancement bloqué toutes les 10 minutes (les autres recalculs attendent derrière lui, jamais 20 minutes). Un nick déjà remis en file
  pendant son propre calcul (relecture de la page, watcher) n'est pas relancé. Une cause **passagère** (processus tué : code négatif, délai, sortie illisible) ne remplace jamais une bonne ligne par une
  facette d'erreur : l'ancienne reste servie « ⏳ » et le nick est refait plus tard, seul ; sans ligne antérieure, ou pour une cause déterministe (`[ERREUR]` de ce nick, 4xx), la facette d'erreur est dite.
  Une panne durable qui ne tue pas le processus (sortie illisible de code ≥ 0 sans `[ERREUR]` de ce nick, p. ex. une trace Python après une mise à jour) est dite au **3e échec consécutif** ; un signal (code < 0)
  ou un délai (504) reste passager quel qu'en soit le nombre ; le compteur repart de zéro au premier succès.
- **Plusieurs workers** : `pagecache.db` est partagée ; un **bail par nick** (`computing_until`, avec son détenteur `pid:début`) évite le recalcul en double ; le bail d'un processus mort (serveur redémarré
  pendant un lot), d'un PID repris par un autre processus ou d'une horloge reculée est libre aussitôt. Une écriture de facette ne lève jamais le bail d'un autre. La base est un **pur cache** : illisible,
  elle est revalidée toutes les 60 s (jamais figée à faux pour la vie du processus), supprimée à chaud elle est recréée ; ses lignes de nicks retirés du rc sont purgées en fond. Mode dossier : noms `préfixe:nick`, un lot par rc.
- `/access` garde aussi en mémoire ses parties coûteuses (état de construction, dernier Index, dernier Bkp, bases en clair…) sous l'empreinte du nick et du rc (plus `cache.db`, le fantôme de
  reconstruction, `index-last.json` et `prune-last.json`) : un nick modifié ou son rc édité ne relit que lui ; l'état du Bkp reste vivant ; une lecture en erreur (base illisible, passphrase absente) n'est jamais gardée ;
  ajouter ou retirer une passphrase dans le rc met le badge 🔓 à jour.
- `/storage` (vue d'un ensemble de nicks lisibles) est gardée **en mémoire seulement** (jamais dans `pagecache.db` : étiquettes de montage, `df` vivants) **5 min** ; une vue plus vieille est recalculée à
  la requête suivante, comme avant la 104d ; le watcher ne la refait en fond que si l'empreinte de ses nicks change, pour les 50 ensembles au plus demandés dans les 10 dernières minutes ; une vue en erreur n'est jamais gardée.
- **Retard (alerte du watcher)** : `MAX_AGE_BKP` ≤ 0, `-inf` ou `nan` : **pas d'alerte de retard de borgHelperWWW** (push ni Sentry) — lu comme « désactivé » ; Report, lui, marque ≤ 0 et `-inf` toujours
  en retard (`***` : règle de borgHelper, inchangée) ; `inf` : jamais en retard (ni Report ni le watcher) ; valeur illisible : 25 h comme avant.
- **Index en cours** : `live.index_running` (index-running.lock tenu par un vivant) est exposé ; un nick dont l'Index tourne est traité comme un nick à Bkp vivant (jamais relancé, carte « ⏳ Index en cours : ligne mise à jour à sa fin »).

### Authentification et passphrase

- **`X-API-Key`** (header, requis sur tous les endpoints) — protège l'accès à l'API elle-même. Sans
  cette clé, n'importe qui pourrait déclencher `Prune`/`DelBkp`/`Restore` sur les dépôts configurés.
- **`X-Borg-Passphrase`** (header, optionnel) — complète ou supplante `BORG_PASSPHRASE` du
  `.borghelperrc` pour cet appel uniquement (équivalent HTTP de `-P` / `BORGHELPERC_RUNTIME_PASSPHRASE`) ; passée telle quelle,
  `%` compris (borgHelper ≥ 1.0.194).
  Permet de garder le `.borghelperrc` de l'API **sans passphrase en clair** : chaque appelant fournit
  la sienne à la demande.
- **`Login`** est un cas à part : il **écrit** la passphrase fournie (`repo_passphrase`) en clair dans
  `BORGHELPERWWW_CFGFILE` (c'est son rôle : déclarer un nouveau dépôt). À réserver au provisioning.

### Endpoints

Un endpoint par commande CLI, sauf `BorgCleanup` (suppression en ligne de commande seulement) et `BkpReconcile` (lancée par le
watcher lui-même, fin d'un Bkp tué) (voir [Commandes](#commandes) ci-dessus pour le détail de chaque
comportement) — `GET` pour les commandes en lecture, `POST`/`DELETE` pour celles qui modifient un état.
Toutes les routes du tableau ci-dessous sont montées sous `api_prefix` (`/api` par défaut — voir
[Configuration](#configuration)) : `GET /lstbkp` du tableau signifie concrètement
`GET /api/lstbkp` avec le préfixe par défaut.

Exception : `GET /version` n'exécute aucune commande, n'est **jamais préfixé** (comme `/`, `/healthz`,
`/docs`, `/openapi.json` — voir [Préfixe des routes API](#configuration)), et renvoie les versions de
`borgHelperWWW` (`WWW_VERSION`, constante interne), de `borgHelper` (`Version`, importée) et de
`borgHelperWWW_ui.html` (`UI_VERSION`, extraite par regex du commentaire `<!-- UI_VERSION: X.Y.Z -->`
en tête du fichier HTML), ainsi que les postures de sécurité `allow_destructive`/`allow_downloads` et
le préfixe effectif `api_prefix` — tout **chargé une fois au démarrage du processus**. Comme `/`,
volontairement **non protégé** par `X-API-Key` (aucune donnée sensible) — affiché dans le pied de page
de l'interface web (versions), et via trois badges dans l'en-tête (visibles même avant connexion) :
**🔒 Destructions désactivées** quand `allow_destructive` est à `false` (le défaut) ;
**🚫 Téléchargements désactivés** quand `allow_downloads` est à `false` (non défaut — signale un
réglage explicitement restrictif) ; **⚠️ Tout autorisé** quand `allow_destructive` **et**
`allow_downloads` sont tous les deux à `true` (aucune restriction — rappel qu'aucune protection n'est
active sur cette instance). Affichage initial, **global** (avant connexion) ; une fois connecté et si
l'autorisation par groupes est active, ces trois badges sont affinés d'après les droits personnels de
l'utilisateur — voir [Autorisation par groupes](#autorisation-par-groupes-reverse-proxy-oidcauth_request).

Quand une action est interdite côté serveur, le bouton correspondant **n'apparaît tout simplement
pas** dans l'interface web (plutôt qu'un bouton visible qui échouerait en `403`) :
`allow_destructive=false` retire **⚡ Purger les vieux backups (Prune)** et **⚡ Supprimer une archive
(DelBkp)** de la liste d'actions de la page Détail, le bouton **⚡ Lancer Prune** et les boutons
**🗑 Supprimer** par archive de la vue Historique complet ; `allow_downloads=false` retire le bouton
**⬇ Télécharger** des résultats de recherche de l'explorateur et masque le bouton de confirmation de la
fenêtre de téléchargement (remplacé par un message explicite — la fenêtre reste accessible en clic sur
un fichier/clic droit sur un dossier, mais aucun téléchargement n'y est possible).

`GET /healthz` : liveness check pour orchestrateurs/superviseurs (Kubernetes, Docker, systemd,
load-balancer…) — répond `{"status":"ok"}` (HTTP 200) dès que le processus tourne, sans toucher à
`borg`/aux bases SQLite ni exécuter `borgHelper`. Non protégé par `X-API-Key`. Vérifie uniquement que le
processus **répond** (liveness), pas que les dépôts/DB sont accessibles (pas de readiness check) — pour
ça, `GET /cacheinfo` ou `GET /lstbkp` (protégés, nécessitent la clé API).

#### Cache de réponses

Les endpoints marqués **✓** dans la colonne Cache ci-dessous ne lisent (ou n'écrivent, pour `DiffBkp`
lors de son tout premier appel sur une paire non indexée) que `cache.db`/`diff.db` — jamais l'état live
du dépôt
indépendamment de ces fichiers. `borgHelperWWW` retient leur dernière réponse en mémoire, avec une
empreinte = date de modification de tous les `cache.db`/`diff.db`/`history.db` concernés (tous les nicks connus si
le nick demandé est vide ou `ALL`). Un appel identique est servi depuis le cache **sans relancer
`borgHelper`** tant que cette empreinte n'a pas changé ; dès qu'un `Bkp`/`Index`/`Prune`/`DelBkp`/… a
modifié ces fichiers, l'empreinte change et l'appel suivant recalcule (et remet en cache) une réponse
fraîche. Cache en mémoire du processus (perdu au redémarrage), sans limite de durée mais borné à 500
entrées (purge totale au-delà, garde-fou anti-croissance illimitée). `GET /report` n'est concerné qu'en
mode `offline=true` (le mode en ligne interroge le dépôt en direct via `borg info`, non couvert par
cette empreinte). Depuis borgHelperWWW 1.28.8, seules les réponses en code 0 ou 1 (alerte tirée des bases : diff.db
absent, sauvegarde trop ancienne) sont mises en cache : un code >= 2 (« ⚠ dépôt absent », coupure ssh…) dépend d'un état
extérieur aux bases et serait resservi après remontage — il est recalculé à chaque appel. Depuis 1.29.0 : une réponse
dont le stderr porte `[ERREUR]` (arrêt d'un nick d'un lecteur multi-nicks — code 1 depuis 1.0.178 : base occupée, corrompue,
illisible ; index vide en texte) ou qui porte « SQLite error » n'est jamais mise en cache, ni ici ni dans le cache par
périmètre ; `GET /report?offline=true` et `GET /diffbkp` (qui lit le dépôt en direct) ajoutent à l'empreinte la présence
de chaque dépôt local (disque démonté -> recalcul ; remonté -> la réponse d'avant resservie) et ne sont servis du cache
que 5 min (« depuis », alerte de sauvegarde trop ancienne, place libre, nouvelle archive). borgHelperWWW 1.31.3 : celle de
`/report?offline=true` porte aussi les marqueurs de Bkp de `CACHE_DIR` (porteur vivant ou mort ; 1.31.12 : et leurs traces
`.sans-suivi`, Bkp en cours sans ligne `bkp_status`) et les détenteurs du `lock.roster` de chaque dépôt local (vivants ou
non ; un zombie compte mort ; 1.31.13 : avec l'heure de démarrage de chaque vivant — un détenteur tué dont le PID est repris par
un autre processus change l'empreinte, la réponse est recalculée) — « ⏳ Bkp en cours / en attente / interrompu » suit le Bkp
au premier appel ; lecture du roster bornée à 1 s (montage figé : dernier état lu, réponse en cache gardée ; le premier appel
sur un montage figé attend jusqu'à 1 s pour la présence et 1 s pour le roster, par nick). Limite : pour un nick voisin d'un
dépôt distant (aucun `lock.roster` lisible), le passage « en attente » -> « en cours » du Bkp voisin peut retarder de 5 min.

**Requêtes simultanées et `-wal` (borgHelperWWW 1.36.3)** : trois requêtes identiques (même commande, nick, arguments et passphrase) qui
arrivent ensemble sur un cache périmé ne lancent plus trois `borgHelper` : la première calcule, les autres attendent son résultat et
reçoivent la même réponse (aucun lancement de plus), même si les bases ont changé pendant le calcul (Index ou Bkp en cours : la réponse
n'est alors pas mise en cache). L'attente est bornée par le délai des commandes plus 60 s (× le nombre de rc en mode dossier) ; expirée :
504, comme la première, sans relance. Si la première dépasse le délai des commandes (504), les suivantes reçoivent le même 504 (relancer sur
le même montage figé doublerait leur attente) ; pour tout autre échec (code >= 2, exception, `[ERREUR]`…), chaque suivante relance son propre
`borgHelper` : un échec n'est jamais partagé ni mis en cache. Routes mises en cache seulement : un appelant à périmètre restreint
(`GROUPS_PATHS`) et `GET /report` en ligne gardent un lancement par requête. Le regroupement vit dans le processus
serveur, comme le cache : avec `--workers N` chaque worker a le sien (la version autonome `dist/` n'a qu'un processus). Dans l'empreinte,
un journal `-wal` de taille 0 (laissé par un lecteur SQLite en lecture seule, un processus tué ou un outil externe) compte pour absent : il
ne périme plus le cache du nick ; un `-wal` non vide (Index, Bkp) l'invalide toujours.

**Lancement de `borgHelper` (borgHelperWWW 1.36.0)** : une commande que ce cache ne sert pas (premier passage dans un répertoire de
l'explorateur, base modifiée depuis) lance un `borgHelper`. Ce script de 2,8 Mo n'a jamais de `.pyc` quand il est lancé tel quel : il
était recompilé à chaque lancement (~0,6-0,8 s). Le serveur lance donc `python3 <lanceur> <borgHelper> <arguments>` : le lanceur
(`borgHelper-launch.py`, un petit fichier que le serveur écrit lui-même) charge `borgHelper` par son chemin comme programme principal
(mêmes `sys.argv`, `__name__`, `__file__`, code de sortie, sorties) avec son bytecode dans `BORGHELPERWWW_PYCACHE_DIR` (défaut :
`<dossier de cache>/<préfixe>-pycache`, créé en 700, **jamais** à côté de `borgHelper`). Dossier inutilisable (non inscriptible,
autre propriétaire, **déjà existant et accessible au groupe ou aux autres** — jamais resserré, il pourrait être partagé —, chemin relatif,
parent absent, **parent inscriptible par le groupe ou les autres sans bit sticky, ou à un autre compte que root et le serveur** — un compte
qui y écrit substituerait le lanceur) : `borgHelper` est lancé normalement, sans cache, avec une ligne `[WARN]` une fois — jamais une erreur. **CACHE_DIR
inscriptible par le groupe (775, umask 002) = cache `.pyc` désactivé** : le `[WARN]` nomme le parent fautif avec son mode et son compte et donne le remède
(`chmod g-w,o-w <parent>`, ou un autre dossier avec `--pycache-dir`) ; la règle reste stricte (même quand le groupe ne compte qu'un membre). Les parents
sont recontrôlés à chaque lancement ; au premier passage du serveur, les anciens sous-dossiers `pyc/<…>` des versions précédentes de `borgHelper` sont supprimés. Dans
`ps`, l'enfant se présente comme `python3 …/borgHelper-launch.py /chemin/borgHelper -C … -c <commande>`. La commande `Restore`
affichée à l'utilisateur reste la vraie CLI (`python3 /chemin/borgHelper …`).

⚠️ **Périmètre de chemin actif ⇒ jamais servi depuis `_RESPONSE_CACHE`** (Story 1.3, étendu Story
1.4) : pour `/search`, `/filehist`, `/lstbkpfls`, `/diffbkp`, `/treehist`, `/treefind`, `/duidx`,
`/idxtop`, `/difftop`, dès qu'**au moins un** nick de la requête porte un périmètre restreint
(`GROUPS_PATHS`), l'appel contourne entièrement `_RESPONSE_CACHE` — ni lu, ni écrit — et relance
`borgHelper` **sauf** hit du cache dédié décrit ci-dessous. Seul le cas entièrement non restreint
(autorisation par groupes désactivée, ou appelant sans aucun périmètre sur tous les nicks demandés)
continue d'utiliser `_RESPONSE_CACHE`, exactement comme avant ces stories.

**Cache SQLite dédié aux réponses filtrées par périmètre (Story 1.5)** : un second fichier SQLite,
distinct de `cache.db`/`diff.db` (réglage `BORGHELPERWWW_SCOPE_CACHE_DB`/`--scope-cache-db`, défaut
co-localisé avec eux — voir [Configuration](#configuration)), stocke le résultat **déjà filtré**
pour chaque `(nick, commande, paramètres, périmètre)` — une ligne **par nick réel**, même pour une
requête multi-nick (`Search`/`FileHist`/`TreeHist`/`TreeFind`) : deux nicks scopés différemment dans
la même requête ne partagent jamais une ligne. Empreinte d'invalidation capturée **avant** la
résolution du périmètre (mtimes `cache.db`/`diff.db`/`history.db` du nick **et** mtime de `.borghelperrc` lui-même
— un `GROUPS_PATHS` resserré/relâché invalide donc le cache sans attendre une nouvelle sauvegarde) ;
un appel identique est servi sans relancer `borgHelper` tant que cette empreinte n'a pas changé. Pour
les quatre routes multi-nick, un hit **partiel** (certains nicks en cache, d'autres non) relance
l'appel combiné existant pour **tous** les nicks demandés (comportement Story 1.3/1.4 inchangé) puis
rafraîchit chaque fragment ; seul un hit **complet** (tous les nicks) évite l'appel `borgHelper`.
Même garde-fou anti-croissance que `_RESPONSE_CACHE` (purge totale au-delà de 500 lignes, pas de LRU).
Fichier auto-créé au premier démarrage (`db_meta`/`schema_version`, même convention que
`cache.db`/`diff.db` — échec bruyant si la DB est corrompue ou d'un schéma plus récent que celui
attendu).

Ce cache dépend d'un correctif appliqué à `borgHelper` lui-même (Story 1.5) : `_check_set_meta()`
n'écrit désormais `db_meta` (`schema_version`/`borghelper_version`) que si la valeur stockée diffère
réellement (`borghelper_version` : seulement par une version plus récente, 1.0.222 ; tant qu'une version d'avant cette règle ouvre aussi la base, elle réécrit encore la sienne), et `ensure_diff_db()` ne recrée la vue `archive_snapshot_v` que si elle n'existe pas déjà
— sans ces deux correctifs, `cache.db`/`diff.db` voyaient leur date de modification avancer à **chaque**
appel, même en lecture pure sans le moindre changement de données (chaque appel `borgHelper` étant un
sous-processus séparé, la fermeture de connexion SQLite déclenche un checkpoint WAL qui touche le
fichier), ce qui aurait invalidé le cache par périmètre à chaque requête et l'aurait rendu quasiment
inopérant en pratique. Comportement CLI/format de sortie de `borgHelper` inchangés par ces deux
correctifs — seule la date de modification des fichiers `.db` en bénéficie (moins d'écritures inutiles
sur disque, en plus de rendre ce cache par périmètre effectif).

**Chiffrement au repos (Story 4).** Sur un nick dont le `diff.db` est chiffré, chaque ligne du cache par
périmètre ci-dessus est chiffrée avec la DEK de ce nick (jamais celle d'un autre nick d'une requête
multi-nick) — `scopecache.db` elle-même reste un fichier non chiffré, seule la colonne du résultat
filtré l'est. Passphrase de ce nick absente/incorrecte : ni lecture ni écriture pour ses lignes (dégrade
en cache miss silencieux, jamais une erreur visible). `_RESPONSE_CACHE` inclut désormais un condensé
salé de la passphrase de la requête dans sa clé quand une passphrase est fournie (deux passphrases
différentes pour le même appel ne partagent jamais une entrée) ; sans passphrase, comportement inchangé.
Un résultat d'erreur de clé/mode de base n'est jamais mis en cache : rejoué à chaque appel plutôt que
servi comme une réponse obsolète. 1.31.14 : toute réponse qui contient « borg create encore actif » (Report, Report -o,
voisin, Status) non plus — un create orphelin qui meurt avant d'avoir pris le verrou du dépôt ne change pas l'empreinte
(`lock.roster` inchangé) : « encore actif », code 1, était resservi jusqu'à 5 min. 1.31.16 (borgHelper 1.0.201) : réponse
d'un lecteur qui porte « mesures d'avant 1.0.139 pas encore migrées » (base occupée, rendue sans ces mesures) non plus —
elle serait resservie sans nouvel essai de migration.

| Méthode | Route | Commande CLI | Cache |
|---------|-------|--------------|:---:|
| GET | `/version` | *(aucune — spécifique à borgHelperWWW)* | |
| GET | `/healthz` | *(aucune — liveness, spécifique à borgHelperWWW)* | |
| GET | `/access` | *(aucune — spécifique à borgHelperWWW)* | |
| GET | `/stats` | Stats | |
| POST | `/login` | Login *(1.30.0 : dépôt distant au sens de borg — `ssh://…`, `user@hôte:…`, ni `::`, ni `%` ; `servername`/`nickname` : lettres, chiffres, `.`, `_`, `-`, ni ALL ni DEFAULT ; `keyfile`, `mountpoint` refusés — 400 ; CLI pour le reste)* | |
| GET | `/lstbkp` | LstBkp | ✓ |
| GET | `/lstbkpfls` | LstBkpFls | ✓ |
| GET | `/report` | Report | ✓ *(offline uniquement)* |
| GET | `/diffbkp` | DiffBkp | ✓ |
| GET | `/restore/perms` | Restore -L | |
| POST | `/restore` | Restore | |
| DELETE | `/delbkp` | DelBkp ⚡ | |
| POST | `/init` | Init | |
| POST | `/bkp` | Bkp *(asynchrone — voir ci-dessous)* | |
| GET | `/bkp/probe` | *(aucune — sonde ssh du client d'un Bkp tiré, 1.35.0 — voir ci-dessous)* | |
| GET | `/key` | Key | |
| POST | `/prune` | Prune ⚡ | |
| POST | `/index` | Index *(asynchrone depuis 1.28.0 — voir ci-dessous)* | |
| GET | `/search` | Search | ✓ |
| GET | `/filehist` | FileHist | ✓ |
| GET | `/treehist` | TreeHist (`changes=true` → `-X`, changements entre `archive_from` exclue et `archive_to`, borgHelperWWW ≥ 1.27.0) | ✓ |
| GET | `/treefind` | TreeFind | ✓ |
| GET | `/duidx` | DuIdx | ✓ |
| GET | `/cacheinfo` | CacheInfo + (≥ 1.27.3) lignes du cache par périmètre `scopecache.db` par serveur, plus ancienne ligne, taille du fichier | ✓ |
| POST | `/cacheclean` | CacheClean + (≥ 1.27.3) purge des lignes de ces serveurs dans `scopecache.db` | |
| GET | `/idxtop` | IdxTop | ✓ |
| GET | `/difftop` | DiffTop | ✓ |
| GET | `/repohistory` | RepoHistory | ✓ |
| GET | `/archivehistory` | ArchiveHistory | ✓ |
| GET | `/storage` | Storage -j *(1.33.0 : sans `nick` — nicks que l'appelant peut lire seulement ; voir [`Storage`](#storage) ; 1.37.0 : vue gardée en facette)* | |
| GET | `/repo` | Depot -n ALL -N <nicks lisibles> -j *(1.43.0 : `id` = `repo_key`, `page`, `tri`, `ordre`, `nick`, `sans_nick` ; un lancement par rc ; archives des nicks que l'appelant lit seulement, « sans nick » et totaux selon ses droits ; voir [`Depot`](#depot))* | |
| GET | `/frontpage` | *(aucune commande lancée : facettes `Report -o -j --summary` gardées par nick, voir [Page de garde : `/frontpage`](#page-de-garde--frontpage))* | |
| POST | `/idxpurge` | IdxPurge ⚡ | |
| POST | `/push/subscribe` | *(aucune — spécifique à borgHelperWWW, voir [Notifications push](#notifications-push))* | |
| PATCH | `/push/subscribe` | *(idem)* | |
| DELETE | `/push/subscribe` | *(idem)* | |
| GET | `/push/subscriptions` | *(idem)* | |

`DelBkp` et `Prune` (destruction de sauvegardes) reçoivent `403 Forbidden` tant que
`BORGHELPERWWW_ALLOW_DESTRUCTIVE` n'est pas activé (interdit par défaut — voir
[Configuration](#configuration)) ; `IdxPurge`, bien que marqué ⚡ (irréversible sur l'index local, pas
sur les sauvegardes elles-mêmes), n'est **pas** concerné par ce réglage.

Réponse (`CommandResult`) commune à tous les endpoints ci-dessus :

```json
{"exitcode": 0, "stdout": "...", "stderr": "..."}
```

`exitcode != 0` ⇒ HTTP 400 (le détail reste dans le corps JSON — voir [Codes retour](#codes-retour)), sauf le code 4
(opération refusée sur un dépôt externe) ⇒ **HTTP 403** (borgHelperWWW ≥ 1.28.0).

**Dépôts externes** (borgHelperWWW ≥ 1.28.0) : les routes d'action vérifient `EXTERNAL_OPS` **avant** tout borg ou
sous-processus, avec la fonction de borgHelper (`op_allowed`), et répondent `403` « dépôt externe — opération non
permise » : `POST /bkp`, `POST /init`, `POST /login` (jamais permis) ; `POST /restore`, `GET /download/file`,
`GET /download/tar` (si `restore` manque) ; `POST /prune` et `DELETE /delbkp` (si `prune`/`delete` manquent). Actif
même sans autorisation par groupes ; les groupes s'appliquent en plus. Clé API vérifiée d'abord (401, jamais un 403
qui révélerait un nick). `nick=ALL` : laissé à la CLI, qui écarte les nicks refusés comme `-n ALL` ; une liste
explicite contenant un nick refusé ⇒ 403 (comme le code 4 de la CLI).

**⚠️ `POST /index` est asynchrone** (rupture de compatibilité, depuis 1.28.0) : comme `POST /bkp`, elle détache
`borgHelper -c Index` et répond dès le lancement (`exitcode: 0` = lancé, `stdout` = message de lancement, jamais la
sortie de l'Index ; `ALL` et les listes de nicks acceptés, nick inconnu ⇒ 404). Le résultat d'un Index lancé ainsi
n'est pas remonté dans la réponse. Un Index se met en pause sans limite pendant un Bkp/Restore/Prune (borgHelper
1.0.141) : la requête synchrone restait bloquée jusqu'au délai d'expiration. L'avancement se lit dans `GET /access`
(`build`), et depuis 1.28.2 (borgHelper ≥ 1.0.149) le résultat aussi (`index_last`, `via: "http"`) : échec, refus ou
« Index déjà en cours — rien lancé ».

**⚠️ `POST /bkp` est asynchrone** (rupture de compatibilité, depuis 1.16.0) : contrairement à toutes
les autres routes ci-dessus, elle ne lance jamais `borgHelper -c Bkp` en l'attendant. Elle détache le
sous-processus (`start_new_session=True` — survit à un redémarrage de `borgHelperWWW` pendant la
sauvegarde) et répond dès son lancement confirmé, pas à la fin de la sauvegarde. `exitcode: 0` signifie
donc **« lancement réussi »**, jamais « sauvegarde réussie » — `stdout` contient un message
informatif (`"Sauvegarde démarrée pour <nick> (pid <pid>) — ..."`), jamais la sortie de `borgHelper`
lui-même. Le résultat réel (succès/échec) est capté par une table dédiée `bkp_status` (`history.db` depuis borgHelper 1.0.139,
exclusive à `Bkp`) et réclamé périodiquement par une tâche de fond (« watcher », un par worker
uvicorn) — début **et** fin de sauvegarde — qui envoie une notification push réelle à chaque
abonnement concerné (voir [Envoi réel](#envoi-réel-story-2b) sous [Notifications
push](#notifications-push)). Intervalle d'interrogation et délai avant qu'une sauvegarde dont le processus a disparu
(ou n'est pas prouvé vivant) soit traitée comme un échec : `BORGHELPERWWW_BKP_WATCHER_INTERVAL` (déf. 30s) et
`BORGHELPERWWW_BKP_STATUS_TIMEOUT` (déf. 21600s = 6h), ou par nick la clé rc `BKP_STATUS_TIMEOUT` (1.28.4, prioritaire)
— voir [Configuration](#configuration).

**`POST /bkp?prune=true` (1.42.0, story 125c, borgHelper ≥ 1.0.230 ; case « puis Prune » de ▶ Backup)** : lance la chaîne `borgHelper -c Bkp,Prune`
(Prune seulement si le Bkp sort en 0 ; `AFTER_BKP` du nick ignorée ; `BORGHELPER_VIA=http` : `prune-last.json` dit `via=http`) au lieu du Bkp seul
(`--sans-suite`). Aucune autre commande d'`AFTER_BKP` n'est jamais lancée depuis WWW. Le serveur pré-valide TOUT ce que borgHelper refuserait de la chaîne
avant de lancer le Bkp (jamais un Bkp perdu en silence) : niveau admin (groupes actifs ; `/bkp` demande le niveau écriture), `ALLOW_DESTRUCTIVE`, `EXTERNAL_OPS`
(contrôle défensif : `POST /bkp` refuse déjà tout nick externe en `403`, `prune` ou non, avant d'arriver là), version du programme lancé ≥ 1.0.230, `KEEP_*` et `GLOB_ARCH` du rc. Au moindre refus : Bkp seul (`--sans-suite`), la raison dans
`suite`. Réponse (champ ajouté, présent même sans `prune`) : `{"exitcode","stdout","stderr","suite"}` avec `suite` = `"Bkp puis Prune"`, `"Bkp seul"` (`prune` absent ou
faux) ou `"Bkp seul : <raison>"` (« Prune réservé aux admins », « opérations destructives désactivées (ALLOW_DESTRUCTIVE) », « Prune non permis sur ce dépôt externe
(EXTERNAL_OPS) », texte de `KEEP_*`/`GLOB_ARCH`, « borgHelper < 1.0.230 … »). `prune` absent ou faux : argv, codes et `stdout` d'avant. Mode dossier : `/bkp` vise un seul nick, donc un seul rc ; le regroupement par rc se fait avec la nature `bkp`
(jamais `bkp,prune`, de nature `read`), le `-c` réel est `bkp,prune`. Le Prune de la chaîne n'est pas borné par `BORGHELPERWWW_TIMEOUT` (comme le Bkp détaché ; `POST /prune`, synchrone, l'est) ;
un Bkp en code 1 ou 2 (client absent, échec) : Prune non lancé (pas de `--continuer`). Interface : ▶ Backup ouvre une boîte de dialogue avec la case « puis Prune » — toujours
proposée aux ayants droit, cochée par défaut seulement si `after_bkp` du nick contient `prune`, grisée avec la raison en infobulle si Prune est impossible (le serveur refait le
contrôle) ; le message de lancement reprend `suite` ; badge « ⏳ Prune à suivre » pendant le Bkp, puis « ⏳ Prune en cours ». L'action « Lancer un backup » de la page du serveur
a le même paramètre `prune`.

`GET /access` : protégée par `X-API-Key` (contrairement à `/version`), mais **jamais** par
l'autorisation par groupes elle-même — son seul but est de la refléter. Renvoie, pour **chaque**
nick connu, le niveau d'accès effectif de l'appelant (`level`) **et** ses deux périmètres de chemin
résolus séparément depuis `spec-groups-paths-restore` (`read_scope`/`restore_scope` — `null` =
illimité, sinon liste de préfixes canonicalisés ; voir
[Autorisation par groupes](#autorisation-par-groupes-reverse-proxy-oidcauth_request)) :

```json
{"groups_auth_enabled": true, "nicks": {
  "demo-modules": {"level": "admin", "read_scope": null, "restore_scope": null},
  "demo-usrlocal": {"level": "read", "read_scope": ["/var/www/client-x"], "restore_scope": ["/var/www/client-x"]}
}}
```

`groups_auth_enabled: false` (autorisation par groupes désactivée) : `level:"admin"` et
`read_scope:null`/`restore_scope:null` pour chaque nick, sans cas particulier côté client.

Depuis 1.28.0, chaque nick lisible par l'appelant porte aussi (lectures locales comme `Status`, jamais borg) :

- `external` : dépôt externe (`null` si `EXTERNAL` est invalide — les actions sont alors refusées, `ops` vaut `["read"]`) ;
- `ops` : opérations permises parmi `read`, `restore`, `prune`, `delete`, `bkp`, calculées par borgHelper ; `null`
  si la configuration n'a pu être lue (l'UI ne masque alors rien, le serveur refuse toujours) ;
- `build` : état de la base servie comme `Status -j` — `{"state":"complete"}` ou `{"state":"partial","pairs_done",
  "pairs_total","archives_total","stats_done","snapshot","updated_at"}` ;
- `rebuild` : même forme pour le fichier fantôme (`{"state":"partial"}` avant sa première fin de tranche), `null` sans
  reconstruction ;
- `bkp_running` (1.31.5, borgHelper ≥ 1.0.188 : état de `Status`) : `true` si un processus du Bkp du nick vit — marqueur de
  Bkp vivant (avec sa ligne non périmée, délai : clé rc `BKP_STATUS_TIMEOUT`, sinon `BORGHELPERWWW_BKP_STATUS_TIMEOUT`, sinon
  6 h), Bkp en attente de l'Index (marqueur sans ligne encore), borg create orphelin d'un borgHelper tué ; `false` sinon — Bkp
  tué sans rien de vivant (alors `bkp_interrupted`), ligne au-delà du délai (le watcher la traite en échec), Bkp tué suivi
  d'un Bkp réussi ; `null` si l'état est illisible (`history.db`, marqueurs, sonde du dépôt figée sans état déjà lu, erreur)
  — jamais pris pour une fin de Bkp. Avant 1.31.5 : base seule, un Bkp tué restait `true` jusqu'au délai. Une relecture peut
  retirer les marqueurs de Bkp morts de `CACHE_DIR` (comme Status et Report ; impossible sous un autre compte : sans effet).
- `bkp_detail` (1.31.5) : `"en_cours"`, `"en_attente"` (Bkp en attente de l'Index, ligne pas encore écrite),
  `"orphelin"` (borgHelper tué, son borg create écrit encore) quand `bkp_running` est `true`, sinon `null`. borgHelper
  ≥ 1.0.196 : un Bkp qui n'a pu écrire sa ligne `bkp_status` (trace `.sans-suivi`) est `"en_cours"` (avant : `"en_attente"`
  toute sa durée) ; `sans_suivi` n'est pas exposé par `/access` ; `history.db` illisible : état inconnu (`bkp_running`
  `null`), comme pour tout Bkp.
- `bkp_interrupted` (1.31.5) : `{"started_at","verifie"}` comme `Status -j` (ligne ouverte non périmée d'un Bkp dont rien ne
  vit ; aussi à côté d'un `bkp_running` vrai d'un AUTRE run, par exemple un Bkp en attente de l'Index derrière une ligne
  tuée : deux badges ; `verifie` `false` : dépôt distant, borg non vérifiable) ou `null`. UI 1.23.1 : badges « ⏳ Bkp en cours », « ⏳ Bkp en attente de l'Index »,
  « ⏳ Bkp interrompu, borg create encore actif », « ⚠ Bkp interrompu » (au survol : « borgHelper arrêté — fermé au
  prochain Index si son archive existe ») ; un ▶ Backup suivi se termine dès que le Bkp n'est plus en cours. Coût par
  relecture (toutes les 30 s) : base et marqueurs (CACHE_DIR) ; le verrou du dépôt local (`lock.roster`, borg orphelin)
  seulement s'il y a une ligne ouverte ou un marqueur, dans une sonde bornée (1 s ; figée : dernier état lu). borgHelper
  ≥ 1.0.198 : sans marqueur vivant ni orphelin dans le roster, une ligne ouverte non périmée (dépôt local) ajoute un parcours
  de `/proc` (borg create orphelin qui ne tient pas encore le verrou : `orphelin` aussi) — ~10 ms pour 666 processus, mesuré.
- `after_bkp` / `prune_ready` (1.42.0, borgHelper ≥ 1.0.230, story 125c) : `after_bkp` = commandes de `AFTER_BKP` du nick en minuscules (`["prune","index"]`), `[]` si
  absente ou vide, `null` si illisible, invalide ou borgHelper plus ancien (l'UI coche « puis Prune » si la liste contient `prune`) ; `prune_ready` = `null` si le rc et
  la version (module importé ET programme lancé `BORGHELPER_BIN`, sans sous-processus) permettent la chaîne `Bkp,Prune`, sinon toujours une raison (texte de `KEEP_*`/`GLOB_ARCH` manquants, « borgHelper < 1.0.230 : chaîne Bkp,Prune inconnue », « version de borgHelper illisible », « rc illisible : … ») ;
  les droits (niveau, `ALLOW_DESTRUCTIVE`, `EXTERNAL_OPS`) restent à calculer par le client depuis `level`, `ops` et `/version`.
- `prune_last` / `prune_running` (1.41.0, borgHelper ≥ 1.0.232, story 125b) : dernier `Prune` du nick, quel que soit son lanceur (CLI, cron, liste, `-n ALL`,
  chaîne `-c Bkp,Prune`, `AFTER_BKP`, `POST /prune`) — `{"nick","state","started_at","finished_at","code","via","cmd","message","gain","gain_unknown","last_ok"}` ;
  `state` ∈ `running` (processus vivant), `ok` (code 0 ou 1 de borg ; `gain` = avant − après en octets, `null` + `gain_unknown` ∈ `before` (mesure d'avant
  impossible), `after`, `concurrent` (avant < après) sinon), `error` (borg prune ou compact en échec ; `code`, `cmd`, `message` ≤ 500 caractères), `refused`
  (`KEEP_*`/`GLOB_ARCH` absents : code 3 ; dépôt absent : code 2 ; `message` = la raison), `interrupted` (`running` dont le processus n'existe plus : Prune
  tué, Ctrl-C) ; `last_ok` (`finished_at`, `gain`) = dernier succès gardé dans un échec ; `prune_running` vrai si `running` (relu à chaque appel, hors mémo) ;
  `null` sans enregistrement, borgHelper ancien ou fichier illisible. Deux Prune parallèles du même nick : le dernier à écrire gagne. `dryrun=True` (bibliothèque, pas d'option CLI) n'écrit rien. `last_failure` (`state`, `finished_at`, `code`, `message`) : l'échec précédent est reporté par le `running` du Prune suivant et par chaque échec jusqu'au prochain succès — l'UI garde « ⚠ Prune en échec » (avec le dernier succès en infobulle) pendant un Prune en cours ou interrompu. Clé d'alerte du watcher : début du Prune + PID.
  UI : badges « ⏳ Prune en cours », « ⚠ Prune en échec » (date, code, raison en infobulle, jusqu'au prochain succès), « ⚠ Prune interrompu le JJ/MM HH:MM »,
  et « ✂ Prune JJ/MM HH:MM · −1,2 Go » (ou « gain inconnu ») ; push « ❌ Échec de Prune — nick » (type d'abonnement « échecs », une notification par Prune,
  tag `prune-<nick>`). Limites : un Prune refusé avant lancement par une chaîne (`-c Bkp,Prune`, `AFTER_BKP`) n'enregistre rien ; un Prune interrompu n'est alerté
  que par le watcher WWW.
- `index_last` (1.28.2, borgHelper ≥ 1.0.149) : résultat du dernier `Index` de ce nick, quel que soit son lanceur
  (CLI, cron, `POST /index`) — `{"nick","started_at","finished_at","outcome","code","via","message"}` avec `outcome`
  ∈ `ok`, `error`, `refused` (code 3), `busy` (« Index déjà en cours », rien fait), `deadline` (échéance atteinte
  pendant l'attente) et `via` ∈ `cli`, `http` ; heures ISO avec décalage ; `last_failure` (même forme, sans `nick` ni
  `started_at`) sur un `busy`/`deadline` qui suit un échec ; `null` si aucun Index n'a encore écrit de résultat ou si
  le fichier est illisible. L'Index de fin de Bkp n'en écrit pas.
- `bkp_last` (1.28.3, borgHelper ≥ 1.0.152) : dernier Bkp du nick dans `history.db` — `{"run_id","started_at",
  "finished_at","result"}` (`finished_at`/`result` `null` tant qu'il tourne ; heures UTC de SQLite) ; `null` si aucun
  Bkp enregistré ou lecture impossible. L'UI s'en sert pour suivre un ▶ Backup. `result` : `success`, `error` ou (borgHelper
  ≥ 1.0.217) `absent` (Bkp tiré, client injoignable — voir « Bkp tiré : client absent ») ; l'UI ne lit que `run_id` et
  `finished_at` (un absent termine le suivi comme une autre fin).
- `bkp_pull` (1.35.0, borgHelper ≥ 1.0.217) : `true` pour un nick à Bkp tiré (`SSH_REMFO` non vide ; borgHelper ≥ 1.0.218 :
  aussi `BKP_PULL = direct` — `BKP_PULL` refusée : `false`), `false` sinon, `null` si le rc est illisible. L'UI ne sonde (`GET /bkp/probe`) que ces nicks.

`GET /bkp/probe?nick=<nick>` (1.35.0, borgHelper ≥ 1.0.217 — décision de l'utilisateur : bouton ▶ Backup grisé quand le client
est absent) : protégée par `X-API-Key`, niveau écriture (comme `POST /bkp`), refusée (`403`) pour un dépôt externe ; nick
inconnu, `ALL`, liste, `DEFAULT` ou toute section `_…` (jamais un nick, règle du rc) : `404` (« Nick inconnu : … ») ;
groupes actifs, niveau lecture : `403`. Nick non tiré : **aucune sonde**. Nick tiré : `ssh <-A -o VisualHostKey=no -o
StrictHostKeyChecking=accept-new> -o BatchMode=yes -o ConnectTimeout=3 <SER_LOGIN>@<SER_NAME> [-i <SSH_KEY>] true` (même
destination, clé et options que le ssh du Bkp, ni `SendEnv` ni tunnel `-R` ; environnement `PATH`, `LC_ALL` seulement ; session
propre, 8 s au plus, tout le groupe tué au-delà). Résultat gardé **30 s** par nick et par processus (**10 min** pour un `inconnu` sur
255) ; une seule sonde à la fois par nick (les appels simultanés attendent la sienne, 14 s au plus — au-delà : `inconnu` sans
sonde — et lisent son résultat). Réponse :

```json
{"nick": "portable1", "pull": true, "state": "absent", "message": "ssh: connect to host portable1 port 22: Connection refused",
 "code": 255, "checked_at": "2026-11-11T18:00:00+00:00", "cached": false, "age_s": 0.0}
```

- `pull` : `false` (nick non tiré) -> `state`, `message`, `code`, `checked_at`, `age_s` à `null`, `cached` `false` ;
- `state` : `joignable` (ssh sorti avec un code ≠ 255 — une commande forcée qui refuse `true` répond quand même), `absent`
  (255 et lignes de ssh toutes « réseau », mêmes motifs que le Bkp : refus, délai, hôte ou réseau injoignable, nom non résolu,
  coupure avant l'échange de clés), `inconnu` (autre 255 — authentification, clé d'hôte… —, délai derrière un saut `… UNKNOWN port
  65535 timed out` (revue 3, décision de l'utilisateur : bastion lent), sonde sans réponse en 8 s, ssh
  introuvable, `SER_LOGIN`/`SER_NAME` absentes) ;
- `message` : dernière ligne de ssh pour `absent` SEULEMENT (`null` sinon : jamais un chemin de clé ni un hôte interne au
  navigateur) ; `code` : code de sortie de ssh (`null` sans) ;
- `checked_at` : fin de la sonde (UTC, ISO) ; `cached` : résultat gardé d'une sonde précédente ; `age_s` : son âge (s).

L'interface (UI ≥ 1.28.0) sonde à chaque affichage de la liste et à chaque relecture de `/access` (30 s) les nicks tirés dont
l'appelant peut lancer un Bkp, et à l'ouverture d'une page détail : `absent` -> badge gris « 🔌 client absent », ▶ Backup grisé
(info-bulle : dernière ligne de ssh) et, page détail, « Lancer un backup » et Exécuter grisés ; autre état ou erreur : actifs.

Un nick sans droit n'en porte aucun. L'interface web (UI ≥ 1.19.0) s'en sert pour ses badges
(🔗 externe, ⏳ Bkp en cours, 🏗 construction partielle, ♻ reconstruction ; UI ≥ 1.19.2 : ⚠ Index en échec,
jusqu'au prochain Index réussi, avec l'heure et le message en infobulle, et ⏸ Index déjà en cours — rien lancé, pour
un `POST /index` refusé ainsi depuis moins d'une heure), pour masquer les actions interdites sur
un dépôt externe, et la relit toutes les 30 s (liste et page serveur, onglet visible) : à la fin d'un Bkp, la carte du
serveur est rechargée. Un Bkp lancé par ▶ Backup est suivi à part (UI 1.19.1) : même fini avant la première relecture,
sa carte est rechargée une fois. Depuis UI 1.19.3, ce suivi se fait par `run_id` (`bkp_last`) : la carte est rechargée
dès qu'un Bkp différent de celui connu au clic apparaît comme fini, quel que soit le temps que `backup()` a mis à
démarrer (attente de l'Index, `borg list` SSH).

⚠️ **Exception à la règle générale "toujours 200 pour un appel authentifié"** — mais **seulement
pour tout appelant** (depuis 1.20.0, accès direct par périmètre) : `GROUPS_PATHS`
étant relu à chaque appel (voir plus haut), une valeur devenue ambiguë dans `.borghelperrc`
**pendant que le process tourne** fait échouer `/access` en `500` non catché pour le(s) nick(s)
concerné(s), plutôt que de dégrader silencieusement la réponse — c'est la seule route de ce projet
où une erreur de configuration en cours d'exécution est volontairement laissée remonter telle
quelle à l'appelant.

`groups_auth_enabled=false` (autorisation par groupes désactivée) : `"admin"` pour tous les nicks —
reflète l'absence de restriction par groupes, sans forme de réponse différente à gérer côté client.
C'est sur cette route que s'appuient à la fois l'affinage des badges de sécurité de l'interface web
(après connexion) et le filtrage de la liste des serveurs (voir [Autorisation par
groupes](#autorisation-par-groupes-reverse-proxy-oidcauth_request) ci-dessus).

### Notifications push

**Bkp tué (borgHelperWWW 1.31.8, borgHelper 1.0.189)** : dès qu'un Bkp est interrompu (borgHelper arrêté, rien de vivant —
`/access` `bkp_interrupted` ; dépôt local), le watcher lance `borgHelper -c BkpReconcile` (dans un fil, un seul
par nick : jamais un passage bloqué par borg ; une fois par Bkp tué et par processus serveur — chaque worker uvicorn, chaque
redémarrage refait son `borg list` —, jamais après la fin notifiée). Archive de ce run écrite : ligne fermée, fin **succès** au
passage suivant ; aucune archive de ce run (vérifié) : fin **échec** aussitôt et alerte Sentry « Sauvegarde interrompue — <nick>
(borgHelper arrêté, aucune archive de ce Bkp) » — pour chaque Bkp tué ainsi vérifié (plusieurs de suite : chacun) ; la ligne
reste ouverte (`/access` : interrompu jusqu'au délai). Vérification impossible (borg list en échec, opération prioritaire, dépôt
absent), fermeture ou réclamation refusée par la base : nouvel essai 10 min après ; Bkp redevenu vivant : revu au passage
suivant ; fin d'archive illisible : dit au journal, fin au délai. Passphrase absente côté serveur (borgHelper 1.0.199,
borgHelperWWW 1.31.15 — nick dont la passphrase n'est donnée qu'à la requête, `-P`/`X-Borg-Passphrase`, jamais gardée par le
serveur) : une ligne de journal par processus serveur (chaque worker, chaque redémarrage refait son `borg list` : « `[watcher]
nick=<nick> Bkp interrompu <run> : passphrase absente côté serveur — fin au délai BKP_STATUS_TIMEOUT, sans avis d'échec
immédiat (pour le retrouver : passphrase côté serveur — …)` »), ni nouvel essai par ce processus, ni notification d'échec, ni
Sentry ; la fin vient du délai, comme un Bkp non vérifiable — avant : `borg list` refait toutes les 10 min, par worker, une
ligne de journal à chaque essai. Avis d'échec immédiat retrouvé avec une passphrase côté serveur (`BORG_PASSPHRASE` dans le rc,
`POST /login`, ou `BORGHELPERC_RUNTIME_PASSPHRASE` dans l'environnement du serveur — mode `-C` seulement —, hérité par BkpReconcile). `BkpReconcile
-P` à la main : utile seulement si l'archive du run existe (fermée en succès) ; `absent` : échec notifié au délai seulement.
Détection mesurée sur borg 1.2.6 et 1.4.5 ; un autre message de borg retombe sur « nouvel essai 10 min après ». Passphrase
fausse : nouvel essai 10 min après, inchangé. Dépôt distant (Status : « borg non vérifiable » — le watcher
ne lance pas BkpReconcile), état illisible : comme avant, fin au délai `BKP_STATUS_TIMEOUT` (échec + « Sauvegarde bloquée ou
interrompue »). borgHelper 1.0.198 : un Bkp dont le `borg create` vit encore sans tenir le verrou (démarrage, attente du
verrou) est orphelin pour `/access` — le watcher ne lance plus BkpReconcile pendant cette fenêtre ; un `borg create` de root
ou du propriétaire du dépôt dont l'environnement est illisible (Bkp par root/cron, borgHelperWWW sous un compte de service)
est reconnu par son argv : BkpReconcile ne le dit plus `absent` — avant, fin **échec** et alerte Sentry « Sauvegarde
interrompue » à tort, alors que l'archive arrivait ensuite (réglé). Troisième compte (ni root ni propriétaire) : non reconnu,
comme avant.
Mesuré (délai ramené à 90 s, watcher toutes les 5 s) : borgHelper et borg tués -> échec en 2 à 5 s (avant : au délai) ;
archive écrite -> succès à 10 s (avant : échec au délai, jamais corrigé).

**Depuis l'UI (Story 2c, `spec-push-ui-prefs-json`)** : bouton **🔔 Notifications** dans l'en-tête
(affiché une fois connecté, si `GET /version` indique `push_available: true` — `pywebpush`/`py_vapid`
disponibles et Service Worker déployé). La vue permet de s'abonner (le navigateur demande la
permission), de régler **host par host** trois types de notification — **début** de sauvegarde,
**succès**, **échec** (Bkp en erreur, ou bloqué au-delà du délai du nick, `BKP_STATUS_TIMEOUT`, dont le processus a disparu — un Bkp dont le
processus vit encore n'est jamais un échec, voir « Bkp anormalement long » ci-dessous ; 1.31.8 : Bkp tué — voir
ci-dessous) — avec
une ligne « Tous » pour cocher une colonne entière (défaut d'un nouvel abonnement : succès + échec),
de choisir la durée (défaut serveur, 7/30/90/365 jours, ou « à vie »), d'**envoyer un test**, de
modifier ses réglages et de se désabonner (borgHelperWWW ≥ 1.21.0 / UI ≥ 1.12.0). Réglages
propres à chaque navigateur. **Exige HTTPS** (ou `localhost`) : un navigateur refuse les notifications
push sur une page non sécurisée. Service Worker : fichier statique `borgHelperWWW_sw.js` (à côté de
l'UI), servi sur `GET /sw.js` sans `X-API-Key` (un navigateur ne peut pas ajouter d'en-tête à
l'enregistrement de son propre Service Worker) — il ne fait qu'afficher la notification et, au clic
(`borgHelperWWW_sw.js` ≥ 1.3.0), ouvrir la page du serveur concerné (`/serveur/<nick>`) : un onglet
borgHelperWWW déjà ouvert y va sans se recharger (Précédent ramène à la page d'avant) et passe au
premier plan ; sinon un nouvel onglet s'ouvre (connexion d'abord, la clé API étant par onglet). Mêmes
règles qu'un lien partagé : serveur hors droits → liste + message de refus. Notification de test → `/`.

**Stockage des préférences — fichier JSON** (`BORGHELPERWWW_PUSH_PREFS`, défaut
`<prefixe>-push-prefs.json` à côté de `push.db`) : source de vérité unique des réglages de chaque
abonné, indexés par `endpoint`, **éditable à la main** et pris en compte à chaud (lu à chaque envoi) :

```json
{
  "subscriptions": {
    "https://fcm.googleapis.com/fcm/send/...": {
      "expires_at": null,
      "hosts": {
        "srv-db":  {"error": true, "start": false, "success": false},
        "srv-web": {"error": true, "start": true,  "success": true}
      },
      "scope_nicks": ["srv-db", "srv-web"],
      "updated_at": "2026-09-26 18:28:06"
    }
  },
  "version": 2
}
```

`scope_nicks` : hosts autorisés — droits de l'appelant à l'abonnement, réalignés à chaque visite de la page
Notifications (≥ 1.27.4) et nettoyés des serveurs retirés du rc par le watcher — un host
ajouté à la main dans `hosts` hors de cette liste est ignoré ; un host de la liste absent de `hosts`,
ou une valeur non booléenne, ne produit aucune notification. Une entrée à l'ancien format (≤ 1.20,
`notify_start`/`notify_end` globaux) est convertie à la lecture : début = `notify_start`, succès et
échec = `notify_end`, pour chaque host.

`expires_at` : `null` = « à vie », sinon date UTC `AAAA-MM-JJ HH:MM:SS`. Un abonnement expiré est retiré du fichier et
de `push.db` par le watcher, au plus tard une heure après son expiration (1.26.3 ; auparavant seulement ignoré à
l'envoi, jamais nettoyé). Écritures atomiques (fichier
temporaire + renommage, mode `0600`) sous verrou (`<fichier>.lock`, plusieurs workers uvicorn). Une
entrée mal formée est normalisée **fail-closed** (nicks invalides -> aucun, date illisible -> expiré,
jamais « à vie » par accident) ; un fichier **corrompu n'est jamais écrasé** : les routes `/push/*`
répondent `500` explicite et le watcher n'envoie rien (log `[watcher] push: ...`) tant qu'il n'est pas
corrigé. Au premier démarrage en 1.19.0, les préférences des abonnements existants sont migrées
automatiquement depuis `push.db` (une fois). `push.db` ne garde plus que les clés VAPID et les clés de
chiffrement de chaque navigateur (`endpoint`/`p256dh`/`auth`) ; ses anciennes colonnes de préférence
sont conservées mais plus lues.

**Stockage des clés — `push.db`** (Story 2a) : fichier dédié (jamais `scopecache.db` — voir
`BORGHELPERWWW_PUSH_DB` dans [Configuration](#configuration)), clés VAPID (EC P-256) générées **une
seule fois** au premier démarrage, jamais régénérées ensuite. Clé publique VAPID exposée sur
`GET /version` (déjà public, sans clé API) : `{"vapid_public_key": "..."}` — nécessaire côté client
pour `PushManager.subscribe({applicationServerKey})`.

Gestion par `endpoint` (la `PushSubscription` du navigateur, retrouvable via
`pushManager.getSubscription()`) plutôt que par compte : pas de couche d'authentification
supplémentaire au-delà de `X-API-Key`/groupes déjà en place.

⚠️ **`endpoint` agit comme un jeton de capacité** (même principe qu'un lien de désabonnement
classique) : les quatre routes `/push/subscribe*`/`/push/subscriptions` ne sont protégées que par
`X-API-Key` — `_check_group_access` les laisse passer sans consulter le périmètre RBAC de
l'appelant (voir la note sur `_ROUTE_LEVELS` plus haut : ces routes n'ont pas de paramètre `nick`).
Concrètement, tout détenteur d'une clé API valide qui connaît/devine un `endpoint` donné peut lire
(`GET /push/subscriptions`), modifier (`PATCH`) ou supprimer (`DELETE`) l'abonnement correspondant,
quel que soit son propre périmètre par groupes — `scope_nicks` filtre ce que l'abonnement *notifie*,
pas qui peut *gérer* l'abonnement lui-même. C'est un compromis de conception assumé (pas de couche
compte séparée, voir Design Notes du spec), pas un oubli.

```bash
# Créer/rafraîchir un abonnement — endpoint/keys.p256dh/keys.auth = forme standard PushSubscription
curl -X POST http://localhost:8000/api/push/subscribe -H "X-API-Key: $KEY" -H "Content-Type: application/json" -d '{
  "endpoint": "https://push.example.com/ep1",
  "keys": {"p256dh": "...", "auth": "..."},
  "defaults": {"start": false, "success": false, "error": true},
  "hosts": {"srv-web": {"start": true, "success": true, "error": true}},
  "expires_in_days": 30
}'
```

| Paramètre | Défaut si absent | `null` explicite |
|-----------|-------------------|-------------------|
| `hosts` | `{}` — `{nick: {start, success, error}}` ; un host hors du périmètre de l'appelant est ignoré (la réponse montre les réglages effectifs) ; un champ omis prend sa valeur par défaut | — |
| `defaults` | `{"start": false, "success": true, "error": true}` — appliqué à chaque host du périmètre absent de `hosts` | — |
| `notify_start` / `notify_end` | hérités (API ≤ 1.20), utilisés seulement sans `defaults` : début / succès+échec pour tous les hosts | rejeté (`422`) en `PATCH` |
| `expires_in_days` | `BORGHELPERWWW_PUSH_DEFAULT_EXPIRY_DAYS` (déf. 30) | « à vie » (`expires_at` = `NULL`, jamais d'expiration automatique) |

`expires_in_days` est borné à `[1, 3650]` jours (`PUSH_MAX_EXPIRY_DAYS`) — une valeur hors bornes
(y compris une valeur absurde comme `999999999999`, qui ferait sinon silencieusement déborder
`datetime('now','+N days')` côté SQLite vers `NULL`, soit « à vie » par accident) retombe sur le
même défaut serveur que l'absence du champ, jamais sur « à vie ». Logique de résolution partagée
entre `POST`/`PATCH` (`_resolve_push_expiry_days`).

`scope_nicks` (périmètre RBAC de l'appelant, même mécanisme que `GET /access` : tout nick où l'appelant
a au moins un accès lecture) est calculé et **figé** à chaque appel `POST /push/subscribe` — un
ré-abonnement sur le **même** `endpoint` (`endpoint` `UNIQUE`) met à jour la ligne existante (jamais de
doublon) et **recalcule** `scope_nicks` à ce nouveau moment : une personne qui se réabonne
explicitement après un changement de ses groupes rafraîchit ainsi son périmètre sans devoir d'abord se
désabonner. Depuis 1.27.4, `POST /push/subscribe/sync?endpoint=…` (appelé par la page Notifications à chaque
visite) **réaligne** `scope_nicks` sur les droits actuels de l'appelant : hosts devenus inaccessibles retirés (plus
aucune notification), nouveaux hosts ajoutés **tout décochés** (jamais d'envoi non demandé), réglages des autres
conservés ; réponse `{added, removed}`. Les groupes n'étant connus qu'aux requêtes de l'abonné (en-tête HTTP), un
abonné qui ne revient pas garde sa liste jusqu'à l'expiration de l'abonnement. Le watcher retire en outre, toutes
les heures, les serveurs qui n'existent plus dans le rc. `PATCH /push/subscribe` modifie les préférences
(`hosts`, `expires_in_days`, jamais `scope_nicks`). Les hosts fournis voient leurs réglages
**remplacés**, les autres restent inchangés ; un host hors du périmètre de l'abonnement → `422`, rien
n'est écrit :

```bash
curl -X PATCH http://localhost:8000/api/push/subscribe -H "X-API-Key: $KEY" -H "Content-Type: application/json" -d '{
  "endpoint": "https://push.example.com/ep1",
  "hosts": {"srv-db": {"start": false, "success": false, "error": true}},
  "expires_in_days": null
}'
# 404 explicite si l'endpoint est inconnu — jamais de création silencieuse (PATCH != POST)
# 409 si l'endpoint est connu de push.db mais sans entrée dans le fichier JSON (fichier supprimé/édité)
#     — se réabonner (POST) pour recréer les préférences

curl -X POST "http://localhost:8000/api/push/test?endpoint=https://push.example.com/ep1" -H "X-API-Key: $KEY"
# {"sent": true} — envoie une notification de TEST à ce seul abonnement (payload event:"test") ;
# 404 endpoint inconnu, 410 abonnement mort côté navigateur (supprimé), 502 service push en erreur,
# 503 envoi indisponible sur ce serveur (vendor/ ou paquets apt manquants — voir le [WARN] au démarrage)

curl -X DELETE "http://localhost:8000/api/push/subscribe?endpoint=https://push.example.com/ep1" -H "X-API-Key: $KEY"
# {"deleted": true} — un endpoint déjà absent renvoie {"deleted": false}, jamais un 404 bruyant
# (désabonnement explicite : « déjà absent » atteint déjà l'objectif)

curl "http://localhost:8000/api/push/subscriptions?endpoint=https://push.example.com/ep1" -H "X-API-Key: $KEY"
# {"subscriptions": [{...}]} — permet à l'UI d'afficher « vos abonnements actuels »
```

Réponse commune à `POST`/`PATCH`/`GET` (un ou plusieurs objets de cette forme) :

```json
{"id": 1, "endpoint": "...", "scope_nicks": ["demo-modules"],
 "hosts": {"demo-modules": {"start": false, "success": true, "error": true}},
 "expires_at": "2026-10-26 07:48:45", "created_at": "2026-09-26 07:48:45",
 "updated_at": "2026-09-26 07:48:45", "prefs_missing": false}
```

`prefs_missing: true` : endpoint connu de `push.db` sans entrée dans le fichier JSON — aucune
notification ne part pour lui tant qu'il ne s'est pas réabonné.

**Dépannage — « Envoyer un test » n'affiche rien** (UI ≥ 1.11.1) : cliquer **« Tester l'affichage
local »** (notification créée par le navigateur lui-même, sans serveur ni service push).

- Le test local n'apparaît pas non plus : blocage côté navigateur/système — autorisation des
  notifications pour le navigateur dans le système (GNOME/KDE, Windows, macOS), mode « Ne pas
  déranger », permission du site.
- Le test local apparaît mais pas le test serveur : acheminement. Le serveur `borgHelperWWW` doit
  joindre en HTTPS sortant le service push du navigateur (Firefox : `updates.push.services.mozilla.com`,
  Chrome : `fcm.googleapis.com`) — pare-feu/proxy (`HTTPS_PROXY` est respecté). Depuis 1.20.2, un
  service injoignable donne une erreur explicite en 10 s au lieu d'une attente sans fin. Vérifier
  depuis le serveur : `curl -sI https://updates.push.services.mozilla.com/`.

Les notifications de sauvegarde sont conservées 24 h par le service push si le navigateur est hors
ligne (TTL), puis livrées à sa reconnexion ; le test, 5 minutes.

Vérification interne dédiée : `borgHelperWWW -C ... --selftest` (voir `TECHNICAL.md` — génération
VAPID, CRUD, calcul d'expiration, clamp de `BORGHELPERWWW_PUSH_DEFAULT_EXPIRY_DAYS`, envoi push mocké,
sur des fichiers temporaires uniquement).

#### Envoi réel (Story 2b)

Le watcher `bkp_status` (voir `POST /bkp` asynchrone ci-dessus) ne se contente plus de journaliser :
à chaque réclamation CAS gagnée — **début** de sauvegarde (`started_at` écrit, aucun délai à
attendre) **et** fin (succès, échec, ou timeout AD-7) — il envoie un push réel (`pywebpush`) à chaque
abonnement non expiré dont les préférences (fichier JSON) activent, **pour ce host**, le type
correspondant : `start` pour un début, `success` pour une fin réussie, `error` pour toute autre fin
(erreur, timeout AD-7). Payload JSON (affiché par le
Service Worker) : `{"nick":..., "event":"start"|"end"|"test", "result":"success"|"error"|null,
"timestamp":...}` — `result` toujours `null` pour un début ou un test. Fin de sauvegarde
(borgHelperWWW ≥ 1.23.0 / borgHelper ≥ 1.0.118) : en plus `changed_during_backup` / `read_errors`
(fichiers modifiés pendant la sauvegarde / erreurs de lecture, voir `Bkp`) quand ils sont connus. Une
sauvegarde réussie avec avertissements s'affiche « ⚠️ Sauvegarde terminée avec avertissements — nick »
(ex. « Bkp réussi — 2 fichiers modifiés pendant la sauvegarde, 1 erreur de lecture ») ; un échec
mentionne aussi ces compteurs. Le type reste « succès » ou « échec » pour les réglages par host.

**Sauvegarde en retard** (borgHelperWWW ≥ 1.24.0) : le watcher compare à chaque passage l'âge de la
dernière archive connue de chaque serveur à son `MAX_AGE_BKP` (heures, défaut 25 — la même règle, **une seule** (1.37.0 : `report_max_age` et
`report_age_mark` de borgHelper), qui marque déjà le serveur en erreur dans `Report` ; un `MAX_AGE_BKP` ≤ 0, `-inf` ou `nan` **désactive** l'alerte de retard de borgHelperWWW — aucune
notification, Report garde sa marque —, `inf` : jamais en retard, illisible : 25). Au-delà, notification de type **Échec** (réglage
« ❌ Échec / retard » par host) : « ⏰ Sauvegarde en retard — nick / Dernière sauvegarde il y a 31 h
(seuil : 25 h) », payload `{"event":"overdue","result":"error","age_hours","max_age_hours",
"last_backup","reminder"}`. Une alerte au franchissement du seuil, puis un **rappel** à chaque période
supplémentaire (2×, 3× le seuil… — « ⏰ Toujours aucune sauvegarde »), jusqu'à la prochaine archive.
Rien pendant un Bkp en cours, ni pour un serveur sans aucune archive connue. 1.31.5 : « en cours » au sens de Status
(processus du Bkp vivant, en attente de l'Index, borg create orphelin) ; un Bkp tué sans rien de vivant ne suspend plus
l'alerte — même si son borg a fini et écrit une archive, que seul le prochain Index (cron, Bkp suivant) fait connaître
(décision de l'utilisateur) ; état illisible (marqueurs, sonde du dépôt figée, base) : suspendue (décision de l'utilisateur). Tant que personne n'est
abonné aux échecs de ce host, l'alerte n'est pas consommée : un abonnement pris pendant le retard la
reçoit au passage suivant. Plusieurs workers uvicorn : un seul envoie (réservation atomique dans
`push.db`, table `overdue_alerts`). « Dernière archive connue » = `archive_stats` (alimentée par chaque
`Bkp` et par `Index`) : une archive créée hors borgHelper n'est vue qu'après un `Index`.

**Stockage presque plein** (borgHelperWWW ≥ 1.34.0, borgHelper ≥ 1.0.209, Service Worker ≥ 1.4.0) : quand un Bkp fait
franchir le seuil d'alerte de son stockage (`STORAGE_ALERT`, `STORAGE_ALERT_DAYS`, voir
[Place libre et alertes](#place-libre-et-alertes-10209)), le watcher envoie **une** notification de type **Échec** par
franchissement, par stockage et par abonné : « ⚠ Stockage presque plein — backup@nas / 92 % occupé, 150.00 GB libres, ~12 j
restants. Nicks : a, b. », payload `{"event":"storage","result":"error","storage","storage_key","nicks","pct","free","size",
"days_left","source","measured_at"}` (`storage_key` = `<préfixe du rc>|<identité du stockage>` : étiquette de la notification).
Chaque abonnement au type Échec d'au moins un nick cité (dépôt trop plein) la reçoit une fois et n'y voit cités que les nicks
qu'il suit, avec les chiffres du dépôt le plus plein parmi eux (aucun chiffre connu pour ses nicks : sans chiffres) ; un nick en pause (`PUSH_MUTE`) est écarté — son abonné la reçoit à la reprise si le stockage est
toujours au-dessus, comme le retard ; sans abonné, l'alerte n'est pas consommée. Une nouvelle notification ne part qu'après un
retour sous le seuil puis une nouvelle montée. Plusieurs workers : réservation atomique dans `push.db` (table `storage_alerts`,
une ligne par stockage et par abonné, lue avant d'écrire, retirée avec l'abonnement ou quand le stockage n'est plus dans
l'état d'alerte), abonné par abonné : un envoi en panne ne prive jamais les suivants ; un échec transitoire (5xx, 429, réseau) est retenté au passage suivant puis
après 1, 2, 4 min, abandonné après 5 envois ; un refus (400, 403, 413…) n'est jamais retenté. Réservations d'un rc indisponible un
instant (mode dossier) ou d'un `-C` sans nick lu : jamais purgées.

Un abonnement mort côté navigateur (le service de push répond `404`/`410`) est désabonné
automatiquement (même requête que `DELETE /push/subscribe`). Toute autre erreur (réseau, autre code
HTTP) est journalisée côté serveur (log `[watcher] push: ...`) sans désabonner ni retenter — la ligne
`bkp_status` est déjà réclamée par CAS, elle ne sera plus jamais revisitée par aucun watcher : une
erreur transitoire sur un abonnement, lors d'une réclamation par ailleurs réussie pour d'autres
abonnements, n'est donc jamais retentée pour cet événement précis (limitation assumée, pas un bug —
voir Design Notes du spec).

`vapid_claims['sub']` (contact requis par le protocole Web Push, RFC 8292, jamais affiché à la
personne abonnée) : `BORGHELPERWWW_PUSH_VAPID_SUB` (déf. `mailto:admin@example.invalid` — générique,
à définir en production).

### `/download/file` et `/download/tar` — téléchargements binaires

Seule exception au principe « tout passe par le binaire `borgHelper` en sous-processus » : un
téléchargement doit streamer des octets bruts vers le navigateur (`Content-Disposition: attachment`),
incompatible avec la réponse JSON texte de `CommandResult`. Ces deux routes lisent la conf via
`BorgRunner` (mode librairie) et appellent `borg` **directement**, sans passer par `borgHelper` :

| Méthode | Route | Paramètres | Commande borg |
|---------|-------|------------|----------------|
| GET | `/download/file` | `nick`, `path`, `bid` (optionnel, défaut dernière archive) | `borg extract --stdout` |
| GET | `/download/tar` | `nick`, `prefix` (optionnel, défaut racine), `bid` (optionnel) | `borg export-tar` |

Passphrase via `X-Borg-Passphrase` comme les autres actions marquées 🔑. Réponse : le flux binaire
directement (pas de `CommandResult`) ; en cas d'erreur avant le début du stream, `HTTPException` JSON
classique (404 nick inconnu, 502 `borg list` en échec ou archive `bid` inconnue, 504 timeout, **403** si
`BORGHELPERWWW_ALLOW_DOWNLOADS` est désactivé — autorisé par défaut, voir
[Configuration](#configuration)).

**Code de borg (1.30.2)** : borg en échec (code ≥ 2) ou tué avant le premier octet -> `502` « borg extract a échoué :
<cause> » ; `/download/file` d'un chemin introuvable -> `404` « <chemin> introuvable dans l'archive <archive> » (avant :
`200` vide) ; borg en échec **pendant** l'envoi -> **flux coupé** : la connexion se ferme sans fin de transfert (curl :
code 18 ; l'UI affiche « Téléchargement interrompu ») et `[ERREUR]` au journal du serveur — jamais un fichier tronqué
servi comme complet (avant : `200`, fichier vide ou tronqué). Code 1 (avertissement) : réponse complète, `[WARN]` au journal.
1.31.11 : borg lancé avec `BORG_EXIT_CODES=legacy` — un serveur démarré avec `BORG_EXIT_CODES=modern` (borg 1.4) répond
comme avec borg 1.2 (avant : chemin introuvable `502` au lieu de `404`, avertissement `502`).
Client qui abandonne un téléchargement : borg arrêté aussitôt (avant : resté bloqué, verrou de dépôt gardé). 1.31.6 : en moins
d'une seconde (mesuré ; avant : 28 s à plus de 90 s, jusqu'à l'arrêt du serveur). borg est arrêté par SIGTERM — il rend lui-même
son verrou de dépôt — puis SIGKILL 5 s après s'il vit encore (borg figé : son entrée de `lock.roster` reste, retirée par le
prochain borg de la même machine). « Moins d'une seconde » vaut pour l'abandon par le client : arrêté par le chien de garde
(client qui ne lit plus) ou au premier signal d'arrêt, un borg bloqué en écriture rend son verrou dès le SIGTERM (entrée de
`lock.roster` retirée dans les 0,1 s) mais reste bloqué en écriture jusqu'au SIGKILL 5 s après (1.31.7, mesuré sur dépôt local,
`export-tar`, deux piles ; 1.31.6 disait à tort l'entrée laissée). Une entrée reste après un SIGKILL immédiat — arrêt forcé
(second signal), `atexit`, fin du lifespan (uvicorn externe compris) — et pour un borg figé. Premier signal avec un client qui
ne lit plus : borg arrêté au délai, mais le serveur attend la connexion jusqu'au second signal (mesuré).

**Inactivité bornée (1.31.0)** : aucun octet lu sur la sortie de borg pendant `BORGHELPERWWW_TIMEOUT` secondes (défaut 3600 ;
0 = aucune limite) — borg muet, client parti avant le premier octet, client qui ne lit plus — -> borg arrêté, `[ERREUR]` au
journal ; avant la réponse : `502` « … a échoué : aucune activité depuis N s — borg arrêté » ; après : flux coupé. Un borg
lent qui produit encore n'est jamais arrêté. Limite : un `borg extract` qui parcourt longtemps l'archive sans rien écrire
avant de trouver le fichier, ou un `export-tar` dont le préfixe ne correspond à rien de longtemps, est arrêté au-delà de ce
délai. borg est arrêté avec tout son groupe de processus (le borg PyInstaller lance un second processus ; 1.31.6 : SIGTERM, SIGKILL
5 s après ; arrêt forcé : SIGKILL) ; ses dossiers
`/tmp/_MEI*` sont retirés. **Arrêt du serveur** (exécution directe) : au premier SIGTERM/Ctrl-C, les borg sans octet lu depuis
10 s sont arrêtés, puis tout borg qui le devient ; un téléchargement sain va jusqu'au bout pendant qu'uvicorn attend ses
connexions ; au second signal (arrêt forcé), tous. Avant : uvicorn attendait sans limite et un SIGKILL laissait borg orphelin.
1.31.4 : à l'arrêt forcé, les connexions encore ouvertes sont coupées — sous Python >= 3.12, un client qui ne lisait plus
gardait sinon le serveur vivant (borg déjà arrêté) jusqu'au SIGKILL ; signaux d'arrêt : sortie normale (code 0) sous les deux
piles vérifiées (mesuré). Sous un uvicorn externe : le premier signal attend (délai d'inactivité seulement). uvicorn 0.15
(Python 3.10) : le second SIGTERM ou Ctrl-C force l'arrêt et arrête borg. uvicorn 0.54 (Python 3.14) : seul un second Ctrl-C
(SIGINT) force l'arrêt, et un client qui ne lit plus garde quand même le serveur — et son borg — vivants jusqu'au SIGKILL ou à la fermeture du client ;
borg meurt alors avec le serveur (tube fermé ; mesuré, 1.31.4 ; remesuré le 2026-10-13 : deux SIGTERM puis deux SIGINT sans
effet, sortie à la fermeture du client). Variante sous uvicorn externe : `--timeout-graceful-shutdown N` (absente d'uvicorn
0.15 ; mesuré sous uvicorn 0.54, un worker, N=5 : sortie 5,2 s après le premier SIGTERM, borg arrêté, une entrée de son borg
laissée dans `lock.roster` du dépôt) — elle coupe toute requête encore en cours après N s (voir l'installation) ; la ligne
`[req]` d'un téléchargement coupé dit alors « (client parti) » (l'arrêt n'est pas vu par borgHelperWWW sous uvicorn externe :
une telle ligne à l'heure d'un arrêt vient de l'arrêt) et des `/tmp/_MEI*` de borg peuvent rester. Exécution directe
recommandée pour un arrêt borné sans ces effets.
Commandes en cours (borgHelper et son borg, délai `BORGHELPERWWW_TIMEOUT`) : en exécution directe, le premier signal leur est
relayé, le second leur envoie SIGKILL ; 1.31.9 : les `/tmp/_MEI*` de leur borg sont retirés après le premier signal relayé
(relevés juste avant), jamais après l'arrêt forcé (second signal, atexit : le serveur sort). Sous un uvicorn externe, le premier
signal ne leur est pas relayé (seul le SIGKILL d'atexit) : leurs `_MEI*` peuvent rester.

> **Reverse proxy : HTTP/1.1 obligatoire vers borgHelperWWW.** La coupure n'est visible qu'en HTTP/1.1 (transfert par
> morceaux) ; en HTTP/1.0, une connexion fermée vaut fin normale et un fichier tronqué repasse pour complet. Toujours mettre
> `proxy_http_version 1.1;` (et `proxy_set_header Connection "";`) dans le `location` qui mène à borgHelperWWW, quelle que
> soit la version de nginx. Seul nginx 1.31.7 (image `nginx:alpine`, 2026-10-16) a été mesuré : il parle déjà HTTP/1.1 à
> l'amont sans la directive ; les versions antérieures n'ont pas été mesurées (documentation de nginx : HTTP/1.0 par défaut
> avant ce changement ; version du changement non vérifiée). Mesure derrière ce nginx (uvicorn 0.54, borg tué pendant un
> `/download/file` de 60 000 000 octets) : sans la directive ou avec
> `proxy_http_version 1.1`, borgHelperWWW voit HTTP/1.1, aucun `[WARN]`, et le client voit la coupure (curl : code 18,
> transfert incomplet) ; avec `proxy_http_version 1.0`, la coupure est invisible (curl : code 0, 8,5 millions d'octets reçus sur 60 millions).
> Un client qui parle lui-même HTTP/1.0 directement n'est pas protégé (limite connue).
> **Détection (1.31.0)** : une requête reçue en HTTP/1.0 (hors `/healthz`) -> une ligne `[WARN]` au journal, avec chemin et
> client (une fois par processus ; 1.31.19 : cause dite « proxy en HTTP/1.0 vers borgHelperWWW (nginx ancien, ou
> proxy_http_version 1.0) », même texte dans l'infobulle du badge) ; `/version` et `/access` renvoient `http_version` de la requête et l'UI affiche le badge
> « ⚠ Proxy en HTTP/1.0 : téléchargement tronqué non détectable — proxy_http_version 1.1 » quand les téléchargements sont
> permis (valeur de `/access`, servie sous le préfixe d'API comme `/download/*`). Seul le saut proxy -> borgHelperWWW est visible (un client HTTP/1.0 derrière un nginx en 1.1 ne
> l'est pas). Vérifié derrière nginx 1.31.7 en `proxy_http_version 1.0` : `[WARN]` une seule fois au journal, `/access` rend
> `http_version: "1.0"` (badge de l'UI) ; sans la directive : `1.1`, aucun `[WARN]`.

Depuis la Story 2.1 : un `path`/`prefix` hors du périmètre de l'appelant (`GROUPS_PATHS`, voir
[Autorisation par groupes](#autorisation-par-groupes-reverse-proxy-oidcauth_request)) répond comme un chemin absent :
`404` (`/download/file`, 1.30.2 ; avant : `200` vide) ou un tar minimal vide (`/download/tar`), jamais un `403` —
voir le tableau de la section « Autorisation par groupes » ci-dessus pour la forme exacte et le
raisonnement (indiscernabilité d'un chemin qui n'existe simplement pas dans l'archive). Depuis 1.27.5, la vraie
commande `borg` tourne sur un **leurre** garanti inexistant (jamais sur le fichier/l'arborescence demandé).

### Limites connues

- Exécution synchrone : `Bkp`/`Prune`/`Index` sur un gros dépôt occupent un worker HTTP pendant toute
  leur durée — pas de file d'attente/job asynchrone. Prévoir `--workers` et un timeout côté reverse-proxy.
- Le budget d'authentification est volontairement simple (une seule clé partagée). Pour un usage
  multi-utilisateurs avec traçabilité par appelant, ajouter une couche d'auth dédiée devant l'API.
- **Interface web pas encore adaptée au filtrage par périmètre (Stories 1.3–1.4)** :
  `borgHelperWWW_ui.html` ne distingue pas encore une réponse filtrée (JSON forcé par un périmètre
  restreint) d'une réponse normale — elle continue d'afficher le JSON forcé comme si c'était la forme
  attendue, sans indiquer à l'utilisateur que le résultat a été réduit à son périmètre. Vrai pour les
  six commandes de la Story 1.3 (`Search`, `FileHist`, `LstBkpFls`, `DiffBkp`, `TreeHist`,
  `TreeFind`) comme pour les trois de la Story 1.4 (`DuIdx`, `IdxTop`, `DiffTop`, dont le JSON brut
  recalculé côté `borgHelperWWW` est tout aussi indiscernable d'une réponse normale pour l'UI). Connu,
  non traité dans ces stories (périmètre volontairement limité à l'API HTTP elle-même) — suivi séparé
  côté UI.
- **`DuIdx`/`IdxTop`/`DiffTop` filtrés par périmètre depuis la Story 1.4** : voir « Autorisation par
  groupes » ci-dessus pour le mécanisme (mode brut par-chemin + recalcul côté `borgHelperWWW`,
  traitement mono-nick, omission des figures Exclus/Inchangés non scopables pour un appelant scopé).
- **Une requête hors périmètre coûte autant qu'une vraie requête introuvable** (1.27.5 : vraie commande sur un
  leurre, voir « Autorisation par groupes ») — c'est le prix de l'indiscernabilité, temps de réponse compris : un
  appelant qui martèle ces routes génère la même charge côté dépôt borg qu'avec des chemins inexistants.

---

## Codes retour

| Code | Signification |
|------|---------------|
| 0 | Succès |
| 1 | Avertissement (rapport : sauvegarde trop ancienne ; Bkp tiré : client absent, 1.0.217) |
| 2 | Erreur borg ; erreur d'arguments (1.0.206) ; fichier de conf illisible (1.0.212) |
| 3 | État incohérent (déjà monté, serveur inconnu, `MOUNTPOINT`/`GLOB_ARCH` absent…) |
| 4 | Opération non permise sur ce nick (dépôt externe, `EXTERNAL_OPS`) — aucun borg lancé |

---

## Exemples de crontab

```cron
# Backup quotidien à 2h — index (diff + snapshot + tailles) automatique
0 2 * * *  borgHelper -c Bkp -n mon-serveur

# Prune hebdomadaire le dimanche à 3h
0 3 * * 0  borgHelper -c Prune -n mon-serveur

# Construction / complétion / reconstruction des bases par tranches de 20 min PAR NICK, toutes les heures (ligne
# conseillée, 1.0.148) : couvre le snapshot d'un gros dépôt, première unité d'une tranche. Au-delà de 3 nicks, un
# lancement peut dépasser l'heure (jusqu'à 20 min × nombre de nicks si chacun use son budget) : le suivant saute
# seulement le nick en cours (« Index déjà en cours ») et traite les autres en parallèle — plusieurs lancements peuvent
# alors se cumuler. Pour n'en garder qu'un : flock -n /tmp/borghelper-index.lock borgHelper -c Index -n ALL -t 20m
# Remplace l'ancienne ligne conseillée `*/10 * * * * … Index -n ALL -t 1m` (avant 1.0.148).
0 * * * *  borgHelper -c Index -n ALL -t 20m

# Rapport HTML envoyé par mail
30 6 * * *  borgHelper -c Report -n ALL -l | mail -s "Borg $(date +\%F)" admin@domaine.com
```
