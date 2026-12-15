# Module commun à last-authentik et authentik-ctl (doit rester à côté des scripts).
# Pas d'état global caché : la configuration et les caches vivent dans un objet Config.

import configparser
import warnings
# requests système (apt) + urllib3/chardet plus récents (pip) : avertissement
# RequestsDependencyWarning à chaque lancement ; masqué, lui seul.
# (doit rester AVANT l'import de requests)
warnings.filterwarnings("ignore", message=r"urllib3 \(.*\) or chardet \(.*\) doesn't match a supported version")
import requests
import argparse
import json
from datetime import datetime
import ipaddress
import os
import re
import sys
import uuid

def parse_date(date_str):
    try:
        return datetime.strptime(date_str, "%Y-%m-%d")
    except ValueError:
        raise argparse.ArgumentTypeError(f"date invalide : {date_str!r} (attendu AAAA-MM-JJ)")

def parse_uuid(value):
    """uuid de session, normalisé ; refuse toute autre chaîne (elle irait dans le chemin du DELETE)."""
    try:
        return str(uuid.UUID(value))
    except ValueError:
        raise argparse.ArgumentTypeError(f"uuid de session invalide : {value!r}")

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

def load_config(section, script, version):
    """Lit ~/.authentikrc, section `section`. Fichier, section, url ou token absent :
    message sur stderr, code 4. Initialise Sentry (release `script@version`) si un dsn
    est configuré (celui de la section, sinon celui de [authentik])."""
    cfgfile = os.path.expanduser("~/.authentikrc")
    if os.path.exists(cfgfile) and os.path.isfile(cfgfile):
        config = configparser.ConfigParser(interpolation=None)
        config.read(cfgfile)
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
        import sentry_sdk
        cfg.sentry = sentry_sdk
        sentry_sdk.init(
            dsn=cfg.dsn,
            environment="production",
            release=f"{script}@{version}",
            # Set traces_sample_rate to 1.0 to capture 100%
            # of transactions for performance monitoring.
            # We recommend adjusting this value in production.
            traces_sample_rate=1.0
            )

    cfg.url             = config.get(section, 'url',fallback=None)
    cfg.token           = config.get(section, 'token',fallback=None)
    cfg.excluding       = config.get(section,'nouseractip',fallback=None)
    cfg.query_event     = config.get(section,'query_event', fallback="/api/v3/events/events/")
    cfg.query_authsess  = config.get(section,'query_authsess', fallback="/api/v3/core/authenticated_sessions/")
    cfg.query_users     = config.get(section,'query_users', fallback="/api/v3/core/users/")
    cfg.timeout         = config.getfloat(section,'timeout',fallback=30)
    cfg.page_size       = config.getint(section,'page_size',fallback=100)
    hideusertmp         = config.get(section,'hideuser',fallback='')
    cfg.hideuser        = [h.strip().lower() for h in hideusertmp.split(',') if h.strip()]

    for key, val in (('url', cfg.url), ('token', cfg.token)):
        if not val:
            print(f'Clé {key} absente ou vide dans [{section}] de {cfgfile}', file=sys.stderr)
            sys.exit(4)
    cfg.url = cfg.url.rstrip('/')

    cfg.event_limit = int(config.get(section,'event_limit',fallback='20'))
    cfg.headers = {
        'Authorization': f'Bearer {cfg.token}',
        'Accept': 'application/json'
        }
    cfg.users_cache = {}
    cfg.users_warned = False
    return cfg

# 📡 Requêtes API

def _network_error(cfg, e):
    if cfg.dsn:
        cfg.sentry.capture_exception(e)
    print(f"Erreur réseau : {e}", file=sys.stderr)
    sys.exit(3)

def api_get(cfg, path, params=None, soft=False):
    """GET JSON sur l'API. Erreur réseau : code 3. HTTP ≠ 200 ou réponse non JSON :
    code 5, ou None si soft (l'appelant se débrouille)."""
    try:
        response = requests.get(f"{cfg.url}{path}", params=params, headers=cfg.headers, timeout=cfg.timeout)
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

def api_request(cfg, method, path):
    """Requête brute (réponse rendue telle quelle) ; erreur réseau : code 3."""
    try:
        return requests.request(method, f"{cfg.url}{path}", headers=cfg.headers, timeout=cfg.timeout)
    except requests.RequestException as e:
        _network_error(cfg, e)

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
    """Utilisateur (dict) d'après son pk, mis en cache ; {} si illisible (droits du jeton)."""
    if pk not in cfg.users_cache:
        d = api_get(cfg, f"{cfg.query_users}{pk}/", soft=True) if pk is not None else None
        if not isinstance(d, dict):
            d = {}
            if pk is not None and not cfg.users_warned:
                print(f"Avertissement : utilisateurs illisibles via {cfg.query_users} (droits du jeton ?), affichés #pk", file=sys.stderr)
                cfg.users_warned = True
        cfg.users_cache[pk] = d
    return cfg.users_cache[pk]

def session_names(cfg, sess):
    """(nom d'utilisateur, email en minuscules, ip) d'une session."""
    upk = sess.get('user')
    info = user_info(cfg, upk)
    username = info.get('username') or (f'#{upk}' if upk is not None else 'None')
    return username, (info.get('email') or '').lower(), sess.get('last_ip') or 'None'

def session_line(sess, username, ip):
    ua = sess.get('user_agent') or {}
    browser = newGet(ua, 'user_agent,family') or ''
    major = newGet(ua, 'user_agent,major')
    osname = newGet(ua, 'os,family') or ''
    uad = f"{browser}{' '+str(major) if major else ''}/{osname}" if browser or osname else ''
    geo = sess.get('geo_ip') or {}
    geod = ' '.join(str(g) for g in (geo.get('country'), geo.get('city')) if g)
    return f"{username[:20]:20} {ip[:15]:15} {(sess.get('last_used') or '')[:19]:19} → {(sess.get('expires') or '')[:19]:19}  {uad[:25]:25} {geod[:20]:20} ({sess.get('uuid','')})"

def fetch_sessions(cfg, soft=False):
    """Toutes les sessions authentifiées, la plus récemment utilisée d'abord.
    soft : None si une page est illisible (HTTP ≠ 200, non JSON) au lieu du code 5."""
    sessions = []
    spage = 1
    sparams = {'page_size': cfg.page_size} if cfg.page_size > 0 else {}
    while spage:
        data = api_get(cfg, cfg.query_authsess, params={**sparams, 'page': spage}, soft=soft)
        if data is None:
            return None
        sessions += data.get('results', [])
        spage = (data.get('pagination') or {}).get('next') or 0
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

def confirm(question, yes=False):
    """Vrai si yes ou réponse o/oui/y/yes ; Ctrl-C : arrêt, code 1."""
    if yes:
        return True
    try:
        answer = input(question)
    except EOFError:
        answer = ''
    except KeyboardInterrupt:
        print("\nInterrompu : rien d'autre n'est révoqué.", file=sys.stderr)
        sys.exit(1)
    return answer.strip().lower() in ('o', 'oui', 'y', 'yes')

def delete_session(cfg, sid):
    """DELETE d'une session ; vrai si révoquée."""
    r = api_request(cfg, 'DELETE', f"{cfg.query_authsess}{sid}/")
    if r.status_code in (200, 202, 204):
        print(f"{sid} : révoquée")
        return True
    print(f"{sid} : révocation refusée : HTTP {r.status_code} {r.reason} : {r.text[:300]}", file=sys.stderr)
    return False

def revoke_sessions(cfg, sids, full=False, yes=False):
    """Révoque chaque session donnée (DELETE), après l'avoir lue et affichée.
    Rend le nombre de sessions non révoquées (refusée, introuvable, échec)."""
    failed = 0
    for sid in dict.fromkeys(sids):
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
        if not delete_session(cfg, sid):
            failed += 1
    return failed

def revoke_user_sessions(cfg, users, full=False, yes=False):
    """Pour chaque utilisateur (nom comparé sans casse, ou #pk), liste ses sessions
    puis les révoque après une confirmation unique. Utilisateur sans session : rien
    à faire, pas un échec. Rend le nombre de sessions non révoquées."""
    failed = 0
    sessions = fetch_sessions(cfg)
    for target in dict.fromkeys(u.lower() for u in users):
        mine = [x for x in sessions if session_names(cfg, x)[0].lower() == target]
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
        for sess in mine:
            sid = sess.get('uuid')
            try:
                sid = str(uuid.UUID(str(sid)))
            except ValueError:
                print(f"{sid!r} : uuid de session invalide renvoyé par le serveur, ignorée", file=sys.stderr)
                failed += 1
                continue
            if not delete_session(cfg, sid):
                failed += 1
    return failed

# 📜 Événements

def event_params(cfg, flt):
    """Préfiltrage côté serveur : seulement des filtres dont le résultat contient
    toujours celui du filtrage local (qui reste appliqué). Paramètre inconnu d'une
    version d'Authentik = ignoré par le serveur, donc sans risque.
     - action    : icontains (≥ 2024.2) ⊇ égalité locale ; une seule valeur -a
     - client_ip : égalité ; une seule --ip, IP valide (sinon erreur SQL inet)
     - ordering  : -created (déjà le défaut) → arrêt anticipé sur --date-min
    Non envoyés : username (sensible à la casse côté serveur), brand_name (nom
    complet, local = suffixe), id (search = langage de requête selon version)."""
    params = {'ordering': '-created'}
    if cfg.page_size > 0:
        params['page_size'] = cfg.page_size
    if flt.actions and len(flt.actions) == 1:
        params['action'] = flt.actions[0]
    if flt.ip_raw and len(flt.ip_raw) == 1:
        try:
            ipaddress.ip_address(flt.ip_raw[0])
            params['client_ip'] = flt.ip_raw[0]
        except ValueError:
            pass
    return params

def event_brand(event):
    """brand affiché : "Brand authentik.santeol.com" → "authentik.santeol.com", "Default brand" → "Default"."""
    brand=(event.get('brand') or {}).get('name') or 'None'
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
    client_ip=event.get('client_ip','None')
    if client_ip == None:
        client_ip='None'
    username=(attempted and newGet(event,'context,username')) or newGet(event,'user,username')
    if username == None:
        username= 'None'
    else:
        username=username.lower()
    return username, event_brand(event), client_ip, event.get('action') or ''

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
    email=(newGet(event,'user,email') or '').lower()
    if flt.emails and not email in flt.emails:
        return False
    if flt.noemails and email in flt.noemails:
        return False
    return True

def event_hidden(cfg, username, brand):
    """Vrai si la clé hideuser masque cet utilisateur sur ce brand (`utilisateur%brand`, sans casse)."""
    return f'{username}%{brand}'.lower() in cfg.hideuser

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
    while not done:
        data = api_get(cfg, cfg.query_event, params={**params, 'page': page})
        events = data.get('results', [])

        # 🔍 Filtrage
        for event in events:
            if date_min or date_max:
                created = event.get("created")
                if not created:
                    continue
                event_date = datetime.strptime(created[:10], "%Y-%m-%d")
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

        pagination=data.get("pagination",{})
        if pagination.get("next") and not done:
            page=pagination["next"]
        else:
            break
