# Module commun à last-authentik et authentik-ctl (doit rester à côté des scripts).
# Pas d'état global caché : la configuration et les caches vivent dans un objet Config.

import atexit
import collections
import configparser
import contextlib
import http.cookiejar
import math
import signal
import threading
import warnings
# requests système (apt) + urllib3/chardet plus récents (pip) : avertissement
# RequestsDependencyWarning à chaque lancement ; masqué, lui seul.
# (doit rester AVANT l'import de requests)
warnings.filterwarnings("ignore", message=r"urllib3 \(.*\) or chardet \(.*\) doesn't match a supported version")
import requests
import argparse
import json
from datetime import datetime, timezone
import ipaddress
import os
import re
import shlex
import socket
import ssl
import sys
import uuid
from urllib.parse import urlsplit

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

def parse_uuid(value):
    """uuid de session, normalisé ; refuse toute autre chaîne (elle irait dans le chemin du DELETE)."""
    try:
        return str(uuid.UUID(value))
    except ValueError:
        raise argparse.ArgumentTypeError(f"uuid de session invalide : {value!r}")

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
    """À appeler au début d'une commande qui modifie des choses (revoke, revoke-user, disable-user,
    enable-user) : SIGPIPE ignoré (c'est le défaut de Python) et sorties standard ET d'erreur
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

def session_line(sess, username, ip):
    ua = sess.get('user_agent') or {}
    browser = newGet(ua, 'user_agent,family') or ''
    major = newGet(ua, 'user_agent,major')
    osname = newGet(ua, 'os,family') or ''
    uad = f"{browser}{' '+str(major) if major else ''}/{osname}" if browser or osname else ''
    geod = geo_text(sess.get('geo_ip'))
    return f"{username[:20]:20} {ip[:15]:15} {(as_text(sess.get('last_used')) or '')[:19]:19} → {(as_text(sess.get('expires')) or '')[:19]:19}  {uad[:25]:25} {geod[:20]:20} ({sess.get('uuid','')})"

def fetch_sessions(cfg, soft=False):
    """Toutes les sessions authentifiées (une par uuid), la plus récemment utilisée d'abord.
    soft : None si une page est illisible (HTTP ≠ 200, non JSON, forme inattendue) au lieu du code 5."""
    sessions = []
    spage = 1
    sparams = {'page_size': cfg.page_size} if cfg.page_size > 0 else {}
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
    if not rows:
        return
    table = [head] + rows
    widths = [max(len(r[i]) for r in table) for i in range(len(head))]
    numeric = {1} if by == 'ip' else {1, 2}   # colonnes de nombres : alignées à droite
    for r in table:
        cells = [f"{c:>{widths[i]}}" if i in numeric else f"{c:{widths[i]}}" for i, c in enumerate(r)]
        print('  '.join(cells).rstrip())

def list_sessions(cfg, flt, limit, full=False, hide=False, expired=False, group=None):
    """Sessions authentifiées, la plus récemment utilisée d'abord (filtres flt, limite 0 = aucune ;
    hide : masque les utilisateurs de la clé hideuser, partie avant `%`, sans casse).
    Seules les sessions actives (non expirées) sont listées, sauf expired. group 'user' ou 'ip' :
    une ligne par groupe (limite = nombre de groupes), sans le JSON complet.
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
        print(session_line(sess, username, ip))
        if full:
            print(json.dumps(sess, indent=2))
        shown += 1
    if group:
        groups = session_groups(rows, group)
        print_session_groups(groups[:limit] if limit else groups, group)

# 🗑️ Révocation

def rerun_command(cfg, cmd, args):
    """Commande à relancer, copiable telle quelle : section `-s` si ce n'est pas `authentik` (sinon elle
    viserait une autre instance), `-y`, puis `--` et les arguments (un nom commençant par `-`
    resterait pris pour une option), chacun protégé pour le shell."""
    section = cfg.section
    opt = '' if section == 'authentik' else (f" --section={shlex.quote(section)}" if section.startswith('-') else f" -s {shlex.quote(section)}")
    return f"authentik-ctl{opt} {cmd} -y -- {' '.join(shlex.quote(a) for a in args)}"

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

def delete_session(cfg, sid, gone_ok=False):
    """DELETE d'une session ; vrai si révoquée. gone_ok : un 404 (déjà supprimée par le serveur)
    est un succès, rendu None (distinct de « révoquée » par nous).
    Erreur réseau : la session est relue ; 404 = supprimée (succès, `vérifié après l'erreur réseau`),
    200 = non supprimée (échec, l'appelant continue), illisible = arrêt, code 3 (l'état de la
    session est alors incertain : l'appelant le dit)."""
    r, neterr = api_try(cfg, 'DELETE', f"{cfg.query_authsess}{sid}/")
    if r is None:
        print(f"{sid} : erreur réseau pendant l'envoi ({describe_network_error(neterr, cfg, '')}) : relecture de la session", file=sys.stderr)
        gone = _session_gone(cfg, sid)
        if gone is None:
            _network_error(cfg, neterr, "suppression de session")   # code 3
        if not gone:
            print(f"{sid} : non révoquée (suppression non appliquée)", file=sys.stderr)
            return False
        print(f"{sid} : révoquée (vérifié après l'erreur réseau)")
        return True
    if r.status_code in (200, 202, 204):
        print(f"{sid} : révoquée")
        return True
    if gone_ok and r.status_code == 404:
        print(f"{sid} : déjà supprimée")
        return None
    print(f"{sid} : révocation refusée : HTTP {r.status_code} {r.reason} : {r.text[:300]}", file=sys.stderr)
    return False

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
    Un même compte (même pk) n'est traité qu'une fois. Rend le nombre d'échecs (sessions non
    révoquées comprises).
    Ctrl-C (hors confirmation, qui a son propre arrêt) : `Interrompu.`, état de l'utilisateur en
    cours (DELETE parti = session incertaine, sessions pas encore supprimées), arguments non
    traités, code 1. Un DELETE en 404 (session déjà supprimée) est un succès (`déjà supprimée`).
    Chaque utilisateur traité se termine par le filet de disable-user (sweep_sessions) : sessions
    relues, celles qui restent sont révoquées. Erreur réseau (code 3) : mêmes indications ; sur un DELETE, la session est
    relue d'abord (voir delete_session) et l'arrêt n'a lieu que si elle est illisible."""
    failed = 0
    labels = list(dict.fromkeys(users))
    idx, phase, label = -1, 'avant', None   # phase : 'avant' (aucune suppression en cours), 'envoi' (DELETE en cours), 'filet' (vérification finale)
    mine, k, inflight = [], 0, None   # k : sessions de `mine` déjà traitées ; inflight : indice de celle dont le DELETE est en vol
    failed0 = 0       # échecs avant l'utilisateur en cours
    sweep_state = {}  # état du filet de l'utilisateur en cours : DELETE en vol, échecs
    asked = False     # une confirmation interactive a eu lieu depuis la dernière lecture des sessions
    def stop_notice():
        if label is not None:
            if phase == 'filet':
                nfail = (failed - failed0) + sweep_state.get('failed', 0)
                if sweep_state.get('inflight'):   # DELETE du filet en vol : état incertain
                    print(f"{label} : état incertain pour la session {sweep_state['inflight']} (la suppression a pu être appliquée)", file=sys.stderr)
                done_txt = "sessions révoquées" if not nfail else f"{nfail} échec(s)"
                print(f"{label} : {done_txt}, mais vérification des sessions restantes interrompue ; relancer `{rerun_command(cfg, 'revoke-user', [label])}` pour la terminer", file=sys.stderr)
            elif phase == 'envoi':
                nxt = k
                if inflight is not None:   # DELETE en vol : état incertain ; les suivantes ne sont pas parties
                    print(f"{label} : état incertain pour la session {mine[inflight].get('uuid')} (la suppression a pu être appliquée)", file=sys.stderr)
                    nxt = inflight + 1
                left = [str(s.get('uuid')) for s in mine[nxt:]]
                if left:
                    print(f"{label} : non révoquées : {' '.join(left)}", file=sys.stderr)
            elif mine:
                print(f"{label} : {len(mine)} session(s) non révoquée(s)", file=sys.stderr)
            else:
                print(f"{label} : non traité", file=sys.stderr)
        rest = labels[idx + 1:]
        if rest:
            print(f"Non traités : {' '.join(rest)}", file=sys.stderr)
    try:
        warn_not_superuser(cfg)
        sessions = fetch_sessions(cfg)
        done_pks = set()
        for idx, label in enumerate(labels):
            phase = 'avant'
            mine, k, inflight = [], 0, None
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
            done_pks.add(str(pk))
            if isinstance(pk, int) and user.get('username') is not None:
                cfg.users_cache.setdefault(pk, user)   # nom déjà lu : pas de nouvelle requête pour l'affichage
            if asked:   # la confirmation précédente a pu durer : instantané relu (pas en -y : un seul instantané)
                sessions = fetch_sessions(cfg)
                asked = False
            mine = [x for x in sessions if str(x.get('user')) == str(pk)]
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
            while k < len(mine):
                sid = mine[k].get('uuid')
                refused.add(str(sid))
                try:
                    sid = str(uuid.UUID(str(sid)))
                except ValueError:
                    print(f"{sid!r} : uuid de session invalide renvoyé par le serveur, ignorée", file=sys.stderr)
                    failed += 1
                    k += 1
                    continue
                inflight = k
                done = delete_session(cfg, sid, gone_ok=True)   # None : déjà supprimée, succès
                inflight = None
                k += 1
                if done is not None and not done:
                    failed += 1
                else:
                    refused.discard(str(mine[k - 1].get('uuid')))
            phase = 'filet'
            if not sweep_sessions(cfg, target, pk, skip=refused, state=sweep_state):
                failed += 1
            phase, mine, k = 'avant', [], 0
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

def find_user(cfg, target, unreadable_ok=False):
    """Résout `#pk` ou un nom : (utilisateur dict, None) ou (None, message d'échec).
    #pk : lecture directe (le pk ne contient que des chiffres : il va dans le chemin) ;
    unreadable_ok : un compte illisible (HTTP autre que 200 et 404, droits du jeton) est rendu
    réduit à son pk {'pk': N}, pour l'appelant qui n'a besoin que du pk (404 = introuvable).
    Nom : filtre serveur `username` (égalité, casse non garantie) puis, faute de mieux,
    recherche `search` ; dans les résultats : égalité exacte, sinon égalité sans casse.
    Plusieurs candidats sans casse : refus (action destructrice : on ne devine pas)."""
    if target.startswith('#'):
        pk = target[1:]
        if not re.fullmatch(r'[0-9]+', pk):
            return None, "utilisateur introuvable"
        r = api_request(cfg, 'GET', f"{cfg.query_users}{pk}/", step="lecture de l'utilisateur")
        if r.status_code == 404:
            return None, "utilisateur introuvable"
        try:
            user = r.json() if r.status_code == 200 else None
        except ValueError:
            user = None
        if not isinstance(user, dict):
            if unreadable_ok:
                return {'pk': int(pk)}, None
            return None, f"lecture impossible : HTTP {r.status_code} {r.reason} : {r.text[:300]}"
        return user, None
    for params in ({'username': target}, {'search': target}):
        users, err = _users_query(cfg, params)
        if users is None:
            return None, f"recherche impossible : {err}"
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

def warn_not_superuser(cfg, soft=True):
    """Avertissement unique si le compte du jeton n'est pas superutilisateur (champ lu et faux) :
    Authentik ne renvoie alors que ses propres sessions. Champ absent ou illisible : rien."""
    _read_me(cfg, soft)
    if cfg.me_superuser is False and not cfg.su_warned:
        cfg.su_warned = True
        who = cfg.me_name or (f'#{cfg.me_pk}' if cfg.me_pk is not None else 'ce compte')
        print(f"Avertissement : jeton de {who} non superutilisateur : Authentik peut ne renvoyer que ses propres sessions ; liste possiblement incomplète", file=sys.stderr)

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

def sweep_sessions(cfg, label, pk, skip=(), state=None):
    """Filet après désactivation : relit les sessions et révoque (DELETE) celles qui restent
    pour ce pk (le serveur doit les avoir supprimées ; vérifié, pas supposé). Vrai si tout va bien
    (sessions illisibles = faux : l'absence de session n'est pas prouvée).
    skip : uuid déjà refusés par l'appelant (ni retentés ni recomptés). state (dict, facultatif) :
    `inflight` = uuid dont le DELETE est en vol, `failed` = échecs du filet, pour la notice d'arrêt."""
    if state is None:
        state = {}
    sessions = fetch_sessions(cfg, soft=True)
    if sessions is None:
        print(f"{label} : sessions illisibles, impossible de vérifier qu'il n'en reste pas", file=sys.stderr)
        return False
    ok = True
    revoked = 0
    for sess in active_sessions(sessions, pk):
        sid = sess.get('uuid')
        if str(sid) in skip:
            continue
        try:
            sid = str(uuid.UUID(str(sid)))
        except ValueError:
            print(f"{sid!r} : uuid de session invalide renvoyé par le serveur, ignorée", file=sys.stderr)
            ok = False
            state['failed'] = state.get('failed', 0) + 1
            continue
        state['inflight'] = sid
        done = delete_session(cfg, sid, gone_ok=True)   # None : déjà partie, succès non compté
        state['inflight'] = None
        if done:
            revoked += 1
        elif done is not None:
            ok = False
            state['failed'] = state.get('failed', 0) + 1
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
    jeton, sessions comptées avant (nombre affiché dans la confirmation), filet sweep_sessions après.
    Déjà dans l'état voulu : pas un échec. Rend le nombre d'utilisateurs en échec.
    Erreur réseau sur le PATCH : compte relu ; état voulu = fait, ancien état = échec, illisible = code 3.
    Arrêt (Ctrl-C, code 3) une fois le PATCH parti : message d'état incertain + relance à faire."""
    cmd = 'enable-user' if active else 'disable-user'
    failed = 0
    cache = {}
    def sessions_of(pk):
        """Nombre de sessions actives de pk (None si sessions illisibles) ; sessions lues une seule fois."""
        if 'all' not in cache:
            cache['all'] = fetch_sessions(cfg, soft=True)
            if cache['all'] is None:
                print("Avertissement : sessions illisibles (droits du jeton ?), nombre de sessions inconnu", file=sys.stderr)
        return None if cache['all'] is None else len(active_sessions(cache['all'], pk))
    labels = list(dict.fromkeys(users))
    phase, label, idx = None, None, 0   # phase : 'avant' (rien envoyé), 'envoi' (PATCH en vol), 'filet' (état appliqué)
    def stop_notice():
        """Ce qui est sûr de l'arrêt en cours, pour le compte en cours et ceux non traités."""
        rerun = f"relancer `{rerun_command(cfg, cmd, [label])}`"
        if phase == 'envoi':
            print(f"{label} : état incertain (la modification a pu être appliquée) ; {rerun} pour vérifier", file=sys.stderr)
        elif phase == 'filet':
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
                n = sessions_of(pk)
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
                if not sweep_sessions(cfg, label, pk):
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

def event_fields(event, attempted=False):
    """(username en minuscules ou 'None', brand affiché, client_ip ou 'None', action) d'un événement.
    attempted : nom saisi (context.username) d'abord — un login_failed sur un nom inconnu,
    et tout login_failed en 2024.2, porte dans `user` l'utilisateur anonyme de la requête."""
    client_ip=as_text(event.get('client_ip','None'))
    if client_ip == None:
        client_ip='None'
    username=as_text((attempted and newGet(event,'context,username')) or newGet(event,'user,username'))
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
                since=None, until=None, params=None, attempted=False):
    """Parcourt les événements (pages, tri -created), filtre localement, affiche
    `render(event, username, brand, client_ip, action)` pour chacun (limite 0 = aucune ;
    hide : applique la clé hideuser ; date_min/date_max : datetime UTC, bornes incluses, sur
    la date ; since/until : datetime avec fuseau, bornes incluses, sur l'instant ;
    params : préfiltrage serveur, par défaut event_params(cfg, flt))."""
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
        for event in events:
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
            if not event_selected(flt, event, username, brand, client_ip, action):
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
