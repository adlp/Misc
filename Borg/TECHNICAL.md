# borgHelper — Fonctionnement technique

Ce document décrit l'architecture interne de borgHelper : fichiers de données, schémas SQLite, indexes, et comportements internes.

→ Usage CLI : [README.md](README.md)  
→ Usage librairie : [LIBRARY.md](LIBRARY.md)

---

## Architecture

borgHelper est structuré en trois couches :

| Classe | Rôle |
|--------|------|
| `BorgHelperDB` | Toutes les opérations SQLite (cache.db + diff.db) |
| `BorgRunner` | Subprocess borg + lecture/écriture borghelperrc |
| `BorgHelper` | Services haut niveau — orchestre DB et Borg |

### Aide et erreurs d'arguments (1.0.206, story 93)

Une seule table, `_HELP` (une entrée par commande : nom affiché, groupe, description courte, syntaxe, options, description
longue facultative, exemples, ⚡ si la commande supprime des données), d'où sont tirées les trois sorties : aide globale
`_help_global_lines` (`-h`, groupes `_HELP_GROUPS`, une ligne par commande), fiche `_help_fiche_lines` (`-H`, nom résolu par
`_help_lookup` : casse ignorée, anciens noms de `_HELP_ALIASES`) et erreur d'arguments `_usage_error(cmd, msg)` (`[ERREUR]
<Commande> : <msg>`, ses lignes de syntaxe, `détail : borgHelper -H <Commande>`, code 2). `usage()` n'existe plus ;
`BorgHelper.prune` appelle `_usage_error('prune', …)` sur sa branche inatteignable (KEEP_* vérifiées avant). `-h` et une
fiche s'écrivent sur stdout (décision 5) ; erreurs et aide globale d'une erreur (sans `-c`, getopt sans `-c`) sur stderr.
Nom vide (`-H ''`, `-c ''`) affiché `''` (`_shown`).

**Chaîne de commandes (1.0.230, story 125a).** `_cli_main` : `-c` contenant une virgule -> `_chain_parse` (commandes minuscules ; inconnue -> `_unknown_command`,
refusée -> `_CHAIN_REFUSED`) puis `_chain_options` (options réparties par commande selon `_CLI_OPTAB`/`_CLI_LONG_OWNER`, lettres ambiguës `_CHAIN_AMBIG`, `_cli_options` +
`_cli_required` PAR commande, tranche d'Index refusée) ; `--continuer` n'a pas de propriétaire (`_CHAIN_CONTINUER`, retiré avant `_cli_options` d'un Bkp seul), `--sans-suite`
appartient à Bkp. Le dispatch `if/elif cmd==` est `_cli_dispatch(cmd, options, nick, bh, debug)` (extrait sans changement ; la commande seule l'appelle directement,
exceptions non rattrapées -> `_cli_entry`, sorties et codes inchangés). La chaîne : `_chain_gate` (autorité PAR commande et par nick, `command_op` jamais sur la liste ;
externe nommé -> code 4, ALL -> chaîne écartée) puis `_chain_exec` (nick par nick, commandes dans l'ordre ; arrêt au premier code != 0 sauf `--continuer` ; code = le pire ;
bilan `Chaîne <nick> : …` par `printer`) qui appelle `_cli_run` : `_cli_dispatch` + rattrapages de la boucle multi-nicks de Bkp (SystemExit -> code, 130 relancé, erreurs de base 2,
schéma 1, « % » du rc 2, défaut inattendu 1 + Sentry, verrou de priorité du nick rendu, connexions orphelines libérées) et `_READER_FAILED` remis à 0 avant chaque commande.
`AFTER_BKP` : `_after_bkp(cfg)` (modèle `_bkp_pull_mode` : clé d'une autre casse refusée, caractères de contrôle, liste validée par `_chain_parse`, vide = annule) ;
`_after_bkp_preflight` la lit et la valide (`_chain_options(['bkp']+suite, options)`) AVANT `BorgHelper()` et tout lancement, nick par nick (externes sautés) ; un Bkp seul
dont un nick a une suite (et sans `--sans-suite`), ou dont un nick est refusé, passe par `_chain_exec` (plan par nick) au lieu du dispatch direct ; sinon chemin d'avant.
Une chaîne qui contient Bkp est reconnue comme un Bkp pour toute sa vie (`_argv_cmd_is_bkp` : marqueur de run, Status, détection d'un Bkp vivant) — y compris pendant le
Prune qui suit. Options longues : `--continuer` et `--sans-suite` ne sont pas dans `_CLI_LONGOPTS` (elles rendraient ambiguës `--c`, `--sa`, `--sans`) : `_cli_getopt` les
extrait avant getopt (`_cli_flag_name` : nom complet ou abréviation qui ne touche aucune option existante). Porte d'autorité d'une chaîne (`_chain_gate(BorgRunner, …)`) avant
`BorgHelper()`. `_chain_multi_error` : Storage/Stats et `-j` à un nick. Aucun verrou tenu sur la chaîne : chaque commande prend et rend les siens (`index-running.lock`, verrou de priorité par PID). Avertissements « une fois par processus »
(`_GLOB_WARNED`, `_EXT_OPS_WARNED`, `_BKP_TIMEOUT_WARNED`, `_PLAIN_WARNED`) : dits par la première commande seulement. borgHelperWWW 1.40.0 : `_build_borghelper_argv_env`
ajoute `--sans-suite` à tout `-c Bkp` selon `_bh_bin_sans_suite` : `Version=` lue dans `BORGHELPER_BIN` (le programme lancé ; suffixe `rc1`/`-dev` toléré ; pas trois nombres =
ancien ; >= 1.0.230 : option passée, plus ancien : rien) ; aucune ligne `Version=` : journal une fois, option passée si `-H Bkp` la cite, sinon HTTP 503 (jamais gardé en cache,
seuls les booléens le sont, par chemin/mtime/taille) ; binaire absent : 503. Liste blanche AST de borgHelper (`_FOG_WL`) : `_bh_bin_sans_suite|open` ajoutée.
borgHelperWWW 1.42.0 (story 125c, case « puis Prune ») : `POST /bkp?prune=true` -> `_prune_chain_refusal(request,nick,cfg)` (None = chaîne permise, sinon la raison ; ordre : niveau
`_effective_level >= 3` si `GROUPS_HEADER`, `ALLOW_DESTRUCTIVE`, `op_allowed(cfg,'prune',nick)`, `_bh_bin_sans_suite` (503 si illisible, comme un Bkp seul) puis `_prune_rc_problem(cfg)` de
borgHelper, importé par `getattr` : absent d'un borgHelper < 1.0.230) ; chaîne : `_launch_bkp_detached(nick,extra,pass,argv_cmd='bkp,prune')` — `cmd` reste `bkp` (regroupement par rc
`_rc_groups`, nature d'opération `bkp` : `command_op('bkp,prune')` rendrait `read`), `argv_cmd` est la valeur de `-c` ; `_build_borghelper_argv_env('bkp,prune')` : pas de `--sans-suite`,
`BORGHELPER_VIA=http`, 503 si la version est ancienne (dernier garde-fou). `/access` juge la version du programme lancé avec `_bh_bin_sans_suite(probe=False)` (jamais de sous-processus) : un binaire sans `Version=` dont l'aide cite `--sans-suite` est grisé (« version de borgHelper illisible ») alors que la route (`probe=True`, qui lit l'aide) l'accepterait — le sens sûr. Réponse `BkpResult` (= `CommandResult` + `suite`, `/bkp` seule). `/access` : `after_bkp` et `prune_ready`
(`_after_bkp_prune_ready`, dans `_cold`, donc gardés par l'empreinte du rc). Aucune table commande -> niveau générale : seul Prune est jugé (`/prune` = niveau 3). Côté UI :
`bkpPruneState(nick)` (raison de grisage, case cochée), `askBackup(nick)` (boîte `#bkpModal`), `pendingBkp[nick].prune` (badge « ⏳ Prune à suivre »).

Analyse des arguments, sortie de `_cli_main` (règles des options inchangées ; ajouts 1.0.206 dits ci-dessous) : `_CLI_SHORTOPTS`/`_CLI_LONGOPTS` (getopt),
`_CLI_OPTAB` (options par commande, seule source), `_CLI_LONG_OWNER` (`--rebuild` : Index ; `--keys`/`--history` :
BorgCleanup), `_cli_options` (option refusée -> `_CliArgError`), `_cli_required` (options obligatoires et combinaisons :
Login `-p`/`-r`, noms `-s`/`-n` (`_valid_nick_name`) et fichier `-k` présent, Restore `-f` et `-w`/`-W` sans `-L`, DelBkp `-b` (ni vide ni blanc), Search/FileHist `-f`, tranche d'Index, `-t`,
`-T` ; ajoutés en 1.0.206 : `-N`/`-p` entiers de Report/IdxTop/DiffTop, DiffBkp `-b` à une ou deux archives ; DelBkp : `-b last` exact seulement,
décision 6). Ordre dans `_cli_main`, tout AVANT `BorgHelper()` (création du dossier de cache), la porte d'autorité (code 4)
et la première écriture : getopt ; `-h`/`-H`/`-v` ; CodecSelfTest/PerfBench (`_CLI_EARLY`, décision 7 : `_cli_options` puis
`_early_values_error`) ; commande inconnue ; `_cli_options` ; `_cli_required` ; `-j` d'un seul nick (IdxTop, DiffTop,
RepoHistory, ArchiveHistory — `ALL` lu par `BorgRunner.cfgreadnicks`, lecture seule du rc) ; `_rc_check` (1.0.212) ; nick inconnu du rc
(1.0.227, story 97 : `_unknown_nick_lines`, ci-dessous). Le dispatch ne vérifie plus
aucun argument (avant 1.0.206, Login réécrivait la section du nick avant de vérifier `-p`/`-r`, les noms et `-k` ; mesuré
sur 1.0.205). `BorgHelper.delbkp` refuse aussi un nom vide ou blanc avant tout verrou et tout borg (`borg delete ::` = dépôt
entier ; bibliothèque), ainsi qu'un nom non chaîne ou à caractère de contrôle (`_has_control_char`, aussi dans
`_cli_required`) ; le nom passé à `borg delete` est rendu littéral par `_borg_literal` (accolades doublées : borg 1.2 remplace
les marqueurs `{…}` de l'emplacement — `::{user:.0}` visait le dépôt entier ; `{{` redevient `{`, mesuré sur borg 1.2.6).
Story 98 (1.0.220) : même règle pour **chaque** site qui compose `::<archive>` ou donne une archive à borg — `mount`, `diffbkp` et
`_run_diff` de l'Index (emplacement ET `ARCHIVE2` de `borg diff`, mesuré : `ARCHIVE2` est lui aussi remplacé), `list`/`info` des
snapshots (`_indexsnap_incremental`, complet) et des statistiques ; `borgHelperWWW` importe `_borg_literal` de borgHelper (`/download/file`,
`/download/tar` : source unique, pas de copie). Les noms viennent soit de l'utilisateur (`-b`), soit de `borg list` : un
nom réel à accolades (`a{x}`) était lui aussi illisible. `delbkp` : `borg delete` d'une archive absente rend **code 0** et
`Archive <nom> not found (1/1).` (mesuré 1.2.6 ; les autres commandes : `does not exist`, code 2) — `_borg_says_archive_absent`
cherche l'une ou l'autre ligne avec le NOM exact (jamais `Repository … does not exist`) -> `[ERREUR] <nick> : archive absente du
dépôt : <nom>`, code 1, SANS `borg compact` mais AVEC le rapprochement des bases (`_cleanup_index_after_prune`, protégé comme après un
`borg delete` réussi : une archive supprimée hors borgHelper, encore dans les bases, en est retirée — décision de l'utilisateur).
Login : `-r` vide ou blanc refusé. Exemples des fiches : `_help_example_error` appelle `_cli_required(…, fs=False)` (sans le contrôle de
`-k`, qui dépend de la machine).
getopt en échec : commande lue par `_cli_guess_cmd` (dernier `-c`, options courtes groupées `-dcstats`/`-dc stats`) —
inconnue : « commande inconnue » ; connue : erreur de cette commande ; aucune : `[ERREUR] <message>` + aide globale. Même
règle pour un argument parasite. Messages de getopt en français (option inconnue, valeur attendue, sans valeur, ambiguë).

Codes : `-h` et `-H <connue>` 0 ; `-H` inconnu, erreur d'arguments, `-c` inconnu ou absent 2 (avant : 1 pour toute aide et
toute erreur d'arguments, getopt invalide et argument parasite compris — `usage()` sortait en 1 avant le `sys.exit(2)`).
borgHelperWWW : statut HTTP inchangé (tout code non nul hors 4 -> 400), corps avec `exitcode` 2 et le nouveau message ;
/repohistory et /archivehistory multi-nicks ne sont plus mis en cache (code 2, `[ERREUR]`).

Contrôles CodecSelfTest « aide : … » : table = `_CLI_OPTAB` + `_CLI_EARLY` (37 entrées depuis 1.0.208, chacune une fois dans `-h`, dans le
groupe d'un oracle fixe {commande -> groupe}, ⚡ exactement sur Prune, DelBkp, IdxPurge) ; options de chaque fiche = options
de la commande hors `-C -c -d -P` (longues comprises), chacune affichée, blocs Syntaxe et Description égaux à la table ;
2 à 4 exemples, chacun accepté par `_help_example_error` (getopt, `_cli_options`, `_cli_required` ou `_early_values_error`,
`-j` d'un seul nick) et affiché, avec des témoins refusés ; `-h`/`--help` (stdout, code 0, sept groupes dans l'ordre de
l'aperçu A, <= 60 lignes, <= 100 colonnes, renvoi `-H`) ; `-H` (stdout, casse, alias, ⚡) ; `-H` inconnu ou vide (liste
exacte des noms) ; sans `-c`, getopt sans `-c`, `-c` inconnu même avec `-Z` ou un argument, `-c ''` (rien créé) ; erreurs
d'arguments par `_cli_main` (forme exacte des lignes, code 2 : options obligatoires, refusées, réservées, getopt, `-dcstats`,
option longue ambiguë, argument parasite, Login, `-j` multi-nicks, `-N`/`-p`, DiffBkp, CodecSelfTest, PerfBench) ; avant
toute écriture (Login : rc identique à l'octet, avec et sans `-k` ; dossier de cache jamais créé ; DelBkp `-b lastweek`
accepté ; Login : `-n ALL`, liste, noms invalides, `-k` absent) ; DelBkp `-b` vide/blanc (CLI et bibliothèque, `BorgRunner.boex`
remplacé par un journal : aucun borg, aucun verrou) ; aucun chemin d'exemple en `/…` pour Search, DuIdx, IdxPurge, Restore,
LstBkpFls ; cas CodecSelfTest/PerfBench de `_hl_argerr` avec `codec_selftest`/`perf_bench` factices. Sortie vide : FAIL avec
diagnostic, jamais une exception.

---

## Fichiers de données

| Fichier | Contenu |
|---------|---------|
| `~/.borghelperrc` | Configuration des dépôts (INI) |
| `~/.cache/borghelper/<conf>-<nick>-cache.db` | Cache des appels `borg info/list` (SQLite) |
| `~/.cache/borghelper/<conf>-<nick>-diff.db` | Index des diffs, snapshots et stats d'archives (SQLite) — entièrement régénérable depuis le dépôt (1.0.139) |
| `~/.cache/borghelper/<conf>-<nick>-history.db` | Mesures NON régénérables (1.0.139) : `repo_stats`, `bkp_status`, `archive_measure`, `archive_chart` (1.0.140) — en clair, sans chemin ; **la seule base à sauvegarder** |
| `~/.cache/borghelper/<conf>-<repo_sanitisé>-priority.lock.<pid>` | Verrou prioritaire (1.0.145) : un fichier par processus `Bkp`/`Restore`/`Prune`/`DelBkp` — signal d'interruption pour `Index` sur le même dépôt ; l'ancien fichier unique `…-priority.lock` (sans `.<pid>`) est encore lu, jamais plus écrit |
| `~/.cache/borghelper/<conf>-<repo_sanitisé>-index-paused.lock` | Marqueur exclusif (1.0.141) : un seul `Index` en attente par dépôt |
| `~/.cache/borghelper/<conf>-<repo_sanitisé>-report-running.lock` | Lock PID posé par `Report` — met aussi un `Index` en pause |
| `~/.cache/borghelper/<conf>-<repo_sanitisé>-index-running.lock` | Lock PID exclusif tenu par `Index` pendant toutes ses phases (1.0.141) — `Bkp`/`Restore`/`Prune`/`DelBkp` attendent qu'il se mette en pause avant d'appeler borg |
| `~/.cache/borghelper/<conf>-<nick>-bkp.lock.<run_id>` | Marqueur de Bkp (1.0.183) : PID du Bkp, écrit par `backup()` (`set_bkp_marker`) avant le verrou prioritaire, retiré à sa toute fin (`clear_bkp_marker`, Index de fin compris) ; mort (Bkp tué) : retiré par le lecteur suivant (`bkp_markers` : Report, Status, `/access`). Report/Status y lisent le Bkp vivant (`_bkp_live`) ; empreinte du cache `/report?offline=true` de borgHelperWWW (1.31.3, `_bkp_markers_state` : nom et porteur) |
| `~/.cache/borghelper/<conf>-<nick>-bkp.lock.<run_id>.sans-suivi` | Trace « suivi bkp_status indisponible » (1.0.196) : écrite par `backup()` (`set_bkp_untracked`) quand `store_bkp_status_start` échoue ; retirée par `clear_bkp_marker` (avant le marqueur) et par `bkp_markers` si son marqueur est mort ou absent. Report/Status : Bkp en cours `sans_suivi` ; empreinte du cache `/report?offline=true` (borgHelperWWW 1.31.12 : son apparition recalcule la réponse) |
| `~/.cache/borghelper/<conf>-<nick>-index-pending.lock` | Flag (vide) posé par l'Index de fin de Bkp quand il est interrompu (`pause=False`), ou par un Index annulé — `Bkp` le détecte en fin d'exécution et relance `Index` complet ; depuis 1.0.141, un Index externe interrompu se met en pause et reprend seul |

- `<conf>` = basename sanitisé du fichier de configuration (ex : `borghelperrc` pour `~/.borghelperrc`)
- `<nick>` = identifiant du dépôt (ou valeur de `DB_NAME` si définie dans la section) — un fichier par dépôt
- Répertoire configurable via `CACHE_DIR` dans la section `[DEFAULT]` du borghelperrc

### Restes de dépôts disparus et de nicks retirés (1.0.160, story 23)

`cleanup_scan` (lecture seule, jamais `borg`) :
- **borg** (`_borg_leftovers`) : dossier personnel pwd de l'utilisateur (borg lancé par `boex` n'a ni `HOME` ni
  `BORG_BASE_DIR`), ou `BORGHELPERC_CLEANUP_HOME` (le selftest et le push selftest y mettent un dossier vide).
  Emplacement : `security/<id>/location`, sinon `previous_location` de `cache/<id>/config` (cache sans entrée de
  sécurité). Signalé si c'est un chemin absolu dont `stat` lève `FileNotFoundError`/`NotADirectoryError` (tout autre
  échec compte comme présent) et hors des `BORG_REPO` locaux du rc (`normpath` et `realpath`). Clés : 1re ligne
  `BORG_KEY <id>` des fichiers de `keys/`.
- **borgHelper** : fichiers de `CACHE_DIR` au préfixe du rc et de forme connue (`_BH_ORPHAN_RE` : bases et leurs
  `-wal`/`-shm`/`.rebuild`/`.vacuum_tmp.<pid>`, `index-last.json`, verrous) dont le nom ne commence par aucun
  `<prefix>-<clé>-` d'un nick actuel (clé : `get_db_nick`, nick nettoyé, `_repo_key`) ; verrou dont `_lock_holder`
  dit le porteur vivant : jamais.

`BorgCleanup` (seule voie de suppression, CLI, `-y` puis confirmation sur l'entrée standard, « oui » pour les clés et
historiques) revérifie chaque emplacement et chaque verrou avant de supprimer ; sans `--keys`, garde l'élément qui porte
l'emplacement d'un dépôt dont la clé est gardée (cache seul : son `config`). Tronc exact d'un fichier borgHelper : ce
qui précède le premier `-<forme connue>` (`web` ne protège pas `web-old`) ; un verrou vivant protège tout son tronc.
`_local_absent` : `stat` dans un fil, 2 s au plus. Selftest : `_rb_popen` enregistre chaque enfant (propre groupe),
`_rb_killtree` le retire du registre une fois son groupe vide, le `finally` global tue le reste ; SIGTERM/SIGHUP ->
`KeyboardInterrupt` pendant le selftest ; `BORGHELPERC_SELFTEST_SIGCHILD` : crochet de test (contrôle enfant long, dans
un selftest imbriqué seulement). `cleanup_summary` (nombres et tailles,
jamais de chemin) alimente la ligne finale de `Status`/`Report` (texte) et `GET /access` `borg_cleanup`
(borgHelperWWW, cache 5 min, admin seulement quand les groupes sont actifs).

**Ancien dépôt recréé au même chemin (1.0.161, story 24).** Emplacement local présent : `_repo_current_id` lit `id`
dans la section `[repository]` de `<emplacement>/config` (borg 1.2 : 64 hexadécimaux ; configparser, fil, 2 s ; tout
doute -> `None`). `_local_state` rend `absent`/`present`/`unknown` (stat sans réponse en 2 s : rien d'autre n'est lu,
entrée gardée). Id différent de celui de l'entrée : reste signalé (`recreated`, `current_id`), que l'emplacement soit
dans le rc ou non ; même id ou `None` : jamais. Absent et dans le rc : jamais (disque démonté), comme avant.
`borg_cleanup` relit l'id avant suppression (égal ou illisible : gardé). `cleanup_summary` : anciens ids hors des
comptes de la notice (`recreated` à part). Mesuré (borg 1.2.6, repokey) : un dépôt dont l'entrée et le cache ont été
retirés est rouvert sans erreur (`list`, `create` code 0), borg les recrée.

`plain` (1.0.161) : `security/<id>/key-type` vaut 2 (`none`), 6 ou 7 (`authenticated`) — mesuré sur borg 1.2.6 (3
repokey, 0 keyfile, 4/5 variantes blake2). Mesuré : entrée de sécurité d'un tel dépôt retirée -> `borg create` sans
terminal refuse (code 2) ; cache seul retiré -> code 0. D'où : l'entrée de sécurité est gardée comme une clé (ancre de
`keep_anchor` sans `--keys`, « oui » avec), puis hors notice (`_cleanup_kept_key`).

**Isolation des selftests (1.0.161, story 24).** `_audit_roots` (dossier personnel pwd et `HOME` : `.config/borg`,
`.cache/borg`, `.cache/borghelper`, `.borghelperrc` — jamais lu ; `XDG_CONFIG_HOME/borg`, `XDG_CACHE_HOME/borg` ;
dossiers borg de `BORG_BASE_DIR`, `BORG_*_DIR` ; racines de moins de deux niveaux, dossier du selftest et du script
écartés et affichés par le contrôle). `codec_selftest` pose `_audit_hook` (`sys.addaudithook` : `_AUDIT_EVENTS` —
`open`, `os.mkdir`, `os.listdir`, `os.scandir`, `sqlite3.connect` (URI `file:` décodée), `os.remove`, `os.rename`,
`os.rmdir`, `shutil.rmtree`, `os.chmod`, `os.chown`, `os.utime`, `os.truncate`, `os.link`, `os.symlink` ; 1er
argument seulement, les deux premiers pour renommage et liens ; aucune exception ne sort du crochet) vers
`<tmp>/audit.log` et transmet journal et racines (JSON) par `BORGHELPERC_SELFTEST_AUDIT` et
`BORGHELPERC_SELFTEST_AUDIT_ROOTS` ; un borgHelper chargé avec ces variables (CLI ou import) pose le même crochet au
chargement du module. Crochet posé une fois par processus (il ne se retire pas), inactif hors selftest ; selftest
imbriqué ou enfant : journal du selftest englobant. `_AUDIT_TLS.off` : écriture du journal et garde `_rb_home_leaks`
(lecture voulue des `security/<id>/location`). Témoins (`_audit_witness`) : sous chaque racine, un appel voué à
l'échec par évènement sur `<racine>/<_AUDIT_MARK>-<tag>/x` (parent inexistant, l'évènement partant avant l'appel) —
dans le processus et dans un enfant `-v` (`BORGHELPERC_SELFTEST_AUDIT_WITNESS` = jeton du contrôle) ; chaque couple
(évènement, racine) doit figurer au journal pour les deux. Mesure qui
l'a motivé : `strace -f` d'un run complet (1.0.160) — seul accès hors garde, `mkdir ~/.cache/borghelper` par
`_cli_rh_multi_rejected` (`_cli_main` dans le processus, rc sans `CACHE_DIR`), corrigé.

---

## Base de données `cache.db`

Cache des résultats `borg info` et `borg prune --dry-run`, invalidé automatiquement par `last_modified` du dépôt.

- Purge automatique après `DelBkp` et `Prune`
- Nettoyage manuel : `CacheClean`
- Un seul appel `borg info` par commande grâce au cache partagé (`last_modified`)

```mermaid
erDiagram
    db_meta {
        TEXT key PK "schema_version | borghelper_version"
        TEXT value
    }

    cachejsonboexlm {
        INTEGER id PK
        TEXT nom "nick ou nick:prune"
        TEXT lastmodified "last_modified du dépôt borg"
        TEXT details "JSON sérialisé"
    }
```

Contrainte : `UNIQUE(nom, lastmodified)`.

**Entrées :**
- `nom = nick` → résultat de `borg info --json --glob-archives`
- `nom = nick:prune` → liste des archives à pruner (dry-run)

---

## Base de données `diff.db`

Index des diffs inter-archives, snapshots du dernier état, métadonnées de taille et statistiques des fichiers exclus par les filtres d'indexation.

### Comportement WAL et auto-vacuum

- `PRAGMA journal_mode=WAL` : lectures non-bloquantes pendant les écritures (important pour les diff parallèles)
- `PRAGMA auto_vacuum=INCREMENTAL` : recupération progressive des pages supprimées
- `VACUUM` explicite après `Prune` pour récupérer l'espace immédiatement

### Tables

#### `db_meta`
Métadonnées de versionning du schéma — une ligne par clé.

| Clé | Valeur | Notes |
|-----|--------|-------|
| `schema_version` | entier (ex : `"1"`) | Incrémenté uniquement lors d'un changement de schéma |
| `borghelper_version` | chaîne (ex : `"1.0.41"`) | Écrite seulement par une version STRICTEMENT plus récente que la valeur stockée, ou si celle-ci est absente/illisible (Story 1.5 ; story 129, 1.0.222, voir ci-dessous) |

Au démarrage : si `schema_version` stockée > constante attendue (`DIFF_DB_SCHEMA_VERSION` / `CACHE_DB_SCHEMA_VERSION`) → erreur + exit. Indique que la DB a été créée par une version plus récente incompatible.

**`_check_set_meta()` n'écrit `db_meta` que si la valeur change (Story 1.5)** : avant, les deux lignes
(`schema_version`, `borghelper_version`) étaient réécrites (`INSERT OR REPLACE`) à **chaque** ouverture
de la DB, même sans le moindre changement — chaque appel `borgHelper` étant un sous-processus distinct,
la fermeture de la connexion SQLite déclenche un checkpoint WAL qui avance la date de modification du
fichier `.db` **même pour un appel en lecture pure**. Désormais, chaque ligne n'est réécrite que si sa
valeur stockée diffère réellement de la nouvelle (`schema_version` : seulement remontée à la version de base ;
`borghelper_version` : règle plus étroite depuis la story 129, voir le paragraphe suivant) (la valeur est de toute façon déjà lue pour la
comparaison `stored>schema_version`, aucun coût supplémentaire). Un appel en lecture qui ne modifie
aucune donnée laisse maintenant `cache.db`/`diff.db` bit-pour-bit inchangés, y compris leur date de
modification — condition nécessaire (avec le correctif `ensure_diff_db()` ci-dessous) pour que le
cache SQLite par périmètre de `borgHelperWWW` (Story 1.5, voir README.md) puisse jamais produire un
hit : sa clé d'invalidation inclut ces dates de modification, capturées **avant** l'appel `borgHelper`.

**`borghelper_version` : réécrite seulement par une version plus récente (story 129, 1.0.222)** : la règle de la Story 1.5
(`stored != Version`) réécrivait la valeur à chaque passage d'une version DIFFÉRENTE, plus ancienne comprise. Deux versions qui
lisent la même base en alternance (la CLI et le `borgHelper` de borgHelperWWW, pas mis à jour ensemble) l'écrivaient donc à
chaque fois — 20 alternances sur 20 mesurées (audit 2026-11-19, rapport §3.3 c) — ce qui avançait le mtime de `diff.db`/`cache.db`
et périmait le cache de réponses de WWW. `_check_set_meta` n'écrit plus que si `_version_newer(Version, stockée)` :

- comparaison numérique par composant, composants manquants = 0 (`1.0.99 < 1.0.100`, `1.0 = 1.0.0`), jamais par texte ; les espaces
  autour sont ignorés (` 1.0.300 ` = `1.0.300`) ;
- égale ou plus ancienne : rien n'est écrit, donc ni `INSERT`, ni verrou d'écriture pris (un lecteur n'attend plus `_READER_WRITE_WAIT`
  ce verrou pour cela) ; la base et son `-wal` restent bit-pour-bit et mtime inchangés ;
- stockée absente, `NULL`, vide ou illisible (pas `n.n.n` : suffixe `-dev`/`rc1`, préfixe `v`, texte, octets, composant vide) : écrite,
  comme avant ; version du programme illisible : jamais écrite, base neuve comprise (`Version` est une constante numérique) ;
- plus récente que la valeur stockée : écrite, attente et abandon d'un lecteur sur verrou tenu inchangés (`_reader_busy_skip`) ;
- `schema_version` et sa barrière ne sont pas concernés.

**Condition de l'effet.** L'alternance ne cesse que lorsque TOUTES les versions qui ouvrent la base portent cette règle, donc quand la
CLI ET le `borgHelper` de borgHelperWWW sont mis à jour. Une version d'avant la règle (`!=`) exécute son ancien code : elle réécrit sa
valeur à chaque passage, et la version munie de la règle réécrit la sienne au passage suivant (mesuré : le code de la story, numéroté
plus récent, contre le binaire 986cfe2 réel : 20 écritures sur 20).

Conséquence assumée (diagnostic) : `borghelper_version` n'est plus « la version qui a ouvert la base en dernier » mais « la plus récente
qui l'a ouverte, parmi les versions munies de la règle » (une version d'avant la règle y pose encore la sienne).

**Mesure** (base fabriquée dans un bac, 20 passages alternés ; empreinte = mtime, taille, sha256 des trois bases et des `-wal`). Le « courant »
est le code de la story (copie numérotée 1.0.222 pour la mesure) ; l'« ancien » est, selon la ligne, une COPIE du même code à `Version=1.0.200`
(une future version plus ancienne MUNIE de la règle : ce binaire n'a jamais existé) ou le vrai binaire d'avant (986cfe2, 1.0.220).
LstBkp, DuIdx, Status (`diff.db`) et CacheInfo (`cache.db`) : avant la règle, 19 écritures sur 20 (une par passage, sauf le premier, de la
version déjà stockée) ; deux versions munies de la règle : 1 sur 20 (premier passage de la plus récente) ; code de la story contre le
binaire réel d'avant : 20 sur 20. `history.db` n'est atteinte par aucune des commandes mesurées (RepoHistory, ArchiveHistory : 0 écriture
avant et après) : elle n'est couverte que par les contrôles de CodecSelfTest. Sorties : `_bmad-output/work/s129/mesure_complete.txt`.

#### `diff_index`
Stocke chaque événement de fichier entre deux archives consécutives.

- Peuplée par `Index` (via `borg diff`) et par `Bkp` (via `--list`)
- `change_type` : `added`, `removed`, `modified`, `C` (permissions/proprio), `B` (lien cassé), `T` (type changé)
- `size_before` / `size_after` : `NULL` selon le type de changement

**Source de vérité pour les chemins supprimés mais récupérables** (`TreeHist`/`TreeFind`, voir
Design Notes ci-dessous) : jamais `archive_snapshot_v`/`archive_snapshot`, purgées indépendamment
selon `IDX_SNAP_KEEP` (fenêtre glissante fixe, sans rapport avec l'existence réelle des archives),
alors qu'une ligne `diff_index` survivante référence toujours une archive encore restaurable
(le rapprochement `_reconcile_archives`, 1.0.140, ne la purge que quand l'archive ancienne ou nouvelle a disparu). Détection d'un
chemin « supprimé » : son événement `diff_index` le PLUS RÉCENT (`archive_new_date`/`id` max) a
un `change_type` de suppression (`_DIFF_REMOVED_TYPES` : `removed`, `removed directory|link|fifo|chrdev|blkdev`)
— un chemin réajouté depuis n'est jamais marqué. **Type réel depuis 1.0.126** : `borg diff --json-lines` (1.2) qualifie
tout ce qui n'est pas un fichier ordinaire par un suffixe (`removed directory`, `removed link`, `removed fifo`…,
vérifié sur un dépôt de test), conservé tel quel dans `change_type` par `parse_diff_line_json()` ;
`_diff_entry_type(change_type, size_before)` en tire le type borg (`-`/`d`/`l`/`p`/`c`/`b`, clés de
`_TREEHIST_GENRES`) — aucune colonne `type` n'est nécessaire, et les lignes déjà indexées en bénéficient sans
réindexation. Avant 1.0.126, seul `change_type='removed'` (fichier ordinaire) était reconnu : répertoires, liens et
fifos supprimés n'apparaissaient **pas du tout** dans `TreeHist`/`TreeFind`, et `removed fifo|chrdev|blkdev`
manquaient à `_DIFF_REMOVED_TYPES` (entrée jamais retirée du snapshot incrémental). Repli conservé : `removed` sans
taille -> répertoire (lignes anciennes/synthétiques ; borg donne toujours une taille à un fichier supprimé). Sockets :
non archivées par borg. Coût (mesuré en 1.0.135, jeu PerfBench 250k) : à la racine, la détection des supprimés de
`TreeFind` représentait ~1,0 s sur ~1,3 s (fenêtrage `ROW_NUMBER() OVER (PARTITION BY path …)` sur tout
`diff_index`). Remplacée par « suppression sans événement plus récent pour ce chemin » (`NOT EXISTS` corrélé sur
`idx_diff_nick_path`, départage par `id` à date égale) : mêmes lignes (12 281, vérifié), requête ~970 → ~360 ms ;
`TreeFind *.log` racine 1,18 → 0,60 s en clair, 1,24 → 0,85 s en chiffré (le reste, en chiffré, est le décodage
des chemins du snapshot, nécessaire pour tester le nom). Sorties identiques à la version précédente (48 cas,
clair/chiffré/dépôt de test).

#### `diff_indexed_pairs`
Sentinelle d'idempotence pour les diffs — une ligne par paire (archive_old, archive_new) indexée.  
Empêche de ré-indexer une paire déjà traitée. Purge des lignes orphelines par `Prune`.

#### `snapshot_file`
Une ligne par **version** d'un chemin (1.0.164, schéma 11, story 27) : chemin + taille, mtime, type, droits et
propriétaire. Une version est partagée par toutes les archives où elle est identique (égalité `IS`, `NULL` compris) et
n'est jamais modifiée sur place : une archive ancienne garde ses propres valeurs (avant : `UNIQUE(nick, path)`, une ligne
par chemin mise à jour par chaque snapshot — l'archive ancienne montrait l'état actuel). Plus de contrainte d'unicité ;
index `(nick, path)` gardé. Écriture par `_snap_link_versions` (insertion si absente, puis liaison).  
`type` : code borg (`{type}` de `borg list --format`) — `d` répertoire, `-` fichier, `l` lien symbolique,
`p` fifo, `s` socket, `b`/`c` périphérique bloc/caractère.  
`mode` : droits unix ls-style (`{mode}` de `borg list --format`, ex. `drwxr-xr-x`).  
`owner` : propriétaire construit depuis `{user}:{group} ({uid}:{gid})` de `borg list --format` (ex.
`root:root (0:0)`).  
`NULL` pour les lignes écrites avant l'ajout de ces colonnes (migrations `ALTER TABLE` automatiques dans
`ensure_diff_db()`, ré-indexer pour peupler). Utilisées par `TreeHist` pour les colonnes « genre »/« droits »/« propriétaire ».  
`link` (1.0.211) : nom principal STOCKÉ (même codec que `path`) d'une version `h` (second nom d'un lien physique), NULL
sinon ; index partiels `idx_snapfile_hlink` et `idx_snapfile_hltarget` — voir « Liens physiques par inode ».

#### `archive_snapshot`
Table mince : associe une archive à ses fichiers via `file_id → snapshot_file.id`.  
Réduit la duplication des chaînes de chemin quand le même fichier apparaît dans plusieurs archives consécutives.

#### `archive_snapshot_indexed`
Sentinelle d'idempotence pour les snapshots — une ligne par archive dont le snapshot est complet.  
`gen` (1.0.211, revue 88-3 row 36) : génération, tirée du compteur `db_meta` `snap_gen` par les déclencheurs
`trg_snapgen_*` à chaque écriture de sentinelle (le compteur avance aussi à chaque suppression) — empreinte des valeurs
gardées `diff_pair_hl`, jamais réutilisée.

#### `archive_stats`
Métadonnées de taille par archive (original, compressé, dédupliqué, nfiles, durée).  
Peuplée par `Bkp` (depuis le JSON borg) et par `Index` (via `borg info --json`).  
Utilisée par `Report -o` pour produire un rapport complet sans aucun appel borg.

#### `diff_excluded_stats`
Agrégat des fichiers filtrés par `IDX_INCLUDE`/`IDX_EXCLUDE` lors de l'indexation des diffs, et des entrées retirées par `IdxPurge` (1.0.154, ajoutées aux lignes existantes).  
Une ligne par (nick, archive_old, archive_new, change_type) : `file_count` + `total_size`.  
Peuplée par `Index` et `Bkp` (taille non disponible pour `Bkp` car `--list` ne retourne pas les tailles).  
Permet de savoir combien de fichiers ont été intentionnellement exclus de l'index et quelle taille ils représentent.  
Écrits dans la transaction de leur paire et seulement si cette écriture a créé la paire (`INSERT OR IGNORE`, `rowcount==1`) :
Index (`_index_diffs` ; 1.0.201 : avant, réécrits même pour une paire déjà là) et DiffBkp (1.0.201 : `store_diff_entries(…,
exclu=…)` ; avant, `store_excluded_diff_stats` à part, même après un échec de la paire), et retirés avec elle
(purges forcées, `DIFF_KEEP`, rapprochement). Exclus
**orphelins** (1.0.201, story 79, D199) : la purge `DIFF_KEEP` d'avant 1.0.140 oubliait les exclus de la paire retirée ; les
lecteurs (Report, ArchiveHistory, `_diff_stats_for_nick`, IdxTop — total « Exclus » et « Inchangés par archive ») les
agrègent sans jointure sur `diff_indexed_pairs` -> comptage partiel au lieu de `null` ; DiffTop lit les exclus de la paire
demandée (`-b <paire purgée>` : ses exclus orphelins affichés). Corrigés au prochain Index. `_drop_orphan_exclusions(nick, db_path)`, appelée par `_index_pass` juste après
`_reconcile_archives` (toutes les natures, NOIDX compris ; base servie) : `SELECT 1 … NOT EXISTS (paire) LIMIT 1` (lecture
bornée par cette petite table, aucune écriture s'il n'y a rien), sinon `BEGIN IMMEDIATE`, `DELETE` de ces lignes (relues sous
verrou) ; connexion ouverte avec `timeout=_READER_WRITE_WAIT` (2 s au plus, ouverture comprise) et `create_file=False` (base
disparue entre-temps : 0, muet, jamais recréée — règle de la story 78). Erreur (`_RECONCILE_ERRORS`) : `[WARN]`, nouvel essai au prochain Index, jamais l'échec de l'Index.
Lecteurs inchangés : jamais de retrait hors Index.

#### `snap_excluded_stats`
Agrégat des fichiers filtrés lors de l'indexation du snapshot de la dernière archive.  
Une ligne par (nick, archive) : `file_count` + `total_size`.  
Peuplée par `IndexSnap` (`-S`) et en fin d'`Index` normal.

#### `repo_stats`

> **1.0.139 : déplacée dans `history.db`** (voir « Base de données `history.db` »). Règles d'écriture, de lecture et
> de rétention inchangées ; seul l'emplacement change.

Statistiques globales du dépôt borg dans le temps (niveau cache, pas par archive) — historique, une
ligne par événement (`id INTEGER PRIMARY KEY AUTOINCREMENT`, jamais écrasée).  
Colonnes : `id`, `nick`, `op` (`'bkp'|'prune'|'index'`), `unique_csize` (taille dédupliquée totale du dépôt),
`total_size`, `total_csize`, `updated_at`, `before_unique_csize` (1.0.231, story 101 : `unique_csize` du dépôt mesuré par `borg info --json` **avant**
`borg prune`, sous le verrou de priorité, sur la ligne `op='prune'` seulement ; NULL = inconnu — autres opérations, lignes d'avant, mesure d'avant en échec
(`[WARN]`, Prune inchangé) ; gain du Prune = `before_unique_csize − unique_csize`). Ajout pur par introspection (`_REPO_STATS_ADDED_COLS`, `ensure_history_db`, sous verrou
`BEGIN IMMEDIATE`) : `HISTORY_DB_SCHEMA_VERSION` inchangée ; un binaire d'avant sur une base neuve n'insère que les colonnes qu'il connaît.  
Peuplée par `Bkp` (`op='bkp'`, depuis `cache.stats` du JSON `borg create --json`, zéro appel borg
supplémentaire) et par `Prune` réel (`op='prune'`, appel léger `borg info --json` fait **après**
`compact --cleanup-commits` — l'étape qui libère réellement l'espace, jamais juste après `prune --stats`,
sinon le delta serait faux/quasi nul ; rien n'est écrit en `--dry-run`), et par `Index` (`op='index'`,
1.0.114, `_refresh_chart_stats` : `borg info --json` du dépôt, métadonnées seulement, ligne ajoutée
**uniquement si** `(unique_csize,total_size,total_csize)` diffère de la dernière — un `Bkp` relance Index
juste après avoir écrit sa propre ligne, identique : pas de doublon).  
`_refresh_chart_stats` complète aussi `archive_stats` (archives sans ligne, `borg info --json
--glob-archives` lancé seulement s'il en manque ; `-F` : toutes) — logique auparavant en fin d'`index()`,
désormais appelée aussi quand `index()` sort tôt (`NOIDX=1`, moins de 2 archives), erreurs `borg info`
signalées au lieu d'être avalées. ⚠️ `deduplicated_size` d'une archive rattrapée ainsi = taille unique
à l'archive au moment de l'Index (`borg info`), pas la donnée ajoutée à sa création (`borg create
--stats`) ; `NOIDX=1` n'empêche plus `index()` de consulter borg (liste + info), et respecte désormais
le verrou prioritaire (Bkp/Restore en cours → Index annulé, sans poser `index_pending`).  
**Correctif 1.0.114 — faux « indexation interrompue »** : le `finally` de la boucle des diffs faisait
`interrupted_event.set()` pour arrêter le thread de surveillance, puis `if interrupted_event.is_set()`
concluait à une interruption — **tout** Index ayant traité au moins une paire renvoyait 1, posait
`index_pending` (le Bkp suivant relançait un Index complet, lui-même « interrompu ») et n'atteignait
jamais `archive_stats`/`indexsnap`/`DIFF_KEEP`. Événement dédié `monitor_stop` pour l'arrêt normal ;
`interrupted_event` ne signale plus qu'une vraie opération prioritaire (vérifié : Index avec paires →
code 0, pas de `index_pending` ; verrou prioritaire posé pendant les diffs → arrêt + `index_pending`).  
`get_repo_stats()` lit la dernière mesure par nick (`ORDER BY updated_at DESC, id DESC LIMIT 1` depuis story 106 ; jamais un
`SELECT` nu sans ordre — `updated_at` est à résolution seconde et peut collisionner entre deux événements rapprochés : l'`id`
départage). Avant, `ORDER BY id DESC` seul : une ligne recopiée tard par la migration vers `history.db` (écrite par un ancien
binaire après `done`) a un id plus grand qu'une mesure plus récente, et Report affichait une taille ancienne (report 87a) — même
ordre que Storage (`get_storage_measures`). Tri par texte sûr : `updated_at` de `repo_stats` n'a qu'un format (`datetime('now')`,
UTC naïf `YYYY-MM-DD HH:MM:SS`, à l'écriture comme à la copie de migration) ; l'ISO avec `T` est celui de `bkp_status`, une autre
table. Index `(nick, id)` inchangé : l'ordre par date trie les lignes du nick (bornées par la rétention).  
Purge par ancienneté à chaque écriture (même transaction que l'`INSERT`) : lignes plus vieilles que
`STATS_RETENTION_MONTHS` (`.borghelperrc`, 13 mois par défaut, surchargeable par nick) — **sauf la plus récente d'entre
elles** (1.0.192, story 67 ; la plus récente par `updated_at`, `id` en départage depuis story 106) : `DELETE … WHERE nick=? AND
updated_at < borne AND id <> (SELECT id … même condition ORDER BY updated_at DESC, id DESC LIMIT 1)`, une seule instruction (un seul `'now'`). Juste après une écriture, au plus une
mesure hors fenêtre par nick ; une rétention abaissée (ou le temps qui passe) peut en laisser plusieurs jusqu'à l'écriture
suivante — `RepoHistory -j` rend alors la plus récente par date avant la borne (la même que celle que la purge garde). C'est la mesure de base (`baseline`) qui chiffre
le gain d'un Prune ouvrant la fenêtre.  
Utilisée par `Report -o` pour alimenter la colonne `taille` sans appel borg (dernière mesure par date, tout `op`
confondu).
**Limite (story 106)** : le tri par date dépend de l'horloge système. Une ligne écrite avec une horloge en avance reste « la dernière »
(et n'est jamais purgée : elle n'est pas `< borne`) tant que le temps ne l'a pas rattrapée ; avec une horloge en retard, la nouvelle
mesure est ignorée par `get_repo_stats` (Report `-o` affiche alors la valeur figée ; `_refresh_repo_point`, qui la compare, écrit une ligne
`index` à chaque Index). Même limite que Storage ; l'ancien tri par id n'en dépendait pas. Non filtré (ignorer les lignes `updated_at >
datetime('now')` serait un choix à valider).  
Seules des valeurs brutes renvoyées par borg sont persistées — aucune métrique dérivée (dédup, gain
Prune) : ces calculs se font à la lecture (graphiques `borgHelperWWW`, hors périmètre de ce schéma).

**Exposition JSON (Story 2, spec-charts-evolution-sauvegardes).** `RepoHistory -j` (commande CLI) /
`GET /repohistory?nick=<nick>` (route `borgHelperWWW`, RBAC niveau lecture) exposent l'historique
complet, colonnes brutes, ordonné par `updated_at` croissant, `id` en départage (story 106 ; avant : `id`) : `{'borghelper_version','nick','rows':[{'id',
'op','unique_csize','total_size','total_csize','updated_at'},...]}`. Gabarit exact de `IdxTop -j` :
lecture bornée à `STATS_RETENTION_MONTHS` (1.0.127) : borne `SELECT datetime('now','-N months')` calculée une fois
(1.0.192), puis deux requêtes — `rows` : `SELECT id,op,… FROM repo_stats WHERE nick=? AND updated_at >= ? ORDER BY updated_at, id` ;
`baseline` : `… AND updated_at < ? ORDER BY updated_at DESC, id DESC LIMIT 1` (story 106 ; avant : `ORDER BY id DESC`) —, un seul nick à la fois (`nick=a,b`
ou `ALL` sur plusieurs nicks rejeté en erreur d'arguments, code 2 depuis 1.0.206), `{'error':...}` (jamais une exception) si
`diff.db` n'existe pas encore. Depuis 1.0.192 (story 67) : clé `baseline` en plus, hors `rows` — ligne la plus récente
(`updated_at`, `id` en départage depuis story 106) avant la borne (même forme qu'une ligne, `null` sinon) ; `rows` (`>=`) et `baseline` (`<`) comparent la même borne :
jamais une même ligne dans les deux. `updated_at` est en UTC (`datetime('now')`), `archive_date` en heure locale (borg) : l'UI
(1.24.0) lit chacun explicitement. `archive_stats` a son pendant symétrique : `ArchiveHistory -j` /
`GET /archivehistory?nick=<nick>`, même `SELECT` que `prep_report_from_db()` (`archive,archive_date,
duration,original_size,compressed_size,deduplicated_size,nfiles FROM archive_stats WHERE nick=? ORDER BY
archive_date`). Aucune métrique dérivée dans ces deux commandes/routes — colonnes brutes uniquement, le
calcul (gain Prune, % dédup) reste pour le rendu graphique (Story 3, hors périmètre ici).

### Vue `archive_snapshot_v`

```sql
CREATE VIEW archive_snapshot_v AS
    SELECT s.nick, s.archive, s.archive_date, sf.path, sf.size, sf.mtime, sf.type, sf.mode, sf.owner
    FROM archive_snapshot s
    JOIN snapshot_file sf ON sf.id = s.file_id;
```

Utilisée par `Search`, `FileHist`, `DuIdx`, `Restore` — expose la jointure de façon transparente.

**Recréation conditionnelle, pas systématique (Story 1.5)** : `ensure_diff_db()` exécutait avant
`DROP VIEW IF EXISTS archive_snapshot_v` + `CREATE VIEW archive_snapshot_v AS ...`
**inconditionnellement**, à chaque appel — un DDL qui, comme les écritures `db_meta` ci-dessus, avance
la date de modification de `diff.db` même sans le moindre changement de données. Désormais, ce bloc ne
s'exécute que si la vue n'existe pas déjà (`SELECT name FROM sqlite_master WHERE type='view' AND
name='archive_snapshot_v'` — un simple contrôle d'existence, jamais une comparaison textuelle du SQL
stocké, qui serait fragile face au reformatage propre de SQLite). Une future évolution du `SELECT` de
cette vue devra passer par une migration explicite gated sur `DIFF_DB_SCHEMA_VERSION` (voir
[Migration de schéma](#migration-de-schéma) ci-dessous), comme `_migrate_archive_snapshot` — ce
correctif ne réduit donc pas la garantie d'auto-réparation existante, il l'aligne sur la convention de
migration versionnée déjà suivie par le reste du schéma. Ce correctif est le second des deux
nécessaires (avec `_check_set_meta()` ci-dessus) pour que le cache SQLite par périmètre de
`borgHelperWWW` (Story 1.5) puisse produire un hit en pratique.

**Définition comparée (1.0.131 / borgHelperWWW 1.26.6)** — remplace le simple contrôle d'existence :
`_ARCHIVE_SNAPSHOT_V_SQL` est la définition de référence (source unique) ; `_archive_view_state(conn)` compare le texte
que SQLite stocke **verbatim** dans `sqlite_master.sql` (pas de reformatage : la crainte ci-dessus était infondée),
espaces et casse normalisés (`_sql_norm`) → `ok` | `absent` | `mismatch` | `newer` (schéma de la base > code : rien
à comparer, jamais touchée). `ensure_diff_db` recrée la vue (transaction `_executescript_atomic`) seulement sur
`absent`/`mismatch` : le mtime n'avance toujours pas quand rien ne change (vérifié), et une évolution du `SELECT`
s'applique désormais d'elle-même aux bases existantes. borgHelperWWW, qui tourne en continu, refait le contrôle au
démarrage puis toutes les `BORGHELPERWWW_SCHEMA_CHECK_INTERVAL` secondes (3600 par défaut, min. 60) via
`_schema_watch_pass` (watcher) : `archive_view_check(repair=True)` par nick ; **jamais de réparation si borgHelper a
été mis à jour sur disque depuis le démarrage** (`_borghelper_disk_version` ≠ version en mémoire : le code chargé est
périmé, il réécrirait une définition plus récente avec l'ancienne) — `[WARN] … redémarrer borgHelperWWW` une seule
fois par cause.

### Schéma complet

> Schéma d'avant 1.0.139 : `repo_stats`, `bkp_status` et les colonnes C/E d'`archive_stats` sont depuis dans `history.db`.


```mermaid
erDiagram
    db_meta {
        TEXT key PK "schema_version | borghelper_version"
        TEXT value
    }

    diff_index {
        INTEGER id PK
        TEXT nick
        TEXT archive_old
        TEXT archive_new
        TEXT archive_new_date "ISO datetime"
        TEXT change_type "added|removed|modified|<type> directory|link|…|ctime|mtime|mode (borg diff) ; C|B|T avant 1.0.117"
        TEXT path
        INTEGER size_before "NULL si added"
        INTEGER size_after "NULL si removed"
        TEXT indexed_at
    }

    diff_indexed_pairs {
        INTEGER id PK
        TEXT nick
        TEXT archive_old
        TEXT archive_new "UNIQUE(nick,archive_old,archive_new)"
        INTEGER entry_count
        TEXT indexed_at
    }

    snapshot_file {
        INTEGER id PK
        TEXT nick
        TEXT path "une ligne par version (1.0.164)"
        INTEGER size
        TEXT mtime "ISO datetime"
        TEXT type "code borg d/-/l/p/s/b/c, NULL si non réindexé"
        TEXT mode "ls-style ex. drwxr-xr-x, NULL si non réindexé"
        TEXT owner "user:group (uid:gid), NULL si non réindexé"
        TEXT link "1.0.211, nom principal stocké d'une version h"
    }

    archive_snapshot {
        TEXT nick "PK partielle"
        TEXT archive "PK partielle"
        TEXT archive_date
        INTEGER file_id FK
    }

    archive_snapshot_indexed {
        TEXT nick "UNIQUE(nick, archive)"
        TEXT archive
        INTEGER entry_count
        TEXT indexed_at
        INTEGER gen "1.0.211, déclencheurs trg_snapgen_*"
    }

    archive_stats {
        TEXT nick PK
        TEXT archive PK
        TEXT archive_date
        REAL duration
        INTEGER original_size
        INTEGER compressed_size
        INTEGER deduplicated_size
        INTEGER nfiles
        TEXT comment "1.0.229 : commentaire de l'archive (borgHelper run <id>), ajout pur"
    }

    diff_excluded_stats {
        TEXT nick PK
        TEXT archive_old PK
        TEXT archive_new PK
        TEXT change_type PK
        INTEGER file_count
        INTEGER total_size
    }

    snap_excluded_stats {
        TEXT nick PK
        TEXT archive PK
        INTEGER file_count
        INTEGER total_size
    }

    repo_stats {
        INTEGER id PK "AUTOINCREMENT"
        TEXT nick
        TEXT op "bkp|prune"
        INTEGER unique_csize
        INTEGER total_size
        INTEGER total_csize
        TEXT updated_at
        INTEGER before_unique_csize "1.0.231 : mesure avant borg prune (op=prune)"
    }

    repo_archive {
        TEXT repo_key PK "history.db (1.0.229) : _repo_key(repo_id)"
        TEXT archive PK
        TEXT archive_time
        TEXT comment
        INTEGER original_size "NULL = non mesurée"
        INTEGER compressed_size
        INTEGER deduplicated_size
        INTEGER nfiles
        TEXT seen_at "première vue (remise à jour si l'archive est remplacée)"
        TEXT archive_end "{end} du relevé"
        TEXT measure_failed_at "dernier échec de borg info"
        TEXT covered_at "trouvée couverte par un GLOB_ARCH du rc (24 h)"
    }

    repo_scan {
        TEXT repo_key PK
        TEXT scanned_at
    }

    snapshot_file ||--o{ archive_snapshot : "file_id → id"
```

### Indexes

| Table | Index | Colonnes | Requête cible |
|-------|-------|----------|---------------|
| `diff_index` | `idx_diff_nick_path` | `(nick, path)` | Search, FileHist |
| `diff_index` | `idx_diff_nick_archive` | `(nick, archive_new)` | DiffBkp, Report |
| `diff_index` | `idx_diff_nick_newtype` | `(nick, archive_new, change_type)` | stats Report |
| `diff_index` | `idx_diff_nick_date` | `(nick, archive_new_date)` | filtres plage `-b`/`-B` |
| `diff_indexed_pairs` | `idx_pairs_nick` | `(nick)` | suppressions Prune |
| `snapshot_file` | `idx_snapfile_nick_path` | `(nick, path)` | version existante / lookup |
| `archive_snapshot` | `idx_snap_nick_archive` | `(nick, archive)` | suppressions Prune |
| `archive_stats` | `idx_astats_nick` | `(nick)` | Report -o, suppressions Prune |
| `diff_excluded_stats` | `idx_exclu_nick_arch` | `(nick, archive_new)` | consultation stats exclus |
| `repo_stats` | `idx_rstats_nick` | `(nick, id)` | get_repo_stats (dernière mesure par nick, par date), purge par ancienneté |

---

## Base de données `history.db` (1.0.139)

Mesures prises au Bkp (ou au Prune) qu'aucun appel borg ne redonne ensuite — chantier « reconstruction progressive »,
story 2, spine AD-7/AD-8. Une base par nick (`<conf>-<nick>-history.db`, même nom que `diff.db`), en clair (aucune
colonne de chemin d'archive — 1.0.209 : `storage_space.label` peut porter le point de montage d'un dépôt local —, jamais d'`enc_header`), `0600`, WAL, ouverte sans nick (`_open_db(..., nick=None)` : ni codec ni
avertissement « base non chiffrée »). `DbStatus` l'affiche `plain (aucun chemin, jamais chiffrée)`.

| Table | Contenu | Écrivains | Rétention |
|---|---|---|---|
| `repo_stats` | historique des tailles du dépôt (`op` bkp/prune/index) | Bkp, Prune, refresh d'Index | `STATS_RETENTION_MONTHS` |
| `bkp_status` | cycle de vie des Bkp (watcher push, `Status`) ; `result` : `success`, `error`, `absent` (1.0.217 : Bkp tiré, client injoignable — ni échec ni succès) ou `NULL` (en cours) | Bkp seul ; réclamations CAS du watcher | `STATS_RETENTION_MONTHS` |
| `archive_measure` | par `(nick, archive, archive_date)` : taille dédupliquée à la création, C/E ; `borg_version`, `borg_server_version` (1.0.165 : colonnes ajoutées par introspection dans `ensure_history_db`, ajout pur ; un lecteur d'une base pas encore rouverte en écriture lit `NULL`) ; `reconciled` INTEGER (1.0.187, même ajout : 1 = archive d'un Bkp tué rapprochée, ligne SANS mesure — ni taille ni C/E —, `archive_date=''`) | Bkp ; `reconciled` : rapprochement d'un Bkp tué (`_reconcile_killed_bkp`, Index ou début du Bkp suivant) | tant que l'archive existe dans le dépôt (retirée par le rapprochement, après figeage ; jamais pour une archive seulement hors `GLOB_ARCH`, 1.0.146) |
| `archive_chart` (1.0.140) | par `(nick, archive, archive_date)` : ligne de graphique figée (`_CHART_FIELDS` + `gone`) | rapprochement de la base servie, `DIFF_KEEP` | `STATS_RETENTION_MONTHS`, que l'archive existe ou non |
| `storage_space` (1.0.209) | place du DÉPÔT du nick à la fin d'un Bkp : `storage_id` (sha256 de l'étiquette fusionnée, 24 car.), `label` (cette étiquette : `user@hôte`, nom `STORAGE`, `local <montage>` — jamais un chemin d'archive), `repo_key` (sha256 du repo_id : chemin résolu, sinon écrit), `repo_wkey` (sha256 du chemin ÉCRIT, `~` non développé : Storage et Report retrouvent la mesure sans résoudre), `source` (`df_local`, `df_ssh`, `declared`, `unknown`), `free`, `size`, `used` (système de fichiers ou `STORAGE_SIZE`, bornés par le quota), `used_repos` (taille des dépôts du stockage), `growth_per_month` (jamais exposée), `quota` (dépôt de cette machine), `reason` (sources écartées, sans chemin), `measured_at` UTC | Bkp (`_storage_measure`) | `STATS_RETENTION_MONTHS` (la plus récente gardée) |
| `repo_archive` (1.0.229) | relevé du dépôt ENTIER par `(repo_key, archive)` : `archive_time`, `comment`, `covered_at` (trouvée couverte par un GLOB_ARCH du rc, 24 h), `archive_end` (`{end}`), `measure_failed_at` (dernier échec de `borg info` : jamais tentées d'abord, puis l'échec le plus ancien), `original_size`/`compressed_size`/`deduplicated_size`/`nfiles` (NULL = non mesurée ; mesurées seulement pour les archives hors de tout `GLOB_ARCH` du rc sur ce dépôt), `seen_at` (première vue de la ligne, remise à jour quand l'archive est remplacée) | Index (`_repo_survey`) | retirée quand elle quitte un relevé réussi |
| `repo_scan` (1.0.229) | `repo_key`, `scanned_at` (UTC) du dernier relevé réussi | Index (`_repo_survey`) | — |

Relevé du dépôt (1.0.229, story 123a) : `repo_archive` et `repo_scan` sont des ajouts purs (`CREATE TABLE IF NOT EXISTS` dans `_HISTORY_SCHEMA`, `HISTORY_DB_SCHEMA_VERSION` reste 1), rangés dans la `history.db` de CHAQUE nick indexé
(pas de base par dépôt) : la page Dépôt (123b) fusionne par `repo_key` et prend le `repo_scan.scanned_at` le plus récent. `repo_key` = `_repo_key(repo_id)` avec `_storage_of(cfg, resolve=realpath)` : un dépôt local non résolu par `Storage` (délai, df bloqué) peut avoir une autre empreinte (rkey = wkey).
`_repo_survey` (appelé par `index()` via `_index_survey_step`, APRÈS le travail propre du nick et jamais sur un fantôme ; sous `-t` sauté si l'échéance est atteinte, repris à l'appel suivant ; NOIDX compris : ces données sont celles de la page Dépôt, indépendantes de l'index de chemins) : UN `borg list --json --format '{comment}{end}'` sans motif par appel d'`index()` — un `borg list` de plus pour tout nick : la liste initiale d'un nick sans filtre et celle du nettoyage après Prune/DelBkp restent au manifeste seul, comme avant 1.0.229 ; la liste formatée du rapprochement d'un nick filtré (`_repo_archive_names(plan)`, seulement quand une archive a quitté la liste filtrée) est gardée dans `plan['repo_list']` et reprise par le relevé ; si elle échoue, le relevé ne la retente pas ; flags `survey_*` et liste remis à zéro à une pause (relevé relu à la reprise) -> `store_repo_survey` (une transaction : insère, met à jour en gardant les tailles tant que `archive_time` est identique, retire les absentes, pose `repo_scan`) ; `fill_archive_comments` (`archive_stats.comment IS NULL` du nick seulement) ; puis, si `measure` (jamais en Index ciblé/fin de Bkp : retour avant tout périmètre), `repo_unmeasured` -> périmètre (`_repo_survey_scope`) seulement s'il reste des archives candidates : nicks du MÊME rc sur ce dépôt énumérés comme `-n ALL`, motifs `GLOB_ARCH` lus par `_glob_matcher` (marqueurs `{hostname}`… via `_BorgMarks`, puis fnmatch sensible à la casse du motif TEL QUEL : mesuré sur borg 1.2.6, `sh:`/`fm:`/`re:` sont des motifs littéraux, `work/s123/glob_semantics.txt` ; borg 1.4 non mesuré) ; marqueur instable/inconnu, nick sans filtre, frère à `cfgread` None, dépôt du nick indexé à `{…}`, identité d'un autre nick illisible (résolveur chronométré de Storage : montage bloqué, tunnel non résolu) : couvre tout. Archives trouvées couvertes : `covered_at` (24 h : plus candidates ni périmètre recalculé). Tailles reprises de la `history.db` d'un autre nick du rc sur le même dépôt (`repo_sizes_of`) avant tout `borg info ::<_borg_literal(nom)>`, au plus `_REPO_MEASURE_MAX` (20) par appel ; jamais tentées d'abord, puis l'échec le plus ancien, un échec de moins de 24 h n'étant pas retenté (`measure_failed_at`) ; réponse sans `original_size` = échec noté (rien écrit), borg tué non compté, bilan imprimé dans tous les cas. Archive d'un nick d'un AUTRE rc sur le même dépôt : mesurée (accepté) ; deux Index parallèles peuvent mesurer deux fois les mêmes archives (« une fois par rc » vaut pour des Index successifs). Échec du relevé : avertissement, rien retiré (cas vide = tout garder), Index inchangé. Nettoyage après Prune/DelBkp : `drop_repo_archives`.
`archive_stats.comment` (diff.db, 1.0.229) : colonne ajoutée sous verrou (`_add_columns_locked`, écrivain seulement) ; `store_archive_stats(..., comment=)` ne l'écrase jamais par NULL ; lecteurs : colonne absente tolérée.

Page Dépôt en lecture (borgHelper 1.0.234, borgHelperWWW 1.43.0, UI 1.35.0, story 123b) :
- **Lecture** (`Depot`, `BorgHelper._depot_collect`) : aucune écriture, jamais borg ni df. Identité de chaque nick du rc : `_own_repo_key` (realpath seul) — la clé du relevé ; un nick d'identité illisible
  (`wild`) couvre tout. Par dépôt : `bh.db.repo_survey_read(nick, repo_key)` dans la `history.db` de CHAQUE nick du rc qui le porte (une connexion : `repo_scan`, `repo_archive`, dernière `repo_stats`) ;
  relevé retenu = celui du `scanned_at` le plus récent, archives absentes de CE relevé retirées (revue 123a #34), tailles manquantes reprises d'une autre copie à `archive_time` égal. Mesures d'un nick
  (`_depot_own`, une connexion de plus) : `archive_stats` + `archive_measure` (dédupliquée à la création) + `_diff_stats_for_nick`, SANS la borne de 13 mois d'`ArchiveHistory` ; `DbKeyError` « passphrase
  absente » -> `state: encrypted` (aucune exception, aucune mesure), toute autre erreur -> `state: error`. `-N` borne les lectures de `diff.db` : seul le coût des nicks lisibles est payé.
- **Fusion et classement** (`borgHelperWWW._repo_build`) : un `Depot` par rc servi (mode -C : un ; mode dossier : tous, même sans nick lisible — leurs nicks comptent pour « admin de tous »),
  réunis par `repo_key` : relevé le plus récent de tous les rc, tailles et mesures reprises d'une autre copie à `archive_time` égal, couverture recalculée avec les `pattern` de TOUS les nicks de
  TOUS les rc (`fnmatch.fnmatchcase`, comme `_glob_matcher`) — l'archive d'un rc plus ancien n'est jamais « sans nick » à tort. « Sans nick » = couverte par aucun nick, aucun `wild`, aucun rc muet.
- **Droits** : lecteur = niveau >= 1 (`_storage_nicks`, accès direct par périmètre compris) ; une archive est listée si un nick LISIBLE dont la base n'est pas `encrypted` la couvre ; admin du dépôt
  (décision 22) = niveau 3 sur TOUS les nicks du dépôt de tous les rc (`_cfgread_rc` + `_effective_level`, jamais nommés), `GROUPS_HEADER` absent : tout le monde ; totaux (décision 23) = l'appelant
  lit TOUS les nicks du dépôt (`_storage_live`, ratio de la `repo_stats` la plus récente). Un doute (rc muet, délai, droits illisibles) refuse admin et totaux. Le journal du serveur reçoit le détail
  (jamais la réponse) ; la réponse ne porte ni stderr de l'enfant, ni nick illisible, ni son nombre. Jamais en cache (`no-store`) : la réponse est celle de l'appelant.
- **Doute** : un nick du dépôt dont la `history.db` est illisible (`survey_error`) vaut un rc muet (ni admin, ni totaux, ni « sans nick », `errors['*']`) ; un `Storage` des totaux en erreur (df, base, rc) : totaux refusés,
  jamais partiels. Le `Storage` des totaux lance `df` et un second borgHelper (coût dit ci-dessous). `wild` (nick d'identité illisible, sous `-n ALL` : jamais une erreur) n'empêche NI admin NI totaux (choix gardé : sans identité,
  il ne peut avoir de données sur ce dépôt) ; la date du relevé (`scanned_at`) est une propriété du DÉPÔT (le relevé le plus récent d'un nick quelconque), jamais celle d'un nick.
- **Coût** : pour les totaux (lecteur de tous les nicks), un `Storage -j` de plus — second borgHelper et `df` local — ; lecture SQLite de N archives par rc + `diff.db` de chaque nick lisible (`_diff_stats_for_nick`, poste coûteux) à chaque requête, tri/filtre/pagination en mémoire côté WWW (mesure : `work/s123/mesure-123b.md`).


Schéma : `storage_space` (1.0.209) est un ajout pur (`CREATE TABLE IF NOT EXISTS`, créée sur une base existante à sa prochaine
ouverture par `ensure_history_db`) — `HISTORY_DB_SCHEMA_VERSION` reste 1 (comme `archive_chart`) ; lecteurs : table absente =
aucune mesure (`_sqlite_missing`).

- **Lecture** : `history_path(nick)` / `_hist(nick)` ouvrent d'abord `diff.db` (`ensure_diff_db`, sans la créer), ce
  qui migre une base antérieure ; une lecture ne crée jamais `history.db` (fichier absent = aucune mesure : `[]`,
  `None`, `{}`). Les mesures sont lues par une requête à part et fusionnées en Python (jamais d'`ATTACH`, qui
  créerait le fichier). `ArchiveHistory -j` et `Report -o` affichent la taille dédupliquée **mesurée** si elle existe,
  sinon celle d'`archive_stats` (`borg info`) — sorties identiques à avant la migration.
- **Migration automatique** (`_migrate_to_history`, appelée par `ensure_diff_db` à chaque ouverture, détectée par la
  présence des tables ou de C/E non `NULL`) : le verrou d'écriture de `diff.db` (`BEGIN IMMEDIATE`) est tenu de bout
  en bout et l'état relu sous ce verrou — aucun écrivain ne peut écrire entre la copie et le retrait, et un processus
  arrivé en second voit la migration faite (revue : sans cela, « no such table » pris pour une corruption). Ordre des
  verrous : `diff.db` puis `history.db`. Étape 1, copie + marqueur `migrated_from_diff='copied'` dans une transaction
  de `history.db` ; étape 2, `DROP TABLE repo_stats/bkp_status` et `ALTER TABLE archive_stats DROP COLUMN` des C/E
  (SQLite < 3.35 : colonnes vidées, donc plus jamais détectées), puis marqueur `done`. Tuée entre les deux : la relance
  ne fait que l'étape 2. Une `diff.db` d'un schéma plus récent n'est jamais touchée. Une erreur de `history.db` pendant
  la migration n'invite jamais à supprimer `diff.db` (elle porte encore les seules copies).
  Tables réapparues après `done` (un binaire antérieur les recrée : son `ensure_diff_db` exécute le schéma avant de
  refuser la version, et Bkp avale ce refus) : lignes recopiées (`repo_stats` sans imposer d'id), puis retirées. Base
  `migrating` (DbEncrypt/DbDecrypt en cours) : rien. Mesures par archive reprises seulement pour les lignes dont C/E
  n'est pas `NULL` (seule preuve d'un Bkp, ≥ 1.0.117) ; `archive_stats.deduplicated_size` reste dans `diff.db`.
  `bkp_status` (1.0.201, story 79, D207, revues 2 et 4), à **chaque** copie (première migration, recopie après `done` ou
  trace du retrait) : `start_notified_at` NULL copié = `started_at` pour les lignes **finies** (`finished_at` non NULL) — un
  Bkp fini ne donne jamais de « début » ; ligne non finie : NULL gardé (Bkp peut-être encore en cours sous un binaire
  d'avant, début à notifier). Sans cela, une base touchée par l'ancien palier 7 (colonne ajoutée, lignes NULL) donnait au
  watcher une rafale de « débuts » pour d'anciens Bkp. Valeur déjà posée : copiée telle quelle. Couvert : une `diff.db`
  touchée pas encore migrée ; non couvert : une base déjà migrée (les NULL sont déjà dans `history.db`, jamais réécrits).
  Divergence connue (reportée) : le remplissage du palier 7 (colonne ajoutée) marque TOUTES les lignes déjà notifiées, Bkp encore en cours compris, alors que la copie vers `history.db` garde NULL pour une ligne non finie.
  Migration lancée par un **lecteur** (1.0.201, story 79, D206 ; `ensure_diff_db(create=False)` avec la sonde des
  lecteurs, `_migrate_to_history(…, reader=True)`) : `history.db` attendue `_READER_WRITE_WAIT` (2 s) au plus à chaque
  ouverture — schéma (`ensure_history_db(…, reader=True)` : occupée -> `OperationalError` levée, jamais `_db_schema_fail`),
  copie (`BEGIN IMMEDIATE`) et étape `done` ; occupée : `ROLLBACK` des deux bases, l'erreur remonte à `ensure_diff_db` ->
  `_reader_busy_skip` (`diff.db` lue telle quelle, `_reader_skipped` : pas de nouvel essai ni de nouvel avertissement pendant
  60 s dans ce processus), migration à une ouverture suivante. Avant : 60 s puis « DB occupée » (`sys.exit`, Report en code
  2). « Migration des mesures vers … » n'est affiché qu'après le `COMMIT` de la copie. Écrivains (`create=True` ;
  `history_path(writer=True)` : `create=False` mais sonde 60 s) : inchangés (60 s).
  Avertissement (décision A de l'utilisateur ; `_reader_migration_warn`, revue) : un lecteur qui abandonne sur une base
  occupée — `history.db` (schéma, copie) ou `diff.db` (palier d'ajout de colonnes, `BEGIN IMMEDIATE` de la migration) —
  alors que des mesures attendent leur migration (`_hist_pending`, base d'un schéma pas plus récent) écrit sur stderr
  « `[WARN] <base>: mesures d'avant 1.0.139 pas encore migrées (<history.db|diff.db> occupée) — réponse sans elles, migration à
  la prochaine ouverture` » (texte `_MIGR_PENDING_TXT`, importé par borgHelperWWW : `_never_cache`). `<base>` : nom tiré du
  fichier `<conf>-<base>-diff.db` — le nick, ou `DB_NAME` pour une base partagée. Rien en attente (base récente, réparation
  du marqueur) ou schéma plus récent que le code : muet. Code de sortie inchangé. Lecteur seulement (même prédicat que
  `reader=`) : `history_path(writer=True)` (Bkp, Prune), qui ouvre aussi `diff.db` en `create=False` (2 s, inchangé), reste
  muet comme avant.
  Marqueur resté à `copied` (étape `done` en échec, ou processus tué après le retrait) : `diff.db` n'a plus rien à migrer
  mais n'a jamais été tamponnée (version < 10) -> `copied` passé à `done` (1.0.201, revue story 79), par la même fonction que
  l'étape `done` (`_mark_done`) : `history.db` ouverte sans création (disparue : rien) ; lecteur et base occupée : rien,
  erreur levée (`diff.db` non tamponnée : nouvel essai à l'ouverture suivante, muet) ; autre erreur : `_db_schema_fail` sur
  `history.db` (« DB corrompue », données NON régénérables), comme la copie — sauf réparation par un lecteur (revue 4) :
  sautée en silence, trace gardée (réparation cosmétique ; l'accès réel du lecteur à `history.db` dira le problème). Gardes
  d'abord (revue 4) : `diff.db` d'un schéma plus récent que le code (lu sans coût) ou `migrating` (en-tête lu seulement s'il y
  a quelque chose à réparer ou à migrer) : jamais touchée, réparation comprise. Seul ce cas lit `history.db` quand rien n'est à
  migrer : base récente (version >= 10) ou neuve (sans version) : aucune ouverture. `history.db` sans `db_meta` (fichier de 0
  octet) : rien à réparer, muet.
  Trace du retrait (revue 3 story 79) : clé `hist_tables_dropped` (`_HIST_DROPPED_KEY`) écrite dans `db_meta` de `diff.db`
  dans la transaction même du `DROP`, effacée (validée aussitôt) une fois `done` posé — elle ne vit qu'entre le retrait et
  `done`. Marqueur `copied` + trace : retrait fait, `done` jamais posé ; des tables présentes ont été recréées depuis par un
  binaire d'avant -> recopiées comme après `done` (`repo_stats` sans id imposé, le reste en `INSERT OR IGNORE`). Avant :
  copie sautée (« déjà copiée ») puis `DROP` — lignes de l'ancien binaire perdues. `copied` sans trace (tué avant le
  retrait) : rien recopié, aucun doublon. Sans rien à migrer, la trace déclenche aussi la réparation de `copied` (comme une
  version < 10), puis est effacée.
- **Version** : `DIFF_DB_SCHEMA_VERSION` et `DIFF_DB_BASE_SCHEMA_VERSION` passent à 10 (aussi pour les bases en
  clair) : un binaire d'avant refuse une `diff.db` migrée dès qu'il passe par `ensure_diff_db` (Bkp, Index, Report…) ;
  ses lectures directes (`RepoHistory`) répondent « no such table » sans rien écrire. Retour arrière : restaurer une
  copie de `diff.db` faite avant la migration — les mesures écrites depuis dans `history.db` (tailles, suivi des Bkp,
  C/E) sont alors perdues pour cette ancienne version.
- **Limites connues** : une taille dédupliquée reprise comme « mesurée » (lignes avec C/E) a pu être écrasée avant
  1.0.139 par un rattrapage `Index -F` (valeur `borg info`, même C/E conservés) — indiscernable, affichage inchangé.
  Des lignes écrites par un binaire d'avant pendant la migration elle-même peuvent se perdre : arrêter les anciens
  processus (Bkp, borgHelperWWW) avant de mettre à jour.
- **Emplacement et sauvegarde** : `history.db` est dans `CACHE_DIR` (par défaut `~/.cache/borghelper`, souvent exclu
  des sauvegardes). Pour la sauvegarder sans perdre les écritures récentes du WAL, en faire une copie cohérente :
  `python3 -c 'import sqlite3,sys; sqlite3.connect(sys.argv[1]).execute("VACUUM INTO ?",(sys.argv[2],))' <history.db> <copie>`.
- **Lecteurs** : `history_path` absorbe la sortie d'`ensure_diff_db` (base occupée/corrompue, message déjà affiché) —
  un lecteur de mesures (`Status -n ALL`…) continue sur `history.db` telle quelle. Mesures par archive recherchées par
  `(archive, archive_date)` puis par nom seul s'il est unique (date formatée autrement dans une `archive_stats`
  reconstruite). `RepoHistory` sert `history.db` même si `diff.db` a été supprimée. Purge des mesures au nettoyage
  après Prune, aussi pour un nick `NOIDX` ou sans `diff.db`, jamais sur une liste d'archives vide.
- **Cache par périmètre** de borgHelperWWW : la clé inclut la date de modification de `history.db`.
- Vérifié : `CodecSelfTest` (migration, reprise après kill, trois processus concurrents, ancien binaire refusé, tables
  recréées par un ancien binaire, `diff.db` jetée puis reconstruite, lecture sans historique, base chiffrée,
  base `migrating`) ; parité des sorties `RepoHistory -j`, `ArchiveHistory -j`, `Report -o -j` entre 1.0.138 et
  1.0.139 sur des bases construites par de vrais Bkp/Prune (en clair et chiffrée).

**Lignes de graphique figées (1.0.140, story 3, AD-7 amendé)** — les graphiques par archive doivent couvrir
`STATS_RETENTION_MONTHS` même quand les archives vivent moins longtemps. `_reconcile_archives` fige, **avant** de
purger : pour chaque archive disparue, sa ligne telle qu'`ArchiveHistory` l'affichait (`archive_stats`, comptages de
`_diff_stats_for_nick`, mesure prioritaire pour la taille dédupliquée et C/E), `gone=1` ; pour chaque archive restante
dont la paire entrante part, ses seuls comptages, `gone=0`. `_diff_keep_purge` fige de même les comptages des paires
qu'il retire. `freeze_archive_chart` : upsert `COALESCE(nouvelle, ancienne)` (une valeur figée n'est jamais écrasée
par `NULL`), `gone=MAX(...)`, puis purge des lignes plus vieilles que la rétention ; ligne sans date ignorée.
`ArchiveHistory` : archives présentes (valeur vivante non nulle, sinon figée ; correspondance `(archive, date)` puis
nom unique) + lignes `gone` absentes d'`archive_stats`, triées par date, champ `pruned`. `Report`, `TreeHist`,
`FileHist` et la restauration ne lisent jamais `archive_chart`. Table ajoutée par `CREATE TABLE IF NOT EXISTS` :
`HISTORY_DB_SCHEMA_VERSION` reste 1.

### Rapprochement de la liste des archives (1.0.140, story 3, AD-9)

`_reconcile_archives(nick, db_path, current, repo=None, deferred=None)` — appelé par `index()` juste après `borg list`
(avant les branches `NOIDX` et « moins de 2 archives » ; un `borg list` du dépôt entier en plus seulement si une archive
manque à la liste filtrée, étape 4) et par `_cleanup_index_after_prune` (Prune et DelBkp : `borg list` + rapprochement +
`_vacuum_db` seulement si des lignes sont parties). Jamais de compactage depuis Index.

1. Archives connues (`_known_archives`) : petites tables lues entières (`archive_stats`, `archive_snapshot_indexed`,
   `snap_excluded_stats`, `diff_indexed_pairs` et `diff_excluded_stats` des deux côtés) + `diff_index.archive_new` et
   `archive_snapshot.archive` par **saut d'index** (CTE récursive de `MIN` successifs sur `(nick, archive_new)` /
   `(nick, archive)` : un accès par archive, jamais un balayage) + noms d'`archive_measure`.
2. Liste vide : rien retiré, avertissement si la base connaît des archives. Aucune disparue et balayage déjà fait :
   retour sans aucune écriture.
3. `priority.lock` d'un autre processus : reporté (un Bkp démarré après `borg list` ferait passer sa nouvelle archive
   pour disparue ; Prune tient le verrou lui-même, l'Index de fin de Bkp passe après l'avoir relâché).
4. Périmètre (1.0.146, story 9 R6) : `repo=` (`_repo_archive_names`) est `None` pour un nick sans filtre (`current`
   vaut le dépôt entier, aucun appel), sinon un callable → noms du dépôt entier (`borg list --json` sans `glob_args`,
   sous la demande d'arrêt de l'Index), `False` si tué, `None` si en échec → reporté, rien retiré. Appelé seulement si
   une archive manque. `gone ∩ dépôt` = hors motif (autre machine) : purgées de `diff.db` avec les autres (étape 6),
   **aucune écriture dans `history.db`** (ni ligne figée, ni héritière — balayage compris —, ni mesure). Hors motif
   connue seulement par ses mesures (Bkp de ce nick exclu par le motif) : mesures gardées, message dédié, `borg list`
   complet refait à chaque passe. `gone − dépôt` = disparues : étapes 5 et 6 complètes. Fantôme : purge seule.
5. Figeage (`archive_chart`, voir plus haut) des seules disparues ; un échec (`sqlite3.Error`) arrête tout, rien n'est purgé.
6. Purge dans une transaction `diff.db` : table temporaire `_gone`, lignes `diff_index` retirées **par paire** (index
   `(nick, archive_new)` : jamais de balayage sur `archive_old`, sans index), puis paires, snapshots, stats, exclus,
   orphelins de `snapshot_file` si des snapshots sont partis. Puis mesures, par liste explicite des disparues (jamais
   `NOT IN` la liste : la mesure d'un Bkp écrite après `borg list` survit).
   Interrompue après le figeage : rejouée au passage suivant, sans doublon (clé primaire d'`archive_chart`).
7. Balayage unique par base (`db_meta.reconcile_sweep`) : lignes `diff_index` héritées sans paire dont une archive a
   disparu (l'ancien nettoyage ne testait qu'`archive_new` : paire retirée, lignes restées). Leurs comptages sont figés
   pour l'archive restante avant retrait. Seul balayage complet de `diff_index`, une fois ; une `diff.db` reconstruite
   le refait (rapide, base neuve). Drapeau par nick (`reconcile_sweep:<nick>`) : plusieurs nicks peuvent partager une
   `diff.db` (`DB_NAME`).

Paramètre `deferred=` (1.0.202, story 80, D200) : liste facultative qui reçoit une raison par rapprochement **reporté**,
rien retiré faute d'information — base servie occupée par un autre processus, opération prioritaire en cours, `borg list`
du dépôt entier en échec ou interrompu, figeage des lignes de graphique en échec. Raisons : `occupée` (`_db_busy` à la
sonde, à la lecture des archives connues ou aux lectures du figeage ; même sans disparue : état inconnu), `priorité`,
`dépôt`, `figeage`.
- `history.db` illisible ou corrompue (décision A de l'utilisateur) : `freeze_archive_chart` en échec (`SystemExit` de
  `_db_schema_fail` compris) -> `figeage`, pas de bascule tant qu'elle n'est pas réparée ; les valeurs des disparues
  restent dans la base servie. Toute erreur de l'écriture de `history.db` reporte, occupée ou non.
- Base servie illisible, corrompue ou chiffrée sans clé, à n'importe quelle lecture (sonde, archives connues, lectures
  du figeage) : jamais reporté, bascule permise — la reconstruction la remplace, un nouvel essai n'y retrouverait rien.
- Jamais non plus : purge interrompue (lignes de graphique déjà figées), « rien à retirer », liste vide, fantôme.

Seule `_index_pass` la passe (`plan['reconcile_deferred']`, remis à chaque passe) ; Prune et DelBkp : inchangés.

Changement de `GLOB_ARCH` : les archives hors du nouveau motif sont traitées comme disparues (figées puis retirées).
Erreurs (`_RECONCILE_ERRORS` : SQLite, codec — base chiffrée sans clé, mode changé par `DbEncrypt` —, `SystemExit` de
`history.db` illisible) : message, rien retiré, Index continue. Retour : lignes retirées de `diff.db` (le nettoyage
après Prune ne compacte que si ce nombre est non nul). `DIFF_KEEP` passe après le refresh des statistiques (dates
nécessaires au figeage au premier Index d'un dépôt).

## Flux d'indexation

### `Bkp` (indexation automatique)

```
set_priority_lock(nick)                                  → <repo>-priority.lock.<pid> (1.0.145)
    ↓
borg create --json --stats --list --filter CE --show-version   (1.0.117 : --list limité aux statuts C/E ;
                                                                1.0.165 : --show-version)
    ↓
_bkp_file_status() sur stderr → C (modifié pendant la sauvegarde) / E (erreur de lecture)
    → [WARN] résumé stderr + borgHelper_backup_warnings (JSON stdout)
_show_version_of(stderr) → version du borg qui a créé l'archive (logger borg.output.show-version ; distant SSH_REMFO :
    borg de la machine sauvegardée) — borg n'enregistre aucune version ailleurs (mesuré, 1.2.6)
_bkp_server_version() → borg qui a reçu les données (ne lève jamais : appelée avant les mesures non régénérables) :
    tunnel inverse (preBorg) vers cette machine (_remfo_target_local) = `<BORG_REMOTE_PATH|borg> --version` local, vers
    une autre : None ; dépôt ssh direct = `<BORG_RSH|ssh> [-o BatchMode=yes -o ControlMaster=no -o ControlPath=none]
    [-p port] hôte <BORG_REMOTE_PATH|borg> --version` ; dépôt local (chemin, file://) = créateur. Environnement de boex
    (_borg_child_env : clés borg du rc, PATH, LC_ALL, BORG_EXIT_CODES=legacy — en ssh direct, reçu par le client ssh local,
    pas par le `borg --version` distant, en code 0 dans les deux modes), stdin fermé, start_new_session (sans terminal), _BORG_VERSION_TIMEOUT 15 s puis
    killpg + _MEI de son groupe retirés (1.0.180 : relevés par processus, plus par listing), décodage tolérant. _version_from_output : « borg… X.Y » ou réponse de borg serve
    lancé par une clé à commande forcée (« Borg X.Y: Got connection close… », mesuré). Sans numéro, code 0 : None en
    silence ; échec : [WARN], jamais d'échec ; JSON stdout borgHelper_borg_versions {archive, server}
    ↓
store_archive_stats(nick, archive_new, ...)              → diff.db archive_stats (régénérable)
store_archive_measure(nick, archive_new, date, dédup, C, E, borg_version, borg_server_version) → history.db archive_measure
store_repo_stats(nick, 'bkp', ...)                       → history.db repo_stats
    ↓
clear_priority_lock(nick)                                → son fichier supprimé (Bkp terminé ; ceux des autres restent)
    ↓
index(nick, target_archive=archive_new, set_pending=False) → borg diff réel de la nouvelle paire,
                                                           puis indexsnap (incrémental sur CE diff)
    (première archive : indexsnap seul, snapshot complet)
_pair_file_counts()                                      → borgHelper_file_counts du JSON stdout
    ↓
si index-pending.lock présent → clear + index(nick, set_pending=False)  ← reprise Index externe interrompu
    ↓
finally: clear_priority_lock(nick)                       → no-op (déjà supprimé)
```

**Correctif 1.0.116 — Bkp n'indexe plus depuis `borg create --list`.** Les statuts de `--list` ne
décrivent pas un diff : `d` = répertoire (mappé à `removed` par l'ancien `_BKP_STATUS_MAP` — chaque
répertoire marqué supprimé à chaque Bkp), `C` = fichier modifié PENDANT la sauvegarde (pas un changement
de droits), et aucun fichier supprimé n'y figure. La paire, marquée indexée, était ensuite recalculée
par `index(target_archive=…)` (purge + `borg diff`), mais `indexsnap()` tournait **avant**, sur ces
fausses données : snapshot incrémental privé de tous ses répertoires, fichiers réellement supprimés
conservés, snapshot marqué fait (jamais recalculé), erreur propagée aux snapshots suivants (clonés).
Désormais : `borg create` sans `--list`, `index(target_archive)` d'abord, snapshot ensuite.
`_bkp_parse_list`/`_bkp_is_list_entry`/`_BKP_STATUS_MAP` supprimés. Même version :
`_DIFF_ADDED_TYPES`/`_DIFF_REMOVED_TYPES` (`added|removed` + `directory`/`link`) appliqués par
`_indexsnap_incremental` (un répertoire supprimé restait dans le snapshot) et par
`_diff_stats_for_nick` (comptés ajoutés/supprimés au lieu de modifiés — colonne « Modifs » de Report et
graphique des fichiers modifiés). Réparation des snapshots existants : `Index -S -F` (reconstruit le
dernier snapshot par `borg list` complet ; les suivants repartent de lui). Vérifié sur un dépôt de test
(fichier ajouté/modifié/supprimé, répertoire ajouté/supprimé) : diff, snapshot et compteurs exacts.

**Changement de type d'entrée (1.0.163, story 26).** borg diff ne signale un fichier devenu lien, répertoire ou fifo (ou
l'inverse) que par `mode` avec `old_mode`/`new_mode` (mesuré, borg 1.2.6). `parse_diff_entries_json` (Index et DiffBkp,
entrées indexées comme exclues) le scinde en deux entrées, `removed[ <type>]` puis `added[ <type>]` (fichier : taille 0,
inconnue), d'après le 1er caractère des modes ; même type (chmod d'un répertoire) ou type inconnu : `mode` tel quel.
Le `mode` est cherché dans toute la liste des changements : borg range `owner` avant `mode` (mesuré). `snapshot_file`
était alors une ligne par chemin mise à jour sur place (`INSERT OR REPLACE` changeait l'id et les snapshots plus anciens
perdaient le chemin) ; depuis 1.0.164, une ligne par version (voir `snapshot_file`). FileHist/TreeHist trient à date égale
par `id` (retrait avant ajout).
Comptes de Report, snapshot incrémental (retrait puis ajout avec `borg list` : nouveau type) et TreeHist suivent sans
autre changement ; avant, le snapshot gardait l'ancien type. Paires indexées avant : inchangées (`Index -F`).

**Chemins sauvegardés (1.0.163, story 26).** Borg local (`preBorg` absent, sans `SSH_REMFO`) : `_bkp_roots` — absente ou vide :
`/` ; valeur qui désigne telle quelle un chemin existant : gardée entière (rc d'avant) ; sinon `shlex.split` ;
illisible : erreur. Après `store_bkp_status_start` : chemin absent (`_local_state`, accès refusé ou délai = présent) :
`[WARN]` et `borgHelper_missing_roots` dans le JSON ; erreur ou aucun présent : `store_bkp_status_finish('error')`, alerte
`bkp_error`, code 2 (mesuré : borg aurait créé l'archive des autres chemins, code 1 ; ou une archive vide). Borg distant :
la valeur passe telle quelle en un argument (ssh la transmet au shell distant, qui la découpe) — comme avant.

**Comptes en fichiers ordinaires (1.0.162, story 25).** `_diff_stats_for_nick` compte `added`/`removed`/`modified`
sur les types exacts de fichiers ordinaires (`added` ; `removed` avec taille, `COUNT(size_before)` ; `modified`) et,
pour les exclus, les mêmes types (`removed` compté en entier). Répertoires, liens, fifo et entrées `ctime`/`mtime`/`mode`
(mesuré, borg 1.2.6 : un répertoire dont le contenu change donne `ctime`+`mtime`) hors comptes ; tailles `*_sz` par
familles, inchangées. Source unique de Report (`_fmt_stats` ×2), d'ArchiveHistory et du figeage (`archive_chart`) ;
lignes figées avant 1.0.162 gardées. `prev_nf = nfiles − added + removed` retombe sur le `nfiles` de l'archive
précédente (contrôle sur vrai borg). IdxPurge range un `removed` sans taille (ligne ancienne ou synthétique : un
répertoire) parmi les exclus sous `removed directory` (`_XCT`) : les exclus n'ont pas de taille par ligne, et les
comptes de Report restent inchangés par la purge.

**Liens physiques par inode (1.0.211, story 88, D204, décisions 1-7, revues 88, 88-2 et 88-3).** Mesuré (borg 1.2.6) : `nfiles`
compte un fichier par inode ; `borg list` marque les noms suivants d'un mode `h…`, de taille 0, avec `linktarget` = le nom
principal ; `borg diff` donne une ligne par nom ; un nom ajouté ou retiré d'un inode donne `modified` (+0/−0) aux autres.
**Snapshot** : colonne `snapshot_file.link` (nom principal d'une version `h`, chemin STOCKÉ comme `path`, `_path_stored`),
lue par `_SNAP_LIST_FMT` (`… {path}{NUL}{linktarget}{NUL}{NL}`, complet et incrémental — `--rebuild` et `_index_old_snaps`
passent par `indexsnap`) ; enregistrements recollés puis coupés sur NUL + fin de ligne (`_snap_list_records`, revue 88-3
row 39 : une cible de lien symbolique ou un chemin avec saut de ligne ne crée plus de ligne fantôme ; sortie sans NUL, borg
simulé : lignes telles quelles) ; elle fait partie de l'identité d'une version (`_SNAPFILE_MATCH`) : un nom principal changé
(promotion) est une nouvelle version, l'incrémental relit tout nom changé et clone les autres avec leur `link`. Version
`h` **non résolue** — son `link` ne mène à aucune version non `h` liée à la même archive (`_HL_RESOLVED` : index
`idx_snapfile_nick_path` puis clé primaire d'`archive_snapshot`, row 32) : snapshot d'avant 1.0.211, ou version réutilisée
par un binaire plus ancien (son `_SNAPFILE_MATCH` ignore la colonne : `link` périmé après `rm a; ln b c`) — incertaine ;
l'auto-réparation (même prédicat) refait une fois le dernier snapshot en complet — **une fois par archive** (revue 88-3
row 42) : jamais depuis un snapshot écrit par 1.0.211 (marqueur `db_meta` `snap_hl:<nick>:<archive>` = génération de sa
sentinelle, posé par `_snap_hl_mark` dans la transaction de la sentinelle, complet ou incrémental ; une sentinelle refaite
par un autre binaire a une autre génération ; marqueurs des snapshots disparus retirés par la passe d'écrivain), et jamais
pour un nom principal hors du périmètre indexé (`_idx_path_ok` faux : IDX_INCLUDE/IDX_EXCLUDE, jamais dans le snapshot —
incertain, sans réparation possible) ; message propre (« second nom de lien physique sans nom principal… »). Les anciens
restent incertains jusqu'à leur sortie de rétention ou `Index --rebuild`. Colonne, index partiels
`idx_snapfile_hlink ON snapshot_file(nick, path, link) WHERE substr(mode,1,1)='h' OR mode IS NULL` et `idx_snapfile_hltarget
ON snapshot_file(nick, link) WHERE substr(mode,1,1)='h'` (`_HL_INDEX2`, nom principal d'une version `h`), génération des
snapshots (`archive_snapshot_indexed.gen`, voir Valeurs gardées) : ajoutés par un **écrivain** seulement
(`ensure_diff_db(create=True)` : Index, Bkp, indexsnap, DbEncrypt…), sous `BEGIN IMMEDIATE`, version de schéma relue (base
plus récente : jamais touchée) — ajouts purs, `DIFF_DB_SCHEMA_VERSION` inchangée ; mesuré : 0,15 à 0,27 s sur une base de
1 Go. Lecteurs sans colonne : liens inconnus (`~`).
**Comptes** (`_hl_adjust(conn, nick, archives|pair|restrict)`) : lignes de `diff_index` dont le chemin a, dans le
snapshot présent de l'une des **deux archives de la paire**, une version `h` ou sans mode, ou est le nom principal d'une
version `h` liée (`_HL_TARGET`, sondé seulement pour une version non `h`) — préfiltre par l'index partiel sur tout le nick,
puis ces versions de la paire seules (row 33 : la valeur, `pair_h` et `unk_*` compris, ne dépend que des entrées de son
empreinte) ; jamais toutes les lignes. Clé d'inode d'un nom
dans une archive (version liée à l'archive, snapshot présent = sentinelle seule) : son chemin s'il est maître, son nom
principal s'il est `h`. Agrégation SQL par paire et clé (un groupe = un inode) ; les noms dont la clé change (promotion,
nouveau maître, `ln -f`, déduplication, lien cassé) relient les groupes par union-find (sans eux : chemin direct). Par
composante : ajoutés max(0, Kn−Ka), supprimés max(0, Ka−Kn), modifiés min(Ka, Kn, inodes nouveaux portant une ligne
modifiée) ; nom principal sans ligne dans la paire = inchangé s'il a une version dans chaque archive (snapshot présent ;
absent : supposé), sinon incertain et son nœud ignoré (row 37 : nom principal exclu par IDX/IdxPurge puis supprimé, second
nom promu — jamais un ajouté fantôme). Rend l'écart par nom − par inode (`added`, `modified`, `modified_m` exact pour
IdxTop/DiffTop, `removed`), `unk_am`/`unk_r` (ligne inconnue, comptée par nom : snapshot absent, nom absent d'un snapshot
présent — row 38 —, mode NULL, `h` non résolue ; snapshot absent : décidé par la paire seule, `has()` — `unk_am` si elle a
des ajouts ou modifications (nouvelle archive absente) ou des modifications (ancienne absente), `unk_r` si elle a des
suppressions) et `pair_h` (lien vu sur un chemin de la paire, dans le snapshot de l'une de ses deux archives), plus
`nick_h` (relu, jamais gardé). Paires : `diff_indexed_pairs` et orphelines (archive nouvelle de `diff_index` sans
paire, par l'index `(nick, archive_new)`). « ~ » (`_hl_uncertain`, décision 4, rows 16 et 20) : inconnu ET (`pair_h`, ou
snapshot d'une archive de la paire absent (`snap_miss`, sentinelle lue en direct par `_hl_get`, jamais gardée) et `nick_h`
(revue 88-3 row 41, décision 4 à la lettre — la restriction de la row 33 ne vaut que pour les snapshots présents), ou
`nick_h` et ajoutés − supprimés ≠ nfiles nouveau − nfiles ancien, une seule paire, nfiles connus) ; dépôt sans lien :
jamais. Report : `unk_am` ou `unk_r` ; IdxTop/DiffTop (« Inchangés ») : `unk_am`. Consommateurs : `_diff_stats_for_nick`
(Report live et hors ligne, ArchiveHistory, figeage, `_chart_counts` ; clé `approx`, `files_approx` d'ArchiveHistory et
d'`archive_chart`, colonne ajoutée sous verrou, `HISTORY_DB_SCHEMA_VERSION` inchangée), `idxtop` et `difftop` (jumeaux,
une connexion et une transaction de lecture chacun ; erreur SQLite de `_hl_get` : lignes gardées, par nom, erreur dite,
`~` seulement si un lien physique est connu — `_hl_link_known`, row 40).
`_read_tx` : pas de BEGIN dans une transaction ouverte (base en mode vide) ni hors WAL. IdxPurge : `_hl_adjust` restreint
aux lignes purgées (table temporaire `hl_purge`, terme `+d.id IN …` jamais d'index : sinon chaque id sondé par chemin, plus
de 10 min mesurées) ; écart reporté sur les exclus (`_hl_move_exclu`) : `… hardlink` (`_HL_XTYPE`, hors comptes, tailles
dans leur famille `_XADDED`/`_XREMOVED`), ou ajouté au type compté s'il est négatif. **Valeurs gardées (décision 6, revue 88-2 row 30).** `diff_pair_hl` (nick, archive_old, archive_new, `pair_id`,
`entry_count` (ici « COUNT|MAX » des lignes de la paire), `snap_old`, `snap_new` — empreinte —, `added`, `modified`,
`modified_m`, `removed`, `unk_am`, `unk_r`,
`pair_h`, `computed_at`) : table ajoutée par un écrivain (même bloc que `link`), `DIFF_DB_SCHEMA_VERSION` inchangée, ignorée
d'un ancien binaire. Écrivain : `_hl_store_pass` en fin de passe d'Index (`_index_finish` : Index, tranche, Bkp,
fantôme de `--rebuild`) — jamais par IdxPurge (décision 7 de l'utilisateur, row 57 : ses paires touchées, périmées par
l'empreinte, sont calculées à la volée par les lecteurs jusqu'à ce que les refasse un `Index -n <nick>` simple, un Bkp réussi (1.0.226, `_bkp_hl_catchup`, plus bas) ou une tranche `Index -t` qui finit avant son échéance, 15 s de calcul par passe — jamais une tranche arrivée à son échéance ; mesuré, `q1.out`, `q2.out`) — paires sans valeur valide, plus récentes d'abord, une archive
nouvelle à la fois ; demande d'arrêt (`_index_stop_reason` : échéance de tranche, opération prioritaire ou Report) vérifiée
avant chaque archive, la première comprise (déjà là en fin de passe : passe sautée) ; budget de 15 s (`_HL_STORE_BUDGET`)
vérifié après chaque archive, le reste au prochain Index ; Index d'un Bkp (tour tenu par l'appelant) : la seule paire de
son archive (`target`, l'Index repris par `index-pending` : aucune) — l'arriéré est rattrapé à part par `_bkp_hl_catchup` (paragraphe ci-dessous) ; empreinte et calcul lus dans une transaction, écriture courte ; valeurs des paires disparues retirées ;
toute erreur (`except Exception`, `MemoryError` comprise, row 35) : [WARN], jamais d'échec. Lecteur : `_hl_get` (Report
live et hors ligne via `_diff_stats_for_nick`, ArchiveHistory, figeage, IdxTop, DiffTop ; borgHelperWWW par la CLI) prend
une valeur seulement si son empreinte est celle de maintenant (row 36) — `diff_indexed_pairs.id`, `COUNT(*)` et `MAX(id)`
des lignes de `diff_index` de son archive nouvelle (index couvrant `(nick, archive_new)` ; sur-ensemble de la paire : un
changement ailleurs ne cause qu'un recalcul ; id AUTOINCREMENT jamais réutilisé ; jamais l'`entry_count` déclaré, faux pour
les doublons d'avant 1.0.176) et, pour chaque archive, la génération de sa sentinelle (`archive_snapshot_indexed.gen` et
`entry_count`) ; sinon calcul à la volée (`_hl_adjust`), jamais écrit ; `nick_h` relu. Génération : déclencheurs
`trg_snapgen_ins`/`_upd`/`_del` (`_HL_GEN_DDL`) qui incrémentent `db_meta` `snap_gen` à chaque écriture ou suppression de
sentinelle — y compris par un binaire plus ancien ou une écriture directe — et donnent à la sentinelle écrite la valeur
du compteur (jamais un rowid, réutilisable, ni une date à la seconde) ; sentinelles d'avant la colonne : leur rowid, compteur
au maximum. Base sans la colonne (jamais rouverte par un écrivain à jour) : empreinte de snapshot NULL, aucune valeur
gardée prise. Événements qui changent les entrées, tous vus par l'empreinte : IdxPurge et purge de doublons (lignes),
DIFF_KEEP et rapprochement (paire retirée), re-diff (nouvelle ligne de paire), snapshot refait (`-F`, auto-réparation),
purgé par IDX_SNAP_KEEP ou écrit plus tard pour l'ancienne archive (génération), `--rebuild`/`_swap_db` (autre base),
écritures d'un binaire plus ancien. **DbEncrypt/DbDecrypt** (row 31) : `snapshot_file.link` migré dans le même lot que
`path` (encodé ou décodé s'il n'est pas NULL) et vérifié comme lui (échantillon `_MIGRATE_VALIDATE_SAMPLE` par table et
colonne, les `link` rares compris) — valeurs gardées valides avant comme après (mêmes liens, autre codec). Noms principaux
restés **en clair** dans une base chiffrée (DbEncrypt de 1.0.209 ou d'un 1.0.211 d'avant la revue) — `_hl_plain_fixes` : un
`link` qui ne se décode pas, déjà normalisé, et sans forme de chiffré (`_hl_cipher_shape` : un segment hors base64 du codec
ou pas plus long que l'étiquette — row 52 : nom principal exclu par IDX_* ou purgé, sans version) ou dont l'encodage est le
`path` d'une version du nick est réencodé (row 48 : un chiffré, même altéré ou d'une autre clé, jamais réencodé, preuve
gardée) : (1) `_hl_link_repair`, passe d'un **Index simple**
seulement (jamais Bkp, tranche ni IdxPurge, row 47), par lots de 5 000 dans l'ordre de l'index `(nick, link)`, `stop()`
vérifié avant chaque lot, une fois par nick (`db_meta` `hl_link_ok:<nick>`, posé à la fin, retiré par la transaction finale
de DbEncrypt et de DbDecrypt — `_hl_marks_drop`, row 44 : un cycle déchiffrement/chiffrement par un binaire plus ancien est
revérifié) ; (2) en tête de DbDecrypt, dans la transaction qui passe la base en migration (row 43) ; un `link` encore en
clair au déchiffrement (`_norm_lp(orig)==orig`) est gardé tel quel, jamais bloquant ; reprise d'un DbEncrypt commencé par un
binaire qui ne migrait pas `link` : noms principaux des lignes déjà migrées sans forme de chiffré encodés avant la boucle,
échantillon « legacy » d'un tel `link` réencodé, jamais pris pour une altération (un chiffré altéré reste une altération,
row 53) ; reprise d'un DbDecrypt dans le même cas : noms principaux des lignes déjà migrées qui se décodent, décodés. Base déchiffrée par l'ancien DbDecrypt : `link` chiffrés,
non résolus (incertains). Passe d'écrivain : chaque écriture sur une connexion NEUVE (`_hl_write`), `_write_mode_check` après
son `BEGIN IMMEDIATE` (row 45 : DbEncrypt pendant la passe d'un Index -> rien écrit), puis `PRAGMA data_version` de la
connexion de lecture comparé à celui relevé à la fin de la lecture (row 51 : base remplacée par le `_swap_db` d'un autre
processus — IdxPurge, reconstruction d'un nick partageant DB_NAME — entre lecture et écriture : ROLLBACK, rien écrit,
« repris au prochain Index ») ; marqueurs `snap_hl:` retirés seulement sans la sentinelle EXACTE (row 54 : nick `a` et `a:b`
sur une même base) ; erreur d'une archive : `[WARN]`, archive suivante (row 46). Tranches `Index -t` qui
finissent toujours à leur échéance (row 49) : la passe est sautée à chaque fois — les valeurs gardées viennent alors de
l'Index simple et du Bkp (sa paire, puis l'arriéré : `_bkp_hl_catchup`) ; sans eux, les lecteurs calculent à la volée. Hors empreinte : versions d'un snapshot jamais modifiées sur place
(1.0.164). Coût mesuré le 2026-10-21, avant les rows 51-56, la fusion de la story 94 et la décision 7 (`work/s88/cost/h1.out`, `h2.out`, `i1.out`, `i2.out`, inodes de 4 noms, 12
snapshots) : arbre de type rsnapshot (400 000 fichiers par snapshot, 80 % de liens, 570 000 lignes touchées) — Report -o, IdxTop, DiffTop, figeage : 0,55 / 1,21 / 0,46 / 0,17 s avec les valeurs gardées (1.0.209 : 0,58 / 1,12 / 0,46 / 0,13 s), 9,8 / 10,5 / 1,5 / 9,3 s à la volée ; écrivain 1,17 s par paire nouvelle, 12,74 s pour 11 (remesuré sur le code actuel, `q2.out`) ; base de 1 Go à 2 % de liens : 0,63 / 1,64 / 0,52 / 0,24 s gardées (1.0.209 : 0,59 / 1,55 / 0,50 / 0,19 s), 1,20 / 2,23 / 0,61 / 0,80 s à la volée, écrivain 0,14 s par paire, 1,65 s pour 11 (`q1.out`) ; auto-réparation : 0,04 / 0,11 s (attributs NULL) plus, une fois après la mise à jour, 0,32 / 0,14 s (seconds noms du snapshot précédent non marqué) ; IdxPurge du même motif (purge restreinte, sans passe de calcul depuis la décision 7, `q1.out`, `q2.out`) : 8,4 -> 8,2 s à
2 % de liens (bruit), 5,5 -> 14,5 s sur l'arbre de type rsnapshot (avec la passe : 25,6 s, `p2.out`) ; Report -o juste après,
à la volée : 0,43 / 0,70 s (motif qui retire 96 % des lignes : meilleur cas ; une purge de peu de lignes qui touche toutes les paires laisse les lecteurs au coût à la volée de `h1.out`/`h2.out`, Report -o 1,20 / 9,8 s, jusqu'à l'`Index -n` simple suivant) ; passe de cet Index : 0,30 / 3,58 s. Exclus de l'Index (comptes sans chemin) : par nom. Le JSON du Bkp
(`borgHelper_file_counts`, `_pair_file_counts`) reste par nom.

**Rattrapage de l'arriéré par le Bkp (1.0.226, story 130).** `BorgHelper._bkp_hl_catchup(nick,db_path)`, appelée par `backup()` dans le bloc de l'Index de fin (le `try` qui suit la prise du tour
d'Index `acquire_index_running_lock(nick,wait=120)`), après `index(target_archive=archive_new)` (ou `indexsnap` pour une première archive) et la reprise `index-pending`, sous le tour d'Index déjà tenu,
AVANT le `finally` qui le rend (`release_index_running_lock`) et AVANT `store_bkp_status_finish` : pendant la passe, la ligne `bkp_status` est ouverte (`_bkp_live` : Bkp « en cours »), `index-running.lock`
tenu par le Bkp (Status peut dire « Index en cours »), `priority.lock` relâché par elle (`clear_priority_lock`, comme avant l'Index de fin : un Bkp/Restore/Prune/DelBkp d'un autre processus ou un Report DÉJÀ en cours (`report-running`) l'interrompt par
`_index_stop_reason(nick,None)` avant chaque archive, la première comprise — « gardés pour 0 paire(s) » ; un Report lancé pendant la passe voit le Bkp en cours, lit la base seule et ne l'arrête pas). Condition : `idx_ok` (valeur de retour de `index()`/`indexsnap()` et de la reprise `index-pending` égale à 0 — 1, 2, `'killed'`
ou `'interrupted'` : aucune passe ; une exception saute le bloc, déjà rattrapée en `[WARN] indexation post-backup échouée`), `idx_turn` (ni `-I`/`noidx`, ni Index occupé) et `archive_new` connue ; le Bkp est
déjà réussi (`newretC==0`) et le client absent sort plus tôt. Appelle `_hl_store_pass(db_path,nick,stop=…)` telle quelle (`target=None`, `repair=False` : la réparation `_hl_link_repair` des liens d'une base chiffrée par DbEncrypt 1.0.209 reste celle d'un `Index -n <nick>` simple, budget `_HL_STORE_BUDGET`), stdout redirigé sur stderr ;
lecture de la base seule, aucun borg. Reste-t-il de l'arriéré (`left>0`) : `<nick>: comptes par inode gardés pour N paire(s), M au prochain Bkp ou Index` (stderr, `printer`). Erreur : `except Exception` ou retour -1 de la
passe -> `[WARN] <nick>: rattrapage des comptes par inode échoué` ; code de sortie, JSON et résultat `bkp_status` inchangés. `KeyboardInterrupt`/`SystemExit` : propagés, comme pour l'Index de fin (le `finally` rend le verrou). Durée :
la fin du Bkp (statut, notification, page de garde) est retardée d'au plus le budget (+ la paire en cours) ; pas de borne stricte — le budget n'est vérifié qu'après chaque archive (une au moins, sauf arrêt demandé avant la première) et
`_open_db(role='write',timeout=60)` ou une écriture peuvent attendre SQLite. Ni `index()`, ni `_index_finish`, ni `_hl_get`/`_hl_adjust` modifiés ; l'arriéré diminue d'un budget par Bkp réussi.

### `Index` (indexation manuelle, parallèle)

```
borg list --json
    ↓
_reconcile_archives (1.0.140) : archives disparues figées (history.db.archive_chart) puis retirées
    ↓
Phase 1 : déterminer les paires manquantes (diff_indexed_pairs)
          si force : purge diff_index + diff_indexed_pairs + diff_excluded_stats
    ↓
Phase 2 : ThreadPoolExecutor(IDX_WORKERS) → borg diff par paire en parallèle
          pour chaque ligne : filtre IDX_INCLUDE/IDX_EXCLUDE
          compteurs exclus accumulés en RAM jusqu'à fin du diff
    ↓
Phase 3 : insert groupé (connexion SQLite unique)
          → diff_index + diff_indexed_pairs
          → diff_excluded_stats (count + total_size par change_type)
    ↓
borg info --json (seulement si archive_stats manquantes) → archive_stats
    ↓
DIFF_KEEP : purge des paires au-delà de la limite (comptages figés d'abord, exclus de la paire retirés, 1.0.140)
    ↓
indexsnap() → voir flux IndexSnap ci-dessous
```

### Dépôts externes : filtre d'archives et autorité des opérations (1.0.142, story 5, AD-11/AD-12)

- `glob_args(cfg, form)` est le **seul** lecteur de `GLOB_ARCH` (borgHelper et borgHelperWWW) : `['--glob-archives',
  m]` (form `list`) ou `['--glob-archives=m']` (`eq`), aucun argument si la clé est absente ou vide — sauf
  `archives=True` (appels `borg info`) : motif `*`, car `borg info --json` sans filtre ne rend pas la liste `archives`. Un contrôle de
  `CodecSelfTest` refuse toute lecture directe `cfg['GLOB_ARCH']` dans les deux fichiers.
- `is_external(cfg)` (`EXTERNAL` vrai), `external_ops(cfg, nick)` (défaut `read,restore` ; `read` toujours ; `bkp`
  et valeurs inconnues ignorés avec un avertissement unique), `command_op(cmd)` (`bkp` : Bkp/Init/Login, `restore`,
  `prune`, `delete` : DelBkp ; tout le reste `read`), `op_allowed(cfg, op, nick)` (autorité unique : interne toujours
  vrai, externe jamais `bkp`) et `require_op` (lève `OpNotAllowed`).
- Contrôle au dispatch CLI, juste après l'expansion de `-n ALL` et avant toute commande : nick nommé et refusé → code
  4 ; `-n ALL` → nick écarté (information). Classement : `command_op(cmd)`, sauf `Restore -L` (lecture) ; `Login`
  vise le nick de `-s` quand `-n` manque.
- **borgHelperWWW (1.28.0, story 7)** : dépendance de routeur `_check_external_ops` (à côté de `_check_group_access`,
  active même sans `GROUPS_HEADER`). Seule la table `_ROUTE_OPS` (route → nature) vit dans WWW ; la décision vient de
  `op_allowed`. Clé API vérifiée en premier (401 avant tout 403). `/login` vise `nickname`, sinon `servername` ; nick
  inconnu (nouveau Login) : non vérifié ; `nick=ALL` : laissé à la CLI (nicks refusés écartés) ; liste explicite : 403
  au premier refus ; configuration illisible : 500 ; `EXTERNAL` invalide : refus (jamais d'action à l'aveugle). `_http_status` : exitcode 4 → 403 (run_borghelper — jamais mis en cache depuis 1.28.8 —,
  `_run_scoped`, `_run_scoped_raw`). `/access` ajoute par nick lisible `external`, `ops` (`allowed_ops`, parmi
  `ALL_OPS`), `build`/`rebuild`/`bkp_running` (`BorgHelper._status_one` : SQLite local, jamais borg). `POST /index` :
  `_launch_bkp_detached(..., cmd='index')`, comme `/bkp`. UI 1.19.0 : `opAllowed`/`stateBadges`, `ACTIONS[].op`,
  relecture `/access` toutes les 30 s (`pollAccess`, sans chevauchement ; `bkp_running` `null` = inconnu, jamais
  une fin) et `reloadMachineCard` à la fin d'un Bkp. 1.28.1 / UI 1.19.1 (story 8 R3/R4) : `bkp_running` vient de
  `BorgHelperDB.bkp_running_state(nick, BKP_STATUS_TIMEOUT)` (ligne sans fin plus vieille que le délai → `false`,
  lecture impossible → `null`) ; ▶ Backup (UI 1.19.3) relit `/access`, puis inscrit le nick dans `pendingBkp` (hors de `myAccess` que
  `loadMachines` remplace) : `{prev, prevFin, known, seen, left}` — `prev` = `bkp_last.run_id` relevé AVANT l'appel
  `POST /bkp`, `prevFin` = ce Bkp était-il fini, `known` = état lisible au clic (sinon la première lecture lisible sert de
  référence, sans recharge), `left` = ▶ Backup en attente. Fin = `bkp_last` d'un `run_id` ≠ `prev` et `finished_at` posé,
  ou un Bkp nouveau vu en cours puis `bkp_running: false` → une recharge (le suivi continue si `left` > 1) ; le Bkp déjà en
  cours au clic (cron) qui finit recharge aussi la carte, sans terminer le suivi ; `null` n'est jamais une fin ni un
  « en cours ». Aucun minutage : `backup()` n'a pas de délai borné avant `store_bkp_status_start` (`getlastbkp` par SSH, `wait_index_idle` 120 s, verrous SQLite) ; les 60 s d'avant (1.19.1-1.19.2) rataient un Bkp démarré tard et fini entre deux relectures. `borgHelperWWW_ui_test.js` exécute les vraies fonctions de la page (DOM et API simulés) : `opAllowed`,
  `stateBadges`, `pollAccess`, `renderActionList` (+ `ACTIONS`), `_renderHistoryRows`, `machineCardHtml`,
  `reloadMachineCard`.
- `prune()` rend `{'exitcode': 3}` (au lieu de `sys.exit`) pour un nick interne sans `GLOB_ARCH` ou sans aucune
  `KEEP_*` : la boucle `-n ALL` passe au nick suivant.
- `Prune` : nick interne sans `GLOB_ARCH` refusé (code 3). `DelBkp` pose `priority.lock` et appelle `wait_index_idle` ; depuis 1.0.145, il rapproche ensuite les bases comme `Prune` (`_cleanup_index_after_prune`). CLI `Index` (1.0.145) : sort avec le pire code rendu par `index()` (1, 2 depuis 1.0.175 pour `borg list` en échec, 3). `Status` : `DbKeyError`/`DbModeError`/`DbTamperError` sur `diff.db` → `last_backup.error`, `build: null`, le reste lu.
- `Stats`/`Mount`/`UMount` : `MOUNTPOINT` lu par `cfg.get`, message si absent.

### `Index` par tranches (1.0.141, story 4, AD-1/AD-3/AD-10)

`index(nick, budget=, natures=, period=)` — CLI `-t` / `-T` / `-b` / `-B` ; au moins l'un active la tranche,
incompatible avec `-F`/`-S`/`-A`. Budget compté par nick (`-n ALL -t 20m`, ligne cron conseillée : 20 min par nick). Le processus CLI passe
en `nice` 10 + `ionice -c3` (`_lower_priority`, hérité par borg) ; une bibliothèque appelante garde sa priorité.

```
borg list --json → _reconcile_archives
    ↓
snap    : (1.0.146, R7 : avant les stats — dernière archive explorable dès la 1re tranche, CAP-8)
          indexsnap(archives=liste) de la dernière archive — incrémental : borg list des ajouts AVANT toute
          écriture puis une seule transaction (clone + retraits + modifs + ajouts + sentinelle) ; complet : une
          transaction ; lignes sans sentinelle d'un arrêt brutal retirées avant de refaire l'unité
    ↓
stats   : archives sans archive_stats (période), de la plus récente à la plus ancienne,
          un `borg info --json ::archive` par archive = une unité (store_archive_stats)
    ↓
diffs   : paires visées (_diff_keep_pairs : les DIFF_KEEP plus récentes, période) non indexées, de la plus récente à
          la plus ancienne, IDX_WORKERS en parallèle ; puis DIFF_KEEP
    ↓
snaps anciens (1.0.207, story 85 ; cible d'une reconstruction seulement : fantôme ou construction directe d'un
          --rebuild) : archives gardées par IDX_SNAP_KEEP sans sentinelle (période), de la plus récente à la plus
          ancienne, indexsnap(archive=…) = un borg list complet par archive = une unité (_index_old_snaps)
    ↓
point de taille du dépôt (repo_stats op='index') seulement s'il reste du budget — placé avant les diffs, il
mangeait le budget de chaque tranche et pouvait empêcher toute paire d'aboutir
    ↓
build_state (db_meta, clé 'build_state:<nick>', JSON) : {state: partial|complete, pairs_done, pairs_total,
          archives_total, stats_done, snapshot, updated_at}
```

- Échéance vérifiée entre deux unités et entre les phases SQL (rapprochement, purge) ; à l'échéance, le borg en cours
  est arrêté (`BorgRunner._stop` : SIGTERM puis SIGKILL après 5 s, pour que borg relâche son verrou de dépôt ; ou
  moniteur des diffs, même séquence depuis 1.0.145) et son unité jetée. Plus jamais de `break-lock` (1.0.145 ; il
  cassait aussi les verrous d'un borg create externe, d'un borg mount ou d'un autre hôte) : borg arrêté par SIGTERM
  rend son verrou, et borg 1.2 retire lui-même celui d'un processus local mort. Tranche terminée sans aucune
  progression : avertissement (budget trop court). Un budget plus court que la plus longue unité ne progresse jamais : le choisir au-dessus
  de la durée d'un `borg diff` de deux archives consécutives.
- `complete` = toutes les paires visées indexées, `archive_stats` pour toutes les archives, snapshot de la dernière
  (NOIDX : stats seules) ; cible d'une reconstruction (1.0.207) : aussi le snapshot de chaque archive gardée par
  `IDX_SNAP_KEEP` (`snapshot` faux tant qu'il en manque). Tranche : `build_state` toujours écrit. Index sans option : mis à jour seulement s'il existe
  et a changé, jamais créé (base sans `build_state` = `complete`, AD-10). `Status -j` : champ `build`.
- **DIFF_KEEP (1.0.141)** : les paires visées sont les N plus récentes dans l'ordre des archives, pour Index sans
  option aussi ; `_diff_keep_purge(archives=)` garde exactement ces paires (sans liste : date d'archive puis nom).
  Avant, chaque Index re-diffait les paires purgées et la purge (tri `indexed_at`, à la seconde) gardait la paire
  indexée en dernier : la paire gardée changeait d'un Index à l'autre.
- Le moteur reçoit `db_path` comme cible (AD-1) : la base servie, ou le fichier fantôme (1.0.143, ci-dessous).
- Période : `_period_bounds` accepte un nom d'archive de la liste, une date `AAAA-MM-JJ[THH:MM:SS]` ou `ALL` ; toute
  autre valeur ou une période inversée -> erreur (retour 1), jamais une comparaison de chaînes silencieuse.
- `-S` (`index(snap_only=True)`) et `-F` passent par le même tour et la même pause ; `plan['done']` garde les paires
  recalculées dans l'appel : une reprise après pause ne les refait pas, même avec `-F`.
- `BorgRunner._stop` / `_kills` sont propres à chaque thread (`threading.local`).

### Reconstruction dans un fichier fantôme (1.0.143, story 6, AD-2/AD-3/AD-5/AD-6)

`index(nick, rebuild=True)` (CLI `--rebuild`) est une tranche qui crée ou poursuit `<diff.db>.rebuild`. Toute tranche
poursuit un fantôme existant, avec ses propres limites `-T`/`-b`/`-B` : il ne se complète (et ne bascule) que lorsque
le reste a été couvert, et une tranche limitée l'avertit (1.0.148, R8) ; l'Index sans option et l'Index ciblé de fin de
Bkp ne le touchent jamais.

```
index() : tour exclusif (index-running.lock)
    → _shadow_prepare(create=rebuild, force=-F)      une fois par appel, sous le verrou
    → passe : borg list → rapprochement (reporté → plan['reconcile_deferred']) + tranche de la base servie (plan['done'])
            → s'il reste du budget : _index_shadow
                  rapprochement du fantôme (purge seule) → tranche sur le fantôme (plan['sdone'], ensembles distincts)
                  → build_state du fantôme 'complete' → _shadow_swap
_shadow_swap : plan['reconcile_deferred'] → bascule reportée (1.0.202), sans borg
             → purge IDX_* (idxpurge(db_path=fantôme) — Index filtre déjà à l'écriture ; rattrape un motif changé) → borg list frais == liste de la passe
             → empreinte d'en-tête inchangée → libre ≥ 1,1 × fantôme → data_version relevé sur la base servie
             → _swap_db(live, fantôme, keep_new=True, abort=opération prioritaire, changed=data_version changé)
```

- **Création** (`_shadow_prepare`) : refus (retour 3, message) si `DB_NAME` partagé (un autre nick du rc a le même
  fichier : le fantôme ne contiendrait que ce nick), base servie en `migrating`, libre < `_SHADOW_SPACE_MARGIN` (2,2) ×
  base servie. Sinon `ensure_diff_db`, puis dans une transaction : `enc_header` brut de la base servie (aucun si plain)
  et `rebuild_header_fp` (`sha256` de l'en-tête brut, ou `plain`). Un fichier sans empreinte est une création tuée :
  jeté puis recréé. Empreinte différente de celle de la base servie (DbEncrypt/DbDecrypt/DbRekey passé) : jeté puis
  recréé ; à la bascule, pas de bascule et la tranche suivante le jette. Refus pendant une tranche ordinaire : la base
  servie est traitée, sans fantôme ; seul `--rebuild` en fait une erreur (code 3 en CLI).
- **Un seul écrivain par fichier** : Bkp, Prune, DelBkp, IdxPurge et les lecteurs ne voient que la base servie. Le
  fantôme n'écrit jamais `history.db` (`_is_shadow` : `_reconcile_archives` ne fige rien et ne retire aucune mesure,
  `_diff_keep_purge` ne fige rien, `_refresh_repo_point` ne relève rien). `_history_path_for` d'un fantôme rend la
  `history.db` de sa base. Le figeage des archives disparues revient donc au rapprochement de la base servie. Reporté
  dans la passe (`deferred`, 1.0.202, D200 — base servie occupée par un autre processus, opération prioritaire en
  cours, `borg list` du dépôt entier en échec ou interrompu, figeage des lignes de graphique en échec) : pas de bascule,
  « bascule reportée (rapprochement de la base servie reporté) », fantôme gardé et avancé ; la tranche suivante fige
  (valeurs de `archive_stats`, ligne héritière) puis bascule. Avant 1.0.202 : bascule après un rapprochement reporté, l'Index suivant figeait l'archive SANS valeurs
  (`nfiles`/`original_size` None, base servie remplacée) et sans ligne héritière (mesuré, borg 1.2.6).
- **Rattrapage** : une opération prioritaire met la tranche en pause (story 4) ; la passe suivante repart d'un `borg
  list` frais, donc l'archive d'un Bkp entre dans le fantôme avant toute bascule. Les archives d'un outil externe
  arrivent sans verrou : le `borg list` final les voit (bascule reportée).
- **Bascule** : `_swap_db(..., keep_new=True)` garde le fantôme sur `abort`/`changed`/`busy`/erreur et ne le supprime
  qu'après `ok` ou `invalid`. `abort` → la passe rend `'interrupted'` (pause puis nouvelle passe, qui rebascule).
  Réussie : `rebuild_header_fp` retiré de la base servie. Kill -9 pendant la copie : transaction non validée, base
  servie intacte, fantôme reprenable.
- Garde-fous (revue) : `borg list` vide -> fantôme ni avancé ni basculé ; fantôme supprimé pendant l'appel -> abandonné
  (jamais recréé par `ensure_diff_db` en passant) ; fichier vide ou sans schéma (ouverture concurrente) -> jeté sans être
  recréé hors `--rebuild` ; `-F` ne jette le fantôme que si la création est possible ; `-wal`/`-shm` orphelins supprimés
  avant la création ; purge `IDX_*` après les contrôles bon marché (liste, empreinte).
- Snapshots (1.0.207, story 85, D193) : la cible d'une reconstruction (fantôme, ou base absente construite directement
  par `--rebuild` : `plan['direct']`, puis marqueur `db_meta` `rebuild_direct:<nick>` lu par tout Index de la base, retiré
  par `_index_finish` quand elle est complète) refait aussi le snapshot de chaque archive que la rétention garde. Ordre des unités
  d'une tranche (`_index_tranche`) : snapshot de la dernière archive, stats (plus récente d'abord), diffs (plus récent
  d'abord, purge `DIFF_KEEP`), puis snapshots anciens (`_index_old_snaps`, `snap_keep` non `None`), puis point de taille du
  dépôt. Archives visées : `_snap_keep_names(archives, _snap_keep(cfg))` — les `IDX_SNAP_KEEP` plus récentes (date de début, puis nom), celles que
  `_snapurge_check` garderait si toutes avaient un snapshot (aucune si ≤ 0) —, sans sentinelle, dans la période `-b/-B`,
  de la plus récente à la plus ancienne. Une archive = une unité : `indexsnap(archive=…)`, même code que le snapshot de la
  dernière (sentinelle, `_snap_link_versions`, `store_excluded_snap_stats`, purge), toujours un `borg list` complet (ni
  incrémental ni auto-réparation : l'archive précédente n'a en général pas encore de snapshot) ; borg tué -> `'killed'`,
  rien d'écrit (lignes sans sentinelle retirées au début de l'unité suivante). `_build_state(…, snap_keep)` : `snapshot`
  vrai seulement si la dernière et les archives visées ont leur sentinelle (clés de `build_state` et format de `Status -j`
  inchangés ; `_snaps` (faits, visés) sert à la ligne de fin de tranche « snapshots k/N » et n'est jamais écrit) ;
  `_index_finish(…, olds)` : un snapshot ancien fait compte comme une progression (pas d'avertissement « aucune
  progression ; le snapshot de la dernière fait par la tranche aussi). Échec du `borg list` d'une archive ancienne
  (décision 3, revues 85) : `indexsnap` rend `('retry', cause)` (tué hors échéance : code < 0 ou ≥ 128, code 1 sans sortie
  A77) ou `('failed', cause)` ; les deux incrémentent le même compteur `db_meta` `snap_failed:<nick>` [[nom, début, n]]
  et arrêtent la phase pour la tranche ; au 3e consécutif -> `snap_skipped:<nick>` [[nom, début]], `[WARN] … sauté pour
  cette reconstruction`, phase poursuivie, ni réessayée ni attendue par `_build_state`. Succès = sentinelle présente après
  l'unité (compteur retiré) ; 0 sans sentinelle (non écrite ou purgée aussitôt) et code entier (base, mode changé) :
  comptés au même compteur, phase arrêtée.
  Échéance ou opération prioritaire : jamais comptées. Entrées dont (nom, début) n'est plus dans `borg list` retirées.
  Les clés sont retirées à la bascule (`_shadow_swap`, avec `rebuild_direct`) et à la fin d'une construction directe.
  Phase (`old`) : jamais pour un Index lancé par un Bkp (`plan['own']`, tour d'Index tenu) ni pour la base servie quand
  un fichier fantôme existe (tout Index) — `snap_keep` compte quand même pour `build_state`. Marqueur `rebuild_direct` :
  jamais écrit sous NOIDX ; écriture en échec -> `[ERREUR]`, passe arrêtée (code 1) ; illisible (`_direct_marker` -> None)
  -> `[WARN]`, `_SK_DOUBT` : ni phase, ni `build_state` écrit. Rétention : `_plan_snap_keep` (une fois par Index) ; invalide : un
  `[ERREUR]`, `_SK_INVALID` (phase sautée, `snapshot` faux) ; purge d'`indexsnap` et d'IdxPurge : `[ERREUR]`, purge sautée. Index sans
  `--rebuild`, tranche ordinaire de la base servie, `Index -S` : inchangés. Avant 1.0.207, les
  snapshots anciens de la base servie étaient perdus à la bascule.
- `Status` : `rebuild` = `build_state` du fantôme lu dans son `db_meta` (sans codec), `{'state':'partial'}` avant la
  première fin de tranche, `null` sans fantôme.

### `IndexSnap` (snapshot de la dernière archive)

```
Tentative incrémentale (_indexsnap_incremental) — sauf si -F :
    ├── cherche snapshot précédent + diff_indexed_pairs pour la paire prev→new
    ├── si introuvable ou diff absent → fallback borg list complet
    ├── charge diffs (diff_index), chemins DÉCODÉS (1.0.164 : en base chiffrée, les chemins stockés partaient
    │   tels quels à borg list — ajouts perdus — et à IDX_INCLUDE/IDX_EXCLUDE)
    ├── supprimés ; changés = tout chemin non supprimé (ajout, contenu, mode, owner, ctime/mtime, nouveau type)
    ├── si > 5 000 chemins changés ou > 1 Mo de motifs (E2BIG au-delà d'ARG_MAX) → fallback borg list complet
    │   (aussi si borg list ne peut être lancé : OSError)
    ├── changés → borg list --format '{mode} {type} … {path}{NL}' ::<archive> pf:<chemin>…  (AVANT toute écriture)
    │             pf: = ce chemin seul (mesuré, borg 1.2.6 : un chemin simple liste tout le sous-arbre, enfants
    │             exclus compris ; chemin absent : code 0, aucune ligne) ; lignes hors de la liste ignorées ;
    │             jamais strip() (nom finissant par une espace) ; chemin rendu deux fois : une seule version liée
    ├── clone archive_snapshot prev → new (INSERT OR IGNORE)
    ├── supprimés → DELETE archive_snapshot (file_id IN : toutes les versions du chemin) — sauf supprimé ET changé
    │               (changement de type) non rendu par borg list : ligne clonée gardée
    ├── relus     → DELETE de la ligne clonée, puis _snap_link_versions (version exacte, créée si absente) ;
    │               chemin changé non rendu par borg list : ligne clonée gardée
    ├── _cleanup_snapshot_file_orphans (versions plus liées à aucune archive)
    └── INSERT archive_snapshot_indexed ; commit
    Affichage : "(+N -N ~N, incrémental)"

Fallback borg list complet (si force, ou si incrémental échoue) :
    borg list --format '{size} {isomtime} {path}{NL}' ::<archive>
        ↓
    filtre IDX_INCLUDE/IDX_EXCLUDE
        ├── inclus → _snap_link_versions (snapshot_file + archive_snapshot) + archive_snapshot_indexed
        └── exclus → snap_excluded_stats
        ↓
    INSERT archive_snapshot_indexed

Purge auto des snapshots anciens :
    _snapurge_check / _snapurge_exec → supprime archives au-delà de IDX_SNAP_KEEP, les plus anciennes par date
        (snapshot, sinon archive_stats ; à date égale, nom ; 1.0.207 — avant : par nom), jamais la plus récente
        datée ni `latest` (dernière de borg list ; IdxPurge : la plus récente d'archive_stats) ; sentinelle sans aucune
        date : gardée, hors compte ; IdxPurge à rétention invalide : [ERREUR], rend 1 (code de sortie 1)
    IDX_SNAP_KEEP = config, ou sum(KEEP_*), ou 10
    Erreur non bloquante ([WARN])
```

---

## Gestion de la taille de `diff.db`

Pour les dépôts à fort volume (plusieurs GB de diff.db) :

| Levier | Paramètre | Effet |
|--------|-----------|-------|
| Purge automatique diffs | `DIFF_KEEP = N` | Supprime les paires au-delà des N dernières après chaque Index |
| Purge automatique snapshots | `IDX_SNAP_KEEP = N` | Conserve N snapshots max ; purge en fin d'IndexSnap et d'IdxPurge. Défaut : sum(KEEP_*) ou 10 |
| Filtre chemins | `IDX_INCLUDE` / `IDX_EXCLUDE` | Réduit le nombre d'entrées indexées ; stats des exclus dans `diff_excluded_stats` / `snap_excluded_stats` |
| IndexSnap incrémental | automatique | Applique les diffs SQL + `borg list` ciblé sur `added` — évite le `borg list` complet à chaque indexation |
| Vacuum post-prune | automatique | Récupère l'espace après suppression d'archives |
| Auto-vacuum | `PRAGMA auto_vacuum=INCREMENTAL` | Récupération progressive en continu |

---

## Filtres d'indexation : IDX_INCLUDE / IDX_EXCLUDE

### Syntaxe multi-valeurs

Plusieurs patterns sur une ligne séparés par espaces, ou multiligne avec indentation (syntaxe INI standard — continuation par leading whitespace) :

```ini
# Ligne unique
IDX_EXCLUDE = /tmp /proc /sys *.pyc *.o

# Multiligne (indentation obligatoire pour la continuation)
IDX_EXCLUDE = /tmp /proc /sys
    /var/lib/docker
    /home/*/.cache/*
    *.pyc *.o *.log *.bak
```

### Types de patterns

| Syntaxe | Exemple | Mécanisme |
|---------|---------|-----------|
| Préfixe plain | `/home/`, `/etc` | `path.startswith(pattern)` — tout chemin commençant par ce préfixe |
| Pattern glob | `*.bak`, `/home/*/.bash_history` | `fnmatch(path, pattern)` — `*` matche toute séquence **y compris** `/` |

Distinction automatique : présence de `*`, `?` ou `[` → fnmatch ; sinon startswith.

> `fnmatch` traite `*` comme "n'importe quelle séquence **incluant** `/`". `/home/*/.bash_history` matche `/home/user/.bash_history` ET `/home/user/subdir/.bash_history`.
>
> Ce comportement permet les patterns **depth-independent** : `*/.git/*` matche `/projet/.git/HEAD` ET `/srv/app/sous/repo/.git/objects/ab/cd` — quelle que soit la profondeur dans l'arborescence.

### Logique de filtrage

```
Un chemin est indexé si :
    (IDX_INCLUDE absent  OU  chemin matche au moins un INCLUDE)
 ET (IDX_EXCLUDE absent  OU  chemin ne matche aucun EXCLUDE)
```

Les deux clés sont cumulatives — INCLUDE whitelist d'abord, EXCLUDE blacklist ensuite.

### Exemples complets

```ini
# Indexer seulement /etc et /home, sauf les caches et fichiers temporaires
IDX_INCLUDE = /etc /home /root
IDX_EXCLUDE = /home/*/.cache /home/*/.local/share/Trash
    *.pyc *.o *.log *.bak *.tmp *.swp

# Dépôt système : tout sauf les arbo volatiles
IDX_EXCLUDE = /proc /sys /dev /run /tmp
    /var/lib/docker /var/lib/lxc
    /var/log /var/cache
    *.pyc *.o

# Patterns depth-independent : exclure les .git/ à n'importe quelle profondeur
# */.git/*  → tous les fichiers dans n'importe quel .git/
# */.git    → le répertoire .git lui-même s'il apparaît comme entrée
IDX_EXCLUDE = */.git/* */.git
    */__pycache__/* */.tox/*
    */node_modules/*
```

---

## Priorité Bkp/Restore/Prune sur Index

`Bkp`, `Restore` et (depuis `spec-status-cli-etat-rapide`, `borgHelper` 1.0.111) `Prune` sont
prioritaires sur `Index` à tout moment — quelle que soit l'étape en cours. `prune()` ne posait aucun
`priority.lock` jusqu'ici, contrairement à `backup()`/`restore()` — corrigé pour que la commande
`Status` (ci-dessous) puisse détecter un Prune en cours ; même patron exact (`set_priority_lock` avant
tout appel `boex`, `clear_priority_lock` dans un `finally` couvrant tout le corps, y compris
`--dry-run` et le cas d'exception).

### Mécanisme — lock PID

Le lock est keyed sur `BORG_REPO` (sanitisé), pas sur le nick. Tous les nicks pointant le même dépôt borg partagent donc le même fichier de lock — `Bkp` sur `nick-A` interrompt `Index` sur `nick-B` si `BORG_REPO` identique.

```
Bkp / Restore / Prune / DelBkp démarre
    ↓
set_priority_lock(nick)    → <repo>-priority.lock.<pid> (1.0.145 : un fichier par processus)  ← signal à Index de s'arrêter
    ↓
wait_index_idle(nick)      → poll 1s jusqu'à 120s
    ├── <repo>-index-running.lock absent / PID mort → continue
    └── PID vivant → attente... (Index en cours de s'arrêter)
    ↓
opération borg (create / extract / prune / delete)   ← plus de conflit de verrou borg
    ↓
finally: clear_priority_lock(nick)  → supprime le fichier de CE processus seulement (1.0.145)
```

**Porteurs multiples** (1.0.145, story 8 R1) : `check_priority_lock` = au moins un porteur vivant autre que soi parmi
`<repo>-priority.lock.<pid>` (hors `.tmp` d'écriture) et l'ancien fichier unique `<repo>-priority.lock` (processus
d'avant la mise à jour : lu, jamais écrit ; retiré par `clear` seulement s'il porte le PID courant). Fichier d'un PID
mort : retiré à la lecture.

**Verdict commun `_lock_holder`** (tous les verrous à PID : prioritaire, `index-running`, `index-paused`,
`report-running`) : `gone` (absent) ; `alive` pour un fichier vide de moins de 2 s ou un PID vivant, **y compris d'un
autre utilisateur** (`PermissionError`) ; `me` pour le PID courant ; `dead` pour un PID mort, ≤ 0 ou hors plage, zombie ou
mort (`Z`/`X` de `/proc/<pid>/stat`, `_pid_state`, 1.0.188 : un Bkp de `POST /bkp` tué reste enfant non récolté du worker,
`os.kill(pid, 0)` y réussit — `/proc` illisible, hidepid : verdict inchangé), et
(1.0.148) pour un **PID repris** : processus démarré plus de 60 s après la dernière écriture du fichier (PID et date
lus dans la même ouverture), même d'un autre utilisateur ou du processus courant. `_owns_lock` suit ce verdict (un
ancien fichier à notre PID n'est pas à nous). La date de démarrage vient de `btime` + ticks (`_pid_start_time`) : elle
suit l'horloge murale, d'où la marge de 60 s ; un saut d'horloge plus grand (VM suspendue puis resynchronisée, machine
sans horloge matérielle, `CACHE_DIR` sur un NFS au serveur décalé) peut encore faire prendre un verrou vivant pour
mort — risque résiduel accepté (changer le format du verrou ferait lire les nouveaux verrous comme morts par un
binaire plus ancien). Avant, un Restore qui finissait pendant un Bkp du même dépôt supprimait le verrou du Bkp
et l'Index en pause reprenait à côté de lui.

### Surveillance croisée : pause et reprise de l'Index (1.0.141, story 4, AD-4 amendé)

Avant 1.0.141, un Index interrompu sortait (`index-pending`) et seul le Bkp suivant le relançait ; le moniteur ne
couvrait que les diffs et `index-running.lock` n'était ni tenu hors diffs ni exclusif.

```
Index — démarrage (_index_turn)
    ↓
index-running.lock ou index-paused.lock tenu par un autre PID vivant → « Index déjà en cours », sortie (rien écrit)
    ↓
demande d'arrêt (priority.lock d'un autre PID, ou report-running.lock) ?
    ├── pause=False (Index de fin de Bkp) → comportement d'avant : index-pending (selon set_pending), return 1
    └── sinon → index-paused.lock (exclusif : un seul Index en attente par dépôt) + attente, sans limite de durée
    ↓
acquire_index_running_lock : os.link d'un fichier temporaire contenant le PID (création atomique, jamais vide ;
repli O_CREAT|O_EXCL sans liens physiques), verrou d'un PID mort mis de côté par rename puis revérifié (jamais
l'unlink d'un verrou repris entre-temps) ; verdict de `_lock_holder` (voir « Porteurs multiples ») ; tenu pendant
TOUTES les phases
    ↓
passe (_index_pass) : borg list → rapprochement → diffs / stats / snapshot (ou tranche)
    moniteur : BorgRunner._stop (boex : communicate(timeout=0.5) en boucle, borg tué → 'killed': True) pour
    borg list / info / list du snapshot ; thread _priority_monitor pour les diffs (futures annulées, SIGTERM puis
    SIGKILL après 5 s, jamais de break-lock — 1.0.145) ; unité en cours jetée, unités finies gardées (sentinelles) ;
    1.0.153 : une paire dont le borg a reçu un signal du moniteur est TOUJOURS jetée — borg diff 1.2.6 tué par SIGTERM
    peut sortir en code 1 sans sortie, que le code 0/1 faisait garder vide pour toujours ; tué HORS du moniteur
    (SIGTERM extérieur au chargeur PyInstaller, à l'enfant ou aux deux, 0 à 0,4 s après le lancement) : code -15,
    paire rejetée (« borg diff failed (code -15) — paire … non indexée ») et refaite par l'Index suivant — mesuré
    borg 1.2.6 en 1.0.202 (story 80, D202 clos) ; code 1 après une sortie partielle : jamais observé ; une fois par
    nick et par base (db_meta zero_pairs_rechecked:<nick>), la première passe qui refait des paires (après borg list et rapprochement ;
    ni -S, ni NOIDX, ni période -b/-B, ni Index lancé par un Bkp — plan['recheck'], _recheck_wanted) retire la
    sentinelle des paires à 0 entrée sans ligne ni exclu, qui sont refaites ; base occupée : une tentative de 2 s ;
    après tout arrêt de borg (boex compris), _purge_mei_orphans retire les <TMPDIR>/_MEI* à nous, inchangés depuis
    2 min et absents de /proc/*/maps, cwd et fd (fuser ne voit pas les bibliothèques mappées d'un borg vivant) ;
    le dernier borg tué garde le sien jusqu'au prochain arrêt — en fin de CodecSelfTest, _purge_run_mei (1.0.151)
    retire ceux apparus pendant le run, dans /tmp et TMPDIR (à nous, non utilisés, arborescence inchangée depuis
    10 s — une extraction écrit dans les sous-répertoires ; 15 s d'attente au plus, puis tout revérifié), après la
    restauration de l'état global du selftest
    ↓
demande prioritaire vue → index-paused.lock pris AVANT de relâcher index-running.lock → attente
    → plus de demande ET index-running libre → reprise : nouvelle passe complète (borg list, rapprochement,
      unités restantes seulement ; l'archive du Bkp est vue), sans index-pending
```

- Bkp : `acquire_index_running_lock(wait=120)` **avant** `clear_priority_lock`, pour son Index de fin (`index()`
  réentrant : même PID, jamais de pause dans le processus du Bkp) ; relâché après la relance éventuelle d'un
  `index-pending`. L'Index en pause ne reprend qu'après. `index-pending` ne sert plus qu'aux sorties sans pause
  (Index de fin de Bkp interrompu, changement de mode de la base).
- Prune appelle `wait_index_idle` comme Bkp/Restore ; Report s'annonce par `report-running.lock` (déjà vu par le
  moniteur). Tous n'attendent plus que le temps que le moniteur (0,5 s) tue le borg en cours.
- Tranche : la pause compte dans le budget ; échéance pendant la pause → sortie sans `index-pending`.
- Demande d'arrêt aussi vérifiée entre les phases SQL ; une unité arrêtée compte comme une pause même si la demande a
  déjà disparu quand on la relit (`_kill_outcome`). Bkp qui n'obtient pas le tour d'Index en 120 s : `index-pending`.
- DbEncrypt/DbDecrypt/DbRekey refusent aussi de démarrer si un Index est en pause (`_db_locks_busy`).
- kill -9 d'un Index en pause : `index-paused.lock` orphelin, retiré par le prochain Index (PID mort).
- `Index` est incrémental : `diff_indexed_pairs` garde la sentinelle de chaque paire ; une reprise saute les paires
  déjà traitées.

### Dernier Prune par nick (1.0.232, story 125b)

`BorgHelper.prune()` (seul point d'écriture : CLI, cron, liste, `-n ALL`, `-c Bkp,Prune`, `AFTER_BKP`, `POST /prune`) tient
`CACHE_DIR/<conf>-<nick>-prune-last.json` (0600, tmp + `os.replace`, jetable : `_BH_KIND`, `cleanup_scan`) : `running` au départ
(`pid` + `pid_start` = champ 22 de `/proc/<pid>/stat`, même pour un refus 3/2), puis `ok` / `error` / `refused` / `interrupted`
(Ctrl-C : `KeyboardInterrupt` ou `SystemExit(130)`, relancé). Aucun gestionnaire SIGTERM : un Prune tué (délai de `POST /prune`, kill) ne
laisse que `running` ; `read_prune_last` le rend `interrupted` quand le processus (pid + starttime) n'existe plus (PID repris : mort ; starttime
inconnu : existence seule). Gain = avant − après, calculé à l'endroit où les deux mesures de 101 sont en main (`gain_unknown` : `before`, `after`,
`concurrent`). Un échec garde `last_ok` (dernier succès). `sentry_alert('prune_error')` pour `error` et `refused` (`interrupted` : le
watcher WWW, `_check_prune_fail`, réservations `<nick>#prune` pour le push et `<nick>#prunesentry` pour Sentry, clé = `started_at|pid`). Un échec
d'écriture donne un `[WARN]`, jamais un autre code ; `dryrun=True` (bibliothèque, pas d'option CLI) n'écrit rien. Un nick absent du rc : `_prune_run` seul, rien enregistré. `last_failure` {state, finished_at, code, message} : porté par `running` et par chaque échec jusqu'au prochain `ok` (`_prune_failure_of`). Clé de réservation du watcher : `started_at|pid`, plus une mémoire par worker (`_PRUNE_HANDLED`) ; `_check_prune_fail` tourne dans son propre `try` du passage. `_access_fp` contient `prune-last.json` (un échec n'écrit rien dans
`history.db`). Pas de schéma `history.db` : l'historique long reste `repo_stats`.

### Résultat du dernier Index par nick (1.0.149, story 12)

Un Index détaché (`POST /index`, cron) écrit sa sortie nulle part : un échec ou un « Index déjà en cours » était
invisible. Chaque `Index` CLI (toutes options, `-n ALL` compris) écrit donc, après chaque nick, le résultat de son
passage dans `CACHE_DIR/<conf>-<nick>-index-last.json` (0600, fichier temporaire puis `os.replace`) :

```json
{"nick": "srv", "started_at": "2026-09-28T10:00:00+02:00", "finished_at": "2026-09-28T10:02:13+02:00",
 "outcome": "busy", "code": 0, "via": "http", "message": "srv: Index déjà en cours …",
 "last_failure": {"finished_at": "2026-09-28T09:00:41+02:00", "outcome": "error", "code": 2, "via": "cli",
                  "message": "[ERREUR] srv: borg list a échoué : …"}}
```

- Heures : locales, ISO avec décalage (`_iso_now`) : l'UI calcule l'âge juste quel que soit le fuseau du navigateur.
- `outcome` : `ok` (code 0), `error` (code 1, 2 — `borg list` en échec depuis 1.0.175 — ou exception), `refused` (code 3), `busy` (« Index déjà en cours » au
  démarrage : code 0, rien fait), `deadline` (échéance atteinte pendant l'attente du tour, code 0). `busy`/`deadline`
  sont notés par `index()` dans `_index_outcome[nick]`, le code de retour ne les distingue pas. Un Index qui a
  travaillé puis passé la main (pause refusée, tour repris par un autre) est `ok`.
- `SystemExit` (`sys.exit` dans `index()` : base occupée, schéma…) : issue selon son code, comme la sortie du
  processus (3 → `refused`, 0/`None` → `ok`, texte → `error` avec ce texte en message).
- `last_failure` : un `busy`/`deadline` recopie l'échec précédent (`error`/`refused`, ou son `last_failure`) ; un `ok`,
  `error` ou `refused` n'en a pas. Le badge « ⚠ Index en échec » tient ainsi jusqu'au prochain `ok`.
- `via` : `http` si `BORGHELPER_VIA=http` (posé par `_launch_bkp_detached` de borgHelperWWW pour `cmd='index'`
  seulement), sinon `cli`.
- `message` : vide pour `ok` ; sinon le texte de l'exception (ou de `sys.exit`), ou des lignes affichées depuis le
  début du nick, tronqué à 500 caractères. Ces lignes viennent de la file `_PRINT_TAIL` de `printer` (200 lignes au
  plus, marque absolue `_print_mark` : la troncature de la file ne décale pas le début du nick).
  - Échec ou refus (1.0.150) : la dernière ligne qui commence par `[ERREUR]`, et jusqu'à 2 lignes de détail indentées
    qui la suivent (`[ERREUR] DB occupée : … | -> database is locked | Un autre processus tient un verrou …`). Sans
    `[ERREUR]` : les 3 dernières lignes non vides sans `[WARN]` (celles du nick d'abord), sinon toutes.
  - `busy`/`deadline` : les 3 dernières commençant par `<nick>:` ou contenant `[WARN]`, sinon toutes.
  - Erreurs marquées `[ERREUR]` depuis 1.0.150 : `borg list` en échec, période `-b`/`-B` invalide, refus `--rebuild`
    (pas le même refus dans une tranche ordinaire, qui continue), première ligne des diagnostics de base
    (`_db_open_fail`, `_db_schema_fail`) pour toutes les commandes.
- Une exception d'`index()` (y compris `KeyboardInterrupt`) est écrite en `error` puis relancée. Une écriture ratée
  (disque, encodage : UTF-8 imposé) n'est qu'un `[WARN]`, jamais l'échec de l'Index. Un Index tué (SIGKILL) ne laisse
  que le résultat précédent.
- Seul le dispatch CLI `Index` écrit : l'Index de fin de Bkp (`backup()`) et un `index()` appelé en bibliothèque
  n'écrivent rien. Un ⚠ reste donc affiché après un Bkp réussi jusqu'au prochain `Index` CLI réussi (cron horaire).
- Fichier jetable, hors `history.db` : aucun schéma, aucune migration ; `read_index_last` rend `None` s'il est absent
  ou illisible. `/access` le relaie tel quel (`index_last`), l'UI en tire ses badges.

---

## Gestion du volume de `diff_index`

### Diagnostic : `IdxTop`

`IdxTop` parcourt `diff_index` en streaming (batch 50 000 lignes) et regroupe les entrées par préfixe de répertoire en Python. Aucun `GROUP BY` en SQL — la profondeur configurable (-p) permet de voir à n'importe quel niveau d'arborescence.

```
IdxTop -n nick [-N top] [-p profondeur]
    ↓
stream diff_index WHERE nick=?  (fetchmany 50000)
    ↓
get_prefix(path, depth)
    chemin absolu   : '/var/lib/docker/overlay2/abc/diff/usr/...' → depth=3 → '/var/lib/docker'
    chemin relatif  : 'home/_Dockers/example/data/file.gz'        → depth=3 → 'home/_Dockers/example'
    chemin court    : '/etc/nginx/nginx.conf'                      → depth=3 → '/etc/nginx/nginx.conf' (inchangé)
    ↓
defaultdict accumule count + sum(size) par préfixe
    ↓
top N par count (nombre d'entrées, pas le poids) → prettytable
```


### Diagnostic par diff : `DiffTop`

`DiffTop` est comme `IdxTop` mais ciblé sur une seule paire d'archives plutôt que l'ensemble du `diff_index`. Utile pour savoir quelle arborescence a provoqué le plus de changements lors d'un backup précis.

```
DiffTop -n nick [-N top] [-p profondeur] [-b archive-old,archive-new]
    ↓
sans -b : dernière paire de diff_indexed_pairs (ORDER BY indexed_at DESC)
    ↓
stream diff_index WHERE nick=? AND archive_old=? AND archive_new=?  (fetchmany 50000)
    ↓
get_prefix(path, depth)  — même logique que IdxTop
    ↓
defaultdict accumule par préfixe :
    added_n / added_s (size_after)
    removed_n / removed_s (size_before)
    modified_n
    total = added_n + removed_n + modified_n
    ↓
top N par total → prettytable (colonnes : total, +nb, +taille, -nb, -taille, =nb, taille)
```

### Nettoyage rétroactif : `IdxPurge`

Supprime en masse les entrées `diff_index` correspondant à un préfixe ou un glob, puis recalcule `diff_indexed_pairs.entry_count` et compacte le fichier.

```
IdxPurge [-x <pattern>] -n nick [-D]
    ↓
sans -x : lit IDX_EXCLUDE/IDX_INCLUDE du borghelperrc → construit condition SQL
avec -x : pattern explicite (préfixe ou glob)
    ↓
COUNT + SUM sur diff_index (dry-run ou confirmation)
    si -D → affiche volume, s'arrête
    ↓
agrégat des entrées visées par (paire, change_type) : COUNT, SUM(COALESCE(NULLIF(size_after,0),size_before,0))
    (chiffré : pendant la sélection en Python) — même taille qu'à l'Index (_run_diff)
    ↓
DELETE FROM diff_index WHERE nick=? AND (path=? OR (path>=? AND path<?))   # préfixe (intervalle 'p/'..'p0')
DELETE FROM diff_index WHERE nick=? AND path GLOB ?                          # glob (plain) ; chiffré : voir « Requêtes sur les chemins »
    ↓
UPDATE diff_indexed_pairs SET entry_count = (SELECT COUNT(*) ...)    # recalcul
    ↓
PRAGMA wal_checkpoint(TRUNCATE) ; PRAGMA data_version → v0
VACUUM INTO 'diff.db.vacuum_tmp'  (même répertoire → évite /tmp saturé)
PRAGMA journal_mode=WAL sur la copie (1.0.137 : VACUUM INTO produit du mode « delete »)
_swap_db('diff.db', 'diff.db.vacuum_tmp')   (1.0.138 : API backup, jamais os.replace)
    ├── opération prioritaire (priority.lock d'un autre processus) → reporté, base intacte
    ├── data_version ≠ v0 (écriture après la copie) → nouvel essai, puis reporté, base intacte
    └── erreur SQLite : entrées supprimées, espace non récupéré, message
```

**Mode WAL conservé (1.0.137).** `VACUUM INTO` produit une base en mode journal `delete` (vérifié sur SQLite
3.37.2 : octets 18-19 de l'en-tête à `01 01`). Avant 1.0.137, `diff.db` restait donc hors WAL après chaque `Prune` ou
`IdxPurge`, et l'ouverture suivante relançait `PRAGMA journal_mode=WAL`. Ce changement de mode exige un accès
exclusif et échoue **immédiatement** (le délai d'attente ne s'y applique pas) dès qu'un autre processus a la base
ouverte : « database is locked ». `ensure_diff_db` l'affichait comme « DB corrompue… Supprimez le fichier », puis
faisait `sys.exit(1)`. Appelé par le watcher de borgHelperWWW, ce `SystemExit` passait au travers du
`except Exception` et arrêtait le serveur. Trois corrections :

- `_vacuum_db` remet la copie en WAL avant de la mettre en place (elle est encore privée, aucun concurrent) et vide
  le WAL avant la copie (un `-wal` resté plein pourrait sinon être rejoué sur la nouvelle base) ;
- `_ensure_wal` (dans `ensure_diff_db`/`ensure_cache_db`) ne demande le passage en WAL que si la base n'y est pas, et
  s'il est refusé pour cause de verrou, garde la base dans son mode courant (utilisable) : le prochain ouvreur sans
  concurrent la repassera en WAL. Ces deux fonctions ouvrent désormais avec `timeout=60` comme les autres sites ;
- `_db_schema_fail` : un verrou (`locked`/`busy`) s'affiche « DB occupée … ne PAS supprimer le fichier », jamais
  comme une corruption (supprimer `diff.db` ferait perdre l'historique mesuré).

Contrôle `CodecSelfTest` dédié (base `delete` + écrivain actif : le `PRAGMA` brut échoue, `ensure_diff_db` passe).

**Bascule `_swap_db` (1.0.138).** Remplacer une base servie par un autre fichier passe par une seule fonction,
`_swap_db(live, new, nick, abort, changed, keep_new=False)` (`keep_new`, 1.0.143 : fantôme gardé si la copie est
annulée), qui utilise l'API backup de SQLite : le contenu de `new` est recopié par
tranches de pages dans `live`, puis `wal_checkpoint(TRUNCATE)`, et `new` est supprimé. Mesures qui ont fixé ce choix
(SQLite 3.37.2, 4 lecteurs dont 2 persistants, 1 écrivain, WAL servi non vide) :

| Méthode | Résultat |
|---|---|
| `os.replace` seul (avant 1.0.138) | les nouvelles connexions rejouent l'ancien `-wal` sur la nouvelle base : environ 286 000 erreurs « no such table », ancien contenu réapparu |
| connexion exclusive puis rename | `database is locked` immédiat dès qu'une autre connexion est ouverte : impossible |
| `os.replace` + suppression `-wal`/`-shm` | pas d'erreur, mais les connexions ouvertes restent sur l'ancien fichier et y perdent leurs écritures |
| API backup | aucune erreur ni mélange, toutes les connexions voient la nouvelle base, écritures conservées |

Les verrous de SQLite font le travail : un lecteur voit l'ancienne base ou la nouvelle, jamais un mélange ; les
écrivains attendent la fin de la copie (100 Mo : 0,3 s de copie + 0,2 s de checkpoint ; story 84, D198, mesuré sur le SSD NVMe du poste de test (Samsung PM9A1) : `diff.db` de 370 Mo en 3,2 s, 699 Mo en
5,5 s, 116-127 Mo/s ; écrivains lancés ~1 s après le début de la copie — défaut de sqlite3 5 s, `timeout=60`, reprise 300 s — :
tous écrivent, attente 2,2 s puis 4,4 s, rien perdu ; un écrivain présent dès le début attend toute la copie : au défaut de 5 s,
« database is locked » dès ~550-600 Mo ; plafonds : 60 s ≈ 7 Go, reprise 300 s ≈ 34 Go — moins sur un disque plus lent ou NFS). Depuis 1.0.205, tout écrivain de
`diff.db` qui peut tourner pendant une bascule (fantôme sous index-running.lock ; compactage d'IdxPurge, qui ne prend aucun
verrou — un Index tourne en même temps — ; compactage de Prune et DelBkp sous priority.lock) ouvre la base avec `timeout=60`
ou passe par `_with_lock_retry` (300 s) : `indexsnap`, `_index_select_pairs`, `_index_finish`, `_shadow_swap` (après la
bascule), `_db_migrate_run`, `db_rekey` et `archive_view_check(repair=True)` étaient au défaut de 5 s (`archive_view_check(db_path, repair, timeout=60)` :
borgHelperWWW passe `timeout=2` et réessaie à la passe suivante de son contrôle périodique ; l'état de la vue est relu sous
`BEGIN IMMEDIATE` avant DROP/CREATE VIEW, par `_repair_archive_view`, partagée avec `ensure_diff_db` ; « database is locked » :
aucun `[WARN]` — prédicat `_db_busy` de borgHelper sur l'exception rendue par `archive_view_check(…, errors=[])` — sauf à la 3e
passe verrouillée consécutive du nick (`_SCHEMA_BUSY`, remis à zéro par une passe sans erreur) : le `[WARN]` habituel, une fois ;
`_repair_archive_view(held=True)` sans transaction ouverte : RuntimeError). DbEncrypt/DbDecrypt (`_db_migrate_run`) et DbRekey
font leur KDF (`_enc_header_build`, `_enc_header_unlock`) HORS de tout verrou d'écriture, puis prennent le verrou
(`BEGIN IMMEDIATE`), relisent l'en-tête et l'exigent identique à celui de la KDF (sinon « en-tête changé entre-temps —
relancer »), revérifient `_db_locks_busy` et font la première écriture d'en-tête dans la même transaction (`held=True`) ;
une `sqlite3.OperationalError` sous ce verrou (verrou : « en-tête verrouillé (…) — relancer » ; disque plein, lecture seule,
E/S : « … — relancer ») devient DbModeError, toute autre `sqlite3.DatabaseError` (base abîmée) DbTamperError — `[ERREUR]`
habituel, jamais une trace brute, même règle pour DbEncrypt, DbDecrypt et DbRekey ; `_enc_header_write`/`_enc_header_cas` avec
`held=True` sans transaction ouverte : RuntimeError avant toute écriture. Délais courts voulus, sans
perte : `_recheck_zero_pairs` et `_drop_orphan_exclusions` (2 s, refaits au prochain Index), `ensure_diff_db`/`ensure_cache_db`
en lecteur (2 s, rien écrit si occupée), réparation de vue de borgHelperWWW (2 s, passe suivante). Garde AST
CodecSelfTest « écrivains de diff.db : … » (délai ≥ 60 s jugé par valeur, `_with_lock_retry`
réellement passé, ou liste blanche par appel avec raison : cache.db, history.db, fichiers jamais servis, lecture seule, délais courts voulus ;
reprise comptée seulement sans `max_wait` court et pour une fonction imbriquée jamais appelée directement ; délai conditionnel
d'`ensure_*` : branche écrivain jugée par valeur, branche lecteur en liste ; appelants d'une fonction acceptée par le défaut de
son paramètre vérifiés — mot-clé, position, `Classe.méthode(obj, …)`, `**kw` signalé. Limites connues, reportées : paramètre
de délai relié par `with … as`, `except … as`, `import`, `nonlocal`/`global` ou `match`, non vu comme une réaffectation). Pic disque : base servie +
WAL (taille de la nouvelle) + nouvelle base. `abort()` est évalué entre deux tranches (opération prioritaire : la
copie est annulée, la base reste l'ancienne). `changed()` est évalué après la première tranche, quand la copie tient
déjà le verrou d'écriture : s'il est faux, aucune écriture ne peut plus être écrasée. Au moins deux tranches, car
CPython appelle le rappel de progression aussi après la dernière tranche, copie déjà validée. `_vacuum_db` s'en sert
avec `changed` = `PRAGMA data_version` différent de celui relevé avant `VACUUM INTO` ; auparavant, une écriture faite
entre la copie et le remplacement (par exemple `bkp_status` d'un Bkp) était écrasée sans message. Face à un écrivain
continu, le compactage est reporté (mesuré, sans perte). La copie de compactage porte le PID (`.vacuum_tmp.<pid>`) ;
`_vacuum_leftovers` ne supprime que les restes orphelins (processus disparu, ou ancien nom sans PID). `_swap_db`
refuse une copie absente, vide ou d'une seule page (`invalid`, jamais `_open_db` qui la créerait vide). Sa connexion à
la base servie a un délai de 1 s : une tranche bloquée par un écrivain rend la main (`SQLITE_BUSY`), `abort()` est
sondé et l'attente totale bornée (`busy_limit`, 120 s). Rappel de CPython : il passe aussi sur `SQLITE_BUSY` (rien
copié) et sur `SQLITE_DONE` (copie validée) ; seul le premier appel sur une tranche réussie teste `changed()`. Les
`wal_checkpoint(TRUNCATE)` sont lancés avec `busy_timeout=0` : en attente de lecteurs, TRUNCATE bloque les nouveaux
écrivains. `_set_pid_lock` écrit le verrou par fichier temporaire + `os.replace` : lu vide pendant son écriture, il
était pris pour orphelin et supprimé. Contrôles `CodecSelfTest` multi-processus : lecteurs, écrivain pendant 5 compactages, annulation,
compactage sous `priority.lock`, kill -9 au milieu de la copie, base chiffrée.

**Verrous POSIX et réouverture d'une base tenue (1.0.210, story 94).** Les verrous de SQLite sous Unix sont des verrous
POSIX (`fcntl`), par processus et par fichier : `close()` de N'IMPORTE QUEL descripteur d'un fichier les retire tous, y compris
ceux des connexions SQLite déjà ouvertes par ce processus — SQLite n'en sait rien (son décompte interne le croit toujours
verrouillé) et ne les reprend pas (« How To Corrupt An SQLite Database File », §2.2). Jusqu'à 1.0.209, `_open_db` (rôles
`write`/`admin`, depuis 1.0.100) faisait `os.open(path, O_RDWR|O_CREAT, 0600)` puis `os.close` à CHAQUE ouverture, base
existante comprise, pour la créer en 0600 : toute réouverture d'une base que le processus tenait déjà le rendait invisible aux
autres processus, jusqu'à la fermeture de toutes ses connexions. C'est le cas de tous les appelants de `_swap_db` — `_vacuum_db`
(IdxPurge, nettoyage après Prune : `conn` tenue pour `changed`), bascule du fantôme (`watch` tenue) — dont `dst` est ouverte par
`_open_db(admin)`, et des processus à plusieurs connexions (fils d'Index, borgHelperWWW). Un autre processus qui fermait alors
sa dernière connexion obtenait le verrou EXCLUSIVE, se croyait seul et supprimait `-wal` et `-shm` (checkpoint de fermeture) :
sous une copie en cours, un écrivain d'un autre processus écrivait dans de nouveaux `-wal`/`-shm` sans attendre la copie et son
écriture était perdue ; un processus qui gardait l'ancienne mémoire partagée et ouvrait une nouvelle connexion lisait un `-wal`
recréé vide : « disk I/O error », `SQLITE_IOERR_SHORT_READ`, puis « database disk image is malformed », durablement. Sans copie en
cours ni nouvelle connexion ouverte après la suppression, pas de dommage : le processus aveugle reste cohérent dans son propre
`-wal`. Mesures et journaux : CHANGELOG 1.0.210, `work/s94/meas/ev/`.

Correctif : `_db_create_file(db_path)`, seul `os.open` d'une base du code de production, appelée par `_open_db` (rôles
`write`/`admin`) : `O_CREAT|O_EXCL` sur le chemin donné (non résolu) — un fichier existant n'est jamais ouvert (EEXIST) ; le
fichier qu'elle vient de créer est refermé aussitôt. Cette création et TOUS les `sqlite3.connect` d'`_open_db` (lecteur
`mode=rw`, `create_file=False`, écrivain) se font sous le verrou de leur chemin (`_db_path_lock` : clé `os.path.abspath`, dict
protégé par un verrou court sans aucune E/S ; remis à neuf dans l'enfant d'un fork) : un autre fil ne peut pas ouvrir par
`_open_db`, sous le même nom, la base neuve avant ce `close()` — sinon ses verrous tomberaient pour toute la vie de sa
connexion ; un `open()` bloqué (NFS, autofs, FUSE figés) ne gèle que les ouvertures de sa base. Limite : un lien et sa cible
sont deux clés. Les `sqlite3.connect` directs hors `_open_db` (`_db_probe`, lectures `mode=ro`) ne l'attendent pas :
`_db_probe` saute un fichier de 0 octet, les autres lisent des bases déjà créées. EEXIST sans fichier présent = lien pendant :
`os.open(…, O_RDWR|O_CREAT, 0600)` sur le chemin donné, non résolu, comme 1.0.209 — le noyau suit le lien avec ses protections
(`fs.protected_symlinks`), cible créée en 0600 quel que soit le propriétaire du lien (jamais `os.path.realpath`, qui les
contournerait). Gardes CodecSelfTest : AST (`_file_open_scan`, liste blanche `_FOG_WL` par famille de
chemins et nombre exact, `_FOG_EXCL` : O_CREAT|O_EXCL exigé, sauf un O_CREAT seul dans `except FileExistsError` ; limites : compte par (fonction, type
d'appel), ouvertures faites dans une bibliothèque — tarfile, shutil.move, filecmp, zipfile — et `dir_fd=` non vues, alias,
`getattr`, import nommé) et crochet d'audit
(`_held_open_hook`, `_HELD_GUARD` : évènement `open` sur une base tenue — cibles de `/proc/self/fd` dont l'en-tête, lu par `pread`
sur le descripteur existant, est celui de SQLite — ou son `-wal`/`-shm` ; création exclusive jamais relevée ; selftest seulement ; limites : base de 0
octet non reconnue, chemin relatif avec `dir_fd=` résolu contre le dossier courant, ouvertures de fils démons d'un contrôle
antérieur attribuées à la mesure), chacune prouvée par ses témoins (forme 1.0.209, `open(db_path,'rb')` dans `_vacuum_db`). `_swap_db`
inchangé (contrat, messages, codes, coût). Restore à plat vers CACHE_DIR (`shutil.copy2` sur des bases en service) : reporté
(revue 94 row 11).

**Suppression d'une base : `_unlink_db` (1.0.149).** Retirer une base et ses `-wal`/`-shm` passe par une seule
fonction, `_unlink_db(path)` (fichiers absents ignorés), appelée par `_swap_db` (nouvelle base après copie ou
refusée), `_vacuum_db` (copie de compactage) et `_shadow_discard` (fantôme jeté). Avant, ces trois lignes étaient
écrites quatre fois (F3 de la rétrospective).

**`SystemExit` dans borgHelperWWW (1.27.6 / 1.27.7).** borgHelper est aussi importé comme bibliothèque par
borgHelperWWW, et plusieurs de ses fonctions font `sys.exit` (rc invalide, base occupée ou corrompue). Dans le
processus du serveur, un `SystemExit` non intercepté arrête la boucle asyncio (watcher : serveur arrêté) ou rend le
serveur muet (route HTTP). Le watcher intercepte `(Exception, SystemExit)` par nick et dans sa boucle. Les routes
passent par `_ExitGuardRoute` (classe de route FastAPI de `app` et `router`), qui convertit le `SystemExit` en 500
autour du traitement de la route, dépendances comprises. Intercepter plus haut ne marche pas : le middleware http
exécute la route dans une tâche séparée. Toute nouvelle route déclarée sur `app` ou `router` hérite de la
protection ; `push_selftest` vérifie qu'aucune route n'y échappe.

**`configparser.Error` dans une route (1.34.1, story 96, revue 96).** Rc devenu illisible pendant que le serveur tourne : les
lectures du rc dans le processus (`_cfgread`, `cfgreadnicks`, `BorgHelper()` d'un rc…) levaient l'erreur de configparser jusqu'à
uvicorn — 500 « Internal Server Error » et, au journal, la trace dont la dernière ligne recopiait la ligne brute du rc (baseline,
`www-avant`, deux rc cassés × 120 appels : 186 traces, 62 occurrences du secret). `@app.exception_handler(configparser.Error)`
(`_rc_unreadable`) garde la même réponse et n'écrit qu'une ligne : `[ERREUR] rc illisible pendant <méthode> <route> (<rc>) : ligne
N : nature` (`_rc_err_text`). `_etxt_rc(x)` (erreur de configparser ou d'encodage -> `_rc_err_text`, autre : telle quelle) passe
dans chaque `print` du watcher (bkp_status, push, schéma, alerte de stockage, rapprochement, par nick) et dans les messages du mode
dossier (maître illisible, rc listé « absent ou illisible », CACHE_DIR inutilisable) ; le détail du 500 « configuration
illisible » de `_check_external_ops` (actions) de même. Démarrage (`borghelperwww.conf`, `BorgHelper(CFGFILE)` en `-C`,
`_validate_groups_paths_startup`, revue 2 : `_apply_conf_section` de `borghelperwww.conf` et de `[_borgHelperWWW]`, qui
interpole chaque réglage — valeur à `%`, clé d'API comprise) : `_rc_unreadable_exit` — `sys.exit('[ERREUR] <fichier> illisible,
ligne N : …')`, jamais la trace. Revue 2 : l'échec de rapprochement du watcher (erreurs réunies dans un `RuntimeError`) passe aussi
chaque erreur par `_etxt_rc`. Mesure finale (`work/s96/www_e2e_final.py`, `-C` et dossier, HOME de bac, rc sans `=`, sans section, `%(x)s`, watcher à 3 s,
chaque route de l'openapi sauf `{…}` et `/api/login`, nick et ALL) : 0 réponse sur 192 et 0 occurrence ni trace au journal, par
mode ; démarrage refusé en une ligne. Contrôle : push selftest « routes : rc illisible (configparser) -> 500 inchangé … ».

**Pourquoi `VACUUM INTO` et pas `VACUUM` ?** `VACUUM` écrit son fichier temporaire dans `/tmp`, qui peut être sur une partition séparée et pleine même si le filesystem du `diff.db` a de l'espace. `VACUUM INTO chemin` crée la copie compacte dans le même répertoire, utilisant l'espace libre du bon filesystem.

**Préfixe vs glob :**
- Préfixe (pas de `*?[`) : `path = ? OR (path >= 'préfixe/' AND path < 'préfixe0')` — correspondance exacte de répertoire, sensible
  à la casse, `%`/`_` littéraux (un préfixe vide ne cible rien) ; en chiffré, bornes fournies par `PathCodec.prefix_bounds`
- Glob (`*?[` présents) : SQLite `GLOB` — `*` matche tout y compris `/` ; en chiffré, évalué en Python (`_glob_regex`) sur les
  chemins décodés, en réduisant les lignes candidates par l'intervalle du dernier répertoire littéral du motif quand il existe,
  puis `DELETE` par `id`

**Modes de `IdxPurge` :**

| Invocation | Comportement |
|------------|--------------|
| `IdxPurge -x <pattern>` | Purge un pattern explicite (préfixe ou glob) |
| `IdxPurge` (sans `-x`) | Lit `IDX_EXCLUDE`/`IDX_INCLUDE` du borghelperrc, construit la condition SQL dynamiquement, purge tout ce qui serait exclu par les filtres actuels |

Sans `-x`, la condition SQL est construite à partir de tous les patterns de la config :
```
IDX_EXCLUDE seul  → DELETE WHERE nick=? AND (p1 OR p2 OR ...)
IDX_INCLUDE seul  → DELETE WHERE nick=? AND NOT (p1 OR p2 OR ...)
Les deux          → DELETE WHERE nick=? AND (NOT (includes) OR (excludes))
```

**Exclus (1.0.154) :** `BEGIN IMMEDIATE`, puis agrégat (clair : SQL ; chiffré : lignes réellement supprimées par id, même paire, type et chemin stocké qu'à la sélection) et `DELETE`, puis l'agrégat est ajouté à `diff_excluded_stats` par upsert qui additionne (`ON CONFLICT … DO UPDATE SET file_count=file_count+excluded.file_count, …`). Les stats (`_diff_stats_for_nick`, IdxTop) ne bougent donc pas (sauf `modified` à taille après nulle : taille avant comptée ; 1.0.211 : lignes écartées par les comptes par inode rangées sous `… hardlink`, hors comptes ; marque `approx` calculée sur les seules lignes indexées), DiffTop affiche les exclus d'une paire vidée, et une paire vidée garde des exclus : la révision des paires vides de 1.0.153 (`_recheck_zero_pairs`, paires à 0 entrée **sans exclu**) ne la reprend pas. Limite (bases d'avant 1.0.116, story 80 D203, mesurée en 1.0.202) : une paire écrite sans tailles par un Bkp d'avant 1.0.116 (lignes de `borg create --list`) puis vidée par `IdxPurge -x` a des exclus de `total_size` 0 — lus par `_diff_stats_for_nick` (moitié « taille » des `modifications` de Report et ArchiveHistory), IdxTop et DiffTop ; jamais refaite par `_recheck_zero_pairs` (exclus présents), et la refaire ferait revenir les entrées purgées par `-x`. 1.0.162 : un `removed` sans taille (répertoire ancien ou synthétique) est rangé sous `removed directory` (`_XCT`), pour que les comptes de Report (fichiers ordinaires) restent inchangés par la purge ; les exclus écrits avant 1.0.162 gardent leur `removed`.

**Conseil Index (story 112, décision de l'utilisateur Q88-1 = B ; revue 1) :** `_hl_stale_pairs(conn,nick)` rend l'ensemble des paires qui ont une valeur gardée (`diff_pair_hl`) dont l'empreinte (`_hl_fps`, la comparaison de `_hl_get`, limitée aux archives nouvelles gardées) n'est plus la bonne — paire sans valeur ou valeur d'une paire disparue : pas comptée. `_idxpurge` le lit AVANT la purge (hors verrou d'écriture, après le retour de `-D`) et APRÈS `conn.commit()` (jamais sous le verrou ; toute exception du compte : pas de conseil, la purge est faite). Si l'ensemble d'après contient une paire absente de celui d'avant, dernière ligne (après le compactage) `  <nick>: lancer Index pour recalculer les comptes (borgHelper -c Index -n <nick>)`, une par nick ; vaut aussi pour une purge de snapshots seule (génération des sentinelles). Jamais en `-D`, jamais quand il n'y a rien à purger, jamais avec `advise=False` (`idxpurge(..., advise=False)` : purge interne du fantôme de `_shadow_swap`). IdxPurge ne relance pas la passe de calcul (décision 7). borgHelperWWW : `POST /idxpurge` (admin) relaie le `stderr` tel quel.

**Purge snapshots intégrée :** en fin d'opération (même s'il n'y avait rien à purger dans `diff_index`), `IdxPurge` appelle `_snapurge_check`/`_snapurge_exec` et supprime les snapshots (`archive_snapshot` + `archive_snapshot_indexed` + `snap_excluded_stats`) dont l'archive dépasse `IDX_SNAP_KEEP`. Un seul commit SQLite et un seul VACUUM pour les deux opérations.

**Workflow recommandé :**
```
IdxTop → identifier → modifier IDX_EXCLUDE dans borghelperrc → IdxPurge (sans -x)
```
`IDX_EXCLUDE` empêche les futures indexations d'ingérer ces chemins ; `IdxPurge` purge l'historique déjà en base.

---

## SQLite verrouillé pendant l'indexation

Si `Index` ou `Bkp` tente d'écrire dans `diff.db` alors qu'un autre processus (backup ou restauration sur le même dépôt) tient un verrou SQLite, l'opération attend automatiquement au lieu d'échouer.

```
store_diff_entries / store_archive_stats / store_archive_snapshot
_diff_keep_purge / store_excluded_diff_stats / store_excluded_snap_stats
    ↓
_with_lock_retry(fn, max_wait=300)
    ├── fn() réussit → retour immédiat
    └── OperationalError "database is locked"
            → message "SQLite verrouillé — attente déverrouillage (max 300s)..."  (une seule fois)
            → sleep 2 s → retry fn()
            → ... jusqu'à max_wait secondes
            └── si toujours bloqué après 300 s → re-raise → erreur normale
```

- Chaque tentative ouvre et ferme sa propre connexion (`try/finally conn.close()`) — aucune fuite de connexion entre deux essais
- La valeur `max_wait=300` couvre les backups longs sans attendre indéfiniment

## Report sur dépôt occupé

Si `Report` est lancé pendant un `Bkp`, `Restore` ou `Index`, borgHelper détecte le lock actif et bascule automatiquement en mode base uniquement pour ce nick.

```
Report démarre pour nick N
    ↓
check_priority_lock(N) || check_index_running(N)
    ├── False → prep_report() normal (appels borg)
    └── True  → message "dépôt occupé — rapport depuis la base uniquement"
                 prep_report_from_db() :
                   archive_stats → tailles, durées, dates
                   diff_index    → statistiques +/-/=
                 champs borg-only (taille/unique_csize, récupérable, reste) → vides
```

Chaque nick est évalué indépendamment — un rapport multi-nick peut mixer des données online et offline.

### Filet sur le verrou du dépôt, marqueur vivant = en cours, Bkp en cours sans archive en base (1.0.228, story 122)

**Cause (mesurée, 11 cas, `work/s122/reproduction.md`).** `report()` ne choisit la base que si `_bkp_live()` ou `_bkp_neighbor()` PROUVE un
Bkp vivant. Les marqueurs sont par `CACHE_DIR` et par préfixe de rc (`_bkp_marker_base`) : un Bkp d'un autre `CACHE_DIR`, d'un autre nom de rc
ou d'un autre compte (CACHE_DIR par défaut `~/.cache/borghelper`, propre à chacun) est invisible ; le marqueur absent, une ligne `bkp_status`
périmée (`bkp_status_open().stale`, écartée par `_bkp_live` même marqueur vivant) et une `history.db` illisible (`except Exception: return
None`) aussi. Alors `prep_report` appelait borg, qui échouait sur le verrou : ligne `ERREUR`, code 2, aucune archive, alors que `report_offline`
montrait l'historique.

**Décision 1, filet.** `_borg_lock_busy(rb)` reconnaît l'échec de verrou : le texte `Failed to create/acquire the lock … (timeout)` (celui de
Report, qui n'a pas `--log-json`) ou, pour un appelant qui le passe, le msgid `LockTimeout` — MESURÉS sur borg 1.2.6 avec un verrou tenu par `borg
with-lock` (sortie brute : `work/s122/log-json-lock.txt` ; code 2 ; une ligne JSON `{"type": "log_message", "message": "Failed to create/acquire the
lock …/lock.exclusive (timeout).", "levelname": "ERROR", "name": "borg.archiver", "msgid": "LockTimeout"}` avec `--log-json`) ; un `LockFailed`
— `(Permission denied)` — n'est pas un dépôt occupé ; le verrou du cache borg (deux Report du même compte en même temps) l'est aussi, au sens large. `_boex_last_modified` et `cacheJsonBoexWithLM` lèvent alors
`RepoBusyError` (sous-classe de `RuntimeError`, MÊME message : tout autre appelant — Index, etc. — est inchangé) ; `report()` seul l'attrape
autour de `prep_report` (jamais autour de `prep_report_from_db`) et appelle `_report_busy_fallback` : `prep_report_from_db(nick)`, puis (revue 1
rows 3 et 6) l'annonce stderr (`_REPORT_BUSY_TXT`) SEULEMENT après le succès de la lecture, suivie de `<nick> : borg : <message de borg> — s'il persiste :
borg break-lock (si aucun borg ne tourne)` et, pour un dépôt local (`_repo_local_path`), de l'âge du verrou (mtime de `lock.exclusive`) — un verrou
orphelin d'un autre hôte, que borg ne casse pas seul, ne passe pas pour un état passager ; drapeau `busy`. Base absente (`_msg` « diff.db absent »)
ou illisible : `_BusyFallbackError` -> la ligne `ERREUR` d'avant, code 2 — UNE seule `[ERREUR]` (cause de la base d'abord ; celle des `sys.exit` des bases n'est jamais répétée,
A51). Le message de borg entier est dans cette `[ERREUR]` (base absente, exception ordinaire) ou, revue 2 R2-5 (`_report_busy_advice`, la même ligne que le repli réussi),
sur une ligne à part non `[ERREUR]` — `<nick> : borg : <message> — s'il persiste : borg break-lock (si aucun borg ne tourne)` — quand l'`[ERREUR]` de la base est déjà dite (`sys.exit`, base illisible) ;
`RepoBusyError` de `cacheJsonBoexWithLM` garde le message de borg entier (`_rb_errmsg(…, cut=None)`, comme celle de `_boex_last_modified`), colonne `reste` : cause de la base entière puis « dépôt verrouillé (timeout), repli impossible ». Ligne marquée par `_report_busy_mark` (`reste` suffixé `— ⏳
dépôt occupé (Bkp ou autre opération) — rapport tiré de la base`, `-j` : `depot_occupe: true`), code par les règles ordinaires (MAX_AGE_BKP, stockage,
aucune archive : 1), jamais 2 pour ce seul motif. Rien n'est lu ni changé quand borg réussit (sortie d'un rapport sans verrou tenu : identique).
Le message d'avant borg (`check_priority_lock`) ne promet plus d'attente (aucun `--lock-wait` n'existe : borg abandonne au bout de 1 s).

**Décision 2, marqueur vivant = en cours.** Revue 1 row 1 (haute) : « vivant » = processus PROUVÉ un borgHelper lancé pour un Bkp —
`bkp_marker_proven(nick, run_id)` lit le PID du marqueur puis `/proc/<pid>/cmdline` (`_argv_is_borghelper_bkp`, revue 2 R2-1 : le DERNIER des huit premiers
éléments au nom de base `borgHelper…` sans « WWW » est le programme — le lanceur de bytecode de WWW met d'abord `borgHelper-launch.py`, puis BORGHELPER_BIN —, et
la commande que le parseur de la CLI (`_cli_guess_cmd` : dernier `-c`, options groupées `-dcBkp`/`-IcBkp`, `--` et premier non-option arrêtent) tire des arguments suivants est
`Bkp` sans casse : une valeur « bkp » d'une autre option, ou `-n bkp`, ne prouve rien) ; `_lock_holder` ne prouve rien (marqueur illisible : « vivant » sans contrôle ; PermissionError
ou démarrage inconnu : idem), et un PID repris par un autre programme ou un autre espace de PID (conteneur) a un argv étranger : la règle du délai d'AVANT
s'applique (ligne périmée écartée, « probablement interrompu », claim du watcher). `_bkp_live` (boucle des marqueurs) ne rejette plus la ligne périmée D'UN BKP PROUVÉ : le candidat porte
`depasse: True` (`stale` remis à False) -> « en cours depuis … (au-delà du délai) » (`_BKP_OVERTIME_TXT` ; JSON `au_dela_du_delai: true`,
clé présente seulement alors, dans `bkp_en_cours`, `bkp_voisin` et `bkp_state()['bkp_running']`). `history.db` illisible avec un marqueur
vivant et `strict` faux : candidat `sans_suivi` + `suivi_illisible` daté par le marqueur (la base de suivi est indisponible : même état que la trace de
1.0.196 ; un marqueur plus vieux que le délai n'y compte que s'il est prouvé ; revue 1 row 5 : erreurs de lecture seules, `_LIVE_READ_ERRORS` — toute
autre exception ne fait jamais un « Bkp en cours » ; `_bkp_live_mark` n'y applique pas la règle du Bkp précédent, dite par un `[WARN]`) ;
`strict` (Status, `bkp_state`) : l'exception comme avant (`bkp_unknown`). `bkp_state` : la ligne périmée d'un AUTRE run dont le marqueur vit
n'est plus `bkp_stale` (comme `bkp_interrupted`, 1.0.196) s'il est prouvé. `list_pending_bkp_status` (watcher) retire les lignes SANS fin dont le run a un
marqueur vivant prouvé (`bkp_live_runs`, lus AVANT la ligne — revue 1 row 16 : le marqueur est posé avant la ligne et retiré après sa fin, l'ordre inverse
réclamait « bloqué » un Bkp qui vient de finir ; illisible : liste d'avant) : ni claim, ni push d'échec, ni Sentry tant que le processus vit. Revue 1 row 2
(décision de l'utilisateur) : au-delà de 4 x `BKP_STATUS_TIMEOUT`, `_check_long_bkp` (borgHelperWWW 1.39.0, après `_check_overdue`) envoie UNE notification
`long` par run (réservation `<nick>#long` de `overdue_alerts`, clé = `run_id` du run, revue 2 R2-2 — `bkp_state(nick, with_run_id=True)` l'ajoute à `bkp_running`, forme de Status inchangée ; le `started_at` d'un même run change quand un Bkp en attente de l'Index, daté par son marqueur, reçoit sa ligne ; type d'abonnement « échec / retard » ; `sw.js` : « ⏳ Bkp anormalement
long »), sans échec ni Sentry `bkp_error`/`overdue` (revue 3, décision 7 : un événement Sentry `long`, voir ci-dessous) ; une seule notification par run (décision de l'utilisateur : pas de rappel), et l'alerte de retard (push et Sentry `overdue`) reste suspendue
tant que le Bkp vit, jusqu'à sa fin (limite assumée, R2-2 : un Bkp bloqué mais vivant pendant plusieurs jours ne donne qu'UNE notification, à 24 h par défaut, puis plus rien — ni rappel ni retard ni Sentry `overdue` — jusqu'à ce que son processus disparaisse ; à surveiller par Status, `/access` ou les cartes, qui disent « en cours depuis … (au-delà du délai) »). Revue 2 R2-3 : `_check_long_bkp` lit d'abord les marqueurs (`bkp_markers`) — le plus ancien plus jeune que 4 x délai : rien de plus ;
sinon `bkp_state` (parcours de /proc, verrou du dépôt local) tourne dans la sonde bornée du watcher (`_bounded_probe('bkplong', nick, …)`, 1 s, une seule en vol
par nick ; figée : rien à ce passage, le suivant réessaie). Limites de la preuve (délai d'avant, échec à 6 h) : Bkp lancé par la bibliothèque (`bh.backup()`, argv de
l'appelant), binaire renommé hors du lanceur WWW (nom de base sans « borgHelper »), `/proc` masqué (`hidepid`) pour le processus d'un autre compte. Orphelin (borg create vivant, borgHelper mort, SANS marqueur) : inchangé, le délai reste sa règle. Limite : le watcher ne
lit que les marqueurs de SON `CACHE_DIR` avec un rc de même nom ; un Bkp d'un autre compte reste jugé au délai. Inventaire complet des consommateurs
de l'état « périmé » (Status, Report, `/access`, cartes, watcher, retard, `bkp_reconcile`) : `work/s122/inventaire.md`.

**Décision 3 (revue 3, décision 8 : remplace « premier Bkp »).** `_report_msg_noarch` (jumelles `report`/`report_offline`) : nick sans archive en base, Bkp du nick vivant (en cours ou
en attente de l'Index) -> `aucune archive en base — Bkp en cours depuis HH:MM`, dans tous les cas, sans le conseil « lancez : borgHelper -c Index » (l'Index attend la fin du Bkp). Jamais « premier
Bkp » : ni `history.db` ni `diff.db` ne prouvent que le dépôt est vide — le Bkp crée lui-même ses deux bases (`ensure_diff_db`, `ensure_history_db`, `store_bkp_status_start`) avant borg, un nouveau `CACHE_DIR`
ou un rc déplacé les laisse neuves sur un dépôt plein, et borg n'est pas interrogé pendant le Bkp (la fonction `bkp_history_known` de la revue 2, qui n'y répondait qu'en partie, est retirée). Dépôt occupé, base présente
et vide -> `aucune archive en base — dépôt occupé` (texte seul, non vérifié contre une trace d'archive : borg est occupé, donc inconnu — limite assumée, row 37). Voisin et orphelin : texte d'avant. Code inchangé (1).

**Revue 3 (portage sur 885e44e).** *Décision 7* : au-delà de 4 x `BKP_STATUS_TIMEOUT`, `_check_long_bkp` envoie aussi un événement Sentry `long` (niveau `warning` : `sentry_alert(…, level='warning')`, type `long` de
`SENTRY_ALERTS`, `all` compris ; réservation `<nick>#longsentry` de `overdue_alerts`, clé = `run_id`) — AVANT les gardes du push : sans abonné push (ou envoi indisponible, notifications en pause), un Bkp bloqué mais vivant
n'était signalé par aucun canal ; ni `bkp_error` ni `overdue` ; l'alerte de retard (push et Sentry `overdue`) reste suspendue tant que le Bkp vit (décision). borgHelperWWW 1.39.0 sur un borgHelper < 1.0.228 (`bkp_state`
sans `with_run_id`) : l'alerte est muette, dit par UNE ligne de journal (`_long_old_borghelper`), et la règle « processus prouvé » du watcher manque aussi — prérequis : borgHelper >= 1.0.228. *Décision 9* : le repli « dépôt
occupé » dit la date du dernier Index de la base (`BorgHelperDB.last_index_date` : la PLUS RÉCENTE de `finished_at` de `index-last.json` (Index CLI « ok » : seul à l'écrire) et `MAX(indexed_at)` de `archive_snapshot_indexed` (UTC ; aussi écrite par l'Index de fin d'un Bkp, absente d'un Index sans archive nouvelle) — revue 4 R4-1 —,
sinon inconnue) : `reste` `… — rapport tiré de la base (index du JJ/MM HH:MM)`, annonce stderr identique, `-j` : `depot_occupe_index` (ISO local, présent si la date est connue). Row 30 : quand `check_priority_lock` prouve
un verrou de priorité connu (Bkp, Prune, DelBkp ; Restore le pose aussi — voir (f)), l'annonce d'avant borg (qui porte la date) est la seule, et `_report_busy_advice(prio=True)` garde le message de borg SANS le conseil `break-lock`. Row 29 : `_argv_is_borghelper_bkp`
lit le programme AVANT ses arguments — sous le lanceur `borgHelper-launch.py` c'est l'élément qui suit (nom quelconque : `BORGHELPERWWW_BORGHELPER_BIN` renommé reconnu), sinon le PREMIER élément `borghelper…` (sans « www ») parmi les huit
premiers dont la suite se lit comme une commande (`_cli_guess_cmd`) — plus le dernier : `-c Bkp -C /config/borghelperrc` et `-n borghelper1` sont prouvés ; reste non prouvé : Bkp lancé par la bibliothèque, binaire renommé HORS du lanceur,
`/proc` masqué.
*Limites documentées (row 37)* : (a) course : un Bkp qui prend le verrou entre le premier `borg info` et `prune --dry-run` de `prep_report` donne un `[WARN] … Failed to create/acquire the lock … — récupérable inconnu` en plus du repli
(sortie et code justes) ; (b) la preuve du marqueur ne lit pas `-n` : dans un `CACHE_DIR` partagé entre un conteneur et l'hôte, le marqueur d'un Bkp A tué, dont le PID est celui d'un `borgHelper -c Bkp -n B` vivant sur l'hôte démarré
avant le marqueur, est « prouvé » — A reste « en cours (au-delà du délai) » tant que B vit (cas très improbable : à lire, pas à coder) ; (c) AC de la spec : « D2 » (Report par un rc dont le préfixe n'a aucune base) est une ligne
ERREUR code 2 (Boundaries : base absente = ERREUR) — l'AC se lit avec les Boundaries ; (d) « aucune archive en base — dépôt occupé » n'est pas vérifié contre une trace d'archive (borg occupé) ; (f) Restore (`borg extract`, verrou PARTAGÉ) pose `priority.lock` : si `prio` vient d'un Restore et que `borg info` échoue quand même sur « (timeout) », le détenteur exclusif est un autre processus (peut-être un verrou orphelin) et le conseil `break-lock` est tu à tort — fenêtre étroite (un Restore bloqué par un verrou orphelin échoue vite et relâche son verrou de priorité), limite assumée (revue 4 R4-6) ; (e) sous euid 0, `chmod 000` n'empêche pas la lecture :
les sous-contrôles « marqueur illisible » (dv10) et « history.db illisible » (lb10) sont SKIP, dits ; la borne `a[:8]` de la preuve est bornée par une entrée de matrice (borgHelper au 9e élément : non prouvé).

---

## `Report --summary` : le résumé seul (1.0.225, story 104c)

Besoin (étude de la page de garde de borgHelperWWW, `work/s104/etude.md` § 1.3, 2.4) : la page de garde ne lit que `summary`, mais
`Report -o -j` calculait les comptes de modifications de TOUTES les archives (`_diff_stats_for_nick` sur tout `diff_index`, `_hl_get`/`_hl_adjust`
par paire, comptes par inode à la volée pour chaque paire sans valeur gardée) et sérialisait toutes les archives.

**Un seul code, deux profondeurs.** `report_offline(…, summary_only=True)` joue LA MÊME boucle que le Report complet (mêmes lignes d'état
sur stderr, mêmes codes de sortie, pour ce qui concerne la dernière archive — écarts voulus plus bas —, mêmes marques : `_bkp_live`, `_report_space`, `_report_space_mark`, `_bkp_absent_mark`, dépôt absent,
`_stats_error`, nick en erreur isolé) ; seules changent les lectures de `prep_report_from_db(nick, summary_only=True)` :

| | Report -o | Report --summary |
|---|---|---|
| `archive_stats` | même SELECT (même ordre, mêmes égalités de date), toutes les lignes | même SELECT, seules les deux dernières lignes servent (dernière + précédente pour `size_delta_last`) |
| mesures (`history.db`), `repo_stats`, `dfRepo` | inchangés | inchangés |
| comptes de modifications | `_diff_stats_for_nick(nick)` : toutes les archives | `_diff_stats_for_nick(nick, archives=[dernière])` : `_hl_get(archives=[dernière])`, donc `_hl_adjust` de cette paire seule si sa valeur n'est pas gardée |
| `backups`, `Prunable`, `Totaux` par nick, `filtrer_lignes` | calculés, affichés | jamais construits (`tbkps` vide) |

La ligne est la même valeur pour valeur : la correction par inode d'une paire ne dépend que de ses deux archives et de leurs snapshots (`nick_h`,
`snap_miss` sont relus pour le nick entier dans les deux chemins). `--summary` ajoute une clé privée `_raw` ({archive, last_date}) à la ligne,
retirée par `report_offline` avant toute mise en forme.

**Sortie.** Texte : `prettyTabelise(reshos)` — le premier tableau du Report complet, sans les listes de sauvegardes (`-l` : sa table de tête).
`-j` : `{borghelper_version, summary, raw}` — `summary` == celui de `Report -o -j` (clés, ordre, valeurs), `raw` par nick à ligne ordinaire
(pas pour « diff.db absent », « Aucune archive indexée », base illisible, ligne d'erreur, ni quand la dernière archive n'a pas de date :
`d2DateNSince` ne saurait qu'en faire) : `archive`, `last_date` (ISO, tel que `archive_stats`), `max_age_bkp` (flottant,
`report_max_age(cfg)`, valeur EFFECTIVE du nick : clé du nick, puis `[DEFAULT]`, défaut 25 ; `null` pour `inf` et `nan`
(acceptés par `float()`, mais NaN et Infinity ne sont pas du JSON : l'appelant prend « jamais en retard », `float('inf')`) ; `-inf` (toujours en
retard) est ramené à `-1e308`, même verdict), `depuis_h` (flottant, à l'instant
du calcul).

**Écarts voulus avec `Report -o`** (le résumé lit moins) : (a) une erreur SQLite réelle qui ne touche que des lignes d'une paire plus ancienne
(`diff_index`, snapshots lus par `_hl_adjust` en arriéré, exclus) donne `[ERREUR] SQLite error` et « — » dans le Report complet, rien dans le
résumé ; (b) `DISPLAY_BKP` illisible : le Report complet lève `ValueError` (`int()` sur la dernière valeur du rc, après le résumé), `--summary`
répond 0 (contrôle : nick `p1`, écart écrit en dur). Option `--s` : `getopt` la tient pour ambiguë (`--sans-ecraser`, `--summary`) ; `_getopt_msg` dit
lesquelles, code 2 ; `--sa` et `--su` sont résolues. `-N` est sans effet. `--summary` implique `-o` : jamais `report()`, jamais borg.

**Mise en forme partagée (fonctions jumelles interdites).** « depuis » (`%.2f h`), le retard (`depuis > MAX_AGE_BKP`, strict) et la marque
`***<nick>` (ou nick en rouge en HTML) sont posés par `report_age_mark(row, nick, depuis, maxage, htrep, errhost)` — appelée une fois par
`report_offline` et une fois par `report` (plus aucune copie) —, la clé par `report_max_age(cfg)`. borgHelperWWW (story 104d) reçoit le
résumé calculé à un instant T avec `raw` ; au service il refait `since = d2DateNSince(raw['last_date'])['since']` puis
`report_age_mark(ligne, nick, since, raw['max_age_bkp'])` : le même texte et le même retard que le Report complet de ce moment, sans
recalcul de la facette (`max_age_bkp` null : passer `float('inf')`). La fonction ne retire jamais un `***` déjà posé (l'heure ne fait qu'avancer) ;
en HTML (`htrep`) `errhost` est obligatoire — `ValueError` sinon, jamais un retard sans marque.

**Coût** (mesuré, `work/s104/mesure-104c.md`) : le Report est proportionnel au nombre d'archives (comptes de toutes les paires, JSON de
toutes les archives) ; le résumé seul ne lit que la dernière paire et n'écrit que la ligne de chaque nick.

**Contrôles** « … (story 104c) » : résumé seul == summary du Report complet nick par nick sur 20 bases (sans base, sans archive, chiffré,
dépôt absent, comptes par inode arriérés / gardés / gardés sauf la dernière paire / snapshot absent, stockage presque plein, Bkp en cours,
en retard, MAX_AGE_BKP propre, comptes illisibles, base illisible, une seule archive, MAX_AGE_BKP `inf`/`nan`, dernière archive sans date, deux dernières archives de même date, `DISPLAY_BKP` illisible) et sur un balayage de 8 bases tirées au hasard ; une comparaison en processus NEUFS (stderr, code, summary) ;
une seule paire lue (espions de `_diff_stats_for_nick`, `_hl_get`, `_hl_adjust` et relevé SQL de chaque connexion) ; CLI ; mise en forme
partagée et contrat de la 104d. Aucun ne dépend de la vitesse de la machine : heure de référence, df, état d'alerte et minute du Bkp
fixés (`d2DateNSince`, `_bkp_running_readable`, `_state_cites`, df factice remplacés), aucune échéance.

---

## Chiffrement des bases — fondations (1.0.100)

Règle : le code métier ne manipule que des chemins logiques, seul le chemin stocké entre en SQL, et le mode d'une base
(`plain`/`siv1`) est dicté par son `enc_header`, jamais par la config.

**Rien n'est chiffré dans cette version** : toute base reste `plain`, aucun `enc_header` n'est créé en production, et
`DB_ENCRYPT` (défaut activé) n'a aucun effet à l'exécution tant que `DbEncrypt` n'existe pas. La KEK sera dérivée de
`BORG_PASSPHRASE` : une fois le chiffrement en place, changer la passphrase borg exigera un `DbRekey`.

- **`_open_db(db_path, nick=None, role='read', passphrase=None, **kw)`** : point d'ouverture des bases (AD-1) ; seuls autres
  `sqlite3.connect` de production : sondes sans codec (`_db_probe`, DbStatus, témoin d'isolation `_audit_witness`) — chaque
  ouverture est inventoriée, avec sa fermeture, par la garde AST `_sqlite_close_guard` (nombre exact, 1.0.203). Crée le fichier en `0600` (`os.open`, pas d'`umask`) s'il n'existe
  pas, renvoie une `BhConnection` (`.codec`, `.mode`, `.role`, `.nick`). Si `nick` est fourni et la base non vide, lit
  `db_meta.enc_header` : absent → `plain` ; présent → `path_enc` doit être `siv1`/`migrating` (sinon `DbTamperError`),
  passphrase (argument, sinon config du nick via le lecteur enregistré par `BorgHelperDB` pour son répertoire de cache) → DEK (`DbKeyError` si absente
  ou fausse), mémorisée par processus/base. `nick=None` : jamais de codec (`scopecache.db`, `_vacuum_db` sans nick).
  Les créateurs de base (`ensure_*_db`, `ensure_scope_cache_db`) interceptent `sqlite3.OperationalError` et appellent
  `_db_open_fail` (diagnostic + `sys.exit(1)`, remplace l'ancien `BorgHelperDB._db_connect`, supprimé).
- **`PathCodec`** : chemin normalisé (sans `/` initial/final, segments non vides, UTF-8 `surrogateescape`), par segment
  `tag[i]=HMAC-SHA256(k_path, tag[i-1]‖seg[i])[:12]`, stocké `b64(tag ‖ seg ⊕ SHAKE-256(k_enc‖tag))`, segments joints
  par `/`. b64 sans padding, `+`→`.`, `/`→`-`. Décodage séquentiel strict (tag recalculé, forme canonique, longueur ≢ 1
  mod 4) → `DbCodecError`. `prefix_bounds(prefix)` → `(enc+'/', enc+'0')`.
- **`BlobCodec`** : nonce 16 o, keystream `SHAKE-256`, chiffrer puis `HMAC-SHA256` (clés dérivées de `k_blob`).
- **Enveloppe** : DEK 32 o aléatoire, KEK = KDF(passphrase, sel 16 o) ; `DB_KDF` `light` = PBKDF2 100 000,
  `standard` = scrypt n=2^14, `strong` = scrypt n=2^15 (repli PBKDF2 300 000 / 600 000 sans `hashlib.scrypt`) ;
  paramètres réels stockés dans l'en-tête. Sous-clés `k_path`, `k_enc`, `k_blob`, `k_hdr` = `HMAC(DEK, étiquette)`.
- **`enc_header`** : une ligne JSON `db_meta`, `INSERT … ON CONFLICT DO NOTHING` dans `BEGIN IMMEDIATE` (jamais
  `INSERT OR REPLACE`). Aucun chemin de production n'en crée encore.
- **Permissions** : rc `0600` à la création (`cfgwrite`) ; réécriture **atomique** depuis 1.0.123 (`_atomic_write_rc` :
  temporaire dans le même répertoire, `fsync`, `os.replace`, droits/propriétaire du rc existant repris, cible d'un lien
  symbolique remplacée — un crash ne laisse jamais un rc tronqué, contrôlé par `CodecSelfTest`), avertissement unique à la lecture si groupe/autres y ont accès,
  cache `0700`, `.db` `0600` ; l'existant n'est jamais chmodé.
- **Config** : `db_encrypt_enabled(nick)` (`DB_ENCRYPT`, défaut vrai) et `db_kdf_level(nick)` (`DB_KDF`).

---

## Requêtes sur les chemins (1.0.101, chiffrement story 2)

Toute lecture de chemin est indépendante du mode (`plain`/chiffré) : le code métier manipule des chemins logiques et ne
connaît que ces helpers (section « Accès aux chemins stockés » de `borgHelper`).

| Besoin | Helper | `plain` | chiffré |
|---|---|---|---|
| Descendants d'un préfixe | `_psel_under(conn, préfixe, self_too=False)` | `path>=? AND path<?` avec `'p/'`, `'p0'` | idem avec `PathCodec.prefix_bounds` |
| Préfixe et lui-même | `self_too=True` | `path=? OR (intervalle)` | idem, égalité sur la valeur encodée |
| Racine / préfixe vide | `_path_range` → `None` | aucune condition | aucune condition |
| Égalité | `_psel_eq`, `_path_stored` | valeur telle quelle | `encode` (normalisé) |
| Nom : sous-chaîne | `_psel_like` | `path LIKE ?` | `_like_regex` sur le chemin décodé (ASCII insensible à la casse, `%`/`_` jokers) |
| Nom : glob | `_psel_glob` | `path GLOB ?` | `_glob_regex` sur le chemin décodé |
| Lecture | `_path_decode` | identité | `DbCodec.decode_path` (mémo borné 262 144, `DbCodecError` si altéré) |
| Tri | `_path_sort_key` | ordre octet UTF-8, en Python | idem |

Chaque `_psel_*` renvoie `(condition SQL ou '', paramètres, filtre Python ou None)` ; quand le filtre n'est pas `None`, l'appelant
décode chaque chemin lu et l'applique (jamais de `LIKE`/`GLOB`/`ORDER BY path`/`LIMIT` dépendant du chemin sur une connexion
chiffrée : `CodecSelfTest` le vérifie sur le SQL émis). `PRAGMA case_sensitive_like=ON` n'est posé que sur les connexions
chiffrées (jamais en `plain`, il changerait les `LIKE` de nom qui y restent).

**AD-16** : la comparaison de préfixe est sensible à la casse dans les deux modes ; les préfixes sont littéraux.

**Tris en Python** (ordre octet UTF-8 = tri `BINARY` de SQLite) : `list_files`, `diffbkp` (`path, change_type`), `search`
(`archive_new_date`/`archive`, NULL en premier, puis chemin). `TreeFind` trie déjà par `full_path` en Python.

**Sites convertis** : `_treehist_listing` (dont `_events_for`), `_treefind_listing`, `_duidx_collect`/`_global`/`_raw`, `search`,
`filehist`, `_find_last_archive_with_file`, `list_files`, `diffbkp`, `idxtop`/`difftop` (décodage avant `get_prefix`), `idxpurge`.
`_snap_notin` (égalité entre `diff_index` et la vue, même DEK) et `_migrate_archive_snapshot` sont inchangés.

**Plan d'exécution.** L'intervalle utilise `idx_diff_nick_path` sur `diff_index` et `idx_snapfile_nick_path` sur `snapshot_file`
(contrôlé par `CodecSelfTest` via `EXPLAIN QUERY PLAN`). Le chiffre jetable 170 ms → 1 ms de la version précédente de cette
section (table jetable non reproductible, Story 2) est **remplacé** par une mesure réelle et reproductible, produite par
`PerfBench` sur le même jeu que ses autres mesures (`-c PerfBench`, section « Plan d'exécution » de sa sortie) : sur
`diff_index` (250 000 lignes, `plain`), un `LIKE 'préfixe%'` (plan pré-AD-8) prend **24,5 ms** contre **0,15 ms** pour
l'intervalle d'index actuel (`path>=? AND path<?`) sur le même préfixe et les mêmes lignes trouvées (25) — soit **~163×**,
même ordre de grandeur que le chiffre jetable qu'il remplace, mais reproductible sur les fixtures du projet (rejouable :
`borgHelper -c PerfBench`).
**Constat sur la vue `archive_snapshot_v`** : elle est définie par `archive_snapshot JOIN snapshot_file`, et le plan balaie
`archive_snapshot` par `(nick, archive)` puis filtre le chemin — l'index de chemin n'y est pas utilisé. C'est le comportement
d'avant ; pas de régression, pas de gain promis, plan non réécrit ici.

Correction associée : `_duidx_collect_global` place la plage d'archives avant le `GROUP BY` (elle le suivait, ce qui la
rendait sans effet et regroupait tout sous un seul type).

---

## Mesures PerfBench (1.0.105, chiffrement story 6)

**`PerfBench`** (`-c PerfBench [-n <taille>] [-K]`, section « PerfBench » de `borgHelper`, juste après `CodecSelfTest`)
remplace les estimations qualitatives de la section précédente par des chiffres réels et reproductibles. Comme
`CodecSelfTest`, elle s'exécute **avant** `BorgHelper()` : aucune vraie base ni vrai rc n'est touché. Jeu de données
synthétique construit par `INSERT`/`executemany` directs (`_pb_build_dirs`/`_pb_build_paths`/`_pb_build_db`), **jamais**
via un vrai `borg backup` (bien trop lent pour représenter plusieurs Go en temps de test raisonnable) : arborescence de
profondeur variable (jusqu'à 7 niveaux), noms de fichiers réutilisés dans des répertoires différents, 300 fichiers à la
racine supprimés à la dernière paire d'archives (supprimés récupérables). Snapshot complet uniquement sur la dernière
des 5 archives synthétiques (`pb-a0`..`pb-a4`) ; le churn (`added`/`modified`/`removed`, pondéré 30/55/15%) est réparti
sur les 4 paires. Chaque commande listée dans l'Intent de la story est chronométrée (`time.perf_counter`) en mode
`plain` et `siv1`, sur les DEUX mêmes bases temporaires (nettoyées en `finally`, succès ou échec). `-K` ajoute le coût
KDF par niveau et une mesure `DbEncrypt`/`DbDecrypt` réelle sur le jeu.

**Taille par défaut (`-n`, défaut 250 000 lignes `diff_index` par mode).** Choix pragmatique, pas un chiffre arbitraire :
à cette taille, la base `diff.db` chiffrée mesurée pèse ~204 Mio pour 83 333 chemins snapshotés + 250 000 lignes
`diff_index`, soit ~642 octets/ligne en moyenne tables+index confondus (204 Mio / 333 333 lignes au total ; ~856
octets/ligne si on rapporte le même total à `diff_index` seul, 204 Mio / 250 000 — l'écart vient de ce que `snapshot_file`
et les index ne se répartissent pas proprement par ligne `diff_index` ; ordre de grandeur volontairement approximatif,
pas une décomposition précise par table) — un ordre de grandeur proportionnellement comparable à une base réelle de
plusieurs Go une fois les tables de stats et le WAL comptés, tout en gardant chaque
mesure de cette liste sous la minute (build + 9 commandes × 2 modes + mémo ≈ 37 s au total). Une base réellement à
3 Go impliquerait un jeu ~15× plus gros (≈ 3,7 M lignes `diff_index`) : hors de portée d'une commande de vérification
CI/dev en quelques secondes — `-n` permet de monter à cette échelle à la demande pour une mesure ponctuelle plus longue,
sans que ce soit le défaut. `-K` est testé séparément à une taille réduite (30 000 lignes) : le coût KDF et la migration
ne dépendent pas de la taille de la même façon (un seul appel KDF, une migration linéaire par lot) et n'ont pas besoin
du jeu complet pour donner un chiffre représentatif.

**Résultats mesurés** (défaut, `-n 250000`, 83 333 chemins, 4 166 répertoires ; matériel de développement — ordre de
grandeur, pas une garantie de SLA) :

| Commande | plain | chiffré (siv1) | Seuil (>1 s) dépassé |
|---|---:|---:|---|
| `TreeHist` racine (`-b ALL`) | 872 ms | 5 675 ms *(avant correctif — voir ci-dessous)* | chiffré |
| `TreeHist` sous-répertoire profond (`-b ALL`) | 909 ms | 959 ms | non |
| `TreeFind` motif large racine (`*.log`) | **1 034 ms** | **1 070 ms** | les deux |
| `Search` motif large (`*.log`, `-b ALL`) | 209 ms | 868 ms | non |
| `DuIdx` motif large -R (`*`, `-b ALL`) | **1 317 ms** | **1 497 ms** | les deux |
| `IdxTop` | 874 ms | **1 037 ms** | chiffré |
| `DiffTop` | 310 ms | 357 ms | non |
| `_find_last_archive_with_file` (glob) | 1.9 ms | 1.5 ms | non |
| `IdxPurge -D` motif large (`*.log`) | 50.5 ms | 498 ms | non |

`DbCodec.decode_path` (mémo, 20 000 chemins échantillonnés) : 1re passe (froid) 1 056 ms, 2e passe (mémo chaud, mêmes
chemins) 2.5 ms — **415×**. Confirme la lecture qualitative de la section précédente : le mémo est très efficace pour
un re-décodage répété du même chemin (`TreeHist`/`_events_for`), mais un balayage mono-passe sur motif large
(`DuIdx`/`Search`/`IdxTop`) ne revoit quasiment jamais le même chemin stocké — son cache-hit y est proche de zéro,
la totalité du coût de décodage y est donc payée une fois par ligne, sans économie possible par ce mécanisme.

**Croissance de la base** (Deferred de la spine) : 109 Mio (`plain`) → 204 Mio (`siv1`) sur ce jeu, soit ×1.87 — dans
l'ordre de grandeur estimé (2–2.5×), légèrement en dessous.

**`-K` (jeu réduit, `-n 30000`, pour rester rapide)** :

| Mesure | Valeur |
|---|---:|
| KDF `light` | 19.2 ms/appel |
| KDF `standard` (défaut) | 32.7 ms/appel |
| KDF `strong` | 67.0 ms/appel |
| `DbEncrypt` (lots `_MIGRATE_BATCH=2000`, 40 000 lignes) | 1.7 s |
| `DbDecrypt` (même jeu) | 2.3 s |

Le coût KDF mesuré est directement celui payé à **chaque** requête `borgHelperWWW` sur base chiffrée (Code Map,
`_exec_borghelper`/`run_borghelper` : subprocess par appel, aucune mémoïsation possible entre requêtes) : de l'ordre
de 20 à 70 ms selon le niveau configuré. Le `standard` mesuré (32,7 ms) est ~35% *sous* l'estimation de l'Architecture
Spine (AD-4, ~50 ms) — pas une incohérence : c'est une mesure sur UN matériel de développement précis (dépend fortement
du CPU et de l'implémentation `scrypt` d'OpenSSL disponible), alors que l'estimation d'AD-4 était volontairement prudente
(majorante). Pas de dégradation surprise dans un sens comme dans l'autre. `_MIGRATE_BATCH=2000` : ~85 ms/lot en chiffrement, ~115 ms/lot en
déchiffrement sur ce jeu — taille de lot jugée correcte (pas de blocage long visible par lot), **aucun changement
proposé** ; ce point du Deferred de la spine est levé par cette mesure.

**Sites confirmés problématiques par la mesure (seuil de jugement dépassé, question posée avant tout correctif —
Boundaries de la story) :**
- **`TreeHist` à la racine, base chiffrée — CORRIGÉ** (accord explicite de l'utilisateur). Voir « Correctif :
  `TreeHist` à la racine » ci-dessous pour le diagnostic, le correctif appliqué et les chiffres avant/après.
- **`TreeFind` motif large à la racine** — 1,03–1,07 s dans les deux modes (l'écart plain/chiffré est faible ici,
  contrairement à `TreeHist` : la fenêtre `ROW_NUMBER() OVER (PARTITION BY path ...)` décode tout le sous-arbre avant
  filtrage par motif, coûteuse même en `plain`). **Documenté, différé** (Deferred de l'Architecture Spine) — pas de
  correctif dans cette livraison. **Question ouverte pour une story future** : `_treefind_listing` utilise exactement
  le même motif `ROW_NUMBER() OVER (PARTITION BY path ...)` que celui essayé (et mesuré PLUS LENT que l'original) sur
  `_treehist_listing`/`del_rows` — voir « Correctif : `TreeHist` à la racine » ci-dessous. Rien ne garantit que ce même
  motif soit un bon choix ICI par analogie ; il n'a pas été remis en cause ni re-mesuré isolément dans cette livraison
  (périmètre non couvert par la décision utilisateur), seulement documenté comme un point à vérifier avant toute
  story qui toucherait `TreeFind`.
- **`DuIdx` motif large `-R`** — 1,32–1,50 s dans les deux modes : balayage complet sans agrégation SQL (mode brut par
  conception). **Documenté, différé** — à noter : `-R` est le mode brut explicitement documenté comme "jamais
  groupé" ; le mode agrégé par défaut (`DuIdx` sans `-R`) n'a pas été mesuré séparément dans cette liste et serait
  vraisemblablement plus rapide (agrégation SQL), à vérifier si cette piste est retenue plus tard.
- **`IdxTop`, base chiffrée** — 1,04 s (0,87 s en `plain`, sous le seuil) : même balayage `_duidx_collect` que `DuIdx`,
  coût de décodage supplémentaire en chiffré qui fait juste franchir le seuil. **Documenté, différé.**

`TreeFind`/`DuIdx -R`/`IdxTop` : décision de l'utilisateur — pas de correctif, documentation seule (voir aussi
`ARCHITECTURE-SPINE.md`, section Deferred, qui porte désormais ces trois mêmes chiffres) : un fix réel demanderait un
index de recherche par nom (type FTS) sur les chemins décodés, hors périmètre de cette story.

---

### Correctif : `TreeHist` à la racine (1.0.106)

**Diagnostic réel** (la note qualitative de la Story 2 n'avait identifié qu'une partie du problème). `_treehist_listing`
fait deux lectures pleine-table à la racine (`prefix=''`, où `_psel_under` ne pose aucune borne — AD-8 interdit tout
prédicat sur le nom en SQL, donc aucun filtre de profondeur n'est possible côté SQL sur une valeur chiffrée) :

1. **`snap_rows`** (l'instantané courant) : décode le chemin **complet** de chacun des 83 333 fichiers de l'instantané
   rien que pour en tirer le nom du premier niveau (un fichier profond ne sert qu'à marquer son répertoire de tête
   comme « a un enfant ») — mesuré isolément (même connexion, même jeu, 5 essais, médiane) : **4 835 ms**.
2. **`del_rows`** (les supprimés récupérables) : `SELECT DISTINCT path FROM diff_index WHERE nick=?` sans borne,
   décode **chaque chemin distinct** de tout `diff_index` avant de filtrer les chemins sans `/`, puis une requête par
   candidat survivant (peu nombreux, ~300 sur ce jeu — **jamais** le goulot, contrairement à l'hypothèse initiale)
   pour son dernier événement — mesuré isolément : **4 365 ms** (250k lignes `diff_index`), **16 649 ms** (1M lignes).

**Premier essai, rejeté par la mesure.** Remplacer le `SELECT DISTINCT` + requête par candidat de `del_rows` par une
seule requête fenêtrée `ROW_NUMBER() OVER (PARTITION BY path ...)` (même forme que `_treefind_listing`) a été mesuré
**plus lent** : 1 301 ms (250k) / 5 494 ms (1M) — le tri qu'exige la fenêtre sur tout `diff_index` du périmètre coûte
plus cher que les ~300 requêtes ponctuelles (déjà bon marché, indexées) qu'il économise. Non retenu.

**Correctif retenu pour `del_rows`.** AD-3 ne chiffre pas le séparateur `/` entre segments (« Segments chiffrés joints
par `/` ») : la profondeur/structure d'un chemin est donc directement lisible sur la valeur **stockée**, sans la
décoder — une fuite déjà explicitement acceptée (Deferred de l'Architecture Spine : « structure (profondeur,
longueurs) »). Ni AD-8 ni AD-3 n'interdisent d'exploiter cette structure déjà publique pour éviter un décodage inutile
(AD-8 interdit un *prédicat SQL* sur le nom ; ce correctif ne touche pas le SQL, il évite un appel Python coûteux).
Filtre la valeur stockée (`stored[skip:]`, test `'/' in rest`) **avant** `_path_decode` — seuls les candidats
structurellement enfants directs sont décodés (et interrogés pour leur dernier événement, requête inchangée). Mesuré
isolément : **77,7 ms** (250k) / **285 ms** (1M) — **×56 à ×58** par rapport à l'original, stable à l'échelle (croît
avec le coût du `SELECT DISTINCT`, pas avec le décodage). Ce filtre s'applique de la même façon quel que soit le
préfixe (racine ou non, uniquement conditionné par `conn.codec is not None`) — pas seulement à la racine ; pour un
préfixe non vide il n'a simplement aucun effet mesurable, `_psel_under` bornant déjà le `SELECT DISTINCT` à un petit
sous-arbre avant même ce filtre.

**`snap_rows` : premier correctif tenté, RETIRÉ après revue — régression de sécurité.** Une première version décodait
seulement le premier segment de chaque chemin stocké (nouvelle méthode `decode_first_segment`, un seul HMAC/SHAKE,
jamais proportionnel à la profondeur) — mesurée à 808 ms (250k, ×6 par rapport à l'original), mais qui ne validait
QUE le tag du premier segment : une altération d'un segment à 2 niveaux de profondeur ou plus dans
`snapshot_file.path` serait passée inaperçue en base chiffrée, alors que `TreeHist` à la racine la détectait de façon
fiable avant cette story (même garantie que `Search`, testée par `_tamper_search`). Revue post-implémentation :
régression réelle, pas seulement un trou de couverture de test — **retiré**, `decode_first_segment` supprimé du code.

**Correctif retenu pour `snap_rows`.** Nouvelle méthode `DbCodec.decode_path_verified(stored)` : décode et valide
CHAQUE segment de CHAQUE chemin, comme `PathCodec.decode`/`_path_decode` (même garantie de détection d'altération, à
toute profondeur) — mais mémoïse par **segment partagé** (`(prev_tag, segment_chiffré) -> (segment_clair, tag)`,
borné comme le mémo existant) : des chemins qui partagent un même préfixe de répertoires (le cas courant dans une
arborescence réelle) ne refont pas le travail crypto déjà fait pour ce préfixe. Aucune concession sur la sécurité,
contrairement à la tentative précédente. Mesuré isolément (même connexion/jeu, 5 essais, médiane) : **1 418 ms**
(250k, 83 333 fichiers) — **×3,4** par rapport à l'original (4 835 ms), moins spectaculaire que la tentative retirée
(×6) mais sans compromis de sécurité. Un contrôle `CodecSelfTest` dédié (mirroir de `_tamper_search`) corrompt
spécifiquement le DEUXIÈME segment d'un chemin imbriqué (premier segment intact) et vérifie que `TreeHist` à la
racine échoue proprement (`DbCodecError` attrapée, pas de traceback) — ce contrôle aurait échoué avec
`decode_first_segment`, il passe avec `decode_path_verified`.

**Bout en bout, `TreeHist` à la racine (`PerfBench`, 250k lignes `diff_index`, 3 exécutions complètes du processus —
plus bruitées que les mesures isolées ci-dessus, la construction du jeu et le reste de la commande borg-helper y
contribuent aussi) :**

| | avant correctif | après correctif |
|---|---:|---:|
| `plain` | 872–1 538 ms *(bruit machine, code plain inchangé par ce correctif)* | 883–1 379 ms *(bruit machine, idem)* |
| `siv1` (chiffré) | 5 675–7 607 ms | **1 927–2 182 ms** |

Facteur d'amélioration en chiffré : entre **×2,6** (borne basse avant / borne haute après, 5 675/2 182) et **×4,0**
(borne haute avant / borne basse après, 7 607/1 927) selon les exécutions retenues — une plage, pas un chiffre unique,
la variance d'une exécution complète à l'autre (bruit machine partagé, construction du jeu incluse) étant significative.

**Toujours au-dessus du seuil de jugement après correctif** (~2 s > 1 s). Les deux points corrigés représentent
ensemble ~1 496 ms sur ce jeu (77,7 ms + 1 418 ms) ; le reste (~500 ms) provient d'un coût non touché par cette
livraison : pour chaque répertoire de tête et pour l'entrée `.` elle-même, `_events_for(full_path, recursive=True)`
lance une requête `DISTINCT archive_new, archive_new_date` bornée à son sous-arbre (`_psel_under`) — l'appel pour `.`
(`recursive=True`, préfixe vide) n'a lui-même aucune borne et balaie tout `diff_index` une nouvelle fois. Ce site n'a
pas été mesuré isolément ni corrigé dans cette livraison (hors du périmètre décidé) : **documenté ici, à considérer
séparément** si `TreeHist` à la racine doit repasser sous le seuil. `TreeHist` sous-répertoire profond n'utilise à
aucun moment `snap_rows`-racine ni `decode_path_verified` (branche `else`, `_path_decode` inchangé) et reste sous le
seuil ; seul le filtre structurel de `del_rows` s'y applique aussi (voir ci-dessus), sans effet mesurable.

Aucune régression : `CodecSelfTest` toujours au vert après ce correctif (280/280, dont le nouveau contrôle
d'altération à 2 niveaux de profondeur et la parité `TreeHist` plain/chiffré sur plusieurs préfixes dont la racine).

> **Remplacé en 1.0.121** (« piste 2 », choix explicite de l'utilisateur) : `TreeHist` sur base chiffrée ne vérifie
> plus que le répertoire listé et ses enfants directs — voir « Décodage limité aux enfants directs » ci-dessous. Le
> compromis refusé ici (détection d'une altération profonde repoussée) est désormais accepté, pour `TreeHist` seulement.

**Sites mesurés et non problématiques** (sous le seuil, ou dégradation attendue/modérée) : `TreeHist` sous-répertoire
profond, `Search`, `DiffTop`, `_find_last_archive_with_file`, `IdxPurge -D` (498 ms en chiffré reste sous le seuil,
mais x10 par rapport au `plain` — à re-surveiller si un motif glob large est utilisé sur une base de plusieurs Go, cf.
« Limite connue de cette mesure » ci-dessous : pas de garantie que cet écart reste x10 à plus grande échelle, pas de
correctif proposé ici faute de dépassement du seuil sur le jeu de référence).
Note de mesure : `IdxPurge -D` n'écrit jamais dans la base pendant `PerfBench` — vérifié par lecture du code
(`idxpurge()` : la branche `dryrun` retourne (`conn.close(); return`) avant tout `DELETE`/`UPDATE`/`conn.commit()`) —
son chronométrage n'est donc pas faussé par un coût d'écriture (WAL/journal) qu'un vrai dry-run n'aurait pas non plus.

**Limite connue de cette mesure** : la story demande aussi de signaler « une dégradation qui grandit plus vite que
linéairement avec la taille de la base » — `PerfBench` mesure un seul point de taille par défaut (`-n` en fixe un
autre à la demande) ; établir la classe de complexité réelle demanderait plusieurs tailles chronométrées et comparées,
non automatisé dans cette livraison. `TreeFind`/`DuIdx -R`/`IdxTop` (documentés, différés) et `IdxPurge -D` (sous le
seuil mais à re-surveiller, ci-dessus) sont confirmés/notés par le seuil absolu (>1 s) ou son approche, pas par une
mesure de croissance super-linéaire — `TreeHist` à la racine, elle, a été mesurée à deux tailles (250k et 1M lignes
`diff_index`, voir « Correctif : `TreeHist` à la racine ») et s'y comporte de façon globalement linéaire, avant comme
après correctif.

---

### Accélération du décodage des chemins (1.0.120)

Étude du parcours réel de l'explorateur depuis l'interface web (un sous-processus `borgHelper` par
clic) sur base chiffrée : 90 % du temps passé à décoder les chemins — un répertoire de 15 entrées
(`…/kernel` de la démo) décodait intégralement les 7 484 chemins de son sous-arbre, sans le mémo par
segment réservé jusqu'ici à `TreeHist` racine ; et `_b64d` testait l'alphabet caractère par caractère
en Python (~la moitié du coût). Trois changements, **aucune concession sur la vérification** :

- `DbCodec.decode_path` (utilisé par `_path_decode`, donc par TOUS les sites : TreeHist hors racine,
  TreeFind, Search, DuIdx…) décode ses défauts de mémo par `decode_path_verified` au lieu de
  `PathCodec.decode` : chaque segment reste vérifié (tag), mais le travail des répertoires communs est
  mémorisé par segment. Clé du mémo = `(tag précédent, segment chiffré)` : un segment altéré a une autre
  clé et est vérifié à neuf — contrôle `CodecSelfTest` dédié (altération d'un 3e segment après
  mémorisation du préfixe → `DbCodecError`).
- `_b64d` : alphabet validé par une regex compilée `_B64_RE` (égalité avec `_B64_ALPHABET` contrôlée sur
  les 256 octets).
- `_xor` : XOR par entier (`int.from_bytes`) au lieu d'un générateur d'octets — résultat identique
  (contrôlé : longueurs différentes, octets nuls en tête, vide).

Mesures (sorties identiques clair/chiffré vérifiées) — démo, processus neuf par appel comme depuis le
web : `TreeHist …/kernel -b ALL` **1 203 → 357 ms**, `…/kernel/drivers/net` 489 → 294 ms, racine 514 →
470 ms, `TreeFind *.ko` **1 626 → 543 ms**. `PerfBench` (250k lignes, chiffré, deux exécutions par
version, en alternance sur la même machine — bruit important) : `decode_path` 20 000 chemins à froid
**1 150 → 62 ms** ; `TreeFind *.log` racine **8,5/7,6 s → 1,6/1,9 s** ; `TreeHist` racine 3,0/3,2 s →
2,7/2,4 s ; Search, DuIdx, IdxTop, DiffTop, IdxPurge dans la marge de bruit (plages qui se recouvrent),
aucune régression.

Pistes étudiées : (2) ne décoder que les enfants directs du répertoire listé — **réalisée en 1.0.121**,
section suivante ; (3) processus `borgHelper` persistant interrogé par borgHelperWWW (supprime ~250 ms de
démarrage + KDF par clic, mémo de décodage chaud d'un clic à l'autre) — **non réalisée**.

### Memo de codec de borgHelperWWW indexé sur l'en-tête de chiffrement (borgHelperWWW 1.26.4)

`_NICK_CODEC_MEMO[(nick, empreinte de passphrase)] = (en-tête brut, codec|None|_CACHE_LOCKED)`. À chaque appel de
`_nick_owner_codec`, `_diff_db_header` relit `db_meta.enc_header` en lecture seule (`mode=ro`, sans passphrase ni
KDF, < 1 ms) ; en-tête différent de celui mémorisé → recalcul. Avant : l'entrée était définitive pour la vie du
processus — **après un `DbEncrypt` CLI, un nick mémorisé « en clair » (None) voyait ses lignes `scopecache.db` écrites
en clair** (reproduit sur la version précédente : `_nick_owner_codec` restait « clair » après `DbEncrypt`), et un nick
mémorisé verrouillé le restait après un `DbRekey` réparateur. `DbRekey` garde la DEK : un codec déjà mémorisé restait
valide, seul le cas « verrouillé » était concerné. En-tête illisible → sentinelle unique, donc recalcul (qui conclut
lui-même `_CACHE_LOCKED`). `_DEK_CACHE`/`_CODEC_CACHE` de borgHelper, clés incluant le MAC de l'en-tête, étaient déjà
invalidés par construction.

**Nettoyage (1.26.5).** Quand le codec d'un nick est (re)calculé et qu'il est chiffré, `_scope_cache_purge_plain`
supprime ses lignes `scopecache.db` restées en clair (clé commençant par `["<nick>",`, `result_json` JSON `{…}` au lieu
d'un jeton base64) : couvre les lignes écrites par une version antérieure avant un `DbEncrypt`, y compris après un
redémarrage. Jamais à chaque requête ; erreur SQLite ignorée (pur cache).

### Mémo de décodage : éviction de moitié (1.0.128)

`DbCodec._memo` (chemin complet) et `_seg_memo` (segment) sont bornés à `_DEC_MEMO_MAX` (262 144). À saturation,
`_memo_evict` retire la moitié la plus ancienne (ordre d'insertion des `dict`) au lieu de tout vider : sur un
balayage plus grand que la borne, le vidage complet jetait aussi les préfixes chauds, recalculés aussitôt. Coût
amorti O(1) par insertion ; aucune incidence sur la vérification (une entrée n'est mémorisée qu'après validation).

### `TreeFind` et `Search` : déchiffrer moins (1.0.223, story 128)

Sur une base chiffrée de 791 000 chemins par snapshot (audit 2026-11-19), `TreeFind` depuis la racine gardait tous les chemins
décodés en mémoire (RSS 1,1 Go) et `Search` décodait chaque chemin deux fois (deux snapshots, mémo de 262 144 entrées). Sans
changement de sécurité ni de format :

- **`DbCodec.decode_split(stored)` -> `(parent logique | None, nom)`.** Seul le DERNIER segment est déchiffré à chaque appel
  (`PathCodec.decode_segment(prev, part)` : alphabet et forme canonique, longueur, tag HMAC). C'est la SEULE copie de la vérification
  d'un segment : `PathCodec.decode`, `DbCodec.decode_path_verified` et `decode_split` l'appellent toutes les trois (avant : trois
  copies). Le dossier parent est servi par `_dir`, qui le déchiffre et le VÉRIFIE segment par segment (racine -> dossier) une fois par
  chaîne stockée distincte : mémo `_dir_memo` borné en ENTRÉES (`_DIR_MEMO_MAX` = 16 384 dossiers, moitié la plus ancienne retirée par
  `_memo_evict`), ~1,3 Ko l'un sur la base mesurée (~20 Mo), mais la clé est la chaîne STOCKÉE (19 caractères par segment, soit ~9,5 fois
  la longueur logique d'un segment d'un octet) : jusqu'à ~43 Ko l'un pour un chemin proche de `PATH_MAX` en segments d'un octet, soit
  ~700 Mo au pire pour 16 384 entrées (pas une régression : `_memo` garde déjà 262 144 chemins complets). Dernier dossier servi
  (`_last`, un tuple affecté d'un coup). Les mémos du codec (`_memo`, `_seg_memo`, `_dir_memo`) ne sont pas faits pour être alimentés par
  plusieurs fils à la fois (le codec est partagé par `_CODEC_CACHE`). Itératif, sans récursion : un chemin de 2 000 segments d'un octet
  existe sous `PATH_MAX` (3 999 octets), et les contrôles en testent un de 2 500.
- **Preuve d'équivalence d'intégrité.** Un chemin `s1/…/sn` est valide ssi `tag_i = HMAC(k_path, tag_(i-1), s_i)[:12]` pour tout i
  (`tag_0` = 12 octets nuls) et chaque segment est en base64 strict canonique. `decode_split` contrôle `tag_n` avec le `tag_(n-1)`
  VÉRIFIÉ du dossier ; la clé du mémo est la chaîne stockée exacte du dossier : une chaîne altérée est une autre clé, donc
  revérifiée, et un dossier invalide n'est jamais mémorisé. Chaque chemin lu garde donc la vérification de TOUS ses segments,
  mêmes `DbCodecError`, mêmes messages, même premier segment fautif POUR UN CHEMIN. Avec plusieurs lignes altérées, le premier défaut
  rencontré peut différer de 1.0.220 : `TreeFind` lit les supprimés (`diff_index`) avant le snapshot (c'est ce qui permet le flux),
  1.0.220 lisait le snapshot d'abord (message différent seulement si deux lignes sont altérées de natures différentes ; `Search`
  garde l'ordre diff_index puis snapshot). Ce n'est PAS la variante « tag du segment précédent lu tel
  quel, sans vérifier le dossier » (-18 % mesuré par l'audit), qui laisserait passer une altération du corps d'un dossier ; la
  vérification limitée aux noms retenus reste un choix de sécurité non pris. Le décodage UTF-8 `surrogateescape` coupé aux `/`
  (octet ASCII, point de resynchronisation) donne le même texte que le décodage du chemin entier.
- **`TreeFind`** : lignes en flux (plus de liste), motif compilé une fois (`re.compile(fnmatch.translate(...)).match` = `fnmatchcase`).
  Les supprimés (`diff_index`) sont lus d'abord, seuls ceux dont le NOM correspond sont gardés dans `gone` (chemin stocké -> LISTE
  d'entrées : une date `archive_new_date` NULL, écrite par DiffBkp sans date de l'archive suivante, fait que `NOT EXISTS` garde
  plusieurs événements « derniers » pour un même chemin, que 1.0.220 listait chacun) ; le flux du snapshot en retire tout chemin
  présent, comparé sur la valeur STOCKÉE (plus de décodage pour la présence, aucun ensemble de 791 000 chaînes). Même résultat,
  trié par `full_path`. La garde `path == préfixe`, jamais vraie (`_psel_under` ne rend que des descendants stricts), est retirée.
- **`Search` (base chiffrée)** : la requête des snapshots reprend la jointure de la vue `archive_snapshot_v`, dont le texte est
  PARTAGÉ (`_ARCHIVE_SNAPSHOT_V_FROM`, utilisé par `_ARCHIVE_SNAPSHOT_V_SQL` et par Search : une seule copie, même plan, vérifié par
  EXPLAIN dans un contrôle) avec `sf.id` en plus. Une version
  de fichier (id) déjà dans une autre archive est déchiffrée et filtrée UNE fois : non retenue = son id dans un `set` (~55 Mo
  pour 791 000), retenue = son chemin. Le mode clair garde la requête sur la vue. Un chemin qui change d'archive en archive (2 ids)
  est décodé une fois par id.
- **`_b64d`** : la forme canonique se vérifie par les bits de bourrage du dernier caractère (nuls ; 4 bits si longueur = 2 mod 4,
  2 bits si = 3, aucun si = 0) au lieu de ré-encoder tout le texte (~un quart du coût de `_b64d` ; mesuré en revue : `PathCodec.decode` 65,6 -> 52,3 µs par chemin) :
  même verdict (testé : exhaustif jusqu'à 3 caractères, 20 000 chaînes aléatoires dans le contrôle, ~700 000 au total en revue).

Contrôles (CodecSelfTest, tous nommés « … (story 128) ») : sorties de `TreeFind` et `Search` == implémentations de RÉFÉRENCE écrites dans
le contrôle (les algorithmes de 1.0.220 : liste décodée complète, une ligne décodée par ligne), en clair et chiffré, avec supprimés dont
date NULL, zombie (présent au dernier snapshot, dernier événement « removed »), noms non UTF-8 et lien physique ; deux nicks sur une même
`diff.db` ; bornes de déchiffrements de `Search` et `TreeFind` mesurées mémos vidés et minuscules (une version déchiffrée une fois, pas une
fois par ligne) et compte exact sur un arbre connu ; `decode_split` == `PathCodec.decode` == `decode_path_verified` == la boucle de 1.0.220
recopiée en ligne, oracle indépendant de `decode_segment` (valides, altérés, exhaustif, octets UTF-8 coupés) ; segment valide greffé sous un autre dossier, mémo chaud, deux altérations, échec répété, avec le MESSAGE attendu
fixé dans le contrôle ; 13 natures d'altération de base avec message attendu fixé ; `_b64d` == ré-encodage ; jointure de Search == vue.

Mesures sur la copie de la base de production (même commande, sortie identique octet pour octet à 1.0.220) : `TreeFind -m hosts`
depuis la racine, mémoire max 1 128 -> 232 Mo (le processus nu pèse ~201 Mo : reste ~31 Mo), temps CPU 19-25 s -> 15-17 s
(machine chargée : 41 s -> 24 s) ; `Search hosts -j` CPU 80 s -> 21-24 s (durée 86 -> 25-28 s). Reste : le parcours SQL des
snapshots (~13 s pour 1,58 M lignes de `Search`, sous-requête `NOT EXISTS` par ligne) et le déchiffrement d'un nom par chemin
(~12 µs). Décodage en parallèle (plusieurs processus) : non fait, non nécessaire pour les critères ; à mesurer à part.

### Abonnements push : réalignement des hosts (borgHelperWWW 1.27.4 / UI 1.17.2)

Remplace le gel strict d'AD-4 (`scope_nicks` recalculé seulement au réabonnement). `_push_realign_entry(raw, nicks)`
(entrée normalisée par `_prefs_entry`, écrite au format 2) : `scope_nicks = nicks`, réglages conservés pour les hosts
gardés, `{start,success,error: false}` pour un host nouveau. Deux déclencheurs : `POST /push/subscribe/sync`
(`_current_scope_nicks(request)` — mêmes droits que `POST /push/subscribe`, seul moment où les groupes de l'abonné sont
connus), appelé par la page Notifications avant `GET /push/subscriptions` ; et le watcher
(`_push_prune_unknown_nicks`, à la cadence de la purge des expirés) qui retire les nicks absents du rc. Limite : un
abonné qui a perdu des droits sans revenir sur la page reste notifié jusqu'à expiration de l'abonnement.

### `/cacheinfo` / `/cacheclean` et `scopecache.db` (borgHelperWWW 1.27.3)

Les deux routes restent déléguées à borgHelper (`cache.db`), puis borgHelperWWW ajoute au `stdout` la partie
`scopecache.db`, qu'il possède seul : par nick, lignes dont la clé commence par `["<nick>",` (`_scope_cache_key`),
`COUNT(*)`/`MIN(written_at)`, taille du fichier ; `/cacheclean` supprime ces lignes (celles des autres nicks restent).
Partie calculée à chaque appel, hors du cache de réponses de `run_borghelper` (`_with_extra_stdout`). Erreur SQLite :
signalée dans le texte, jamais une erreur HTTP (pur cache).

### Coupe-circuit des notifications push (borgHelperWWW 1.27.2 / UI 1.17.1)

`_push_muted(nick)` → raison ou `None` : `PUSH_DISABLED` (env `BORGHELPERWWW_PUSH_DISABLED`, lue au démarrage,
`[WARN]`), sinon `PUSH_MUTE` du nick (`_cfg_bool` sur `cfgread`, donc `[DEFAULT]` hérité, rc revalidé à chaque appel —
aucun redémarrage). Consulté dans `_send_bkp_push` après la réservation CAS de la ligne `bkp_status` (un événement
de pause est donc consommé et jamais rejoué à la reprise — pas de rafale) et, pour le retard, AVANT
`_overdue_claim` : l'alerte n'est pas consommée et part au premier passage après la reprise si le retard persiste.
`POST /push/test` : `503` si suspendu globalement. `/version.push_suspended` → bandeau de la page Notifications.
Sentry n'est jamais concerné (`SENTRY_ALERTS`).

### Badge « base non chiffrée » (1.0.134 / borgHelperWWW 1.27.1 / UI 1.17.0)

`db_plain_anomalies(nick, [(libellé, chemin)], cfg)` : même condition que l'avertissement AD-6 (`_warn_plain_db`) —
`DB_ENCRYPT` effectif vrai et passphrase présente dans la config — et base existante (`_db_has_schema`) sans
`enc_header`, lue en `mode=ro` (rien d'écrit, aucune passphrase ni KDF). Base illisible : ignorée (ce n'est pas « en
clair »). `/access` ajoute `db_plain` (liste des libellés) à chaque nick, vide pour un nick sans droit (rien révélé).
UI : `plainDbBadge(nick)` sur la carte serveur et la page détail (`detailPlainBadge`), à partir de `myAccess`.

### TreeHist -X : changements entre deux archives (1.0.133 / borgHelperWWW 1.27.0 / UI 1.16.0)

`_treehist_changes(n, prefix, conn, archive_from, archive_to)` — source : `diff_index` seul (les paires indexées),
jamais le snapshot (qui ne donne que droits/propriétaire, dernier état connu). Plage `archive_new_date > date(A)` et
`<= date(B)` : A est l'état de départ, ses propres changements (paire qui la produit) sont exclus. `_archive_date` lit
la date de l'archive ELLE-MÊME (archive_stats, sinon diff_index.archive_new, sinon archive_snapshot) — pas
`_diff_archive_filter._date_of`, qui peut renvoyer la date de l'archive suivante (ligne où elle est `archive_old`).
Archive inconnue ou A non antérieure à B : `{'error': …}`.

Mêmes principes que la piste 2 : valeur stockée, `skip = len(préfixe stocké)+1`, `rest = substr(path, skip+1)`. Deux
requêtes : enfants directs (`instr(rest,'/')=0`) avec leurs événements propres (chronologiques), et
`substr(rest,1,instr(rest,'/')-1), archive_new, MIN(date) … GROUP BY 1,2` pour les enfants ayant des changements
plus profonds (événements synthétiques `modified` pour les archives sans événement propre, comme TreeHist). Un
décodage par enfant affiché. Type : snapshot si l'entrée existe encore, sinon `_diff_entry_type` du dernier
événement propre ; `deleted`/`last_seen_archive` si ce dernier événement est une suppression. Parité clair/chiffré
contrôlée par `CodecSelfTest`.

borgHelperWWW : `/treehist?changes=true` → `-X`, `changes` dans la clé du cache par périmètre (le contrôle de
couverture de 1.26.7 l'impose). Filtrage par périmètre inchangé (`_filter_treehist`, sur `full_path`) ; un
répertoire parent du périmètre apparaît en mode changements s'il a eu un changement en dessous (éventuellement hors
périmètre), réduit à une entrée de navigation nue comme en mode normal.

UI : état `browseChanges={from,to}` (exclusif de `browseArchive`), adresse `?depuis=A&jusqua=B` (les deux bornes ou
rien ; prioritaire sur `?archive=`), titre `🗂 nick:/chemin (A → B)`. Archives proposées : clés du `Report` hors
ligne (index, ordre chronologique), en cache par serveur. Tests : routeur Node (39 cas), parcours Chrome headless
(10 contrôles) sur un dépôt borg de test.

### Sentry : erreurs logicielles et alertes opérationnelles seulement (1.0.132 / borgHelperWWW 1.26.8)

`_sentry_init(dsn, release)` (source unique, CLI et borgHelperWWW) : plus de `traces_sample_rate` — le `1.0` précédent
envoyait une transaction de performance à chaque invocation. Restent : l'excepthook (erreurs logicielles ; les
erreurs de base chiffrée sont interceptées avant, voir 1.0.124) et `sentry_alert(kind, nick, message, cfg, extra,
release)` : n'envoie que si `kind` ∈ `_sentry_alert_kinds(cfg)` (`SENTRY_ALERTS`, liste ou `all`, défaut vide) et
qu'un DSN existe ; initialise Sentry s'il ne l'est pas (borgHelperWWW n'a pas de Sentry par ailleurs) ;
`capture_message(level='error')` dans un `push_scope` (étiquettes `alert`/`nick`, empreinte
`['borghelper-alert', kind, nick]` : une issue Sentry par type et serveur), `flush(5)` ; ne lève jamais.

Émetteurs : `backup()` (borgHelper) si `newretC != 0`, même règle que la notification push d'échec ; watcher
borgHelperWWW pour une ligne `bkp_status` jamais terminée au-delà de `BKP_STATUS_TIMEOUT` (AD-7 — un échec ordinaire
est déjà signalé par borgHelper, pas de doublon) ; `_check_overdue` pour `overdue`, réservation propre
`_overdue_claim('<nick>#sentry', archive, niveau)` — même rappel par période, **indépendante** du push (émise même sans
pywebpush ni abonné). Tests : faux transport Sentry (`CodecSelfTest`), `sentry_alert` remplacé par un enregistreur
(`push_selftest`) — aucun envoi réel.

### Contrôles de la clé du cache par périmètre (borgHelperWWW 1.26.7)

`push_selftest` analyse (`ast`) le source de chaque route qui appelle `_scoped_cached_mono`/`_multi` : tout paramètre
de sa signature (hors `request`, `nick`, `x_api_key`, `x_borg_passphrase`, `json_output`) doit apparaître comme clé du
dict `params` (affecté à `params=` ou passé en argument). `json_output` est exempté parce que la branche à périmètre
répond toujours en JSON (`_run_scoped`), le paramètre n'y change rien. Un nouveau paramètre de route non ajouté à la
clé fait échouer le contrôle. Complété par un contrôle comportemental de `_scoped_cached_mono` (miss/hit selon
`params`) et de la dégradation silencieuse quand `SCOPE_CACHE_DB` ne s'ouvre pas.

### Rétention et bornage des historiques (1.0.127 / borgHelperWWW 1.26.3)

`STATS_RETENTION_MONTHS` (13 par défaut, par nick) gouverne désormais trois choses : purge de `repo_stats` à
l'écriture (1.0.192 : la plus récente des mesures expirées est gardée, `baseline` de `RepoHistory`) ; **bornage à la lecture** de `RepoHistory` (même borne, pour qu'une valeur abaissée s'applique
dès l'affichage suivant) et d'`ArchiveHistory` (`archive_date >= strftime('%Y-%m-%dT%H:%M:%S','now','-N months')`,
format ISO `T` des dates d'archive ; `archive_date` NULL conservé ; départage `ORDER BY archive_date,archive`) ; purge
de `bkp_status` au démarrage d'un Bkp (`started_at` plus vieux que N mois). **`archive_stats` n'est jamais purgée par
âge** : Report et l'Historique complet en ont besoin tant que l'archive existe (archives mensuelles/annuelles
conservées par `KEEP_*`) ; elle suit déjà la rétention réelle du dépôt (`_cleanup_index_after_prune` supprime les
lignes des archives disparues, rapprochement 1.0.140) — seule la série des graphiques est bornée. Depuis 1.0.140, la
série garde aussi les archives disparues dans la rétention (lignes figées de `history.db.archive_chart`, `pruned=true`). Fixtures `CodecSelfTest` à dates fixes :
`STATS_RETENTION_MONTHS=1200` dans leur rc, pour ne pas devenir fausses avec le temps.

borgHelperWWW : `_push_purge_expired()` (watcher, toutes les `PUSH_PURGE_INTERVAL`=3600 s, première passe au
démarrage) retire du fichier de préférences (qui fait foi) les entrées dont `expires_at` est dépassé, puis leurs
lignes `push.db`. `PUSH_VAPID_SUB` validé au démarrage (`mailto:x@y` ou `https://…`), `[WARN]` jamais bloquant.

### DuIdx groupé : motif honoré composant par composant (1.0.125)

`_duidx_group_spec(pattern)` -> `(sel, depth, match)`, source unique (borgHelperWWW l'importe pour
`_recompute_duidx`, jamais recopiée) : composants non vides du motif ; `sel` = `('under', plus long préfixe
littéral)` (ou `('all',)`) pour borner le SQL ; `depth` = nb de composants - 1 (clé `_duidx_path_key`) ; `match` =
regex ancrée, un composant par rang (`*`→`[^/]*`, `?`→`[^/]`, le reste `re.escape`), suivie de `(?:/.*)?` pour
compter la sous-arborescence dans son groupe — `None` quand le reste du motif est exactement `*` (cas historique
`foo/*`, sortie strictement identique, vérifiée sur 36 combinaisons clair/chiffré × texte/`-j`/`-R`). Mode texte/`-j` :
`key_fn` renvoie `None` hors motif et `_duidx_collect` ignore ces lignes ; `-R` : lignes brutes filtrées par `match`
avant sortie, donc borgHelperWWW ne regroupe que des lignes déjà dans le motif. Le filtre est appliqué en Python
après décodage : même résultat en base chiffrée.

### Erreurs de base chiffrée au niveau CLI (1.0.124)

`DbKeyError`/`DbModeError`/`DbTamperError`/`DbCodecError` ne sont pas des `sqlite3.Error` : les `except
sqlite3.Error` des commandes ne les voyaient pas, et `_open_db` est appelé très tôt (`_is_index_empty`…) — une
passphrase fausse faisait planter toutes les commandes de lecture (trace + événement Sentry par l'excepthook). Filet
unique dans le bloc `__main__` : `[ERREUR] <Type> : <message>`, code 2 (Sentry ne voit plus rien : l'excepthook n'est
pas atteint). `_open_db` préfixe le message par le nick (`DbKeyError`, `DbTamperError` de lecture d'en-tête). Les
traitements par nick existants (`_codec_fail`, Report) restent prioritaires. Limite : avec `-n ALL`, un nick en
erreur arrête la commande (pas de reprise par nick au niveau du filet).

`_enc_header_read` : `sqlite3.DatabaseError` (hors « no such table ») → `DbTamperError` au lieu de `None` — un
fichier illisible n'est plus pris pour une base `plain`. Non traité : une base chiffrée dont la ligne `enc_header`
aurait été supprimée reste indiscernable d'une base `plain` (aucun marqueur indépendant du mode).

`_executescript_atomic(conn, script)` : `BEGIN IMMEDIATE; … COMMIT;` dans le même `executescript`, `ROLLBACK` si
erreur (`executescript` valide sinon chaque instruction séparément). Utilisé par `_migrate_archive_snapshot` et
`_migrate_repo_stats`. `_close_quiet(conn)` : fermeture sur les chemins `except sqlite3.Error` (connexion initialisée à
`None` avant chaque `try`).

### Décodage limité aux enfants directs (`TreeHist`, 1.0.121, piste 2)

**Contrat (choix utilisateur).** Sur base chiffrée, `_treehist_listing` ne décode — donc ne vérifie — que le
répertoire listé (son entrée propre, requête `path=?` sur la valeur stockée) et ses **enfants directs**. Un segment
altéré plus profond n'est détecté qu'en descendant jusqu'à ce qu'il devienne enfant direct, ou par
`TreeFind`/`Search`/`DuIdx`… (décodage complet vérifié ; depuis 1.0.223 `TreeFind`/`Search` par `decode_split`, même vérification, voir plus haut). Le répertoire listé et ses enfants
restent vérifiés à chaque affichage (préfixe décodé par le mémo par segment, puis un segment par enfant).

**Mécanique.** AD-3 ne chiffre pas le séparateur `/` et l'alphabet stocké est ASCII (`A-Za-z0-9.-` + `/`) :
`substr`/`instr` de SQLite y sont exacts au caractère près. Avec `skip = len(enc(préfixe))+1` (0 à la racine) et
`rest = substr(path, skip+1)`, sous l'intervalle `_psel_under` :

- `instr(rest,'/')=0` → lignes des enfants directs (type/droits/propriétaire), décodées une par une ;
- `SELECT DISTINCT substr(rest,1,instr(rest,'/')-1)` pour `instr(rest,'/')>0` → segment chiffré de chaque enfant
  ayant des descendants (répertoire, même sans ligne propre — ex. `lib` quand seul `/lib/modules` est sauvegardé),
  décodé une fois : `children[nom]=True`.

SQLite fait le tri structurel en C ; Python décode une valeur par entrée affichée au lieu d'une par ligne du
sous-arbre (`…/kernel` de la démo : 6 474 → 15). Base `plain` : boucle Python d'origine, inchangée.

**Mesures.** Sorties JSON identiques (14 cas : 7 préfixes de la racine à `…/drivers/net/ethernet`, avec et sans
`-b ALL`) entre ancienne et nouvelle version, et entre base claire et copie chiffrée de la démo. Listing seul
(profil, `…/kernel/drivers -b ALL`) : ~330 → ~90 ms ; de bout en bout, un processus par appel, le reste est le
démarrage + KDF (piste 3). `PerfBench` 250k, deux paires en ordre alterné (machine bruitée : code clair inchangé
variant de ±30 %) : `TreeHist` racine chiffré **2,85/4,15 s → 1,40/1,64 s**, désormais au niveau du clair
(1,86–2,20 s) ; sous-répertoire profond : clair et chiffré équivalents, le coût restant (requêtes d'événements
`_events_for`) est commun aux deux modes.

**Contrôle.** `CodecSelfTest` « TreeHist chiffré, altération » (remplace le contrôle d'altération profonde à la
racine) : 2e segment de `etc/sub` altéré → racine affichée avec `etc`, `TreeHist etc` en erreur propre ; 1er segment
altéré → racine en erreur propre.

### Exploration rapide de `TreeHist` (borgHelper 1.0.219, borgHelperWWW 1.36.0, story 121)

**Demande** (utilisateur, 2026-11-12) : l'ouverture d'un répertoire de l'explorateur prend « un temps monstre », d'autant plus que le
nick a de fichiers et de sauvegardes. Cause supposée : la base. **Décision** (2026-11-17, après mesure) : correctifs de requêtes sans
changement de schéma + lancement de `borgHelper` par WWW depuis du bytecode en cache ; la table par répertoire façon System V (un id par
répertoire, pointeurs vers ses fichiers et sous-répertoires) est écartée — sur le bac elle ne gagnait que ~0,25 s à la racine
de plus que ces correctifs, pour +33-42 % de taille de base et des invariants à tenir par chaque écrivain (Index incrémental, purges,
DbEncrypt/Decrypt/Rekey, migration).

**Où allait le temps** (bac `work/s121/bac` écrit par les écrivains réels : 108 118 entrées, 48 archives, 10 snapshots, `diff_index` 30 768
lignes ; clair et chiffré ; 3 025 entrées dans le gros répertoire) : un clic sur le gros répertoire en mode `-b ALL` = 20-23 s, dont
97 % dans UNE requête par entrée affichée. Sans statistiques (aucun `ANALYZE` n'est jamais lancé : une base par nick, `nick=?` ne filtre
rien), SQLite choisit `idx_diff_nick_date (nick=?)` pour les requêtes « événements d'un chemin » (`WHERE nick=? AND path=? ORDER BY
archive_new_date,id`) afin d'éviter le tri : chacune balaie tout `diff_index` (5 instructions SQLite par ligne), soit (entrées + 1) x lignes
de `diff_index`, le produit fichiers x archives de l'énoncé (même plan en SQLite 3.37.2 et 3.50.4). Le reste d'un clic ordinaire (1,1-1,8 s) :
compilation des 2,8 Mo du script à chaque lancement (~0,6-0,8 s), dernière archive par la vue (10,8 M d'instructions, 0,26-0,33 s),
deux `COUNT(*)` (~50 ms), KDF en base chiffrée (55-70 ms, une fois par processus).

**Correctifs de `TreeHist` (borgHelper 1.0.219)** — sorties inchangées (texte et `-j`, ALL / plage / `-X`), prouvées par comparaison
avec 1.0.218 (voir Contrôles) :

| Requête | Avant | Maintenant |
|---|---|---|
| événements propres d'une entrée (`_events_for`) et dernier événement d'un supprimé | plan `idx_diff_nick_date`, balayage de `diff_index` par entrée | `INDEXED BY idx_diff_nick_path` : une recherche `(nick,path)` puis le tri des quelques lignes du chemin — plan déterministe, indépendant des statistiques et de la version de SQLite (`ANALYZE` écarté : il faisait passer `_date_of` en `SCAN`) ; l'index est créé par `ensure_diff_db` (absent : erreur SQLite visible, jamais une sortie fausse) |
| dernière archive snapshotée (TreeHist, `-X`, TreeFind) | `SELECT archive FROM archive_snapshot_v … ORDER BY archive_date DESC LIMIT 1` : K x N lignes + recherche + tri | `_latest_snapshot_archive` : K sauts d'index sur `archive_snapshot (nick,archive)` puis la date d'une ligne par archive (`archive_snapshot_v`) |
| `_is_index_empty` | 2 `COUNT(*)` | 2 `EXISTS` (3,3 M d'instructions et 45-70 ms -> moins de 20 instructions) |
| `-X` : droits/propriétaire des entrées | une requête par entrée (lecture de toute la dernière archive à chacune) | une requête pour tous les enfants directs (mêmes bornes de répertoire et séparation `instr(rest,'/')=0` que les événements) |
| `FileHist` (jumelle) | même plan par date, une fois par commande | `INDEXED BY idx_diff_nick_path` |

*Dernière archive — départage à date égale.* L'ancienne requête laissait l'ordre des archives de même date au plan SQLite (nom croissant
sans statistiques, ordre d'insertion après un `ANALYZE` : mesuré). Il est maintenant explicite — **nom d'archive le plus petit** —,
identique à ce que rendait toute base réelle, et testé. La liste des candidats vient d'`archive_snapshot` elle-même (pas de la sentinelle
`archive_snapshot_indexed`, que la story proposait) : même résultat que l'ancienne requête pour une base dont des lignes n'ont pas de
sentinelle (lignes écrites à la main par les contrôles, base d'avant la sentinelle), une archive sans ligne lisible (sentinelle seule,
ligne sans version dans `snapshot_file`) restant ignorée comme avant.

*Non retenu (mesuré, gain insuffisant).* Contenu du répertoire par intervalle sur `idx_snapfile_nick_path` (`snap=rng`) et événements
groupés en deux requêtes (`ev=grp`) : après les correctifs ci-dessus le listage du gros répertoire coûte 1,2 M (clair) / 2,4 M
(chiffré) d'instructions SQLite au lieu de 420 M ; le plancher restant (lecture de la dernière archive, N lignes) ne vaut pas deux requêtes
de plus par mode clair/chiffré.

*Jumelles examinées* (requête « événements d'un chemin » de même forme) : `FileHist` (corrigée) ; `TreeFind` (suppressions : `NOT EXISTS` sur
`e.path=d.path`, plan `idx_diff_nick_path` vérifié sur le bac) ; `Search`, `DuIdx`, `DiffTop`, `IdxTop` (une passe sur un intervalle de
préfixe ; `_snap_notin` : corrigé, voir plus bas) ; `LstBkpFls` (index `(nick,archive_new)`) ; `Restore` (`_find_last_archive_with_file`, une requête).
**`_snap_notin`** (revue 1) — `NOT EXISTS (SELECT 1 FROM diff_index d WHERE d.nick=… AND d.path=archive_snapshot_v.path AND d.archive_new_date>=?)`
par ligne de snapshot de `Search`, de la partie snapshot de `FileHist` et de `DuIdx -b` : avec une borne de date SQLite choisit
`idx_diff_nick_date (nick=? AND archive_new_date>?)` et relit, pour CHAQUE ligne, les lignes plus récentes de tout `diff_index` (24 M
d'instructions contre 96 k sur le bac) ; `INDEXED BY idx_diff_nick_path` (sortie identique : même prédicat, autre chemin d'accès). **Événements
récursifs d'un sous-répertoire** (`_events_for`, `deep`) : sous une plage de dates, `idx_diff_nick_date` lisait toute la plage du nick
pour chaque sous-répertoire (55 k instructions contre 4 k) ; `INDEXED BY idx_diff_nick_path` quand le répertoire a une borne de chemin
(la racine n'en a pas : plan inchangé).

**Bug « archive épinglée » (même story).** « Explorer » d'une archive X (`-b X -B X`) listait le contenu du **dernier** snapshot filtré
par la date de X : sur le bac (Maildir, X = 8 archives avant la dernière), 256 entrées ajoutées après X s'affichaient comme présentes
et 128 entrées présentes dans X, supprimées après, s'affichaient « supprimées ». Maintenant, si X a un snapshot en base (au moins une
ligne lisible), c'est lui qui est listé (champ `archive` = X, type/droits/propriétaire de X) et une entrée est « supprimée » si son dernier
événement **à la date de X** est une suppression (`AND archive_new_date<=<date de X>` dans la requête du dernier événement) : une entrée
ajoutée puis supprimée après X n'y figure pas. Les événements de la vue sont ceux de la paire dont X est l'archive récente (`archive_new=X`) :
`_diff_archive_filter._date_of(X)` rend la première ligne où X est `archive_new` OU `archive_old`, donc la date de l'archive SUIVANTE pour la plus
ancienne archive. `archive_date` NULL dans le snapshot : la date vient d'`_archive_date` (archive_stats, diff_index) ; introuvable : traité comme
sans snapshot. **X sans snapshot** (au-delà d'`IDX_SNAP_KEEP`) — décision de l'utilisateur du 2026-11-17 : **aucune liste, aucun borg**, message
`contenu de X non indexé — snapshots gardés : les N derniers (IDX_SNAP_KEEP) ; LstBkpFls / Restore pour le lire` (texte ; JSON `{'error': …}`,
comme « aucun snapshot ») ; revue 2, décision de l'utilisateur : X **inconnue de l'index** (ni snapshot, ni `archive_stats`, ni `diff_index` : sauvegarde récente
avant l'Index, ou faute de frappe) -> `X pas encore indexée — lancez Index (ou attendez l'Index de fin de Bkp)` ; X connue (archive_stats, diff_index) sans snapshot : date
de X >= date du dernier snapshot (`_latest_snapshot_archive`, sa date par sonde ou `_archive_date`), ou aucun snapshot -> le même « pas encore indexée » (revue 3 : l'Index de fin
de Bkp n'a pas encore listé ses fichiers, ce n'est pas la rétention) ; plus ancienne -> message IDX_SNAP_KEEP ; snapshot présent mais date introuvable partout ->
`date de X inconnue — relancer Index`. Choix de la dernière archive et listage dans UNE transaction de lecture (`BEGIN` dans `treehist` et `treefind`) : un Index
concurrent ne peut pas purger un snapshot entre les deux (instantané WAL unique). **UI 1.28.1** : notice « Droits et propriétaire » = ceux de
l'archive affichée en vue épinglée, dernier état connu ailleurs ; la boîte de téléchargement d'une entrée en vue épinglée présélectionne l'archive affichée.
**Cache de réponses de WWW** : l'empreinte (`_cache_fingerprint`, donc `scopecache.db`, persistante) porte la version de borgHelper et la date et la taille
du fichier lancé — une réponse de 1.0.218 (vue épinglée fausse) n'est pas resservie après la mise à jour.

**Lanceur de borgHelper par borgHelperWWW (1.36.0).** `python3 borgHelper` compile le script (2,8 Mo) à chaque lancement : un script
principal n'a jamais de `.pyc`. Tous les lancements de WWW (`_build_borghelper_argv_env` : commandes synchrones, Bkp détaché, BkpReconcile,
`_run_scoped`) passent par `[python, <lanceur>, <borgHelper>, -C, <rc>, -c, <commande>, …]`. Le lanceur (`borgHelper-launch.py`, source
`_LAUNCHER_SRC` de WWW, écrit au premier besoin par `_launcher_prepare` en `.tmp` + `os.replace`, mode 600, relu à chaque lancement s'il a
disparu) : pose `sys.argv = [<borgHelper>, …]` et `sys.path[0]` = dossier réel du script, charge le fichier par `SourceFileLoader('__main__',
<chemin absolu>)` — même `__name__`, `__file__` (chemin absolu, comme un script en 3.9+), `sys.modules['__main__']` que le script lancé tel
quel —, compile **avec `sys.pycache_prefix` posé le temps de `get_code` seulement** (les imports de borgHelper gardent les `.pyc` habituels
de la bibliothèque standard), puis `exec` : le corps de `__main__` est `_cli_entry()` et rien d'autre. Même processus, mêmes signaux,
groupe, code de sortie, stdout/stderr (seules les traces d'un plantage montrent UN cadre de plus, `borgHelper-launch.py <module>` : le regroupement Sentry des plantages venus de WWW change une fois à la mise à jour — accepté par l'utilisateur, revue 2). Un lanceur FICHIER et non
`-c` : `argv.index('-c')` (`_argv_label`, journal, spies de selftest) retrouve toujours la commande de borgHelper.

*Dossier de cache* (`BORGHELPERWWW_PYCACHE_DIR` / `--pycache-dir` / `pycache_dir`, défaut `<CACHE_DIR du maître>/<préfixe>-pycache/`, à côté
de `scopecache.db`) : créé en 700 (`mkdir` — le parent doit exister — puis `chmod 700` de ce seul dossier) ; un dossier EXISTANT n'est accepté que s'il
est déjà à ce compte et fermé au groupe et aux autres : trop ouvert ou d'un autre compte, il est **refusé** (jamais `chmod` — ce pourrait être
un dossier partagé, `/tmp`, `/usr/local/bin` ; jamais vidé), un `.pyc` déposé par un autre compte serait du code exécuté ici. Le lanceur est lu
sans suivre de lien (`O_NOFOLLOW`, fichier ordinaire du compte) et remplacé s'il diffère. **Parents** (revue 2, façon `StrictModes` d'OpenSSH) : chaque parent du chemin
RÉEL doit être à root ou au compte du serveur et fermé en écriture au groupe et aux autres (bit sticky toléré : `/tmp`, `1777`) — sinon un compte qui y écrit
renommerait le dossier et en recréerait un à lui, donc son propre lanceur exécuté sous le compte de WWW. `_launcher_parents_ok` retourne le PREMIER parent fautif
`(chemin, mode, uid)` (None si tout convient) : le `[WARN]` le nomme avec son mode et son compte et donne le remède (`chmod g-w,o-w <parent>` ou `--pycache-dir`) ;
décision de l'utilisateur (revue 3) : règle stricte conservée — 775 sous umask 002 désactive le cache même si le groupe n'a qu'un membre. Contrôles par lancement
(chemin rapide de `_launcher_path`) : parents (`lstat` de chaque parent) ET dossier. La vérification des parents porte sur le **chemin réel** (les liens du chemin configuré
sont résolus d'abord par `realpath`) ; le dossier lui-même (un `lstat` du chemin réel : vrai dossier — le chemin réel n'est plus un lien —, ce
compte, mode `0700`) est revérifié à CHAQUE lancement ; `mkdir` puis `fchmod` sur un descripteur `O_DIRECTORY|O_NOFOLLOW` (jamais `chmod` suivant un lien), `FileExistsError`
toléré (deux workers) puis mêmes contrôles. Les `.pyc` sont rangés sous `pyc/<st_mtime_ns>-<st_size>-<st_ino de borgHelper>/` : un fichier remplacé (même seconde, même
taille) n'est jamais exécuté depuis l'ancien bytecode ; les anciens sous-dossiers sont supprimés une fois par processus et par dossier, à la préparation (après le contrôle du
dossier : seuls les vrais sous-dossiers de ce compte au nom `<chiffres>-<chiffres>-<chiffres>` autres que la clé courante, jamais un lien ni un autre nom). Le défaut du dossier passe par `abspath` (un `cache_dir` relatif
du rc), un `pycache_dir` explicite relatif reste refusé. `pycache_dir` : `~` développé, chemin relatif refusé.
Inutilisable (non inscriptible, parent absent, trop ouvert, relatif) : **lancement normal** (`[python, <borgHelper>, …]`), une ligne `[WARN]` une
fois (rejoué après une préparation réussie suivie d'un nouvel échec), jamais une erreur ; préparation échouée : pas de nouvel essai avant 15 s. Le push selftest signale en tête
« TMPDIR : parents trop ouverts » quand son TMPDIR est inscriptible par le groupe (le lanceur y refuserait le cache, d'où des FAIL sinon opaques). Le lanceur ne compare son contenu qu'à la première préparation du
processus (deux versions de WWW sur le même dossier : celle qui a écrit en dernier gagne). Serveur arrêté : le dossier peut être supprimé ;
supprimé serveur vivant entre le choix du lanceur et l'exec, un lancement échoue (code 2) et le suivant réécrit le lanceur. `PYTHONDONTWRITEBYTECODE`
hérité : levé le temps de charger borgHelper (sinon aucun `.pyc`, gain perdu sans signe) ; `sys.pycache_prefix` précédent restauré ; `PYTHONSAFEPATH` /
`-P` respectés (`sys.path[0]` intact) ; `__builtins__` = le module, comme pour un script. Le `.pyc` (`pyc/<chemin absolu de borgHelper>cpython-3NN.pyc`) est validé par la date et la taille du
source : une nouvelle version de borgHelper est recompilée au premier lancement. **Jamais à côté de `borgHelper`** (`/usr/local/bin` en production). Le
dossier est jetable. L'interpréteur de la production n'est pas connu d'ici : le cache est par étiquette d'interpréteur.

*Lecteurs de la ligne de commande des enfants* (inventaire) : borgHelper — `_proc_create_run` (balayage) lit l'argv de TOUS les processus, borgHelper
lancés par WWW compris, mais ne retient que ceux dont une sous-commande borg (`create`, `--comment`) y figure : le chemin du lanceur n'en est jamais une,
classement inchangé ; `/proc/<pid>/cmdline` ailleurs (`_st_cmd`, `_rb_procs`, contrôles de `Restore`,
`_rb_ext_kill_diff`) : processus de **test** (`sleep`, borg factice, wrapper) — aucun ne reconnaît un borgHelper lancé par WWW. borgHelperWWW —
aucune lecture de `/proc/<pid>/cmdline` ; consommateurs de la LISTE argv construite : `_argv_label` (`-c`), `_log_child_rc` (`-C`), spies des
selftests — `-C`/`-c`/`-n` gardent leur index relatif. `ps`/`pgrep -f borgHelper` : le chemin de borgHelper reste dans la ligne.
La commande Restore **affichée** (`_restore_cli_commands`) reste la vraie CLI.

**Contrôles.** CodecSelfTest (`TreeHist 1.0.219 …`, `_is_index_empty 1.0.219`) : JSON identique à une référence lente recopiée dans le contrôle
(`_s121_ref_listing`, `_s121_ref_changes` = le code de 1.0.218) sur 286 combinaisons (clair/chiffré, 11 préfixes, ALL/plage/`-b` seul/épinglée sur
le dernier/`-X`, erreurs) ; départage et cas limites de la dernière archive ; vue épinglée (contenu de X, ajouts et suppressions
postérieurs, supprimées à la date de X, événements de X seulement, clair == chiffré, X sans snapshot : message, aucune liste) ; garde de plan (toute requête `path=…` tracée pendant un
listage utilise `idx_diff_nick_path`, jamais `idx_diff_nick_date`, éprouvée sur la requête d'avant) et borne de coût (coût en instructions
SQLite < 7 x pour 4 x plus d'entrées et de `diff_index` ; un produit donnerait ~16 x). Push selftest de WWW : lanceur (argv, `__name__`,
`__file__`, `sys.path[0]`, code de sortie, stdout/stderr identiques au script ; `.pyc` sous le dossier de cache et rien à côté ; relancé :
réutilisé ; source modifiée : recompilée ; dossier inutilisable : lancement normal et un seul `[WARN]` ; dossier existant en 777 ou 750 REFUSÉ, mode inchangé ; lanceur-lien jamais suivi ; dossier d'un autre compte refusé ; câblage de l'option, de la variable, de la clé de conf et du rc, défaut en mode dossier ; empreinte des caches ; SIGTERM de
groupe au délai ; cmdline de l'enfant ; Restore affiché) et, pour la ligne 14 de la story 119, nicks `BKP_PULL = direct` (sondé), direct avec
`SSH_REMFO` et `BKP_PULL` inconnue (non tirés, aucune sonde) de `/bkp/probe`.

**Mesures** (`work/s121/mesure_t5.py`, mesure finale sur le code corrigé de la revue 1 ; 7 tours entrelacés avant/après, médiane, Python 3.10 ; machine
chargée — load average 7 à 16 : d'autres sessions et les comparaisons en cours — donc surtout l'ordre de grandeur, chaque paire de temps étant prise sous
la même charge ; processus du clic tel que WWW le lance ; bac clair `bigp` / chiffré `bige` ; sortie identique à 1.0.218 hors vue épinglée ; brut :
`work/s121/out/t5_final_py310.txt`) :

| cas | avant (1.0.218, script) | après (1.0.219 + lanceur) |
|---|---|---|
| gros répertoire (3 025 entrées), `-b ALL` | 33,6 s / 47,1 s | 0,34 s / 1,11 s |
| gros répertoire, archive épinglée | 11,6 s / 12,8 s | 0,39 s / 0,87 s |
| gros répertoire, `-X` | 4,7 s / 6,1 s | 0,29 s / 0,47 s |
| répertoire profond, `-b ALL` | 1,69 s / 3,00 s | 0,18 s / 0,55 s |
| racine, `-b ALL` | 1,95 s / 3,71 s | 0,47 s / 1,04 s |

*Gain du lanceur seul* (revue 2, `T5_REF=new work/s121/mesure_t5.py` : le MÊME code 1.0.219 lancé comme script, puis par le lanceur ; 7 tours entrelacés,
médiane, Python 3.10, load average 2-3 ; brut `work/s121/out/t5_lanceur_seul_py310.txt`) : gros répertoire `-b ALL` 0,64 s -> 0,15 s (clair), 1,06 s -> 0,44 s
(chiffré) ; profond 0,58 -> 0,09 s / 0,69 -> 0,18 s ; racine 0,56 -> 0,19 s / 0,80 -> 0,32 s ; `-X` gros 0,56 -> 0,09 s / 0,90 -> 0,22 s — soit ~0,45-0,5 s par
clic non servi par le cache de réponses, la compilation des 2,8 Mo ; sortie identique octet pour octet.

Instructions SQLite de `_treehist_listing` après : gros répertoire `-b ALL` 1,20 M (clair) / 2,44 M (chiffré) au lieu de 420 M ; racine 1,5 / 3,1 M.
Le plancher d'un clic est maintenant le démarrage de l'interpréteur et la KDF (base chiffrée), puis la lecture de la dernière archive
(racine : ses N lignes parcourues en Python).

### Exploration par saut d'index (borgHelper 1.0.222, borgHelperWWW 1.36.2, story 126)

**Cause** (audit du 2026-11-19, base de production : un nick, 2 snapshots de 791 000 entrées, `diff.db` 1,9 Go chiffrée siv1, 15 paires indexées) : les requêtes
de snapshot de `TreeHist` (`archive_snapshot_v WHERE nick=? AND archive=? AND instr(substr(path,K),'/')=0`, puis le `DISTINCT substr` des segments, puis la
ligne propre) se planifient en `SEARCH s USING COVERING INDEX sqlite_autoindex_archive_snapshot_1 (nick=? AND archive=?)` + `SEARCH sf USING INTEGER PRIMARY KEY` :
SQLite parcourt les 791 000 lignes de l'archive et fait une recherche par rowid dans `snapshot_file` pour chacune, la borne de chemin n'étant testée
qu'après la jointure. Le coût dépend de la taille de l'archive, pas de celle du dossier : 1,1 Go lus à froid et 5-7 s à chaud pour un dossier de 5 entrées comme pour
la racine. `FileHist` : `archive_snapshot_v WHERE nick=? AND path=?` lisait les 1,58 M lignes des deux snapshots pour UN fichier (1,3-3,4 s).

**Principe** (aucun changement de format) : le chemin est CHERCHÉ au lieu de filtrer l'archive. `snapshot_file` se lit par `idx_snapfile_nick_path` (`INDEXED BY`), l'appartenance
à l'archive se teste par la clé primaire `(nick,archive,file_id)` de `archive_snapshot` (`CROSS JOIN` : ordre de jointure imposé, comme la story 121). Trois briques
(`_SNAP_FROM`, `_SNAP_MEMBER` : les deux moitiés du plan, partagées par toutes) :

| fonction | rôle |
|---|---|
| `_snap_own(conn,n,archive,stored)` | ligne propre (type, droits, propriétaire) d'UN chemin stocké dans l'archive : une recherche ; sert à la ligne du dossier listé et, en `-X`, à chaque entrée changée |
| `_snap_kids(conn,n,archive,stored_prefix)` | enfants directs d'un dossier -> `{segment: [descendants ?, type, mode, owner]}` ; hybride lecture d'un trait / saut d'index |
| `_diff_direct_paths(conn,n,stored_prefix)` | chemins de `diff_index` qui sont enfants directs (candidats « supprimés ») ; même hybride, sans appartenance |

**Saut d'index** (`_snap_kids`, sous-arbre de plus de `_SNAP_SCAN_MAX` lignes) : à chaque tour, UNE requête rend la première ligne MEMBRE de l'archive après le curseur
(`sf.path>? AND sf.path<hi ORDER BY sf.path LIMIT 1`, marqueur `/*saut*/` ; les lignes d'autres archives sont écartées au passage par la recherche en clé primaire).
Segment = reste du chemin jusqu'au prochain `/`. Ligne PROPRE (`seg` seul) : l'enfant est une feuille jusqu'à preuve du contraire, le curseur passe à cette ligne (revue 1 : une seule requête
par feuille ; la première version cherchait en plus un descendant par une requête `LIMIT 1` puis refaisait ce parcours : 2 requêtes par feuille et un double parcours des sous-arbres d'autres archives).
Ligne SOUS `seg/…` : le dossier a des descendants (sa ligne propre, si l'archive la contient, est déjà lue : elle passe avant), le curseur saute le sous-arbre (`>= seg0`, `'0'` = `'/'`+1).
Une requête par feuille, deux par dossier. **Pourquoi pas un saut direct après `seg`** : dans l'ordre des chemins, les frères dont le nom commence par `seg` suivi d'un caractère
inférieur à `/` (`.`, `-`, espace) se trouvent ENTRE `seg` et `seg/…` : `foo`, `foo-bar`, `foo.txt`, `foo/x`. Sauter à `foo0` dès `foo` les perd ; chercher « le frère après `foo` »
puis « après le sous-arbre » revient à `foo` par `foo/x` et boucle sans fin (le prototype de l'audit, `work/audit/out/proto.py`, avait ce défaut : 18/18 cas identiques
sur la base de l'utilisateur, où aucun nom n'est préfixe d'un autre segment, mais boucle infinie sur `foo`, `foo.txt`, `foo/x`). Ici on ne saute qu'en arrivant DANS le sous-arbre ;
le contrôle `_s126_kids_structure` écrit ces chemins à la main et coupe toute boucle par un gestionnaire de progression.

**Preuve d'ordre (chemins chiffrés)** — le saut ne suppose rien sur l'ordre des valeurs chiffrées, seulement leur STRUCTURE : (1) un chemin stocké est `seg1/seg2/…`, chaque segment sur
l'alphabet `A-Za-z0-9.-` (`_b64e` : `+`->`.`, `/`->`-`), jamais `/` : le sous-arbre de `p` est exactement `[p/, p0)` (aucun caractère entre `/` et `0`) — le même intervalle que `PathCodec.prefix_bounds`,
déjà employé par toutes les lectures ; (2) la comparaison est BINARY (octets) en base claire comme chiffrée ; (3) la liste des enfants est triée en Python (`sorted(children)`) sur les noms DÉCODÉS,
l'ordre de visite est sans effet sur la sortie ; (4) `-` et `.` (0x2D, 0x2E) étant < `/`, un segment chiffré peut être préfixe d'un autre (`seg` / `seg-…`) : le cas des frères « entre » est traité
(ci-dessus), il n'a jamais lieu en pratique (le segment commence par 12 octets de tag HMAC, `_PATH_TAG_LEN` : deux segments de même début sont improbables). **Mesuré sur la base chiffrée de production** (`work/s126/ordre.py`, comptes seulement) : 0 chemin stocké hors alphabet,
0 segment vide ; 3 997 dossiers par archive (7 994 lectures sur les deux snapshots, 101 251 enfants au total) lus par saut d'index (seuil 0) ET par lecture complète du sous-arbre : 0 différence
(`{segment: (descendants, type, droits, propriétaire)}`) ; 0 paire de frères dont l'un est préfixe de l'autre. **Portée de cette mesure** (revue 1) : la référence de `ordre.py` est la lecture d'un trait de `_snap_kids` (`_SNAP_FROM`/`_SNAP_MEMBER`), PAS l'ancienne requête par la vue ; la racine et les sous-arbres de plus de 400 000 lignes n'y sont pas comparés. Elle prouve que le saut d'index égale la lecture d'un trait sur les données réelles ; l'égalité avec 1.0.220 vient des 25 cas comparés octet pour octet sur la base de l'utilisateur et des contrôles contre les références lentes (bases fabriquées, différentiel aléatoire).

**Seuil de l'hybride** (`_SNAP_SCAN_MAX = 1000`) : une sonde (`SELECT COUNT(*) FROM (SELECT 1 … LIMIT ?)` sur l'index couvrant, au plus T+1 entrées) compte les lignes du sous-arbre, toutes archives ; au plus T :
une lecture d'un trait (lignes membres, regroupées par segment en Python) ; au-delà : saut d'index. Mesuré (`work/s126/seuil.py`, 108 dossiers réels, `-b` dernière archive, à chaud, meilleur de 2-3, après la simplification de la revue 1 :
une requête par feuille) : lecture d'un trait ≈ 6-10 µs par ligne du sous-arbre, saut d'index ≈ 17 µs par feuille et quelques dizaines de µs par dossier ; le saut gagne dès que les enfants sont rares (419 000 lignes, 217 enfants : 14 ms ; 170 222 lignes,
6 enfants : 0,4 ms contre 2,5 à 3 s en lecture d'un trait), la lecture d'un trait gagne dans un dossier plat (10 564 fichiers : 0,076 s contre 0,18 s ; avant la simplification : 0,46 s). Somme des temps sur les 108 dossiers selon T :
300 : 0,27 s ; 1 000 : 0,28 s ; 2 000 : 0,36 s ; 5 000 : 0,41 s ; 8 000 : 0,55 s ; 10 000 : 0,73 s ; 12 000 : 0,63 s ; 25 000 : 1,08 s ; lecture d'un trait seule : 9,9 s (2,9 s au pire). Le saut ne coûtant plus que ~2,4 x la lecture d'un trait même dans le pire cas
(dossier plat), alors que la lecture d'un trait peut coûter 1 000 x le saut (peu d'enfants, gros sous-arbre), le seuil est BAS : T = 1 000 (pire coût de la lecture d'un trait : 7 ms ; l'ancien seuil de 12 000 coûtait jusqu'à 76 ms par clic sur sept dossiers réels pour gagner 0,1 s sur « gros »).
**Limite connue** : un dossier plat de beaucoup de feuilles (Maildir) passe au saut, ~2,4 x la lecture d'un trait : base fabriquée chiffrée, 60 000 fichiers dans un dossier, 1 snapshot de 60 000 entrées, machine chargée (load 12) : `_snap_kids` seul 0,99 s en saut,
0,47 s en lecture d'un trait ; listage complet 1,6 s (hybride, T = 1 000) à 2,4 s, ancien code 3,1 s sur cette petite archive (le décodage des 60 000 noms, ~1,3 s, domine) ; sur une archive de 791 000 entrées l'ancien code coûte 5-7 s de plus. Avant la simplification de la revue 1 : saut 2,8 s, lecture d'un trait 1,4 s (2 requêtes par feuille).
**Limite connue (revue 2, R2-4) : un sous-arbre présent seulement dans une AUTRE archive.** Le saut écarte les lignes d'autres archives par une recherche en clé primaire PAR LIGNE : un dossier vidé ou supprimé dans l'archive listée (ligne propre seule, ou plus rien) mais plein dans un snapshot plus ancien encore gardé, ou la vue épinglée d'une archive ancienne alors qu'un gros dossier a été ajouté depuis, se parcourt ligne à ligne. Mesuré (revue 2) : 30 000 fichiers sous un dossier d'une autre archive, 308 000 instructions SQLite, 19 à 26 ms ; sur un dossier de 400 000 entrées supprimé : ~0,3 s. Le coût est borné par les lignes des AUTRES snapshots sous le dossier, donc jamais au-delà de l'ancien balayage d'une archive réelle de même taille — mais « coût proportionnel au dossier » est exact pour l'archive listée, pas pour les autres. Résultat toujours exact.

**Autres lectures de `TreeHist`** : (a) `_events_for` reçoit le chemin STOCKÉ de l'entrée (lu en SQL) : plus de `_path_stored(full_path)` ni de deux `_psel_under` par entrée (3 encodages complets, 74 000 HMAC pour 10 564 entrées) ;
(b) les événements des sous-répertoires et ceux du répertoire listé (`.`) viennent d'UNE lecture `GROUP BY (enfant direct, archive_new, archive_new_date)` du sous-arbre de `diff_index` (`_deep_fill`, au lieu d'une lecture du sous-arbre PAR répertoire : 18 x 40 000
lignes au 2e niveau) : le coût reste proportionnel aux lignes du sous-arbre de `diff_index` (aucun index ne couvre `(nick,path,archive_new)`, la ligne est lue pour `archive_new`) : ~5 µs par ligne, 0,2 s pour 44 700 lignes.
**Ordre à date égale** (revue 1, C-1 : deux archives de même seconde — `--timestamp`, recreate, transfert) : l'ancienne lecture `SELECT DISTINCT archive_new,archive_new_date … ORDER BY archive_new_date` rendait les paires dans l'ordre de PREMIÈRE APPARITION du parcours
(le tri SQL est stable) : par (chemin, id) sous un préfixe (parcours de `idx_diff_nick_path`), par id à la racine (parcours de `idx_diff_nick_date`) ; ce n'est PAS l'ordre des noms. `_deep_fill` lit donc, par groupe, `MIN(path||char(0)||printf('%020d',id))` et `MIN(id)`
et trie sur (date, rang) — rang par chemin pour les enfants et pour `.` sous un préfixe, rang par id pour `.` à la racine : mêmes sorties qu'avant, vérifiées par le décor `kz`/`ka` (même date, noms inversés par rapport à l'indexation, chemins inversés par rapport à l'indexation) et par le différentiel aléatoire à dates égales ;
(c) les candidats « supprimés » se lisent par `_diff_direct_paths` (le sous-arbre entier de `diff_index` n'est plus lu : 0,09 s -> quelques ms), et un enfant déjà lu dans le snapshot n'est plus décodé deux fois ;
(d) **transaction de lecture, défense en profondeur** (revue 1, C-6 ; revue 2, R2-2/R2-3) : `_treehist_listing`, `_treehist_changes` et `FileHist` passent par le gestionnaire `_read_tx` existant (story 88 : `BEGIN` différé si l'appelant n'est pas déjà dans une transaction, base en WAL seulement, rollback à la fin). `TreeHist` ouvrait DÉJÀ une transaction avant la dernière archive (1.0.219) : par la CLI ou WWW `_read_tx` ne fait rien et rien ne change. Il garantit qu'un appel DIRECT des méthodes lit aussi un seul instantané — les milliers d'instructions du saut, ou les 2+2K de FileHist, ne verraient sinon chacune que leur état WAL (un Index ou une purge `IDX_SNAP_KEEP` validant entre deux : listage partiel).

**`FileHist`** : une requête par archive de `_snapshot_archives` (K sauts d'index, story 121) : `snapshot_file` par `(nick,path)` + clé primaire d'`archive_snapshot` + le `NOT EXISTS` d'avant (`_snap_notin`, paramétré
par les colonnes de la ligne). Même lignes, même ordre (archives par nom croissant = l'ordre du balayage d'avant, tri stable par date). 1,8-4,4 s -> 0,20-0,23 s.

**JSON compact** (`TreeHist -j` seulement) : `BORGHELPERC_JSON_COMPACT=1` -> `json.dumps(..., separators=(',',':'))` sur une ligne ; toute autre valeur ou l'absence de la variable : `indent=2` comme avant. borgHelperWWW la pose dans
`_build_borghelper_argv_env` (point commun des lancements ; seul TreeHist la lit) et, quand il ré-écrit la sortie — `_expose_stdout` (nicks exposés), `_merge_parts` (plusieurs rc), `_scoped_filter_result` (appelant à périmètre), `_scoped_cached_multi` (réponse servie du cache par périmètre : la forme ne dépend pas de l'état du cache) — garde la forme compacte pour TreeHist (`_dumps_like` : compacte si toutes les sorties lues tiennent sur une ligne, indentée sinon, et pour toute autre commande). « gros » dossier (10 565 entrées) : 3,47 Mo -> 2,58 Mo, ~0,1 s.

**Contrôles** (CodecSelfTest, `_s126_*`, bases fabriquées claire `ep` et chiffrée `ee`, 6 archives dont `kz` et `ka` de même date, versions multiples, lien physique, entrées d'autres archives seulement, dossier de 320 entrées, dossier à un enfant de 400 descendants, nom non UTF-8 en chiffré ; chaque échec s'affiche en dict `{sous-contrôle: …}`) :
`_s126_same_as_reference` (JSON IDENTIQUE, même ordre, à la référence lente d'avant : `_s126_ref_listing` = `_treehist_listing` de 1.0.220 y compris la vue épinglée, `_s121_ref_changes` ; ~2 800 combinaisons ; stratégies forcées par `_SNAP_SCAN_MAX` = 0 / 6 / énorme,
sauts d'index tracés par leur marqueur ; ordre à date égale écrit en dur : racine par id, préfixe en clair par chemin), `_s126_content` (contenu attendu écrit en dur), `_s126_kids_structure` (chemins écrits à la main), `_s126_filehist_same` (`_s126_ref_filehist`), `_s126_plans` (aucune requête ne lit `archive_snapshot` hors clé primaire complète — lignes de plan retenues par table, alias `s` ou index `idx_snap_nick_archive` ;
saut sans TEMP B-TREE ; cinq témoins dont la jointure sans `s.archive=?` et la jointure forcée sur `idx_snap_nick_archive`), `_s126_cost` (6 000 entrées de plus hors du dossier : coût < 1,6 x ; la référence : > 5 x), `_s126_skip_cost`, `_s126_read_tx` (un écrivain qui valide entre deux instructions ne change rien ; vue normale, -X et FileHist), `_s126_compact_json` ; borgHelperWWW : `_child_json_compact`, `_compact_relay` (quatre relais). Chaque échec n'affiche que les sous-contrôles en échec. Gardes existantes adaptées :
`_plans_ok` (seule la clause `ORDER BY path LIMIT 1` d'une requête de saut, marquée `SELECT /*saut*/`, est retirée avant le test LIKE/GLOB/ORDER BY), `_s121_plans_ops` (requêtes `d.path=sf.path` de FileHist ; lecture groupée d'événements choisie par son texte `GROUP BY 1,2,3` + `(path>='`, pas par l'indice qu'elle doit montrer). Ces contrôles tournent aussi hors selftest par `work/s126/run_checks.py` et `run_www.py` (extraction par AST des mêmes fonctions).

**Mesures** (base de production copiée, `work/s126/batch.py`, CLI par le lanceur de WWW, 1 froid / 2 chauds entrelacés avant/après, load 7 à 47 ; froid = pages retirées du cache de l'OS ; sorties identiques à 1.0.220 sur les 25 cas) : voir CHANGELOG ; à charge moyenne (load 7, 5 passages à chaud) racine 0,33 s, niveau 1 0,30 s, niveau 2 0,34 s, niveau 3 0,21 s, « actif » 0,30 s ; sous charge forte le niveau 2 monte à 0,5-0,67 s
(sous-arbre de `diff_index` de 44 700 lignes) ; FileHist 0,17-0,26 s.

## Écriture des chemins et barrière de migration (1.0.102, chiffrement story 3)

Toute écriture de chemin est, comme les lectures (story 2), indépendante du mode : elle passe par `_path_stored(conn,
path)` (no-op en `plain`) avant le paramètre SQL. **Aucune base réelle n'est chiffrée dans cette version** ; `DbEncrypt`
n'existe pas encore (Story 5).

**4 sites convertis** : `store_diff_entries` (`diff_index.path`), `store_archive_snapshot` (`snapshot_file.path`,
`archive_snapshot` par `path`), `_indexsnap_incremental` (uniquement les chemins **ajoutés** via `borg list` — les
chemins lus depuis `diff_index` pour les `removed`/`modified` sont déjà des valeurs stockées de cette même base : les
réutiliser tels quels pour retrouver la ligne `snapshot_file` correspondante est correct sans réencodage, puisque le
codec est déterministe et partage les mêmes clés au sein d'une base), et le bloc d'écriture inline de `index()`
(`db_conn.executemany INSERT INTO diff_index`, dans la boucle `as_completed`).

**`_write_mode_check(conn)`** : relit `db_meta.enc_header` (`_enc_header_read`/`_enc_header_parse`) dans la transaction
en cours et compare le `path_enc` obtenu à `conn.mode` (mode constaté à l'ouverture, posé une fois par `_open_db`).
Écart → `DbModeError` (AD-11), avant tout `INSERT`/`UPDATE`/`executemany` de chemin du site. **Pas un verrou** : aucun
`BEGIN IMMEDIATE` généralisé n'est introduit ici — une garde de cohérence, posée dans la même connexion/transaction
implicite que l'écriture qui la suit immédiatement. Côté migration (`DbEncrypt`/`DbDecrypt`, Story 5 — voir plus bas) :
la toute première transition `plain -> migrating` n'a rien à comparer (aucun `enc_header` n'existe encore) et passe
par `_enc_header_write` (`INSERT ... ON CONFLICT DO NOTHING`, pas un compare-and-swap) ; seules les transitions
suivantes sur un en-tête déjà présent (`siv1 -> migrating`, avancement du curseur, commit final) utilisent le
`BEGIN IMMEDIATE` compare-and-swap (`_enc_header_cas`/`_enc_header_cas_delete`) — cette barrière s'appuie dessus sans
retoucher ces 4 sites. `DbModeError` n'hérite pas de `sqlite3.Error` (AD-5)
: jamais avalée par un `except sqlite3.Error`, elle remonte jusqu'à ce qu'un appelant l'attrape explicitement.
`_indexsnap_incremental` l'appelle deux fois : une fois à l'ouverture (avant la première phase d'écriture — clonage du
snapshot précédent, application des `removed`/`modified`), une seconde fois juste avant la seconde phase (les
`INSERT`/`executemany` sur les fichiers **ajoutés**), qui suit un appel `borg list` en sous-processus — un mode changé
pendant ce sous-processus ne serait sinon jamais détecté pour cette seconde phase.

**`index()` : interception par paire, une seule fois par run.** Le bloc inline attrape `except DbModeError` **avant**
le `except Exception` générique existant (`printer("[WARN] borg diff échoué : ...")`). Sur la **première**
`DbModeError` d'un run : la paire courante n'est ni marquée indexée ni committée (`_write_mode_check` précède tout
`DELETE`/`INSERT` de la paire, y compris la branche `ok=False` — aucune ligne n'est donc écrite pour cette paire, qu'elle
ait réussi ou échoué côté `borg diff`), `set_index_pending_lock(nick)` est appelée (réutilise le mécanisme
`index_pending` déjà utilisé pour la contention de priorité, ne le duplique pas — nouvelle cause, sans conditionner sur
`set_pending` : contrairement à l'interruption par priorité, ce cas doit toujours reporter l'indexation, y compris
quand `backup()` appelle `index()` avec `set_pending=False`), et un message dédié est imprimé (jamais « borg diff
échoué »). Un drapeau local (`mode_changed`) mémorise cet état pour le reste du run : le mode changé est durable
(rien ne le fait revenir en arrière pendant une même exécution d'`index()`), donc les paires restantes ne re-testent
plus la barrière ni ne tentent d'écrire — évite un `set_index_pending_lock`/message par paire (bruyant et redondant
sur une exécution à dizaines de paires). `index()` retourne comme pour toute exécution partiellement en échec, donc
`Bkp` (qui appelle `index()` dans son propre `try/except Exception` générique) ne peut jamais échouer à cause de
cette seule erreur.

**Ailleurs** (`store_diff_entries`, `store_archive_snapshot`), `DbModeError` n'a pas d'interception dédiée : elle se
propage à l'appelant (jamais avalée en silence, AD-11) — pour les deux appelées depuis `backup()`, elle remonte au
`try/except Exception` générique déjà présent autour de l'indexation post-backup, qui l'affiche et laisse `Bkp` se
terminer normalement. `_indexsnap_incremental` ferme sa connexion avant de la relaisser filer (pas de fallback
`borg list` qui réécrirait aussitôt) ; **`indexsnap()`, elle, l'attrape spécifiquement** (autour de la tentative
incrémentale et du fallback `store_archive_snapshot`) : message dédié, `set_index_pending_lock(nick)`, retour `1` —
nécessaire car l'appel `self.indexsnap(...)` en fin d'`index()` (`Index`/`Index -S` en CLI direct) n'a **aucun**
`try/except` englobant sur ce chemin (contrairement à l'appel équivalent dans `backup()`, protégé par son propre
`except Exception` générique, où une `DbModeError` non attrapée localement n'aurait été que masquée en échec
générique, sans `index_pending` posé) ; sans ce traitement, `DbModeError` remontait en traceback non gérée jusqu'à
l'utilisateur sur ce chemin CLI.

**`ensure_diff_db(db_path, create=True)` / `ensure_cache_db(db_path, create=True)` (AD-12).** `create=False` : si le
fichier n'a pas de schéma (`_db_has_schema`, ci-dessous), la fonction retourne sans rien créer — ni fichier, ni table,
ni `enc_header` — et l'appelant répond « non indexé »/« index vide » comme aujourd'hui pour une base absente. Si le
fichier a déjà un schéma, comportement inchangé (`_check_set_meta`, migrations legacy). Seuls `Index`, `Bkp` et
`indexsnap` (créateurs légitimes) gardent le défaut `create=True` — plus `Prune` et `_cleanup_index_after_prune`, en
`create=True` mais seulement sur une base existante (sonde `_db_probe` d'abord ; 1.0.200, story 78 : Prune ne crée plus de
base absente) ; **tous** les autres appelants identifiés (lecture,
l'ensemble complet — pas un sous-ensemble) passent `create=False` : `_duidx_collect`/`_global`/`_raw`,
`_find_last_archive_with_file`, `list_backups`, `list_files`, `cache_clean`, `diffbkp`, `search`, `treehist`,
`treefind`, `filehist`, `prep_report_from_db`, `cache_prune_dryrun`, `cacheJsonBoexWithLM`,
`BorgHelperDB.get_cache_rows`.

**Lecteurs multi-nicks (1.0.167, story 30, A47).** `search`, `filehist`, `treehist`, `treefind`, les trois collecteurs
de `duidx` et les boucles texte de `main` (IdxTop, DiffTop, RepoHistory, ArchiveHistory : `_per_nick_main`) isolent
l'arrêt d'un nick (`_NICK_STOP` : `SystemExit`, `DbKeyError`/`DbModeError`/`DbTamperError`/`DbCodecError`,
`SchemaVersionError`) : `_nick_stop_msg` donne le message réel (exception affichée comme le gestionnaire global de
`main`, ou dernière `[ERREUR]` affichée depuis la marque `_print_mark` et son détail indenté), rangé en
`{nick: {'error': …}}` ; nick seul, tous en échec, Ctrl-C (`sys.exit(130)` de `boex`, `KeyboardInterrupt`) : relancé.
1.0.168 (A50) : une seule copie de cette règle, `_PerNick` (gestionnaire de contexte par nick :
`with iso(n, lambda: conn): …`, `iso.done()` relance la première erreur si tous ont échoué) — les 7 boucles et
`_per_nick_main` passent par lui ; sorties comparées à 1.0.167 sur 96 cas, identiques.
Mesuré avant : une passphrase fausse pour un nick -> Search/TreeHist/… `-n la,lb` code 2 sans aucune sortie.
`Bkp` multi-nicks : boucle de `main` autour de `backup()` (inchangé, finit toujours par `sys.exit`), pire code.
Tous en échec : la première erreur relancée (comme avant). RepoHistory/ArchiveHistory en texte n'ouvrent aucune base :
câblés sur `_per_nick_main` par cohérence, sans effet. borgHelperWWW 1.28.6 : `_is_db_key_error` regarde les marqueurs
quel que soit le code (une réponse partielle en code 0 n'entre jamais dans `_RESPONSE_CACHE` ni dans les fragments du
cache de périmètre, AD-13).
`dfRepo` : `df --output=avail -- <dépôt>` sans shell, code de `df`, `None` si illisible ou distant (jamais de `df`)
(avant : code de `| tail -1`, `int('')` sur dépôt absent) ; `repoLocalAbsent` (`os.stat` : introuvable seulement,
jamais un refus de droits) -> `reste` « ⚠ dépôt absent », nick en alerte, code 2, dans les deux jumelles de Report
(direct : `borg info` échoue, branche d'erreur, même mention).

**Lecteur et base occupée (1.0.166, story 29).** Un lecteur (`create=False`) écrit encore pour entretenir une base
existante : paliers de migration, réparation de la vue, tampons `schema_version`/`borghelper_version` de
`_check_set_meta` — ce dernier à chaque nouvelle version de borgHelper. Avant 1.0.166, si un autre processus tenait le
verrou d'écriture (migration en cours, Index), il attendait 60 s puis `_db_schema_fail` -> `sys.exit(1)` : mesuré,
`Report -o -n la,lb` sortait en code 1 sans aucune sortie (tous les hôtes absents de borgHelperWWW), `Status` 2 × 60 s.
Désormais la connexion d'entretien d'un lecteur attend au plus `_READER_WRITE_WAIT` (2 s) ; verrou toujours tenu ->
`_reader_busy_skip` : transaction en cours annulée, entretien abandonné — les paliers déjà validés restent (chacun
atomique ; les `ALTER … ADD COLUMN` sont validés aussitôt) et les tampons viennent en dernier : jamais de
`schema_version` avancé sur une migration sautée. Base lue telle quelle (WAL : les lectures n'attendent jamais), en
silence : mesuré au palier 10 (un palier de retard), lue sans erreur ; une base plus ancienne peut faire échouer les
requêtes de ce nick (ligne en erreur du Report). Seul contrôle gardé : schéma plus récent que
le code -> `SchemaVersionError`. La base est notée dans `_reader_skipped` pour `_READER_SKIP_TTL` (60 s) : pas de
nouvelle attente à chaque ouverture du même processus (borgHelperWWW, qui vit longtemps, réessaie ensuite). Base libre :
le lecteur migre et tamponne comme avant ; écrivains (`create=True`) inchangés (60 s). 1.0.201 (story 79, D206) : même
règle pour `history.db` pendant la migration d'une base d'avant 1.0.139 (voir « Migration automatique »). `report_offline`/`report`
isolent en plus tout `SystemExit` d'un nick (base illisible : ligne `*** nick ⚠ <message réel>`, code 2 — 1.0.168 :
`_stop_text`, dernière ligne `[ERREUR]` affichée depuis l'appel et son détail indenté, comme les lecteurs ;
Report direct : verrou `report-running` du nick retiré aussitôt), sauf Ctrl-C (`boex` -> `sys.exit(130)`) qui arrête
toujours la commande. `history_path` ne marque jamais `_hist_migrated` une base dont l'entretien a été sauté (nouvel
essai). Non couvert : `_migrate_to_history` (bases d'avant 1.0.139) ouvre encore `history.db` avec 60 s.

`cache_prune_dryrun`, `cacheJsonBoexWithLM` et `diffbkp` ne sont pas de purs lecteurs : sur un cache miss confirmé (les
deux premières) ou une paire non indexée (`diffbkp`), elles exécutent `borg` puis écrivent le résultat. Le
`create=False` du début ne couvre que le *lookup* (éviter de créer la base pour répondre « pas en cache »/« pas
indexé ») ; juste avant l'écriture qui suit un miss confirmé, chacune rappelle `ensure_cache_db(db_path)`/
`ensure_diff_db(db_path)` (`create=True`, défaut) pour garantir le schéma. Un oubli ici fait échouer l'`INSERT` avec
`no such table` sur un cache/index jamais créé (régression rencontrée et corrigée pendant cette story, reproduite par
`Report`/`Stats` sur `demo.borghelperrc` avec un cache vide). Le lookup lui-même appelle aussi
`BorgHelperDB.purge_stale_cache(...)` (`role='write'`) avant ce miss confirmé : `_open_db` touche le fichier sur disque
dès l'ouverture, même pour une purge qui ne trouvera rien à supprimer — `cache_prune_dryrun`/`cacheJsonBoexWithLM` ne
l'appellent donc que si `_db_has_schema(db_path)` est déjà vrai (rien à purger, et rien à toucher, pour un cache
jamais écrit).

**`_db_has_schema(db_path)`** — pourquoi ce n'est pas `os.path.exists`. `_open_db` crée toujours le fichier en `0600`
(`os.open(..., O_CREAT)`) dès qu'il est appelé, y compris en simple lecture (`role='read'`) — un comportement
préexistant, hors périmètre de cette story (corrigé en 1.0.171 : un lecteur ne crée plus rien ; les fichiers déjà laissés
restent). Un nick jamais indexé peut donc déjà avoir un fichier `.db` de 0 octet
après une première commande de lecture (ex. `TreeHist`), laissé par cette ouverture. `os.path.exists` seul aurait fait
prendre ce fichier vide pour une base réelle dès la commande de lecture suivante, et `ensure_*_db(create=False)`
aurait alors silencieusement recréé tout le schéma — exactement le bug que cette story corrige. `_db_has_schema` teste
`SELECT 1 FROM sqlite_master LIMIT 1` (au moins une table) plutôt que la seule présence du fichier, sur une connexion
`timeout=60` (comme `_open_db` ailleurs dans ce fichier — sans ce délai, un `database is locked` transitoire pendant
une écriture concurrente serait mal interprété comme « pas de schéma »). Par conséquent `list_backups`, `list_files`
et `prep_report_from_db` (qui interrogeaient directement `archive_stats`/`archive_snapshot_v` après un
`ensure_diff_db` auparavant inconditionnel) traitent désormais explicitement `sqlite3.OperationalError: no such
table` comme un index vide plutôt que de laisser l'erreur remonter — **narrowé** à ce message précis (pas un
`except sqlite3.Error` générique) : toute autre erreur SQLite (corruption, disque plein, permissions) continue de
remonter à l'appelant au lieu d'être confondue avec « jamais indexé ». `list_backups`/`prep_report_from_db` ferment
systématiquement leur connexion sur ce chemin (`finally`), y compris quand l'exception est re-levée.

---

## Chiffrement des caches et durcissement Sentry (1.0.103 / WWW 1.15.2, chiffrement story 4)

Dernière brique de chiffrement au repos avant Story 5 (`DbEncrypt`/`DbDecrypt`/`DbRekey`) : les deux caches encore en
clair (`cachejsonboexlm` côté `borgHelper`, `scopecache.db` côté `borgHelperWWW`) et `_RESPONSE_CACHE` (mémoire,
`borgHelperWWW`). **Aucune base réelle n'est chiffrée dans cette version.**

### `cachejsonboexlm.details` (`borgHelper`, AD-9)

`cache_prune_dryrun` et `cacheJsonBoexWithLM` ouvrent déjà la base avec `nick=nick` (donc `conn.codec` est déjà
correct, aucun changement de signature d'ouverture) : le payload JSON (`details`) est chiffré/déchiffré via
`conn.codec.blob.encrypt`/`decrypt` quand `conn.codec is not None`, no-op en `plain`. Seule cette colonne change :
`nom`/`lastmodified` restent en clair (déjà indispensables tels quels pour la contrainte `UNIQUE(nom,lastmodified)`
et le `WHERE` de lookup). Une ligne illisible (`DbCodecError`, ex. MAC de blob invalide après altération ou mauvaise
clé) est capturée au site de lecture et traitée comme un cache miss (`row=None`) — jamais une exception propagée ;
borg est simplement rappelé, comme pour tout autre miss. `CodecSelfTest` exerce ce chemin de bout en bout via
`cacheJsonBoexWithLM` (stub de `boex`/`_boex_last_modified`) : premier appel = miss (borg appelé), second appel
identique = hit chiffré (aucun second appel borg), altération du blob stocké = miss + rappel borg, jamais d'exception.

### `scopecache.db` : chiffrement par ligne avec la DEK du nick propriétaire (`borgHelperWWW`, AD-9)

`scopecache.db` reste elle-même **non chiffrée au niveau fichier** (AD-9/Design Notes du spec 4 : c'est le
chiffrement par ligne, pas le fichier, qui protège le contenu multi-nick — le schéma et l'ouverture `nick=None`
existants ne changent pas). Seule la colonne `result_json` change.

**`_nick_owner_codec(nick)`** (nouveau) : résout le `DbCodec` à utiliser pour chiffrer/déchiffrer la ligne d'**un**
nick réel (jamais une clé combinée multi-nick, cohérent avec `_scope_cache_key`) :

1. Si `<cache_dir>/<prefix>-<nick>-diff.db` n'existe pas (nick jamais indexé) → `None` (pas d'ouverture, AD-12).
2. Sinon, passphrase résolue via `_bh_paths.borg.cfgread(nick)['BORG_PASSPHRASE']` — la même source que toute
   commande `borgHelper` de ce nick (rc serveur), jamais une passphrase de requête HTTP : aucune des routes qui
   utilisent le cache par périmètre (`lstbkpfls`, `diffbkp`, `search`, `filehist`, `treehist`, `treefind`, `duidx`,
   `idxtop`, `difftop`) n'accepte de header `X-Borg-Passphrase`.
3. `_open_db(diff_db, nick=nick, role='read', passphrase=pw)` (point d'ouverture unique, AD-1) : `conn.codec` est
   directement le `DbCodec` cherché (`None` si le `diff.db` est `plain`, un `DbCodec` réel si `siv1` et passphrase
   correcte). Toute exception (`DbKeyError`, `DbTamperError`, `DbCodecError`, `sqlite3.Error`) est capturée et donne
   le sentinel `_CACHE_LOCKED` — nick chiffré mais passphrase absente/incorrecte **pour ce nick**.

Résultat mémoïsé dans `_NICK_CODEC_MEMO` par `(nick, sha256(passphrase ou ''))`, borné à `_NICK_CODEC_MEMO_MAX=256`
entrées (vidage intégral à saturation, même politique que `DbCodec._memo`) — en mémoire du processus WWW uniquement,
jamais persisté sur disque. La dérivation ne se fait qu'à la demande (première ligne à chiffrer/lire pour ce nick),
jamais par avance : une route qui n'écrit jamais dans le cache de ce nick ne paie jamais le coût KDF.

`_scope_cache_get`/`_scope_cache_put` : `codec is _CACHE_LOCKED` dégrade en no-op silencieux (get → `None`, comme
un miss ; put → aucune écriture) — jamais une lecture erronée, jamais une erreur visible pour l'appelant. `codec is
None` : comportement actuel, `result_json` en clair. `codec` réel : `result_json` chiffré/déchiffré via
`codec.blob.encrypt`/`decrypt` ; une ligne illisible (`DbCodecError`) est un cache miss, jamais une exception.

### `_RESPONSE_CACHE` aligné sur AD-13 (`borgHelperWWW`)

1.28.8 (story 36, A62, décisions de l'utilisateur) : `run_borghelper` ne met en cache que les codes 0 et 1 (et pas
`_is_db_key_error`) — 1 = alerte ou erreur tirée des bases, couverte par l'empreinte (Report -o « diff.db absent »,
MAX_AGE_BKP) ; code >= 2 (« ⚠ dépôt absent », borg, ssh, dépôt externe) recalculé à chaque appel. Une seule écriture de
`_RESPONSE_CACHE` (garde de source push). Limite connue : une réponse en code 0 mise en cache ne voit pas un état
extérieur qui change sans toucher les bases (disque démonté, MAX_AGE_BKP dépassé sans écriture) — levée en 1.29.0 :

1.29.0 (story 37, A66/A67, décisions de l'utilisateur) : `_response_fingerprint(cmd, nick)` — même fonction à la lecture
et à l'écriture — = `_cache_fingerprint` (mtimes des bases) + `_external_fingerprint(cmd, nick)` : pour les commandes de
`_CACHE_TTL={'report':300,'diffbkp':300}` (en cache ET lisant un état extérieur : Report -o `repoLocalAbsent`/heure/`dfRepo`,
DiffBkp `repoLocalAbsent`/`borg list`), `|repos:<nick>:ok|absent|?` par nick de `_nick_list`. `_repo_presence` : sonde dans
un thread, attente 1 s, montage figé -> `ok`, une seule sonde en attente par nick (`_PRESENCE_PROBES`). Entrée =
`(empreinte, réponse, time.monotonic())`, rangée seulement si l'empreinte est la même avant et après l'exécution (lecteurs :
mtimes stables, mesuré). Cache par périmètre : `_capture_fingerprints(nick, 'diffbkp')` (présence) et `written_at` comparé à
`_CACHE_TTL` dans `_scope_cache_get`. `_never_cache(result)` = `_is_db_key_error`, `[ERREUR]` sur stderr ou « SQLite error »
(stdout/stderr), et (1.31.14, revue story 76) `_ORPHAN_TXT` « borg create encore actif » importé de borgHelper (toute
réponse qui le contient, Status compris : un create orphelin avant le verrou n'est pas dans le `lock.roster`, sa mort sans
verrou ne change pas l'empreinte ; effet réel dans `run_borghelper`, codes 0/1 — les caches par périmètre ne gardent que le
code 0 de commandes qui ne l'impriment pas), et (1.31.16, story 79) `_MIGR_PENDING_TXT` « mesures d'avant 1.0.139 pas
encore migrées » importé de borgHelper 1.0.201 (réponse d'un lecteur rendue sans les mesures d'une `diff.db` d'avant
1.0.139 qu'il n'a pas pu migrer, base occupée : rien écrit, l'empreinte ne bouge pas — en cache, resservie sans nouvel essai)
— seul prédicat des trois écritures (`run_borghelper`, `_scoped_cached_mono`, `_scoped_cached_multi`) ;
1.31.3 (story 56, A113) : pour `report`, `_external_fingerprint` ajoute `|bkp:` + `_bkp_markers_state()` (TOUS les marqueurs
`<prefix>-*-bkp.lock.*` de `CACHE_DIR` triés — 1.31.12 (story 74) : traces `<marqueur>.sans-suivi` comprises (`_MARKER_RE`),
sinon « en attente de l'Index » restait en cache jusqu'à 5 min après leur apparition —, « nom:`_lock_holder` » — lecture
seule, jamais retirés ici ; décision de l'utilisateur : un voisin du même dépôt compte ; run_id de 32 hex seulement, jamais
les `.<pid>.tmp` de `_set_pid_lock` ; porteur vivant mais zombie -> `zombie`, `_pid_alive` lit `/proc/<pid>/stat` : un
borgHelper lancé par POST /bkp puis tué reste zombie, enfant du worker, jusqu'au Popen suivant ; 1.31.5 / borgHelper
1.0.188 : `_lock_holder` rend déjà `dead` pour un zombie, le libellé est donc `dead` — branche `zombie` gardée pour `/proc` lu
entre-temps ; `_pid_alive` lit l'état par le lecteur de borgHelper — `_pid_state`, depuis 1.31.13 `_pid_alive_start` ->
`_pid_stat` ; PID d'un porteur repris (part « porteur » de D173, story 75) : déjà réglé, `_lock_holder` applique la règle du
PID repris — processus démarré plus de 60 s après la dernière écriture du marqueur -> `dead` (1.0.148) —, la même que Report
(`bkp_markers`) : cache et CLI disent la même chose ; reste vu vivant par les deux un PID repris dans les 60 s qui suivent la
dernière écriture du marqueur) et `|roster:<nick>:<détenteur>,…`, détenteur = `<pid>:1:<début>` (vivant ; début = champ 22 de
`/proc/<pid>/stat`, 1.31.13) ou `<pid>:0` (mort, zombie ou `/proc` illisible) (`_repo_roster_state` : `repo_lock_holders` de
borgHelper ; `_pid_alive_start` lit état et début dans UNE lecture de `/proc/<pid>/stat`, `_pid_stat` de borgHelper 1.0.197,
seul parseur de `_pid_state`, `_proc_start` et `_proc_live` ; 1.31.13, story 75, D173 : un détenteur tué dont le PID est
réattribué entre deux appels change l'empreinte — avant, `<pid>:1` seul, la réponse « borg create encore actif » était
resservie jusqu'à 5 min) ; sondes par `_bounded_probe(sorte, nick, fn, repli)` (revue : inscrite sous `_PROBE_LOCK` avant son
départ, une seule en vol par (sorte, nick), une requête concurrente attend la même ; au-delà de 1 s marquée figée, les
suivantes rendent le repli aussitôt) — repli de la présence `ok`, du roster le dernier état lu `_ROSTER_LAST` (empreinte
stable : réponse en cache gardée ; un résultat tardif devient le dernier état) ;
`[ERREUR]` = arrêt d'un nick (`_nick_stop_msg`, `_db_schema_fail`) : sur-approximation voulue, comme AD-13 ; « Index vide »
(1.0.179) : `[WARN]`, réponse cacheable, renouvelée par l'empreinte quand un Index crée la base (mesuré : « absent » -> mtime ;
1.31.1 : `-wal` compris dans l'empreinte, un Index écrit d'abord dans le journal). Reste muet (code 0, aucun marqueur) : les mesures de Report -o sur erreur SQLite (`get_cache_rows`/CacheInfo : marqué,
code 1 depuis 1.0.178).

`POST /restore` (A68) : `_restore_where(where)` en tête de la route (après `require_api_key`, avant le périmètre et tout
sous-processus) — `RESTORE_ROOT` (realpath au démarrage) absent ou pas un dossier -> 403 ; `realpath(join(racine, where))`
hors racine (`commonpath`) -> 403 ; vide/NUL -> 400 ; dossier existant non vide -> 409 (aucun lien préexistant sous la
destination) ; rend le chemin résolu passé à `-w`/`-W`. `RESTORE_ROOT == '/'` -> `sys.exit` au chargement du module.
1.34.2 (story 114) : argv inchangé — Restore en mode sûr (défaut de borgHelper 1.0.214), jamais d'option longue de Restore.
`_restore_with_cli(resp, …)` relit le JSON de la réponse (après `_oos_swap`) et ajoute `cli` = `_restore_cli_commands(nick, bid,
ftor, dest, flat, stdout+stderr)` : `_restore_cli_line` de borgHelper (exécutable `realpath(BORGHELPER_BIN)`, rc : `CFGFILE` sous
`if not DIR_MODE`, sinon `_rc_entry_of(nick)` — rc du préfixe, nick nu ; garde AST `_dm_source_guard` : liste blanche et
lecture sous `if not DIR_MODE` vérifiées), archive : `bid`, sinon relue de « Archive sélectionnée (depuis l'index|(dernière)) :
X » ; `ftor` = chemin DEMANDÉ (jamais le leurre). La ligne de stderr qui commence par `_RESTORE_FIDELE_CMD` (commande `--fidele`
de l'avis, citée par Restore avec le leurre hors périmètre) est remplacée par `cli['fidele']` : réponse identique à celle d'un
chemin réellement absent (contrôle 1.27.5), même pour un chemin que shlex cite. Statut HTTP inchangé (`_http_status`).

La clé de `_RESPONSE_CACHE` inclut désormais un condensé de la passphrase de la requête quand `cacheable=True` et
qu'une passphrase est fournie (`x_borg_passphrase`, ex. route `report -o`) : `_passphrase_digest(passphrase)` =
HMAC-SHA256(`_RESPONSE_CACHE_SALT`, passphrase), où `_RESPONSE_CACHE_SALT` est un `secrets.token_bytes(32)` tiré une
fois par démarrage de processus, jamais persisté — deux passphrases différentes pour le même `(cmd,nick,args)`
produisent deux entrées de cache distinctes, jamais l'une servie à la place de l'autre. **Sans passphrase** (route
non protégée, cas majoritaire), la clé reste `(cmd,nick,args)` telle quelle : comportement inchangé, y compris pour
une base `plain`.

`_is_db_key_error(result)` : `exitcode!=0` et l'un des marqueurs `DbKeyError`/`DbModeError`/`DbTamperError`/
`DbCodecError` présent dans `stdout`+`stderr`. Ces exceptions n'héritent pas de `sqlite3.Error` (AD-5) et ne sont pas
toutes encore converties en JSON structuré côté `borgHelper` à ce jour (par exemple une passphrase absente sur une
base `siv1` remonte aujourd'hui en traceback Python non attrapée depuis `_open_db`, jamais en `{"error": ...}`) — la
détection par sous-chaîne couvre donc aussi bien un futur message structuré qu'un traceback brut, tant que le nom de
la classe apparaît en sortie. `run_borghelper` n'écrit jamais dans `_RESPONSE_CACHE` un résultat qui matche : rejoué
en erreur à chaque appel, jamais servi comme un succès obsolète après correction de la passphrase, ni comme une
erreur périmée après un changement côté serveur.

**Regroupement des requêtes identiques et `-wal` vide (1.36.3, story 127).** `run_borghelper` (route `cacheable`) : après le cache manqué,
`_flight_join(key, fp)` inscrit sous `_FLIGHTS_LOCK` un `_Flight` (`ev` = `threading.Event`, `res`, `owner` = fil) dans `_FLIGHTS[(key, fp)]` — clé
du cache ET empreinte relevée à l'arrivée. Le premier fil (chef de file) relit le cache une fois (une réponse rangée entre sa lecture et son
inscription est resservie), exécute `_exec_borghelper`, et ne pose `flight.res` (le dict `_mdump` rangé) que sous la condition même qui range
dans `_RESPONSE_CACHE` (code 0 ou 1, pas `_never_cache`) — mais, revue 1 (C-2), même si l'empreinte a changé pendant le calcul (la réponse reflète
un état au moins aussi récent que l'arrivée de chaque suivante ; elle n'est alors pas rangée : `_response_fingerprint` identique avant et après reste
la condition du rangement) : l'unique écriture de `_RESPONSE_CACHE` reste celle de `run_borghelper`. Les fils suivants de même `(key, fp)`
appellent `_flight_wait(f, cmd)` : `ev.wait(bound)` avec `bound = (TIMEOUT + _FLIGHT_WAIT_MARGIN) x (nombre d'entrées de _rc_state() en mode dossier, 1 sinon)`,
illimité si `TIMEOUT` est `None` (marge 60 s : arrêt du groupe de `_run_group` — SIGTERM, SIGKILL 10 s après, tubes 10 s de plus, 30 s au plus —
et travail du chef autour : argv, `_MEI*`, sondes de l'empreinte d'après exécution) ; expirée :
`HTTPException(504, "Commande <cmd> : timeout après <TIMEOUT>s")`, le detail du chef, jamais de relance (C-3). Délai du CHEF (R2-1) : le
`except HTTPException` autour de `_exec_borghelper` pose `flight.exc` quand `status_code == 504` (délai de `_exec_borghelper` ou du 1er rc de
`_exec_dir`), `_flight_wait` le relève pour les suivantes (même statut et detail), jamais rangé ; le code 124 du mode dossier (délai au k-ième rc, k > 1)
n'est pas une réponse saine : les suivantes relancent. `res` absent (échec, code >= 2, autre exception du chef) : `flight=None`, le fil recalcule son empreinte et calcule lui-même, sans nouveau regroupement (pas de chaîne d'attentes derrière
un échec). `_flight_end` est appelée dès la réponse connue, avant la sérialisation JSON du chef (C-7), et par le `finally` (filet : exceptions) : il
retire le vol (s'il est encore le sien) PUIS lève `ev`, `res` étant posé avant — aucune sortie du chef de file ne laisse un vol inscrit. Ré-entrée : un fil qui
rappelle sa propre `(key, fp)` (`owner`) reçoit `(None, True)` et calcule sans s'inscrire (jamais d'attente sur soi). Une empreinte différente
à l'arrivée = autre clé de vol = autre calcul. Les caches par périmètre (`_run_scoped*`) ne sont pas concernés (déjà hors `_RESPONSE_CACHE`).
Seulement threads (`threading`, `time`) : aucune API fastapi/starlette ajoutée, la couche de compat de `dist/` n'est pas touchée (la version
autonome n'a qu'un processus, pool de 40 fils pour les routes synchrones : un seul regroupement ; `--workers N` de l'original : un par worker).
`_cache_fingerprint` : fichier principal `(st_mtime_ns, st_size)` (C-8 ; avant : `getmtime` flottant) ; `-wal` de taille 0 -> `-wal:absent` (un lecteur `mode=ro`, un processus tué ou un outil externe en laissent un que la
requête suivante supprime en fermant la base — l'empreinte changeait deux fois sans écriture de donnée) ; non vide -> `(mtime_ns, taille)` comme avant.
Contrôles push selftest : `_fingerprint_empty_wal_127`, `_flight_same_127`, `_flight_failure_127`, `_flight_keys_127` (banc `_flight127` : compteur de
lancements, premier lancement retenu par un `Event` jusqu'à ce que les suivants soient dans `_flight_wait`, jamais un délai en dur ; TIMEOUT du banc 30 s
et durée bornée à 5 s dans chaque cas : un réveil jamais donné fait attendre TIMEOUT et échoue ; les sous-contrôles en échec s'impriment en dict, dont
la clé est la `vise` des mutants).

### Sentry durci (`borgHelper`, AD-15)

`sentry_sdk.init` reçoit `include_local_variables=False` (repli sur `with_locals=False` pour `sentry-sdk` < 1.26 où
l'option portait l'ancien nom — capturé via `except TypeError as e: if 'include_local_variables' not in str(e): raise`,
donc **seule** cette `TypeError` précise déclenche le repli, toute autre remonte) et `before_send=_sentry_before_send`,
qui redacte (remplace par `'[redacted]'`) toute valeur de `event['extra']`, `event['contexts']` et des `vars` de
chaque frame de chaque exception capturée, dès que la clé associée évoque un chemin ou un secret (sous-chaîne
insensible à la casse dans `_SENTRY_SENSITIVE_KEYS` : `passphrase`, `pw`, `dek`, `secret`, `k_path`, `k_enc`,
`k_blob`, `k_hdr`, `wrapped_dek`, `kek`, `derived`, `chemin`, `path`), avec une profondeur de récursion bornée à 6
(au-delà : `'[truncated]'`, jamais la structure brute non scrubbée). `auto_enabling_integrations=False` reste seul
(régression du CHANGELOG 1.0.98 : `default_integrations=False` désactiverait aussi l'excepthook, coupant toute
capture d'exception — `borgHelper` n'appelle jamais `capture_exception()` explicitement).

**Texte libre (1.0.130).** `_sentry_scrub` ne traite que `extra`/`contexts`/les `vars` de frame ; le texte libre —
message d'exception (`exception.values[*].value`, construit par `sentry_sdk` depuis `str(exception)`, ex.
`FileNotFoundError: /home/nick/repo/cache.db`), `message`, `logentry.message|formatted` (`params` remplacés en bloc),
messages des fils d'Ariane (`data` via `_sentry_scrub`) — passe par `_sentry_scrub_text` : toute suite ressemblant à
un chemin (au moins un `/` : absolu, relatif, `~/`, `./`, URL entière comme `ssh://h/dépôt`) → `<chemin>`, valeurs de
`BORG_PASSPHRASE`/`BORGHELPERC_RUNTIME_PASSPHRASE` du processus → `[redacted]`. Heuristique volontairement large :
faux positifs acceptés (« 3/4 », dates « 2026/09/27 »), l'inverse — un chemin qui sort — ne l'est pas. Piège évité :
le dernier segment optionnel est un groupe `(?:SEG)?`, jamais `SEG?` (qui rendrait le `+` de SEG paresseux et
couperait `x.conf` en `x`). Non couvert : les événements de **performance** (`traces_sample_rate=1.0` — une trace par
invocation), qui ne passent pas par `before_send` ; sans intégration automatique, ils ne portent que le nom de la
transaction. `CodecSelfTest` couvre les deux niveaux (clés sensibles, texte libre).

**Ligne de rc recopiée par configparser (1.0.212, story 96, revue 96).** Le texte d'une `ParsingError` recopie chaque ligne
fautive (`[line  3]: 'BORG_PASSPHRASE hunter2\n'`), celui d'une `MissingSectionHeaderError` (et de `MultilineContinuationError`,
3.13+) la première (`line: 1` puis la ligne), ceux des erreurs d'interpolation la valeur (`found: '%cd'`, `bad interpolation
variable reference '%(x'`, `interpolation key 'x' … Raw value: 'ab%(x)scd'`) : une passphrase écrite sans `=` ou avec `%` n'est
pas celle de l'environnement, le masque par valeur ne la voit pas. `_sentry_scrub_text` remplace d'abord tout ce qui suit ces
marqueurs **jusqu'à la fin de la ligne** (`_SENTRY_RC_LINE_RE`) par `'[redacted]'` : sentry_sdk sérialise (et tronque à 512/1024
caractères) AVANT `before_send`, un repr coupé n'a pas de guillemet fermant. `_sentry_argv_scrub` traite l'extra `sys.argv` de
l'intégration argv (CLI et borgHelperWWW, même `before_send`) : seuls les noms d'options restent — tout argument qui n'est pas une
option devient `'[redacted]'` (valeurs de `-P`, de Login `-p`, de `-K`, chemin de `-C`, nom de commande), `--opt=v` ->
`--opt=[redacted]`, groupe d'options courtes lu comme getopt (`-dPx` -> `-dP[redacted]`), l'argument qui suit une option à
valeur toujours masqué même s'il commence par `-` (options à valeur : `_CLI_SHORTOPTS`/`_CLI_LONGOPTS`, et
`_SENTRY_ARGV_VALOPTS` que borgHelperWWW remplit avec ses options argparse), programme -> son nom de fichier. Filet : la CLI ne laisse plus sortir ces exceptions (voir « Fichier de conf illisible »).

**Nick inconnu du rc (1.0.227, story 97, report 68 ; Q97-1/2/3).** `_cli_main` appelle `_unknown_nick_lines(cmd, options, nick, cfgfile)` une
fois, après `_rc_check` et le contrôle de `-j`, AVANT `BorgHelper()` (dossier de cache), la porte d'autorité et toute écriture : une ligne
`[ERREUR] <nick> : nick inconnu du rc (nicks : n1, n2)` par nick inconnu (ordre de la demande, sans doublon), `sys.exit(2)`. `nick` = valeur de
`-n` (liste `a,b` comprise : refus entier, aucun nick connu traité) ou, sans `-n`, le défaut de `_cli_options` (nom de la machine). Connu =
`BorgRunner.cfgreadnicks(named=True,as_list=True)` — LISTE des sections, jamais un join/split (un nom à virgule `[web,old]` est un nom) —
(ni `DEFAULT`, ni `_…` ; une section portant une clé `ALL` — écartée de `-n ALL` depuis 0.32 — reste un nick par son nom pour la CLI,
citée dans la liste ; `BorgHelper.storage` et `bkp_reconcile` la refusent encore en bibliothèque, comportement d'avant) ; `nick=='ALL'` :
jamais concerné, mais `ALL` ne se combine avec aucun autre élément (`-n n1,ALL`, `-n ALL,` : `_cli_required`, code 2) ; `BORGHELPERC_NO_NICK_LIST=1` : ligne sans liste ; noms affichés par `_nick_shown` (`repr` si vide,
blanc, espace de bord, virgule ou non imprimable) ; `-n ''` et éléments vides : refusés (sauf Storage, BkpReconcile, qui ignorent un élément vide à côté
d'un nom ; une valeur réduite à rien — `''`, `','`, `' '` — y est refusée aussi, revue 3 row 23) ; le `[WARN]` de droits du rc
(`_warn_rc_perms`, lu par `cfgreadnicks`) précède la ligne `[ERREUR]` ;
rc absent ou non régulier (`_rcm_stat` -> `None`, donc `cfgreadnicks` -> `None` : tube, `-C <(…)`) : rien (comme avant) ; `named` est gardé dans l'entrée du
mémo du rc (`_rc_named_of`, tuple, clé `named`, recalculé quand la clé `stat` change) ; rc sans nick : `(nicks : aucun)`. Exceptions, listées une fois :
`_NICK_UNKNOWN_OK` = Login (`-n` nomme le nick qu'il crée), CacheClean (`clear_cache_nick` : « nick absent de la conf », documenté — nettoyage du
cache d'un nick retiré du rc) ; `_NICK_NO_DEFAULT_HOST` = Stats, Storage (sans `-n` : tous les nicks, pas le nom de la machine) ;
`_NICK_LIST_STRIPPED` = Storage, BkpReconcile (nettoient déjà « a, b » et les éléments vides : même règle, les autres commandes lisent
la liste telle quelle ; les éléments vides et `-n ''` y sont donc refusés — avant, `Status` ignorait les éléments vides et `-n ''` valait « tous les
nicks » pour Status, CacheInfo, DbStatus, DbEncrypt, DbDecrypt, DbRekey : choix de l'utilisateur, refus). BorgCleanup n'a pas `-n`. Les 32 autres commandes de `_CLI_OPTAB` sont concernées (inventaire :
`_hl_unknown_nick` le compare à `_CLI_OPTAB`). Ce qui reste en bibliothèque, inchangé : `cfgreaded` (« Ce serveur est inconnu », code 3),
`BorgHelper.storage` et `bkp_reconcile` (nick inconnu dit par nick, code 1) — appelés par la bibliothèque, les contrôles de la
suite et borgHelperWWW (nicks tirés du rc ; la route `/storage` rend une erreur `*` si borgHelper sort en 2 sans JSON).
**borgHelperWWW (revue 97, row 1, décision de l'utilisateur)** : `_nick_name_invalid` (vide, espace de bord, `DEFAULT`, `_…`) ; `_cfgread` et
`_rc_entry_of` rendent « inconnu » pour ces noms ; `_nick_list` d'une requête rend les éléments TELS QUELS (avant : `strip` et éléments vides
retirés pour le contrôle des groupes, la CLI recevant le brut) ; `_build_borghelper_argv_env` refuse (`404 Nick inconnu`) avant tout
lancement (sync, détaché, watcher) ; `_build_borghelper_argv_env` pose `BORGHELPERC_NO_NICK_LIST=1` (revue 2 row 18, fail-closed comme
`BORGHELPERC_NO_CLEANUP_NOTICE`) : `_unknown_nick_lines` n'écrit alors jamais `(nicks : …)` ; `_mask_nick_list` (`_NICK_LIST_RE` : lignes
`[ERREUR] … nick inconnu du rc` seulement) n'est que la seconde barrière, sur le stderr relayé (`_exec_borghelper`, `_rc_scrub`), jamais le stdout
(données) ; le journal du serveur (watcher) ne reçoit pas la liste non plus. `_borg_cfg` (téléchargements) et `_check_external_ops` refusent un nom
mal formé (404, jamais `continue` : sinon `nick=DEFAULT` contournait `EXTERNAL_OPS` posé dans [DEFAULT]) ; `_servable_nicks` écarte des listes explicites
(`_nick_list('ALL')`, `_rc_bare_nicks`, donc `/storage` et ALL en mode dossier) les noms de section inadressables (espaces de bord, virgule, vides),
avec un `[WARN]` une fois par nom — jamais nettoyés ; `[ALL]` aussi (`_unservable`, revue 3 row 24). Ces sections restent montrées en carte « nom de section
inutilisable » par `/frontpage` (`_rc_unservable`, ajoutée par `_storage_nicks` pour cette route seulement ; `_facet_bad` : espace de bord en plus ; décision de
l'utilisateur, revue 3 row 25). **Revue 3 (row 20, sécurité)** : en mode `-C`, `nick=ALL` (ou `ALL` par défaut) passe `-n ALL` à la CLI, qui le développe
par `cfgreadnicks()` (chaîne coupée aux virgules, éléments tels quels) — `_cli_nicks` rend exactement ces noms ; `_check_group_access` les lit par
`_cfgread_rc` (lecture brute, sans `_nick_name_invalid` : nom tiré du rc, pas de la requête), comme les sections de `/stats` sans nick (`_stats_sections` ;
avant : `_cfgread(' web ')` -> None -> 403 pour tous) ; les périmètres (`_resolve_scopes_for_request`, `_single_nick_scope`, `_resolve_single_scope`,
Search/FileHist/TreeHist/TreeFind) sont calculés sur `_cli_nicks` (mode dossier : `_nick_list`, liste explicite servie). `_response_fingerprint`
ajoute `|hors-rc` quand un nick nommé n'est pas une section du rc (`_nicks_in_rc`, row 21) : une réponse rangée pendant que le nick était dans le rc
n'est plus servie après son retrait (empreinte différente : la CLI est relancée et refuse, 400) ; une réponse 0/1 d'un nick hors rc reste rangeable
sous cette empreinte distincte (nicks fictifs des contrôles story 127). Revue 4 (row 35) : `_cache_db_paths` (mode -C, sans rognage : liste de la
requête telle quelle, ALL = `_cli_nicks`), `_capture_fingerprints`, `_external_fingerprint`, `/cacheinfo` et la purge de `/cacheclean` suivent
`_cli_nicks` ; (row 38) un refus de `_check_group_access` sur un nom tiré du rc (ALL, vide, sections de `/stats`) dit « Groupe insuffisant pour au
moins une section du rc », sans nom ; (row 36) `[a,b]` : la CLI découpe ALL en `a`, `b` (sans section, niveau 0) -> 403 pour tous, jamais sautés ;
(row 37) le contrôle lit le rc mémoïsé de WWW, l'enfant le relit : une section ajoutée entre les deux (≤ 5 s) échappe au contrôle.
`_build_borghelper_argv_env` refuse `nick=''` (row 22 ; avec groupes, contrôlé d'abord comme ALL) ;
`_facet_err_lines` reconnaît « `[ERREUR] nzz : …` » (row 26) ; `/bkp/probe` applique `_nick_name_invalid` (row 27). Contrôles : `nick mal formé (revue 97)`,
`nick DEFAULT ou _… sur /download/…`, `sections de rc inadressables …`, `correctif de sécurité (mode -C, revue 97) : nick=ALL contrôlé …`, `cache de réponses
(revue 97) …` du push selftest. Avant, cinq
comportements selon la commande (liste : README « Nick inconnu du rc ») et `Index -n nzz` écrivait `<cache>/<rc>-nzz-index-last.json`.
Conséquence mesurée : les bases d'un nick retiré du rc (`LstBkp`, `LstBkpFls`, `TreeHist`, `Status`, `DbStatus`, `RepoHistory` rendaient 0
avec leurs données ; `IdxPurge` une trace Python) ne se lisent plus en CLI avant d'être remises dans le rc ou nettoyées par BorgCleanup.

**Fichier de conf illisible (1.0.212, story 96, reports 87a et 84 ; revue 96).** `_cli_main` pose `_CLI_RC` (rc tel
qu'affiché : `-C` donné, sinon `~/.borghelperrc`) puis appelle `_rc_check(rc)` une fois, après les contrôles d'arguments et avant
toute lecture du rc (le `cfgreadnicks` de `-j` sur `ALL`, `BorgHelper()`) ; CodecSelfTest et PerfBench, qui ne le lisent pas,
partent avant. `_rc_check` lit comme `BorgHelper.__init__` — `ConfigParser()` par défaut (clés sans casse ; `cfgread` garde la
casse), encodage de `configparser.read` (`io.text_encoding(None)`) — mais ouvre le fichier lui-même : `configparser.read` avale
l'`OSError` (rc 000 lu vide). Seuls `FileNotFoundError`/`NotADirectoryError` valent « absent » (comportement d'avant) ; toute autre
`OSError` (droits, dossier, parent non traversable) est dite. BOM UTF-8 en tête : `_RC_BOM_TXT`. Pas d'interpolation ici
(`STORAGE_ALERT=90%` est lu brut exprès) : une valeur à `%` lève `InterpolationError` à sa lecture, dans la commande. `_rc_err_text`
rend « ligne N : nature » (numéro de `lineno`, du premier élément de `ParsingError.errors`, ou pour `UnicodeDecodeError` de la
première ligne dont les octets ne se décodent pas) ou la nature seule (interpolation : `« % » à doubler (écrire %%)` ; `OSError` :
`_RC_OSERR` par `errno`, sinon `strerror`) — jamais le contenu d'une ligne, ni sa valeur, ni nom de section ; interpolation : la
clé seule, `« % » à doubler dans <CLÉ>` ou, pour `InterpolationDepthError` (auto-référence), `référence %(…)s circulaire dans
<CLÉ>`. `_rc_unreadable_exit(txt)` affiche `[ERREUR] <rc> illisible, ligne N : nature` et sort en 2 ; `_rc_sentry_once(txt)` envoie
au plus un message Sentry par exécution (`_RC_SENTRY_SENT`, empreinte `borghelper-rc-illisible`), seulement si `sentry_sdk` est
déjà chargé et qu'un client est actif (jamais d'import sans DSN), flush 1 s. `_cli_entry` (corps de `__main__`, appelable par
CodecSelfTest) prend une `configparser.Error` sortie d'une commande : erreur de fichier (syntaxe relue en cours) -> même ligne,
code 2 ; `InterpolationError` d'une commande d'un nick -> `_rc_nick_err(section, e)` ; `UnicodeDecodeError` -> le rc est relu par
`_rc_check`, ligne `[ERREUR]` seulement s'il est vraiment indécodable, sinon relancée. **Interpolation par nick (revue 96, 2 ;
décision de l'utilisateur du 2026-10-22)** : une valeur à `%` mal formée ne concerne qu'un nick — `_rc_nick_err(nick,e)` imprime
`[ERREUR] <nick> : rc illisible : <nature>`, envoie le message Sentry (une fois) et rend 2 ; les boucles gardent leur isolation
(stories 30, 39) : Bkp (`except configparser.InterpolationError` avant `except Exception`), Index (branche dédiée, pas de
`_sentry_capture`), `report`/`report_offline` jumelles (ligne du nick « ⚠ rc illisible : … », code 2 ; revue 3 : les lectures
d'avant le rapport — `cfgreaded`, verrous qui lisent BORG_REPO — sont dans l'isolation, `repoLocalAbsent` n'est jamais relu
pour une erreur d'interpolation), `_PerNick` (lecteurs : `InterpolationError` ajoutée à `_NICK_STOP`, `_nick_stop_msg` la dit et
la marque `_rc_said` — tous les nicks en échec : `done()` la relance, `_cli_entry` ne la redit pas et sort en 1, le code des
lecteurs), Status (`error` = `_etxt(e)`) ; revue 3 (row 31) : boucles de `_cli_main` de Prune, DbEncrypt/DbDecrypt/DbRekey,
DbStatus, IdxPurge et celles de `key()` et `cache_clean()` (rendent le pire code ; CacheClean sort en 2). Une autre
`configparser.Error` y est relancée (tout le fichier) — Status et `_storage_collect` compris (revue 3, row 33).
`_borg_child_env` relève l'`InterpolationError` d'une clé borg en `_RcValueError` (revue 3, row 29 : tout site `boex`,
BkpReconcile compris, jamais la valeur). `_etn(e)` (« rc illisible : nature » ou « Type: message ») remplace `type(e).__name__`
dans les messages qui pouvaient nommer `_RcValueError`. `_rc_sentry_once` ne fait rien sous borgHelperWWW (`_via_www()`) :
`_log_child_rc` de WWW écrit la ligne `[ERREUR]` de l'enfant une fois par texte dans son journal. `_resolve_passphrase` relève l'`InterpolationError` de `cfg.get` en
`_RcValueError` (même famille, message assaini, `from None`) : les sites qui affichent `str(e)` ne voient plus la valeur ; les
`[WARN]` génériques qui pourraient la porter (comptes par inode, BkpReconcile, Index, Bkp précédent, stockage…) passent par `_etxt`.
`read_index_last` masque à la lecture (`_rc_text_scrub`) le message d'un `index-last.json` écrit avant 1.0.212. Limites connues :
rc qui perd ses droits en cours de commande (configparser le lit vide), erreur de syntaxe rencontrée par `_resolve_passphrase`
(`rd(nick)` avalée : « passphrase absente »). La bibliothèque est inchangée (`BorgHelper()` lève l'erreur de configparser ; `storage()` garde `errors['*']`).
Contrôles « CLI rc illisible » (égalité exacte, sans `-C`, Sentry neutralisé localement) et « … DSN configuré -> un message Sentry
masqué » (faux transport).

**Mémo de l'analyse du rc (1.0.224, story 104b).** `BorgRunner.cfgread`/`cfgreadnicks` relisaient et analysaient TOUT le rc à chaque
appel ; `get_db_nick` (clé `DB_NAME`) les appelle pour chaque chemin de base : ~20 analyses par nick et par opération, chacune
proportionnelle au nombre de nicks (coût quadratique : 601 analyses par `/access` à 30 nicks). Maintenant **une analyse par état du
fichier, par processus et par durée de vie de l'entrée** (0 analyse à moins de 5 s de la dernière analyse du rc, sinon 1 par rc et par 5 s) (CLI, serveur borgHelperWWW qui importe borgHelper, bibliothèque), faite par
`_rc_memo` :
- **Clé de validation**, relue par UN `stat` à chaque accès (`_rcm_stat`, qui remplace `os.path.exists` + `os.path.isfile` ; jamais
  d'ouverture du rc pour valider) : chemin absolu -> (appareil, inode, `mtime_ns`, taille, `ctime_ns`, mode) (`_rcm_key`). Le `ctime_ns`
  et le mode s'ajoutent à (chemin, `mtime_ns`, taille, inode) : un `chmod`, un `chown`, un `os.utime` (qui remet la `mtime_ns`) ou un
  remplacement par un fichier de même inode changent le `ctime`, qu'aucun appelant ne peut remettre. Jamais la `mtime` en secondes.
- **Fenêtre « racy »** (comme l'index de git ; horloge murale `_rc_wall()` injectable, comme `_rc_mono()` : les contrôles la simulent, aucune attente murale) : l'horloge du système de fichiers est grossière (un tic de 1 à 10 ms, la seconde sur
  certains systèmes de fichiers) — deux écritures de même taille dans le même tic portent les mêmes dates. Un état dont le plus récent
  des `mtime_ns`/`ctime_ns` date de moins de `_RC_RACY_NS` (2,5 s) au moment du `stat` (instant pris AVANT le `stat`), ou postérieur à
  l'horloge, n'est **pas gardé** : relu et réanalysé à chaque appel, comme avant, jusqu'à ce que le fichier soit assez ancien (pendant ces
  2,5 s l'AC « une analyse par état » n'est pas tenue : choix accepté, constant en nombre de nicks).
- **Durée de vie d'une entrée : `_RC_MEMO_TTL` (5 s, horloge monotone)** ; au-delà, réanalyse, donc OUVERTURE du rc. Sur un rc en
  NFS/CIFS/sshfs, le `stat` peut venir du cache d'attributs du client (NFS : `acregmin` 3 s à `acregmax` 60 s) alors que l'ouverture
  force la revalidation close-to-open : sans cette borne, une modification faite depuis un autre hôte ne serait vue qu'au bout de
  l'`acregmax`, et un serveur de fichiers dont l'horloge retarde de plus que la fenêtre ferait garder un état « récent » comme ancien
  (deux écritures de même taille dans le même tic du serveur : clé identique). Limite documentée : **rc sur système de fichiers réseau =
  modification vue au plus `_RC_MEMO_TTL` plus le cache d'attributs plus tard** ; le coût quadratique reste supprimé (une analyse par rc
  et par 5 s).
- Jamais gardé non plus : un rc illisible (`configparser.read` avale l'`OSError` — droits, mais aussi `EMFILE`, `EIO` transitoire, refus
  d'un module de sécurité, sans que la clé change — et rend un analyseur vide : la garde « fichier lu » `done` l'écarte), un rc dont le
  `stat` d'après la lecture diffère de celui d'avant, une exception (rc invalide : relevée à chaque appel, jamais mémorisée ni partagée).
  Un rc devenu absent (`stat` en échec) retire son entrée (`_rc_forget` : ses passphrases ne restent pas en mémoire) ; un rc que plus
  personne n'appelle (retiré de la liste du mode dossier, devenu indisponible) est purgé par la durée de vie : à chaque accès à un
  rc quelconque, au plus une fois par seconde, `_rc_memo_hit` retire (sous `_RC_MEMO_GUARD`, sans E/S, 32 entrées au plus) toute
  entrée plus vieille que `_RC_MEMO_TTL` — ses passphrases ne restent donc que 5 s de plus en mémoire, tant que le processus sert un rc.
- **Verrous.** `_RC_MEMO_GUARD` ne protège que le mémo et le dict des verrous — aucune E/S sous lui (comme `_DB_PATH_LOCKS_GUARD`) ; la
  lecture d'un rc se fait sous le verrou de SON chemin (`_rc_path_lock`, comme `_db_path_lock`) : un rc bloqué (NFS, FUSE figés) ne gèle
  ni les autres rc d'un borgHelperWWW en mode dossier ni les accès servis du mémo ; 8 fils sur un mémo vide d'un même rc font une
  analyse (la seconde vérification, sous le verrou du chemin, trouve l'entrée). Verrous en `RLock` (un gestionnaire de signal qui
  relirait le rc dans le fil qui en tient un ne s'y bloque pas ; limite : un gestionnaire ou un finaliseur qui tourne dans un fil tenant `_RC_MEMO_GUARD` et lit un rc dont le verrou de chemin est tenu par un autre fil, lequel attend `_RC_MEMO_GUARD`, s'interbloque — ordre inverse du code ; aucun cas aujourd'hui : le gestionnaire SIGTERM lève une exception, aucun `__del__` ne lit le rc), recréés dans un enfant de `fork` avec le mémo vidé
  (`os.register_at_fork`, `_rc_memo_after_fork`). Mémo LRU (un accès servi remet l'entrée en fin de file) borné à `_RC_MEMO_MAX` (32) rc.
- **Jamais de section partagée mutable, et TOUJOURS une copie.** L'analyse (`ConfigParser`, `optionxform=str`, comme avant) n'est jamais
  rendue : `_rc_section_copy` rend à chaque appel une COPIE de la section demandée et de `[DEFAULT]`, que l'analyse soit gardée ou non
  (`read_dict` dans un `ConfigParser` neuf dont l'interpolation `_RcFillInterp` ne contrôle pas les `%` pendant le remplissage — une
  valeur à `%` mal formé est valide dans le fichier, l'erreur n'est levée qu'à sa lecture, comme avant — puis comme `BasicInterpolation`),
  clés (casse), valeurs brutes, ordre des clés (section puis `[DEFAULT]`) et interpolation identiques à `config[nick]`. **`cfg.parser`
  ne porte donc que la section et `[DEFAULT]`, jamais les autres sections du rc**, quel que soit l'âge du fichier (avant le mémo : tout le
  rc ; aucun appelant interne ne s'en sert). La passphrase injectée (`-P`, variable, `passphrase=`, `X-Borg-Passphrase`) et toute écriture
  d'un appelant restent dans sa copie, jamais dans l'analyse ni chez un autre appelant. La copie lit `_sections` de l'analyse (clés
  propres de la section, dans leur ordre : l'API publique ne rend que la fusion avec `[DEFAULT]`) ; attribut absent (version future de
  Python : `_RC_MEMO_OK` faux) : aucune analyse gardée, la section de `config[nick]` rendue telle quelle. `cfgreadnicks` garde sa chaîne
  (immuable) dans l'entrée.
- **Lecteurs du rc** (inventaire par `configparser`/`.read(`) — par le mémo : `BorgRunner.cfgread`, `cfgreadnicks`, `cfgreaded`, donc
  `get_db_nick`, `_resolve_passphrase`/`_find_cfg_reader` (`_DB_CFG_READERS`), et dans borgHelperWWW `_cfgread`, `_rc_bare_nicks`,
  `_rc_groups`, `BorgRunner(cfgfile,passphrase).cfgread` des téléchargements. **Hors mémo, voulu** (fréquence) : `cfgwrite` (écrit : relit
  le fichier tel qu'il est avant de le remplacer ; le remplacement change l'inode ; Login) ; `BorgHelper.__init__` (`cache_dir` : analyseur
  par défaut, clés sans casse ; une fois par instance) ; `_rc_check` (diagnostic ; une fois par exécution de la CLI ; ouvre le fichier
  lui-même : BOM, numéro de ligne) ; `_storage_collect` (même contrôle ; une fois par Storage) ; `stats()` (liste les sections ; une fois
  par commande) ; borgHelperWWW : lectures du démarrage (`borghelperwww.conf`, section `[_borgHelperWWW]` du rc, recherche de clés
  `BORGHELPERWWW_*` du `[DEFAULT]` : une fois au démarrage), `_rc_www_section_warn` (démarrage, puis une fois par rc ajouté ou changé à
  chaud en mode dossier), `_default_section_groups` (`[DEFAULT]` brut : une fois par requête Login sur un nick qui n'existe pas encore),
  `_rc_sections` (une fois par requête `/stats` sans nick), `_rc_cache_dir` (une fois par lancement d'un enfant en mode dossier, et pour chaque rc listé à chaque reconstruction de la liste : changement de signature, toutes les 30 s tant que la liste est refusée), listes du
  mode dossier gardées par leur propre signature `_rc_stat` ; les `config` de dépôts borg (autres fichiers). Aucun de ces lecteurs n'est
  appelé par nick. `_warn_rc_perms` est inchangé : appelé à chaque `cfgread`/`cfgreadnicks` comme avant (une fois par processus, seulement
  si le rc est lisible par le groupe ou les autres).
- Mesure (`work/s104/b104/`, 30 nicks, `/access` en processus et `Report -n ALL -o -j`) : analyses 601 -> 0 par `/access` (processus
  chaud), 573 -> 3 par Report (les 3 : `_rc_check`, `BorgHelper.__init__`, la première analyse du mémo) ; CPU : `/access` 0,69 -> 0,24 s,
  Report 1,59 -> 1,26 s, empreinte de réponse de borgHelperWWW 155 -> 29 ms (« 0 analyse » : à moins de 5 s de la dernière analyse du rc ; au-delà 1 par rc et par 5 s). `_RC_STATS` compte les analyses (`parses`) et les accès
  servis (`hits`) ; contrôles « … (story 104b) » (dont le contrôle de bout en bout de la CLI : 3 analyses à 3 et à 30 nicks).

### Vérification manuelle (`borgHelperWWW`, pas de framework de test)

`demo.borghelperrc` ne suffit pas seul (dépôts locaux non chiffrés) ; protocole reproductible avec un `.borghelperrc`
de test et un `diff.db` chiffré construit à la main (résumé, voir aussi `CodecSelfTest` pour l'équivalent côté
`borgHelper`) :

```python
import os,sys
os.environ['BORGHELPERWWW_CFGFILE']='/chemin/vers/test.borghelperrc'  # [nick] BORG_PASSPHRASE=... + CACHE_DIR
sys.path.insert(0,'/chemin/vers/Borg')
import borgHelperWWW as www, borgHelper as bh

p=www._bh_paths.db.get_diff_db('nick')
www._bh_paths.db.ensure_diff_db(p)
hdr,dek=bh._enc_header_build('la-passphrase-du-rc','siv1','light')
c=bh._open_db(p,nick=None,role='admin'); bh._enc_header_write(c,hdr); c.close()

www._scope_cache_put('nick','treehist',{},'*','fp',{'exitcode':0,'stdout':'x','stderr':''})
assert www._scope_cache_get('nick','treehist',{},'*','fp')=={'exitcode':0,'stdout':'x','stderr':''}
# lecture brute de scopecache.db : result_json doit différer du JSON en clair (chiffré au repos)

assert www._passphrase_digest('a')!=www._passphrase_digest('b')
assert www._passphrase_digest(None) is None
assert www._passphrase_digest('') is None  # '' traitée comme absente, par choix délibéré (voir commentaire)

class _FakeResult:
    def __init__(self,exitcode,stdout,stderr): self.exitcode=exitcode; self.stdout=stdout; self.stderr=stderr
assert www._is_db_key_error(_FakeResult(0,'{}','')) is False                                    # succès -> jamais
assert www._is_db_key_error(_FakeResult(1,'','texte sans rapport')) is False                     # échec ordinaire -> pas exclu
assert www._is_db_key_error(_FakeResult(1,'','...DbKeyError: nick: base chiffrée...')) is True   # marqueur -> exclu
```

Pour le verrouillage (passphrase absente/incorrecte pour un nick chiffré) : relancer avec un `.borghelperrc` dont la
`BORG_PASSPHRASE` de ce nick est fausse (fichier distinct, le `db_prefix` de `borgHelperWWW` dérive du nom du fichier
de conf) et vérifier `www._nick_owner_codec('nick') is www._CACHE_LOCKED`, puis que `_scope_cache_put`/`_get`
deviennent des no-op silencieux (aucune ligne écrite, `_scope_cache_get` retourne toujours `None`).

---

## Migration en place : `DbEncrypt`/`DbDecrypt`/`DbRekey`/`DbStatus` (1.0.104, chiffrement story 5)

Dernière pièce du chiffrement des chemins : les Stories 1-4 posaient tout le mécanisme mais aucune base réelle ne
pouvait encore passer en chiffré. Cette story ajoute la migration elle-même, en place, sans copie de sauvegarde
complète (AD-7 — une copie coûterait le double d'espace disque pour une base qui peut atteindre plusieurs Go).

### `path_enc='migrating'` : état partagé par les deux sens, `migrating_dir` pour lever l'ambiguïté

L'en-tête ne porte qu'un seul champ de mode (`path_enc`), et `migrating` est utilisé aussi bien par `DbEncrypt`
(`plain -> migrating -> siv1`) que par `DbDecrypt` (`siv1 -> migrating -> plain`). Sans information supplémentaire,
reprendre une migration interrompue avec la mauvaise commande traiterait les lignes déjà migrées comme si elles ne
l'étaient pas encore (ou l'inverse) — perte ou incohérence silencieuse. Champ ajouté à l'en-tête (extra key JSON,
**hors du MAC** — `_wrap_mac` ne couvre que `path_enc`/`kdf`/`salt`/`nonce`/`ct`, donc `migrating_dir` n'a aucune
valeur de sécurité, seulement d'orchestration) : `migrating_dir` ∈ `{'encrypt','decrypt'}`, présent uniquement
pendant `path_enc='migrating'`, absent avant et après (jamais écrit dans un en-tête `siv1` final, jamais dans un
en-tête supprimé). `_db_migrate_run` refuse (`DbModeError`) de reprendre une migration dont `migrating_dir` ne
correspond pas à la commande invoquée.

**Le MAC de l'enveloppe couvre `path_enc`.** Toute transition qui change `path_enc` (`plain->migrating` excepté,
premier `INSERT`) **reconstruit l'en-tête en entier** via `_enc_header_build(passphrase, nouveau_path_enc, level,
dek=dek_existante)` — même DEK, nouveau sel/nonce, MAC recalculé pour le nouveau `path_enc`. Un simple
`dict(header, path_enc=...)` laisserait un MAC calculé pour l'ANCIEN `path_enc` : la vérification `_enc_header_unlock`
échouerait alors avec `DbKeyError("passphrase incorrecte ou en-tête altéré")` — même passphrase correcte, bug de
migration précis rencontré et corrigé pendant cette story (voir git blame de `_db_migrate_run`).

### Nouvelles primitives d'en-tête

- **`_enc_header_cas(conn, old_raw, new_header)`** : mise à jour compare-and-swap d'un en-tête **déjà présent**
  (`UPDATE db_meta SET value=? WHERE key='enc_header' AND value=old_raw`, dans son propre `BEGIN IMMEDIATE`).
  Distincte de `_enc_header_write` (réservée à la toute première écriture, `INSERT ... ON CONFLICT DO NOTHING`).
  `old_raw` doit avoir été lu (`_enc_header_read`) dans la même section critique juste avant l'appel. Retourne
  `True` si mis à jour, `False` si la valeur a changé entre-temps (rien n'est écrit).
- **`_enc_header_cas_delete(conn, old_raw)`** : suppression compare-and-swap de la ligne `enc_header` — utilisée
  par le commit final de `DbDecrypt` (retour à une base **vraiment** `plain`, sans ligne `enc_header` du tout ;
  AD-2 interdit `path_enc='plain'` en base, donc « redevenir plain » veut dire « ne plus avoir d'en-tête »).
- **`_check_disk_space(db_path, margin=_DB_SPACE_MARGIN)`** (nouveau, aucun précédent) : `True` si
  `shutil.disk_usage(dirname(db_path)).free >= os.path.getsize(db_path) * margin`. `_DB_SPACE_MARGIN=1.20` (120% de
  la taille actuelle) : valeur de départ documentée, **non mesurée** sur une base réelle multi-Go (aucune copie
  complète n'est faite, mais WAL/pages libres temporaires pendant les lots consomment un peu d'espace) — à ajuster
  si l'usage réel montre une marge trop large ou trop juste. Ne bloque jamais si l'espace ne peut pas être mesuré
  (`OSError` → `True`, comme `_check_pid_lock` traite une erreur de lecture comme « pas de verrou »).

### Boucle de migration (`_db_migrate_run`)

Ordre figé (AD-7) : `snapshot_file` puis `diff_index` (`_MIGRATE_TABLES`). `archive_snapshot` n'a pas de colonne
`path` propre (seulement `file_id` vers `snapshot_file`, voir schéma `diff.db`) — rien à y migrer directement ; les
tables de stats (`archive_stats`, `diff_excluded_stats`, `snap_excluded_stats`, `repo_stats`,
`diff_indexed_pairs`, `archive_snapshot_indexed`) n'ont aucune colonne `path`. `snapshot_file.link` (1.0.211, nom
principal stocké d'une version `h`, même codec que `path`) : migré dans le même lot que `path` (`UPDATE … SET path=?,
link=?`, NULL laissé tel quel) et échantillonné avec lui (revue 88-3 row 31).

Connexion **admin nue** (`_open_db(db_path, nick=None, role='admin')`) : le codec est manipulé à la main
(`DbCodec(dek)` construit une fois, dek unlockée depuis l'en-tête) plutôt que via `conn.codec`, parce qu'une base en
cours de migration contient un MÉLANGE de lignes déjà migrées et de lignes pas encore migrées — `conn.codec` (qui
suppose que TOUTES les valeurs stockées suivent le même mode) casserait sur les lignes pas encore migrées. Chaque
lot : `SELECT id,path FROM <table> WHERE id>? ORDER BY id LIMIT _MIGRATE_BATCH` (2000, `_MIGRATE_BATCH` — valeur de
départ non mesurée sur base réelle, comme la marge d'espace disque ci-dessus), transformation en Python
(`codec.path.encode(_norm_lp(orig))` en chiffrement, `codec.path.decode(orig)` en déchiffrement), `UPDATE ... SET
path=? WHERE id=?` par ligne, puis **dans la même transaction `BEGIN IMMEDIATE`** : vérification que
`db_meta.enc_header` n'a pas changé depuis la dernière lecture (concurrence inattendue → `DbModeError`) et avancement
du curseur (`enc_header.migration_cursor={'table':...,'id':dernier_id_du_lot}`). Un lot est atomique : jamais visible
à moitié, jamais rejoué (le curseur avance avec les données, dans le même commit).

**Reprise.** `_db_migrate_run` relit `migration_cursor` à l'ouverture ; si absent, démarre à `{'table':
_MIGRATE_TABLES[0], 'id':0}`. La DEK est toujours celle de l'en-tête existant, **jamais régénérée** — une base
interrompue en `migrating` relancée avec la même commande reprend exactement là où elle s'est arrêtée, sans
perte (chaque ligne déjà migrée reste lisible avec la DEK courante) ni duplication (le curseur exclut les lignes
déjà traitées via `id>cursor`).

**Validation avant le commit final.** Pendant la boucle, chaque ligne traitée est candidate à l'échantillonnage
(`sample`, plafonné à `_MIGRATE_VALIDATE_SAMPLE=50` tuples `(table,id,colonne,orig,new)` **par table et colonne**
(1.0.211 : les `link`, rares, sont échantillonnés même quand les premières lignes n'en ont pas) — les 50 premières
rencontrées dans CETTE invocation, pas un tirage aléatoire sur toute la base : suffisant pour détecter une régression du
codec ou de la boucle, pas un audit exhaustif). Une fois les deux tables terminées, chaque ligne échantillonnée est **relue**
(`SELECT <colonne> FROM <table> WHERE id=?`) et son aller-retour vérifié : `codec.path.decode(got)==_norm_lp(orig)` en
chiffrement, `codec.path.encode(got)==orig` en déchiffrement — une incohérence (valeur relue différente de celle
écrite, ou aller-retour invalide) lève `DbTamperError` et **annule le commit final** (la base reste `migrating`,
investigable, reprenable après correction). Le commit final (`path_enc: migrating -> siv1` ou suppression complète
de l'en-tête pour `-> plain`) n'a lieu **qu'après** cette validation, jamais avant (Design Notes du spec).

### `cache.db` : purge + recréation, pas de migration ligne à ligne

Cohérent avec la Story 4 (le payload de `cachejsonboexlm` est un cache pur, reconstructible par un simple appel
borg) : `_db_migrate_cache` `DELETE FROM cachejsonboexlm` puis écrit l'en-tête cible directement — `_enc_header_write`
(première écriture) en chiffrement, `_enc_header_cas_delete` en déchiffrement. Aucune ligne de `cachejsonboexlm`
n'est jamais migrée individuellement ; sa DEK est indépendante de celle de `diff.db` (chaque base a la sienne, AD-4).

### `DbRekey` : ré-enveloppe seule, jamais un changement de passphrase

`db_rekey` déchiffre la DEK avec la passphrase **courante** de la config, puis rebâtit l'en-tête via
`_enc_header_build(passphrase, 'siv1', level, dek=dek)` (même DEK, nouveau sel/nonce/MAC). Ce n'est **pas** un
mécanisme de rotation de `BORG_PASSPHRASE` : les deux opérations (déverrouiller l'ancienne enveloppe, reconstruire
la nouvelle) utilisent la MÊME passphrase issue de la config — si `BORG_PASSPHRASE` a déjà été changée dans le rc
avant `DbRekey`, le déverrouillage de l'enveloppe existante échoue (`DbKeyError`), puisque celle-ci a été enveloppée
avec l'ANCIENNE passphrase. Changer `BORG_PASSPHRASE` sur une base déjà `siv1` n'est pas supporté par cette story :
il faudrait connaître simultanément l'ancienne et la nouvelle passphrase, hors périmètre (voir aussi Deferred de
l'ARCHITECTURE-SPINE : rotation complète de la DEK hors périmètre). Après un `DbRekey`, l'entrée mémoïsée
`(_DEK_CACHE, _CODEC_CACHE)` de CE processus est purgée par prudence (clé `(realpath, ancien mac, sha256(passphrase))`
— l'ancien MAC ne correspondra plus à rien après le rekey, donc en pratique un processus long-vivant retrouverait
tout seul la nouvelle DEK à la prochaine ouverture ; la purge explicite est une garde, pas une nécessité stricte).

**Limitation connue, documentée et non comblée (Design Notes du spec) :** `borgHelperWWW` n'a aucun canal pour être
notifié d'un `DbRekey` exécuté en CLI (le projet est subprocess-per-call, pas de mécanisme inter-process) — son
`_NICK_CODEC_MEMO` (Story 4) garde l'ancien `DbCodec` mémoïsé jusqu'au redémarrage du process WWW. Comme ce memo est
clé par `(nick, sha256(passphrase))`, et que `DbRekey` ne change pas la passphrase (seulement le sel/nonce de
l'enveloppe), le `DbCodec` mémoïsé reste en fait **fonctionnellement correct** (même DEK) — la limitation réelle est
que `_nick_owner_codec` ne revérifierait pas l'en-tête pour détecter qu'il a changé ; inoffensif pour `DbRekey`
précisément à cause de cette invariance de la DEK, mais à garder en tête si un futur mécanisme touchait la DEK
elle-même (rotation complète, hors périmètre ici).

### Barrière AD-11 étendue à l'ouverture

`_open_db` refuse désormais (`DbModeError`) toute ouverture `nick is not None` avec `role != 'admin'` sur une base
`path_enc='migrating'` : seule la connexion admin nue de `_db_migrate_run`/`_db_migrate_cache` (qui passe `nick=None`
et échappe donc à cette vérification) peut lire/écrire une base en cours de migration. Un lecteur ou écrivain
concurrent (y compris une ouverture par `Bkp`/`Index` déjà entamée avant la migration, qui relira son propre
`conn.mode` via `_write_mode_check` au premier `INSERT`/`UPDATE`, story 3) est refusé net.

### AD-6 : avertissement `plain` activé

`_open_db`, dans la branche `else` (pas d'`enc_header`, base `plain`) : si `db_encrypt_enabled(nick)` et qu'une
passphrase est résolvable, appelle `_warn_plain_db(nick, db_path)` (précédent : `_warn_rc_perms`, une entrée par
`(nick, realpath(db_path))` dans `_PLAIN_WARNED` — une fois par base et par nick, pas une fois pour tout le
processus comme `_warn_rc_perms` qui n'a qu'un seul rc à surveiller). `db_encrypt_enabled`/`_resolve_passphrase`
peuvent lever `SystemExit` sur une config invalide (`DB_ENCRYPT` mal orthographié) : capturé localement (`except
SystemExit: pass`, 1.0.168 : `sqlite3.Error` aussi) — ce n'est qu'un avertissement, la commande réelle qui suit lèvera la
même erreur à son tour. 1.0.168 : jamais sur un fichier sans table (`sqlite_master` vide). `DbStatus` déclenche le même
avertissement, et affiche `absent` pour un fichier sans table (`_db_has_schema`) (même fonction) en lisant l'en-tête directement (`sqlite3.connect`, hors
`_open_db` — seule exception documentée à AD-1 : aucune ligne de chemin/blob n'est lue, le codec n'entre jamais en
jeu, donc DbStatus n'a besoin d'aucune passphrase pour simplement annoncer un mode).

### Base neuve créée chiffrée (1.0.168, story 31, A48)

`ensure_diff_db`/`ensure_cache_db(db_path, create=True, nick=n)` : `_new_db_header(db_path, nick)` rend
`(en-tête siv1, DEK, passphrase)` si la config du nick a `DB_ENCRYPT` effectif vrai, une passphrase, pas de `DB_NAME`,
et si le fichier n'a encore aucune table (`_db_has_schema`) et n'est pas un fantôme ; KDF (`DB_KDF`) dérivée là, hors
transaction. `_create_schema` exécute alors le schéma instruction par instruction dans **un** `BEGIN IMMEDIATE` (pas
`executescript`, qui validerait la transaction) et pose l'en-tête (`ON CONFLICT DO NOTHING`) seulement si `sqlite_master`
était vide sous ce verrou (c'est ce contrôle qui protège ; `ON CONFLICT DO NOTHING` n'est qu'une ceinture) : aucun ouvreur
ne voit la base sans en-tête ; un créateur en clair passé avant -> base laissée en clair (`[WARN]` AD-6) ; deux créateurs
chiffrants -> l'en-tête du premier, une seule DEK. Conditions (`_auto_enc_cfg`, lues sans rien afficher) : `DB_ENCRYPT`
vrai et `DB_KDF` valide ; passphrase = celle que `_open_db` résoudra pour ce fichier (`_resolve_passphrase`) et celle du
nick ; base non partagée : ni `DB_NAME` sur ce nick, ni autre nick du rc (`nicks_reader` de `BorgHelperDB`) dont la
`diff.db`/`cache.db` est ce fichier ; pas un fantôme.
**Réparation (revue, décision de l'utilisateur)** : `_heal_empty_header`, appelé par les créateurs (`create=True`, nick,
base existante) : en-tête siv1 qui ne s'ouvre pas avec la passphrase actuelle ET aucune ligne de chemin (`_MIGRATE_TABLES`)
ou de cache -> en-tête neuf (UPDATE comparé à l'ancien, sous `BEGIN IMMEDIATE`, vide revérifié) ; passphrase qui l'ouvre :
DEK mise en cache. **DbEncrypt/DbDecrypt** : `diff.db` déjà dans le mode cible -> `_db_migrate_cache` quand même (`-y`). DEK posée dans `_DEK_CACHE`
(pas de seconde dérivation à la première ouverture). Créateurs qui passent `nick` : cache de `boex` (miss), Diff, Bkp,
Prune, `indexsnap`, `_index_pass` ; jamais `_shadow_prepare` (le fantôme recopie l'en-tête de sa base servie).
Base existante, même vide : jamais chiffrée hors `DbEncrypt` (décision de l'utilisateur : une connexion en clair déjà
ouverte ailleurs y écrirait des chemins en clair). `_open_db` n'avertit plus (AD-6) sur un fichier sans table : un lecteur
qui cherche dans un cache absent le crée vide (`O_CREAT`) juste avant que son créateur le fasse naître chiffré ;
`archive_view_check` (contrôle périodique de borgHelperWWW) n'y crée plus de vue (état `empty`, 1.0.169).
**Lecteur d'une base vide née d'une autre passphrase (1.0.169, story 32, A53)** : `_open_db(role='read', empty_ok=True)` —
opt-in des COMMANDES de lecture seulement (Search, FileHist, TreeHist, TreeFind, DuIdx, IdxTop, DiffTop, Report -o et ses
stats, Status, ArchiveHistory, List, DiffBkp, CacheList, lookups du cache ; 25 ouvertures) ; défaut `False` : moteur
d'Index/Bkp (il écrit derrière : `is_diff_pair_indexed`, `_index_diffs`, rapprochement…), Restore, bibliothèque, sonde de
borgHelperWWW. Conditions : en-tête siv1, enveloppe qui refuse la passphrase présente (`DbKeyError` marquée `wrong_key`, MAC — pas « KDF
indisponible »), base en WAL, aucune ligne dans `_PATH_TABLES` (`snapshot_file`, `diff_index`, `cachejsonboexlm`) -> connexion
`codec=None`, `mode='empty'`, `PRAGMA query_only`, DANS une transaction de lecture (`_empty_snapshot` : instantané WAL figé à
la première lecture) : un Index qui répare l'en-tête puis écrit des chemins n'est jamais lu en clair par ce lecteur. En-tête
changé entre sa lecture et l'instantané (réparé entre-temps) : une reprise (`_retried`). Échec mémorisé (`_DEK_FAIL` : pas
de KDF refaite pour la même enveloppe et la même passphrase). `purge_stale_cache` : `DbKeyError` `wrong_key` -> rien à purger (Report
direct sur une `cache.db` née d'une autre passphrase : cache manqué, puis réparation par son créateur). borgHelperWWW 1.28.7 :
`_nick_owner_codec` passe `empty_ok=False` (nick verrouillé, aucun cache de périmètre).
**Base absente (1.0.170, story 33)** : `_db_absent(p)` — inexistante, de 0 octet (laissée par l'`O_CREAT` de `_open_db` chez un
lecteur ; jamais ouverte : SQLite supprimerait un `-wal` orphelin) ou lisible sans aucune TABLE (`type='table'` : une vue
seule n'en fait pas une base) ; ouverture `mode=rw` (ne crée jamais le fichier), délai `_READER_WRITE_WAIT` ; illisible ou
verrouillée -> False (erreur réelle visible, à la différence de `not _db_has_schema`). Garde d'IdxTop, DiffTop (jumelles),
IdxPurge, DbEncrypt/DbDecrypt (`_db_migrate`, avant `ensure_diff_db` qui créerait le schéma ; verrous d'opération d'abord ;
avec `-y`, `_db_migrate_cache` quand même — décision de l'utilisateur), `_db_migrate_cache` et DbRekey. Boucles Db* de
`main` : pire code. Report -o reste sur `_db_has_schema` (1.0.171 : `_db_probe`, ci-dessous).
**Lecteurs sans création, état de base unique (1.0.171, story 34, A56/A57)** : `_open_db(role='read')` n'ouvre plus en
`O_CREAT` — fichier inexistant (ou supprimé entre le test et l'ouverture) : connexion `:memory:` (mêmes « no such table »
qu'un fichier vide : réponse des lecteurs inchangée, mesurée sur 21 commandes) ; fichier existant : URI `mode=rw` (ne
recrée pas un fichier supprimé ; repli lecture seule sur un fichier 0444, comme avant ; `mode=ro` laisserait `-wal`/`-shm`).
`write`/`admin` : création 0600 inchangée (1.0.210 : `_db_create_file`, `O_CREAT|O_EXCL`, jamais d'ouverture d'un fichier existant — verrous POSIX, voir « Verrous POSIX et réouverture d'une base tenue »). Un seul prédicat : `_db_probe(p, timeout)` -> `absent` (inexistant, 0 octet sans
ouverture, aucune TABLE), `base` (au moins une table), `illisible` (erreur SQLite : corrompue, verrou au-delà du délai) ; sur
une connexion déjà ouverte : `_conn_has_table(conn)` (`type='table'`) — avertissement AD-6 d'`_open_db`,
`archive_view_check` (`empty`), `_create_schema` (`fresh` : une vue seule n'empêche plus l'en-tête siv1). Wrappers gardés :
`_db_absent` (délai court), `_db_has_schema` (`base` seulement), `_held_before` (via `_db_has_schema`). `prep_report_from_db`
et `db_status` distinguent `illisible` : Report -o -> `_db_schema_fail` (ligne du nick en erreur, code 2, décision de
l'utilisateur), DbStatus -> « illisible (…) ». `_cleanup_index_after_prune` : `_db_has_schema` au lieu de `os.path.exists`.
Gardes 1.0.168-1.0.170 conservées : des fichiers de 0 octet restent sur les disques. Revue : `_file_gone` (stat
« inexistant » ET dossier présent) décide la base vide en mémoire — dossier absent ou non traversable : l'erreur réelle
de l'ouverture, comme avant ; fichier présent mais refusé : erreur relancée. `_db_probe` : dossier non traversable ->
`illisible`. `_db_perm(e)` (« unable to open database file », « readonly database », « permission denied ») -> message
« DB illisible … ne PAS supprimer » de `_db_schema_fail` (décision de l'utilisateur). Report -o et DbStatus sondent avec
`_READER_WRITE_WAIT` (2 s, comme les lecteurs). `report`/`report_offline` : `errcode=max(…)`. `_cleanup_index_after_prune` :
`illisible` passe par `ensure_diff_db` (arrêt réel) ; `_reconcile_archives` : diff.db `illisible` -> « rapprochement
impossible », rien retiré (sinon mesures de history.db retirées, R1 mesuré). `clear_cache_nick` : `_db_absent` -> 0, rien
créé. DbStatus : en-tête lu en `mode=rw`, history.db sondée.
**Erreur SQLite pendant DbEncrypt/DbDecrypt (1.0.212, story 96, report 84 ; revue 96)** : `_db_migrate` prend aussi
`sqlite3.Error` autour de `_db_migrate_run` puis `_db_migrate_cache` (`phase` 'lots' puis 'cache') et sur les deux autres appels de
`_db_migrate_cache` (diff.db absente : 'cache0' ; déjà dans le mode cible : 'cache') ; `_migrate_sqlerr` affiche l'état reprenable
de la phase et rend 2 (décision de l'utilisateur, comme les Db*Error) ; revue 2 (row 24) : le bloc d'avant le départ (`_open_db`
admin, `_enc_header_read`, comptes) aussi — phase 'avant', « non commencé, rien changé ». Le premier `BEGIN IMMEDIATE` de
`_db_migrate_run` reste converti en DbModeError (`_sqlerr`, « en-tête verrouillé … — relancer », code 2) ; `_db_schema_fail`
(contrôle de schéma : base corrompue ou occupée) garde son message et son code 1. Mesures finales (`work/s96/dbenc_lock_final.py`) :
verrou d'un autre processus entre deux lots (curseur `snapshot_file#2000`, 75 s) -> 60 s, ligne 'lots', code 2, base `migrating`
au curseur, relance -> `siv1` ; verrou avant le départ -> DbModeError, code 2, base `plain` ; cache.db tenue -> 7 s (délai 5 s de
la connexion), ligne 'cache', diff.db `siv1`, relance -> cache.db `siv1`.
**Dry-run sans écriture (1.0.171, A58, décision de l'utilisateur)** : `_db_migrate` n'appelle `ensure_diff_db` (migration
de schéma) qu'avec `-y` sans `-D` ; `-D` et le refus « ajouter -y » lisent la base telle quelle (compte `?` si une table
manque) ; `_db_check_readonly` y garde les arrêts d'`ensure_diff_db` sans écrire (illisible -> `_db_schema_fail`, schéma
plus récent -> `SchemaVersionError`). Limite (décision de l'utilisateur) : trames WAL non reportées (processus tué) reportées par
SQLite à la fermeture de toute connexion, -D compris — contenu identique, mtime changé. Contrôle générique « dry-run sans écriture » : IdxPurge -D (tout, `-x`), DbEncrypt/DbDecrypt (-D, sans -y, -D -y),
DbRekey sans -y × 11 états -> empreintes de CACHE_DIR inchangées. BorgCleanup -D (hors CACHE_DIR) : contrôles BorgCleanup.
**Restore `-w`/`-W` (1.0.173, story 36, A63)** : `boex(…, rep=where)` lance borg avec `where` comme répertoire de travail.
`_restore_dest_problem(where)` (sans rien créer, avant la sélection d'archive, le verrou et borg ; `-w` et `-W` hors tar et
`-`) : vide, pas un dossier (lien cassé, « fichier/ », parent fichier), non traversable, création impossible (premier
parent existant sans écriture) -> code 3. `-w` : `_makedirs_tracked` juste avant `borg extract`, dossiers créés retirés
s'ils restent vides après un extract en échec (`_rmdirs_if_empty`) ; `-W` : création après un extract réussi (inchangé),
dans un `try` (code 3) — depuis 1.0.214, ce chemin est celui du mode FIDÈLE (`_restore_fidele`), voir « Restore, mode sûr ». **Message d'échec
(A64)** : `_rb_errmsg(rb, cmd, n=2, cut=100)` seule règle (tous ses appelants : `_boex_check_stdout`, Mount, Key, DelBkp,
Prune…) (lignes ERROR JSON, texte hors bandeau `Platform`/`Borg:`) ; 1.0.174 (story 37, A69) : `_borg_err_lines(lines, st)` —
machine à états par bloc (`tb` cadres, `exc` ligne d'exception + suite indentée, `chain` « During handling… »/« The above
exception… », `ign` bloc « Exception ignored … » avec ou sans trace, écarté) ; ligne d'exception omise si elle se termine par
le message précédent (erreur borg `traceback=True`) ; bandeau `_BORG_SYSINFO` écarté seulement après une trace
(`st['crash']`, partagé entre texte et JSON par `_rb_errmsg`), `_BORG_ALWAYS` (`Platform`, `Borg:`) partout comme avant ;
message `--log-json` multi-lignes : même traitement, 1er message gardé, jamais coupé (Bkp seul passe `--log-json`) ;
`_boex_last_modified` : `n=3, cut=None` (texte inchangé).
**Restore, mode sûr (1.0.214, story 114, décision 16 de l'utilisateur ; story 99 abandonnée)** — défaut de `restore()` ;
`fidele=True` (`--fidele`) : `_restore_fidele` = code de 1.0.212 (`_borg_extract_args(bid, ftor, sparse, numeric)` : `--sparse`
pour `--creux`, `--numeric-ids` retiré par `--par-nom`), sans aucune protection. Refus avant tout (CLI `_cli_required`, et
`restore()` pour la bibliothèque) : `--creux` sans `--fidele`, `--liens-en-dossiers` avec `--fidele`, option longue avec `-L`
(code 2). Options longues réservées à Restore (`_CLI_LONG_OWNER`, `_RESTORE_LONG`).
- **Flux** : `BorgRunner.boex(…, stream=consume)` -> `_boex_stream` : `borg export-tar --exclude */log/* ::<archive> - <sélection>`
  (`_export_tar_args` ; joker : motifs de `_borg_glob_args`), stdout binaire lu par `consume(fh)` (tarfile `r|`, `tf.members=[]`
  après chaque entrée : tarfile garde sinon chaque membre lu — mémoire bornée, mesuré : fichier de 600 Mo, RSS de borgHelper
  inchangée), stderr lu par un fil ; `consume` rend None (reste du flux vidé, borg sort seul) ou l'exception d'arrêt (borg arrêté :
  `_kill_tree` SIGTERM, 5 s, SIGKILL, comme boex) dans `rb['stream_exc']` ; Ctrl-C : arbre arrêté, code 130. Aucun `borg list`.
- **Zones** : `BorgHelper._restore_zones(nick)` -> `[(étiquette, formes, _ZoneIds)]` — CACHE_DIR (et clés `CACHE_DIR` de section),
  rc, et pour CHAQUE nick du rc : dépôt LOCAL (`_restore_local_repo` : distant -> None ; relatif ou `BORG_KEY_FILE` relatif : sous
  le dossier courant, celui de borg export-tar ; marqueurs stables de borg 1.2 par `_BorgMarks`, `{borgversion}` par un
  `BORG_EXE --version` seulement s'il est présent), `BORG_KEY_FILE`, `BORG_BASE_DIR`/`…_DIR` du rc ; `.cache/borg` et
  `.config/borg` du home pwd et de `HOME`. Formes : `realpath` et chemin absolu non résolu ; « / » jamais une zone. Relu juste
  avant l'écriture (après `wait_index_idle`). `_restore_zone_of(p, zones)` : chemin sous une forme, puis identité de `p` ou d'un
  parent (`_restore_ids_of`) — destination (`root_label` : rien créé, tout sauté) et fichier tar (`_restore_tar_zone`, code 3,
  avant la sélection d'archive et juste avant l'écriture).
- **Écrivain** `_SafeWriter(root, zones, flat, by_name, links_as_dirs, root_label)` : racine = `realpath(dest)` ouverte en
  `O_PATH|O_DIRECTORY|O_NOFOLLOW` ; par entrée : `_restore_norm` (absolu, `..`, composant vide -> `_RZ_ODD` ; `.` retirés ;
  racine `.` ignorée) ; zone par CHEMIN (`root/parts`, chemin réel puisqu'aucun lien n'est traversé dessous ; élément groupé sous
  la racine de la zone) ; `_parent(dparts)` : chaîne de descripteurs gardée d'une entrée à la suivante, chaque composant ouvert
  `O_NOFOLLOW` depuis le précédent (`mkdir 0o777` s'il manque), `ELOOP`/`ENOTDIR` -> lien créé par CETTE restauration
  (`made_links`) : `_RZ_UNDER` ou, avec `links_as_dirs`, `unlink` + `mkdir` (`converted`) ; autre lien : `_RZ_LINK` ; fichier :
  `_RZ_NOTDIR` ; `fstat` de chaque dossier contre les identités des zones (`zid`) ; cible existante (`lstat`) : identité d'une zone
  -> sautée. Écriture : `.<nom>.bhr<hex>` dans le parent (`O_WRONLY|O_CREAT|O_EXCL|O_NOFOLLOW`, 0600), contenu par `os.write`,
  `fchown` (root : uid/gid numériques, ou `pwd`/`grp` par nom avec `by_name`), `fchmod` (après chown : setuid gardé), `utime`, puis
  `os.replace(tmp, nom, src_dir_fd, dst_dir_fd)` ; lien symbolique/fifo/périphérique (root, `mknod`)/lien physique (`os.link` du
  premier nom restauré, `inos` ; à plat : `occupant`) : créés sous le temporaire puis renommés, métadonnées `dir_fd` +
  `follow_symlinks=False` ; erreur : temporaire retiré (`_drop_tmp`) ; `ENOSPC`/`EDQUOT`/`EROFS`/`EIO` -> `_RestoreStop` (flux
  interrompu, code 2) ; autre `OSError` -> élément sauté « erreur d'écriture (…) ». Dossier de l'archive : créé 0700 (ou existant),
  remplace un fichier ; métadonnées en fin de flux (`finish`, du plus profond au moins profond, `O_NOFOLLOW`). Cible : dossier
  vide existant -> `rmdir` puis écriture (comme borg), non vide -> `_RZ_FULLDIR`. Lien physique dont le premier nom n'est pas
  restauré -> `broken` ; après un flux réussi : `[WARN] lien physique rompu`, seconde lecture `export-tar … pp:<chemin>` de ces
  seuls chemins (borg 1.2 rend un esclave dont le maître n'est pas sélectionné en fichier complet), `only` = ces chemins.
  Rapport : `_SkipLog` (`{étiquette: {(chemin, groupé): n}}` — mémoire bornée par les racines de zones et de liens).
- **Tar/stdout** (`_restore_safe_tar`) : `_restore_tar_entry` (chemin normalisé ; à plat : nom seul, dossiers omis, lien physique
  vers le nom seul de son premier nom) puis `addfile` dans `tarfile.open(fileobj, 'w|'/'w'/'w:gz'/'a')` ; fichier neuf : temporaire
  voisin `O_EXCL|O_NOFOLLOW` (0666 & umask) renommé à la fin ; `.tar` existant : copie (droits gardés) complétée puis renommée ;
  stdout : `BrokenPipeError` -> code 0 (comme 1.0.212) ; écriture impossible -> code 3 ; borg en échec -> code 2, temporaire retiré.
- **Avis** : `_RESTORE_SAFE_NOTE` + `_RESTORE_FIDELE_CMD` + `_restore_cli_line(…, fidele=True)` (mode sûr), `_RESTORE_FIDELE_NOTE`
  (mode fidèle), sur stderr, après la sélection d'archive (archive exacte dans la commande).
- **Revue 1** : destination dans une zone (`_restore_zone_of` : chemin, puis identité de la destination et de chaque dossier
  existant au-dessus) -> aucun borg, `[WARN] rien restauré`, code 1 ; `_export_tar_args`/`_borg_extract_args` : `::<_borg_literal(bid)>`,
  `-b` vide refusé (CLI `_cli_required` et `restore()`) ; `--liens-en-dossiers` vers un tar/stdout, `--par-nom` vers un tar/stdout
  sans `--fidele` : code 2 ; `_restore_nick_zones` par nick sous `try` (`[WARN] zones du nick X inconnues`), `BORG_*_DIR` joints au
  dossier courant sans `expanduser` (borg 1.2 lit l'environnement tel quel) ; `_SafeWriter` : `inos` = entiers `st_ino` + ensemble
  `devs`, `dirs` = (chemin joint, mode, uid, gid, mtime), `made_links`/`occupant` en chemins joints (mémoire : un élément par
  dossier, lien ou fichier écrit — limite), `made_dirs` (parents créés, retirés par `rm_made_dirs` si rien n'est restauré),
  `_tmpname` coupé en octets (100), EDQUOT du `fchown` -> `_SkipErr` (élément sauté), lien physique : fifo/périphérique acceptés,
  nom déjà lié au même inode -> rien à faire (aucun temporaire), `finish` : ENOTDIR/ELOOP/ENOENT d'un dossier remplacé plus loin dans
  le flux ignorés, racine illisible -> saut dit ; `_SkipLog` : `_SKIP_SHOWN`=50 chemins par raison, le reste compté (`more`),
  chemins affichés par `_shown_path` (contrôles en `\xNN`) ; seconde lecture par lots `_argv_batches` (64 Kio d'argv), échec traité
  comme le flux (code 2), `[WARN] lien physique rompu` après, pour les noms écrits ; cause d'un échec : la lecture si borg a été
  arrêté par nous, sinon le message de borg. `_restore_safe_tar` : tar de sortie ouvert AVANT borg (`.tar` illisible : code 3),
  `dst.close()` (fin d'archive) seulement si flux et borg réussis, `try/except BaseException: drop()` (temporaire retiré sur Ctrl-C,
  SIGTERM). `_boex_stream` : SIGTERM -> KeyboardInterrupt pendant le flux (fil principal ; gestionnaire d'avant remis).
  borgHelperWWW 1.34.2 : `ftor` à caractère de contrôle -> 400 ; `cli` : `exe=[sys.executable, realpath(BORGHELPER_BIN)]`
  (`_restore_cli_line` accepte une liste), `bid` vide ou `last` -> archive relue ; en-têtes de la réponse repris.
- **Revue 2** : identité d'un premier nom = un entier `(st_dev<<64)|st_ino` (jamais deux ensembles : leur produit acceptait un
  fichier d'un autre système de fichiers) ; `_tar_stdout_cut(dst)` : tampon du `_Stream` vidé puis en-tête tronqué (un en-tête
  invalide est lu comme la fin par tarfile, mesuré `work/s114/mesure-fin-tar.txt`) ; `_restore_sigterm()` autour de tout `restore()`
  en mode sûr (fil principal, SIG_DFL seulement, `_term` -> SIG_IGN puis `_SigTerm`, remis à SIG_DFL en sortie, code 143) ;
  `_boex_stream` ne pose plus de gestionnaire (seul appelant : `_restore_stream` du mode sûr), `on_abort` (le `drop()` du tar)
  appelé avant l'arrêt de borg ; `_SafeWriter._mk` : temporaire noté avant sa création, oublié sur FileExistsError ;
  `_restore_nick_zones` : `g()` par clé (configparser, NUL -> `[WARN]`, clé ignorée), `BORG_*_DIR` sous les deux formes ;
  `_restore_run` : zones calculées une fois, destination dans une zone avant la sélection d'archive et le verrou, passées à
  `_restore_safe_dir`/`_restore_safe_tar`/`_restore_tar_zone` ; `seen_only` (seconde lecture : un saut compté une fois) ;
  `rm_made_dirs` aussi sans échec quand rien n'est restauré ; `.tar` vide tenu pour absent ; `_shown_path` : tout
  `not isprintable()` ; `listperms` : `_borg_literal`. WWW : `bid`/`where` à caractère de contrôle -> 400, `bid` gardé sans ligne
  « Archive sélectionnée ».
- **Revue 3** : `_tar_stdout_cut(dst, in_progress)` : tampon du `_Stream` vidé ; entre deux membres seulement, en-tête
  `TarInfo('././@LongLink')` de type GNUTYPE_LONGNAME, taille 2**33-1 (`_create_header`, GNU_FORMAT) — GNU tar « Unexpected EOF »
  (code 2) et tarfile « empty header » sans rien créer ; membre en cours (`st['inprog']`, posé avant `addfile`) : rien ajouté (un
  en-tête serait lu comme contenu d'un membre ≤ 512 o ; mesures `work/s114/mesure_fin_tar2.py`, `mesure-fin-tar2.txt`, 3.10 et
  3.14) ; `drop()` du tar : `_sigterm_disarm()` puis, sur stdout, la coupe (une fois, `st['cut']`) — Ctrl-C/SIGTERM compris ;
  fichier : temporaire retiré seulement si son identité est celle notée après `os.open` (`st['made']` posé avant la création,
  `st['ident']` par `fstat`) ; `.tar`/`.tgz` existant : `os.stat`, non régulier -> code 3 « pas un fichier ordinaire », taille 0 ->
  absent, droits repris par `fchmod` ; zones RECALCULÉES (`_restore_zones(nick, quiet=True)`, aucun `[WARN]` répété) juste avant
  l'écrivain (`_restore_safe_dir`) et avant l'ouverture du tar (`_restore_tar_zone`) ; `_restore_nick_zones` : une lecture par clé,
  `ver()` (BORG_EXE illisible) par clé. `_restore_sigterm()` posé par la CLI seulement (dispatch, hors `--fidele`) ; `restore()`
  ne touche à aucun signal ; `_term._bh_restore` marque le gestionnaire ; `_sigterm_disarm()` (SIG_IGN si ce gestionnaire est posé,
  sinon rien) à l'entrée de tout nettoyage : `drop()` du tar, `_SafeWriter.entry` sur KeyboardInterrupt, `_boex_stream` et `boex`
  (non-flux) sur KeyboardInterrupt ; `boex` non-flux : `_SigTerm` -> `[INTERRUPTED] Restore arrêté (SIGTERM).`, 143 (sélection
  d'archive) ; `_boex_stream` : `Popen` dans le `try`. `_SafeWriter._mk` : `tmp=(pfd, nom, identité)`, identité `None` tant que
  la création n'est pas prouvée -> `_drop_tmp` ne retire rien. `_restore_run` : `wait_index_idle` dans le `try` du verrou de
  priorité. Seconde lecture : LNKTYPE réémis vers un premier nom sauté -> `_RZ_HARD`. Sélection vide : « Rien restauré ».
  borgHelperWWW : `ftor`/`bid`/`where` refusés (400) dès qu'un caractère n'est pas `isprintable()` [revue 4 : remplacé, voir dessous].
- **Revue 4** : WWW : refus si `unicodedata.category(c) in ('Cc','Zl','Zp')` (`_shown_path` garde `isprintable()`, affichage
  seulement). `_restore_safe_tar` : `st['span']=(pos, pos+len(tobuf)+contenu en blocs)` noté avant `addfile` (stdout seulement),
  remis à None après ; `_tar_stdout_cut(dst, span)` : membre en cours ssi `span[0] < _Stream.pos < span[1]` ; pas d'`on_abort` sur
  stdout (coupe dans le `drop()` du `except BaseException`, après `stop()` de `_boex_stream`) ; stdout en non bloquant pendant la
  coupe, échec (EAGAIN, EPIPE) -> `_stdout_discard()` (/dev/null `dup2` sur le fd de stdout : vidange finale et `_Stream.__del__`
  sans blocage ni code 120 ; aussi sur les chemins « lecteur parti » ; `_FOG_WL` : `_stdout_discard|os.open`) ; `_create_header`
  en TypeError/AttributeError -> aucun marqueur. `_restore_run` marque la sortie de fin (`except SystemExit as x:
  x._bh_restore_end=True`) : `_restore_sigterm` ne garde que ce code (un SystemExit rattrapé dans un `except SystemExit:` interne
  est aussi `__context__` d'un `_SigTerm` reçu dans ce bloc — indiscernable par `__context__` ou `sys.exc_info()`, mesuré 3.10 et
  3.14). `.tar` dont `os.stat` échoue (lien cassé) : absent, remplacé. `_restore_safe_tar` : `quiet=zones is not None`.
  `_restore_nick_zones` : `CACHE_DIR` et `cache_dir` lus (`cfgread` : `optionxform=str`) ; `ver(cfg, n)` : `[WARN]` BORG_EXE
  illisible, une fois par nick. `boex` : `Popen` dans le `try` (`_NoBorg` si interrompu avant). `_boex_stream` : `killed` rendu
  seulement si borg est mort du signal (code < 0 ou ≥ 128) — borg sorti seul pendant l'arrêt garde sa cause (les `_MEI` sont
  purgés dans les deux cas : un délai de grâce avant l'arrêt laissait un `_MEI` orphelin par run vrai borg, retiré).
- Limites (revue 1, rows 19-21 ; revue 3, row 50 ; revue 4, row 56, documentées) : avis `--fidele` dit avant le `[WARN]` d'une
  zone apparue tard ; stdout abandonné : un tube resté plein peut finir sur un membre complet sans marqueur ; tar/stdout reproduit les liens de l'archive et les éléments
  dessous ; pas de `fsync` avant `os.replace` ; `chmod` du temporaire fifo/périphérique avec `dir_fd` suit un lien (course d'un tiers
  qui écrit dans la destination) ; SIGHUP non converti ; signal reçu entre la création d'un temporaire et le relevé de son identité
  (temporaire laissé, jamais celui d'un autre) ; signal reçu pendant le `finally` de `_restore_sigterm` ou après lui (SIG_DFL
  remis) : fin par le signal (-15) au lieu de `sys.exit(143)`.
- **Existants, `--sans-ecraser`, collisions de `-W` (1.0.221, story 113 ; mode sûr seulement — décision 5 : `--fidele` = borg extract brut)** :
  `_SafeWriter(…, deep, no_overwrite)`. Existant sur le chemin de destination (`lstat` déjà faite par `_entry`) : `_same(st, ti, pfd, leaf)`
  — type, taille (fichier), `st_mtime_ns // 10**9 == floor(ti.mtime)` (date à la seconde, comme tar), `S_IMODE == mode & 0o7777`,
  lien symbolique : `os.readlink(…, dir_fd)` égal à `linkname`, fifo/périphérique : type, droits, date (et `st_rdev`) — identique ->
  `_kept_same` (rien écrit, `n_ok` et `same` +1, identité notée dans `inos` pour les liens physiques, `occupant` à plat) ; différent ->
  `no_overwrite` : `kept` (aucune ouverture, un `lstat` seul ; dossier déjà présent : fusionné sans toucher ses droits ni sa date),
  sinon écriture atomique inchangée (temporaire + `os.replace`) puis `replaced.add(chemin de destination)` — un fichier à la place d'un
  dossier et le second nom d'un lien physique (`_hardlink`, avant `_mk`) comptent aussi ; un dossier vide à la place d'un fichier va dans
  `replaced_d` (dit à part, `dossier`) ; à plat, un fichier écrit par CETTE restauration (`occupant`) n'est jamais un « existant » (voir
  « Revue 1 » : doublon non écrit). Rapport : `_PathLog` (50 chemins puis `more`, comme `_SkipLog`), `_SafeWriter.report()` : remplacés,
  dossiers remplacés, gardés, dossiers gardés, non écrits (collision imprévue), sautés ; code de sortie `max(borg, 1 si exit1() ou liste
  indisponible)`, `exit1()` = sautés, rompus, gardés (fichiers ou dossiers), doublons non écrits — les remplacés ne changent pas le code. `-W` : `BorgHelper._restore_flat_plan` AVANT de créer la destination (sous le verrou de priorité) -> `(deep, cause)` ;
  noms par `_FlatNames` (`first` : un chemin par nom distinct, `many` : tous les chemins d'un nom vu deux fois ; non normalisés et
  `'/log/' in chemin` écartés — équivalent mesuré de `--exclude */log/*` de borg 1.2.6, un nom `x/a/log` ou `log/top` n'est pas exclu) ;
  liste : `_restore_snap_names` (chemin exact seulement : les motifs `sh:` de borg ne sont pas ceux de la base ; `_snap_present`,
  aucun `IDX_INCLUDE`/`IDX_EXCLUDE` au rc, aucune ligne `snap_excluded_stats` non nulle pour le nick, `archive_snapshot_v` par
  `_psel_under`, colonne `mode` renseignée — dossiers = `d` ; toute exception ou doute : faux, jamais d'échec) sinon
  `_restore_list_names` : `borg list --exclude */log/* --format '{type}{NUL}{path}{NUL}' ::<archive> <sélection>` (mêmes arguments de
  sélection qu'`_export_tar_args`) lu en flux par `_restore_stream`, dossiers (`d`) ignorés, `{NUL}` : un nom n'a jamais d'octet NUL ;
  échec -> cause, `[WARN] collisions non vérifiables : le dernier de même nom gagne` et code 1. `_flat_levels(many)` -> `deep`
  = {chemin: nombre de derniers composants} pour les seuls fichiers dont « dossier parent/nom » collisionne encore (boucle sur des
  chemins distincts : termine) ; `_flat_rel(clé, deep)` : le nom seul (`deep` None) ou `deep.get(clé, 2)` derniers composants ;
  indexé par la forme listée des composants (`_rs` : octet non UTF-8 -> « ? », revue 2), le chemin rendu garde les vrais octets ;
  utilisé par l'écrivain (`parts`, cible d'un lien physique, `occupant`) et `_restore_tar_entry(ti, flat, deep)` (tar/tgz/stdout, la
  liste se lit alors après l'ouverture du tar de sortie). Limite : un fichier rangé sous un chemin qui est aussi le dossier d'un autre
  (`x/a` fichier, `y/x/a/b`) est sauté et dit (`dossier non vide`/`fichier à la place d'un dossier`), jamais silencieux.
  **Revue 1 de la story 113** : `_SafeWriter(…, last_wins)` — en `-W`, un nom de destination déjà dans `occupant` (écrit par CETTE
  restauration) n'est jamais un « existant » : doublon NON écrit (`clash`, `[WARN] collision de noms imprévue : N fichiers non écrits`,
  `exit1()`), sauf liste indisponible dite (`last_wins` : le dernier gagne ; avec `--sans-ecraser` : le premier gardé, doublon non écrit,
  `[WARN] … le premier de même nom est gardé`). `_restore_flat_plan` rend `(deep, pmode)` — `pmode` None (liste vérifiée) ou `'liste'`
  (indisponible) — `_restore_plan_warn(deep, pmode, no_overwrite)` dit après l'export. Tar : `_tar_flat_clash(emitted, nm, ln, t, pmode)`,
  `emitted` = {nom émis: chemin d'archive} — doublon d'un AUTRE chemin d'archive sauté sauf `pmode == 'liste'` ; lien physique dont la
  cible émise n'est pas son chemin d'origine non émis (il lierait l'homonyme du premier nom écarté), dit.
  **Revue 2 de la story 113** : un MÊME chemin d'archive rendu deux fois (racines `BORG_ROOTBKP` imbriquées : `borg create ::t /x /x/y`
  rend `/x/y` deux fois dans `borg list` et dans `export-tar`, mesuré borg 1.2.6) n'est pas une collision (`occupant[dest] == shown` ;
  tar : même chemin d'archive dans `emitted`) : le dernier remplace sans rien dire (1.0.214), `--sans-ecraser` : le premier gardé sans
  rien dire ; en `-w`, le second rendu est comparé à ce qui vient d'être écrit (identique : `same`). Noms comparés sous la forme de
  `borg list` (`_rs`, `remove_surrogates` : un « ? » par octet non UTF-8 ; `_FlatNames.add` ramène chaque nom listé à cette forme,
  `_flat_rel` ramène la clé du flux à la même forme avant de chercher son niveau) : plus de mode « noms » — deux noms distincts de même
  forme sont rangés par précaution, une collision que la liste ne verrait pas reste attrapée à l'écriture (`clash`). `_PathLog.report(…,
  head)` : `_CLASH_HEAD`. `_kept_same` : un lien symbolique identique n'entre dans `made_links` que sans `no_overwrite` (`--sans-ecraser
  --liens-en-dossiers` ne convertit jamais un lien présent). Seconde lecture des liens physiques : `same_only` (second nom laissé car
  identique : « laissé (déjà identique, non lié) », pas « écrit »). `_restore_snap_names` : refus si `-f` non canonique
  (`posixpath.normpath`), style de motif `^[A-Za-z0-9]{2}:`, un exclu enregistré pour le nick (`snap_excluded_stats`, l'Index
  incrémental n'en écrit pas), 0 ligne ; sonde `_db_has_schema` + `_open_db(role='read')` sous `_NullErr` (aucun `ensure_diff_db`,
  donc aucun `[ERREUR]` de base ni avis « base non chiffrée »). `_kept_same` : lien symbolique identique dans `made_links` (comme un lien
  écrit, sauf sous `no_overwrite`) ; `_same` : uid/gid en root ; `_hardlink` : fichier ordinaire identique au premier nom (non lié) laissé. Dossier existant
  remplacé/gardé : `replaced_d`/`kept_d` (`dossier`). `_SCG_SEEN` : +1 (`_restore_snap_names`). Limites : contenu non lu (xattr, ACL non
  comparés) ; exFAT/vfat toujours « différent » ; les lignes d'exclus (`snap_excluded_stats`) sont purgées avec les snapshots et l'Index
  incrémental n'en écrit jamais : un Index complet fait avec `IDX_EXCLUDE`, puis seulement de l'incrémental, puis `IDX_EXCLUDE` retiré du
  rc, laisse un snapshot incomplet que rien ne signale — la liste manque alors des collisions, le filet de la revue 1 les attrape à
  l'écriture (doublon non écrit et dit, code 1, aucune perte) au lieu de les ranger.
  **Coût mesuré** : voir CHANGELOG 1.0.221.
- Garde AST des ouvertures (`_FOG_WL`) : `_SafeWriter.*|os.open`, `_restore_safe_*` (flux et tar), `_restore_fidele|shutil.copy2`.
- Contrôles : écrivain sur flux tar fabriqué (zones par chemin et par identité, liens, écriture atomique avec ENOSPC simulé,
  chemins non normalisés, liens physiques, à plat ; story 113 : existants remplacés/identiques/gardés, collisions de `-W`, tar à plat sur flux fabriqué, noms « ? » et non UTF-8, périphériques, date à la seconde), options, de bout en bout par borg factice (chaque sous-contrôle dans sa section
  `sec` : une exception le met en échec sans perdre les suivants ; `term_run` : vrais SIGTERM — fichier, stdout, rafale, SIG_IGN
  hérité, pendant la sélection —, borg factice toujours tué en fin par son PID vérifié ; SIGTERM désarmé à la réception et SIG_DFL
  rendu, Ctrl-C puis SIGTERM pendant le nettoyage ; marqueur de coupe rejeté par GNU tar ; refus d'un tar dans une zone par chacun
  des deux contrôles ; noms piégés échappés dans `[ERREUR] … (nom)` et `[WARN] lien physique rompu`), et vrai borg (`_rbc` : fidélité = `--fidele` sur 20 éléments, seul
  `export-tar` lancé, zones, racines imbriquées, flux coupé par un BORG_EXE qui tronque, tar/tgz/stdout = `--fidele`).

**Sorties de borg à chaque site (1.0.175, story 38, A70)** : `_print_borg_stderr(entries, debug)` (et `_print_boex_stderr(rb)`)
— texte réduit par `_borg_err_lines(…, raw=True)` (indentation gardée), enregistrement JSON réduit seulement s'il porte une
trace, un bloc « Exception ignored » ou commence par le bandeau ; DEBUG masqué sans `debug` ; utilisé par Bkp, Restore, ListPerms,
Mount, Key, Umount, Login, Init. Échec (code ≥ 2) : `_borg_fail_msg(nick, 'borg <cmd>', _rb_errmsg(rb, …))` (Restore :
`_extract_fail`) ; `_rb_errmsg` place les « Warning: … » après les autres messages quand le code n'est ni 0 ni 1.
`_print_boex_stdout` remplace `print(rb)`. `init_repo` rend le code de borg (dispatch : `sys.exit`). Index : `borg list` initial
en échec -> `[ERREUR] <_borg_fail_msg>`, `return 2` ; `_run_diff` lit le stderr de `borg diff` dans un thread (`err_t`), échec
non tué -> `[WARN] … paire … non indexée`. `cache_prune_dryrun` : code de borg ≠ 0/1 -> `[WARN] … récupérable inconnu`, `[]`
rendu, rien écrit ; revue : rend `None` (inconnu) -> `prep_report` : récupérable `None` + marqueur `_prune_unknown` retiré au
rendu (« — », JSON `null`), ligne Prunable idem (jumelles report/report_offline). Login : `_valid_nick_name` (liste blanche, CLI
et borgHelperWWW, importée) ; `cfgwrite` échappe `%` en `%%` (rc relu avec interpolation) ; `cfgread` fait de même pour la passphrase injectée (`passphrase=` : `-P`, `BORGHELPERC_RUNTIME_PASSPHRASE`, `X-Borg-Passphrase` du téléchargement), relue à l'identique (1.0.194). borgHelperWWW `_repo_is_remote` :
`_REPO_SSH_RE`/`_REPO_SCP_RE` calquées sur `borg/helpers/parseformat.py` (ssh_re, scp_re avec hôte), `::`/`%`/contrôles refusés.
**Erreurs SQLite des lecteurs (1.0.175, A72)** : `_reader_sqlite_err(e, db_path)` — `no such table`/`no such column`
silencieux ; autre `sqlite3.Error` -> `[ERREUR] SQLite error (<base>): <e>`, une fois par base et par processus
(`_SQLITE_ERR_SEEN`). Appelée par `get_archive_measures`, `get_archive_chart`, `get_repo_stats`, `_diff_stats_for_nick`,
`_is_index_empty` (vraie erreur -> son message « SQLite error … », affiché par les 7 appelants à la place d'« Index vide » ; texte
`[ERREUR]`, `-j` `{'error'}`), IdxTop/DiffTop (exclus), lecture du cache de `cacheJsonBoexWithLM` (table absente silencieuse),
et depuis 1.0.200 (story 78, D137, décision de l'utilisateur), par `_cost_reader_err(e, db_path, key)` — base disparue au
moment de l'erreur (`_file_gone` : supprimée après l'ouverture, fantôme jeté par une bascule) -> muet et non compté (règle
D116), sinon `_reader_sqlite_err` ; seuls ces cinq lecteurs et les trois `ensure_*_db` suivent cette règle, les autres lecteurs
disent encore « disk I/O error » (report différé) — les lecteurs « coût seulement » : `is_archive_snapshot_indexed` (None =
inconnu sur une vraie erreur, comme `is_diff_pair_indexed` 1.0.176 ; False : base absente, table absente, base disparue ;
`indexsnap` saute alors le snapshot, refait à un Index suivant, code 1, sans rien supprimer ni lancer borg — avant : False,
lignes `archive_snapshot` valides supprimées sur un délai de verrou), `_refresh_chart_stats` et
`_index_tranche` (`existing`/`have` vides : `borg info` refaits), `_build_state` (None), `_db_meta_value` (None) : connexion
fermée ; `_READER_FAILED` compté : sans effet sur Index/Bkp (hors `_READER_CODE_CMDS`), Status rend 1 (`_n0`, règle
1.0.193 : `db_meta` du fantôme illisible) ; `_db_meta_value` (lu en boucle par borgHelperWWW, `_status_one` en processus
pour `/access`) a sa propre marque `(base, '_db_meta_value')`, levée par `_reader_sqlite_ok` à toute fin d'épisode — lecture
réussie, base absente (`_path_present` : EACCES n'est pas absent), table absente, base disparue : une ligne au journal du
serveur par épisode d'erreur ; RepoHistory,
ArchiveHistory et Status passent par `_db_probe` (illisible ≠ absent). CodecSelfTest : `_pre(fn)` exécute un décor dont dépendent
les contrôles suivants même quand `-f` écarte son contrôle (A74) ; décor en échec (exception ou résultat faux) avec son
contrôle écarté : ligne « DÉCOR EN ÉCHEC <nom> (décor _pre exécuté hors sélection : …) » HORS des totaux (ni OK/FAIL/SKIP, ni
sélection de `-l`), code de sortie 1, même sur une sélection vide (1.0.204, story 83 ; cst la lit comme un échec nommé) ; sous
`-l` (liste seule), aucun décor `_pre` : seul le code commun hors contrôles tourne (bases temporaires listées au README, dans le
dossier du run, retiré à la fin ; `[WARN] … base non chiffrée` possibles).
**Code 1 de borg, lecteurs annexes, Index multi-nicks (1.0.176, story 39)** : `_borg_ok(rb)` — code 0 ou 1 et non `killed` —
seule règle des lectures : `_boex_check_stdout` et `_boex_last_modified` (donc getlastbkp, `_lastbkp_or_stop`, Index, Report,
CacheClean, `_repo_archive_names`, `_cleanup_index_after_prune`, stats d'archive, `_refresh_repo_point`, `_shadow_swap`), indexsnap
(`pf:` incrémental, repli `--format`), `borg diff` de DiffBkp, `borg delete` de DelBkp (code 1 -> suite complète, `sys.exit(0)`) ;
`_borg_warn(nick, cmd, rb, limit=5)` affiche en code 1 chaque ligne d'avertissement (`_borg_err_lines`, texte et JSON
WARNING/ERROR/CRITICAL) en `[WARN] nick: cmd : …`, aussi pour `_run_diff` (paire gardée), `cacheJsonBoexWithLM` (info des
archives de Report, code 1 jamais mis en cache muet) et Prune (`borg prune` réel et `--dry-run` passent `--log-json` : liste et
stats en INFO, jamais en `[WARN]` ; prune/compact en code 1 -> Prune réussi, `exitcode` 0). `borg diff` de DiffBkp et repli
`--format` d'indexsnap : code 1 sans sortie = échec (borg tué par SIGTERM). Restore, ListPerms, Mount, Key, Init, Umount, Login
gardent leur règle (code de borg). Écrivains de paires (`store_diff_entries`, `_index_diffs`) : `INSERT OR IGNORE` de
`diff_indexed_pairs` d'abord, lignes de `diff_index` seulement si `rowcount==1` (même transaction : deux écrivains concurrents
ne doublent plus les lignes). Bkp : `create_mute_fail` — code de `create` hors 0/1, négatif
ou tué sans enregistrement ERROR/CRITICAL -> `newretC=2` + `[ERREUR] _borg_fail_msg('borg create', _rb_errmsg)` (avant : 0,
« success »). borgHelperWWW `_latest_archive` : code 1 accepté, avertissement sur stderr du serveur. Lecteurs : `_sqlite_missing(e)`
(table/colonne absente) partagé ; `is_diff_pair_indexed`/`diff_pair_has_sizes` rendent `None` sur une vraie erreur (marquée) —
DiffBkp s'arrête (code 2, aucun borg), `_index_select_pairs` saute la paire ; purge des paires en échec -> paires retirées de
`pairs_todo` (diff_index sans UNIQUE : une paire réinsérée doublait ses lignes, mesuré). `last_archive_stat`,
`list_pending_bkp_status(_start)` (watcher) : `_reader_sqlite_err(e, base, clé)` + `_reader_sqlite_ok(clé)`, clé = (base, lecteur)
(marque levée après une lecture réussie DU MÊME lecteur : une ligne par épisode dans un worker long) ; `_find_last_archive_with_file`, IdxTop/DiffTop (`_reader_sqlite_line` en texte : ligne
`[ERREUR]` pour une vraie erreur pas encore dite, sinon la ligne d'avant — jamais vide ; `-j` : JSON + `_reader_sqlite_err`),
RepoHistory (`no such table` seulement -> `rows: []`) et ArchiveHistory `-j` marqués (1.0.193, story 68, D138 : ArchiveHistory
`no such table` sur `archive_stats` -> `rows` sans archive vivante, la suite — mesures, comptes, lignes figées d'`archive_chart`
— inchangée, code 0 ; `no such column` : `{'error'}` comme avant). Dispatch Index : plusieurs nicks -> exception,
`SystemExit` (sauf 130) ou erreur de base d'un nick enregistrée (`_record_index_last`), message par `_nick_stop_msg` (texte d'un
`sys.exit(str)` affiché), code = le pire (`_exit_code`), nick suivant ; un seul nick : relancée (inchangé). Exception imprévue
(ni base ni schéma) d'un nick, Index et Bkp multi-nicks : `_sentry_capture(e, nick)` (`capture_exception`, étiquette nick, si
Sentry est initialisé). `_borg_extract_args` : `--numeric-ids`.
**Codes de sortie hérités (1.0.195 / WWW 1.31.11, story 72, D134/D142)** : environnement de borg construit par UNE fonction,
`_borg_child_env(cfg, force=None)` — clés borg du rc (`_BORG_RC_ENV_KEYS`), puis `force` (forceEnv de boex), puis PATH (`os.defpath`
si absent ou vide, jamais le dossier courant), LC_ALL et `_BORG_EXIT_CODES_ENV` (`BORG_EXIT_CODES=legacy`) — pour `boex`, `_index_diffs` et `_bkp_server_version`.
`boex` avec `preBorg` (Bkp `SSH_REMFO`, borg distant) : commande `list(preBorg) + [BORG_EXE] + arg` (copie : la liste de
l'appelant n'est plus modifiée), sans préfixe (décision de l'utilisateur : une clé à commande forcée « borg … » la refuserait,
`sudo` env_reset la retirerait) — le borg distant ne reçoit la variable que par `SendEnv BORG_*`, si son sshd l'accepte
(`AcceptEnv`) ; un environnement distant qui force `modern` reste hors couverture. 1.0.213 : ce mode est le défaut de `SSH_ENV`
(voir « SSH_ENV » ci-dessous). Sonde de version en ssh direct : la
variable atteint le client ssh local, jamais le `borg --version` distant (code 0 dans les deux modes). borgHelperWWW `_borg_env`
(copie de `os.environ` + clés borg du rc, utilisé par `_latest_archive` et les deux routes `/download/*`) la force aussi. Les
lectures (`_borg_ok`, `_borg_warn`, `create_mute_fail`, `_borg_stream`, `_latest_archive`) restent en convention 1.2 : borg 1.4
avec `BORG_EXIT_CODES=modern` (avertissements 100-127, erreurs 3-99 ; mesuré sur 1.4.5 : « never matched » 101, archive absente
31 ; variable absente = hérités) y donne un échec pour un avertissement et un 502 pour un chemin introuvable ; borg 1.2 ignore la
variable. Exposition réelle avant 1.0.195 : borgHelperWWW seul (`_borg_env` copiait un `modern` posé sur le service, mesuré) ;
la CLI construit l'environnement de zéro — sa part est défensive (wrapper `BORG_EXE`, environnement distant). Non couvert :
wrapper `BORG_EXE` qui force `modern` après coup. Harnais : le borg factice de `_bf_env` note la variable reçue (`exitcodes`) ;
son fichier `b14` est une SENTINELLE de « legacy reçu » (codes modernes seulement si la variable vaut `modern` ou est
absente ; toute autre valeur — `legacy`, `Legacy`, vide — : hérités), pas un modèle de borg 1.4 ; le borg factice du push selftest suit le vrai (absente = legacy) ; `_rb_env` pose
`legacy` (borg réel des contrôles).
**SSH_ENV — variables BORG_* d'un Bkp tiré (1.0.213, story 115, décisions de l'utilisateur du 2026-11-09 ; revue 1 rows 1-7)** :
clé du rc `SSH_ENV` (nom sensible à la casse : `optionxform=str`, comme toute clé), lue par `_ssh_env_mode(cfg)` (absente ou vide :
`sendenv` ; `sendenv`/`commande`, casse et espaces de la VALEUR ignorés ; autre : `ValueError`, texte sans secret ; « % » mal formé :
`_RcValueError`). Seuls lanceurs de borg distant : `backup()` -> `boex(…, preBorg=…)` (inventaire : aucun autre appelant de `boex`
avec `preBorg`, borgHelperWWW n'en a pas ; `_bkp_server_version` avec preBorg lance `BORG_REMOTE_PATH --version` LOCALEMENT, cible du
tunnel = cette machine, jamais par ssh : non concernée ; le df par ssh de `_storage_measure` ne lance pas borg). `backup()` lit
`SSH_ENV` UNE fois, seulement pour un Bkp tiré (1.0.213 : `SSH_REMFO` non vide ; 1.0.218 : `_bkp_pull_mode` non `None`, `BKP_PULL =
direct` compris — même prédicat que `preBorg`) : `sendenv` -> `preBorg =
['ssh','-o','SendEnv BORG_*', …]` (octet pour octet comme 1.0.212) ; `commande` -> `['ssh','-T', …]` (`-T` : jamais de pty, même
avec `RequestTTY force` dans ssh_config — un pty renverrait la passphrase en écho sur stdout). Il transmet sa décision à `boex`
(`sshEnv=ssh_env`) : `boex` ne relit `SSH_ENV` dans le rc que si `sshEnv` est `None` (appelant direct) — avant la revue, un rc
modifié pendant `wait_index_idle`/le rapprochement donnait un ssh sans SendEnv ni préfixe, ou une `ValueError` hors refus propre ;
`sshEnv` hors de `_SSH_ENV_MODES` : `ValueError`. Refus, dans le `try` après `store_bkp_status_start` (comme `BORG_ROOTBKP`
illisible : après l'attente d'un Index et `_reconcile_killed_bkp`, qui peut lancer un `borg list` local — « rien lancé » = ni ssh
ni `borg create`, limite acceptée, revue 1 row 7), AVANT tout ssh : `SSH_ENV` inconnue, ou `commande` avec une passphrase refusée
par `_ssh_env_pw_err` (saut de ligne : `_SSH_ENV_PW_NL` ; non encodable en UTF-8, surrogates de `-P`/`BORGHELPERC_RUNTIME_PASSPHRASE` :
`_SSH_ENV_PW_ENC` — sinon `UnicodeEncodeError` dans `communicate` APRÈS le `Popen`, ssh orphelin) -> `[ERREUR] <nick>: <texte> — rien
lancé`, `bkp_status` « error », `sentry_alert('bkp_error', …)` (texte sans la passphrase), `sys.exit(2)`. `boex` : `by_cmd = preBorg
is not None and (sshEnv or _ssh_env_mode(cfg))=='commande'` (borg LOCAL d'un nick en `commande` : inchangé, passphrase par
l'environnement) ; alors `_ssh_env_prefix(varfut)` -> (préfixe, entrée) : mêmes refus (`_ssh_env_pw_err` -> `ValueError`) ; préfixe
`[IFS= read -r BORG_PASSPHRASE || exit 2; export BORG_PASSPHRASE; ]exec env BORG_X=<shlex.quote(valeur)> …` (`|| exit 2` : entrée à
EOF — `StdinNull`, interruption — jamais une passphrase vide exportée, borg non lancé ; chaque `BORG_*` de l'environnement construit
par `_borg_child_env` — exactement ce qu'enverrait `SendEnv BORG_*` —, noms triés, nom conforme à `BORG_[A-Za-z0-9_]*`, sauf
`BORG_PASSPHRASE`), entrée = passphrase + `\n` si `BORG_PASSPHRASE` est présente (même vide), sinon `None` (pas de `read`).
Commande : `preBorg + [préfixe, BORG_EXE] + arg` — préfixe en UN élément, `BORG_EXE` et les arguments en éléments séparés comme
en `sendenv` (écart à la spec accepté en revue 1) : ssh joint ses arguments par une espace, le shell du compte distant reçoit la
même chaîne qu'en un seul élément, et `create` reste un élément de l'argv du ssh local (`_proc_create_run`/`run_create_alive`
reconnaissent toujours un Bkp tiré vivant par l'argv et `BORGHELPER_BKP_RUN` de l'environ, comme en `sendenv`). Conséquence : les
valeurs `BORG_*` autres que la passphrase (`BORG_REPO`, `BORG_RSH`, `BORG_KEY_FILE`…) sont dans l'argv, lisible par tous
(`/proc/*/cmdline`, ici et sur le serveur sauvegardé) — dit dans README. Environnement du ssh local : `varfut` sans les `BORG_*`
(`BORGHELPER_BKP_RUN`/`_PID`, PATH, LC_ALL gardés). Entrée : `communicate(input=inp)` ; la passphrase est écrite et l'entrée
fermée dès ce premier appel. La boucle d'arrêt prioritaire (`self._stop` posé) repasse `inp=None` après un délai
(`communicate` refuse une entrée après le premier appel, ValueError) : branche INATTEIGNABLE aujourd'hui — `_stop` n'est posé que
par l'Index et le rapprochement, jamais pendant le `borg create` d'un Bkp, seul lanceur en `commande` — gardée pour un futur
appelant arrêtable, sans contrôle qui la couvre. Trace `-d` : `BORG_PASSPHRASE` affichée `***` dans tous les modes depuis 1.0.215
(« Trace -d sans secret » ci-dessous ; en 1.0.213-1.0.214, masquée en `commande` seulement). Arguments de borg inchangés (déjà écrits pour le shell distant : `--comment` cité,
`BORG_ROOTBKP` tel quel). Limites (README) : shell distant POSIX et non restreint (`rbash` interdit `exec`) ; clé à commande forcée
(préfixe jamais exécuté) ; `sudo` dans `BORG_EXE` (env_reset retire les `BORG_*`, comme en `sendenv`) ; `BORG_EXE` dont le premier
mot contient `=` (pris par `env` pour une affectation). Contrôle « SSH_ENV : Bkp tiré… » (relais `ssh` par PATH qui exécute la
commande distante par `sh -c` sans `BORG_*`, entrée à EOF sur demande ; borg factice ; décision transmise à `boex` relevée ; gardes
de `boex` appelées directement ; borg local d'un nick en `commande` ; `SSH_ENV` dans `[DEFAULT]` ; `autre` sans `SSH_REMFO`) ;
mesure vrai borg (dépôt repokey, passphrase à caractères spéciaux, relais) : `work/s115/mesure_reel.out`, `mesure_reel2.out`
(après la revue 1).

**Bkp tiré : BORG_REPO et BORG_RSH du client construits (1.0.216, story 117, décisions de l'utilisateur des 2026-11-09 et
2026-11-11)** : `_bkp_pull_env(cfg,nick)` — `None` (inactive : `SSH_REPO_USER` ou `SSH_REMFO` absente du rc, ou `SSH_REPO` /
`BORG_RSH` présente — décidé sur `cfg.keys()` AVANT toute lecture de valeur, un `%` mal formé d'un nick inactif ne lève rien ;
puis `SSH_REMFO` ou `SSH_REPO_USER` vide), sinon `({'BORG_REPO','BORG_RSH'}, None)` ou `(None, texte du refus)`. `backup()` l'appelle
seulement si `preBorg` n'est pas `None` (Bkp tiré) ; construite : fusionnée dans `forceEnv` (même chemin que `SSH_REPO` :
`_borg_child_env` -> `SendEnv BORG_*`, ou préfixe `exec env` de `SSH_ENV = commande`) ET, en `sendenv`, passée à `boex(cmdEnv=…)`,
qui insère `exec env BORG_REPO=<shlex.quote> BORG_RSH=<shlex.quote>` (noms triés) comme élément de l'argv du ssh local juste avant
`<BORG_EXE>` (décision de l'utilisateur, revue 1 row 1 : un `AcceptEnv` sans `BORG_RSH` ou un `export` du shell du client ne
peuvent plus les perdre ; `create` reste un élément de l'argv pour `run_create_alive` ; `cmdEnv=None` -> argv de 1.0.215) ; en
`commande`, déjà dans le préfixe. Revue 2 row 20 : de plus `create[3:3]=['--rsh',shlex.quote(BORG_RSH)]` (après `--comment <run>`,
que `_proc_create_run` exige juste après `create` ; cité : le shell distant redécoupe) — un argument survit à `BORG_EXE = sudo
borg` (env_reset ; mesuré : `work/s117/mesure3.out`, borg 1.2.6) et à une commande forcée qui ne relance que `borg …` (déduit, non
mesuré). Refus : rejoint `ssh_env_err` (même bloc que `SSH_ENV` : `[ERREUR] <nick>: <texte> — rien lancé`,
`bkp_status` « error », Sentry `bkp_error`, code 2, avant tout ssh) ; refus connu AVANT `getlastbkp` (`pull_err` ou `ssh_env_err` de
la lecture de `SSH_ENV`) : `archive_old` n'est pas cherché, aucun `borg list` (revue 1 row 4 ; `_reconcile_killed_bkp` reste avant le
refus : bkp_status inchangé). Valeur à `%` mal formée : `_RcValueError` (comme `_ssh_env_mode`). Construction :
- `BORG_REPO = ssh://<user>@<hôte>:<int(port écouté)><chemin>` ; port de `_remfo_target` revérifié `[0-9]+` ASCII et 1..65535
  (revue 1 row 3 : `isdigit` accepte `²` et la pleine chasse -> `ValueError` hors du `try`), port de la cible aussi (revue 2 row 28) ; hôte par le même découpage (`:` hors
  crochets) : 4 champs -> adresse d'écoute ; `_PULL_BIND_ANY` (vide, `*`, `localhost`, casse ignorée) ou `ipaddress` non spécifiée
  (`0.0.0.0`, `::`, `0:…:0`) -> `127.0.0.1` ; autre IP gardée (IPv6 entre crochets) ; IPv6 à zone (`scope_id`) ou texte non IP :
  refus (revue 1 row 11) ; chemin = `BORG_REPO` du serveur (préfixe `file://` retiré) commençant par `/`, ou groupe chemin de
  `_PULL_REPO_SSH_RE` (même forme que `_storage_repo_path`, `/~/…` et `/./…` gardés) ; `{`, `\n` ou `\r` n'importe où dans
  `BORG_REPO` : refus.
  Forme à une barre mesurée (`ssh://u@127.0.0.1:p/abs`, borg 1.2.6) ; la forme `//abs` marche aussi (borg la voit comme un autre
  emplacement : « previously located at »), non retenue.
- `BORG_RSH = shlex.join([...])` (découpé par `shlex.split` dans borg) : `BatchMode=yes`, `StrictHostKeyChecking=yes`,
  `UserKnownHostsFile=/dev/null`, `GlobalKnownHostsFile=/dev/null` (aucun known_hosts lu ni écrit — mesuré ; `UpdateHostKeys`
  inactif quand UserKnownHostsFile est changé, d'après ssh_config(5)), `HostKeyAlias=borghelper-<nick>` (minuscules, hors `[a-z0-9._-]` -> `_` : un
  nom de known_hosts est un motif), `KnownHostsCommand=<texte>` avec `%` doublé (jetons d'OpenSSH, `percent_dollar_expand` des
  arguments 1..n), `[IdentitiesOnly=yes, -i <SSH_REPO_KEY>]`. Le texte est découpé par `argv_split` d'OpenSSH : mots de
  `_ssh_cfg_word` (nus si `[A-Za-z0-9@%+=:,./_-]+`, sinon entre apostrophes ; `\` et `'` échappés, jamais présents en pratique) ;
  commande `/bin/sh -c 'for l do echo "$l"; done' sh '<alias> <type> <base64>' …` — chemin absolu (exigé par ssh), aucune
  barre oblique inverse ni `%` dans le programme, `"$l"` hors de la forme `${…}` développée par ssh ; une ligne par clé.
- Clés (`_pull_hostkeys(cfg,remfo)`) : `SSH_REPO_HOSTKEY` si non vide (découpée à CHAQUE saut de ligne, puis par
  `_PULL_HOSTKEY_SEP` : `,` SUIVIE de `<type> AAAA…` — une `,` de commentaire ne coupe pas ; `AAAA` : longueur du type < 2^8 ;
  mot de commentaire qui commence par `_PULL_KEYWORD_RE` (vrais types OpenSSH : `ssh-(rsa|dss|ed25519|ed448|xmss)`, `ecdsa-sha2-`,
  `sk-(ssh|ecdsa)`, casse ignorée) : refus — revues 2 row 21 et 3 row 34 ; vides ignorés ; chacun par `_pull_hostkey` : `<type>
  <base64>[ commentaire]`, `_pull_key_blob` = type `[a-z0-9][a-z0-9@._-]*` sans `-cert-`, base64 strict ET aller-retour exact,
  blob = au moins 2 chaînes SSH couvrant exactement sa longueur, la première = le type ; un commentaire contenant une autre paire
  `<type> <base64>` cohérente = deux clés sur une ligne : refus ; commentaire retiré — revue 1 row 2) ; sinon cible locale
  (`_remfo_target_local(remfo)`, évaluée seulement dans cette branche — revue 1 row 6 : pas de `getfqdn` non borné quand
  `SSH_REPO_HOSTKEY` est posée ; il reste pour une cible non locale sans clé, différé) : `glob(_PULL_HOSTKEY_GLOB)` trié
  (`/etc/ssh/ssh_host_*_key.pub`, remplacé par un bac dans les contrôles), première ligne (64 Kio au plus) de chaque fichier ;
  un fichier illisible ou mal formé : refus qui nomme ce fichier (revue 3 row 34 ; `_pull_hostkeys` rend alors le texte) ; aucune
  clé : refus `_PULL_HOSTKEY_ERR`. Pourquoi tout ou rien : mesuré (OpenSSH 8.9,
  `work/s117/mesure2.out`), une clé d'hôte d'un type présenté par le sshd mais absente de la liste fait échouer ssh dès qu'une
  autre clé y est (« has changed »), une clé en trop d'un type non présenté est sans effet (`work/s117/mesure.out`, cas 3).
- `SSH_REPO_KEY` avec `%` ou `${` : refus (`${` : même développement d'OpenSSH, déduit ; `%` mesuré : `ssh -i` fait `stat` du chemin littéral à la lecture de l'option puis développe les
  jetons au chargement — `%x` -> « unknown key », `%%x` -> fichier introuvable puis identités par défaut). `-o IdentityFile=` le
  permettrait (découpage `argv_split` à gérer) : non retenu, la story fixe `-i`.
- `SSH_REPO_USER` : `[A-Za-z0-9_][A-Za-z0-9_.-]*` (jamais un argument d'option pour ssh : borg passe `user@hôte` en un mot).
- Aide OpenSSH < 8.5 : `_pull_openssh_old(stderr)` (message d'un enregistrement `--log-json`, ou ligne de texte, contenant
  `bad configuration option: knownhostscommand` sans casse — revue 1 row 10 : pas un « KnownHostsCommand … exited » d'un ≥ 8.5) après un `borg create` en échec (`newretC`) d'un Bkp construit -> `[ERREUR] <nick>:
  _PULL_OPENSSH_HELP`. Forme DÉDUITE : borg relaie le stderr du ssh du client en `WARNING` « Remote: <ligne> » (mesuré avec une
  option inconnue sur 8.9 : « Remote: command-line: line 0: Bad configuration option: knownhostscommandx »,
  `work/s117/old-openssh-sim.txt`) ; aucun OpenSSH < 8.5 disponible pour mesurer `KnownHostsCommand` lui-même.
- Status : `status()` ajoute `bkp_pull` par `_bkp_pull_view(nick)` (rc relu, rien lu sans `SSH_REPO_USER` ; `{'error'}` pour un refus
  ou un `%` mal formé — jamais l'exception, code de sortie inchangé). Pas dans `_status_one` : `/access` (borgHelperWWW) ne lit
  jamais les clés publiques. Ouverture de fichier ajoutée à la liste blanche `_FOG_WL` (`_pull_hostkeys|open`, jamais une base).
- Contrôles : « Bkp tiré : BORG_REPO et BORG_RSH du client construits… » (fonction, attentes en dur ; `_PULL_HOSTKEY_GLOB` affirmé
  en dur et `/etc/ssh` lu sans remplacement comparé à une lecture indépendante), « Bkp tiré construit par le vrai backup()… »
  (relais ssh + borg factice : argv ENTIER et environnement en sendenv (préfixe) / commande, nicks inactifs = 1.0.215 dont
  `SSH_REPO`/`BORG_RSH` dans `[DEFAULT]` seulement, refus dont un sans NOIDX ni `-I` sans aucun borg lancé, aide, Status, trace
  `-d` dans les deux modes), « Bkp tiré construit sur vrai sshd de bac et vrai borg… » (sshd non root, port libre, `PermitUserRC
  no`, ssh du client par relais `-F /dev/null -o UserKnownHostsFile=<bac>/kh_guard` avant les options de BORG_RSH, kh_guard
  affirmé absent ou vide ; relais du pull qui retire BORG_RSH de l'environnement (AcceptEnv restreint) ; `borg serve` à commande
  forcée, BORG_BASE_DIR de bac, sans BORG_RELOCATED_REPO_ACCESS_IS_OK ; dépôt joint par l'URL construite vérifié par
  l'emplacement de la sécurité du borg client et les connexions acceptées du sshd ; clé étrangère et alias sans clé : 255 ; Bkp
  à clé étrangère : échec, aucune archive). Témoin : les trois échouent sur le code 1.0.215 (`work/s117/temoin-run2.log`).

**Bkp tiré : client absent (1.0.217, story 118, décisions de l'utilisateur des 2026-11-09 et 2026-11-11)** : `_pull_ssh_tail(cfg,
opts)` — seule construction de la fin de l'argv du ssh du pull (`-A -o VisualHostKey=no -o StrictHostKeyChecking=accept-new <opts>
<SER_LOGIN>@<SER_NAME> [-i SSH_KEY]`, découpage sur les espaces de 1.0.216 gardé) ; `backup()` passe `_PULL_SSH_OPTS` (`BatchMode=yes`,
`ConnectTimeout=30`, `ServerAliveInterval=30`, `ServerAliveCountMax=6`), la sonde de borgHelperWWW `BatchMode=yes`,
`ConnectTimeout=_PULL_PROBE_CONNECT` (3). Valeurs et messages : `work/s118/messages.md` (OpenSSH 8.9, sshd de bac, espaces de noms
réseau jetables pour les routes, relais TCP pour les coupures).
- Classement : `_ssh_absent_line(lines)` -> dernière ligne si TOUTES les lignes non vides (`strip`) sont « réseau » : dernière =
  `_SSH_ABSENT_LAST` (`ssh: connect to host \S+ port N: <ECONNREFUSED|ETIMEDOUT|EHOSTUNREACH|ENETUNREACH>` en anglais, ou `ssh: Could
  not resolve hostname \S+: <EAI_NONAME|EAI_AGAIN>`) ou paire finale `_SSH_ABSENT_PAIRS` (`kex_exchange_identification: …` + `Connection
  closed|reset by …` ; `Connection timed out during banner exchange` + `Connection to … timed out`) ; lignes d'avant : `_SSH_ABSENT_BEFORE`
  (lignes « réseau », `channel N: open failed: connect failed: …`, `stdio forwarding failed`, `Warning: Permanently added …`) ; tout
  ancré (`re.match` + `\Z`). Sinon None. Message inconnu, clé d'hôte, authentification (aussi d'un saut : sa ligne précède la paire),
  option, `prohibit` (« Permission denied »), « Timeout, server … not responding » : None = échec. Revue 1 row 1 (mesuré R1) :
  paire `closed`/`reset` dont la 2e ligne vise `UNKNOWN port 65535` (`_SSH_ABSENT_PROXY`) -> absent seulement si une ligne de `body`
  est une preuve réseau (`_SSH_ABSENT_EVIDENCE` : ligne `ssh: connect …`/`Could not resolve …` du saut, `channel N: open failed:
  connect failed: …`) ; paire nue (saut silencieux) : None. Revue 2 row 22 (mesuré R22) : paire `… UNKNOWN port 65535 timed out`
  (délai derrière un saut) : absent, sans preuve exigée. `-o LogLevel=ERROR` non posé (mesuré : perd F4, F8 et la dernière ligne
  derrière un saut).
- `_pull_absent(rb)` (résultat boex) : `exitcode == 255`, pas `killed`, aucun élément non texte sur stderr (un enregistrement
  `--log-json` = borg a démarré), sortie vide (lignes blanches tolérées), puis `_ssh_absent_line`. `backup()` l'appelle seulement si
  `preBorg` n'est pas `None` (Bkp tiré), juste après le `boex` du create, AVANT tout calcul de `newretC` : `[ABSENT] <nick>: client
  injoignable (ssh : <ligne>) — Bkp reporté, pas un échec` (printer, stderr ; sous `-d`, les lignes de ssh d'abord),
  `store_bkp_status_finish(…,'absent')` (False -> `[WARN] … fin « absent » non enregistrée …`, revue 1 row 12), `sys.exit(1)` — donc ni `create_mute_fail`, ni Sentry `bkp_error`, ni archive/mesures, ni
  Index (pris seulement si `newretC == 0` et une sortie), ni `_space()` (mesure de place), ni JSON ; `index-pending` jamais touché ;
  le `finally` rend `priority.lock`, le filet `store_bkp_status_safety_net` ne voit plus la ligne (fermée) et le marqueur est retiré.
  Limite : si l'écriture de `absent` échoue (SQLite), le filet ferme la ligne en `error` (push d'échec du watcher) — comme une fin
  normale dont l'écriture échoue. `Bkp -n ALL` : inchangé (le pire des codes ; absent = 1).
- `BorgHelperDB.last_bkp_absent(nick)` : dernière ligne FINIE parmi `success|error|absent` (`finished_at` puis `rowid`), rendue
  seulement si `absent` ; jamais de création, lecture impossible -> None. `_bkp_absent_view` -> `{attempted_at: started_at}` ;
  `_status_one` -> `bkp_absent` (aussi `null` dans la ligne d'erreur de `status()`) ; `_status_print_one` ; Report :
  `_bkp_absent_mark` (jumelles report/report_offline : lignes ordinaires, « aucune archive », dépôt vide de `report`) — `reste`
  suffixé, `-j` `client_absent`, jamais d'alerte ni de code.
- Sonde (borgHelperWWW) : `_is_pull(cfg)` (SSH_REMFO non vide, règle de `backup()` ; 1.0.218 : `_bkp_pull_mode`, direct compris), `_pull_probe_argv(cfg)` (`ssh` + tail +
  `true`), `_pull_probe(cfg, wait=_PULL_PROBE_WAIT)` : `Popen` en session propre, entrée fermée, environnement `PATH` + `LC_ALL`,
  délai -> `killpg(SIGKILL)` + `inconnu` ; code ≠ 255 -> `joignable` ; 255 -> `absent` si `_ssh_absent_line`, sinon `inconnu` (revue 3
  row 34, décision de l'utilisateur : dernière ligne `Connection to UNKNOWN port 65535 timed out` (_SSH_PROBE_PROXY_TIMEOUT) -> `inconnu`
  pour la sonde seulement) ;
  `KeyError` (SER_LOGIN/SER_NAME) ou rc illisible -> `inconnu`, ssh jamais lancé. borgHelperWWW : `_pull_probe_cached` (dict
  `_PULL_PROBES` nick -> (monotonic, résultat), `_PULL_PROBE_TTL` 30 s, un verrou par nick : la 2e requête attend la 1re puis lit
  son résultat) ; route `GET /bkp/probe` (`_ROUTE_LEVELS` 2, `_ROUTE_OPS` `bkp`) ; `/access` `bkp_pull`. Revue 1 : `_pull_probe_ttl`
  (« inconnu » sur 255 : `_PULL_PROBE_TTL_AUTH` = 600 s — anti-bannissement), verrou attendu `_PULL_PROBE_WAIT`+6 s au plus (sinon
  « inconnu » sans sonde), `message` rendu pour `absent` seulement, `DEFAULT` et toute section `_…` (revue 2 row 31) -> 404, tag
  `mutation`. Cache et verrous par processus (`--workers N` : jusqu'à N sondes). `_check_overdue` : sans archive,
  `BorgHelperDB.first_bkp_absent` (MIN `started_at` des lignes 'absent', UTC ; None dès qu'un `success` existe — revue 2 row 23) sert
  de « dernière » date (clé de réservation « (aucune archive : client absent) »), charge `no_backup` et Sentry « Aucune sauvegarde —
  <nick> : client absent depuis X h » (revue 2 row 25 ; service worker SW 1.5.0).

Lecteurs de `bkp_status.result` (inventaire de la story 118 ; « absent » jamais lu comme `error` par défaut ni comme succès) :

| Lecteur | Lecture | Avant 1.0.217 | Avec `absent` |
|---|---|---|---|
| `_BKP_OPEN_WHERE` (Status, `/access`, BkpReconcile, `open_bkp_runs`, `get_running_bkp_status`, `bkp_running_state`) | ligne ouverte = `finished_at IS NULL` sans Bkp plus récent en `success` | — | ligne absente fermée : jamais ouverte ; un absent n'efface pas une ligne tuée plus ancienne (comme `error`) |
| `store_bkp_status_safety_net` | `finished_at IS NULL` seulement | — | ligne déjà fermée : intacte |
| `previous_bkp_status` (Report pendant un Bkp) | `failed = result=='error'` ou jamais fini et marqueur mort | — | revue 1 row 11 : lignes 'absent' SAUTÉES (`result IS NOT 'absent'`) — jamais « le précédent », un échec d'avant reste vu |
| `bkp_status_open` (`_bkp_live`, orphelin de Report) | `finished_at IS NULL` | — | ligne absente jamais ouverte |
| `first_bkp_absent` (nouveau, `_check_overdue` de WWW) | MIN `started_at` des 'absent', None dès qu'un `success` existe (revue 2 row 23) | — | retard d'un nick sans aucun Bkp réussi (`no_backup`) |
| Versions mélangées : borgHelperWWW < 1.35.0 | `kind='error'` pour tout non-succès | — | push « échec » pour un absent : mettre à jour WWW avec borgHelper |
| `list_pending_bkp_status` + watcher `_bkp_status_watcher_pass_1` (WWW) | `result` de la ligne finie, `_send_bkp_push(end, result)` (`kind='error'` pour tout non-succès) | push « échec » pour tout non-succès | `absent` : réclamée (CAS), journal « result=absent (client absent) — aucune notification », AUCUN push ni Sentry |
| `_send_bkp_push` (WWW) | `kind` = success si `result=='success'`, sinon error | — | `end` + `absent` : retour immédiat (défense : jamais un push « échec ») |
| `_reconcile_interrupted` / `_reconcile_claim_error` (WWW, BkpReconcile) | lignes ouvertes seulement | — | jamais une ligne absente |
| `_check_overdue` (WWW) | dernière archive (`archive_stats`), pas `result` | — | seule alerte d'un client longtemps absent ; sans archive : 1re tentative absente (revue 1 row 4) |
| `last_bkp_status` -> `/access bkp_last` -> UI `pollAccess` | `run_id`, `finished_at` (le `result` n'est pas lu par l'UI) | — | fin comme une autre : suivi du ▶ Backup terminé, carte rechargée |
| `last_bkp_absent` (nouveau : Status, Report) | dernière fin parmi `success|error|absent` | — | « client absent » tant qu'aucune fin succès/échec plus récente |
| Rétention (`store_bkp_status_start` : `DELETE … started_at <`) | aucune | — | inchangée |
| Copie vers `history.db` (`INSERT OR IGNORE` de la migration 1.0.139/1.0.201) | colonnes copiées telles quelles | — | `absent` copié tel quel |
| `close_bkp_status_reconciled` | `finished_at IS NULL` seulement | — | jamais une ligne absente |
| `bkp_status_notified`, `claim_bkp_status(_start)`, `list_pending_bkp_status_start` | `notified_at`, `start_notified_at` | — | inchangés (le début d'un Bkp absent est notifié comme tout début) |

**Bkp tiré : BKP_PULL, mode direct sans tunnel (1.0.218, story 119, décisions de l'utilisateur des 2026-11-09 — Q7 — et
2026-11-11)** : `_bkp_pull_mode(cfg)` -> `(mode, refus)`, seule règle « Bkp tiré ? » de `backup()` et de `_is_pull` (sonde et
`/access` de borgHelperWWW). `BKP_PULL` absente ou vide : `('tunnel' si 'SSH_REMFO' in cfg.keys() and len(cfg['SSH_REMFO'])>0
sinon None, None)` — l'expression d'avant, lecture brute de `SSH_REMFO` (erreur d'interpolation telle quelle, comme avant) ;
posée (casse, espaces ignorés) : `tunnel` exige `SSH_REMFO` non vide, `direct` exige `SSH_REMFO` vide/absente et `SSH_REPO` non
vide, autre valeur refusée ; « % » mal formé dans `BKP_PULL` (ou `SSH_REMFO`/`SSH_REPO` lues pour elle) : `_RcValueError`.
- `backup()` : `pull_mode, mode_err = _bkp_pull_mode(cfg)` avant tout ; `SSH_ENV` lue si `pull_mode` n'est pas `None` (avant :
  `SSH_REMFO` non vide — même valeur sans `BKP_PULL`) ; `-R <SSH_REMFO>` ajouté si `SSH_REMFO` est dans le rc ET `pull_mode !=
  'direct'` (sans `BKP_PULL` : la condition d'avant) ; `_pull_ssh_tail` toujours (KeyError `SER_LOGIN`/`SER_NAME` comme avant) ;
  `preBorg = None` si `pull_mode is None` (avant : `SSH_REMFO` absente ou vide — même valeur sans `BKP_PULL`). Construction :
  `_bkp_pull_env` (117) en `tunnel`, `_bkp_direct_env` en `direct` ; résultat fusionné dans `forceEnv` et passé en `cmdEnv`
  (sendenv) par le même chemin ; `pull_rsh` (BORG_RSH construit, ou du rc en direct) -> `--rsh` ; `pull_khc` (construit seulement :
  jamais le BORG_RSH du rc ; en direct : `SSH_REPO_HOSTKEY` non vide) -> aide OpenSSH < 8.5 ; `pull_warns` (3e valeur de
  `_bkp_direct_env`, 1.0.233) imprimés en `[WARN]` après les refus ; direct avec `SSH_REPO` chemin local (`_secret_form` ET
  `_ssh_repo_host` None) -> `[WARN]` aussi. `_bkp_pull_mode` (revue 1) : clé `k != 'BKP_PULL'` avec `k.upper() == 'BKP_PULL'` dans `cfg.keys()`
  (section ou [DEFAULT], optionxform=str) -> refus nommant la clé, avant toute lecture de valeur ; valeur refusée citée avec ses
  caractères de contrôle remplacés par une espace (une ligne). Refus : `mode_err or ssh_env_err
  or pull_err`, même bloc que 115/117 (après `wait_index_idle` et le rapprochement d'un Bkp tué — `_reconcile_killed_bkp` peut lancer
  un `borg list` s'il reste une ligne de Bkp tué ouverte —, avant tout ssh et tout `borg create` ; `getlastbkp` sauté) ; ordre `mode_err` / `ssh_env_err` STRUCTUREL : `mode_err` posé implique `pull_mode` None, donc `_ssh_env_mode` jamais appelée et `ssh_env_err` None — l'ordre de l'expression est inobservable (sous-cas `rpe` gardé en non-régression).
- `_bkp_direct_env(cfg, nick)` -> `({'BORG_REPO': cfg['SSH_REPO'] [, 'BORG_RSH']}, None, avertissements)` ou `(None, refus, [])`
  (1.0.233, story 134 : 3e valeur = textes `[WARN]` sans préfixe que `backup()` imprime ; avant : couple, avec refus pour `SSH_REPO` à
  identifiants et pour `BORG_RSH` + `SSH_REPO_HOSTKEY`), dans l'ordre : `{` ou
  caractère de contrôle dans `SSH_REPO` -> refus (comme la 117) ; `_secret_form(SSH_REPO)` non `None` (identifiants, borg 2, schéma
  non ssh, `@`/`=` dans le chemin compris) -> avertissement citant le schéma seul (jamais la valeur : elle irait dans l'argv, `ps`),
  PAS un refus ; sans `SSH_REPO_HOSTKEY` : `BORG_RSH` du rc non vide (nick ou [DEFAULT] ; vide
  = absente) -> rendu tel quel (revue 1, décision de
  l'utilisateur : préfixe `exec env` et `--rsh` comme le construit) ; `SSH_REPO_HOSTKEY` non vide -> gagne, même avec un `BORG_RSH` du rc
  (avertissement « ignoré pour le Bkp tiré » ; lu BRUT, `cfg.get('BORG_RSH',raw=True)` : un « % » mal formé d'une valeur ignorée ne refuse rien ici ; l'environnement du borg le reçoit déjà écrasé : `_borg_child_env` fait `env.update(force)`) ; `SSH_REPO_KEY` (« % »,
  « ${ » : refus 117), `_pull_hostkeys(cfg, '')` (clés de `SSH_REPO_HOSTKEY` seulement ; `None`/vide -> `_DIRECT_HOSTKEY_ERR`),
  `_pull_rsh(nick, keys, key)` (construction de la 117, extraite de `_bkp_pull_env` à l'identique) ; sinon aucun `BORG_RSH` (config
  ssh du client — pas de TOFU ajouté). `BORG_REPO` toujours en `cmdEnv` : préfixe `exec env BORG_REPO=…` en `sendenv` aussi (comme
  la 117), et dans l'environnement du ssh local (SendEnv) ; en `commande`, dans le préfixe `_ssh_env_prefix` (via `forceEnv`).
- `_bkp_server_version(…, direct=False)` : `preBorg` et `direct` -> `(None, "Bkp tiré direct (BKP_PULL = direct, sans tunnel) : borg
  du dépôt joint par le client, version non mesurable d'ici")`, rien lancé (`[WARN]` de `backup()`).
- `_bkp_pull_view` (Status) : `BKP_PULL` non vide, ou clé de même majuscule d'une autre casse, seulement — refus -> `{error}` ;
  `BORG_REPO` d'une forme à identifiants ou non ssh : son schéma seul (1.0.233) ; `SSH_REPO_HOSTKEY` posée : `rsh` = `construit` même
  avec un `BORG_RSH` du rc, `ignored` = `['BORG_RSH']` (décision 5 ; ligne texte existante + « BORG_RSH du rc ignoré (SSH_REPO_HOSTKEY posée) »),
  et `SSH_REPO_KEY` n'est plus « ignorée » ;
  ['SSH_REPO_KEY']]}` (valeur d'un `BORG_RSH` du rc jamais rendue ; `ignored` : `SSH_REPO_KEY` posée sans `SSH_REPO_HOSTKEY`) ;
  tunnel -> vue 117. Sans `BKP_PULL` : inchangé.
- Masquage (1.0.233, décision 4) : `_bkp_direct_env` enregistre (`_repo_secret_note`) la valeur de `SSH_REPO` à identifiants ou non ssh
  (`_secret_form` non `None`) et son mot de passe seul — userinfo d'URL, `:xxx@`, `secret=…` ; brut, percent-décodé (hexadécimal aussi en minuscules), identifiants lus jusqu'au dernier « @ » (mot de passe à « / » non encodé que borg réécrit), cité (`shlex`, repr,
  json, `urllib.parse.quote`) ; au moins 3 caractères — dans `_REPO_SECRETS` (texte -> schéma). `_secret_scrub` (le plus long d'abord) est appelé
  aux seuls points de sortie : `printer`, `_print_borg_stderr` (via `dm`), `_dbg_mask`, l'impression du JSON du Bkp (objet nettoyé avant `json.dumps`, valeurs textuelles seulement : un mot de passe numérique ne casse pas les nombres), `sentry_alert` (message et
  extra) et `_sentry_scrub_text`. Le registre n'est jamais vidé en production (processus court) ; l'argv du ssh et `forceEnv` gardent la
  valeur. `bkp_status` ne stocke aucun texte. Contrôle : borg factice qui cite le dépôt (texte, WARNING, ERROR, `repository.location`). direct -> `{mode, BORG_REPO, BORG_RSH (construit ou None), rsh: construit|rc|client[, ignored:
- `_borg_runs_elsewhere` : inchangé (K2 de l'étude, docstring) — `SSH_REPO` seul reste « ailleurs » bien que `backup()` lance borg
  ICI : côté prudent, le dépôt écrit au Bkp n'est pas `BORG_REPO` ; `direct` exige `SSH_REPO`, donc « ailleurs » aussi
  (`_repo_local_path` None : BkpReconcile « non vérifiable », Storage sans df local).
- Inventaire des tests « SSH_REMFO non vide » (`grep -n SSH_REMFO`, borgHelper et borgHelperWWW, code hors contrôles) :

| Site | Rôle | Concerné par `direct` | Raison |
|---|---|---|---|
| `backup()` : `SSH_ENV`, `-R`, `preBorg` | mode du Bkp | oui — `_bkp_pull_mode` | seul lanceur de borg distant |
| `_is_pull` | sonde WWW, `/access bkp_pull` | oui — `_bkp_pull_mode` | un nick direct est tiré (client à sonder) |
| `_bkp_pull_env` (117) | construction tunnel | non (appelée en `tunnel` seulement) | `direct` exige `SSH_REPO` : la 117 serait inactive de toute façon |
| `_bkp_server_version` | version côté serveur | oui — `direct=` | aucun tunnel : non mesurable d'ici |
| `_borg_runs_elsewhere` (`_repo_local_path`, `_storage_of`) | verrou local, df | non (réponse déjà « ailleurs ») | `SSH_REPO` posé en `direct` |
| `_storage_of` (tunnel : `SSH_REMFO` + port de `BORG_REPO`) | étiquette de stockage | non | `BORG_REPO` du serveur, pas de tunnel en `direct` |
| `_remfo_target(_local)` | cible du tunnel | non | appelées pour `SSH_REMFO` seulement |
| `_argv_bkp_run` (docstring) | run d'un argv | non (commentaire cité en `direct` aussi : None) | `preBorg` posé -> commentaire cité, comme le tunnel |
| aides `-H Bkp` / `Storage` | texte | `Bkp` : oui (2 lignes) ; `Storage` : non | |
| borgHelperWWW `/access` (`bkp_pull`), `GET /bkp/probe` | via `_is_pull` | oui, sans changement de code | importent `_is_pull` ; textes de la description OpenAPI de `/bkp/probe` et du commentaire de `/access` disent encore « SSH_REMFO » (non modifiés : borgHelperWWW inchangé) |
| borgHelperWWW contrôles (`pt`, `pv`, `pn`… l. ~8692) | `/access bkp_pull` | non | rc sans `BKP_PULL` : réponse inchangée |

- Contrôles : « BKP_PULL par le vrai backup()… (story 119) » (relais `ssh`, borg factice, argv ENTIERS en dur : direct sendenv /
  commande / épinglé / `BORG_RSH` du rc / absent, tunnel, refus, sans `BKP_PULL` = 1.0.217, `_is_pull`, Status) et « BKP_PULL direct
  sur vrai sshd de bac et vrai borg… (story 119) » (vrai sshd non root, `borg serve --restrict-to-path`, vrai ssh et borg client :
  4 archives, clé étrangère refusée, jamais de `-R`, known_hosts du bac inchangé, `~/.ssh` au même listing).

**Trace -d sans secret (1.0.215, story 116, décision de l'utilisateur du 2026-11-09)** : seul masquage de la trace, `_dbg_mask(obj)`
(copie : `dict`, `list`, `tuple` récursifs, texte ; autre type tel quel). Clés `_DBG_SECRET_KEYS` (`BORG_PASSPHRASE`,
`BORG_NEW_PASSPHRASE`, `BORG_PASSCOMMAND`, `BORGHELPERC_RUNTIME_PASSPHRASE`) -> `'***'` dans un dict ; dans un texte, chaque forme
(brute, `shlex.quote`, intérieur de `repr` et de `json.dumps` avec et sans `ensure_ascii`) d'une valeur secrète connue -> `***`, les
plus longues d'abord, quelle que soit la longueur (une passphrase courte masque aussi d'autres mots de la trace : préféré à une
fuite), puis `CLÉ=valeur` d'une de ces clés (valeur sans espace ou citée par shlex, `_DBG_KV_RE`) -> `CLÉ=***`. Valeurs connues :
`_DBG_SECRETS`, rempli par `_dbg_note(varfut)` dans `boex` SOUS `debug` seulement, avant toute impression (revue 116 row 2 : sans
`-d`, aucun secret gardé dans la variable globale ; sous `_DBG_LOCK` ; jamais vidé ; la passphrase injectée par
`-P`/`BORGHELPERC_RUNTIME_PASSPHRASE`/`passphrase=` y passe par `cfgread`), plus les clés secrètes de `os.environ` ; les autres
sites (`_print_borg_stderr`, `prep_report`) impriment après un `boex` du même `debug`. Sites :
`boex` (environnement, lignes `CLÉ=valeur`, `+<cwd>`, argv en liste et joint, résultat JSON), `_boex_stream` (résultat),
`_print_borg_stderr` avec `debug` (enregistrements bruts ET lignes affichées, DEBUG de borg compris ; enregistrement sans
`message` masqué avant son `str`, revue row 1 — sans `debug` : sortie inchangée), `prep_report` (`debug>0` : JSON de `borg info`/`list`). Ce que borg reçoit (`varfut`, `commande`, entrée de ssh) et le
résultat rendu par `boex` sont inchangés. Inventaire des autres sorties : les autres `if debug` impriment des noms (nick, archive,
table) ; `printer` n'atteint jamais Sentry (`print` sur stderr, aucune intégration de journalisation) — mais ses lignes texte vont
dans `_PRINT_TAIL`, d'où `_record_index_last` tire le message de `<conf>-<nick>-index-last.json` (lu par `/access`) : masquées à la
source ; borgHelperWWW ne passe jamais `-d`. Limites : identifiants dans l'URL de `BORG_REPO` (`sftp://u:mdp@…`) et valeurs de
`BORG_RSH` (`sshpass -p …`) non masqués (ni dans la trace ni dans l'argv de borg) ; un secret court remplacé partout sous `-d`
déborde de la trace (JSON de Report sur stdout, messages de borg du Bkp, JSON d'erreur par nick de `_stop_text`, message de
`index-last.json`). Limites acceptées (revue 116 row 4, inatteignables ou défense en profondeur) : masquage après le `strip` de `_borg_err_lines` (passphrase à espaces en bout de ligne), secret court qui casse les noms de clés (`_DBG_KV_RE` aveugle ensuite), `KEY="v w"`/`"KEY": "v"`/`KEY: v` non reconnus, secrets chevauchants (1-2 caractères), secret multi-ligne coupé par ligne, coût ×2 de la trace, clé papier dans la trace de `Key -d`, garde AST contournable (`sys.stderr.write`, test sans `debug`, `_dbg_mask(<tout>)`, aucun minimum d'appels), `prep_report` sans contrôle de comportement, `.db` exclus du balayage du contrôle réel. Contrôles : « trace -d : secrets masqués (_dbg_mask)… » (unités, `boex` réel avec borg factice
local, sendenv et en flux, garde de source par AST : sous `if debug…` de ces quatre fonctions, `printer`/`print` n'impriment qu'une
constante ou un appel `_dbg_mask`) et « trace -d sur vrai borg… » (CLI `-d`, vrai borg : Bkp local, Bkp tiré sendenv et commande
par un relais `ssh`, Index, Restore export-tar ; témoin sur le code d'avant : fuites en local, sendenv, Index, Restore —
`work/s116/temoin/`).

**Téléchargements, index_last, sondes lecteur (1.0.177 / WWW 1.30.2 / UI 1.22.1, story 40)** : borgHelperWWW `_borg_stream(request,
cmd, env, what, decoy, path, missing)` remplace `_stream_proc` — stderr de borg lu dans un thread, premier bloc lu AVANT la
réponse : rien et code 1 + `missing` -> 404, rien et code ≥ 2/signal -> 502 (`_rb_errmsg`, leurre remplacé par le chemin
demandé dans chaque ligne AVANT la mise en forme) ; premier bloc = 64 Kio ou la fin : fin atteinte -> code connu avant la réponse (≥ 2 : 502 ; code 1 sans sortie : 404 si « never matched », 502 pour un tar, sinon 200 vide) ; stderr : 200 dernières lignes ; sinon corps ASYNCHRONE (`run_in_threadpool`) qui vérifie le code à la fin : ≥ 2/signal -> `[ERREUR]` + `request.state.stream_aborted` ; client parti (corps annulé) -> borg tué (avant : bloqué sur son tube, zombie). Limite : la coupure n'est visible qu'en HTTP/1.1 (transfert par morceaux) — derrière nginx, `proxy_http_version 1.1` (décision de l'utilisateur, documenté ; mesuré en story 84, D149 : nginx 1.31.7 parle déjà HTTP/1.1 à l'amont sans la directive, coupure vue par le client — curl code 18 ; `proxy_http_version 1.0` forcé : coupure invisible, curl code 0, 8,5 millions d'octets reçus sur 60 millions ; versions antérieures non mesurées — documentation de nginx : 1.0 par défaut avant le changement, version du changement non vérifiée ; `[WARN]` et infobulle du badge disent la cause sans l'attribuer à nginx, 1.31.19 / UI 1.24.2). Le
middleware `_access_log_and_user_guard` enveloppe chaque réponse dans `_AbortableResponse`, qui retient le dernier message de corps
(fin de transfert) quand le drapeau est posé : uvicorn ferme la connexion (« ASGI callable returned without completing
response ») — une exception dans le corps ne suffit pas, BaseHTTPMiddleware (Starlette 0.18) la change en fin normale (mesuré).
`_record_index_last` : `SystemExit` entier -> `_exit_code` (signal N : 256−N, SIGKILL 247), DbKeyError/DbModeError/DbTamperError/DbCodecError -> 2, KeyboardInterrupt -> 130. `history_path(nick, writer)` : écrivain (`_hist(create=True)`) -> sonde de diff.db à 60 s, et jamais marquée faite si la sonde n'aboutit pas (revue : migration sautée, mesures anciennes écrites après une nouvelle) ; `ensure_diff_db(…, probe_wait)`. `db_plain_anomalies` (/access) : sonde 2 s. DiffTop : lectures sans `timeout=60` (jumelle d'IdxTop ; 63 s -> quelques s sous verrou exclusif). Sondes des
chemins lecteur à `_READER_WRITE_WAIT` : `_db_has_schema(path, timeout=60)` (écrivains : 60 s), `ensure_cache_db`/`ensure_diff_db`
/`ensure_history_db` en `create=False`, purge du cache de Report, sondes de RepoHistory/ArchiveHistory/Status (mesuré : 60,3 s ->
2-4 s sous `locking_mode=EXCLUSIVE`). `_rb_errmsg` : CRITICAL lu comme ERROR ; échec (code ≥ 2) sans ERROR ni texte -> « <cmd> failed (code N) — avertissement de borg : <WARNING> » (le code toujours ; code 0/1 inchangé).
**Index vide, arrêt de borg par arbre, erreurs dites (1.0.179 / WWW 1.31.1, story 42)** : `_READER_FAILED` devient un
COMPTEUR (`+=1` ; `_cli_main` le remet à 0) — Search, FileHist, DuIdx (`_duidx_print(failed=)`) et CacheInfo comparent sa valeur
au début et à la fin de leur appel (« … dans les bases lisibles (erreurs ci-dessus). ») ; « Index vide » : `[WARN]` aux 7 sites.
`_kill_tree(ps, sig, known)` : signal à borg et à ses descendants (`_proc_descendants`, ppid de `/proc/<pid>/stat`), rend
{pid: heure de démarrage} (`_proc_start`, champ 22) à repasser au signal suivant — la tête morte au SIGTERM, ses enfants sont
rattachés à init ; un pid n'est visé que si son heure de démarrage est la même (jamais un PID réattribué). Même groupe de
processus : Ctrl-C au terminal inchangé. `boex` sous arrêt demandé : SIGTERM à l'arbre, 5 s, SIGKILL à l'arbre relevé,
`communicate` borné (10 s) ; Ctrl-C : SIGTERM à l'arbre, jusqu'à 5 s pour que la tête ET l'arbre relevé sortent (une tête
morte aussitôt ne coupe plus le délai de l'enfant), SIGKILL à l'arbre relevé (second Ctrl-C : SIGKILL tout de suite), code 130.
`_index_diffs` : moniteur (`trees` par paire) et borg lancé pendant l'arrêt (SIGTERM, 5 s pour la tête et l'arbre, SIGKILL) ; `_run_diff` ne lance
plus borg si l'arrêt est déjà demandé. Vrai borg mesuré : `exec nice borg.wrapped` (chargeur PyInstaller + enfant) — SIGTERM relayé
(1,1 s), SIGINT non (11 s), SIGKILL jamais (enfant survivant, `_MEI` laissé). `_mei_mapped(pids)` : dossiers `_MEI*` mappés par
ces processus (`/proc/<pid>/maps`), relevés AVANT le signal ; `_purge_mei_dirs(dirs)` les retire ensuite s'ils
sont à nous et plus utilisés (`_mei_in_use`), même tout juste extraits — jamais l'extraction d'un autre borg (avant/après par
listing : écarté en revue). Appelants : `_kill_tree` (boex, `_index_diffs`, `_stop_fresh_borg`), `_bkp_server_version` (voir story
43 ci-dessous), borgHelperWWW `_borg_killgrp`/`_borg_reap`, `_run_group`/`_signal_groups` (WWW 1.31.9 ; `_group_pids` du groupe).
1.0.191 (revue story 65) : un chemin n'est retenu que par un composant au nom PyInstaller (`_MEI_NAME` : `_MEI` + 6 caractères
alphanumériques, gabarit `mkdtemp` du chargeur) dont le parent (realpath) est un dossier temporaire DE CE processus
(`_proc_tmpdirs(pid)` : TMPDIR, TEMP, TMP de `/proc/<pid>/environ`, chemins absolus, puis `/tmp`, `/var/tmp`, `/usr/tmp` — l'ordre
de recherche du chargeur ; environ illisible : ces trois seuls) — avant, tout chemin contenant « /_MEI » (maps, cwd, fd) : un `borg
extract` (boex, `/restore` via `_run_group`) qui écrit dans `<dest>/…/_MEIxxx` ou y travaille voyait ce dossier de DONNÉES retiré.
`_purge_mei_dirs` refuse aussi tout nom hors motif (défense), comme les purges par motif `<tmp>/_MEI*` : `_purge_mei_orphans` et
`_mei_dirs` (donc `_purge_run_mei`) ne retiennent qu'un nom au motif — un `/tmp/_MEIdonnees` vieux et inutilisé n'est plus retiré. borgHelperWWW `_run_group` (`_exec_borghelper`, `_latest_archive`) : session propre,
au délai `killpg` SIGTERM, 10 s, SIGKILL, puis `TimeoutExpired` (504) ; registre `_LIVE_GROUPS` (1.31.9 : `{Popen: _MEI* relevés}`) : `_signal_groups(sig)` relaie
l'arrêt du serveur (`handle_exit` : 1er signal le même, 2e SIGKILL ; atexit et `threading._register_atexit` : SIGKILL) —
sans condition sur `poll()` (la tête morte au SIGTERM, son enfant vit encore dans le groupe, mesuré). `_cache_fingerprint` :
`-wal` (mtime_ns, taille) de chaque base en plus du fichier principal. `_path_present(p)` (ENOENT seul = absent) :
RepoHistory/ArchiveHistory et `_hist(strict=True)` (RepoHistory ; texte : sonde de history.db, illisible -> erreur et code 1).
`_diff_stats_for_nick` ne rattrape plus que `sqlite3.Error` ; Report (`prep_report`/`prep_report_from_db`) rattrape
DbKeyError/DbModeError/DbTamperError/DbCodecError : `[ERREUR] <nick>: comptes de modifications illisibles`, Modifs « — »,
marque `_stats_error` retirée par `report`/`report_offline` -> code 1, ligne gardée.
**Arrêts : l'arbre, jamais la tête (1.0.180 / WWW 1.31.2, story 43)** : `_tree_wait(ps, tree, until, mei)` — relit l'arbre
(`_kill_tree(…, 0, …)`, signal 0) jusqu'à tête récoltée et plus aucun processus vivant (`_proc_live` : même heure de démarrage,
pas zombie) ; seul critère de fin de boex (arrêt demandé : `communicate(5)` lit les tubes, puis l'arbre ; Ctrl-C) et de
`_index_diffs` (borg lancé pendant l'arrêt ; moniteur : `seen` = tous les borg signalés, SIGKILL aux arbres restants, récoltés
ou non ; `monitor.join(30)` après un arrêt, avant : 2 s). `_group_pids(pgid)` (membres vivants, zombies exclus) vit dans
borgHelper, importé par borgHelperWWW ; `_bkp_server_version` : `_mei_mapped(_group_pids(p.pid))` avant le `killpg` (mappés, ouverts ou cwd : un chargeur tué pendant
son extraction ne mappe rien), `_group_wait` après, puis `_purge_mei_dirs` et `_purge_mei_orphans`. Après chaque SIGKILL,
l'arbre est encore attendu (SIGKILL asynchrone) avant la purge des `_MEI`. `_group_pids` rend None si /proc est illisible ;
`_group_alive` sonde alors `killpg(pgid, 0)` — jamais « vide » faute d'information.
borgHelperWWW `_run_group` : fin = `_group_wait(pgid, until)` (groupe vide) ; au délai SIGTERM, 10 s, SIGKILL ; après une sortie
sans délai avec des restes : idem avant la réponse, une ligne `[WARN] … processus restés dans le groupe` au journal ;
bornes : réponse en général 10 s après le délai, 30 s au plus (tubes encore tenus après le SIGKILL) ; registre `_LIVE_GROUPS` gardé jusqu'au groupe vide. Mesuré sur 1.31.1 :
504 en 6,07 s, enfant vivant 12 s après (SIGKILL sauté) ; 1.31.2 : 504 en 16,1 s, groupe vide ; arrêt du serveur : enfant tué
10,1 s après le 1er signal.
**`_MEI*` des arrêts de `_run_group` (WWW 1.31.9, story 65, F334)** : le chargeur PyInstaller de borg ne retire son dossier
`/tmp/_MEI*` (~57 Mo) que si son enfant sort de lui-même (SIGTERM traité, code 143) ; enfant tué par un signal non traité (SIGKILL,
ou SIGTERM avant que borg installe son gestionnaire) -> chargeur mort (-15), dossier laissé (mesuré hors serveur,
`work/m65/sigterm_borg*.log`). Mesure (`mesure65.py`, `GET /api/key`, `TIMEOUT=4`, deux piles 3.10 / 3.14) — G : enfant de borg
figé (SIGKILL) ; D : chargeur figé dès son apparition (délai pendant le démarrage) ; T : enfant figé puis relâché 1 s après le délai.
Avant (1.31.8, `work/m65/mesure65-o3.log`) : G 504 en 14,1 s / 14,1 s, D 5,0 s / 5,1 s, T 5,1 s / 5,1 s, un `_MEI*` laissé dans
chaque cas. Après (1.31.9, `work/m65/mesure65-f.log`) : G 14,2 s / 14,1 s, D 5,1 s / 5,1 s, T 5,1 s / 5,1 s, aucun `_MEI*` laissé ;
code final, relevé restreint aux dossiers temporaires (`mesure65-f2.log`) : G 14,1 s / 14,2 s, D 5,1 s / 5,1 s, T 5,0 s / 5,1 s, aucun.
Mécanisme, comme les téléchargements (`_borg_killgrp`/`_borg_reap`) : `_run_group` tient un jeu `meis`, enrichi de
`_mei_mapped(_group_pids(pgid))` juste AVANT chaque signal qu'il envoie (SIGTERM puis SIGKILL du délai, et des restes après une sortie
sans délai) ; `_LIVE_GROUPS` devient `{Popen: meis}` et `_signal_groups` relève de même avant de relayer le 1er signal d'arrêt du
serveur — jamais avant un SIGKILL relayé (2e signal, atexit : le serveur sort, personne ne purgerait ; parcours de /proc évité dans
le gestionnaire de signal). Chaque relevé est dans un `try` : une erreur n'empêche jamais le signal. Le `finally` de `_run_group`
retire le groupe du registre (sous `_LIVE_GROUPS_LOCK`) PUIS appelle `_purge_mei_dirs(meis)` ; `_signal_groups` relève sous ce même
verrou et seulement si le groupe est encore au registre (son instantané peut dater d'avant le retrait) — jamais un ajout à un jeu
déjà purgé ; dossiers à nous et plus utilisés (`_mei_in_use`) seulement, jamais par motif ni par âge
(`_purge_mei_orphans`). Sortie normale sans signal : rien relevé, aucune purge, aucune attente. Signaux, délais et codes HTTP
inchangés. Limites : arrêt forcé du serveur (2e signal, atexit) non couvert ; relevé ponctuel — un chargeur saisi entre deux
fichiers de son extraction (ni fd ni mappage dans `_MEI*` à cet instant) échappe ; un membre qui survit au SIGKILL (état D) garde
son dossier (`_mei_in_use`), jamais repris ensuite (le fil de `_run_group` est fini) ; serveur sous un uvicorn externe
(`uvicorn borgHelperWWW:app`) : `_make_server` n'est pas utilisé, le 1er signal n'est pas relayé (seul `_signal_groups(9)` d'atexit)
— non couvert ; extraction jamais relevée si le TMPDIR de borg est relatif (écarté par `_proc_tmpdirs`), si borg est construit avec
un `runtime_tmpdir` PyInstaller (dossier hors des dossiers temporaires), ou si `/proc/<pid>/environ` est illisible alors que borg a
son propre TMPDIR (repli : /tmp, /var/tmp, /usr/tmp seuls) ; une restauration dont un chemin devient enfant direct d'un dossier
temporaire avec un nom au motif (`dest=/`, `tmp/_MEIxxxxxx` dans l'archive) reste relevée, et retirée si plus utilisée.

**Report pendant un Bkp (1.0.183, story 50)** : marqueur de Bkp `<prefix>-<nick>-bkp.lock.<run_id>` dans `CACHE_DIR` (nick hors
`[a-zA-Z0-9_-]` : remplacé par `_` et suffixé de 8 caractères de son SHA-1), contenu = PID, écrit par `_set_pid_lock` (`.tmp` +
`os.replace`). `backup()` tire `run_id`, pose le marqueur (`set_bkp_marker`) AVANT `set_priority_lock`/`wait_index_idle` et le
retire (`clear_bkp_marker`) en dernier dans son `finally`, après le filet `store_bkp_status_safety_net` : le marqueur couvre
l'attente de l'Index, `borg create` et l'Index de fin. `BorgHelperDB.bkp_markers(nick)` : marqueurs VIVANTS (`_check_pid_lock` :
PID vivant, non repris — `_lock_holder`, règle des 60 s ; `/proc` illisible : vivant), noms en `[0-9a-f]{32}` seulement ; un
marqueur mort est supprimé au passage. `BorgHelper._bkp_live(nick)` : aucun marqueur -> None sans rien lire d'autre ; sinon
(1.0.196, story 74) chaque marqueur vivant est rapproché de SA ligne (délai `bkp_status_timeout` lu une fois) : trace « sans
suivi » (voir plus bas) -> Bkp en cours `sans_suivi`, début = date du marqueur, base non lue pour ce run, jamais soumis au
délai (sans ligne, aucun `bkp_stale` possible : le Bkp disparaîtrait de Status — qui nommerait alors « Restore, Prune ou
DelBkp » le verrou prioritaire qu'il tient — et `/access` le dirait fini pendant que borg tourne ; son marqueur vivant prouve
le processus) ; sinon `bkp_status_open(nick, run_id, délai)` : ligne ouverte non
périmée -> Bkp en cours ; périmée -> ce run ne compte pas ; aucune ligne ouverte et `bkp_status_known` faux -> en attente de
l'Index (`en_attente`, début = date du marqueur) ; ligne close (fin du Bkp, avant retrait du marqueur) -> ne compte pas.
Rendu : le plus récent de TOUS ces candidats (début, puis date du marqueur) — un Bkp en attente plus récent l'emporte sur un
Bkp en cours plus ancien —, sinon None. Avant 1.0.196 : seule la ligne ouverte la plus récente du nick
(`get_running_bkp_status`) était comparée
aux marqueurs — un Bkp A vivant derrière la ligne restée ouverte d'un Bkp B tué plus récent (B lancé pendant l'Index de fin de
A, verrou prioritaire libéré) n'était plus vu : Report interrogeait borg (verrou du dépôt), Status disait seulement B
interrompu. Toute exception -> None (une base de schéma plus récent reste signalée par la suite du Report, dans le `try` du
nick). Trace « sans suivi » (1.0.196, D172 L2) : `backup()` dont `store_bkp_status_start` échoue écrit, outre le `[WARN]`,
`<marqueur>.sans-suivi` (`set_bkp_untracked`, `.tmp` + `os.replace` ; jamais dans le fichier PID : `_lock_holder` tient un
contenu non entier pour mort après 2 s) ; `clear_bkp_marker` la retire AVANT le marqueur ; `bkp_markers` ne la rend jamais
(nom hors `[0-9a-f]{32}`) et la retire si son marqueur est mort ou absent. `_bkp_live` rend alors `sans_suivi` True (False
dans tous les autres cas, orphelin compris) ; Report : `⏳ Bkp en cours depuis … (suivi bkp_status indisponible)`, JSON
`bkp_en_cours.sans_suivi` / `bkp_voisin.sans_suivi`, Bkp « précédent » = dernière ligne du nick (comme en attente) ; Status :
même suffixe, `bkp_running.sans_suivi`. `/access` (borgHelperWWW, code inchangé pour cet état) : `bkp_running` vrai,
`bkp_detail` `"en_cours"` — si `history.db` est lisible : sinon sa garde `bkp_running_state` rend None et `_bkp_state` dit
l'état inconnu (`bkp_running` null), comme pour tout Bkp. `backup()` relit la trace après l'avoir écrite : absente
(`_set_pid_lock` avale `OSError`) -> `[WARN] <nick>: trace sans-suivi non écrite` (le Bkp sera vu « en attente de l'Index »).
`bkp_state` (1.0.196, revue) : la ligne ouverte la plus récente d'un run dont le marqueur VIT n'est jamais `bkp_interrupted`
(Bkp vivant moins récent que celui rendu par `_bkp_live`) ; lecture des marqueurs impossible : rien d'interrompu,
`bkp_unknown`. Le cache de `/report?offline=true` (borgHelperWWW 1.31.12) compte aussi la trace dans son empreinte.
`BorgHelper._bkp_neighbor(nick)` : si un marqueur existe dans `CACHE_DIR`
(`any_bkp_marker`), cherche parmi les autres nicks du rc (`cfgreadnicks`) de même `_repo_key` un `_bkp_live` (sans ligne
stderr propre) -> `voisin`. `report()` et sa jumelle `report_offline()` prennent `live = _bkp_live(nick) or
_bkp_neighbor(nick)` ; `report()` saute alors `set_report_running_lock`/`wait_index_idle` et lit `prep_report_from_db` au lieu
de `prep_report`. `_bkp_live_mark` (après le formatage de la ligne, dans la branche « aucune archive » — `_report_msg_row`, un
seul exemplaire — et dans la branche d'erreur) suffixe `reste` (valeur gardée), écrit `bkp_en_cours` (ou `bkp_voisin`, jamais
d'alerte) et met le nick en alerte (code 1) si `BorgHelperDB.previous_bkp_status(nick, run_id)` — dernière ligne démarrée
avant celle du Bkp en cours (`started_at`, puis `rowid`), ou dernière ligne du nick si `run_id` est None (en attente) — a
`failed` : fin en `error`, ou aucune fin et aucun marqueur vivant à son `run_id`. Lecture impossible : `[WARN]`, règle non
appliquée. `MAX_AGE_BKP`, « aucune archive » et « dépôt absent » restent la règle de l'appelant. Ligne `bkp_status` non écrite
(`[WARN] store_bkp_status_start a échoué`) : Bkp vu « en attente » jusqu'à sa fin avant 1.0.196, « en cours (suivi
bkp_status indisponible) » depuis (trace « sans suivi », ci-dessus). Le cache de `/report?offline=true` de
borgHelperWWW (5 min, empreinte = mtimes de diff.db, cache.db, history.db et `-wal` du nick) inclut depuis borgHelperWWW 1.31.3
les marqueurs de Bkp et les détenteurs du `lock.roster` (PID et, depuis 1.31.13, heure de démarrage de chaque détenteur
vivant : PID repris compris ; voir « Cache des réponses »).

**Report pendant un borg orphelin (1.0.184, story 52)** : `backup()` appelle `boex(create, forceEnv=dict(forceEnv or {},
BORGHELPER_BKP_RUN=run_id, BORGHELPER_BKP_PID="<pid>:<début>"))` (`_proc_start`, ticks de `/proc/<pid>/stat`) — boex recopie
`forceEnv` dans l'environnement de borg (`env=varfut`), sur ce seul `borg create`. `BorgHelperDB.repo_lock_holders(nick)` : PID
(> 1) des détenteurs exclusifs du verrou du dépôt LOCAL (`BORG_REPO` absolu sans `:` ni `{…}`, ni `SSH_REPO` ni `SSH_REMFO`) lus
dans `<dépôt>/lock.roster` (`{"exclusive": [["<hôte>@<id>", pid, thread]]}` ; toute anomalie : `[]`, jamais d'exception) — la
partie hôte n'est pas comparée (elle dépend de `BORG_HOST_ID`, de `getfqdn`, et la partie après `@` varie d'un processus à
l'autre, mesuré). `repo_orphan_create(nick)` : un de ces PID dont la première sous-commande borg de l'argv (`_BORG_SUBCMDS`,
`_proc_argv`) est `create`, dont `/proc/<pid>/environ` porte les deux variables, et dont le processus `BORGHELPER_BKP_PID` n'est
plus vivant (`_proc_live`) -> `{'pid', 'run_id'}`. `BorgHelperDB.bkp_status_open(nick, run_id, timeout_s)` : ligne ouverte de CE
run (`stale` comme `get_running_bkp_status`). `_bkp_live` : sans marqueur vivant, `repo_orphan_create` d'abord (aucun détenteur :
ni délai rc ni base lus), puis `bkp_status_open(son run_id)` ouverte et non périmée -> live `orphelin` (« depuis » = début de la
ligne) ; `_bkp_live_mark` : mention `⏳ Bkp interrompu, borg create encore actif depuis …`, JSON `orphelin` (false dans les autres
cas), alerte (code 1) ; `_bkp_neighbor` entre si un marqueur existe ou si `repo_orphan_create(nick)` trouve un orphelin, et
cherche chaque autre nick du dépôt par `_bkp_live` (sa ligne doit porter le run_id). Mesuré : borg 1.2.6 = script `nice` ->
chargeur PyInstaller `borg.wrapped` -> enfant `borg.wrapped` qui tient le verrou (environnement hérité) ; après SIGKILL de
borgHelper, parent 1, l'archive est écrite. Revues : versions par nom d'ancêtre et nom d'hôte, puis par absence de marqueur,
abandonnées.

**Orphelin avant le verrou, borg create d'un autre uid (1.0.198, story 76)** : règle par processus extraite dans
`_orphan_create_run(nick, pid, run_ids=None, owner=…)` (partagée par `repo_orphan_create` et `orphan_create_runs`) ; environ
illisible (`PermissionError` de `_proc_environ` : autre uid, processus non dumpable) -> run lu dans l'argv (`_argv_bkp_run` :
élément `borgHelper run <run_id>` qui suit le premier `--comment`, run_id `[0-9a-f]{32}` ; `--comment=…`, commentaire cité
pour SSH_REMFO, autre texte : None) et borgHelper mort prouvé par l'absence de marqueur vivant de ce run du nick
(`bkp_markers`, `include_me`) ; processus fini entre deux lectures : ignoré. Voie argv (`_proc_argv_bkp_run(pid, a, owner)`,
décision de l'utilisateur « Q2 précisé ») réservée à un processus d'uid réel (`_proc_uid` : « Uid: » de
`/proc/<pid>/status`) 0 ou `owner` = propriétaire du dossier du dépôt local (`_repo_owner_uid` : `os.stat` de `BORG_REPO`,
lu une fois par parcours ; dépôt distant ou illisible : None, pas de voie argv) — tout utilisateur local peut lancer `x
create --comment "borgHelper run <run_id>"` (run_id visible par `ps` pendant le Bkp) : faux orphelin, aucune fin « échec »
avant le délai ; le falsifier exige d'être root ou ce propriétaire. Les processus du même uid que le lecteur passent
normalement par la voie environ ; le propriétaire du dépôt est accepté par décision de l'utilisateur. Forme exacte de
`backup()` : `create` (première sous-commande borg de l'argv), puis `--comment`, puis le commentaire. Lecture
argv/environ/uid commune : `_proc_create_run(pid, owner)` -> (run_id, environ lisible, environ) ; chaque appelant garde sa
règle de vie (`BORGHELPER_BKP_PID` ou marqueurs pour `_orphan_create_run`, aucune pour `run_create_alive`). Limite : Bkp sous
un troisième compte (ni root ni propriétaire ; dépôt d'un groupe partagé : tout compte autre que le propriétaire) jamais
reconnu par l'argv.
`run_create_alive(run_ids, nick)` applique la même voie (propriétaire du dépôt du nick ; `_reconcile_killed_bkp` le passe).
Orphelin AVANT le verrou : sans marqueur vivant et sans orphelin du roster rattaché à une ligne ouverte non périmée du nick,
`_bkp_live` appelle `_bkp_prelock_orphan` — dépôt local (`repo_orphan_checkable`), `open_bkp_runs`, délai rc et
`bkp_status_open` de chacune (délai rc lu sans `[WARN]` : `bkp_status_timeout(nick, quiet=True)`), puis `orphan_create_runs(nick, runs non périmés)` (parcours de
`/proc`, même règle, ~10 ms pour 666 processus) ; ligne la plus récente dont le create est orphelin -> `orphelin`. Erreurs de
LECTURE seules absorbées (`_READ_ERRORS` : OSError, `sqlite3.Error`, `Db*Error`, `SchemaVersionError`, `SystemExit` hors
130 ; dites par Report et Report -o avec `-d`, jamais par Status — `bkp_state` n'a pas de `debug`) : aucun orphelin, la
règle d'avant ; une erreur de programmation se propage (même liste pour `_repo_owner_uid` et la lecture des marqueurs). Coût sans marqueur vivant : une lecture de
history.db (lignes ouvertes) ; `/proc` seulement avec une ligne ouverte non périmée. Le chemin du voisin (`_bkp_neighbor`
-> `_bkp_live(o, prelock=False)`) ne cherche jamais l'orphelin avant le verrou : un create sans le verrou ne bloque pas le
borg de ce nick, et la porte (`any_bkp_marker`) dépend des marqueurs morts encore sur disque. Texte « borg create encore
actif » : `_ORPHAN_TXT`, aux 5 sites qui l'impriment, importé par borgHelperWWW (`_never_cache`).

**Fin d'un Bkp tué par le watcher (borgHelper 1.0.189 / borgHelperWWW 1.31.8, story 63)** : `_reconcile_killed_bkp(nick,
report=None)` remplit `report` — `verified` (état de chaque ligne ouverte établi : base lue, et `borg list` réussi s'il y avait
un candidat ; faux : dépôt absent, `borg list` en échec ou tué, base illisible) et `runs` {run_id: `fermé` | `absent` (seulement
si `repo_orphan_checkable` : dépôt local) | `non vérifiable` (dépôt distant, aucune archive) | `vivant` (marqueur, `include_me`) |
`orphelin` (`repo_orphan_create`, ou `run_create_alive` : `borg create` de ce run dans /proc — BORGHELPER_BKP_RUN — même avant le
verrou) | `fin illisible` | `erreur de base` (exception) | `non fermé` (fermeture refusée ou déjà faite) | `non vérifié` (candidat,
`borg list` impossible) | `passphrase absente` (1.0.199, candidat : `borg list` refusé faute de passphrase)}, et `error` (« base
illisible (…) ») si la lecture de la base lève ; libellés = constantes `RK_*` (les dix importées par borgHelperWWW) ; valeur
rendue inchangée (Index, `backup()`). `run_create_alive` (scan de /proc : argv `create`,
environ `BORGHELPER_BKP_RUN` ; 1.0.198 : environ illisible — autre uid — run lu dans l'argv d'un create de root ou du
propriétaire du dépôt du nick, `_proc_argv_bkp_run` ; avant : ignoré, d'où `absent` et une fin « échec » notifiée à tort ;
borgHelper du Bkp non vérifié ici, comme avant) n'est appelé que s'il reste une ligne ouverte ni vivante ni orpheline du
roster : coût d'un parcours de /proc pour l'Index et `backup()` qui ont une telle ligne, aucun sinon.
Passphrase absente (1.0.199, story 77, D182, décision Q1 de l'utilisateur) : `_borg_no_passphrase(rb)` — résultat boex en échec
(ni code 0/1, ni tué) dont le stderr porte le message propre de borg `NoPassphraseFailure` (`_NOPASS_RE`, sans casse :
« can not acquire a passphrase » en 1.2.6, « Cannot acquire a passphrase » en 1.4.5, mesurés, sur la ligne de l'invite « Enter
passphrase for key … : » ; enregistrement `--log-json` : `msgid` `NoPassphraseFailure`) -> candidats `passphrase absente`
(`RK_NOPASS`), `verified` faux, `[WARN] <nick> : rapprochement impossible — passphrase borg absente : <_NOPASS_HOW>` (sources :
BORG_PASSPHRASE du rc ou `POST /login`, BORGHELPERC_RUNTIME_PASSPHRASE du serveur, `-P`, `X-Borg-Passphrase`) puis « — réessayé
<retry> » (Index, `backup()` : l'Index réessaie) — sans ce suffixe pour BkpReconcile (`nopass_retry=False`), rien fermé. État
figé pour le watcher seulement. Détection mesurée sur borg 1.2.6 et 1.4.5 ; un autre message (autre version) retombe sur
`non vérifié` (réessayé). Passphrase fausse (« … is incorrect. »), dépôt verrouillé, réseau : `non vérifié` et `[WARN]` `retry`,
inchangés. `boex` ne passe jamais BORG_PASSCOMMAND (hors `_BORG_RC_ENV_KEYS`). Une passphrase donnée à une requête n'est jamais
gardée côté serveur ; le watcher lance BkpReconcile avec l'environnement du serveur (`_build_borghelper_argv_env` copie
`os.environ`) : BORGHELPERC_RUNTIME_PASSPHRASE, s'il y est, lui donne une passphrase.
Commande `BkpReconcile` (`bkp_reconcile`, optab `Ccdnj`, opération `read`) : `borg._stop` = `check_priority_lock(nick)` le temps
du rapprochement (son `borg list` cède à Bkp/Restore/Prune) ; `-n` nettoyé (espaces, doublons) ; `error` dit en `[WARN]` ; code
1 si un nick n'est pas vérifié, inconnu du rc (bibliothèque ; CLI : refusé avant, code 2, story 97), ou rc sans nick. Ligne `absent` laissée ouverte (décision de l'utilisateur, revue
2) : une archive arrivée ensuite reste rapprochable.
borgHelperWWW :
`_reconcile_interrupted(nick)` appelé par `_bkp_status_watcher_pass` après le passage de fin — `_bkp_state` (gardé) dit
`bkp_running` False et `bkp_interrupted.verifie` vrai -> run_id de `get_running_bkp_status`, rien si `bkp_status_notified`
(notified_at posé : fin déjà notifiée, durable entre workers et redémarrages) ; `_RECONCILE` {(nick, run_id):
{state, next}} sous `_RECONCILE_LOCK` (un fil `reconcile-<nick>` en vol par nick, une fois par run ; au-delà de 500 entrées,
purge des `fait` et des échéances passées seulement) ; `_reconcile_run` :
`_build_borghelper_argv_env('BkpReconcile', nick, ['-j'])` + `_run_group` (groupe tué au délai : TIMEOUT, 3600 s s'il est
illimité) ; compte rendu vérifié : CHAQUE run `absent` -> `_reconcile_claim_error` (`claim_bkp_status` CAS puis
`_send_bkp_push(nick,'end','error',{})` et `sentry_alert('bkp_error', …, « Sauvegarde interrompue — … »)` ; CAS rendu False :
`bkp_status_notified` relu — vide = erreur SQLite avalée par `claim_bkp_status`, exception) ; réclamations isolées, celle du run
de la décision en dernier et jamais après un échec (sa fin notifiée arrêterait la garde) ; `fermé` ou ligne plus ouverte : `fait`
(la fin vient du passage suivant) ; `fin illisible`, `non vérifiable` : `fait`, dit au journal (fin au délai) ; 1.31.15 (story
77) : compte rendu NON vérifié dont le run de la décision est `passphrase absente` (`RK_NOPASS`) : `fait`, une ligne de journal
par processus serveur (`_RECONCILE` est par worker, perdu au redémarrage et à la purge au-delà de 500) « passphrase absente
côté serveur — fin au délai BKP_STATUS_TIMEOUT, sans avis d'échec immédiat (pour le retrouver : passphrase côté serveur …) »,
aucune réclamation, ni push ni Sentry (avant : `_RECONCILE_RETRY`, un `borg list` toutes les 10 min par worker jusqu'au délai) ;
un `BkpReconcile -P` manuel qui conclut `absent` ne notifie rien (run `fait` : échec au délai) ;
`vivant`/`orphelin` : revu au passage suivant ; non vérifié, `erreur de base`, `non fermé`, réclamation en exception ou
refusée, sortie non JSON : `_RECONCILE_RETRY` (600 s), journal avec le code et la dernière ligne `[WARN]`/`[ERREUR]`. État
inconnu, Bkp vivant, distant (`verifie` faux) : rien (délai AD-7 inchangé).
**Bkp tué dont le borg a fini (1.0.185, story 54)** : `backup()` insère `--comment "borgHelper run <run_id>"` juste après
`create` (le run_id est tiré avant le marqueur ; `shlex.quote` avec `SSH_REMFO` : ssh joint ses arguments, le shell distant
redécoupe). `BorgHelper._reconcile_killed_bkp(nick)` est appelé par `_index_pass` après la garde `repoLocalAbsent`, sous
`self.borg._stop` (arrêt prioritaire/échéance de l'Index) : rend `None` si ce borg a été tué -> la passe rend `_kill_outcome`
(`interrupted` : pause puis passe refaite, rapprochement compris ; `deadline` : fin de tranche muette) ; sinon `plan['rk']` posé,
plus de rapprochement dans cet Index. Aussi dans `backup()` entre `wait_index_idle` et `store_bkp_status_start` (dans le `try`
dont le `finally` libère `priority.lock`, après `ensure_history_db`). Candidats = `open_bkp_runs` (`_BKP_OPEN_WHERE` : sans
`finished_at` et aucun Bkp démarré après n'a réussi — borne le coût, décision de l'utilisateur ; une ligne écartée ou dont
l'examen a échoué au début d'un Bkp qui réussit n'est plus jamais examinée) moins les marqueurs vivants (`bkp_markers(nick,
include_me=True)` — le processus courant compte : sinon l'Index de fin d'un Bkp rapproche sa propre ligne, mesuré) moins le run
d'un `borg create` orphelin vivant (`repo_orphan_create`, dépôt local seulement) ; sans candidat, ou dépôt local absent, rien
d'autre. Sinon `boex(['list','--json','--format','{comment}{end}']+glob_args(cfg), forceEnv={'TZ':'UTC'})` (le JSON porte alors
`comment` et `end` en plus des clés habituelles, `end` en heure locale de borg — d'où `TZ=UTC`, mesuré : borg suit `TZ` ; borg
1.2.6 ; coût mesuré en story 84, D171, dépôt de 100 archives, médianes : local `borg list --json` 0,66 s, avec ce `--format` 0,74 s ; ssh://localhost (`borg serve`) 1,81 s et 1,90 s, avec `--glob-archives` 1,74 s — ~0,1 s de plus que le `borg list` de tout Index, surcoût distant ~1,1 s (démarrage ssh et `borg serve`) ; latence d'un vrai réseau non mesurée) ; archives `.checkpoint` écartées (borg 1.1 les liste) ; pour chaque candidat dont une archive a le commentaire exact,
`BorgHelperDB.close_bkp_status_reconciled(nick, run_id, fin)` : `UPDATE … SET finished_at=?, result='success' WHERE … AND
finished_at IS NULL` (comparer-et-échanger, jamais d'écrasement ; `changed_during_backup`/`read_errors` restent NULL). 1.0.187
(story 58) : juste AVANT la fermeture (revue : un arrêt entre les deux laissait une ligne fermée, plus jamais candidate, et son
archive sans marque ; marque sans fermeture : ligne refermée au passage suivant), `BorgHelperDB.mark_archive_reconciled(nick,
nom)` — ligne `archive_measure` sans mesure,
`archive_date=''` (la date de `borg list`, en UTC, n'est pas celle d'`archive_stats` : lue par le repli par nom de
`get_archive_measures`), `reconciled=1`, jamais si l'archive a déjà une mesure (`INSERT … WHERE NOT EXISTS`) ; échec (SQLite,
`sys.exit` d'une base refusée, avec son message) : archive non marquée, ligne fermée quand même, Index ou Bkp continue. Lecteurs :
`_borg_ver_text` (Report, jumelles `prep_report`/`prep_report_from_db` ; UI) « — (rapprochée) » si aucune version — seule source
de la règle ; `_status_print_one` en tire « borg : inconnue (Bkp interrompu, archive rapprochée) » ; `last_backup.reconciled`, ArchiveHistory
`reconciled` (ligne figée : false). Erreur de
base : à la lecture, rien, muet ; à la fermeture, ce candidat sauté (message SQLite de `_with_lock_retry`, attente jusqu'à 300 s
d'une base verrouillée) ; borg en échec : `[WARN]`, rien fermé ; Ctrl-C (130) propagé. Le watcher de borgHelperWWW réclame
ensuite cette ligne finie et notifie la fin en succès (inchangé) — seulement si elle n'a pas déjà été réclamée comme périmée
(`BKP_STATUS_TIMEOUT` : échec notifié, jamais re-notifié).

**Compatibilité Python 3.10 à 3.14 (1.0.182, story 48)** : vérifiée par un CodecSelfTest complet sous chaque version (3.10.12
système avec SQLite 3.37.2 et sentry-sdk 1.4.3 ; 3.11.15, 3.12.13, 3.13.13, 3.14.5 d'uv avec SQLite 3.50.4, prettytable 3.18.0 et
sentry-sdk 2.71.0 en venv ; `tools/make_pyvenvs.sh`, venv-3.10 = système en `--system-site-packages`), par `cst.sh start ALL
--python X.Y --strict-warnings` : `PYTHONWARNINGS=error::DeprecationWarning` pour `__main__`, `bh`, `bhk` hérité par les CLI que
lancent les contrôles (une dépréciation attribuée au code de borgHelper y devient une exception, en général un FAIL), processus du
selftest en `-W default::DeprecationWarning:__main__` (il les affiche : code 13). Non couverts : 3.8/3.9, 3.12 < 3.12.13,
`ResourceWarning` (connexion fermée implicitement, 3.13+, masqué par défaut), dépréciations attribuées aux bibliothèques, code de
borgHelper importé sous un autre nom (borgHelperWWW, bibliothèque), exception de dépréciation avalée par un `except` large d'un
enfant. Règles qui en découlent :
SQL en marqueurs `?` anonymes seulement — `?NNN` avertit sous des 3.12 (DeprecationWarning, cas de `_known_archives`), et
`:nom`/`@nom`/`$nom` passés avec une séquence lèvent `ProgrammingError` en 3.14 ; jamais `datetime.utcnow()` (avertit depuis 3.12 :
`_utcnow_naive()`), ni `utcfromtimestamp()`, ni `PurePath.as_uri()` (3.14) ; **toute connexion sqlite3 est fermée explicitement** — depuis 3.11, une
connexion que plus rien ne référence n'est fermée qu'au passage du ramasse-miettes (mesuré : `-wal`/`-shm` et verrous gardés).
**Fermeture garantie de toute ouverture de production** (1.0.203, story 81, D161 ; borgHelperWWW 1.31.17) : chaque
`_open_db`/`sqlite3.connect` de borgHelper (hors CodecSelfTest et PerfBench) et de borgHelperWWW (hors push_selftest, `_push_conn`
compris) est fermé aussi sur les chemins d'erreur, `BaseException` comprise (Ctrl-C, `SystemExit` ; hors deux fenêtres inhérentes à Python : entre le retour de `sqlite3.connect` dans `_open_db` et l'entrée dans son `try` (`conn.role=…`), et entre le retour de l'ouvreur et l'affectation à la variable du site — un Ctrl-C (ou un signal) qui tombe exactement là laisse la connexion au ramasse-miettes) — `v=None` puis `try: v=_open_db(…) …
finally: _close_quiet(v)` (les `conn.close()` du chemin normal restent, la seconde fermeture est sans effet ; sans `v=None`, le
`finally` lèverait UnboundLocalError et masquerait l'erreur réelle), ou ouverture suivie aussitôt d'un `try/finally` qui ferme, ou
`with contextlib.closing(…)` ; la fermeture est la PREMIÈRE instruction du `finally` (ou dans un `finally` imbriqué en tête :
`_swap_db` ferme `src` dans le `finally` du checkpoint WAL, qu'un Ctrl-C peut interrompre, `dst` dans le `finally` de cette
fermeture, puis retire `new` dans un dernier `finally`, selon la règle keep_new/résultat inchangée). Jamais `with sqlite3.connect(…)`
seul : le gestionnaire de sqlite3 valide/annule la transaction mais NE ferme PAS. Fermeture d'une connexion d'écriture en cours de
transaction = annulation (comportement SQLite). Mesuré avant le correctif (Python 3.14) : écrivain réel (`clear_cache_nick`)
abandonné sur une exception après son DELETE -> un autre écrivain reçoit « database is locked » jusqu'au `gc.collect()`, 4
descripteurs gardés ; après : libre au retour (3.10 : libre dans les deux cas). Exceptions prouvées autrement (liste blanche
nommée) : `_open_db` et `_push_conn` (connexion rendue : l'appelant la ferme ; `_open_db` la referme sur toute erreur par son
`except BaseException`), `ensure_cache_db`/`ensure_diff_db` (`_close_quiet(conn)` avant chaque sortie `_db_schema_fail` et dans un
`except BaseException` qui relance — sinon la relance dans le même processus échouait en « disk I/O error »), `ensure_history_db`
(try/finally qui suit le try de l'ouverture), `_audit_witness` (ouverture vouée à l'échec).
Gardes de source au niveau du module depuis 1.0.204 (story 83, D162a) : `_sqlite_close_scan`/`_sqlite_close_file` (fermeture ;
liste blanche et compte exact de borgHelper : `_SCG_WL`/`_SCG_SEEN`, ceux de borgHelperWWW : SES constantes
`_SCG_WL_WWW`/`_SCG_SEEN_WWW`, lues par la garde de borgHelper dans sa source par `_src_literal`), `_sql_marker_scan` et
`_py_calls_scan` (marqueurs SQL et appels dépréciés, parties (1) et (2) de la garde « compatibilité Python », fichier ENTIER de
borgHelperWWW des deux côtés) — le push selftest de borgHelperWWW les applique à sa propre production par le module importé
(mutrun ne juge un mutant de borgHelperWWW que par ce push selftest).
Fermeture des `ensure_*` prouvée par comportement (1.0.204, story 83, D162b : contrôle « ensure_cache_db / ensure_diff_db /
ensure_history_db interrompus après l'ouverture ») : création, commit, lecteur, migration, création chiffrée. Asymétrie connue,
reportée : un LECTEUR (`create=False`) sur une base occupée (« database is locked ») — `ensure_cache_db`/`ensure_diff_db`
l'abandonnent sans erreur (`_reader_busy_skip`, base lue telle quelle), `ensure_history_db` (sans `reader=True`) sort en 1
(`_db_schema_fail`) ; le contrôle fige ce comportement tel quel. Filet restant, pour les seules
connexions tenues par un CYCLE d'objets (une connexion locale est désormais fermée par son site) : `_release_orphan_connections()`
(`gc.collect()`) quand un nick en erreur est rattrapé (Bkp, Index, Report, Report hors ligne — seulement après une erreur, et en
fin de boucle —, lecteurs multi-nicks par `_PerNick`, qui ferme aussi la connexion du nick arrêté rendue par son lambda, sans effet
si son site l'a déjà fermée). `_clear_exc_frames(e)` efface les variables des cadres terminés de l'exception et de sa chaîne
`__cause__`/`__context__` : appelée par `_PerNick.__exit__`, par l'`except` de l'Index et par `_sentry_capture` après l'envoi —
la DedupeIntegration de Sentry garde la dernière exception (référence forte en 1.x, et en 2.x pour les types natifs), qui
retiendrait sinon les objets de ses cadres. Placement mesuré : un `gc.collect()` DANS le bloc `except` ne libère pas un objet tenu
par un cadre de la trace — la libération se fait au nick suivant (ou à `_PerNick.done()`, ou après la boucle de l'Index) ;
`_PerNick.__exit__` efface les cadres (`traceback.clear_frames`) car la première exception, gardée dans `self.stop`, les
retiendrait jusqu'à `done()`. Gardes : `_sqlite_close_guard` et `_sqlite_close_guard_www` (AST, `_sqlite_close_scan` ; WWW absent : SKIP) — fermeture
prouvée sous les formes usuelles : try englobant avec `v=None` avant lui (fermeture alors `_close_quiet(v)` ou sous `v is not None`/`if v:`),
ouverture dans son corps/ses except/son else, jamais son finally ni dans une boucle, aucune autre écriture de v dans ce try
(affectation, tuple, `with … as`, `for`, `:=`, `+=`, `except … as`, import) ; ou try qui suit l'ouverture (ouverture
conditionnelle : fermeture sous le même test ou `is not None`) ; fermeture en tête du finally (ou d'un finally imbriqué en tête),
jamais dans une fonction imbriquée ; seul `contextlib.closing` compte ; ouvreurs : `_open_db`, `sqlite3.connect`,
`sqlite3.dbapi2.connect`, `sqlite3.Connection(…)`, `BhConnection(…)`, `_push_conn` (WWW) ; alias refusés (`import sqlite3 as …`,
`from sqlite3 import connect`, `getattr(sqlite3, …)`, référence hors appel) ; liste blanche et nombre d'ouvertures EXACTS ;
témoins par règle ; limites connues, absentes du code de production (relevé AST de la story 81) : variable d'ancrage réaffectée entre l'ouverture et la fermeture ; `del`/`nonlocal`/`global`/`match` sur la variable ; écriture de la variable dans le finally avant sa fermeture ; `break` dans la boucle de fermeture ; alias de module (`S=sqlite3`) ; sous-classe de `sqlite3.Connection` autre que `BhConnection` appelée directement ; fonction imbriquée nommée `_pb_*` (exclue comme PerfBench) ; `yield` dans le try ; liste blanche comptée par NOM de fonction (une homonyme partagerait le compte). `_abandoned_conn_closed` (comportement : écrivains — DELETE appliqué puis exception, rien validé lu avant le
ramasse-miettes —, lecteurs, multi-nicks, sys.exit, sortie anticipée de `_db_migrate`, `sqlite3.connect` nu ; BaseException
privée, Ctrl-C, SystemExit injectés une fois, type et code vérifiés ; arrêt réel d'un nick par DbKeyError, nick suivant servi
après fermeture ; cycle forcé pour un résultat indépendant de la version de Python), `_swap_interrupted` (Ctrl-C pendant le
checkpoint de `_swap_db` ou à la fin de `src.close()` : connexions fermées, `new` retirée selon keep_new/résultat) ; SKIP sans `/proc/self/fd` ;
borgHelperWWW : `_ensure_close_on_corrupt` (push selftest). Et `_pernick_orphans`, `_multi_orphans`. Sentry facultatif, jamais de plantage : DSN vide -> aucun import ; module absent ou `init` refusé
(BadDsn), import qui lève autre chose (installation cassée), dépendance absente (`ImportError.name` ≠ `sentry_sdk` : nommée) ou
fichier DSN illisible (`_sentry_dsn` : `OSError`/`ValueError`) -> `_sentry_warn_once` : `[WARN]` une fois par processus
(`_SENTRY_MISSING_WARNED`), muet quand `_via_www()` — `BORGHELPERC_NO_CLEANUP_NOTICE=1`, posé par borgHelperWWW sur TOUT enfant
(`_build_borghelper_argv_env`, couplage gardé par `_sentry_unusable` qui lit la source de WWW), ou `BORGHELPER_VIA=http` (posé sur
le seul Index détaché : insuffisant seul, le stderr des appels synchrones est relayé par l'API). Le processus serveur, qui
importe borgHelper et appelle `sentry_alert` sans ces variables, le dit une fois dans son journal ; le
message ne cite que le type de l'exception (le texte peut contenir le DSN). sentry-sdk 2.x par `get_client`/`new_scope`
(`_sentry_client`, `_sentry_scope`), 1.x par `Hub`/`push_scope`. Garde AST `_py_compat_guard` (marqueurs SQL dans borgHelper et
borgHelperWWW, `.utcnow`/`.utcfromtimestamp`, `PurePath(…).as_uri()`, fermeture dans les `ensure_*`, placement des libérations) ;
contrôles `_sentry_absent` (CLI réelle sans le module, DSN configuré puis vide), `_sentry_unusable`, `_utcnow_oracle` (fuseau
forcé à UTC+5), `_pernick_orphans`, `_multi_orphans` (Index et Bkp multi-nicks, faux Sentry qui garde l'exception). `sentry_alert`
renvoie False quand le module n'a pas pu être importé, même si le repli initialise Sentry (rien n'est parti).

**Borg lancé pendant l'arrêt : sortie vidée, SIGKILL dit (1.0.181, story 44)** : `_stop_fresh_borg(ps, meis, grace=5)` — arrêt d'un borg
lancé pendant l'arrêt de l'Index (`_run_diff`, dans le `try` dont le `finally` retire la paire de `running_procs` ; sortie jamais
relue ensuite) —
SIGTERM à l'arbre, stdout vidé en octets dans un fil (`buffer.read1`, jamais une erreur de décodage) pendant `_tree_wait`,
SIGKILL et attente si besoin, `_purge_mei_dirs(meis)` (le moniteur a pu purger avant ce lancement) ; mesuré : sortie non lue
-> tube plein, borg bloqué jusqu'au SIGKILL ; lue -> sortie propre (143) en 0,13 s. Rend True si borg est sorti seul ; sinon
`_sigkill_warn` (`[WARN] <nick>: borg diff <a> → <b> arrêté par SIGKILL — verrou de dépôt possiblement resté`, décision de
l'utilisateur) quand borg LUI-MÊME a été tué (`ps.returncode == -SIGKILL`, décidé après le signal ; un descendant seul tué :
rien), sur les deux chemins. Un seul chemin par borg : `_run_diff` s'inscrit dans `running_procs` et décide `fresh` sous
`running_procs_lock` (`fresh_taken`), le moniteur ne prend que les borg hors `fresh_taken` (`mon_taken`). Le vidage démarre
avant le SIGTERM. `_record_index_last` (issue deadline/busy) écarte ces lignes du message. `_purge_mei_dirs` itère une copie
(`list(dirs)`) : le jeu `meis` est partagé par les fils de l'Index.

**Code des lecteurs, téléchargements bornés, HTTP/1.0, filtre exact (1.0.178 / WWW 1.31.0 / UI 1.23.0, story 41)** :
`_READER_FAILED` (drapeau de processus, remis à faux par `_cli_main`) posé par `_reader_sqlite_err`/`_reader_sqlite_line` (vraie
erreur, marque dite ou non), `_is_index_empty` (vraie erreur), `_codec_fail` et `_PerNick.__exit__` (nick isolé) ; fin du
dispatch : commande de `_READER_CODE_CMDS` (liste explicite : search, filehist, treehist, treefind, duidx, idxtop, difftop,
archivehistory, repohistory, cacheinfo, lstbkp, lstbkpfls — jamais `_CMD_OPS`, qui range tout le reste en « read ») et drapeau
posé -> `sys.exit(1)` ; une sortie antérieure (`sys.exit`, erreur d'arguments `_usage_error`) garde son code. Status (1.0.193, story 68, D148) : hors de
cette liste — `status()` rend 1 si un nick finit en erreur (clé `error` de l'exception isolée, ou `last_backup.error` de
`_status_one` : présence de la clé, jamais sa valeur — une exception au message vide rend `''`) ou si `_READER_FAILED` a
augmenté pendant l'appel (valeur lue avant la boucle : `[ERREUR]` d'une lecture annexe, history.db, fantôme, marqueurs), 0
sinon ; le dispatch en fait le code de sortie après la notice de nettoyage. Sites passés à l'enregistreur : les trois
collecteurs de DuIdx et `get_cache_rows` (`_reader_sqlite_line`), Search/FileHist/TreeHist/TreeFind (`-j` : `_reader_sqlite_err`
+ JSON ; texte : `_reader_sqlite_line` ; index illisible en `-j` : `[ERREUR]` aussi sur stderr), LstBkp/LstBkpFls (`_open_db`
et requêtes : `_reader_sqlite_line`, `sys.exit(1)`, `-j` `{'error'}`), RepoHistory « no such column » (marquée), `cache_info`
(boucle sous `_PerNick` ; « Cache vide. » seulement sans erreur). borgHelperWWW `_borg_stream` : borg en session propre
(`start_new_session`) et arrêté par `_borg_killgrp` (`os.killpg` ; 1.31.6 : SIGTERM puis SIGKILL après `_KILL_GRACE`=5 s — échéance
déposée dans `_KILL_PENDING` (deque, sans verrou : sûr dans le gestionnaire de signal), servie par un seul fil `borg-kill`
démarré au chargement ; `_borg_killed(proc,st)` : code < 0, ou 143 (le vrai borg traite SIGTERM) avec `why` posé ; `force=True` — 2e signal, `atexit`, fin du lifespan, `_kill_live_borg(idle_only=False)` — : SIGKILL
immédiat ; `st` passé : `_MEI*` relevés avant le signal) — le borg PyInstaller (`exec nice borg.wrapped`)
a un enfant que tuer le PID de tête laissait vivre, tube ouvert (mesuré) ; `_borg_reap` (seulement si borghelperwww l'a tué :
`st['why']`) retire les `_MEI*` apparus depuis son lancement et inutilisés (`_mei_dirs`/`_mei_in_use` de borgHelper). Registre
`_LIVE_BORG` {Popen: état `last`/`why`/`mei`/`reading`}. Lectures par `read1` (mesuré en story 84, D155 : `/download/file` de 60 000 000 octets, 5 essais — `read1` médiane 13,2 s, ≈ 4,5 millions d'octets/s, contre 16,8 s pour une copie en `read(n)` ; read1 gardé) (`_rd`, chaque lecture — EOF compris — repousse
`last`). Chien de garde par téléchargement, actif jusqu'au retrait du registre : borg vivant sans octet pendant TIMEOUT s (après
un arrêt demandé, `_STOPPING` : `_STOP_IDLE`=10 s) -> groupe tué, `[ERREUR]` si vraiment tué par lui ; borg fini mais corps
jamais lu -> au même délai (3600 s si TIMEOUT=0) tubes fermés et entrée retirée (`reading` : jamais pendant une lecture). Cause :
code < 0 et `why` 'idle' -> « aucune activité depuis N s », 'stop' -> « arrêt du serveur » ; corps : pas de seconde ligne
`[ERREUR]` après celle du chien de garde. 1.31.6 (story 60) : routes `/download/*` -> `_ClosingStreamingResponse` (`__call__` : `finally` -> `body_iterator.aclose()` sous `anyio.CancelScope(shield=True)`, défensif : la fermeture ne suspend
pas aujourd'hui ; corps = `_Body`, enveloppe du générateur dont `aclose` d'un corps jamais commencé appelle `end(False)` — le
`finally` d'un générateur jamais démarré ne s'exécute pas) — sous `BaseHTTPMiddleware`, le corps annulé pendant un `send` dans la tâche interne n'était jamais fermé (finalisé par le ramasse-miettes, 28-58 s ou jamais, mesuré) ; lectures du corps par `loop.run_in_executor(_borg_read_pool())` (40 fils `borg-read`, joints en fin d'interpréteur après
`_kill_live_borg` : `concurrent.futures.thread` importé avant l'enregistrement ; annulables ; `anyio.to_thread.run_sync` attend la fin du fil) ; `stop()` : `_borg_killgrp(proc,st)`, puis dans un fil `borg-reap-<pid>` (sauf borg déjà fini) vidage borné de stdout (`select`, `_KILL_GRACE`+5 s — borg bloqué en écriture rend son verrou au SIGTERM mais reste bloqué en écriture : vidé, il sort en 143 — story 60, mesure60-f2/f5 ; verrou : story 62), `wait`, `_borg_reap`. Chien de garde et 1er signal : pas de vidage (le corps peut encore lire : une fin volée passerait pour complète) — borg bloqué en écriture y rend son verrou au SIGTERM (entrée de `lock.roster` retirée dans les 0,1 s, `roster62b.out`, deux piles) et son processus finit au SIGKILL du délai (décision de l'utilisateur, story 62 : documenté, inchangé) ; premier signal : un borg encore actif est arrêté par le chien de garde au délai `min(TIMEOUT,_STOP_IDLE)`. `_kill_live_borg(idle_only)` : `_make_server(config)` (sous-classe d'`uvicorn.Server`,
exécution directe) l'appelle à chaque signal — premier : `idle_only` (et `_STOPPING`), second (`should_exit` déjà vrai) : tous ;
l'événement shutdown, `atexit` et `threading._register_atexit` (avant la jonction des fils non démons d'anyio bloqués dans
`read1`) : tous. `_srv.started` faux -> code 3. TIMEOUT < 0 refusé au démarrage. `_note_http10(request)` dans le middleware :
premier `scope['http_version']=='1.0'` hors `/healthz` -> `[WARN]` avec chemin et client (`_HTTP10_WARNED`) ; `http_version` dans
`/version` et `/access` (vérifié en story 84 derrière nginx 1.31.7 en `proxy_http_version 1.0` : un seul `[WARN]`, `/access` rend `1.0`). UI : `_readerJson(r)` (code 0, ou code 1 avec sortie) pour l'explorateur (`/treehist`, `/treefind`) ;
`_parseHistoryResponse` accepte le code 1 avec JSON (`error`, ou `rows` + `partial` = `_errLine(stderr)` ; aucune ligne ->
erreur), `loadCharts` écrit « Données partielles : … » sous un graphique dessiné ; `http10` depuis `/access` (`loadMyAccess`),
sinon `/version`.
UI 1.24.1 (story 70, D154) : `respError(r, fallback)` = message d'erreur d'une réponse d'`apiCall` — `stderr`, sinon `detail`
du serveur (refus FastAPI : `{detail}` seul, sans `exitcode` ni `stderr`, ex. 403 `require_user` ; non textuel : « HTTP <code>
— <JSON> » ; chaîne vide = absent), sinon `fallback`, sinon « HTTP <code> ». Utilisée par les affichages qui montraient
`r.stderr||('HTTP '+…)` (`loadMyAccess` en 5xx, `loadMachines`, `loadHistoryFull`, `_parseHistoryResponse` ; `loadHistoryInline` retirée en UI 1.29.0)
et par l'explorateur (`loadBrowse`, `runBrowseSearch`, repli « exitcode <n> »). Hors de son périmètre, avec leur propre
message : les alertes des actions (`r.detail||r.stderr||r.stdout`), le panneau de résultat d'une action (`resultStderr`) et
`apiErr` (page Notifications). `loadBrowse` : toute branche d'erreur passe par `browseFail` (message, `browseBody` vidé,
`browseEntriesByPath={}`) ; une réponse arrivée après une navigation plus récente reste ignorée (`browseLoadSeq`).
CodecSelfTest : `-f '=<nom>'` -> `re.compile('^'+re.escape(nom)+'$')`, sans `IGNORECASE`.
**Ensure sans création (1.0.172, story 35, A61)** : `_open_db(…, create_file=None)` — `None` : le rôle décide (`read` jamais,
`write`/`admin` `O_CREAT` 0600) ; `False` : `write`/`admin` en `mode=rw`, fichier absent -> `sqlite3.OperationalError`.
`ensure_*_db(create=False)` l'utilise après sa sonde : supprimée entre les deux -> `_file_gone` -> retour (base absente) ;
autre échec -> `_db_open_fail` comme avant. WAL, paliers, tampons, vue : inchangés (fichier existant). `ensure_history_db
(create=False)` (aucun appelant aujourd'hui) : `_db_probe` comme les deux autres (absent -> False ; illisible -> erreur réelle).
1.0.200 (story 78, D116) : base supprimée APRÈS l'ouverture (SQLite : « disk I/O error » au premier accès) — l'`except
sqlite3.DatabaseError` des trois jumelles teste `_file_gone` avant tout : lecteur -> connexion fermée, retour comme absente
(None ; history : False — jumelle sans appelant en production), aucun message ; base présente : `_db_schema_fail` inchangé
(« DB corrompue », code 1) ; écrivain (`create=True`) : inchangé. Prune (D115) : sonde courte `_db_probe(p, _READER_WRITE_WAIT)`
puis, base non absente (illisible ou occupée comprise), `ensure_cache_db`/`ensure_diff_db(p, nick=nick)` en écrivain comme
avant (60 s, migrations, `_heal_empty_header`, arrêt `_db_schema_fail` AVANT `borg prune` sur une base illisible) ; absente :
rien appelé, laissée absente — `clear_cache_nick` (`_db_absent`) et `_cleanup_index_after_prune` (`_db_probe`) n'en créent
pas. Limites : base supprimée entre la sonde et l'écrivain -> recréée (même fenêtre que `_cleanup_index_after_prune`) ;
migrer une ancienne `diff.db` existante peut créer `history.db` avant borg (`_migrate_to_history`). Gain
(`store_repo_stats`, crée `history.db`) seulement si `_borg_ok(rp)` et `_borg_ok(rb)` (prune et compact) — sinon `borg info`
n'est pas lancé (avant : gain enregistré après un échec si `borg info` répondait). Depuis 1.0.231 deux `borg info --json` par Prune réel : « avant » (`_prune_measure_before`, sous le verrou de priorité, après `wait_index_idle`, jamais en `--dry-run`, lancé même si `borg prune` échoue ensuite, sans effet écrit) et « après » compact (inchangé). Limites : le verrou de priorité est par nick — un Bkp d'un autre nick du dépôt peut passer entre les deux mesures (avant < après : l'UI affiche une croix « gain inconnu (Bkp concurrent ?) », jamais une barre négative ; données brutes rangées telles que mesurées) ; le gain inclut ce que libère le `compact` de ce passage (segments laissés par un autre nick, p. ex. un Prune d'un autre nick sans compact) ; coût sur dépôt distant (ssh) et après désynchronisation du cache borg : non mesuré.
**Dépôt absent / borg en échec (1.0.172, A60)** : `BorgHelper._borg_fail_msg` (dépôt local introuvable `repoLocalAbsent` ->
« ⚠ dépôt absent (BORG_REPO) », sinon « borg <cmd> a échoué : … »), `_borg_stop` (message ou `{'error'}` en `-j`, code 2),
`_lastbkp_or_stop` (appelants stricts de `getlastbkp` : DiffBkp, Restore/`listperms`, Mount) ; `getlastbkp` garde son
`RuntimeError` (Bkp l'appelle sous `except Exception`, `strict=False`). Test « dépôt absent » en tête de DiffBkp, Restore,
listperms, Mount, Key, DelBkp, Prune (avant tout verrou et tout `ensure_*`). `_rb_errmsg(rb, cmd)` : message d'un résultat
boex (même règle que `_boex_check_stdout`, qui l'utilise) ; `_prune_fail` (main, refus `annonce` déjà affichés ; toujours un
message sinon), `_exit_code` (borg tué : 256+code, jamais 0 dans le pire code). Key rend le pire code ; code 1 de borg
(avertissement) : clé affichée, comme Mount (lignes de borg, pas « a échoué »). Prune : résultat de `borg prune` s'il a
échoué (>= 2 ou tué), sinon celui de compact (avant : toujours compact). `repoLocalAbsent` (revue) : `BORG_REPO` avec
marqueur `{…}` (remplacé par borg) -> jamais absent ; `os.open` au lieu de `stat` (un montage autofs se déclenche,
lu : `stat` suit `AT_NO_AUTOMOUNT`). `_lastbkp_or_stop` : sortie de `borg list` illisible -> message, jamais de trace.
1.0.193 (story 68, D114) : moins de `nbl` archives -> `getlastbkp(…, as_json=True)` (passé par `_lastbkp_or_stop`, donc DiffBkp
`-j` seul) imprime `{'error': '<nick>: <n> archive(s) dans le dépôt, <nbl> nécessaire(s)'}` sur stdout, rien sur stderr, code 3 ;
sans `as_json` (DiffBkp texte, Restore, Mount) : la ligne sur stderr, code 3, inchangé.
`ensure_history_db(create=False)` : base illisible -> erreur réelle comme avant (seul « absent » rend False).
**Base recréée tenue ailleurs (1.0.169, A52)** — mesuré (SQLite 3.37.2) : un `-wal`/`-shm` orphelin (processus tué) n'est
jamais rejoué quand la base est recréée, fichier principal absent ou vide (l'ancien WAL est jeté au passage en WAL) ;
mais un processus qui tient encore l'ancienne base (trames WAL non reportées) fait échouer la recréation en
`disk I/O error` (son `-shm` décrit l'ancien fichier). `ensure_*_db` relève l'état avant création (`_held_before` :
`-shm` présent, principal absent ou vide) ; `_db_schema_fail(held=True)` + `disk I/O error` -> message dédié, jamais
« Supprimez le fichier ». Rien n'est supprimé : retirer `-wal`/`-shm` répare aussi (mesuré) mais deux créateurs
simultanés pourraient s'effacer leur journal (décision de l'utilisateur). Revue : le premier essai raté laisse le fichier
principal à 4096 octets (en-tête écrit par le passage en WAL, sans table) -> `_held_before` le compte aussi (`not
_db_has_schema`), chemin résolu (`realpath` : SQLite nomme le `-shm` d'après la cible d'un lien). `history.db` non
couverte (« restaurer depuis une sauvegarde » inchangé).

### Limitations connues (acceptées, pas de correctif prévu)

- **`DbDecrypt` et `cache.db` absent au moment de l'appel.** `_db_migrate_cache` ne fait rien si `cache.db` n'existe
  pas encore pour ce nick (rien à purger/recréer). Si `DB_ENCRYPT` reste `true` pour ce nick, le PROCHAIN processus
  qui crée `cache.db` (AD-12 : cache de `borg` de Report ; 1.0.168 : comme toute base neuve ; `Prune` ne la crée plus
  depuis 1.0.200 si elle est absente) le crée `siv1` d'emblée (comportement de création normal,
  indépendant de `DbDecrypt`) — alors que `diff.db` vient d'être repassé `plain`. Incohérence transitoire
  `diff.db=plain` / `cache.db=siv1` jusqu'à ce que l'opérateur mette `DB_ENCRYPT=false` pour ce nick ou relance
  `DbEncrypt`. Sans conséquence fonctionnelle (chaque base a sa propre DEK et son propre mode, lu indépendamment par
  `_open_db`) — juste une divergence de mode à connaître, visible via `DbStatus`.
- **`_check_disk_space` n'est évalué qu'une fois, avant le début de la boucle de migration**, pas réévalué à chaque
  lot. Un processus externe qui remplit le disque en cours de migration n'est pas spécifiquement détecté comme tel
  — l'écriture SQLite échouera alors avec une erreur sqlite3 générique (`disk I/O error`/`database or disk is
  full`), pas un message dédié « espace disque épuisé en cours de route ». Le mécanisme d'interruption/reprise gère
  ce cas SANS PERTE de données (la reprise recommence au dernier lot committé, comme n'importe quel crash), mais
  sans diagnostic ciblé au moment de l'échec.

### Vérification

`CodecSelfTest` (279 contrôles au total) : `_enc_header_cas`/`_enc_header_cas_delete` (succès/échec périmé,
`sqlite3.OperationalError` convertie en `DbModeError`), `_check_disk_space` (marge simulée), aller simple +
aller-retour `DbEncrypt`→`DbDecrypt` sur base temporaire (chemins ET `TreeHist` identiques avant/après),
interruption simulée à mi-lots (`PathCodec.encode` monkeypatchée pour lever après N appels) puis reprise (aucune
perte ni duplication, validation finale couvrant aussi les lignes migrées AVANT la reprise via l'échantillon
`legacy`), les trois refus de l'I/O matrix (`DB_ENCRYPT=false`, verrou d'opération simulé, espace disque insuffisant
simulé), `-D`/`-y` exclusifs, `DbRekey` (DEK inchangée, enveloppe renouvelée, refus sur base `plain`, échec de CAS
capturé en code 2), `DbStatus` + avertissement AD-6 (une fois par base) + `-n ALL` (CLI, s'étend à tous les nicks
configurés), le refus `DbModeError` de `_open_db` sur une base `migrating` pour tout rôle non-admin, et
`_db_migrate_cache` capturée par le même `except` que `_db_migrate_run` (jamais de traceback non attrapée).

Vérification manuelle réelle sur `demo.borghelperrc` (`demo-modules`, ~15 000 fichiers) : `Bkp` (déclenche
l'avertissement AD-6) → `DbEncrypt -D` (rapport) → `DbEncrypt -y` (~2,4 s) → `TreeHist`/`Search -f '*.ko'` en JSON
identiques octet pour octet à avant chiffrement → `DbDecrypt -y` → mêmes sorties de nouveau identiques (aller-retour
complet) → `DbEncrypt -y` puis `DbRekey -y` → `TreeHist` toujours identique → `DB_ENCRYPT=false` sur un nick refuse
bien `DbEncrypt -y` (code 2, base intacte).

---

## Migration de schéma

### Versionning (`db_meta`)

Chaque DB (`cache.db`, `diff.db`) contient une table `db_meta (key TEXT PK, value TEXT)` avec deux entrées permanentes :

- `schema_version` : entier correspondant aux constantes `DIFF_DB_SCHEMA_VERSION` / `CACHE_DB_SCHEMA_VERSION` du script
- `borghelper_version` : la plus récente version de borgHelper qui a ouvert la DB, parmi les versions munies de la règle de la story 129 (une version plus ancienne munie de la règle ne la réécrit plus ; une version d'avant la règle la réécrit encore)

À chaque ouverture (`ensure_diff_db` / `ensure_cache_db`) :
1. Si `schema_version` DB > constante attendue → erreur + exit (DB d'une version future)
2. Sinon → `borghelper_version` écrite seulement si la version du programme est strictement plus récente que la valeur stockée (ou si celle-ci est absente/illisible) ; confirmation de `schema_version`

Depuis 1.0.100 il y a deux notions distinctes : la version **maximale comprise** (constantes `*_SCHEMA_VERSION`,
refus si la base est plus récente) et la version **de base écrite** dans une base `plain`
(`*_BASE_SCHEMA_VERSION`, inchangée). `_check_set_meta(conn, max, db_path, base)` refuse `stored > max`, remonte une
base plus ancienne à `base` et ne réécrit jamais une base `plain` à `max` : un ancien binaire continue de l'ouvrir.
Seule la future `DbEncrypt` écrira `max`, ce qui exclut les anciens binaires des seules bases chiffrées.

La `schema_version` ne change **pas** à chaque release — seulement lors d'un changement structurel du schéma (ajout/suppression de colonne, nouvelle table, etc.).

| Constante | Valeur actuelle |
|-----------|-----------------|
| `DIFF_DB_SCHEMA_VERSION` (maximale comprise) | `11` (base écrite : `DIFF_DB_BASE_SCHEMA_VERSION` = `11`, 1.0.164) |
| `CACHE_DB_SCHEMA_VERSION` (maximale comprise) | `2` (base écrite : `CACHE_DB_BASE_SCHEMA_VERSION` = `1`) |
| `SCOPE_CACHE_DB_SCHEMA_VERSION` (borgHelperWWW, maximale comprise) | `2` (base écrite : `SCOPE_CACHE_DB_BASE_SCHEMA_VERSION` = `1`) |
| `PAGECACHE_DB_SCHEMA_VERSION` (borgHelperWWW, 1.37.0 : `pagecache.db`) | `2` (maximale comprise = base écrite ; une table d'un schéma plus ancien ou aux colonnes inattendues est recréée : pur cache, seul ce fichier est touché) |

### Migrations diff.db — table de correspondance version ↔ action

Chaque palier de `DIFF_DB_SCHEMA_VERSION` correspond à une ou plusieurs migrations, **auto-détectées par
introspection** (`PRAGMA table_info`, pas seulement par comparaison de `schema_version` — donc rejouables
sans risque même après une migration partielle ou un `schema_version` désynchronisé) et appliquées par
`ensure_diff_db()` avant toute autre opération :

| Version | Migration | Détection | Détail |
|---------|-----------|-----------|--------|
| 1 | — (schéma initial) | — | `diff_index`, `snapshot_file`, `archive_snapshot`, `archive_stats`, ... |
| 2 | Déduplication `archive_snapshot` | colonne `path` présente sur `archive_snapshot` | `_migrate_archive_snapshot()` : colonne `path` directe → `file_id → snapshot_file` |
| 2 | `snapshot_file.type` | colonne `type` absente sur `snapshot_file` | `ALTER TABLE snapshot_file ADD COLUMN type TEXT` — alimente la colonne « genre » de `TreeHist` |
| 3 | `snapshot_file.mode` | colonne `mode` absente sur `snapshot_file` | `ALTER TABLE snapshot_file ADD COLUMN mode TEXT` — droits unix ls-style (`{mode}` de `borg list`), colonne « droits » de `TreeHist` |
| 4 | `snapshot_file.owner` | colonne `owner` absente sur `snapshot_file` | `ALTER TABLE snapshot_file ADD COLUMN owner TEXT` — `{user}:{group} ({uid}:{gid})` de `borg list`, colonne « propriétaire » de `TreeHist` |
| 6 | `repo_stats` historique | colonne `op` absente sur `repo_stats` | `_migrate_repo_stats()` : ligne unique par nick (`INSERT OR REPLACE`) → historique append-only (`id` AUTOINCREMENT, `op`) — la ligne existante devient la première ligne `op='bkp'`, aucune valeur perdue |
| 7 | `bkp_status.start_notified_at` | colonne absente | `ALTER TABLE ADD COLUMN` + backfill (lignes existantes marquées déjà notifiées) ; 1.0.201 (story 79, D207) : les deux dans UNE transaction (`_add_columns_locked`, voir sous le tableau ; avant : ALTER en autocommit, verrou perdu avant le backfill -> lignes NULL). Le backfill marque toutes les lignes, Bkp en cours compris — divergence avec la copie vers `history.db` (non finie : NULL gardée), reportée |
| 9 | `bkp_status.changed_during_backup` / `read_errors` (1.0.118) | colonnes absentes | `ALTER TABLE ADD COLUMN` — écrites par `store_bkp_status_finish`, relues par `list_pending_bkp_status` : le watcher de borgHelperWWW les joint au payload de la notification de fin (`_send_bkp_push(..., warnings)`) ; NULL (Bkp antérieur) = omis du payload |
| 8 | `archive_stats.changed_during_backup` / `read_errors` (1.0.117) | colonnes absentes | `ALTER TABLE ADD COLUMN` — NULL = inconnu (archives antérieures, ou rattrapées par Index : ces statuts ne sont connus qu'au Bkp). *Depuis 1.0.139 : colonnes retirées (palier 10), mesures dans `history.db` `archive_measure` ; `store_archive_stats` ne porte plus C/E* |
| 10 | mesures → `history.db` (1.0.139) | tables `repo_stats`/`bkp_status` ou C/E non NULL présentes dans `diff.db` | `_migrate_to_history` (voir « Base de données `history.db` ») ; version de schéma **et** version de base à 10 |
| 11 | `snapshot_file` par version (1.0.164, story 27) | index unique sur `snapshot_file` (`PRAGMA index_list`) | `_migrate_snapshot_versions()` : reconstruction sans `UNIQUE(nick, path)` en une transaction, SQL seul (base chiffrée : chemins copiés tels quels, sans passphrase) ; ids, liens `archive_snapshot` et compteur `AUTOINCREMENT` gardés ; vue `archive_snapshot_v` retirée puis recréée (`ALTER TABLE … RENAME` refuse une vue qui cite la table supprimée, mesuré sur SQLite 3.37.2). Les lignes existantes restent partagées : le passé n'est pas reconstitué, seuls les snapshots suivants ont leurs versions. Version de schéma et de base à 11 : un binaire plus ancien refuse la base (`SchemaVersionError`), régénérable. Palier 2 adapté : une version par (chemin, taille, mtime) de l'ancienne table |

Paliers d'ajout de colonnes (2-4 `snapshot_file`, 7 et 9 `bkp_status`) — 1.0.201 (story 79, revue) : une seule étape,
`_add_columns_locked(conn, table, cols, fill=None)`, appelée seulement si la lecture sans verrou voit une colonne manquante :
`BEGIN IMMEDIATE`, table et colonnes relues sous verrou ; table présente et colonne absente -> `ALTER TABLE … ADD COLUMN`
puis son remplissage `fill[col]` dans la même transaction ; sinon rien. Avant : `ALTER` en autocommit sur l'état lu sans
verrou — un second ouvreur recevait « duplicate column name » (colonne ajoutée entre-temps) ou « no such table »
(`bkp_status` retirée par une migration vers `history.db` finie entre-temps), présentés comme « DB corrompue … Supprimez »
(code 1). Verrou non obtenu : transaction annulée, erreur levée (lecteur : `_reader_busy_skip` ; écrivain : « DB occupée »).

`ensure_diff_db()` est désormais garanti appelé (donc les migrations garanties appliquées) avant tout
accès à `diff.db`/`cache.db` depuis **Bkp**, **Index**, **Prune** et tous les autres consommateurs —
`prune()` ne passait par aucun `ensure_*_db()` avant 1.0.90, ce qui pouvait laisser `_cleanup_index_after_prune()`
et `clear_cache_nick()` opérer sur un schéma non migré.

Les lignes `snapshot_file` déjà écrites avant les migrations 2/3/4 gardent `type`/`mode`/`owner` à `NULL` jusqu'à
réindexation du snapshot — `indexsnap()` s'auto-répare au besoin (voir CHANGELOG 1.0.89/1.0.92/1.0.93) : un
`type IS NULL OR mode IS NULL OR owner IS NULL` détecté force un resnapshot complet une fois, sans
intervention manuelle. Depuis 1.0.164 (versions jamais réécrites), le contrôle ne porte que sur les versions liées à
l'archive que l'incrémental clonerait (dernière indexée avant la nouvelle) : des versions NULL restées liées à des
archives plus anciennes forceraient sinon un snapshot complet à chaque Index, jusqu'à leur purge.

---

## Sentry

Intégration optionnelle pour remonter les erreurs.  
DSN lu dans l'ordre :

1. Variable d'environnement `BORGHELPERC_SENTRY_DSN`
2. Fichier pointé par `BORGHELPERC_SENTRY_FILE`
3. Fichier `/usr/local/etc/borghelper-sentry`

`sentry_sdk.init()` est appelé avec `auto_enabling_integrations=False` : évite la découverte
automatique d'intégrations tierces (boto3, frameworks web, etc.) qui coûte ~100-180ms à elle seule
sur chaque invocation CLI, sans rapport avec cet outil. Les intégrations par défaut (`excepthook`,
`logging`, `dedupe`, `atexit`, `modules`, `argv`, `stdlib`, `threading`) restent actives — la capture
des exceptions non gérées n'est pas affectée. **Ne jamais ajouter `default_integrations=False`** à
côté : ça désactive aussi `excepthook`, qui est l'unique mécanisme de capture ici (`borgHelper`
n'appelle jamais `capture_exception()` explicitement).

---

## borgHelperWWW — résolution de la configuration (`BORGHELPERWWW_CONF`)

Trois couches, appliquées dans cet ordre (la première présente pour une clé donnée l'emporte, sans
écraser une couche déjà appliquée) :

1. **Options CLI** (`if __name__=='__main__':` — exécution directe uniquement) : chaque option
   fournie écrit directement la variable d'environnement `BORGHELPERWWW_*` correspondante
   (`os.environ[...]=...`), *avant* que quoi que ce soit d'autre ne s'exécute.
2. **Variables d'environnement déjà présentes** (positionnées par le shell/systemd avant le
   lancement du processus) : jamais écrasées par les couches suivantes.
3. **Fichier de conf** (`BORGHELPERWWW_CONF`, ini, section `[borgHelperWWW]` ou clés en `[DEFAULT]`) :
   lu par un bloc de code au niveau module (donc exécuté aussi bien en exécution directe que sous
   `uvicorn borgHelperWWW:app`, puisqu'il ne dépend que d'une variable d'environnement, pas de
   `sys.argv`). Pour chaque clé de `_CONF_KEYS` (`cfgfile`, `api_key`, `borghelper_bin`, `ui_file`,
   `timeout`, `host`, `port`, `trusted_proxies`), n'écrit `os.environ[BORGHELPERWWW_X]` que si cette
   variable n'existe **pas encore** — donc uniquement pour combler ce que les couches 1 et 2 n'ont pas
   déjà fourni.

Après ces trois couches, la résolution finale (`BORGHELPER_BIN=Path(os.environ.get(...))`,
`CFGFILE=os.environ.get(...)`, etc.) relit simplement `os.environ`, inchangée depuis avant
l'introduction du fichier de conf — la couche 3 n'est qu'un pré-remplissage de l'environnement, jamais
consultée directement par la suite du code.

`--host`/`--port`/`--trusted-proxies` (et leurs équivalents fichier de conf `host`/`port`/
`trusted_proxies`) ne sont consommés que par le bloc `uvicorn.run()` en exécution directe — sans effet
sous `uvicorn borgHelperWWW:app` externe (voir section suivante).

Mode dossier (1.32.0) : clés `cfgdir`/`master` de `_CONF_KEYS` ; les trois clés de mode (`cfgfile`, `cfgdir`, `master`,
`_MODE_ENV`) vont en bloc — un fichier ne les comble jamais si l'environnement ou la CLI ont déjà choisi un mode, ni depuis le
`[_borgHelperWWW]` d'un rc (`_apply_conf_section(..., from_rc=True)`). En CLI, `-C` retire de l'environnement un mode dossier
hérité, `--cfgdir`/`--master` retirent `BORGHELPERWWW_CFGFILE` ; les deux en CLI : refus.

---

## borgHelperWWW — mode dossier : plusieurs `.borghelperrc` (1.32.0, story 86, D194)

Lancement `--cfgdir <dossier> --master <rc>` (`BORGHELPERWWW_CFGDIR`/`_MASTER`, vides = absentes), exclusif de `-C`. Résolu au
niveau module juste après le fichier de conf ; `CFGFILE` vaut alors le chemin (lien) du maître (réglages de WWW, emplacement de
ses bases) — jamais le rc d'un nick. `--selftest` exige `-C`. Mode `-C` : chaque site garde son appel d'avant (`_bhn(n)` rend
`(_bh_paths, n)`, `_cfgread(n)` appelle `_bh_paths.borg.cfgread(n)`) ; seul écart voulu : le nettoyage horaire ne retire plus un
nom `préfixe:nick` (retour du mode dossier). Mesure de non-régression (ponctuelle, `work/s86/cmp86.py`, hors push selftest) :
38 requêtes identiques sur le bac lk, 1.31.19 et 1.32.0, trois variantes (sans groupes ; groupe `g` qui lit `la`/`lb` : 27
réponses 200 ; groupe `gs` borné par GROUPS_PATHS : 24 réponses 200, chemins filtrés et scopecache.db) — seuls la version, la
clé VAPID et le chemin de travail diffèrent. Elle ne couvre que ces requêtes.

**Liste du maître** (`_rc_parse_master`) : `[_borgHelperWWW_rc]`, `fichier = préfixe`, lue sans interpolation et avec un
`default_section` neutre (une clé de `[DEFAULT]` n'est jamais prise pour un rc), clés sensibles à la casse. Chemin du LIEN
(`abspath`) gardé pour `-C` et `BorgHelper` (préfixe des bases tiré du nom listé, comme la CLI) ; chemin réel seulement pour le
confinement sous le dossier, les doublons (un lien vers un fichier listé est un doublon) et l'identité d'un fichier (`_RcEntry.real`).
Préfixe validé par `_valid_nick_name` de borgHelper. Chaque rc listé est ouvert puis analysé comme `BorgHelper.__init__` le lit
(`_rc_cache_dir`). Deux rc au même `CACHE_DIR` : refus — `_DB_CFG_READERS` (borgHelper, résolution paresseuse de la passphrase par
`_open_db`) est indexé par `CACHE_DIR`, le dernier BorgHelper construit gagnerait ; `cleanup_scan` d'un rc y verrait les fichiers de
l'autre comme des nicks retirés ; deux rc de même nom de fichier (sous-dossiers) ont le même préfixe de base
(`_db_name_from_cfg`) : au même `CACHE_DIR`, mêmes fichiers. `BorgHelper` impossible à construire (`CACHE_DIR` non créable) :
problème de liste.

**État** (`_RcState`, `_RC`) : `entries` {préfixe: `_RcEntry`} dans l'ordre de la liste, `unavailable` (listés, absents ou
illisibles), `master`. `_rc_live()` compare la signature (mtime_ns, taille, inode, ctime_ns) du maître et des rc de la dernière
liste, prise AVANT la lecture (une écriture pendant la relecture est revue à l'appel suivant) ; changée : relecture sous
`_RC_LOCK` (`_rc_build`, BorgHelper d'un rc gardé tant que chemin, fichier réel et CACHE_DIR sont les mêmes). Liste invalide :
`[WARN]` une fois, ancienne liste gardée, `_RC['failed']` (aucun nettoyage d'abonnement, aucune entrée borg proposée) ; rc
indisponible : `[WARN]` une fois, retiré de `entries`. Rc devenu illisible dans une liste gardée : `_rc_bare_nicks` -> [],
`_cfgread` -> None (jamais une erreur). Démarrage (`_rc_startup`) : tout problème en `[ERREUR]` puis `sys.exit`, avant la
création de toute base. Requête : le middleware fige l'état et les nicks de chaque rc (`_RC_REQ`, contextvar recopiée dans les
fils d'anyio) — `ALL` développé une fois pour le contrôle des droits et l'exécution. `_bh_paths` = BorgHelper du maître
(scopecache.db, push.db, préférences push).

**Résolution** : nick exposé `préfixe:nick` (préfixe sans « : »). `_rc_entry_of` -> (entrée, nick nu) ; `préfixe:ALL` inconnu ;
`_bhn` -> (BorgHelper du rc, nick nu) ou HTTPException 404 ; `_cfgread` -> section ou None ; `_rc_groups` : liste vide -> 404.
Clés internes par nick (`_RECONCILE`, `_BKPSTATE_LAST`, `_ROSTER_LAST`, `_PROBES`, `_SCHEMA_BUSY`, `_NICK_CODEC_MEMO`,
`_RESPONSE_CACHE`, lignes de scopecache.db, `overdue_alerts`, préférences push) : nom exposé ; appels de borgHelper : nick nu,
BorgHelper du rc. `_rc_scrub_all` retire les chemins de rc du détail d'une erreur de configuration (`_check_external_ops`).

**Lancements** : `_build_borghelper_argv_env(..., cfgfile=)` — obligatoire en mode dossier (RuntimeError sinon). `_exec_dir` :
`_rc_groups` (`ALL` : `-n ALL` par rc qui a des nicks ; absent : sans `-n` ; liste : nicks nus de ce rc), un borgHelper par rc,
séquentiels. Plusieurs rc pour Report `-l`, RepoHistory, ArchiveHistory, LstBkpFls, DiffBkp, IdxTop/DiffTop `-j` : 400 avant tout
lancement (`_ONE_RC_CMDS`, décision 11). Délai dépassé au k-ième rc (k > 1) : parties faites + marqueur `[ERREUR]`, code 124.
`_rc_scrub` (stderr) : chemins du rc (lien, réel, forme JSON) -> `<rc préfixe>`, « borgHelper -c » -> « borgHelper -C <rc préfixe>
-c » ; `_rc_scrub_out` (stdout) : seulement « … pas trouvé dans <rc> » et « Fichier <rc> absent », ligne entière — jamais les
données. `_merge_parts` : un rc -> `_expose_stdout` ; plusieurs -> code max, stderr sous `── préfixe ──` ; JSON demandé (`-j`,
`-R`) : objets réunis, sortie non objet d'un rc dans stderr ; sinon objets réunis s'ils le sont tous, texte concaténé sinon.
`_merge_json` : même clé, valeur différente -> `préfixe:clé` (objets réunis récursivement) ; Report : `Totaux` = `_report_totaux`
(somme des Totaux affichés : au plus 0,005 unité affichée d'écart par rc). `_expose_json` : clés des lecteurs multi-nicks, champ
`nick`, Report : summary/backups, `nom`, `bkp_voisin.nick`, champ au nom du nick d'une ligne d'archive. DuIdx `-j` sur plusieurs rc :
`-R` puis `_recompute_duidx`, `error` « préfixe : … » de chaque rc gardée, aucune ligne -> `{}`. `_launch_bkp_detached` : un
détaché par rc ; refusé sur certains rc seulement : `_PartialLaunch` -> 500 qui dit les rc lancés. `_reconcile_run` : `_argv_env_for`.

**Empreintes** : `_cache_db_paths`, `_capture_fingerprints` (`cfgfile:` = mtime du rc du nick), `_bkp_markers_state` (marqueurs de
chaque rc). Constat mesuré en story 86 (bac lk, Python système, les deux modes, 1.31.19 compris) : le `-wal` vide d'une base
est recréé par chaque lecture — sa date change, l'empreinte des routes à périmètre aussi : leurs lignes de scopecache.db ne sont
jamais resservies (non corrigé ici).

**Nettoyage** (`_dir_cleanup_scan`) : fichiers borgHelper = réunion des `cleanup_scan` des rc ; entrées borg = intersection par
id des scans des rc qui ont des nicks (`_borg_leftovers` ne dépend des dépôts d'un rc que pour un emplacement ABSENT) ; rc listé
indisponible ou liste invalide : aucune entrée borg (doute).

**Abonnements** (`_migrate_push_bare_nicks`, démarrage, décisions 7 et 9) : nom sans « : » que le MAÎTRE a -> `maître:nick` dans
`scope_nicks` et `hosts` (réglages de la forme préfixée gardés si les deux existent), et dans `overdue_alerts` (« #sentry »
compris, `UPDATE OR IGNORE`) ; sinon `[WARN]` par nom (« jamais rattaché à » l'homonyme d'un autre rc), laissé. Essai à blanc sur
une copie, écriture seulement si quelque chose change. **Préfixe réattribué** (décision 10, `_rc_files_check`, à chaque liste
prise) : `<préférences push sans .json>-rc-files.json` (à côté des préférences, verrou `.lock`, écriture atomique) mémorise le fichier
réel (relatif au dossier) de chaque préfixe vu ; autre fichier -> préfixe dans `_RC['suspended']` : `_push_muted` rend « préfixe réattribué » (aucun
envoi), `_check_overdue` s'arrête (ni push ni Sentry de retard), `[WARN]` une fois ; jamais réécrit pour un préfixe connu (reprise :
ancien fichier remis, ou ligne retirée par l'administrateur). `_push_prune_keep` garde en mode dossier : nick connu, nom nu, nick
d'un rc indisponible ou d'un préfixe suspendu ; tout si la dernière relecture a échoué ; en mode `-C` : tout nom préfixé.
Notification : nom exposé (décision 8).

**Login** (mode dossier) : `nickname` `préfixe:nick` obligatoire, préfixe servi, nick nu validé ; `_default_section_groups(nick)`
lit le `[DEFAULT]` du rc du préfixe (droit admin d'un nick neuf ; inconnu : {} -> 403).

**Garde AST** (push selftest) : hors `push_selftest`, `_bh_paths` et `CFGFILE` ne sont lus que par une liste exacte de fonctions.

**Revue 2** : `_check_group_access` — `nick` absent = défaut de la route (`_ROUTE_NICK_DEFAULT`, tous les nicks), contrôlé
(correctif de sécurité, mode `-C` compris). `_rc_build` : CACHE_DIR d'un rc indisponible réservé (`_RC['known_cache']`), liste
entière validée (`_rc_dir_usable`, rien créé) avant toute construction de BorgHelper, `_DB_CFG_READERS` rendu si une
construction échoue. `_rc_live` : fichiers servis toujours surveillés sous une liste refusée, nouvel essai toutes les `_RC_RETRY`
s, mémoire des préfixes dans la signature, `on_build` gardé (`[WARN]`, jamais une erreur), `[WARN]` section `[_borgHelperWWW]`
d'un rc ajouté à chaud ; maître relu par `realpath` à chaque construction. Middleware : `_rc_req_new` par `run_in_threadpool` ;
`_rc_snapshot` autour des passes du watcher, du contrôle de schéma et du nettoyage horaire. `_rc_groups(nick, cmd, args, skipped)`
: `ALL`/absent -> liste explicite des nicks de l'instantané, moins ceux dont `command_op(cmd)` n'est pas permis (`op_allowed`, comme
`-n ALL` de la CLI) ; groupe vide : rien lancé. `_rc_launch_check` (chaque lancement) : CACHE_DIR relu dans le rc = celui de
l'état servi, sinon 503. `_exec_dir` : `X-Borg-Passphrase` sur plusieurs rc -> 400. `_SCOPED_CALL` (`_scoped_exec`) : sortie non
JSON d'un rc jamais recopiée pour un appelant à périmètre. `_cfgread` (mode dossier) : erreur de configparser remontée (500
« configuration illisible »). Report : champ nick d'une sauvegarde renommé seulement si sa valeur est la clé de la ligne.
Mémoire des préfixes (`PUSH_RC_FILES`) : identité = chemin réel relatif au dossier (`_rc_ident`), suspensions calculées avant
l'écriture, doute (illisible, verrou) -> préfixes non prouvés inchangés dans ce processus (`_RC['proven']`) suspendus, fsync.
`_push_suspended` : 409 à l'abonnement et au PATCH, hôtes suspendus hors du périmètre et de la synchro, `/access`
`suspended_prefixes`/`prefix_suspended` (mode dossier). Migration : `db_meta` `dirmode_migrated` (une fois par push.db), ligne nue
d'`overdue_alerts` retirée si la préfixée existe. `--selftest` refusé dès la résolution du mode. **Limite** : DuIdx `-R` sur
plusieurs rc lit les lignes brutes de chaque rc entières en mémoire.

**Revue 3** : `_single_nick_scope(request, nick, for_restore)` (LstBkpFls, DiffBkp, `require_path_in_scope` : Restore, Restore -L,
téléchargements) — périmètre de chaque nick de `_nick_list(nick)` ; appelant à périmètre sur l'un d'eux : `nick` doit être
exactement ce nick unique (`ALL`, vide, espaces, liste, doublon -> 400). `_rc_groups` : `nick=''` -> 404 (seul `None` = défaut de la
route) ; `stats` sans nick -> chaque rc ayant des sections, sans `-n` ; opération de Restore lue `read` seulement si `-L` est un
drapeau (`_opt_values`), jamais la valeur de `-f`. `_check_group_access` : `/stats` sans nick contrôle `_stats_sections()` (sections
de `stats(None)` : toutes sauf DEFAULT et `_*`, via `_rc_sections`). Mode dossier : `BORGHELPERC_RUNTIME_PASSPHRASE` dans
l'environnement -> refus au démarrage. `_apply_conf_section` : `BORGHELPERWWW_CFGFILE` présent (même vide) et section sans
cfgdir/master -> jamais comblé (1.31.19). Abonnements : hôtes suspendus filtrés de `body.hosts` (POST, PATCH) sans 409 ; ceux de
l'entrée existante gardés (`_set`, `_sync`). `/access` : `suspended_prefixes`/`prefix_suspended` limités aux nicks de niveau ≠ none.
Migration : marque `dirmode_migrated` seulement si les préférences ont été lues (`probe is not None`) ; marque posée : `[WARN]`
par nom nu restant. Mémoire des préfixes : `_rc_on_build` — échec -> `_RC['mem_retry_at']` (nouvel essai à l'échéance dans
`_rc_live`, même sans changement de fichier), `[WARN]` une fois. **Limite** (row 54) : la liste explicite est filtrée par
`op_allowed` sur l'instantané de la requête ; un nick devenu externe (rc modifié) entre ce filtre et le lancement fait sortir
l'enfant en code 4 (`require_op` d'un nick nommé) — tout son rc sauté pour cette requête, là où `-n ALL` n'aurait écarté que lui.
Fenêtre étroite (une modification du rc pendant la requête), aucune action faite à tort.

**Push selftest** (27 contrôles depuis 1.32.1 ; 26 en 1.32.0) : liste du maître (liens), sorties exposées/fusionnées (appelant à périmètre, colonne au nom d'un
nick), nettoyage, correctif `nick` absent (mode `-C`, chaque route à défaut, sans droit 403 / avec droits inchangé), route à un nick
à périmètre (mode `-C` : 20 formes refusées sans lancement, témoin lancé), `/stats` sans nick (section à clé ALL contrôlée), nettoyage
en `-C`, miroir DuIdx, garde AST, 14 démarrages (refusés et valide), précédence des modes (`--selftest` : aucun fichier créé),
passphrase d'environnement refusée en mode dossier, `cfgfile` vide en `-C`, migration réessayée après préférences illisibles, puis un
enfant RÉEL en `--cfgdir/--master` : noms, `[_borgHelperWWW]` du maître seul, bases de WWW au maître, fichiers par préfixe, argv de
chaque borgHelper lancé (listes explicites, passphrase multi-rc 400, 503 au lancement), 400 de la décision 11, lancement partiel et
délai, nick inconnu (comparé à la CLI), groupes, périmètres et Login par rc, migration (maître seulement, une fois, ligne nue
retirée) et nom de la notification, rechargement à chaud (ajout, modification, retrait, doublon, rc illisible et absent, préfixe
réattribué : alertes, 409, `/access`, doute, levée ; CACHE_DIR inutilisable ou réservé, lien, écriture pendant la relecture,
instantané de requête), lectures réelles par rc (dépôts du bac : LstBkp, Report, TreeHist, téléchargements, invalidation des
caches par rc, DuIdx `ALL`, `/access`, watcher, rapprochement). Les lectures réelles exigent deux nicks à dépôt local et
`BORG_EXE` (bac lk) : FAIL sinon.

**UI groupée par rc (1.32.1, UI 1.25.0, story 86b)** : `/access` `rc_order` (mode dossier seulement, dans `_dir`) =
`[p for p in _rc_state().entries if p in préfixes lisibles]` — l'ordre de `_RcState.entries` est celui des lignes
`[_borgHelperWWW_rc]` du maître (`_rc_build`), préfixes lisibles = ceux d'au moins un nick de niveau ≠ none (même ensemble que
`suspended_prefixes` ; aucune confidentialité ajoutée : `nicks` liste déjà tout nick, `level:"none"` compris). UI : `rcOrder()` (null sans `rc_order` : mode `-C`, listes plates — rendu de 1.24.3) et un seul utilitaire
`nickGroups(nicks, order)` -> `[{prefix, items:[{nick, bare}]}]` (ordre exposé, puis préfixes hors ordre triés, puis noms sans
préfixe `''` ; nicks nus triés par comparaison de chaînes, comme `.sort()`) utilisé par `loadMachines` (cartes, barre de liens),
`reloadMachineCard` (titre nu) et `renderHostsTable` (sous-titres `tr.notif-group`). Repli : `localStorage` `bhww_rc_collapsed`
(tableau de préfixes, réduit aux préfixes affichés à chaque `loadMachines` ; illisible ou stockage indisponible : `[]`, tout
déplié). Titre : `h3` > `button.rc-group-btn` (`aria-expanded`, `aria-controls` = id `rcg-<rang>` du corps). `showRcGroup` met à
jour le DOM seul (lien rapide, `onMachinesJumpClick`), `setRcGroupCollapsed` le DOM et la mémoire (clic, `onMachinesListClick`),
`rcGroupRefresh` relit le signe d'erreur sur les cartes (`.machine-card h3.nick-err`) du groupe. `machineCardLabels` : titre de
chaque carte tel que la liste l'a dessiné, repris par `reloadMachineCard` (jamais relu sur un `/access` plus récent).
Notifications abonné : `scope_nicks` figé (AD-4) groupé tel quel — préfixe illisible ou disparu : sous-titre après l'ordre. Push selftest : contrôle
« /access rc_order » (ordre, maître inversé à chaud, droits).

---

## borgHelperWWW — IP client réelle derrière un reverse proxy (`FORWARDED_ALLOW_IPS`)

`borgHelperWWW` se lance de deux façons, chacune avec sa propre mécanique pour faire remonter l'IP
client réelle (`X-Forwarded-For`) dans les logs d'accès et `Request.client.host` plutôt que l'IP TCP
brute du reverse proxy :

### Exécution directe (`python3 borgHelperWWW ...`)

Le code appelle explicitement `uvicorn.run(app, ..., proxy_headers=True, forwarded_allow_ips=...)` —
`forwarded_allow_ips` vient de `os.environ.get('BORGHELPERWWW_TRUSTED_PROXIES', '127.0.0.1')`, lui-même
alimenté par l'option CLI `--trusted-proxies` (voir README.md, section « Derrière un reverse proxy »).
Ce chemin ne lit **pas** la variable `FORWARDED_ALLOW_IPS` native d'uvicorn — c'est
`BORGHELPERWWW_TRUSTED_PROXIES` qui fait foi ici, propre au projet, pour rester cohérent avec le
préfixe `BORGHELPERWWW_*` des autres réglages (`BORGHELPERWWW_HOST`, `BORGHELPERWWW_PORT`, etc.).

### Lancement externe (`uvicorn borgHelperWWW:app ...`)

Arrêt : `_make_server` n'est pas utilisé — un téléchargement dont le client ne lit plus retient uvicorn 0.54 malgré deux SIGTERM
et deux SIGINT (mesuré, story 73). `--timeout-graceful-shutdown N` (absente d'uvicorn 0.15) annule les requêtes encore en cours
après N s : borg arrêté par la fin du lifespan / `atexit`, entrée `lock.roster` possible, `[req]` « (client parti) », `_MEI*`
possibles ; toute requête longue (`/restore`, Prune, DelBkp) est coupée de même. Voir README (installation, « Arrêt »).

Ici, uvicorn possède seul `sys.argv` et son propre cycle de vie — le code Python de `borgHelperWWW`
n'a plus la main sur la construction du serveur, donc `BORGHELPERWWW_TRUSTED_PROXIES` est **sans
effet**. C'est le mécanisme natif d'uvicorn qui s'applique directement :

- `proxy_headers` : **activé par défaut** dans uvicorn (`Config.__init__`, paramètre
  `proxy_headers: bool = True`) — pas besoin de le passer explicitement, mais l'option CLI
  `--proxy-headers` / `--no-proxy-headers` permet de l'activer/désactiver explicitement.
- `forwarded_allow_ips` : résolu ainsi par uvicorn (`uvicorn/config.py`, `Config.__init__`) —
  ```python
  if forwarded_allow_ips is None:
      self.forwarded_allow_ips = os.environ.get("FORWARDED_ALLOW_IPS", "127.0.0.1")
  else:
      self.forwarded_allow_ips = forwarded_allow_ips
  ```
  Donc, par ordre de priorité : l'option CLI `--forwarded-allow-ips <ip/cidr[,ip/cidr...]|*>` si
  fournie, sinon la variable d'environnement **native** `FORWARDED_ALLOW_IPS` (sans préfixe
  `BORGHELPERWWW_`), sinon `127.0.0.1` par défaut — le même défaut que le chemin d'exécution directe,
  ce qui rend le comportement identique dans les deux modes de lancement **sans configuration
  supplémentaire** tant que le reverse proxy tourne sur la même machine (le cas le plus courant).
- La connexion TCP brute doit elle-même provenir d'une IP listée dans `forwarded_allow_ips` pour que
  son `X-Forwarded-For` soit pris en compte — sinon l'IP de connexion réelle est conservée telle
  quelle (protection contre l'usurpation d'IP par un client qui forgerait ce header lui-même).

Exemple, reverse proxy sur un hôte distinct :
```bash
export FORWARDED_ALLOW_IPS=10.0.0.5
uvicorn borgHelperWWW:app --host 0.0.0.0 --port 8000 --workers 2
# ou, équivalent, sans variable d'environnement :
uvicorn borgHelperWWW:app --host 0.0.0.0 --port 8000 --workers 2 --forwarded-allow-ips 10.0.0.5
```

---

## borgHelperWWW — préfixe des routes API (`APIRouter`, tiers bootstrap)

Toutes les routes métier (`/stats`, `/lstbkp`, `/download/file`, etc.) sont déclarées avec
`@router.get(...)`/`@router.post(...)`/`@router.delete(...)` sur un `APIRouter()` créé juste après
`app=FastAPI(...)`, puis montées en une seule fois en fin de fichier :

```python
app.include_router(router, prefix=API_PREFIX)
```

`API_PREFIX` (résolu depuis `BORGHELPERWWW_API_PREFIX`, défaut `/api`) est normalisé au moment de sa
résolution — `.rstrip('/')` puis ajout d'un `/` de tête si non vide — de sorte qu'une valeur `/`
devient `''` (aucun préfixe) et qu'une valeur `/api/` devient `/api` : Starlette/FastAPI exigent que
`prefix` soit soit vide, soit commence par `/` et ne se termine jamais par `/` (`include_router` lève
sinon une `AssertionError` au démarrage).

**Trois routes restent déclarées directement sur `app`** (`@app.get(...)`, jamais sur le routeur) —
`/`, `/version`, `/healthz` — délibérément, pour rester **joignables sans connaître `API_PREFIX` à
l'avance** : c'est le problème d'amorçage (bootstrap) résolu ainsi — la page web (`/`) est chargée en
premier, son JavaScript interroge immédiatement `GET /version` (toujours à la racine, jamais préfixé)
qui lui répond notamment `api_prefix`, valeur que le client stocke (`API_PREFIX` côté JS) et préfixe
lui-même à tous ses appels ultérieurs (`apiCall()`, `downloadViaFetch()`) vers le reste de l'API.
`/healthz` reste aussi hors préfixe : un superviseur/orchestrateur (Kubernetes, systemd…) a une sonde
de liveness configurée une fois pour toutes à un chemin fixe, sans notion d'API métier versionnée.
`/docs` et `/openapi.json` (natifs FastAPI, non déclarés dans ce fichier) restent eux aussi à leur
emplacement par défaut — ils listent automatiquement les routes du routeur avec leur préfixe effectif,
sans configuration supplémentaire.

---

## Adresses partageables de l'UI (`borgHelperWWW` 1.26.0 / UI 1.14.0, `spec-ui-deep-links`)

**Serveur.** `ui_deep_link()` renvoie `_UI_HTML` sur `/serveur/{nick}`, `/historique/{nick}`,
`/explorer`, `/explorer/{rest:path}`, `/notifications` — sur `app` comme `/` (sans `X-API-Key`,
`require_user` s'applique via le middleware). Aucune route du routeur ne porte ces noms, même avec
`API_PREFIX` vide (contrôlé par `push_selftest` sur les routes du routeur sans préfixe : aucune ne
commence par `/serveur`, `/historique`, `/explorer`, `/notifications` — collision de motifs incluse). Repli `_ui_fallback_404` (gestionnaire de
`starlette.exceptions.HTTPException`) : sert la page avec un **404** uniquement si aucune route n'a
correspondu (`'endpoint'` absent du scope — un `HTTPException(404)` levé par une route garde son JSON),
méthode `GET` et `Accept` contenant `text/html` (navigation navigateur). Tout autre cas délègue au
gestionnaire FastAPI par défaut : un client API garde `{"detail":"Not Found"}`.

**UI.** Fonctions pures `routePath(état)` (vue → adresse ; `null` pour la connexion, qui n'a pas
d'adresse) et `parseRoute(pathname, search)` (adresse → `{view, nick, path, archive}` ou
`{view:'view-machines', invalid:true}`), segments encodés un à un (`encodeURIComponent`, un `%` mal
formé → invalide). Deux points de synchronisation seulement :

- `showView()` et `loadBrowse()` (partie synchrone, avant tout `await`) appellent `syncUrl()`, qui fait
  `history.pushState` si l'adresse calculée diffère de la courante — pas de doublon quand
  `openBrowse()` passe par les deux.
- `applyRoute()` (démarrage, après `doLogin`, `popstate`) rejoue l'adresse courante. Il attend
  `versionsReady` (promesse de `loadFooterVersions` : `API_PREFIX`, `allowDestructive`, `pushInfo`
  connus avant d'ouvrir quoi que ce soit), charge toujours les droits (`myAccess`, sinon
  `loadMyAccess()` — badges d'en-tête inclus), vérifie le nick (`level!=='none'`, un nick absent =
  inconnu ; droits indisponibles → on laisse l'API trancher), **puis** pose `routeApplying`, qui
  neutralise `syncUrl()` pendant l'appel synchrone de `openMachine`/`openHistory`/`loadBrowse`… :
  rejouer une adresse n'empile jamais d'entrée. Après l'attente, abandon si la clé a disparu (`/access`
  en 401 → `logout()` a réaffiché la connexion) ou si `routeSeq` a bougé — Précédent/Suivant rapides, ou
  navigation de l'utilisateur (`syncUrl()` incrémente `routeSeq` à chaque `pushState`). Refus (inconnu
  ou sans droit, message identique), adresse invalide et `/notifications` sans push disponible →
  `history.replaceState('/')` + liste. En fin d'application, l'adresse est remplacée par sa forme
  canonique (`routePath`) : `/serveur/a%3Ab` et `/serveur/a:b` ne créent pas deux entrées.
  Pendant l'attente, la section de connexion (seule visible par défaut dans le HTML) est masquée.

`doLogin` et `logout` remettent `myAccess` à `null` (droits de la nouvelle clé, jamais ceux de la
précédente) ; `doLogin` appelle `applyRoute()` au lieu d'afficher la liste ; `logout` ne touche pas
l'adresse (la connexion suivante y revient) et vide la liste des serveurs, la barre de liens et `machineCardsByNick`
(UI 1.29.0 : rien de la session précédente pour la suivante).

**Page de garde rapide (UI 1.29.0, story 104).** Un seul `GET /access` par chargement, un seul `GET /report` bloquant, aucun appel par
carte (`loadHistoryInline` et le bloc « 10 dernières sauvegardes » n'existent plus).
- *Connexion* : `doLogin` valide la clé par `loadMyAccess(info)` (`info` reçoit `httpStatus`/`stderr` : 401 → « Clé API invalide. »,
  statut 0 → le message de la requête, clé oubliée dans les deux cas) puis appelle `applyRoute(access)`.
- *`seed`* : paramètre de `applyRoute`, `showMachines` et `loadMachines` = réponse `/access` du chargement en cours. Trois états :
  `undefined` (non lue : le consommateur la lit, une fois), objet (lue : réutilisée), `null` (lue **en vain** : 500, 403 `require_user`,
  JSON illisible, réseau — jamais relue dans ce chargement ; `nickAccessible(nick,tried)` ne relit pas non plus ; le message « droits/
  périmètre indisponibles » est gardé dans `accessError` et réécrit par `loadMachines`). Rafraîchir, ← Serveurs et la fin de ▶ Backup
  appellent sans argument (`/access` relu) ; Précédent/Suivant avec droits connus : `applyRoute` ne relit pas, `loadMachines` relit une fois.
- *Affichage progressif* (`loadMachines`) : `/access` → `drawMachineList(nicks lisibles, null)` (cartes sans ligne : `machineRowHtml(null)`
  = `<tr class="card-row-pending">`, titre et badges de `/access`) ; `#machinesList` porte `aria-busy="true"` jusqu'à la fin (`finally`) ;
  `/report` → `fillMachineCard(nick,ligne)` **sur place** si ses nicks sont ceux de `/access` (ligne, contenu du `h3` par `machineHeadHtml`,
  classe `nick-err`, lien rapide `jump-err`, `rcGroupRefresh` : les boutons, le focus, un « Lancement… » en cours et un groupe déplié par
  un lien rapide ne sont pas touchés ; une carte déjà remplie par `reloadMachineCard` est laissée) ; sinon `redrawMachineList` (liste de
  Report, comme avant) qui conserve les boutons « Lancement… » et les groupes dépliés à l'écran. `machineCardHtml` = `machineHeadHtml` +
  `machineRowHtml` (même rendu qu'avant, vérifié à l'octet par le test). `/report` en erreur ou illisible : message, liste, barre de liens
  et `machineCardsByNick` vidés ; rapport partiel (JSON lisible) : liste dessinée **et**
  `partialReportLines(lisibles de /access, résumé, stderr)` dans `machinesError` — « Serveurs absents du rapport : X, Y » (nicks lisibles
  de `/access` absents du résumé) puis les seules lignes `[ERREUR]` du `stderr` (marqueur de délai d'un rc du mode dossier, code 124, sous
  « ── préfixe ── » : `_exec_dir`/`_merge_parts`). Jamais les `[WARN]` ni les lignes d'état (`_bkp_live` « Bkp en cours », `_open_db`
  « base non chiffrée », rc accessible au groupe, migration) : `report_offline` rend le code 1 et ce stderr dans l'usage ordinaire (nick en
  retard, sans archive, stockage presque plein, Bkp en cours). Les messages s'ajoutent (`addMachinesError`, une ligne chacun,
  `#machinesError{white-space:pre-line}`) : « Serveur inconnu ou inaccessible… » et « droits/périmètre indisponibles » ne sont jamais
  remplacés.
- *UI 1.30.0 (story 104d)* : la liste lit `GET /frontpage` au lieu de `/report` — voir « Page de garde à facettes » plus bas.
- *Fin de Bkp pendant le chargement* : `pollAccess` appelle `requestCardReload(nick)` : liste en chargement (`machinesLoading`) → nick noté
  dans `machinesReloadAfter`, `reloadMachineCard` après la mise à jour finale (`endMachinesLoad`) ; sinon aussitôt.

**Page de garde à facettes (UI 1.30.0, borgHelperWWW 1.37.0, story 104d), côté navigateur.** `loadMachines` appelle `GET /frontpage` (sans `nick` :
le serveur ne sert que les nicks lisibles) et en tire `summary[nick]` (la `row`) et `states[nick]` (`ok`/`stale`/`pending`) ; les cartes de `/access`
sont remplies SUR PLACE comme en 1.29.0 (`fillMachineCard(nick,row,state)`) ou la liste est redessinée (`redrawMachineList(nicks,summary,states)`) quand
les nicks diffèrent. `machineRowHtml(s,stale)` : une ligne `stale` est `<tr class="card-row-stale">` avec `<span class="stale-mark" role="img"
aria-label="mise à jour en cours">⏳</span>` devant la date — la ligne précédente n'est JAMAIS affichée sans marque (OQ-1 A, OQ-2 A) ; `pending` : la ligne
`card-row-pending` d'avant (« ⏳ état en cours de chargement… »). `fillMachineCard` remplace aussi une ligne `card-row-stale` (sélecteur
`.card-row-pending, .card-row-stale`) : une ligne `ok` déjà posée (carte rechargée par `reloadMachineCard`) n'est jamais touchée.
*Relecture* (Q104d-2 A) : `startFrontPoll(seq,states)` (nicks non `ok`) puis `scheduleFrontPoll` : une minuterie de `FRONT_POLL_MS` (2000) qui
appelle `frontPollTick` — `GET /frontpage?nick=<ces nicks>` (liste `asked` FIGÉE avant l'attente : un nick ajouté par une fin de Bkp pendant la requête n'est jamais jugé « disparu »),
`fillMachineCard` pour chaque ligne reçue, un nick `ok`, disparu ou à **Bkp vivant** (`live.bkp_running`) sort de l'ensemble (la fin du Bkp, vue par `pollAccess`, le remet : `reloadMachineCard` -> `addFrontPoll`) ;
une 304 (`apiCall` : `{httpStatus:304, notModified:true}`, jamais lue comme JSON) garde l'état affiché ; `startFrontPoll` et `addFrontPoll` effacent le message d'expiration ; `machineRowHtml(s,stale,bkp)` : carte à Bkp vivant
« ⏳ Bkp en cours : ligne mise à jour à sa fin » ; liste vide AVEC `[ERREUR]` : « Liste des serveurs indisponible » (jamais « Aucun serveur déclaré ») ;
fini quand l'ensemble est vide ; au-delà de `FRONT_POLL_MAX_MS` (60000) depuis le chargement : `setFrontHint` (région `#machinesPending`,
`role="status"`) invite à Rafraîchir — jamais de boucle. Horloge et minuterie par `uiNow`/`uiLater`/`uiCancel` (le test les remplace : aucun délai
réel). `stopFrontPoll` : nouveau `loadMachines`, `showView` d'une autre page, `logout` ; `frontPollTick` ne fait rien (et arrête) si la vue ou le chargement ont changé.
`reloadMachineCard` (fin de Bkp) lit `GET /frontpage?nick=` : ligne `ok` posée ; `stale` posée marquée puis `addFrontPoll(nick)` ; `pending` : carte gardée, `addFrontPoll`.
Le test (`borgHelperWWW_ui_test.js`) simule `/frontpage` à partir de la réponse de Report du décor (`h.front`, états par nick `h.states`) et une horloge simulée
(`mkClock`) : états, relecture à 2 s, 29 relectures avant 60 s puis message, Rafraîchir, arrêts (autre page, nouveau chargement, déconnexion, erreur passagère), fin de Bkp.

**Titre (UI 1.15.0).** Fonction pure `pageTitle(état)` ; `syncUrl()` fixe `document.title` à chaque
synchro, y compris pendant `routeApplying` (rejeu d'une adresse), et **après** `pushState` : posé
avant, il renommerait l'entrée d'historique précédente.

**Limite connue.** Un nick contenant `/` s'encode `%2F`, mais Starlette décode le chemin avant le
routage : `/serveur/a%2Fb` ne correspond pas à `/serveur/{nick}` (repli 404 → liste). Sans objet pour
les nicks réels (noms d'hôtes).

**Vérification.** `push_selftest` (routes, non-masquage, repli 404) ; `borgHelperWWW_ui_test.js`
(versionné, Node sans dépendance ni DOM) : extrait `routePath`/`parseRoute`/`pageTitle` du HTML par appariement
d'accolades et vérifie la matrice — analyse, adresses invalides, aller-retour d'encodage
espace/`é`/`#`/`?`/`&`/`=`/`%`/`:`, archive — code de sortie 1 au moindre échec. Ponctuellement (script
non versionné) : parcours complet dans Chrome headless piloté par CDP, avec `api_prefix` `/api` puis `/v1` (lien sans session → connexion →
répertoire, rechargement, navigation, 4× Précédent + Suivant sans nouvelle entrée, refus, adresses
inconnues, archive encodée, copie du lien, adresse non canonique, `/notifications`,
déconnexion/reconnexion, clé expirée ; UI 1.15.0 : titres de chaque page et après Précédent, clic de
notification via le vrai `borgHelperWWW_sw.js` — onglet existant amené sur `/serveur/<nick>` sans
rechargement, Précédent, serveur hors droits refusé, message vers une autre origine ignoré).

---

## borgHelperWWW — autorisation par groupes (`_check_group_access`)

Appliquée à **toutes** les routes du routeur via `router=APIRouter(dependencies=[Depends(_check_group_access)])`
— une seule déclaration couvre les 26 routes métier, sans toucher à leur signature individuelle
(contrairement à `require_api_key`/`require_destructive_allowed`/`require_downloads_allowed`, appelés
explicitement dans le corps de chaque fonction). `_check_group_access(request: Request)` prend
directement l'objet `Request` de Starlette plutôt que des paramètres typés — c'est ce qui permet à une
seule fonction de s'appliquer uniformément à des endpoints aux signatures très différentes (`nick`
simple, `nick` + `bid`, `nickname`/`servername` pour `Login`…) sans dupliquer la logique.

**No-op immédiat si `GROUPS_HEADER` est `None`** (réglage absent — cas par défaut) : aucune requête
n'est jamais impactée tant que l'administrateur n'a pas explicitement fourni un nom de header.

**Résolution du chemin** : `request.url.path` inclut déjà `API_PREFIX` (Starlette l'a appliqué au
moment du montage via `include_router`) — `_check_group_access` le retranche
(`path[len(API_PREFIX):]`) pour retrouver la clé de `_ROUTE_LEVELS` telle que déclarée sur le routeur
(`/lstbkp`, pas `/api/lstbkp`).

**`_ROUTE_LEVELS`** (dict `route → 1|2|3`) classe chaque route en lecture/écriture/admin ; vérifié
au chargement par un script (routes réellement enregistrées sur `router.routes` comparées aux clés du
dict) pour garantir qu'aucune route n'est oubliée (une route absente du dict serait, par construction,
`required=None → 3`, donc refusée par défaut plutôt que silencieusement laissée passer — mais ne
devrait de toute façon jamais se produire, toutes les routes réelles étant couvertes).

**`_effective_level(user_groups, cfg)`** : `cfg` est la `SectionProxy` retournée par
`BorgRunner.cfgread(nick)` (repli natif sur `[DEFAULT]`, comme n'importe quelle autre clef
`.borghelperrc`) ou le dict `ConfigParser().defaults()` brut (cas `Login` sur un nick inexistant —
pas de section à lire, seule une politique globale `[DEFAULT]` a un sens). Parcourt les niveaux du
plus élevé au plus bas (`GROUPS_ADMIN` puis `GROUPS_WRITE` puis `GROUPS_READ`) et retourne le premier
qui intersecte les groupes de l'utilisateur — implémente directement la hiérarchie admin ⊇ écriture ⊇
lecture sans avoir à dupliquer les noms de groupes dans les trois clefs.

**`_nick_list(nick_param)`** : `'ALL'` ou vide → `_bh_paths.borg.cfgreadnicks()` (tous les nicks
connus) ; sinon `split(',')`. Réutilisé par `_check_group_access` pour vérifier **chacun** des nicks
d'une requête multi-nick (`nick=ALL` ou `nick=a,b,c`) — *fail-closed* : la première insuffisance
rencontrée interrompt la boucle et rejette toute la requête (`403`), jamais de filtrage silencieux
d'une partie de la liste (le sous-processus `borgHelper` reçoit de toute façon la liste complète des
nicks en un seul appel — un filtrage a posteriori du résultat texte/JSON par commande ne serait pas
fiable).

**Cas `Login`** traité en premier dans `_check_group_access`, avant la consultation de
`_ROUTE_LEVELS` : le nick visé (`nickname` si fourni, sinon `servername`, comme la logique CLI/WWW
existante) peut ne pas encore exister — `cfgread` renvoie alors `None`, et le repli se fait sur
`_default_section_groups()` (lecture brute de `[DEFAULT]` depuis `CFGFILE`, indépendamment de
`_bh_paths`) plutôt que d'échouer.

### Périmètre de chemin par groupe (`GROUPS_PATHS`, Story 1.1)

Raffinement **orthogonal** au tier ci-dessus : réduit l'intérieur d'un tier déjà accordé, ne
l'étend jamais et n'en remplace aucune logique — `_check_group_access`/`_effective_level` restent
inchangés. Trois fonctions, dans l'ordre d'appel :

**`_parse_groups_paths(raw)`** : parse la valeur brute `GROUPS_PATHS` (`'groupe:/a|/b,
groupe2:/c'`) en `{groupe: [chemins...]}`. `:` sépare groupe et chemin(s), `|` sépare plusieurs
chemins pour un même groupe, `,` sépare les groupes (`_GP_RESERVED_CHARS`). Lève `ValueError` si
un nom de groupe ou un chemin contient l'un de ces trois caractères — **jamais** un résultat
silencieusement mal découpé. Limite connue et acceptée : si une valeur mal formée contient une
virgule/deux-points/pipe au point que les deux moitiés issues d'un split naïf ressemblent
*chacune* à une entrée `groupe:/chemin` valide, l'erreur peut être manquée (pas de syntaxe
d'échappement — décidé au niveau de `ARCHITECTURE-SPINE.md`, Deferred) ; cas jugé improbable pour
des noms de groupes/chemins réellement choisis par un administrateur.

**`_canonicalize_scope(prefixes)`** : dédoublonne, retire le `/` final, élimine tout préfixe déjà
sous-chemin d'un préfixe plus large gardé. Trie d'abord (`sorted()`) — pour deux chaînes où l'une
est un préfixe de chemin de l'autre, la plus courte trie toujours avant en ordre lexicographique,
ce qui garantit qu'un ancêtre est toujours ajouté à `kept` avant ses descendants. **Racine `/`** :
gérée par une sortie anticipée (`if '/' in cleaned: return ['/']`) plutôt que dans la boucle
générale — `p.startswith(kept+'/')` deviendrait `p.startswith('//')` pour `kept=='/'`, qu'aucun
chemin absolu ne commence jamais par `//`, donc la racine n'absorbait rien (bug trouvé en revue
d'implémentation, iteration 1 : `_canonicalize_scope(['/', '/var/www'])` renvoyait
`['/', '/var/www']` au lieu de `['/']`).

**`_resolve_path_scope(user_groups, cfg)`** : miroir direct de `_effective_level` mais pour le
périmètre — même signature, même provenance de `cfg` (`cfgread(nick)`, repli `[DEFAULT]` natif),
strictement par nick. « Groupes correspondants » = `user_groups ∩ (GROUPS_ADMIN ∪ GROUPS_WRITE ∪
GROUPS_READ)` de ce nick — un groupe de l'appelant qui n'a aucun tier sur ce nick n'a aucune
influence sur son périmètre. Si l'un des groupes correspondants est absent de `GROUPS_PATHS`,
retourne `None` (illimité) immédiatement, quels que soient les autres ; sinon retourne l'union
canonicalisée des préfixes de tous les groupes correspondants scopés.

⚠️ **`None` est ambigu — deux situations distinctes y mènent** : (1) l'appelant n'a **aucun tier**
sur ce nick (`matching` vide, retour anticipé avant même d'appeler `_parse_groups_paths` — la
question du périmètre n'a alors aucun sens, l'accès est déjà refusé ailleurs par le tier), et
(2) l'appelant a un tier **et** un périmètre réellement illimité. Sans risque aujourd'hui dans
`access()` (le `None` y est toujours appairé à `level`, qui gouverne déjà l'accès effectif), mais
tout appelant futur qui réutiliserait `_resolve_path_scope` directement — le filtrage a posteriori
des stories 1.3/1.4, prévu pour la réutiliser telle quelle — **doit vérifier le tier de l'appelant
sur ce nick séparément avant d'interpréter un `None` comme « laisser tout passer »** ; l'ignorer
accorderait par erreur un accès illimité à un appelant sans aucun droit sur le nick.

⚠️ **Un nom de groupe mal orthographié dans `GROUPS_PATHS` résout silencieusement en périmètre
illimité pour le vrai groupe** — conséquence directe, pas un bug, du choix déjà approuvé
« absence de `GROUPS_PATHS` = illimité » (AD-3/AD-4) : si `GROUPS_READ` contient `web-team` mais
que `GROUPS_PATHS` contient une entrée pour `web-tema` (faute de frappe), `_resolve_path_scope`
ne trouve `web-team` scopé nulle part et lui accorde un périmètre illimité, sans avertissement —
exactement comme un groupe qu'on aurait simplement oublié d'ajouter à `GROUPS_PATHS`. Même limite
déjà acceptée aujourd'hui pour un nom mal orthographié dans `GROUPS_ADMIN/WRITE/READ` eux-mêmes
(silencieusement inerte) ; pas de vérification d'existence/cohérence entre les quatre clefs.

⚠️ **Fail-loud à chaque lecture, pas seulement au démarrage — mais uniquement pour un appelant
qui détient déjà un tier sur le nick concerné** — décision explicite (option C du Spec Change Log
de spec-1-1) : `BorgRunner.cfgread()` revalide `.borghelperrc` à **chaque** appel (un `stat` ; l'analyse n'est gardée
que pour un état inchangé du fichier — voir « Mémo de l'analyse du rc », 1.0.224), donc un opérateur qui édite `GROUPS_PATHS` vers une valeur ambiguë
**pendant que le process tourne** doit voir le prochain appel qui résout un périmètre pour ce nick
échouer bruyamment — *pour un appelant ayant un tier sur ce nick seulement* : le court-circuit
`if not matching: return None` fait qu'un appelant sans aucun tier sur ce nick n'appelle jamais
`_parse_groups_paths` et ne voit donc jamais cette erreur (il reçoit `scope:null` normalement).
`_validate_groups_paths_startup()` (appelée une fois à l'import, juste après l'instanciation de
`_bh_paths`) reste une **courtoisie** — fail-fast pour le cas courant, attrapé avant tout trafic —
mais **n'est pas le seul point d'application** : ni elle ni aucun appelant futur de
`_resolve_path_scope`/`_parse_groups_paths` (le filtrage a posteriori des stories 1.3/1.4) ne
doivent envelopper cet appel dans un `try/except` qui avalerait le `ValueError` — il doit remonter
tel quel en `500` non catché. C'est la seule route du projet où le contrat habituel « `exitcode !=
0` ⇒ 400, sinon 200 » (voir plus bas) ne s'applique pas : une config invalide en cours d'exécution
produit un `500` FastAPI standard (exception non gérée), pas un `CommandResult` avec `exitcode`.

### Scission lecture/restauration du périmètre (`GROUPS_PATHS_RESTORE`, `spec-groups-paths-restore`)

Demande utilisateur directe : `GROUPS_PATHS` (ci-dessus) restreignait un même périmètre pour la
lecture ET la restauration — un seul réglage pour deux besoins distincts. `_resolve_path_scope` gagne
un paramètre `for_restore=False` : si `True`, résout `groups_paths={**_parse_groups_paths(GROUPS_PATHS),
**_parse_groups_paths(GROUPS_PATHS_RESTORE)}` — **override par groupe**, jamais un remplacement
global des deux dicts l'un par l'autre. Un groupe présent dans `GROUPS_PATHS_RESTORE` utilise ce
périmètre-là ; un groupe absent de `GROUPS_PATHS_RESTORE` mais présent dans `GROUPS_PATHS` garde son
entrée lecture (repli rétro-compatible — une config qui n'utilise que `GROUPS_PATHS`, comme avant
cette scission, restreint la restauration de la même façon que la lecture, sans rien changer pour les
déploiements existants).

**Frontière d'implémentation, trouvée par investigation avant tout code** : `require_path_in_scope()`
(garde pré-appel Story 2.1, voir plus bas) n'a que **quatre appelants dans tout `borgHelperWWW`** —
`download_file`, `download_tar`, `restore_perms`, `restore` — et ce sont, sans exception, les quatre
seules routes de restauration/téléchargement du fichier. Aucune route de lecture ne passe par
`require_path_in_scope` (toutes appellent `_resolve_scopes_for_request`/`_resolve_single_scope`/
`_resolve_path_scope` directement). Conséquence : `require_path_in_scope` passe désormais
inconditionnellement `for_restore=True` à `_resolve_scopes_for_request` — **aucun des ~10 call sites
de lecture n'a eu besoin d'être touché**, la frontière existante dans le code correspondait déjà
exactement à la distinction lecture/restauration demandée.

`GET /access` (informationnel) expose désormais `read_scope`/`restore_scope` séparément par nick
(remplace l'ancien champ unique `scope`) — appelle `_resolve_path_scope` deux fois (`for_restore=False`
puis `True`), cohérent avec le reste : `_effective_level`/le tier restent inchangés, seule la
restriction de chemin se scinde.

⚠️ **Aucune permission UNIX de l'host sauvegardé n'entre en jeu, à aucun moment** — investigué à la
demande explicite de l'utilisateur, confirmé par lecture directe du code : `Search`/`TreeFind`/
`FileHist`/`TreeHist` (Story 1.3 ci-dessous) lisent exclusivement `archive_snapshot_v`/`diff_index`
(SQLite, alimenté une fois pour toutes par `Index`) ; `Restore`/`listperms` (`-L`) appellent `borg
list`/`borg extract` contre l'**archive** (`borgHelper:2957` `listperms`, `borgHelper:2973`
`restore` — métadonnées `mode`/`user`/`group` figées au moment du `Bkp`, immuables), jamais un
`os.stat`/`os.access` sur l'host distant ni sur le serveur `borgHelperWWW`. Le RBAC
(`GROUPS_PATHS`/`GROUPS_PATHS_RESTORE`) est le **seul** filtre d'autorisation sur toute cette chaîne.

### Accès direct par périmètre, sans tier (`borgHelperWWW` 1.20.0)

Demande utilisateur : un tier (`GROUPS_ADMIN`/`WRITE`/`READ`) équivaut à un accès racine aux
sauvegardes du nick — devoir en donner un pour ensuite le restreindre par `GROUPS_PATHS` est
l'inverse du moindre privilège. Désormais :

- `_effective_level` : aucun tier trouvé mais groupe de l'appelant présent dans
  `_direct_path_groups(cfg)` (clés de `GROUPS_PATHS` ∪ `GROUPS_PATHS_RESTORE`) → niveau `1`. Jamais
  plus : `POST /restore` (niveau 2), `Bkp`/`Index`/`CacheClean` (2), `Prune`/`DelBkp`/... (3) restent
  refusés par `_check_group_access`. Propagé tel quel à `GET /access` (`level:"read"`) et au périmètre
  des abonnements push (`_scope_nicks_for_groups`).
- `_resolve_path_scope` : `direct = (user_groups − tier_groups) ∩ groupes cités`. Pour ces groupes,
  lecture = `GROUPS_PATHS[g] ∪ GROUPS_PATHS_RESTORE[g]` (on parcourt ce qu'on peut télécharger),
  restauration/téléchargement = `GROUPS_PATHS_RESTORE[g]` **seul, sans repli** sur `GROUPS_PATHS` (le
  repli par groupe reste réservé aux groupes à tier, rétro-compatible). Résultat possiblement `[]`
  (groupe `GROUPS_PATHS` seul, périmètre de téléchargement) — jamais `None`, qui signifierait
  illimité ; `_path_in_scope(…, [])` → `False`. Un groupe à tier non scopé de l'appelant l'emporte
  toujours (illimité) ; sinon union des préfixes à tier et directs.
- Les routes de téléchargement (`/download/file`, `/download/tar`, `/restore/perms`) étant déjà au
  niveau 1 et gardées par `require_path_in_scope(..., for_restore=True)`, aucune logique par route n'a
  été ajoutée : un groupe `GROUPS_PATHS` seul passe le contrôle de niveau puis reçoit la réponse
  synthétique « introuvable » (périmètre `[]`).
- Conséquence : `GROUPS_PATHS(_RESTORE)` est désormais parsé pour tout appelant, même sans tier — une
  valeur rendue ambiguë en cours d'exécution lève (500) pour lui aussi.
- UI 1.11.0 : `downloadInScope(nick,path)` (miroir de `_path_in_scope` sur `restore_scope` de
  `/access`) masque le bouton « Télécharger » de TreeFind et le bouton de confirmation du dialogue de
  téléchargement hors périmètre — confort uniquement, le serveur reste seul juge.

Vérifié : `push_selftest` 48/48 (contrôle dédié), essai HTTP réel sur la démo (groupe `GROUPS_PATHS`
seul : `/access` `read` + `restore_scope:[]`, arborescence via parents, TreeFind borné, téléchargement
0 octet synthétique, `POST /bkp` 403 ; groupe `GROUPS_PATHS_RESTORE` seul : téléchargement réel dans
son périmètre, `POST /restore` 403 ; groupe cité nulle part : 403).

### Répertoires parents du périmètre navigables dans TreeHist (`borgHelperWWW` 1.19.1)

Bug réel rapporté : groupe borné à `/opt/backups/mysql/` → racine de l'arborescence UI vide, `opt` et
`opt/backups` n'étant pas *dans* le périmètre (`_path_in_scope`), seulement ses parents — impossible
de descendre jusqu'au périmètre. `/treehist` (scopé) filtre désormais via `_filter_treehist` au lieu
de `_filter_per_nick_listkey(...,'entries')` : une entrée hors périmètre mais **parent strict** d'un
préfixe (`_path_is_scope_ancestor`, comparaison par segments complets — `op` n'est pas parent de
`opt/...`) est gardée, réduite à une entrée de navigation nue (`name`/`full_path`, `is_dir:true`,
`mode`/`owner` `null`, `events` vide, `scope_ancestor:true`, jamais `deleted`) : ses métadonnées
décrivent un objet hors périmètre et ses `events` agrègent toute sa sous-arborescence. Seule
information supplémentaire exposée : le nom des répertoires parents, déjà implicite dans la config.
Search/TreeFind/FileHist/rapports/restauration inchangés (filtrage strict). Clé du cache par périmètre
de TreeHist enrichie (`'ancestors':1`) pour ne pas resservir une réponse filtrée strictement avant la
mise à jour. UI 1.10.1 : badge « accès partiel », pas de téléchargement au clic droit sur ces entrées.

### Filtrage a posteriori par périmètre — Search/FileHist/LstBkpFls/DiffBkp/TreeHist/TreeFind (Story 1.3)

Applique le périmètre résolu par Story 1.1 (`_resolve_path_scope`) aux six commandes de lecture qui
renvoient des chemins ou des listes indexées par chemin — pas `DuIdx`/`IdxTop`/`DiffTop` (agrégats,
mécanisme distinct, voir Story 1.4 plus bas : recalcul de totaux/top-N, pas un simple retrait de
lignes), pas `Restore`/téléchargements (garde pré-appel, epic séparé). Mécanisme choisi (voir
`ARCHITECTURE-SPINE.md`, AD-2) : **filtrage a posteriori**, jamais un filtrage côté `borgHelper`
lui-même (qui reste totalement ignorant du RBAC) — `borgHelperWWW` appelle `borgHelper` normalement
(avec `-j` forcé en interne dès qu'un périmètre s'applique), reçoit le JSON, retire les lignes hors
périmètre, ré-sérialise.

**`_path_in_scope(path, scope)`** : la fonction de comparaison partagée (AD-7 — un chemin `P` est
dans le périmètre `S` ssi `P==S` ou `P.startswith(S+'/')`, jamais une comparaison de sous-chaîne
brute), mirroir de la logique déjà utilisée par `_canonicalize_scope`. `scope=None` (illimité) ->
toujours `True` ; sinon parcourt chaque préfixe canonicalisé.

⚠️ **Bug trouvé en investigation d'implémentation (avant tout déploiement), pas en revue
adversariale** : `GROUPS_PATHS` s'écrit avec un `/` initial (convention Story 1.1, ex.
`ops-readers:/lib/modules/6.8.0-generic`), mais les chemins que `borgHelper` stocke réellement
(`archive_snapshot_v`/`diff_index`, vérifié contre un dépôt réel `demo.borghelperrc`) n'en ont
**jamais** — `borg create /lib/modules` archive des chemins `lib/modules/...`. Sans normalisation,
`path.startswith(prefix+'/')` échoue toujours (`'lib/modules/x'.startswith('/lib/modules'+'/')` est
`False`), et **tout** appelant scopé obtient un résultat vide, pour **tout** nick — fail-closed
(jamais une fuite), mais un vrai bug fonctionnel qui serait passé inaperçu sans un test contre des
chemins stockés réels. `_path_in_scope` retire le `/` initial de chaque préfixe de `scope`, **et
aussi** de `path` lui-même (`path=(path or '').lstrip('/')`) — nécessaire depuis Story 2.1, dont les
routes (`ftor`/`path`/`prefix`, saisie utilisateur) reçoivent des chemins qui, contrairement aux
chemins stockés par `borgHelper` des Stories 1.3/1.4, portent bien un `/` initial.

**`_resolve_scopes_for_request(request, nicks)`** : résout `{nick: scope|None}` pour une liste de
nicks et l'appelant HTTP courant, via `_resolve_path_scope` par nick (jamais une résolution
fusionnée). Court-circuite en `{n:None for n in nicks}` sans toucher `.borghelperrc` si
`GROUPS_HEADER` est désactivé (chemin rapide, comportement inchangé). N'est appelée que depuis le
corps d'un endpoint du routeur, donc **après** `_check_group_access` (dépendance) — le tier requis
sur chaque nick de `nicks` est déjà garanti à ce stade, ce qui lève l'ambiguïté documentée du `None`
de `_resolve_path_scope` (voir plus haut) : ici, un `None` ne peut plus signifier « aucun tier », il
signifie toujours « périmètre illimité ».

**`_any_scoped(scopes)`** : `True` si au moins un nick de `scopes` porte un périmètre non-`None`.
Décide à la fois (1) de forcer `-j` + le filtrage, et (2) de forcer la réponse en JSON même sans
`?json=` — une requête multi-nick ne peut pas mélanger texte et JSON dans un seul corps HTTP
(`CommandResult.stdout` est une chaîne unique), donc **un seul** nick scopé force tout le corps ; les
nicks non scopés de la même requête restent présents dans le JSON, simplement non filtrés.

**Exécution** : `_exec_borghelper()` (sous-processus brut, factorisé hors de `run_borghelper()`) et
`_run_scoped()` (Story 1.3, jamais de passage par `_RESPONSE_CACHE`) — ajoute `-j` aux `extra_args`
si absent, parse `stdout`, applique une fonction `_filter_*`, ré-sérialise (`json.dumps(...,
ensure_ascii=False, indent=2)`, même formatage que `borgHelper` lui-même). Depuis borgHelperWWW 1.28.6
(`_scoped_filter_result`, commun à `_run_scoped` et `_run_scoped_raw`) : filtré **quel que soit le code de sortie** —
un lecteur multi-nicks (borgHelper 1.0.167) imprime les résultats des autres nicks quand l'un échoue ; avant, un code
≠ 0 relayait stdout tel quel. Fail-closed : sortie non-JSON ou de forme inconnue du filtre -> vidée (code ≠ 0) ou
refusée (code 0).

**Fonctions `_filter_*`** (une par forme de JSON, jamais une seule fonction générique — les six
commandes ont des formes différentes, voir Design Notes du spec 1.3 pour le détail champ par champ) :

| Fonction | Commande(s) | Forme filtrée |
|---|---|---|
| `_filter_per_nick_list` | Search | `{nick: [{...,'path':...}]}` — filtre chaque ligne sur `path` |
| `_filter_filehist` | FileHist | `{nick: [{...}]}` — **pas** de champ `path` par ligne (implicite : c'est le paramètre `path` de la requête, un seul par nick) ; le nick entier passe ou se vide selon que CE `path` est dans son périmètre |
| `_filter_str_list` | LstBkpFls | `{'files': [chemin,...]}` — mono-nick, liste de chaînes brutes, pas de dict par ligne |
| `_filter_diffbkp` | DiffBkp | `{'entries':[{...,'path':...}], 'n_add','n_rem','n_mod'}` — mono-nick ; filtre `entries` sur `path` PUIS recalcule les trois compteurs depuis les entrées filtrées (même formule que `borgHelper.diffbkp()` : `n_add`=compte `change_type=='added'`, `n_rem`=compte `'removed'`, `n_mod`=reste) — jamais transmis depuis le compte non filtré (Boundaries du spec 1.3, FR8) |
| `_filter_per_nick_listkey` | TreeHist (`list_key='entries'`), TreeFind (`list_key='matches'`) | `{nick: {..., list_key:[{...,'full_path':...}]}}` — filtre sur `full_path`, jamais `name` (simple nom de base) |

Entrées supprimées (`"deleted":true`, source `diff_index` — voir `diff_index` ci-dessus) : aucune
adaptation nécessaire dans `_filter_per_nick_listkey`/`_path_in_scope`, elles portent `full_path`
exactement comme les entrées présentes et sont filtrées automatiquement et identiquement.

⚠️ **FileHist n'a pas de filtrage ligne par ligne** — piège pour un futur lecteur qui verrait
`_filter_per_nick_list` et s'attendrait à la même forme pour FileHist : `FileHist` interroge UN
chemin (paramètre `path` de la requête), donc chaque ligne de son JSON décrit un événement de CE
chemin sans le répéter — filtrer par ligne avec un `path_key` absent viderait silencieusement
**tous** les nicks, même ceux dans le périmètre. `_filter_filehist` teste `path` (le paramètre, pas
un champ de ligne) une fois par nick à la place.

⚠️ **Collision de nom `scope`** (voir aussi Design Notes du spec 1.3) : le JSON de `TreeFind` porte
déjà une clé `'scope'` — le préfixe de recherche demandé, sans aucun rapport avec le périmètre RBAC
de ce même nom. `_filter_per_nick_listkey` ne touche jamais à cette clé (seul `list_key` — `matches`
— est filtré) ; le code appelant nomme ses variables de périmètre RBAC `scope`/`scopes` mais ne les
mélange jamais avec le contenu JSON lui-même.

**Endpoints** (`search`/`filehist`/`treehist`/`treefind` : `nick` peut être une liste séparée par
des virgules, résolue nick par nick, jamais une résolution fusionnée ; `lstbkpfls`/`diffbkp` :
mono-nick, pas de boucle) : chacun calcule `scopes`/`scope`, puis soit `_any_scoped(scopes)` (ou
`scope is not None` pour le cas mono-nick) est vrai -> branche `_run_scoped(...)`, jamais
`cacheable=True` ; soit c'est faux -> branche `run_borghelper(...)` **strictement inchangée**
(mêmes arguments qu'avant cette story, `cacheable=True` comme aujourd'hui) — c'est ce qui garantit
le byte-identical pour un appelant non restreint. Pour `treehist`/`treefind`, le paramètre client
`json=`/`json_output` n'est ajouté à `extra_args` que dans la branche non forcée (`_run_scoped`
ajoute `-j` lui-même, inconditionnellement, dans l'autre branche) — sinon un client qui passerait
`json=false` sur un appel qui se trouve aussi être forcé verrait son intention explicite écraser à
tort le besoin de filtrage.

**Cache** : `_run_scoped()` appelle `_exec_borghelper()` directement, jamais `run_borghelper()` —
`_RESPONSE_CACHE` n'est donc ni lu ni écrit pour un appel dont au moins un nick est scopé, quels que
soient `cmd`/`nick`/`extra_args`. Le cache mémoire reste utilisé exactement comme avant cette story
pour le cas entièrement non restreint. Depuis Story 1.5, l'endpoint enveloppe `_run_scoped()` dans
`_scoped_cached_mono()`/`_scoped_cached_multi()` — un cache SQLite **distinct**, dédié au résultat
filtré — voir [Cache SQLite par périmètre (Story 1.5)](#cache-sqlite-par-périmètre-story-15)
ci-dessous.

### Filtrage a posteriori par périmètre — DuIdx/IdxTop/DiffTop (Story 1.4)

Étend le mécanisme de la Story 1.3 aux trois commandes d'agrégats. Différence de fond avec les six
commandes ci-dessus : `DuIdx`/`IdxTop`/`DiffTop` **groupent/agrègent déjà** (en Python, voire en SQL
pour `DuIdx` — `_duidx_collect_global()` fait un `GROUP BY change_type` côté SQLite) **avant** de
produire leur JSON existant. Filtrer ce JSON après coup serait incorrect : une frontière de
périmètre peut tomber au milieu d'un groupe déjà constitué (ex. un préfixe `lib/modules/*` mélangeant
des chemins en et hors périmètre sous la même clé de regroupement). Le mécanisme de la Story 1.3
(filtrer le JSON existant) est donc structurellement inapplicable ici.

**Mode brut côté `borgHelper`** : chacune des trois commandes gagne un mode ungroupé, une ligne JSON
par chemin sous-jacent, produit **avant** toute agrégation Python/SQL :

- `duidx(..., raw=True)` / CLI `-R` — nouveau flag distinct du `-j` existant de `DuIdx` (qui reste le
  mode groupé historique, texte/JSON inchangés — vérifié `python3 -m py_compile` + diff byte-à-byte
  contre la sortie d'avant cette story). Nouvelle méthode `BorgHelperDB._duidx_collect_raw()` — mêmes
  deux requêtes SQL que `_duidx_collect()` (`diff_index` + `archive_snapshot_v`, même filtre
  sélection de chemins `sel`/`_diff_archive_filter`), sans agrégation par `key_fn` : une ligne
  `{'chemin','type','taille'}` par chemin. `duidx()` calcule `sel` (`('all',)`, `('under',préfixe)`,
  `('like',motif)`) de façon dupliquée (jamais partagée avec les branches groupé/global existantes) pour ne jamais
  risquer d'altérer leur comportement.
- `idxtop(..., as_json=True)` / CLI `-j` — `IdxTop` n'avait aucun mode JSON avant cette story, donc
  pas de format existant à préserver : `-j` **est** directement le mode brut (une ligne
  `{'chemin','taille'}` par ligne de `diff_index`, avant le `stats[pfx]` de la boucle
  `fetchmany(50000)` existante). `-N`/`-p` sont ignorés dans ce mode (le regroupement/top-N se fait
  côté `borgHelperWWW`, sur l'ensemble complet filtré — voir plus bas).
- `difftop(..., as_json=True)` / CLI `-j` — même principe, une ligne
  `{'chemin','type','taille_avant','taille_apres'}` par ligne de `diff_index` pour la paire
  d'archives résolue (`-b` explicite ou dernière paire indexée, même résolution que le mode texte,
  **avant** la branche JSON/texte).

Les trois modes JSON sont volontairement **sans** les figures « Exclus » (`diff_excluded_stats`,
`IDX_EXCLUDE`) ni « Inchangés par archive » (dérivé de `nfiles`) : ce sont des figures **portant sur
le nick entier**, sans colonne de chemin — non filtrables correctement par périmètre (Boundaries du
spec 1.4). `borgHelper` reste RBAC-ignorant (AD-3) : ces modes bruts sont une option de sortie
générique, jamais scope/groupe-aware — c'est `borgHelperWWW` seul qui décide quoi en garder.

**Traitement mono-nick pour le périmètre** — `_resolve_single_scope(request, nick)` : contrairement
à `Search`/`FileHist`/`TreeHist`/`TreeFind` (multi-nick, une clé par nick), `DuIdx`/`IdxTop`/`DiffTop`
sont traitées comme `LstBkpFls`/`DiffBkp` en Story 1.3 — jamais de filtrage/ré-agrégation
inter-nicks construit ici. `nick` (potentiellement `'ALL'` ou une liste `,` — `IdxTop`/`DiffTop` ont
un défaut de route `nick="ALL"`) est d'abord développé via `_nick_list()`, **jamais** un
`cfgread('ALL')` direct (qui reviendrait à tort « illimité », même piège que le Groupe A du Triage
Log de la Story 1.3). Résultat :
- Aucun nick de la liste développée n'est scopé (`_any_scoped` faux) → `(None, None)`, l'appelant
  passe par la branche `run_borghelper(...)` **strictement inchangée**, `nick` transmis tel quel
  (y compris `'ALL'`/liste) — byte-identical.
- Au moins un nick scopé, un seul nick dans la liste développée → `(nick_unique, scope)`, branche
  `_run_scoped_raw(...)`.
- Au moins un nick scopé, **plusieurs** nicks dans la liste développée → `HTTPException(400)`,
  fail-closed, aucune donnée — jamais de tentative de filtrage/regroupement multi-nick.

⚠️ **Angle mort pré-existant, non introduit par cette story** : `_check_group_access` ne vérifie le
tier que si `nick` figure **littéralement** dans la query string (`request.query_params.get('nick')
is None` → retour anticipé, sans lever). Pour `IdxTop`/`DiffTop`, dont le paramètre de route a un
défaut `"ALL"`, un appel **sans aucun `?nick=`** contourne donc entièrement la vérification de tier
grossière — comportement identique avant et après cette story (le défaut `nick="ALL"` de ces deux
routes existait déjà). `_resolve_single_scope()` ne comble cet angle mort que par accident dans le
cas où l'appelant est scopé sur au moins un nick réel (le rejet multi-nick s'applique alors avant
toute lecture) ; un appelant sans **aucun** tier sur aucun nick verrait chaque `_resolve_path_scope`
renvoyer `None` par la voie « aucun tier du tout » (cas 1 documenté dans le docstring de
`_resolve_path_scope`, Story 1.1) — indiscernable ici du cas « tier réel + périmètre illimité » — et
retomberait donc sur la branche non restreinte. Concerne potentiellement aussi `/cacheinfo`,
`/cacheclean`, `/idxpurge` (mêmes défauts `nick="ALL"`), hors périmètre de cette story et de Story
1.3. **Non corrigé ici** (`_check_group_access` est explicitely hors des limites du spec 1.4, et un
correctif partiel limité à `IdxTop`/`DiffTop` serait incohérent avec les autres routes touchées par
le même angle mort) — signalé pour triage humain, voir Review Triage Log du spec 1.4.

**`_run_scoped_raw(cmd, nick, extra_args, raw_flag, filter_fn, passphrase=None)`** : variante de
`_run_scoped()` — force `raw_flag` (`'-R'` pour `DuIdx`, `'-j'` pour `IdxTop`/`DiffTop`) au lieu du
`'-j'` générique de `_run_scoped()` (`DuIdx` a besoin de `-R` spécifiquement, son `-j` existant
restant le mode groupé historique). Même politique fail-closed sur JSON invalide, même non-passage
par `_RESPONSE_CACHE`. Compromis mémoire assumé, non traité ici : pour un appelant scopé, le mode
brut/ungroupé bufferise en mémoire l'intégralité des lignes correspondantes (liste Python +
capture complète du subprocess + `json.loads` complet du document), contrairement au chemin
admin/non-scopé dont l'empreinte mémoire reste bornée par l'agrégat produit par `borgHelper`
lui-même — connu, accepté par ce mécanisme de filtrage de la Story 1.4.

**Fonctions `_recompute_*`** — mirroir ligne-à-ligne de l'algorithme de regroupement de `borgHelper`
au moment de l'écriture (Design Notes du spec 1.4 : garder ce mirroring littéral rend le contrôle de
dérive tractable — diff les deux copies, jamais raisonner sur une équivalence comportementale) :

| Fonction | Commande | Mirroir de | Forme produite |
|---|---|---|---|
| `_recompute_duidx` | DuIdx | `_duidx_path_key`, `_duidx_sort_key`, `_duidx_merge` (mode groupé, `pattern` en `'préfixe/*'`/`'*'`) et l'agrégation par `change_type` de `_duidx_collect_global` (mode global) — mêmes constantes `_DUIDX_TYPE_ORDER`/`_DUIDX_COL_KEYS`/`_DUIDX_COL_NAMES` dupliquées côté WWW | Même forme JSON que `duidx(as_json=True)` (`rows`/`total`, groupé ou global selon `pattern`), plus `borghelper_version` |
| `_recompute_idxtop` | IdxTop | `get_prefix()` + `stats[pfx]` + `sorted(...,key=count,reverse=True)[:topn]` de `idxtop()` | `{'borghelper_version','nick','depth','topn','total_count','total_size','rows':[{'prefix','count','size','pct'}]}` |
| `_recompute_difftop` | DiffTop | `get_prefix()` + `stats[pfx]` + `sorted(...,key=total,reverse=True)[:topn]` de `difftop()` | `{'borghelper_version','nick','archive_old','archive_new','depth','topn','total_count','total_size','rows':[{'prefix','total','pct','added_n','added_size','removed_n','removed_size','modified_n','size'}]}` |

Chaque fonction filtre d'abord les lignes brutes par `_path_in_scope`, **puis** reproduit
l'algorithme de regroupement/tri/top-N — jamais l'inverse (un total/classement recalculé depuis
l'ensemble non filtré puis tronqué serait déjà une fuite de volume). C'est ce qui garantit l'exigence
de l'I/O Matrix du spec 1.4 : `topn` est appliqué sur l'ensemble **complet** filtré, pas sur une
tranche pré-filtrée tronquée avant que le périmètre n'ait été appliqué (`IdxTop`/`DiffTop`
n'envoient jamais `-N`/`-p` à l'appel brut — ces deux paramètres ne s'appliquent que côté WWW, sur
les lignes déjà filtrées). Un `parsed` sans clé `'rows'` (ex. `{'error':...}`, `diff.db` absent, `-b`
malformé, aucune paire indexée) passe inchangé — même convention de passthrough que
`_filter_diffbkp`. Une paire d'archives (`DiffTop`) sans la moindre ligne dans le périmètre après
filtrage produit naturellement `rows=[]`/totaux à `0`, jamais une erreur (I/O Matrix du spec 1.4).

**Endpoints** (`duidx`/`idxtop`/`difftop`) : chacun appelle `_resolve_single_scope(request, nick)` ;
`scoped_nick is not None` → branche `_run_scoped_raw(...)`, jamais `cacheable=True` ; sinon → branche
`run_borghelper(...)` **strictement inchangée** (mêmes arguments qu'avant cette story) — garantit le
byte-identical pour un appelant non restreint (vérifié en direct : diff byte-à-byte du texte et du
JSON groupé `-j` existant de `DuIdx`, seule différence `borghelper_version` après le bump de
version).

**Cache** : même règle que Story 1.3, étendue à ces trois routes — `_run_scoped_raw()` appelle
`_exec_borghelper()` directement, jamais `_RESPONSE_CACHE`. Depuis Story 1.5, l'endpoint enveloppe
`_run_scoped_raw()` dans `_scoped_cached_mono()` (ces trois routes sont mono-nick pour le
périmètre) — voir [Cache SQLite par périmètre (Story 1.5)](#cache-sqlite-par-périmètre-story-15)
ci-dessous.

### Cache SQLite par périmètre (Story 1.5)

`_RESPONSE_CACHE` (mémoire, existant) reste réservé au cas entièrement non restreint (AD-5) — un
appelant scopé le contourne toujours entièrement (voir les deux sections précédentes). Ce nouveau
cache SQLite, **distinct** de `cache.db`/`diff.db` et de `_RESPONSE_CACHE`, stocke le dérivé **déjà
filtré** que produisent `_run_scoped()`/`_run_scoped_raw()`, pour éviter de relancer `borgHelper` et
de refiltrer à chaque requête scopée identique.

**Fichier** : `SCOPE_CACHE_DB` (réglage `BORGHELPERWWW_SCOPE_CACHE_DB`/`--scope-cache-db`, défaut
`<cache_dir>/<db_prefix>-scopecache.db` — sans tiret avant "cache", délibérément : `get_cache_db()`/
`get_diff_db()` produisent toujours `-{nick}-cache.db`/`-{nick}-diff.db`, donc aucun nick ne peut
collisionner avec ce nom —, co-localisé avec `cache.db`/`diff.db`). `ensure_scope_cache_db()`
crée son schéma une fois au démarrage — réutilise `_open_db()`/`_bh_paths.db._check_set_meta()`
(l'instance `BorgHelperDB` déjà utilisée pour `cache.db`/`diff.db`), donc même convention
`db_meta`/`schema_version` (`SCOPE_CACHE_DB_SCHEMA_VERSION`) et même échec bruyant (`SchemaVersionError`
propagée non catchée, `sqlite3.DatabaseError` → `sys.exit`) que les deux autres bases.

```mermaid
erDiagram
    db_meta {
        TEXT key PK "schema_version | borghelper_version"
        TEXT value
    }
    scope_cache {
        TEXT cache_key PK "json.dumps([nick, cmd, params, scope_signature])"
        TEXT fingerprint "empreinte capturée AVANT résolution du périmètre"
        TEXT result_json "CommandResult sérialisé (exitcode/stdout/stderr)"
        TEXT written_at
    }
```

**Clé de ligne** (`_scope_cache_key`) : `json.dumps([nick, cmd, params, scope_signature],
sort_keys=True)` — jamais un `','.join` (un chemin peut contenir une virgule). `nick` est toujours
un **nick réel unique** (jamais une liste/`ALL`) : une requête multi-nick produit une ligne **par
nick**, jamais une clé combinée (AD-5). `params` est un dict construit par chaque endpoint avec tout
ce qui, en plus de `nick`/`cmd`/périmètre, fait varier le résultat — y compris des paramètres qui ne
sont **jamais** passés à `borgHelper` en sous-processus et n'existent que pour le recalcul local
(`sort` pour DuIdx, `depth`/`topn` pour IdxTop/DiffTop) : les omettre romprait la correspondance
requête↔ligne de cache (deux `topn` différents partageraient sinon la même ligne, renvoyant un
résultat tronqué à la mauvaise taille).

**`_scope_signature(scope)`** : sérialise le périmètre déjà canonicalisé par `_canonicalize_scope`
(jamais réimplémenté) via `json.dumps(scope, sort_keys=True)` ; sentinel `'*'` pour `scope=None`
(illimité) — un `json.dumps` d'une liste commence toujours par `'['`, donc `'*'` ne peut jamais
entrer en collision avec un périmètre réel. Un nick illimité peut apparaître dans une requête
multi-nick par ailleurs scopée (un autre nick force le passage par ce cache) — sa ligne utilise alors
le sentinel, pas de cas particulier.

**`_capture_fingerprints(nick)`** (AD-5, garde-fou TOCTOU) : **tout premier appel** de chaque
endpoint après `require_api_key`, strictement avant `_resolve_scopes_for_request()`/
`_resolve_single_scope()`. Retourne `{nick_réel: empreinte}` pour chaque nick réel de `nick` (déjà
déplié via `_nick_list()` — simple opération de chaîne, sans logique RBAC, donc sans risque à
appeler avant la résolution de périmètre). Empreinte = `_cache_fingerprint(n)` (mtimes
`cache.db`/`diff.db` de CE nick, même convention que `_RESPONSE_CACHE`) concaténée à la mtime de
`CFGFILE` (`.borghelperrc`) lui-même — un `GROUPS_PATHS` resserré/relâché doit invalider le cache
même s'il ne touche ni `cache.db` ni `diff.db`. Une empreinte par nick réel (pas une empreinte unique
pour toute la requête) : un backup/index sur un seul nick n'invalide que la ligne de CE nick, même à
l'intérieur d'une requête multi-nick.

⚠️ **Dépendance directe sur les deux correctifs `borgHelper` de cette même story** (voir
[Base de données `diff.db`](#base-de-données-diffdb) plus haut, `_check_set_meta()` et la vue
`archive_snapshot_v`) : sans eux, chaque invocation `borgHelper` — même une lecture pure sans le
moindre changement de données — avance la date de modification de `cache.db`/`diff.db` (checkpoint
WAL à la fermeture de la connexion, un sous-processus par appel), ce qui invalide l'empreinte que la
requête suivante devrait retrouver inchangée : un hit ne serait alors quasiment jamais atteint en
pratique, quelle que soit la justesse du mécanisme de cache lui-même. Vérifié en direct (voir
Verification ci-dessous, item mtime) : ces deux correctifs ensemble sont nécessaires et suffisants
pour que `diff.db` reste bit-pour-bit inchangé entre deux appels en lecture identiques.

**`_scoped_cached_mono(cmd, nick, scope, fingerprint, params, run_fn)`** — cinq routes mono-nick
(`LstBkpFls`/`DiffBkp`/`DuIdx`/`IdxTop`/`DiffTop`) : lookup avant d'appeler `run_fn` (le
`_run_scoped()`/`_run_scoped_raw()` déjà construit par l'endpoint, strictement inchangé) ; hit → sert
la ligne sans invoquer `borgHelper` ; miss → exécute `run_fn`, écrit/rafraîchit la ligne si
`exitcode==0`.

**`_scoped_cached_multi(cmd, nick, nicks, scopes, fingerprints, params, run_fn)`** — quatre routes
multi-nick (`Search`/`FileHist`/`TreeHist`/`TreeFind`) : **hit complet** (chaque nick de `nicks` a
une ligne fraîche) → synthétise la réponse `{nick: json.loads(fragment['stdout']), ...}` **sans**
appeler `borgHelper` — chaque fragment stocke la valeur filtrée **propre à ce nick**, jamais
l'enveloppe `{nick:...}` complète, pour que la synthèse soit un simple `json.loads` par nick. **Tout
miss** (même un seul nick) → exécute `run_fn` (l'appel combiné `_run_scoped()` existant, exactement
comme avant cette story — jamais éclaté en N appels), puis écrit/rafraîchit une ligne **par nick** à
partir de ce résultat. N'écrit **aucun** fragment si l'appel combiné échoue ou si son `stdout` ne
parse pas en dict (rien de sensible à découper par nick) — les lignes précédentes, s'il y en a,
restent inchangées ; la requête suivante retombe simplement en miss (jamais pire qu'avant cette
story).

**Garde-fou anti-croissance** : miroir exact de la politique de `_RESPONSE_CACHE` — `DELETE FROM
scope_cache` entièrement dès que la table dépasse 500 lignes (`_scope_cache_put`), pas de LRU.

### Page de garde : facettes (`pagecache.db`, story 104d)

Étude et mesures : `work/s104/etude.md` (§ 3-4 conception, § 4.6 sécurité, § 7 risques). Avant : une seule réponse « ALL » de `Report -o -j` en cache
(`_RESPONSE_CACHE`), périmée par n'importe quel nick ou 5 min, jamais rangée si un nick était en code 2 — 4-10 s de CPU à presque chaque affichage à 30
nicks. Maintenant : une **facette** par unité qui change ensemble, **aucun Report à l'affichage**.

| Facette | Contenu | Validité | Calculée par | Gardée |
|---|---|---|---|---|
| **F1** ligne d'un nick | `Report -n a,b,c -o -j --summary` : ligne de résumé + `raw` (104c) | empreinte du nick (`_facet_fp`) ; filet 24 h ; erreur : 5 min (« passphrase absente » : 1 h) | fil de recalcul (watcher 30 s, ou requête), un sous-processus `nice` par rc et lot de 10, délai `_FACET_TIMEOUT` (300 s) | mémoire + table `facet` |
| **F2** état vivant | dépôt local présent, place libre locale, Bkp en cours (`_bkp_state`, mention de Report) | jamais gardé | service, sondes bornées (`_bounded_probe`) | — |
| **F3** heure | « depuis », retard (`***`) | jamais gardée | service : `report_age_mark` sur `raw` | — |
| **F4** `/access` | état de construction, dernier Index, dernier Bkp, ops, bases en clair | empreinte du nick + cache.db, fantôme, index-last.json, prune-last.json (1.41.0) | service, `_access_cached` | mémoire |
| **F5** `/storage` | vue d'un ensemble de nicks lisibles | empreinte de ces nicks (`_storage_fp`) ET moins de `_FACET_F5_TTL` (300 s : `df` vivants) ; jamais une vue en erreur | requête (ou, après un changement d'empreinte, fil de recalcul pour un ensemble DEMANDÉ dans les 10 dernières minutes, 50 au plus) | **mémoire seule** (jamais `pagecache.db` : étiquettes de montage) |

**Base** `PAGECACHE_DB` (`BORGHELPERWWW_PAGECACHE_DB` / `--pagecache-db` / `pagecache_db`, défaut `<CACHE_DIR du maître>/<préfixe>-pagecache.db` : le nom n'a pas de « - »
avant « cache », comme `scopecache.db`, jamais celui d'une base de nick) : `ensure_pagecache_db()` au démarrage (`_open_db` rôle `admin` : création 0600 par
`_db_create_file`, O_EXCL ; `db_meta`/`_check_set_meta`, `PAGECACHE_DB_SCHEMA_VERSION` = 2 ; `PRAGMA table_info(facet)` validé à chaque ouverture, schéma plus ancien : `DROP TABLE facet` puis recréée, schéma plus récent : intacte et mémoire seule) ; table `facet(nick, kind, fingerprint, computed_at REAL, body TEXT NULL,
computing_until REAL NULL, lease_by TEXT NULL, PRIMARY KEY(nick, kind))`, `kind` `f1` (nick exposé ; une ligne `f5`, clé `*<16 hex>`, n'est jamais écrite : F5 est en mémoire). **Pur cache** : fichier illisible,
corrompu ou d'un schéma plus récent -> `[WARN]` (dit une fois), `_PC_OK[0]=False`, facettes en mémoire seulement, JAMAIS d'arrêt (contrairement à scopecache.db) ; **jamais figé** : `_pc_usable()`
revalide (`ensure_pagecache_db`) au plus toutes les `_PC_RETRY_EVERY` (60 s, horloge `_FACET_MONO`) — une erreur passagère au démarrage de plusieurs workers (`database is locked`) ne coûte
qu'une minute ; base supprimée à chaud (`no such table`, `_pc_reset`) : tables recréées au nouvel essai. Un corps de base qui n'est pas un objet JSON est écarté (lecture et `_facets_prime`).
Deux ouvreurs seulement (`ensure_pagecache_db`, `_pc_run`), fermés par `try/finally` (garde AST : `_SCG_SEEN_WWW` = 30) ; aucune ouverture de fichier hors SQLite. Une ligne sans `body` est un bail seul.
`_facets_purge` (à chaque passage du watcher) retire les lignes de nicks absents du rc (jamais quand la liste des nicks est vide ou qu'un rc est indisponible) et celles d'une sorte inconnue.

**Empreinte F1** (`_facet_fp(nick)`, 32 hex, jamais un chemin ni un réglage lisible) : format ; pour `diff.db` et `history.db` : inode, date en ns, taille, et `-wal` (de taille 0
= absent, comme `_cache_fingerprint`, story 127) ; condensé des réglages du nick et de `[DEFAULT]` (`_facet_rc_digest`) : les clés `PASS|SECRET|TOKEN|DSN|KEY` n'y entrent que par leur **présence** (« posée » /
« vide » : jamais la valeur ni un condensé d'elle — ajouter ou retirer une passphrase change la ligne et le badge 🔓, la corriger sans changer sa présence est reprise par les 5 min des facettes d'erreur) ;
version, date et taille du binaire borgHelper ; **citation de CE nick** par l'état d'alerte des stockages (`_facet_alert_cites(db)` : nicks cités par un état `triggered`, relu seulement quand le fichier
change — inode, date, taille —, jamais la date globale du fichier : un Bkp d'un autre nick réécrit le fichier sans changer l'empreinte de celui-ci) ; présence de `BORGHELPERC_RUNTIME_PASSPHRASE`.
Contrôles (un par cas d'écriture) : Bkp, Index, Prune, DelBkp, IdxPurge, DbEncrypt, reconstruction (inode : même taille et même date), édition du rc (nick, `[DEFAULT]` RÉEL fusionné par `cfgread`, clé
ajoutée), binaire (version, date, taille), `-wal` non vide (connexion ouverte, `wal_autocheckpoint=0`), `rtp`, présence de chaque sorte de clé secrète, citation du nick ; sans effet : lecture seule `mode=ro`,
`-wal` vide posé ou retiré, valeur d'une clé secrète, alerte réécrite pour un autre nick. Limite dite : deux écritures qui laisseraient date ET taille inchangées dans le même tic échapperaient à l'empreinte
(le filet de 24 h les reprend).

**Corps** (`_facet_body`) : liste blanche `_FRONT_FIELDS` (`nom`, `date derniere`, `depuis`, `duree`, `derniere`, `taille`, `recuperable`, `reste`, `modifications`) — les objets
`stockage` (étiquette de montage…), `client_absent`, `bkp_*` n'y entrent jamais ; messages d'erreur expurgés (`_facet_scrub(text, known)` : préfixes connus du nick — dossier des bases, dépôt —, URL `ssh://…`/`file:/…`, chemins absolus, en `~`, à espace jusqu'au nom de fichier, relatifs à deux
composants -> `<chemin>` ; une date « 2026/11/23 » et « GB/jour » restent) ; ce qui dépend de l'heure ou de
l'état vivant en est RETIRÉ : `raw` (`last_date`, `max_age_bkp`), `reste` décomposé (`tok` : jeton de taille de `df`, `rest` : suite « — ⚠ stockage presque plein — 🔌 client absent… »,
`was_absent`, `local`, `quota`), `mark` (autre cause de `***` que le retard : alerte de stockage). Une ligne calculée pendant un Bkp du nick (`bkp_en_cours`) n'est jamais rangée ; celle d'un nick dont un VOISIN du même dépôt sauvegarde (`bkp_voisin`) l'est, SANS la mention « ⏳ Bkp de X… »
(`_facet_strip_neighbor` : elle nomme le voisin) ; dépôt local à chemin inconnu (marqueur `{`) : `local` faux, « reste » et marque de la facette gardés tels quels ; `nopass` : l'erreur dit « passphrase absente ».
Nick seul dont le lancement échoue (rc invalide, délai) : `_facet_error_body` (« *** nick » + « ⚠ cause » expurgée, son `[ERREUR]` dans `errors`, `errf`).

**Service** (`_frontpage_build`, route `GET /frontpage`, `_front_row`) : par nick lisible (`_storage_nicks(request,'/frontpage')` : droits ; noms de `/access` acceptés — `_facet_skip` écarte ALL, DEFAULT, « Totaux » et le vide, `_facet_bad` les noms qui casseraient `-n a,b,c` : jamais lancés, ligne d'erreur dite) : empreinte, `_facet_lookup` (mémoire,
puis la ligne de la base si plus récente : autre worker), F2 (`_front_live` : `_bkp_state`, `_repo_live` = `repoLocalAbsent` de borgHelper + `statvfs`, bornés : `_mount_state(dossier parent du dépôt)` une sonde de montage mémorisée `_FACET_MOUNT_MEMO` (5 s), au plus `_FRONT_STUCK_MAX` (3) sondes figées attendues par requête — compte porté par une `ContextVar`, jamais une durée ; montage figé : `('ok', None)`), ligne = F1 + F3 + F2 dans l'ordre de
`report_offline` (retard `***<nick>`, puis dépôt absent `*** <nick>`, puis autres causes `***<nick>` ; place libre vivante sauf quota et dépôt distant ; mention du Bkp vivant par
`_bkp_live`/`_bkp_live_mark` de borgHelper en processus, jamais une seconde mise en forme). `state` `ok`/`stale`/`pending` ; facette absente/périmée et nick calculable : mise en file
**prioritaire**, fil réveillé. `ETag` = condensé du contenu servi (empreintes, F2 et F3 résolus : « depuis » avance, l'ETag aussi) ; `If-None-Match` (faible compris) : 304.
La route est dispensée de `_check_group_access` (`/frontpage` dans `_ROUTE_LEVELS` : niveau 1) : un `nick` hors droits est ignoré, jamais un 403 qui le nommerait ; rien d'un nick
sans droit n'est lu (empreinte comprise). Erreurs de périmètre (`_storage_nicks`) : préfixées `[ERREUR] ` (l'UI ne retient que ces lignes). `If-None-Match` : liste, `W/`, `*`. `/report` est inchangé.

**Recalcul** (`_facets_scan` à chaque passage du watcher, `_facet_enqueue`, `_facet_worker` : un fil démon par processus, lancé au premier besoin ; `_facet_drain` le tire à la main dans
les contrôles) : nick dont la facette est absente, périmée, ancienne (24 h) ou en erreur (5 min) ET **calculable** (`_facet_stable` : aucun Bkp vivant, aucun `index-running.lock` tenu par un
vivant) -> file. `_facet_take` : jusqu'à `_FACET_BATCH` (10) nicks du même rc ; `_facet_run_batch` : empreintes relevées AVANT, **bail par nick** (`_facet_lease`, sous `BEGIN IMMEDIATE` : lecture puis
écriture atomiques entre workers), un `_facet_compute` : `_exec_borghelper('report', …, ['-o','-j','--summary'])` sous `_NICE_CALL` (`nice -n 10` devant l'argv ; mode dossier : `_exec_dir`, donc rc nettoyés et
noms exposés, `raw` renommé par `_expose_json`) et `_TIMEOUT_CALL` = `_FACET_TIMEOUT` (300 s, `_call_timeout()` : jamais `TIMEOUT` 3600 s ni illimité), `_facet_ingest` : rangée nick par nick SI l'empreinte n'a pas
bougé pendant le calcul et si le nick est resté calculable. Lot de plus d'un nick sans réponse exploitable (`_FacetWhole` : sortie sans `summary` ; HTTP 504/403) : **dichotomie** récursive (au plus 2n − 1
lancements ; les sains rangés) jusqu'au nick seul, qui reçoit sa facette d'erreur (`_facet_error_body`). Lancement impossible (OSError) : rien rangé. **Délai (504)** : jamais de dichotomie (`_facet_timeout` : chaque nick local du lot est sondé par `_facet_nick_frozen` — `_mount_state` du dossier parent puis sonde bornée du dépôt —, les figés écartés sans sous-processus, les autres relancés UNE fois ; `ctx['probed']`) ; signal (code négatif) : aucun nick bissecté ; `_FACET_SOLO` : nick dont le dernier essai a échoué au lancement, pris SEUL par `_facet_take` et SONDÉ (`_facet_nick_frozen`) avant son lancement (figé : `_facet_failure` passager, aucun sous-processus) ; `_FACET_FAILS` : échecs passagers consécutifs de code ≥ 0 d'un nick (`_FACET_FAILS_MAX` = 3 : au 3e, facette d'erreur ; signal, 504, 5xx, montage figé : jamais comptés ; remis à zéro quand une ligne sans erreur est rangée) ; temps total du lot `_FACET_BATCH_BUDGET` (600 s, `_FACET_MONO`) ; bail renouvelé par `_facet_renew` avant chaque lancement ; `_facet_run_batch` écarte après le bail les nicks dont une facette à jour est déjà rangée, `_facet_enqueue` est sans effet tant que `_facet_leased` ; `_facet_failure` : cause passagère + bonne ligne antérieure = rien rangé. Échec, ligne calculée pendant un Bkp : report d'essai
`_FACET_RETRY` (300 s, `_FACET_DEFER`) ; empreinte changée : refaite au passage suivant.
**Bail** : `computing_until` + `lease_by` = `pid:début` du détenteur (`_facet_holder`, `_pid_alive_start` : règle de `_lock_holder`) ; tenu = non échu, pas au-delà de « maintenant +
`_FACET_LEASE_SPAN` » (420 s : horloge reculée = libre) et détenteur vivant ; libre = échu, processus mort, PID repris (début différent), ou ce processus lui-même (restant d'un lot interrompu) ; un détenteur
illisible reste tenu (prudence). `_facet_db_put` ne touche JAMAIS au bail, `_facet_unlease` ne lève que celui de ce processus (même échéance ET même détenteur). F5 et base inutilisable : bail en mémoire.
Âge négatif d'une facette (horloge reculée) : due. Démarrage :
`_facets_prime` relit la base (page tout de suite, seules les facettes périmées sont refaites). Le nick « Totaux » (ligne de totaux du tableau de Report) n'est jamais lancé ni servi.
Horloges `_FACET_NOW` (murale) / `_FACET_MONO` (monotone) injectables : aucun contrôle ne dépend du temps réel, aucune attente murale dans le code des facettes (contrôle de source).

**Retard : une seule règle.** Le watcher (`_check_overdue`) lit le seuil par `_overdue_max_age` = `report_max_age` de borgHelper (illisible : 25.0) et décide par `report_age_mark` : fin de la seconde
règle (`_max_age_bkp`, supprimée) ; contrôle de source (aucune fonction ni littéral `'MAX_AGE_BKP'` dans WWW hors contrôles). **Décision de l'utilisateur (Q104d-3)** : un seuil `<= 0`, `-inf` ou `nan` n'envoie AUCUNE
alerte de retard au watcher (push ni Sentry : `not max_age>0` -> retour, avant tout) ; Report garde sa marque `***` (borgHelper inchangé) ; les facettes de la page de garde suivent Report (`report_age_mark` sur `raw`).
Avant la 104d, `_max_age_bkp` ramenait `<= 0` à 25 : un seuil `0` alertait après 25 h, il n'alerte plus du tout.

**Plusieurs workers.** `pagecache.db` partagée (`BEGIN IMMEDIATE`) ; mémoire = accélérateur ; deux workers qui voient la même facette périmée : un seul prend le bail. **Sécurité** : voir README
« Page de garde : /frontpage » ; contrôles « … (story 104d) » du `--selftest` (35 : base 0600, empreintes, états, 30 nicks, lots, filet 24 h, droits et secrets, heure et état vivant, raw exposé, `/access`, `/storage`,
sources, bout en bout sur le bac, mode dossier réel ; revue 1 : lot empoisonné (dichotomie, délai, passphrase absente), baux à détenteur, base des facettes (nouvel essai, suppression à chaud, purge), expurgation par forme,
voisin et marqueur `{`, noms de section, file de la route, branches d'ingestion, état vivant RÉEL (Popen espion, sondes de montage), câblage de fond (fil, worker, watcher), 401 et droits par périmètre, F5 en mémoire,
`/access` (erreurs jamais gardées, composantes), ETag, seuil de retard du watcher). Aucun ne dépend de la vitesse de la machine : horloges injectées, sonde bornée simulée, attentes par condition.

### `GET /access` — liste des serveurs filtrée aux droits de l'utilisateur

Problème : le *fail-closed* multi-nick de `_check_group_access` (ci-dessus, voulu pour un appel
explicite `nick=a,b,c`) est incompatible avec `nick=ALL` tel qu'utilisé par la liste des serveurs de
l'interface web (`loadMachines()`) — un utilisateur sans aucun droit sur ne serait-ce qu'un seul nick
configuré verrait la requête entière rejetée (`403`), au lieu de simplement ne pas voir ce nick.

**Piste écartée** : faire réécrire `nick=ALL` en une liste filtrée *côté serveur*, dans
`_check_group_access` elle-même, en mutant `request.scope['query_string']` avant que l'endpoint ne lise
ses propres paramètres. Testé et invalidé empiriquement (script `TestClient` autonome, supprimé après
usage) : Starlette a déjà résolu/caché la query string du côté de FastAPI au moment où
`_check_group_access` — une dépendance — s'exécute ; muter `scope['query_string']` après coup n'a
**aucun effet** sur la valeur que reçoit le paramètre typé `nick: str` de l'endpoint (qui continue de
voir `'ALL'` intact). Réécrire proprement aurait exigé de dupliquer la résolution des paramètres dans
la dépendance elle-même — fragile, et contraire au principe d'une dépendance unique agnostique de la
signature de chaque route.

**Solution retenue**, sans toucher à `_check_group_access` pour le cas multi-nick explicite (déjà
correct) : un nouvel endpoint `GET /access`, **spécial-casé en tout premier** dans
`_check_group_access` (avant même le test `GROUPS_HEADER`/le cas `Login`) — `if path=='/access': return`
— pour rester appelable par n'importe quel utilisateur authentifié quels que soient ses groupes,
puisque son unique rôle est justement de les refléter. Renvoie, pour chaque nick connu
(`_nick_list('ALL')`), le niveau effectif de l'appelant (`_effective_level` sur `cfgread(nick)`) **et**,
depuis Story 1.1 (AD-6), son périmètre de chemin résolu (`_resolve_path_scope` sur ce même `cfgread(nick)`)
sous forme `{'groups_auth_enabled': bool, 'nicks': {nick: {'level': 'none'|'read'|'write'|'admin',
'scope': None|list[str]}}}` — `groups_auth_enabled=false` renvoie `{'level':'admin','scope':None}`
pour tous les nicks (aucune restriction par groupes, seuls `allow_destructive`/`allow_downloads`
globaux s'appliquent), pour que le client n'ait qu'une seule forme de réponse à traiter. L'appel à
`_resolve_path_scope` n'est **jamais** enveloppé dans un `try/except` (voir ci-dessus) : une
`GROUPS_PATHS` ambiguë introduite en cours d'exécution fait échouer cette route en `500`, seule
exception au « toujours 200 pour un appel authentifié » que son `summary=` affichait jusqu'ici —
corrigé dans le code pour le mentionner explicitement. **Qualification importante** : cette
exception ne touche que les appelants qui détiennent au moins un tier sur le nick dont la config
est ambiguë — `_resolve_path_scope` retourne `None` via son court-circuit `if not matching: return
None` *avant* d'appeler `_parse_groups_paths` pour un appelant sans aucun accès à ce nick, donc un
tel appelant reçoit un `200` normal avec `scope:null` pour ce nick, sans jamais voir l'erreur.

Le client (`loadMachines()` dans `borgHelperWWW_ui.html`) appelle `/access` **avant** `/report`,
filtre `Object.keys(access.nicks)` à `.level !== 'none'` (bare string jusqu'à Story 1.1, `{level,
scope}` depuis — `applyBadges()`/`loadMachines()` sont les deux seuls autres endroits du frontend
qui lisaient `nicks[nick]`, corrigés dans le même commit pour lire `.level` ; `scope` lui-même
n'est pas encore consommé côté UI, ce sera une story ultérieure), et n'envoie à `/report` qu'une
liste **explicite**
de nicks pré-confirmés accessibles (jamais `nick=ALL` tant que l'autorisation par groupes est active) —
liste vide ⇒ affichage « Aucun serveur accessible... » sans appeler `/report` du tout. Cette liste
passe alors nécessairement la boucle *fail-closed* existante de `_check_group_access` (chaque nick
qu'elle contient a déjà été vérifié individuellement accessible), sans qu'aucune modification de cette
boucle n'ait été nécessaire.

Même endpoint réutilisé côté badges de sécurité (`applyBadges()`) : `myAccess` (résultat de `/access`,
`null` avant connexion) affine les trois badges d'en-tête après connexion, en combinant le niveau
d'accès personnel de l'utilisateur (`userMax` = rang maximal sur tous ses nicks, `allAdmin` = admin sur
la totalité d'entre eux) avec les réglages globaux `allowDestructive`/`allowDownloads` déjà connus via
`/version` — voir [README.md, section Autorisation par
groupes](README.md#autorisation-par-groupes-reverse-proxy-oidcauth_request).

### Garde pré-appel Restore/téléchargements (Story 2.1)

Épic 2 (dernière story) : `Restore`, `Restore -L`/`listperms`, `/download/file`, `/download/tar`
n'avaient aucune conscience du périmètre de chemin (`GROUPS_PATHS`) — contrairement aux commandes de
liste d'Epic 1, elles écrivent sur le disque du serveur ou streament des octets directement
(`/download/*` appelle `borg` en sous-processus, en contournant `borgHelper`), donc un filtrage
a posteriori serait déjà trop tard : au moment où un filtre pourrait s'appliquer, l'extraction a déjà
eu lieu. AD-2 impose un second mécanisme d'application, distinct du filtrage a posteriori d'Epic 1 :
une validation AVANT tout appel.

**`require_path_in_scope(request, nick, path) -> bool`** — nouvelle fonction, placée avec les autres
fonctions de résolution de périmètre d'Epic 1 (juste après `_any_scoped`). Réutilise
`_resolve_scopes_for_request`/`_path_in_scope` telles quelles (jamais réévaluées/réimplémentées) :
`scope=_resolve_scopes_for_request(request,[nick]).get(nick)` puis `_path_in_scope(path,scope)`.
Retourne un **booléen**, jamais une exception — écart délibéré par rapport au pattern
`require_destructive_allowed()`/`require_downloads_allowed()` évoqué par
`ARCHITECTURE-SPINE.md` (qui lèvent toujours la même `HTTPException(403)`) : l'investigation du spec
2.1 (tests en direct contre `demo.borghelperrc`, voir Intent du spec) a montré que les **quatre**
routes doivent répondre avec des **formes différentes** sur le cas hors périmètre pour respecter
FR9/le Prevents d'AD-2 (jamais confirmer l'existence d'un chemin hors périmètre) — un `403` uniforme
permettrait de distinguer « hors périmètre » (403) de « n'existe pas » (200/400, formes ci-dessous)
par le seul code de statut. Chaque endpoint construit donc lui-même sa réponse synthétique sur un
résultat `False`, immédiatement après `require_api_key()`/`require_downloads_allowed()`
(pré-existants, inchangés), avant tout autre traitement.

**Réponses synthétiques** (`_synth_restore_out_of_scope`, `_synth_restore_perms_out_of_scope`,
`_synth_download_file_out_of_scope`, `_synth_download_tar_out_of_scope`, juste après `_stream_proc` — supprimé en 1.30.2, remplacé par `_borg_stream`) —
chacune imite EXACTEMENT la forme que sa route produit aujourd'hui pour un chemin qui n'existe dans
aucune archive :

| Route | `bid` fourni | Forme synthétique |
|---|---|---|
| `POST /restore` | non | `400`, `CommandResult(exitcode=1, stdout="Archive sélectionnée (dernière) : <dernière archive>\n", stderr="Warning: \"--numeric-owner\" has been deprecated. Use --numeric-ids instead.\nInclude pattern '<ftor>' never matched.\n")` |
| `POST /restore` | oui | `400`, `CommandResult(exitcode=1, stdout="", stderr="Warning: ...\nInclude pattern '<ftor>' never matched.\n")` |
| `GET /restore/perms` | non | `200`, `CommandResult(exitcode=0, stdout="Archive (dernière) : <dernière archive>\n", stderr="")` |
| `GET /restore/perms` | oui | `200`, `CommandResult(exitcode=0, stdout="", stderr="")` |
| `GET /download/file` | — | `200`, corps vide (générateur qui ne produit aucun chunk), `Content-Disposition` dérivé de `path` (`_safe_filename`, inchangée) |
| `GET /download/tar` | — | `200`, tar minimal vide (`_empty_tar_bytes()`), `Content-Disposition` dérivé de `prefix`/`nick` (même logique que la route réelle) |

*(Historique : formes de la story 2.1, remplacées par le leurre en 1.27.5 ; depuis 1.30.2, `/download/file` d'un chemin introuvable ou hors périmètre répond `404`.)*

`_oos_last_archive_line(nick, bid, passphrase, label)` factorise la ligne d'archive commune à
`restore`/`restore/perms` : n'imprime **rien** si `bid` est fourni (miroir exact de
`borgHelper.restore()`/`listperms()`, qui n'impriment cette ligne QUE quand `bid is None`) ; sinon
réutilise `_borg_cfg`/`_borg_env`/`_latest_archive` (helpers déjà utilisés par
`download_file`/`download_tar`, définis juste au-dessus) pour déterminer la dernière archive. Ceci
déclenche un vrai `borg list --short` en sous-processus — **ce n'est pas l'appel que le Boundaries
« jamais d'appel borg/borgHelper » du spec 2.1 interdit** : il ne porte que sur les noms d'archive du
nick (métadonnée déjà accessible à tout appelant qui détient un tier lecture sur ce nick, via
`/lstbkp`), jamais sur le chemin hors périmètre demandé, qui seul est protégé par cette story.
`/download/file`/`/download/tar` n'ont, eux, besoin d'aucun appel borg du tout pour leur réponse
synthétique (le nom de fichier ne dépend que de `path`/`prefix`/`nick`, jamais de l'archive) — « no
call » au sens strict pour ces deux routes.

`_empty_tar_bytes()` construit le tar minimal vide via `tarfile.open(fileobj=io.BytesIO(),
mode='w|')` puis `.close()`, mis en cache (`_EMPTY_TAR_CACHE`, module-level) après le premier appel —
plutôt qu'un blob d'octets codé en dur, pour rester correct si `RECORDSIZE` change un jour côté
bibliothèque standard. Vérifié byte-pour-byte identique (diff direct, voir Verification ci-dessous) à
ce que produit un `borg export-tar` réel sans le moindre membre.

⚠️ **Deux écarts trouvés entre le texte gelé de l'Intent du spec 2.1 (capturé lors de la rédaction du
spec) et le comportement réellement observé en re-vérification live (exigée par les Design Notes du
même spec avant implémentation)** — l'implémentation suit le comportement réellement observé,
consigné dans le Spec Change Log du spec 2.1 :
1. `GET /restore/perms`, cas introuvable sans `bid` : la ligne d'archive est
   `"Archive (dernière) : <dernière archive>"` (l'archive résolue côté serveur, pas le paramètre de
   requête `bid` — absent dans ce cas), jamais `"Archive : <dernière archive>"` — cette dernière forme (sans
   « (dernière) ») ne peut au contraire apparaître QUE lorsque `_find_last_archive_with_file` a
   trouvé le chemin dans l'index (`archive_snapshot_v`/`diff_index`), ce qui par définition n'est
   jamais le cas « introuvable » que cette story doit imiter.
2. `GET /download/tar`, tar minimal vide : **10240 octets**, tous nuls (`RECORDSIZE` — `tarfile`
   bufferise toujours un enregistrement complet en mode stream, même sans membre), jamais 1024
   octets (deux blocs de 512 zéros) comme le texte gelé le décrivait.

**Connu, non corrigé** : `POST /restore`, sur ce dépôt et cette version de `borg` (1.2.6 au moment de
l'implémentation), ajoute systématiquement une ligne `Warning: "--numeric-owner" has been
deprecated...` en tête du `stderr` de tout `borg extract` réel — présente que le chemin soit trouvé
ou non, dans ou hors périmètre (`_borg_extract_args` passe `--numeric-owner` inconditionnellement).
Reproduite ici littéralement (constante `_RESTORE_NUMERIC_OWNER_WARNING`) pour préserver
l'indiscernabilité byte-pour-byte vérifiée en direct, mais ce texte est **couplé à la version de
borg installée** — à re-vérifier si `borg` ou `_borg_extract_args` changent (silencieusement désynchronisé
sinon, dans le sens le moins risqué : le faux deviendrait plus verbeux que le vrai, jamais l'inverse
tant que le vrai continue d'émettre cet avertissement). Un futur nettoyage naturel serait de retirer
`--numeric-owner` de `_borg_extract_args` (déprécié par `borg` lui-même) — hors périmètre de cette
story, non traité ici. (Fait en borgHelper 1.0.176 : `--numeric-ids`.)

> **Remplacé en borgHelperWWW 1.27.5** (deferred-work, point 8, option D) : plus aucune réponse synthétique ni
> constante recopiée (`_synth_*`, `_oos_last_archive_line`, `_RESTORE_NUMERIC_OWNER_WARNING`, `_empty_tar_bytes`
> supprimés). Hors périmètre, les quatre routes exécutent la vraie commande sur un leurre (`_oos_decoy` : `.bh-absent-`
> + 64 bits aléatoires, `/*` ajouté si le chemin demandé contient un joker, pour emprunter la même branche de
> `_borg_extract_args`), puis `_oos_swap` remplace le leurre par le chemin demandé dans `stdout`/`stderr`
> (téléchargements : nom de fichier toujours tiré du chemin demandé). Indiscernable par construction, temps compris.
> Constat qui l'a motivé : pour un joker, depuis la réparation de 1.0.122, la vraie réponse est code 0 sans
> « never matched », l'imitation code 1 avec — la dérive redoutée ci-dessus s'était produite. Contrôle
> `push_selftest` : vraie réponse d'un chemin absent vs hors périmètre (chemin existant), 4 routes, avec/sans joker.

## `bkp_status` et watcher — détection de fin de sauvegarde (`borgHelper` 1.0.110 / `borgHelperWWW` 1.18.0, Story 1 + Story 2b de `spec-notifications-push`)

Préalable à l'envoi de notifications push (Story 2b, câblée — voir [Envoi push réel](#envoi-push-réel-story-2b) plus bas) :
un signal fiable pour savoir, après coup et quel que soit le déclencheur, si un `Bkp` a réussi ou
échoué. Paradigme retenu (voir `ARCHITECTURE-SPINE.md` de ce spec) : un signal **dédié**, écrit à la
source par `backup()`, jamais un signal existant détourné (`priority.lock` est partagé avec `Restore`
et keyé par dépôt, pas par nick ; `archive_stats` est aussi écrit par `Index` — ni l'un ni l'autre n'a
la précision requise).

### Table `bkp_status` (`history.db` depuis 1.0.139 — `diff.db` avant ; exclusive à `Bkp`)

```sql
CREATE TABLE IF NOT EXISTS bkp_status (
    nick               TEXT NOT NULL,
    run_id             TEXT NOT NULL,
    started_at         TEXT NOT NULL DEFAULT (datetime('now')),
    finished_at        TEXT,
    result             TEXT,
    notified_at        TEXT,
    start_notified_at  TEXT,   -- Story 2b : réclamation de DÉBUT, distincte de notified_at (fin)
    PRIMARY KEY (nick, run_id)
);
CREATE INDEX IF NOT EXISTS idx_bkpstatus_pending ON bkp_status(nick, notified_at, finished_at);
CREATE INDEX IF NOT EXISTS idx_bkpstatus_pending_start ON bkp_status(nick, start_notified_at);
```

Table ajoutée dans `ensure_diff_db()`, additive (`CREATE TABLE IF NOT EXISTS`, comme `archive_stats`/
`diff_excluded_stats` en leur temps) — **pas de bump `DIFF_DB_SCHEMA_VERSION`** pour la table
elle-même : entièrement nouvelle, aucune donnée existante à transformer, un ancien binaire qui
ignorerait cette table continue de fonctionner sans dégradation sur tout le reste. `start_notified_at`
(Story 2b) est en revanche une colonne ajoutée à une table **déjà existante** : même patron
`ALTER TABLE ... ADD COLUMN` (contrôle via `PRAGMA table_info`) que `snapshot_file.type`/`mode`/`owner`
— et, comme pour ceux-ci, **bump `DIFF_DB_SCHEMA_VERSION` 6→7** (palier 7, voir le commentaire
« Historique diff.db » en tête de fichier). Aucune colonne `path` : hors du périmètre du codec de
chiffrement des chemins (`PathCodec`) — écritures/lectures directes, sans `_write_mode_check` ni
`_path_stored`. `run_id` = `uuid.uuid4().hex`, généré par `backup()` à chaque appel.

Jamais écrite par `Restore`/`Index`/`Prune` — exclusive à `backup()`. Sept méthodes `BorgHelperDB`
(toutes acceptent `db_path=None` → `self.get_diff_db(nick)`, même convention que
`store_archive_stats`/`store_repo_stats`) :

- `store_bkp_status_start(nick, run_id, db_path=None)` — `INSERT`, `started_at=datetime('now')`, reste
  `NULL`.
- `store_bkp_status_finish(nick, run_id, result, db_path=None)` — `UPDATE ... SET finished_at=...,
  result=? WHERE nick=? AND run_id=?` : c'est ce `WHERE` qui garantit qu'elle ne touche que la ligne
  créée par ce `backup()` (un seul appelant possible, celui qui a créé cette ligne).
- `store_bkp_status_safety_net(nick, run_id, db_path=None)` — `UPDATE ... WHERE finished_at IS NULL` :
  ne touche **que** si la fin normale n'a pas déjà écrit de résultat (jamais d'écrasement).
- `list_pending_bkp_status(nick, timeout_s, db_path=None)` — lecture seule, `WHERE nick=? AND
  notified_at IS NULL AND (finished_at IS NOT NULL OR started_at < datetime('now','-N seconds'))` ;
  `timeout_s` passé en f-string après `int()` (même idiome que `store_repo_stats`/
  `STATS_RETENTION_MONTHS`, jamais une valeur non castée).
- `claim_bkp_status(nick, run_id, db_path=None)` — écriture CAS, `UPDATE bkp_status SET
  notified_at=datetime('now') WHERE nick=? AND run_id=? AND notified_at IS NULL`, retourne
  `cur.rowcount==1` (`True` = cet appel a gagné).
- `list_pending_bkp_status_start(nick, db_path=None)` — Story 2b, lecture seule, `WHERE nick=? AND
  start_notified_at IS NULL` : **aucun délai à attendre**, contrairement à `list_pending_bkp_status`
  (une ligne est éligible dès son `INSERT`, `started_at` étant toujours posé immédiatement).
- `claim_bkp_status_start(nick, run_id, db_path=None)` — Story 2b, même patron CAS exact que
  `claim_bkp_status`, colonne `start_notified_at` au lieu de `notified_at` : `UPDATE bkp_status SET
  start_notified_at=datetime('now') WHERE nick=? AND run_id=? AND start_notified_at IS NULL`.

### `backup()` — écriture début/fin/filet de sécurité

```
set_priority_lock(nick)
wait_index_idle(nick)
run_id = uuid.uuid4().hex
ensure_diff_db(diff_db)
store_bkp_status_start(nick, run_id, diff_db)     # AVANT tout appel boex()
try:
    ... boex('create', ...) ...
    newretC = 0 ou 2 (inchangé)
    ... indexation post-backup (inchangée) ...
    store_bkp_status_finish(nick, run_id, 'success' if newretC==0 else 'error', diff_db)
    sys.exit(newretC)
finally:
    clear_priority_lock(nick)                      # inchangé
    store_bkp_status_safety_net(nick, run_id, diff_db)   # NOUVEAU
```

Le filet de sécurité dans le `finally` existant (qui relâche déjà `priority.lock`) ferme
immédiatement en `result='error'` toute ligne encore sans `finished_at` — couvre une exception non
gérée depuis `boex()` ou ailleurs dans le corps de `backup()`, **sans attendre** le timeout AD-7 du
watcher ci-dessous. C'est un filet **différent** de celui-là : le timeout AD-7 couvre le cas où le
processus est tué (SIGKILL/OOM) avant même d'atteindre ce `finally` (ex. le kernel OOM-killer ne
laisse jamais un process exécuter son `finally`) — dans ce cas, la ligne `bkp_status` reste
`finished_at IS NULL` en base pour toujours ; c'est au watcher, pas à `backup()`, de la traiter comme
un échec après le délai.

### Watcher (`borgHelperWWW`, premier composant de fond du fichier)

```python
async def _start_bkp_status_watcher(): ...   # crée _bkp_watcher_task
async def _stop_bkp_status_watcher(): ...    # _kill_live_borg(), annule la tâche

@contextlib.asynccontextmanager
async def _lifespan(_app):
    await _start_bkp_status_watcher()
    try: yield
    finally: await _stop_bkp_status_watcher()
app.router.lifespan_context = _lifespan
```

1.31.4 (story 57) : ni `@app.on_event(...)` (déprécié : sous fastapi 0.142 l'avertissement est attribué à ce module, une
erreur en avertissements stricts) ni `FastAPI(lifespan=...)` (absent de fastapi 0.63, paquet système `python3-fastapi` :
`TypeError`) — `app.router.lifespan_context` existe dans les deux (starlette 0.18 et 1.7) ; garde de structure du selftest :
ni `on_event`, ni `add_event_handler`, ni `on_startup`/`on_shutdown`. Avant 1.31.4 : `on_event`. Piles vérifiées (push
selftest, serveurs réels) : Python 3.10 + fastapi 0.63 / pydantic 1.8 / starlette 0.18 / uvicorn 0.15 (système) et Python
3.14 + fastapi 0.142 / pydantic 2.13 / starlette 1.7 / uvicorn 0.54 (`work/py/venv-3.14`). Autres écarts entre ces piles,
traités en 1.31.4 :

- pydantic 2 déprécie `.dict()` et `__fields_set__` (`_mdump`, `_mset`). Non traité, écart d'API : pydantic 2 refuse un
  nombre JSON pour un champ `str` et un décimal non entier pour un champ `int` (422 ; pydantic 1 convertissait : `"123"`, 7) ;
  une chaîne numérique pour un champ `int` reste acceptée (vérifié, pydantic 1.8 et 2.13).
- fastapi 0.142 : télémétrie OpenTelemetry auto-configurée et `strict_content_type` (corps JSON sans `Content-Type:
  application/json` -> 422) — `_fastapi_compat_kw` les coupe quand ces options existent (comportement de 0.63).
- fastapi 0.142 garde un `_IncludedRouter` paresseux dans `app.routes` (`_flat_routes`, récursif, contrôles du selftest).
- `_make_server._Server` (exécution directe) : uvicorn 0.54 ne force l'arrêt qu'au second SIGINT — `force_exit` posé à tout
  second signal (comportement documenté) ; il relance après `serve()` les signaux reçus, gestionnaire par défaut rétabli
  (mort par SIGTERM, atexit sauté) — liste `_captured_signals` vidée, sortie normale comme sous 0.15 ; il appelle `handle_exit`
  dans le VRAI gestionnaire de signal (`signal.signal`, fil principal) — `_LIVE_BORG_LOCK`/`_LIVE_GROUPS_LOCK` sont des `RLock`
  (un `Lock` déjà tenu par le fil principal s'interbloquait) ; au second signal, `_abort_connections` (par
  `loop.call_soon_threadsafe`, jamais depuis le gestionnaire) coupe les connexions ouvertes : sous Python >= 3.12 uvicorn
  attend leur fermeture même en arrêt forcé (un client qui ne lisait plus gardait le serveur vivant — mesuré). Sous uvicorn
  externe, rien de cela ne s'applique (voir README, Arrêt du serveur).
- TestClient : starlette 0.18 et 1.7 relancent toutes deux l'exception du serveur par défaut — le selftest crée le sien avec
  `raise_server_exceptions=False` (exception = réponse 500 = échec du contrôle, jamais l'arrêt du selftest).

Une tâche asyncio par processus **worker** uvicorn (`--workers 2` déjà documenté) — aucune
coordination inter-process nécessaire : chaque worker interroge indépendamment, et la réclamation CAS
de `claim_bkp_status`/`claim_bkp_status_start` garantit qu'un seul gagne par ligne même si plusieurs
l'observent au même balayage. `_bkp_status_watcher_pass()` (fonction synchrone, exécutée via
`asyncio.to_thread` pour ne jamais bloquer la boucle événementielle pendant les appels SQLite) : pour
chaque nick connu (`_nick_list('ALL')`), `ensure_diff_db(db_path, create=False)` (AD-12 : jamais créer
de fichier pour un nick sans historique), puis **deux** passages de réclamation dans le même bloc
`try`/`except` par nick (isolation inchangée, couvre les deux chemins) :

1. Fin (inchangé dans son critère de sélection) : `list_pending_bkp_status`/`claim_bkp_status`.
2. Début (Story 2b, nouveau) : `list_pending_bkp_status_start`/`claim_bkp_status_start` — aucun délai
   à attendre, une ligne fraîchement `INSERT`ée est immédiatement éligible.

Chaque réclamation gagnée journalise (log serveur, `stderr`) `nick`/`run_id`/`result` **et** déclenche
désormais un envoi push réel via `_send_bkp_push(nick, event, result)` (Story 2b, remplace la simple
journalisation de la Story 1 — voir [Envoi push réel](#envoi-push-réel-story-2b) plus bas).

`BORGHELPERWWW_BKP_WATCHER_INTERVAL` (déf. 30s) : période entre deux balayages.
`BORGHELPERWWW_BKP_STATUS_TIMEOUT` (déf. 21600s = 6h, AD-7 ; 1.28.4 : la clé rc `BKP_STATUS_TIMEOUT` du nick ou de
`[DEFAULT]` l'emporte — `_bkp_timeout(nick)` → `BorgHelper.bkp_status_timeout(nick)`, utilisé par `/access`,
`list_pending_bkp_status` du watcher, son message et son alerte Sentry, et l'alerte de retard) : délai au-delà duquel une ligne
`started_at` sans `finished_at` est traitée comme un échec par `list_pending_bkp_status` — SAUF si le marqueur du run vit et que son processus est
PROUVÉ un `borgHelper … Bkp` (1.0.228, story 122 : `bkp_live_runs`, `/proc/<pid>/cmdline`) ; au-delà de 4 x ce délai, `_check_long_bkp` (borgHelperWWW 1.39.0)
notifie « Bkp anormalement long », une fois par run, sans échec (push, et Sentry `long` niveau warning, revue 3 décision 7) — (et, depuis 1.0.154, affichée
« probablement interrompu » par `borgHelper -c Status`, avec le même délai du nick lu dans son propre rc) — **le
résultat en base reste `NULL`** dans ce cas précis (le watcher ne réécrit que `notified_at`, jamais
`finished_at`/`result` d'une ligne qu'il n'a pas lui-même terminée) : le `'error'` de la journalisation
est dérivé en mémoire (`row['result'] if row['finished_at'] else 'error'`), pas persisté — cohérent
avec le texte de la spec (« traitée comme `result='error'` **par le watcher** ») et avec la formule
CAS exacte donnée par `ARCHITECTURE-SPINE.md` (`UPDATE bkp_status SET notified_at=? WHERE run_id=? AND
notified_at IS NULL`, qui ne touche que `notified_at`).

### `POST /bkp` — asynchrone (AD-2, rupture de compatibilité)

`_build_borghelper_argv_env(cmd, nick, extra_args, passphrase)` factorise l'argv/env commun entre
`_exec_borghelper` (attend le résultat, `subprocess.run`) et `_launch_bkp_detached` (ne l'attend
jamais, `subprocess.Popen(..., stdout=DEVNULL, stderr=DEVNULL, stdin=DEVNULL,
start_new_session=True)`). `start_new_session=True` place le sous-processus dans sa propre session
POSIX (équivalent `setsid`) : il survit à un redémarrage/crash de `borgHelperWWW` pendant la
sauvegarde — sans ça, tuer/redémarrer le worker parent enverrait SIGHUP/SIGTERM au groupe de processus
et interromprait le `Bkp` en cours.

La réponse HTTP (`CommandResult(exitcode=0, stdout="Sauvegarde démarrée pour <nick> (pid <pid>) —
...", stderr="")`) est **synthétique** — jamais le `stdout`/`stderr`/`exitcode` réels de `borgHelper`,
qui ne sont plus jamais lus par `borgHelperWWW` pour cette route (`DEVNULL`). Seul échec possible côté
route : `OSError` au `Popen` lui-même (binaire manquant, `ulimit` atteint, etc.) → `HTTPException(500)`
— tout le reste (échec du `Bkp` lui-même une fois lancé) est invisible à cette réponse, capté
uniquement par `bkp_status`.

### Vérification

- `CodecSelfTest` (le nom ne couvre plus que l'historique — convention existante pour toute
  vérification DB de ce projet, voir `AGENTS.md`) : section « bkp_status » — écriture start/finish
  (succès et échec), filet de sécurité (ligne non finie → `error` immédiat ; ligne déjà finie →
  inchangée), `list_pending_bkp_status` (lignes finies + bloquées au-delà du timeout AD-7, jamais les
  récentes), `claim_bkp_status` CAS concurrent (`ThreadPoolExecutor`, deux réclamations simultanées sur
  la même ligne, une seule gagne). Story 2b : migration `ALTER TABLE ADD COLUMN start_notified_at` sur
  une base `bkp_status` créée avec l'ancien schéma (colonne absente, simulée par une table recréée sans
  elle) — colonne ajoutée, ligne existante intacte ; `list_pending_bkp_status_start` (`start_notified_at
  IS NULL` seul, aucun délai) ; `claim_bkp_status_start` CAS concurrent (même patron) — 314/314 `OK`.
- Test réel sur `demo.borghelperrc` (`borgHelperWWW -C demo.borghelperrc -K ... --port 8791`,
  `POST /api/bkp?nick=demo-modules`) : réponse en **~0,1s** (contre la durée complète de la sauvegarde
  auparavant) ; `bkp_status` observée directement en base — ligne `started_at` posée au lancement,
  `finished_at`/`result='success'` à la fin réelle du `Bkp` (~12s plus tard sur ce jeu de données) ;
  log serveur `[watcher] bkp_status (fin) réclamé : nick=demo-modules run_id=... result=success` dans
  le balayage suivant.

## `Status` — état rapide par nick (`borgHelper` 1.0.111, `spec-status-cli-etat-rapide`)

Commande CLI en lecture seule (1.0.186 : elle retire seulement, comme Report, les marqueurs de Bkp de processus morts),
**100% locale — jamais d'appel `boex`/`borg`** (contrairement à
`LstBkp`/`GetLastBkp`, qui interrogent le dépôt en direct). Trois sources, toutes déjà en base :

1. **Dernier backup connu** : `SELECT archive,archive_date FROM archive_stats WHERE nick=? ORDER BY
   archive_date DESC LIMIT 1` — gabarit exact de `list_files()` (`borgHelper:2735` avant cette story).
2. **Bkp en cours** : `BorgHelperDB.get_running_bkp_status(nick, db_path=None)` (nouvelle méthode,
   voisine de `list_pending_bkp_status`/`claim_bkp_status`, même style) — `SELECT run_id,started_at
   FROM bkp_status WHERE nick=? AND finished_at IS NULL ORDER BY started_at DESC LIMIT 1`. Lecture
   seule, aucune réclamation (`notified_at` intact). 1.0.154 (story 17) : `timeout_s` optionnel → clé `stale`
   (`COALESCE(started_at >= datetime('now','-N seconds'),0)` faux, même condition que `bkp_running_state` de `/access`).
   1.0.155 (story 18) : ligne « ouverte » au sens de `_BKP_OPEN_WHERE`, partagé avec `bkp_running_state` — sans fin, et
   aucun Bkp démarré après elle (ordre `started_at` puis `rowid`, celui de `last_bkp_status`) n'a fini en succès ; Status
   montre la plus récente. Un Bkp tué suivi d'un Bkp réussi n'est plus rendu ; un Bkp vivant suivi d'un Bkp en échec
   (second Bkp arrêté par le verrou du dépôt tenu par le premier : `priority.lock` admet plusieurs porteurs) l'est
   toujours ; un Bkp tué suivi d'un échec reste rendu jusqu'au délai (« probablement interrompu » ensuite). Délai :
   `bkp_status_timeout(nick)` → `_bkp_status_timeout(cfg, nick)` : clé rc `BKP_STATUS_TIMEOUT` (lecture `raw`, section
   ou `[DEFAULT]` ; une clé vide dans la section masque `[DEFAULT]`), sinon la variable, sinon 21600 ;
   `_bkp_timeout_parse` : `N`, `Ns`, `Nm`, `Nh` ou un nombre, ≥ 1 s, plafond 10 ans (au-delà `datetime()` rend NULL),
   invalide → 21600 ; `[WARN]` une fois par (nick, source, valeur) si invalide ou < 300 s. Relu à chaque appel : un
   abaissement s'applique aussi aux Bkp en cours. Limites : horloge qui recule (une ligne datée dans le futur reste la
   plus récente) ; CLI et service ne lisent le même délai que s'ils lisent le même rc (`-C` et
   `BORGHELPERWWW_CFGFILE`). `Status`
   range une ligne périmée dans `bkp_stale` (« probablement interrompu »), jamais dans `bkp_running`. 1.0.186 (story 55) :
   `status()` appelle `_status_one(nick, bkp_live=True)` : `bkp_running` vient de `_bkp_live(nick, quiet=True, strict=True)`
   (marqueur vivant + SA ligne — 1.0.196 : rapprochement par run_id —, marqueur sans ligne -> `en_attente`, orphelin ->
   `orphelin`, trace « sans suivi » -> `sans_suivi` (1.0.196) ; la source de Report ; `strict` :
   une erreur de lecture lève au lieu de rendre None -> rien sur le Bkp, jamais un faux « interrompu ») ; la ligne la plus
   récente, si elle n'est pas celle du Bkp vivant : périmée -> `bkp_stale`, sinon -> `bkp_interrupted` ({started_at,
   verifie = `repo_orphan_checkable(nick)`, dépôt local au sens de `_repo_local_path`, le prédicat de `repo_lock_holders`}).
   `_status_one(nick)` par défaut (`bkp_live=False`, borgHelperWWW /access qui n'en garde que build/rebuild) : base seule,
   comme avant — jamais de marqueurs, de `lock.roster` ni de /proc à chaque sondage. 1.0.198 (story 76) : avec `bkp_live`,
   sans marqueur vivant ni orphelin du roster rattaché à ses lignes, `_bkp_live` relit les lignes ouvertes du nick et, s'il y en
   a une non périmée sur un dépôt local, parcourt `/proc` (`_bkp_prelock_orphan` -> `orphan_create_runs` : borg create orphelin
   AVANT le verrou -> `orphelin`) — ~10 ms pour 666 processus (mesuré), dans la sonde bornée de 1 s de borgHelperWWW ; erreur de
   lecture dans cette recherche : aucun orphelin (jamais `bkp_unknown` pour elle). 1.0.188 (story 59) : ce calcul est
   `BorgHelper.bkp_state(nick, bkp_live=True)` (+ `bkp_unknown` : `_bkp_live` illisible), source unique de `_status_one` et de
   borgHelperWWW 1.31.5 (`_bkp_state` : /access `bkp_running`/`bkp_detail`/`bkp_interrupted`, alerte de retard — appel dans
   `_bounded_probe('bkpstate', …)` et seulement si `bkp_running_state` est vrai ou qu'un marqueur existe ; sonde figée :
   `_BKPSTATE_LAST`, sinon inconnu). `_lock_holder` : PID zombie (Z) ou mort (X), lu dans `/proc/<pid>/stat`
   (`_pid_state`), -> `'dead'` — un Bkp lancé par `POST /bkp` puis tué reste enfant non récolté du worker et `os.kill(pid, 0)`
   y réussit (mesuré : Status et /access le croyaient vivant ; l'Index se mettait en pause sans fin derrière son
   `priority.lock`, `index-paused.lock` resté) ; `/proc` illisible
   (hidepid) : inchangé. Délai et non
   verrou : `backup()` relâche `priority.lock` avant son Index de fin, ligne encore ouverte, et un Index externe peut tenir
   `index-running.lock` — aucun verrou ne prouve qu'un Bkp vit.
3. **Opération prioritaire en cours** : `check_priority_lock(nick)` (déjà existant, réutilisé tel
   quel) — voir la nouvelle section « Priorité Bkp/Restore/Prune sur Index » ci-dessus pour le
   changement sur `prune()`.

### Ambiguïté Restore/Prune assumée

`priority.lock` (un fichier `.<pid>` par porteur depuis 1.0.145) ne porte aucune information sur l'opération qui le tient — seulement qu'une opération
prioritaire (Bkp/Restore/Prune) est active. `Status` ne tente donc jamais de distinguer Restore de
Prune : si `check_priority_lock(nick)` est vrai et qu'aucun Bkp n'est détecté par `bkp_status`,
le message est « Opération prioritaire en cours (Restore ou Prune) ». Une seconde table de statut par
opération résoudrait l'ambiguïté mais est hors périmètre (chantier futur si le besoin se confirme).

### Affichage texte vs JSON

En texte, l'opération prioritaire n'est **jamais affichée si un Bkp en cours est aussi détecté** — redondant,
puisque c'est le Bkp lui-même qui tient ce lock ; un Bkp interrompu (`bkp_stale`, 1.0.154 ; `bkp_interrupted` et orphelin,
1.0.186 : son borgHelper mort ne tient plus le verrou) ne la masque pas. En JSON (`-j`), `priority_op_running` reste le
booléen **brut** de `check_priority_lock(nick)`, indépendamment de `bkp_running` — c'est au
consommateur machine de corréler les deux s'il le souhaite ; la sortie JSON est toujours une **liste**
`[{nick,last_backup,bkp_running,bkp_interrupted,bkp_stale,priority_op_running,build,rebuild}, ...]` (`bkp_interrupted` 1.0.186, `bkp_stale` 1.0.154, `build` 1.0.141, `rebuild` 1.0.143 : état du
fantôme, `null` sans reconstruction), même à un seul nick, pour une forme
homogène (contrairement à `RepoHistory`/`ArchiveHistory`, qui renvoient un objet unique et rejettent
le multi-nick).

### Vérification

- `CodecSelfTest` : `prune()` pose/relâche bien `priority.lock` (succès et exception, `boex`
  monkeypatché — `check_priority_lock` a une exception self-PID, voir `_check_pid_lock` ci-dessus,
  donc le test lit directement l'existence du fichier de lock plutôt que d'appeler
  `check_priority_lock` depuis le même process) ; `get_running_bkp_status` (aucune ligne / une ligne en
  cours / une ligne déjà terminée exclue) ; `Status` sur un jeu de nicks à états mélangés (dernier
  backup présent/absent, Bkp en cours détecté, opération prioritaire seule simulée via un PID externe
  vivant écrit directement dans le fichier de lock — `set_priority_lock` avec le PID du process de
  test aurait été vu comme « non tenu » par la même exception self-PID) — 317/317 `OK`.
- Vérification manuelle réelle sur `demo.borghelperrc` : `Bkp` réel lancé en arrière-plan, `Status`
  interrogé en boucle depuis un autre process pendant l'exécution — capture « Bkp en cours depuis
  HH:MM (XhYYmin) » pendant la fenêtre d'exécution, dernier backup + âge après coup ; idem avec un
  `Prune` réel — capture « Opération prioritaire en cours (Restore ou Prune) » pendant l'exécution,
  disparu après coup.

## `Storage` — vue par hôte de stockage (`borgHelper` 1.0.208 / `borgHelperWWW` 1.33.0 / UI 1.26.0, story 87a)

Lecture seule : `history.db` (`repo_stats`) et `df` pour un dépôt local ; jamais borg ni ssh (place libre et alertes :
1.0.209, section suivante). Fonctions de module de `borgHelper` :

- `_storage_of(cfg, nick, resolve)` -> `{storage, named, kind, repo, repo_id, warn}` pour une section rc. `kind` = accès au dépôt
  (`ssh`, `tunnel`, `local`, `autre`) ; `storage` = étiquette, qui est aussi la clé de regroupement. `_secret_form` (liste
  blanche, revue 4 row 53) : seules les formes strictes de borg 1 sont lues — `_STRICT_SSH` `ssh://[user@]hôte[:port]/chemin`
  (utilisateur sans `@:/`, aucun autre `@`), `_STRICT_SCP` `[user@]hôte:chemin` (aucun autre `@`, ni `=`, ni `::`), chemin local
  (sans « : » ou commençant par `/ . ~`), `file://` ; toute autre forme (`xxx://` hors `ssh://`, `s3:…@`, `rclone::…,secret=…`,
  `ssh://u:p/w@h/r`, `u:mdp@h:/r`…) -> avec `STORAGE`, rangée sous ce nom (`kind` `autre`, `repo` = schéma seul `sch://…`,
  `sch:…` ou `…`, identité = sha256 de l'URL dont le `…@` qui suit le schéma est retiré jusqu'au premier `@`, « / » compris, et,
  pour `rclone:`, chaque paire `,clé=valeur`) ; sans, `ValueError` citant le schéma seul (jamais l'URL ni un secret). Schéma cité
  pris d'une liste fixe (`_STORAGE_SCHEMES` : ssh, file, sftp, s3, b2, rclone, http, https, rest, socket, en minuscules), sinon
  `…` (premier mot d'une clé d'accès, d'un utilisateur, row 61) ; caractère de contrôle dans `BORG_REPO` (valeur sur plusieurs
  lignes : configparser y joint une ligne suivante indentée, `BORG_PASSPHRASE` compris) : `…`, avant tout autre test, chemin
  local et `file://` compris (row 60). `BORG_REPO` absent : `ValueError`. Forme scp dont le chemin
  commence par `//` (`u@h://r`) : chemin local (scp_path_re de borg 1). ssh (`_ssh_repo_host`) : `_storage_host_label(user, hôte,
  port)` — minuscules, IPv6 entre crochets, port normalisé par `int` (`_port_norm` : 22 omis), hôte de cette machine (`_this_host` :
  `_LOCAL_HOSTS`, `localhost*`, `ip6-*`, point final retiré, `ipaddress` — bouclage ou non spécifiée, forme courte par
  `inet_aton`, IPv4 dans IPv6 —, nom et nom court ; fqdn seulement pour un nom à point, `_fqdn_bounded` : fil démon borné à 2 s,
  mémorisé) -> `socket.gethostname()` ; utilisateur absent : son propre stockage (décision 2, rows 8 et 28 rejetées). Tunnel : hôte
  du dépôt sur cette machine ET `_remfo_target(SSH_REMFO)` dont le port écouté = port du dépôt (absent : 22, comparés par `int`) ->
  étiquette de la cible ; `SSH_REMFO` d'un autre port : dépôt ssh de cette machine ; illisible : « `tunnel non résolu (<nick>)` »,
  identité `tunnel?|<nick>`. Local : `file://` retiré, `~` développé, `abspath` ; sans `{…}` : `resolve(chemin)` -> (chemin réel,
  montage, raison) ; `warn` = raison.
- `_LocalResolver(budget=30, per_path=10, marker)` (un par appel de `storage`, `marker` = `CACHE_DIR/<préfixe>-storage-df-bloque.json`) :
  un enfant par chemin, `[sys.executable, -I, -c, _RESOLVE_PY, chemin, PID de borgHelper]` (mode isolé : ni `PYTHON*`, ni site
  utilisateur, ni dossier courant dans le chemin d'import ; `cwd='/'`) dans sa propre session —
  `prctl(PR_SET_PDEATHSIG, SIGKILL)` par ctypes puis sortie (code 4) si `getppid()` n'est plus ce PID, `realpath` écrit sur stdout
  (fin NUL), ouverture `O_RDONLY|O_DIRECTORY|O_NOCTTY|O_NONBLOCK` (autofs ; absent ou pas un dossier — lien vers un périphérique,
  fichier, fifo : jamais ouvert, row 64 — : code 3, aucun df), `fchdir` sur ce dossier (lecture refusée : `chdir`, qui n'ouvre
  rien ; inaccessible : code 6, « dossier inaccessible »), `exec df --output=target -- .` (introuvable : code 5) ; environnement
  de l'enfant : `PATH` et `LC_ALL=C` seuls (jamais une passphrase dans l'environ d'un df resté bloqué ; sous C, df ne remplace que
  les caractères de contrôle). Sortie
  lue au fil de l'eau (`select.poll`) jusqu'au NUL : chemin réel couvert par une clé expirée ou marquée -> enfant tué aussitôt
  (état `hit`) ; puis jusqu'à la fin ou au délai = min(`per_path`, reste de l'échéance, comptée dès le premier chemin). Au délai
  `killpg(SIGKILL)`, sortie relue 2 s au plus (chemin réel gardé), tube fermé, groupe retué en sortie d'exception. Délai réduit par
  l'échéance (reste < `per_path`) ou reste < 0,2 s : `_STORAGE_LATE`, rien retenu. Délai plein : clé retenue pour l'appel — montage
  du chemin réel (`_mount_table` : `/proc/self/mounts` avec le type, relu après un délai), ou le chemin réel même (montage `/` ou
  autofs), ou le chemin écrit (chemin réel inconnu : realpath bloqué). Décision 7 : enfant encore vivant après sa mise à mort ->
  `{clé: [pid, starttime]}` (champ 22 de `/proc/<pid>/stat`, lu juste après le `Popen`) ajouté à `marker`. Marques (`_load`,
  `_update`) : `flock(LOCK_EX|LOCK_NB)` sur `<marker>.lock` (ouvert `O_NOFOLLOW`) autour de chaque lecture-modification-écriture,
  réessayé 2 s au plus puis abandonné (marque non écrite ; verrou tenu ailleurs : jamais d'attente sans fin) ; lecture
  `O_RDONLY|O_NOFOLLOW|O_NONBLOCK`, fichier régulier seulement, 64 Kio au plus (FIFO, lien, fichier énorme : aucune marque) ;
  entrées filtrées (clé absolue dont `normpath` n'est pas `/` — `//`, `/./`, `/..` refusés —, `[pid > 1, starttime >= 0]`
  entiers ; toute exception de lecture : aucune) ; écriture par `<marker>.<pid>.tmp` créé `O_EXCL|O_NOFOLLOW` 0600
  puis `os.replace`, retiré sur échec ; marque non écrite : « `; marque non écrite (CACHE_DIR)` » ajouté à la raison. Vivante
  (`_mark_alive`) = même PID ET même starttime (jamais la ligne de commande) ; `/proc` refusé (`PermissionError`) : gardée ;
  starttime illisible (hidepid=2 : `/proc/<pid>` absent) : `os.kill(pid, 0)` — `EPERM` = vivant, gardée ; sinon retirée (fichier supprimé s'il est vide). Avant chaque chemin, clés retenues et marques cherchées
  sur le chemin écrit (et, en cours de route, sur le chemin réel). Popen impossible, df introuvable, df en échec (code ≠ 0, sans
  `--output`) : raison « `point de montage non lu (…)` ».
- `repo_id` (identité d'un dépôt) : `<étiquette d'accès>|<chemin>` en ssh/tunnel — chemin par `_storage_repo_path`
  (« / » doublés réduits d'abord ; `/./x`, `/~/x`, `~/x`, `./x` -> `x` relatif au dossier personnel, sa racine `/~`, `~`, `` ->
  `.` ; `/~u/x` -> `~u/x` ; `posixpath.normpath`) ; `local|<chemin réel>`. Tiré de l'accès, jamais de `STORAGE`.
- `BorgHelperDB.get_storage_measures(nick)` -> (première, dernière) `(unique_csize, updated_at)` par `updated_at`, `id` en
  départage (une ligne recopiée tard par la migration a un id plus grand qu'une mesure plus récente ; `get_repo_stats` lit
  désormais de même, story 106) ; `history.db` ouverte par son chemin (`_open_db(role='read')` : jamais créée, jamais migrée),
  délai de verrou 2 s ; table/base absente : `(None, None)` ; autre `sqlite3.Error` : levée. `storage_unmigrated(nick)` : la
  `diff.db` porte encore `repo_stats` (mesures d'avant 1.0.139) ; illisible : `sqlite3.Error` levée.
- `_storage_aggregate(repos)` : entrées par dépôt -> stockages triés. Même `repo_id` : nicks réunis, dernière mesure de plus grand
  `measured_at`, première de plus petit `first_at`, nom `STORAGE` préféré (`named` du dépôt ; le plus petit s'il y en a plusieurs),
  sinon étiquette résolue préférée à « `local ? (…)` », écriture `repo` la plus petite. Stockage : `size` = somme des dernières
  tailles des dépôts mesurés, `growth` = `size` − somme des premières, `first_at`/`last_at` = min/max, `days` (2 décimales),
  `growth_per_month` = `round(Σ croissance_dépôt / (durée_dépôt / 30.4375))` sur les dépôts dont la durée atteint un jour, sinon
  `null`. `_storage_merge` (sorties de plusieurs rc, `named` lu sur chaque dépôt) redonne la vue d'un seul appel.
- `BorgHelper.storage(nick, as_json)` (la CLI lui passe `-n ALL` tel quel, sans le développer avant : son contrôle du rc vient
  d'abord, row 62) : rc illisible (ouvert et lu par configparser d'abord) -> seule erreur `*` (« `Fichier <rc>
  absent` », sinon `_storage_err` : erreur configparser -> son type et sa clé seuls, `ParsingError`, `DuplicateOptionError (clé
  X)`, jamais la ligne, la valeur ni le chemin ; `OSError` -> type et `strerror`), code 1 ; erreur configparser d'une section :
  idem. Deux passes : stockage de chaque nick (tous les
  dépôts locaux résolus avant toute lecture de base), puis mesures. `None`/`ALL` -> nicks du rc (la CLI passe `ALL` sans `-n`,
  décision 5) ; nick hors
  `cfgreadnicks` (`DEFAULT`, `_…`) : « nick inconnu du rc » ; rc illisible, `BORG_REPO` absent ou borg 2 sans `STORAGE` : erreur,
  nick non placé ; `warn` : erreur, nick placé ; erreur SQLite de `history.db`, puis de `diff.db` (« diff.db illisible ») : erreur,
  nick placé sans mesure — base en erreur retenue par chemin pour l'appel (une base partagée par `DB_NAME` n'est attendue qu'une
  fois) ; mesures d'avant 1.0.139 : erreur qui nomme la commande qui les migre. Sortie passée par `_bsr` (chaînes non UTF-8 :
  `backslashreplace`). Rend 1 s'il y a une erreur. Texte : `printer` (stderr), `_storage_text`.

borgHelperWWW : `GET /storage` (`_ROUTE_LEVELS` 1, absent de `_ROUTE_NICK_DEFAULT`, écarté en tête de `_check_group_access` :
un `?nick=` éventuel est ignoré, jamais un 403 qui le nommerait ; la route filtre seule) — `_storage_nicks` -> (nicks lisibles, erreurs) : `_effective_level >= 1` sur le rc du nick ; décision 6 :
droits illisibles (exception de `_cfgread`/`_effective_level`) -> nick omis, ni compté ni nommé, `errors['*']` =
`_STORAGE_RIGHTS_MSG` (générique), nick et exception au journal (`[WARN] /storage : …`, chemins de rc retirés ; texte de
`_storage_err` — erreur de configparser : type, clé et « (ligne N) » seuls, jamais la ligne brute du rc, row 62) ; nom hors
`_valid_nick_name` (section `[ALL]`, `all` compris ; nick nu en mode dossier) écarté avant tout filtrage — jamais un `-n ALL`
lancé, qui développerait tout le rc (row 63) ; rc illisible :
`_STORAGE_RC_MSG` sous `'*'` (mode `-C` : `CFGFILE` ouvert d'abord — absent ou refusé —, ou `_nick_list` qui lève ; garde AST
de `_dm_source_guard` : toute lecture de `CFGFILE` dans `_storage_nicks` sous un `if not DIR_MODE:`, row 65) ; mode
dossier : `_rc_bare_nicks` note l'échec dans l'instantané de la requête (`nicks_err`, une seule lecture des nicks d'un rc), et
chaque préfixe de `_rc_state().unavailable` (rc listé par le maître mais absent ou refusé) est dit de même ->
`'<préfixe>:*'` sans autorisation par groupes, sinon
`_STORAGE_RIGHTS_MSG` sous `'*'` (jamais le nom d'un rc). Avis sur une même clé réunis (« `a ; b` »), jamais écrasés.
Puis un `_exec_borghelper('storage', nicks du rc, ['-j'])` par rc : `HTTPException` (délai 504, `_rc_launch_check` 503, préfixe
disparu 404), `OSError` ou sortie non JSON -> `errors['<préfixe>:*']` (`'*'` en `-C`), les autres rc gardés ; vues réunies par
`_storage_merge`, erreurs ajoutées ; code = le pire, 1 dès qu'une erreur est dite (HTTP 400, corps complet). Jamais en cache.
Mode dossier : chaque rc par `_exec_dir` ; `_expose_json('storage')` expose `nicks` (stockages et dépôts), les clés d'`errors` (`'*'`
d'un rc illisible pour son borgHelper -> `'<préfixe>:*'` ; conseils
« `borgHelper -c` » réécrits « `borgHelper -C <rc préfixe> -c` », nick nu gardé), et l'étiquette « `tunnel non résolu (<nick>)` » et l'identité `tunnel?|<nick>|…` (deux rc au même nick nu jamais réunis).
UI : `loadStorage` (appelée au début de `loadMachines`, non attendue, numéro de chargement contre les réponses dépassées),
`storageHtml` (`escapeHtml` partout, erreurs par nick et par rc dessous) ; 404 de route (`detail: "Not Found"`, serveur < 1.33.0) :
bloc masqué ; code 1 (HTTP 400) : vue et erreurs affichées.

Vérifié : CodecSelfTest (15 contrôles « Storage »), push selftest (`/storage` modes `-C` et dossier, vue comparée aux sorties
CLI de chaque rc), test UI.

## Place libre des stockages et alertes (`borgHelper` 1.0.209 / `borgHelperWWW` 1.34.0 / UI 1.27.0 / SW 1.4.0, story 87b)

**Mesure** (par dépôt, décision 8) : `BorgHelper._storage_measure(nick, cfg, budget=10)`, appelée une fois par Bkp par `_space()`
de `backup()` (revue 87b rows 30, 53, 54) — APRÈS l'Index de fin (`index-running` rendu par son `finally`), `priority.lock`
relâché par `_space()`, APRÈS `store_bkp_status_finish` (et l'alerte `bkp_error` d'un échec), AVANT le JSON de sortie (`borgHelper_storage` ;
un `borg create` en échec n'imprime d'ordinaire aucun JSON, rien n'est alors imprimé) et `sys.exit`. Un Restore, un Prune ou un Index en pause n'attend jamais la mesure, ni le
push de fin. `(Exception, SystemExit)` rattrapés (`[WARN] … non mesurée`) ; `KeyboardInterrupt` et `SystemExit(130)` relancés par
`_storage_measure`, absorbés par `_space()` (`[WARN] … mesure de place interrompue`, Bkp déjà fini : résultat et code inchangés).
SIGTERM pendant la mesure (aucun gestionnaire : arrêt systemd, délai de borgHelperWWW) : Bkp déjà enregistré « success », sortie
143 sans JSON — fenêtre connue (row 70) ; l'attente de `store_bkp_status_finish` (verrou, jusqu'à 300 s) précède le JSON, comme le
résultat. Budget unique (rows 55, 68) : `budget` (10 s) couvre tout — `_fqdn_bounded(1 s)`, résolution du nick, autres nicks
(sections lues sous l'échéance), df, bases ; seuls la marque Sentry (0,5 s) et les planchers des attentes SQLite (0,1 s) le
dépassent : pire cas ~11 s. Aucun accès disque non borné dans ce processus (row 52). Étapes :
1. dépôt du nick : `_storage_of(cfg, resolve=_LocalResolver(budget=per_path=max(1, min(_STORAGE_OWN_RESOLVE=5 s, budget/2)),
   marqueur de 87a, `reread`=`lock_wait`=0,5 s))`, dans le budget ; délai plein (tolérance de 0,05 s sur `capped`, calculé avant le temps de `_hit`, rows 68, 77) :
   montage marqué ; `ValueError` (borg 2 sans `STORAGE`) -> `_storage_measure_unplaced` (ligne `unknown`, identité `?|<nick>`, `[WARN]`
   seulement si la raison change). Clés (rows 40, 52, 66, 72) : `rkey` = `repo_id` (dépôt local :
   chemin résolu par l'enfant, sinon écrit) -> `storage_space.repo_key`, état d'alerte ; `wkey` = chemin ÉCRIT (`_norm_local` :
   `normpath(abspath)` — row 76 : borg ne développe JAMAIS `~` dans un dépôt local, mesuré ; aucun accès disque ni annuaire) ->
   `storage_space.repo_wkey`, retrouvé par Storage et Report sans rien résoudre ; mesure non résolue (`resolved` faux) : `repo_key`
   de la dernière mesure du même `repo_wkey` (row 75). Dépôt ssh de cette machine : `_here_path` -> `~<utilisateur du dépôt>/…`
   (`~/…` compris), développé par `_SPACE_PY` avec l'annuaire (`_child_env` : jamais HOME, row 76) ; `~` qui reste : code 7,
   « utilisateur du dépôt inconnu ici ». Étiquette de repli (`local ? (…)`, `warn`, non nommé) : mesure écrite avec `label` NULL (row 44 :
   jamais un chemin en base), état non touché.
2. `_storage_merged({nick: entrée}, deadline=fin du budget)` (marques de df bloqué des autres nicks : verrou 0,5 s, sautées à moins
   de 3 s de la fin, row 77) : autres nicks du rc par leur section seule (sautés à moins de 2 s de
   la fin) ; leurs chemins locaux collectés sans accès disque, puis résolus par UN enfant `_realpaths_bounded` (`python -I -c
   _REALPATH_PY`, `expanduser` puis `realpath` — lstat, jamais d'ouverture —, PDEATHSIG, session à part, min(3 s, reste − 3 s) ;
   résultats lus jusqu'au délai) — chemin couvert par une marque de df bloqué ou non résolu : chemin écrit ; montage = plus long
   préfixe de `/proc/self/mounts` (row 52 ; mémorisé par instance avec les sections lues et la liste des nicks), fusion 87a
   (`_storage_aggregate`) -> étiquette M du stockage fusionné, `storage_id` = sha256(M)[:24], `repo_key` = sha256('repo|'+repo_id)[:24],
   taille, croissance, capacités : nicks de M seuls (row 60) ; pairs de l'alerte = nicks de M ∪ nicks cités par l'état de M (row
   32 ; section absente d'un rc LU — le nick mesuré figure dans `cfgreadnicks()` — : écarté, row 64 ; illisible : inconnu). Bases
   lues : `get_storage_measures(pair, timeout=min(2 s, reste))` des nicks de M -> taille du stockage, croissance mensuelle ; jours
   restants : `_growth7` — somme des rythmes des SEULS dépôts mesurés sur au moins `_STORAGE_DAYS_WINDOW` (7) jours (row 36).
3. `target` de `_storage_of` : ssh/tunnel `{user, host, port, path, here}` — `here` = `_this_host(hôte) and port ∈ {absent, 22}`
   (row 3) ; local `{here, path réel, warn}`, `None` si `_borg_runs_elsewhere(cfg)` (SSH_REPO/SSH_REMFO, même prédicat que
   `_repo_local_path`) ; `None` aussi pour un tunnel non résolu ou une forme borg 2. Source :
   - `here` : `_df_local_space(chemin, min(reste − 1, 5 s))` — enfant `python -I -c _SPACE_PY` (`PR_SET_PDEATHSIG`, PID du parent
     vérifié, `~u` développé par lui — code 7 si inconnu, row 45 —, dossier seul ouvert puis `fchdir`, `config` du dépôt lu —
     `[repository] storage_quota` — écrit `Q:<valeur>\0`, puis `exec df --output=avail,size,used -B1 -- .`), `PATH`/`LC_ALL=C`, cwd
     `/`, repli `df -P -k` dans l'enfant si `--output` échoue (row 61) ; ssh de cette machine : `_here_path` (absolu ; relatif -> `~<user du dépôt>/…` ; `~u/…` tel quel — jamais `pwd` dans
     borgHelper) ; montage marqué ou non lu : « df local : montage qui ne répond pas (df bloqué) » (jamais le chemin). Dépôt ssh de
     cette machine dont le df local échoue sur « dossier du dépôt inaccessible » ou « utilisateur du dépôt inconnu ici » : df par
     ssh (row 43 — dossier d'un autre compte) ; « dépôt absent » : jamais ;
   - sinon `_ssh_df_argv` : `shlex.split(BORG_RSH or 'ssh')`, options `-o BatchMode=yes -o ConnectTimeout=<1..4> -o
     ControlMaster=no -o ControlPath=none` insérées juste après le premier élément de nom `ssh` (row 16), `[-p port]`,
     `[user@]hôte`, `_remote_df_cmd` = `sh -c '<script>'` cité, script `P=<Q>; if command -v timeout …; then T='timeout 5'; else T=;
     fi; $T df --output=avail,size,used -B1 -- "$P" 2>/dev/null || $T df -P -k -- "$P"` (Q = `shlex.quote` ; `~u` non cité,
     `[A-Za-z_][A-Za-z0-9_.-]*$?`, développé par l'affectation ; POSIX quel que soit le shell de connexion ; rows 35, 61 : sonde
     `timeout 5 true` — BusyBox ancien à `timeout -t` : sans ; un df en état D peut survivre à `timeout`, ssh reste tué à 6 s) ; `ValueError` avant lancement : utilisateur hors `_SSH_USER_OK`, hôte hors `_SSH_HOST_OK` (`(?!-)…`, IPv6 permis),
     port non numérique, caractère de contrôle ; `_run_bounded` (session à part, `preexec_fn=_pdeathsig_fn()` — tué avec borgHelper ;
     `prctl` résolu une fois dans le parent, row 62 ; enveloppe `BORG_RSH` qui lance ssh en petit-enfant : couverte par la seule
     mise à mort du groupe au délai —,
     entrée fermée, délai min(reste − 1, 6 s), `killpg(9)`, relecture 0,5 s) ; `_df_pair` : ligne de trois entiers (GNU) ou ligne
     `-P -k` (blocs 1 Kio) ; taille ≤ 0 ou occupé + libre ≤ 0 : « taille du système de fichiers nulle » (rows 2, 37) ; raisons sans
     sortie distante ;
   - sinon capacité déclarée : `min` des `STORAGE_SIZE` valides des pairs (`_cfg_raw`, `_parse_bytes` ; ≤ 0, illisible ou
     `OverflowError` : `[WARN]`, écartée), `used = taille du stockage`, `free = max(0, capacité − used)`, `declared` — sauf si le
     dernier df connu de CE dépôt (`get_storage_space(n, None, repo_key)` de chaque nick du stockage sur ce dépôt, row 41) a moins de
     `_STORAGE_DF_RECENT_DAYS` (7) jours : `unknown` + raison ;
   - sinon `unknown`. Quota (row 14) : `free = min(free, quota − taille du dépôt)`, `size = min(size, quota)`, `used = size − free`.
   ~1 s du budget reste toujours pour Sentry (row 33).
4. `store_storage_space(nick, row, timeout=min(2 s, reste))` : une tentative, base jamais créée (garantie au début du Bkp) ; `False`
   -> état non touché (row 34).
5. `_storage_alert_state(nick, sid, M, pairs, entrées, cfgs, row, dg, reste)` -> `(alert, alert_sent)` ; `alert` = nick cité par
   l'état (row 42, aussi pour une mesure inconnue ou de repli).

**Seuils** : `_storage_alert_keys(cfg)` -> `(pct, qty, days, raisons)` — décision 10 : `STORAGE_ALERT` « N », « N% » ou « N%% » (row
38 : `%%` -> `%`) (1 ≤ N ≤ 100), quantité **avec unité** (`_parse_bytes(unit=True)`), `_OFF_WORDS` (off, none…) éteint, sinon
raison + 90 ; `STORAGE_ALERT_DAYS` (0/off éteint, défaut 30) ; lus par `_cfg_raw` (`raw=True`). `_keys_off` : nick tout à off
(décision 11). `_space_pct` : occupé / (occupé + libre) (décision 14). `_space_hits(vue, jours, seuils)` : critères atteints.

**État d'alerte** : `CACHE_DIR/<préfixe>-storage-alert.json` (`_storage_alert_path`) `{storage_id: {state 'triggered'|'armed',
crossing, since, label, nicks (nus, cités : dépôt au-dessus de leur seuil), views {nick cité: {pct, free, size, days_left, source,
measured_at}} (row 31), repos {repo_key: {measured_at}}, measured_at, source, free, size, pct, days_left, why, rearmed_at,
sentry_sent, sentry_claim}}`. `_storage_alert_state` : dernière mesure de chaque dépôt du stockage (la sienne, celles des pairs non
éteints par `get_storage_space(pair, sid, repo_key, timeout borné)`), critères de chaque nick (section illisible : inconnu) ; sous
`_state_update` (verrou `.lock` `LOCK_EX|LOCK_NB` réessayé ≤ 2 s ; `_state_load(strict=True)` : fichier présent mais illisible ->
`None`, jamais réécrit ; entrées non mesurées depuis 180 jours retirées ; entrée d'une AUTRE identité qui suit ce `repo_key` :
ce dépôt et ses nicks seuls retirés (plus aucun dépôt : entrée retirée ; plus aucun nick : `armed`) — rows 47, 60 ; `repos`,
`nicks`, `views` d'un autre type écartés (`_state_reps`, `_state_list`, row 63) ; mesure plus ancienne : `entry` rendu (row 60) ;
dépôts des pairs évalués sur une mesure connue ajoutés à `repos` ; mesure plus ancienne que `repos[rk].measured_at` ignorée ; row 32 : dépôt d'un pair dont `repos[...].measured_at` est
plus récent que la ligne lue -> inconnu) : cités = nicks atteints ∪ nicks inconnus déjà cités dont le dépôt est suivi par l'entrée ou inconnu (row 60) ; cités et état absent/`armed` ->
`triggered`, `crossing` + 1, `since`, `sentry_sent` faux ; cités et `triggered` -> mise à jour ; aucun et `triggered` -> `armed`.
Chiffres de l'entrée : vue du nick cité le plus plein, sinon ceux d'avant (row 46). Sentry (row 33) : `sentry_sent` faux ->
réservé SOUS le verrou (`sentry_claim`, repris après `_STORAGE_SENTRY_CLAIM` = 120 s ; horloge reculée — delta négatif jusqu'à
un jour — : tenue, row 56 ; deux Bkp ensemble n'envoient qu'une fois) ;
budget restant ≤ 0,5 s : `[WARN] … reportée`, envoyé à la mesure suivante ; aucun nick cité avec `storage` dans `SENTRY_ALERTS` :
`sentry_sent` vrai sans envoi. Envoi : `sentry_alert('storage', storage_id, _storage_alert_text(…), flush_timeout=reste)` (row 4 :
étiquette et empreinte Sentry = `storage_id`), puis (row 56) `sentry_sent` vrai si l'événement est parti ou sans DSN
(`_sentry_dsn()`) ou Sentry inutilisable (`_sentry_unusable` : `sentry_sdk` absent ou aucun client actif, row 69), sinon
`[WARN] … non envoyée` une fois par franchissement (`sentry_warned`) et `sentry_claim` rendu ; envoi borné à reste − 0,5 s, marque
attendue max(0,5 s, reste) (row 68), `[WARN]` si non écrite. Franchissement :
`[WARN]` au texte de la décision 7.

**Lecteurs** (jamais ssh ni borg) : `_storage_collect` (Storage) — par nick et chemin écrit du dépôt (rows 40, 52, 72 : `wkey`,
sans accès disque ; jamais l'étiquette re-résolue) -> `get_storage_space(nick, repo_wkey=…)` (base déjà en erreur sautée ; dernière mesure,
`last_known` et `unknown_since` pour une mesure inconnue, décision 15), `_space_pub` (row 44 : sans `label` ni `used`) ; `alert` =
`_state_cites(état, nick, repo_key de cette mesure)` (nick cité par une entrée `triggered` qui suit ce dépôt) ; `_storage_aggregate` : `space` du
dépôt (`_space_rank`), `days_left` = libre / croissance des nicks de l'appel (≥ 7 jours, row 19), stockage : `alert` d'un dépôt,
`space` du dépôt le plus plein ; `_storage_text` / `_space_line`. Report (jumelles `report`/`report_offline`, ligne de dépôt vide,
lignes de message) : `_report_space` avant la mise en forme (même recherche par nick et chemin écrit — `_storage_of` avec un
résolveur nul : aucun accès disque, aucun autre nick (row 52) ; ⚠ par le `repo_key` de la mesure trouvée ; dépôt
distant à `reste` vide : `free` de la dernière mesure ou de la dernière connue ; dépôt local à quota : `reste` borné),
`_report_space_mark` après « ⚠ dépôt absent » (« ~ », « (place inconnue depuis …, dernière mesure connue du …) » — row 39,
décision 15 —, « — ⚠ stockage presque plein » + `***`/`errhost` + code 1 — décision 12 —, `-j` : `stockage` sans croissance,
`last_known` par `_space_pub`).

**borgHelperWWW** : `_storage_alert_pass()` à la fin de chaque passage du watcher — pour chaque rc (`_storage_rcs` : mode `-C` par
`_bhn`, ou chaque rc servi hors préfixe suspendu), chaque entrée `triggered` : nicks cités -> exposés (hors rc : écartés) ; pour
chaque abonnement non expiré au type `error` d'un de ces nicks non en pause (`_push_muted`), UN par UN (row 48) :
`_storage_claim('<préfixe>|<storage_id>|<endpoint>', '<crossing>|<since>')` -> (réservé, essais faits)
(`push.db.storage_alerts` : lue d'abord — déjà notée sans essai échu : aucune écriture —, puis `ON CONFLICT … WHERE crossing !=
excluded.crossing`, ou reprise d'un essai échu (`retry_at` ≤ maintenant, comparer-et-échanger) ; décision 13 : par abonné) puis
`_push_deliver` (rend True, 'retry' — 5xx, 429, réseau — ou False — 400, 403, 413… : jamais renvoyé ; panne de l'appel : 'retry',
les abonnés suivants servis) ; 'retry' : `_storage_claim_retry` (`attempts` + 1, `retry_at` = passage suivant puis 60 s doublés,
abandon après `_STORAGE_PUSH_TRIES` = 5 envois ; rows 58, 71, 73 ; colonnes ajoutées par `ensure_push_db` à une table d'avant,
sous `BEGIN IMMEDIATE` avec relecture de `table_info`, « duplicate column » toléré — row 74). Row 78 : `retry_at` posé AVANT l'envoi
(bail `_STORAGE_PUSH_LEASE` = 60 s : un autre worker n'envoie pas en même temps ; envoi interrompu : renvoyé) ; suivi d'après
(`_storage_claim_done` : servi, refusé ou abandonné ; `_storage_claim_retry`) dans son propre `try` — raté : le bail renvoie,
jamais perdu ; garde SQLite : 28 ouvertures
(payload `event: 'storage'`, `nicks` = ceux de son périmètre, chiffres du dépôt le plus plein parmi eux par `views` — row 31 —,
`storage_key` = `<préfixe>|<storage_id>` — row 49 —, aucune vue de ses nicks : chiffres omis — row 59 —, `storage` « tunnel non résolu (<nick>) » exposé — row 44). Réservations
purgées avec l'abonnement (`_storage_claims_purge` : `_push_purge_expired`, `_push_delete_endpoint`) et, à chaque passe, celles
d'un stockage absent de tout état servi (`_storage_claims_stale`, rows 63, 67 ; état illisible, rc en erreur, suspendu ou indisponible —
`_rc_state().unavailable` — : gardées ; mode `-C` sans rc servi : aucune purge ;
lecture d'abord, rien à retirer : rien écrit). Abonné sans nick actif : rien
réclamé (reçu à la reprise si toujours `triggered`). `PUSH_DB_SCHEMA_VERSION` 3, version écrite 1. Report `-o` en cache :
`_external_fingerprint` ajoute `_storage_state_mtimes()` (row 25) ; `_expose_row` réécrit `stockage.storage` d'un tunnel non
résolu. `/storage` : `space`/`alert` relayés (`_storage_merge`). SW 1.4.0 : `describe` d'un `event: 'storage'`, tag
`storage-<storage_key>`. UI : ⚠ sous le stockage, `storageSpaceHtml(space, alert)` sous chaque dépôt.

Vérifié : CodecSelfTest (12 contrôles « Stockage, … », df factice, Sentry neutralisé ; contrôles à vrai borg et à Bkp sur dépôt
local avec `STORAGE_ALERT=off`), push selftest (5 contrôles), test UI.

## `push.db` — clés VAPID et abonnements push (`borgHelperWWW` 1.17.0 Story 2a / 1.18.0 Story 2b de `spec-notifications-push`)

Story 2a : stocke/expose les clés VAPID et les abonnements. Story 2b (voir [Envoi push
réel](#envoi-push-réel-story-2b) plus bas) câble le watcher `bkp_status` ci-dessus à `pywebpush` pour
un envoi réel. Fichier SQLite **dédié**, jamais `scopecache.db` (AD-6) : contrairement à ce dernier
(cache reconstructible à volonté), `push.db` porte les clés VAPID et les abonnements eux-mêmes — une
perte n'est **pas** récupérable.

`pywebpush` (`borgHelperWWW` 1.18.1, vendoring en 1.18.2) est traitée comme une **dépendance
optionnelle** côté code, même si elle est désormais vendorisée par défaut (voir plus bas) :
`import pywebpush` en tête de fichier est en `try/except ImportError`, absent →
`_PYWEBPUSH_AVAILABLE=False`, `webpush=None`. Ni `push.db` (CRUD des abonnements, `/push/subscribe`)
ni le reste de `borgHelperWWW` n'en dépendent pour démarrer — seul `_send_bkp_push` court-circuite
(`return` immédiat, aucun envoi, aucune exception) tant qu'elle n'est pas disponible. Un `[WARN]` au
démarrage (stderr) le signale.

**Vendoring (`borgHelperWWW` 1.18.2, `spec-push-vendoring`)** : `pywebpush`/`py_vapid`/`http_ece` ne
sont des paquets d'aucun dépôt apt (PyPI-only) — jamais forcément présents sur un hôte de production
qui n'a jamais eu besoin d'installer de dépendances Python hors stdlib pour `borgHelper` (CLI)
lui-même, et l'admin refuse d'imposer `pip`/`venv` aux utilisateurs. Les trois (purs Python, aucune
extension compilée, ~240 Ko) sont copiés **tels quels** (aucune modification, licences MPL-2.0/MIT
préservées) dans `Borg/vendor/` — voir `vendor/README.md`. `sys.path.insert(0,str(Path(__file__)
.resolve().parent/'vendor'))`, ajouté juste avant le `try/except` ci-dessus, fait que l'import trouve
la copie vendorisée en premier, sans jamais toucher à `site-packages`. Leurs propres dépendances
(`aiohttp`, `requests`, `cryptography` — plus lourdes, potentiellement compilées) restent des paquets
apt externes, **jamais vendorisées** (`python3-aiohttp`/`python3-requests`/`python3-cryptography`,
tous dans les dépôts Ubuntu jammy) : le `try/except ImportError` reste donc nécessaire même avec le
vendoring, en défense en profondeur si cet `apt install` n'a pas été fait. Vérifié en masquant
temporairement les trois paquets pip de `site-packages` : import réussi depuis `vendor/` seul,
`push_selftest` 26/26 OK. Mise à jour future du code vendorisé : manuelle, sur CVE/bug rapporté
uniquement — jamais automatique.

Même traitement d'import optionnel pour `py_vapid` (dépendance de `pywebpush`, mais importée
directement dans `_generate_and_store_vapid_keys` — pas garanti co-présent si quelqu'un installe les
deux séparément, désormais vendorisée elle aussi) : `_init_vapid_keys()` (appelée sans garde au niveau
module, `PUSH_VAPID_PRIVATE_KEY,PUSH_VAPID_PUBLIC_KEY=_init_vapid_keys()`) capture `ImportError` et
retourne `None,None`. **Nuance importante** : `_load_or_generate_vapid_keys` relit une paire déjà
stockée dans `push_vapid_keys` (id=1) sans jamais importer `py_vapid` — seule la toute première
génération (aucune ligne encore en base) l'exige. Un serveur qui a déjà démarré une fois avec
`py_vapid` disponible continue donc de fonctionner sans, même si le vendoring venait à disparaître
ensuite (`vendor/` supprimé par erreur, par exemple).

### Fichier et schéma

`PUSH_DB` (réglage `BORGHELPERWWW_PUSH_DB`/`--push-db`, défaut `<cache_dir>/<db_prefix>-push.db`,
co-localisé avec `cache.db`/`diff.db`/`scopecache.db`). `ensure_push_db()` : **même gabarit exact** que
`ensure_scope_cache_db()` (`db_meta`/`_check_set_meta`/`PUSH_DB_SCHEMA_VERSION`(1)/
`PUSH_DB_BASE_SCHEMA_VERSION`(1), `sqlite3.DatabaseError` → message + `sys.exit(1)`) — seul le message
d'erreur diffère délibérément (jamais « supprimez le fichier », toujours « ne pas supprimer, restaurer
une sauvegarde » — AD-6). Appelée une fois au module-level au démarrage.

```mermaid
erDiagram
    db_meta {
        TEXT key PK "schema_version | borghelper_version"
        TEXT value
    }
    push_vapid_keys {
        INTEGER id PK "CHECK(id=1) — une seule paire, jamais régénérée"
        TEXT private_key "brut base64url (32 octets)"
        TEXT public_key "brut base64url (point EC non compressé, 65 octets)"
        TEXT created_at
    }
    push_subscriptions {
        INTEGER id PK
        TEXT endpoint "UNIQUE — identité PushSubscription du navigateur"
        TEXT p256dh
        TEXT auth
        TEXT scope_nicks "JSON, figé à la création/au réabonnement (AD-4)"
        INTEGER notify_start
        INTEGER notify_end
        TEXT expires_at "NULL = à vie"
        TEXT created_at
    }
```

### Clés VAPID (EC P-256, générées une fois)

`_generate_and_store_vapid_keys(conn)`/`_load_or_generate_vapid_keys(conn)` : génération via
`py_vapid.Vapid().generate_keys()` (dépendance transitive de `pywebpush`, confinée à `borgHelperWWW`
— AD-5, `borgHelper` reste stdlib-only). Format de stockage choisi : **brut base64url**
(`b64urlencode(num_to_bytes(private_value,32))` pour la privée, `b64urlencode(public_bytes(X962,
UncompressedPoint))` pour la publique) plutôt que PEM — compatible tel quel avec
`py_vapid.Vapid.from_string()`/`from_raw()` (Story 2b, signature des requêtes push) **et** avec
`applicationServerKey` côté navigateur pour la clé publique (`PushManager.subscribe()`, Story 2b) :
aucun ré-encodage requis dans un sens comme dans l'autre.

`INSERT INTO push_vapid_keys (id,...) VALUES (1,...) ON CONFLICT(id) DO NOTHING` : filet contre une
course entre deux workers uvicorn démarrant simultanément sur un `push.db` tout neuf — le perdant relit
simplement la ligne gagnante (`CHECK(id=1)` garantit qu'il ne peut jamais y avoir deux paires). Jamais
régénérées ensuite (Non-goal du spec — une rotation invaliderait tous les abonnements existants).
Clé publique exposée sur `GET /version` (déjà public, sans clé API — investigué à l'implémentation :
c'est le point où le futur Service Worker (Story 2b) en a besoin, au chargement de l'UI) :
`{"vapid_public_key": "..."}`.

### Abonnement : `scope_nicks` figé au calcul RBAC courant (AD-4)

`_current_scope_nicks(request)` : même mécanisme que `GET /access`
(`_effective_level`/`_parse_groups`/`_nick_list('ALL')`) — tout nick où l'appelant a au moins un accès
en **lecture** (`eff>=1`). `GROUPS_HEADER` désactivé (autorisation par groupes éteinte) → tous les
nicks connus (cohérent avec `/access`, qui reflète alors `admin`/illimité partout).

`POST /push/subscribe` : `INSERT ... ON CONFLICT(endpoint) DO UPDATE` — un ré-abonnement avec le même
`endpoint` **recalcule** `scope_nicks` (et `p256dh`/`auth`/préférences) plutôt que de créer un doublon
ou de laisser le périmètre figé à la toute première souscription (Design Notes du spec : AD-4 « jamais
recalculé dynamiquement » s'applique **entre deux souscriptions**, pas à un réabonnement explicite —
une personne dont les groupes ont changé doit pouvoir rafraîchir son périmètre sans d'abord se
désabonner). `PATCH /push/subscribe` ne touche en revanche **jamais** `scope_nicks` — seules
`notify_start`/`notify_end`/`expires_at` sont modifiables après création, sur un `endpoint` déjà connu
(404 explicite sinon — jamais de création silencieuse).

### `expires_in_days` — absent/fourni/« à vie »

Distinction cruciale entre **absent** du corps JSON (→ défaut serveur) et **présent, valeur `null`**
(→ « à vie ») : impossible à distinguer avec un simple `Optional[int]=None` côté Pydantic (les deux
donnent `None`). Résolue via `body.__fields_set__` (Pydantic 1.8, présent dans cet environnement) —
peuplé par le nom des clés effectivement présentes dans le JSON reçu, y compris quand leur valeur est
`null` (vérifié : `{}` → `set()`, `{"x": null}` → `{"x"}`, comportement stable sur cette version).
`expires_in_days` absent → `PUSH_DEFAULT_EXPIRY_DAYS` ; présent + `null` → `None` (« à vie ») ; présent
+ entier `<1` → même repli que le défaut serveur (valeur absurde, jamais un crash) ; présent + entier
valide → utilisé tel quel. `_expires_at_expr(days)` traduit ce `days` déjà résolu en fragment SQL
(`NULL` ou `datetime('now','+{N} days')`, `N` toujours un `int()` déjà validé — jamais d'entrée brute
interpolée).

`BORGHELPERWWW_PUSH_DEFAULT_EXPIRY_DAYS` (déf. 30) : env var **seule** (pas de CLI arg ni de clé de
fichier de conf — même patron que `BKP_WATCHER_INTERVAL`/`BKP_STATUS_TIMEOUT`), clampée par
`_clamp_push_default_expiry(raw)` (extrait en fonction pure plutôt qu'un `try/except` inline, pour
rester testable indépendamment par `push_selftest()`) : valeur non numérique ou `<1` → repli sur 30.

### Routes (`_check_group_access` : catalogage inerte par construction)

| Méthode | Route | Rôle |
|---------|-------|------|
| POST | `/push/subscribe` | Créer/rafraîchir (upsert par `endpoint`, `scope_nicks` recalculé) |
| PATCH | `/push/subscribe` | Préférences + expiration seules (404 si `endpoint` inconnu) |
| DELETE | `/push/subscribe?endpoint=...` | Désabonnement — idempotent (`{"deleted": bool}`, jamais 404) |
| GET | `/push/subscriptions?endpoint=...` | Abonnement(s) connus pour cet `endpoint` |

Aucune de ces routes n'a de paramètre de requête `nick` (un abonnement porte **plusieurs** nicks,
figés dans `scope_nicks`, jamais un nick unique en paramètre) — `_check_group_access` (`nick_param is
None: return`, déjà vérifié permissif pour une route sans nick) les laisse donc **toujours** passer
sans jamais consulter `_ROUTE_LEVELS['/push/subscribe']`/`['/push/subscriptions']` : ces deux entrées
existent uniquement pour la cohérence du catalogue, exactement comme `/access` avant elles. La
véritable restriction (RBAC par nick) se fait **à l'intérieur** de la route, via `_current_scope_nicks`
ci-dessus, jamais via ce mécanisme.

`DELETE` : choix délibéré, documenté (README) — un `endpoint` déjà absent renvoie `{"deleted": false}`
avec un `200`, jamais un `404` bruyant (« déjà absent = objectif du désabonnement atteint »).

> Depuis `borgHelperWWW` 1.19.0, les préférences (`scope_nicks`/`notify_*`/`expires_at`) vivent dans
> un fichier JSON, plus dans `push.db` — voir [Préférences push en
> JSON](#préférences-push-en-json--uiservice-worker-borghelperwww-1190--ui-1100-spec-push-ui-prefs-json).
> Le mécanisme ci-dessus (périmètre recalculé au réabonnement, `PATCH` sans `scope_nicks`,
> `expires_in_days` absent/`null`) est inchangé ; seul le stockage a changé (`_expires_at_expr` SQL
> remplacé par `_expires_at_value` Python).

### Envoi push réel (Story 2b)

`_send_bkp_push(nick, event, result)` (`event`: `'start'|'end'`, `result`: `None` pour un début,
`'success'|'error'` pour une fin) — appelée par `_bkp_status_watcher_pass()` à chaque réclamation CAS
gagnée (début **et** fin, voir plus haut). Remplace la simple journalisation de la Story 1.

1. `_push_subscriptions_for(nick, notify_col)` (`notify_col`: `'notify_start'|'notify_end'`) :
   `SELECT * FROM push_subscriptions WHERE {notify_col}=1 AND (expires_at IS NULL OR expires_at >
   datetime('now'))`, puis filtre Python sur `nick in json.loads(scope_nicks)` — `scope_nicks` est du
   JSON, jamais matché de manière fiable en `LIKE` SQL brut sur la chaîne stockée.
2. Payload commun à tous les abonnements matchés (un seul `json.dumps`, pas un par envoi) :
   `{"nick":..., "event":"start"|"end", "result": None|"success"|"error", "timestamp":
   datetime.utcnow().isoformat()+"Z"}`.
3. Pour chaque abonnement : `pywebpush.webpush(subscription_info={"endpoint":..., "keys":
   {"p256dh":..., "auth":...}}, data=payload, vapid_private_key=PUSH_VAPID_PRIVATE_KEY,
   vapid_claims={"sub": PUSH_VAPID_SUB})`. `PUSH_VAPID_PRIVATE_KEY` : la même variable module-level
   chargée par `_init_vapid_keys()` (Story 2a), format brut base64url déjà compatible
   `py_vapid.Vapid.from_string()` en interne (`pywebpush` s'en charge). `PUSH_VAPID_SUB` :
   `BORGHELPERWWW_PUSH_VAPID_SUB` (déf. `mailto:admin@example.invalid`) — contact requis par le
   protocole Web Push (RFC 8292), jamais affiché à la personne abonnée ; aucune valeur "correcte"
   universelle ne peut être devinée pour un déploiement tiers, d'où l'env var dédiée plutôt qu'un crash
   au démarrage (même esprit que la génération aléatoire de `API_KEY` si absente).
4. Gestion d'erreur, par abonnement, **jamais** propagée hors de la boucle (une erreur sur un
   abonnement ne doit jamais empêcher l'envoi aux suivants) :
   - `except WebPushException as e` avec `e.status_code in (404,410)` (abonnement mort côté
     navigateur/service de push) → `_push_delete_endpoint(endpoint)` (même requête SQL exacte que
     `DELETE /push/subscribe`, extraite en fonction commune pour éviter la duplication).
   - `except WebPushException as e` avec un autre `status_code`, ou `except Exception` (réseau, timeout,
     etc.) → journalisé seul (`[watcher] push: ...`, `stderr`), abonnement **conservé**, **aucun
     retry** : la ligne `bkp_status` est déjà réclamée par CAS, elle ne sera plus jamais revisitée par
     aucun watcher, quel que soit le sort de cet envoi précis (limitation assumée — voir Design Notes
     du spec : concevoir un retry par abonnement déplacerait le CAS du niveau ligne-événement au niveau
     ligne-événement-×-abonnement, changement architectural hors périmètre de cette story).

### Vérification

`push_selftest()` (`borgHelperWWW --selftest`, équivalent de `CodecSelfTest` adapté : la logique
testée — `push.db`, `py_vapid`, `pywebpush` — est confinée à `borgHelperWWW`, AD-5, donc ne peut pas
vivre dans `codec_selftest()` de `borgHelper` sans violer le stdlib-only de ce dernier) : génération
VAPID (une fois, jamais régénérée), CRUD abonnement (création, mise à jour des préférences avec
`scope_nicks` intact, suppression), calcul `expires_at` (fournie/absente=défaut/« à vie »), clamp de
`BORGHELPERWWW_PUSH_DEFAULT_EXPIRY_DAYS` (négatif, non numérique, zéro, valide). Story 2b : `PUSH_DB`
module-level monkeypatché vers le fichier temporaire (restauré en `finally`) le temps de tester
`_send_bkp_push` avec `pywebpush.webpush` mocké (`unittest.mock.patch`, jamais de vrai envoi réseau
dans ce test) — envoi tenté uniquement pour les abonnements matchés (type actif, périmètre, non
expiré), payload JSON (`nick`/`event`/`result`/`timestamp`), `WebPushException(status_code=410)` →
désabonnement automatique, `status_code=500` ou exception réseau (`ConnectionError`) → abonnement
conservé, jamais de retry, filtrage `notify_start`/`notify_end` correct. Le tout opère sur un fichier
SQLite temporaire dédié, jamais le `PUSH_DB` réel — 26/26 `OK`.

⚠️ Isolation partielle par rapport à `codec_selftest()` : ce fichier s'initialise entièrement à
l'import (pas de dispatch de commande précoce comme `-c CodecSelfTest`), donc le `PUSH_DB` réel du
`-C`/`--cfgfile` fourni est déjà créé/ouvert (clés VAPID générées si absentes) avant que `--selftest`
ne soit lu dans le bloc `__main__` — sans conséquence pratique (idempotent, jamais destructif), mais à
garder en tête : ce n'est pas un self-test qui s'exécute avant toute I/O réelle.

Test manuel réel sur `demo.borghelperrc` (`borgHelperWWW -C demo.borghelperrc -K testkey --push-db
/tmp/.../push.db --port 8991`) : `POST /push/subscribe` sans `expires_in_days` → `expires_at` à +30
jours, `scope_nicks` = tous les nicks connus (`GROUPS_HEADER` désactivé dans `demo.borghelperrc`) ;
`GET /push/subscriptions?endpoint=...` retrouve la ligne ; `PATCH` avec `expires_in_days:null` bascule
`expires_at` à `null` (« à vie ») sans toucher `scope_nicks` ; `PATCH` sur un `endpoint` inconnu → 404 ;
réabonnement sur le même `endpoint` met à jour la ligne existante (même `id`, pas de doublon) ; `DELETE`
puis `DELETE` à nouveau sur le même `endpoint` → `{"deleted":true}` puis `{"deleted":false}`, jamais
d'erreur. `GET /version` expose bien `vapid_public_key`.

**Test manuel réel Story 2b (envoi effectif)** — aucun navigateur disponible dans cet environnement
d'implémentation, procédure documentée pour tout serveur avec accès réseau sortant : deux clés
`p256dh`/`auth` valides mais factices générées via `cryptography`/`py_vapid`
(`ec.generate_private_key(SECP256R1()).public_key().public_bytes(X962, UncompressedPoint)` pour
`p256dh`, 16 octets aléatoires pour `auth` — nécessaire pour que le chiffrement Web Push interne à
`pywebpush` réussisse et que la requête HTTP sortante soit réellement émise, plutôt qu'une erreur de
chiffrement avant tout envoi réseau). Deux abonnements créés (`POST /push/subscribe`,
`notify_start`/`notify_end` tous deux `true`) sur des `endpoint` de test contrôlés qui renvoient un
code HTTP fixe sans jamais afficher/interpréter le contenu (`https://httpbin.org/status/410` et
`.../status/500`) — capture directe du comportement réel de `pywebpush` face à une vraie réponse HTTP,
sans mocker `webpush` lui-même. `borgHelperWWW` démarré sur `demo.borghelperrc`
(`BORGHELPERWWW_BKP_WATCHER_INTERVAL=3` pour un balayage rapide), `POST /bkp?nick=demo-modules` réel :

```
[watcher] bkp_status (début) réclamé : nick=demo-modules run_id=...
[watcher] push: abonnement mort désabonné (status=410) nick=demo-modules event=start
[watcher] push: échec envoi (status=500) nick=demo-modules event=start : WebPushException: Push failed: 500 INTERNAL SERVER ERROR...
[watcher] bkp_status (fin) réclamé : nick=demo-modules run_id=... result=success
[watcher] push: échec envoi (status=500) nick=demo-modules event=end : WebPushException: Push failed: 500 INTERNAL SERVER ERROR...
```

`GET /push/subscriptions?endpoint=.../status/410` → `{"subscriptions":[]}` (désabonné automatiquement
après le premier envoi, début) ; `.../status/500` → toujours présent après début **et** fin (jamais
désabonné, jamais retenté au-delà de l'unique tentative par événement). Confirme, sur un vrai aller-
retour réseau `pywebpush`, l'ensemble du chemin : réclamation CAS début+fin, envoi réel, désabonnement
410, conservation+non-retry sur 500.

## Préférences push en JSON + UI/Service Worker (`borgHelperWWW` 1.19.0 / UI 1.10.0, `spec-push-ui-prefs-json`)

**Source de vérité des préférences** : `PUSH_PREFS_FILE` (`BORGHELPERWWW_PUSH_PREFS`/`--push-prefs`/
clé `push_prefs`, défaut `<dirname(PUSH_DB)>/<db_prefix>-push-prefs.json`). `push.db` ne porte plus
que les clés VAPID et les clés de chiffrement par navigateur (`endpoint`/`p256dh`/`auth`, `created_at`) ;
ses colonnes `scope_nicks`/`notify_start`/`notify_end`/`expires_at` restent dans le schéma (aucune
migration de schéma, `PUSH_DB_SCHEMA_VERSION` inchangé) mais ne sont plus jamais lues — `POST` y écrit
des valeurs de remplissage (`scope_nicks='[]'`).

Format : `{"version":1,"subscriptions":{<endpoint>:{"scope_nicks":[...],"notify_start":bool,
"notify_end":bool,"expires_at":"AAAA-MM-JJ HH:MM:SS"|null,"updated_at":"..."}}}`, `sort_keys`+`indent=2`
(diffs lisibles, édition à la main). Horodatages UTC au même format que `datetime('now')` SQLite —
comparaison d'expiration par simple comparaison de chaînes (`expires_at > _utc_now_str()`).

| Fonction | Rôle |
|---|---|
| `_push_prefs_locked()` | `fcntl.flock(LOCK_EX)` sur `<fichier>.lock` (plusieurs workers uvicorn) — jamais sur le fichier lui-même, remplacé par `os.replace` à chaque écriture |
| `_push_prefs_load()` | Lecture **sans verrou** (l'écriture étant atomique, un lecteur voit toujours l'ancien ou le nouveau fichier complet) ; absent → structure vide ; JSON invalide / structure inattendue → `PushPrefsError` |
| `_push_prefs_save(data)` | `mkstemp` dans le même répertoire (mode `0600`) + `fsync` + `os.replace` — jamais de fichier tronqué |
| `_push_prefs_update(fn)` | Verrou → load → `fn(subs)` → save **seulement si `fn` renvoie vrai** ; exception dans `fn` → rien d'écrit |
| `_prefs_entry(raw)` | Normalisation **fail-closed** à la lecture : `scope_nicks` non-liste/entrées non-str → ignorées, `notify_*` non-bool → `False`, `expires_at` illisible → `'1970-01-01 00:00:00'` (expiré, jamais « à vie » par accident) |
| `_migrate_push_prefs_from_db()` | Une fois, au démarrage : si le fichier JSON est absent, recopie les préférences des lignes `push.db` existantes (colonnes historiques). Fichier présent → jamais rejoué. Erreur → `[WARN]`, démarrage poursuivi |

**Fichier corrompu** : jamais écrasé (toute écriture passe par `_push_prefs_update`, qui échoue au
load). Routes `/push/*` → `500` explicite via `_prefs_or_500` ; `_send_bkp_push` → journalisé, rien
envoyé. Correction manuelle du fichier = reprise immédiate, sans redémarrage.

**Cohérence DB/JSON** : `POST` écrit la ligne DB (clés) puis l'entrée JSON ; `DELETE` et le
désabonnement 404/410 suppriment les deux (`_push_delete_endpoint`). Endpoint présent en DB mais absent
du JSON → aucune notification, `prefs_missing:true` dans `GET /push/subscriptions`, `PATCH` → `409`
(se réabonner). Entrée JSON sans ligne DB → ignorée à l'envoi (pas de clés de chiffrement).
`_push_subscriptions_for(nick, notify_col)` filtre désormais sur le JSON puis charge les clés par
`SELECT * ... WHERE endpoint IN (...)`.

**`POST /push/test?endpoint=...`** (`_ROUTE_LEVELS` 1) : un envoi `{"event":"test"}` à ce seul
abonnement — `503` push indisponible (`pywebpush`/`py_vapid`/clés absents), `404` inconnu, `410` mort
(désabonné DB+JSON), `502` autre échec du service push, sinon `{"sent":true}`. Contrôle d'accès :
connaissance de l'`endpoint` (URL secrète non devinable), comme les autres routes `/push/*`.

**Service Worker** : `borgHelperWWW_sw.js` (à côté de `_UI_FILE`, lu une fois au démarrage, `[WARN]` si
absent), servi sur `GET /sw.js` **sur `app`** (sans préfixe API, sans `X-API-Key` — un navigateur
n'envoie aucun en-tête personnalisé à l'enregistrement d'un Service Worker), `Cache-Control: no-cache`,
`Service-Worker-Allowed: /`. Contenu : `push` → `showNotification` (tag `bkp-<nick>`, une fin remplace
le début), `notificationclick` → `onNotificationClick` (SW 1.3.0) : adresse `targetUrl(data)` =
`/serveur/<nick encodé>` (ou `/` sans nick) ; onglet existant (focalisé de préférence, contrôlé ou non)
→ `postMessage({type:'navigate',url})` puis `focus()` (échec de focus avalé : l'adresse est déjà
transmise) ; aucun onglet → `openWindow(url)`. Côté UI (1.15.0), écouteur `message` de
`navigator.serviceWorker` (+ `startMessages()`, pour une page non contrôlée) : chemin local uniquement
(`/…`, jamais `//…`), `pushState` + `routeSeq++`, puis `applyRoute()` — donc droits vérifiés et
connexion d'abord comme un lien partagé. Pas de `WindowClient.navigate()` : il recharge la page et
échoue sur un onglet non contrôlé. Aucun cache hors-ligne.

**Réglages par host (1.21.0, format 2)** : entrée `{"scope_nicks":[...],"hosts":{nick:{"start","success",
"error"}},"expires_at","updated_at"}`. `_prefs_entry` ne garde `hosts` que pour les nicks de
`scope_nicks` (AD-4 : un host ajouté à la main hors périmètre est ignoré) ; host absent/valeur non
booléenne → `False`. Entrée format 1 (sans clé `hosts`) convertie à la lecture (start=`notify_start`,
success=error=`notify_end`) — aucune migration de fichier, réécrite au format 2 à la prochaine
modification. `_push_subscriptions_for(nick, kind)` (`kind` ∈ `_PUSH_KINDS`) teste
`hosts[nick][kind]` ; `_send_bkp_push` : `start` si début, `success` si `result=='success'`, sinon
`error` (erreur, timeout AD-7). `POST` : `defaults` (sinon `_PUSH_DEFAULT_HOST` = succès+échec, ou
champs hérités `notify_*`) appliqués aux hosts du périmètre absents de `hosts` ; hosts hors périmètre
ignorés. `PATCH` : hosts fournis remplacés, hors périmètre → 422 levé dans la fonction de mise à jour
(aucune écriture) ; `notify_*` hérités appliqués à tous les hosts. UI 1.12.0 : tableau host ×
{Début, Succès, Échec} + ligne « Tous » (indéterminée si colonne mixte) ; formulaire redessiné
seulement à l'ouverture/après enregistrement (`renderNotifForm`), jamais par un message de statut.
Vérifié : `push_selftest` 54/54 ; essai réel (Bkp réussi sur un host « échec seul » → rien ; Bkp en
échec forcé → push `result:error` reçu et déchiffré).

**Sauvegarde en retard (1.24.0)** : `_check_overdue(nick, db_path)`, appelé par
`_bkp_status_watcher_pass` pour chaque nick après les réclamations début/fin. Dernière archive via
`BorgHelperDB.last_archive_stat` (borgHelper 1.0.119 : `archive_stats`, plus récente `archive_date`,
jamais de création de base), âge via `_archive_age_hours` (heure locale naïve, comme `d2DateNSince` de
Report), seuil `_overdue_max_age(cfg)` (`report_max_age` de borgHelper : `MAX_AGE_BKP`, défaut 25, illisible → 25 ; depuis 1.37.0 un seuil ≤ 0, `-inf` ou `nan` ne notifie jamais). Silence si : envoi push
indisponible, aucune archive, âge ≤ seuil, Bkp en cours (`bkp_running` : ligne `bkp_status` non finie de
moins de `BKP_STATUS_TIMEOUT` ; 1.31.5 : `_bkp_state(nick)['bkp_running']`, état de Status — un Bkp tué sans rien de vivant
ne suspend plus l'alerte), aucun abonné aux échecs de ce host (`_push_subscriptions_for(nick,'error')`)
— l'alerte n'est alors pas consommée. Sinon `level = int(age // seuil)` et réservation
`_overdue_claim` : `INSERT … ON CONFLICT(nick) DO UPDATE … WHERE last_archive != excluded OR level <
excluded` — une seule instruction SQLite, `rowcount==1` = gagné (plusieurs workers : un seul envoi). Une
nouvelle archive change `last_archive` : le compteur repart à 1 au prochain retard. Envoi
`_send_bkp_push(nick,'overdue','error',{age_hours,max_age_hours,last_backup,reminder})`, type `error`
pour le filtrage par host. `push.db` : `PUSH_DB_SCHEMA_VERSION` 2 (table `overdue_alerts`, `CREATE TABLE
IF NOT EXISTS`, base 1 inchangée). Service Worker 1.2.0 : « ⏰ Sauvegarde en retard » / « ⏰ Toujours
aucune sauvegarde » (rappel). `push_selftest` 63/63 ; essai réel (démo, `MAX_AGE_BKP = 0.5`) : une
notification reçue et déchiffrée sur ~5 passages du watcher, aucun doublon.

**Journal des requêtes, identité, IP du navigateur (1.25.0)** : middleware HTTP
`_access_log_and_user_guard`, une ligne `[req] <ip> <user|-> "<méthode> <chemin>" <statut> <ms>ms[ (<issue>)]` par
requête (dans un `finally` : statut 500 journalisé si une exception remonte ; WWW 1.31.10 : issue ` (flux coupé)` / ` (client
parti)` des seuls téléchargements, écrite à la fin du transfert, et statut 499 ` (client parti avant la réponse)` — voir
plus bas). IP : `_client_ip(peer,
xff, nets)` — `X-Forwarded-For` n'est lu que si l'IP de connexion est dans `_TRUSTED_PROXY_NETS`
(`_parse_trusted_proxies`, IP/CIDR via `ipaddress`, `*` = toutes, entrée invalide → refus de démarrer),
parcouru de droite à gauche en sautant les proxies de confiance. Lu par borgHelperWWW lui-même :
effectif sous uvicorn externe (auparavant seul `forwarded_allow_ips` d'uvicorn, en exécution directe).
En exécution directe, uvicorn a déjà remplacé `request.client` par l'IP du navigateur (non fiable) → prise
telle quelle. `access_log=False` en exécution directe (pas de doublon). Chemin : `_loggable_path` masque
les valeurs des paramètres dont le nom contient pass/secret/token/key/pwd (`/login?repo_passphrase=`
apparaissait en clair dans le journal d'uvicorn). Identité : `USER_HEADER` (validé comme
`GROUPS_HEADER`), `_clean_user` (non imprimables retirés, 256 max) ; `REQUIRE_USER` → 403 avant routage
sauf `/healthz` ; `REQUIRE_USER` sans `USER_HEADER` → refus de démarrer. Préférences push : champ `user`
(`_prefs_entry`), écrit par `POST` (conservé si absent au réabonnement) et `PATCH`, exposé dans les
réponses `/push/*`. `push_selftest` 69/69 ; essai réel dans les deux modes de lancement (403 sans
identité, `/healthz` 200, IP `X-Forwarded-For` et utilisateur journalisés, passphrase masquée).

**Ligne `[req]` des téléchargements (WWW 1.31.10, story 71, D143/D146)** : `_borg_stream` pose `request.state.stream_log` quand il
rend un corps (un refus avant le corps, 404/502, garde la ligne ordinaire). La ligne n'est alors pas écrite dans le `finally`
du middleware mais par `_AbortableResponse(resp, log=…, gone=request.is_disconnected)`, une seule fois, à la fin de son envoi,
avec la durée totale. Issue, dans cet ordre de priorité :
1. avant la réponse — client déjà parti au relais de `http.response.start` (sonde `gone`) : statut 499,
   ` (client parti avant la réponse)` ;
2. flux coupé — `stream_aborted` posé par le corps : borg en échec (code ≥ 2 ou signal), chien de garde (borg arrêté, ou tube
   fermé avec des octets non lus : `st['cut']`, mesuré par FIONREAD à la fermeture, avec `[ERREUR] <what> : téléchargement plus
   lu depuis <n> s — flux coupé` si borg était sorti seul), erreur inattendue du corps (posé avant de relancer, avec un
   `[ERREUR]` qui en dit la cause) : ` (flux coupé)` ;
3. tâche annulée (`CancelledError`) pendant un arrêt du serveur (`_STOPPING`), transfert non fini : ` (flux coupé)` — un arrêt
   demandé sans annulation suit les règles ordinaires ;
4. envoi qui lève : ` (client parti)` ;
5. autre exception : ` (flux coupé)` ;
6. fin non atteinte — fin de transfert non envoyée, ou corps sans `stream_done` (posé quand borg est lu jusqu'à l'EOF ; sous
   Starlette 1.7 le middleware envoie la fin de transfert même après le départ du client, uvicorn l'ignore) : ` (client parti)` ;
7. complet : rien.

Le corps ne relit jamais le tube après l'EOF (`st['eof']`). La sonde `gone` est un receive annulé aussitôt : sans perte pour un
GET sans corps ; un `http.disconnect` consommé est redonné par uvicorn à chaque receive ; toute erreur de la sonde vaut « client
présent » (au chemin 499 de 0.18 : `RuntimeError` d'origine relancée). Ordre : un `[ERREUR]` écrit par le corps (borg en
échec, erreur d'envoi, données non lues) précède la ligne `[req]` ; celui du chien de garde d'inactivité (autre fil) et le
`[WARN]` d'abandon, non garanti. Ligne absente si le processus est tué avant la fin, ou si la tâche est annulée entre
`call_next` et la réponse. Client parti avant la réponse sous Starlette 0.18 : la `StreamingResponse` interne est annulée avant son en-tête et
`call_next` lève `RuntimeError("No response returned.")` lui-même (`_no_response_raised` : texte exact et dernier cadre
`call_next` de `starlette/middleware/base.py`) ; si en plus `request.is_disconnected()`, le middleware rend `_NoResponse`
(statut 499, n'envoie rien) et la même ligne ; sinon l'exception est relancée (500 et trace, inchangé), de même qu'une
exception de l'application au même texte. Sous 1.7 il n'y a pas d'erreur : l'en-tête est produit puis relayé à un uvicorn qui
a perdu la connexion, d'où la sonde (mesuré sur serveur réel, les deux piles).

**Fichiers statiques (1.22.0)** : `/static/chart.umd.min.js` — `vendor/chartjs/chart.umd.min.js` lu
une fois au démarrage (`_CHARTJS`, `[WARN]` si absent → 404), `Cache-Control: public, max-age=86400` ;
l'UI le charge avec `integrity` (même SRI que le CDN) et `onerror` → injection de la balise CDN.
`/favicon.ico` — `_FAVICON_CANDIDATES` (à côté de l'UI, puis de `borgHelperWWW`), relu à chaque requête
(pas de cache mémoire : dépôt/retrait sans redémarrage), `image/x-icon`, 404 sinon. Tous deux sur `app`
(sans préfixe API ni `X-API-Key` : balises `<script>`/requête d'icône implicite du navigateur).
`push_selftest` 56/56 (deux contrôles `TestClient` dédiés, favicon testé dans un dossier temporaire).

**Envoi (1.20.2)** : `webpush(..., timeout=PUSH_SEND_TIMEOUT, ttl=...)` — sans `timeout`, pywebpush
transmet `timeout=None` à `requests` (attente infinie si le service push est injoignable : bouton de
test sans réponse) ; sans `ttl`, il envoie `TTL: 0`, le service push acceptant (201) puis jetant le
message si le navigateur n'est pas connecté à cet instant. `PUSH_SEND_TIMEOUT=10` s, `PUSH_TTL_BKP=24 h`,
`PUSH_TTL_TEST=5 min`. `/push/test` : erreur réseau → 502 nommant l'hôte du service push. UI 1.11.1 :
« Tester l'affichage local » (`registration.showNotification` direct) pour séparer affichage et
acheminement.

**`GET /version`** ajoute `push_available` (`pywebpush` + clé VAPID + Service Worker chargés),
`push_default_expiry_days`, `push_max_expiry_days` — l'UI n'affiche le bouton 🔔 que si
`push_available`.

**UI** (`#view-notifications`) : enregistre `/sw.js`, lit `pushManager.getSubscription()` puis
`GET /push/subscriptions` ; s'abonner = `Notification.requestPermission()` → `pushManager.subscribe`
(`applicationServerKey` = `vapid_public_key`, ré-essai après désabonnement si la clé serveur a changé)
→ `POST /push/subscribe` ; enregistrer = `PATCH` (option « ne pas changer » l'expiration) ; test =
`POST /push/test` ; se désabonner = `DELETE` serveur puis `unsubscribe()` navigateur.

**Vérification** : `push_selftest` 46/46 OK (migration unique, mode `0600`, CRUD JSON, rollback sur
exception, normalisation fail-closed, fichier corrompu jamais écrasé, 410 → DB+JSON nettoyés, routes
via `TestClient` : POST/PATCH/GET/409/DELETE/500 fichier corrompu, `/sw.js`, `/version`, `/push/test`).
Test réel : uvicorn + faux service push local déchiffrant le payload (`http_ece`) — abonnement, `PATCH`,
`POST /push/test` reçu et déchiffré, `Bkp` réel avec `notify_start=false` → seule la fin reçue, édition
manuelle du JSON (`notify_start=true`) prise en compte à chaud (début + fin reçus), `DELETE` nettoie le
JSON. Affichage navigateur (UI, Service Worker) non vérifié dans cet environnement (aucun navigateur) —
comportement du SW vérifié sous Node avec `self`/`registration` simulés.

---

## Bkp tiré : garde de la clé du pull et mesures (story 120)

Support technique de [README — Bkp tiré : client à IP flottante, derrière NAT ou
bastion](README.md#bkp-tiré--client-à-ip-flottante-derrière-nat-ou-bastion). Aucun code de borgHelper n'est concerné (documentation seule,
aucune version) : ce qui suit décrit ce que borgHelper 1.0.218/1.0.219 envoie au client d'un Bkp tiré, le garde donné en exemple pour
la clé du pull (jamais livré comme fichier), et les mesures faites sur un banc de test.

### Ce que borgHelper envoie

La commande distante d'un Bkp tiré (`ssh … SER_LOGIN@SER_NAME <commande>`) a toujours la forme :

```
[IFS= read -r BORG_PASSPHRASE || exit 2; export BORG_PASSPHRASE; ]      SSH_ENV = commande seulement
[exec env BORG_X=<valeur citée> …  ]                                    voir les cas ci-dessous
<BORG_EXE> create --comment 'borgHelper run <32 hexa>' [--rsh '<BORG_RSH>']
    --log-json --json --debug -v --stats --list --filter CE --show-version
    ::<archive> <BORG_ROOTBKP> <EXCLUDE> [<EXCLUDE_NEXT>]
```

Chaque valeur est citée par `shlex.quote` (apostrophes ; une apostrophe incluse s'écrit `'"'"'`). `BORG_ROOTBKP`, `EXCLUDE` et
`EXCLUDE_NEXT` du rc passent tels quels : le shell du client les découpe. `BORG_PASSPHRASE` n'est jamais dans une ligne de commande.

| Forme | Début de la commande reçue | Variables |
|---|---|---|
| tunnel, `SSH_REPO_USER`, `sendenv` | `exec env BORG_REPO=ssh://u@127.0.0.1:8022/… BORG_RSH='ssh -o BatchMode=yes …' <exe> create … --rsh 'ssh …' …` | `BORG_REPO`, `BORG_RSH` dans la commande ; passphrase et `BORG_EXIT_CODES` par `SendEnv` |
| tunnel, `SSH_REPO_USER`, `commande` | `IFS= read …; export …; exec env BORG_EXIT_CODES=legacy BORG_REPO=… BORG_RSH='…' <exe> create … --rsh '…' …` | tout dans la commande, passphrase sur l'entrée de ssh |
| tunnel, `SSH_REPO` (alias), `sendenv` | `<exe> create --comment '…' …` | tout par `SendEnv` (`AcceptEnv BORG_REPO BORG_PASSPHRASE BORG_EXIT_CODES`) |
| tunnel, `SSH_REPO`, `commande` | `IFS= read …; export …; exec env BORG_EXIT_CODES=legacy BORG_REPO=ssh://alias/… <exe> create …` | tout dans la commande |
| `direct`, `BORG_RSH` du rc, `sendenv` / `commande` | `[IFS= read …; export …; ]exec env [BORG_EXIT_CODES=legacy ]BORG_REPO=… BORG_RSH='ssh -p 22' <exe> create --comment '…' --rsh 'ssh -p 22' …` | `BORG_RSH` du rc dans la commande ET en `--rsh` |
| `direct`, épinglé (`SSH_REPO_HOSTKEY`) | idem avec le `BORG_RSH` construit | |
| `direct`, sans `BORG_RSH` | `[…]exec env [BORG_EXIT_CODES=legacy ]BORG_REPO=… <exe> create --comment '…' …` | |
| `BORG_EXE = sudo -n borg` | les mêmes, `… sudo -n borg create …` | déconseillé (voir « Comportements constatés ») ; exécutées au banc avec `BORG_CMD='sudo -n borg'` et un faux `sudo` |

Le `BORG_RSH` construit (1.0.216) est : `ssh -o BatchMode=yes -o StrictHostKeyChecking=yes -o UserKnownHostsFile=/dev/null -o
GlobalKnownHostsFile=/dev/null -o HostKeyAlias=borghelper-<nick> -o 'KnownHostsCommand=/bin/sh -c '"'"'for l do echo "$l"; done'"'"'
sh '"'"'<alias> <type> <clé>'"'"'…' [-o IdentitiesOnly=yes -i <SSH_REPO_KEY>]`. Relevé au banc par un sshd à commande forcée qui
journalise `SSH_ORIGINAL_COMMAND` (`out/t1_releve.txt`, `t1_releve.json`) : 13 formes.

### Le garde

Liste blanche exacte (décision de l'utilisateur, revue 1) : le script n'accepte que les options, variables et formes de `--rsh` que
borgHelper envoie ; tout le reste est refusé (code 126). Quatre listes de tête sont éditables (`ENV_OK`, `OPT_FLAGS`, `OPT_ARGS`,
`RSH_OPTS`) : un `BORG_RSH` du rc avec d'autres `-o`, un `EXCLUDE` avec d'autres options de borg, une autre variable `BORG_*` du rc
exigent d'y ajouter leur nom — rien d'autre à toucher. Un **plancher en dur** (`FLOOR_ENV`, `FLOOR_OPT`) est refusé quelles que
soient les listes : les variables qui exécutent une commande, chargent une configuration ou lisent le secret ailleurs
(`BORG_PASSCOMMAND`, `BORG_NEW_PASSCOMMAND`, `BORG_PASSPHRASE_FD`, `BORG_NEW_PASSPHRASE`, `BORG_PASSPHRASE`, `BORG_LOGGING_CONF`,
`BORG_REMOTE_PATH` dans le préfixe) et les options `--paths-from-command`, `--content-from-command`, `--paths-from-stdin`,
`--remote-path` — avec toute leur abréviation, car borg 1.2.6 accepte `--paths-from-comm` ou `--remote-pa` : un mot d'option qui
est un début d'une option du plancher est refusé même si l'administrateur l'a ajouté à `OPT_FLAGS` ou `OPT_ARGS`. `BORG_CMD` est le
`BORG_EXE` du rc, en UN mot et chemin absolu (le code compare mot à mot et admet plusieurs mots — `sudo -n borg` a été exécuté au banc,
avec un faux `sudo` — mais plusieurs mots cassent les lectures locales de S : voir « Comportements constatés »).

```sh
#!/bin/sh
# borg-pull-guard — commande forcée de la clé du pull (authorized_keys du compte du pull sur le client C).
# LISTE BLANCHE EXACTE : n'exécute que le « borg create » que borgHelper 1.0.218/1.0.219 envoie, avec les seules options,
# variables et formes de --rsh listées ici ; tout le reste est refusé (code 126). Défense en profondeur, pas un bac à sable :
# le serveur choisit toujours les chemins sauvegardés et le dépôt.

# --- LISTES ÉDITABLES (un BORG_RSH ou un EXCLUDE inhabituel du rc : ajouter ici ses variables/options, rien d'autre) ---
BORG_CMD='/usr/local/bin/borg'    # = BORG_EXE du rc : UN mot, chemin absolu, le même partout (plusieurs mots : voir la doc)
ENV_OK=' BORG_REPO BORG_RSH BORG_EXIT_CODES BORG_RELOCATED_REPO_ACCESS_IS_OK BORG_SHOW_SYSINFO '   # préfixe « exec env »
OPT_FLAGS=' --log-json --json --debug -v --stats --list --show-version --exclude-caches --exclude-nodump --keep-exclude-tags '
OPT_ARGS=' --exclude --exclude-if-present '      # options suivies d'une valeur (EXCLUDE du rc)
RSH_OPTS=' BatchMode=yes StrictHostKeyChecking=yes UserKnownHostsFile=/dev/null GlobalKnownHostsFile=/dev/null IdentitiesOnly=yes '
# PLANCHER EN DUR : refusé quelles que soient les listes ci-dessus (variables et options qui exécutent une commande, chargent une
# configuration ou lisent le secret ailleurs)
FLOOR_ENV=' BORG_PASSCOMMAND BORG_NEW_PASSCOMMAND BORG_PASSPHRASE_FD BORG_NEW_PASSPHRASE BORG_PASSPHRASE BORG_LOGGING_CONF BORG_REMOTE_PATH '
FLOOR_OPT=' --paths-from-command --content-from-command --paths-from-stdin --remote-path '
# ------------------------------------------------------------------------------------------------------------------

_lc_set=${LC_ALL+x}; _lc=${LC_ALL-}; LC_ALL=C      # locale C pour le garde et ses outils seulement (restaurée avant l'exec)
sed()  { LC_ALL=C command sed "$@"; }
grep() { LC_ALL=C command grep "$@"; }
tr()   { LC_ALL=C command tr "$@"; }
( set +B ) 2>/dev/null && set +B                    # pas de développement des accolades (bash)
deny() {
    # la sonde de borgHelperWWW (commande « true », toutes les 30 s) est refusée en silence
    [ "$c" = true ] && exit 126
    echo "borg-pull-guard: refusé ($1)" >&2
    command -v logger >/dev/null 2>&1 && logger -t borg-pull-guard -p auth.warning "refusé ($1)" 2>/dev/null
    exit 126
}
# --rsh / BORG_RSH : « ssh » suivi de mots EXACTS : -o <option de RSH_OPTS>, -o HostKeyAlias=borghelper-<nom>, -o <KnownHostsCommand
# de borgHelper>, -i <chemin>, -p <port> ; rien d'autre (ni -E, -F, -J, ni un autre -o)
inlist() { case $1 in ""|*" "*) return 1;; esac; case $2 in *" $1 "*) return 0;; esac; return 1; }
rsh_ok() {
    case $1 in "ssh "*) ;; *) return 1;; esac
    q="'"; qdq="'\"'\"'"
    khc="${q}KnownHostsCommand=/bin/sh -c ${qdq}for l do echo \"\\\$l\"; done${qdq} sh( ${qdq}[a-z0-9._-]+ [a-z0-9@._-]+ [A-Za-z0-9+/=]+${qdq})+${q}"
    case $1 in *KHC*) return 1;; esac
    r=$(printf '%s' "$1" | sed -E "s#${khc}#KHC#g; s#'(~[A-Za-z0-9_./@+:,=-]*)'#\\1#g") || return 1
    if printf '%s' "$r" | grep -q '[^]A-Za-z0-9 _./@%+:,=~-]'; then return 1; fi
    set -- $r
    shift                                   # « ssh »
    while [ $# -gt 0 ]; do
        case $1 in
        -o) [ $# -ge 2 ] || return 1
            case $2 in
            KHC) ;;
            HostKeyAlias=borghelper-?*) case ${2#HostKeyAlias=borghelper-} in *[!a-z0-9._-]*) return 1;; esac;;
            *) inlist "$2" "$RSH_OPTS" || return 1;;
            esac
            shift 2;;
        -i) [ $# -ge 2 ] || return 1
            case $2 in -*) return 1;; esac
            shift 2;;
        -p) [ $# -ge 2 ] || return 1
            case $2 in *[!0-9]*) return 1;; esac
            shift 2;;
        *) return 1;;
        esac
    done
    return 0
}
c=${SSH_ORIGINAL_COMMAND-}
[ -n "$c" ] || deny "commande vide"
# 1. SSH_ENV = commande : passphrase lue sur l'entrée, comme borgHelper l'écrit
pre='IFS= read -r BORG_PASSPHRASE || exit 2; export BORG_PASSPHRASE; '
pw=0
case $c in "$pre"*) c=${c#"$pre"}; pw=1;; esac
# 2. valeurs BORG_* dans la commande (SSH_REPO_USER, BKP_PULL = direct, SSH_ENV = commande)
envmode=0
case $c in "exec env "*) c=${c#"exec env "}; envmode=1;; esac
# 3. analyse lexicale : une fois ôtés les segments '…' et "…" (sans $, accent grave ni \ ; l'écriture de shlex.quote en fait partie),
#    il ne reste que des mots sûrs
t=$(printf '%s' "$c" | tr '\n' '\001' | sed -E "s/'[^']*'|\"[^\"\$\`\\\\]*\"//g")
if printf '%s' "$t" | grep -q '[^]A-Za-z0-9 _.,:@%+=/*?~{}[-]'; then deny "caractère hors des mots admis"; fi
# 4. découpage en mots, sans développement (noglob)
set -f
( eval "set -- $c" ) 2>/dev/null || deny "syntaxe"
eval "set -- $c"
# 5. variables, commande, « create », options — chaque mot doit être sur la liste
state=env; got=; want=$BORG_CMD; prev=; npos=0
for w do
    case $state in
    env)
        case $w in BORG_*=*) if [ $envmode = 1 ]; then
            n=${w%%=*}; case $n in *[!A-Z0-9_]*) deny "variable";; esac
            case $FLOOR_ENV in *" $n "*) deny "variable $n";; esac
            case $ENV_OK in *" $n "*) ;; *) deny "variable $n";; esac
            if [ "$n" = BORG_RSH ]; then rsh_ok "${w#*=}" || deny "BORG_RSH"; fi
            continue
        fi;; esac
        state=cmd;;
    esac
    case $state in
    cmd)
        case $w in *" "*) deny "commande";; esac
        got=${got:+$got }$w
        if [ "$got" = "$want" ]; then state=create
        else case "$want " in "$got "*) ;; *) deny "commande ($w)";; esac; fi
        continue;;
    create)
        [ "$w" = create ] || deny "sous-commande borg ($w)"
        state=opts; continue;;
    opts)
        case $prev in
        --rsh)     rsh_ok "$w" || deny "--rsh"; prev=; continue;;
        --comment) case $w in "borgHelper run "*) v=${w#borgHelper run } ;; *) deny "--comment";; esac
                   case $v in *[!0-9a-f]*) deny "--comment";; esac
                   [ ${#v} -eq 32 ] || deny "--comment"; prev=; continue;;
        --filter)  [ "$w" = CE ] || deny "--filter"; prev=; continue;;
        -*)        case $w in -*|*::*) deny "valeur de $prev";; esac; prev=; continue;;   # valeur d'une autre option de OPT_ARGS
        esac
        case $w in
        --comment|--rsh|--filter) prev=$w;;
        --exclude=*|--exclude-if-present=*) inlist "${w%%=*}" "$OPT_ARGS" || deny "option ${w%%=*}";;
        -*) for f in $FLOOR_OPT; do case $f in "${w%%=*}"*) deny "option ${w%%=*}";; esac; done   # plancher, abréviations comprises
            if inlist "$w" "$OPT_ARGS"; then prev=$w; elif inlist "$w" "$OPT_FLAGS"; then :; else deny "option $w"; fi;;
        *)  npos=$((npos+1))
            if [ $npos = 1 ]; then
                case $w in ::?*) ;; *) deny "nom d'archive";; esac
                case $w in *[!A-Za-z0-9._{}:%+@-]*) deny "nom d'archive";; esac
            else case $w in *::*) deny "chemin";; esac; fi;;
        esac;;
    esac
done
[ "$state" = opts ] && [ -z "$prev" ] && [ "$npos" -ge 2 ] || deny "pas un borg create complet"
# 6. environnement reçu par SendEnv : BORG_RSH éventuel vérifié ; il ne reste que BORG_REPO, BORG_PASSPHRASE, BORG_EXIT_CODES, BORG_RSH
if [ -n "${BORG_RSH+x}" ]; then rsh_ok "$BORG_RSH" || deny "BORG_RSH reçu"; fi
for v in $(env | sed -n 's/^\(BORG_[A-Za-z0-9_]*\)=.*/\1/p'); do
    case " BORG_REPO BORG_PASSPHRASE BORG_EXIT_CODES BORG_RSH " in *" $v "*) ;; *) unset "$v";; esac
done
if [ $pw = 1 ]; then IFS= read -r BORG_PASSPHRASE || exit 2; export BORG_PASSPHRASE; fi
if [ -n "$_lc_set" ]; then LC_ALL=$_lc; export LC_ALL; else unset LC_ALL; fi   # la locale d'origine, pas celle du garde
exec env "$@"
```

Étapes : (1) préfixe de la passphrase (SSH_ENV = commande), relue sur l'entrée APRÈS validation ; (2) préfixe `exec env` ; (3) analyse
lexicale : ôtés les segments `'…'` et `"…"` (sans `$`, accent grave ni `\` ; l'écriture de `shlex.quote` en fait partie), il ne reste
que des mots d'un jeu de caractères sûr, sinon refus ; (4) découpage en mots par `eval` sans développement (`set -f`, `set +B` contre
les accolades de bash), possible parce que (3) a écarté tout ce qui s'exécute ; (5) un automate qui compare chaque mot aux listes :
variables (nom en `[A-Z0-9_]`, hors plancher, dans `ENV_OK`), commande (`BORG_CMD`), `create`, puis chaque option, chaque valeur
(`--comment` : `borgHelper run <32 hexa>` ; `--filter` : `CE` ; `--rsh` : `rsh_ok`), le nom d'archive (`::…`, seulement au premier
positionnel) et au moins un chemin ; un mot qui contient une espace n'est jamais une entrée de liste ; (6) un `BORG_RSH` reçu par
`SendEnv` est vérifié comme `--rsh`, puis les `BORG_*` reçus sont réduits à `BORG_REPO`, `BORG_PASSPHRASE`, `BORG_EXIT_CODES`, `BORG_RSH`
(tout autre `BORG_*` reçu est retiré ; le reste de l'environnement est celui de sshd). La locale `C` du garde n'est donnée qu'à ses outils (`sed`, `grep`, `tr`) : celle d'origine de
l'environnement est restaurée avant l'`exec`. `~` dans un `-i` (clé `SSH_REPO_KEY = ~/…`, que `shlex.quote` met entre apostrophes)
est admis. La commande `true` (sonde de borgHelperWWW, `GET /bkp/probe`) est refusée en silence : mesuré, la sonde rend `joignable`
(code 126, ≠ 255) sans une ligne du garde dans le journal ; le sshd de C journalise quand même chaque session.

### Ce que le garde accepte et refuse (mesuré)

Toutes les sorties citées sont dans `work/s120/out/` (fichier `.txt` : sortie et, en dernière ligne, le code de sortie du script ;
`work/s120/out/scripts/` : les scripts qui les ont produites). Ce dossier est sous `_bmad-output` : **preuves hors dépôt**.

- **Accepte** : les 13 formes ci-dessus, chacune exécutée de bout en bout (vrai borg, archive créée, code 0 ; `t2_forms.txt`), avec
  `BORG_CMD` = le `BORG_EXE` du rc ; un `--rsh` de la seule forme construite par borgHelper (`-o` fixes de `RSH_OPTS`,
  `HostKeyAlias=borghelper-<nom>`, `KnownHostsCommand` de borgHelper, `-i <chemin>` y compris `~`, `-p <port>`) ; les options et valeurs
  de `OPT_FLAGS` / `OPT_ARGS` ; des segments entre apostrophes ou guillemets doubles sûrs, de tout contenu.
- **Refuse** : 88 cas (78 refus, 10 acceptés), `t2_refus.txt` par un vrai ssh vers un sshd dont c'est la commande forcée (aucun des
  fichiers pièges créés) et `g_shells.txt` sans sshd, mêmes décisions sous `dash`, `bash`, `bash --posix` et `busybox sh` : commande
  vide ; toute autre sous-commande de borg ou option globale ; un autre exécutable, ou le nom nu de borg au lieu de son chemin
  absolu ; les opérateurs et développements du shell hors segments sûrs ; toute option de `borg create` hors liste, y compris par
  abréviation (borg 1.2.6 accepte `--remote-pa` : code 1, il atteint la lecture des chemins, alors que `--rem` est ambigu, code 2 ;
  `t8_misc.txt`) ; une option de `ssh` hors liste dans `--rsh` ou `BORG_RSH` (fichiers de configuration, de clés d'hôte ou de
  journal autres, commandes, saut, `StrictHostKeyChecking` différent, alias de clé d'hôte étranger, jeton interne `KHC` écrit tel
  quel) ; toute variable hors `ENV_OK` ; un mot à espace ; `::` ailleurs qu'au nom d'archive.
- **Plancher et listes éditables** (`g_shells.txt`) : chaque option ou variable hors liste est refusée, puis acceptée une fois ajoutée
  à sa liste (`RSH_OPTS`, `OPT_FLAGS`, `OPT_ARGS`, `ENV_OK`, avec `BORG_KEY_FILE` comme variable d'essai) — sauf le plancher : 18 ajouts
  refusés malgré la liste, soit les sept variables du plancher, ses quatre options (la forme `--remote-path` aussi en `OPT_ARGS`) et
  six abréviations (`--paths-from-comm`, `--content-from-c`, `--paths-from-s`, `--remote-pa` dans les deux listes).
- **Environnement reçu** (`g_shells.txt`) : avec onze `BORG_*` reçus (dont `BORG_LOGGING_CONF`, `BORG_BASE_DIR`, `BORG_SECURITY_DIR`,
  `BORG_PASSCOMMAND`, `BORG_REMOTE_PATH`, `BORG_KEY_FILE`), borg ne voit que `BORG_EXIT_CODES`, `BORG_PASSPHRASE`, `BORG_REPO` ; sa
  `LC_ALL` est celle d'origine (absente ou `fr_FR.UTF-8`) ; `/srv/{a,b}` reste UN mot sous les quatre shells. Les huit combinaisons : OK.
- **Fuzz** : 12 000 commandes obtenues par mutation des 13 commandes réelles (graines 1 à 3, `g_fuzz_1.txt` à `g_fuzz_3.txt`) ; 807
  acceptées, 0 hors liste blanche selon un modèle indépendant écrit en Python sur l'argv et l'environnement reçus par un borg factice.
- **Limites du garde** :
  - il borne la COMMANDE, pas ce qu'elle sauvegarde ni où elle l'écrit : S choisit les chemins, le dépôt (`BORG_REPO` : tout dépôt
    ssh, ou un chemin local de C), `BORG_EXIT_CODES` et le nom d'archive ; un sshd de C qui tourne en root reste exposé à tout
    défaut du garde ;
  - **chemins explicites** : le garde ne développe pas les motifs (`/etc/ss*_config` arrive littéralement à borg, qui n'en trouve pas
    et avertit : la racine manque, sans refus) — `BORG_ROOTBKP` liste des chemins explicites ; les `*` d'un `EXCLUDE` sont des motifs
    de borg, pas de shell ;
  - **`BORG_RSH` du rc** : seuls des `-o Clé=valeur` d'un mot, `-i`, `-p` s'ajoutent (`-J`, `-l`, `-4`, `-C` ou un `-o 'Clé valeur'`
    ne s'ajoutent à aucune liste) ; la grammaire admet aussi un sous-ensemble des `-o` fixes (sans épinglage), des répétitions et un
    alias de `KnownHostsCommand` différent de `HostKeyAlias` : même effet que la forme `direct` sans `BORG_RSH` ;
  - **`BORG_KEY_FILE`** : absente d'`ENV_OK` ; en `SSH_ENV = sendenv` elle est de toute façon retirée (seules quatre variables
    survivent) ; elle exige `SSH_ENV = commande` ET son ajout à `ENV_OK`. **`BORG_REMOTE_PATH`** est au plancher (comme
    `--remote-path`) : le garde la refuse toujours, une seule forme de borg du client : `BORG_CMD` ;
  - **`BORG_CMD`** : UN mot recommandé ; plusieurs mots admis par le code, refusés par les lectures locales de S ;
  - la dépendance à la forme exacte des commandes de borgHelper : après une mise à jour de borgHelper sur S, refaire le premier test du
    README ; symptôme d'un refus : Bkp en échec, `borg-pull-guard: refusé (…)` dans la sortie, code 126.

### Comportements mesurés (banc de test)

Banc : trois sshd d'utilisateur sur `127.0.0.1` (S : dépôt et déclencheur, 22120 ; rendez-vous de l'option B, 22122 ; bastion, 22123)
et un pour C (22121), `-f` dédié, clés d'hôte du banc, PID vérifié à l'arrêt ; un seul compte (`root` et les comptes `bhtrigger`,
`bhtunnel`, `bhjump`, `bhpull` y sont des clés et des blocs `Match User <compte du banc>` distincts) ; ports 22/2201/8022 du
README = 22120-22123/2201/8022 ; `~/.ssh` de ce compte jamais lu ni écrit (config ssh par `-F`), `known_hosts` du banc ; borg 1.2.6
par un wrapper `BORG_EXE` unique (BORG_BASE_DIR du banc, pauses pilotées par fichiers drapeau) ; `sudo` remplacé par un script qui vide
l'environnement. Sentry neutralisé. Avant/après : `~/.ssh` (listing et empreintes), 36/37 entrées borg, `sshd_config` : identiques.
Sorties et scripts : voir « Ce que le garde accepte et refuse » (preuves hors dépôt).

| Situation | Résultat (fichier de sortie) |
|---|---|
| A nominal | Bkp complet, JSON renvoyé à C, code 0, port 2201 libéré, aucun verrou de dépôt, `bkp_status` `success` (`t3_a`) |
| A : commande envoyée par le client | ignorée (commande forcée) ; un Bkp part quand même (`t3_a`, A1b) |
| A : `RemoteForward` d'un autre port que `permitlisten` | `Error: remote port forwarding failed for listen port 2202`, 255, aucun Bkp ; avec `ExitOnForwardFailure no` : Bkp lancé, `[ABSENT]` code 1 (`t3_a`) |
| `RemoteForward` sans adresse explicite | sshd écoute `127.0.0.1` ET `[::1]` (`t4_c3`) ; avec un autre processus qui tient déjà 2201 sur `127.0.0.1`, le déclencheur ne s'arrête pas : le Bkp part, le pull atteint l'occupant, refus de clé d'hôte, échec code 2 (`t3_a`, A3c) ; avec `127.0.0.1:2201` : 255, aucun Bkp (`t3_a`, A3) |
| port 2201 pris par un sshd à clé étrangère, sans `ExitOnForwardFailure` | le pull l'atteint : `REMOTE HOST IDENTIFICATION HAS CHANGED`, Bkp en échec (code 2), aucune archive (`t3_a`) |
| A : `ssh -N` avec la clé du déclencheur (`-R 127.0.0.1:2201`, `localhost:`, `0.0.0.0:`, `[::]:`, `permitlisten="2201"`) | port monté (4/4), aucun Bkp lancé : archives inchangées (`t3_a`, A2c) ; la commande forcée ne tourne que pour une session avec commande (déduit) : sans `ssh -N`, un Bkp part (A1b) |
| A : 2e déclenchement pendant qu'un Bkp tient le port 2201 | pas mesuré tel quel ; le cas mesuré est un port 2201 déjà pris (autre processus ou autre tunnel) : 255 `remote port forwarding failed for listen port 2201`, aucun Bkp, le premier tunnel reste monté (`t3_a`, A3 ; `t3_b`, B3) — le 2e déclenchement échoue donc de la même façon (déduit) |
| A/B : client absent | `[ABSENT] … Connection refused`, code 1, `bkp_status` `absent` (`t3_a`, `t3_b`) |
| B nominal, 3 Bkp à la suite sur le même tunnel | codes 0, 0, 0 (`t3_b`) |
| B : 2e tunnel sur 2201 / autre port | 255 `remote port forwarding failed` ; le premier reste monté (`t3_b`) |
| B par un bastion | Bkp complet réussi ; tunnel absent `[ABSENT]` (« Connection closed by UNKNOWN port 65535 ») ; clé de saut : autre port refusé, commande refusée (`t3_bastion`) |
| clé du tunnel, `Match` (`AllowTcpForwarding remote`, `ForceCommand nologin`) | `-R 2201` monté, `-L` `administratively prohibited`, commande `This account is currently not available.`, autre port refusé (`t3_keys`, V1) |
| même clé sans `Match` | `-L` vers C accepté, commande exécutée (V2) |
| même clé avec `permitopen="none"` | clé refusée par OpenSSH 8.9 (V3) |
| sans `port-forwarding` / sans `permitlisten` | `-R` refusé / tout port accepté (V4, V5) |
| `ForceCommand nologin` | propre à la clé du tunnel ou du saut : sur le déclencheur il empêcherait le Bkp |
| clé du pull sans `AllowTcpForwarding remote` dans le `Match` de C | la clé ouvre un `-L` vers l'intérieur de C (la bannière du sshd de C est reçue) ; avec la directive : `administratively prohibited`, et un Bkp complet réussit quand même, donc le pull (`-R` du client) n'est pas gêné (`t7_pullkey`) |
| clé du pull : `from=` | autre source (`127.0.0.2`) refusée ; journal « not from a permitted host » (`t4_c`) |
| clé du pull : `permitlisten="8023"` / sans `port-forwarding` / sans `permitlisten` | Bkp en échec `remote port forwarding failed for listen port 8022` / idem / réussi (`t4_c`, `t4_c3`) |
| `ExitOnForwardFailure` absent de la config du pull | même échec, message « Connection refused » côté borg (`t4_c2`) |
| `known_hosts_clients` vide / clé étrangère / une seule des deux clés de C | TOFU (ligne écrite) / `Host key verification failed`, échec / réussi (`t4_c`) |
| sshd de C sans `AcceptEnv` : `SSH_ENV = sendenv` / `commande` | `NoPassphraseFailure`, échec / réussi (`t4_c`) |
| `AcceptEnv` restreint dans un `Match Address … User …` | seules `BORG_PASSPHRASE`, `BORG_REPO`, `BORG_EXIT_CODES` arrivent (`t1_releve`) ; `SetEnv PATH` dans le même bloc honoré (13 formes, `t2_forms`) |
| client tué (SIGKILL) pendant le transfert | tout s'arrête en ≤ 2 s (échantillonnage toutes les 2 s), Bkp en échec, ni borg resté, ni verrou, aucune archive (`t3_cut_A_pendant`, `t3_cut_B_pendant`) ; coupé avant le premier octet de borg (pause artificielle de 25 s du wrapper du banc, processus du banc seuls comptés) : borgHelper et le pull disparaissent aussitôt, Bkp en échec (`bkp_status = error`) ; le wrapper de C finit sa pause, lance `borg create`, qui s'arrête en moins de 2 s : aucune archive, aucun verrou (`t3_cut_A_avant`) |
| ssh du client gelé (veille sans fermeture TCP) pendant le transfert | tout s'arrête à ≈ 150 s (`ClientAlive*` de S et de C), Bkp en échec (`t3_freeze_A`, `t3_freeze_B` : le « borgHelper (S) vivant à +300 s » de ce dernier est un processus défunt, `<defunct>`, non récolté par le script de mesure ; ce même run compte une archive de plus après la coupure, nature non vérifiée — probablement un checkpoint de borg) ; sans `ClientAlive*` sur C, borgHelper et le pull finissent aussi à +151 s mais le `borg create` de C reste vivant (encore là à +450 s) (`t3_freeze_A_nocac`) |
| tunnel gelé puis Bkp lancé par S | `[ABSENT]` après ≈ 30 s (`t3_stale_bkp`) ; reprise du port par un nouveau tunnel : ≈ 154 s, boucle de reprise toutes les 10 s (`t3_stale`) |
| option A, client coupé pendant l'Index de fin | sans redirection : Bkp enregistré en échec (`bkp_status = error`) alors que l'archive existe (3/3 ; la notification d'échec en découle : déduit) ; `2>>log` : succès (3/3), `BrokenPipeError` dans le journal à l'impression finale du JSON ; `>>log 2>&1` : succès (3/3), aucune trace ; témoin sans coupure : succès (`t3_index_*`) |
| `--append-only` | `borg delete` d'un client réussit et l'archive disparaît de la liste ; `prune --keep-last 1` rend 0 mais n'a rien supprimé dans ce scénario (`t5_append`) |
| dépôt créé par `Init` | répertoire en `drwx------`, `config` en `-rw-------` (`t8_misc`) |
| `BORG_RSH` en `[DEFAULT]` ou `SSH_REPO` | `Status` n'affiche plus la ligne « Bkp tiré, borg du client » (`t8_misc`, une fois un Bkp fait) |
| modes 2 et 3 | `BORG_EXE` d'UN mot (chemin absolu) : Bkp complet avec Index sur S, lectures locales réussies, garde de même `BORG_CMD` (`t4_modes`) |
| `BORG_EXE = sudo -n borg` (garde à `BORG_CMD` de trois mots, faux `sudo`) | Bkp réussi (formes `*_sudo` de `t2_forms`) mais `[WARN] indexation post-backup échouée`, `Index` : `FileNotFoundError` (`t4_modes`) |
| clé du pull sans `port-forwarding` ni `permitlisten`, Bkp `direct` | réussi (`t6_first`) |
| premier test du README (`ssh -T -o BatchMode=yes -o StrictHostKeyChecking=yes -i … <compte>@portable1-pull`) | `borg-pull-guard: refusé (commande vide)`, code 126 ; `known_hosts_clients` vide : `Host key verification failed` ; tunnel absent : connexion refusée (`t6b_firsttest`) |
| sonde `_pull_probe` de borgHelper | `joignable`, code 126, aucune ligne du garde (le sshd de C journalise la session) (`t6_first`) |

Non vérifié (pas de root au banc) : `sudo` réel et sudoers, `setcap` (et l'héritage des capacités par `ssh`, déduit du noyau), `PermitRootLogin
forced-commands-only`, `StrictModes` avec de vrais comptes, propriétaire du dépôt avec un compte `borg` distinct, exécution des unités systemd
(syntaxe : `systemd-analyze verify`), `visudo`/`logrotate`, sshd sur le port 22, OpenSSH autre que 8.9p1, borg autre que 1.2.6.

### Comptes du pull sur le client (modes 1, 2 et 3)

Trois façons de donner à `borg create` le droit de tout lire sur C ; ce qui change par rapport aux étapes 1 à 7 du README :

1. **`root`** (défaut, ci-dessus). Le plus simple, le plus puissant : un défaut du garde donne root sur C.
2. **Compte dédié `bhpull` + sudo.**
   - Sur C : `useradd -m -s /bin/sh bhpull` ; `install -d -m 700 -o bhpull -g bhpull /home/bhpull/.ssh` ; la clé du pull va dans
     `/home/bhpull/.ssh/authorized_keys` (même ligne, même garde) ; la clé du dépôt est CRÉÉE pour `bhpull` :
     `sudo -u bhpull ssh-keygen -t ed25519 -N '' -C portable1-repo -f /home/bhpull/.ssh/id_borg_repo` ; dans le sshd de C,
     `Match Address 127.0.0.1,::1 User bhpull` (au lieu de `User root`) ; `PermitRootLogin` inutile.
   - Rc de S : `SER_LOGIN = bhpull`, `SSH_REPO_KEY = /home/bhpull/.ssh/id_borg_repo`, `BORG_EXE = /usr/local/bin/borg-pull` ;
     `BORG_CMD='/usr/local/bin/borg-pull'` dans le garde.
   - **`BORG_EXE` : UN mot, chemin absolu, présent sur S ET sur C** (le cron n'a pas `/usr/local/bin` dans son `PATH`) : plusieurs
     mots (`sudo -n borg`) cassent les lectures locales de S (voir « Comportements constatés de borgHelper »). Deux scripts de même chemin :

     ```sh
     #!/bin/sh
     # sur C : /usr/local/bin/borg-pull  (0755)
     exec sudo -n /usr/local/bin/borg "$@"
     ```

     ```sh
     #!/bin/sh
     # sur S : /usr/local/bin/borg-pull  (0755)
     exec /usr/local/bin/borg "$@"
     ```

   - Sudoers de C (non vérifié : un faux `sudo` à `env_reset` + `env_keep` l'a remplacé au banc) :

     ```
     Defaults:bhpull env_keep += "BORG_REPO BORG_PASSPHRASE BORG_EXIT_CODES BORG_RELOCATED_REPO_ACCESS_IS_OK"
     bhpull ALL=(root) NOPASSWD: /usr/local/bin/borg create *
     ```

     `sudo` retire `BORG_RSH` : `--rsh` (argument de `borg create`) garde l'épinglage de la clé d'hôte (déduit de 1.0.216, mesuré avec
     un environnement vidé). Sudoers ne borne pas les arguments de borg : `bhpull` vaut root, le garde reste la seule barrière.
3. **Compte dédié `bhpull` + capacités.** Comme le mode 2, sans sudo :
   - un exécutable ELF dédié `/usr/local/bin/borg-dac` avec `setcap cap_dac_read_search+ep` (non vérifié) : le borg de paquet (un
     script Python) ne convient pas, Linux ignore les capacités d'un script ; un binaire autonome peut convenir, sous réserve de son
     extraction à l'exécution (non vérifié) ;
   - `BORG_EXE = /usr/local/bin/borg-dac` (sur S, un lien vers `borg`) et `BORG_CMD` identique ;
   - `ssh`, lancé par borg, n'hérite pas de la capacité (déduit) : la clé `id_borg_repo` doit être lisible par `bhpull` (comme ci-dessus).

Mesuré pour les modes 2 et 3 : un Bkp complet avec Index de fin sur S avec un `BORG_EXE` d'UN mot et le garde de même `BORG_CMD` ;
sudo et setcap eux-mêmes ne le sont pas.

### Comportements constatés de borgHelper (non corrigés)

- `BORG_EXE` de plusieurs mots : valable dans la commande distante seulement ; les lectures locales (Index, Prune…) lancent la valeur
  comme UN seul argument (`FileNotFoundError: 'sudo -n borg'`).
- Option A : un message écrit sur une session fermée pendant l'Index de fin fait enregistrer le Bkp en échec alors que l'archive existe ;
  avec la sortie redirigée, l'impression finale du JSON lève `BrokenPipeError` (`borgHelper` `backup()`, `print(json.dumps(out…))`),
  non rattrapée.
