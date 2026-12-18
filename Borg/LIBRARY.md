# borgHelper — Usage comme librairie Python

borgHelper est utilisable comme module Python en plus de son interface CLI.  
L'architecture 3 couches permet d'intégrer les opérations borg dans ses propres scripts.

→ Usage CLI : [README.md](README.md)  
→ Fonctionnement interne : [TECHNICAL.md](TECHNICAL.md)

---

## Installation

`borgHelper.py` est un symlink vers `borgHelper` — placer les deux dans le même répertoire, puis ajouter ce répertoire au `PYTHONPATH` :

```bash
# Si borgHelper est dans /usr/local/bin
ln -sf /usr/local/bin/borgHelper /usr/local/bin/borgHelper.py
export PYTHONPATH=/usr/local/bin:$PYTHONPATH

# Ou en local
ln -sf borgHelper borgHelper.py
export PYTHONPATH=$(pwd):$PYTHONPATH
```

Import :

```python
from borgHelper import BorgHelper, BorgHelperDB, BorgRunner, SchemaVersionError
```

### Exception `SchemaVersionError`

Levée par `ensure_diff_db()` / `ensure_cache_db()` si la `schema_version` stockée en DB est supérieure à la constante attendue par le script (DB créée par une version plus récente). À intercepter si l'opération doit continuer sans indexation :

```python
try:
    db.ensure_diff_db(db_path)
except SchemaVersionError as e:
    print(f"[WARN] DB incompatible, indexation ignorée : {e}")
```

`ensure_diff_db(db_path, create=True, nick=None)` / `ensure_cache_db(db_path, create=True, nick=None)` — 1.0.168 :
avec `nick`, une base **neuve** (fichier sans schéma) est créée chiffrée (`siv1`, schéma et en-tête dans une même
transaction) si la config du nick a `DB_ENCRYPT` actif, une passphrase et pas de `DB_NAME` (jamais un fantôme
`.rebuild`) ; sans `nick` ou base existante : inchangé. Depuis 1.0.102, `create=False`
réserve la création (fichier, schéma, `enc_header`) aux créateurs légitimes (`Index`, `Bkp`, `indexsnap`, `DbEncrypt`) :
un appelant de lecture qui passe `create=False` sur une base absente ou sans schéma n'écrit rien sur disque et doit
lui-même gérer l'absence de table (`sqlite3.OperationalError: no such table`) comme un index vide.
1.0.166 : avec `create=False`, l'entretien d'une base existante (paliers de migration, vue, tampons de version) attend au
plus 2 s le verrou d'écriture ; s'il est tenu par un autre processus, la fonction rend la main sans erreur, sans migrer ni
tamponner (base lue telle quelle par l'appelant) et ne réessaie pas pendant 60 s pour ce `BorgHelperDB` ; seule une base
d'un schéma plus récent lève encore `SchemaVersionError`. `create=True` : inchangé (60 s). 1.0.177 : la sonde d'existence
du schéma (`_db_has_schema`) attend elle aussi 2 s au plus avec `create=False` (avant : 60 s sous un verrou exclusif).
1.0.200 : avec `create=False` (et `ensure_history_db(path, create=False)`), une base supprimée **après** son ouverture (erreur
SQLite au premier accès, fichier disparu) rend la main sans message ni création (None ; `ensure_history_db` : False) — avant :
« DB corrompue », `SystemExit(1)` ; base présente : inchangé. `prune()` ne crée plus `diff.db` ni `cache.db` absentes (base
existante : inchangé) et n'enregistre le gain qu'après un `borg prune` et un `borg compact` réussis.
1.0.201 : avec `create=False`, la migration d'une `diff.db` d'avant 1.0.139 vers `history.db` attend elle aussi 2 s au plus le
verrou de `history.db` ; tenu (ou `diff.db` tenue pendant ses paliers ou sa migration) : même retour sans erreur, rien
migré, `[WARN] <base>: mesures d'avant 1.0.139 pas encore migrées (<history.db|diff.db> occupée) — …` sur stderr (`<base>` :
nom de la base, le nick ou `DB_NAME` ; texte `_MIGR_PENDING_TXT`) — avant : 60 s puis « DB occupée », `SystemExit(1)`.
`ensure_history_db(path, create=True, reader=False)` : `reader=True` (usage interne de cette migration) attend 2 s et lève
`sqlite3.OperationalError` sur une base occupée au lieu de `SystemExit(1)`.

### Exceptions du chiffrement de base

`DbKeyError` (passphrase absente ou fausse pour une base chiffrée), `DbModeError` (mode de la base changé depuis
l'ouverture, ou base `migrating` ouverte avec un rôle non-admin depuis 1.0.104), `DbTamperError` (en-tête incohérent,
ex. `enc_header` avec `path_enc='plain'`), `DbCodecError` (chemin ou blob stocké non canonique, tag/MAC invalide).
Elles **n'héritent pas de `sqlite3.Error`** : un `except sqlite3.Error` ne les avale jamais. Une base `plain` ne lève
aucune de ces erreurs (mode toujours valide, AD-2/AD-5). Depuis 1.0.104 (`DbEncrypt`/`DbDecrypt`/`DbRekey`, voir
plus bas), une base réelle peut effectivement être `siv1` — jusque-là `DB_ENCRYPT` était sans effet à l'exécution.
La clé de chiffrement est dérivée de `BORG_PASSPHRASE` : `DbRekey` ré-enveloppe la DEK avec une nouvelle KEK (même
passphrase, nouveau sel/nonce) — ce n'est pas un mécanisme de changement de `BORG_PASSPHRASE` (voir TECHNICAL.md).

`DbModeError` (depuis 1.0.102) : levée par `_write_mode_check(conn)`, appelée en tout premier par les sites qui
écrivent un chemin (`store_diff_entries`, `store_archive_snapshot`, `_indexsnap_incremental`, le bloc d'écriture
inline de `index()`) si le mode relu dans la transaction (`db_meta.enc_header`) diffère du mode constaté à l'ouverture
de la connexion (`conn.mode`). Pas un verrou d'exclusion mutuelle, une garde de cohérence contre un écrivain ouvert
avant une migration. `index()` l'intercepte spécifiquement par paire (paire reportée via `index_pending`, jamais «
borg diff échoué ») ; ailleurs elle se propage à l'appelant.

`cache_prune_dryrun`/`cacheJsonBoexWithLM` (depuis 1.0.103) : signature inchangée. Sur une base `cache.db` chiffrée,
`details` est transparemment chiffré à l'écriture et déchiffré à la lecture (`conn.codec.blob`) ; une ligne illisible
(`DbCodecError`) est absorbée en interne et traitée comme un cache miss, jamais propagée à l'appelant.

```python
from borgHelper import _open_db, DbKeyError
conn = _open_db(db_path, nick='mon-serveur', role='read')   # BhConnection ; .codec est None si la base est plain (ou mode 'empty', voir plus bas)
try:
    ...   # requêtes
finally:
    conn.close()   # la connexion appartient à l'appelant (voir « Fermeture des connexions »)
```

`_open_db(db_path, nick=None, role='read', passphrase=None, empty_ok=False, create_file=None, **kw)` est le seul point d'ouverture SQLite
(1.0.169 : avec `empty_ok=True` en lecture, une base siv1 en WAL sans aucun chemin que la passphrase n'ouvre pas est rendue
vide — `conn.mode == 'empty'`, `codec None` (ce n'est PAS une base en clair), lecture seule, instantané figé — au lieu de
`DbKeyError` ; une `DbKeyError` dont `wrong_key` est vrai signale une enveloppe qui refuse la passphrase (même type, même nom affiché) ; les `kw`,
ex. `timeout=60`, sont transmis à `sqlite3` ; sans `timeout`, le défaut de `sqlite3` : 5 s d'attente d'un verrou — un écrivain de `diff.db` qui peut tourner pendant une bascule (compactage, reconstruction : 116-127 Mo/s sur le SSD NVMe du poste de test, mesuré en 1.0.205 ; délais courts voulus nommés dans la docstring d'`_open_db`) passe `timeout=60`). Depuis 1.0.171, `role='read'` ne crée jamais de fichier : base inexistante
(dossier présent) -> connexion vide en mémoire (`no such table` comme un fichier vide) ; dossier absent ou non traversable,
fichier sans droits : `sqlite3.OperationalError` comme avant ; 1.0.172 : `create_file=False` ouvre en `write`/`admin` sans
créer (`mode=rw`, fichier absent -> `sqlite3.OperationalError`) ; sinon `write`/`admin` créent le fichier en 0600 (1.0.210 : `O_CREAT|O_EXCL`, un fichier existant n'est jamais ouvert hors de SQLite ; création et connexions d'`_open_db` sous un verrou par chemin). Même règle pour le code appelant : jamais `open()`/`os.open` puis fermeture du fichier d'une base que le processus tient par une connexion (lire son en-tête, la « toucher ») — `close()` retire tous les verrous POSIX du processus sur ce fichier, ceux de ses connexions SQLite compris ; un autre processus peut alors supprimer `-wal`/`-shm` sous elles (écritures perdues, base abîmée : mesuré, TECHNICAL.md, « Verrous POSIX et réouverture d'une base tenue »). `db_encrypt_enabled(nick)` / `db_kdf_level(nick)` lisent `DB_ENCRYPT` /
`DB_KDF`.

Lectures de chemins (depuis 1.0.101) : les méthodes de `BorgHelper` (`treehist`, `treefind`, `search`, `filehist`, `duidx`,
`idxtop`, `difftop`, `list_files`, `diffbkp`, `idxpurge`) renvoient/impriment toujours des chemins **logiques**, que la base soit
`plain` ou chiffrée. Un préfixe de chemin est sensible à la casse et littéral (voir README, `TreeHist`). Pour lire une base
directement, ouvrir avec `_open_db(..., nick=...)` et passer par `_path_range`/`_psel_under`, `_path_stored` et `_path_decode`
plutôt que par un `LIKE` sur `path` (qui ne fonctionnerait pas sur une base chiffrée) ; les requêtes SQL manuelles ci-dessous
ne valent que pour une base `plain`.

---

## Les trois classes

### `BorgHelper` — couche haut niveau

Point d'entrée principal. Orchestre `BorgHelperDB` et `BorgRunner`.

```python
bh = BorgHelper(cfgfile=None, cache_dir=None, passphrase=None)
# cfgfile   : chemin vers le borghelperrc (défaut : ~/.borghelperrc)
# cache_dir : répertoire des DB SQLite (défaut : valeur CACHE_DIR du borghelperrc ou ~/.cache/borghelper)
# passphrase: complète/supplante BORG_PASSPHRASE du borghelperrc pour toute la durée de vie de bh
#             (utile pour ne pas persister de passphrase en clair dans un borghelperrc partagé)
#             passée telle quelle, « % » compris (1.0.194) ; str attendu (sinon TypeError)
```

Attributs :
- `bh.db`   — instance `BorgHelperDB`
- `bh.borg` — instance `BorgRunner`

### `BorgHelperDB` — couche SQLite

Toutes les opérations sur `cache.db` et `diff.db`. Pas d'appel borg.

```python
db = BorgHelperDB(cache_dir, db_prefix, cfg_reader=None, nicks_reader=None)
# nicks_reader (1.0.168) : callable() -> liste des nicks du rc ; sert à ne jamais chiffrer d'office une base partagée
```

### `BorgRunner` — couche borg

Lecture du borghelperrc, exécution des commandes borg via subprocess.

```python
runner = BorgRunner(cfgfile=None, passphrase=None)
```

`runner.dfRepo(nick)` : place libre (octets) du système de fichiers d'un dépôt local, `None` si distant ou illisible
(1.0.167 : sans shell, plus de `ValueError` sur un dépôt absent) ; `runner.repoLocalAbsent(nick)` : vrai si le dépôt
est local et introuvable.

Lecteurs à plusieurs nicks (`search`, `filehist`, `treehist`, `treefind`, `duidx` avec `nick='a,b'` ; 1.0.167) : un nick
dont la base est inutilisable (`DbKeyError`, `DbModeError`, `DbTamperError`, `DbCodecError`, `SchemaVersionError`,
`SystemExit` d'une base illisible) ne lève plus : `{nick: {'error': message}}` avec `as_json=True` (search, filehist,
treehist, treefind), ligne `[ERREUR]` sur stderr sinon ; `duidx` rend les totaux des autres nicks (aucune entrée
d'erreur). Nick seul ou tous en échec : la première exception est levée comme avant ; `SystemExit(130)` (Ctrl-C)
toujours relevée. 1.0.178 : le code 1 de la CLI après une erreur rencontrée (SQLite, nick isolé, chemin illisible) est posé
par le dispatch (`_READER_FAILED`), jamais par ces méthodes — un appelant Python lit le JSON (`error`) ou stderr. Exception :
`list_backups`/`list_files` sur une base verrouillée ou dont une page de données est illisible -> `[ERREUR] SQLite error …` et
`SystemExit(1)` (avant : `sqlite3.Error` levée) ; en-tête altéré : `DbTamperError` levée (inchangé). `cache_info` à plusieurs
nicks : un nick arrêté n'arrête plus les autres (comme `search`).

---

## Exemples — `BorgHelper`

### Backup et indexation

```python
from borgHelper import BorgHelper

bh = BorgHelper('/etc/borghelperrc')

# Backup + indexation automatique
bh.backup('mon-serveur')

# Backup sans indexation
bh.backup('mon-serveur', no_index=True)
# 1.0.228 : un Bkp lancé ainsi (processus de l'appelant, argv qui n'est pas un `borgHelper -c Bkp`) n'est jamais PROUVÉ vivant par /proc/<pid>/cmdline : sa ligne
# périmée reste jugée au délai (BKP_STATUS_TIMEOUT : « probablement interrompu » ; échec et Sentry côté borgHelperWWW) — voir list_pending_bkp_status plus bas.
# backup() se termine par sys.exit(code) — SystemExit à attraper. 1.0.163 : SystemExit(2) avant tout borg si
# BORG_ROOTBKP est illisible ou si aucun de ses chemins n'existe (bkp_status 'error', alerte bkp_error) ; 1.0.213 : de même,
# Bkp tiré (SSH_REMFO), si SSH_ENV n'est ni sendenv ni commande, ou en commande avec une passphrase à saut de ligne.
# 1.0.217 : Bkp tiré dont le client est injoignable (ssh sorti en 255 sur une erreur réseau, avant borg) -> SystemExit(1),
# bkp_status 'absent', « [ABSENT] … » sur stderr, ni Sentry ni Index ; fonctions de module _pull_absent(résultat boex) et
# _ssh_absent_line(lignes) -> dernière ligne de ssh ou None, _pull_probe(section_rc) -> {state: joignable|absent|inconnu, message, code}
# (sonde ssh rapide, celle de GET /bkp/probe de borgHelperWWW)
# backup() ne prend qu'UN nick : la boucle multi-nicks (`-n ALL`, 1.0.167 : un nick après l'autre, pire code, Ctrl-C
# = sys.exit(130) relancé) est dans la CLI — un appelant Python boucle lui-même en attrapant SystemExit par nick.
# 1.0.226 : un Bkp réussi dont l'Index de fin (et la reprise index-pending) a réussi rattrape aussi, SOUS le tour d'Index qu'il tient et AVANT de fermer sa
# ligne bkp_status, les paires sans comptes par inode gardés (méthode interne BorgHelper._bkp_hl_catchup(nick, db_path), jamais appelée seule par un
# appelant) : budget _HL_STORE_BUDGET (15 s, vérifié après chaque archive — une au moins, sauf arrêt demandé avant la première ; les accès SQLite peuvent attendre),
# base seule (aucun borg), arrêt avant chaque archive sur opération prioritaire d'un autre processus (Bkp/Restore/Prune/DelBkp) ou Report DÉJÀ en cours,
# sans repair (un Index -n <nick> simple répare toujours les liens d'une base chiffrée par DbEncrypt 1.0.209). backup() peut donc rendre la main
# jusqu'à ce budget (+ la paire en cours) plus tard ; aucune clé rc, SystemExit(code) et JSON de stdout inchangés ; reste-t-il un arriéré : une ligne sur stderr
# « <nick>: comptes par inode gardés pour N paire(s), M au prochain Bkp ou Index » ; une panne de la passe : [WARN], jamais un échec. Pas de passe avec no_index=True.

# Indexation manuelle (après backup sans -I)
bh.index('mon-serveur')

# Forcer la réindexation complète
bh.index('mon-serveur', force=True)

# Snapshot seul (sans recalculer les diffs)
bh.indexsnap('mon-serveur')
```

### Rapport

```python
# Rapport ASCII (affiche dans stdout)
bh.report('mon-serveur')

# Rapport multi-nicks
bh.report('serveur1,serveur2,serveur3')

# Rapport offline (sans appel borg, depuis diff.db)
bh.report_offline('mon-serveur')

# Rapport offline, N dernières archives
bh.report_offline('mon-serveur', maxp=5)

# Rapport HTML
bh.report('mon-serveur', htrep=True)
```

Dépôt occupé (1.0.228) : si `borg info` de `report()` échoue sur le verrou du dépôt (tenu par un Bkp d'un autre `CACHE_DIR` ou compte, un
Prune, un Index extérieur…), le nick est rendu depuis la base (`prep_report_from_db`) au lieu d'une ligne `ERREUR` et du code 2 : colonne
`reste` suffixée « ⏳ dépôt occupé (Bkp ou autre opération) — rapport tiré de la base (index du JJ/MM HH:MM) » (date du dernier Index de la base,
`bh.db.last_index_date(nick)` : datetime ou None — la plus récente de `index-last.json` (Index CLI « ok ») et de `indexed_at` de `diff.db`), `-j`/`as_json=True` : `"depot_occupe": true` et, date connue, `"depot_occupe_index"` (ISO local)
dans la ligne du nick. Les appelants de bas niveau (`bh.borg._boex_last_modified`, `bh.cacheJsonBoexWithLM`) lèvent dans ce cas
`RepoBusyError` (importable de `borgHelper`), sous-classe de `RuntimeError` au message inchangé — un `except RuntimeError` existant la
rattrape comme avant.

### Recherche et historique

```python
# Chercher un fichier par pattern
bh.search('mon-serveur', '*.conf')
bh.search('mon-serveur', '/etc/nginx*')

# Historique d'un chemin exact
bh.filehist('mon-serveur', '/etc/nginx/nginx.conf')

# Résumé du-like
bh.duidx('mon-serveur')                    # global
bh.duidx('mon-serveur', pattern='home/*')  # par répertoire sous home/
bh.duidx('mon-serveur', pattern='*.log', as_json=True)
```

### Prune

```python
# Prune + compact + nettoyage index
bh.prune('mon-serveur')

# Multi-nicks
for nick in bh.borg.cfgreadnicks().split(','):
    bh.prune(nick)
```

### Restauration

```python
# Restaurer vers un répertoire
bh.restore('mon-serveur', bid=None, ftor='etc/nginx/nginx.conf', where='/tmp/restore')

# Archive précise
bh.restore('mon-serveur', bid='mon-serveur-root-2026-06-05T02:00:04',
           ftor='etc/nginx/nginx.conf', where='/tmp/restore')

# Glob → tar
bh.restore('mon-serveur', bid=None, ftor='etc/nginx/*.conf', where='/tmp/nginx.tar')

# Glob → tgz plat
bh.restore('mon-serveur', bid=None, ftor='home/user/*.log',
           where='/tmp/logs.tgz', flat=True)

# 1.0.214 : mode sûr par défaut (borg export-tar écrit par borgHelper, zones protégées sautées) ;
# mode fidèle (borg extract brut, AUCUNE protection) : fidele=True, sparse=True pour --sparse
bh.restore('mon-serveur', bid=None, ftor='home/user', where='/tmp/r', fidele=True, sparse=True)
# lien de l'archive avec des éléments dessous -> vrai dossier (mode sûr) ; propriétaires par nom (root)
bh.restore('mon-serveur', bid=None, ftor='home', where='/tmp/r', links_as_dirs=True, by_name=True)
# 1.0.221 : fichiers existants différents gardés (dits, code 1) au lieu d'être remplacés (dits, code 0) — mode sûr, vers un dossier
bh.restore('mon-serveur', bid=None, ftor='etc', where='/tmp/r', no_overwrite=True)
```

`restore()` termine toujours par `sys.exit` (codes de la CLI : 0 — existants remplacés compris —, 1 éléments sautés, existants gardés (`no_overwrite`), doublons de nom non écrits ou collisions non vérifiables d'un `flat=True`, ou destination dans une zone — aucun borg —,
2 options refusées — `sparse` sans `fidele`, `links_as_dirs` ou `no_overwrite` avec `fidele` ou vers un tar/stdout, `by_name` vers un tar/stdout sans
`fidele`, `bid` vide ou blanc — 1.0.212 le passait à borg (`::`, échec de borg), jamais une sélection automatique : `bid=None` la
demande — ou flux interrompu, 3 destination inutilisable, tar dans une zone, `.tar`/`.tgz` existant illisible ou qui n'est pas un
fichier ordinaire). Destination dans une zone : `SystemExit(1)` avant toute sélection d'archive. `restore()` ne pose **aucun
gestionnaire de signal** (1.0.214, revue 3) : SIGTERM garde l'effet choisi par l'application ; la conversion de SIGTERM en arrêt
propre (temporaires retirés, borg arrêté, code 143) est faite par la CLI seulement. Les avis (`mode sûr : …` et la commande `--fidele`, ou `mode fidèle : …`) et
les `[WARN]` vont sur stderr. Constantes : `_RESTORE_SAFE_NOTE`, `_RESTORE_FIDELE_NOTE`, `_RESTORE_FIDELE_CMD` ;
`_restore_cli_line(cfgfile, nick, bid, ftor, where, flat=False, fidele=False, extra=(), exe=None)` rend la commande CLI
équivalente citée pour le shell (borgHelperWWW : réponse `cli` de `POST /restore`).

### Gestion des archives

```python
# Lister les archives disponibles
bh.list_backups('mon-serveur')

# Différence entre deux archives
bh.diffbkp('mon-serveur')                                   # 2 dernières
bh.diffbkp('mon-serveur', bidun='archive-1', bideux='archive-2')

# Supprimer une archive
bh.delbkp('mon-serveur', 'mon-serveur-root-2026-01-01T02:00:00')

# Monter / démonter
bh.mount('mon-serveur')
bh.umount('mon-serveur')
```

### Cache

```python
# Infos cache
bh.cache_info('mon-serveur')
bh.cache_info()  # tous les nicks

# Nettoyage cache
bh.cache_clean('mon-serveur')
```

### Chiffrement des bases (depuis 1.0.104)

```python
bh.db_encrypt('mon-serveur', dryrun=True)             # rapport seul, rien changé
bh.db_encrypt('mon-serveur', confirm=True)             # exécution réelle -> code 0 si OK, non nul sinon
bh.db_decrypt('mon-serveur', confirm=True)             # sens inverse
bh.db_rekey('mon-serveur', confirm=True)                # ré-enveloppe la DEK (refuse sur base plain)
bh.db_status('mon-serveur')                             # imprime le mode de cache.db/diff.db/history.db (stderr) ; « absent », « illisible (…) » (1.0.171)
```

`db_encrypt`/`db_decrypt`/`db_rekey` retournent un entier (0 = succès, non nul = refus/erreur — voir README pour le
détail des refus) plutôt que de lever une exception pour les cas attendus (verrou, `DB_ENCRYPT=false`, espace disque,
base déjà dans le mode cible). Les erreurs de chiffrement (`DbKeyError`, `DbModeError`, `DbTamperError`,
`DbCodecError`) levées pendant la migration elle-même sont capturées et converties en message + code 2 ; une
interruption externe (kill, crash du process) laisse la base en `path_enc='migrating'`, reprise automatiquement par
un nouvel appel de la **même** méthode sur le même nick.

### Restes de dépôts disparus et de nicks retirés (depuis 1.0.160)

```python
scan = bh.cleanup_scan()                    # lecture seule : {'borg': [...], 'bh': [...]}, chemins compris
bh.cleanup_summary(scan)                    # nombres et tailles seulement (borg_entries, keys, bh_files, history…)
bh.cleanup_notice()                         # ligne de Status/Report, ou None — jamais d'exception
bh.borg_cleanup()                           # aperçu imprimé (stderr), code 0
bh.borg_cleanup(confirm=True)               # demande confirmation sur stdin, puis supprime le régénérable
bh.borg_cleanup(confirm=True, keys=True, history=True, ask=lambda prompt, want: True)   # réponse fournie par l'appelant
```

`cleanup_scan(home=None)` : dossier personnel pwd par défaut, ou `BORGHELPERC_CLEANUP_HOME`. Chaque entrée `borg` porte
`recreated` (1.0.161 : ancien dépôt recréé au même chemin — hors notice, `cleanup_summary()['recreated']`),
`current_id` (identifiant du dépôt présent, sinon `None`) et `plain` (dépôt non chiffré : entrée de sécurité gardée
comme une clé). `borg_cleanup` rend 0, 1
(suppression en échec) ou 2 (non confirmé). La notice n'est imprimée que par le CLI (`Status`, `Report` texte) ;
`status()` n'imprime rien de plus. Critères et limites : README, `BorgCleanup`.

---

## Exemples — accès direct aux couches

### Lire la configuration

```python
bh = BorgHelper()

# Lire la conf d'un nick
cfg = bh.borg.cfgread('mon-serveur')
print(cfg['BORG_REPO'])
print(cfg['GLOB_ARCH'])
# cfgread rend une section AUTONOME : toujours une copie (la section + [DEFAULT], jamais les autres sections ; cfg.parser n'en
# porte pas d'autres), modifiable sans effet sur un autre appel (le rc est analysé une fois par processus et par état du fichier ;
# la passphrase de BorgHelper(passphrase=…) y est injectée). Rc modifié : relu au prochain appel (au plus 5 s sur un rc en NFS).
# Seule exception, hypothétique : une version de Python sans l'attribut interne `_sections` de configparser désactive le mémo ;
# cfgread rend alors la section de l'analyse neuve de l'appel (cfg.parser porte tout le rc), comme avant la story 104b.

# Lister tous les nicks
nicks = bh.borg.cfgreadnicks()
for nick in nicks.split(','):
    print(nick)
```

### Exécuter borg directement

```python
# Appel borg brut (retourne dict {stdout, stderr, exitcode})
# 1.0.195 : borg lancé avec BORG_EXIT_CODES=legacy (posé après forceEnv ; preBorg : borg distant,
# variable reçue seulement par SendEnv BORG_* si le sshd distant l'accepte ; 1.0.213 : avec SSH_ENV = commande dans le rc,
# BORG_* dans la commande distante et passphrase sur l'entrée de ssh — SSH_ENV inconnue avec preBorg : ValueError ;
# paramètre sshEnv='sendenv'|'commande' : décision imposée, SSH_ENV du rc non lue ; sans preBorg : sans effet)
# — exitcode en codes hérités (0, 1, 2…) même avec borg 1.4 ; un wrapper BORG_EXE qui force `modern` n'est pas couvert
# 1.0.215 : debug=1 -> trace sur stderr sans secret (BORG_PASSPHRASE, BORG_NEW_PASSPHRASE, BORG_PASSCOMMAND,
# BORGHELPERC_RUNTIME_PASSPHRASE : '***', valeurs remplacées partout) ; ce que borg reçoit et le résultat rendu : inchangés
rb = bh.borg.boex('mon-serveur', ['list', '--json'])
archives = rb['stdout'][0]['archives']
for a in archives:
    print(a['name'], a['start'])

# last_modified du dépôt (1.0.176 : borg en code 1 = avertissement, valeur rendue et « [WARN] » sur stderr ;
# code >= 2 ou borg tué : RuntimeError — même règle pour getlastbkp)
lm = bh.borg._boex_last_modified('mon-serveur')
print('Dernière modification :', lm)

# Dernières N archives (moins de N dans le dépôt : message sur stderr + SystemExit(3) ; strict=False rend [] à la place ;
# 1.0.193 : as_json=True -> {"error": "<nick>: <n> archive(s) dans le dépôt, <N> nécessaire(s)"} sur stdout seul, puis
# SystemExit(3) — défaut False, comportement d'avant)
last2 = bh.borg.getlastbkp('mon-serveur', nbl=2)
print('Avant-dernière :', last2[0])
print('Dernière :', last2[1])
```

### Interroger le diff.db directement

```python
import sqlite3

bh = BorgHelper()

# Chemin du diff.db d'un nick
db_path = bh.db.get_diff_db('mon-serveur')

# Statistiques par archive : added/removed/modified = fichiers ordinaires seuls (1.0.162, comme nfiles de borg) ;
# added_sz/removed_sz/modified_sz par familles (répertoires et liens compris) — un compte peut être 0 avec une taille > 0 ;
# 1.0.211 : liens physiques comptés par inode ; approx=True : comptes incertains (Report affiche « ~XX%nb »)
stats = bh.db._diff_stats_for_nick('mon-serveur')
for archive, s in sorted(stats.items()):
    print(f"{archive}: +{s['added']} -{s['removed']} ~{s['modified']}{' (approx.)' if s['approx'] else ''}")

# Vérifier si une paire est indexée
indexed = bh.db.is_diff_pair_indexed('mon-serveur', 'archive-old', 'archive-new')
print('Indexé :', indexed)

# Requête SQL directe — connexion fermée aussi en cas d'erreur (voir ci-dessous)
import contextlib
with contextlib.closing(sqlite3.connect(db_path)) as conn:
    rows = conn.execute(
        "SELECT path, COUNT(*) as nb FROM diff_index WHERE nick=? AND change_type='added' "
        "GROUP BY path ORDER BY nb DESC LIMIT 10",
        ('mon-serveur',)
    ).fetchall()
for path, nb in rows:
    print(nb, path)
```

**Fermeture des connexions (1.0.203)** : toute connexion obtenue par `_open_db()` (ou `sqlite3.connect`) appartient à
l'appelant, qui doit la fermer sur TOUT chemin — `try: … finally: conn.close()` ou `with contextlib.closing(…)`. Jamais
`with conn:` seul : le gestionnaire de `sqlite3.Connection` valide ou annule la transaction mais ne ferme pas la connexion.
Sous Python 3.11+, une connexion abandonnée sur une exception n'est fermée qu'au passage du ramasse-miettes : une
connexion d'écriture garde son verrou (« database is locked » pour tout autre écrivain, borgHelper compris) et ses
descripteurs (`-wal`, `-shm`) jusque-là — critique dans un processus long (serveur, watcher). Les méthodes de
`BorgHelper`/`BorgHelperDB` ferment leurs propres connexions sur leurs chemins d'erreur depuis 1.0.203 (Ctrl-C et `SystemExit`
compris, hors deux fenêtres inhérentes à Python : entre le retour de `sqlite3.connect` dans `_open_db` et l'entrée dans son `try` (`conn.role=…`), et entre le retour de l'ouvreur et l'affectation à la variable du site — un Ctrl-C (ou un signal) qui tombe exactement là laisse la connexion au ramasse-miettes) ; une transaction en cours au moment de l'erreur est annulée. Les mêmes fenêtres existent dans le code
appelant : `conn = _open_db(…)` puis `try:` aussitôt.

**Gardes de source au niveau du module (1.0.204)** : le push selftest de borgHelperWWW importe et appelle ces fonctions de
borgHelper — leur nom et leur signature font partie de l'interface utilisée par borgHelperWWW :
`_sql_marker_scan(src, label, skip=())` et `_py_calls_scan(src, label, skip=())` (listes de lignes « label:ligne … » :
marqueurs SQL autres que `?`, appels dépréciés), `_sqlite_close_scan(src, extra=(), tests=…)` (sites non prouvés, nombre
d'ouvertures) et `_sqlite_close_file(nm, src, extra, wl, seen_want)` (liste blanche `{fonction: nombre}` et compte exact
passés par l'appelant ; borgHelperWWW passe ses constantes `_SCG_WL_WWW`/`_SCG_SEEN_WWW`). `_src_literal(src, name)` lit une
constante littérale du module d'une source sans l'importer.

### Consulter le statut des sauvegardes (`bkp_status`, Story 1 spec-notifications-push)

```python
from borgHelper import BorgHelper

bh = BorgHelper()

# bh.backup(nick) écrit une ligne bkp_status (history.db depuis 1.0.139, exclusif à backup()) à son
# début et à sa fin — 'success'/'error' dérivé du même code retour que sys.exit() ; 1.0.217 : 'absent' (Bkp tiré, client
# injoignable : ni échec ni succès — ne jamais le traiter comme 'error' par défaut). Lecture/réclamation
# directes via bh.db, sans passer par sqlite3 : mêmes méthodes que le watcher borgHelperWWW.
# db_path facultatif : par défaut, la history.db du nick (une lecture ne la crée jamais).
db_path = bh.db.get_history_db('mon-serveur')

# Lignes prêtes à être traitées : terminées, ou bloquées depuis plus de timeout_s secondes sans fin
# (processus tué avant sa fin normale — AD-7). Ne réclame rien (aucune écriture de base) ; 1.0.228 : lit les marqueurs de Bkp du nick
# AVANT les lignes et RETIRE au passage ceux dont le processus est mort (bkp_markers, comme Report et Status).
# 1.0.228 : une ligne sans fin dont le marqueur de Bkp vit encore ET dont le processus est prouvé un `borgHelper … Bkp` (/proc/<pid>/cmdline ;
# CACHE_DIR et préfixe de ce BorgHelper) n'est pas prête — le processus tourne, il n'est ni « bloqué » ni « interrompu » ; elle l'est dès que
# le marqueur a disparu, ou si le processus n'est pas prouvé (PID repris, marqueur illisible). Limites : un Bkp lancé par la bibliothèque (`bh.backup()`
# ci-dessus : l'argv est celui de l'appelant, pas d'un `borgHelper -c Bkp`), un binaire renommé hors du lanceur de borgHelperWWW et un `/proc` masqué
# (hidepid) pour le processus d'un autre compte ne sont jamais prouvés : le délai d'avant s'applique (échec à `timeout_s`). Ne réclame rien, mais retire
# les marqueurs morts et les traces « sans suivi » orphelines (bkp_markers).
pending = bh.db.list_pending_bkp_status('mon-serveur', timeout_s=21600, db_path=db_path)
for row in pending:
    # 'result' est None pour une ligne réclamée uniquement via le timeout (jamais écrit en base
    # dans ce cas) — la traiter comme un échec dans ce cas précis :
    result = row['result'] if row['finished_at'] else 'error'
    print(row['run_id'], result)

# Réclamation par comparer-et-échanger — jamais deux appelants (process/thread) ne gagnent sur la
# même ligne : True = cet appel a gagné, False = déjà réclamée ailleurs (pas une erreur).
for row in pending:
    if bh.db.claim_bkp_status('mon-serveur', row['run_id'], db_path=db_path):
        print('réclamée :', row['run_id'])

# Bkp en cours (1.0.145) : True (démarré depuis moins de timeout_s, sans fin), False (aucun, ou bloqué
# au-delà), None (history.db illisible — ne jamais le prendre pour une fin de Bkp). 1.0.155 : une ligne ouverte n'est
# effacée que par un Bkp plus récent réussi (tué puis réussi -> False ; vivant puis échec -> True) ; timeout_s < 1 s ou
# invalide : 21600, plafond 10 ans.
state = bh.db.bkp_running_state('mon-serveur', timeout_s=bh.bkp_status_timeout('mon-serveur'))
# 1.0.217 : client absent au dernier Bkp fini (dernière fin parmi success/error/absent = absent) -> {run_id, started_at,
# finished_at}, sinon None (aussi : base absente ou illisible)
absent = bh.db.last_bkp_absent('mon-serveur')
# started_at (UTC) de la PREMIÈRE ligne 'absent' du nick, ou None (retard d'un nick sans archive, borgHelperWWW)
first = bh.db.first_bkp_absent('mon-serveur')
# Commande Status entière : imprime l'état de chaque nick (texte sur stderr, as_json=True : liste JSON sur stdout). 1.0.193 :
# rend 1 si un nick finit en erreur (champ `error`, ou `last_backup.error`) ou si un lecteur a dit une erreur SQLite réelle
# (`[ERREUR]`) pendant l'appel, sinon 0 (avant : None) — la CLI en fait son code de sortie.
code = bh.status('mon-serveur,autre', as_json=True)
# 1.0.208 (story 87a) : commande Storage entière — dépôts regroupés par hôte de stockage, taille et croissance (texte sur stderr,
# as_json=True : {borghelper_version, storages, errors} sur stdout) ; rend 1 si un nick est en erreur, sinon 0. Jamais borg ni ssh.
# None ou 'ALL' : tous les nicks du rc.
code = bh.storage('mon-serveur,autre', as_json=True)
# Briques : bh.db.get_storage_measures('mon-serveur') -> ((unique_csize, updated_at) première, idem dernière, par date) ou (None,
# None) — history.db lue sans création ni migration, vraie erreur SQLite levée ; bh.db.storage_unmigrated('mon-serveur') : mesures
# d'avant 1.0.139 encore dans diff.db ; fonctions de module _storage_of(section_rc, nick, resolve) (étiquette, identité du dépôt ;
# ValueError sans BORG_REPO, ou forme à identifiants ou borg 2 sans STORAGE), _LocalResolver(marker=…) (chemin réel, montage et raison d'un
# dépôt local ; df borné, df bloqué noté dans le fichier `marker`),
# _storage_aggregate(dépôts), _storage_merge(sorties -j) — voir TECHNICAL.md.
# 1.0.209 (story 87b) : chaque dépôt de la sortie porte `space` (sa dernière place mesurée à la fin d'un Bkp) et `alert` ; chaque
# stockage, `alert` et `space` (dépôt le plus plein). Mesure faite par bh.backup() ; à la main : bh._storage_measure('mon-serveur',
# bh.borg.cfgreaded('mon-serveur')) (méthode interne : vue ou None ; toute exception rattrapée sauf KeyboardInterrupt et SystemExit(130), relancés — backup() les absorbe ; écrit history.db et l'état d'alerte, peut
# lancer ssh et Sentry ; `alert` = nick cité par l'état d'alerte). Lecture : bh.db.get_storage_space('mon-serveur'[, storage_id,
# repo_key][, repo_wkey=…]) -> dernière ligne storage_space (dict ; mesure inconnue : last_known, unknown_since) ou None — Storage
# et Report cherchent par nick et repo_wkey (chemin écrit, `_repo_key(_storage_of(…)['wkey'])`), l'état par le repo_key trouvé ; `space` exposé sans `label` ni `used` (_space_pub). Fonctions de module
# _storage_alert_keys(section_rc), _space_hits(vue, jours, seuils), _space_pct(libre, occupé), _parse_bytes('2T'),
# _storage_id(étiquette), _repo_key(repo_id), _growth7(dépôts), _state_cites(état, nick, repo_key).
# 1.0.186 : base seule (une ligne d'un Bkp tué compte « en cours » jusqu'au délai). Comme la commande Status et Report
# (marqueur de Bkp, borg create orphelin) : bh._status_one('mon-serveur', bkp_live=True) (méthode interne, forme du JSON de
# Status) -> bkp_running {started_at, en_attente, orphelin, sans_suivi (1.0.196)}, bkp_interrupted {started_at, verifie}, bkp_stale ; sans
# bkp_live : base seule. bh.db.repo_orphan_checkable('mon-serveur') : orphelin détectable ici (dépôt local) ?
# 1.0.188 (story 59) : l'état du Bkp seul, même calcul (source unique de Status et de borgHelperWWW /access) — sans lire
# diff.db ; lock.roster du dépôt lu si aucun marqueur vivant (dépôt monté : borner l'appel). Erreur SQLite sur history.db :
# avalée (aucune ligne, comme Status) — relire bh.db.bkp_running_state pour distinguer ; rc illisible : exception.
# bkp_unknown : marqueurs illisibles (rien dit du Bkp vivant ni interrompu). Un PID zombie compte mort.
etat = bh.bkp_state('mon-serveur')   # {bkp_running, bkp_interrupted, bkp_stale, bkp_unknown}
# 1.0.228 (story 122, revue 2 R2-2) : bh.bkp_state('mon-serveur', with_run_id=True) ajoute `run_id` à bkp_running (identité stable du run —
# started_at d'un Bkp en attente de l'Index change quand sa ligne est écrite) ; absent par défaut : forme de Status inchangée.

# 1.0.189 (story 63) : rapprochement des Bkp tués (commande BkpReconcile ; même règle que l'Index, un borg list par nick à
# candidat). Rend 0 si chaque nick est vérifié, 1 sinon ; as_json=True : imprime [{nick, verified, runs: {run_id: état}}].
# Compte rendu brut : rep={} ; bh._reconcile_killed_bkp('mon-serveur', report=rep) -> rep['verified'], rep['runs']
# (états RK_CLOSED 'fermé' | RK_ABSENT 'absent' | RK_ALIVE 'vivant' | RK_ORPHAN 'orphelin' | RK_BADEND 'fin illisible' |
# RK_DBERR 'erreur de base' | RK_NOTCLOSED 'non fermé' | RK_UNVERIFIED 'non vérifié' | RK_UNCHECKABLE 'non vérifiable' |
# RK_NOPASS 'passphrase absente' (1.0.199 : borg list refusé faute de passphrase — BorgHelper(passphrase=…) ou BORG_PASSPHRASE
# du rc pour l'éviter ; rep['verified'] faux ; détection mesurée sur borg 1.2.6 et 1.4.5, sinon 'non vérifié') —
# constantes du module ; _borg_no_passphrase(rb) : résultat boex en échec faute de passphrase), rep['error'] si la base est
# illisible (dit en [WARN] par bkp_reconcile). Nick inconnu du rc ou rc sans nick : 1 (la CLI refuse un nick inconnu de -n avant,
# code 2, 1.0.227 : la bibliothèque garde son comportement) ;
# nick None ou 'ALL' : tous les nicks du rc (en CLI sans -n : nom de la machine) ; 'a, b' : espaces et doublons ignorés. Le borg
# list cède à une opération prioritaire du nick (non vérifié). Une ligne 'absent' reste ouverte (seul le watcher notifie l'échec).
# Base : bh.db.run_create_alive({run_id, …}) -> run_id d'un borg create vivant lancé par backup() (/proc, même avant le verrou ;
# 1.0.198 : environnement illisible — autre uid — run lu dans l'argv, --comment "borgHelper run <32 hex>", processus de root
# ou du propriétaire du dossier du dépôt local du nick seulement : bh.db.run_create_alive({run_id, …}, 'mon-serveur')) ;
# bh.db.bkp_status_notified(nick, run_id) -> fin déjà notifiée (notified_at posé ; base illisible : exception).
code = bh.bkp_reconcile('mon-serveur', as_json=False)

# Délai du nick (1.0.155) : clé rc BKP_STATUS_TIMEOUT (section ou [DEFAULT] ; secondes ou suffixe s/m/h), sinon
# BORGHELPERWWW_BKP_STATUS_TIMEOUT, sinon 21600 ; valeur invalide : 21600 ; [WARN] si invalide ou < 300 s ; jamais
# d'exception (nick absent, rc illisible).
timeout_s = bh.bkp_status_timeout('mon-serveur')

# Dernière ligne du nick si elle est sans fin (Status) : {'run_id','started_at'}, sinon None (1.0.154 : un Bkp tué suivi
# d'autres Bkp n'est plus rendu) ; avec timeout_s, clé 'stale' en plus — True au-delà du délai (Bkp tenu pour
# interrompu, même condition que bkp_running_state) ; timeout_s < 1 : 21600, plafonné à 10 ans.
row = bh.db.get_running_bkp_status('mon-serveur', timeout_s=21600)

# Dernier Bkp du nick (1.0.152) : {'run_id','started_at','finished_at','result'} (finished_at None s'il tourne),
# None sans ligne ou sans history.db (jamais créée) ; lève si la base est illisible.
last = bh.db.last_bkp_status('mon-serveur')

# 1.0.183 (story 50) : Bkp PRÉCÉDENT de celui de run_id (dernière ligne démarrée avant lui ; un Bkp lancé après n'en est
# jamais un ; run_id None : dernière ligne du nick) : {'run_id','started_at','finished_at','result','failed'} — failed = fini
# en 'error' OU jamais fini sans marqueur de Bkp vivant (tué) ; None sans précédent ; lecture impossible : [WARN] dit, None.
prev = bh.db.previous_bkp_status('mon-serveur', row['run_id'])

# 1.0.183 : marqueurs de Bkp (« <prefix>-<nick>-bkp.lock.<run_id> », PID du Bkp) — posés/retirés par backup() ;
# {run_id: date d'écriture} des marqueurs VIVANTS (un marqueur mort est supprimé au passage).
vivants = bh.db.bkp_markers('mon-serveur')
# 1.0.196 (story 74) : trace « suivi bkp_status indisponible » (« <marqueur>.sans-suivi », contenu = PID, écriture atomique
# .tmp + os.replace) posée par backup() quand store_bkp_status_start échoue — Report et Status disent alors ce Bkp « en cours
# (suivi bkp_status indisponible) » (sans_suivi), jamais soumis à BKP_STATUS_TIMEOUT. set_bkp_untracked n'échoue jamais
# (OSError avalée, comme set_bkp_marker) : relire par bkp_untracked (backup() le fait et dit [WARN] si la trace manque).
# Jamais rendue par bkp_markers, qui la retire si son marqueur est mort ou absent.
run_id = '0123456789abcdef0123456789abcdef'   # run_id d'un Bkp : 32 caractères hexadécimaux (uuid4().hex)
bh.db.set_bkp_untracked('mon-serveur', run_id)
sans_suivi = bh.db.bkp_untracked('mon-serveur', run_id)   # True si la trace existe
# clear_bkp_marker(nick, run_id) (1.0.196) : retire la trace AVANT le marqueur — tué entre les deux, le marqueur restant
# mourra (bkp_markers le retire), jamais une trace seule à côté d'un marqueur retiré.
bh.db.clear_bkp_marker('mon-serveur', run_id)
# 1.0.185 (story 54) : include_me=True compte aussi les marqueurs du processus courant.
# Lignes ouvertes (_BKP_OPEN_WHERE : sans fin, aucun Bkp réussi depuis) ; fermeture en succès d'une ligne sans fin (fin UTC) —
# la méthode ne vérifie PAS l'archive (rôle de l'appelant, BorgHelper._reconcile_killed_bkp) ; base verrouillée : attente
# jusqu'à 300 s, puis « SQLite error » et False :
ouvertes = bh.db.open_bkp_runs('mon-serveur')
# 1.0.187 (story 58) : archive marquée rapprochée AVANT la fermeture (Status/Report/ArchiveHistory la disent) ; False si elle a
# déjà une mesure :
bh.db.mark_archive_reconciled('mon-serveur', 'mon-serveur-2026-10-05T161012')
ferme = bh.db.close_bkp_status_reconciled('mon-serveur', run_id, '2026-10-05 16:12:22')   # True si CETTE fermeture a eu lieu

# 1.0.184 (story 52) : PID des détenteurs exclusifs du verrou du dépôt LOCAL (lock.roster) ; [] si distant, absent, illisible.
pids = bh.db.repo_lock_holders('mon-serveur')
# borg create ORPHELIN détenteur du verrou (BORGHELPER_BKP_RUN et BORGHELPER_BKP_PID dans son environnement, posés par backup(),
# ce PID mort) : {'pid','run_id'} ou None ; puis la ligne ouverte de ce run : {'run_id','started_at','stale'} ou None.
# 1.0.198 : environnement illisible (autre uid) -> run lu dans l'argv (processus de root ou du propriétaire du dossier du
# dépôt local seulement ; troisième compte, dépôt distant : non), borgHelper mort = aucun marqueur de Bkp vivant de ce run.
orphelin = bh.db.repo_orphan_create('mon-serveur')
ligne = bh.db.bkp_status_open('mon-serveur', orphelin['run_id'], timeout_s=21600) if orphelin else None
# 1.0.198 : même règle hors du roster (borg create avant le verrou), parmi des run_id donnés (parcours de /proc) -> set ;
# /proc illisible : exception. Comme l'appelant réel (_bkp_prelock_orphan) : dépôt local seulement, lignes ouvertes NON PÉRIMÉES.
if bh.db.repo_orphan_checkable('mon-serveur'):
    t = bh.bkp_status_timeout('mon-serveur')
    ouvertes = [r for r in (bh.db.bkp_status_open('mon-serveur', x, timeout_s=t) for x in bh.db.open_bkp_runs('mon-serveur'))
                if r and not r['stale']]
    avant_verrou = bh.db.orphan_create_runs('mon-serveur', {r['run_id'] for r in ouvertes}) if ouvertes else set()
```

### Résultat du dernier Index (1.0.149)

```python
from borgHelper import BorgHelper

bh = BorgHelper()

# Écrit par le dispatch CLI `Index` après chaque nick (pas par bh.index() appelé en bibliothèque, ni par l'Index de
# fin de Bkp) : CACHE_DIR/<conf>-<nick>-index-last.json. Heures ISO avec décalage ; last_failure = échec précédent
# reporté par un busy/deadline. dict ou None (absent, illisible) — jamais d'exception, rien créé.
last = bh.db.read_index_last('mon-serveur')
fail = last if last and last['outcome'] in ('error', 'refused') else (last or {}).get('last_failure')
if fail:
    print(fail['finished_at'], fail['code'], fail['message'])

bh.db.index_last_path('mon-serveur')    # chemin du fichier
# code = code de sortie du processus (1.0.177 : erreur de base chiffrée 2, signal N : 256−N, SIGKILL 247 ; Ctrl-C 130)
# write_index_last(nick, rec) : écriture atomique 0600 ; lève OSError (la CLI n'en fait qu'un avertissement).
```

### Dernier Prune d'un nick (1.0.232)

```python
# Écrit par bh.prune(nick) (hors dry-run) : CACHE_DIR/<conf>-<nick>-prune-last.json. dict ou None (absent, illisible) — jamais d'exception, rien créé.
# Champs : nick, state, started_at, finished_at (absent tant que running), pid, pid_start (starttime du processus), via, code, cmd, message, gain, gain_unknown,
# last_ok {finished_at, gain, gain_unknown}, last_failure {state, finished_at, code, message} (reporté jusqu'au prochain ok).
# state : running | ok | error | refused | interrupted (running dont le processus n'existe plus) ; gain (octets, avant - après) ou None + gain_unknown
# ('before', 'after', 'concurrent') ; last_ok = dernier succès gardé dans un échec ; code, cmd, message (<= 500 caractères), via ('cli'|'http').
last = bh.db.read_prune_last('mon-serveur')
bh.db.prune_last_path('mon-serveur')    # chemin du fichier
# write_prune_last(nick, rec) : écriture atomique 0600 ; lève OSError (prune() n'en fait qu'un [WARN], jamais un autre code).
```

### Consulter les fichiers exclus des filtres d'indexation

```python
import sqlite3
from borgHelper import BorgHelper

bh = BorgHelper()

# Stats exclus du diff (par paire d'archives)
db_path = bh.db.get_diff_db('mon-serveur')
import contextlib
with contextlib.closing(sqlite3.connect(db_path)) as conn:   # fermée aussi en cas d'erreur
    # Vue d'ensemble : total exclus par change_type sur toutes les paires
    rows = conn.execute(
        "SELECT change_type, SUM(file_count) as nb, SUM(total_size) as sz "
        "FROM diff_excluded_stats WHERE nick=? GROUP BY change_type",
        ('mon-serveur',)
    ).fetchall()
    for ct, nb, sz in rows:
        from borgHelper import convert_octets_readable
        print(f"  exclus {ct}: {nb} fichiers, {convert_octets_readable(sz or 0)}")

    # Détail par archive
    rows = conn.execute(
        "SELECT archive_new, change_type, file_count, total_size "
        "FROM diff_excluded_stats WHERE nick=? ORDER BY archive_new, change_type",
        ('mon-serveur',)
    ).fetchall()

    # Stats exclus du snapshot (dernière archive)
    row = conn.execute(
        "SELECT archive, file_count, total_size FROM snap_excluded_stats WHERE nick=? "
        "ORDER BY archive DESC LIMIT 1",
        ('mon-serveur',)
    ).fetchone()
    if row:
        arch, cnt, sz = row
        print(f"Snapshot {arch}: {cnt} fichiers exclus ({convert_octets_readable(sz or 0)})")
```

### Stocker des stats depuis borg info

```python
bh = BorgHelper()

# Récupérer et stocker les stats d'une archive
rb = bh.borg.boex('mon-serveur', ['info', '--json', '--glob-archives', 'mon-serveur-root-*'])
for a in rb['stdout'][0]['archives']:
    st = a.get('stats', {})
    bh.db.store_archive_stats(
        nick='mon-serveur',
        archive=a['name'],
        archive_date=a.get('start'),
        duration=a.get('duration'),
        original_size=st.get('original_size'),
        compressed_size=st.get('compressed_size'),
        deduplicated_size=st.get('deduplicated_size'),
        nfiles=st.get('nfiles'),
    )
```

`store_archive_stats(..., comment=None)` (1.0.229) : commentaire de l'archive (`a.get('comment')` de `borg info`, `borgHelper run <id>` au Bkp) ;
`None` = inconnu, un commentaire déjà gardé n'est jamais écrasé par NULL. Autres méthodes de `bh.db` ajoutées en 1.0.229 (relevé du dépôt entier,
`history.db`) : `store_repo_survey(nick, repo_key, rows)` (rows = `[(nom, date, commentaire)]` d'un `borg list` réussi), `repo_unmeasured(nick, repo_key)`,
`repo_sizes_of(nick, repo_key)`, `store_repo_archive_sizes(nick, repo_key, archive, stats, archive_time=None)` (vrai si une ligne écrite),
`drop_repo_archives(nick, repo_key, keep)`, `fill_archive_comments(nick, [(nom, commentaire)])` (lignes à commentaire NULL seulement) ; lecteurs : base
ou table absente = résultat vide. `Storage -j` (`bh.storage(nick, as_json=True)`) : `repos[].repo_key` (empreinte du dépôt).
Page Dépôt (1.0.234, story 123b) : `bh.depot(nick, measure=None, as_json=True)` (commande `Depot`, voir README ; `nick` : `None`/`'ALL'`/`'a,b'`, `measure` : nicks dont la `diff.db` est lue — `None` = ceux de `nick`,
`''` = aucun ; rend 1 si un nick est en erreur ; nick inconnu : 1 par la bibliothèque, 2 par la CLI, qui le refuse avant) ; `bh._depot_collect(nick, measure)` rend le dict JSON ; lecteur `bh.db.repo_survey_read(nick, repo_key)` -> `(scanned_at ou None, [archives du relevé], dernière repo_stats ou None)`
(base ou tables absentes : `(None, [], None)`, jamais une création ; erreur SQLite réelle levée) ; `BorgHelper._glob_expand(glob)` : motif à marqueurs développés ou `None`.

---

## Accès direct à la base SQLite en ligne de commande

Le `diff.db` est un fichier SQLite standard — consultable avec `sqlite3` sans Python.

### Trouver le chemin du diff.db

```bash
# Chemin standard : ~/.cache/borghelper/<conf>-<nick>-diff.db
# <conf> = basename du borghelperrc sans extension
# Exemple pour ~/.borghelperrc et nick "mon-serveur" :
DB=~/.cache/borghelper/borghelperrc-mon-serveur-diff.db

# Ou depuis borgHelper (affiche le répertoire de cache) :
borgHelper -c CacheInfo -n mon-serveur
```

### Configuration sqlite3

```bash
sqlite3 $DB
# Dans le shell interactif :
.headers on
.mode column
.width auto
# Quitter :
.quit
```

### Requêtes utiles

**Valables uniquement sur une base `plain`.** Ces requêtes SQL manuelles (`sqlite3` en ligne de commande) lisent la
colonne `path` directement : sur une base chiffrée, `path` contient la valeur stockée (chiffrée), pas le chemin
logique — un `LIKE '%nginx%'` n'y trouverait rien, et rien n'y déchiffre le résultat. Pour une base potentiellement
chiffrée, passer par `borgHelper`/`BorgHelper` (CLI ou lib) plutôt que par ces requêtes.

```bash
# Tables disponibles
sqlite3 $DB ".tables"

# Liste des archives avec tailles
sqlite3 -header -column $DB "
SELECT archive, archive_date, nfiles,
       original_size/1048576 AS orig_MB,
       deduplicated_size/1048576 AS dedup_MB
FROM archive_stats WHERE nick='mon-serveur'
ORDER BY archive_date;"

# Paires indexées (avec compteur d'entrées)
sqlite3 -header -column $DB "
SELECT archive_old, archive_new, entry_count, indexed_at
FROM diff_indexed_pairs WHERE nick='mon-serveur'
ORDER BY indexed_at DESC LIMIT 10;"

# Historique d'un fichier spécifique
sqlite3 -header -column $DB "
SELECT archive_new_date, archive_new, change_type,
       size_before, size_after
FROM diff_index
WHERE nick='mon-serveur' AND path='/etc/nginx/nginx.conf'
ORDER BY archive_new_date;"

# Fichiers les plus souvent modifiés
sqlite3 -header -column $DB "
SELECT path, COUNT(*) AS nb
FROM diff_index
WHERE nick='mon-serveur' AND change_type='modified'
GROUP BY path ORDER BY nb DESC LIMIT 20;"

# Gros fichiers ajoutés dans la dernière archive
sqlite3 -header -column $DB "
SELECT path, size_after/1048576 AS size_MB
FROM diff_index
WHERE nick='mon-serveur' AND change_type='added'
  AND archive_new = (
    SELECT archive_new FROM diff_indexed_pairs
    WHERE nick='mon-serveur' ORDER BY indexed_at DESC LIMIT 1)
ORDER BY size_after DESC LIMIT 20;"

# Résumé +/-/= par archive (compteurs)
sqlite3 -header -column $DB "
SELECT archive_new, change_type, COUNT(*) AS nb,
       SUM(COALESCE(size_after, size_before))/1048576 AS size_MB
FROM diff_index WHERE nick='mon-serveur'
GROUP BY archive_new, change_type
ORDER BY archive_new DESC, change_type;"

# Fichiers exclus par les filtres d'indexation
sqlite3 -header -column $DB "
SELECT change_type, SUM(file_count) AS nb, SUM(total_size)/1048576 AS size_MB
FROM diff_excluded_stats WHERE nick='mon-serveur'
GROUP BY change_type;"

# Recherche dans le snapshot (dernière archive) — snapshot_file : une ligne par VERSION d'un chemin (1.0.164),
# toujours filtrer sur l'archive voulue (sans filtre : une ligne par archive et par version)
sqlite3 -header -column $DB "
SELECT sf.path, sf.size/1024 AS size_KB, sf.mtime
FROM snapshot_file sf
JOIN archive_snapshot s ON s.file_id = sf.id
WHERE s.nick='mon-serveur' AND sf.path LIKE '%nginx%'
  AND s.archive=(SELECT archive FROM archive_snapshot WHERE nick='mon-serveur' ORDER BY archive_date DESC LIMIT 1)
LIMIT 20;"
```

### Export CSV

```bash
# Exporter archive_stats en CSV
sqlite3 -header -csv $DB \
  "SELECT * FROM archive_stats WHERE nick='mon-serveur' ORDER BY archive_date;" \
  > archive_stats.csv
```

### Compactage manuel (VACUUM INTO)

Après de grosses purges (`IdxPurge`), le fichier SQLite conserve les pages libérées en interne (freelist) sans réduire sa taille sur disque. `borgHelper idxpurge` fait ce compactage automatiquement, mais si l'espace disque manquait même dans le répertoire de la base, voici la procédure manuelle.

**Principe** : `VACUUM INTO` crée une copie compacte dans le *même répertoire* (même filesystem), ce qui évite l'erreur `database or disk is full` liée à `/tmp` sur une partition séparée.

> **Important** : le nom de fichier dans `VACUUM INTO` doit être une chaîne SQL entre apostrophes — sans guillemets, SQLite l'interprèterait comme un nom de colonne et retournerait `no such column`.

```bash
# ❌ ERREUR — popo est interprété comme un nom de colonne
sqlite3 mon.db "VACUUM INTO popo"

# ✅ CORRECT — le nom de fichier est entre apostrophes SQL
sqlite3 mon.db "VACUUM INTO 'popo.db'"
```

Procédure complète :

```bash
DB=~/.cache/borghelper/borghelperrc-mon-serveur-diff.db

# 1. Créer une copie compacte dans le même répertoire
python3 -c 'import sqlite3,sys; sqlite3.connect(sys.argv[1]).execute("VACUUM INTO ?",(sys.argv[2],))' "$DB" "${DB}.compact"

# 2. Recopier la version compacte DANS la base (API backup de SQLite, sûre même si la base est ouverte),
#    puis vider le WAL et supprimer la copie
python3 -c 'import sqlite3,sys; s=sqlite3.connect(sys.argv[2]); d=sqlite3.connect(sys.argv[1],timeout=60); s.backup(d); d.execute("PRAGMA wal_checkpoint(TRUNCATE)"); d.close(); s.close()' "$DB" "${DB}.compact"
rm "${DB}.compact"

# 3. Vérifier que la taille a bien diminué
ls -lh "$DB"
```

> ⚠️ **Jamais `mv` pour remplacer une base ouverte** (borgHelperWWW, un Bkp, un Index…) : avec un `-wal` non vide, les
> connexions suivantes rejouent l'ancien WAL sur le nouveau fichier (lectures en erreur, ancien contenu réapparu), et
> les connexions déjà ouvertes continuent d'écrire dans l'ancien fichier (écritures perdues) — mesuré en 1.0.138.
> L'étape 2 passe par les verrous de SQLite, comme `_swap_db` que `borgHelper` utilise lui-même depuis 1.0.138 ; la base
> reste en mode WAL (vérifié).
> Écrire une modification entre l'étape 1 et l'étape 2 la ferait écraser : faire les deux étapes à la suite, hors Bkp.

Le fichier résultant est immédiatement utilisable par borgHelper :
- `journal_mode=WAL` et `auto_vacuum=INCREMENTAL` sont réappliqués automatiquement à la prochaine connexion borgHelper.
- Le schéma et les données sont intacts (`VACUUM INTO` est une copie compacte fidèle).
- Aucune ré-indexation nécessaire.

> **Espace requis** : `VACUUM INTO` a besoin d'environ autant d'espace que la taille *réelle* des données (sans les pages libres) — bien moins que la taille actuelle du fichier si celui-ci contient beaucoup de freelist.

---

## Intégration dans un script de supervision

```python
#!/usr/bin/env python3
"""Vérifie que tous les dépôts ont été sauvegardés dans les dernières 26 heures."""

import sys
from borgHelper import BorgHelper

bh = BorgHelper()
nicks = bh.borg.cfgreadnicks().split(',')
problems = []

for nick in nicks:
    try:
        lm = bh.borg._boex_last_modified(nick)
        from borgHelper import d2DateNSince
        info = d2DateNSince(lm)
        if info['since'] > 26:
            problems.append(f"{nick}: {info['since']:.1f}h depuis dernier backup")
    except Exception as e:
        problems.append(f"{nick}: erreur — {e}")

if problems:
    print("PROBLÈMES DÉTECTÉS:")
    for p in problems:
        print(" -", p)
    sys.exit(1)

print(f"OK — {len(nicks)} dépôt(s) à jour")
sys.exit(0)
```

---

## Référence des méthodes publiques de `BorgHelper`

| Méthode | Description |
|---------|-------------|
| `backup(nick, no_index, debug)` | Lance `borg create` + indexation automatique (indexsnap + index ciblé sur la nouvelle archive) ; opération prioritaire : un `Index` externe se met en pause pendant le Bkp et reprend seul après l'Index de fin de Bkp (1.0.141) ; écrit une ligne `bkp_status` (history.db depuis 1.0.139) à son début et à sa fin (`'success'`/`'error'` dérivé de `sys.exit()` — voir `bh.db.list_pending_bkp_status`/`claim_bkp_status` ci-dessous) |
| `prune(nick, dryrun, debug)` | Opération prioritaire : attend qu'un Index se mette en pause (1.0.141), `borg prune` + compact + rapprochement (archives disparues figées puis retirées, 1.0.140) |
| `index(nick, debug, db_path, force, target_archive, set_pending, budget=None, natures=None, period=None, pause=True, snap_only=False, rebuild=False)` | Rapproche d'abord les bases de `borg list` (archives disparues retirées, 1.0.140), puis indexe. 1.0.141 : `budget` (s, > 0), `natures` (sous-ensemble non vide de `stats`,`snap`,`diff`) ou `period` (`(de, à)` : archive, date `AAAA-MM-JJ[THH:MM:SS]` ou `ALL`) → tranche (snapshot, stats, diffs du plus récent au plus ancien — ordre 1.0.146 —, reprenable, `build_state` écrit ; 1.0.207 : sur la cible d'une reconstruction — fantôme ou base absente construite par `rebuild=True` — puis snapshots des archives gardées par `IDX_SNAP_KEEP`, complète seulement une fois faits) ; `snap_only` : snapshot seul (`-S`). Tout Index prend un verrou exclusif par dépôt et se met en pause si Bkp/Restore/Prune/Report démarre, puis reprend seul — **changement de comportement** : sans budget, l'appel peut attendre sans limite la fin de l'opération prioritaire ; `pause=False` : arrêt immédiat comme avant (`index-pending` si `set_pending`, retour 1). Retour : 0 (fini, déjà en cours, échéance), 1 (période invalide, annulé), 2 (`borg list` en échec ou dépôt local absent, 1.0.175 : avant 1) ; `ValueError` sur budget/natures invalides. N'abaisse jamais la priorité du processus appelant (seule la CLI le fait). 1.0.143 : `rebuild=True` → tranche qui crée ou poursuit le fichier fantôme `<db_path>.rebuild` (`force=True` : le jette d'abord) ; toute tranche poursuit un fantôme existant (dans ses limites `natures`/`period`, avertissement si elles restreignent, 1.0.148) et bascule quand il est complet ; retour 3 si `rebuild` est refusé (`DB_NAME` partagé, espace disque, migration de chiffrement) |
| `indexsnap(nick, debug, db_path, force, archives=None, archive=None)` | Snapshot de la dernière archive — incrémental par défaut (force=True pour `borg list` complet) ; purge auto des snapshots anciens (IDX_SNAP_KEEP) ; `archives` (1.0.141) : liste `borg list` déjà obtenue ; `archive` (1.0.207) : élément de `archives` à snapshotter au lieu de la dernière, toujours par `borg list` complet (snapshots anciens d'une reconstruction) — échec de ce `borg list` : rien affiché, rend `('retry', cause)` (borg tué hors demande d'arrêt : code négatif ou ≥ 128, code 1 sans sortie) ou `('failed', cause)` (autre échec) au lieu d'un code ; sinon `0` (succès : vérifier la sentinelle), code d'erreur entier, ou `'killed'` ; purge IDX_SNAP_KEEP chronologique (sans date : gardé), jamais la dernière archive, valeur invalide : `[ERREUR]`, purge sautée ; retourne `'killed'` si son borg a été tué par une demande d'arrêt (rien d'écrit) |
| `report(nicks, htrep, debug, maxp, as_json)` | Rapport avec appels borg ; 1.0.166 : un `SystemExit` d'un nick (base illisible) devient sa ligne d'erreur (retour 2), sauf le code 130 (Ctrl-C), relancé ; 1.0.168 : `reste` = message réel de l'arrêt ; 1.0.183 : nick dont le Bkp tourne (marqueur de Bkp vivant + ligne ouverte non périmée, ou en attente de l'Index ; Index de fin compris) ou dont un nick du même dépôt sauvegarde, tiré de la base sans borg ni attente, `reste` suffixé `— ⏳ Bkp en cours depuis …` (`… en attente de l'Index …`, `Bkp de <voisin> en cours sur le dépôt …`), JSON `bkp_en_cours` {`started_at` UTC `…Z`, `depuis`, `precedent_en_erreur`, `en_attente`, `orphelin` (1.0.184, toujours présent), `sans_suivi` (1.0.196, toujours présent)} ou `bkp_voisin` (mêmes clés de début, `nick`, `orphelin`, `sans_suivi`) ; 1.0.196 : chaque marqueur vivant rapproché de sa ligne (un Bkp vivant derrière la ligne ouverte d'un Bkp tué plus récent est vu), Bkp dont la ligne n'a pu être écrite `… (suivi bkp_status indisponible)` ; retour 1 si le Bkp précédent a échoué ou n'a jamais fini sans être vivant, ou retard, ou aucune archive ; 2 si dépôt absent ou base illisible ; sinon 0 ; 1.0.184 : Bkp interrompu dont le `borg create` (run_id et PID dans son environnement, ce PID mort) tient encore le dépôt (borgHelper tué) -> base, `Bkp interrompu, borg create encore actif`, `orphelin: true`, retour 1 (voisin : sans alerte) |
| `report_offline(nicks, htrep, debug, maxp, as_json, summary_only=False)` | 1.0.225 : `summary_only=True` (`Report --summary`) : le tableau de résumé seul — même boucle, mêmes lignes, codes et stderr que le rapport complet pour ce qui concerne la dernière archive (écarts : une erreur de lecture propre aux archives plus anciennes n'est vue que par le rapport complet ; une `DISPLAY_BKP` illisible ne le fait échouer que lui), mais dernière archive seulement (`prep_report_from_db(nick, maxp, summary_only=True)` : comptes de la seule dernière paire, `tbkps` vide) ; `as_json` : `{borghelper_version, summary, raw}` (`raw[nick]` = `{archive, last_date, max_age_bkp, depuis_h}` des lignes ordinaires) ; `maxp` sans effet. Fonctions de module partagées avec borgHelperWWW : `report_age_mark(row, nick, depuis, maxage, htrep=False, errhost=None)` (pose `depuis` `%.2f h` et `***<nick>` si `depuis > maxage` ; rend 1 en retard, sinon 0 ; `depuis` = `d2DateNSince(raw['last_date'])['since']`) et `report_max_age(cfg)` (`MAX_AGE_BKP` effectif, flottant, défaut 25.0 ; `ValueError` si illisible) ; `report_age_mark` : `ValueError` si `htrep` sans `errhost` (liste) ; `raw[nick].max_age_bkp` : `None` pour `inf` et `nan` (jamais en retard : passer `float('inf')`), `-inf` -> `-1e308`, pas d'entrée `raw` sans date de dernière archive. — Rapport depuis diff.db uniquement — même résumé que `report`, toutes machines affichées même sans index ; 1.0.166 : même isolation par nick que `report` ; 1.0.168 : `reste` = message réel de l'arrêt ; 1.0.171 : diff.db illisible = ligne d'erreur (retour 2, jamais « absent »), retour = le pire des nicks (aussi pour `report`) ; 1.0.183 : même traitement que `report` pour un nick dont le Bkp tourne ; 1.0.184 : de même pour un Bkp interrompu dont le `borg create` tient encore le dépôt (`orphelin: true`, retour 1 ; voisin : sans alerte) |
| `idxtop(nick, depth, topn, debug, as_json)` | Top N arborescences par nb d'entrées dans diff_index — diagnostiquer un diff.db volumineux ; `as_json` (Story 1.4) : mode brut, une ligne par chemin (`{'nick','rows':[{'chemin','taille'}]}`), **sans** regroupement/top-N ni Exclus/Inchangés — `depth`/`topn` ignorés dans ce mode |
| `difftop(nick, bkp, depth, topn, debug, as_json)` | Top N arborescences par changements sur une paire d'archives — diagnostiquer les changements d'un backup ; `as_json` (Story 1.4) : mode brut, une ligne par chemin (`{'nick','archive_old','archive_new','rows':[{'chemin','type','taille_avant','taille_apres'}]}`), **sans** regroupement/top-N ni Exclus/Inchangés — `depth`/`topn` ignorés dans ce mode |
| `_swap_db(live, new, nick, abort, changed, pages, busy_limit, keep_new=False)` (fonction du module, interne) | Remplace le contenu d'une base servie par celui de `new` (API backup de SQLite) ; `'ok'`/`'abort'`/`'changed'`/`'busy'`/`'invalid'` ; `keep_new=True` (1.0.143) : `new` gardée sauf après `'ok'`/`'invalid'` |
| `idxpurge(nick, pattern=None, dryrun, debug, db_path=None)` | Purge rétroactive de diff_index + snapshots anciens + VACUUM — sans pattern : lit IDX_EXCLUDE/IDX_INCLUDE depuis la config ; `db_path` (1.0.143) : autre fichier que la base servie (fantôme avant bascule) |
| `search(nick, pattern, archive_from, archive_to, debug, as_json)` | Recherche par chemin — `as_json` : `{nick:[{date,archive,type,path,size_before,size_after},...]}` |
| `filehist(nick, path, archive_from, archive_to, debug, as_json)` | Historique d'un chemin — `as_json` : `{nick:[{date,archive_before,archive_after,type,size_before,size_after},...]}` |
| `duidx(nick, pattern, sort_by, reverse, as_json, archive_from, archive_to, debug, raw)` | Résumé taille/type ; `raw=True` (Story 1.4, distinct de `as_json` qui reste le mode groupé historique) : mode brut, une ligne par chemin (`{'pattern','rows':[{'chemin','type','taille'}]}`) |
| `diffbkp(nick, bidun, bideux, debug, db_path, as_json)` | Différences entre deux archives — `+`/`-`/`=` par ligne, résumé compteurs ; `as_json` : `{archive_old,archive_new,entries:[...],n_add,n_rem,n_mod}` |
| `restore(nick, bid, ftor, where, flat, debug, fidele=False, sparse=False, links_as_dirs=False, by_name=False, no_overwrite=False)` | Restauration — 1.0.214 (story 114) : mode sûr par défaut (`borg export-tar` lu en flux, écrit par borgHelper : jamais à travers un lien, zones protégées sautées, écriture atomique) ; `fidele` : `borg extract` brut de 1.0.212, sans protection ; `sparse` (seulement avec `fidele`, sinon `SystemExit(2)`) : `--sparse` ; `links_as_dirs` (mode sûr seulement, sinon `SystemExit(2)`) : lien de l'archive avec des éléments dessous -> vrai dossier ; `by_name` : propriétaires par nom (deux modes) ; 1.0.221 (story 113, mode sûr) : fichier existant différent REMPLACÉ et dit (`[WARN] N fichiers existants remplacés`, code 0), identique laissé sans rien dire, `no_overwrite` (mode sûr vers un dossier seulement, sinon `SystemExit(2)`) : existants gardés et dits, code 1 ; `flat=True` : noms en collision rangés sous leur dossier parent (`[WARN]`), liste de la sélection par le snapshot de l'archive ou un `borg list` de plus, indisponible : `[WARN] collisions non vérifiables`, code 1 ; collision imprévue (liste périmée) : doublon non écrit, `[WARN] collision de noms imprévue : N fichiers non écrits`, code 1 ; `fidele` : comportement de borg (existants remplacés sans rien dire, dernier de même nom gagne) |
| `listperms(nick, bid, ftor, debug)` | Liste droits fichiers sans restaurer |
| `list_backups(nick, debug)` | Liste les archives |
| `list_files(nick, bid, debug, as_json)` | Liste fichiers d'une archive — `as_json` : `{nick,archive,files:[chemin,...]}` |
| `delbkp(nick, bid, debug)` | Supprime une archive : opération prioritaire (un Index se met en pause, 1.0.142), `borg delete` + compact, puis rapprochement des bases comme `prune` (1.0.145) ; termine par `sys.exit` ; 1.0.176 : `borg delete` en code 1 (avertissement) -> suite complète, `SystemExit(0)` ; 1.0.220 (story 98) : archive absente du dépôt (`Archive <nom> not found` / `does not exist`) -> `[ERREUR] <nick> : archive absente du dépôt : <nom>`, `SystemExit(1)`, pas de compact mais rapprochement des bases ; nom littéral (`_borg_literal`) |
| `mount(nick, bid, debug)` | Monte via FUSE |
| `umount(nick, debug)` | Démonte |
| `key(nicks, debug)` | Exporte la clef ; 1.0.172 : rend le pire code des nicks (2 si dépôt absent ou borg en échec, message sur stderr ; avant : rien, 0) |
| `diffbkp`, `restore`, `listperms`, `mount`, `delbkp` | 1.0.172 : dépôt local absent ou `borg list` en échec -> message sur stderr et `SystemExit(2)` (avant : `RuntimeError` non rattrapée pour diffbkp/restore/listperms/mount) ; `prune()` rend `{'exitcode': 2, …, 'annonce': True}` sur dépôt absent, et le résultat de `borg prune` (clé `cmd`) s'il a échoué ; 1.0.173 : `restore(…, where)` (`-w`/`-W`) : `SystemExit(3)` si `where` est vide, n'est pas un dossier, n'est pas traversable ou ne peut être créé (vérifié avant borg) ; `-w` crée `where` s'il manque (retiré s'il reste vide après un échec de borg) |
| `init_repo(nick, debug)` | Initialise un dépôt ; 1.0.175 : rend le code de borg (avant : `None`) — échec -> « nick: borg init a échoué : … » |
| `stats(nick, debug)` | État de montage |
| `cache_info(nick, debug)` | Affiche le cache |
| `cache_clean(nick, debug)` | Nettoie le cache |

### Dépôts externes (1.0.142)

| Fonction (module `borgHelper`) | Description |
|---------|-------------|
| `glob_args(cfg, form='list', archives=False, warn=True)` | Arguments de filtre d'archives (`--glob-archives`) ; aucun si `GLOB_ARCH` absent (motif `*` avec `archives=True`, pour `borg info`) — seul lecteur de la clé ; `warn=False` (1.0.229) : sans l'avertissement « GLOB_ARCH absent » (lecture du motif d'un autre nick) |
| `is_external(cfg)` | Vrai si la section déclare `EXTERNAL = true` |
| `external_ops(cfg, nick='')` | Opérations permises sur un externe (`read` toujours, défaut `read,restore`) |
| `command_op(cmd)` | Nature d'une commande CLI : `bkp`, `restore`, `prune`, `delete` ou `read` |
| `op_allowed(cfg, op, nick='')` | Autorité unique : l'opération est-elle permise sur ce nick ? |
| `allowed_ops(cfg, nick='')`, `ALL_OPS` | (1.0.144) Opérations permises parmi `ALL_OPS` (`read`, `restore`, `prune`, `delete`, `bkp`) — `GET /access` de borgHelperWWW |
| `require_op(cfg, op, nick='')` | Lève `OpNotAllowed` si refusée (la CLI sort alors avec le code 4) |

> Les méthodes de `BorgHelper` (`backup`, `prune`, `delbkp`, `restore`…) ne vérifient pas `EXTERNAL_OPS` : le contrôle
> se fait au dispatch CLI. Un script qui les appelle directement doit appeler `require_op` lui-même.

### Méthodes `BorgHelperDB` utiles en lecture

| Méthode | Description |
|---------|-------------|
| `get_diff_db(nick)` | Chemin du diff.db d'un nick |
| `get_cache_db(nick)` | Chemin du cache.db d'un nick |
| `get_history_db(nick)` | Chemin de la history.db d'un nick (1.0.139 : mesures non régénérables, en clair, sans chemin) |
| `history_path(nick)` | Idem, après migration éventuelle de la diff.db du nick (lecteurs) ; ne crée jamais le fichier |
| `ensure_history_db(path, create=True, reader=False)` | Schéma de history.db ; `create=False` : ne rien créer si absente ; `reader=True` (1.0.201) : attente 2 s, base occupée levée (`sqlite3.OperationalError`) |
| `store_archive_measure(nick, archive, archive_date, deduplicated_size, changed_during_backup, read_errors, db_path=None, borg_version=None, borg_server_version=None)` | Mesures d'une archive prises au Bkp (history.db) ; versions de borg (1.0.165, mot-clé, `None` = inconnue) |
| `mark_archive_reconciled(nick, archive, db_path=None)` | 1.0.187 : marque une archive d'un Bkp tué rapprochée (ligne sans mesure, `archive_date=''`, `reconciled`) ; `False` si l'archive a déjà une mesure ou sur erreur SQLite (message, attente jusqu'à 300 s d'une base verrouillée) ; crée history.db si absente ; `SystemExit` sur une base refusée ; ne vérifie ni l'existence de l'archive ni son run (rôle de l'appelant, comme `close_bkp_status_reconciled`, que `_reconcile_killed_bkp` appelle juste après) |
| `get_archive_measures(nick)` | `{(archive, archive_date): {deduplicated_size, changed_during_backup, read_errors, borg_version, borg_server_version, reconciled}}` (+ clé `(archive, None)` si le nom est unique ; `reconciled` booléen, 1.0.187) ; `{}` si aucune |
| `delete_archive_measures(nick, keep=None)` | Retire les mesures des archives absentes de `keep` (toutes si `keep` vide) |
| `freeze_archive_chart(nick, rows, db_path=None)` | 1.0.140 — fige des lignes de graphique dans `history.db.archive_chart` (dicts `archive`, `archive_date`, `gone`, champs de graphique) ; jamais une valeur non nulle écrasée par `None` ; purge au-delà de `STATS_RETENTION_MONTHS` ; lève `sqlite3.Error` |
| `get_archive_chart(nick, db_path=None)` | 1.0.140 — lignes figées dans la rétention : `[{archive, archive_date, duration, …, read_errors, gone}]` ; `[]` si aucune |
| `is_diff_pair_indexed(nick, a_old, a_new)` | Vérifie si une paire est indexée ; 1.0.176 : `None` sur une vraie erreur SQLite (marquée `[ERREUR]`, jamais `False` : la paire serait recalculée en double), `False` si la table est absente |
| `is_archive_snapshot_indexed(nick, archive)` | Vérifie si le snapshot est indexé. 1.0.200 : False si la base est absente, sans la table ou supprimée après l'ouverture (muet) ; **None** sur une vraie erreur SQLite (inconnu, avant : False) avec `[ERREUR] SQLite error (<base>): …` sur stderr (une fois par base et par processus) — `indexsnap` saute alors le snapshot (code 1, rien supprimé) |
| `_diff_stats_for_nick(nick, archives=None, conn=None)` | Stats de mouvement par archive (Report, ArchiveHistory, figeage) — comptes en fichiers ordinaires depuis 1.0.162, tailles par familles ; `archives` (1.0.140) restreint aux archives nouvelles données, `conn` : erreurs SQLite remontées ; 1.0.179 : DbModeError/DbKeyError/DbTamperError (et tout défaut) remontent aussi sans `conn` (avant : `{}` en silence) ; 1.0.211 : comptes par inode (seconds noms d'un lien physique écartés d'après le snapshot), clé `approx` (bool) par archive — vraie quand le résultat est incertain : snapshot nécessaire absent (ou nom absent d'un snapshot présent, version sans mode, nom principal qui ne mène à aucune version non `h` de la même archive) ET lien physique vu sur un chemin de la paire (snapshots de ses deux archives seulement), ou — snapshot d'une archive de la paire absent — vu dans un snapshot quelconque du nick (lu en direct), ou vu dans le nick avec des comptes contraires à `nfiles` (décisions 4 et 5, revue 88-3 rows 33 et 41) ; identité d'inode d'après `snapshot_file.link` ; corrections relues dans `diff_pair_hl` (gardées par l'Index, décision 6 ; empreinte : lignes réelles de la paire et génération des snapshots), calculées à la volée sinon (jamais écrites par un lecteur) ; `archives` : tout itérable, doublons ignorés |
| `store_excluded_diff_stats(nick, a_old, a_new, exclu, db_path)` | Stocke stats fichiers exclus d'une paire, dans une transaction à part — sans vérifier la paire : des exclus écrits sans leur paire sont retirés par l'Index suivant (`_drop_orphan_exclusions`, 1.0.201) ; préférer `store_diff_entries(…, exclu=…)` |
| `store_diff_entries(nick, a_old, a_new, a_new_date, entries, db_path=None, exclu=None)` | Écrit une paire et ses lignes (`INSERT OR IGNORE` de la paire d'abord : déjà présente -> rien réinséré) ; `exclu` (1.0.201) : exclus écrits dans la même transaction, seulement si la paire l'a été — préférer cet argument à `store_excluded_diff_stats` (transaction à part : exclu sans paire possible) ; `False` sur erreur SQLite |
| `store_excluded_snap_stats(nick, archive, count, size, db_path)` | Stocke stats fichiers exclus d'un snapshot |
| `_with_lock_retry(fn, max_wait=300)` | Exécute `fn()`, retente toutes les 2 s si `OperationalError: database is locked`, jusqu'à `max_wait` secondes |
| `set_priority_lock(nick)` | Pose le lock prioritaire de CE processus (`<…>-priority.lock.<pid>`, 1.0.145) — appelé par `backup`/`restore`/`prune`/`delbkp` |
| `clear_priority_lock(nick)` | Supprime le lock prioritaire de CE processus seulement (1.0.145 : ceux des autres porteurs restent) |
| `check_priority_lock(nick)` | `True` si un AUTRE processus prioritaire vivant tient le lock (jamais le sien ; porteur mort → fichier retiré ; ancien fichier unique encore lu) |
| `set_index_running_lock(nick)` | Pose le lock "Index actif" (écrasement, non exclusif) — `Index` utilise `acquire_index_running_lock` depuis 1.0.141 |
| `acquire_index_running_lock(nick, wait=0)` | 1.0.141 — prise exclusive (un seul Index par dépôt), réentrante pour le même processus ; verrou d'un PID mort retiré ; `wait` : attente maximale en secondes |
| `release_index_running_lock(nick)` / `index_running_owned(nick)` | 1.0.141 — relâche le verrou s'il est à ce processus / vrai s'il l'est (1.0.148 : faux pour un ancien fichier portant notre PID repris) |
| `acquire_index_paused_lock(nick)` / `release_index_paused_lock(nick)` / `check_index_paused(nick)` | 1.0.141 — marqueur exclusif de l'Index en pause (un seul en attente par dépôt) |

> 1.0.148 : tous les `check_*`/`acquire_*` de verrous à PID (prioritaire, `index-running`, `index-paused`, `report-running`) comptent comme mort un PID ≤ 0, hors plage, ou **repris** (processus démarré plus de 60 s après l'écriture du fichier) ; le fichier est alors retiré ou mis de côté.
| `clear_index_running_lock(nick)` | Supprime le lock "Index actif" |
| `check_index_running(nick)` | `True` si un Index vivant tient le running lock (stale → auto-supprimé ; 1.0.148 : un verrou plus ancien de plus de 60 s que le processus qui porte son PID compte comme mort, comme pour tous les verrous à PID) |
| `wait_index_idle(nick, timeout=120)` | Attend jusqu'à `timeout` s que `Index` libère ses verrous borg |
| `set_index_pending_lock(nick)` | Pose le flag de reprise — appelé par `Index` quand interrompu par priorité (`set_pending=True`) |
| `clear_index_pending_lock(nick)` | Supprime le flag de reprise |
| `check_index_pending_lock(nick)` | `True` si un `Index` interrompu attend d'être repris |

> ⚠️ **Changement cassant (1.0.139)** : `store_archive_stats(...)` n'accepte plus `changed_during_backup=` / `read_errors=` (`TypeError`) — ces mesures passent par `store_archive_measure(...)` dans `history.db`. Les fonctions `bkp_status`/`repo_stats` (`store_bkp_status_*`, `list_pending_bkp_status*`, `claim_bkp_status*`, `bkp_running`, `bkp_running_state` (1.0.145), `get_running_bkp_status`, `store_repo_stats`, `get_repo_stats`) visent désormais la `history.db` du nick par défaut ; un `db_path` explicite doit être un chemin de `history.db`.

> 1.0.231 : `store_repo_stats(nick, op, unique_csize, total_size, total_csize, db_path=None, before_unique_csize=None)` — `before_unique_csize` : mesure du dépôt avant `borg prune` (ligne `op='prune'`), `None` = inconnu ; chaque ligne de `rows` (et `baseline`) de `repo_history(nick, as_json=True)` porte le champ `before_unique_csize` (`null` si inconnu ou `history.db` d'avant).
> 1.0.192 : `store_repo_stats(...)` purge toujours les mesures d'avant `STATS_RETENTION_MONTHS`, sauf la plus récente d'entre elles (une par nick) — `repo_history(nick, as_json=True)` l'imprime à part sur stdout (JSON, clé `baseline`, `null` si aucune ; jamais dans `rows`) et rend `None` (rien de retourné).
