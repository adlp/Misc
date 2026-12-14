# Changelog — Db

## mysql-bkpSupervisor 1.29 — bases statiques (clé static) — 2026-12-14

- Nouvelle clé `static` dans `[DEFAULT]` ou `[<host>]` : liste de bases (dernier élément du chemin) qui bougent rarement, ex. `static = mysql, sys, information_schema, performance_schema`. Leur colonne « Figée depuis » affiche `statique` au lieu d'une date, ou `modifiée le <date>` tant que le dump d'avant le changement est encore sur disque (comptes ou droits modifiés dans `mysql`, par ex.). Information seule, le code de sortie ne change pas.
- README : clé static.

## mysql-bkpSupervisor 1.28 — Figée depuis ne glisse plus avec la rotation — 2026-12-14

- « Figée depuis » ne regardait que les dumps présents : quand tous étaient identiques, effacer le plus vieux faisait avancer la date à chaque rotation. Le début de la série est désormais mémorisé dans le cache par répertoire (clé `dir:<répertoire>` : empreinte, date, exactitude) et repris tant que le dernier dump garde la même empreinte ; remis à zéro dès que la base bouge.
- `≤ date` quand la série remonte au plus vieux dump présent sans début connu (premier lancement, cache perdu) : figée depuis au moins cette date.
- README : mémoire et marqueur ≤.

## mysql-bkpSupervisor 1.27 — colonne Figée depuis — 2026-12-14

- Nouvelle colonne « Figée depuis » (`Frozen`, texte et HTML) : date du plus ancien dump de la série de dumps identiques qui se termine au dernier ; vide si le dernier dump diffère du précédent. Information seule, le code de sortie ne change pas.
- Empreinte SHA-256 du contenu décompressé (ligne `-- Dump completed on` exclue), calculée pendant la lecture de la date déjà faite et gardée dans le cache (clé `hash`) : pas de lecture en plus.
- Les entrées de cache sans empreinte sont recalculées : au premier lancement, tous les dumps sont relus une fois.
- README : colonne Figée depuis.

## mysql-bkpSupervisor 1.26 — import en double retiré — 2026-12-14

- `import configparser` en double retiré. Aucun changement de comportement.

## mysql-bkpSupervisor 1.25 — Nb backups et taille moyenne sur les seuls dumps — 2026-12-14

- « Nb backups » (`NbFile`), `SizeRep` et « Taille moyenne » comptaient tous les fichiers du répertoire (journaux, temporaires…). Seuls les `.sql.gz` sont désormais comptés.

## mysql-bkpSupervisor 1.24 — liens symboliques en boucle — 2026-12-14

- Avec `followlinks`, un lien vers un répertoire parent faisait redescendre le parcours jusqu'à la limite du noyau (ELOOP) : chaque répertoire de dump apparaissait des dizaines de fois (160 lignes au lieu de 4 dans le test). Un répertoire déjà parcouru (même chemin réel) n'est plus redescendu ; un répertoire atteint par deux liens n'est rapporté qu'une fois.

## mysql-bkpSupervisor 1.23 — valeurs échappées dans le HTML — 2026-12-14

- Les valeurs du rapport HTML (chemins, statut, point de montage…) n'étaient pas échappées : un `&`, `<` ou `>` dans un chemin cassait le rapport. Échappement par `html.escape` ; rapport inchangé pour les chemins ordinaires.

## mysql-bkpSupervisor 1.22 — avertissements sur stderr — 2026-12-14

- L'avertissement de lecture d'un dump illisible (gzip corrompu, tronqué) partait sur stdout, au milieu du rapport HTML ou du tableau : il part désormais sur stderr.

## mysql-bkpSupervisor 1.21 — aide et options longues — 2026-12-14

- `-h` sortait en code 1 sans rien afficher et `--help` était sans effet (le script continuait) : aide affichée, code 0.
- Option inconnue : message et aide sur stderr, code 2 (au lieu de 1).
- Options longues `--debug`, `--html`, `--version`.
- README : options.

## mysql-bkpSupervisor 1.20 — cache écrit de façon atomique — 2026-12-14

- Le cache était réécrit en place à chaque répertoire parcouru : un arrêt pendant l'écriture laissait un JSON tronqué, donc un cache vidé et tous les dumps décompressés à nouveau. Écriture dans `<cachefile>.tmp` puis `os.replace`, et au fil du parcours seulement si le cache a changé.

## mysql-bkpSupervisor 1.19 — date de fin lue en flux — 2026-12-14

- `extraire_date_dump` chargeait tout le dump décompressé en mémoire (`readlines()`) pour n'en lire que la dernière ligne : lecture en flux, mémoire constante (dump de 258 Mo : 267 Mo → 17 Mo de mémoire max).

## mysql-bkpSupervisor 1.18 — configuration absente : message clair — 2026-12-14

- Fichier `~/.mysql-bkpSupervisorrc` absent, ou clé `root`/`cachefile` absente de `[root]` : trace `KeyError: 'root'`. Message explicite et code 2 désormais.
- CHANGELOG 1.17 : échappement `\040` corrigé.

## mysql-bkpSupervisor 1.17 — point de montage introuvable — 2026-12-14

- `/proc/mounts` écrit les espaces et tabulations en octal (`\040`) : un point de montage à espace n'était pas trouvé, `Mount` valait `None` et le tri du rapport plantait (`TypeError` None/chaîne). Champs décodés, et repli sur le chemin du point de montage si le périphérique reste introuvable.

## mysql-bkpSupervisor 1.16 — nom d'hôte sur chemin court — 2026-12-14

- L'hôte était `racine.split("/")[-3]` : `IndexError` sur un chemin trop court (racine à un seul niveau), hôte vide ou décalé avec un `/` final. Fonction `nom_hote` : 3e élément non vide en partant de la fin, premier élément pour un chemin plus court. Résultat inchangé pour `<root>/<host>/…/<base>`.

## mysql-bkpSupervisor 1.15 — max_age_hours absent : statut NoMaxAge — 2026-12-14

- `max_age_hours` absent de la section de l'hôte et de `[DEFAULT]`, ou non numérique : plantage `KeyError`/`ValueError`. Le répertoire est désormais signalé en erreur `NoMaxAge` (code 2) et les autres sont contrôlés.
- Valeur décimale acceptée (`max_age_hours=26.5`).
- README : liste des statuts.

## mysql-bkpSupervisor 1.14 — fichier disparu pendant le parcours — 2026-12-14

- `infos_repertoire` renvoyait une chaîne sur `FileNotFoundError` (fichier supprimé par une rotation pendant le parcours, lien cassé) : plantage `ValueError: too many values to unpack`. Le fichier est désormais ignoré.

## mysql-bkpSupervisor 1.13 — taille du dernier dump — 2026-12-14

- « Taille dernier » (`LastFileSize`) prenait la taille du dernier fichier parcouru, dans l'ordre arbitraire de `os.walk`, et non celle du dump le plus récent ; le contrôle de place libre du volume (`mountCumUs`) en dépend. C'est désormais la taille du dump à la date la plus récente.

## mysql-bkpSupervisor 1.12 — racine absente : erreur — 2026-12-14

- Racine des dumps absente (volume non monté, erreur de configuration) : le rapport était vide avec le code 0. Message et code 2 désormais, de même si aucun répertoire de dump n'est trouvé.

## mysql-bkpSupervisor 1.11 — cache invalidé si le dump change — 2026-12-14

- Le cache associait une date au seul chemin : un dump réécrit sous le même nom (rotation) gardait l'ancienne date, et un dump remplacé par un fichier tronqué restait OK. Chaque entrée garde désormais `mtime` et taille, et le dump est relu si l'un des deux change.
- Nouveau format du cache (`{"date", "mtime", "size"}`) ; les entrées de l'ancien format sont écartées et les dumps relus une fois.
- Un dump disparu pendant le parcours est ignoré au lieu de faire planter le script.

## mysql-bkpSupervisor 1.10 — dates du cache relues après 2029 — 2026-12-14

- Le cache ne reconvertissait en date que les valeurs commençant par `202` : à partir de 2030, plantage `TypeError` (date - chaîne). Toute valeur ISO est désormais reconvertie.

## mysql-bkpSupervisor 1.09 — version en chaîne — 2026-12-14

- `Version` devient une chaîne : en nombre flottant, 1.10 se serait affiché 1.1.
- README : usage, configuration et codes de sortie.

## dump2dump 1.0.12 — options de liste cumulables — 2026-12-11

- `--include`, `--exclude`, `--exclude-schema` et `--include-schema` répétés : seule la dernière occurrence comptait (argparse `nargs="+"` sans `extend`), donc `--include a --include b` ne gardait que `b`. Les occurrences se cumulent désormais (`action="extend"`).
- README : répétition des options.

## dump2dump 1.0.11 — compression selon la sortie, avertissement d'écrasement — 2026-12-11

- Docstring et aide de `--output` corrigées : la compression dépend de l'extension `.gz` de la sortie, pas de l'entrée.
- Avertissement sur stderr quand le fichier de sortie existe déjà (il est toujours écrasé).

## dump2dump 1.0.10 — --debug utile, aide sans action — 2026-12-11

- `--debug` affiche sur stderr le sort de chaque table (`all`, `schema`, `none`) ; le paramètre n'était pas utilisé.
- Sans `--size` ni option de filtre, le script ne faisait rien en silence : message + aide sur stderr, code 2.
- README : `--debug` et cas sans action.

## dump2dump 1.0.9 — CREATE TABLE IF NOT EXISTS et base.table reconnus — 2026-12-11

- Noms de table reconnus aussi dans `CREATE TABLE IF NOT EXISTS`, sous la forme ``base`.`table`` (le préfixe de base est ignoré pour le filtre) et avec un backtick échappé (````).

## dump2dump 1.0.8 — --size en octets, découpage du filtre — 2026-12-11

- `--size` compte des octets (et non des caractères), avec le même découpage par table que le filtre : la ligne `CREATE TABLE` est comptée, le `DROP` et les commentaires d'une table ne sont plus comptés dans la précédente, les lignes globales (`USE`, routines, pied) ne sont comptées dans aucune table. Les vues ont leur ligne.
- Format inchangé : `table:octets` puis `TOTAL:somme`.

## dump2dump 1.0.7 — lecture en flux — 2026-12-11

- Le dump n'est plus chargé en mémoire (`readlines()`) : lecture, filtrage et écriture ligne à ligne ; `--size` relit le fichier.
- Refus (code 1) si la sortie est le fichier d'entrée (même chemin ou lien) : l'écriture l'aurait tronqué avant sa lecture.
- Message de debug `Readed` retiré (plus de lecture préalable).

## dump2dump 1.0.6 — octets non UTF-8 conservés — 2026-12-11

- Lecture et écriture en `errors="surrogateescape"` : un dump contenant du binaire ou du latin1 (BLOB sans `--hex-blob`) faisait planter le script en `UnicodeDecodeError` ; ces octets sont désormais recopiés à l'identique.

## dump2dump 1.0.5 — --include exclut tout le reste — 2026-12-11

- `--include` combiné à `--exclude` gardait toutes les tables non exclues (conditions liées par un OU) ; combiné à `--include-schema`, il gardait le schéma des tables non incluses. Désormais : `--include` exclut toute table non listée, `--exclude` retire en plus, puis `--include-schema` / `--exclude-schema` retirent les données des tables gardées.
- README : règle des combinaisons.

## dump2dump 1.0.4 — schéma seul : REPLACE et INSERT IGNORE retirés — 2026-12-11

- `--exclude-schema` / `--include-schema` ne retiraient que `INSERT INTO` : les données de `mysqldump --replace` (`REPLACE INTO`) et `--insert-ignore` (`INSERT IGNORE INTO`) restaient. Toutes les formes INSERT/REPLACE sont désormais reconnues.

## dump2dump 1.0.3 — chaque ligne rattachée à sa table — 2026-12-11

- Les lignes d'en-tête d'une table (`-- Table structure…`, `DROP TABLE IF EXISTS`) étaient rattachées à la table précédente : exclure une table laissait son `DROP` (table supprimée à la restauration sans être recréée) et retirait celui de la suivante.
- `USE`, `CREATE DATABASE`, `-- Current Database`, routines, événements et pied du dump (`SET …=@OLD_…`) sont toujours conservés, quelle que soit la table qui les précède.
- Vues (`Temporary/Final view structure`) filtrées par leur nom comme les tables.

## dump2dump 1.0.2 — fichier absent : arrêt — 2026-12-11

- Fichier d'entrée absent : le message part sur stderr et le script s'arrête en code 1 (il plantait ensuite sur `FileNotFoundError`).

## dump2dump 1.0.1 — nom de sortie par défaut .sql.gz — 2026-12-11

- Le nom par défaut d'une entrée compressée était `filtered_dump.sqlgz` (point manquant), donc écrit non compressé ; il devient `filtered_dump.sql.gz`, compressé.

## dump2dump 1.0.0 — numéro de version — 2026-12-11

- Constante `VERSION` et option `--version`.
- Création de `README.md` et `CHANGELOG.md` du sous-projet.
