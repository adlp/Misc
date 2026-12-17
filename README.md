# Introduction
  * Le projet courant est en fait une multitude de petits projets distincts, à traiter indépendamment
  * Chaque mini-projet est dans un répertoire différent
  * Lorsque l'on travaille sur un mini-projet, on ne peut pas modifier un autre mini-projet directement
  * Chaque mini-projet a son README.md
  * Chaque mini-projet a son changelog.txt
  * Chaque mini-projet a son mini-résumé dans le README.md ici présent

# CheatSheets
Fiches de référence rapide.
  * [CheatSheets/git.md](CheatSheets/git.md) — commandes git, flux (remotes, push/fetch/pull, upstream)
  * [CheatSheets/tmux.md](CheatSheets/tmux.md) — sélection souris vers clipboard X11

# Mini-Projets
## tiling-scripts
  * Redimensionnement et placement fenêtres XFCE via rofi (deux niveaux : sélection fenêtre → zone)
  * Multi-écran, work area, lock daemon, zones configurables en % ou pixels — flag `,unlock` par zone
  * Zones hiérarchiques : `[zones]` fallback, `[zones:WxH]` par résolution, `[zones:AppClass]` par application
  * Placement via `wmctrl -e` (_NET_MOVERESIZE_WINDOW) — corrige fenêtres reparentées xfwm4 (Firefox, Signal, gvim)
  * Tracker focus daemon — fenêtre précédente en 2e position dans le sélecteur
  * Détails : README.md dans le répertoire tiling-scripts/


## Db
  * `dump2dump` : analyse (`--size`) et filtre (`--include`, `--exclude`, `--exclude-schema`, `--include-schema`) un dump mysqldump `.sql`/`.sql.gz`
  * `mysql-bkpSupervisor` : supervision des sauvegardes MySQL
  * Détails : README.md dans le répertoire Db/

## Git

### gitoune
python script to push stdin data to a repo

  * push automatically a file from a server to git if it have change (put it in y'r crontab)

  `
    2 4 * * * ssh adlp-nestor cat /etc/calaos/local_config.xml | gitoune -r ssh://git@git.adlp.org:65322/adlp/TopSecret.git -f Calaos/local_config.xml -d
    `

  * to see logs about a file

  `
    ./gitoune -r git@github.com:adlp/Misc.git -f Git/gitoune -l
    `

  * to get a precise release

  `
    ./gitoune -r git@github.com:adlp/Misc.git -f Git/gitoune -G C0mM1tNumB3r
    `

  * HowTo get gitoune (do not forget to chmod +x ) :-D ?

  `
    ./gitoune -r git@github.com:adlp/Misc.git -f Git/gitoune -g >/usr/local/bin/gitoune
    `

### git2git_file
Script bash pour transférer un fichier d'un dépôt git à un autre en conservant l'historique des commits.

  `./git2git_file <repo_src> <fichier_src> <repo_dst> <fichier_dst>`

### gitar
python script to push a tar file to a repo....

  `
ssh adlp-octopussy sysupgrade -b /tmp/backup-octopussy.tgz

scp adlp-octopussy:/tmp/backup-octopussy.tgz /tmp/backup-octopussy.tgz

./gitar -t /tmp/backup-octopussy.tgz -r ssh://git@git.adlp.org:653222/adlp/TopSecret.git -p OpenWrt/Octopussy -m "cron $(date)"
  `

## OpenWrt
### uciRuleFromName
Script shell pour activer ou désactiver une règle de pare-feu en ligne de commande.

## Auth
### last-authentik
Connexions à Authentik à la manière de `last` (durée de session, `still logged in`), échecs comme `lastb` (`--failed`) ou mêlés aux connexions (`--with-failed`), regroupement par utilisateur (`--group`), localisation de l'IP, événements bruts (`-a`/`-A`) ; filtres et exclusions configurables.

### authentik-ctl
Gestion des connexions Authentik en sous-commandes : `sessions` (sessions actives, `--expired` pour les expirées, regroupement par utilisateur ou IP), `session` (détail d'une session et applications pour lesquelles elle a été ouverte, liées ou probables ; `sessions --apps` en colonne), `revoke` / `revoke-user` / `revoke-ip` (révocation, par IP ou réseau CIDR), `users` (recherche de comptes par nom, e-mail ou login partiel), `user` / `whois` (fiche complète d'un compte : sessions, derniers logins/logouts, applications), `disable-user` / `enable-user` (alias `kick-ban` / `unban` : bloquer le compte et couper ses sessions, débloquer), `events` (tous les événements, filtres), `sources` / `sync-source` (sources de fédération, synchro LDAP/Kerberos forcée).

## Borg
### borgHelper
Script Python 3 d'aide à la gestion des sauvegardes BorgBackup.

  * Configuration multi-dépôts/serveurs dans un fichier INI
  * CLI et librairie Python
  * Commandes : Bkp, Prune, Report, Index, Search, FileHist, Restore, DiffBkp, Mount/UMount, DuIdx, IdxTop, IdxPurge, DiffTop...
  * Indexation SQLite incrémentale des diffs inter-archives
  * Détails : README.md dans le répertoire Borg/

## Ssh
### sshvault
CLI Python (sans root, `uv tool install ./Ssh`) : clés SSH dans Vaultwarden via le CLI `bw`, sur plusieurs comptes à la fois (`account add|list|remove|default|rename|set`, `logout`, alias → serveur + e-mail, `--account`, comptes par défaut ; `ssh_config` et chargement automatique sur tous les comptes) ; `login`, `unlock`, `lock` (`--unload` : retire aussi des agents les clés des comptes verrouillés), `status`, `sync`, `list` et `search` des éléments « SSH key » par hôte, nom ou empreinte ; `load` dans un `ssh-agent` dédié (durée de vie, `--confirm`, `--restrict` ; sous le verrou d'`ensure`, comptes revérifiés, clé retirée pendant l'attente rechargée), `agent status|purge|lock|unlock|stop`, `config` (durée par défaut, `bw-path` : chemin absolu de `bw` pour un ssh lancé sans `~/.local/bin` dans son PATH) ; `hosts add|remove|set|list` (hôtes d'une clé, écrits dans le coffre) et `ssh-config` (`~/.ssh/sshvault/config` généré, un bloc `Match originalhost` par clé avec l'agent dédié et sa seule clé ; `install` : ligne `Include "~/.ssh/sshvault/config"` en tête de `~/.ssh/config`, lien symbolique suivi jusqu'à sa cible si elle est sûre (config versionnée par git), une ligne `Include` à joker existante gardée, jokers lus comme le glob d'ssh et joker « presque bon » nommé, `Include` sous `Host *`/`Match all` en tête comme hors bloc, sauvegarde sous `~/.local/state/sshvault/` si `~/.ssh` est un lien, fichier à liens physiques refusé, `--check` qui avertit (code 1) d'un `~/.ssh/config` ou d'une cible de lien qu'ssh refuse ; `uninstall` : la retire avec la config générée et `pub/`, agents et comptes gardés) ; chargement automatique à la connexion (`Match … exec "sshvault ensure"`, cible et chaque saut ProxyJump/ProxyCommand, une invite au plus, `config set auto-load false` pour s'en passer) ; `import` d'une clé existante (Ed25519/RSA, OpenSSH ou PKCS#8, RSA PEM PKCS#1 convertie, à passphrase gardée chiffrée ou `--decrypt`, fichier d'origine jamais touché) ; `generate` d'une clé directement dans le coffre (Ed25519, ou RSA 3072/4096, générée par `ssh-keygen` dans le tmpfs privé, clé privée jamais écrite sur disque par sshvault — un tmpfs peut toutefois aller au swap —, clé publique seule sur stdout), `pubkey` (clés publiques, cache local) et `deploy` (ajout idempotent à `authorized_keys` d'une cible par un seul `ssh`, script distant fixe) ; `forward add|remove|set|list` : transfert d'agent restreint par hôte (un sous-agent par motif, qui ne contient que les clés autorisées, chargé à la demande, `ForwardAgent <socket>` placé avant les blocs d'identité ; jamais l'agent dédié entier) ; mots de passe d'hôte pour les machines sans clé (élément « identifiant » à URI `ssh://[user@]hôte`, `password list`, `password add` — mot de passe saisi masqué ou lu sur stdin, jamais en argument — et `password hosts add|remove|set|list`, `sshvault-askpass` dans `SSH_ASKPASS` avec `SSH_ASKPASS_REQUIRE=force` : mot de passe donné une fois par connexion et par saut, toute autre invite relayée au terminal ou à `askpass-fallback`). Session du coffre rangée dans le keyring noyau (repli fichier tmpfs) : un échec de `keyctl` autre que « clé absente » ou « keyring refusé » est dit « session illisible : keyctl … » (code 4), jamais pris pour un coffre verrouillé, et la session rangée n'est ni effacée ni réécrite. Maquette de tests à conteneurs ssh (`Ssh/lab/`, `lab.sh up|down|config`, série `pytest -m lab`, dont un client OpenSSH 10.0 en conteneur). Détails : README.md dans le répertoire Ssh/. Licence Apache-2.0 ; aide-mémoire : Ssh/CHEATSHEET.md.

## Docker
### Compose
Fichiers docker-compose pour services auto-hébergés :
  * letsencrypt
  * nextcloud
  * nginx
  * wordpress

## Halloween
### web2shell
Serveur HTTP Python minimaliste pour exécuter des commandes shell via HTTP.

## Mail
### mailqOnOneLine
Script Perl affichant la mailq Postfix en une ligne par message (from, to, sujet, date).

## Toip
### astFullLogs2DP
Script Perl d'analyse des logs Asterisk — filtrage par channel-id, extension ou channel, avec support gzip et couleurs ANSI.

## Tools
### checkssl
Script bash pour vérifier l'état d'un certificat SSL.

### cronMutt
Script Python pour gérer la sortie d'une commande cron — envoi conditionnel par mail (mutt), push Nextcloud, etc.

### ovpnMgmt
Script Python pour piloter un serveur OpenVPN par son interface de management (en direct ou via ssh) : connexions actives, coupure, log, signaux.

### sleepUntil
Script bash similaire à `at` mais bloquant : suspend le processus jusqu'à une heure précise, utilisable dans un script.

### watermark
Script Python pour poser un filigrane texte (diagonal ou en mosaïque) sur un JPEG, un PNG (transparence conservée) ou un PDF, sans rastériser le PDF.

### whosshkey
Script bash similaire à `last` mais pour les clefs SSH.

## Zapiz
### zapiz.py
Framework Python (FastAPI) pour exposer des fonctions Python en API REST avec authentification OIDC ou CSV, documentation Swagger auto-générée.

## SignalSpam
### signal_spam_report
Script Python pour signaler en masse des mails `.eml` à signal-spam.fr (API non-officielle). Renomme en `.eml.done` chaque mail signalé avec succès.
