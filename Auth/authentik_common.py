# Module commun à last-authentik et authentik-ctl (doit rester à côté des scripts).
# Pas d'état global caché : la configuration et les caches vivent dans un objet Config.

import configparser
import contextlib
import math
import signal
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
import sys
import uuid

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
    if os.path.exists(cfgfile) and os.path.isfile(cfgfile):
        config = configparser.ConfigParser(interpolation=None)
        try:
            config.read(cfgfile)
        except (configparser.Error, UnicodeDecodeError) as e:   # syntaxe INI invalide, encodage
            print(f'Fichier de configuration invalide {cfgfile} : {e}', file=sys.stderr)
            sys.exit(4)
    else:
        print(f'No config file {cfgfile}', file=sys.stderr)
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
            where = '[authentik]' if section == 'authentik' else f'[{section}] (ou [authentik])'
            print(f'Valeur invalide pour dsn dans {where} de {cfgfile} : {shown!r} ({e})', file=sys.stderr)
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

def _http(method, url, **kwargs):
    with _sigpipe_ignored():
        return requests.request(method, url, **kwargs)

def _network_error(cfg, e):
    if cfg.dsn:
        cfg.sentry.capture_exception(e)
    print(f"Erreur réseau : {e}", file=sys.stderr)
    sys.exit(3)

def api_get(cfg, path, params=None, soft=False):
    """GET JSON sur l'API. Erreur réseau : code 3. HTTP ≠ 200 ou réponse non JSON :
    code 5, ou None si soft (l'appelant se débrouille)."""
    try:
        response = _http('GET', f"{cfg.url}{path}", params=params, headers=cfg.headers, timeout=cfg.timeout)
    except requests.RequestException as e:
        _network_error(cfg, e)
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

def api_request(cfg, method, path, json=None, params=None):
    """Requête brute (réponse rendue telle quelle) ; erreur réseau : code 3.
    json : corps JSON (Content-Type posé par requests) ; params : paramètres d'URL."""
    try:
        return _http(method, f"{cfg.url}{path}", params=params, json=json, headers=cfg.headers, timeout=cfg.timeout)
    except requests.RequestException as e:
        _network_error(cfg, e)

def api_try(cfg, method, path, json=None, params=None):
    """Comme api_request, sans arrêt sur erreur réseau : (réponse, None) ou (None, exception).
    Pour une requête dont l'effet doit être vérifié après une erreur (PATCH d'un compte)."""
    try:
        return _http(method, f"{cfg.url}{path}", params=params, json=json, headers=cfg.headers, timeout=cfg.timeout), None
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
        self.ips         = [i.lower() for i in ip] if ip else None
        self.noips       = [i.lower() for i in exclude_ip] if exclude_ip else None
        self.ip_raw      = ip      # tel que saisi (préfiltrage serveur)
        self.ids         = id
        # exclusions `utilisateur:action:ip` (clé nouseractip) ; None = aucune
        self.excludes    = [x.strip().lower() for x in excluding.split(',') if x.strip()] if excluding else None

# 👤 Sessions authentifiées

def user_info(cfg, pk):
    """Utilisateur (dict) d'après son pk, mis en cache ; {} si illisible (affiché #pk). Avertissement
    unique « utilisateurs illisibles » seulement si le serveur refuse le jeton (HTTP 401 ou 403)."""
    if pk not in cfg.users_cache:
        d = None
        if pk is not None:
            r = api_request(cfg, 'GET', f"{cfg.query_users}{pk}/")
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
    return cfg.users_cache[pk]

def session_names(cfg, sess):
    """(nom d'utilisateur, email en minuscules, ip) d'une session."""
    upk = sess.get('user')
    info = user_info(cfg, upk)
    username = as_text(info.get('username')) or (f'#{upk}' if upk is not None else 'None')
    return username, (as_text(info.get('email')) or '').lower(), as_text(sess.get('last_ip')) or 'None'

def session_line(sess, username, ip):
    ua = sess.get('user_agent') or {}
    browser = newGet(ua, 'user_agent,family') or ''
    major = newGet(ua, 'user_agent,major')
    osname = newGet(ua, 'os,family') or ''
    uad = f"{browser}{' '+str(major) if major else ''}/{osname}" if browser or osname else ''
    geo = sess.get('geo_ip') or {}
    geod = ' '.join(str(g) for g in (geo.get('country'), geo.get('city')) if g)
    return f"{username[:20]:20} {ip[:15]:15} {(as_text(sess.get('last_used')) or '')[:19]:19} → {(as_text(sess.get('expires')) or '')[:19]:19}  {uad[:25]:25} {geod[:20]:20} ({sess.get('uuid','')})"

def fetch_sessions(cfg, soft=False):
    """Toutes les sessions authentifiées (une par uuid), la plus récemment utilisée d'abord.
    soft : None si une page est illisible (HTTP ≠ 200, non JSON, forme inattendue) au lieu du code 5."""
    sessions = []
    spage = 1
    sparams = {'page_size': cfg.page_size} if cfg.page_size > 0 else {}
    while spage:
        data = api_get(cfg, cfg.query_authsess, params={**sparams, 'page': spage}, soft=soft)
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

def list_sessions(cfg, flt, limit, full=False, hide=False):
    """Sessions authentifiées, la plus récemment utilisée d'abord (filtres flt, limite 0 = aucune ;
    hide : masque les utilisateurs de la clé hideuser, partie avant `%`, sans casse).
    Aucun filtre envoyé au serveur : user__username y est sensible à la casse et
    last_ip est un texte exact en 2024.2 ; les sessions sont peu nombreuses."""
    sessions = fetch_sessions(cfg)
    shown = 0
    hidden = hidden_users(cfg) if hide else ()
    for sess in sessions:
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
        if flt.ips and not ip.lower() in flt.ips:
            continue
        if flt.noips and ip.lower() in flt.noips:
            continue
        if limit and shown >= limit:
            break
        print(session_line(sess, username, ip))
        if full:
            print(json.dumps(sess, indent=2))
        shown += 1

# 🗑️ Révocation

def confirm(question, yes=False, interrupted="Interrompu : rien d'autre n'est révoqué."):
    """Vrai si yes ou réponse o/oui/y/yes ; Ctrl-C : message `interrupted`, arrêt, code 1."""
    if yes:
        return True
    try:
        answer = input(question)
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
        print(f"{sid} : erreur réseau pendant l'envoi ({neterr}) : relecture de la session", file=sys.stderr)
        gone = _session_gone(cfg, sid)
        if gone is None:
            _network_error(cfg, neterr)   # code 3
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
            print(f"{sid} : état incertain (la suppression a pu être appliquée) ; relancer `authentik-ctl revoke {sid} -y` pour vérifier", file=sys.stderr)
        elif phase == 'avant':
            print(f"{sid} : non révoquée", file=sys.stderr)
        rest = todo[idx + 1:]
        if rest:
            print(f"Non traitées : {' '.join(rest)}", file=sys.stderr)
    try:
        for idx, sid in enumerate(todo):
            phase = 'avant'
            r = api_request(cfg, 'GET', f"{cfg.query_authsess}{sid}/")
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
    def stop_notice():
        if label is not None:
            if phase == 'filet':
                print(f"{label} : sessions révoquées, mais vérification des sessions restantes interrompue ; relancer `authentik-ctl revoke-user {shlex.quote(label)} -y` pour la terminer", file=sys.stderr)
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
        sessions = fetch_sessions(cfg)
        done_pks = set()
        for idx, label in enumerate(labels):
            phase = 'avant'
            mine, k, inflight = [], 0, None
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
            mine = [x for x in sessions if str(x.get('user')) == str(pk)]
            if not mine:
                print(f"{target} : aucune session")
                continue
            for sess in mine:
                username, _, ip = session_names(cfg, sess)
                print(session_line(sess, username, ip))
                if full:
                    print(json.dumps(sess, indent=2))
            if not confirm(f"Révoquer ces {len(mine)} session(s) de {target} ? [o/N] ", yes):
                print(f"{target} : {len(mine)} session(s) non révoquée(s)")
                failed += len(mine)
                continue
            phase = 'envoi'
            while k < len(mine):
                sid = mine[k].get('uuid')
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
            phase = 'filet'
            if not sweep_sessions(cfg, target, pk):
                failed += 1
            phase, mine, k = 'avant', [], 0
    except KeyboardInterrupt:
        print("\nInterrompu.", file=sys.stderr)
        stop_notice()
        sys.exit(1)
    except SystemExit as e:
        if e.code == 3:   # erreur réseau (_network_error), le message est déjà affiché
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
        expires = parse_created(sess.get('expires'))
        if expires is not None and expires < now:
            continue
        mine.append(sess)
    return mine

def _users_query(cfg, params):
    """Utilisateurs d'une requête de liste, toutes pages lues : (liste, None), ou (None, motif) si HTTP ≠ 200 / non JSON."""
    users = []
    page = 1
    sparams = {'page_size': cfg.page_size} if cfg.page_size > 0 else {}
    while page:
        r = api_request(cfg, 'GET', cfg.query_users, params={**params, **sparams, 'page': page})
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
        r = api_request(cfg, 'GET', f"{cfg.query_users}{pk}/")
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

def current_user_pk(cfg):
    """pk du compte du jeton (users/me/, lu une seule fois). Réponse `{"user": {...}}` (source
    d'Authentik, main et 2024.2) ; un objet utilisateur direct est accepté aussi.
    Illisible : avertissement unique, None (l'appelant refuse alors toute désactivation)."""
    if not cfg.me_read:
        cfg.me_read = True
        r = api_request(cfg, 'GET', f"{cfg.query_users}me/")
        data = None
        if r.status_code == 200:
            try:
                data = r.json()
            except ValueError:
                pass
        me = data.get('user') if isinstance(data, dict) and isinstance(data.get('user'), dict) else data
        if isinstance(me, dict) and me.get('pk') is not None:
            cfg.me_pk = me['pk']
        else:
            print(f"Avertissement : compte du jeton illisible via {cfg.query_users}me/ (HTTP {r.status_code}) : impossible d'exclure l'auto-désactivation, désactivations refusées", file=sys.stderr)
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

def sweep_sessions(cfg, label, pk):
    """Filet après désactivation : relit les sessions et révoque (DELETE) celles qui restent
    pour ce pk (le serveur doit les avoir supprimées ; vérifié, pas supposé). Vrai si tout va bien
    (sessions illisibles = faux : l'absence de session n'est pas prouvée)."""
    sessions = fetch_sessions(cfg, soft=True)
    if sessions is None:
        print(f"{label} : sessions illisibles, impossible de vérifier qu'il n'en reste pas", file=sys.stderr)
        return False
    ok = True
    revoked = 0
    for sess in active_sessions(sessions, pk):
        sid = sess.get('uuid')
        try:
            sid = str(uuid.UUID(str(sid)))
        except ValueError:
            print(f"{sid!r} : uuid de session invalide renvoyé par le serveur, ignorée", file=sys.stderr)
            ok = False
            continue
        done = delete_session(cfg, sid, gone_ok=True)   # None : déjà partie, succès non compté
        if done:
            revoked += 1
        elif done is not None:
            ok = False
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
        rerun = f"relancer `authentik-ctl {cmd} {shlex.quote(label)} -y`"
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
                    print(f"{label} : erreur réseau pendant l'envoi ({neterr}) : relecture du compte", file=sys.stderr)
                    state = _user_state(cfg, pk)
                    if state is None:
                        _network_error(cfg, neterr)   # code 3 ; stop_notice dit l'état incertain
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

def raw_line(event, username, brand, client_ip, action):
    """Ligne d'affichage brute d'un événement."""
    outPost=newGet(event,"context,outpost,instance,name") or ''
    There=newGet(event,'context,authorized_application,name') or ''
    what=f'{There}\\{outPost}\\{action}'
    whatd=f"{what[:20]:20}"
    affna=f"{username}({newGet(event,'context,auth_method_args,source,name') or ''})"
    return f"{brand[:15]:15} {affna[:20]:20}\t{client_ip[:15]:15}({whatd})\t{event.get('created')}\t({event.get('pk','')})"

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
    if flt.ips and not client_ip.lower() in flt.ips:
        return False
    if flt.noips and client_ip.lower() in flt.noips:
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
    data = api_get(cfg, cfg.query_event, params={**params, 'page': page})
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
                if since and created < since:
                    done=True
                    break
                if until and created > until:
                    continue

            username, brand, client_ip, action = event_fields(event, attempted)
            if not event_selected(flt, event, username, brand, client_ip, action):
                continue

            if limit and shown >= limit:
                done=True
                break
            if hide and event_hidden(cfg, username, brand):
                continue
            # 🖨️ Affichage des logs
            print(render(event, username, brand, client_ip, action))
            if full:
                print(json.dumps(event, indent=2))
            shown+=1

        if next_page and not done:
            page=next_page
        else:
            break
