# Tools

Petits outils d'administration indépendants, sous licence GPL v3.

| Outil | Langage | Version | Description |
|---|---|---|---|
| `checkssl` | bash | 1.5 | État d'un certificat TLS (serveur ou fichier) et jours restants avant expiration |
| `cronMutt` | Python 3 | 0.27 | Lance une commande (ou lit un pipe) et envoie sa sortie par mail (mutt) et/ou sur Nextcloud, selon le résultat |
| `ovpnMgmt` | Python 3 | 1.4 | Pilote un ou plusieurs serveurs OpenVPN par leur management, en direct ou via ssh : connexions, coupure, log, signaux |
| `sleepUntil` | bash | 1.1 | Comme `at`, mais bloquant : attend une heure donnée puis lance une commande |
| `watermark` | Python 3 | 1.0.1 | Pose un filigrane texte (diagonal ou en mosaïque) sur un JPEG, un PNG ou un PDF |
| `whosshkey` | bash | 1.4 | Comme `last`, avec en plus la clef SSH utilisée pour chaque connexion |

Voir `CHANGELOG.md` pour l'historique des versions.

## checkssl

```bash
checkssl -u <url> [-i <ip>] [-t <jours>] [-d] [-V]
```

| Option | Rôle |
|---|---|
| `-u` | `https://`, `imap://` / `pop3://` / `smtp://` (STARTTLS), `imaps://`, `pop3s://`, `smtps://` (port par défaut du protocole, ou `hôte:port`), ou `file:///chemin/cert.pem` |
| `-i` | IP (v4 ou v6) à contacter à la place de la résolution DNS ; le SNI garde le nom de l'URL |
| `-t` | Seuil en jours (entier positif), 15 par défaut |
| `-d` | Debug (`set -x`) |
| `-V` | Version |

Ports par défaut : https 443, imap 143, imaps 993, pop3 110, pop3s 995, smtp 25 (MX ; `smtp://hôte:587` pour la
soumission), smtps 465.

Toutes les adresses DNS de l'hôte sont essayées dans l'ordre du système jusqu'à obtenir un certificat (un échec est
signalé sur stderr) ; `-i` n'en essaie qu'une.

Les serveurs restés en TLS 1.0 / 1.1 sont lus aussi : checkssl lit le certificat, il ne juge pas la connexion.

Affiche le CN, les SAN, la date de fin, les jours restants (négatifs si le certificat a expiré) et, pour un serveur,
l'IP et le port interrogés (`Serveur interrogé : 172.66.147.243 port 443`) et la version TLS négociée, avec une ligne `ATTENTION` si elle est inférieure à TLS 1.2 (sans effet sur le code retour). Code retour : `0`
OK, `2` expiration dans `-t` jours ou moins (certificat expiré compris), `1` erreur (message sur stderr : URL sans
protocole, fichier absent ou sans certificat PEM, serveur injoignable ou muet plus de 30 s). Dépend de `openssl` et
`timeout` (coreutils).

## cronMutt

```bash
cronMutt [options] -e "commande"      # cronMutt lance la commande
commande | cronMutt [options]         # mode pipe : cronMutt lit stdin
```

Pensé pour cron : un mail seulement quand c'est utile, sujet marqué en cas d'échec, mails d'une même tâche regroupés en
fil. cronMutt rend le code retour de la commande (128+signal si elle est tuée par un signal).

### Options

| Option | Rôle | Défaut |
|---|---|---|
| `-e cmd` | Commande lancée par `/bin/sh -c` (stdin `/dev/null`) | mode pipe |
| `-s sujet` | Sujet ; préfixé de `*** ` si la commande échoue | `//cron//cronMutt` |
| `-d adresse` | Destinataire(s), séparés par des virgules | `$LOGNAME` |
| `-o adresse` | Destinataire quand la commande réussit (à la place de `-d`) ; en échec, ajouté à `-d`. `-o no` : aucun mail quand tout va bien | — |
| `-E` | Envoie aussi quand la sortie est vide | — |
| `-X` | Ne préfixe pas le sujet en cas d'échec | — |
| `-f from` | Expéditeur (`nom <adresse>` ou `adresse`) | valeur de `-r` |
| `-r adresse` | `Reply-To` (et `From` par défaut) | `$LOGNAME` |
| `-i id` | `In-Reply-To` / `References` : identifiant du fil, complété en `<id@cronMutt>` | md5 du sujet |
| `-m id` | `Message-ID`, complété en `<id@hôte>` | unique à chaque mail |
| `-c` | N'écrit pas la commande dans l'en-tête `X-cronMuttCmd` | — |
| `-t type` | `content_type=text/<type>` (ex. `html`) | `text/plain` |
| `-p encodage` | Encodage de la sortie lue (octets invalides remplacés) | `utf-8` |
| `-T` | Mode tee : affiche aussi la sortie à l'écran (stderr préfixé `[STDERR]:`) | actif si stdin est un terminal |
| `-n url` | URL WebDAV Nextcloud, nom de fichier compris, où déposer la sortie (ou chemin relatif à `nextcloud_prefix` du fichier de configuration) | — |
| `-N login:motdepasse` | Identifiants Nextcloud (le mot de passe peut contenir `:`) | — |
| `-D` | Debug | — |
| `-C fichier[:section]` | Lit les options dans un fichier INI, voir « Fichier de configuration » | `~/.cronMuttrc` s'il existe |
| `-V` / `-h`, `--help` | Version / aide | — |

`-n` et `-N` vont ensemble : un seul des deux ⇒ avertissement sur stderr, traité comme un dépôt en échec. Exception :
un `nextcloud_auth` venu du **fichier de configuration** (n'importe quelle couche) sans aucune URL (ni `-n` ni
`nextcloud_url`) n'est pas une erreur : pas de dépôt, aucun message, comportement exactement comme sans Nextcloud. On
peut ainsi mettre l'auth dans `[default]` et ne donner `-n` que pour certaines tâches. Un `-N` de la ligne de commande
sans URL, ou une URL sans auth (nulle part), reste incomplet (message, mail de secours).

**Préfixe Nextcloud** (`nextcloud_prefix`, clef du fichier de configuration seulement, pas d'option) : quand `-n`
(ou `nextcloud_url`) n'est **pas une URL complète**, l'URL visée est `préfixe/chemin`, avec exactement un `/` à la
jonction (les `/` finaux du préfixe et initiaux du chemin sont retirés). Une URL complète (commence par `http://` ou
`https://`, casse indifférente) est gardée telle quelle et le préfixe est ignoré : les crons existants ne changent pas.
Préfixe absent ou vide : `-n` est utilisé tel quel. Le préfixe seul n'active pas Nextcloud (aucun dépôt) : la règle
« `-n` et `-N` vont ensemble » porte sur l'URL, pas sur le préfixe. L'URL effective sert partout : dépôt, nom de la
pièce jointe en cas d'échec, messages. Le préfixe n'est affiché qu'en debug (`-D`, via `Depose sur nc <url>`).

### Fichier de configuration (`-C fichier[:section]`, ou `~/.cronMuttrc`)

```bash
cronMutt -e "backup.sh"                              # ~/.cronMuttrc s'il existe (règle « sans section »)
cronMutt -C ~/.cronMuttrc:modeleA -e "backup.sh"     # [default] puis [modeleA]
cronMutt -C /etc/cronMutt.ini -e "backup.sh"         # sans section : [default], sinon la 1re section
```

**Fichier implicite** : sans `-C`, cronMutt lit `~/.cronMuttrc` (`~` = `$HOME`) quand il existe ; absent, rien ne
change et rien n'est affiché. Avec `-C`, ce fichier n'est **pas lu du tout**.

**Section** : le découpage de `-C` se fait sur le **dernier** `:` ; `~` est développé. Avec `:section`, `[default]` puis
la section s'appliquent. **Sans section** (fichier implicite, `-C fichier` ou `-C fichier:`) : si le fichier a une
section `[default]` (même vide), seule `[default]` s'applique ; sinon c'est la **première section du fichier** (dans
l'ordre du fichier) ; un fichier sans aucune section n'apporte rien. `:default` demande explicitement `[default]`
seule. Format INI (`configparser`, sans interpolation : `%` est un caractère comme un autre dans un mot de passe) ;
la section `[default]` est héritée par toutes les autres. Un modèle commenté est fourni : `cronMuttrc.example`.

**Priorité**, de la plus faible à la plus forte : valeurs par défaut < `[default]` < `[section]` < ligne de commande.
Les valeurs dérivées sont calculées après la fusion, comme si la valeur avait été passée en argument : `reply_to` dans
le fichier pose l'en-tête `Reply-To` et sert de `From` par défaut, `In-Reply-To` est le md5 du sujet final, etc.
Un drapeau de la ligne de commande (`-E`, `-c`, `-X`, `-T`, `-D`) force `true` ; il ne peut pas redescendre une valeur
`true` du fichier (retirez-la du fichier ou de la section utilisée).

| Clef | Option | Type |
|---|---|---|
| `subject` | `-s` | texte |
| `to` | `-d` | texte |
| `ok_to` | `-o` (la valeur `no` est gardée telle quelle) | texte |
| `reply_to` | `-r` | texte |
| `from` | `-f` | texte |
| `message_id` | `-m` | texte |
| `in_reply_to` | `-i` | texte |
| `command` | `-e` | texte |
| `content_type` | `-t` | texte |
| `encoding` | `-p` | texte |
| `nextcloud_url` | `-n` | texte |
| `nextcloud_auth` | `-N` | texte (`login:motdepasse`) |
| `nextcloud_prefix` | — (fichier seul) | texte : préfixe d'URL WebDAV, complète un `-n` / `nextcloud_url` relatif |
| `even_empty` | `-E` | booléen |
| `hide_command` | `-c` | booléen |
| `keep_subject` | `-X` | booléen |
| `tee` | `-T` | booléen : absent = détection automatique (stdin sur un terminal), `true`/`false` forcent la valeur |
| `debug` | `-D` | booléen |

Booléens : `true`/`false`, `yes`/`no`, `1`/`0`, `on`/`off`. `-h`, `-V` et `-C` n'ont pas de clef ; `nextcloud_prefix`
est la seule clef sans option.

**Erreurs avec `-C`** : fichier absent ou illisible, erreur de syntaxe INI, section demandée absente (sauf `default`),
clef inconnue dans `[default]` ou dans la section appliquée, booléen invalide. cronMutt écrit `cronMutt: …` sur stderr
et sort avec le code 123 (comme l'aide) : **la commande n'est pas lancée et aucun mail ne part**. Les messages ne
recopient jamais une ligne du fichier, ni un nom de clef inconnu, ni une valeur (un secret peut se trouver au mauvais
endroit) : ils donnent la section et le numéro de ligne, par exemple
`cronMutt: clef inconnue ligne 12 dans [modeleA] de /chemin/fichier (voulait-on dire subject ?)` (la suggestion
n'apparaît que si la clef est proche d'une clef connue, et ne cite que la clef connue) ou
`cronMutt: valeur booléenne invalide pour even_empty ligne 5 dans [default] de /chemin/fichier (true/false, yes/no, 1/0, on/off)`.
Les sections non appliquées ne sont pas vérifiées.

**Erreurs avec le fichier implicite** : un `~/.cronMuttrc` présent mais invalide (illisible, répertoire, syntaxe, clef
inconnue, booléen invalide, texte hors section…) ne bloque rien : cronMutt écrit
`cronMutt: attention, <chemin> ignoré : <raison>` (même raison que pour `-C`) sur stderr, **ignore le fichier en
entier** (aucune valeur appliquée à moitié) et continue avec les valeurs internes et les arguments ; la commande est
lancée et le code retour reste le sien. Un fichier absent ne produit aucun message. À la différence de `-C`, une
tâche cron ne s'arrête donc pas pour une faute dans le fichier de l'utilisateur, mais l'avertissement arrive dans le
mail de cron : à surveiller.

**Droits** (aussi pour `~/.cronMuttrc`) : si le fichier est lisible par le groupe ou les autres et contient `nextcloud_auth` (dans n'importe quelle
section), cronMutt avertit sur stderr (`cronMutt: attention, <fichier> contient nextcloud_auth et est lisible par
d'autres (chmod 600 conseillé)`) et continue. La valeur du secret n'est jamais affichée, debug compris.

### Quand un mail part-il ?

Règles appliquées dans l'ordre, la première qui s'applique décide :

1. Dépôt Nextcloud en échec ⇒ **mail** à `-d` et `-o` (sauf `no`), voir ci-dessous.
2. Commande en échec ⇒ **mail** à `-d` (+ `-o`, sauf `no`), sujet `*** …`, `X-Priority: 1`.
3. `-o no` ⇒ **pas de mail**.
4. Dépôt Nextcloud réussi ⇒ **mail** seulement avec `-E` ou `-o` (la sortie est déjà sur Nextcloud).
5. Sans Nextcloud ⇒ **mail** si la sortie n'est pas vide, ou avec `-E`.

Le corps contient stdout puis, s'il y en a, stderr après une ligne de `=`.

### Dépôt Nextcloud en échec

Échec = Nextcloud injoignable, pas de connexion en 15 s, pas de réponse en 120 s, réponse HTTP autre que
200/201/204, ou `-n`/`-N` incomplet. L'output n'étant sauvé nulle part :

- le mail part à tous les destinataires (`-d` et `-o`, sauf `no`), même si la commande a réussi ou avec `-o no` ;
- le sujet est préfixé de `**Output non sauvé** ` (avant l'éventuel `*** `), `X-Priority: 1` ;
- le corps commence par la raison de l'échec ;
- l'output (ce qui aurait été déposé : stdout, puis stderr s'il y en a) est joint sous le nom du fichier de l'URL `-n`
  (`…/rapport%20du%20jour.txt` ⇒ `rapport du jour.txt` ; `cronMutt-output.txt` sans `-n`).
- si la pièce jointe ne peut pas être créée (`/tmp` plein ou en lecture seule), le mail part sans elle ; le corps le
  signale avec la raison. Un nom d'URL valant `.` ou `..` est remplacé par `cronMutt-output.txt`.

Si `mutt` est introuvable, cronMutt le dit sur stderr ; son code retour reste celui de la commande.

### En-têtes ajoutés

`X-cronMutt` (version), `X-cronMuttStart`, `X-cronMuttHost`, `X-cronMuttCmd` (sauf `-c`), `X-cronMuttExitCode`, et
`Message-ID`, `In-Reply-To`, `References`, `Reply-To` (avec `-r`). Les valeurs sont échappées pour mutt (`;`, `#`,
`` ` ``, `$`, `\`).

### Exemples

```bash
# crontab : mail seulement si la sauvegarde échoue ou écrit quelque chose
0 3 * * * cronMutt -s "backup srv1" -d admin@example.com -e "/usr/local/bin/backup"

# sortie toujours déposée sur Nextcloud, mail seulement en cas d'échec
0 4 * * * cronMutt -s "rapport" -o no -n https://nc.example.com/remote.php/dav/files/bot/rapport.txt -N bot:secret -e "rapport.sh"

# préfixe dans ~/.cronMuttrc : nextcloud_prefix = https://nc.example.com/remote.php/dav/files/bot/Backups/
# -n relatif : dépôt sur https://nc.example.com/remote.php/dav/files/bot/Backups/srv1/rapport.txt
0 4 * * * cronMutt -s "rapport srv1" -o no -n srv1/rapport.txt -N bot:secret -e "rapport.sh"

# mode pipe
df -h | cronMutt -s "disques" -d admin@example.com

# options dans un fichier : modèle « silencieux » de ~/.cronMuttrc, sujet forcé en ligne de commande
0 5 * * * cronMutt -C ~/.cronMuttrc:silencieux -s "purge" -e "purge.sh"
```

Dépendances : Python ≥ 3.6, `mutt` configuré pour envoyer, et `requests` seulement avec `-n`/`-N` (absent, le dépôt
Nextcloud est en échec et le mail de secours part).

## ovpnMgmt

```bash
ovpnMgmt [-c conf] [-s serveur[,serveur…]]… [-a] [-D] [COMMANDE ...]     # sans commande : list
```

Pilote un serveur OpenVPN par son interface de management, en direct ou au travers de ssh. Python ≥ 3.8, sans
dépendance ; `ssh` pour les serveurs distants.

### Configuration

Fichier INI, `~/.config/ovpnMgmt/ovpnMgmt.conf` par défaut (`$OVPNMGMT_CONF` ou `-c` pour un autre), `chmod 600`.
Modèle commenté : `ovpnMgmt.conf.example`. La section `[ovpnMgmt]` donne le ou les serveurs par défaut
(`default = paris` ou `default = paris, lyon`) ; chaque autre section est un serveur.

### Plusieurs serveurs

`-s paris,lyon` (ou `-s paris -s lyon`), `-a` pour tous, ou plusieurs noms dans `default` : la même commande est
envoyée à chaque serveur **en parallèle**, une connexion par serveur, et les réponses sont réunies :

- `list` : un seul tableau, colonne `Serveur` en tête, tri sur l'ensemble ; `--json` porte le champ `server` ;
  `--watch` rafraîchit tous les serveurs, débit compris ;
- `info` : une colonne par serveur (`--json` : un objet par serveur) ;
- `log` : lignes des serveurs fusionnées par date, préfixées `[serveur]`, `-f` suit tous les serveurs ;
- `kill` : cible cherchée sur tous les serveurs, une seule confirmation pour l'ensemble, coupures en parallèle ;
- `verb`, `mute`, `hold`, `signal` : une ligne `[serveur] réponse` par serveur (`signal` : une confirmation) ;
- `raw` : une section `=== serveur ===` par serveur ; `shell` : un seul serveur.

Un serveur injoignable est signalé sur stderr, les autres sont traités ; code retour `1` dans ce cas. Les délais
courent en même temps : un serveur muet coûte son `timeout`, pas la somme. Via ssh, préférer clefs et agent : deux
ssh qui demandent un mot de passe en même temps se partagent le terminal.

| Clef | Rôle | Défaut |
|---|---|---|
| `description` | Texte affiché par `servers` | — |
| `ssh` | Destination ssh (`user@hôte` ou `Host` de `~/.ssh/config`) ; absente = connexion directe | — |
| `ssh_options` | Options ssh en plus (`-p 2222 -J bastion`) | — |
| `management` | `hôte:port` ou `/chemin/socket` du management, vu depuis la machine ssh | `127.0.0.1:7505` |
| `command` | Commande reliant stdin/stdout au management, lancée sur la machine ssh (ou en local) : pour un socket unix via ssh (`socat - UNIX-CONNECT:/run/…sock`) | — |
| `password_file` | Fichier dont la première ligne est le mot de passe du management | — |
| `password` | Mot de passe en clair (préférer `password_file`) | — |
| `timeout` | Délai de réponse, en secondes | 15 |
| `openvpn_config` | Configuration du serveur OpenVPN, lue sur la machine ssh (`local:/chemin` : copie sur cette machine) ; sert à `list --offline`, `killban`, `unban`, `bans` | — |
| `pki_index` | `index.txt` de la PKI, s'il n'est pas à côté du `ca` | à côté du `ca` |
| `sudo` | `yes` : fichiers OpenVPN lus par `sudo -n` (sudo sans mot de passe) | `no` |
| `cluster` | Nom de cluster : ses serveurs traités ensemble montrent une fois chaque client ; `-s cluster` les prend tous | — |

Via ssh avec `management = hôte:port`, ovpnMgmt lance `ssh -W hôte:port` : rien à installer sur le serveur, mais
`AllowTcpForwarding` ne doit pas y être à `no`. Côté OpenVPN : `management 127.0.0.1 7505 /chemin/mot-de-passe`
(jamais sur une adresse publique : le management donne la main sur le serveur). Un mot de passe lisible par d'autres
comptes est signalé.

### Commandes

| Commande | Rôle |
|---|---|
| `list [filtre]` | Connexions actives : nom, adresse réelle, IP VPN, connecté depuis, durée, reçu, envoyé, CID. `--sort cn\|real\|virtual\|since\|rx\|tx`, `-r`, `-l` (utilisateur, IPv6, chiffrement, peer ID), `--json`, `-w SEC` (rafraîchi, avec le débit), `-o` (non connectés dans le même tableau), `--full` (avec révoqués et expirés) ; colonne Certificat avec `openvpn_config` |
| `kill CIBLE… [--cid N] [--halt] [-y]` | Coupe des connexions : nom, IP ou IP:port réelle, IP VPN, ou CID. `RESTART` par défaut (le client se reconnecte, comme `kill` d'OpenVPN), `--halt` lui demande de s'arrêter. Confirmation au-delà d'une connexion. « Coupée » n'est affiché qu'une fois la connexion sortie de la liste (OpenVPN la ferme quelques secondes après) |
| `killban CIBLE… [--cid N] [-y]` | Bannit des clients, connectés ou non, puis coupe leurs connexions (HALT) : plus de connexion possible jusqu'au `unban` (voir plus bas) |
| `unban NOM…` | Lève un ban posé par `killban` |
| `bans` | Clients bannis (date, auteur) ou désactivés à la main |
| `info [--json]` | Version, PID, verbosité, mute, hold, nombre de clients, octets cumulés, état |
| `log [N\|all\|0] [-f]` | Dernières lignes du log du serveur (20 par défaut, `0` : aucune), `-f` pour suivre |
| `verb [N]`, `mute [N]` | Affiche ou change la verbosité / la limite de répétition du log |
| `signal SIGHUP\|SIGTERM\|SIGUSR1\|SIGUSR2 [-y]` | Signal au démon, effet rappelé et confirmation (sauf `SIGUSR2`) |
| `hold [on\|off\|release]` | État d'attente au démarrage (`management-hold`) |
| `raw COMMANDE…` | Commandes brutes du management (`raw "status 3" load-stats`) |
| `shell` | Session interactive avec un seul serveur (`help` liste les commandes du serveur) |
| `servers` | Serveurs de la configuration, `*` = par défaut |

### Bannir un client (`killban`, `unban`, `bans`)

Le ban est un `disable` dans le fichier `client-config-dir` du client, précédé d'une ligne de marque
(`# ovpnMgmt ban <date> par <utilisateur>@<machine>`) : OpenVPN relit ce fichier à chaque connexion et refuse le
client (`AUTH_FAILED`, un client standard s'arrête alors), sans redémarrer le serveur. Il faut donc :

- `openvpn_config` dans la section du serveur, et `client-config-dir` dans la configuration OpenVPN (sinon refus
  avec un message : l'ajouter demande un redémarrage) ;
- le droit d'écrire dans ce répertoire : `sudo = yes` pour passer par `sudo -n`.

`killban` prend un nom (CN), connecté ou non, ou l'adresse / l'IP VPN / le `--cid` d'une connexion en cours (son nom
est alors banni). Le ban est posé avant la coupure, sur chaque serveur traité ; un client déjà désactivé à la main est
signalé. Nom → fichier comme OpenVPN : caractères hors `[A-Za-z0-9_.@-]` remplacés par `_` (avec
`username-as-common-name`, c'est le nom d'utilisateur). `unban` ne retire que les lignes marquées par ovpnMgmt (un
fichier créé par le ban est supprimé ; un `disable` posé à la main reste, et c'est signalé) ; si le fichier n'avait pas
de fin de ligne finale, il en garde une. `list -o` montre « banni le … ». Un client refusé apparaît quelques secondes
dans `list` avec l'IP VPN `-`, le temps qu'OpenVPN le retire.

### Certificats et utilisateurs non connectés (`list -o`, `--full`)

Le management ne connaît que les connectés. Pour un serveur qui a `openvpn_config`, ovpnMgmt lit cette configuration
là où tourne OpenVPN (via le ssh du serveur, en un appel) et en déduit les utilisateurs connus :

- `index.txt` de la PKI easy-rsa (à côté du `ca`, ou `pki_index`) : état et fin de validité de chaque certificat ;
- `client-config-dir` : un fichier par client (`disable` → « désactivé », marque ovpnMgmt → « banni »,
  `ifconfig-push` → IP réservée ; le fichier `DEFAULT` n'est pas un client) ;
- `ifconfig-pool-persist` (`ipp.txt`) : clients déjà venus, avec leur IP.

Le certificat du serveur (`cert`) est retiré, les chemins relatifs suivent `cd` ou le répertoire de la configuration.

- **Colonne `Certificat`**, pour tous les clients dès qu'un serveur a `openvpn_config` : `2035-12-31 (3370 j)`,
  `expiré le …`, `révoqué le …`, ou `hors PKI` (nom absent de l'`index.txt` lu).
- **`-o`** : les utilisateurs connus non connectés entrent dans **le même tableau**, avec `___` dans les colonnes de
  connexion (adresse, depuis, durée, reçu, envoyé, CID), leur IP réservée entre parenthèses dans `IP VPN`, et une
  colonne `État` (connecté, non connecté, banni le …, désactivé (ccd), « … sur A » si seulement sur une partie d'un
  cluster). Tri `cn` : tous mêlés ; autres tris : connexions, puis non connectés par nom.
- **`--full`** (implique `-o`) : ajoute les non connectés au certificat révoqué ou expiré ; sans lui, ils sont
  seulement comptés dans le bilan. Un connecté s'affiche toujours.
- `--json` : une seule liste, chaque ligne avec `connected`, `state`, `cert_state`, `cert_expires`…
- Un fichier non lu est signalé en note sur stderr ; `-o` sur un serveur sans `openvpn_config` : erreur pour lui. Les
  fichiers sont lus une fois au lancement, même avec `-w`.

### Clusters

`cluster = nom` dans la section de plusieurs serveurs (un même service VPN réparti) : traités ensemble, ils ne montrent
**qu'une fois chaque nom de client**. Un non connecté l'est s'il n'est connecté sur aucun serveur du cluster (ligne
au nom du cluster) ; un nom connecté sur plusieurs serveurs du cluster tient sur une ligne (détail de la session la plus
récente, serveurs listés, « connecté (2 sessions) »). `-s nom_du_cluster` (ou `default = nom_du_cluster`) prend tous
ses serveurs ; `servers` montre les clusters. Un serveur seul de son cluster dans la sélection est traité seul.

Reçu / envoyé sont vus du serveur : reçu du client, envoyé au client. OpenVPN ne sert **qu'une session de management à
la fois** : pendant un `list -w`, `log -f` ou `shell` (ou un outil de supervision branché dessus), les autres appels
attendent ; ovpnMgmt le signale après le délai. Code retour : `0`, `1` en cas d'erreur (connexion, commande refusée,
cible introuvable, abandon), `130` sur Ctrl-C.

## sleepUntil

```bash
sleepUntil HH:MM[:SS] [commande [arguments...]]
sleepUntil -h | -V
```

Attend l'heure donnée (aujourd'hui) puis lance la commande et rend son code retour (`0` sans commande). Heure déjà
passée ou invalide : message sur stderr et code retour `1`, la commande n'est pas lancée.

- Plusieurs arguments : commande et arguments transmis tels quels (`sleepUntil 10:00 touch "a b"` crée `a b`).
- Un seul argument : ligne de commande passée à `/bin/sh -c` (`sleepUntil 10:00 "backup && rapport > log"`).
- L'horloge est relue au moins toutes les 60 s : le réveil se fait à la bonne heure même après une mise en veille ou un
  changement d'heure système.

## watermark

```bash
watermark [options] source "texte" destination
```

Pose un texte en filigrane sur un JPEG, un PNG ou un PDF, en diagonale (défaut) ou en mosaïque (`-t`). Le format est
reconnu au contenu de la source, pas à son extension ; la destination a le même format et une extension correspondante
(`.jpg`, `.jpeg`, `.jpe`, `.jfif`, `.png` ou `.pdf`, casse indifférente) : un PNG ne peut pas être écrit en `.jpg`, ni
l'inverse. Refus si la destination existe déjà (sauf `-f`, lien symbolique cassé compris) ou si elle est la source.
L'écriture se fait dans un fichier temporaire, renommé à la fin : pas de fichier partiel en cas d'erreur, et le
temporaire est supprimé aussi sur `SIGTERM`, `SIGHUP` ou `SIGINT` (code retour `128` + numéro du signal, `143` pour
`SIGTERM`, sans jamais laisser de temporaire, quel que soit l'instant du signal). Un signal reçu avant le renommage
annule l'opération et laisse la destination intacte ; reçu après, il est ignoré : la destination est complète, code
retour `0`. Avec `-f`, la destination écrasée garde ses droits (un fichier `0600` reste `0600`) ; une destination neuve
reçoit `0666` moins l'umask. Si la destination est un lien symbolique, `-f` écrit vers sa cible, comme `cp` : le lien
reste un lien (même un lien cassé : la cible est créée), et c'est le répertoire de la cible qui doit être accessible en
écriture (le remplacement atomique y crée le fichier temporaire), pas celui du lien. Une boucle de liens symboliques
est refusée (« trop de niveaux de liens symboliques », code `1`, rien de modifié). `\n` dans le texte donne un retour à la ligne ; un texte vide
(ou fait d'espaces) est refusé. Un texte ou un nom de fichier qui commence par `-` se passe après `--` :
`watermark -- doc.pdf "-50 %" out.pdf`.

| Option | Rôle | Défaut |
|---|---|---|
| `-o`, `--opacity` | Opacité du texte, de 0 (exclu) à 1 | `0.3` |
| `-c`, `--color` | Couleur : nom (`red`) ou `#rrggbb` | `#808080` (gris) |
| `-a`, `--angle` | Angle en degrés, sens anti-horaire | diagonale montante bas-gauche → haut-droite, propre à chaque page ou image |
| `-t`, `--tile` | Mosaïque : texte répété sur toute la page (PDF : sur la TrimBox) | — |
| `-p`, `--font` | Police TrueType/OpenType | DejaVu Sans Bold |
| `-q`, `--quality` | Qualité JPEG de sortie, 1-100 (ignorée hors JPEG) | `92` |
| `-r`, `--dpi` | Résolution du filigrane sur un PDF, 36-600 (ignorée hors PDF) | `200` |
| `-f`, `--force` | Écrase la destination si elle existe | — |
| `-V`, `--version` | Version | — |
| `-h`, `--help` | Aide | — |

- **JPEG** : le texte est fondu dans l'image ; l'orientation EXIF est appliquée (pixels remis à l'endroit, tag
  Orientation absent en sortie), le profil ICC, l'EXIF et la résolution sont conservés. Un JPEG en niveaux de gris reste
  en niveaux de gris (la couleur est convertie en gris) ; un JPEG CMYK est converti en RGB, sans profil ICC.
- **PNG** : même traitement que le JPEG (orientation EXIF appliquée, tag Orientation absent en sortie), et la
  transparence est conservée : le texte se pose aussi sur les zones transparentes (composition alpha, sans halo), un
  pixel transparent loin du texte reste transparent. Profil ICC, EXIF, résolution et textes (`tEXt`, `zTXt`, `iTXt`,
  dont le XMP) sont conservés ; le fichier est écrit avec `optimize`. RGB et niveaux de gris (`L`, `LA`) sont gardés,
  RGBA aussi ; une palette, une couleur transparente (`tRNS`) ou un autre mode donnent du RGBA (du RGB si l'image est
  opaque), un PNG 1 bit du gris, un PNG 16 bits est ramené à 8 bits. La transparence `tRNS` d'un PNG 16 bits est
  gardée : en gris elle est exacte (calculée sur les 16 bits, résultat en `LA`) ; en RGB la couleur transparente est
  comparée sur l'octet haut de chaque composante (approximation : des couleurs 16 bits voisines de la clé peuvent
  devenir transparentes). Dans le XMP, `tiff:Orientation` est retiré (l'image écrite est toujours à l'endroit) : attribut, élément simple ou vide, ou élément à contenu structuré (`rdf:parseType="Resource"`), pour tout préfixe lié à l'espace de noms TIFF (`http://ns.adobe.com/tiff/1.0/`) ; un préfixe `tiff` lié à un autre espace de noms, un texte ou un commentaire qui contient `tiff:Orientation="6"` ne sont pas touchés, et le reste du XMP est repris tel quel (préfixes compris). Si le XMP n'est pas du XML bien formé, repli sur un retrait textuel plus grossier. Les autres chunks (gamma, sRGB…) ne sont pas
  repris, et un PNG animé (APNG) est réduit à sa première image. `-q` est sans effet.
- **PDF** : le filigrane est une image transparente posée par-dessus chaque page avec `qpdf --overlay`. Les pages ne
  sont pas rastérisées (le texte reste sélectionnable). Les pages de tailles différentes, la rotation (`/Rotate` 90, 180,
  270), la CropBox et la TrimBox sont gérées (lues par `pdfinfo`) : le filigrane est centré sur la zone visible, à
  l'endroit dans le sens d'affichage. Il ne déborde jamais de la TrimBox : si elle est plus petite que la zone
  affichée, la marge reste sans filigrane (limite de `qpdf --overlay`). Une CropBox, ou une TrimBox, qui dépasse la
  MediaBox décale le centrage (non corrigé : `pdfinfo` ne donne pas la valeur brute). Le nombre de pages est lu par
  `qpdf --show-npages`, et la sortie est refusée si `qpdf` n'écrit pas autant de pages que la source. Un PDF protégé par un mot de passe est refusé (« PDF illisible ») ; un PDF chiffré dont le mot de passe
  utilisateur est vide est accepté, et la sortie est toujours chiffrée. Les avertissements de `qpdf` (PDF abîmé mais
  réparable) sont affichés sur stderr, le code retour reste `0`. `-r` est sans effet.
- **Codes retour** : `0` succès, `1` erreur (message sur stderr), `2` option invalide, `128` + numéro d'un signal reçu.
- Dépendances : Python 3 avec Pillow ; pour le PDF, `qpdf` et `pdfinfo` (paquet poppler-utils).

```bash
watermark scan.jpg "Copie pour l'agence X" scan-filigrane.jpg
watermark logo.png "Brouillon" logo-brouillon.png
watermark -o 0.2 -c red -t photo.jpeg "CONFIDENTIEL\nNe pas diffuser" photo-marquee.jpeg
watermark -a 0 -f contrat.pdf "Copie 12/2026" contrat-copie.pdf
watermark -- contrat.pdf "-50 %" contrat-solde.pdf
```

## whosshkey

```bash
whosshkey [-H hôte] [-w secondes] [-V] [options de last…]
```

Sortie de `last -Fiw`, avec une colonne de plus : le commentaire de la clef SSH utilisée, retrouvé en croisant les
`Accepted publickey` de sshd (`/var/log/auth.log` et ses rotations, compressées comprises, sinon `journalctl`) avec
les fichiers de clefs de tous les comptes — ceux de `getent passwd`, plus ceux vus dans les logs sshd, demandés un
par un pour les annuaires LDAP/SSSD non énumérés — (`AuthorizedKeysFile` de `sshd -T`, à défaut `.ssh/authorized_keys` et
`.ssh/authorized_keys2`). Clef absente de ces fichiers : `clef inconnue (empreinte)` ; clef sans commentaire :
`no comment`. Fonctionne avec gawk comme avec mawk.

L'empreinte (`SHA256:…`) est un résumé de la clef publique : c'est ce que sshd note dans ses logs, et
`ssh-keygen -lf ~/.ssh/authorized_keys` donne celle de chaque clef d'un fichier. Pour une clef inconnue, whosshkey
liste après le tableau, pour chaque compte concerné, les fichiers de clefs essayés (`N clef(s)`, `absent`,
`inaccessible (droits)`, `illisible`, `pas un fichier`, ou compte inconnu de `getent passwd`), signale si `sshd -T` n'a pas pu être lu (lancé sans root : chemins par défaut)
et si sshd prend aussi des clefs d'un `AuthorizedKeysCommand` (LDAP, FreeIPA…), que whosshkey n'interroge pas.

| Option | Rôle | Défaut |
|---|---|---|
| `-H hôte` | Lance l'analyse sur un hôte distant via `ssh` + `sudo` (qui peut demander son mot de passe) | local |
| `-w secondes` | Écart maximal entre le log sshd et l'heure de `last` | 10 |
| `-V` | Version | — |

Doit tourner en root (ou sudo) pour lire les logs et les `authorized_keys` des autres comptes.
