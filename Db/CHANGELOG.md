# Changelog — Db

## dump2dump 1.0.2 — fichier absent : arrêt — 2026-12-11

- Fichier d'entrée absent : le message part sur stderr et le script s'arrête en code 1 (il plantait ensuite sur `FileNotFoundError`).

## dump2dump 1.0.1 — nom de sortie par défaut .sql.gz — 2026-12-11

- Le nom par défaut d'une entrée compressée était `filtered_dump.sqlgz` (point manquant), donc écrit non compressé ; il devient `filtered_dump.sql.gz`, compressé.

## dump2dump 1.0.0 — numéro de version — 2026-12-11

- Constante `VERSION` et option `--version`.
- Création de `README.md` et `CHANGELOG.md` du sous-projet.
