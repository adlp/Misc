# Changelog — Tools

## watermark 1.0.1 — signaux sans temporaire oublié, boucle de liens refusée, XMP des PNG plus précis — 2026-12-17

- **Corrigé** : fenêtres de signal. Un `SIGTERM`/`SIGHUP`/`SIGINT` reçu entre la création du fichier temporaire et l'entrée dans le `try`, pendant le nettoyage (entre le test d'existence et la suppression) ou pendant la suppression du répertoire temporaire d'un PDF laissait un `.watermark.*` ou un `/tmp/watermark.*`. Les signaux sont maintenant masqués (laissés en attente) pendant ces instants et livrés juste après, le calcul restant interruptible. Un signal arrivé avant le renommage annule toujours l'opération (destination intacte, code `128` + signal) ; un signal arrivé après `os.replace` est ignoré : la destination est complète, code retour `0` (et non plus `143`).
- Import comme module : quand `main()` est appelée depuis un autre programme Python, le masque de signaux et les gestionnaires de SIGTERM/SIGHUP/SIGINT de l'appelant sont rétablis au retour, succès comme erreur. Un signal reçu après le remplacement de la destination ne fait toujours pas échouer (`main()` renvoie `0`). Lancé en commande, comportement inchangé.
- **Corrigé** : une boucle de liens symboliques en destination (`a → b → a`, avec `-f`) était remplacée par un fichier ordinaire, code `0`. Elle est refusée comme `cp` (« trop de niveaux de liens symboliques », code `1`, rien de modifié) ; un lien cassé avec `-f` crée toujours sa cible.
- **Corrigé** : retrait de `tiff:Orientation` dans le XMP des PNG. Seuls les préfixes réellement liés à l'espace de noms TIFF sont traités (un `tiff:` lié à un autre espace n'est plus touché), le texte, les commentaires et les CDATA qui contiennent `tiff:Orientation="6"` ne sont plus altérés, et l'élément à contenu structuré (`<tiff:Orientation rdf:parseType="Resource">…</tiff:Orientation>`, ou avec attributs quelconques) est retiré. Traitement par parcours des balises, sans re-sérialisation (préfixes inchangés) ; le XMP obtenu est validé bien formé, sinon (ou si le XMP d'origine ne l'était pas) repli sur l'ancien retrait textuel.
- XMP des PNG, performance : le parcours des balises est en temps linéaire (une liaison d'espace de noms n'est empilée qu'une fois et dépilée à la fermeture de son élément). Un XMP piégé d'environ 1 Mo est traité en 0,24 s.
- XMP des PNG : une déclaration `xmlns:…` de l'espace TIFF écrite avec des références de caractères (ex. `&#47;` pour `/`) est reconnue. Seules les cinq entités XML et les références numériques sont décodées (pas les entités HTML).
- Doc : avec `-f` sur un lien symbolique, c'est le répertoire de la cible (et non celui du lien) qui doit être accessible en écriture.

## watermark 1.0 — création — 2026-12-17

- **Nouveau** : pose un filigrane texte sur un JPEG, un PNG ou un PDF (`watermark [options] source "texte" destination`).
- Format reconnu au contenu de la source ; destination de même format, avec extension correspondante (`.jpg`/`.jpeg`/`.jpe`/`.jfif`, `.png` ou `.pdf`, casse indifférente).
- Refus si la destination existe sans `-f` (lien symbolique cassé compris), ou si elle est la source. Écriture atomique (fichier temporaire puis renommage, supprimé aussi sur SIGTERM/SIGHUP/SIGINT : code `128` + signal, `143` pour SIGTERM). Avec `-f`, la destination écrasée garde ses droits (`0600` reste `0600`) et un lien symbolique est suivi comme `cp` (le lien reste un lien). Un texte ou un nom de fichier commençant par `-` se passe après `--`.
- Diagonale montante bas-gauche → haut-droite par défaut (propre à chaque page ou image), mosaïque avec `-t` (PDF : sur la TrimBox) ; angle (`-a`), couleur (`-c`), opacité (`-o`), police (`-p`), `\n` = retour à la ligne.
- JPEG : orientation EXIF appliquée, profil ICC, EXIF et DPI conservés ; niveaux de gris conservés (couleur convertie en gris), CMYK converti en RGB sans profil ICC ; qualité `-q`.
- PNG : même traitement que le JPEG, transparence conservée (le texte se pose aussi sur les zones transparentes, composition alpha sans halo ; RGBA et LA gardés, palette ou `tRNS` convertis en RGBA, 16 bits ramené à 8 bits, `tRNS` conservé : exact en gris, sur l'octet haut en RGB donc approximatif ; `tiff:Orientation` retiré du XMP) ; profil ICC, EXIF, DPI et textes (`tEXt`/`zTXt`/`iTXt`) conservés ; autres chunks non repris, APNG réduit à sa première image ; `-q` sans effet.
- PDF : filigrane en image transparente superposée par qpdf (`--overlay`), pages non rastérisées (texte sélectionnable) ; résolution `-r`. Pages de tailles différentes, rotation (`/Rotate`), CropBox et TrimBox gérées (lues par `pdfinfo`) : filigrane centré sur la zone visible, à l'endroit dans le sens d'affichage, jamais hors de la TrimBox (limite de `qpdf --overlay`) ; une CropBox ou une TrimBox qui dépasse la MediaBox décale le centrage (non corrigé). Nombre de pages lu par `qpdf --show-npages`, sortie refusée si `qpdf` n'écrit pas autant de pages.
- PDF protégé par mot de passe refusé (« PDF illisible ») ; PDF chiffré à mot de passe utilisateur vide accepté, sortie toujours chiffrée ; avertissements de qpdf affichés sur stderr, code 0.
- Codes de sortie : `0` succès, `1` erreur (message sur stderr), `2` option invalide. Texte vide refusé. `-q` ignoré hors JPEG, `-r` ignoré hors PDF.
- Dépendances : Pillow ; pour le PDF, `qpdf` et `pdfinfo` (poppler-utils). Police par défaut DejaVu Sans Bold.

## cronMutt 0.27 — clef nextcloud_prefix (chemins Nextcloud relatifs) — 2026-12-16

- **Nouveau** : clef `nextcloud_prefix`, dans le fichier de configuration seulement (pas d'option de ligne de
  commande), dans `[default]` et/ou une section (même priorité que les autres clefs : section > `[default]`). Quand
  `-n` / `nextcloud_url` n'est pas une URL complète, l'URL visée est `préfixe/chemin`, avec un seul `/` à la jonction.
  Exemple : préfixe `https://cloud.ex.org/remote.php/dav/files/moi/Backups/` et `-n serveurA/rapport.txt` ⇒
  `https://cloud.ex.org/remote.php/dav/files/moi/Backups/serveurA/rapport.txt`.
- **Compatibilité** : une URL complète (`http://` ou `https://`, casse indifférente) est gardée telle quelle et le
  préfixe est ignoré ; préfixe absent ou vide : comportement inchangé.
- Le préfixe seul n'active pas Nextcloud (aucun dépôt) ; la règle « `-n` et `-N` vont ensemble » reste celle de l'URL.
- L'URL effective est calculée après la fusion des couches et sert partout : dépôt (PUT), nom de la pièce jointe en
  cas d'échec, messages. Le préfixe n'est affiché qu'en debug.
- **Correctif** : `nextcloud_auth` venu du fichier de configuration, sans aucune URL (ni `-n` ni `nextcloud_url`), ne
  déclenche plus « -n et -N vont ensemble » ni « **Output non sauvé** » : pas de dépôt, aucun message, comme sans
  Nextcloud. Inchangés : `-N` en ligne de commande sans URL, et URL sans auth, restent « incomplet ».
- `-h` : ligne `-n` complétée ; docstring du module à jour. `cronMuttrc.example` : `nextcloud_prefix` et section
  utilisant un `nextcloud_url` relatif.

## cronMutt 0.26.2 — performance : grosse sortie assemblée par join — 2026-12-16

- **Correctif** : une sortie de centaines de milliers de lignes était quasi bloquante sous Python 3.11+, car la
  concaténation `+=` au niveau module n'y est plus optimisée (quadratique). La sortie est désormais assemblée par
  `"".join(...)`. Le correctif 0.24.3 du mode tee n'était pas en cause.

## cronMutt 0.26.1 — sécurité : plus de secret recopié dans les erreurs de configuration — 2026-12-16

- **Correctif** : le message `clef inconnue "X" dans [section] de <fichier>` recopiait le nom de clef lu (en
  minuscules). Une ligne mal formée dont le début est un secret (`MonMotDePasse:suite`, mot de passe collé seul sur une
  ligne `p4ss=`) le faisait apparaître sur stderr, donc dans les mails de cron (`-C` fatal comme `~/.cronMuttrc`
  implicite). Le message est désormais `clef inconnue ligne 12 dans [modeleA] de <fichier>` : section et numéro de
  ligne, jamais le nom. Numéro retrouvé par un parcours du texte aux règles de `configparser` (en-têtes, commentaires
  `#`/`;`, lignes de continuation, clef = texte avant le premier `=` ou `:`) ; non retrouvé : message sans numéro. Si la
  clef est proche d'une clef connue (`difflib`, seuil 0,75) : ` (voulait-on dire subject ?)`, avec la seule clef connue.
- **Booléen invalide** : `valeur booléenne invalide pour even_empty ligne 5 dans [default] de <fichier> (…)` ; la
  valeur n'est plus affichée (elle pouvait être un secret collé au mauvais endroit).
- **Clef en double** : `<fichier> ligne N : clef en double dans [section]` ; le nom de la clef n'est plus affiché.
- Inchangés : codes de retour, noms de section, chemin du fichier, autres messages.

## cronMutt 0.26 — ~/.cronMuttrc implicite, règle de section sans section demandée — 2026-12-16

- **Fichier implicite** : sans `-C`, cronMutt lit `~/.cronMuttrc` (`$HOME`) s'il existe. Absent : silence, comportement
  de la 0.25.2. Invalide (illisible, répertoire, erreur de syntaxe INI, clef inconnue, booléen invalide, texte hors
  section…) : avertissement `cronMutt: attention, <chemin> ignoré : <raison>` sur stderr, fichier ignoré en entier, et
  cronMutt continue avec les valeurs internes et les arguments (la commande est lancée, code retour inchangé). Aucune
  valeur d'un fichier invalide n'est appliquée, et aucun secret n'est affiché. L'avertissement de droits
  (`nextcloud_auth` lisible par d'autres) vaut aussi pour ce fichier. Avec `-C`, le fichier implicite n'est pas lu ;
  les erreurs de `-C` restent fatales (code 123, rien n'est lancé), messages inchangés.
- **Sans section demandée** (fichier implicite, `-C fichier`, `-C fichier:`) : `[default]` seule si le fichier a un
  en-tête `[default]` (même vide), sinon la première section du fichier, sinon rien. `-C fichier:default` reste
  `[default]` seule ; `-C fichier:section` est inchangé (`[default]` puis la section). Présence de `[default]` détectée
  en relisant le texte avec une section par défaut factice (`[default]` devient une section ordinaire de `sections()`),
  sans regex maison : commentaires et lignes de continuation sont traités par `configparser`.
- Interne : `loadConfigFile` lève `ConfigFileError` au lieu de quitter ; l'appelant décide (fatal pour `-C`,
  avertissement pour le fichier implicite).
- `-h` : ligne `-C` complétée (défaut `~/.cronMuttrc`, règle sans section). `cronMuttrc.example` : nom conseillé
  `~/.cronMuttrc`, chargé sans `-C`.

## cronMutt 0.25.2 — aide : -o no documenté — 2026-12-08

- **`-h`** : ligne sous `-o` pour la valeur `no` (aucun mail quand tout va bien ; échec ou Nextcloud en échec : mail aux `-d`). Aucun changement de logique.

## cronMutt 0.25.1 — aide : nom des clés du fichier de configuration — 2026-12-08

- **`-h`** : chaque option affiche la clé correspondante du fichier `-C` (`[subject]`, `[to]`…) ; ligne `-C` complétée par `[default]` puis `[section]`. Aucun changement de logique.

## cronMutt 0.25 — fichier de configuration -C fichier[:section] — 2026-12-08

- **`-C fichier[:section]`** : les options peuvent être lues dans un fichier INI (`configparser`, sans interpolation :
  un mot de passe peut contenir `%`). Découpage sur le dernier `:`, `~` développé. Priorité : valeurs par défaut <
  `[default]` < `[section]` < ligne de commande ; la ligne de commande est lue d'abord dans un dict, le fichier
  appliqué dessous, et les valeurs dérivées (`From` = `Reply-To`, md5 du sujet pour `In-Reply-To`, `Reply-To` posé
  seulement si donné…) sont calculées après la fusion.
- Clefs : `subject`, `to`, `ok_to`, `reply_to`, `from`, `message_id`, `in_reply_to`, `command`, `content_type`,
  `encoding`, `nextcloud_url`, `nextcloud_auth`, `even_empty`, `hide_command`, `keep_subject`, `tee`, `debug`
  (booléens : true/false, yes/no, 1/0, on/off). `tee` absent = détection automatique comme avant.
- **Erreurs** (code 123, rien n'est lancé ni envoyé) : fichier absent ou illisible, syntaxe INI, section absente, clef
  inconnue dans `[default]` ou dans la section demandée, booléen invalide. Les messages ne recopient jamais une ligne
  du fichier.
- **Sécurité** : avertissement sur stderr si le fichier est lisible par le groupe ou les autres et contient
  `nextcloud_auth` ; la valeur n'est jamais affichée, debug compris.
- Nouveau `cronMuttrc.example` ; le TODO « fichier de mode » est réalisé.

## cronMutt 0.24.3 — tube de sortie fermé, pièce jointe ou mutt en échec, requests optionnel — 2026-12-08

- **Mode tee, stdout fermé** (`cronMutt -T -e '…' | head -1`) : le `BrokenPipeError` tuait le thread de lecture, plus
  personne ne vidait le tube de la commande, qui bloquait pour toujours. L'affichage est désormais coupé au premier
  échec (stdout redirigé vers `/dev/null`, pas de « Exception ignored » à la sortie) ; les deux flux continuent d'être
  capturés jusqu'à la fin de la commande.
- **Pièce jointe impossible à créer** (`/tmp` plein ou en lecture seule, nom d'URL valant `.` ou `..`) : le mail part
  quand même, sans `-a` ; le corps dit que la pièce jointe n'a pas pu être créée et pourquoi (aussi sur stderr).
  `nextcloudFileName` rejette `.` et `..` (nom par défaut `cronMutt-output.txt`). Répertoire temporaire `cronMutt.*`
  supprimé dans tous les cas (`try/finally`).
- **mutt absent ou non lançable** : message `cronMutt: mutt introuvable/non lancé : …` sur stderr au lieu d'un
  traceback ; le code retour de cronMutt reste celui de la commande.
- **`requests` importé seulement pour `-n`/`-N`** : son absence ne fait plus planter les tâches cron qui n'utilisent
  pas Nextcloud. Avec `-n`/`-N`, c'est un dépôt en échec (« module python requests absent ») et le mail de secours part.

## ovpnMgmt 1.4 — un seul tableau, certificats, clusters, --full — 2026-10-08

- **`list -o`** : les non connectés entrent dans le même tableau que les connexions, avec `___` pour adresse,
  connecté depuis, durée, reçu, envoyé et CID, l'IP réservée entre parenthèses, et une colonne `État` (connecté,
  non connecté, banni le …, désactivé (ccd), partiel « … sur A »). Bilan unique : connexions, non connectés, masqués.
- **Colonne `Certificat`** pour tous les clients, connectés compris, dès qu'un serveur a `openvpn_config` : fin de
  validité et jours restants, « expiré le », « révoqué le », « hors PKI ». L'`index.txt` garde désormais l'état de
  chaque certificat (le meilleur par nom en cas de renouvellement).
- **`--full`** (implique `-o`) : seuls à montrer les non connectés au certificat révoqué ou expiré ; sans lui, ils
  sont comptés « masqués ».
- **Clusters** : clé `cluster = nom` ; ses serveurs traités ensemble ne montrent qu'une fois chaque nom (non connecté
  au nom du cluster s'il n'est connecté sur aucun serveur ; plusieurs sessions d'un même nom sur une ligne,
  « connecté (N sessions) »). `-s cluster` et `default = cluster` prennent tous ses serveurs ; `servers` les montre.
- **JSON** de `list` : une seule liste (champ `connected`, `state`, certificat), à la place de l'objet
  `{"connected", "offline"}` de la 1.2.
- Testé sur deux serveurs OpenVPN 2.5.11 réels en cluster (PKI partagée, ccd et ipp.txt propres à chacun),
  `--watch` compris.

## ovpnMgmt 1.3 — killban, unban, bans — 2026-10-08

- **`killban CIBLE…`** : bannit des clients, connectés ou non, puis coupe leurs connexions en HALT. Le ban est un
  `disable` précédé d'une marque ovpnMgmt (date, auteur) dans le fichier `client-config-dir` du client, relu par
  OpenVPN à chaque connexion : le client est refusé (`AUTH_FAILED`) jusqu'au `unban`, sans redémarrer le serveur. Cible
  par nom, ou par adresse / IP VPN / `--cid` d'une connexion en cours ; ban posé avant la coupure, sur chaque serveur
  traité ; confirmation au-delà d'un nom. Répertoire ccd déduit d'`openvpn_config` ; refus explicite sans
  `client-config-dir`. Écriture par `sudo -n` avec `sudo = yes`.
- **`unban NOM…`** : retire seulement les lignes marquées par ovpnMgmt ; fichier créé par le ban supprimé ; `disable`
  posé à la main gardé et signalé.
- **`bans`** : clients bannis (date, auteur) ou désactivés à la main. `unban` et `bans` n'ouvrent pas le management.
- `list -o` : état « banni le … » ; `list` : IP VPN `-` et une note pour une connexion sans IP (en cours ou refusée,
  qu'OpenVPN retire sous quelques secondes).
- Testé sur OpenVPN 2.5.11 réel : client banni refusé à la reconnexion (« rejected due to 'disable' directive »,
  client arrêté sur `AUTH_FAILED`), revenu après `unban` ; ban d'absents (fichier créé, fichier existant sans fin de
  ligne), `disable` manuel respecté, ban et unban via ssh avec sudo, serveur sans `client-config-dir` refusé.

## ovpnMgmt 1.2 — utilisateurs non connectés — 2026-10-07

- **`list --offline` (`-o`)** : table « Non connectés » sous les connexions (nom, IP réservée, fin du certificat,
  sources, état), `--json` en `{"connected", "offline"}`, aussi en `--watch`.
- Source : clé `openvpn_config` (configuration du serveur OpenVPN, lue via ssh en un appel, ou `local:` pour une
  copie locale) ; utilisateurs déduits de l'`index.txt` de la PKI à côté du `ca` (ou `pki_index`), du
  `client-config-dir` (`disable`, `ifconfig-push`) et de l'`ifconfig-pool-persist`. Certificat du serveur retiré ;
  révoqués et expirés comptés, pas listés. Clé `sudo = yes` : lecture par `sudo -n`.
- Fichier non lu : note sur stderr ; configuration illisible ou `openvpn_config` absent : erreur pour ce serveur,
  les autres sont traités.
- Testé sur OpenVPN 2.5.11 réel (PKI avec valides, révoqué, expiré et certificat serveur ; ccd avec `disable`,
  `ifconfig-push` et `DEFAULT` ; ipp.txt) : lecture locale, via ssh avec sudo, et `local:` pour un serveur ssh.

## ovpnMgmt 1.1 — plusieurs serveurs à la fois — 2026-10-07

- **Plusieurs serveurs** : `-s a,b` ou `-s a -s b`, `-a` pour tous, ou `default = a, b` dans `[ovpnMgmt]`. Une
  connexion par serveur, ouvertes et interrogées en parallèle : la même commande part sur chacun en même temps.
- Réponses réunies : `list` en un tableau avec colonne `Serveur` (et champ `server` en `--json`, durée calculée sur
  l'heure de chaque serveur), `--watch` sur tous avec le débit, `info` en colonnes, `log` fusionné par date et préfixé
  `[serveur]` (`-f` suit tous les serveurs), `kill` cherché sur tous avec une seule confirmation, `verb` / `mute` /
  `hold` / `signal` en lignes `[serveur] …`, `raw` en sections ; `shell` refusé au-delà d'un serveur.
- Un serveur injoignable n'empêche pas les autres : erreur sur stderr, code retour `1`.
- `log 0` : aucun historique (OpenVPN refuse `log 0`, il n'est pas envoyé), pour `log 0 -f`.
- Un seul serveur : sortie inchangée. Testé sur deux serveurs OpenVPN 2.5.11 réels (TCP avec mot de passe et socket
  unix via commande ssh) : un serveur muet parmi trois coûte son délai (2 s) et pas la somme, kill sur deux serveurs
  en parallèle, `log 0 -f` reçoit les deux serveurs.

## ovpnMgmt 1.0 — pilotage d'OpenVPN par son management — 2026-10-07

Nouvel outil, Python sans dépendance.

- **Connexion** : directe (TCP, socket unix), par `ssh -W hôte:port` (rien à installer sur le serveur) ou par une
  commande lancée via ssh (socket unix : `socat - UNIX-CONNECT:…`). Mot de passe du management (`password_file`),
  y compris le cas « mot de passe faux » où OpenVPN repose la question sans `ERROR`. Erreurs de ssh citées.
- **Configuration INI** : un serveur par section, serveur par défaut dans `[ovpnMgmt]`, `-s` pour un autre ;
  modèle `ovpnMgmt.conf.example`.
- **Commandes** : `list` (durée, octets, `--sort`, `--long`, `--json`, `--watch` avec débit), `kill` (nom, adresse,
  IP VPN, CID ; RESTART ou `--halt` ; confirmation au-delà d'une connexion ; attend la fermeture effective), `info`,
  `log` (`-f`), `verb`, `mute`, `signal` (confirmation), `hold`, `raw`, `shell`, `servers`.
- Session de management déjà occupée (OpenVPN n'en sert qu'une) : message explicite au lieu d'un simple délai.
- Testé contre OpenVPN 2.5.11 réel (deux serveurs, trois clients, dans un espace de noms réseau sans root) : en
  direct TCP avec mot de passe, socket unix direct, `ssh -W` et commande via ssh (faux `ssh` reproduisant OpenSSH),
  commande locale ; kill RESTART / HALT / par IP avec et sans confirmation ; erreurs (mot de passe absent ou faux,
  port fermé, ssh injoignable, serveur muet, serveur inconnu).

## checkssl 1.5 — IP du serveur interrogé — 2026-10-05

- Ligne `Serveur interrogé : <IP> port <N>` pour un serveur : l'adresse qui a réellement fourni le certificat.
- Pour la connaître, checkssl résout lui-même l'hôte (`getent ahosts`, ordre du système comme openssl) et essaie les
  adresses une à une jusqu'à recevoir un certificat ; chaque échec est signalé sur stderr. Avec `-i`, seule cette IP.
- Messages d'erreur plus précis : « Résolution DNS impossible pour <hôte> », et la liste des adresses essayées quand
  aucune ne répond.

## whosshkey 1.4 — comptes d'annuaire (LDAP, SSSD) — 2026-09-30

- **Comptes d'annuaire** : la liste des comptes venait de `getent passwd` sans argument, qu'un annuaire (SSSD avec
  `enumerate = false`, le défaut ; LDAP, FreeIPA, AD) ne remplit pas. Ses comptes n'avaient aucun fichier de clefs
  lu : leurs connexions sortaient en « clef inconnue », avec « compte sans répertoire personnel connu » alors que le
  répertoire existe. Les comptes vus dans les logs sshd sont maintenant demandés un par un (`getent passwd <compte>`),
  ce à quoi l'annuaire répond.
- Compte introuvable même ainsi : message « compte inconnu de getent passwd : répertoire personnel introuvable ».
- Un chemin de clefs qui est un répertoire est signalé (`pas un fichier`) ; avant, la redirection échouait et
  `set -e` arrêtait la lecture de tous les comptes suivants sans rien dire.

## whosshkey 1.3 — fichiers lus pour une clef inconnue — 2026-09-30

- Quand une connexion sort en `clef inconnue (SHA256:…)`, une section après le tableau liste, pour chaque compte
  concerné, les fichiers de clefs essayés et leur état : `N clef(s)`, `absent`, `inaccessible (droits)` (répertoire
  d'un autre compte sans root), `illisible`. Rien n'est ajouté quand toutes les clefs sont connues.
- Signale aussi quand `sshd -T` n'a pas pu être lu (sans root, ou `sshd` hors du PATH) : seuls les chemins par défaut
  ont été essayés ; et quand sshd prend des clefs d'un `AuthorizedKeysCommand`, que whosshkey n'interroge pas.
- README : ce qu'est l'empreinte `SHA256:…` et comment la retrouver (`ssh-keygen -lf`).

## checkssl 1.4 — version TLS affichée — 2026-09-30

- Pour un serveur, ligne `Version TLS : TLSv1.3` après les jours restants ; en dessous de TLS 1.2 (SSLv3, TLSv1,
  TLSv1.1), ligne `ATTENTION : TLSv1 est obsolète (inférieur à TLS 1.2)`. Le code retour reste celui de l'expiration
  du certificat. Rien pour `file://`.
- Version lue dans `Protocol :` de `s_client` (jusqu'à TLS 1.2), sinon dans `New, TLSv1.3, …` (TLS 1.3, où
  `Protocol :` est absent ; en TLS 1.0 cette ligne indique à tort `SSLv3`).

## checkssl 1.3 — serveurs en TLS 1.0 / 1.1 — 2026-09-30

- **Serveur en TLS ancien** : OpenSSL 3 refuse par défaut les connexions en dessous de TLS 1.2 ; face à un serveur
  resté en TLS 1.0 (ex. `smtp://mail3.francecreation.com`, STARTTLS port 25), `s_client` échouait avant de recevoir le
  certificat (« unsupported protocol ») et checkssl répondait « Impossible de récupérer le certificat ». `s_client`
  reçoit `-cipher 'DEFAULT:@SECLEVEL=0' -min_protocol TLSv1` : le but est de lire le certificat, pas de juger la
  connexion. Les serveurs récents négocient toujours TLS 1.2 / 1.3 (vérifié : Gmail en TLS 1.3). Vaut pour tous les
  protocoles.

## checkssl 1.2 — SMTP — 2026-09-30

- **`smtp://`** : certificat présenté en STARTTLS par un serveur SMTP, port 25 par défaut (MX), `smtp://hôte:587`
  pour la soumission.
- **`smtps://`** : TLS direct, port 465.
- Vérifié sur `smtp.gmail.com:587`, `smtps://smtp.gmail.com` et le MX `gmail-smtp-in.l.google.com` (port 25).

## whosshkey 1.2 — mawk, fichiers de clefs, logs tournés, -H avec mot de passe sudo — 2026-09-30

Premier numéro de version : 1.0 = version initiale (2024-10-01), 1.1 = analyse distante `-H` (2026-09-23) ; `-V`
l'affiche.

Corrections :

- **mawk** : les expressions régulières utilisaient des répétitions `{4}` que mawk 1.3.4 20200120 (awk par défaut de
  Debian et Ubuntu serveur) ne comprend pas : aucun horodatage reconnu, toutes les lignes sortaient en `-`. Classes
  écrites en entier ; résultat identique avec gawk et mawk.
- **Arrêt silencieux** : un `authorized_keys` vide (ou seulement des commentaires) faisait échouer un `grep` et, avec
  `set -e` + `pipefail`, le script sortait en code 1 sans rien afficher. Une apostrophe dans le commentaire d'une clef
  (« alice's laptop ») faisait échouer `xargs`, même effet. Fichiers lus ligne à ligne, commentaire extrait par `sed`.
- **Clefs avec options** (`from=…,command="ssh-agent …"`) : un `sed` gourmand découpait la ligne au dernier mot
  ressemblant à un type de clef, y compris dans les options ou le commentaire. La ligne entière est passée à
  `ssh-keygen`, qui comprend les options. Une ligne par appel : sur un fichier entier, `ssh-keygen -l` donne à une clef
  sans commentaire le commentaire de la précédente (OpenSSH 8.9).
- **Fichiers de clefs** : seul `.ssh/authorized_keys` était lu ; une clef de `.ssh/authorized_keys2` (défaut Debian)
  sortait en « clef inconnue ». Chemins pris dans `AuthorizedKeysFile` (`sshd -T`, `%h`, `%u`), à défaut les deux
  fichiers par défaut.
- **Logs tournés** : seuls `auth.log` et `auth.log.1` étaient lus, alors que `last` couvre souvent plus ; les
  connexions plus anciennes sortaient en `-`. Tous les `auth.log*` sont lus, compressés compris (`zcat -f`), y compris
  le nommage `auth.log-AAAAMMJJ.gz`.
- **Changement d'année** : les horodatages syslog n'ont pas d'année, `date` prenait l'année courante ; un log de
  décembre lu en janvier tombait dans le futur. Une date à plus d'un jour dans le futur est ramenée d'un an.
- **Date illisible** : `getline` en échec gardait l'horodatage de la ligne précédente ; la ligne est ignorée.
- **`-H`** : le script passait sur le stdin de ssh, donc `sudo` ne pouvait pas demander de mot de passe (« a terminal
  is required ») et `-t` ne servait à rien. Le script voyage dans la commande (base64), stdin reste le terminal. Les
  options de `last` passées à distance gardent leurs espaces (`-t "2026-09-30 12:00"`).
- **Options** : `-H` ou `-w` sans valeur donnaient « unbound variable » ; `-w abc` était accepté. Messages clairs.

Code retiré ou renommé : `sed` de découpe des options et `grep` de filtrage (remplacés par ssh-keygen et la lecture
ligne à ligne), `xargs`, variable `TMPDIR` écrasée (renommée `WORKDIR`, elle était héritée par toutes les commandes
lancées), commentaires qui annonçaient un epoch par ligne de `last` jamais calculé.

## sleepUntil 1.1 — arguments intacts, heure invalide signalée, réveil fiable — 2026-09-30

Premier numéro de version : 1.0 = version initiale (2024-10-08), `-V` l'affiche.

Corrections :

- **Arguments de la commande** : regroupés dans une chaîne puis relancés sans guillemets, ils étaient redécoupés et
  leurs jokers développés : `touch "a b"` créait `a` et `b`, `echo '*'` listait le répertoire. Plusieurs arguments
  sont maintenant transmis tels quels (`exec "$@"`).
- **Commande en un seul argument** : elle était découpée sur les espaces (donc `"cmd1 && cmd2"` ou une redirection ne
  marchaient pas). Elle passe maintenant par `/bin/sh -c`, comme `-e` de cronMutt ; `"ls -l"` marche toujours.
- **Heure invalide** (`abc`, `25:00`) : erreur de `date` puis « déjà passée pour aujourd'hui ». Message
  « Heure invalide » ; code retour `1` inchangé.
- **`-h`** était pris pour une heure (« déjà passée ») : il affiche l'aide ; `-V` ajouté.
- **Réveil en retard** : un seul `sleep` de la durée totale ne compte pas le temps de mise en veille et ignore un
  changement d'heure système. Attente par tranches de 60 s au plus en relisant l'horloge.
- « Déjà passée » et « Heure invalide » vont sur stderr ; coquilles de l'aide corrigées.

Code mort retiré : `command="exit 0"` exécuté comme commande quand aucune n'était donnée, `exit $?` final
inatteignable dans ce cas, variable `current_seconds` lue une seule fois.

## checkssl 1.1 — sans eval, SNI partout, erreurs fiables — 2026-09-30

Premier numéro de version : 1.0 = version initiale (2024-10-08), `-V` l'affiche.

Corrections :

- **Injection de commande** : la commande openssl était construite en texte puis passée à `eval` ; un `;` dans l'URL
  exécutait la suite (`-u "https://x;touch F;"` créait `F`). Arguments passés en tableau, plus d'`eval`.
- **SNI** : envoyé seulement en `https`. En `imap`, `pop3`, `imaps`, `pop3s`, un serveur à plusieurs certificats
  renvoyait son certificat par défaut, pas celui du nom demandé. `-servername` est passé pour tous les protocoles.
- **`file://` avec OpenSSL ≥ 1.1** : le CN restait vide (sujet écrit `CN = x`, le script cherchait `CN=`). Sujet lu en
  RFC 2253, identique pour toutes les versions ; les SAN sont aussi affichés en `file://`.
- **Fichier qui n'est pas un certificat** : `date -d ""` donnait minuit aujourd'hui, d'où « Jours restants : 0 » et
  code `2` au lieu d'une erreur. Sans date de fin lisible : message et code `1`.
- **Serveur muet** : sans délai, openssl pouvait attendre indéfiniment (constaté sur un port IMAP filtré). Délai de
  30 s, puis erreur code `1`.
- **URL sans protocole** : `sed: no previous regular expression` puis « Protocole non supporté ». Message explicite.
  Le protocole s'arrête au premier `://` (une URL contenant `https://` dans sa requête était refusée) et accepte les
  majuscules (`HTTPS://`).
- **`-t`** : `-t abc` valait 0 sans prévenir, un seuil négatif laissait passer un certificat expiré. Entier positif
  exigé.
- **`-i` en IPv6** : mis entre crochets pour `-connect`.
- Messages d'erreur sur stderr ; commentaire « code 2 si moins de 15 jours » faux avec `-t`, corrigé.

Code mort ou en double retiré : `sed` qui retirait une seconde fois `file://`, ligne `cert_info` commentée, traitement
et affichage du certificat écrits deux fois (fichier et serveur) regroupés dans `report_cert`, protocole non supporté
testé deux fois, variable `exit_code`.

## cronMutt 0.24.2 — commentaires et docstrings — 2026-09-30

- Docstring de module (rôle de cronMutt) et de chaque fonction (paramètres, valeur rendue, pourquoi : pas d'exception
  qui remonte de `nextcloudUpload`, caractères interprétés par mutt dans `escapeMuttValue`, threads de `readStream`).
- Code découpé en sections (fonctions, options, valeurs dérivées, capture, dépôt Nextcloud, mail), valeurs par défaut
  annotées de leur option, commentaires sur les points non évidents (fil calculé avant le marquage du sujet, stdin
  `/dev/null`, `errors='replace'`, `--` avant les destinataires, ordre des règles d'envoi, code retour).
- Sans changement de comportement : arbre syntaxique identique à la 0.24.1 hors docstrings et numéro de version.

## cronMutt 0.24.1 — noms explicites — 2026-09-30

- Variables et fonctions renommées, sans changement de comportement : `subprosend` → `sendMail`, `nextcloudput` →
  `nextcloudUpload`, `read_stream` → `readStream`, `muttEscape` → `escapeMuttValue`, `usage`/`version` →
  `printUsage`/`printVersion` ; `dest`/`destok` → `recipients`/`recipientsIfOk`, `datas` → `output`, `muttcmd` →
  `muttCommand`, `retstd` → `capturedOutput`, `ps` → `commandProcess`, `exitCode` → `commandExitCode`, `emptySend` →
  `sendEvenIfEmpty`, `exitReact` → `markSubjectOnError`, `cmdCache` → `hideCommandHeader`, `nextcloud`/`nextauth` →
  `nextcloudUrl`/`nextcloudCredentials`, `sendit` → `mustSendMail`, etc.
- Vérifié : 27 scénarios (pipe, `-e`, `-o`, `-E`, `-X`, Nextcloud OK / en échec / incomplet, signal, encodage, aide)
  donnent les mêmes arguments mutt, corps, pièces jointes, sorties et codes retour qu'en 0.24.

## cronMutt 0.24 — dépôt Nextcloud en échec : « Output non sauvé » et pièce jointe — 2026-09-30

Quand le dépôt Nextcloud échoue — injoignable, pas de connexion en 15 s, pas de réponse en 120 s (délai de connexion
distinct, 120 s partout avant), erreur HTTP, ou `-n`/`-N` incomplet :

- le mail part à **tous** les destinataires, `-d` et `-o` (sauf `no`), même quand la commande a réussi (avant : `-o`
  seul) ;
- sujet préfixé de `**Output non sauvé** `, `X-Priority: 1` ;
- le corps commence par la raison de l'échec (HTTP 507, timeout, etc.) ;
- l'output qui aurait dû être déposé est joint au mail, sous le nom du fichier de l'URL `-n` (décodé :
  `rapport%20du%20jour.txt` ⇒ `rapport du jour.txt`), `cronMutt-output.txt` sans `-n`. Fichier temporaire supprimé
  après l'envoi.

## Tools — README.md — 2026-09-30

- Création du `README.md` de Tools : tableau des outils, options et codes retour de `checkssl`, `sleepUntil`,
  `whosshkey`, et pour `cronMutt` les options, les règles d'envoi du mail, les en-têtes et des exemples.

## cronMutt 0.23 — en-tête References — 2026-09-30

- **References** : ajouté, même valeur que `In-Reply-To` (`<md5@cronMutt>` ou `-i`). Thunderbird et Gmail regroupent
  les fils d'abord par `References` ; sans lui, certains clients ne rangeaient pas les mails d'un même sujet ensemble.

## cronMutt 0.22 — In-Reply-To au format RFC — 2026-09-30

- **In-Reply-To** : le md5 du sujet partait nu (`098f6bcd…`), hors format RFC 5322, et certains clients l'ignoraient
  pour regrouper les mails en fils. Il devient `<md5@cronMutt>` ; la partie droite fixe (pas l'hôte) garde un fil
  commun à toutes les machines pour un même sujet. `-i` est complété de la même façon : `-i foo` → `<foo@cronMutt>`,
  `-i foo@bar` → `<foo@bar>`. Les mails reçus avant la 0.22 ne sont plus dans le même fil que les nouveaux.

## cronMutt 0.21 — Message-ID unique, `-n` sans `-N` signalé — 2026-09-30

- **Message-ID** : par défaut la constante `cronMutt`, identique pour tous les mails et hors format RFC 5322 (certains
  serveurs, Gmail notamment, suppriment les doublons de Message-ID). Il est maintenant unique à chaque mail :
  `<AAAAMMJJhhmmss.pid.aléa.cronMutt@hôte>`. Un `-m` sans `<…>` est complété : `-m foo` → `<foo@hôte>`,
  `-m foo@bar` → `<foo@bar>` ; un `-m` fixe reste fixe (choix de l'utilisateur).
- **`-n` sans `-N`** (ou l'inverse) : le dépôt Nextcloud était ignoré sans rien dire. Avertissement sur stderr et envoi
  par mail comme pour un dépôt en échec, sortie vide comprise.

## cronMutt 0.20 — mode pipe réparé, en-têtes mutt échappés, logique d'envoi Nextcloud restaurée — 2026-09-30

Corrections :

- **Mode pipe** (`commande | cronMutt …`) : stdin n'était plus lu depuis la 0.15 (passage aux threads), aucun mail ne
  partait jamais (ou un mail vide avec `-E`). stdin est relu, décodé selon `-p`.
- **Indentation** : chaque ligne était `strip()`ée, les espaces de début disparaissaient du mail. Seule la fin de ligne
  est retirée (`\r` compris).
- **En-têtes mutt** : mutt interprète la valeur d'un `my_hdr` — `;` et `#` la coupent (le reste part comme commande
  mutt), `` ` `` exécute une commande (la commande `-e` pouvait donc tourner une seconde fois, lancée par mutt), `$`
  expanse une variable d'environnement. `X-cronMuttCmd`, `From`, `In-Reply-To`, `Message-ID` et `Reply-To` sont
  échappés, sauts de ligne remplacés par un espace.
- **Envoi avec Nextcloud** : la réécriture de la 0.17.3 envoyait le mail dès qu'il y avait des données, même quand le
  dépôt Nextcloud avait réussi. Retour au comportement 0.16 / 0.17.1 : Nextcloud OK et commande OK ⇒ mail seulement
  avec `-E` ou `-o`.
- **`-o no`** : si le dépôt Nextcloud échouait alors que la commande avait réussi, le mail partait à l'adresse « no ».
  Il part maintenant à `-d`.
- **Nextcloud** : un mot de passe contenant `:` était tronqué (`split(':',2)`) ; une erreur réseau faisait planter
  cronMutt sans mail ni code retour de la commande. L'erreur est affichée sur stderr et le mail part en secours ;
  délai d'attente de 120 s par opération réseau.
- **`-e`** : le stdin de la commande était un tube jamais fermé — une commande qui lit stdin bloquait indéfiniment. Il
  est maintenant `/dev/null`.
- **Décodage** : un octet invalide pour l'encodage `-p` tuait le thread de lecture (sortie perdue, commande pouvant
  bloquer sur un tube plein). Les octets invalides sont remplacés.
- **Code retour** : commande tuée par un signal ⇒ cronMutt rend 128+signal (comme le shell) au lieu d'un code négatif
  tronqué (-9 donnait 247).
- **`-r`** : documenté « ReplyTo » mais ne posait aucun en-tête `Reply-To` (ne servait que de `From` par défaut).
  Donné explicitement, il pose maintenant `Reply-To`.
- **`--help`** : déclaré mais ignoré, il affiche l'aide.
- **mutt en échec** : son code retour et son stderr étaient jetés ; l'échec est signalé sur stderr.
- Message de debug Nextcloud : `$` parasite retiré.

Code mort retiré : `sys.exit(2)` inatteignable après `usage()`, `errs`, `inf`, `global teeMode`, blocs commentés
d'avant la 0.15, variable `tmp` du sujet.

## cronMutt — historique antérieur

- 0.19 — en-tête de licence GPL.
- 0.18.3 — correction UTF-8 sur la poussée des données vers Nextcloud.
- 0.18.2 — coquille sur les stderr par mail.
- 0.18.1 — initialisation des variables déplacée.
- 0.18 — correctif en l'absence d'environnement.
- 0.17.4 — points de debug.
- 0.17.3 — `-o no` : pas de mail quand tout va bien.
- 0.17.2 — debug des envois vides ou non.
- 0.17.1 — `-o` force le mail malgré Nextcloud.
- 0.17 — `-o` : destinataires du mail quand tout va bien.
- 0.16 — dépôt Nextcloud (`-n`, `-N`) ; mail si erreur, échec Nextcloud ou `-E`.
- 0.15 — affichage stdout en direct (threads).
- 0.14 — code retour de la commande exécutée.
- 0.13 — hostname dans les en-têtes.
- 0.12 — autodétection du mode tee.
- 0.11 — caractères espace Microsoft.
- 0.10 — mode pipe fonctionnel (flush).
- 0.9 — en-têtes date de début, commande, code retour.
- 0.8.1 — en-tête `X-cronMutt`.
- 0.7 — priorité.
- 0.6 — `From` embelli.
- 0.5 — mode tee sans saut de ligne.
- 0.4 — `-X`, changement du `From`, mode tee.
- 0.3 — traitement des erreurs.
- 0.2 — versionnage.
- 0.1 — première version.
