# Auth

## last-authentik

Script Python 3 qui liste les événements (events) de l'API Authentik, à la manière de `last`.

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
| `dsn` | DSN Sentry, optionnel — nécessite `sentry_sdk` ; celui de la section `-s`, sinon celui de `[authentik]` |

### Usage

```
last-authentik [-V] [-a ACTION] [-A ACTION] [-u USER] [-U USER] [-e EMAIL] [-E EMAIL]
               [-b BRAND] [-B BRAND] [-C] [-i ID] [--ip IP] [--exclude-ip IP]
               [-f] [-l N] [--date-min AAAA-MM-JJ] [--date-max AAAA-MM-JJ] [-s SECTION]
```

Les options de filtre sont répétables. Comparaisons insensibles à la casse (options et clés `nouseractip`/`hideuser`, espaces autour des virgules ignorés) ; `None` désigne un champ absent (utilisateur, IP, brand). `-f` affiche l'événement complet en JSON. `--date-min`/`--date-max` : bornes incluses, comparées à la date UTC de l'événement. `-l N` limite le nombre de lignes (`-l 0` = sans limite, remplace `event_limit`). `-V` affiche la version.

### Préfiltrage côté serveur

Pour réduire le nombre d'appels, le script demande au serveur un premier tri, dont le résultat contient toujours celui du filtrage local (qui reste appliqué) :

- pages de `page_size` événements ;
- un seul `-a` : paramètre `action` (sous-chaîne, sans casse) ;
- une seule `--ip`, adresse valide : paramètre `client_ip` ;
- `--date-min` : arrêt de la pagination au premier événement plus ancien (tri `-created` du serveur).

Non transmis au serveur (filtrés localement seulement) : `-u`, `-b`, `-e`, `-i`, les exclusions, plusieurs `-a` ou `--ip`.

### Codes de sortie

| Code | Sens |
|---|---|
| 0 | succès |
| 2 | option invalide (argparse) |
| 3 | erreur réseau (connexion, délai dépassé) |
| 4 | configuration : fichier `~/.authentikrc` absent, section absente, `url` ou `token` absent ou vide |
| 5 | réponse HTTP en erreur (≠ 200) ou non JSON |
