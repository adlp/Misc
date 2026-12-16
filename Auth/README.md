# Auth

Deux commandes pour l'API Authentik, avec le même fichier de configuration `~/.authentikrc` :

- `last-authentik` : connexions à la manière de `last` (et `lastb` par `--failed`), ou événements bruts (`-a`/`-A`) ;
- `authentik-ctl` : sessions, révocation, désactivation/réactivation de comptes et événements, en sous-commandes (voir plus bas).

## last-authentik

Script Python 3 qui liste les connexions à Authentik (événements `login`, appariés avec les `logout`) au plus près de la commande `last`, les échecs de connexion comme `lastb` (`--failed`, ou mêlés aux connexions par `--with-failed`), un regroupement par utilisateur (`--group`), ou les événements bruts (`-a`/`-A`, affichage de la version 2). Les sessions et la révocation sont dans `authentik-ctl` (les anciennes options `-S`/`--sessions`, `--revoke`/`--revoke-user` et `-y`/`--yes` sont refusées avec un renvoi, code 2 ; de même tout argument positionnel qui a la forme canonique d'un uuid (8-4-4-4-12 chiffres hexadécimaux avec tirets ; `{…}`, `urn:uuid:…` et les 32 chiffres sans tirets sont des noms d'utilisateur), p. ex. l'ancien `-R UUID` : `-R` est désormais `--nohostname`, l'uuid serait pris pour un nom d'utilisateur).

### Installation

Les commandes chargent `authentik_common.py` (module commun) : il doit rester **dans le même répertoire que les scripts** dans le dépôt. Installer par liens symboliques vers le dépôt, jamais en copiant un script seul (le module est cherché à côté du chemin réel du script) :

```bash
ln -s <dépôt>/Auth/last-authentik /usr/local/bin/last-authentik
ln -s <dépôt>/Auth/authentik-ctl  /usr/local/bin/authentik-ctl
```

Dépendances : Python 3.10+, `requests` ; `sentry_sdk` seulement si un `dsn` est configuré (alors obligatoire : sans le module, message clair et code 4).

### Configuration

Fichier `~/.authentikrc` (INI, sans interpolation), section `[authentik]` par défaut (`-s` pour une autre). Exemple commenté, avec où créer le jeton API et les droits nécessaires : [`authentikrc.example`](authentikrc.example) (`cp authentikrc.example ~/.authentikrc && chmod 600 ~/.authentikrc`).

Droits du jeton : le jeton a ceux de son compte. Un compte **superutilisateur** est recommandé, et nécessaire pour voir les sessions de tous les comptes (`authentik-ctl sessions`, `revoke-user`, `disable-user`, les `still logged in` de `last-authentik`) : Authentik ne renvoie, à un compte non superutilisateur, que ses propres sessions (comportement rapporté, non vérifié sur une instance ; les permissions RBAC listées dans `authentikrc.example` peuvent ne pas suffire pour les sessions des autres comptes, à confirmer sur la vôtre). Pour un jeton dont `users/me/` indique `is_superuser` à faux, `authentik-ctl sessions`, `revoke-user` et `disable-user` avertissent une fois sur stderr (`jeton de USER non superutilisateur : …liste possiblement incomplète`, code de sortie inchangé ; `disable-user` : au premier compte résolu) ; `last-authentik` n'avertit pas.

| Clé | Rôle |
|---|---|
| `url` | URL de base d'Authentik (ex. `https://auth.example.com`) |
| `token` | jeton API (Bearer) |
| `event_limit` | nombre maximum de lignes affichées par les listes d'événements (défaut 20, `0` = sans limite ; négatif : code 4) ; sans effet sur `authentik-ctl sessions` (aucune limite par défaut, `-l N` pour en fixer une) |
| `nouseractip` | exclusions `utilisateur:action:ip`, séparées par des virgules (`-C` pour les ignorer) ; appliquées par `last-authentik` (tous les modes) et `authentik-ctl events`, pas par `authentik-ctl sessions` |
| `hideuser` | lignes masquées `utilisateur%brand`, séparées par des virgules, sans casse (`--no-hide` pour les afficher) : `utilisateur` = le nom, `brand` = le brand **affiché** dans la colonne brand (`Default` pour « Default brand » ; sinon ce qui suit le premier espace du nom de brand : `Brand auth.example.com` s'écrit `auth.example.com` ; un nom sans espace est affiché entier), `None` pour un champ absent ; en mode `--failed`, l'utilisateur est le nom saisi. Une entrée sans `%` ne masque aucun événement (voir `authentik-ctl sessions`) |
| `timeout` | délai maximum d'une requête HTTP, en secondes (nombre fini > 0, défaut 30 ; `0`, négatif, `nan`, `inf` : code 4) |
| `page_size` | événements demandés par page (défaut 100, plafonné par le serveur ; `0` = taille par défaut du serveur ; négatif : code 4) |
| `query_event` | chemin de l'API events (défaut `/api/v3/events/events/`) |
| `query_authsess` | chemin de l'API des sessions authentifiées (défaut `/api/v3/core/authenticated_sessions/`) |
| `query_users` | chemin de l'API des utilisateurs, pour le nom et l'email d'une session (défaut `/api/v3/core/users/`) |
| `dsn` | DSN Sentry, optionnel — nécessite `sentry_sdk` (absent alors qu'un `dsn` est configuré : message clair, code 4) ; celui de la section `-s`, sinon celui de `[authentik]` ; un `dsn` invalide nomme la section d'où il vient réellement |

### Usage

```
last-authentik [-V] [--failed|--bad] [-W|--with-failed] [-G|--group] [-a ACTION] [-A ACTION] [-u USER] [-U USER] [-e EMAIL] [-E EMAIL]
               [-b BRAND] [-B BRAND] [-C] [-i ID] [--ip IP] [--exclude-ip IP] [-f] [-l|-n N|-N]
               [--since T] [-t|--until T] [--date-min AAAA-MM-JJ] [--date-max AAAA-MM-JJ]
               [-F] [--time-format notime|short|full|iso] [-R] [-w] [--no-hide] [-s SECTION] [USER…]
```

Trois modes :

| Mode | Déclenché par | Affiche |
|---|---|---|
| last (défaut) | — | connexions réussies (`login`), la plus récente d'abord, avec leur fin (`logout` apparié), `still logged in` ou `gone - no logout` |
| lastb | `--failed` (alias `--bad`) | échecs de connexion (`login_failed`), fin = début, durée `(00:00)` ; utilisateur = nom saisi (`context.username`), sinon `user.username` (un échec sur un nom inconnu, et tout échec en 2024.2, porte l'utilisateur anonyme dans `user`) |
| brut | `-a` ou `-A` | les événements, à l'ancien format brut de la version 2, avec toutes ses règles (inchangé) ; incompatible avec `--failed`, `-W`, `-G`, `-F`, `--time-format`, `-R`, `-w` (code 2) |

Deux options modifient le mode last ou lastb sans être un mode de plus : `-W`/`--with-failed` (échecs mêlés aux connexions) et `-G`/`--group` (une ligne par utilisateur), décrites après le format des lignes.

Options communes aux trois modes :

- Filtres (répétables, sans casse, sauf `-i` : l'id doit être identique) : `-u`/`-U` utilisateur, et les noms donnés en arguments (`last-authentik alice bob` = `-u alice -u bob`), `-e`/`-E` email (refusés avec `--failed`, code 2 : l'événement d'échec porte l'utilisateur anonyme ou le nom saisi, jamais l'email du compte), `-b`/`-B` brand, `-i` id d'événement, `--ip`/`--exclude-ip` IP cliente, comparée sous sa forme canonique (`2001:0db8::1` = `2001:db8::1`, `FE80::1%eth0` = `fe80::1%eth0` : adresse illisible, comparaison en texte sans casse) ; `--` termine les options, ce qui suit est un nom d'utilisateur même s'il ressemble à une option (`last-authentik -- -x`, aussi sous Python 3.10/3.11) ; exclusions `nouseractip` de la configuration (`-C` pour les ignorer). `None` désigne un champ absent (utilisateur, IP, brand).
- `-l N` ou `-n N` : nombre maximum de lignes affichées (`0` = sans limite, remplace `event_limit`) ; la lecture s'arrête juste après la N-ième ligne affichée (aucune page lue pour rien, avec ou sans filtre, dans les trois modes) ; une limite négative est refusée (code 2), car elle n'afficherait rien sans le dire. `-N` (N chiffres, ex. `-5`) est équivalent à `-n N`, comme `last -5` (aussi collé à des options sans valeur : `-R5` = `-R -n 5`, `-5R`, `-F5`, `-wR5`, comme `last` ; les chiffres d'une même grappe se **concatènent** en un seul nombre (ce n'est pas une addition), `-1R2` = 12, comme `last` ; écart : `last` accumule aussi les chiffres de plusieurs arguments (`last -3 -5` = 35, `last -2 -R3` = 23), alors que `last-authentik` traite chaque `-N` ou grappe à part et **le dernier l'emporte** (`-3 -5` = 5, `-2 -R3` = 3, `-n 3 -n 5` = 5 comme `last -n 3 -n 5`) ; pas pour une option qui prend une valeur ou `-V`/`-h` : `-u5`, `-V5` inchangés) : conversion de la ligne de commande avant l'analyse des options, seulement pour un `-N` en position d'option (pas la valeur d'une autre option, ex. `-u -5` ou `-n -2`, ni ce qui suit `--`) ; le dernier de `-N`/`-n`/`-l` l'emporte.
- `--since T` et `--until T` (forme courte de `--until` : `-t T` ; `--since` n'a pas de forme courte, `-s` reste la section) : bornes incluses, à la **seconde** près comme `last` (l'événement est comparé tronqué à la seconde : `-t '2026-12-15 10:00:00'` garde un événement de 10:00:00,5), en **heure locale**. `T` : `AAAA-MM-JJ` (= **minuit local** au début de ce jour : `--until 2026-12-15` exclut donc les événements de ce jour après 00:00, alors que `--date-max` prend le jour entier), `AAAA-MM-JJ hh:mm`, `AAAA-MM-JJ hh:mm:ss`, `AAAAMMJJhhmmss` (14 chiffres ; seconde 60 et 61 acceptées comme `last`, qui les normalise : `2026-12-15 10:00:60` = 10:01:00 ; 62 refusée), `hh:mm` et `hh:mm:ss` (aujourd'hui, heure locale ; secondes à 00 sans elles ; un ou deux chiffres par champ, `9:30` comme `09:30`, comme `last` ; heure ≤ 23, minute ≤ 59, seconde ≤ 61, `9:30:60` = 09:31:00), `today`, `yesterday` et `tomorrow` (minuit local), `now`, ou relatif `-N`/`+N` suivi d'une unité parmi `us`, `usec` (microsecondes), `ms`, `msec` (millisecondes), `s`, `sec`, `second`, `seconds`, `m`, `min`, `mins`, `minute`, `minutes`, `h`, `hr`, `hour`, `hours`, `d`, `day`, `days`, `w`, `week`, `weeks`, `month`, `months`, `y`, `year`, `years` (`m` = minutes, comme `last` ; mois et an en durées fixes de `last` : 30,44 jours et 365,25 jours ; ex. `--since -30s`, `--since -5m`, `--since -2days`, `-t -3hours`, `--since '-2 days'` : une espace entre le nombre et l'unité est tolérée ; durées enchaînées comme `last`, à mettre entre guillemets si elles contiennent des espaces : `--since '-1h 30min'`, `--since -1h30min`, `-t '+2d 3h'`, un seul signe en tête pour toute la somme ; un nombre sans unité est refusé, comme le `last` d'util-linux 2.37.2 (`last -s -300` : `invalid time value`) ; `--since -300`, `--since '-1h 30'` : code 2). Forme invalide ou hors des bornes des dates (p. ex. `+99999999days`, `25:00`) : code 2. Un instant local (forme absolue, `hh:mm`, `today`…) est converti comme `last` (`mktime`) : à un changement d'heure, une heure inexistante (`2026-03-29 02:30` à Paris) ou ambiguë est résolue comme `last`, et non comme le `datetime` de Python. Une date qui, convertie, sort de l'intervalle représentable (à un jour près des années 1 et 9999 : `9999-12-31 23:59:59`, `0001-01-01`, quel que soit le fuseau) donne `instant hors bornes`, code 2. Une valeur relative commençant par `-` (`--since -2days`) est recollée à son option avant l'analyse (sinon argparse la prendrait pour une option), aussi pour une abréviation sans ambiguïté (`--sin -2days`, `--unt -1days`) et pour `-t` en fin de grappe d'options sans valeur (`-Ft -2days`, `-Rt -2days`).
- `--date-min`/`--date-max` : bornes incluses, comparées à la date **UTC** de l'événement (inchangé ; espaces autour de `created` ignorés, comme pour `--since`/`--until`).
- `-f` : l'événement complet en JSON après sa ligne.
- `hideuser` appliqué par défaut (entrée `utilisateur%brand` : cet utilisateur est masqué sur ce brand, brand tel qu'affiché) ; `--no-hide` le désactive.
- `-V` : version (sans lire la configuration).

### Format des lignes (modes last et lastb)

Comme `last` (util-linux), heures en heure locale :

```
alice    auth.example 10.0.0.1         Tue Dec 15 10:00 - 10:30  (00:30)
alice    other.exampl 10.0.0.9         Tue Dec 15 12:00   still logged in
carol    Default      10.0.0.3         Tue Dec 15 07:00    gone - no logout
alice    Default      10.0.0.5         Sat Dec 12 23:00 - 00:00 (2+01:00)

authentik begins Tue Dec  1 09:17:52 2026
```

- colonnes : utilisateur (8 caractères ; **en minuscules** dans les trois modes de `last-authentik` et dans `authentik-ctl events`, même si le nom saisi ou stocké a des majuscules — `last` garde la casse ; `authentik-ctl sessions` affiche le nom tel que le serveur le donne), brand à la place du terminal (12 ; `Default` pour « Default brand », sinon ce qui suit le premier espace du nom de brand ; un nom sans espace est affiché entier, `None` si le brand est absent), IP cliente (16), début, fin, durée `(HH:MM)` ou `(J+HH:MM)` ;
- `-w`/`--fullnames` : utilisateur et IP non tronqués ; `-R`/`--nohostname` : sans la colonne IP ;
- `--time-format` : `short` (défaut : `Tue Dec 15 10:00 - 10:30`), `full` (= `-F`/`--fulltimes` : `Tue Dec 15 10:00:00 2026 - Tue Dec 15 10:30:00 2026`), `iso` (`2026-12-15T10:00:00+01:00`), `notime` (sans colonnes d'heure, durée seule, sans pied de page) ;
- pied de page : ligne vide puis `authentik begins <date du plus ancien événement du serveur>` (deux requêtes `page_size=1`, la seconde sur la dernière page ; absent si le serveur ne donne pas le nombre d'événements ou refuse). C'est le début de l'historique du serveur, indépendant de `-n` et des filtres, comme `wtmp begins` de `last` (début du fichier). Erreur réseau sur ces requêtes (la liste est déjà affichée) : pied omis, avertissement d'une ligne sur stderr (`authentik begins : <hôte>:<port> <cause> (pied de page), pied omis`), code de sortie inchangé (0) ; l'exception est transmise à Sentry si un `dsn` est configuré.

### Échecs mêlés : `-W` / `--with-failed`

Mode last, avec les échecs de connexion (`login_failed`) dans le **même flux chronologique** (du plus récent au plus ancien) : une seule pagination (`actions=login&actions=logout&actions=login_failed`), pas deux lectures.

```
  alice    other.exampl 10.0.0.9         Tue Dec 15 12:00   still logged in
! mallory  auth.example 10.0.0.77        Tue Dec 15 11:40 - 11:40  (00:00)
  alice    auth.example 10.0.0.1         Tue Dec 15 10:00 - 10:30  (00:30)
! alice    auth.example 10.0.0.66        Tue Dec 15 07:30 - 07:30  (00:00)
```

- une ligne d'échec est exactement la ligne de `--failed` (mêmes colonnes, `-F`, `--time-format`, `-R`, `-w` ; utilisateur = nom saisi), précédée de `! ` ; une ligne de connexion est la ligne du mode last précédée de deux espaces (alignement). Sans `-W`, la sortie est inchangée. Avec `-f`, le JSON de l'événement suit sa ligne, sans préfixe ;
- les filtres s'appliquent à chaque type comme dans son mode (`-u`, `-b`, `--ip` canonique, `--since`, `--until` à la seconde, `--date-min`/`--date-max`, `hideuser`, `nouseractip`…) ; `-n N` = N lignes au total (connexions et échecs), la lecture s'arrêtant juste après la N-ième ; le pied `authentik begins …` est celui du mode last ;
- `-e`/`-E` (email) : acceptés, contrairement à `--failed`, car les lignes de connexion ont un email ; un échec n'en a jamais (l'événement porte l'utilisateur anonyme ou le nom saisi, pas le compte : il est toujours vu sans email), donc `-e X` ne garde que des connexions et `-E X` laisse passer tous les échecs ;
- les échecs ne sont ni appariés ni liés aux sessions : l'appariement et les `still logged in` des connexions sont ceux du mode last, que les échecs soient là ou non ;
- un échec dont `created` est illisible est affiché en ligne sans heure (comme `--failed`), sauf avec `--since`/`--until` qui l'écartent ;
- incompatible avec `--failed` (code 2) et avec `-a`/`-A` (code 2).

### Regroupement par utilisateur : `-G` / `--group`

Une ligne par utilisateur (nom affiché, en minuscules ; pour un échec, le nom saisi) :

```
$ last-authentik --with-failed --group
alice     ok 5  ko 2  Sat Dec 12 23:00 - Tue Dec 15 12:00  ip 4
mallory   ok 0  ko 3  Tue Dec 15 10:45 - Tue Dec 15 11:40  ip 2
bob       ok 3  ko 1  Sun Dec 13 11:00 - Tue Dec 15 08:00  ip 1
dave      ok 1  ko 0  Mon Dec 14 13:00 - Mon Dec 14 13:00  ip 1

authentik begins Tue Dec  1 09:17:52 2026
```

- `ok N` : connexions réussies (un `login` = une connexion ; pas d'appariement, **aucune lecture des sessions** ni des utilisateurs) ; `ko N` : échecs ; les deux sont toujours comptés séparément. Types comptés : `--group` seul = réussies (colonne `ok` seule) ; `--failed --group` = échecs (colonne `ko` seule) ; `--with-failed --group` = les deux ;
- puis le premier et le dernier instant vus (format de `-F`/`--time-format` ; `notime` : sans ces colonnes ; `-` pour un utilisateur dont aucun événement n'a d'heure lisible, ce qui n'arrive que pour des échecs) et `ip N` : nombre d'adresses IP distinctes (forme canonique ; hors `None` ; `-R` supprime cette colonne) ;
- tri par dernier instant vu, le plus récent d'abord (à égalité, par nom) ; colonne du nom aussi large que le plus long nom (jamais tronqué : une troncature à 8 caractères confondrait des utilisateurs ; `-w` est donc accepté sans effet), nombres alignés à droite ;
- les limites sont respectées : temporelles (`--since`, `--until`/`-t` à la seconde, `--date-min`, `--date-max`) et en nombre : `-n N` (ou `event_limit` ; `0` = sans limite) borne les N derniers **événements** retenus après filtres, connexions et échecs confondus, avant le regroupement, comme `last -n N | uniq -c` (pas N utilisateurs) ; la lecture s'arrête juste après le N-ième ;
- mêmes filtres que les modes respectifs (`-u`, `-b`, `--ip`, `hideuser`, `nouseractip`… ; `-e`/`-E` : voir `-W`, refusés avec `--failed`) ; pied `authentik begins …` conservé ;
- refusé avec `-f`/`--full` (JSON complet d'un événement : sans objet pour un regroupement, il n'y a pas de sortie JSON) et avec `-a`/`-A` : code 2.

### Appariement login/logout (mode last) — approximatif

Authentik n'a pas d'identifiant de session commun aux événements `login` et `logout` : l'appariement est déduit. Les événements arrivent du plus récent au plus ancien ; clé = (nom d'utilisateur exact — casse comprise : `Zed` et `zed` ne sont pas confondus —, IP cliente, brand) : le brand joue le rôle du tty de `last`, un `logout` sur un brand ne ferme pas un `login` d'un autre brand (`None` = brand absent, une clé comme une autre). Un `logout` est mis en attente sur sa clé ; un `login` prend le plus ancien des `logout` en attente de sa clé (le plus proche après lui), qui devient sa fin. Un `logout` ne sert qu'une fois ; un `logout` sans `login` est ignoré.

Un `login` sans `logout` est `still logged in` si son utilisateur a des sessions authentifiées actives (non expirées), sinon `gone - no logout` :

- les `login` non appariés d'un utilisateur sont examinés du plus récent au plus ancien ; chacun doit trouver une session active pas encore attribuée dont la dernière utilisation (`last_used`) est postérieure ou égale à l'heure du `login` (un `last_used` absent ou illisible compte comme postérieur). Une session n'est attribuée qu'une fois : il y a donc au plus autant de `still logged in` que de sessions actives, et un `login` récent dont la session a disparu (révoquée, supprimée sans `logout`) n'en occupe aucune : un `login` plus ancien peut encore la détenir ;
- sessions lues une seule fois, seulement si une ligne en a besoin ; les sessions sont rapprochées par pk : l'identité d'un utilisateur est son pk quand l'événement en porte un (un compte renommé, même pk, est une seule identité : ses anciens et nouveaux `login` se partagent ses sessions) ; un événement sans pk prend le pk que les événements déjà lus (plus récents) donnent à ce nom exact, s'il n'y en a qu'un, sinon il est reconnu par son nom exact lu sur `query_users` (casse comprise : `Zed` et `zed` sont deux utilisateurs) ; un événement sans nom ni pk n'a pas d'identité propre (`gone - no logout`) ; les `login` sans pk plus récents que le premier `login` avec pk du même nom ne forment pas une seconde identité : quand ce pk apparaît, le compteur déjà ouvert pour ce nom est repris par le pk (une session n'est jamais comptée deux fois ; les lignes déjà affichées ne changent pas, elles ne dépendent que des événements plus récents ; limite : un pk qui avait déjà son propre compteur, compte renommé, n'est pas fusionné) ;
- sessions illisibles (droits du jeton, HTTP ≠ 200) : avertissement unique sur stderr, toutes ces lignes en `gone - no logout`.

L'appariement porte sur **tous** les `login`/`logout` lus, avant les filtres d'affichage : une sortie filtrée (`-u`, `-b`, `--ip`, `--until`, `hideuser`…) est un sous-ensemble de la sortie complète, et la limite `-n` ne change aucune ligne affichée (elle ne coupe que des connexions plus anciennes).

Limites : plusieurs sessions simultanées d'un même utilisateur depuis la même IP et le même brand peuvent être appariées « en escalier » plutôt qu'à leur vraie fin ; une session expirée ou terminée sans `logout` (fermeture du navigateur, expiration) reste `gone - no logout` ; le compte `still logged in` ne distingue pas les IP (les sessions ne sont rapprochées des `login` que par utilisateur et par date) ; les `login` plus anciens que `--since`/`--date-min` ne sont pas lus.

### Préfiltrage côté serveur

Pour réduire le nombre d'appels, le script demande au serveur un premier tri, dont le résultat contient toujours celui du filtrage local (qui reste appliqué) :

- pages de `page_size` événements, tri `-created` ; un événement dont le `pk` a déjà été lu (page décalée par un événement créé pendant le parcours) est ignoré : il n'est ni affiché deux fois, ni compté dans la limite, ni apparié deux fois (mode last) ;
- mode last : `action=log` (sous-chaîne, toutes versions) et `actions=login&actions=logout` (versions récentes, ignoré par les anciennes) ; l'IP n'est **pas** transmise (les `login` d'autres IP comptent pour `still logged in`) ;
- mode lastb : `action=login_failed` ; une seule `--ip`, adresse valide : `client_ip` ;
- `--with-failed` : comme le mode last, avec `actions=login_failed` en plus ; `--group` : comme le mode lastb avec `--failed`, sinon `action=log` et `actions=login` (`login_failed` avec `--with-failed`), et, faute d'appariement, une seule `--ip` valide est transmise comme `client_ip` ;
- mode brut : un seul `-a` : `action` ; une seule `--ip`, adresse valide : `client_ip` ;
- `--ip` : jamais transmise si l'adresse porte une zone (`fe80::1%eth0`, que le serveur refuserait : HTTP 500) ; le filtrage local s'applique seul ;
- `--since` et `--date-min` : arrêt de la pagination au premier événement plus ancien.

Non transmis au serveur (filtrés localement seulement) : `-u`, `-b`, `-e`, `-i`, les exclusions, plusieurs `-a` ou `--ip`.

### Performances : connexion réutilisée, utilisateurs lus en lot

- **Une connexion par exécution.** Les requêtes d'une exécution partagent leurs connexions (keep-alive : une `requests.Session` par fil, fermée à la sortie du programme) au lieu d'ouvrir une connexion TCP (+ TLS) par requête. Rien d'autre ne change : mêmes en-têtes, même délai, aucun cookie mémorisé, aucune relance automatique sauf une : un `GET` dont la connexion réutilisée a été coupée sans réponse (serveur ou proxy qui l'a fermée entre-temps, `keepalive_timeout` dépassé) est refait une fois sur une connexion neuve, puis l'erreur réseau habituelle (code 3, `connexion coupée par le serveur`) si cela échoue encore. Un délai dépassé, un refus, une erreur DNS ou TLS ne sont jamais refaits, ni un `DELETE` ou un `PATCH` (relus ensuite pour savoir s'ils ont été appliqués).
- **Noms des utilisateurs lus en lot.** `authentik-ctl sessions` (`-G` compris) et le mode last de `last-authentik` (« still logged in », utilisateurs sans pk) n'ont que des pk à nommer. Avant d'afficher, ils lisent les utilisateurs nécessaires : d'abord la liste `query_users` (`page_size` de la section, `include_groups=false`, pages lues jusqu'à avoir trouvé tous les pk) quand l'annuaire est petit (`pagination.count` ≤ max(200, 4 × utilisateurs nécessaires)) ; sinon, et pour les pk que la liste ne contient pas, des lectures `users/<pk>/` individuelles, 8 à la fois. Moins de 3 utilisateurs : pas de liste, lectures individuelles. Liste refusée (HTTP ≠ 200, dont 401 et 403), non JSON ou de forme inattendue : lectures individuelles, comme avant ; l'avertissement « utilisateurs illisibles » garde sa règle (HTTP 401 ou 403 sur une lecture individuelle, une seule fois). Avec `-l N` (sans `--group`), les noms sont lus par tranches de max(N, 8) utilisateurs, pas tous d'un coup.
- Conséquences visibles : la sortie est la même, octet pour octet, mais elle ne commence qu'une fois les noms lus ; une erreur réseau ou Ctrl-C pendant cette lecture ne laisse donc aucune ligne déjà affichée (erreur : même message, code 3 ; Ctrl-C : `Interrompu.`, code 130, sans attendre les lectures en cours).

### Codes de sortie

| Code | Sens |
|---|---|
| 0 | succès |
| 1 | `authentik-ctl` seulement. `revoke` : au moins une session non révoquée (introuvable, lecture impossible — HTTP ≠ 200 ou non JSON à la lecture de la session, ce n'est pas un code 5 —, non confirmée, refusée) ; `revoke-user` : au moins une session non révoquée (non confirmée, refusée, uuid de session invalide renvoyé par le serveur) ou un argument non résolu (introuvable, ambigu, recherche impossible) ou des sessions restantes non vérifiables (filet final : sessions illisibles) ; `disable-user`/`enable-user` : au moins un compte en échec (introuvable, ambigu, refusé, non confirmé, refusé par le serveur, sessions restantes non révoquées ou non vérifiables) ; les quatre : Ctrl-C pendant la confirmation (`Interrompu : rien d'autre n'est révoqué.` / `…modifié.`) ou pendant une requête (voir « Pannes et interruptions ») |
| 2 | option invalide (argparse : valeur illisible, instant invalide ou hors bornes, limite négative, sans sous-commande…), options incompatibles (dont `-e`/`-E` avec `--failed` ; `--with-failed` avec `--failed`, `-a`/`-A` ; `--group` avec `-a`/`-A`, `-f` ; `authentik-ctl sessions -G` avec `-f`), option ou uuid déplacés dans `authentik-ctl` (voir plus haut), `revoke`/`revoke-user`/`disable-user`/`enable-user` hors terminal sans `-y`, uuid de session invalide donné à `revoke` |
| 3 | erreur réseau (connexion, délai dépassé ; sauf sur le pied de page de `last-authentik` : avertissement seul, voir « Format des lignes »), en une ligne lisible `Erreur réseau : <hôte>:<port> <cause> (<étape>)` (voir « Pannes et interruptions ») ; pour `revoke`, `revoke-user`, `disable-user`, `enable-user`, avec l'état de l'élément en cours et la liste des éléments non traités (voir « Pannes et interruptions ») |
| 4 | configuration : fichier `~/.authentikrc` absent ou illisible (droits, répertoire : `Fichier de configuration illisible … : <erreur>`), de syntaxe invalide (option ou section en double, ligne sans `=`, pas d'en-tête de section, encodage), section absente, `url` ou `token` absent ou vide, `url` sans `http://` ou `https://`, `token` contenant un espace, un retour à la ligne ou un caractère hors latin-1 (le jeton n'est jamais répété dans le message), valeur invalide d'une clé numérique (`timeout` : nombre fini > 0 ; `page_size` : entier ≥ 0 ; `event_limit` : entier ≥ 0 ; valeur vide ou illisible) ou `dsn` invalide : message sur stderr (section, clé, valeur), sans trace ; `dsn` configuré mais `sentry_sdk` non installé |
| 5 | réponse HTTP en erreur (≠ 200), non JSON ou de forme inattendue (voir « Pannes et interruptions ») (sauf sessions du mode last et pied de page : avertissement ou rien ; erreur réseau sur le pied de page : avertissement, code inchangé) |
| 130 | Ctrl-C pendant une liste (`sessions`, `events`, `last-authentik`) : `Interrompu.` sur stderr, sans trace (pour `revoke`, `revoke-user`, `disable-user`, `enable-user` : code 1, voir leur description) |

Sortie dans un tube fermé (`last-authentik … | head`, `authentik-ctl sessions | head`, `authentik-ctl events | head`) : fin silencieuse comme les outils Unix (SIGPIPE à son action par défaut, code 141 vu du shell), sans trace Python. Pendant une requête réseau, SIGPIPE reste ignoré : une connexion coupée par le serveur est une erreur réseau (code 3). Les commandes qui modifient (`revoke`, `revoke-user`, `disable-user`, `enable-user`) ne s'arrêtent jamais pour une sortie coupée : SIGPIPE reste ignoré, la sortie standard devient muette (les écritures suivantes sont avalées, sans message ni erreur à la fermeture), de même la sortie d'erreur quand elle est coupée ou pleine (`2>&1 | head -1`, `2>/dev/full` : le descripteur 2 est redirigé vers /dev/null à la première erreur d'écriture), le travail va jusqu'au bout et le code de sortie est celui du travail (0, 1, 3…) : `authentik-ctl revoke-user A B C -y | head -1` révoque tout et rend 0 (`${PIPESTATUS[0]}`), `authentik-ctl revoke-user A B C -y 2>&1 | head -1` aussi. Les listes (`sessions`, `events`) ne sont pas concernées (fin silencieuse sur SIGPIPE).

## authentik-ctl

Sessions authentifiées, révocation, désactivation/réactivation de comptes et événements, en sous-commandes. Même configuration que `last-authentik` (section `-s`, clés `url`, `token`, `event_limit`, `nouseractip` (pour `events`, `-C` l'ignore), `hideuser`, `page_size`, `timeout`, `query_*`, `dsn` : voir plus haut) ; même installation (module à côté du script).

```
authentik-ctl [-V] [-s SECTION] [--no-hide] COMMANDE [options]
  sessions     [-u USER] [-U USER] [-e EMAIL] [-E EMAIL] [--ip IP] [--exclude-ip IP] [-l|-n N] [-f]
               [--expired] [-G user|ip]
  revoke       UUID… [-y] [-f]
  revoke-user  USER… [-y] [-f]
  disable-user USER… [-y] [-f]    (alias kick-ban)
  enable-user  USER… [-y] [-f]    (alias unban)
  events       [-a ACTION] [-A ACTION] [-u USER] [-U USER] [-e EMAIL] [-E EMAIL] [-b BRAND] [-B BRAND] [-C] [-i ID]
               [--ip IP] [--exclude-ip IP] [-f] [-l N] [--date-min AAAA-MM-JJ] [--date-max AAAA-MM-JJ]
```

- Les options globales `-s`, `-V` et `--no-hide` s'écrivent avant ou après la sous-commande. Sans sous-commande : aide, code 2. `-V` ne lit pas la configuration.
- `sessions` : l'ancien `last-authentik -S` (même ligne, même tri). **Toutes** les sessions actives sont listées, sans limite par défaut (`event_limit` ne s'applique plus à `sessions`, seulement aux listes d'événements) ; `-l N` (alias `-n`) limite à N lignes (`-l 0` = sans limite ; limite négative : code 2). Seules les sessions **actives** (non expirées) sont listées, avec le même critère que le décompte de `disable-user` (expiration absente ou illisible : active) ; `--expired` ajoute les expirées. `-G user` ou `-G ip` (`--group`) remplace les lignes par un tableau aligné, une ligne par utilisateur ou par IP, avec un en-tête : nombre de sessions, dernière utilisation la plus récente, expiration la plus lointaine (expirations illisibles ou absentes ignorées), puis pour `user` le nombre d'IP distinctes, pour `ip` le nombre d'utilisateurs distincts et leurs noms s'ils sont trois au plus (sinon `N utilisateurs`). Tri : dernière utilisation la plus récente d'abord. Les IP sont regroupées sur leur forme canonique (`2001:0db8::1` et `2001:db8::1` : un seul groupe), affichée sous la forme du serveur pour la session la plus récente ; un utilisateur est identifié par son pk. Les filtres, `hideuser` et `--expired` s'appliquent avant le regroupement ; `-l N` limite alors à N **groupes** ; `-f` avec `-G` : code 2 (une ligne par groupe, pas de JSON).
- `revoke UUID…` : l'ancien `-R` ; `revoke-user USER…` : l'ancien `--revoke-user`. Confirmation `[o/N]` par session (`revoke`) ou par utilisateur (`revoke-user`), `-y` obligatoire hors terminal, y compris entrée standard fermée (code 2) ; la question est écrite sur stdout si c'est un terminal, sinon sur stderr (elle reste visible quand stdout est redirigé : `revoke … > fichier`, `| tee`), la réponse est lue sur stdin ; Ctrl-C pendant une confirmation de `revoke` ou `revoke-user` : `Interrompu : rien d'autre n'est révoqué.`, puis l'élément en cours (`non révoquée` / `N session(s) non révoquée(s)`) et `Non traitées : …` / `Non traités : …`. Sessions introuvables, non confirmées ou refusées : code 1 ; `revoke-user` : argument introuvable, ambigu ou recherche impossible : message sur stderr, code 1 ; utilisateur résolu sans session : pas un échec.
- `disable-user USER…` / `enable-user USER…` (alias `kick-ban` / `unban`) : désactive / réactive des comptes (voir plus bas). Mêmes options que `revoke-user` : `-y` (obligatoire hors terminal, code 2), `-f`.
- `events` : l'ancien affichage d'événements de `last-authentik` (tous les types d'action par défaut), mêmes filtres (`-a -A -u -U -e -E -b -B --ip --exclude-ip -i -C -f -l --date-min --date-max`) et mêmes règles de préfiltrage serveur, mais ni `--since`/`--until`, ni `-n` (seulement `-l`), ni noms d'utilisateur en arguments positionnels (`-u`).
- `hideuser` est appliqué par défaut aux listes (`sessions`, `events`), jamais à `revoke`, `revoke-user`, `disable-user` ni `enable-user` (cible explicite). Pour les événements, l'entrée `utilisateur%brand` masque cet utilisateur sur ce brand ; pour les sessions (qui n'ont pas de brand), seule la partie avant `%` compte (sans casse) et elle masque **toutes** les sessions de `utilisateur` ; une entrée sans `%` (`alice`) masque donc les sessions de `alice` mais aucun événement. `#pk` ne masque qu'une session affichée `#pk`, c'est-à-dire dont le compte est illisible (jeton sans droit de lecture des utilisateurs) : pour un compte lisible, utiliser son nom. `--no-hide` désactive le masquage de ces deux listes seulement ; sans effet (et sans erreur) sur les autres commandes.
- Codes de sortie : ceux de `last-authentik` (0, 2, 3, 4, 5, 130), plus 1 : voir la table des codes de sortie (sessions non révoquées, argument de `revoke-user` non résolu, compte en échec, Ctrl-C d'une révocation ou d'une désactivation).

Détails repris de l'ancien `last-authentik -S`/`-R`/`--revoke-user` :

- `sessions` (lignes) : les sessions actives que renvoie l'API (**expirées comprises** avec `--expired` ; la colonne « → expiration » les distingue) : utilisateur, dernière IP, dernière utilisation → expiration (UTC), navigateur/système, pays et ville (GeoIP du serveur), uuid. Le nom d'utilisateur est affiché tel que le serveur le donne (pas en minuscules). L'API ne donne que le pk de l'utilisateur : nom et email sont lus sur `query_users`, une fois par utilisateur, en lot (voir « Performances ») ; si le jeton ne peut pas lire les utilisateurs, la session s'affiche `#pk` (filtrable par `-u '#pk'`) ; avertissement unique seulement si le serveur refuse le jeton (HTTP 401 ou 403) : un compte seul illisible (404 d'un compte supprimé, autre erreur) s'affiche `#pk` sans avertissement. Le jeton ne voit que ses propres sessions s'il n'appartient pas à un administrateur : si `users/me/` (une requête de plus pour `sessions` et `revoke-user`, déjà lu pour `disable-user`) indique `is_superuser` à faux, avertissement unique sur stderr (`jeton de USER non superutilisateur : Authentik peut ne renvoyer que ses propres sessions ; liste possiblement incomplète`) pour `sessions`, `revoke-user` et `disable-user`, sans changer le code de sortie ; champ absent ou illisible : rien. Tous les filtres sont locaux.
- `revoke` : uuid validé et normalisé (toute forme que Python reconnaît comme uuid — `{…}`, sans tirets, majuscules — est acceptée et réécrite en minuscules à tirets ; toute autre chaîne : code 2 ; un `DELETE` qui répond 404 reste un échec : l'uuid est donné explicitement), un uuid donné deux fois n'est traité qu'une fois ; la session est lue et affichée avant la confirmation (introuvable : 404 ; HTTP ≠ 200 ou corps non JSON : `lecture impossible`, échec code 1, pas code 5), puis supprimée (`DELETE`) : l'utilisateur devra se reconnecter.
- `revoke-user` : chaque argument est résolu comme pour `disable-user` (voir « Résolution » plus bas : `#pk`, nom exact, sinon sans casse si un seul compte correspond ; plusieurs comptes ne différant que par la casse : refus, à préciser par `#pk`), puis ses sessions sont choisies par **pk** (champ `user` de la session), jamais par nom : `Zed` ne vise pas `ZED`. Toutes les sessions du compte sont prises, **expirées comprises** : la question `Révoquer ces N session(s) de USER ? [o/N]` les compte toutes (alors que `disable-user` ne compte que les sessions non expirées). Introuvable, ambigu ou recherche impossible (p. ex. jeton sans droit de lecture des utilisateurs) : échec sur stderr, code 1, rien n'est révoqué pour cet argument ; `#pk` n'exige pas la lecture du compte (sessions filtrées par pk) mais `users/<pk>/` en 404 = introuvable. Un même compte (même pk, p. ex. `bob` et `#2`) n'est traité qu'une fois. Une suppression par session (compatible 2024.2) ; la liste des sessions est dédoublonnée par uuid (une page décalée pendant la lecture ne fait pas traiter deux fois la même session) ; un `DELETE` qui répond 404 (session déjà supprimée) est un succès : `UUID : déjà supprimée`, comme dans le filet. Après les suppressions, le même filet que `disable-user` : les sessions sont relues et celles qui restent pour ce compte (non expirées, comme pour `disable-user`) sont révoquées (`USER : N session(s) restante(s) révoquée(s)`), sessions illisibles = échec ; refus de confirmation : toutes ses sessions comptent comme non révoquées (code 1). Le filet ne retente pas une session dont le `DELETE` vient d'être refusé (un seul message, un seul échec). En interactif, la liste des sessions est relue avant l'utilisateur suivant quand une confirmation a eu lieu depuis la dernière lecture (la question peut attendre longtemps) ; avec `-y`, un seul instantané.

### disable-user / enable-user (kick-ban / unban)

`authentik-ctl disable-user USER…` désactive des comptes (`PATCH /api/v3/core/users/<pk>/` avec `{"is_active": false}`), `enable-user USER…` les réactive (`true`). Alias : `kick-ban` = `disable-user` (bloque le compte et coupe toutes ses sessions en une commande), `unban` = `enable-user`. `USER` : nom d'utilisateur ou `#pk` ; un même compte (même pk, p. ex. `bob` et `#2`) n'est traité qu'une fois ; `Zed` et `ZED` sont deux arguments distincts, chacun résolu (exact d'abord) ; `hideuser` n'est pas appliqué. Le jeton doit pouvoir modifier les utilisateurs.

Résolution (commune à `disable-user`, `enable-user` et `revoke-user`) : `#pk` lit `users/<pk>/` ; un nom est cherché par le filtre `username` du serveur (égalité ; la casse n'est pas garantie selon la version d'Authentik), puis par `search` dès que cette première réponse ne contient aucun compte qui corresponde (exactement ou sans casse), même si elle n'est pas vide ; dans les résultats, l'égalité exacte l'emporte, sinon l'égalité sans casse. Plusieurs comptes ne différant que par la casse : refus, à préciser par `#pk`. Un argument commençant par `#` est toujours un pk (un nom d'utilisateur commençant par `#` se vise par son pk) ; un nom commençant par `-` se donne après `--`. Les commandes « à relancer » affichées après un arrêt sont copiables telles quelles : `authentik-ctl [-s SECTION] COMMANDE -y -- ARGUMENT…` (section reprise quand ce n'est pas `authentik`, arguments protégés pour le shell). Introuvable : message sur stderr, échec.

`disable-user`, pour chaque compte :

1. refus si c'est le compte du jeton (pk de `users/me/`, lu une seule fois ; réponse `{"user": {...}}`, un objet utilisateur direct est accepté aussi) : rien n'est envoyé, échec. Si `users/me/` est illisible : avertissement unique et refus de chaque compte (impossible d'exclure le compte du jeton), échec ;
2. ligne `username  name  email  actif|inactif  [superutilisateur]  sessions: N  (pk)` (N = sessions authentifiées **non expirées** du compte, lues une fois ; `?` si illisibles ; `revoke-user`, lui, compte aussi les expirées) ; `-f` : JSON du compte ;
3. déjà inactif : `déjà désactivé`, pas un échec ; sinon confirmation `Désactiver USER (N session(s) révoquée(s)) ? [o/N]` (sauf `-y`) puis `PATCH` ; refus du serveur (HTTP ≠ 200, p. ex. 400 pour un compte de service interne) : échec ;
4. filet : les sessions sont relues et celles qui restent pour ce compte sont révoquées une à une (`DELETE`), avec `USER : N session(s) restante(s) révoquée(s)` ; sessions illisibles : échec (l'absence de session n'est pas prouvée). Un `DELETE` qui répond 404 (session déjà supprimée par le serveur entre la relecture et la suppression) est un succès : `UUID : déjà supprimée`, non compté parmi les sessions révoquées (`revoke-user` fait de même ; seul `revoke UUID`, uuid explicite, garde le 404 comme échec). Étape faite aussi pour un compte déjà inactif, sans question (le compte est déjà bloqué : couper ses sessions restantes est le but).

`enable-user` : même résolution, pas de garde « compte du jeton », pas de sessions ; déjà actif : `déjà actif`, pas un échec ; sinon confirmation `Réactiver USER ? [o/N]` puis `PATCH`.

Pannes et interruptions :

- messages d'erreur réseau (tous les outils, tous les endroits où une erreur réseau s'affiche) : une ligne `Erreur réseau : <hôte>:<port> <cause> (<étape>)`, sans l'URL complète ni ses paramètres ; la cause est tirée de la chaîne d'exceptions : `nom introuvable (DNS)`, `connexion refusée`, `pas de route vers l'hôte`, `réseau injoignable`, `délai de connexion dépassé (timeout N s)`, `pas de réponse dans le délai (N s)`, `connexion coupée par le serveur`, `erreur TLS : …` (certificat auto-signé non reconnu, nom du certificat qui ne correspond pas, autorité inconnue, certificat expiré, serveur qui ne parle pas TLS), `erreur du proxy : …`, sinon le texte de la cause la plus profonde (120 caractères au plus). L'étape dit ce qui était en cours (`lecture des sessions`, `lecture des événements`, `lecture d'un utilisateur`, `lecture de l'utilisateur` (cible `#pk`), `recherche d'utilisateur`, `lecture de la session`, `lecture du compte du jeton`, `suppression de session`, `modification du compte`, et `pied de page` pour `last-authentik`). Exemple : `Erreur réseau : auth.example:443 connexion refusée (lecture des sessions)`. Dans `UUID : erreur réseau pendant l'envoi (…) : relecture de la session`, la parenthèse porte la même description sans l'étape. Le code de sortie (3) et la capture Sentry (exception brute) sont inchangés ;
- erreur réseau (délai dépassé…) sur le `PATCH` : le compte est relu ; s'il est dans l'état voulu, c'est fait (`désactivé (vérifié après l'erreur réseau)`, filet compris) ; s'il est resté dans l'ancien état, échec pour ce compte et on passe au suivant ; s'il est illisible, arrêt en code 3 ;
- `revoke UUID…` et `revoke-user USER…` : erreur réseau (délai dépassé…) sur le `DELETE` : la session est relue (`GET <uuid>/`) ; 404 = supprimée, c'est fait (`UUID : révoquée (vérifié après l'erreur réseau)`) ; 200 = non supprimée, échec pour cette session (`non révoquée (suppression non appliquée)`) et on passe à la suivante ; illisible (réseau, autre statut) = arrêt en code 3 avec `état incertain` pour cette session, les sessions et arguments non traités listés (comme le Ctrl-C ci-dessous). Même vérification pour le filet de `disable-user` (illisible : `désactivé, mais vérification des sessions restantes interrompue`). Même vérification dans le filet de `revoke-user`, dont l'arrêt (Ctrl-C, code 3) dit `sessions révoquées, mais vérification des sessions restantes interrompue` seulement s'il n'y a eu aucun échec (sinon `N échec(s), mais vérification …`) et nomme la session dont le `DELETE` était en vol (`état incertain pour la session UUID`). Erreur réseau sur une lecture (session, liste des sessions, résolution d'un utilisateur) avant toute suppression de l'élément en cours : code 3, `non révoquée` / `non traité` et les éléments non traités listés ;
- `revoke UUID…` et `revoke-user USER…` : Ctrl-C hors confirmation (pendant une lecture, une résolution ou un `DELETE`) : `Interrompu.`, état de l'élément en cours (`non révoquée` / `non traité`, ou `état incertain` si le `DELETE` était parti, avec la commande à relancer pour `revoke`), sessions et arguments non traités listés, code 1 (comme le Ctrl-C de la confirmation) ;
- arrêt (Ctrl-C, code 1 ; erreur réseau, code 3) : message sur l'état du compte en cours — `non modifié` (rien n'était parti), `état incertain` (`PATCH` envoyé, sans réponse), ou `désactivé, mais vérification des sessions restantes interrompue` (`disable-user` seulement) — avec, pour les deux derniers états, la commande à relancer (`… -y` : relance sans risque, un compte déjà désactivé ne passe que par le filet), puis la liste `Non traités : …` ;
- réponse du serveur de forme inattendue (`results` présent mais pas une liste d'objets — `null` compris —, `pagination` présente et non vide mais pas un objet, corps qui n'est pas un objet ; `results` ou `pagination` absents ou vides sont acceptés, comme une page vide) : utilisateurs → `recherche impossible`, échec ; sessions → illisibles (comme un refus) ; pour `sessions` et `revoke-user`, code 5 au lieu d'une trace Python ; pour `last-authentik`, sessions illisibles (avertissement, `gone - no logout`).
- événements (`events`, `last-authentik`) : page de forme inattendue → `Réponse inattendue (événements, page N)`, code 5 ; champ d'un type inattendu (nombre à la place d'un texte, `brand` qui n'est pas un objet…) → affiché converti en texte ; date `created` illisible → événement écarté par les filtres de date et d'instant (`--date-min`/`--date-max`, `--since`/`--until`) et par l'appariement du mode last ; sans de tels filtres, `events`/`-a` l'affichent tel quel et `--failed` l'affiche en ligne sans heure (utilisateur, brand, IP, valeur brute de `created`, avec `-w` sans troncature et `-R` sans la colonne IP) ; pied `authentik begins` absent si la réponse est inattendue.

Effet exact de la désactivation, tel que vérifié dans le source d'Authentik (`main` et 2024.2) :

- le compte est conservé (rien n'est supprimé) mais ne peut plus se connecter (`is_active` faux) ;
- le serveur supprime lui-même les sessions du compte (signal `post_save` en `main`, `partial_update` en 2024.2) ; le filet ci-dessus vérifie et complète ;
- les jetons OAuth/API déjà émis ne sont, à notre connaissance, **pas** révoqués (supprimés) par cette commande ; l'authentification Bearer de l'API refuse en revanche un compte inactif (source `authentik/api/authentication.py`, `main` et 2024.2), ce qui couvre les jetons d'API, pas forcément d'autres usages des jetons OAuth déjà émis (non vérifié) ;
- aucune protection côté serveur contre l'auto-désactivation : c'est la garde du compte du jeton qui l'empêche ;
- un compte de service interne est refusé par le serveur (HTTP 400).
