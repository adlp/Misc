# Auth

Deux commandes pour l'API Authentik, avec le même fichier de configuration `~/.authentikrc` :

- `last-authentik` : connexions à la manière de `last` (et `lastb` par `--failed`), ou événements bruts (`-a`/`-A`) ;
- `authentik-ctl` : sessions, révocation et événements, en sous-commandes (voir plus bas).

## last-authentik

Script Python 3 qui liste les connexions à Authentik (événements `login`, appariés avec les `logout`) au plus près de la commande `last`, les échecs de connexion comme `lastb` (`--failed`), ou les événements bruts (`-a`/`-A`, affichage de la version 2). Les sessions et la révocation sont dans `authentik-ctl` (les anciennes options `-S`, `-R UUID`, `--revoke-user`, `-y` sont refusées avec un renvoi, code 2).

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
| `hideuser` | lignes masquées `utilisateur%brand`, séparées par des virgules (`--no-hide` pour les afficher) |
| `timeout` | délai maximum d'une requête HTTP, en secondes (défaut 30) |
| `page_size` | événements demandés par page (défaut 100, plafonné par le serveur ; `0` = taille par défaut du serveur) |
| `query_event` | chemin de l'API events (défaut `/api/v3/events/events/`) |
| `query_authsess` | chemin de l'API des sessions authentifiées (défaut `/api/v3/core/authenticated_sessions/`) |
| `query_users` | chemin de l'API des utilisateurs, pour le nom et l'email d'une session (défaut `/api/v3/core/users/`) |
| `dsn` | DSN Sentry, optionnel — nécessite `sentry_sdk` ; celui de la section `-s`, sinon celui de `[authentik]` |

### Usage

```
last-authentik [-V] [--failed|--bad] [-a ACTION] [-A ACTION] [-u USER] [-U USER] [-e EMAIL] [-E EMAIL]
               [-b BRAND] [-B BRAND] [-C] [-i ID] [--ip IP] [--exclude-ip IP] [-f] [-l|-n N]
               [--since T] [-t|--until T] [--date-min AAAA-MM-JJ] [--date-max AAAA-MM-JJ]
               [-F] [--time-format notime|short|full|iso] [-R] [-w] [--no-hide] [-s SECTION] [USER…]
```

Trois modes :

| Mode | Déclenché par | Affiche |
|---|---|---|
| last (défaut) | — | connexions réussies (`login`), la plus récente d'abord, avec leur fin (`logout` apparié), `still logged in` ou `gone - no logout` |
| lastb | `--failed` (alias `--bad`) | échecs de connexion (`login_failed`), fin = début, durée `(00:00)` ; utilisateur = nom saisi (`context.username`), sinon `user.username` (un échec sur un nom inconnu, et tout échec en 2024.2, porte l'utilisateur anonyme dans `user`) |
| brut | `-a` ou `-A` | les événements, à l'ancien format brut de la version 2, avec toutes ses règles (inchangé) ; incompatible avec `--failed`, `-F`, `--time-format`, `-R`, `-w` (code 2) |

Options communes aux trois modes :

- Filtres (répétables, sans casse) : `-u`/`-U` utilisateur, et les noms donnés en arguments (`last-authentik alice bob` = `-u alice -u bob`), `-e`/`-E` email, `-b`/`-B` brand, `-i` id d'événement, `--ip`/`--exclude-ip` IP cliente ; exclusions `nouseractip` de la configuration (`-C` pour les ignorer). `None` désigne un champ absent (utilisateur, IP, brand).
- `-l N` ou `-n N` : nombre maximum de lignes affichées (`0` = sans limite, remplace `event_limit`).
- `--since T` / `-t T`, `--until T` : bornes incluses, à l'instant près, en **heure locale**. `T` : `AAAA-MM-JJ`, `AAAA-MM-JJ hh:mm`, `AAAA-MM-JJ hh:mm:ss`, `today`, `yesterday`, `now`, ou relatif `-N`/`+N` suivi de `min`, `hours`, `days`, `weeks` (ex. `--since -2days`, `-t -3hours`). Forme invalide : code 2. (`-s` reste la section : `--since` n'a pas de forme courte.)
- `--date-min`/`--date-max` : bornes incluses, comparées à la date **UTC** de l'événement (inchangé).
- `-f` : l'événement complet en JSON après sa ligne.
- `hideuser` appliqué par défaut (entrée `utilisateur%brand` : cet utilisateur est masqué sur ce brand) ; `--no-hide` le désactive.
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

- colonnes : utilisateur (8 caractères), brand à la place du terminal (12 ; `Default` pour « Default brand », sinon ce qui suit le premier espace), IP cliente (16), début, fin, durée `(HH:MM)` ou `(J+HH:MM)` ;
- `-w`/`--fullnames` : utilisateur et IP non tronqués ; `-R`/`--nohostname` : sans la colonne IP ;
- `--time-format` : `short` (défaut : `Tue Dec 15 10:00 - 10:30`), `full` (= `-F`/`--fulltimes` : `Tue Dec 15 10:00:00 2026 - Tue Dec 15 10:30:00 2026`), `iso` (`2026-12-15T10:00:00+01:00`), `notime` (sans colonnes d'heure, durée seule, sans pied de page) ;
- pied de page : ligne vide puis `authentik begins <date du plus ancien événement du serveur>` (deux requêtes `page_size=1`, la seconde sur la dernière page ; absent si le serveur ne donne pas le nombre d'événements ou refuse).

### Appariement login/logout (mode last) — approximatif

Authentik n'a pas d'identifiant de session commun aux événements `login` et `logout` : l'appariement est déduit. Les événements arrivent du plus récent au plus ancien ; clé = (utilisateur sans casse, IP cliente). Un `logout` est mis en attente sur sa clé ; un `login` prend le plus ancien des `logout` en attente de sa clé (le plus proche après lui), qui devient sa fin. Un `logout` ne sert qu'une fois ; un `logout` sans `login` est ignoré.

Un `login` sans `logout` est `still logged in` si son utilisateur a des sessions authentifiées actives (non expirées), sinon `gone - no logout` :

- k = nombre de sessions actives de l'utilisateur ; seuls ses k `login` non appariés les plus récents sont candidats, et chacun doit trouver une session pas encore attribuée dont la dernière utilisation (`last_used`) est postérieure ou égale à l'heure du `login` ;
- sessions lues une seule fois, seulement si une ligne en a besoin ; l'utilisateur est reconnu par son pk (événements récents), sinon par son nom lu sur `query_users` ;
- sessions illisibles (droits du jeton, HTTP ≠ 200) : avertissement unique sur stderr, toutes ces lignes en `gone - no logout`.

L'appariement porte sur **tous** les `login`/`logout` lus, avant les filtres d'affichage : une sortie filtrée (`-u`, `-b`, `--ip`, `--until`, `hideuser`…) est un sous-ensemble de la sortie complète, et la limite `-n` ne change aucune ligne affichée (elle ne coupe que des connexions plus anciennes).

Limites : plusieurs sessions simultanées d'un même utilisateur depuis la même IP peuvent être appariées « en escalier » plutôt qu'à leur vraie fin ; une session expirée ou terminée sans `logout` (fermeture du navigateur, expiration) reste `gone - no logout` ; le compte `still logged in` ne distingue pas les IP (les sessions ne sont rapprochées des `login` que par utilisateur et par date) ; les `login` plus anciens que `--since`/`--date-min` ne sont pas lus.

### Préfiltrage côté serveur

Pour réduire le nombre d'appels, le script demande au serveur un premier tri, dont le résultat contient toujours celui du filtrage local (qui reste appliqué) :

- pages de `page_size` événements, tri `-created` ;
- mode last : `action=log` (sous-chaîne, toutes versions) et `actions=login&actions=logout` (versions récentes, ignoré par les anciennes) ; l'IP n'est **pas** transmise (les `login` d'autres IP comptent pour `still logged in`) ;
- mode lastb : `action=login_failed` ; une seule `--ip`, adresse valide : `client_ip` ;
- mode brut : un seul `-a` : `action` ; une seule `--ip`, adresse valide : `client_ip` ;
- `--since` et `--date-min` : arrêt de la pagination au premier événement plus ancien.

Non transmis au serveur (filtrés localement seulement) : `-u`, `-b`, `-e`, `-i`, les exclusions, plusieurs `-a` ou `--ip`.

### Codes de sortie

| Code | Sens |
|---|---|
| 0 | succès |
| 1 | `authentik-ctl revoke`/`revoke-user` : au moins une session non révoquée (introuvable, non confirmée, refusée) |
| 2 | option invalide (argparse), options incompatibles, option déplacée dans `authentik-ctl` |
| 3 | erreur réseau (connexion, délai dépassé) |
| 4 | configuration : fichier `~/.authentikrc` absent, section absente, `url` ou `token` absent ou vide |
| 5 | réponse HTTP en erreur (≠ 200) ou non JSON (sauf sessions du mode last et pied de page : avertissement ou rien) |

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

Détails repris de l'ancien `last-authentik -S`/`-R`/`--revoke-user` :

- `sessions` : utilisateur, dernière IP, dernière utilisation → expiration (UTC), navigateur/système, pays et ville (GeoIP du serveur), uuid. L'API ne donne que le pk de l'utilisateur : nom et email sont lus sur `query_users`, une fois par utilisateur ; si le jeton ne peut pas lire les utilisateurs, la session s'affiche `#pk` (filtrable par `-u '#pk'`), avec un avertissement unique. Le jeton ne voit que ses propres sessions s'il n'appartient pas à un administrateur. Tous les filtres sont locaux.
- `revoke` : uuid validé (toute autre chaîne : code 2), un uuid donné deux fois n'est traité qu'une fois ; la session est lue et affichée avant la confirmation, puis supprimée (`DELETE`) : l'utilisateur devra se reconnecter.
- `revoke-user` : nom sans casse ou `#pk` ; une suppression par session (compatible 2024.2) ; refus de confirmation : toutes ses sessions comptent comme non révoquées (code 1).
