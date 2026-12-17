# Module commun à last-authentik et authentik-ctl (doit rester à côté des scripts).
# Pas d'état global caché : la configuration et les caches vivent dans un objet Config.

import atexit
import collections
import configparser
import contextlib
import copy
import http.cookiejar
import math
import signal
import threading
import time
import unicodedata
import warnings
# requests système (apt) + urllib3/chardet plus récents (pip) : avertissement
# RequestsDependencyWarning à chaque lancement ; masqué, lui seul.
# (doit rester AVANT l'import de requests)
warnings.filterwarnings("ignore", message=r"urllib3 \(.*\) or chardet \(.*\) doesn't match a supported version")
import requests
import argparse
import json
from datetime import datetime, timedelta, timezone
import ipaddress
import os
import re
import shlex
import socket
import ssl
import sys
import uuid
from urllib.parse import urlsplit, quote

def parse_date(date_str):
    try:
        return datetime.strptime(date_str, "%Y-%m-%d")
    except ValueError:
        raise argparse.ArgumentTypeError(f"date invalide : {date_str!r} (attendu AAAA-MM-JJ)")

def parse_limit(value):
    """Limite de lignes (option -l/-n) : entier ≥ 0 (0 = sans limite) ; une limite négative ne
    montrerait rien sans erreur : refusée (erreur argparse, code 2)."""
    try:
        n = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError(f"invalid int value: {value!r}")
    if n < 0:
        raise argparse.ArgumentTypeError(f"limite négative refusée : {value!r} (0 = sans limite)")
    return n

def parse_timeout(value):
    """Délai en secondes (option --timeout) : nombre fini > 0."""
    try:
        n = float(value)
    except ValueError:
        raise argparse.ArgumentTypeError(f"invalid float value: {value!r}")
    if not math.isfinite(n) or n <= 0:
        raise argparse.ArgumentTypeError(f"délai refusé : {value!r} (nombre de secondes fini > 0 attendu)")
    return n

def parse_uuid(value):
    """uuid de session, normalisé ; refuse toute autre chaîne (elle irait dans le chemin du DELETE)."""
    try:
        return str(uuid.UUID(value))
    except ValueError:
        raise argparse.ArgumentTypeError(f"uuid de session invalide : {value!r}")

class IpTarget:
    """Adresse IP ou réseau CIDR visé par `revoke-ip` (voir parse_ip_target). label : forme canonique
    (affichée, relancée) ; kind : « adresse » ou « réseau » ; nets : réseaux comparés (l'adresse est
    un /32 ou /128 ; une adresse ou un réseau IPv6 d'IPv4 mappées a en plus son équivalent IPv4).
    Deux cibles de même forme canonique sont égales (un argument donné deux fois n'est traité qu'une fois)."""
    __slots__ = ('label', 'kind', 'nets')

    def __init__(self, label, kind, nets):
        self.label, self.kind, self.nets = label, kind, nets

    def __eq__(self, other):
        return isinstance(other, IpTarget) and self.label == other.label

    def __hash__(self):
        return hash(self.label)

    def __str__(self):
        return self.label

    def matches(self, value):
        """Vrai si `value` (le last_ip d'une session) est une adresse IP lisible comprise dans la cible.
        Absent (None), pas un texte ou illisible : faux, jamais visé. Une adresse IPv4 mappée
        (`::ffff:192.0.2.1`) est comparée aussi sous sa forme IPv4 ; une zone IPv6 (`%eth0`) est ignorée."""
        if not isinstance(value, str):
            return False
        try:
            addr = ipaddress.ip_address(value)
        except ValueError:
            return False
        mapped = getattr(addr, 'ipv4_mapped', None)
        forms = (addr, mapped) if mapped is not None else (addr,)
        return any(form in net for form in forms for net in self.nets if form.version == net.version)

def parse_ip_target(value):
    """Adresse ou réseau visé par `revoke-ip` : adresse IPv4 ou IPv6 (toute écriture : `2001:0db8::1` =
    `2001:db8::1`) ou réseau CIDR `adresse/N` (N en chiffres : pas de masque `255.255.255.0`).
    Refusés (erreur argparse, code 2) : texte illisible, zone IPv6 dans l'argument (`fe80::1%eth0`), réseau /0
    (toutes les sessions : une révocation générale n'est pas une révocation par IP) et réseau avec des bits
    d'hôte (`192.0.2.10/24` : la commande destructrice ne devine pas entre le réseau `192.0.2.0/24` et
    l'adresse `192.0.2.10`). IPv4 mappée (`::ffff:192.0.2.1`) : même hôte que `192.0.2.1`, les deux formes
    se retrouvent (argument comme session) ; un réseau IPv6 qui contient `::ffff:0:0/96` en entier (`::ffff:0:0/96`,
    `::/64`, `::/1`… : il viserait toutes les sessions IPv4 écrites sous forme mappée, soit un /0 en IPv4) est
    refusé comme un /0."""
    def invalid(why=''):
        return argparse.ArgumentTypeError(f"adresse IP ou réseau CIDR invalide : {value!r}{why}")
    if '%' in value:
        raise invalid(" (zone IPv6 « % » non acceptée)")
    if '/' in value:
        base, _, bits = value.partition('/')
        if not re.fullmatch(r'[0-9]{1,3}', bits):
            raise invalid(" (longueur de préfixe attendue : /N)")
        try:
            net = ipaddress.ip_network(value, strict=False)
            host_bits = ipaddress.ip_address(base) != net.network_address
        except ValueError:
            raise invalid()
        if net.prefixlen == 0:
            raise argparse.ArgumentTypeError(f"réseau /0 refusé : {value!r} (couvrirait toutes les sessions)")
        if net.version == 6 and net.supernet_of(ipaddress.ip_network('::ffff:0:0/96')):
            raise argparse.ArgumentTypeError(f"réseau /0 refusé : {value!r} (contient ::ffff:0:0/96, soit toutes les sessions IPv4 en forme mappée : équivaut à /0 en IPv4)")
        if host_bits:
            raise argparse.ArgumentTypeError(f"bits d'hôte dans {value!r} : le réseau serait {net} (une seule adresse : {base})")
        label, kind = str(net), 'réseau'
    else:
        try:
            addr = ipaddress.ip_address(value)
        except ValueError:
            raise invalid()
        net = ipaddress.ip_network(str(addr))
        mapped = getattr(addr, 'ipv4_mapped', None)
        label, kind = (f"::ffff:{mapped}" if mapped is not None else str(addr)), 'adresse'
    nets = [net]
    if net.version == 6 and net.prefixlen > 96 and getattr(net.network_address, 'ipv4_mapped', None) is not None:
        nets.append(ipaddress.ip_network((net.network_address.ipv4_mapped, net.prefixlen - 96)))
    return IpTarget(label, kind, tuple(nets))

def as_text(value):
    """Champ texte d'une réponse de l'API : tel quel si chaîne, None si absent, sinon converti
    (un nombre, une liste… à la place d'une chaîne ne doit pas faire planter l'affichage)."""
    return value if isinstance(value, str) or value is None else str(value)

def newGet(dico: dict, path: str, default=None, split=","):
    """
    Récupère une valeur dans un dictionnaire imbriqué en suivant un chemin de clés séparées par des virgules.
    Exemple : newGet(dico, "a,b,c", None) -> dico['a']['b']['c'] si elles existent, sinon None.
    """
    keys = path.split(split)
    current = dico
    for key in keys:
        if isinstance(current, dict) and key in current:
            current = current[key]
        else:
            return default
    return current

# 🔧 Configuration

class Config:
    """Configuration d'une section de ~/.authentikrc + caches de l'exécution."""
    pass

def _config_number(config, cfgfile, section, key, cast, default, expected, valid=None):
    """Valeur numérique d'une clé de la section : `default` si la clé est absente ; valeur vide,
    illisible ou refusée par `valid` : message (section, clé, valeur) sur stderr, code 4."""
    raw = config.get(section, key, fallback=None)
    if raw is None:
        return default
    try:
        value = cast(raw.strip())
        if valid is not None and not valid(value):
            raise ValueError(raw)
    except ValueError:
        print(f'Valeur invalide pour {key} dans [{section}] de {cfgfile} : {raw!r} ({expected} attendu)', file=sys.stderr)
        sys.exit(4)
    return value

def load_config(section, script, version):
    """Lit ~/.authentikrc, section `section`. Fichier, section, url ou token absent :
    message sur stderr, code 4. Initialise Sentry (release `script@version`) si un dsn
    est configuré (celui de la section, sinon celui de [authentik])."""
    cfgfile = os.path.expanduser("~/.authentikrc")
    config = configparser.ConfigParser(interpolation=None)
    try:
        # ouvert ici (et non par config.read, qui ignore en silence un fichier qu'il ne peut ouvrir)
        with open(cfgfile) as f:
            config.read_file(f, cfgfile)
    except (FileNotFoundError, NotADirectoryError):
        print(f'No config file {cfgfile}', file=sys.stderr)
        sys.exit(4)
    except OSError as e:   # présent mais illisible : droits, répertoire…
        print(f'Fichier de configuration illisible {cfgfile} : {e.strerror or e}', file=sys.stderr)
        sys.exit(4)
    except (configparser.Error, UnicodeDecodeError) as e:   # syntaxe INI invalide, encodage
        print(f'Fichier de configuration invalide {cfgfile} : {e}', file=sys.stderr)
        sys.exit(4)

    if not config.has_section(section):
        print(f'Section [{section}] absente de {cfgfile}', file=sys.stderr)
        sys.exit(4)

    cfg = Config()
    cfg.section = section
    cfg.sentry = None
    # dsn de la section, sinon celui de [authentik]
    cfg.dsn = config.get(section, 'dsn', fallback=config.get('authentik', 'dsn', fallback=None))
    if cfg.dsn:
        try:
            import sentry_sdk
            from sentry_sdk.utils import BadDsn
        except ImportError as e:   # dsn configuré sans le module : pas de trace Python
            src = section if config.has_option(section, 'dsn') else 'authentik'
            print(f"dsn configuré dans [{src}] de {cfgfile} mais le module sentry_sdk n'est pas installé ({e}) : installer sentry-sdk ou retirer la clé dsn", file=sys.stderr)
            sys.exit(4)
        cfg.sentry = sentry_sdk
        try:
            sentry_sdk.init(
                dsn=cfg.dsn,
                environment="production",
                release=f"{script}@{version}",
                # Set traces_sample_rate to 1.0 to capture 100%
                # of transactions for performance monitoring.
                # We recommend adjusting this value in production.
                traces_sample_rate=1.0
                )
        except BadDsn as e:
            shown = re.sub(r'//[^@/]*@', '//***@', cfg.dsn)   # la clé publique du dsn n'est pas répétée
            src = section if config.has_option(section, 'dsn') else 'authentik'   # d'où vient réellement le dsn
            print(f'Valeur invalide pour dsn dans [{src}] de {cfgfile} : {shown!r} ({e})', file=sys.stderr)
            sys.exit(4)

    cfg.url             = config.get(section, 'url',fallback=None)
    cfg.token           = config.get(section, 'token',fallback=None)
    cfg.excluding       = config.get(section,'nouseractip',fallback=None)
    cfg.query_event     = config.get(section,'query_event', fallback="/api/v3/events/events/")
    cfg.query_authsess  = config.get(section,'query_authsess', fallback="/api/v3/core/authenticated_sessions/")
    cfg.query_users     = config.get(section,'query_users', fallback="/api/v3/core/users/")
    cfg.query_sources   = config.get(section,'query_sources', fallback="/api/v3/sources/")
    cfg.query_schedules = config.get(section,'query_schedules', fallback="/api/v3/tasks/schedules/")
    cfg.query_providers = config.get(section,'query_providers', fallback="/api/v3/providers/all/")
    cfg.query_applications = config.get(section,'query_applications', fallback="/api/v3/core/applications/")
    cfg.query_rac_tokens = config.get(section,'query_rac_tokens', fallback="/api/v3/rac/connection_tokens/")
    cfg.timeout         = _config_number(config, cfgfile, section, 'timeout', float, 30, "nombre de secondes fini > 0",
                                         lambda v: math.isfinite(v) and v > 0)
    cfg.page_size       = _config_number(config, cfgfile, section, 'page_size', int, 100, "entier ≥ 0",
                                         lambda v: v >= 0)
    hideusertmp         = config.get(section,'hideuser',fallback='')
    cfg.hideuser        = [h.strip().lower() for h in hideusertmp.split(',') if h.strip()]

    for key, val in (('url', cfg.url), ('token', cfg.token)):
        if not val:
            print(f'Clé {key} absente ou vide dans [{section}] de {cfgfile}', file=sys.stderr)
            sys.exit(4)
    cfg.url = cfg.url.rstrip('/')
    if not re.match(r'https?://', cfg.url, re.IGNORECASE):
        shown = re.sub(r'//[^@/]*@', '//***@', cfg.url)   # un éventuel mot de passe de l'url n'est pas répété
        print(f'Valeur invalide pour url dans [{section}] de {cfgfile} : {shown!r} (http:// ou https:// attendu)', file=sys.stderr)
        sys.exit(4)
    try:
        cfg.token.encode('latin-1')   # en-tête HTTP : latin-1 seulement
        encodable = True
    except UnicodeEncodeError:
        encodable = False
    if not encodable or re.search(r'[\x00-\x20\x7f]', cfg.token):   # le jeton lui-même n'est jamais répété
        print(f'Valeur invalide pour token dans [{section}] de {cfgfile} : caractère hors latin-1, espace ou retour à la ligne (jeton non répété)', file=sys.stderr)
        sys.exit(4)

    cfg.event_limit = _config_number(config, cfgfile, section, 'event_limit', int, 20, "entier ≥ 0",
                                     lambda v: v >= 0)
    cfg.delete_workers = _config_number(config, cfgfile, section, 'delete_workers', int, DELETE_WORKERS, "entier ≥ 1",
                                        lambda v: v >= 1)   # DELETE de sessions simultanés (authentik-ctl revoke-user, revoke-ip, disable-user) ; 1 = en série
    cfg.headers = {
        'Authorization': f'Bearer {cfg.token}',
        'Accept': 'application/json'
        }
    cfg.users_cache = {}
    cfg.users_warned = False
    cfg.me_read = False     # users/me/ lu (une fois)
    cfg.me_pk = None        # pk du compte du jeton, None si illisible
    cfg.me_status = None    # statut HTTP de users/me/
    cfg.me_name = None      # nom du compte du jeton, None si absent
    cfg.me_superuser = None # is_superuser du compte du jeton : True/False, None si absent ou illisible
    cfg.me_warned = False   # avertissement « compte du jeton illisible » déjà donné
    cfg.su_warned = False   # avertissement « non superutilisateur » déjà donné
    cfg.su_texts = set()    # conséquences déjà écrites (avertissements `distinct` de warn_not_superuser)
    return cfg

# 📡 Requêtes API

def exit_on_interrupt():
    """Ctrl-C pendant une commande qui ne fait que lister : « Interrompu. » sur stderr, code 130
    (convention du shell), sans trace Python."""
    def handler(signum, frame):
        os.write(2, b"\nInterrompu.\n")
        sys.exit(130)
    signal.signal(signal.SIGINT, handler)

class _MutedStream:
    """sys.stdout et sys.stderr d'une commande qui modifie des choses : une sortie coupée (`| head`
    fermé, BrokenPipeError ; toute autre erreur d'écriture de même, disque plein par exemple,
    /dev/full) ne doit jamais interrompre le travail. À la première coupure la sortie
    devient muette (écritures suivantes avalées ; le descripteur est redirigé vers /dev/null,
    donc plus d'erreur non plus à la fermeture de l'interpréteur). Un flux fermé au départ
    (`2>&-`, sys.stderr None) n'est pas enveloppé : print(file=None) écrit alors sur stdout."""
    def __init__(self, real):
        self._real = real
        self._muted = False

    def _mute(self):
        self._muted = True
        try:
            fd = os.open(os.devnull, os.O_WRONLY)
            try:
                os.dup2(fd, self._real.fileno())
            finally:
                os.close(fd)
        except (OSError, ValueError, AttributeError):
            pass
        try:
            self._real.flush()   # vide le tampon vers /dev/null (sinon rejeté à la destruction)
        except (OSError, ValueError):
            pass

    def write(self, text):
        if not self._muted:
            try:
                return self._real.write(text)
            except OSError:
                self._mute()
        return len(text)

    def flush(self):
        if not self._muted:
            try:
                self._real.flush()
            except OSError:
                self._mute()

    def __getattr__(self, name):
        return getattr(self._real, name)

def mute_broken_stdout():
    """À appeler au début d'une commande qui modifie des choses (revoke, revoke-user, revoke-ip, disable-user,
    enable-user, sync-source) : SIGPIPE ignoré (c'est le défaut de Python) et sorties standard ET d'erreur
    devenant muettes quand leur lecteur est parti ou plein (voir _MutedStream) ; le travail va
    jusqu'au bout, le code de sortie est celui du travail."""
    if hasattr(signal, 'SIGPIPE'):
        signal.signal(signal.SIGPIPE, signal.SIG_IGN)
    if sys.stdout is not None and not isinstance(sys.stdout, _MutedStream):
        sys.stdout = _MutedStream(sys.stdout)
    if sys.stderr is not None and not isinstance(sys.stderr, _MutedStream):
        sys.stderr = _MutedStream(sys.stderr)

@contextlib.contextmanager
def _sigpipe_ignored():
    """Les commandes de liste laissent SIGPIPE à son action par défaut (sortie vers `| head` : fin
    silencieuse) ; pendant une requête réseau il est ignoré, comme le fait Python : un serveur qui ferme la
    connexion donne une erreur réseau (code 3), pas la mort silencieuse du processus."""
    if not hasattr(signal, 'SIGPIPE'):
        yield
        return
    previous = signal.signal(signal.SIGPIPE, signal.SIG_IGN)
    try:
        yield
    finally:
        signal.signal(signal.SIGPIPE, previous)

_session_lock = threading.Lock()

def _session(cfg):
    """requests.Session du fil courant : les requêtes d'une exécution partagent leurs connexions
    (keep-alive : une seule connexion TCP+TLS au lieu d'une par requête). Une Session par fil (celle
    de requests ne garantit pas l'usage concurrent) ; créées à la demande, fermées à la sortie du
    programme (atexit : aucun ResourceWarning). Comme requests.request avant elle : aucune relance
    (adaptateur par défaut, max_retries=0 : un DELETE ou un PATCH n'est jamais rejoué ; seul un GET dont
    la connexion réutilisée a été coupée est refait une fois, voir _request), cookies
    jamais mémorisés (chaque requête ne porte que ses en-têtes), proxies et variables d'environnement
    lus à chaque requête."""
    local = cfg.__dict__.setdefault('http_local', threading.local())
    session = getattr(local, 'session', None)
    if session is None:
        session = requests.Session()
        session.cookies.set_policy(http.cookiejar.DefaultCookiePolicy(allowed_domains=[]))
        with _session_lock:
            opened = cfg.__dict__.setdefault('http_sessions', [])
            if not opened:
                atexit.register(_close_sessions, opened)
            opened.append(session)
        local.session = session
    return session

def _close_sessions(sessions):
    for session in sessions:
        try:
            session.close()
        except Exception:
            pass

def _connection_dropped(e):
    """True si e est une coupure de connexion SANS réponse (RemoteDisconnected, ConnectionResetError,
    BrokenPipeError, ProtocolError « Connection aborted »), typiquement une connexion réutilisée que
    le serveur ou un proxy a fermée entre-temps. Jamais un délai dépassé, un refus, le DNS, le TLS
    ni un proxy en erreur."""
    if not isinstance(e, requests.exceptions.ConnectionError):
        return False
    if isinstance(e, (requests.exceptions.Timeout, requests.exceptions.SSLError,
                      requests.exceptions.ProxyError)):
        return False
    chain = _exception_chain(e)
    if any(isinstance(x, (socket.timeout, TimeoutError, ssl.SSLError, socket.gaierror,
                          ConnectionRefusedError)) for x in chain):
        return False
    return any(type(x).__name__ in ('RemoteDisconnected', 'ProtocolError')
               or isinstance(x, (ConnectionResetError, BrokenPipeError)) for x in chain)

def _request(cfg, method, url, **kwargs):
    session = _session(cfg)
    try:
        return session.request(method, url, **kwargs)
    except requests.exceptions.ConnectionError as e:
        # Keep-alive : le serveur ou un proxy a pu fermer la connexion réutilisée (keepalive_timeout
        # dépassé) au moment où on s'en servait. Un GET sans effet de bord est refait UNE fois sur une
        # connexion neuve (pool vidé) ; DELETE, PATCH et autres ne sont jamais rejoués.
        if str(method).upper() != 'GET' or not _connection_dropped(e):
            raise
        session.close()
        return session.request(method, url, **kwargs)

def _http(cfg, method, url, **kwargs):
    if threading.current_thread() is not threading.main_thread():
        # signal.signal n'existe que dans le fil principal : SIGPIPE est déjà ignoré par lui pendant
        # la lecture parallèle (prefetch_users), la disposition d'un signal étant celle du processus
        return _request(cfg, method, url, **kwargs)
    with _sigpipe_ignored():
        return _request(cfg, method, url, **kwargs)

def _exception_chain(e):
    """Exceptions de la chaîne d'une erreur de requests, de la plus externe à la plus profonde :
    requests → urllib3 (args[0] ou reason) → OSError/socket (__cause__, __context__)."""
    chain, seen = [], set()
    while e is not None and id(e) not in seen:
        seen.add(id(e))
        chain.append(e)
        nxt = None
        inner = [a for a in e.args if isinstance(a, BaseException)]
        if inner:
            nxt = inner[0]
        elif isinstance(getattr(e, 'reason', None), BaseException):
            nxt = e.reason
        else:
            nxt = e.__cause__ or e.__context__
        e = nxt
    return chain

def _tls_reason(text):
    t = text.lower()
    if 'hostname' in t or "doesn't match" in t or 'does not match' in t:
        return "erreur TLS : le nom du certificat ne correspond pas à l'hôte"
    if 'self-signed' in t or 'self signed' in t:
        return "erreur TLS : certificat auto-signé non reconnu"
    if 'expired' in t:
        return "erreur TLS : certificat expiré"
    if 'certificate verify failed' in t or 'local issuer' in t:
        return "erreur TLS : certificat non vérifié (autorité inconnue)"
    if 'wrong_version_number' in t or 'unknown protocol' in t or 'record layer' in t:
        return "erreur TLS : le serveur ne répond pas en TLS (URL en https:// vers un port http ?)"
    return "erreur TLS : " + _short(text)

def _short(text, n=120):
    """Texte d'une exception sans l'URL ni l'adresse mémoire d'un objet, tronqué."""
    text = re.sub(r'<[^<>]*object at 0x[0-9a-f]+>:?\s*', '', str(text))
    text = re.sub(r'(with )?url: \S+', '', text)
    text = re.sub(r'\s+', ' ', text).strip(' :')
    return text if len(text) <= n else text[:n - 1] + '…'

_ERRNO_TEXT = {111: "connexion refusée", 113: "pas de route vers l'hôte", 101: "réseau injoignable",
               110: "délai de connexion dépassé", 104: "connexion coupée par le serveur",
               32: "connexion coupée par le serveur"}
_DNS_RE = re.compile(r'name or service not known|temporary failure in name resolution|nodename nor servname|getaddrinfo failed|no address associated|name resolution', re.IGNORECASE)

def describe_network_error(e, cfg=None, step=None):
    """Erreur réseau lisible, une ligne : `<hôte>:<port> <cause> (<étape>)`. La cause est tirée de la
    chaîne d'exceptions (DNS, refus, pas de route, délai, coupure, TLS, proxy…), jamais l'URL avec ses
    paramètres. step : étape courte (« lecture des sessions »…) ; None = méthode + chemin de la
    requête (sans paramètres) ; '' = aucune (le message qui entoure la dit déjà)."""
    req = getattr(e, 'request', None)
    url = getattr(req, 'url', None) or (cfg.url if cfg is not None else '')
    parts = urlsplit(url or '')
    host = parts.hostname or '?'
    try:
        port = parts.port or {'https': 443, 'http': 80}.get(parts.scheme)
    except ValueError:
        port = None
    where = f"[{host}]" if ':' in host else host
    if port:
        where += f":{port}"
    chain = _exception_chain(e)
    timeout = f"{cfg.timeout:g} s" if cfg is not None and getattr(cfg, 'timeout', None) else None
    texts = [str(x) for x in chain]
    errno_ = next((x.errno for x in chain if isinstance(x, OSError) and isinstance(x.errno, int)), None)
    if errno_ is None:
        for t in texts:
            m = re.search(r'\[Errno (-?\d+)\]', t)
            if m:
                errno_ = int(m.group(1))
                break
    def has(*names):
        return any(type(x).__name__ in names for x in chain)
    if isinstance(e, requests.exceptions.ProxyError) or has('ProxyError'):
        inner = _ERRNO_TEXT.get(errno_) or ("nom introuvable (DNS)" if any(isinstance(x, socket.gaierror) for x in chain) or any(_DNS_RE.search(t) for t in texts) else _short(texts[-1]))
        cause = "erreur du proxy" + (f" : {inner}" if inner else '')
    elif isinstance(e, requests.exceptions.SSLError) or any(isinstance(x, ssl.SSLError) for x in chain) or has('SSLError'):
        tls = next((str(x) for x in chain if isinstance(x, ssl.SSLError)), None)
        cause = _tls_reason(tls or ' '.join(texts))
    elif isinstance(e, requests.exceptions.ConnectTimeout) or has('ConnectTimeoutError'):
        cause = "délai de connexion dépassé" + (f" (timeout {timeout})" if timeout else '')
    elif isinstance(e, requests.exceptions.ReadTimeout) or has('ReadTimeoutError'):
        cause = "pas de réponse dans le délai" + (f" ({timeout})" if timeout else '')
    elif isinstance(e, requests.exceptions.Timeout) or any(isinstance(x, (TimeoutError, socket.timeout)) for x in chain):
        cause = ("délai de connexion dépassé" if errno_ == 110 else "délai dépassé") + (f" ({timeout})" if timeout else '')
    elif any(isinstance(x, socket.gaierror) for x in chain) or has('NameResolutionError') or any(_DNS_RE.search(t) for t in texts):
        cause = "nom introuvable (DNS)"
    elif errno_ in _ERRNO_TEXT:
        cause = _ERRNO_TEXT[errno_]
    elif has('RemoteDisconnected', 'ProtocolError', 'ConnectionResetError', 'BrokenPipeError', 'IncompleteRead', 'ChunkedEncodingError') \
            or any(isinstance(x, (ConnectionResetError, BrokenPipeError)) for x in chain):
        cause = "connexion coupée par le serveur"
    else:
        cause = _short(texts[-1]) or type(e).__name__
    if step is None:
        step = f"{getattr(req, 'method', None) or ''} {parts.path}".strip()
    return f"{where} {cause}" + (f" ({step})" if step else '')

def _network_error(cfg, e, step=None):
    if cfg.dsn:
        cfg.sentry.capture_exception(e)   # l'exception brute
    print(f"Erreur réseau : {describe_network_error(e, cfg, step)}", file=sys.stderr)
    sys.exit(3)

def api_get(cfg, path, params=None, soft=False, step=None):
    """GET JSON sur l'API. Erreur réseau : code 3 (step : étape nommée dans le message, voir
    describe_network_error). HTTP ≠ 200 ou réponse non JSON : code 5, ou None si soft (l'appelant se débrouille)."""
    try:
        response = _http(cfg, 'GET', f"{cfg.url}{path}", params=params, headers=cfg.headers, timeout=cfg.timeout)
    except requests.RequestException as e:
        _network_error(cfg, e, step)
    if response.status_code != 200:
        if soft:
            return None
        print(f"Mauvaise réponse : HTTP {response.status_code} {response.reason} : {response.text[:300]}", file=sys.stderr)
        sys.exit(5)
    try:
        return response.json()
    except ValueError:
        if soft:
            return None
        print(f"Réponse non JSON (HTTP 200) : {response.text[:300]}", file=sys.stderr)
        sys.exit(5)

def api_request(cfg, method, path, json=None, params=None, step=None):
    """Requête brute (réponse rendue telle quelle) ; erreur réseau : code 3.
    json : corps JSON (Content-Type posé par requests) ; params : paramètres d'URL."""
    try:
        return _http(cfg, method, f"{cfg.url}{path}", params=params, json=json, headers=cfg.headers, timeout=cfg.timeout)
    except requests.RequestException as e:
        _network_error(cfg, e, step)

def api_try(cfg, method, path, json=None, params=None):
    """Comme api_request, sans arrêt sur erreur réseau : (réponse, None) ou (None, exception).
    Pour une requête dont l'effet doit être vérifié après une erreur (PATCH d'un compte)."""
    try:
        return _http(cfg, method, f"{cfg.url}{path}", params=params, json=json, headers=cfg.headers, timeout=cfg.timeout), None
    except requests.RequestException as e:
        return None, e

def list_page(data):
    """(résultats, page suivante) d'une page de liste de l'API, ou None si la forme est inattendue
    (pas un objet, `results` pas une liste d'objets, `pagination` pas un objet)."""
    if not isinstance(data, dict):
        return None
    results = data.get('results', [])
    pagination = data.get('pagination') or {}
    if not isinstance(results, list) or not all(isinstance(x, dict) for x in results) or not isinstance(pagination, dict):
        return None
    return results, pagination.get('next') or 0

# 🧰 Filtres (communs aux événements et aux sessions)

def ip_key(text):
    """Clé de comparaison d'une adresse IP : forme canonique (ipaddress, zone `%` comprise : `FE80::0001%eth0`
    = `fe80::1%eth0`) quand le texte est une IP valide, sinon le texte en minuscules. Les deux côtés d'une
    comparaison passent par là : canonique des deux côtés seulement quand les deux sont des IP valides."""
    try:
        return str(ipaddress.ip_address(text)).lower()
    except ValueError:
        return text.lower()

class Filters:
    """Filtres locaux, comparés sans casse (sauf les id). None = filtre absent."""
    def __init__(self, action=None, exclude_action=None, username=None, exclude_username=None,
                 email=None, exclude_email=None, brand=None, exclude_brand=None,
                 ip=None, exclude_ip=None, id=None, excluding=None):
        self.actions     = [u.lower() for u in action] if action else None
        self.noactions   = [u.lower() for u in exclude_action] if exclude_action else None
        self.usernames   = [u.lower() for u in username] if username else None
        self.nousernames = [u.lower() for u in exclude_username] if exclude_username else None
        self.emails      = [e.lower() for e in email] if email else None
        self.noemails    = [e.lower() for e in exclude_email] if exclude_email else None
        self.brands      = [b.lower() for b in brand] if brand else None
        self.nobrands    = [b.lower() for b in exclude_brand] if exclude_brand else None
        self.ips         = [ip_key(i) for i in ip] if ip else None
        self.noips       = [ip_key(i) for i in exclude_ip] if exclude_ip else None
        self.ip_raw      = ip      # tel que saisi (préfiltrage serveur)
        self.ids         = id
        # exclusions `utilisateur:action:ip` (clé nouseractip) ; None = aucune
        self.excludes    = [x.strip().lower() for x in excluding.split(',') if x.strip()] if excluding else None

# 👤 Sessions authentifiées

def user_info(cfg, pk):
    """Utilisateur (dict) d'après son pk, mis en cache ; {} si illisible (affiché #pk). Avertissement
    unique « utilisateurs illisibles » seulement si le serveur refuse le jeton (HTTP 401 ou 403)."""
    if pk not in cfg.users_cache:
        if pk is None:
            cfg.users_cache[pk] = {}
        else:
            r = api_request(cfg, 'GET', f"{cfg.query_users}{pk}/", step="lecture d'un utilisateur")
            _store_user(cfg, pk, r)
    return cfg.users_cache[pk]

def _store_user(cfg, pk, r):
    """Range dans le cache la réponse r de GET users/<pk>/ ({} si illisible). Avertissement unique
    seulement si le serveur refuse le jeton (HTTP 401 ou 403)."""
    d = None
    if r.status_code == 200:
        try:
            d = r.json()
        except ValueError:
            pass
    elif r.status_code in (401, 403) and not cfg.users_warned:
        # droits du jeton : avertissement unique ; un autre échec (404 d'un compte supprimé…)
        # ne concerne que ce compte, affiché #pk sans avertissement
        print(f"Avertissement : utilisateurs illisibles via {cfg.query_users} (droits du jeton ?), affichés #pk", file=sys.stderr)
        cfg.users_warned = True
    if not isinstance(d, dict):
        d = {}
    cfg.users_cache[pk] = d

# Lecture des utilisateurs en lot. Une liste de sessions nomme un utilisateur par session : lire
# `users/<pk>/` un par un, en série, coûte un aller-retour réseau par utilisateur distinct.
# prefetch_users remplit le cache d'avance : d'abord par la liste des utilisateurs (peu de pages)
# quand l'annuaire est petit, sinon (et pour ce que la liste ne donne pas) par des lectures
# individuelles, 8 à la fois. Ce que ni l'une ni l'autre ne remplit est lu à la demande par user_info.
PREFETCH_MIN_DIRECTORY = 3      # à partir de ce nombre d'utilisateurs : lecture de la liste d'abord
PREFETCH_DIRECTORY_FLOOR = 200  # liste lue si son nombre d'utilisateurs ≤ max(200, 4 × utilisateurs nécessaires)
PREFETCH_WORKERS = 8            # lectures individuelles simultanées

def _parallel_results(fn, items, workers):
    """Applique fn à chaque élément dans `workers` fils démons ; rend (valeur, exception) de chacun,
    DANS L'ORDRE de `items`, à mesure qu'ils sont prêts. Aucun fil ne touche à la sortie ni n'arrête
    le programme (sys.exit n'y terminerait que le fil) : l'exception d'un fil est rendue à l'appelant,
    qui décide. Sortie anticipée (erreur, Ctrl-C : SystemExit dans l'appelant) : les tâches non
    démarrées sont abandonnées et rien n'attend les fils (démons : ils ne retiennent pas la sortie
    du programme)."""
    todo = collections.deque(range(len(items)))   # popleft : atomique
    results = [None] * len(items)
    ready = [threading.Event() for _ in items]
    stop = threading.Event()
    def work():
        while not stop.is_set():
            try:
                i = todo.popleft()
            except IndexError:
                return
            try:
                results[i] = (fn(items[i]), None)
            except BaseException as e:   # rien ne doit rester sans réponse : l'appelant attend chaque élément
                results[i] = (None, e)
            ready[i].set()
    for _ in range(min(workers, len(items))):
        threading.Thread(target=work, daemon=True).start()
    try:
        for i in range(len(items)):
            ready[i].wait()
            yield results[i]
    finally:
        stop.set()

def _directory_users(cfg, wanted):
    """Utilisateurs de la liste `query_users` dont le pk est dans `wanted` : {pk: dict}, ou {} si la
    liste n'est pas utilisable (HTTP ≠ 200 dont 401 et 403, non JSON, forme inattendue, annuaire trop
    grand : count > max(200, 4 × len(wanted))). Pages lues jusqu'à avoir tout trouvé ; une page
    illisible après la première arrête la lecture, ce qui manque est lu individuellement.
    `include_groups=false` : sans les groupes de chaque compte (paramètre inconnu : ignoré par le serveur)."""
    found = {}
    sparams = {'page_size': cfg.page_size} if cfg.page_size > 0 else {}
    page, tried = 1, set()
    while page and page not in tried and len(found) < len(wanted):
        tried.add(page)
        r, err = api_try(cfg, 'GET', cfg.query_users, params={**sparams, 'include_groups': 'false', 'page': page})
        if r is None:
            _network_error(cfg, err, "lecture d'un utilisateur")
        data = None
        if r.status_code == 200:
            try:
                data = r.json()
            except ValueError:
                pass
        lp = list_page(data)
        if lp is None:
            break
        if page == 1:
            count = data['pagination'].get('count') if isinstance(data.get('pagination'), dict) else None
            if not isinstance(count, int) or isinstance(count, bool) or count > max(PREFETCH_DIRECTORY_FLOOR, 4 * len(wanted)):
                return {}
        for u in lp[0]:
            pk = u.get('pk')
            try:
                if pk in wanted and pk not in found:
                    found[pk] = u
            except TypeError:   # pk illisible (liste, objet)
                pass
        page = lp[1]
    return found

def prefetch_users(cfg, pks):
    """Remplit cfg.users_cache pour les pk donnés pas encore connus (même contenu que user_info : un
    compte illisible y est {}, affiché #pk). Aucun effet visible hors du cache et de l'avertissement
    unique « utilisateurs illisibles » (HTTP 401/403 d'une lecture individuelle, donné dans l'ordre des
    pk, comme en série). Erreur réseau : code 3, étape « lecture d'un utilisateur ». À appeler dans le
    fil principal. Moins de deux pk à lire : rien (user_info les lira à la demande)."""
    needed = []
    for pk in pks:
        try:
            if pk is not None and pk not in cfg.users_cache and pk not in needed:
                needed.append(pk)
        except TypeError:   # pk non hachable : user_info le dira
            pass
    if len(needed) < 2:
        return
    with _sigpipe_ignored():   # processus entier : les fils n'y touchent pas (voir _http)
        if len(needed) >= PREFETCH_MIN_DIRECTORY:
            for pk, user in _directory_users(cfg, set(needed)).items():
                cfg.users_cache[pk] = user
            needed = [pk for pk in needed if pk not in cfg.users_cache]
        if len(needed) < 2:
            return
        def read(pk):
            return _http(cfg, 'GET', f"{cfg.url}{cfg.query_users}{pk}/", headers=cfg.headers, timeout=cfg.timeout)
        for pk, (r, err) in zip(needed, _parallel_results(read, needed, PREFETCH_WORKERS)):
            if isinstance(err, requests.RequestException):
                _network_error(cfg, err, "lecture d'un utilisateur")
            if err is not None:
                raise err
            _store_user(cfg, pk, r)

def prefetch_session_users(cfg, sessions, start=0, ahead=None):
    """prefetch_users pour les utilisateurs de sessions[start:]. ahead : nombre maximal d'utilisateurs
    distincts (pas encore connus) lus d'un coup, None = tous. Rend l'indice de la première session
    dont l'utilisateur n'a pas été lu d'avance (len(sessions) si toutes le sont)."""
    pks, end = [], len(sessions)
    for i in range(start, len(sessions)):
        pk = sessions[i].get('user')
        try:
            if pk is None or pk in cfg.users_cache or pk in pks:
                continue
        except TypeError:
            continue
        if ahead is not None and len(pks) >= ahead:
            end = i
            break
        pks.append(pk)
    prefetch_users(cfg, pks)
    return end

def session_names(cfg, sess):
    """(nom d'utilisateur, email en minuscules, ip) d'une session."""
    upk = sess.get('user')
    info = user_info(cfg, upk)
    username = as_text(info.get('username')) or (f'#{upk}' if upk is not None else 'None')
    return username, (as_text(info.get('email')) or '').lower(), as_text(sess.get('last_ip')) or 'None'

def geo_text(geo):
    """Localisation affichée (`<pays> <ville>`, parties vides omises) d'un objet géo d'Authentik
    (`geo_ip` d'une session, `context.geo` d'un événement : clés country, city, continent, lat,
    long). Absent, null, pas un objet, clés absentes ou vides : chaîne vide ; une valeur qui n'est
    pas une chaîne est convertie en texte (jamais d'exception)."""
    if not isinstance(geo, dict):
        return ''
    return ' '.join(str(g) for g in (geo.get('country'), geo.get('city')) if g)

def event_geo(event):
    """Localisation (geo_text) d'un événement : `context.geo`, rien de plus à lire sur le serveur."""
    return geo_text(newGet(event, 'context,geo'))

def event_country(event):
    """Pays (`context.geo.country`, texte) d'un événement ; chaîne vide si inconnu."""
    country = newGet(event, 'context,geo,country')
    return str(country) if country else ''

# Largeur d'affichage. Les colonnes sont alignées sur la largeur du texte à l'écran et non sur len() : un
# caractère large (CJK, émoji : 2 colonnes) ou combinant (accent séparé : 0 colonne) ne décale plus les colonnes.
# Pour un texte ASCII, la largeur est len() : sortie inchangée (un antislash du serveur, `DOMAINE\nicolas`, reste
# un caractère). La coupure se fait sur le texte BRUT, caractère par caractère, chacun comptant pour la largeur de
# son safe_text : un caractère de contrôle devient un échappement (`\x1b`, `\u202e`…) qui n'est jamais coupé au milieu.

def _char_width(ch):
    if unicodedata.combining(ch) or unicodedata.category(ch) in ('Mn', 'Me', 'Cf'):
        return 0
    return 2 if unicodedata.east_asian_width(ch) in ('W', 'F') else 1

def text_width(text):
    """Nombre de colonnes que le texte occupe à l'écran (len() pour de l'ASCII)."""
    return sum(_char_width(ch) for ch in text)

def cut_text(value, width):
    """safe_text(value) coupé à `width` colonnes. `value` est le texte BRUT : il est coupé caractère par caractère,
    chacun comptant pour la largeur de son safe_text, donc sans jamais couper un échappement (`\\x1b`, `\\u202e`…)
    et sans prendre pour un échappement un antislash ordinaire du serveur (`DOMAINE\\nicolas`)."""
    text = str(value)
    shown = safe_text(text)
    if text_width(shown) <= width:
        return shown
    out, used = [], 0
    for ch in text:
        piece = safe_text(ch)
        w = text_width(piece)
        if used + w > width:
            break
        out.append(piece)
        used += w
    return ''.join(out)

def pad_text(text, width, right=False):
    """Texte complété d'espaces jusqu'à `width` colonnes (à gauche si right)."""
    gap = ' ' * max(0, width - text_width(text))
    return gap + text if right else text + gap

def fit_text(value, width):
    """safe_text(value) coupé puis complété pour occuper exactement `width` colonnes (colonne de largeur fixe)."""
    return pad_text(cut_text(value, width), width)

def session_line(sess, username, ip, ip_width=15, apps=None, apps_incomplete=False):
    """Ligne d'une session. ip_width : largeur de la colonne IP (15 : une IPv6 y est tronquée ; revoke-ip
    l'élargit à la plus longue adresse affichée, car l'adresse est ce qui désigne les sessions visées).
    Les valeurs venues du serveur sont affichées sans caractère de contrôle (safe_text : un login avec `\\x1b`
    ou `\\n` ne fabrique ni fausse ligne ni séquence de terminal) ; colonnes de largeur fixe (fit_text).
    apps : texte de la colonne « applications » de `sessions --apps` (30 colonnes, avant l'uuid), None = pas de colonne ;
    apps_incomplete : la liste est incomplète, la marque ` !` est mise en fin de colonne et sa place est réservée (coupée, la colonne finit par `… !`)."""
    ua = sess.get('user_agent') or {}
    browser = newGet(ua, 'user_agent,family') or ''
    major = newGet(ua, 'user_agent,major')
    osname = newGet(ua, 'os,family') or ''
    uad = f"{browser}{' '+str(major) if major else ''}/{osname}" if browser or osname else ''
    geod = geo_text(sess.get('geo_ip'))
    cols = fit_text
    column = ''
    if apps is not None:
        mark = ' !' if apps_incomplete else ''
        shown = safe_text(apps) + mark
        if text_width(shown) > APP_COLUMN_WIDTH:   # coupure marquée : `Mail` coupé de `Mail*` ne doit pas passer pour une application liée
            shown = cut_text(apps, APP_COLUMN_WIDTH - 1 - len(mark)) + '…' + mark   # la marque `!` (liste incomplète) garde sa place
        column = f"{pad_text(shown, APP_COLUMN_WIDTH)} "
    return (f"{cols(username, 20)} {cols(ip, ip_width)} {cols(as_text(sess.get('last_used')) or '', 19)} → {cols(as_text(sess.get('expires')) or '', 19)}  "
            f"{cols(uad, 25)} {cols(geod, 20)} {column}({safe_text(sess.get('uuid',''))})")

def fetch_sessions(cfg, soft=False, username=None):
    """Toutes les sessions authentifiées (une par uuid), la plus récemment utilisée d'abord.
    soft : None si une page est illisible (HTTP ≠ 200, non JSON, forme inattendue) au lieu du code 5.
    username : filtre serveur `user__username` (égalité, sensible à la casse : passer le login RENDU PAR
    LE SERVEUR, jamais l'argument tapé) ; il ne fait que réduire la lecture. L'appelant choisit toujours
    les sessions par pk, sur ce qui est lu : un serveur qui ignorerait le filtre rend un résultat juste,
    seulement plus lent."""
    sessions = []
    spage = 1
    sparams = {'page_size': cfg.page_size} if cfg.page_size > 0 else {}
    if username is not None:
        sparams['user__username'] = username
    while spage:
        data = api_get(cfg, cfg.query_authsess, params={**sparams, 'page': spage}, soft=soft, step="lecture des sessions")
        if data is None:
            return None
        page = list_page(data)
        if page is None:
            if soft:
                return None
            print(f"Réponse inattendue (sessions, page {spage}) : {str(data)[:300]}", file=sys.stderr)
            sys.exit(5)
        sessions += page[0]
        spage = page[1]
    # une session créée ou supprimée pendant le parcours décale les pages : elle peut être lue deux
    # fois ; une seule occurrence par uuid (sans uuid : gardée telle quelle)
    seen, unique = set(), []
    for sess in sessions:
        sid = sess.get('uuid')
        if isinstance(sid, str):
            if sid in seen:
                continue
            seen.add(sid)
        unique.append(sess)
    sessions = unique
    sessions.sort(key=lambda x: x.get('last_used') or '', reverse=True)
    return sessions

def session_login(user):
    """Login d'un compte tel que le serveur l'a rendu (valeur du filtre `user__username` de fetch_sessions),
    ou None s'il est absent, illisible (compte `#pk` en 404, droits du jeton), vide ou à espaces en tête ou en fin :
    lecture complète alors. Le filtre `user__username` du serveur (django-filter, CharField) rogne la valeur
    reçue et ignore une valeur vide : un login `eve ` filtrerait `eve` (un autre compte, ou aucun), et non un
    sur-ensemble des sessions du compte."""
    username = user.get('username')
    if not isinstance(username, str) or not username or username != username.strip():
        return None
    return username

def hidden_users(cfg):
    """Utilisateurs masqués par la clé hideuser : partie avant `%` de chaque entrée, en minuscules."""
    return {h.split('%', 1)[0].strip() for h in cfg.hideuser}

def session_expired(sess, now):
    """Vrai si l'expiration de la session est lisible et passée (absente ou illisible : active).
    Même prédicat que active_sessions (décompte de disable-user)."""
    expires = parse_created(sess.get('expires'))
    return expires is not None and expires < now

def _latest(values):
    """Plus récent des horodatages lisibles (texte tel que le serveur le donne) ; '' si aucun."""
    best, best_text = None, ''
    for text in values:
        when = parse_created(text)
        if when is not None and (best is None or when > best):
            best, best_text = when, text
    return best_text

def session_groups(rows, by):
    """Regroupe des sessions (déjà filtrées, la plus récente d'abord : (sess, nom, ip)) par utilisateur
    (clé = pk de la session, sinon le nom) ou par IP (clé = forme canonique ip_key, affichage : forme du
    serveur de la session la plus récente). Chaque groupe : dict(label, count, last, expires, users, ips).
    Tri : dernière utilisation la plus récente d'abord (illisible en dernier), à égalité l'ordre de lecture."""
    groups = {}
    for sess, username, ip in rows:
        key = ('pk', str(sess.get('user'))) if by == 'user' else ip_key(ip)
        g = groups.setdefault(key, {'label': username if by == 'user' else ip, 'count': 0, 'used': [], 'exp': [],
                                    'users': {}, 'ips': set()})
        g['count'] += 1
        g['used'].append(sess.get('last_used'))
        g['exp'].append(sess.get('expires'))
        g['users'].setdefault(str(sess.get('user')), username)
        g['ips'].add(ip_key(ip))
    out = []
    for g in groups.values():
        out.append({'label': g['label'], 'count': g['count'], 'last': _latest(g['used']), 'expires': _latest(g['exp']),
                    'users': list(g['users'].values()), 'ips': len(g['ips'])})
    out.sort(key=lambda g: parse_created(g['last']) or datetime.min.replace(tzinfo=timezone.utc), reverse=True)
    return out

def _fmt_when(text):
    return (as_text(text) or '')[:19]

def print_session_groups(groups, by):
    """Tableau aligné : une ligne par groupe (en-tête, puis colonnes de largeur dynamique, rien de tronqué)."""
    if by == 'user':
        head = ('UTILISATEUR', 'SESSIONS', 'IP', 'DERNIÈRE UTILISATION', 'EXPIRATION LA PLUS LOINTAINE')
        rows = [(g['label'], str(g['count']), str(g['ips']), _fmt_when(g['last']), _fmt_when(g['expires'])) for g in groups]
    else:
        head = ('IP', 'SESSIONS', 'DERNIÈRE UTILISATION', 'EXPIRATION LA PLUS LOINTAINE', 'UTILISATEURS')
        rows = []
        for g in groups:
            n = len(g['users'])
            who = f"{n} : {', '.join(g['users'])}" if n <= 3 else f"{n} utilisateurs"
            rows.append((g['label'], str(g['count']), _fmt_when(g['last']), _fmt_when(g['expires']), who))
    print_table(head, rows, numeric={1} if by == 'ip' else {1, 2})   # colonnes de nombres : alignées à droite

def list_sessions(cfg, flt, limit, full=False, hide=False, expired=False, group=None, apps=False):
    """Sessions authentifiées, la plus récemment utilisée d'abord (filtres flt, limite 0 = aucune ;
    hide : masque les utilisateurs de la clé hideuser, partie avant `%`, sans casse).
    Seules les sessions actives (non expirées) sont listées, sauf expired. group 'user' ou 'ip' :
    une ligne par groupe (limite = nombre de groupes), sans le JSON complet. apps : ajoute la colonne
    « applications » (voir SessionApps) ; les sessions retenues sont alors lues d'abord, puis affichées.
    Rend le nombre de sessions dont les applications sont illisibles (0 sans apps).
    Aucun filtre envoyé au serveur : user__username y est sensible à la casse et
    last_ip est un texte exact en 2024.2 ; les sessions sont peu nombreuses."""
    sessions = fetch_sessions(cfg)
    shown = 0
    hidden = hidden_users(cfg) if hide else ()
    now = datetime.now(timezone.utc)
    rows = []
    retained = [s for s in sessions if expired or not session_expired(s, now)]
    # noms lus d'avance, en lot (prefetch_users) : tous d'un coup ; avec une limite (sans regroupement),
    # par tranches de max(limite, 8) utilisateurs, pour ne pas lire tout l'annuaire quand les
    # premières lignes suffisent
    ahead = max(limit, 8) if limit and not group else None
    covered = 0
    for pos, sess in enumerate(retained):
        if pos >= covered:
            covered = prefetch_session_users(cfg, retained, pos, ahead)
        username, email, ip = session_names(cfg, sess)
        if username.lower() in hidden:
            continue
        if flt.usernames and not username.lower() in flt.usernames:
            continue
        if flt.nousernames and username.lower() in flt.nousernames:
            continue
        if flt.emails and not email in flt.emails:
            continue
        if flt.noemails and email in flt.noemails:
            continue
        if flt.ips and not ip_key(ip) in flt.ips:
            continue
        if flt.noips and ip_key(ip) in flt.noips:
            continue
        if group:
            rows.append((sess, username, ip))
            continue
        if limit and shown >= limit:
            break
        if apps:
            rows.append((sess, username, ip))   # les applications se lisent avant l'affichage, en lot
            shown += 1
            continue
        print(session_line(sess, username, ip))
        if full:
            print(json.dumps(sess, indent=2))
        shown += 1
    if group:
        groups = session_groups(rows, group)
        print_session_groups(groups[:limit] if limit else groups, group)
    return print_session_apps(cfg, sessions, rows, full) if apps else 0

# 🔎 Détail d'une session

def human_duration(seconds):
    """Durée lisible d'un nombre de secondes ≥ 0 : `45 s`, `12 min`, `3 h 05 min`, `2 j 4 h`."""
    s = int(seconds)
    if s < 60:
        return f"{s} s"
    if s < 3600:
        return f"{s // 60} min"
    if s < 86400:
        return f"{s // 3600} h {s % 3600 // 60:02d} min"
    return f"{s // 86400} j {s % 86400 // 3600} h"

def _dict(value):
    return value if isinstance(value, dict) else {}

def _words(*parts):
    """Parties non vides (converties en texte) jointes par une espace ; '' si aucune."""
    return ' '.join(str(p) for p in parts if p not in (None, ''))

def _dotted(*parts):
    """Numéro de version `a.b.c` : parties non vides (converties en texte) jointes par un point."""
    return '.'.join(str(p) for p in parts if p not in (None, ''))

def session_details(sess, info, now):
    """Lignes (clé, valeur) du détail d'une session, dans un ordre et avec des clés constantes ; une
    valeur absente (null, champ manquant, forme inattendue) est `-`. info : dict de l'utilisateur
    (user_info), {} s'il est illisible. Champs que le serveur renvoie en plus : non affichés (voir -f)."""
    def val(text):
        text = as_text(text)
        return text if text not in (None, '') else '-'
    pk = sess.get('user')
    unreadable = not info
    ua, geo, asn = _dict(sess.get('user_agent')), _dict(sess.get('geo_ip')), _dict(sess.get('asn'))
    brw, osd, dev = _dict(ua.get('user_agent')), _dict(ua.get('os')), _dict(ua.get('device'))
    username = as_text(info.get('username')) or (f'#{pk}' if pk is not None else 'None')
    if unreadable:
        username += '  (compte introuvable ou illisible)'
    active = info.get('is_active')
    lat, lon = geo.get('lat'), geo.get('long')
    coords = f"{lat}, {lon}" if lat is not None and lon is not None else ''
    device = _words(dev.get('family'), f"({_words(dev.get('brand'), dev.get('model'))})" if dev.get('brand') or dev.get('model') else '')
    raw_ua = as_text(ua.get('string')) or as_text(sess.get('last_user_agent'))
    used_text, exp_text = as_text(sess.get('last_used')), as_text(sess.get('expires'))
    used, exp = parse_created(used_text), parse_created(exp_text)
    used_line = used_text or ''
    if used is not None and used <= now:
        used_line += f"  (il y a {human_duration((now - used).total_seconds())})"
    exp_line = exp_text or ''
    if exp is not None:
        exp_line += f"  (reste {human_duration((exp - now).total_seconds())})" if exp >= now \
            else f"  (expirée depuis {human_duration((now - exp).total_seconds())})"
    current = sess.get('current')
    return [
        ('uuid', val(sess.get('uuid'))),
        ('courante', 'oui' if current is True else 'non' if current is False else '-'),
        ('utilisateur', username),
        ('nom', val(info.get('name'))),
        ('email', val(info.get('email'))),
        ('pk', val(pk)),
        ('compte', 'actif' if active is True else 'inactif' if active is False else '-'),
        ('IP', val(sess.get('last_ip'))),
        ('ASN', val(asn.get('asn'))),
        ('organisation', val(asn.get('as_org'))),
        ('réseau', val(asn.get('network'))),
        ('localisation', val(geo_text(geo))),
        ('continent', val(geo.get('continent'))),
        ('coordonnées', val(coords)),
        ('navigateur', val(_words(brw.get('family'), _dotted(brw.get('major'), brw.get('minor'), brw.get('patch'))))),
        ('système', val(_words(osd.get('family'), _dotted(osd.get('major'), osd.get('minor'), osd.get('patch'))))),
        ('appareil', val(device)),
        ('user-agent', val(raw_ua)),
        ('dernière utilisation', val(used_line)),
        ('expiration', val(exp_line)),
        ('état', 'expirée' if session_expired(sess, now) else 'active'),
    ]

def show_sessions(cfg, sids, full=False):
    """Détail de chaque session d'uuid donné (lecture seule : GET de la session, puis de son
    utilisateur, mis en cache). Une section `clé : valeur` par session, séparées par une ligne vide ;
    full : le JSON complet de la session suit sa section. Session introuvable (404), illisible
    (HTTP ≠ 200, non JSON, pas un objet) : message sur stderr, les suivantes sont traitées.
    La section « applications » (SessionApps : liées par used_by, probables par les événements) est lue
    avant l'écriture de la section ; illisible (en tout ou en partie) : note, section montrée, avertissement
    sur stderr, la session compte comme un échec (code 1). Le JSON de full porte alors les clés
    `applications` et `applications_notes`.
    Rend le nombre de sessions non affichées ou à applications illisibles. hideuser n'est pas appliqué (cible explicite)."""
    failed = 0
    shown = 0
    apper = SessionApps(cfg)   # providers, applications et sessions : lus une fois pour la commande
    for sid in dict.fromkeys(sids):
        r = api_request(cfg, 'GET', f"{cfg.query_authsess}{sid}/", step="lecture de la session")
        if r.status_code == 404:
            print(f"session {sid} introuvable (expirée ou révoquée)", file=sys.stderr)
            # un jeton non superutilisateur ne voit que ses propres sessions : l'« introuvable » peut en venir
            warn_not_superuser(cfg, consequence="Authentik peut ne renvoyer que ses propres sessions ; une session d'un autre compte peut être « introuvable »", distinct=True)
            failed += 1
            continue
        try:
            sess = r.json() if r.status_code == 200 else None
        except ValueError:
            sess = None
        if not isinstance(sess, dict):
            print(f"session {sid} : lecture impossible : HTTP {r.status_code} {r.reason} : {r.text[:300]}", file=sys.stderr)
            failed += 1
            continue
        pk = sess.get('user')
        # le pk va dans le chemin de la requête : entier ou chiffres seulement (sinon compte illisible, affiché #pk)
        readable = (isinstance(pk, int) and not isinstance(pk, bool)) or (isinstance(pk, str) and re.fullmatch(r'[0-9]+', pk))
        info = user_info(cfg, pk) if readable else {}
        warn_not_superuser(cfg, consequence="Authentik peut ne renvoyer que ses propres sessions ; les applications liées (used_by) peuvent être tronquées sans avertissement", distinct=True,
                           unknown="les applications liées (used_by) peuvent être tronquées sans avertissement")
        res = apper.resolve([sess], [as_text(info.get('username'))])[0]
        if res['unreadable']:
            failed += 1
            print(f"Avertissement : applications de la session {sid} incomplètes : {safe_text('; '.join(res['unreadable']))}", file=sys.stderr)
        if shown:
            print()
        for key, value in session_details(sess, info, datetime.now(timezone.utc)):
            print(f"{key:20} : {safe_text(value)}")
        for line in application_lines(res, f"{'applications':20} : ", '  '):
            print(line)
        if full:
            print(json.dumps(with_applications(sess, res), indent=2))
        shown += 1
    return failed

# 🧩 Applications d'une session (authentik-ctl 1.8.0)
#
# Une session Authentik est une session SSO : un seul navigateur ouvre plusieurs applications avec elle, et la
# session ne porte aucun champ « application » (ni dans son serializer, ni dans ses filtres). Deux sources, dont
# aucune n'est une garantie complète :
#  - LIÉES (lien exact, tant qu'il existe) : `core/authenticated_sessions/<uuid>/used_by/` liste les objets qui
#    pointent vers la session : jetons OAuth2/OIDC (accès, rafraîchissement, code d'autorisation, appareil),
#    sessions SAML, jetons RAC. L'entrée ne porte que le TEXTE `str(objet)` (« Access Token for 5 for user 3 ») : le
#    pk du provider en est extrait (format non contractuel, vérifié par une expression stricte ; sinon l'entrée
#    est montrée brute), puis le provider donne son application par `providers/all/` (lu une fois). Un jeton RAC
#    n'a pas de provider dans son texte : un GET `rac/connection_tokens/<uuid>/` (contractuel) le donne.
#    Limites : les jetons OAuth2 d'accès sont purgés environ 1 h après leur émission (une application OIDC sans
#    `offline_access` disparaît alors que la session vit) ; proxy (outpost), LDAP, RADIUS et SCIM ne sont jamais
#    reliés ; `used_by` est tronqué sans avertissement si le jeton n'a pas les droits `view_*` de ces modèles.
#  - PROBABLES (corrélation, jamais un lien) : événements `authorize_application` du même compte, de la même IP
#    que la dernière IP de la session (last_ip, valeur COURANTE), dans une fenêtre qui commence au dernier
#    événement `login` du compte depuis cette IP (au plus APP_WINDOW_MAX avant la dernière utilisation), à défaut
#    APP_WINDOW_FALLBACK avant la dernière utilisation, et finit à la dernière utilisation (+ APP_AUTHORIZE_MARGIN).
#    Le login est cherché page après page jusqu'à le trouver, jusqu'à APP_WINDOW_MAX avant la dernière utilisation
#    ou jusqu'à APP_EVENTS_MAX_PAGES pages : une borne atteinte sans login est dite dans une note (fenêtre réelle), de même
#    qu'un login trouvé plus de APP_WINDOW_MAX avant la dernière utilisation (fenêtre rognée à APP_WINDOW_MAX).
#    La session n'a pas de date de création. Plusieurs sessions du même compte depuis la même IP : l'attribution
#    est ambiguë (signalé, mais seules les sessions non expirées encore présentes comptent ; un login d'une autre
#    session déjà fermée, ou une impersonation, peut déplacer la fenêtre). Un événement n'est pas rattaché à une
#    session : l'IP et la fenêtre sont tout ce qu'on a.
# Lecture seule (que des GET). Coût : une lecture `used_by` par session (8 à la fois), une lecture des providers,
# un flux d'événements par COMPTE et par appel de resolve (`sessions --apps`, `user` : un seul appel, un flux par compte ;
# `session A B` : un appel par session, donc un flux par session demandée), au plus APP_EVENTS_MAX_PAGES pages chacun,
# les applications une fois si un probable existe.

APP_COLUMN_WIDTH = 30                           # colonne « applications » de `sessions --apps`
APP_EVENTS_MAX_PAGES = 10                       # pages d'événements lues au plus par compte
APP_AUTHORIZE_MARGIN = timedelta(seconds=60)    # un événement peut précéder de peu la mise à jour de last_used
APP_WINDOW_FALLBACK = timedelta(hours=24)       # fenêtre sans événement login retrouvé : avant la dernière utilisation
APP_WINDOW_MAX = timedelta(days=30)             # le début de fenêtre (dernier login depuis la même IP) n'est jamais plus ancien
APP_LOOKUPS_MAX = 20                            # lectures de jetons RAC (GET par jeton) au plus par commande
APP_MODELS = {   # model_name de used_by : (famille, texte `str(objet)` du modèle d'Authentik 2026.8, pk du provider en groupe 1, champ `app` attendu)
    'accesstoken':       ('oauth2', re.compile(r'Access Token for ([0-9]+) for user [0-9]+', re.ASCII), 'authentik_providers_oauth2'),
    'refreshtoken':      ('oauth2', re.compile(r'Refresh Token for ([0-9]+) for user [0-9]+', re.ASCII), 'authentik_providers_oauth2'),
    'authorizationcode': ('oauth2', re.compile(r'Authorization code for ([0-9]+) for user [0-9]+', re.ASCII), 'authentik_providers_oauth2'),
    'devicetoken':       ('oauth2', re.compile(r'Device Token for ([0-9]+)', re.ASCII), 'authentik_providers_oauth2'),
    'samlsession':       ('saml',   re.compile(r'SAML Session for provider ([0-9]+) and user [0-9]+', re.ASCII), 'authentik_providers_saml'),
    'connectiontoken':   ('rac',    None, 'authentik_providers_rac'),
}
_UUID_RE = re.compile(r'[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}', re.IGNORECASE)

def _pk_text(pk):
    """pk d'utilisateur utilisable dans une requête (entier ou chiffres), en texte ; None sinon."""
    if isinstance(pk, int) and not isinstance(pk, bool):
        return str(pk)
    return pk if isinstance(pk, str) and re.fullmatch(r'[0-9]+', pk) else None

def _fetch_json(cfg, path, params=None):
    """GET d'un fil de travail : (statut, JSON ou None, « HTTP <statut> <raison> »). Erreur réseau : l'exception
    de requests est LEVÉE (rien ne s'arrête dans un fil : l'appelant, dans le fil principal, décide)."""
    r = _http(cfg, 'GET', f"{cfg.url}{path}", params=params, headers=cfg.headers, timeout=cfg.timeout)
    data = None
    if r.status_code == 200:
        try:
            data = r.json()
        except ValueError:
            pass
    return r.status_code, data, f"HTTP {r.status_code} {r.reason}"

def _why_hint(why):
    return f"{why} (droits du jeton ?)" if re.match(r'HTTP 40[13] ', why) else why

def _read_used_by(cfg, sid):
    """(entrées de used_by, None) ou (None, motif). Appelée depuis un fil (voir _fetch_json)."""
    status, data, why = _fetch_json(cfg, f"{cfg.query_authsess}{sid}/used_by/")
    if status == 200 and data is None:
        return None, "réponse non JSON"
    if data is None:
        if status == 404:
            why += " (session disparue, ou Authentik antérieur à 2025.4 sans used_by)"
        return None, _why_hint(why)
    entries = data.get('results') if isinstance(data, dict) else data
    if not isinstance(entries, list) or not all(isinstance(x, dict) for x in entries):
        return None, "réponse de forme inattendue"
    return entries, None

def _event_ip_key(event):
    ip = as_text(event.get('client_ip'))
    return ip_key(ip) if ip else None

def _login_start(events, pk, username, ipk, end):
    """Date du dernier événement `login` du compte depuis l'IP `ipk` au plus tard à `end` ; None si aucun."""
    best = None
    for e in events:
        if (as_text(e.get('action')) or '').lower() != 'login' or not _event_user_matches(e, pk, username) or _event_ip_key(e) != ipk:
            continue
        when = parse_created(e.get('created'))
        if when is not None and when <= end and (best is None or when > best):
            best = when
    return best

def _read_app_events(cfg, pk, username, windows):
    """Événements `login` et `authorize_application` du compte (filtre serveur `username`, ordre -created),
    pages lues jusqu'à ce que chaque fenêtre (dernière utilisation, IP) soit couverte : son événement login
    trouvé, ou le plus ancien événement lu antérieur à APP_WINDOW_MAX avant sa dernière utilisation (au-delà, le
    début de fenêtre n'irait pas) ; au plus APP_EVENTS_MAX_PAGES pages (le login d'une session vieille de plus de
    24 h n'est trouvé que si la lecture va jusque-là : coût assumé).
    Rend (événements, couvert depuis, motif) : « couvert depuis » = date du plus ancien événement lu quand la
    lecture s'est arrêtée avant la fin du flux (None : flux lu en entier) ; motif = texte de l'échec d'une page
    (ce qui précède est gardé). Appelée depuis un fil (voir _fetch_json)."""
    events, seen, page, tried, oldest = [], set(), 1, set(), None
    sparams = {'page_size': cfg.page_size} if cfg.page_size > 0 else {}
    while page and page not in tried:
        if len(tried) >= APP_EVENTS_MAX_PAGES:
            return events, oldest, None
        tried.add(page)
        status, data, why = _fetch_json(cfg, cfg.query_event, params={'ordering': '-created', 'actions': ['login', 'authorize_application'],
                                                                      'username': username, **sparams, 'page': page})
        lp = list_page(data) if data is not None else None
        if lp is None:
            return events, oldest, why if status != 200 else "réponse illisible (non JSON ou de forme inattendue)"
        for e in lp[0]:
            if already_seen(seen, e):
                continue
            events.append(e)
            when = parse_created(e.get('created'))
            if when is not None and (oldest is None or when < oldest):
                oldest = when
        page = lp[1]
        if page and oldest is not None and all(
                _login_start(events, pk, username, ipk, used + APP_AUTHORIZE_MARGIN) is not None or oldest <= used - APP_WINDOW_MAX
                for used, ipk in windows):
            return events, oldest, None
    return events, None, None

def _app(name=None, slug=None, link='linked', via=(), **extra):
    """Application d'une session (dict, tel que `-f` le montre) : name, slug (None si inconnus), link
    `linked` ou `probable`, via (familles : oauth2, saml, rac ; `authorize_application` pour un probable),
    models (modèles de used_by), provider (pk), provider_name, resolution (`application`, `no_application` :
    provider sans application, `unknown_provider`, `providers_unreadable`, `raw` : entrée de used_by non
    reconnue), raw (modèle et texte de l'entrée non reconnue), last_authorized / client_ip / authorizations /
    ambiguous (probable : dernière autorisation, IP, nombre d'autorisations dans la fenêtre, plusieurs sessions
    du compte depuis cette IP ; None = non vérifiable)."""
    app = {'name': name, 'slug': slug, 'link': link, 'via': list(via), 'models': [], 'provider': None, 'provider_name': None,
           'resolution': None, 'raw': None, 'last_authorized': None, 'client_ip': None, 'authorizations': None, 'ambiguous': None}
    app.update(extra)
    return app

class SessionApps:
    """Applications des sessions d'une commande (voir le bloc de commentaires plus haut). Les providers, les
    applications, les jetons RAC et les sessions du serveur (ambiguïté) sont lus au plus une fois par
    commande. resolve rend, par session, {'applications': [dict _app], 'unreadable': [motifs : lecture
    refusée ou illisible, ce qui rend le résultat incomplet = échec, code 1], 'limits': [notes : borne de
    lecture, sans échec]}. À appeler dans le fil principal."""
    def __init__(self, cfg, sessions=None):
        self.cfg = cfg
        self.sessions = sessions        # toutes les sessions du serveur (ambiguïté) ; None : lues à la demande
        self._sessions_tried = sessions is not None
        self._providers = None          # (table pk → dict, None) ou (None, motif)
        self._applications = None       # idem, pk d'application (hexadécimal sans tirets, minuscules) → dict
        self._rac = {}                  # pk du jeton RAC → (pk du provider, info, motif)
        self._lookups = 0
        self._warned = set()

    # lectures partagées
    def providers(self):
        if self._providers is None:
            rows, bad = _read_pages(self.cfg, self.cfg.query_providers, {}, "lecture des providers")
            if rows is None:
                self._providers = (None, _why_hint(bad[1].split(' : ', 1)[0]))
            else:
                table = {}
                for p in rows:
                    if p.get('pk') is not None:
                        table[str(p['pk'])] = {'name': as_text(p.get('name')) or None, 'app_name': as_text(p.get('assigned_application_name')) or None,
                                               'slug': as_text(p.get('assigned_application_slug')) or None}
                self._providers = (table, None)
        return self._providers

    def applications(self):
        if self._applications is None:
            rows, bad = _read_pages(self.cfg, self.cfg.query_applications, {'superuser_full_list': 'true'}, "lecture des applications")
            if rows is None:
                self._applications = (None, _why_hint(bad[1].split(' : ', 1)[0]))
            else:
                self._applications = ({re.sub(r'[^0-9a-f]', '', str(a.get('pk')).lower()): {'name': as_text(a.get('name')) or None, 'slug': as_text(a.get('slug')) or None}
                                       for a in rows if a.get('pk') is not None}, None)
        return self._applications

    def _rac_provider(self, token):
        """(pk du provider, infos de son application ou None, motif) d'un jeton RAC (GET du jeton, au plus APP_LOOKUPS_MAX par commande)."""
        if token in self._rac:
            return self._rac[token]
        if token is None or not _UUID_RE.fullmatch(token):
            return None, None, "jeton RAC sans uuid lisible"
        if self._lookups >= APP_LOOKUPS_MAX:
            return None, None, f"jeton RAC non lu (plus de {APP_LOOKUPS_MAX} lectures de jetons RAC dans cette commande)"
        self._lookups += 1
        r = api_request(self.cfg, 'GET', f"{self.cfg.query_rac_tokens}{token}/", step="lecture d'un jeton RAC")
        data = None
        if r.status_code == 200:
            try:
                data = r.json()
            except ValueError:
                pass
        out = (None, None, f"jeton RAC illisible : {_why_hint(f'HTTP {r.status_code} {r.reason}')}")
        if isinstance(data, dict):
            obj = data.get('provider_obj') if isinstance(data.get('provider_obj'), dict) else {}
            ppk = _pk_text(data.get('provider') if data.get('provider') is not None else obj.get('pk'))
            if ppk is not None:
                info = ({'name': as_text(obj.get('name')) or None, 'app_name': as_text(obj.get('assigned_application_name')) or None,
                         'slug': as_text(obj.get('assigned_application_slug')) or None} if 'assigned_application_slug' in obj else None)
                out = (ppk, info, None)
            else:
                out = (None, None, "jeton RAC illisible : provider absent de la réponse")
        self._rac[token] = out
        return out

    def _ambiguous(self, sess, ipk):
        """Vrai si une autre session non expirée du même compte a la même dernière IP ; None si les sessions ne sont pas lisibles."""
        if self.sessions is None and not self._sessions_tried:
            self._sessions_tried = True
            self.sessions = fetch_sessions(self.cfg, soft=True)
        if self.sessions is None:
            return None
        now = datetime.now(timezone.utc)
        return sum(1 for o in self.sessions if str(o.get('user')) == str(sess.get('user')) and ip_key(as_text(o.get('last_ip')) or '') == ipk
                   and (o.get('uuid') == sess.get('uuid') or not session_expired(o, now))) > 1

    # applications liées
    def _linked(self, entries, res):
        found = {}
        for e in entries:
            model = (as_text(e.get('model_name')) or '').lower()
            text = as_text(e.get('name'))
            family, rx, expected_app = APP_MODELS.get(model, (None, None, None))
            ppk, info, rac_why, wrong_app = None, None, None, None
            if family is not None and as_text(e.get('app')) != expected_app:
                wrong_app = as_text(e.get('app')) or '?'   # même model_name dans une autre application : le texte n'a pas ce sens
            elif rx is not None and text is not None:
                m = rx.fullmatch(text)
                ppk = m.group(1) if m else None
            elif family == 'rac':
                ppk, info, rac_why = self._rac_provider(as_text(e.get('pk')))
                if rac_why is not None and rac_why not in res['unreadable']:   # le même motif pour plusieurs jetons n'est dit qu'une fois (les compteurs comptent des sessions)
                    res['unreadable'].append(rac_why)
            if ppk is None:
                raw = _app(link='linked', via=[family or model or '?'], resolution='raw', raw={'model_name': model, 'name': text})
                if wrong_app is not None:
                    raw['raw']['app'] = wrong_app
                found.setdefault(('raw', model, text, wrong_app), raw)['models'].append(model)
                continue
            resolution = 'application'
            if info is None:
                table, why = self.providers()
                if table is None:
                    resolution = 'providers_unreadable'
                    msg = f"providers illisibles via {self.cfg.query_providers} : {why} ; applications liées non résolues"
                    if msg not in res['unreadable']:
                        res['unreadable'].append(msg)
                else:
                    info = table.get(ppk)
                    if info is None:   # un jeton ne survit pas à son provider : c'est un provider que ce jeton ne voit pas (view_provider)
                        resolution = 'unknown_provider'
                        msg = f"provider #{ppk} illisible par ce jeton (absent de {self.cfg.query_providers}, droits du jeton ?) : application liée non résolue"
                        if msg not in res['unreadable']:
                            res['unreadable'].append(msg)
            if info is not None and not info['slug']:
                resolution = 'no_application'
            key = ('app', info['slug']) if info is not None and info['slug'] else ('provider', ppk)
            if key not in found:
                found[key] = _app(info['app_name'] or info['slug'] if resolution == 'application' else None, info['slug'] if resolution == 'application' else None,
                                  'linked', (), provider=int(ppk), provider_name=info['name'] if info is not None else None, resolution=resolution)
            app = found[key]
            if family not in app['via']:
                app['via'].append(family)
            if model not in app['models']:
                app['models'].append(model)
        apps = list(found.values())
        for a in apps:
            a['models'] = list(dict.fromkeys(a['models']))
        apps.sort(key=lambda a: (a['resolution'] != 'application', (a['name'] or '').casefold(), a['provider'] or 0, str(a['raw'])))
        return apps

    # applications probables
    def _probables(self, sess, pk, username, ipk, used, info, linked, res):
        events, covered, why = info
        if why is not None:
            res['unreadable'].append(f"événements illisibles via {self.cfg.query_event} : {_why_hint(why)}")
        end = used + APP_AUTHORIZE_MARGIN
        login = _login_start(events, pk, username, ipk, end)
        start = max(login, used - APP_WINDOW_MAX) if login is not None else used - APP_WINDOW_FALLBACK
        if login is not None and login < used - APP_WINDOW_MAX:   # login trouvé au-delà de la borne : fenêtre rognée, sans que rien ne manque en silence
            res['limits'].append(f"login du compte depuis cette IP trouvé le {login.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%S')} (UTC), "
                                 f"plus de {APP_WINDOW_MAX.days} jours avant la dernière utilisation : fenêtre rognée à {APP_WINDOW_MAX.days} jours ; "
                                 "des applications probables plus anciennes peuvent manquer")
        if login is None and covered is not None and why is None:   # lecture arrêtée par une borne (pages ou 30 jours) sans trouver le début de la session
            since = covered.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%S')
            bound = f"{APP_WINDOW_MAX.days} jours" if covered <= used - APP_WINDOW_MAX else f"borne de {APP_EVENTS_MAX_PAGES} pages"
            res['limits'].append(f"login du compte depuis cette IP non trouvé dans les événements lus depuis le {since} (UTC) ({bound}) : fenêtre de repli, "
                                 f"{int(APP_WINDOW_FALLBACK.total_seconds() // 3600)} h avant la dernière utilisation"
                                 + (" ; événements lus seulement depuis cette date : des applications probables plus anciennes peuvent manquer" if start < covered else ""))
        groups = {}
        for e in events:
            if (as_text(e.get('action')) or '').lower() != 'authorize_application' or not _event_user_matches(e, pk, username) or _event_ip_key(e) != ipk:
                continue
            when = parse_created(e.get('created'))
            app = newGet(e, 'context,authorized_application')
            if when is None or not (start <= when <= end) or not isinstance(app, dict):
                continue
            apk = re.sub(r'[^0-9a-f]', '', str(app.get('pk') or '').lower()) or None
            name = as_text(app.get('name'))
            if apk is None and name is None:
                continue
            g = groups.setdefault(apk or ('name', name), {'name': name, 'apk': apk, 'last': when, 'text': as_text(e.get('created')), 'ip': as_text(e.get('client_ip')), 'n': 0})
            g['n'] += 1
            if when > g['last']:
                g['last'], g['text'] = when, as_text(e.get('created'))
        if not groups:
            return []
        table, why_apps = self.applications()
        if table is None and 'applications' not in self._warned:
            self._warned.add('applications')
            print(f"Avertissement : applications illisibles via {self.cfg.query_applications} ({why_apps}) : slug des applications probables non affiché", file=sys.stderr)
        linked_slugs = {a['slug'] for a in linked if a['slug']}
        linked_names = {a['name'] for a in linked if a['name']}
        ambiguous = self._ambiguous(sess, ipk)
        out = []
        for g in sorted(groups.values(), key=lambda g: g['last'], reverse=True):
            slug = (table or {}).get(g['apk'], {}).get('slug') if g['apk'] else None
            name = g['name'] or (table or {}).get(g['apk'], {}).get('name')
            if (slug is not None and slug in linked_slugs) or (slug is None and name in linked_names):
                continue
            out.append(_app(name, slug, 'probable', ['authorize_application'], last_authorized=g['text'], client_ip=g['ip'], authorizations=g['n'], ambiguous=ambiguous))
        return out

    def resolve(self, sessions, usernames=None, probables=True, why_no_probables="-n 0"):
        """Applications de chaque session (voir la classe). usernames : logins (texte brut) des utilisateurs des
        sessions, dans le même ordre ; None = lus avec user_info. probables=False : aucun événement ni liste de
        sessions n'est lu, seules les applications liées sont cherchées (note « probables non cherchées (…) » avec
        why_no_probables). Erreur réseau : code 3. `no_probables` de chaque résultat : probables non cherchées."""
        cfg = self.cfg
        res = [{'applications': [], 'unreadable': [], 'limits': [], 'no_probables': False} for _ in sessions]
        pks = [_pk_text(s.get('user')) for s in sessions]
        if usernames is None and probables:
            usernames = [as_text(user_info(cfg, pk).get('username')) if pk is not None else None for pk in pks]
        with _sigpipe_ignored():   # processus entier : les fils n'y touchent pas (voir _http)
            sids = [as_text(s.get('uuid')) for s in sessions]
            todo = [i for i, sid in enumerate(sids) if sid is not None and _UUID_RE.fullmatch(sid)]
            for i in range(len(sessions)):
                if sids[i] is None or not _UUID_RE.fullmatch(sids[i]):
                    res[i]['unreadable'].append("applications liées illisibles : uuid de session absent ou illisible")
            used_by = {}
            for i, (value, err) in zip(todo, _parallel_results(lambda i: _read_used_by(cfg, sids[i]), todo, PREFETCH_WORKERS)):
                if isinstance(err, requests.RequestException):
                    _network_error(cfg, err, "lecture des applications d'une session")
                if err is not None:
                    raise err
                used_by[i] = value
            # un flux d'événements par compte
            wanted = {}   # pk → (login, [(dernière utilisation, ip)])
            for i, s in enumerate(sessions):
                used, ip = parse_created(s.get('last_used')), as_text(s.get('last_ip'))
                if not probables:
                    res[i]['no_probables'] = True
                    res[i]['limits'].append(f"applications probables non cherchées ({why_no_probables})")
                elif pks[i] is None or not usernames[i] or not utf8_encodable(usernames[i]):
                    res[i]['unreadable'].append("applications probables non recherchées : compte de la session illisible")
                elif used is None:
                    res[i]['unreadable'].append("applications probables non recherchées : dernière utilisation de la session illisible")
                elif ip:
                    wanted.setdefault(pks[i], (usernames[i], []))[1].append((used, ip_key(ip)))
                else:
                    res[i]['no_probables'] = True
                    res[i]['limits'].append("applications probables non cherchées (IP inconnue)")
            order = list(wanted)
            events = {}
            for pk, (value, err) in zip(order, _parallel_results(lambda pk: _read_app_events(cfg, pk, wanted[pk][0], wanted[pk][1]), order, PREFETCH_WORKERS)):
                if isinstance(err, requests.RequestException):
                    _network_error(cfg, err, "lecture des événements")
                if err is not None:
                    raise err
                events[pk] = value
            for i, s in enumerate(sessions):
                if i in used_by:
                    entries, why = used_by[i]
                    if why is not None:
                        res[i]['unreadable'].append(f"applications liées illisibles via {cfg.query_authsess}<uuid>/used_by/ : {why}")
                    else:
                        res[i]['applications'] = self._linked(entries, res[i])
                used, ip = parse_created(s.get('last_used')), as_text(s.get('last_ip'))
                if pks[i] in events and used is not None and ip:
                    linked = res[i]['applications']
                    res[i]['applications'] = linked + self._probables(s, pks[i], usernames[i], ip_key(ip), used, events[pks[i]], linked, res[i])
                    unresolved = [a for a in linked if a['resolution'] in ('unknown_provider', 'providers_unreadable')]
                    if unresolved and len(res[i]['applications']) > len(linked):   # pas de dédoublonnage possible : le dire
                        res[i]['limits'].append("application liée non résolue (" + ', '.join(f"provider #{a['provider']}" for a in unresolved)
                                                + ") : elle peut être l'une des applications probables (comptée deux fois)")
        return res

_RESOLUTION_TEXT = {'no_application': 'sans application', 'unknown_provider': 'non résolu',
                    'providers_unreadable': 'application non résolue : providers illisibles'}

def app_label(app):
    """Application en texte : `nom (slug)`, ou ce qu'on sait d'une entrée non résolue."""
    raw = app['raw']
    if raw is not None:
        return f"{_raw_model(raw)} « {raw['name']} » (provider non identifié)"
    if app['resolution'] in (None, 'application'):
        name, slug = app['name'], app['slug']
        return f"{name} ({slug})" if name and slug else name or slug or '?'
    who = f"provider #{app['provider']}" + (f" « {app['provider_name']} »" if app['provider_name'] else '')
    return f"{who} ({_RESOLUTION_TEXT[app['resolution']]})"

def _raw_model(raw):
    """Modèle d'une entrée de used_by non reconnue : `modèle`, ou `application.modèle` si le champ `app` n'est pas celui attendu."""
    return (f"{raw['app']}." if raw.get('app') else '') + (raw['model_name'] or '?')

def _short_name(text):
    """Nom d'application de la colonne `--apps` : entre guillemets (`"` et `\\` échappés) s'il pourrait se lire comme une
    marque ou un séparateur (finit par `*`, `?` ou `!`, contient une virgule, est `-`, commence par `"`, `[` ou `provider#`)."""
    if re.search(r'[*?!]\s*$|,|^-$|^["\[]|^provider#', text):
        return '"' + text.replace('\\', '\\\\').replace('"', '\\"') + '"'
    return text

def app_link(app):
    """Nature du lien en texte : `lié : oauth2, saml` ou `probable : autorisée le … depuis <IP>`."""
    if app['link'] == 'linked':
        return f"lié : {', '.join(app['via'])}"
    text = f"probable : autorisée le {_fmt_when(app['last_authorized'])} depuis {app['client_ip'] or '?'}"
    if app['authorizations'] and app['authorizations'] > 1:
        text += f" ({app['authorizations']} autorisations)"
    if app['ambiguous'] is True:
        text += " ; ambigu : plusieurs sessions de ce compte depuis cette IP"
    elif app['ambiguous'] is None:
        text += " ; ambiguïté non vérifiée (sessions illisibles)"
    return text

def app_short(app):
    """Application dans la colonne de `sessions --apps` : le nom ; `*` probable, `*?` probable et ambigu ;
    `provider#N` provider sans application ou non résolu ; `[modèle]` entrée non reconnue ; un nom qui se lirait
    comme une marque ou un séparateur est entre guillemets (`"Mail*"`)."""
    if app['raw'] is not None:
        text = f"[{_raw_model(app['raw'])}]"
    elif app['resolution'] in (None, 'application'):
        text = _short_name(app['name'] or app['slug'] or '?')
    else:
        text = f"provider#{app['provider']}"
    if app['link'] == 'probable':
        text += '*' + ('?' if app['ambiguous'] is not False else '')
    return text

def application_lines(res, first, indent):
    """Lignes de la section « applications » d'une session (`first` : début de la 1re ligne, `indent` : début
    des suivantes) : résumé, une ligne par application (nom, nature du lien), puis les notes."""
    apps = res['applications']
    if apps:
        summary = str(len(apps)) + (' (liste incomplète)' if res['unreadable'] else '')
    else:
        summary = 'illisibles' if res['unreadable'] else 'aucune application liée' + ('' if res.get('no_probables') else ' ni probable')
    lines = [first + summary]
    labels = [safe_text(app_label(a)) for a in apps]
    width = max([text_width(x) for x in labels] + [0])
    lines += [f"{indent}{pad_text(label, width)}  {safe_text(app_link(a))}" for a, label in zip(apps, labels)]
    lines += [f"{indent}({safe_text(note)})" for note in res['unreadable'] + res['limits']]
    return lines

def with_applications(sess, res):
    """Session pour le JSON de `-f` : ses champs puis `applications` (dicts) et `applications_notes`."""
    return {**sess, 'applications': res['applications'], 'applications_notes': res['unreadable'] + res['limits']}

def print_session_apps(cfg, all_sessions, rows, full):
    """Fin de `sessions --apps` : lit les applications des sessions retenues rows [(session, nom, ip)] puis les
    affiche (ligne de `sessions` avec la colonne « applications », JSON complet de la session avec -f).
    Avertissements agrégés sur stderr (un par motif), légende des marques. Rend le nombre de sessions à applications illisibles."""
    results = SessionApps(cfg, all_sessions).resolve([r[0] for r in rows])
    marks = False
    for (sess, username, ip), res in zip(rows, results):
        apps = res['applications']
        text = ', '.join(app_short(a) for a in apps) if apps else ('?' if res['unreadable'] else '-')
        incomplete = bool(apps and res['unreadable'])   # marque ` !` en fin de colonne (session_line lui réserve sa place)
        marks = marks or any(a['link'] == 'probable' for a in apps) or incomplete or text_width(safe_text(text)) > APP_COLUMN_WIDTH or '"' in text or res['no_probables']
        print(session_line(sess, username, ip, apps=text, apps_incomplete=incomplete))
        if full:
            print(json.dumps(with_applications(sess, res), indent=2))
    for kind, label in (('unreadable', 'Avertissement'), ('limits', 'Note')):
        counts = collections.Counter(note for res in results for note in res[kind])
        for note, n in counts.items():
            print(f"{label} : applications : {safe_text(note)} ({n} session(s))", file=sys.stderr)
    if marks:
        print("Légende (applications) : `nom` = liée à la session (used_by) ; `nom*` = probable (événement authorize_application du même compte, "
              "même IP, dans la fenêtre de la session : une corrélation, pas un lien) ; `nom*?` = probable et plusieurs sessions de ce compte "
              "depuis cette IP ; `provider#N` = provider sans application ou non résolu ; `[modèle]` = entrée non reconnue ; "
              "`\"nom\"` = nom entre guillemets (il finit par `*`, `?` ou `!`, contient une virgule, vaut `-`, commence par `\"` ou `[`, ou par `provider#` : "
              "sans guillemets, il se lirait comme une marque ou un séparateur ; `\\` et `\"` y sont précédés d'un `\\`) ; "
              "` !` en fin de colonne = liste incomplète (voir les avertissements) ; `…` = colonne coupée (`session UUID` ou -f donne la liste entière) ; "
              "`-` aucune (liée, et probable sauf note « probables non cherchées »), `?` illisibles", file=sys.stderr)
    return sum(1 for res in results if res['unreadable'])

# 🗑️ Révocation

def rerun_command(cfg, cmd, args, yes=True):
    """Commande à relancer, copiable telle quelle : section `-s` si ce n'est pas `authentik` (sinon elle
    viserait une autre instance), `-y` (sauf sync-source, qui ne demande plus de confirmation, ou yes=False :
    la commande reposera la question), puis `--` et les arguments (un nom commençant par `-` resterait pris
    pour une option), chacun protégé pour le shell."""
    section = cfg.section
    opt = '' if section == 'authentik' else (f" --section={shlex.quote(section)}" if section.startswith('-') else f" -s {shlex.quote(section)}")
    yes = ' -y' if yes and cmd != 'sync-source' else ''
    return f"authentik-ctl{opt} {cmd}{yes} -- {' '.join(shlex.quote(a) for a in args)}"

def confirm(question, yes=False, interrupted="Interrompu : rien d'autre n'est révoqué."):
    """Vrai si yes ou réponse o/oui/y/yes ; Ctrl-C : message `interrupted`, arrêt, code 1."""
    if yes:
        return True
    try:
        if sys.stdout is not None and sys.stdout.isatty():
            answer = input(question)
        else:
            # sortie standard redirigée (fichier, tube) ou muette : la question serait invisible
            # (ou perdue dans le fichier) ; sur stderr, la réponse est lue sur stdin
            if sys.stdout is not None:
                sys.stdout.flush()   # ce qui précède (lignes en tampon) doit s'afficher avant la question
            sys.stderr.write(question)
            sys.stderr.flush()
            answer = input()
    except EOFError:
        answer = ''
    except KeyboardInterrupt:
        print(f"\n{interrupted}", file=sys.stderr)
        sys.exit(1)
    return answer.strip().lower() in ('o', 'oui', 'y', 'yes')

def _session_gone(cfg, sid):
    """Session relue après une erreur réseau : True si supprimée (404), False si toujours là (200),
    None si illisible (réseau, autre statut)."""
    r, _ = api_try(cfg, 'GET', f"{cfg.query_authsess}{sid}/")
    if r is None:
        return None
    if r.status_code == 404:
        return True
    return False if r.status_code == 200 else None

DELETE_WORKERS = 8   # défaut de la clé delete_workers : DELETE de sessions simultanés (revoke-user, revoke-ip, disable-user)
UNREADABLE = 'illisible'   # résultat d'un DELETE : erreur réseau, puis session illisible à la relecture (état incertain, code 3)
INVALID = 'invalide'       # résultat d'une session dont l'uuid est invalide : aucun DELETE
_FAULT = 'exception'       # résultat d'une tâche qui a levé une exception (rendue à l'appelant)

def _say(stream, text):
    print(text, file=sys.stderr if stream == 'err' else sys.stdout)

def _delete_outcome(cfg, sid, gone_ok, say):
    """DELETE d'une session : (résultat, erreur réseau). Résultat : True (révoquée), None (404 avec
    gone_ok : déjà supprimée), False (refusée, ou non supprimée après une erreur réseau), UNREADABLE
    (erreur réseau puis session illisible à la relecture : état incertain ; l'arrêt, code 3, est à
    l'appelant). Les messages passent par say(flux, texte) (flux `out` ou `err`) : n'écrit rien lui-même et
    n'arrête jamais le programme, donc utilisable dans un fil de travail."""
    r, neterr = api_try(cfg, 'DELETE', f"{cfg.query_authsess}{sid}/")
    if r is None:
        say('err', f"{sid} : erreur réseau pendant l'envoi ({describe_network_error(neterr, cfg, '')}) : relecture de la session")
        gone = _session_gone(cfg, sid)
        if gone is None:
            return UNREADABLE, neterr
        if not gone:
            say('err', f"{sid} : non révoquée (suppression non appliquée)")
            return False, None
        say('out', f"{sid} : révoquée (vérifié après l'erreur réseau)")
        return True, None
    if r.status_code in (200, 202, 204):
        say('out', f"{sid} : révoquée")
        return True, None
    if gone_ok and r.status_code == 404:
        say('out', f"{sid} : déjà supprimée")
        return None, None
    say('err', f"{sid} : révocation refusée : HTTP {r.status_code} {r.reason} : {r.text[:300]}")
    return False, None

def delete_session(cfg, sid, gone_ok=False):
    """DELETE d'une session ; vrai si révoquée. gone_ok : un 404 (déjà supprimée par le serveur)
    est un succès, rendu None (distinct de « révoquée » par nous).
    Erreur réseau : la session est relue ; 404 = supprimée (succès, `vérifié après l'erreur réseau`),
    200 = non supprimée (échec, l'appelant continue), illisible = arrêt, code 3 (l'état de la
    session est alors incertain : l'appelant le dit). Un seul DELETE, en série (`revoke`) ; les
    révocations en masse passent par _DeleteBatch."""
    done, neterr = _delete_outcome(cfg, sid, gone_ok, _say)
    if done == UNREADABLE:
        _network_error(cfg, neterr, "suppression de session")   # code 3
    return done

def _drop_session(cfg):
    """Ferme la requests.Session du fil courant et la retire de la liste fermée à la sortie : un fil de
    travail qui finit n'en a plus besoin, sa connexion resterait ouverte jusqu'à la fin du programme."""
    local = cfg.__dict__.get('http_local')
    session = getattr(local, 'session', None)
    if session is None:
        return
    local.session = None
    with _session_lock:
        opened = cfg.__dict__.get('http_sessions') or []
        if session in opened:
            opened.remove(session)
    try:
        session.close()
    except Exception:
        pass

class _DeleteBatch:
    """DELETE de sessions envoyés cfg.delete_workers à la fois (clé rc delete_workers, défaut DELETE_WORKERS), un fil de travail par DELETE en cours (une
    requests.Session par fil, voir _session). sids : les uuid à supprimer, dans l'ordre d'affichage ; None =
    uuid invalide (aucun DELETE, résultat INVALID). Chaque tâche rend son résultat et ses messages
    (_delete_outcome) : aucun fil n'écrit ni n'appelle sys.exit ; l'appelant lit les résultats DANS L'ORDRE
    avec take(i) et écrit lui-même (_settle_delete). Un DELETE n'est jamais rejoué. Arrêt (Ctrl-C, code 3) :
    halt() ne laisse plus partir aucun DELETE et dit l'état de chacun ; une erreur réseau illisible (code 3
    certain) ou une exception arrête déjà les envois.
    Construit SANS rien envoyer : l'appelant l'affecte à sa variable d'état (lue par sa notice d'arrêt), puis
    appelle start() (qui ne démarre rien si halt() a déjà été appelé). Un Ctrl-C à tout instant tombe donc
    soit avant l'affectation (aucun DELETE n'est parti), soit après (halt() dit l'état de chacun)."""
    def __init__(self, cfg, sids, gone_ok=True, workers=None):
        self.cfg, self.sids, self.gone_ok = cfg, sids, gone_ok
        self.workers = cfg.delete_workers if workers is None else workers
        self.lock = threading.Lock()
        self.todo = collections.deque(i for i, sid in enumerate(sids) if sid is not None)
        self.started = [False] * len(sids)   # DELETE parti, ou sur le point de partir (décidé sous le verrou)
        self.results = [None] * len(sids)    # (résultat, messages, erreur) quand la tâche est finie
        self.ready = [threading.Event() for _ in sids]
        self.shown = set()                   # indices dont l'appelant a lu le résultat
        self.stopped = False
        for i, sid in enumerate(sids):
            if sid is None:
                self.results[i] = (INVALID, [], None)
                self.ready[i].set()

    def start(self):
        """Démarre les fils de travail (aucun si halt() a déjà été appelé : la décision se prend sous le verrou)."""
        with self.lock:
            if self.stopped:
                return
            count = min(self.workers, len(self.todo))
        for _ in range(count):
            threading.Thread(target=self._work, daemon=True).start()

    def _work(self):
        try:
            while True:
                with self.lock:   # arrêt et départ décidés ensemble : une tâche non marquée `started` ne partira jamais
                    if self.stopped or not self.todo:
                        return
                    i = self.todo.popleft()
                    self.started[i] = True
                msgs = []
                try:
                    done, err = _delete_outcome(self.cfg, self.sids[i], self.gone_ok, lambda stream, text: msgs.append((stream, text)))
                    res = (done, msgs, err)
                except BaseException as e:   # rien ne doit rester sans réponse : l'appelant attend chaque élément
                    res = (_FAULT, msgs, e)
                with self.lock:
                    self.results[i] = res
                    if res[0] in (UNREADABLE, _FAULT):   # l'exécution s'arrêtera (code 3, exception) : plus aucun DELETE
                        self.stopped = True
                self.ready[i].set()
        finally:
            _drop_session(self.cfg)

    def take(self, i):
        """(résultat, messages, erreur) du DELETE i, attendu s'il n'est pas fini ; une exception de la tâche est relevée ici."""
        self.ready[i].wait()
        res = self.results[i]
        self.shown.add(i)
        if res[0] == _FAULT:
            raise res[2]
        return res

    def halt(self):
        """Plus aucun DELETE ne partira. État de chaque élément, instantané cohérent : ('recu', résultat)
        (tâche finie), ('vol', None) (DELETE parti, sans réponse) ou ('attente', None) (jamais envoyé,
        uuid invalides compris)."""
        with self.lock:
            self.stopped = True
            return [('recu', self.results[i]) if self.results[i] is not None and self.results[i][0] != INVALID
                    else ('vol', None) if self.started[i] else ('attente', None) for i in range(len(self.sids))]

def _emit(msgs):
    """Écrit les messages d'une tâche (flux, texte), dans l'ordre ; toujours depuis le fil principal."""
    for stream, text in msgs:
        _say(stream, text)

def _settle_delete(cfg, batch, i, raw):
    """Résultat du DELETE i (voir _DeleteBatch) : ses messages sont écrits ici ; rend True, None, False ou
    INVALID (uuid invalide : signalé ici, rien n'est parti). Erreur réseau illisible : code 3."""
    done, msgs, neterr = batch.take(i)
    if done == INVALID:
        print(f"{raw!r} : uuid de session invalide renvoyé par le serveur, ignorée", file=sys.stderr)
        return INVALID
    _emit(msgs)
    if done == UNREADABLE:
        _network_error(cfg, neterr, "suppression de session")   # code 3
    return done

def _halt_report(label, batch, raws):
    """Arrêt (Ctrl-C, code 3) avec des DELETE possiblement en cours : plus aucun n'est envoyé ; écrit les
    résultats déjà reçus mais pas encore lus (dans l'ordre de la liste), `état incertain` pour CHAQUE
    session dont le DELETE est parti sans réponse (ou dont l'erreur réseau n'a pu être levée), puis
    `non révoquées : …` pour celles jamais envoyées (raws : leurs uuid tels que le serveur les a donnés).
    Rend le nombre d'échecs des résultats ainsi écrits."""
    if batch is None:   # aucun DELETE n'est parti (arrêt avant la construction du lot)
        if raws:
            print(f"{label} : non révoquées : {' '.join(str(r) for r in raws)}", file=sys.stderr)
        return 0
    failed, uncertain, left = 0, [], []
    for i, (kind, res) in enumerate(batch.halt()):
        if kind == 'recu':
            if i not in batch.shown:
                _emit(res[1])
                if res[0] is False:
                    failed += 1
            if res[0] in (UNREADABLE, _FAULT):
                uncertain.append(i)
        elif kind == 'vol':
            uncertain.append(i)
        elif i not in batch.shown:
            left.append(str(raws[i]))
    for i in uncertain:
        print(f"{label} : état incertain pour la session {batch.sids[i]} (la suppression a pu être appliquée)", file=sys.stderr)
    if left:
        print(f"{label} : non révoquées : {' '.join(left)}", file=sys.stderr)
    return failed

def _session_plan(mine):
    """(uuid bruts, uuid normalisés) des sessions `mine` : None pour un uuid invalide (ni DELETE ni retentative)."""
    raws, sids = [], []
    for sess in mine:
        raw = sess.get('uuid')
        raws.append(raw)
        try:
            sids.append(str(uuid.UUID(str(raw))))
        except ValueError:
            sids.append(None)
    return raws, sids

def revoke_sessions(cfg, sids, full=False, yes=False):
    """Révoque chaque session donnée (DELETE), après l'avoir lue et affichée.
    Rend le nombre de sessions non révoquées (refusée, introuvable, échec).
    Ctrl-C (hors confirmation, qui a son propre arrêt) : `Interrompu.`, état de la session en
    cours (DELETE parti = incertain), sessions non traitées, code 1.
    Erreur réseau (code 3) : mêmes indications sur l'état de la session en cours et les non traitées.
    Erreur réseau sur le DELETE : session relue (voir delete_session)."""
    failed = 0
    todo = list(dict.fromkeys(sids))
    idx, phase = 0, None   # phase : 'avant' (rien envoyé), 'envoi' (DELETE en vol)
    def stop_notice():
        sid = todo[idx]
        if phase == 'envoi':
            print(f"{sid} : état incertain (la suppression a pu être appliquée) ; relancer `{rerun_command(cfg, 'revoke', [sid])}` pour vérifier", file=sys.stderr)
        elif phase == 'avant':
            print(f"{sid} : non révoquée", file=sys.stderr)
        rest = todo[idx + 1:]
        if rest:
            print(f"Non traitées : {' '.join(rest)}", file=sys.stderr)
    try:
        for idx, sid in enumerate(todo):
            phase = 'avant'
            r = api_request(cfg, 'GET', f"{cfg.query_authsess}{sid}/", step="lecture de la session")
            if r.status_code == 404:
                print(f"{sid} : session introuvable", file=sys.stderr)
                failed += 1
                continue
            try:
                sess = r.json() if r.status_code == 200 else None
            except ValueError:
                sess = None
            if not isinstance(sess, dict):
                print(f"{sid} : lecture impossible : HTTP {r.status_code} {r.reason} : {r.text[:300]}", file=sys.stderr)
                failed += 1
                continue
            username, _, ip = session_names(cfg, sess)
            print(session_line(sess, username, ip))
            if full:
                print(json.dumps(sess, indent=2))
            if not confirm("Révoquer cette session ? [o/N] ", yes):
                print(f"{sid} : non révoquée")
                failed += 1
                continue
            phase = 'envoi'
            if not delete_session(cfg, sid):
                failed += 1
            phase = None
    except KeyboardInterrupt:
        print("\nInterrompu.", file=sys.stderr)
        stop_notice()
        sys.exit(1)
    except SystemExit as e:
        if e.code == 3:   # erreur réseau (_network_error), le message est déjà affiché
            stop_notice()
        elif e.code == 1 and phase == 'avant':   # Ctrl-C pendant la confirmation (confirm)
            stop_notice()
        raise
    return failed

def revoke_user_sessions(cfg, users, full=False, yes=False):
    """Pour chaque utilisateur (même résolution que disable-user : find_user, `#pk`, nom exact
    sinon sans casse si unique), liste ses sessions (choisies par pk, jamais par nom) puis les
    révoque après une confirmation unique. Argument introuvable, ambigu ou recherche impossible :
    échec (1 par argument). Utilisateur résolu sans session : rien à faire, pas un échec.
    `#pk` dont `users/<pk>/` répond 404 : Authentik filtre les objets selon les droits du jeton,
    c'est donc peut-être un compte existant mais illisible. Si des sessions ont ce pk : elles sont
    traitées comme celles d'un compte lisible (mention sur stderr) ; sinon échec (code 1) « introuvable
    ou illisible par ce jeton, aucune session ». (403 et autres statuts : traité comme avant.)
    Un même compte (même pk) n'est traité qu'une fois. Rend le nombre d'échecs (sessions non
    révoquées comprises).
    Ctrl-C (hors confirmation, qui a son propre arrêt) : `Interrompu.`, état de l'utilisateur en
    cours (DELETE parti sans réponse = session incertaine, une ligne par session ; sessions jamais
    envoyées ; résultats déjà reçus écrits), arguments non traités, code 1. Un DELETE en 404 (session
    déjà supprimée) est un succès (`déjà supprimée`).
    Lecture : les sessions du compte (filtre serveur `user__username` = login rendu par le serveur,
    voir fetch_sessions ; lecture complète si le login est illisible), lues pour chaque compte au moment
    de son tour ; le choix des sessions reste par pk. Lecture refusée ou inattendue (HTTP ≠ 200, non JSON,
    forme inattendue : message déjà écrit, code 5 de fetch_sessions) : échec de CE compte (« sessions
    illisibles, non traité »), les suivants sont traités ; une erreur réseau reste l'arrêt, code 3.
    DELETE : cfg.delete_workers à la fois (_DeleteBatch), résultats écrits dans l'ordre de la liste.
    Chaque utilisateur traité se termine par le filet de disable-user (sweep_sessions) : sessions
    relues, celles qui restent sont révoquées. Erreur réseau (code 3) : mêmes indications ; sur un DELETE, la session est
    relue d'abord (voir _delete_outcome) et l'arrêt n'a lieu que si elle est illisible.
    Jumelle de revoke_ip_sessions (même déroulement, à corriger ensemble)."""
    failed = 0
    labels = list(dict.fromkeys(users))
    idx, phase, label = -1, 'avant', None   # phase : 'avant' (aucune suppression en cours), 'envoi' (DELETE en cours), 'filet' (vérification finale)
    mine, batch, raws = [], None, []   # batch : DELETE en cours (_DeleteBatch) ; raws : uuid de `mine` tels que le serveur les a donnés
    failed0 = 0       # échecs avant l'utilisateur en cours
    sweep_state = {}  # état du filet de l'utilisateur en cours : DELETE en cours, échecs
    asked = False     # une confirmation interactive a eu lieu depuis la dernière lecture des sessions
    def stop_notice():
        if label is not None:
            if phase == 'filet':
                extra = _halt_report(label, sweep_state.get('batch'), sweep_state.get('raws'))
                nfail = (failed - failed0) + sweep_state.get('failed', 0) + extra
                done_txt = "sessions révoquées" if not nfail else f"{nfail} échec(s)"
                print(f"{label} : {done_txt}, mais vérification des sessions restantes interrompue ; relancer `{rerun_command(cfg, 'revoke-user', [label])}` pour la terminer", file=sys.stderr)
            elif phase == 'envoi':
                _halt_report(label, batch, raws or [s.get('uuid') for s in mine])   # DELETE en vol : état incertain ; les suivants ne sont pas partis
            elif mine:
                print(f"{label} : {len(mine)} session(s) non révoquée(s)", file=sys.stderr)
            else:
                print(f"{label} : non traité", file=sys.stderr)
        rest = labels[idx + 1:]
        if rest:
            print(f"Non traités : {' '.join(rest)}", file=sys.stderr)
    try:
        warn_not_superuser(cfg)
        sessions = None   # lecture complète : seulement pour un compte dont le login est illisible (un seul instantané en -y)
        done_pks = set()
        for idx, label in enumerate(labels):
            phase = 'avant'
            mine, batch, raws = [], None, []
            failed0, sweep_state = failed, {}
            target = label
            user, err = find_user(cfg, target, unreadable_ok=True)
            if user is None:
                print(f"{target} : {err}", file=sys.stderr)
                failed += 1
                continue
            pk = user.get('pk')
            if not re.fullmatch(r'[0-9]+', str(pk)):
                print(f"{target} : réponse inattendue du serveur (pk {pk!r})", file=sys.stderr)
                failed += 1
                continue
            if str(pk) in done_pks:
                continue
            # lecture réduite au compte par le filtre serveur (login rendu par le serveur, jamais l'argument
            # tapé : le filtre est sensible à la casse) ; les sessions sont choisies par pk sur ce qui est lu
            login = session_login(user)   # (`username` plus bas : nom affiché d'une session)
            try:
                if login is not None:
                    account_sessions = fetch_sessions(cfg, username=login)
                else:   # compte sans login lisible (`#pk` en 404 ou illisible) : lecture complète
                    if sessions is None or asked:   # la confirmation précédente a pu durer : instantané relu (pas en -y : un seul instantané)
                        sessions = fetch_sessions(cfg)
                        asked = False
                    account_sessions = sessions
            except SystemExit as e:
                if e.code != 5:   # 3 : erreur réseau (arrêt, notice d'état) ; seule une réponse refusée ou inattendue (déjà écrite, code 5) est un échec de ce compte
                    raise
                print(f"{target} : sessions illisibles, non traité", file=sys.stderr)
                failed += 1
                continue
            mine = [x for x in account_sessions if str(x.get('user')) == str(pk)]
            unread404 = user.get('_http') == 404   # `#pk` en 404 : introuvable, ou compte que le jeton ne peut pas lire
            if unread404 and not mine:
                # aucune session pour ce pk : rien ne prouve que le compte existe ; pas de pk retenu (un doublon se redit)
                print(f"{target} : utilisateur introuvable ou illisible par ce jeton, aucune session", file=sys.stderr)
                failed += 1
                continue
            done_pks.add(str(pk))
            if isinstance(pk, int) and user.get('username') is not None:
                cfg.users_cache.setdefault(pk, user)   # nom déjà lu : pas de nouvelle requête pour l'affichage
            if unread404:
                cfg.users_cache.setdefault(pk, {})   # déjà vu illisible : affiché #pk sans relire users/<pk>/
                print(f"{target} : compte illisible par ce jeton (HTTP 404 : droits ou compte supprimé), sessions choisies par pk", file=sys.stderr)
            if not mine:
                print(f"{target} : aucune session")
                continue
            for sess in mine:
                username, _, ip = session_names(cfg, sess)
                print(session_line(sess, username, ip))
                if full:
                    print(json.dumps(sess, indent=2))
            asked = asked or not yes
            if not confirm(f"Révoquer ces {len(mine)} session(s) de {target} ? [o/N] ", yes):
                print(f"{target} : {len(mine)} session(s) non révoquée(s)")
                failed += len(mine)
                continue
            phase = 'envoi'
            refused = set()   # uuid refusés ici : le filet ne les retente pas (ni ne les recompte)
            raws, sids = _session_plan(mine)
            batch = _DeleteBatch(cfg, sids)   # construit, affecté (notice d'arrêt), puis démarré : DELETE cfg.delete_workers à la fois
            batch.start()                     # résultats lus et écrits ici, dans l'ordre de la liste
            for i, raw in enumerate(raws):
                refused.add(str(raw))
                done = _settle_delete(cfg, batch, i, raw)   # None : déjà supprimée, succès
                if done == INVALID or (done is not None and not done):
                    failed += 1
                else:
                    refused.discard(str(raw))
            phase = 'filet'   # avant `batch = None` : entre les deux, un arrêt ne doit pas lister comme non révoquées des sessions toutes traitées
            batch = None
            if not sweep_sessions(cfg, target, pk, skip=refused, state=sweep_state, username=login):
                failed += 1
            phase, mine, raws = 'avant', [], []
    except KeyboardInterrupt:
        print("\nInterrompu.", file=sys.stderr)
        stop_notice()
        sys.exit(1)
    except SystemExit as e:
        if e.code == 3:   # erreur réseau (_network_error), le message est déjà affiché
            stop_notice()
        elif e.code == 1 and phase == 'avant':   # Ctrl-C pendant la confirmation (confirm)
            stop_notice()
        raise
    return failed

def revoke_ip_sessions(cfg, targets, full=False, yes=False):
    """Pour chaque cible (IpTarget : adresse IP ou réseau CIDR, voir parse_ip_target), liste les sessions
    dont le `last_ip` y est compris, puis les révoque après une confirmation unique par argument. Jumelle
    de revoke_user_sessions (même déroulement, mêmes phases, mêmes arrêts : à corriger ensemble) ; les
    différences : choix par IP et non par compte, utilisateurs nommés lus en lot (prefetch_session_users),
    pas de résolution. Comme revoke-user : toutes les sessions du `last_ip`, expirées comprises (la
    question les compte toutes), hideuser non appliqué, DELETE par uuid (404 = déjà supprimée, succès),
    aucune session = rien à faire (pas un échec), filet final (sweep_sessions : sessions relues, les
    nouvelles apparues sont révoquées, sauf les refusées). Un `last_ip` absent ou illisible n'est jamais visé.
    Une session déjà traitée pour un argument précédent (révoquée, refusée ou non confirmée : les
    arguments peuvent se recouvrir, `192.0.2.5` et `192.0.2.0/24`) n'est ni reproposée ni retentée, filet
    compris (une session refusée par l'utilisateur ne doit pas être révoquée par le filet de l'argument
    suivant ; un DELETE de filet n'est jamais rejoué par le filet suivant : un seul message, un seul échec).
    La colonne IP a la même largeur dans toutes les listes (widen). Commande à relancer : sans `-y` (et une
    ligne qui le dit) si une session refusée par l'utilisateur est couverte par l'argument à relancer, sinon
    avec `-y` : jamais de révocation sans question d'une session refusée. Rend le nombre d'échecs (sessions non révoquées comprises). Ctrl-C (hors confirmation, qui a
    son propre arrêt) : `Interrompu.`, état de l'argument en cours (DELETE parti = session incertaine,
    sessions pas encore supprimées, commande à relancer), arguments non traités, code 1. Erreur réseau
    (code 3) : mêmes indications ; sur un DELETE, la session est relue d'abord (voir _delete_outcome).
    Lecture complète des sessions (un CIDR n'est pas filtrable par le serveur) ; DELETE cfg.delete_workers à la fois
    (_DeleteBatch), résultats écrits dans l'ordre de la liste ; en cas d'arrêt, `état incertain` pour
    chaque session dont le DELETE est parti sans réponse."""
    failed = 0
    targets = list(dict.fromkeys(targets))
    idx, phase, label = -1, 'avant', None   # phase : 'avant' (aucune suppression en cours), 'envoi' (DELETE en cours), 'filet' (vérification finale)
    mine, batch, raws = [], None, []   # batch : DELETE en cours (_DeleteBatch) ; raws : uuid de `mine` tels que le serveur les a donnés
    failed0 = 0       # échecs avant l'argument en cours
    sweep_state = {}  # état du filet de l'argument en cours : DELETE en cours, échecs
    asked = False     # une confirmation interactive a eu lieu depuis la dernière lecture des sessions
    handled = set()   # uuid des sessions déjà traitées pour un argument précédent (DELETE tentés par un filet compris)
    declined = {}     # uuid -> last_ip des sessions refusées par l'utilisateur (réponse non) : jamais révoquées sans question
    ip_width = 15     # colonne IP, commune à toutes les listes de l'exécution (voir plus bas)
    def rerun():
        """Commande à relancer pour l'argument en cours. `-y` seulement si aucune session refusée n'est couverte
        par cet argument (sinon la commande les révoquerait sans question) : sinon, sans `-y`, la question les
        listera à nouveau, et une ligne le dit."""
        n = sum(1 for ip in declined.values() if targets[idx].matches(ip))
        if n:
            print(f"{label} : sans -y : {n} session(s) refusée(s) sont couvertes par ces arguments", file=sys.stderr)
        return rerun_command(cfg, 'revoke-ip', [label], yes=not n)
    def stop_notice():
        if label is not None:
            if phase == 'filet':
                extra = _halt_report(label, sweep_state.get('batch'), sweep_state.get('raws'))
                nfail = (failed - failed0) + sweep_state.get('failed', 0) + extra
                done_txt = "sessions révoquées" if not nfail else f"{nfail} échec(s)"
                again = rerun()
                print(f"{label} : {done_txt}, mais vérification des sessions restantes interrompue ; relancer `{again}` pour la terminer", file=sys.stderr)
            elif phase == 'envoi':
                _halt_report(label, batch, raws or [s.get('uuid') for s in mine])   # DELETE en vol : état incertain ; les suivants ne sont pas partis
                again = rerun()
                print(f"{label} : relancer `{again}` pour vérifier et terminer", file=sys.stderr)
            elif mine:
                print(f"{label} : {len(mine)} session(s) non révoquée(s)", file=sys.stderr)
            else:
                print(f"{label} : non traité", file=sys.stderr)
        rest = [t.label for t in targets[idx + 1:]]
        if rest:
            print(f"Non traités : {' '.join(rest)}", file=sys.stderr)
    try:
        warn_not_superuser(cfg)
        sessions = fetch_sessions(cfg)
        def widen(snapshot):
            """Colonne IP : la plus longue adresse de toutes les sessions visées par un des arguments (une fois
            pour toute l'exécution : les listes successives restent alignées) ; jamais tronquée, donc élargie
            si un instantané relu après une confirmation montre une adresse plus longue."""
            return max([ip_width] + [len(x['last_ip']) for x in snapshot if any(t.matches(x.get('last_ip')) for t in targets)])
        ip_width = widen(sessions)
        for idx, target in enumerate(targets):
            label = target.label
            phase = 'avant'
            mine, batch, raws = [], None, []
            failed0, sweep_state = failed, {}
            if asked:   # la confirmation précédente a pu durer : instantané relu (pas en -y : un seul instantané)
                sessions = fetch_sessions(cfg)
                ip_width = widen(sessions)
                asked = False
            found = [x for x in sessions if target.matches(x.get('last_ip'))]
            mine = [x for x in found if str(x.get('uuid')) not in handled]
            if not mine:
                if found:
                    print(f"{label} : aucune session de plus ({len(found)} déjà traitée(s) pour un argument précédent)")
                else:
                    print(f"{label} : aucune session")
                continue
            prior = set(handled)
            handled.update(str(x.get('uuid')) for x in mine)
            prefetch_session_users(cfg, mine)   # noms des utilisateurs lus en lot avant l'affichage
            names = [session_names(cfg, sess) for sess in mine]
            for sess, (username, _, ip) in zip(mine, names):
                print(session_line(sess, username, ip, ip_width))
                if full:
                    print(json.dumps(sess, indent=2))
            asked = asked or not yes
            where = "sur l'adresse" if target.kind == 'adresse' else "sur le réseau"
            if not confirm(f"Révoquer ces {len(mine)} session(s) {where} {label} ? [o/N] ", yes):
                print(f"{label} : {len(mine)} session(s) non révoquée(s)")
                failed += len(mine)
                declined.update((str(x.get('uuid')), x.get('last_ip')) for x in mine)
                continue
            phase = 'envoi'
            refused = set()   # uuid refusés ici : le filet ne les retente pas (ni ne les recompte)
            raws, sids = _session_plan(mine)
            batch = _DeleteBatch(cfg, sids)   # construit, affecté (notice d'arrêt), puis démarré : DELETE cfg.delete_workers à la fois
            batch.start()                     # résultats lus et écrits ici, dans l'ordre de la liste
            for i, raw in enumerate(raws):
                refused.add(str(raw))
                done = _settle_delete(cfg, batch, i, raw)   # None : déjà supprimée, succès
                if done == INVALID or (done is not None and not done):
                    failed += 1
                else:
                    refused.discard(str(raw))
            phase = 'filet'   # avant `batch = None` : entre les deux, un arrêt ne doit pas lister comme non révoquées des sessions toutes traitées
            batch = None
            if not sweep_sessions(cfg, label, None, skip=refused | prior, state=sweep_state,
                                  select=lambda ss, t=target: ip_sessions(ss, t)):
                failed += 1
            handled.update(sweep_state.get('tried', ()))   # DELETE du filet : jamais rejoués par le filet d'un argument suivant
            phase, mine, raws = 'avant', [], []
    except KeyboardInterrupt:
        print("\nInterrompu.", file=sys.stderr)
        stop_notice()
        sys.exit(1)
    except SystemExit as e:
        if e.code == 3:   # erreur réseau (_network_error), le message est déjà affiché
            stop_notice()
        elif e.code == 1 and phase == 'avant':   # Ctrl-C pendant la confirmation (confirm)
            stop_notice()
        raise
    return failed

# 🔒 Désactivation / réactivation de comptes

def active_sessions(sessions, pk):
    """Sessions non expirées (ou d'expiration illisible) de l'utilisateur pk, parmi celles de fetch_sessions."""
    now = datetime.now(timezone.utc)
    mine = []
    for sess in sessions:
        if str(sess.get('user')) != str(pk):
            continue
        if session_expired(sess, now):
            continue
        mine.append(sess)
    return mine

def ip_sessions(sessions, target):
    """Sessions non expirées (ou d'expiration illisible) dont le last_ip est dans la cible IpTarget :
    même critère d'activité que active_sessions (filet de revoke-ip)."""
    now = datetime.now(timezone.utc)
    return [sess for sess in sessions if target.matches(sess.get('last_ip')) and not session_expired(sess, now)]

def _users_query(cfg, params):
    """Utilisateurs d'une requête de liste, toutes pages lues : (liste, None), ou (None, motif) si HTTP ≠ 200 / non JSON."""
    users = []
    page = 1
    sparams = {'page_size': cfg.page_size} if cfg.page_size > 0 else {}
    while page:
        r = api_request(cfg, 'GET', cfg.query_users, params={**params, **sparams, 'page': page}, step="recherche d'utilisateur")
        data = None
        if r.status_code == 200:
            try:
                data = r.json()
            except ValueError:
                pass
        lp = list_page(data)
        if lp is None:
            return None, f"HTTP {r.status_code} {r.reason} : {r.text[:300]}"
        users += lp[0]
        page = lp[1]
    return users, None

def utf8_encodable(value):
    """Vrai si le texte peut partir dans une requête (UTF-8) : un argument de la ligne de commande qui n'est pas
    de l'UTF-8 valide arrive avec des demi-paires de substitution (\\udcXX), que `requests` ne sait pas encoder."""
    try:
        value.encode('utf-8')
    except UnicodeEncodeError:
        return False
    return True

def find_user(cfg, target, unreadable_ok=False, search_pool=None):
    """Résout `#pk` ou un nom : (utilisateur dict, None) ou (None, message d'échec).
    #pk : lecture directe (le pk ne contient que des chiffres : il va dans le chemin) ;
    unreadable_ok : un compte illisible (HTTP autre que 200 et 404, droits du jeton) est rendu
    réduit à son pk {'pk': N}, pour l'appelant qui n'a besoin que du pk. Un 404 l'est aussi, mais
    marqué {'pk': N, '_http': 404} : Authentik filtre les objets selon les droits (déduit de son
    code, non mesuré), un jeton sans droit de lecture sur ce compte peut donc recevoir un 404 et
    non un 403 ; l'appelant décide (revoke-user : sessions du pk). Sans unreadable_ok, un 404 est
    « introuvable (ou illisible par ce jeton) » : le PATCH de disable-user/enable-user exige le compte.
    Nom : filtre serveur `username` (égalité, casse non garantie) puis, faute de mieux,
    recherche `search` ; dans les résultats : égalité exacte, sinon égalité sans casse.
    Plusieurs candidats sans casse : refus (action destructrice : on ne devine pas).
    search_pool (liste, facultatif) : reçoit la liste des comptes lus par la recherche `search` quand elle a
    eu lieu (l'appelant qui cherche ensuite par email n'a pas à la refaire)."""
    if target.startswith('#'):
        pk = target[1:]
        if not re.fullmatch(r'[0-9]+', pk):
            return None, "utilisateur introuvable"
        r = api_request(cfg, 'GET', f"{cfg.query_users}{pk}/", step="lecture de l'utilisateur")
        if r.status_code == 404:
            if unreadable_ok:
                return {'pk': int(pk), '_http': 404}, None
            return None, "utilisateur introuvable (ou illisible par ce jeton)"
        try:
            user = r.json() if r.status_code == 200 else None
        except ValueError:
            user = None
        if not isinstance(user, dict):
            if unreadable_ok:
                return {'pk': int(pk)}, None
            return None, f"lecture impossible : HTTP {r.status_code} {r.reason} : {r.text[:300]}"
        return user, None
    if not utf8_encodable(target):   # sinon : UnicodeEncodeError (trace) dans requests
        return None, f"nom non UTF-8 valide, recherche impossible : {target!r}"
    for params in ({'username': target}, {'search': target}):
        users, err = _users_query(cfg, params)
        if users is None:
            return None, f"recherche impossible : {err}"
        if search_pool is not None and 'search' in params:
            search_pool.append(users)
        exact = [u for u in users if u.get('username') == target]
        if len(exact) == 1:
            return exact[0], None
        found = exact or [u for u in users if (u.get('username') or '').lower() == target.lower()]
        if len(found) == 1:
            return found[0], None
        if found:
            names = ', '.join(f"{u.get('username')} (#{u.get('pk')})" for u in found)
            return None, f"plusieurs utilisateurs correspondent : {names} ; préciser par #pk"
    return None, "utilisateur introuvable"

def _read_me(cfg, soft=False):
    """Lit users/me/ une seule fois (cfg.me_*). Réponse `{"user": {...}}` (source d'Authentik, main
    et 2024.2) ; un objet utilisateur direct est accepté aussi. soft : une erreur réseau n'arrête
    pas (rien n'est mémorisé, la requête suivante la rapportera) ; sinon code 3."""
    if cfg.me_read:
        return
    if soft:
        r, _ = api_try(cfg, 'GET', f"{cfg.query_users}me/")
        if r is None:
            return
    else:
        r = api_request(cfg, 'GET', f"{cfg.query_users}me/", step="lecture du compte du jeton")
    cfg.me_read = True
    cfg.me_status = r.status_code
    data = None
    if r.status_code == 200:
        try:
            data = r.json()
        except ValueError:
            pass
    me = data.get('user') if isinstance(data, dict) and isinstance(data.get('user'), dict) else data
    if isinstance(me, dict):
        if me.get('pk') is not None:
            cfg.me_pk = me['pk']
        cfg.me_name = as_text(me.get('username')) or None
        if isinstance(me.get('is_superuser'), bool):
            cfg.me_superuser = me['is_superuser']

def warn_not_superuser(cfg, soft=True, consequence="Authentik peut ne renvoyer que ses propres sessions ; liste possiblement incomplète", distinct=False, unknown=None):
    """Avertissement unique si le compte du jeton n'est pas superutilisateur (champ lu et faux) :
    Authentik ne renvoie alors que ses propres sessions (consequence : le texte qui suit, à adapter
    à la commande). Champ absent ou illisible : rien, sauf si `unknown` (texte de la conséquence) est donné :
    avertissement unique (users/me/ illisible : droits du jeton inconnus). distinct : écrit aussi cette
    conséquence si un autre avertissement « non superutilisateur » a déjà été donné (une fois par texte)."""
    _read_me(cfg, soft)
    if cfg.me_superuser is False and (not cfg.su_warned or (distinct and consequence not in cfg.su_texts)):
        cfg.su_warned = True
        cfg.su_texts.add(consequence)
        who = safe_text(cfg.me_name) if cfg.me_name else (f'#{safe_text(cfg.me_pk)}' if cfg.me_pk is not None else 'ce compte')
        print(f"Avertissement : jeton de {who} non superutilisateur : {consequence}", file=sys.stderr)
    elif cfg.me_superuser is None and cfg.me_read and unknown is not None and unknown not in cfg.su_texts:
        cfg.su_texts.add(unknown)
        state = f"HTTP {cfg.me_status}" if cfg.me_status != 200 else "réponse inattendue"
        print(f"Avertissement : compte du jeton illisible via {cfg.query_users}me/ ({state}) : droits du jeton inconnus : {unknown}", file=sys.stderr)

def current_user_pk(cfg):
    """pk du compte du jeton (users/me/, lu une seule fois ; voir _read_me), pour disable-user, qui
    avertit aussi si le jeton n'est pas superutilisateur.
    Illisible : avertissement unique, None (l'appelant refuse alors toute désactivation)."""
    _read_me(cfg)
    warn_not_superuser(cfg, soft=False)
    if cfg.me_pk is None and not cfg.me_warned:
        cfg.me_warned = True
        print(f"Avertissement : compte du jeton illisible via {cfg.query_users}me/ (HTTP {cfg.me_status}) : impossible d'exclure l'auto-désactivation, désactivations refusées", file=sys.stderr)
    return cfg.me_pk

def account_line(user, sessions=None):
    """Ligne d'un compte : username  name  email  actif|inactif  [superutilisateur]  [sessions: N]  (pk)."""
    active = user.get('is_active')
    parts = [user.get('username') or '', user.get('name') or '', user.get('email') or '',
             'actif' if active is True else 'inactif' if active is False else '?']
    if user.get('is_superuser'):
        parts.append('superutilisateur')
    if sessions is not None:
        parts.append(f"sessions: {sessions}")
    parts.append(f"({user.get('pk')})")
    return '  '.join(parts)

def sweep_sessions(cfg, label, pk, skip=(), state=None, select=None, username=None):
    """Filet après désactivation : relit les sessions et révoque (DELETE) celles qui restent
    pour ce pk (le serveur doit les avoir supprimées ; vérifié, pas supposé). Vrai si tout va bien
    (sessions illisibles = faux : l'absence de session n'est pas prouvée).
    skip : uuid déjà refusés par l'appelant (ni retentés ni recomptés). state (dict, facultatif) :
    `batch` et `raws` = DELETE en cours (_DeleteBatch) et uuid donnés par le serveur, `failed` = échecs du
    filet, pour la notice d'arrêt (_halt_report).
    select (facultatif, revoke-ip) : fonction qui rend, parmi les sessions lues, celles à révoquer
    (non expirées) ; remplace le choix par pk. state['tried'] : uuid pour lesquels le filet a agi (DELETE
    parti, ou uuid invalide signalé), pour que l'appelant ne les rejoue pas.
    username : login rendu par le serveur du compte pk (filtre de lecture, voir fetch_sessions) ; None =
    lecture complète (revoke-ip, login illisible). DELETE cfg.delete_workers à la fois, résultats écrits dans l'ordre."""
    if state is None:
        state = {}
    sessions = fetch_sessions(cfg, soft=True, username=username)
    if sessions is None:
        print(f"{label} : sessions illisibles, impossible de vérifier qu'il n'en reste pas", file=sys.stderr)
        return False
    ok = True
    revoked = 0
    todo = [sess for sess in (active_sessions(sessions, pk) if select is None else select(sessions))
            if str(sess.get('uuid')) not in skip]
    raws, sids = _session_plan(todo)
    state['raws'] = raws   # avant le lot : un arrêt entre-temps liste ces sessions comme non révoquées (aucun DELETE n'est parti)
    for raw, sid in zip(raws, sids):
        state.setdefault('tried', set()).add(str(raw))
        if sid is not None:
            state['tried'].add(sid)
    batch = _DeleteBatch(cfg, sids)   # construit, affecté (notice d'arrêt), puis démarré : DELETE cfg.delete_workers à la fois
    state['batch'] = batch
    batch.start()   # résultats lus et écrits ici, dans l'ordre de la liste
    for i, raw in enumerate(raws):
        done = _settle_delete(cfg, batch, i, raw)   # None : déjà partie, succès non compté
        if done == INVALID:
            ok = False
            state['failed'] = state.get('failed', 0) + 1
        elif done:
            revoked += 1
        elif done is not None:
            ok = False
            state['failed'] = state.get('failed', 0) + 1
    state['raws'] = None   # d'abord : lot fini, `batch` seul ne dit rien de plus ; `raws` sans lot serait lu comme « rien n'est parti »
    state['batch'] = None
    if revoked:
        print(f"{label} : {revoked} session(s) restante(s) révoquée(s)")
    return ok

def _user_state(cfg, pk):
    """is_active relu (True/False), ou None si illisible (réseau compris)."""
    r, _ = api_try(cfg, 'GET', f"{cfg.query_users}{pk}/")
    if r is None or r.status_code != 200:
        return None
    try:
        data = r.json()
    except ValueError:
        return None
    state = data.get('is_active') if isinstance(data, dict) else None
    return state if isinstance(state, bool) else None

def set_users_active(cfg, users, active, full=False, yes=False):
    """Désactive (active=False) ou réactive (active=True) chaque utilisateur (nom, ou #pk ;
    un même compte traité une fois) par PATCH is_active. Désactivation : refus du compte du
    jeton, sessions du compte comptées avant (nombre affiché dans la confirmation ; lecture filtrée par login,
    voir sessions_of), filet sweep_sessions après (lecture filtrée, DELETE cfg.delete_workers à la fois). Sessions du compte
    illisibles (décompte : avertissement une fois, `?` dans la confirmation) : le compte est tout de même
    désactivé ; le filet relit, et s'il est lui aussi illisible le compte est en échec (code 1) ; les
    comptes suivants sont traités dans tous les cas.
    Déjà dans l'état voulu : pas un échec. Rend le nombre d'utilisateurs en échec.
    Erreur réseau sur le PATCH : compte relu ; état voulu = fait, ancien état = échec, illisible = code 3.
    Arrêt (Ctrl-C, code 3) une fois le PATCH parti : message d'état incertain + relance à faire."""
    cmd = 'enable-user' if active else 'disable-user'
    failed = 0
    cache = {}
    sweep_state = {}   # état du filet du compte en cours (DELETE en cours), pour la notice d'arrêt
    def sessions_of(user):
        """Nombre de sessions actives du compte (None si sessions illisibles). Lecture réduite au compte par
        le filtre serveur `user__username` (login rendu par le serveur) ; compte sans login lisible : lecture
        complète, une seule fois. Une lecture illisible n'est pas refaite pour un autre compte (avertie une fois)."""
        pk, username = user.get('pk'), session_login(user)
        if cache.get('unreadable'):
            return None
        if username is not None:
            sessions = fetch_sessions(cfg, soft=True, username=username)
        else:
            if 'all' not in cache:
                cache['all'] = fetch_sessions(cfg, soft=True)
            sessions = cache['all']
        if sessions is None:
            cache['unreadable'] = True
            print("Avertissement : sessions illisibles (droits du jeton ?), nombre de sessions inconnu", file=sys.stderr)
            return None
        return len(active_sessions(sessions, pk))
    labels = list(dict.fromkeys(users))
    phase, label, idx = None, None, 0   # phase : 'avant' (rien envoyé), 'envoi' (PATCH en vol), 'filet' (état appliqué)
    def stop_notice():
        """Ce qui est sûr de l'arrêt en cours, pour le compte en cours et ceux non traités."""
        rerun = f"relancer `{rerun_command(cfg, cmd, [label])}`"
        if phase == 'envoi':
            print(f"{label} : état incertain (la modification a pu être appliquée) ; {rerun} pour vérifier", file=sys.stderr)
        elif phase == 'filet':
            _halt_report(label, sweep_state.get('batch'), sweep_state.get('raws'))   # DELETE du filet en vol : état incertain
            print(f"{label} : désactivé, mais vérification des sessions restantes interrompue ; {rerun} pour la terminer", file=sys.stderr)
        elif phase == 'avant':
            print(f"{label} : non modifié", file=sys.stderr)
        rest = labels[idx + 1:]
        if rest:
            print(f"Non traités : {' '.join(rest)}", file=sys.stderr)
    done_pks = set()   # doublons par compte résolu, pas par nom : Zed et ZED peuvent être deux comptes
    try:
        for idx, label in enumerate(labels):
            phase = 'avant'
            user, err = find_user(cfg, label)
            if user is None:
                print(f"{label} : {err}", file=sys.stderr)
                failed += 1
                continue
            pk = user.get('pk')
            if not re.fullmatch(r'[0-9]+', str(pk)):   # va dans le chemin du PATCH : jamais users/None/
                print(f"{label} : réponse inattendue du serveur (pk {pk!r})", file=sys.stderr)
                failed += 1
                continue
            if str(pk) in done_pks:
                continue
            done_pks.add(str(pk))
            n = None
            if not active:
                me = current_user_pk(cfg)
                if me is None:   # compte du jeton inconnu : la cible pourrait l'être, refus (fail-closed)
                    print(f"{label} : refus, compte du jeton inconnu (users/me/ illisible)", file=sys.stderr)
                    failed += 1
                    continue
                if str(me) == str(pk):
                    print(f"{label} : refus, c'est le compte du jeton (#{me}) : il se couperait lui-même l'accès", file=sys.stderr)
                    failed += 1
                    continue
                n = sessions_of(user)
            print(account_line(user, None if active else '?' if n is None else n))
            if full:
                print(json.dumps(user, indent=2))
            if user.get('is_active') is active:
                print(f"{label} : {'déjà actif' if active else 'déjà désactivé'}")
            else:
                if active:
                    question, declined, refused, done = (f"Réactiver {label} ? [o/N] ", "non réactivé", "réactivation refusée", "réactivé")
                else:
                    question, declined, refused, done = (f"Désactiver {label} ({'?' if n is None else n} session(s) révoquée(s)) ? [o/N] ", "non désactivé", "désactivation refusée", "désactivé")
                if not confirm(question, yes, "Interrompu : rien d'autre n'est modifié."):
                    print(f"{label} : {declined}")
                    failed += 1
                    continue
                phase = 'envoi'
                r, neterr = api_try(cfg, 'PATCH', f"{cfg.query_users}{pk}/", json={'is_active': active})
                if r is None:
                    print(f"{label} : erreur réseau pendant l'envoi ({describe_network_error(neterr, cfg, '')}) : relecture du compte", file=sys.stderr)
                    state = _user_state(cfg, pk)
                    if state is None:
                        _network_error(cfg, neterr, "modification du compte")   # code 3 ; stop_notice dit l'état incertain
                    if state is not active:
                        print(f"{label} : {declined} (modification non appliquée)", file=sys.stderr)
                        failed += 1
                        continue
                    print(f"{label} : {done} (vérifié après l'erreur réseau)")
                elif r.status_code != 200:
                    print(f"{label} : {refused} : HTTP {r.status_code} {r.reason} : {r.text[:300]}", file=sys.stderr)
                    failed += 1
                    continue
                else:
                    print(f"{label} : {done}")
            if not active:
                phase = 'filet'
                sweep_state.clear()
                if not sweep_sessions(cfg, label, pk, state=sweep_state, username=session_login(user)):
                    failed += 1
                if cache.get('all') is not None:   # ses sessions n'existent plus : ne pas les recompter pour un autre argument
                    cache['all'] = [x for x in cache['all'] if str(x.get('user')) != str(pk)]
            phase = None
    except KeyboardInterrupt:
        print("\nInterrompu.", file=sys.stderr)
        stop_notice()
        sys.exit(1)
    except SystemExit as e:
        if e.code == 3:   # erreur réseau (_network_error), le message est déjà affiché
            stop_notice()
        elif e.code == 1 and phase == 'avant':   # Ctrl-C pendant la confirmation (confirm)
            stop_notice()
        raise
    return failed

def disable_users(cfg, users, full=False, yes=False):
    return set_users_active(cfg, users, False, full, yes)

def enable_users(cfg, users, full=False, yes=False):
    return set_users_active(cfg, users, True, full, yes)

# 🔄 Sources (Fédération & Connexion sociale) : liste, statut de synchro, synchro forcée

# type de source (meta_model_name `authentik_sources_<clé>.<clé>source`) → nom lisible
SOURCE_KINDS = {'ldap': 'LDAP', 'kerberos': 'Kerberos', 'oauth': 'OAuth', 'saml': 'SAML', 'plex': 'Plex',
                'scim': 'SCIM', 'telegram': 'Telegram'}
SYNC_KINDS = ('ldap', 'kerberos')   # les seules sources qui se synchronisent (sync/status existe pour elles)
NO_SYNC_WHY = {'scim': "source alimentée par les requêtes SCIM entrantes"}
SYNC_RUNNING = ('waiting_for_dependencies', 'queued', 'consumed', 'preprocess', 'running', 'postprocess')
SYNC_FAILED = ('error', 'rejected')   # fin en échec (code 1 avec --wait)
PAUSED_NOTE = "  [planification en pause : lancée quand même, la pause n'est pas modifiée]"
SYNC_ACTOR_SUFFIX = '_sync'         # fin de l'actor_name de la planification de synchro (et d'elle seule)
WAIT_INTERVAL = 2.0                  # secondes entre deux lectures du statut (--wait)
SLUG_RE = re.compile(r'[A-Za-z0-9_-]+')   # slug d'Authentik : lettres, chiffres, tiret, souligné (il va dans un chemin)

def source_kind(src):
    """(clé, nom lisible) du type d'une source d'après son meta_model_name EXACT (`authentik_sources_ldap.
    ldapsource`…) ; (None, texte) si le type est inconnu (verbose_name, sinon meta_model_name, sinon `?`).
    Seul un type reconnu exactement est déclarée synchronisable : jamais d'après un nom approximatif."""
    meta = (as_text(src.get('meta_model_name')) or '').lower()
    for key, label in SOURCE_KINDS.items():
        if meta == f"authentik_sources_{key}.{key}source":
            return key, label
    return None, as_text(src.get('verbose_name')) or meta or '?'

def fetch_sources(cfg):
    """Toutes les sources (`sources/all/`), dans l'ordre du serveur. HTTP ≠ 200, non JSON ou forme
    inattendue : code 5 (comme fetch_sessions)."""
    sources = []
    page = 1
    sparams = {'page_size': cfg.page_size} if cfg.page_size > 0 else {}
    seen_pages = set()
    while page and page not in seen_pages:
        seen_pages.add(page)
        data = api_get(cfg, f"{cfg.query_sources}all/", params={**sparams, 'page': page}, step="lecture des sources")
        lp = list_page(data)
        if lp is None:
            print(f"Réponse inattendue (sources, page {page}) : {str(data)[:300]}", file=sys.stderr)
            sys.exit(5)
        sources += lp[0]
        page = lp[1]
    # une source créée ou supprimée pendant le parcours décale les pages : elle peut être lue deux
    # fois ; une seule occurrence par pk (sinon par slug ; ni l'un ni l'autre : gardée telle quelle)
    seen, unique = set(), []
    for src in sources:
        key = _source_key(src)
        if key is not None:
            if key in seen:
                continue
            seen.add(key)
        unique.append(src)
    return unique

def _source_key(src):
    """Identité d'une source dans une liste : pk (texte), sinon slug ; None si aucun des deux."""
    if not isinstance(src, dict):
        return None
    for field in ('pk', 'slug'):
        value = as_text(src.get(field))
        if value:
            return (field, value)
    return None

def _normalize_sync_status(data):
    """SyncStatus d'une source LDAP ou Kerberos → dict(running, status, last_ok, raw) ; None si ce n'est
    pas un objet. Authentik ≥ 2025.8 : is_running, last_successful_sync, last_sync_status ; avant :
    une liste `tasks` (la plus récente donne le statut, la plus récente réussie la dernière synchro)."""
    if not isinstance(data, dict):
        return None
    running = data.get('is_running') if isinstance(data.get('is_running'), bool) else None
    status, last_ok = as_text(data.get('last_sync_status')), as_text(data.get('last_successful_sync'))
    tasks = [t for t in data.get('tasks') or [] if isinstance(t, dict)] if isinstance(data.get('tasks'), list) else []
    if status is None and tasks:
        last = max(tasks, key=lambda t: _latest([t.get('finish_timestamp')]) or '')
        status = (as_text(last.get('status')) or '').lower().replace('successful', 'done') or None
        if last_ok is None:
            last_ok = _latest([t.get('finish_timestamp') for t in tasks if str(t.get('status', '')).lower().endswith('successful')]) or None
    return {'running': running, 'status': status, 'last_ok': last_ok, 'raw': data}

def source_sync_status(cfg, kind, slug):
    """Statut de synchro d'une source LDAP ou Kerberos : (statut normalisé, None) ou (None, motif) si la
    réponse est illisible (HTTP ≠ 200, non JSON, pas un objet). Erreur réseau : code 3."""
    r = api_request(cfg, 'GET', f"{cfg.query_sources}{kind}/{quote(slug, safe='')}/sync/status/", step="lecture du statut de synchro")
    data = None
    if r.status_code == 200:
        try:
            data = r.json()
        except ValueError:
            pass
    status = _normalize_sync_status(data)
    if status is None:
        return None, f"HTTP {r.status_code} {r.reason}" + ("" if r.status_code != 200 else " : réponse inattendue")
    return status, None

def _status_text(st):
    """Statut de synchro court : `en cours`, sinon le dernier statut, `-` si inconnu."""
    return 'en cours' if st['running'] else (st['status'] or '-')

def print_table(head, rows, numeric=()):
    """Tableau aligné : en-tête puis lignes, colonnes de largeur dynamique (largeur à l'écran : text_width),
    rien de tronqué. Les cellules sont affichées sans caractère de contrôle (safe_text). numeric : indices des
    colonnes de nombres, alignées à droite."""
    if not rows:
        return
    table = [tuple(safe_text(c) for c in r) for r in [head] + rows]
    widths = [max(text_width(r[i]) for r in table) for i in range(len(head))]
    for r in table:
        print('  '.join(pad_text(c, widths[i], right=i in numeric) for i, c in enumerate(r)).rstrip())

def list_sources(cfg, full=False):
    """Liste des sources : nom, slug, type, activée, synchronisable et, pour LDAP et Kerberos, statut de
    synchro (une requête sync/status par source synchronisable). Statut illisible : `?` et avertissement,
    la liste continue (erreur réseau : code 3, comme partout). full : le JSON des sources (avec leur
    statut) suit le tableau. Lecture seule."""
    sources = fetch_sources(cfg)
    rows, dump = [], []
    for src in sources:
        kind, label = source_kind(src)
        slug, enabled = as_text(src.get('slug')), src.get('enabled')
        status = None
        state, last = '-', '-'
        if kind in SYNC_KINDS:
            if slug is None or not SLUG_RE.fullmatch(slug):
                print(f"Avertissement : statut de synchro de {as_text(src.get('name')) or '?'} illisible (slug inattendu : {slug!r})", file=sys.stderr)
                state, last = '?', '?'
            else:
                status, why = source_sync_status(cfg, kind, slug)
                if status is None:
                    print(f"Avertissement : statut de synchro de {slug} illisible ({why})", file=sys.stderr)
                    state, last = '?', '?'
                else:
                    state, last = _status_text(status), (status['last_ok'] or '-')[:19]
        rows.append((as_text(src.get('name')) or '-', slug or '-', label, 'oui' if enabled is True else 'non' if enabled is False else '?',
                     'oui' if kind in SYNC_KINDS else 'non', state, last))
        dump.append({'source': src, 'sync_status': status['raw'] if status else None})
    print_table(('NOM', 'SLUG', 'TYPE', 'ACTIVÉE', 'SYNCHRONISABLE', 'STATUT', 'DERNIÈRE SYNCHRO RÉUSSIE'), rows)
    if full:
        print(json.dumps(dump, indent=2))

def _schedule_matches(sched, kind, pk):
    """Vrai si la planification est celle de la source (kind, pk) : app, modèle et identifiant de l'objet
    lié lus DANS la planification elle-même. Un serveur qui ignore un filtre renvoie des planifications
    d'autres objets : seule cette vérification décide de ce qui peut être envoyé."""
    return (isinstance(sched, dict)
            and as_text(sched.get('rel_obj_app_label')) == f"authentik_sources_{kind}"
            and as_text(sched.get('rel_obj_model')) == f"{kind}source"
            and sched.get('rel_obj_id') is not None and pk is not None
            and str(sched.get('rel_obj_id')).lower() == str(pk).lower())

def source_schedules(cfg, kind, pk):
    """Planifications (`tasks/schedules/`) de la source (kind, pk) : (liste, None), ou (None, 'old') si
    le point d'accès n'existe pas (Authentik < 2025.8), ou (None, motif) si illisible. Filtre envoyé au
    serveur (rel_obj_*) PUIS vérifié ici sur chaque planification (voir _schedule_matches) ; un filtre
    refusé (HTTP 400) : relecture sans filtre, toujours vérifiée. Toutes les pages sont lues."""
    filters = {'rel_obj_content_type__app_label': f"authentik_sources_{kind}",
               'rel_obj_content_type__model': f"{kind}source", 'rel_obj_id': pk}
    sparams = {'page_size': cfg.page_size} if cfg.page_size > 0 else {}
    for params in (filters, {}):
        found, page, tried = [], 1, set()
        retry = False
        while page and page not in tried:
            tried.add(page)
            r = api_request(cfg, 'GET', cfg.query_schedules, params={**params, **sparams, 'page': page}, step="lecture des planifications")
            if r.status_code == 404:
                if page > 1:   # « page invalide » : les planifications ont changé pendant la lecture, ce n'est pas l'ancienne version
                    return None, f"HTTP 404 {r.reason} (page {page})"
                return None, 'old'
            if r.status_code == 400 and params and page == 1:
                retry = True
                break
            data = None
            if r.status_code == 200:
                try:
                    data = r.json()
                except ValueError:
                    pass
            if isinstance(data, list):
                data = {'results': data}
            lp = list_page(data)
            if lp is None:
                return None, f"HTTP {r.status_code} {r.reason}" + ("" if r.status_code != 200 else " : réponse inattendue")
            found += lp[0]
            page = lp[1]
        if not retry:
            return [s for s in found if _schedule_matches(s, kind, pk)], None
    return None, 'HTTP 400'

def _schedule_label(sched):
    """`actor_name` (sinon identifiant) de la planification, avec sa description."""
    name = as_text(sched.get('actor_name')) or as_text(sched.get('identifier')) or as_text(sched.get('id')) or '?'
    desc = as_text(sched.get('description'))
    return f"{name} ({desc})" if desc else name

def _is_sync_schedule(sched):
    """Vrai si l'acteur de la planification est une synchro : `actor_name` se terminant par `_sync`
    (Authentik ≥ 2025.8 : `authentik.sources.ldap.tasks.ldap_sync`, `…kerberos.tasks.kerberos_sync`).
    Les autres planifications de la source (`…_connectivity_check`…) ne sont pas la synchro : jamais envoyées."""
    name = as_text(sched.get('actor_name'))
    return name is not None and name.endswith(SYNC_ACTOR_SUFFIX)

def sync_sources(cfg, slugs, all_sources=False, wait=False, timeout=600):
    """Déclenche la synchro des sources LDAP / Kerberos données (slug) et, avec all_sources, de toutes
    celles qui sont activées. Il n'existe pas de point d'accès « sync » : une synchro est la planification
    de la source (`tasks/schedules/<id>/send/`, Authentik ≥ 2025.8), envoyée par POST. Déroulement :
    1. lectures seules : sources, statut actuel et planifications de chacune (vérifiées, voir
       _schedule_matches ; seules celles dont l'actor_name se termine par `_sync` sont retenues, une
       planification en pause est retenue et signalée) ; le plan est affiché. Une source donnée par slug
       mais désactivée est refusée (rien envoyé), comme --all l'ignore ;
    2. aucune confirmation (une synchro est sans danger ; `sources` permet de voir avant) : le plan affiché
       est envoyé tel quel ;
    3. pour chaque source : statut de référence relu juste avant le POST (voir _wait_sources), puis POST
       de chaque planification (jamais rejoué) ; sans wait : statut courant de chaque source ; avec
       wait : statut relu toutes les WAIT_INTERVAL s jusqu'à la fin de la synchro, `timeout` secondes au plus.
    Rend le nombre de sources en échec (inconnue, sans synchro, sans planification, envoi refusé, fin en
    erreur, délai dépassé). Ctrl-C (code 1) et erreur réseau (code 3) : état de ce qui est
    parti et de ce qui ne l'est pas."""
    failed = 0
    phase = 'plan'        # 'plan' (rien envoyé), 'envoi' (POST en cours), 'attente' (envoyé, suivi en cours)
    plan, sent, handled, inflight = [], [], [], None   # sent : synchro demandée sans échec ; handled : sources dont l'envoi est fini
    def stop_notice():
        names = [p['slug'] for p in plan]
        if phase == 'plan':
            print("Rien n'a été envoyé.", file=sys.stderr)
            return
        if phase == 'envoi':
            if inflight:
                print(f"{inflight[0]} : état incertain pour {inflight[1]} (l'envoi a pu être appliqué) ; vérifier par `authentik-ctl sources` ou relancer `{rerun_command(cfg, 'sync-source', [inflight[0]])}`", file=sys.stderr)
            if sent:
                print(f"Synchro demandée : {' '.join(sent)}", file=sys.stderr)
            left = [n for n in names if n not in handled and not (inflight and n == inflight[0])]
            if left:
                print(f"Non traitées : {' '.join(left)}", file=sys.stderr)
        else:
            print(f"Synchro demandée : {' '.join(sent)} ; suivi interrompu, voir `authentik-ctl sources`", file=sys.stderr)
    try:
        warn_not_superuser(cfg, consequence="le déclenchement d'une synchro peut être refusé (HTTP 403)")
        sources = fetch_sources(cfg)
        by_slug = {}
        for src in sources:
            by_slug.setdefault(as_text(src.get('slug')), src)
        targets = []
        def add(src):
            key = _source_key(src)   # par pk (sinon slug), pas par identité d'objet : une même source lue deux fois n'est traitée qu'une fois
            if not any(t is src or (key is not None and _source_key(t) == key) for t in targets):
                targets.append(src)
        for slug in dict.fromkeys(slugs):
            src = by_slug.get(slug)
            if src is None:
                print(f"{slug} : source inconnue (voir `authentik-ctl sources`)", file=sys.stderr)
                failed += 1
                continue
            kind, label = source_kind(src)
            if kind not in SYNC_KINDS:
                why = NO_SYNC_WHY.get(kind) or ('les comptes sont mis à jour à la connexion' if kind else 'type de source sans synchronisation connue')
                print(f"{slug} : type {label}, pas de synchronisation ({why})", file=sys.stderr)
                failed += 1
                continue
            if src.get('enabled') is not True:   # même règle que --all : une source désactivée n'est pas synchronisée par Authentik
                print(f"{slug} : source {'désactivée' if src.get('enabled') is False else 'à activation inconnue'} : Authentik ne synchronise pas une source désactivée, rien n'est envoyé", file=sys.stderr)
                failed += 1
                continue
            add(src)
        if all_sources:
            for src in sources:
                kind, _ = source_kind(src)
                if kind not in SYNC_KINDS:
                    continue
                if src.get('enabled') is not True:
                    print(f"{as_text(src.get('slug')) or '?'} : désactivée (ou activation inconnue), ignorée (--all)")
                    continue
                add(src)
        for src in targets:
            kind, label = source_kind(src)
            slug, pk = as_text(src.get('slug')), as_text(src.get('pk'))
            if slug is None or not SLUG_RE.fullmatch(slug) or not pk:
                print(f"{slug or as_text(src.get('name')) or '?'} : source illisible (slug ou pk inattendu), ignorée", file=sys.stderr)
                failed += 1
                continue
            scheds, why = source_schedules(cfg, kind, pk)
            if why == 'old':
                print("sync-source : déclenchement non pris en charge par cette version d'Authentik (< 2025.8)", file=sys.stderr)
                return failed + 1
            if scheds is None:
                print(f"{slug} : planifications illisibles ({why})", file=sys.stderr)
                failed += 1
                continue
            scheds = [s for s in scheds if _schedule_matches(s, kind, pk)]   # même contrôle que ci-dessus : seul ce qui est à la source part
            syncs = [s for s in scheds if _is_sync_schedule(s)]   # la synchro seule : pas le contrôle de connectivité ni une autre planification
            ok = []
            for s in syncs:
                sid = as_text(s.get('id'))
                if sid is None or not SLUG_RE.fullmatch(sid):
                    print(f"{slug} : planification {_schedule_label(s)} sans identifiant lisible, ignorée", file=sys.stderr)
                else:
                    ok.append(s)
            if not ok:
                if scheds and not syncs:
                    print(f"{slug} : aucune planification de synchro (actor_name se terminant par {SYNC_ACTOR_SUFFIX}) ; planifications trouvées : "
                          + ' ; '.join(_schedule_label(s) for s in scheds) + " ; rien n'est envoyé", file=sys.stderr)
                elif not scheds:
                    print(f"{slug} : aucune planification trouvée (rien à déclencher)", file=sys.stderr)
                else:
                    print(f"{slug} : aucune planification de synchro exploitable (rien à déclencher)", file=sys.stderr)
                failed += 1
                continue
            base, whyb = source_sync_status(cfg, kind, slug)
            if base is None:
                print(f"Avertissement : statut de synchro de {slug} illisible ({whyb})", file=sys.stderr)
            plan.append({'slug': slug, 'kind': kind, 'label': label, 'scheds': ok, 'base': base})
        if not plan:
            if not failed and not targets:
                print("Aucune source synchronisable à traiter : rien à faire.")
            return failed
        for p in plan:
            st = p['base']
            now = 'statut illisible' if st is None else f"statut : {_status_text(st)} ; dernière synchro réussie : {st['last_ok'] or '-'}"
            print(f"{p['slug']} ({p['label']}) : {now}")
            if st is not None and st['running']:
                print("  synchro déjà en cours : la demande peut être ignorée par Authentik (une seule synchro à la fois)")
            for s in p['scheds']:
                print(f"  planification {_schedule_label(s)}{PAUSED_NOTE if s.get('paused') is True else ''}")
        phase = 'envoi'
        results = []   # sources dont l'envoi est complet
        for p in plan:
            bad = False
            # statut de référence relu ICI, juste avant le POST (le plan peut dater de plusieurs minutes si on
            # attendait la réponse) : seul ce qui change APRÈS cette lecture peut être le résultat de la demande
            base, whyb = source_sync_status(cfg, p['kind'], p['slug'])
            p['base'] = base
            p['busy'] = base is not None and bool(base['running'])
            if base is None:
                print(f"Avertissement : statut de synchro de {p['slug']} illisible avant l'envoi ({whyb}) : avec --wait, la fin ne sera reconnue que si la synchro est vue en cours", file=sys.stderr)
            elif p['busy']:
                print(f"{p['slug']} : une synchro est déjà en cours : la demande peut être ignorée par Authentik (une seule synchro à la fois) ; le résultat qui sera suivi est celui de la synchro en cours, pas forcément celui de la demande")
            for s in p['scheds']:
                inflight = (p['slug'], _schedule_label(s))
                r, neterr = api_try(cfg, 'POST', f"{cfg.query_schedules}{as_text(s.get('id'))}/send/")
                if r is None:
                    _network_error(cfg, neterr, f"envoi de la synchro de {p['slug']}")   # code 3 ; stop_notice dit l'état incertain
                inflight = None
                if r.status_code in (200, 202, 204):
                    print(f"{p['slug']} : {_schedule_label(s)} envoyée{' (planification en pause, lancée quand même)' if s.get('paused') is True else ''}")
                elif r.status_code == 404:
                    print(f"{p['slug']} : planification {_schedule_label(s)} introuvable (supprimée entre-temps) : non envoyée", file=sys.stderr)
                    bad = True
                else:
                    print(f"{p['slug']} : envoi refusé pour {_schedule_label(s)} : HTTP {r.status_code} {r.reason} : {r.text[:300]}", file=sys.stderr)
                    bad = True
            if bad:
                failed += 1
            handled.append(p['slug'])
            if not bad:
                results.append(p)
                sent.append(p['slug'])
        phase = 'attente'
        if not wait:
            for p in results:
                st, whyb = source_sync_status(cfg, p['kind'], p['slug'])
                tail = f"statut : {_status_text(st)} ; dernière synchro réussie : {st['last_ok'] or '-'}" if st else f"statut illisible ({whyb})"
                busy = " ; une synchro était déjà en cours à l'envoi : la demande a pu être ignorée" if p.get('busy') else ''
                print(f"{p['slug']} : synchro demandée ({tail}){busy}")
            return failed
        failed += _wait_sources(cfg, results, timeout)
        return failed
    except KeyboardInterrupt:
        print("\nInterrompu.", file=sys.stderr)
        stop_notice()
        sys.exit(1)
    except SystemExit as e:
        if e.code in (3, 5):   # erreur réseau (_network_error) ou réponse en erreur (api_get), le message est déjà affiché
            stop_notice()
        raise

def _wait_sources(cfg, plan, timeout):
    """Attend la fin de la synchro de chaque source du plan (statut relu toutes les WAIT_INTERVAL s) :
    terminée quand elle n'est plus en cours ET que le statut ou la dernière synchro réussie ont changé
    par rapport au statut de référence (ou qu'on l'a vue en cours : une nouvelle erreur identique à la
    précédente ne change rien). Le statut de référence (p['base']) est lu juste AVANT le POST : une fin
    de synchro antérieure à l'envoi (cron, autre administrateur) ne peut donc pas passer pour le résultat
    de la demande. Si une synchro tournait déjà à ce moment (p['busy']), la demande a pu être ignorée
    (verrou pris) : la fin de la synchro en cours est rapportée comme telle, pas comme le résultat de la
    demande. Rend le nombre de sources en échec (fin en erreur, statut illisible, délai dépassé)."""
    pending = {p['slug']: {'p': p, 'seen': False, 'bad': 0} for p in plan}
    failed = 0
    deadline = time.monotonic() + timeout
    while pending:
        for slug in list(pending):
            w = pending[slug]
            st, why = source_sync_status(cfg, w['p']['kind'], slug)
            if st is None:
                w['bad'] += 1
                if w['bad'] >= 3:
                    print(f"{slug} : statut de synchro illisible ({why}), suivi abandonné", file=sys.stderr)
                    failed += 1
                    del pending[slug]
                continue
            w['bad'] = 0
            if st['running'] or st['status'] in SYNC_RUNNING:
                w['seen'] = True
                continue
            base = w['p']['base']
            changed = base is not None and (st['last_ok'] != base['last_ok'] or st['status'] != base['status'])
            if changed or w['seen']:
                if w['p'].get('busy'):   # une synchro tournait déjà à l'envoi : sa fin n'est pas forcément le résultat de la demande
                    print(f"{slug} : la synchro déjà en cours à l'envoi est terminée : {st['status'] or '-'} (dernière synchro réussie : {st['last_ok'] or '-'}) ; la demande envoyée a pu être ignorée, relancer si une nouvelle synchro est nécessaire")
                else:
                    print(f"{slug} : synchro terminée : {st['status'] or '-'} (dernière synchro réussie : {st['last_ok'] or '-'})")
                if st['status'] in SYNC_FAILED:
                    failed += 1
                del pending[slug]
        if not pending:
            break
        left = deadline - time.monotonic()
        if left <= 0:
            for slug in pending:
                print(f"{slug} : délai dépassé ({timeout:g} s) : synchro non terminée ou sans changement de statut ; suivre par `authentik-ctl sources`", file=sys.stderr)
                failed += 1
            break
        time.sleep(min(WAIT_INTERVAL, left))
    return failed

# 📜 Événements

def event_params(cfg, flt):
    """Préfiltrage côté serveur : seulement des filtres dont le résultat contient
    toujours celui du filtrage local (qui reste appliqué). Paramètre inconnu d'une
    version d'Authentik = ignoré par le serveur, donc sans risque.
     - action    : icontains (≥ 2024.2) ⊇ égalité locale ; une seule valeur -a
     - client_ip : égalité ; une seule --ip, IP valide et sans zone `%` (sinon erreur SQL inet)
     - ordering  : -created (déjà le défaut) → arrêt anticipé sur --date-min
    Non envoyés : username (sensible à la casse côté serveur), brand_name (nom
    complet, local = suffixe), id (search = langage de requête selon version)."""
    params = {'ordering': '-created'}
    if cfg.page_size > 0:
        params['page_size'] = cfg.page_size
    if flt.actions and len(flt.actions) == 1:
        params['action'] = flt.actions[0]
    if flt.ip_raw and len(flt.ip_raw) == 1 and '%' not in flt.ip_raw[0]:
        # adresse à zone (fe80::1%eth0) : acceptée par ipaddress (Python ≥ 3.9) mais refusée par la
        # colonne inet du serveur (erreur HTTP) : filtrage local seul
        try:
            ipaddress.ip_address(flt.ip_raw[0])
            params['client_ip'] = flt.ip_raw[0]
        except ValueError:
            pass
    return params

def event_brand(event):
    """brand affiché : "Brand authentik.santeol.com" → "authentik.santeol.com", "Default brand" → "Default"."""
    b=event.get('brand')
    brand=as_text(b.get('name') if isinstance(b, dict) else None) or 'None'
    if brand=="Default brand":
        brand="Default"
    elif ' ' in brand:
        brand=brand.split(' ',1)[1]
    return brand

def raw_line(event, username, brand, client_ip, action, geo=False):
    """Ligne d'affichage brute d'un événement. geo : ajoute en fin de ligne, après une tabulation,
    la localisation de l'événement (rien si elle est inconnue : la ligne reste celle d'avant)."""
    outPost=newGet(event,"context,outpost,instance,name") or ''
    There=newGet(event,'context,authorized_application,name') or ''
    what=f'{There}\\{outPost}\\{action}'
    whatd=f"{what[:20]:20}"
    affna=f"{username}({newGet(event,'context,auth_method_args,source,name') or ''})"
    line = f"{brand[:15]:15} {affna[:20]:20}\t{client_ip[:15]:15}({whatd})\t{event.get('created')}\t({event.get('pk','')})"
    where = event_geo(event) if geo else ''
    return f"{line}\t{where}" if where else line

def parse_created(value):
    """Horodatage d'Authentik (`2026-12-15T10:02:03.123456Z`, `+00:00`…) → datetime avec
    fuseau ; None si absent ou illisible. Fraction de seconde de longueur quelconque."""
    if not isinstance(value, str):
        return None
    m = re.match(r'^(\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2})(\.\d+)?(Z|z|[+-]\d{2}:?\d{2})?$', value.strip())
    if not m:
        return None
    base, frac, tz = m.groups()
    frac = (frac or '.0')[1:7].ljust(6, '0')
    if not tz or tz in ('Z', 'z'):
        tz = '+00:00'
    elif ':' not in tz:
        tz = f'{tz[:3]}:{tz[3:]}'
    try:
        return datetime.fromisoformat(f'{base.replace(" ", "T")}.{frac}{tz}')
    except ValueError:
        return None

def attempted_name(event):
    """Nom d'un login_failed tel que le montre `--failed` : le nom saisi (context.username), sinon
    le nom de l'utilisateur de l'événement ; texte tel quel (casse comprise), None si aucun des deux."""
    return as_text(newGet(event,'context,username') or newGet(event,'user,username'))

def event_fields(event, attempted=False):
    """(username en minuscules ou 'None', brand affiché, client_ip ou 'None', action) d'un événement.
    attempted : nom saisi (context.username) d'abord — un login_failed sur un nom inconnu,
    et tout login_failed en 2024.2, porte dans `user` l'utilisateur anonyme de la requête."""
    client_ip=as_text(event.get('client_ip','None'))
    if client_ip == None:
        client_ip='None'
    username=attempted_name(event) if attempted else as_text(newGet(event,'user,username'))
    if username == None:
        username= 'None'
    else:
        username=username.lower()
    return username, event_brand(event), client_ip, as_text(event.get('action')) or ''

def event_selected(flt, event, username, brand, client_ip, action):
    """Vrai si l'événement passe les filtres locaux flt (dont l'exclusion nouseractip)."""
    if flt.excludes and f'{username}:{action}:{client_ip}'.lower() in flt.excludes:
        return False
    if flt.actions and not action.lower() in flt.actions:
        return False
    if flt.noactions and action.lower() in flt.noactions:
        return False
    if flt.brands and not brand.lower() in flt.brands:
        return False
    if flt.nobrands and brand.lower() in flt.nobrands:
        return False
    if flt.ips and not ip_key(client_ip) in flt.ips:
        return False
    if flt.noips and ip_key(client_ip) in flt.noips:
        return False
    if flt.ids and not event.get('pk','') in flt.ids:
        return False
    if flt.usernames and not username.lower() in flt.usernames:
        return False
    if flt.nousernames and username.lower() in flt.nousernames:
        return False
    email=(as_text(newGet(event,'user,email')) or '').lower()
    if flt.emails and not email in flt.emails:
        return False
    if flt.noemails and email in flt.noemails:
        return False
    return True

def event_hidden(cfg, username, brand):
    """Vrai si la clé hideuser masque cet utilisateur sur ce brand (`utilisateur%brand`, sans casse)."""
    return f'{username}%{brand}'.lower() in cfg.hideuser

# 🪪 Compte d'un échec de connexion (-e/-E sur les login_failed)
#
# Un login_failed porte le nom SAISI (context.username), pas le compte ni son email. Quand -e ou -E est
# donné, ce nom est rattaché à un compte Authentik et l'échec est filtré comme une réussie de ce compte :
# event_selected reçoit un `user` synthétique {username, email, pk} (un seul prédicat pour les deux).
# Règle de rattachement (celle de l'étape d'identification d'Authentik, qui cherche l'utilisateur sans
# casse par nom, et par email si l'étape l'autorise ; code non disponible ici, voir README) :
#  1. un compte dont le username est EXACTEMENT le nom saisi (casse comprise) ;
#  2. sinon un compte dont le username est le nom saisi sans casse ;
#  3. sinon, si le nom saisi contient `@`, un compte dont l'email est le nom saisi, sans casse.
# Le premier niveau qui a des correspondances décide : une seule = ce compte ; plusieurs = ambigu, aucun
# compte (prudence : pas d'email deviné). Aucun compte = nom inconnu : l'échec est vu sans email (-e
# l'écarte, -E le garde).

def _account_match(name, users):
    """(trouvé, compte) : les comptes de `users` qui correspondent au nom saisi, au premier niveau (voir
    plus haut) qui en a ; compte = None si plusieurs comptes différents correspondent à ce niveau."""
    low = name.lower()
    levels = [lambda u: as_text(u.get('username')) == name,
              lambda u: (as_text(u.get('username')) or '').lower() == low]
    if '@' in name:
        levels.append(lambda u: (as_text(u.get('email')) or '').lower() == low)
    for level in levels:
        found = {}
        for u in users:
            if level(u):
                found[repr((u.get('pk'), u.get('username')))] = u
        if found:
            return True, (next(iter(found.values())) if len(found) == 1 else None)
    return False, None

class AttemptedAccounts:
    """Rattache le nom saisi d'un login_failed à un compte, pour -e/-E (voir plus haut). Rien n'est lu
    avant le premier échec qui en a besoin (qui passe tous les autres filtres) : sans -e/-E, aucune
    instance, aucune requête. Les noms sont résolus par lots, à mesure que les pages d'événements arrivent
    (le flux est filtré en ligne et -n compte les lignes retenues : on ne sait pas d'avance quels noms
    serviront) : le lot est le nom demandé et ceux des échecs suivants de la même page, au plus
    max(8, lignes restantes à afficher) noms nouveaux. Annuaire : si la liste des utilisateurs est petite
    (count ≤ max(200, 4 × noms demandés)), elle est lue en entier une fois et tout se résout sans autre
    requête ; sinon, par nom, `users/?username=` (égalité), puis `?search=` (sans casse, toutes pages), puis
    `?email=` pour un nom avec `@`, 8 noms à la fois."""
    def __init__(self, cfg, flt, hide=True, unresolved="noms saisis des échecs de connexion vus sans email (-e/-E)"):
        self.cfg = cfg
        self.hide = hide
        self.unresolved = unresolved   # fin de l'avertissement « comptes illisibles » : ce que l'appelant fait sans comptes
        self.pre = copy.copy(flt)   # tous les filtres SAUF l'email : écarte d'avance les échecs sans intérêt
        self.pre.emails = self.pre.noemails = None
        self.known = {}       # nom saisi (casse comprise) → utilisateur synthétique, ou None
        self.names = set()    # noms saisis demandés jusqu'ici
        self.listing = True   # False : liste inutilisable, lectures par nom
        self.probe = None     # (count, (résultats, page suivante)) de la 1re page de la liste
        self.index = None     # annuaire lu en entier : {texte en minuscules: [comptes]} (usernames et emails)
        self.denied = False   # le serveur refuse le jeton (401/403) : plus aucune requête
        self.warned = False
        self.unreadable = set()   # noms saisis dont la résolution a échoué (liste refusée ou illisible) : rendus « sans compte » à tort (lu par `user`)

    def _candidate(self, event):
        """Nom saisi de l'événement s'il s'agit d'un login_failed qui passe tous les filtres sauf l'email
        (et hideuser) ; sinon None (l'événement sera écarté de toute façon, ou n'a pas de nom)."""
        if (as_text(event.get('action')) or '').lower() != 'login_failed':
            return None
        name = attempted_name(event)
        if name is None:
            return None
        username, brand, client_ip, action = event_fields(event, attempted=True)
        if not event_selected(self.pre, {**event, 'user': None}, username, brand, client_ip, action):
            return None
        if self.hide and event_hidden(self.cfg, username, brand):
            return None
        return name

    def user_of(self, events, i, remaining=None):
        """`user` synthétique de l'échec events[i] pour event_selected : {username, email, pk} du compte
        du nom saisi, None si inconnu (sans email). remaining : lignes qu'il reste à afficher (None = sans
        limite) : borne le lot de noms lus d'avance parmi les échecs suivants de la page."""
        name = self._candidate(events[i])
        if name is None:
            return None
        if name not in self.known:
            ahead = None if remaining is None else max(PREFETCH_WORKERS, remaining)
            batch, seen = [name], {name}
            for event in events[i + 1:]:
                if ahead is not None and len(batch) >= ahead:
                    break
                other = self._candidate(event)
                if other is not None and other not in self.known and other not in seen:
                    batch.append(other)
                    seen.add(other)
            self._resolve(batch)
        return self.known[name]

    def _refused(self, status):
        """Avertissement unique : comptes illisibles (401/403 : droits du jeton ; plus aucune requête)."""
        if status in (401, 403):
            self.denied = True
        if not self.warned:
            self.warned = True
            why = "droits du jeton ?" if status in (401, 403) else f"HTTP {status}, réponse inattendue"
            print(f"Avertissement : comptes illisibles via {self.cfg.query_users} ({why}), {self.unresolved}", file=sys.stderr)

    @staticmethod
    def _synthetic(user):
        if user is None:
            return None
        return {'username': user.get('username'), 'email': user.get('email'), 'pk': user.get('pk')}

    def _page(self, params, page):
        """(résultats, page suivante, None, count) d'une page de la liste des utilisateurs, ou (None, 0,
        statut, None) si HTTP ≠ 200 ou réponse inattendue. Erreur réseau : levée telle quelle (aussi dans un fil)."""
        sparams = {'page_size': self.cfg.page_size} if self.cfg.page_size > 0 else {}
        r = _http(self.cfg, 'GET', f"{self.cfg.url}{self.cfg.query_users}", params={**params, **sparams, 'include_groups': 'false', 'page': page},
                  headers=self.cfg.headers, timeout=self.cfg.timeout)
        data = None
        if r.status_code == 200:
            try:
                data = r.json()
            except ValueError:
                pass
        lp = list_page(data)
        if lp is None:
            return None, 0, r.status_code, None
        count = data['pagination'].get('count') if isinstance(data.get('pagination'), dict) else None
        return lp[0], lp[1], None, count

    def _pages(self, params):
        """(comptes, None) de toutes les pages d'une requête, ou (None, statut)."""
        users, page, tried = [], 1, set()
        while page and page not in tried:
            tried.add(page)
            results, page, bad, _ = self._page(params, page)
            if results is None:
                return None, bad
            users += results
        return users, None

    def _lookup(self, name):
        """(compte ou None, statut ou None) du nom saisi, par requêtes ciblées (voir la classe). Appelé
        dans un fil : aucun sys.exit, aucune sortie."""
        steps = [{'username': name}, {'search': name}] + ([{'email': name}] if '@' in name else [])
        for params in steps:
            users, bad = self._pages(params)
            if users is None:
                return None, bad
            found, user = _account_match(name, users)
            if found:
                return user, None
        return None, None

    def _read_directory(self):
        """Lit l'annuaire en entier si sa liste est petite (voir la classe) : self.index. Liste refusée
        (401/403 : avertissement, plus de requête), illisible ou trop grande : self.index reste None (lectures
        par nom) ; trop grande « pour l'instant » seulement : la décision est refaite quand les noms augmentent."""
        cfg = self.cfg
        if self.probe is None:
            try:
                results, nxt, bad, count = self._page({}, 1)
            except requests.RequestException as e:
                _network_error(cfg, e, "résolution des noms saisis")
            if results is None:
                self.listing = False
                if bad in (401, 403):
                    self._refused(bad)   # même point d'accès que les lectures par nom : refusées aussi
                return
            if not isinstance(count, int) or isinstance(count, bool):
                self.listing = False
                return
            self.probe = (count, (results, nxt))
        count, (users, page) = self.probe
        if count > max(PREFETCH_DIRECTORY_FLOOR, 4 * len(self.names)):
            return
        users, tried = list(users), {1}
        while page and page not in tried:
            tried.add(page)
            try:
                results, page, bad, _ = self._page({}, page)
            except requests.RequestException as e:
                _network_error(cfg, e, "résolution des noms saisis")
            if results is None:   # annuaire incomplet : inutilisable, lectures par nom
                self.listing = False
                return
            users += results
        index = {}
        for u in users:
            for key in {(as_text(u.get('username')) or '').lower(), (as_text(u.get('email')) or '').lower()} - {''}:
                index.setdefault(key, []).append(u)
        self.index = index

    def _resolve(self, names):
        """Remplit self.known pour ces noms (un lot)."""
        self.names.update(names)
        with _sigpipe_ignored():   # processus entier : les fils n'y touchent pas (voir _http)
            if self.index is None and self.listing and not self.denied:
                self._read_directory()
            if self.denied:
                for name in names:
                    self.known[name] = None
                self.unreadable.update(names)
                return
            if self.index is not None:
                for name in names:
                    self.known[name] = self._synthetic(_account_match(name, self.index.get(name.lower(), []))[1])
                return
            for name, (res, err) in zip(names, _parallel_results(self._lookup, names, PREFETCH_WORKERS)):
                if isinstance(err, requests.RequestException):
                    _network_error(self.cfg, err, "résolution des noms saisis")
                if err is not None:
                    raise err
                user, bad = res
                if bad is not None:
                    self._refused(bad)
                    self.unreadable.add(name)
                self.known[name] = self._synthetic(user)

def failed_view(accounts, events, i, remaining=None):
    """L'événement login_failed events[i] tel que event_selected doit le voir : sans utilisateur (donc
    sans email : -e l'écarte, -E le garde), ou, quand -e/-E sont donnés (accounts : AttemptedAccounts),
    avec le compte du nom saisi (voir plus haut)."""
    return {**events[i], 'user': accounts.user_of(events, i, remaining) if accounts else None}

def fetch_event_page(cfg, params, page):
    """(événements, page suivante ou 0) d'une page d'événements ; forme inattendue : code 5."""
    data = api_get(cfg, cfg.query_event, params={**params, 'page': page}, step="lecture des événements")
    lp = list_page(data)
    if lp is None:
        print(f"Réponse inattendue (événements, page {page}) : {str(data)[:300]}", file=sys.stderr)
        sys.exit(5)
    return lp

def already_seen(seen, event):
    """Vrai si un événement de même pk a déjà été lu (pages décalées par un événement créé
    pendant le parcours) ; sinon le mémorise. Sans pk : jamais dédoublonné."""
    pk = event.get('pk')
    if pk is None:
        return False
    key = str(pk)
    if key in seen:
        return True
    seen.add(key)
    return False

def created_day(event):
    """Jour (datetime à minuit) des 10 premiers caractères de `created` (espaces autour retirés,
    comme parse_created), None si absent ou illisible."""
    created = event.get('created')
    if not isinstance(created, str):
        return None
    try:
        return datetime.strptime(created.strip()[:10], "%Y-%m-%d")
    except ValueError:
        return None

def list_events(cfg, flt, limit, date_min=None, date_max=None, full=False, hide=True, render=raw_line,
                since=None, until=None, params=None, attempted=False, accounts=None):
    """Parcourt les événements (pages, tri -created), filtre localement, affiche
    `render(event, username, brand, client_ip, action)` pour chacun (limite 0 = aucune ;
    hide : applique la clé hideuser ; date_min/date_max : datetime UTC, bornes incluses, sur
    la date ; since/until : datetime avec fuseau, bornes incluses, sur l'instant ;
    params : préfiltrage serveur, par défaut event_params(cfg, flt) ; accounts : AttemptedAccounts,
    pour que -e/-E voient l'email du compte du nom saisi d'un login_failed (sinon l'événement est
    filtré tel qu'il est : mode brut)."""
    if params is None:
        params = event_params(cfg, flt)
    # bornes comparées à la seconde (created tronqué), comme last
    since = since.replace(microsecond=0) if since else None
    until = until.replace(microsecond=0) if until else None
    page=1
    shown=0       # lignes affichées
    done=False    # limite atteinte ou date_min/since dépassée
    seen=set()    # pk déjà lus (un événement relu sur la page suivante est ignoré)
    while not done:
        events, next_page = fetch_event_page(cfg, params, page)

        # 🔍 Filtrage
        for i, event in enumerate(events):
            if already_seen(seen, event):
                continue
            if date_min or date_max:
                event_date = created_day(event)
                if event_date is None:
                    continue
                # tri -created : tous les suivants sont plus anciens → fin
                if date_min and event_date < date_min:
                    done=True
                    break
                if date_max and event_date > date_max:
                    continue
            if since or until:
                created = parse_created(event.get("created"))
                if created is None:
                    continue
                created = created.replace(microsecond=0)
                if since and created < since:
                    done=True
                    break
                if until and created > until:
                    continue

            username, brand, client_ip, action = event_fields(event, attempted)
            view = failed_view(accounts, events, i, limit - shown if limit else None) if accounts and action.lower() == 'login_failed' else event
            if not event_selected(flt, view, username, brand, client_ip, action):
                continue

            if hide and event_hidden(cfg, username, brand):
                continue
            # 🖨️ Affichage des logs
            print(render(event, username, brand, client_ip, action))
            if full:
                print(json.dumps(event, indent=2))
            shown+=1
            if limit and shown >= limit:   # arrêt dès la N-ième ligne : aucune lecture de plus
                done=True
                break

        if next_page and not done:
            page=next_page
        else:
            break

# 🔎 Recherche de comptes (`users`) et fiche d'un compte (`user`)
#
# Lecture seule. `hideuser` n'est appliqué à aucune des deux : ce sont des recherches explicites, un compte
# masqué par hideuser doit pouvoir être retrouvé (comme `session`, `revoke-user`… : cible explicite).
# L'API est celle d'Authentik 2025.8+ d'après son schéma, non vérifiée sur une instance réelle : `users/?search=`
# (recherche sans casse, SANS pliage des accents, dans username, name, email… : search_users lit donc
# l'annuaire en entier quand il est petit et fait toute la comparaison localement), `sources/user_connections/
# all/?user=<pk>` (sources liées), `events/events/?username=<login>`.
#
# Toute valeur venue du serveur est affichée par safe_text (caractères de contrôle échappés) : un nom de compte
# modifiable par son titulaire ne doit ni fabriquer de fausses lignes ni envoyer de séquences au terminal.
# Le JSON de -f n'est pas touché (json.dumps échappe déjà).

USER_EVENTS_DEFAULT = 10     # événements montrés par défaut dans la fiche d'un compte (-n)
USER_EVENTS_MAX_PAGES = 20   # pages lues au plus par flux d'événements d'un compte : un compte sans événement ne fait pas lire tout l'historique
USER_SOURCES_MAX_PAGES = 3   # pages lues au plus pour les sources liées (un serveur qui ignorerait le filtre `user`)
USERS_SCAN_MAX = 5000        # `users` : l'annuaire est lu en entier (comparaison locale, accents pliés) jusqu'à ce nombre de comptes

def parse_account_arg(value):
    """Argument qui désigne un compte (`user`, `revoke-user`, `disable-user`, `enable-user`) : refuse un texte qui
    n'est pas de l'UTF-8 valide (octets illisibles de la ligne de commande : erreur argparse, code 2, au lieu
    d'une trace Python à l'envoi de la requête). Toute autre valeur est rendue telle quelle."""
    if not utf8_encodable(value):
        raise argparse.ArgumentTypeError(f"argument qui n'est pas de l'UTF-8 valide refusé : {value!r}")
    return value

def parse_search_text(value):
    """Texte de `users` : refuse un texte non UTF-8, un texte vide ou fait d'espaces (il listerait tous les
    comptes) et un texte fait de seuls guillemets (le serveur ne peut pas les chercher : voir _search_term)."""
    parse_account_arg(value)
    if not fold_text(value).strip():   # aussi un texte fait de seuls signes diacritiques : sous-chaîne vide après pliage
        raise argparse.ArgumentTypeError("texte de recherche vide refusé (il listerait tous les comptes)")
    if not _search_term(value).strip() or not _search_term(_strip_marks(value)).strip():
        raise argparse.ArgumentTypeError(f"texte de recherche fait de seuls guillemets refusé : {value!r} (le serveur ne les cherche pas : "
                                         "sur un grand annuaire, il faudrait lire tous les comptes)")
    return value

def parse_event_count(value):
    """Nombre d'événements de `user` (-n/-l) : entier ≥ 0, 0 = aucun événement (pas « sans limite » comme
    pour les listes) ; négatif : refusé (erreur argparse, code 2)."""
    try:
        n = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError(f"invalid int value: {value!r}")
    if n < 0:
        raise argparse.ArgumentTypeError(f"nombre d'événements négatif refusé : {value!r} (0 = aucun événement)")
    return n

def safe_text(value):
    """Texte affichable d'une valeur venue du serveur : les caractères de contrôle (catégories Unicode Cc, Cf,
    Zl, Zp, et les demi-paires de substitution) sont remplacés par leur échappement visible (`\\n`, `\\r`, `\\t`,
    `\\x1b`, `\\u202e`…), le reste est rendu tel quel. Le antislash n'est pas doublé (`DOMAINE\\compte` reste lisible)."""
    text = str(value)
    if text.isprintable():
        return text
    out = []
    for ch in text:
        if ch in '\n\r\t':
            out.append({'\n': '\\n', '\r': '\\r', '\t': '\\t'}[ch])
        elif unicodedata.category(ch) in ('Cc', 'Cf', 'Cs', 'Zl', 'Zp'):
            n = ord(ch)
            out.append(f"\\x{n:02x}" if n < 0x100 else f"\\u{n:04x}" if n < 0x10000 else f"\\U{n:08x}")
        else:
            out.append(ch)
    return ''.join(out)

def _strip_marks(text):
    """Texte sans signes diacritiques : décomposition NFKD puis retrait des caractères combinants."""
    return ''.join(c for c in unicodedata.normalize('NFKD', text) if not unicodedata.combining(c))

def fold_text(text):
    """Forme de comparaison de `users` : sans casse ET sans accents (NFKD sans diacritiques, casefold ; un
    second retrait après casefold, quelques caractères y produisant un signe combinant)."""
    return _strip_marks(_strip_marks(text).casefold())

def _read_pages(cfg, path, params, step, max_pages=None, state=None, stop_above=None):
    """Toutes les pages (au plus max_pages) d'une liste de l'API : (résultats, None), ou (None, (statut,
    motif)) si une page est illisible (HTTP ≠ 200, non JSON, forme inattendue). Erreur réseau : code 3. Une
    page déjà lue (serveur qui boucle) arrête la lecture. state (dict, facultatif) : `count` = nombre
    d'éléments annoncé par la 1re page (si c'est un entier, sinon None), `counts` = nombre annoncé par chaque
    page lue (None si absent), `truncated` = lecture arrêtée par max_pages alors qu'il restait une page,
    `over` = stop_above donné et dépassé : la lecture s'est arrêtée sans lire le reste. Le dépassement est
    jugé sur `count` dès la 1re page ; `count` absent (ou non entier) : on compte en lisant, et la lecture
    ne s'arrête que si le nombre d'éléments lus dépasse réellement stop_above (jamais sur une simple
    absence de `count`)."""
    results, page, tried = [], 1, set()
    sparams = {'page_size': cfg.page_size} if cfg.page_size > 0 else {}
    state = state if state is not None else {}
    state['counts'] = []
    while page and page not in tried:
        if max_pages is not None and len(tried) >= max_pages:
            state['truncated'] = True
            break
        tried.add(page)
        r = api_request(cfg, 'GET', path, params={**params, **sparams, 'page': page}, step=step)
        data = None
        if r.status_code == 200:
            try:
                data = r.json()
            except ValueError:
                pass
        lp = list_page(data)
        if lp is None:
            state['failed_page'] = page   # page illisible (numéro dans state : _read_listing distingue un 404 au-delà de la 1re page)
            return None, (r.status_code, f"HTTP {r.status_code} {r.reason} : {r.text[:300]}")
        results += lp[0]
        page = lp[1]
        count = data['pagination'].get('count') if isinstance(data.get('pagination'), dict) else None
        count = count if isinstance(count, int) and not isinstance(count, bool) else None
        state['counts'].append(count)
        if len(tried) == 1:
            state['count'] = count
        if stop_above is not None and page:
            if state['count'] is not None:
                if len(tried) == 1 and state['count'] > stop_above:
                    state['over'] = True
                    break
            elif len(results) > stop_above:
                state['over'] = True
                break
    return results, None

def _search_term(text):
    """Texte envoyé au paramètre `search` du serveur pour trouver `text` : toujours un SUR-ENSEMBLE de ce que le
    filtre local garde (le filtre local reste la règle). Le `search` de Django REST framework découpe sur les
    espaces (chaque mot doit se trouver dans un champ : « jean dupont » trouve bien un nom qui contient
    « jean dupont ») et traite les guillemets ' et " comme des délimiteurs de mot : un texte qui en contient
    est réduit à son plus long morceau sans guillemet (un morceau d'une sous-chaîne est aussi une sous-chaîne)."""
    if "'" not in text and '"' not in text:
        return text
    return max(re.split(r'''['"]''', text), key=len)

def _account_text_match(user, needles):
    """Vrai si l'un des `needles` (déjà passés par fold_text) est une sous-chaîne du login, du nom ou de
    l'email du compte, comparés sans casse et sans accents (fold_text)."""
    fields = [fold_text(as_text(user.get(key)) or '') for key in ('username', 'name', 'email')]
    return any(needle in field for needle in needles for field in fields)

def _account_key(user):
    """Identité d'un compte pour le dédoublonnage : son pk (sans pk : son login)."""
    pk = user.get('pk')
    return ('pk', str(pk)) if pk is not None else ('login', as_text(user.get('username')) or '')

def _yes_no(value, unknown='?'):
    return 'oui' if value is True else 'non' if value is False else unknown

def _read_listing(cfg, params, stop_above=None):
    """Lecture complète de la liste des comptes avec contrôle de cohérence : (comptes, None, incohérence, state)
    ou (None, (statut, motif), None, state). La pagination d'Authentik est par décalage : un compte supprimé
    pendant la lecture, dans une page déjà lue, décale la suivante d'un cran et un compte existant n'est jamais
    lu. Une lecture est jugée incohérente si le nombre de comptes annoncé change d'une page à l'autre, ou si le
    nombre de comptes distincts lus (par pk) n'est pas celui annoncé en dernier (une lecture arrêtée par
    stop_above n'est pas contrôlée). Incohérente : relue UNE fois ; encore incohérente : incohérence = texte
    qui décrit l'écart (None si la lecture est cohérente ou ne peut pas être contrôlée : `count` absent)."""
    why = None
    for attempt in (1, 2):
        state = {}
        users, bad = _read_pages(cfg, cfg.query_users, params, "recherche d'utilisateurs", state=state, stop_above=stop_above)
        if users is None and bad[0] == 404 and state.get('failed_page', 1) > 1:
            # Authentik répond 404 pour une page hors bornes : l'annuaire a rétréci pendant la lecture (page suivante disparue)
            if attempt == 1:
                continue   # relue une fois
            bad = (404, f"{bad[1]} (page {state['failed_page']} disparue : annuaire modifié pendant la lecture, même après une relecture)")
        if users is None or state.get('over'):
            return users, bad, None, state
        counts = [c for c in state['counts'] if c is not None]
        distinct = len({_account_key(u) for u in users})
        seq = []   # nombres annoncés successivement, sans répétition consécutive
        for c in counts:
            if not seq or seq[-1] != c:
                seq.append(c)
        why = None
        if len(seq) > 1:
            why = f"nombre de comptes annoncé : {' puis '.join(str(c) for c in seq)}"
        elif counts and distinct != counts[-1]:
            why = f"nombre de comptes annoncé : {counts[-1]}, lus : {distinct}"
        if why is None:
            break
    return users, bad, why, state

def search_users(cfg, texts, limit=0, full=False):
    """`users` : comptes dont le login, le nom ou l'email contient l'un des textes, sans casse ET sans accents
    (fold_text : `eleonore` trouve `Éléonore` et l'inverse ; union : un compte trouvé par plusieurs textes
    n'est listé qu'une fois). Le `search` d'Authentik est insensible à la casse mais PAS aux accents : il ne
    peut pas servir de filtre exact. Deux modes :
     - annuaire d'au plus USERS_SCAN_MAX comptes (nombre annoncé par la 1re page) : lu en entier, une seule
       fois quel que soit le nombre de textes, comparaison locale : résultat complet ;
     - annuaire plus grand (nombre annoncé, ou, `count` absent, plus de USERS_SCAN_MAX comptes réellement lus) :
       une recherche serveur par texte tel quel et par texte sans
       accents (`users/?search=`, toutes les pages), puis la même comparaison locale. Un compte dont les
       accents ne sont ni ceux saisis ni absents peut manquer : avertissement sur stderr.
    Tableau aligné trié par login : login, nom, email, actif, superutilisateur, dernier login (UTC), #pk ;
    limit : nombre de lignes (0 = toutes) ; full : le JSON des comptes suit le tableau (avec leurs groupes).
    Rend le code de sortie : 0, ou 1 sans résultat (message sur stderr) ou si la liste des comptes a changé
    pendant la lecture même après une relecture (_read_listing : un compte existant peut manquer ; avertissement).
    Lecture refusée ou réponse illisible : message, code 5. `count` absent : la lecture continue en comptant et
    ne bascule en recherche serveur que si plus de USERS_SCAN_MAX comptes sont réellement lus."""
    warn_not_superuser(cfg, consequence="Authentik peut ne renvoyer qu'une partie des comptes ; résultats possiblement incomplets")
    texts = list(dict.fromkeys(texts))
    base = {} if full else {'include_groups': 'false'}   # sans les groupes de chaque compte, inutiles au tableau (paramètre inconnu : ignoré)
    def refused(bad):
        print(f"Recherche impossible : {safe_text(bad[1])}{' (droits du jeton ?)' if bad[0] in (401, 403) else ''}", file=sys.stderr)
        sys.exit(5)
    unstable = []   # lectures dont la liste a changé pendant la lecture, même après une relecture
    pool, bad, why, state = _read_listing(cfg, base, stop_above=USERS_SCAN_MAX)
    if pool is None:
        refused(bad)
    if why:
        unstable.append(why)
    if state.get('over'):
        count = state.get('count')
        # `count` absent : la lecture a continué en comptant, et n'a basculé qu'en dépassant réellement le seuil
        size = f"{count} comptes (plus de {USERS_SCAN_MAX})" if count is not None else f"plus de {USERS_SCAN_MAX} comptes lus (nombre annoncé absent)"
        print(f"Avertissement : {size} : "
              "recherche faite par le serveur sur le texte saisi et sur ce texte sans accents ; "
              "un compte dont les accents sont autres que ceux-là peut manquer", file=sys.stderr)
        queries = []   # termes serveur (jamais vides : parse_search_text refuse les textes sans terme exploitable)
        for text in texts:
            for variant in (text, _strip_marks(text)):
                term = _search_term(variant)
                if not term.strip():
                    print(f"Texte de recherche sans terme exploitable par le serveur : {safe_text(text)!r}", file=sys.stderr)
                    return 2
                if term not in queries:
                    queries.append(term)
        pool = []
        for term in queries:
            users, bad, why, _ = _read_listing(cfg, {**base, 'search': term})
            if users is None:
                refused(bad)
            if why:
                unstable.append(f"recherche « {safe_text(term)} » : {why}")
            pool += users
    needles = [fold_text(text) for text in texts]
    found = {}
    for user in pool:
        if _account_text_match(user, needles):
            found.setdefault(_account_key(user), user)
    accounts = sorted(found.values(), key=lambda u: ((as_text(u.get('username')) or '').casefold(), as_text(u.get('username')) or '', str(u.get('pk'))))
    def unstable_warning():
        if unstable:
            print("Avertissement : lecture de la liste des comptes incohérente avec le nombre annoncé (annuaire modifié pendant la lecture, "
                  f"ou pagination défaillante), même après une relecture ({'; '.join(unstable)}) : un compte existant peut manquer au résultat (code 1)", file=sys.stderr)
        return 1 if unstable else 0
    if not accounts:
        print(f"Aucun utilisateur ne correspond à : {', '.join(texts)}", file=sys.stderr)
        unstable_warning()
        return 1
    if limit:
        accounts = accounts[:limit]
    rows = [tuple(safe_text(c) for c in (as_text(u.get('username')) or '-', as_text(u.get('name')) or '-', as_text(u.get('email')) or '-',
             _yes_no(u.get('is_active')), _yes_no(u.get('is_superuser')),
             _fmt_when(u.get('last_login')) or '-', f"#{u.get('pk')}")) for u in accounts]
    print_table(('LOGIN', 'NOM', 'EMAIL', 'ACTIF', 'SUPER', 'DERNIER LOGIN', 'PK'), rows)
    if full:
        print(json.dumps(accounts, indent=2))
    return unstable_warning()

def resolve_account(cfg, target):
    """Compte d'un argument de `user` : (compte dict, None) ou (None, message). `#pk`, login exact puis sans
    casse (find_user) ; un argument avec `@` sans compte de ce login est cherché par email, sans casse (plusieurs
    comptes : refus qui les liste, comme find_user pour les logins ; l'email n'est pas unique dans Authentik).
    Lecture ou recherche refusée (401/403) : message avec « droits du jeton ? ». Le message est sans
    caractère de contrôle (safe_text). La recherche `search` déjà faite par find_user n'est pas refaite."""
    def hint(err):
        return safe_text(f"{err} (droits du jeton ?)" if re.search(r'HTTP 40[13] ', err) else err)
    pool = []
    user, err = find_user(cfg, target, search_pool=pool)
    if user is not None:
        return user, None
    if err != "utilisateur introuvable" or '@' not in target:
        return None, hint(err)
    if pool and _search_term(target) == target:
        users = pool[-1]   # même requête que celle de find_user
    else:
        users, bad = _read_pages(cfg, cfg.query_users, {'search': _search_term(target)}, "recherche d'utilisateur")
        if users is None:
            return None, hint(f"recherche impossible : {bad[1]}")
    wanted = target.casefold()
    found = {}
    for u in users:
        if (as_text(u.get('email')) or '').casefold() == wanted:
            found.setdefault(_account_key(u), u)
    if len(found) == 1:
        return next(iter(found.values())), None
    if found:
        names = ', '.join(f"{u.get('username')} (#{u.get('pk')})" for u in found.values())
        return None, safe_text(f"plusieurs utilisateurs ont cet email : {names} ; préciser par login ou #pk")
    return None, "utilisateur introuvable"

def _account_groups(cfg, user):
    """Groupes du compte : (texte affiché ou None si le serveur n'en dit rien, compte éventuellement complété
    de groups_obj). `groups_obj` (noms) vient avec le compte ; absent alors que `groups` (identifiants) est
    non vide : UNE relecture de users/<pk>/ ; toujours absent : le nombre de groupes, noms illisibles."""
    objs = user.get('groups_obj')
    pk = user.get('pk')
    if not isinstance(objs, list):
        ids = user.get('groups')
        if not isinstance(ids, list):
            return None, user
        if not ids:
            return 'aucun', user
        if pk is not None and re.fullmatch(r'[0-9]+', str(pk)):
            r = api_request(cfg, 'GET', f"{cfg.query_users}{pk}/", step="lecture des groupes")
            try:
                again = r.json() if r.status_code == 200 else None
            except ValueError:
                again = None
            if isinstance(again, dict) and isinstance(again.get('groups_obj'), list):
                user = {**user, 'groups_obj': again['groups_obj']}
                objs = user['groups_obj']
        if not isinstance(objs, list):
            return f"{len(ids)} groupe(s) (noms illisibles)", user
    names = sorted({as_text(g.get('name')) or as_text(g.get('pk')) or '?' for g in objs if isinstance(g, dict)}, key=lambda n: (n.casefold(), n))
    return (', '.join(names) if names else 'aucun'), user

def _account_sources(cfg, pk, login):
    """Sources liées au compte (connexions de source), texte `<source> (<identifiant>)` chacune, ou None si
    illisibles (HTTP ≠ 200, forme inattendue : la ligne est simplement omise). Le serveur filtre par `user` ;
    la vérification locale par pk écarte ce qu'il renverrait en trop (filtre ignoré). Lecture bornée à
    USER_SOURCES_MAX_PAGES pages : borne atteinte = avertissement sur stderr (liste possiblement incomplète ;
    pas un échec, comme une liste illisible)."""
    if pk is None or not re.fullmatch(r'[0-9]+', str(pk)):
        return None
    state = {}
    conns, bad = _read_pages(cfg, f"{cfg.query_sources}user_connections/all/", {'user': pk}, "lecture des sources liées", USER_SOURCES_MAX_PAGES, state=state)
    if conns is None:
        return None
    if state.get('truncated'):
        print(f"Avertissement : sources liées de {safe_text(login)} : lecture arrêtée après {USER_SOURCES_MAX_PAGES} pages, liste possiblement incomplète", file=sys.stderr)
    out = []
    for c in conns:
        if str(c.get('user')) != str(pk):
            continue
        obj = c.get('source_obj') if isinstance(c.get('source_obj'), dict) else {}
        name = as_text(obj.get('name')) or as_text(obj.get('slug')) or as_text(c.get('source')) or '?'
        ident = as_text(c.get('identifier'))
        out.append(f"{name} ({ident})" if ident else name)
    return out

def _event_user_matches(event, pk, username):
    """Vrai si l'utilisateur de l'événement est ce compte : même pk ; sans pk d'un côté ou de l'autre, même login (casse comprise)."""
    user = event.get('user')
    if not isinstance(user, dict):
        return False
    epk = user.get('pk')
    if pk is not None and epk is not None:
        return str(epk) == str(pk)
    return username is not None and as_text(user.get('username')) == username

def _scan_events(cfg, params, accept, want):
    """Événements (ordre -created) acceptés par `accept`, `want` au plus : la lecture s'arrête dès le dernier
    (aucune page lue pour rien), ou après USER_EVENTS_MAX_PAGES pages. Rend (événements, tronqué, motif,
    limite) : tronqué = bornée par les pages avec moins de `want` trouvés ; motif = texte de l'échec d'une
    page illisible (ce qui précède est gardé) ; limite = (date, texte) du plus ancien événement LU du flux,
    accepté ou non (le flux est trié du plus récent au plus ancien : il est complet depuis cette date),
    None si aucun événement daté n'a été lu. Erreur réseau : code 3."""
    found, seen, page, tried = [], set(), 1, set()
    sparams = {'page_size': cfg.page_size} if cfg.page_size > 0 else {}
    oldest = None
    while page and page not in tried:
        if len(tried) >= USER_EVENTS_MAX_PAGES:
            return found, True, None, oldest
        tried.add(page)
        r = api_request(cfg, 'GET', cfg.query_event, params={**params, **sparams, 'page': page}, step="lecture des événements")
        data = None
        if r.status_code == 200:
            try:
                data = r.json()
            except ValueError:
                pass
        lp = list_page(data)
        if lp is None:
            return found, False, f"HTTP {r.status_code} {r.reason}", oldest
        for event in lp[0]:
            when = parse_created(event.get('created'))
            if when is not None and (oldest is None or when < oldest[0]):
                oldest = (when, when.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%S'))
            if already_seen(seen, event) or not accept(event):
                continue
            found.append(event)
            if len(found) >= want:
                return found, False, None, oldest
        page = lp[1]
    return found, False, None, oldest

def account_events(cfg, user, n, accounts=None):
    """Les n derniers événements du compte (login, logout, login_failed), du plus récent au plus ancien :
    (événements, notes, motifs d'échec : liste vide si tout est lu, échecs non rattachés : True si des noms
    saisis qui pouvaient désigner ce compte n'ont pas pu être résolus). Deux flux, chacun lu jusqu'à n trouvés puis fusionnés :
     - login et logout : le serveur filtre par `username` (login actuel, casse comprise : un compte renommé
       perd ses anciens événements) ; vérification locale par pk ;
     - login_failed : pas de filtre serveur possible (l'événement porte l'utilisateur anonyme et le nom
       SAISI dans context.username ; le flux est lu en entier, du plus récent au plus ancien). Rattachement
       IDENTIQUE à celui de `-e`/`-E` de last-authentik : le nom saisi est résolu en un compte par
       AttemptedAccounts/_account_match (login exact, sinon login sans casse, sinon email sans casse ; plusieurs
       comptes au même niveau = ambigu = aucun compte) et l'échec n'est gardé que si ce compte est celui de la
       fiche. Seuls les noms saisis qui peuvent désigner ce compte (même login sans casse, ou même email avec
       un `@`) sont résolus : condition nécessaire des trois niveaux, qui borne le nombre de résolutions
       (une par variante de casse du login, pas une par nom saisi par un attaquant). accounts : instance
       AttemptedAccounts partagée entre les fiches d'une commande (annuaire lu une fois).
    Chaque flux est borné à USER_EVENTS_MAX_PAGES pages : un compte sans événement ne fait pas lire tout
    l'historique. Un flux borné ou illisible n'est connu que depuis son plus ancien événement lu : une note
    propre à ce flux dit depuis quand il est vérifié (« échecs vérifiés seulement depuis le … », ou « non lus »
    s'il est illisible dès la 1re page). La borne est PROPRE à chaque flux : la liste fusionnée n'est pas
    coupée (les login/logout d'un compte restent visibles même si le flux des échecs, sans filtre serveur
    et dominé par le bruit d'autres comptes, n'a pu être lu que sur quelques minutes)."""
    pk, username, email = user.get('pk'), as_text(user.get('username')), as_text(user.get('email'))
    if accounts is None:
        accounts = AttemptedAccounts(cfg, Filters(), False, "échecs de connexion non rattachés à leur compte, non montrés")
    lows = {username.lower()} if username else set()
    mails = {email.lower()} if email else set()
    unattached = set()   # noms saisis qui pouvaient désigner ce compte et dont la résolution a échoué (liste des comptes illisible)
    def named(event):
        name = attempted_name(event)
        if name is None or not (name.lower() in lows or ('@' in name and name.lower() in mails)):
            return False   # ne peut pas désigner ce compte : aucune résolution
        resolved = accounts.user_of([event], 0)
        if name in accounts.unreadable:
            unattached.add(name)
        if resolved is None:
            return False
        if pk is not None and resolved.get('pk') is not None:
            return str(resolved['pk']) == str(pk)
        return as_text(resolved.get('username')) == username
    streams = [   # (nom du flux dans les notes, ce qu'il contient, paramètres, filtre local)
        ("login/logout", "login/logout", {'ordering': '-created', 'action': 'log', 'actions': ['login', 'logout'], **({'username': username} if username else {})},
         lambda e: (as_text(e.get('action')) or '').lower() in ('login', 'logout') and _event_user_matches(e, pk, username)),
        ("échecs de connexion", "échecs", {'ordering': '-created', 'action': 'login_failed'},
         lambda e: (as_text(e.get('action')) or '').lower() == 'login_failed' and named(e)),
    ]
    events, notes, incomplete = [], [], []
    for label, what, params, accept in streams:
        found, truncated, why, oldest = _scan_events(cfg, params, accept, n)
        events += found
        if why is not None:
            incomplete.append(why)
        if why is None and not truncated:
            continue
        checked = f"{what} vérifiés seulement depuis le {oldest[1]} (UTC)" if oldest is not None else f"{what} non lus"
        if why is not None:
            notes.append(f"{label} illisibles : {why} ; {checked}")
        else:
            notes.append(f"{label} : lecture arrêtée après {USER_EVENTS_MAX_PAGES} pages ; {checked} (des {what} plus anciens peuvent exister)")
    if unattached:
        notes.append(f"échecs de connexion : liste des comptes illisible, {len(unattached)} nom(s) saisi(s) non rattaché(s) à un compte : "
                     "échecs possiblement manquants")
    oldest = datetime.min.replace(tzinfo=timezone.utc)
    events.sort(key=lambda e: parse_created(e.get('created')) or oldest, reverse=True)
    return events[:n], notes, incomplete, bool(unattached)

def user_event_lines(events):
    """Lignes des événements de la fiche d'un compte : date (UTC, comme `sessions`), action, IP, brand,
    localisation (event_geo, celle de last-authentik), pk de l'événement ; pour un échec, le nom saisi.
    Colonnes IP, brand et localisation alignées sur la plus longue valeur (rien de tronqué : une IPv6 ou un brand
    long resterait lisible)."""
    rows = [tuple(safe_text(c) if c is not None else None for c in
                  (_fmt_when(e.get('created')), as_text(e.get('action')) or '', as_text(e.get('client_ip')) or 'None',
                   event_brand(e), event_geo(e), f"({e.get('pk', '')})", attempted_name(e) if (as_text(e.get('action')) or '').lower() == 'login_failed' else None))
            for e in events]
    width = [max([text_width(r[i]) for r in rows] + [1]) for i in range(6)]
    lines = []
    for r in rows:
        line = '  '.join(pad_text(r[i], width[i]) for i in range(6))
        lines.append(f"{line}  saisi : {r[6]}" if r[6] else line.rstrip())
    return lines

def account_details(user, groups, sources, now):
    """Lignes (clé, valeur) de la fiche d'un compte, dans cet ordre ; un champ absent, null ou vide est omis.
    Les valeurs sont sans caractère de contrôle (safe_text)."""
    def when(text):
        text = as_text(text)
        used = parse_created(text)
        return f"{text}  (il y a {human_duration((now - used).total_seconds())})" if used is not None and used <= now else text
    attrs = user.get('attributes')
    rows = [('pk', user.get('pk')), ('login', as_text(user.get('username'))), ('nom', as_text(user.get('name'))),
            ('email', as_text(user.get('email'))), ('actif', _yes_no(user.get('is_active'), None)),
            ('type', as_text(user.get('type'))), ('superutilisateur', _yes_no(user.get('is_superuser'), None)),
            ('groupes', groups), ('créé le', when(user.get('date_joined'))), ('dernier login', when(user.get('last_login'))),
            ('changement de mot de passe', when(user.get('password_change_date'))), ('chemin', as_text(user.get('path'))),
            ('uuid', as_text(user.get('uuid'))),
            ('attributs', ', '.join(sorted(str(k) for k in attrs)) if isinstance(attrs, dict) and attrs else None),
            ('sources liées', ', '.join(sources) if sources else None)]
    return [(key, safe_text(value)) for key, value in rows if value not in (None, '')]

def show_accounts(cfg, targets, events=USER_EVENTS_DEFAULT, full=False):
    """`user` : une fiche par compte (arguments : login, email ou #pk ; un même compte donné deux fois n'est
    montré qu'une fois), séparées par une ligne vide : champs du compte, ses sessions actives (même critère que
    `sessions` et `disable-user`, ligne de `sessions`, avec leurs applications : liées par used_by, probables par
    les événements) et ses `events` derniers événements (0 = aucun événement lu, sans requête d'événements : les
    applications probables ne sont alors pas cherchées, note). Chaque fiche est entièrement lue avant d'être écrite (une erreur réseau, code 3, n'en laisse pas
    une moitié). full : le JSON {user, sessions, events, sources, events_notes} suit la fiche (notes de limite des
    événements, comme à l'écran). Rend le nombre d'échecs :
    argument introuvable, ambigu ou illisible, ou fiche incomplète (sessions ou événements illisibles, ou
    échecs de connexion non rattachés faute de pouvoir lire la liste des comptes : avertissement sur stderr,
    la partie lisible est montrée). hideuser non appliqué."""
    warn_not_superuser(cfg, consequence="Authentik peut ne renvoyer que son propre compte et ses propres sessions ; fiche possiblement incomplète (applications liées : used_by tronqué sans avertissement)",
                       unknown="la fiche (sessions, applications liées : used_by) peut être tronquée sans avertissement")
    failed, shown, seen = 0, 0, set()
    sessions_all = []   # une seule lecture des sessions pour toute la commande ([None] : illisibles)
    apper = None        # SessionApps de la commande (providers, applications, sessions : lus une fois)
    attempted = AttemptedAccounts(cfg, Filters(), False, "échecs de connexion non rattachés à leur compte, non montrés")   # annuaire partagé entre les fiches
    for target in dict.fromkeys(targets):
        user, err = resolve_account(cfg, target)
        if user is None:
            print(f"{safe_text(target)} : {safe_text(err)}", file=sys.stderr)
            failed += 1
            continue
        key = _account_key(user)
        if key in seen:
            continue
        seen.add(key)
        pk, login = user.get('pk'), safe_text(as_text(user.get('username')) or f"#{user.get('pk')}")
        groups, user = _account_groups(cfg, user)
        sources = _account_sources(cfg, pk, login)
        if not sessions_all:
            sessions_all.append(fetch_sessions(cfg, soft=True))
        mine = None if sessions_all[0] is None else active_sessions(sessions_all[0], pk)
        incomplete = False
        if mine is None:
            print(f"Avertissement : sessions illisibles via {cfg.query_authsess} (droits du jeton ?), sessions de {login} non affichées", file=sys.stderr)
            incomplete = True
        found, notes = None, []
        if events > 0:
            found, notes, why, unattached = account_events(cfg, user, events, attempted)
            if why:
                why = list(dict.fromkeys(why))   # le même motif (un 403 par flux) n'est dit qu'une fois
                hint = " (droits du jeton ?)" if any(w.startswith(('HTTP 401', 'HTTP 403')) for w in why) else ""
                print(f"Avertissement : événements de {login} incomplets via {cfg.query_event} : {safe_text('; '.join(why))}{hint}", file=sys.stderr)
                incomplete = True
            if unattached:
                print(f"Avertissement : fiche de {login} incomplète : échecs de connexion non rattachés à leur compte "
                      f"(liste des comptes illisible via {cfg.query_users}), échecs non montrés", file=sys.stderr)
                incomplete = True
        apps_res = None   # applications de chaque session active (SessionApps : S requêtes used_by, providers, un flux d'événements)
        if mine:
            apper = apper or SessionApps(cfg, sessions_all[0])
            apps_res = apper.resolve(mine, [as_text(user.get('username'))] * len(mine), probables=events > 0)   # -n 0 : aucun événement lu, applications liées seulement
            counts = collections.Counter(note for res in apps_res for note in res['unreadable'])   # un avertissement par motif, pas par session
            for note, n in counts.items():
                print(f"Avertissement : applications de {login} incomplètes : {safe_text(note)} ({n} session(s) sur {len(mine)})", file=sys.stderr)
                incomplete = True
        failed += incomplete
        # écriture (la lecture est finie)
        if shown:
            print()
        shown += 1
        for name, value in account_details(user, groups, sources, datetime.now(timezone.utc)):
            print(f"{name:26} : {value}")
        if mine is None:
            print(f"{'sessions':26} : illisibles")
        elif not mine:
            print(f"{'sessions':26} : aucune session active")
        else:
            print(f"{'sessions':26} : {len(mine)} active(s)")
            for sess, res in zip(mine, apps_res):
                print('  ' + safe_text(session_line(sess, as_text(user.get('username')) or f"#{pk}", as_text(sess.get('last_ip')) or 'None')))   # login brut : session_line l'échappe et le coupe
                for line in application_lines(res, '    applications : ', '      '):
                    print(line)
        if found is not None:
            what = f"{len(found)} dernier(s) (connexions, déconnexions, échecs ; {events} au plus)" if found else "aucun événement trouvé"
            print(f"{'événements':26} : {what}")
            for line in user_event_lines(found):
                print('  ' + line)
            for note in notes:
                print(f"  ({safe_text(note)})")
        if full:
            print(json.dumps({'user': user, 'sessions': [with_applications(s, r) for s, r in zip(mine, apps_res)] if mine else mine, 'events': found, 'sources': sources, 'events_notes': notes if found is not None else None}, indent=2))
    return failed
