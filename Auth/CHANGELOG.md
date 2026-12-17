# Changelog — Auth

## authentik-ctl 1.8.1 — révocation en masse plus rapide — 2026-12-18
- revoke-user et disable-user lisent les sessions du compte avec le filtre serveur user__username (login rendu par le serveur, jamais l'argument tapé) ; le pk est revérifié côté client et un login à espaces en tête ou en fin garde la lecture complète (le filtre du serveur rogne la valeur).
- Les DELETE de revoke-user, disable-user (filet) et revoke-ip partent en parallèle (clé rc delete_workers, entier ≥ 1, défaut 8 ; 1 = un par un comme en 1.8.0 ; valeur invalide : code 4).
- La sortie reste dans l'ordre de la liste, identique à 1.8.0 pour une exécution sans erreur.
- Ctrl-C ou erreur réseau : « état incertain » pour chaque session dont le DELETE est parti sans réponse, « non révoquées : … » pour les autres, aucun DELETE après l'arrêt, à tout instant de la préparation du lot.
- revoke-user résout le compte avant de lire ses sessions : liste des sessions refusée (403) avec un argument inconnu = code 1 au lieu de 5 ; serveur injoignable : « alice : non traité ».
- revoke-user : la lecture des sessions d'un compte refusée ou inattendue met ce compte en échec (code 1 à la fin) et les comptes suivants sont traités ; une erreur réseau reste l'arrêt en code 3.
- Mesures sur faux serveur à 50 ms, 1000 sessions dont 30 du compte : revoke-user -y 2,99 s → 0,60 s (52 → 34 requêtes), disable-user -y 1,43 s → 0,44 s (23 → 5 requêtes), revoke-ip -y 2,97 s → 1,55 s.
- last-authentik inchangé, sauf qu'une valeur invalide de delete_workers dans le rc le fait sortir en code 4 (configuration commune, comme page_size).
- Non vérifié sur une instance réelle.

## authentik-ctl 1.8.0 — applications d'une session — 2026-12-17

- Nouveau : `session` / `show` : section « applications » : applications LIÉES à la session (`used_by` : jetons d'accès OAuth2/OIDC, sessions SAML, jetons RAC vivants ; le champ `app` de chaque entrée est vérifié avant d'en extraire un provider) et PROBABLES (événements `authorize_application` du même compte, de la même IP `last_ip`, dans la fenêtre de la session : une corrélation, pas un lien). Fenêtre : du dernier `login` du compte depuis cette IP (cherché page par page jusqu'à 30 jours ou 10 pages avant la dernière utilisation ; à défaut 24 h) à la dernière utilisation + 60 s. Si la borne est atteinte sans trouver le login, une note donne la fenêtre réellement lue (UTC) et la raison ; si le login est trouvé plus de 30 jours avant la dernière utilisation, la fenêtre est rognée à 30 jours avec une note (date du login, « des applications probables plus anciennes peuvent manquer »), sans échec. Une autre session non expirée du même compte avec la même IP rend les probables ambiguës (`*?`). `-f` ajoute `applications` et `applications_notes`.
- Nouveau : `sessions --apps` : colonne des applications (`nom` lié, `nom*` probable, `nom*?` probable ambigu, coupée par `…`), légende sur stderr ; incompatible avec `-G` (code 2). La marque ` !` (liste incomplète) est en fin de colonne et reste visible quand la colonne est coupée (`…, provider#5, pr… !`). Sans `--apps`, sortie et requêtes identiques à 1.7.0. Les noms qui pourraient se confondre avec une marque (fin `*`, `?`, `!`, virgule, `-`, début `"` ou `[`, `provider#…`) sont cités `"nom"` dans la colonne (la légende l'explique) ; `session` et `-f` donnent le nom exact.
- `user` / `whois` : applications sous chaque session active. `-n 0` = aucune lecture d'événements : seules les applications liées, avec la note « applications probables non cherchées (-n 0) » ; jamais de code 1 pour les événements dans ce cas.
- Lecture seule. Application illisible (droits du jeton…) : partie lisible montrée, avertissement, code 1. Provider illisible ou inconnu pour le jeton : « provider #N illisible par ce jeton », entrée montrée une fois « provider #N (non résolu) », code 1, et note « comptée deux fois » si une probable peut être la même. Session sans `last_ip` : note « probables non cherchées (IP inconnue) ». Événements et jetons RAC en 401/403 : « (droits du jeton ?) ». Un même motif d'échec RAC n'est dit qu'une fois par session ; les compteurs « N session(s) » des avertissements agrégés (`sessions --apps`, `user`) comptent des sessions. Seule la borne de 10 pages d'événements est une note sans échec ; le plafond de 20 jetons RAC est un code 1.
- Jeton non superutilisateur : `session`, `sessions --apps`, `user` avertissent ; `users/me/` illisible = avertissement que `used_by` peut être tronqué sans avertissement ; l'avertissement « session d'un autre compte introuvable » reste donné même si l'avertissement des applications l'a été (ordre = ordre des arguments).
- Limites documentées : jetons d'accès OAuth2 purgés après environ 1 h, proxy/LDAP/RADIUS/SCIM jamais liés, `used_by` tronqué sans les droits `view_*`, `last_ip` = IP courante, ambiguïté limitée aux sessions non expirées (session fermée derrière le même NAT, déconnexions et emprunt d'identité non pris en compte).
- Coût : `session` 2 → 5 requêtes (sans application) ; `user alice` 8 → 14 ; un flux d'événements (jusqu'à 10 pages) par compte et par session demandée (`session A B` du même compte : un flux par session ; `sessions --apps` et `user` : un par compte) ; liste des sessions lue une fois par commande.
- Clés de configuration `query_providers`, `query_applications`, `query_rac_tokens`.
- Affichage : valeurs du serveur échappées (caractères de contrôle) dans `sessions`, `session` et l'avertissement « non superutilisateur » ; colonnes alignées sur la largeur d'affichage (caractères larges, combinants) ; une valeur est coupée sur son texte brut, caractère par caractère, donc jamais au milieu d'un échappement `\u…` et sans prendre pour un échappement un antislash ordinaire (`DOMAINE\nicolas`) ; sortie ASCII identique à 1.7.0.
- last-authentik inchangé (3.12.0, identique octet pour octet).
- Non vérifié sur une instance réelle.

## authentik-ctl 1.7.0 — users : recherche de comptes ; user / whois : fiche complète d'un compte — 2026-12-17

- Nouveau : `authentik-ctl users TEXTE…` : recherche de comptes par login, nom ou email partiel, sans casse ET sans accents (`eleonore` trouve `Éléonore` et l'inverse), union si plusieurs textes ; tableau LOGIN NOM EMAIL ACTIF SUPER DERNIER LOGIN PK ; -l/-n limite, -f ajoute le JSON ; aucun résultat : code 1 ; hideuser non appliqué. Annuaire d'au plus 5000 comptes : lu en entier une fois (résultat complet) ; au-delà (annoncé, ou plus de 5000 comptes réellement lus quand `count` est absent) : recherche serveur sur le texte saisi et sans accents, avertissement. Lecture contrôlée : annuaire modifié pendant la lecture (nombre annoncé qui change, comptes lus ≠ annoncés, page suivante en 404) : relue une fois, puis avertissement et code 1 (ou code 5 pour un 404 persistant), jamais en silence. Texte vide, d'espaces, de seuls guillemets ou non UTF-8 : refusé, code 2.
- Nouveau : `authentik-ctl user CIBLE…` (alias `whois`) : fiche complète d'un compte (login, nom, email, état, groupes, dates, sources liées, sessions actives, derniers login/logout/login_failed avec localisation ; -n nombre d'événements, 0 = sans, négatif refusé ; -f ajoute le JSON, avec `events_notes`) ; CIBLE = login, email ou #pk ; section illisible : fiche partielle, code 1. Les échecs de connexion sont rattachés comme `last-authentik -e/-E` 3.12.0 (login exact, sans casse, email ; nom ambigu = aucun compte) ; liste des comptes illisible : échecs non rattachés = fiche incomplète, avertissement, code 1. Chaque flux d'événements (login/logout, échecs) est borné à 20 pages ; la borne est propre au flux : une note dit « échecs vérifiés seulement depuis le … » (ou « non lus »), les login/logout restent montrés, la liste n'est pas coupée.
- Les valeurs venues du serveur affichées par `users` et `user` sont rendues sans caractères de contrôle (échappés : `\n`, `\x1b`, `\u202e`…) ; le JSON de -f reste exact.
- Un argument qui n'est pas de l'UTF-8 valide est refusé (code 2, sans trace) par `users`, `user`, `revoke-user`, `disable-user`, `enable-user`.
- Avertissement jeton non superutilisateur étendu à `users` et `user`.
- Interne : `AttemptedAccounts` (paramètre `unresolved`, ensemble `unreadable`) et `find_user` (`search_pool`, garde UTF-8) étendus sans changer last-authentik (3.12.0, identique octet pour octet).
- Non vérifié sur une instance réelle.

## authentik-ctl 1.6.0 — revoke-ip : révoquer toutes les sessions d'une IP ou d'un réseau — 2026-12-17

- Nouveau `revoke-ip IP… [-y] [-f]` : révoque toutes les sessions dont le `last_ip` est l'adresse (IPv4 ou IPv6, toute écriture : `2001:0db8::1` = `2001:db8::1`) ou le réseau CIDR donné (`192.0.2.0/24`, `2001:db8::/48`). Comparaison sur la forme canonique, jamais sur le texte. Une adresse IPv4 mappée (`::ffff:192.0.2.5`) est le même hôte que `192.0.2.5`. Refusés (code 2) : texte illisible, zone IPv6, réseau `/0`, tout réseau IPv6 qui contient `::ffff:0:0/96` (`::/64`, `::/1`… : équivaut à un `/0` en IPv4), réseau avec bits d'hôte (`192.0.2.10/24`).
- Même déroulement que `revoke-user` : sessions de la cible, expirées comprises (`hideuser` non appliqué), listées avec leur utilisateur et leur IP (colonne IP non tronquée, de même largeur dans toutes les listes), confirmation `[o/N]` par argument (`-y` obligatoire hors terminal, code 2), `DELETE` par uuid jamais rejoué (404 = déjà supprimée), filet final (sessions relues, nouvelles apparues révoquées), Ctrl-C code 1, erreur réseau code 3 avec l'état incertain et la commande à relancer, sortie coupée sans effet sur le travail. Aucune session : pas un échec. Jeton non superutilisateur : avertissement.
- Arguments qui se recouvrent (`192.0.2.5` et `192.0.2.0/24`) : une session n'est traitée qu'une fois ; une session refusée n'est ni reproposée ni révoquée par le filet d'un argument suivant ; un `DELETE` de filet n'est pas rejoué par le filet suivant (un seul message, un seul échec). La commande à relancer après un arrêt est proposée sans `-y`, avec une ligne qui le dit, si elle couvre des sessions que vous avez refusées : jamais de révocation sans question d'une session refusée. `last_ip` absent ou illisible : jamais visé.
- authentik_common : `parse_ip_target`, `IpTarget`, `revoke_ip_sessions` ; `sweep_sessions(select=)` (et `state['tried']`), `session_line(ip_width=)` et `rerun_command(yes=)` facultatifs (comportement des autres commandes inchangé). last-authentik inchangé.
- Non vérifié sur une instance réelle.

## authentik-ctl 1.5.2 — revoke-user '#pk' d'un compte illisible par le jeton — 2026-12-16

- `revoke-user '#pk'` : un HTTP 404 sur `users/<pk>/` ne conclut plus « introuvable » d'office (Authentik filtre les objets selon les droits : un jeton sans droit de lecture sur le compte peut recevoir un 404 et non un 403 ; déduit du code d'Authentik, non mesuré sur instance). Si des sessions ont ce pk, elles sont révoquées par pk (mention `#N : compte illisible par ce jeton (HTTP 404 : droits ou compte supprimé), sessions choisies par pk`, confirmation et filet inchangés) ; sinon `#N : utilisateur introuvable ou illisible par ce jeton, aucune session`, code 1 comme avant.
- `disable-user` / `enable-user` `#pk` (alias `kick-ban` / `unban`) : message 404 `utilisateur introuvable (ou illisible par ce jeton)` ; le comportement ne change pas (un PATCH exige le compte).
- 403 et autres statuts, noms : inchangés. last-authentik inchangé.

## last-authentik 3.12.0 — -e/-E sur les échecs de connexion — 2026-12-16

- `-e`/`-E` s'appliquent aux échecs (`login_failed`) avec `--failed` (refusé jusqu'ici, code 2), `-W` et `-G` : le nom saisi est rattaché au compte Authentik (username exact, puis sans casse, puis email sans casse si le nom contient `@` ; plusieurs comptes = ambigu, aucun email ; nom inconnu = sans email, comme avant) et l'échec est filtré comme une connexion de ce compte. Avant, `-W -e X` masquait tous les échecs et `-W -E X` les gardait tous. `-G` : `ko` toujours comptés sous le nom saisi.
- Comptes lus à la demande, par lots, seulement avec `-e`/`-E` (sans eux : aucune requête de plus, sortie identique) : la liste des utilisateurs en entier si elle est petite (≤ max(200, 4 × noms)), sinon par nom (`?username=`, `?search=`, `?email=`), 8 à la fois. Jeton refusé (401/403) : avertissement unique, noms sans email. Erreur réseau : code 3 (`résolution des noms saisis`).
- Mode brut (`-a`/`-A`) inchangé ; authentik-ctl inchangé (1.5.1).

## authentik-ctl 1.5.1 — sync-source sans confirmation — 2026-12-16

- `sync-source` ne demande plus de confirmation (une synchro est sans danger) : le plan (sources, planifications, mention « en pause ») est affiché puis envoyé, au terminal comme hors terminal ; fin du refus code 2 « hors terminal : confirmer par -y/--yes » pour cette commande seule. `-y/--yes` est accepté, sans effet (compatibilité). Pour voir avant d'envoyer : `authentik-ctl sources`.
- La commande à relancer après un état incertain devient `authentik-ctl sync-source -- <slug>` (sans `-y`).
- Inchangés : `revoke`, `revoke-user`, `disable-user`, `enable-user` (confirmation, `-y` obligatoire hors terminal) ; Ctrl-C code 1, POST jamais rejoué, statut relu avant l'envoi, `--wait`. last-authentik inchangé.

## authentik-ctl 1.5.0 — session, sources, sync-source — 2026-12-16

- Nouveau `session UUID…` (alias `show`) : toutes les informations d'une session (utilisateur, IP, ASN, localisation, navigateur, système, appareil, dernière utilisation, expiration, état) ; `-f` ajoute le JSON.
- Nouveau `sources` : liste des sources de fédération avec type, état, synchronisabilité, statut et dernière synchro réussie ; `-f` ; une source lue deux fois (page décalée) n'apparaît qu'une fois.
- Nouveau `sync-source [SLUG…] [--all] [--wait] [--timeout SECONDES] [-y]` : force la synchro des sources LDAP/Kerberos activées en envoyant leur planification de synchro (`actor_name` se terminant par `_sync` ; jamais le contrôle de connectivité), revérifiée côté client ; une planification en pause est lancée quand même (signalé, pause non modifiée) ; une source désactivée donnée par slug est refusée ; une confirmation pour tout le plan, aucun POST sans elle, jamais rejoué ; statut de référence relu juste avant l'envoi ; `--wait` suit l'état jusqu'à la fin et signale une synchro déjà en cours à l'envoi ; `--timeout` exige `--wait` (code 2 sinon).
- Nouvelles clés de config `query_sources` et `query_schedules` ; README et authentikrc.example à jour (avertissement « non superutilisateur » de `session` et `sync-source`).
- authentik_common : `parse_timeout`, `warn_not_superuser(consequence=)` (message par défaut inchangé). last-authentik inchangé.
- Non vérifié sur une instance réelle (API d'après le schéma 2027.2.0-rc1).

## last-authentik 3.11.0 / authentik-ctl 1.4.2 — localisation de l'IP — 2026-12-16

last-authentik 3.11.0 :
- Localisation de l'IP (`<pays> <ville>`, lue dans `context.geo` de l'événement : aucune requête de plus) en DERNIÈRE colonne des modes last, `--failed` et `-W`, comme la colonne de `authentik-ctl sessions` : séparée par deux espaces, tronquée à 20 caractères (`-w` : entière), alignée sur toutes les lignes (la fin de ligne est complétée à 11 caractères : le plus long de `- no logout`, `logged in`, `(J+HH:MM)`). Les colonnes de `last` qui précèdent sont inchangées ; sans localisation connue, la ligne est celle d'avant. `-R` ne la retire pas.
- `-G` : colonne `pays` en fin de ligne (codes distincts, le plus fréquent d'abord, jusqu'à 3 ; au-delà « N pays »). Mode brut `-a/-A` : localisation en dernier champ de la ligne (après une tabulation).
- `--no-geo` : sans localisation, sortie identique à celle de la 3.10.1 (octet pour octet).
- Tolérance : `context.geo` absent, `null`, pas un objet, clés vides ou de type inattendu = pas de localisation, jamais d'erreur.

authentik-ctl 1.4.2 :
- `sessions` : la localisation passe par la fonction commune `geo_text` ; sortie inchangée, sauf qu'un `geo_ip` qui n'est pas un objet n'arrête plus la commande (plantage `AttributeError`). `events` inchangé (sans localisation).

README : `--no-geo`, colonne de localisation (exemples réels), colonne `pays` de `-G`, mode brut.

## authentik-ctl 1.4.1 / last-authentik 3.10.1 — connexion réutilisée, utilisateurs lus en lot — 2026-12-16

- Une connexion (TCP + TLS) par exécution au lieu d'une par requête : `requests.Session` par fil (keep-alive), fermées à la sortie ; un `GET` dont la connexion réutilisée a été coupée sans réponse est refait une fois sur une connexion neuve (jamais un délai dépassé, un refus, DNS/TLS) ; un `DELETE`/`PATCH` n'est jamais rejoué ; aucun cookie mémorisé, messages d'erreur réseau inchangés.
- `authentik-ctl sessions` (`-G` compris) et mode last de `last-authentik` : noms et emails lus en lot avant l'affichage : une page de la liste des utilisateurs quand l'annuaire est petit (`pagination.count` ≤ max(200, 4 × utilisateurs nécessaires)), sinon `users/<pk>/` 8 à la fois ; un pk absent de la liste, une liste refusée ou illisible : lecture individuelle, comme avant. Avec `-l N` : tranches de max(N, 8) noms. Sortie identique ; une erreur réseau ou un Ctrl-C pendant cette lecture ne laisse plus de lignes déjà affichées.
- Mesure (faux serveur, 45 sessions, 22 utilisateurs, 50 ms par connexion et 30 ms par requête) : `sessions` 2,2 s → 0,35 s (24 requêtes et 24 connexions → 3 requêtes et 1 connexion).
- README : sous-section « Performances ».

## authentik-ctl 1.4.0 — `sessions` : toutes les sessions actives, regroupement ; docs de la 3e revue — 2026-12-16

authentik-ctl 1.4.0 :
- `sessions` : liste toutes les sessions, sans limite par défaut ; `event_limit` ne s'applique plus qu'aux listes d'événements ; `-l N` fixe une limite.
- `sessions` : seules les sessions actives (non expirées, même critère que le décompte de `disable-user` ; expiration absente ou illisible = active) sont listées ; `--expired` inclut les expirées.
- `sessions -G user|ip` (`--group`) : une ligne par utilisateur ou par IP (forme canonique) : nombre de sessions, dernière utilisation, expiration la plus lointaine, nombre d'IP (user) ou d'utilisateurs, noms jusqu'à 3 (ip) ; tri par dernière utilisation ; `-l N` = N groupes ; incompatible avec `-f` (code 2).

Docs :
- README : `-N` : les chiffres d'une grappe se concatènent (`-1R2` = 12) ; écart avec `last` (qui accumule `-3 -5` = 35 ; last-authentik garde le dernier).
- README et `authentikrc.example` : droits du jeton alignés (superutilisateur recommandé, nécessaire pour voir toutes les sessions ; RBAC à confirmer sur l'instance ; avertissement « non superutilisateur » documenté) ; `timeout` : nombre fini > 0 ; `event_limit` sans effet sur `sessions`.
- README : exemple `--group` réaligné sur la sortie réelle ; étapes des messages d'erreur réseau complétées ; arrêt de `disable-user` : la commande à relancer n'accompagne pas `non modifié`.

## last-authentik 3.10.0 — `--with-failed` (échecs mêlés) et `--group` (regroupement par utilisateur) — 2026-12-16

- `-W`/`--with-failed` : mode last avec les échecs de connexion (`login_failed`) dans le même flux chronologique, une seule pagination. Ligne d'échec = ligne de `--failed` (mêmes colonnes, -F/--time-format/-R/-w) précédée de `! ` ; ligne de connexion précédée de deux espaces. `-n N` = N lignes au total (lecture arrêtée après la N-ième) ; filtres, bornes à la seconde, `--ip` canonique et pied comme le mode last. Les échecs ne participent ni à l'appariement ni aux sessions. `-e/-E` acceptés (les échecs n'ont pas d'email : `-e` ne garde que des connexions, `-E` laisse passer les échecs). Incompatible avec `--failed` et `-a`/`-A` (code 2). Sans l'option, sortie, code et requêtes inchangés.
- `-G`/`--group` : une ligne par utilisateur (`ok N`, `ko N`, premier et dernier instant, `ip N` distinctes), tri par dernier instant ; seul = réussies, `--failed` = échecs, `--with-failed` = les deux. Sans appariement ni lecture des sessions ; respecte `--since`/`--until`/`--date-*` et `-n N`/`event_limit` (N derniers événements avant regroupement, lecture arrêtée après le N-ième ; comme `last -n N | uniq -c`). `-w` sans effet ; refusé avec `-f` et `-a`/`-A` (code 2).
- `lastb_render` remonté au niveau du module (partagé par `--failed` et `--with-failed`), sans changement de comportement.
- README : sections « Échecs mêlés » et « Regroupement par utilisateur », usage, codes de sortie, préfiltrage serveur.

## last-authentik 3.9.0 / authentik-ctl 1.3.1 — corrections de la 3e revue, pied de page sans arrêt réseau — 2026-12-16

last-authentik 3.9.0 :
- `-n`/`-l` : la lecture s'arrête juste après la N-ième ligne affichée (trois modes) ; le pied « authentik begins » ne change pas (début de l'historique du serveur, comme `wtmp begins`).
- `--failed` avec `-e`/`-E` : refusé (code 2) ; le nom saisi d'un échec n'a pas d'email, le filtre ne pouvait que tout masquer en silence.
- `--ip`/`--exclude-ip` : comparaison sur la forme canonique des adresses (IPv6 sous toutes ses écritures, zone `%`).
- Mode last : un `login` sans pk plus récent que ceux avec pk du même nom ne forme plus une seconde identité (plus de « still logged in » en double pour une seule session).
- `--` : ce qui suit est un nom d'utilisateur, aussi sous Python 3.10 et 3.11.
- `--since`/`--until`/`-t` : comparaison à la seconde, comme `last`.
- Instants absolus : secondes 60 et 61 acceptées (`AAAA-MM-JJ hh:mm:60`, `AAAAMMJJhhmm60`), comme `last`.
- Pied de page : une erreur réseau sur ses requêtes (liste déjà affichée) n'arrête plus la commande en code 3 : pied omis, avertissement d'une ligne sur stderr (`authentik begins : hôte:port cause (pied de page), pied omis`), code de sortie celui de la liste.

authentik-ctl 1.3.1 (module commun) :
- `events -l N` : lecture arrêtée à la N-ième ligne affichée.
- `sessions` et `events` : `--ip`/`--exclude-ip` comparés sur la forme canonique des adresses.

## authentik-ctl 1.3.0 — corrections de la 3e revue, messages réseau lisibles — 2026-12-16

authentik-ctl 1.3.0 et module commun (`last-authentik` en bénéficie déjà ; son numéro change au lot suivant) :
- Commandes « à relancer » : section `-s` reprise (sinon elles visaient une autre instance), forme `-y -- ARG…`, arguments protégés pour le shell.
- La question de confirmation `[o/N]` va sur stderr quand stdout n'est pas un terminal (`revoke … > fichier`, `| tee`).
- Jeton non superutilisateur : avertissement unique pour `sessions`, `revoke-user`, `disable-user` (liste possiblement incomplète) ; `sessions` et `revoke-user` lisent `users/me/` (+1 requête).
- Ctrl-C pendant la confirmation de `revoke` et `revoke-user` : élément en cours et éléments non traités affichés, comme `disable-user`.
- `revoke-user` : le filet ne retente pas une session déjà refusée (un seul message, un seul échec) ; son arrêt dit « sessions révoquées » seulement sans échec, sinon « N échec(s) », et nomme la session dont le DELETE était en vol. En interactif, la liste des sessions est relue avant l'utilisateur suivant après une confirmation.
- Configuration (les deux outils) : jeton avec espace, retour à la ligne ou caractère hors latin-1 et `url` sans `http(s)://` refusés (code 4, jeton jamais répété) ; `~/.authentikrc` présent mais illisible (droits, répertoire) : « Fichier de configuration illisible … », code 4 ; `dsn` invalide : le message nomme la section d'où il vient.
- stdin fermé sans `-y` : refus code 2 (au lieu d'une trace).
- Messages d'erreur réseau lisibles, une ligne : `Erreur réseau : hôte:port cause (étape)` (nom introuvable, connexion refusée, pas de route vers l'hôte, réseau injoignable, délais, coupure, TLS, proxy), sans l'URL ni ses paramètres ; code 3 et capture Sentry (exception brute) inchangés.

## authentik-ctl 1.2.3 — sortie d'erreur coupée ou pleine (3e revue) — 2026-12-16

- `revoke`, `revoke-user`, `disable-user`, `enable-user` : une sortie d'erreur coupée ou pleine (`2>&1 | head -1`, `2>/dev/full`) n'interrompt plus le travail (code 120 avant, arrêt au milieu de la boucle). Même protection que la sortie standard : écritures avalées, descripteur 2 redirigé vers /dev/null à la première erreur ; code de sortie = celui du travail. Les listes (`sessions`, `events`) sont inchangées.

## Docs — README et authentikrc.example : corrections de la 2e revue — 2026-12-16

- README : `sessions` liste aussi les sessions expirées ; `revoke-user` les compte et les révoque (question « Révoquer ces N session(s) »), `disable-user` et le filet ne comptent que les non expirées.
- README : nom d'utilisateur affiché en minuscules dans les trois modes de `last-authentik` et dans `events` (`last` garde la casse) ; `sessions` l'affiche tel quel.
- README et authentikrc.example : brand sans espace affiché entier, `None` si absent.
- README : section en double = code 4 ; `dsn` sans `sentry_sdk` = code 4 ; code 3 des commandes de modification (état de l'élément en cours) ; Ctrl-C pendant une requête ; filet de `revoke-user` (sessions illisibles = échec) ; uuid de `revoke` normalisé ; « nombre sans unité refusé » rattaché à util-linux 2.37.2.
- README racine (section Auth) : `sessions` = sessions authentifiées, expirées comprises.
- authentikrc.example : droits par commande précisés (disable-user : lecture et suppression de sessions pour le filet, view_user pour les noms) ; page_size, event_limit, timeout, dsn.

## authentik-ctl 1.2.2 / last-authentik 3.8.1 — corrections diverses (2e revue) — 2026-12-16

authentik-ctl 1.2.2 (et module commun) :
- `revoke-user` : un DELETE qui répond 404 est un succès (« déjà supprimée »), comme dans le filet ; `revoke UUID` garde le 404 comme échec.
- `revoke-user` : liste des sessions dédoublonnée par uuid (une session lue deux fois pendant le parcours des pages n'est plus un faux échec) ; filet final par utilisateur (relecture, révocation des restantes) comme `disable-user`, avec sa notice d'arrêt (erreur réseau ou Ctrl-C pendant le filet).
- `--ip` portant une zone (`fe80::1%eth0`) : plus transmise au serveur comme `client_ip` (HTTP 500), filtrage local seul.
- `page_size` négatif : code 4 (entier ≥ 0).
- `dsn` configuré sans `sentry_sdk` installé : message clair, code 4 (au lieu d'une trace).
- Message de `dsn` invalide : « dans [authentik] » sans « (ou [authentik]) » pour la section authentik.
- `--no-hide` : aide précisée (listes `sessions` et `events` seulement).

last-authentik 3.8.1 :
- Conversion d'un instant local comme `last` (mktime) : heure inexistante ou ambiguë à un changement d'heure (Paris 2026-03-29 02:30, Santiago 2026-09-06), quelle que soit la version de Python.
- Date hors de l'intervalle représentable (`9999-12-31 23:59:59`, `0001-01-01`) : « instant hors bornes », code 2.
- `hh:mm[:ss]` : un ou deux chiffres par champ (`9:30`), secondes jusqu'à 61, comme `last`.
- `-R5`, `-5R`, `-F5`, `-1R2`… : chiffres dans une grappe d'options sans valeur = `-n N`, comme `last`.
- Refus d'un uuid positionnel limité à la forme canonique 8-4-4-4-12 ; les autres formes sont des noms d'utilisateur.

## last-authentik 3.8.0 — appariement : limite des k logins supprimée, identité par pk, casse respectée — 2026-12-15

- « still logged in » : un login qui ne trouve aucune session (révoquée, supprimée sans logout) n'occupe plus la place d'un login plus ancien dont la session est active ; seul le nombre de sessions borne les « still ».
- Identité d'un utilisateur pour « still logged in » : son pk quand l'événement en porte un, sinon le pk que les événements déjà lus donnent à ce nom exact, sinon le nom exact. Un compte renommé (même pk) n'attribue plus la même session deux fois ; un événement sans pk ne lit plus `query_users` quand son pk est connu.
- Clé d'appariement login/logout et identité : nom exact, casse comprise : `Zed` et `zed` (deux comptes) ne sont plus confondus (un logout de l'un ne ferme plus le login de l'autre, sessions non partagées). L'affichage reste en minuscules.

## Docs — fichier de configuration d'exemple — 2026-12-15

- `authentikrc.example` : `~/.authentikrc` commenté (toutes les clés, section `-s` supplémentaire), avec où créer le jeton API dans Authentik (compte de service ou jeton d'un compte existant, copie de la clé, expiration), les droits nécessaires par commande et une vérification par `curl`. Référencé dans le README.

## authentik-ctl 1.2.1 — révocations jamais coupées par la sortie ou le réseau — 2026-12-15

- `revoke`, `revoke-user`, `disable-user`, `enable-user` : une sortie standard fermée (`| head`) n'interrompt plus le travail. SIGPIPE reste ignoré, la sortie devient muette (sans erreur à la fermeture), stderr reste utilisé, le code de sortie est celui du travail. `sessions` et `events` gardent la fin silencieuse (141).
- `revoke`, `revoke-user` et le filet de `disable-user` : erreur réseau sur un DELETE : la session est relue ; 404 = révoquée (`vérifié après l'erreur réseau`), 200 = échec pour cette session et on continue, illisible = arrêt code 3 avec l'état incertain de la session en cours et les sessions/arguments non traités (comme le Ctrl-C). Erreur réseau sur une lecture avant suppression : code 3 + non traités.
- `revoke-user` : Ctrl-C : l'indice de session est remis à jour pour chaque utilisateur (plus d'IndexError possible) ; une session dont le DELETE a abouti n'est plus annoncée incertaine.

## last-authentik 3.7.1 — nombre sans unité refusé, comme last — 2026-12-15

- Annule la 3.7.0 : un nombre sans unité (`--since -300`, `-t -5`, `--since '-1h 30'`) est de nouveau refusé (code 2). La 3.7.0 affirmait à tort que `last` le lit en secondes ; vérifié sur util-linux 2.37.2 : `last -s -300` répond `invalid time value`.
- Aide de `--since` : la forme `+N` est mentionnée (`±N<unité>`).

## last-authentik 3.7.0 — nombre sans unité comme last — 2026-12-15

- `--since`/`--until` relatifs : un nombre sans unité compte en secondes, comme `last` : `--since -300` (5 minutes), `-t -5`, `--since '-1h 30'` (1 h 0 min 30 s). Ils étaient refusés (code 2). Un nombre sans signe (`300`) reste refusé, comme dans `last`.

## last-authentik 3.6.0 — durées enchaînées comme last — 2026-12-15

- `--since`/`--until` relatifs : plusieurs durées additionnées, comme `last` : `--since '-1h 30min'`, `--since -1h30min`, `-t '+2d 3h'` (chaque nombre suivi de son unité, espaces facultatifs, un seul signe en tête pour toute la somme ; guillemets nécessaires si la valeur contient des espaces). Un second signe (`-1h -30min`) ou un nombre sans unité restent refusés (code 2). Durées simples : résultats inchangés.

## last-authentik 3.5.0 — unités ms et us comme last — 2026-12-15

- `--since`/`--until` relatifs : `ms`, `msec` (millisecondes) et `us`, `usec` (microsecondes) ajoutés, comme `last` (`--since -500ms`). Durées calculées en microsecondes, comme util-linux ; résultats des autres unités inchangés.

## last-authentik 3.4.0 — unités months et years comme last — 2026-12-15

- `--since`/`--until` relatifs : `month`, `months`, `y`, `year`, `years` ajoutés, en durées fixes comme `last` (util-linux) : mois = 30,44 jours, an = 365,25 jours (`--since -2months`, `-t -1y`). `ms` reste refusé (code 2).

## last-authentik 3.3.0 — unités s et m comme last — 2026-12-15

- `--since`/`--until` relatifs : unités `s`, `sec`, `second`, `seconds` (secondes), `m` (minutes, comme `last` : pas le mois) et `hr` ajoutées (`--since -30s`, `--since -5m`, `-t -2hr`). `months`, `years` et `ms` restent refusés (code 2).

## authentik-ctl 1.2.0 / last-authentik 3.2.0 — limites, filet, instants — 2026-12-15

- Limite négative refusée : `-l`/`-n` négatif (`last-authentik`, `authentik-ctl sessions`/`events`) → erreur argparse, code 2 ; `event_limit` négatif dans `~/.authentikrc` → message (section, clé, valeur), code 4. Elle n'affichait rien, sans erreur, code 0.
- `disable-user` : au filet de vérification des sessions, un `DELETE` qui répond 404 (session déjà supprimée par le serveur) est un succès (`UUID : déjà supprimée`), plus un échec code 1. `revoke` et `revoke-user` inchangés : un 404 y reste un échec.
- Avertissement « utilisateurs illisibles » seulement sur HTTP 401 ou 403 (droits du jeton) ; un compte supprimé (404) ou une autre erreur affiche ce seul compte en `#pk`, sans avertissement global.
- Événements dédoublonnés par `pk` entre les pages (`authentik-ctl events`, `last-authentik`, tous modes) : une page décalée par un événement créé pendant le parcours ne répète plus une ligne, ne la compte plus dans la limite et n'apparie plus un `logout` deux fois.
- `last-authentik` : `--sin -2days` / `--unt -1days` (abréviations sans ambiguïté) et `-Ft -2days` (grappe finissant par `-t`) acceptés comme `--since -2days`.
- `last-authentik --failed` : la ligne de secours (horodatage illisible) respecte `-R` (sans la colonne IP) et `-w` (sans troncature).
- Formes d'instant de `last` ajoutées à `--since`/`--until` : `AAAAMMJJhhmmss`, `hh:mm`, `hh:mm:ss` (aujourd'hui, heure locale), `tomorrow`.
- Sortie inchangée par ailleurs (comparée à la version précédente sur les bancs de test).

## Auth — documentation — 2026-12-15

README.md aligné sur le comportement réel du code (aucun changement de code ni de version) :
- anciennes options refusées par `last-authentik` (`-S/--sessions`, `--revoke/--revoke-user`, `-y/--yes`, tout uuid en positionnel, dont l'ancien `-R UUID`) ;
- `-t` est la forme courte de `--until` (`--since` n'en a pas) ; une date seule vaut minuit local (`--until` exclut le jour après 00:00, contrairement à `--date-max`) ; unités réellement acceptées (`min`, `h`, `d`, `w` et variantes), espace toléré ;
- `hideuser` : brand tel qu'affiché, entrée sans `%` (masque les sessions, aucun événement), `#pk` pour les comptes illisibles, nom saisi en `--failed` ;
- `nouseractip` appliqué par `last-authentik` et `authentik-ctl events`, pas par `sessions` ; `-i` sensible à la casse ;
- `authentik-ctl events` : filtres exacts, ni `--since`/`--until`, ni `-n`, ni positionnels ;
- table des codes de sortie complétée (1 : lecture impossible, uuid invalide renvoyé par le serveur, Ctrl-C des commandes de modification ; 2 : instant hors bornes, pas de sous-commande, hors terminal sans `-y`, uuid invalide à `revoke` ; 5 : forme inattendue ; 130) ;
- résolution des noms (filtre `username`, bascule sur `search`) ; formes de réponse inattendues précisées ; `last_used` absent ou illisible compté comme postérieur ; `created` illisible (écarté par les filtres de date et l'appariement, affiché tel quel sinon, ligne `--failed` sans heure).

## authentik-ctl 1.1.4 / last-authentik 3.1.1 — plantages — 2026-12-15

- `~/.authentikrc` invalide : message clair sur stderr (section, clé, valeur) et code 4, sans trace Python, pour `timeout` (nombre fini > 0 ; vide, illisible, 0, négatif, nan, inf refusés), `page_size`, `event_limit` (entiers ; vides ou illisibles refusés), `dsn` invalide (clé publique masquée dans le message), syntaxe INI invalide (option ou section en double, ligne sans `=`, pas d'en-tête de section) et fichier non UTF-8.
- `last-authentik` : instant relatif ou date hors des bornes de `datetime` (`-t +99999999days`, `--since "9999-12-31 23:59:59"` selon le fuseau) : erreur argparse, code 2, au lieu d'une trace `OverflowError`.
- `created` avec des espaces autour combiné à `--date-min`/`--date-max` : plus de trace ; le mode brut (`events`, `-a`) ne l'ignore plus en silence.
- Sortie dans un tube fermé (`| head`) : fin silencieuse comme les outils Unix (SIGPIPE à son action par défaut ; pendant une requête réseau il reste ignoré : connexion coupée = erreur réseau, code 3).
- Ctrl-C hors confirmation : listes (`sessions`, `events`, `last-authentik`) → `Interrompu.` sur stderr, code 130, sans trace ; `revoke` et `revoke-user` → `Interrompu.`, état de l'élément en cours (`état incertain` si le DELETE était parti), sessions ou arguments non traités listés, code 1.

## last-authentik 3.1.0 — appariement par brand, identité unique, -NOMBRE — 2026-12-15

- Appariement login/logout : la clé devient (utilisateur, IP, brand) ; le brand joue le rôle du tty de `last`. Un `logout` sur un brand ne ferme plus un `login` plus récent d'un autre brand (qui affichait une fin fausse tandis que le vrai `login` restait « still logged in »).
- `still logged in` : un utilisateur est une seule identité (son nom sans casse), qu'un `login` porte un pk ou non : une session n'est plus attribuée deux fois. Un événement sans nom d'utilisateur est compté par son pk.
- `-NOMBRE` (ex. `-5`) = `-n NOMBRE`, comme `last -5` (il était pris pour un nom d'utilisateur : sortie vide, code 0). Seulement en position d'option : la valeur d'une option (`-n -2`, `-u -5`, `--limit -3`, `-Fn -2`) et ce qui suit `--` ne sont pas touchés.
- Données sans brand différent ni pk mélangé : sortie inchangée (comparée à la version précédente sur les jeux de test).

## authentik-ctl 1.1.3 — revoke-user : résolution des utilisateurs comme disable-user — 2026-12-15

- `revoke-user` résout chaque argument comme `disable-user` (`#pk`, nom exact sensible à la casse, sinon égalité sans casse si un seul compte correspond) et choisit les sessions par pk, jamais par nom : `Zed` ne révoque plus aussi les sessions de `ZED`.
- Plusieurs comptes ne différant que par la casse : refus, à préciser par `#pk` (code 1).
- `revoke-user '#pk'` fonctionne quand les utilisateurs sont lisibles (il répondait « aucune session », code 0, sans rien révoquer). `#pk` n'exige pas la lecture du compte ; `users/<pk>/` en 404 = introuvable.
- Argument introuvable, ambigu ou recherche d'utilisateurs impossible (jeton sans droit de lecture) : message sur stderr et code 1, au lieu d'un faux « aucune session » en code 0.
- Un même compte (même pk) n'est traité qu'une fois ; un utilisateur résolu sans session reste « aucune session », pas un échec.
- Moins de requêtes : les comptes des autres sessions ne sont plus tous lus.

## authentik-ctl 1.1.2 / last-authentik 3.0.1 — événements robustes aux réponses inattendues — 2026-12-15

- Pages d'événements de forme inattendue (`results` null ou pas une liste d'objets, `pagination` pas un objet, corps liste) : `Réponse inattendue (événements, page N)`, code 5, au lieu d'une trace Python (`authentik-ctl events`, `last-authentik` tous modes).
- Champs d'un type inattendu (`action`, `client_ip`, `username`, `email`, nom du brand non textes ; `brand` pas un objet) : convertis en texte à l'affichage et aux filtres au lieu d'une trace Python. Même chose pour les champs des sessions et des comptes lus pour elles (`last_used`, `expires`, `last_ip`, `username`, `email`).
- `created` illisible avec `--date-min`/`--date-max` : événement écarté (comme un `created` absent) au lieu d'une trace Python.
- `last-authentik` : pied `authentik begins` omis si la pagination ou la dernière page sont de forme inattendue.
- Données valides : sortie inchangée (comparée à la version précédente sur les jeux de test).

## authentik-ctl 1.1.1 — disable-user / enable-user robustes aux pannes — 2026-12-15

- Erreur réseau sur le `PATCH` d'un compte : le compte est relu au lieu d'arrêter à l'aveugle ; appliqué = fait (filet des sessions compris), non appliqué = échec et compte suivant, illisible = code 3.
- Ctrl-C ou erreur réseau en cours de traitement : plus de trace Python ; message d'état du compte en cours (`non modifié`, `état incertain`, `désactivé, mais vérification des sessions restantes interrompue`), commande à relancer, liste des comptes non traités.
- Réponses de liste de forme inattendue (`results` null ou pas une liste d'objets, `pagination` pas un objet, corps liste) : traitées comme illisibles au lieu d'une trace Python (sessions : code 5, ou illisibles en mode souple ; recherche d'utilisateurs : échec du compte).
- Un pk renvoyé par le serveur qui n'est pas numérique est refusé (jamais de `PATCH users/None/`).

## authentik-ctl 1.1.0 — disable-user / enable-user (kick-ban / unban) — 2026-12-15

- `disable-user USER…` (alias `kick-ban`) : désactive des comptes (`PATCH users/<pk>/` `{"is_active": false}`) ; le compte est conservé mais ne peut plus se connecter, le serveur supprime ses sessions ; filet : sessions relues, celles qui restent révoquées une à une. Bloque l'utilisateur et coupe toutes ses sessions en une commande.
- `enable-user USER…` (alias `unban`) : réactive des comptes (`{"is_active": true}`).
- Résolution : nom exact (filtre `username`, sensible à la casse), sinon `search` puis égalité sans casse ; comptes ne différant que par la casse refusés (préciser par `#pk`) ; `#pk` accepté ; un même compte (même pk) traité une fois, `Zed` et `ZED` restant deux cibles.
- Refus de désactiver le compte du jeton (`users/me/`), et de tout compte si `users/me/` est illisible ; ligne de résumé du compte (`-f` : JSON) ; confirmation `[o/N]` par compte, `-y` obligatoire hors terminal (code 2) ; déjà inactif/actif : pas un échec ; compte déjà inactif : sessions restantes révoquées sans question.
- Code 1 si un compte échoue (introuvable, ambigu, refusé, non confirmé, refusé par le serveur — p. ex. 400 compte de service —, sessions restantes non révoquées ou illisibles).
- `authentik_common.py` : `find_user`, `current_user_pk`, `account_line`, `sweep_sessions`, `set_users_active`, `disable_users`, `enable_users`.

## last-authentik 3.0.0 — au plus près de last (lastb par --failed) — 2026-12-15

Changements incompatibles :
- Par défaut, n'affiche plus tous les événements mais les connexions réussies (`login`) au format de `last` : utilisateur, brand, IP, début - fin (durée), en heure locale, avec le pied `authentik begins …`. L'ancien affichage brut est conservé à l'identique dès que `-a` ou `-A` est donné (et dans `authentik-ctl events`).
- `-S`, `-R UUID`/`--revoke`, `--revoke-user`, `-y` retirés (passés dans `authentik-ctl sessions`, `revoke`, `revoke-user`) : refusés avec un renvoi (code 2). `-R` signifie désormais `--nohostname` ; un argument en forme d'uuid est refusé (code 2).
- Les arguments positionnels sont des noms d'utilisateur (= `-u`).

Nouveautés :
- Appariement login/logout (clé utilisateur + IP, approximatif) ; login sans logout : `still logged in` si l'utilisateur a des sessions authentifiées actives (non expirées, `last_used` ≥ heure du login, une session par login), sinon `gone - no logout` (sessions illisibles : avertissement, `gone`). Appariement fait avant les filtres : une sortie filtrée ou limitée est un sous-ensemble de la sortie complète.
- `--failed`/`--bad` : échecs de connexion façon `lastb` ; utilisateur affiché = nom saisi (`context.username`) quand il existe — un échec sur un nom inconnu, et tout échec en 2024.2, porte l'utilisateur anonyme dans `user` (vérifié dans le source d'Authentik).
- Options de `last` : `-n N` (= `-l`), `--since T`, `-t/--until T` (heure locale : date, date heure, today, yesterday, now, ±N min/hours/days/weeks), `-F/--fulltimes`, `--time-format notime|short|full|iso`, `-R/--nohostname`, `-w/--fullnames`. Format aligné sur `last` d'util-linux (`still logged in`, `gone - no logout`, durée `(J+HH:MM)`).
- `--no-hide` : ignore la clé hideuser, appliquée par défaut dans les trois modes.
- `--since` et `--date-min` arrêtent la pagination au premier événement plus ancien ; mode last : préfiltrage serveur `action=log` + `actions=login&actions=logout` (IP non transmise, pour l'appariement).
- Mode brut : mêmes sorties, codes et nombre de requêtes que 2.5.1 ; accepte en plus positionnels, `-n`, `--since/--until`, `--no-hide`.
- `authentik_common.py` : `parse_created`, `event_fields` (nom saisi en option), `event_selected`, `event_hidden` ; `list_events` (since, until, params, attempted) et `fetch_sessions` (soft) étendus sans changement pour `authentik-ctl` (sorties, codes, requêtes identiques).

## authentik-ctl 1.0.0 — nouvelle commande : sessions, révocation, événements — 2026-12-15

- Nouvelle commande `authentik-ctl` (même `~/.authentikrc`, même module commun `authentik_common.py` que `last-authentik`) avec des sous-commandes : `sessions` (ancien `last-authentik -S`), `revoke UUID…` (ancien `-R`), `revoke-user USER…` (ancien `--revoke-user`), `events` (affichage d'événements de `last-authentik`, tous types d'action par défaut). Sorties, codes de sortie et nombre de requêtes identiques aux anciennes options.
- Options globales `-s/--section`, `-V/--version` (sans config) et `--no-hide`, acceptées avant et après la sous-commande. Sans sous-commande : aide et code 2.
- `hideuser` appliqué par défaut à `sessions` (une entrée `utilisateur%brand` masque toutes les sessions de `utilisateur`, sans casse, `#pk` possible) et à `events` ; `--no-hide` le désactive. Jamais appliqué à `revoke` ni `revoke-user` (cible explicite). Les sessions masquées ne comptent pas dans la limite.
- `sessions` accepte `-n` comme alias de `-l`. `revoke`/`revoke-user` : `-y` obligatoire hors terminal (code 2).
- `authentik_common.py` : `list_sessions` gagne le paramètre `hide` (`last-authentik` inchangé : 2.5.1).

## last-authentik 2.5.1 — module commun authentik_common.py — 2026-12-15

- Code partagé déplacé dans `authentik_common.py` (lecture de `~/.authentikrc`, appels API, sessions, révocation, moteur d'événements et filtres), en préparation de la commande `authentik-ctl`. Aucun changement de comportement : options, messages, codes de sortie, sorties et nombre de requêtes identiques à 2.5.0 (une cinquantaine de cas comparés, dont confirmations interactives et appels Sentry).
- Le script charge le module à côté de son chemin réel : installer par lien symbolique vers le dépôt, le module doit rester dans le même répertoire.
- Release Sentry : `last-authentik@2.5.1` (nom et version du script appelant).

## last-authentik 2.5.0 — révocation de toutes les sessions d'un utilisateur (--revoke-user) — 2026-12-15

- **`--revoke-user USER`** (répétable) : révoque toutes les sessions de l'utilisateur (nom sans casse, ou `#pk` si le jeton ne lit pas les utilisateurs). Sessions affichées, puis une confirmation `[o/N]` pour l'ensemble ; une suppression par session, donc compatible 2024.2 (l'API de suppression groupée n'existe qu'en version récente).
- Utilisateur sans session : `aucune session`, pas un échec. Refus de confirmation ou suppression refusée par le serveur : code 1, les autres sessions sont traitées.
- uuid renvoyé par le serveur vérifié avant d'être mis dans le chemin du DELETE.
- Combinable avec `-R` ; mêmes règles de `-y` (obligatoire hors terminal) et d'options refusées. Messages d'erreur de `-R` inchangés.
- Confirmation, suppression et lecture des sessions mises en commun avec `-R` et `-S` ; sortie de `-S`, `-R` et des événements identique à 2.4.0.

## last-authentik 2.4.0 — révocation de session (-R) — 2026-12-15

- **`-R UUID`/`--revoke UUID`** (répétable) : révoque une session authentifiée (`DELETE /api/v3/core/authenticated_sessions/<uuid>/`, même chemin en 2024.2 et en version actuelle). La session est d'abord lue et affichée, puis confirmée par `[o/N]`.
- **`-y`/`--yes`** : sans confirmation ; obligatoire hors terminal (sinon code 2, rien n'est envoyé). Seul avec `-R`.
- L'uuid est validé et normalisé (une chaîne comme `../users/1` ne peut pas viser une autre ressource) ; doublons traités une fois.
- Avec `-R`, seuls `-s`, `-f`, `-y` sont acceptés (code 2 sinon).
- Code **1** si au moins une session n'est pas révoquée (introuvable, non confirmée, refus du serveur) ; les suivantes sont quand même traitées. Ctrl-C à la question : arrêt, rien d'autre n'est révoqué.
- Ligne de session et lecture du nom d'utilisateur mises en commun avec `-S` ; sortie de `-S` et des événements identique à 2.3.0.

## last-authentik 2.3.0 — sessions authentifiées (-S) — 2026-12-15

- **`-S`/`--sessions`** : liste les sessions authentifiées (`/api/v3/core/authenticated_sessions/`), la plus récemment utilisée d'abord : utilisateur, dernière IP, dernière utilisation → expiration, navigateur/système, pays et ville, uuid. Compatible Authentik 2024.2 et version actuelle (champs vérifiés dans le source).
- Filtres : `-u`/`-U`, `-e`/`-E`, `--ip`/`--exclude-ip`, `-l`, `-f` ; les autres options sont refusées avec `-S` (code 2).
- Nom et email lus sur `/api/v3/core/users/<pk>/` (cache par utilisateur) ; jeton sans ce droit : `#pk` affiché et un avertissement unique sur stderr.
- Nouvelles clés `query_authsess` (rétablie) et `query_users`.
- Requête HTTP et gestion d'erreur mises en commun (`api_get`) ; sortie des événements identique à 2.2.1 sur 13 combinaisons d'options.

## last-authentik 2.2.1 — code mort retiré — 2026-12-15

- Retirés : clé lue mais inutilisée `query_authsess`, liste `filtered`, code en commentaire (anciens filtres, anciens affichages, bloc final), branche `elif …: 1`, alias `kwhat`, lignes vides finales.
- `cpt` (compteur et drapeau d'arrêt à la fois) scindé en `shown` (lignes affichées) et `done` (limite atteinte ou `--date-min` dépassée).
- Aucun changement de comportement : sortie et code de sortie identiques à 2.2.0 sur 26 combinaisons d'options.

## last-authentik 2.2.0 — préfiltrage côté serveur — 2026-12-15

- **Pagination** : `page_size` (nouvelle clé, défaut 100, plafonné par le serveur) au lieu de la taille par défaut d'Authentik ; tri `ordering=-created` demandé explicitement.
- **Un seul `-a`** : envoyé en paramètre `action` (sous-chaîne sans casse côté Authentik, ⊇ filtre local).
- **Une seule `--ip` valide** : envoyée en paramètre `client_ip` ; une valeur qui n'est pas une IP (`None`…) n'est pas envoyée (le serveur répondrait par une erreur SQL).
- **`--date-min`** : la pagination s'arrête au premier événement plus ancien.
- Le filtrage local reste entier : sortie identique à 2.1.14 sur 22 combinaisons d'options (450 événements simulés) ; requêtes divisées par 4 à 23 selon les filtres.
- Non transmis : `-u` (sensible à la casse côté serveur), `-b` (nom complet côté serveur), `-i` (`search` = langage de requête selon la version).

## last-authentik 2.1.14 — avertissement RequestsDependencyWarning masqué — 2026-12-15

- **`RequestsDependencyWarning`** (`urllib3 (…) or chardet (…) doesn't match a supported version!`) : masqué, lui seul, par un filtre sur son message posé avant `import requests`. Il apparaît quand le `requests` du système (apt) cohabite avec un `urllib3` plus récent installé par pip. Le mélange reste : mettre `requests` à jour au même endroit que `urllib3` reste la vraie correction.

## last-authentik 2.1.13 — dates invalides refusées — 2026-12-15

- **`--date-min`/`--date-max`** : une date mal formée ou impossible est refusée par argparse (message clair, code **2**, avant tout appel API) au lieu d'une `ValueError` au premier événement lu. Aide : bornes incluses, date UTC.

## last-authentik 2.1.12 — listes de configuration et casse — 2026-12-15

- **`nouseractip`, `hideuser`** : espaces autour des virgules ignorés (`a, b` masquait `a` mais pas `b`), entrées vides ignorées, comparaison insensible à la casse (une majuscule dans le nom d'utilisateur ne masquait jamais rien).
- **`-u`/`-U None`** : trouvent enfin les événements sans utilisateur (la valeur `None` n'était pas comparée en minuscules).
- **`--ip`/`--exclude-ip`** : insensibles à la casse (IPv6, `None`).

## last-authentik 2.1.11 — -l 0 = sans limite — 2026-12-15

- **`-l 0`** : affiche tout ; était ignoré (0 pris pour « absent ») et `event_limit` de la configuration s'appliquait.

## last-authentik 2.1.10 — -h/-V sans configuration, dsn par section — 2026-12-15

- **`-h`/`-V`** : fonctionnent sans `~/.authentikrc` (la configuration est lue après les options ; sortait avant en code 4). Message « No config file » envoyé sur stderr.
- **`dsn`** : lu dans la section `-s`, sinon dans `[authentik]` comme avant.

## last-authentik 2.1.9 — configuration incomplète détectée — 2026-12-15

- **Section `-s` absente, `url` ou `token` absent ou vide** : message clair sur stderr et code **4** (comme un fichier absent) au lieu d'une `MissingSchema` sur l'URL `None/api/…` ou d'un appel avec `Bearer None`.
- **`url` terminée par `/`** : la barre finale est retirée (évite `//api/v3/…`).

## last-authentik 2.1.8 — réponse HTTP en erreur : code 5 — 2026-12-15

- **Réponse HTTP ≠ 200** (jeton refusé, erreur serveur…) : message `Mauvaise réponse : HTTP <code> <raison> : <300 premiers caractères>` sur stderr et code **5** ; sortait avant en code 0, sur stdout, avec seulement `<Response [403]>`.
- **Réponse 200 non JSON** (mauvaise `url`, page de proxy…) : message sur stderr et code 5 au lieu d'une trace Python.

## last-authentik 2.1.7 — délai HTTP et erreur réseau — 2026-12-15

- **Requête HTTP** : délai maximum (clé `timeout`, défaut 30 s) ; le script ne peut plus rester bloqué indéfiniment.
- **Erreur réseau** (connexion refusée, délai dépassé…) : message `Erreur réseau : …` sur stderr et code **3** au lieu d'une trace Python ; toujours envoyée à Sentry si `dsn` est défini.

## last-authentik 2.1.6 — séquence d'échappement invalide — 2026-12-15

- **Colonne application\\outpost\\action** : `'\{'` → `'\\{'` ; plus de `SyntaxWarning: invalid escape sequence` au lancement sous Python ≥ 3.12. Affichage inchangé.

## last-authentik 2.1.5 — -e/-E réparés — 2026-12-15

- **`-e`/`-E`** : lisaient `email` au premier niveau de l'événement (`KeyError` systématique) ; lisent maintenant `user.email`, comparé en minuscules. Événement sans email : jamais trouvé par `-e`, jamais exclu par `-E`.

## last-authentik 2.1.4 — --exclude-ip réparé — 2026-12-15

- **`--exclude-ip`** : testait la liste de `--ip` au lieu de la sienne — seul, plantage `TypeError` ; avec `--ip`, excluait les IP de `--ip`. Exclut maintenant les IP données (`None` = événements sans IP).

## last-authentik 2.1.3 — champs null dans un événement — 2026-12-15

- **`user`, `action`, `context`, `authorized_application`, `auth_method_args`, `outpost` à `null`** : plus d'`AttributeError` ; lus par `newGet` (ou `or ''`), un utilisateur absent s'affiche `None` comme avant.

## last-authentik 2.1.2 — -b/-B insensibles à la casse — 2026-12-15

- **`-b`/`-B`** : le brand de l'événement est comparé en minuscules, comme les valeurs données (`-b Default` trouve enfin le brand par défaut ; `Other.example.com` est trouvé par `-b other.example.com`).

## last-authentik 2.1.1 — event sans brand — 2026-12-15

- **Brand absent, `null` ou nom sans espace** : plus de `IndexError`/`AttributeError` ; affiché `None` (absent) ou le nom entier (sans espace). Un nom à plusieurs espaces garde tout ce qui suit le premier mot.

## last-authentik 2.1.0 — numéro de version — 2026-12-15

- **`__version__`** dans le script, option **`-V`/`--version`** ; la release Sentry suit cette version (était `2.0` en dur).
