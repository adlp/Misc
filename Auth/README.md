# Auth

Deux commandes pour l'API Authentik, avec le même fichier de configuration `~/.authentikrc` :

- `last-authentik` : événements et sessions, à la manière de `last` ;
- `authentik-ctl` : sessions, révocation et événements, en sous-commandes (voir plus bas).

## last-authentik

Script Python 3 qui liste les événements (events) de l'API Authentik, à la manière de `last`, ou les sessions authentifiées (`-S`), et révoque une session (`-R`) ou toutes celles d'un utilisateur (`--revoke-user`).

### Installation

Les commandes chargent `authentik_common.py` (module commun) : il doit rester **dans le même répertoire que les scripts** dans le dépôt. Installer par liens symboliques vers le dépôt, jamais en copiant un script seul (le module est cherché à côté du chemin réel du script) :

```bash
ln -s <dépôt>/Auth/last-authentik /usr/local/bin/last-authentik
ln -s <dépôt>/Auth/authentik-ctl  /usr/local/bin/authentik-ctl
```

Dépendances : Python 3.10+, `requests` ; `sentry_sdk` seulement si un `dsn` est configuré.

### Configuration

Fichier `~/.authentikrc` (INI, sans interpolation), section `[authentik]` par défaut (`-s` pour une autre) :

| Clé | Rôle |
|---|---|
| `url` | URL de base d'Authentik (ex. `https://auth.example.com`) |
| `token` | jeton API (Bearer) |
| `event_limit` | nombre maximum de lignes affichées (défaut 20, `0` = sans limite) |
| `nouseractip` | exclusions `utilisateur:action:ip`, séparées par des virgules (`-C` pour les ignorer) |
| `hideuser` | lignes masquées `utilisateur%brand`, séparées par des virgules |
| `timeout` | délai maximum d'une requête HTTP, en secondes (défaut 30) |
| `page_size` | événements demandés par page (défaut 100, plafonné par le serveur ; `0` = taille par défaut du serveur) |
| `query_event` | chemin de l'API events (défaut `/api/v3/events/events/`) |
| `query_authsess` | chemin de l'API des sessions authentifiées (défaut `/api/v3/core/authenticated_sessions/`) |
| `query_users` | chemin de l'API des utilisateurs, pour le nom et l'email d'une session (défaut `/api/v3/core/users/`) |
| `dsn` | DSN Sentry, optionnel — nécessite `sentry_sdk` ; celui de la section `-s`, sinon celui de `[authentik]` |

### Usage

```
last-authentik [-V] [-S] [-R UUID] [--revoke-user USER] [-y] [-a ACTION] [-A ACTION] [-u USER] [-U USER] [-e EMAIL] [-E EMAIL]
               [-b BRAND] [-B BRAND] [-C] [-i ID] [--ip IP] [--exclude-ip IP]
               [-f] [-l N] [--date-min AAAA-MM-JJ] [--date-max AAAA-MM-JJ] [-s SECTION]
```

Les options de filtre sont répétables. Comparaisons insensibles à la casse (options et clés `nouseractip`/`hideuser`, espaces autour des virgules ignorés) ; `None` désigne un champ absent (utilisateur, IP, brand). `-f` affiche l'événement complet en JSON. `--date-min`/`--date-max` : bornes incluses, comparées à la date UTC de l'événement. `-l N` limite le nombre de lignes (`-l 0` = sans limite, remplace `event_limit`). `-V` affiche la version.

### Sessions authentifiées (`-S`)

`-S` liste les sessions authentifiées, la plus récemment utilisée d'abord : utilisateur, dernière IP, dernière utilisation → expiration (UTC), navigateur/système, pays et ville (GeoIP du serveur), uuid de la session.

- Filtres acceptés : `-u`/`-U`, `-e`/`-E`, `--ip`/`--exclude-ip`, `-l` (même limite `event_limit`), `-f` (session complète en JSON). Les autres (`-a`, `-A`, `-b`, `-B`, `-C`, `-i`, `--date-min`, `--date-max`) sont refusés (code 2).
- L'API ne donne que le numéro (pk) de l'utilisateur : nom et email sont lus sur `query_users`, une fois par utilisateur. Si le jeton n'a pas le droit de lire les utilisateurs, la session s'affiche `#pk` (filtrable par `-u '#pk'`), avec un avertissement unique sur stderr.
- Le jeton ne voit que ses propres sessions s'il n'appartient pas à un administrateur.
- Tous les filtres sont locaux (les sessions sont peu nombreuses).

### Révocation (`-R`)

`-R UUID` (répétable, uuid tel qu'affiché par `-S`) révoque la session : elle est lue et affichée, puis une confirmation `[o/N]` est demandée avant la suppression (`DELETE`). L'utilisateur devra se reconnecter.

- `-y`/`--yes` : sans confirmation ; obligatoire hors terminal (cron, tube), sinon refus (code 2).
- L'uuid est validé (toute autre chaîne est refusée, code 2) ; un uuid donné deux fois n'est traité qu'une fois.
- Seuls `-s`, `-f` (session en JSON avant confirmation) et `-y` accompagnent `-R` ; les autres options sont refusées (code 2).
- Session introuvable, refus de confirmation ou révocation refusée par le serveur (droits du jeton) : message, puis passage à la suivante ; code de sortie 1.

`--revoke-user USER` (répétable) révoque toutes les sessions de l'utilisateur : nom comparé sans casse, ou `#pk` si le jeton ne lit pas les utilisateurs (voir `-S`). Ses sessions sont affichées, puis une seule confirmation `[o/N]` est demandée pour l'ensemble ; une suppression par session (compatible 2024.2).

- Mêmes règles que `-R` pour `-y`, `-f`, `-s` et les options refusées ; `-R` et `--revoke-user` peuvent être combinés (`-R` traité d'abord).
- Utilisateur sans session : message `aucune session`, pas un échec (code 0 s'il n'y a rien d'autre).
- Refus de confirmation : toutes ses sessions comptent comme non révoquées (code 1).

### Préfiltrage côté serveur

Pour les événements, afin de réduire le nombre d'appels, le script demande au serveur un premier tri, dont le résultat contient toujours celui du filtrage local (qui reste appliqué) :

- pages de `page_size` événements ;
- un seul `-a` : paramètre `action` (sous-chaîne, sans casse) ;
- une seule `--ip`, adresse valide : paramètre `client_ip` ;
- `--date-min` : arrêt de la pagination au premier événement plus ancien (tri `-created` du serveur).

Non transmis au serveur (filtrés localement seulement) : `-u`, `-b`, `-e`, `-i`, les exclusions, plusieurs `-a` ou `--ip`.

### Codes de sortie

| Code | Sens |
|---|---|
| 0 | succès |
| 1 | `-R`/`--revoke-user` : au moins une session non révoquée (introuvable, non confirmée, refusée) |
| 2 | option invalide (argparse) |
| 3 | erreur réseau (connexion, délai dépassé) |
| 4 | configuration : fichier `~/.authentikrc` absent, section absente, `url` ou `token` absent ou vide |
| 5 | réponse HTTP en erreur (≠ 200) ou non JSON |

## authentik-ctl

Sessions authentifiées, révocation et événements, en sous-commandes. Même configuration que `last-authentik` (section `-s`, clés `url`, `token`, `event_limit`, `hideuser`, `page_size`, `timeout`, `query_*`, `dsn` : voir plus haut) ; même installation (module à côté du script).

```
authentik-ctl [-V] [-s SECTION] [--no-hide] COMMANDE [options]
  sessions     [-u USER] [-U USER] [-e EMAIL] [-E EMAIL] [--ip IP] [--exclude-ip IP] [-l|-n N] [-f]
  revoke       UUID… [-y] [-f]
  revoke-user  USER… [-y] [-f]
  events       [-a ACTION] [-A ACTION] [-u USER] [-U USER] [-e EMAIL] [-E EMAIL] [-b BRAND] [-B BRAND] [-C] [-i ID]
               [--ip IP] [--exclude-ip IP] [-f] [-l N] [--date-min AAAA-MM-JJ] [--date-max AAAA-MM-JJ]
```

- Les options globales `-s`, `-V` et `--no-hide` s'écrivent avant ou après la sous-commande. Sans sous-commande : aide, code 2. `-V` ne lit pas la configuration.
- `sessions` : l'ancien `last-authentik -S` (même ligne, même tri, même limite `event_limit`, `-l 0` = sans limite). `-n` est un alias de `-l`.
- `revoke UUID…` : l'ancien `-R` ; `revoke-user USER…` : l'ancien `--revoke-user`. Confirmation `[o/N]` par session (`revoke`) ou par utilisateur (`revoke-user`), `-y` obligatoire hors terminal (code 2). Sessions introuvables, non confirmées ou refusées : code 1 ; utilisateur sans session : pas un échec.
- `events` : l'ancien affichage d'événements de `last-authentik` (tous les types d'action par défaut), mêmes filtres, mêmes règles de préfiltrage serveur.
- `hideuser` est appliqué par défaut aux listes (`sessions`, `events`), jamais à `revoke` ni `revoke-user` (cible explicite). Pour les événements, l'entrée `utilisateur%brand` masque cet utilisateur sur ce brand ; pour les sessions (qui n'ont pas de brand), elle masque **toutes** les sessions de `utilisateur` (partie avant `%`, sans casse ; `#pk` possible). `--no-hide` désactive le masquage.
- Codes de sortie : ceux de `last-authentik` (0, 1 pour une session non révoquée, 2, 3, 4, 5).
