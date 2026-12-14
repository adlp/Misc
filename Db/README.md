# Db

Outils autour des bases de données MySQL/MariaDB.

## dump2dump

Analyse et filtre un dump SQL produit par `mysqldump` (`.sql` ou `.sql.gz`).

```
dump2dump DUMP [--size] [--include T…] [--exclude T…]
               [--exclude-schema T…] [--include-schema T…]
               [--output FICHIER] [--debug] [--version]
```

- `--size` : taille de chaque table et total.
- `--include T…` : seules ces tables sont gardées, toutes les autres sont exclues.
- `--exclude T…` : ces tables sont retirées du dump.
- `--exclude-schema T…` : ces tables gardent leur schéma, sans données.
- `--include-schema T…` : seules ces tables gardent leurs données, les autres n'ont que leur schéma.
- Chaque option de liste se répète et se cumule : `--include a --include b c` = `--include a b c`.
- Combinaisons : `--include` puis `--exclude` choisissent les tables gardées ; sur celles-ci, `--include-schema` et `--exclude-schema` retirent les données. Les vues se filtrent par leur nom comme les tables (une vue non listée dans `--include` est exclue).
- `--debug` : affiche sur stderr le sort de chaque table (`all`, `schema`, `none`).
- Sans `--size` ni option de filtre : aide affichée, code 2.
- `--output` : fichier produit (défaut `filtered_dump.sql`, ou `filtered_dump.sql.gz` si l'entrée est compressée). Compression selon l'extension `.gz` de la sortie.

## mysql-bkpSupervisor

Supervision des sauvegardes MySQL (configuration `~/.mysql-bkpSupervisorrc`).

```
mysql-bkpSupervisor [-d] [-l] [-v] [-h]
```

- `-l`/`--html` : rapport HTML (sinon tableau texte) ; `-d`/`--debug` : debug ; `-v`/`--version` : version ; `-h`/`--help` : aide.
- Parcourt `root` (section `[root]`, avec `cachefile`) : chaque répertoire `<host>/…/<base>` doit contenir un `.sql.gz` récent (`max_age_hours`, section `[<host>]` ou `[DEFAULT]`). Clé `ignore` dans la section d'un répertoire : répertoire ignoré.
- Colonne « Figée depuis » (`Frozen`) : date du plus ancien dump identique au dernier (contenu décompressé comparé, ligne `-- Dump completed on` exclue) ; vide si la base a bougé depuis le dump précédent. La date est mémorisée dans le cache : elle ne glisse pas quand les vieux dumps sont effacés. `≤ date` : tous les dumps présents sont identiques et aucun lancement précédent ne connaît le vrai début (premier lancement, cache perdu) ; la base est figée depuis au moins cette date. Information seule : ne change pas le code de sortie.
- Clé `static` (`[DEFAULT]` ou `[<host>]`, qui remplace alors celle de `[DEFAULT]`) : bases qui bougent rarement, par nom (dernier élément du chemin), séparées par des espaces ou des virgules, ex. `static = mysql, sys, information_schema, performance_schema`. Leur colonne « Figée depuis » affiche `statique`, ou `modifiée le <date>` tant que le dump d'avant le changement est encore présent (durée de rétention). Information seule.
- Statuts : `OK`, ` tooOld`, `Invalid` (pas de date de fin de dump), `NoDump`, `NoMaxAge` (`max_age_hours` absent ou non numérique).
- Code de sortie 2 si un dump manque, est invalide ou trop vieux, si `max_age_hours` manque, ou si la place libre d'un volume ne suffit pas au prochain dump.
