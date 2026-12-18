#!/usr/bin/env node
// Test de l'UI (spec-ui-deep-links, UI >= 1.14.0) — sans dépendance ; DOM et API simulés pour les parties interactives.
// Extrait les fonctions pures routePath/parseRoute/pageTitle de borgHelperWWW_ui.html et vérifie la
// matrice d'adresses (analyse, adresses invalides, aller-retour d'encodage état -> adresse -> état) et
// le titre de l'onglet de chaque page (UI >= 1.15.0). Puis, DOM et API simulés : badges, fin de Bkp, actions, carte,
// et graphiques de la page Historique (tous construits, séries, archives supprimées, sans lignes, blocs HTML ;
// chargements croisés, rechargement, réponses en erreur, échec partiel, bibliothèque absente ; UI >= 1.24.0 : axe temporel,
// premier Prune, avec la vraie Chart.js de vendor/chartjs sur un canvas simulé) ; bandeau de nettoyage ; UI >= 1.24.1 :
// messages d'erreur (respError) de l'explorateur, de sa recherche et des autres pages (403 capturé, JSON illisible).
// UI >= 1.25.0 (story 86b) : mode dossier — liste, barre de liens et Notifications groupées par fichier de conf (rc_order),
// repli mémorisé ; mode -C : rendu de 1.24.3 à l'octet près.
// UI >= 1.29.0 (story 104) : page de garde rapide — un /access et un /report par chargement, aucun appel par carte, cartes « ⏳ » avant
// /report, connexion validée par /access, carte sans historique.
// UI >= 1.30.0 (story 104d) : la liste lit GET /frontpage (facettes du serveur) — cartes `stale` (ligne précédente marquée « ⏳ ») et `pending`, relecture
// toutes les 2 s au plus 60 s (horloge simulée), Rafraîchir, arrêts, fin de Bkp.
//
//   node borgHelperWWW_ui_test.js [chemin/vers/borgHelperWWW_ui.html]
//
// Code de sortie 0 si tout passe, 1 sinon.
'use strict';
const fs=require('fs'), path=require('path');

const htmlPath=process.argv[2]||path.join(__dirname,'borgHelperWWW_ui.html');
const src=fs.readFileSync(htmlPath,'utf8');

// Corps d'une fonction top-level par appariement d'accolades (ces deux fonctions n'en contiennent
// aucune dans leurs chaînes).
function grab(name){
  const i=src.indexOf('function '+name+'(');
  if(i<0) throw new Error(`function ${name}( introuvable dans ${htmlPath}`);
  let depth=0, j=src.indexOf('{',i);
  for(;;j++){
    if(src[j]==='{') depth++;
    else if(src[j]==='}' && --depth===0) break;
  }
  return src.slice(i,j+1);
}
const {routePath,parseRoute,pageTitle}=new Function(grab('routePath')+'\n'+grab('parseRoute')+'\n'+grab('pageTitle')
  +'\nreturn {routePath,parseRoute,pageTitle};')();

let fail=0;
let step='', finished=false;   // étape dont une promesse du décor est attendue ; une promesse jamais résolue vide la boucle d'événements : voir beforeExit (aucun délai)
process.on('beforeExit',()=>{ if(!finished){ console.log('FAIL '+(step||'(étape inconnue)')+' (promesse jamais résolue)'); process.exitCode=1; } });
function eq(name,got,want){
  const ok=JSON.stringify(got)===JSON.stringify(want);
  if(!ok) fail++;
  console.log((ok?'OK  ':'FAIL')+' '+name+(ok?'':' → '+JSON.stringify(got)+' ≠ '+JSON.stringify(want)));
}
// Aller-retour : l'adresse produite pour un état redonne exactement cet état.
function roundTrip(name,st){
  const u=routePath(st);
  const url=new URL(u,'https://h');
  const p=parseRoute(url.pathname,url.search);
  eq(name+' ['+u+']',{view:p.view,nick:p.nick,depot:p.depot,path:p.path,archive:p.archive,changes:p.changes??null},
     {view:st.view,nick:st.nick,depot:st.depot,path:st.path,archive:st.archive,changes:st.changes??null});
}

// État -> adresse
eq('liste',routePath({view:'view-machines'}),'/');
eq('connexion : pas d\'adresse',routePath({view:'view-login'}),null);
eq('chemin avec / de tête et doublés',routePath({view:'view-browse',nick:'s',path:'/etc//x/',archive:null}),'/explorer/s/etc/x');
eq('nick avec / encodé',routePath({view:'view-detail',nick:'a/b'}),'/serveur/a%2Fb');
// borgHelperWWW 1.32.0 (story 86) : mode dossier, nick exposé « préfixe:nick » — adresse encodée, relue telle quelle
eq('nick préfixé (mode dossier) encodé',routePath({view:'view-detail',nick:'web:db'}),'/serveur/web%3Adb');
roundTrip('nick préfixé : serveur',{view:'view-detail',nick:'web:db'});
roundTrip('nick préfixé : explorateur',{view:'view-browse',nick:'mail:db',path:'etc/x',archive:null,changes:null});
eq('nick préfixé non encodé (lien tapé)',parseRoute('/historique/web:db',''),{view:'view-history',nick:'web:db'});
// UI 1.24.3 : conseil du badge « base non chiffrée » — commande CLI juste en mode dossier (rc du préfixe nommé, nick nu, aucun chemin)
const dbEncryptCmd=new Function(grab('dbEncryptCmd')+'\nreturn dbEncryptCmd;')();
eq('badge base non chiffrée : nick nu (mode -C)',dbEncryptCmd('srv'),'borgHelper -c DbEncrypt -n srv -y');
eq('badge base non chiffrée : préfixe:nick -> -C <rc du préfixe>, nick nu',dbEncryptCmd('web:db'),
   'borgHelper -C <rc du préfixe web> -c DbEncrypt -n db -y');

// Adresse -> état
eq('racine',parseRoute('/',''),{view:'view-machines'});
eq('serveur',parseRoute('/serveur/srv',''),{view:'view-detail',nick:'srv'});
eq('historique',parseRoute('/historique/secret',''),{view:'view-history',nick:'secret'});
eq('notifications',parseRoute('/notifications',''),{view:'view-notifications'});
eq('explorateur, racine',parseRoute('/explorer/srv',''),{view:'view-browse',nick:'srv',path:'',archive:null,changes:null});
eq('explorateur, répertoire',parseRoute('/explorer/srv/etc/nginx',''),{view:'view-browse',nick:'srv',path:'etc/nginx',archive:null,changes:null});
eq('archive épinglée',parseRoute('/explorer/srv/etc','?archive=srv-2026-09-01T0200'),
   {view:'view-browse',nick:'srv',path:'etc',archive:'srv-2026-09-01T0200',changes:null});
// Mode changements (UI >= 1.16.0)
eq('changements : adresse',routePath({view:'view-browse',nick:'srv',path:'etc',archive:null,changes:{from:'a 1',to:'a#2'}}),
   '/explorer/srv/etc?depuis=a%201&jusqua=a%232');
eq('changements : lecture',parseRoute('/explorer/srv/etc','?depuis=a%201&jusqua=a%232'),
   {view:'view-browse',nick:'srv',path:'etc',archive:null,changes:{from:'a 1',to:'a#2'}});
eq('changements prioritaires sur archive',parseRoute('/explorer/srv','?archive=x&depuis=a&jusqua=b').changes,{from:'a',to:'b'});
eq('changements : une seule borne ignorée',parseRoute('/explorer/srv','?depuis=a').changes,null);
eq('nick avec / relu',parseRoute('/serveur/a%2Fb',''),{view:'view-detail',nick:'a/b'});

// Page Dépôt (UI 1.35.0, story 123b) : id = repo_key dans l'adresse, champ `depot` (jamais `nick` : applyRoute ne le contrôle pas comme un nick)
const RK='0123456789abcdef01234567';
eq('dépôt : adresse',routePath({view:'view-depot',depot:RK}),'/depot/'+RK);
eq('dépôt : lecture',parseRoute('/depot/'+RK,''),{view:'view-depot',depot:RK});
eq('dépôt : jamais de champ nick',Object.keys(parseRoute('/depot/'+RK,'')).includes('nick'),false);
roundTrip('dépôt',{view:'view-depot',depot:RK});
roundTrip('dépôt : id encodé',{view:'view-depot',depot:'a b/c?#é%'});
eq('titre dépôt',pageTitle({view:'view-depot',depot:RK}),'📦 Dépôt 01234567'+' — borgHelperWWW');

// Adresses invalides -> liste (l'UI remplace l'adresse par /)
for(const bad of ['/xyz','/explorer','/explorer/','/serveur','/serveur/a/b','/historique',
                  '/historique/a/b','/notifications/x','/%E0%A4%A','/depot','/depot/','/depot/a/b','/depot/%E0%A4%A'])
  eq('invalide '+bad,parseRoute(bad,''),{view:'view-machines',invalid:true});

// Aller-retour d'encodage (espace, é, #, ?, &, =, %)
roundTrip('encodage explorateur',{view:'view-browse',nick:'srv é #1',path:'mes docs/été #?/a&b=c%20',archive:'arch #?&=é'});
roundTrip('encodage historique',{view:'view-history',nick:'n ?#é'});
roundTrip('encodage changements',{view:'view-browse',nick:'s é',path:'a b/c#',archive:null,changes:{from:'x&y=z ?',to:'é/2'}});
roundTrip('encodage serveur',{view:'view-detail',nick:'n:x %'});
roundTrip('explorateur racine sans archive',{view:'view-browse',nick:'srv',path:'',archive:null});

// Titre de l'onglet
const T=' — borgHelperWWW';
eq('titre connexion',pageTitle({view:'view-login'}),'Connexion'+T);
eq('titre liste',pageTitle({view:'view-machines'}),'Serveurs'+T);
eq('titre serveur',pageTitle({view:'view-detail',nick:'srv'}),'🖥 srv'+T);
eq('titre historique',pageTitle({view:'view-history',nick:'srv'}),'📜 srv — Historique'+T);
eq('titre notifications',pageTitle({view:'view-notifications'}),'🔔 Notifications'+T);
eq('titre explorateur racine',pageTitle({view:'view-browse',nick:'srv',path:'',archive:null}),'🗂 srv:/'+T);
eq('titre explorateur répertoire',pageTitle({view:'view-browse',nick:'srv',path:'/etc//nginx/',archive:null}),'🗂 srv:/etc/nginx'+T);
eq('titre explorateur changements',pageTitle({view:'view-browse',nick:'srv',path:'etc',archive:null,changes:{from:'a1',to:'a2'}}),'🗂 srv:/etc (a1 → a2)'+T);
eq('titre explorateur archive',pageTitle({view:'view-browse',nick:'srv',path:'etc',archive:'srv-2026'}),'🗂 srv:/etc @ srv-2026'+T);

// Dépôts externes, état de construction et fin de Bkp (UI >= 1.19.0) : opAllowed, stateBadges, pollAccess extraites,
// DOM et API simulés. Les variables globales de la page (myAccess, currentViewId, currentNick) vivent dans la fermeture.
(async ()=>{
  const calls={reload:[],actions:0,badges:0}; let next=null, hidden=false;
  const env={document:{get hidden(){ return hidden; }},getApiKey:()=>'k',escapeAttr:s=>String(s),
    refreshStateBadges:()=>{ calls.badges++; },reloadMachineCard:n=>{ calls.reload.push(n); },
    renderActionList:()=>{ calls.actions++; },probePullNicks:()=>{ calls.probes=(calls.probes||0)+1; }};
  let now=1e6;
  const ui=new Function('env',`let {document,getApiKey,escapeAttr,refreshStateBadges,reloadMachineCard,renderActionList,probePullNicks}=env;
    let myAccess=null, currentViewId='view-machines', currentNick=null, pollBusy=false;
    const pendingBkp={}, bkpProbe={}, Date={now:()=>env.now(),parse:x=>env.parse(x)};
    let machinesLoading=false; const machinesReloadAfter=new Set();   // story 104 (revue 1, E-3)
    const loadMyAccess=async()=>{ myAccess=env.next(); return myAccess; };
    let allowDestructive=env.destr; const LEVEL_RANK={none:0,read:1,write:2,admin:3};
    ${grab('opAllowed')}
${grab('bkpPruneState')}
${grab('bkpAbsentTitle')}
${grab('stateBadges')}
${grab('bkpRef')}
${grab('notePendingBkp')}
${grab('requestCardReload')}
async ${grab('pollAccess')}
    return {opAllowed,bkpPruneState,setDestr:v=>{ allowDestructive=v; },stateBadges,pollAccess,notePendingBkp,pending:pendingBkp,probe:bkpProbe,loading:v=>{ machinesLoading=v; },after:()=>[...machinesReloadAfter],set:(a,v,n)=>{ myAccess=a; if(v) currentViewId=v; if(n!==undefined) currentNick=n; }};`)(
    Object.assign(env,{destr:true,next:()=>next,now:()=>now,parse:x=>globalThis.Date.parse(x)}));
  const acc=(o)=>({groups_auth_enabled:false,nicks:o});
  ui.set(null); eq('opAllowed sans /access : tout proposé',ui.opAllowed('x','bkp'),true);
  ui.set(acc({ext:{ops:['read','restore'],external:true},old:{}}));
  eq('opAllowed externe : bkp refusé',ui.opAllowed('ext','bkp'),false);
  eq('opAllowed externe : restore permis',ui.opAllowed('ext','restore'),true);
  eq('opAllowed sans champ ops (ancien serveur) : tout proposé',ui.opAllowed('old','delete'),true);
  ui.set(acc({e:{external:true,ops:['read'],bkp_running:true,build:{state:'partial',pairs_done:1,pairs_total:5,stats_done:2,archives_total:6},
                 rebuild:{state:'complete',pairs_done:5,pairs_total:5}},f:{rebuild:{state:'partial'}},g:{build:{state:'complete'}}}));
  const be=ui.stateBadges('e');
  eq('badges : externe, Bkp en cours, construction 1/5, prête à basculer',
     ['🔗 externe','⏳ Bkp en cours','construction partielle 1/5','prête à basculer'].every(t=>be.includes(t)),true);
  eq('badge reconstruction démarrée (sans build_state)',ui.stateBadges('f').includes('reconstruction démarrée'),true);
  eq('base complète interne : aucun badge',ui.stateBadges('g'),'');
  // UI 1.28.0 (story 118) : sonde du client d'un Bkp tiré — absent : badge gris, info-bulle = dernière ligne de ssh ; joignable,
  // inconnu, jamais sondé : aucun badge
  ui.probe.g={state:'absent',message:'ssh: connect to host c port 22: Connection refused'};
  const bab=ui.stateBadges('g');
  eq('client absent : badge gris « 🔌 client absent », info-bulle avec la ligne de ssh',
     [bab.includes('<span class="badge absent"'),bab.includes('🔌 client absent'),bab.includes('(ssh : ssh: connect to host c port 22: Connection refused)')],[true,true,true]);
  ui.probe.g={state:'inconnu',message:'x@c: Permission denied (publickey).'};
  eq('client inconnu (authentification) : aucun badge',ui.stateBadges('g'),'');
  ui.probe.g={state:'joignable',message:null};
  eq('client joignable : aucun badge',ui.stateBadges('g'),'');
  delete ui.probe.g;
  // UI 1.23.1 (story 59, décisions de l'utilisateur) : état de Status relayé par /access (WWW 1.31.5)
  ui.set(acc({o:{bkp_running:true,bkp_detail:'orphelin'},w:{bkp_running:true,bkp_detail:'en_attente'},
              i:{bkp_running:false,bkp_interrupted:{started_at:'2026-10-06 10:00:00',verifie:true}},
              id:{bkp_running:false,bkp_interrupted:{started_at:'2026-10-06 10:00:00',verifie:false}},
              v:{bkp_running:true,bkp_detail:'en_cours'},n:{bkp_running:null}}));
  const bo=ui.stateBadges('o'), bw=ui.stateBadges('w'), bi=ui.stateBadges('i'), bd=ui.stateBadges('id');
  eq('orphelin : « ⏳ Bkp interrompu, borg create encore actif », jamais « Bkp en cours »',
     [bo.includes('⏳ Bkp interrompu, borg create encore actif'),bo.includes('Bkp en cours')],[true,false]);
  eq("en attente : « ⏳ Bkp en attente de l'Index »",[bw.includes("⏳ Bkp en attente de l'Index"),bw.includes('Bkp en cours')],[true,false]);
  eq('interrompu : « ⚠ Bkp interrompu », title borgHelper arrêté + Index, pas de ⏳',
     [bi.includes('⚠ Bkp interrompu'),bi.includes('title="borgHelper arrêté — fermé au prochain Index si son archive existe"'),bi.includes('⏳')],[true,true,false]);
  eq('interrompu non vérifiable : title du dépôt distant',bd.includes('borgHelper arrêté, borg non vérifiable (dépôt distant) — fermé au prochain Index'),true);
  eq('vivant : « ⏳ Bkp en cours » ; inconnu (null) : aucun badge',[ui.stateBadges('v').includes('⏳ Bkp en cours'),ui.stateBadges('n')],[true,'']);
  ui.set(acc({vi:{bkp_running:true,bkp_detail:'en_attente',bkp_interrupted:{started_at:'2026-10-06 09:00:00',verifie:true}}}));
  const bvi=ui.stateBadges('vi');
  eq('revue : en attente ET ligne interrompue d\'un autre run -> les deux badges',[bvi.includes("⏳ Bkp en attente de l'Index"),bvi.includes('⚠ Bkp interrompu')],[true,true]);
  // Dernier Prune (UI 1.33.0, story 125b, décision 18) : en cours, échec/refus, interrompu, succès avec gain, gain inconnu, ancien serveur
  ui.set(acc({pr:{prune_last:{state:'running',started_at:'2026-12-12T10:00:00+01:00'},prune_running:true},
              pe:{prune_last:{state:'error',code:2,message:'borg prune a échoué : x',started_at:'2026-12-12T10:00:00+01:00',finished_at:'2026-12-12T10:05:00+01:00'}},
              pf:{prune_last:{state:'refused',code:3,message:'KEEP_* absent',started_at:'2026-12-12T10:00:00+01:00',finished_at:'2026-12-12T10:00:01+01:00',last_ok:{finished_at:'2026-12-11T10:00:00+01:00',gain:5000000}}},
              pg:{prune_last:{state:'running',started_at:'2026-12-13T10:00:00+01:00',last_failure:{state:'error',finished_at:'2026-12-12T10:05:00+01:00',code:2,message:'borg prune a échoué : x'},last_ok:{finished_at:'2026-12-11T10:00:00+01:00',gain:0}}},
              ph:{prune_last:{state:'interrupted',started_at:'2026-12-13T10:00:00+01:00',last_failure:{state:'refused',finished_at:'2026-12-12T10:05:00+01:00',code:3,message:'KEEP_* absent'}}},
              pk:{prune_last:{state:'running',started_at:'2026-12-14T10:00:00+01:00',last_failure:{state:'interrupted',finished_at:'2026-12-13T10:00:00+01:00',code:null,message:null}}},
              pm:{prune_last:{state:'ok',finished_at:'2026-12-12T10:05:00+01:00',gain:999950}},
              pj:{prune_last:{state:'interrupted',started_at:'2026-12-13T10:00:00+01:00',finished_at:'2026-12-13T10:00:30+01:00',last_failure:{state:'interrupted',finished_at:'2026-12-13T10:00:30+01:00',code:130}}},
              pi:{prune_last:{state:'interrupted',started_at:'2026-12-12T10:00:00+01:00'}},
              po:{prune_last:{state:'ok',code:0,started_at:'2026-12-12T10:00:00+01:00',finished_at:'2026-12-12T10:05:00+01:00',gain:1200000000}},
              pu:{prune_last:{state:'ok',code:0,finished_at:'2026-12-12T10:05:00+01:00',gain:null,gain_unknown:'before'}},
              pn:{prune_last:null,prune_running:null},pz:{prune_last:{state:'ok',finished_at:'2026-12-12T10:05:00+01:00',gain:0}}}));
  const bpr=ui.stateBadges('pr'), bpe=ui.stateBadges('pe'), bpf=ui.stateBadges('pf'), bpi=ui.stateBadges('pi'), bpo=ui.stateBadges('po');
  eq('Prune en cours : « ⏳ Prune en cours »',bpr.includes('⏳ Prune en cours'),true);
  eq('Prune en échec : « ⚠ Prune en échec », info-bulle date, code, raison',[bpe.includes('⚠ Prune en échec'),bpe.includes('en échec le 12/12 10:05 (code 2) — borg prune a échoué : x')],[true,true]);
  eq('Prune refusé : « ⚠ Prune en échec », « refusé », raison',[bpf.includes('⚠ Prune en échec'),bpf.includes('refusé le 12/12 10:00 (code 3) — KEEP_* absent'),bpf.includes('dernier succès le 11/12 10:00 (−5 Mo)')],[true,true,true]);
  const bpg=ui.stateBadges('pg'), bph=ui.stateBadges('ph'), bpj=ui.stateBadges('pj');
  eq('Prune en cours après un échec : « ⏳ Prune en cours » ET « ⚠ Prune en échec » (last_failure), succès sans gain : pas de signe moins',
     [bpg.includes('⏳ Prune en cours'),bpg.includes('⚠ Prune en échec'),bpg.includes('en échec le 12/12 10:05 (code 2) — borg prune a échoué : x'),bpg.includes('dernier succès le 11/12 10:00 (0 o)'),bpg.includes('−0')],[true,true,true,true,false]);
  eq('Prune interrompu après un refus : « ⚠ Prune interrompu » ET « ⚠ Prune en échec » (refusé)',[bph.includes('⚠ Prune interrompu le 13/12 10:00'),bph.includes('⚠ Prune en échec'),bph.includes('refusé le 12/12 10:05')],[true,true,true]);
  const bpk=ui.stateBadges('pk');
  eq('Prune en cours après un Prune tué (code null) : badge « ⚠ Prune en échec » sans « (code null) », « interrompu le »',[bpk.includes('⚠ Prune en échec'),bpk.includes('code null'),bpk.includes('(code'),bpk.includes('interrompu le 13/12 10:00')],[true,false,false,true]);
  eq('gain 999 950 o : arrondi avant l\'unité, « 1 Mo » (jamais « 1000 Ko »)',[ui.stateBadges('pm').includes('· −1 Mo'),ui.stateBadges('pm').includes('1000')],[true,false]);
  eq('Prune interrompu dont last_failure est lui-même : un seul badge',[bpj.includes('⚠ Prune interrompu'),bpj.includes('Prune en échec')],[true,false]);
  eq('Prune interrompu : « ⚠ Prune interrompu le 12/12 10:00 », ni ⏳ ni « en échec »',[bpi.includes('⚠ Prune interrompu le 12/12 10:00'),bpi.includes('⏳'),bpi.includes('en échec')],[true,false,false]);
  eq('Prune réussi : « ✂ Prune 12/12 10:05 · −1,20 Go », badge discret (pas warn)',[bpo.includes('✂ Prune 12/12 10:05 · −1,2 Go'),bpo.includes('warn')],[true,false]);
  eq('Prune réussi, gain inconnu : « gain inconnu »',ui.stateBadges('pu').includes('✂ Prune 12/12 10:05 · gain inconnu'),true);
  eq('Prune réussi, gain 0 : « 0 o », jamais de signe moins',[ui.stateBadges('pz').includes('· 0 o'),ui.stateBadges('pz').includes('−')],[true,false]);
  eq('ancien serveur (prune_last null ou absent) : aucun badge',[ui.stateBadges('pn'),ui.stateBadges('g')],['','']);
  // UI 1.34.0 (story 125c, décisions 23-25) : case « puis Prune » — bkpPruneState (cochée si after_bkp contient prune ; grisée avec la raison : niveau,
  // ALLOW_DESTRUCTIVE, EXTERNAL_OPS, prune_ready), badge « ⏳ Prune à suivre » (Bkp lancé avec la case) jusqu'à « ⏳ Prune en cours »
  const ok_={level:'admin',ops:['read','restore','prune','delete','bkp'],after_bkp:['prune','index'],prune_ready:null};
  ui.set(acc({a1:ok_,a2:{...ok_,after_bkp:['index']},a3:{...ok_,after_bkp:[]},a4:{...ok_,after_bkp:null},w:{...ok_,level:'write'},
              ex:{...ok_,ops:['read','restore'],external:true},kr:{...ok_,prune_ready:'aucune clé KEEP_* — Prune impossible (règles de rétention requises)'},
              old:{level:'admin'},rd:{...ok_,level:'read'}}));
  const ps=n=>ui.bkpPruneState(n);
  eq('case : admin, AFTER_BKP = Prune,Index -> cochée, active',ps('a1'),{reason:null,checked:true});
  eq('case : AFTER_BKP sans Prune, vide, illisible (null) -> décochée, active (toujours proposée aux ayants droit)',[ps('a2'),ps('a3'),ps('a4')],[{reason:null,checked:false},{reason:null,checked:false},{reason:null,checked:false}]);
  eq('case : niveau écriture -> grisée « Prune réservé aux admins », jamais cochée',[ps('w'),ps('rd').reason],[{reason:'Prune réservé aux admins',checked:false},'Prune réservé aux admins']);
  eq('case : EXTERNAL_OPS sans prune -> grisée avec la raison',ps('ex'),{reason:'Prune non permis sur ce dépôt externe (EXTERNAL_OPS)',checked:false});
  eq('case : prune_ready (rc sans KEEP_*, borgHelper ancien) -> grisée avec ce texte, AFTER_BKP = Prune ne la coche pas',
     ps('kr'),{reason:'aucune clé KEEP_* — Prune impossible (règles de rétention requises)',checked:false});
  eq('case : ancien WWW (sans after_bkp ni prune_ready) -> active, décochée ; nick inconnu : le serveur juge',[ps('old'),ps('zz')],[{reason:null,checked:false},{reason:null,checked:false}]);
  ui.setDestr(false);
  eq('case : ALLOW_DESTRUCTIVE désactivé -> grisée avec la raison',ps('a1'),{reason:'opérations destructives désactivées (ALLOW_DESTRUCTIVE)',checked:false});
  ui.setDestr(true);
  const Z=h=>globalThis.Date.UTC(2026,11,14,h,0,0);   // 2026-12-14 hh:00 Z ; started_at « 10:00+01:00 » = 09:00 Z
  now=Z(8);   // lancement à 08:00 Z
  ui.set(acc({a1:{...ok_,bkp_running:true},a5:{...ok_,bkp_running:true,prune_running:true,prune_last:{state:'running',started_at:'2026-12-14T10:00:00+01:00'}},
              a6:{...ok_,bkp_running:true,prune_running:true,prune_last:{state:'running',started_at:'2026-12-14T08:00:00+01:00'}},   // 07:00 Z : un autre Prune, avant le lancement
              a2:{...ok_}}));
  ui.notePendingBkp('a1',null,true); ui.notePendingBkp('a5',null,true); ui.notePendingBkp('a6',null,true); ui.notePendingBkp('a2',null,false);
  eq('badge « ⏳ Prune à suivre » : Bkp suivi lancé avec la case ; pas pour un Bkp sans la case ; retiré quand le Prune de CE lancement a démarré (postérieur au lancement)',
     [ui.stateBadges('a1').includes('⏳ Prune à suivre'),ui.stateBadges('a5').includes('Prune à suivre'),ui.stateBadges('a5').includes('⏳ Prune en cours'),ui.stateBadges('a2').includes('Prune à suivre')],[true,false,true,false]);
  eq('badge « Prune à suivre » : un AUTRE Prune en cours (démarré avant le lancement) ne le retire pas',[ui.stateBadges('a6').includes('⏳ Prune à suivre'),ui.stateBadges('a6').includes('⏳ Prune en cours')],[true,true]);
  ui.notePendingBkp('a2',null,true);
  eq('deuxième ▶ Backup avec la case : prune retenu, lancement horodaté ; fin du suivi : badge retiré',[ui.pending.a2.prune,ui.pending.a2.at===Z(8),(delete ui.pending.a1,ui.stateBadges('a1').includes('Prune à suivre'))],[true,true,false]);
  delete ui.pending.a2; delete ui.pending.a5; delete ui.pending.a6;
  // résultat du dernier Index (UI 1.19.2) : échec/refus toujours ; « déjà en cours » seulement via HTTP, moins d'1 h
  // Heures écrites par borgHelper ≥ 1.0.149 : ISO avec décalage ; « now » absolu (Date.UTC) : juste dans tout fuseau.
  const fin='2026-09-28T10:00:05+02:00', T0=globalThis.Date.UTC(2026,8,28,8,0,5); now=T0+60000;
  const lf={outcome:'error',code:1,via:'cli',finished_at:'2026-09-28T09:00:00+02:00',message:'x: borg list en échec'};
  ui.set(acc({x:{index_last:{outcome:'error',code:1,via:'http',finished_at:fin,message:"x: période refusée"}},
              r:{index_last:{outcome:'refused',code:3,via:'cli',finished_at:fin,message:''}},
              h:{index_last:{outcome:'busy',code:0,via:'http',finished_at:fin,message:'x: Index déjà en cours'}},
              c:{index_last:{outcome:'busy',code:0,via:'cli',finished_at:fin,message:''}},
              k:{index_last:{outcome:'ok',code:0,via:'cli',finished_at:fin,message:''}},
              hb:{index_last:{outcome:'busy',code:0,via:'http',finished_at:fin,message:'x: Index déjà en cours',last_failure:lf}},
              d:{index_last:{outcome:'deadline',code:0,via:'cli',finished_at:fin,message:'',last_failure:lf}}}));
  const bx=ui.stateBadges('x');
  eq('index_last error : badge ⚠ avec heure et message',[bx.includes('⚠ Index en échec'),bx.includes('2026-09-28 10:00'),bx.includes('période refusée')],[true,true,true]);
  eq('index_last refused : badge ⚠ (refusé, code 3)',ui.stateBadges('r').includes('refusé (code 3)'),true);
  eq('index_last busy via http récent : « rien lancé »',ui.stateBadges('h').includes('rien lancé'),true);
  eq('index_last busy via cron, ok : aucun badge',[ui.stateBadges('c'),ui.stateBadges('k')],['','']);
  const hb=ui.stateBadges('hb');
  eq('error puis busy HTTP : ⚠ gardé (last_failure) + « rien lancé »',[hb.includes('⚠ Index en échec'),hb.includes('borg list en échec'),hb.includes('2026-09-28 09:00'),hb.includes('rien lancé')],[true,true,true,true]);
  eq('error puis échéance : ⚠ gardé jusqu\'au prochain ok',ui.stateBadges('d').includes('⚠ Index en échec'),true);
  now=T0-60000;
  eq('busy HTTP, horloge du navigateur en retard d\'1 min : badge montré',ui.stateBadges('h').includes('rien lancé'),true);
  now=T0+2*3600000;
  eq('index_last busy via http de plus d\'1 h : plus de badge',ui.stateBadges('h'),'');
  now=1e6;
  // fin de Bkp sur la liste : seule la carte du nick dont le Bkp vient de finir est rechargée
  ui.set(acc({a:{bkp_running:true},b:{bkp_running:false},c:{bkp_running:true}}),'view-machines');
  next=acc({a:{bkp_running:false},b:{bkp_running:false},c:{bkp_running:true}});
  await ui.pollAccess();
  eq('fin de Bkp (liste) : carte rechargée pour a seulement',calls.reload,['a']);
  eq('relecture : badges rafraîchis',calls.badges,1);
  eq('relecture : sonde des nicks tirés relancée (UI 1.28.0, story 118)',calls.probes,1);
  // UI 1.29.0 (story 104, revue 1, E-3) : liste en cours de chargement -> la carte n'est PAS rechargée tout de suite (la réponse /report
  // plus ancienne l'écraserait) : nick noté, rechargé après la mise à jour finale (voir le test de loadMachines)
  { const n0=calls.reload.length, b0=calls.badges, p0=calls.probes; ui.loading(true);
    ui.set(acc({a:{bkp_running:true},b:{bkp_running:false}}),'view-machines'); next=acc({a:{bkp_running:false},b:{bkp_running:false}});
    await ui.pollAccess(); const during=[calls.reload.length-n0,ui.after()]; ui.loading(false);
    eq('fin de Bkp pendant le chargement de la liste : aucun rechargement immédiat, nick noté pour après la mise à jour finale',during,[0,['a']]);
    calls.badges=b0; calls.probes=p0; }
  // page serveur affichée : actions et badges rafraîchis, aucune carte
  ui.set(acc({a:{bkp_running:true}}),'view-detail','a'); next=acc({a:{bkp_running:false}});
  await ui.pollAccess();
  eq('fin de Bkp (page serveur) : actions rafraîchies',[calls.actions,calls.reload.length],[1,1]);
  // onglet caché / autre vue : aucune relecture
  hidden=true; ui.set(acc({a:{bkp_running:true}}),'view-machines'); next=acc({a:{bkp_running:false}});
  await ui.pollAccess(); hidden=false;
  ui.set(acc({a:{bkp_running:true}}),'view-history'); await ui.pollAccess();
  eq('onglet caché ou autre page : rien',[calls.reload.length,calls.badges],[1,2]);
  ui.set(acc({a:{bkp_running:true}}),'view-machines'); next=acc({a:{bkp_running:null}});
  await ui.pollAccess();
  eq('bkp_running inconnu (null) : jamais pris pour une fin de Bkp',calls.reload.length,1);
  // Bkp lancé par ▶ Backup (UI 1.19.3) : suivi par run_id (bkp_last de /access), sans minutage ; myAccess remplacé
  // (loadMachines) sans perdre le suivi ; une seule recharge par Bkp.
  const B=(run,fin,running=false)=>({bkp_running:running,bkp_last:run?{run_id:run,finished_at:fin||null,result:fin?'success':null}:null});
  const R=()=>calls.reload.length, T=now;
  let n0=R(); ui.set(acc({s:B('old','x')}),'view-machines'); ui.notePendingBkp('s');
  eq('clic : dernier Bkp connu noté (prev, fini)',[ui.pending.s.prev,ui.pending.s.prevFin,ui.pending.s.known],['old',true,true]);
  next=acc({s:B('old','x')}); now=T+400000; await ui.pollAccess();
  eq('pas encore écrit, 400 s : aucune recharge, suivi gardé',[R()-n0,!!ui.pending.s],[0,true]);
  next=acc({s:B('new',null,true)}); await ui.pollAccess();
  eq('nouveau Bkp en cours : pas de recharge',R()-n0,0);
  next=acc({s:B('new','y')}); await ui.pollAccess();
  eq('nouveau Bkp fini : une recharge',calls.reload.slice(n0),['s']);
  await ui.pollAccess();
  eq('une seule recharge (suivi terminé)',[R()-n0,'s' in ui.pending],[1,false]);
  // UI 1.23.1 (revue story 59) : Bkp nouveau tué avant toute relecture — jamais vu en cours, ligne ouverte, bkp_running false +
  // bkp_interrupted -> fin du suivi (avant WWW 1.31.5 : vu « en cours » jusqu'au délai, puis fini)
  n0=R(); ui.set(acc({k:B('k-old','x')}),'view-machines'); ui.notePendingBkp('k');
  next=acc({k:{...B('k-new',null,false),bkp_interrupted:{started_at:'2026-10-06 10:00:00',verifie:true}}}); await ui.pollAccess();
  eq('Bkp nouveau tué avant la 1re relecture : une recharge, suivi terminé',[calls.reload.slice(n0),'k' in ui.pending],[['k'],false]);
  n0=R(); ui.set(acc({k:B('k-new','z')}),'view-machines'); ui.notePendingBkp('k');
  next=acc({k:B('k-new2',null,false)}); await ui.pollAccess();
  eq('Bkp nouveau pas encore vu en cours, ni interrompu : suivi gardé',[R()-n0,'k' in ui.pending],[0,true]);
  // critère d'acceptation : démarrage à 200 s, 10 s de Bkp entre deux relectures, jamais vu en cours
  n0=R(); ui.set(acc({q:B('old','x')})); ui.notePendingBkp('q');
  for(const s of [30,60,90,120,150,180,210]){ next=acc({q:B('old','x')}); now=T+s*1000; await ui.pollAccess(); }
  eq('démarrage tardif : rien jusqu\'à 210 s',R()-n0,0);
  next=acc({q:B('late','z')}); now=T+240000; await ui.pollAccess();
  eq('démarrage tardif, fin rapide jamais vue en cours : rechargé à la relecture qui la montre',calls.reload.slice(n0),['q']);
  n0=R(); ui.set(acc({f:{bkp_running:false,bkp_last:null}})); ui.notePendingBkp('f');
  eq('premier Bkp du nick : prev null, connu',[ui.pending.f.prev,ui.pending.f.known],[null,true]);
  next=acc({f:B('r1','z')}); await ui.pollAccess();
  eq('premier Bkp du nick fini : une recharge',calls.reload.slice(n0),['f']);
  // null jamais pris pour une fin (ni pour « vu en cours ») ; chemin « vu en cours puis fini » (bkp_last en retard)
  n0=R(); ui.set(acc({n:B('old','x')})); ui.notePendingBkp('n');
  next=acc({n:{bkp_running:null,bkp_last:null}}); await ui.pollAccess();
  next=acc({n:B('old','x')}); await ui.pollAccess();
  eq('null puis false sans Bkp nouveau : aucune recharge, suivi gardé',[R()-n0,!!ui.pending.n],[0,true]);
  next=acc({n:{bkp_running:null,bkp_last:{run_id:'new',finished_at:null}}}); await ui.pollAccess();
  next=acc({n:{bkp_running:false,bkp_last:{run_id:'new',finished_at:null}}}); await ui.pollAccess();
  eq('bkp_running null avec un Bkp nouveau : jamais « vu en cours » (pas de recharge ensuite)',R()-n0,0);
  delete ui.pending.n;
  n0=R(); ui.set(acc({t:B('old','x')})); ui.notePendingBkp('t');
  next=acc({t:B('new',null,true)}); await ui.pollAccess();
  ui.set(acc({t:B('old','x')})); next=acc({t:{bkp_running:null,bkp_last:null}}); await ui.pollAccess();
  eq('vu en cours, myAccess écrasé, puis null : pas une fin',R()-n0,0);
  next=acc({t:B('new',null,false)}); await ui.pollAccess();
  eq('vu en cours puis bkp_running false (bkp_last en retard) : rechargé une fois',calls.reload.slice(n0),['t']);
  await ui.pollAccess();
  eq('vu en cours : une seule recharge',R()-n0,1);
  // Bkp cron déjà en cours au clic : sa fin recharge la carte SANS terminer le suivi du nôtre
  n0=R(); ui.set(acc({c:B('cron',null,true)})); ui.notePendingBkp('c');
  eq('clic pendant un Bkp cron : prev = cron, non fini',[ui.pending.c.prev,ui.pending.c.prevFin],['cron',false]);
  next=acc({c:B('cron','f')}); await ui.pollAccess();
  eq('Bkp cron fini : carte rechargée, suivi gardé',[calls.reload.slice(n0),!!ui.pending.c],[['c'],true]);
  next=acc({c:B('cron','f')}); await ui.pollAccess();
  eq('Bkp cron déjà compté : pas de seconde recharge',R()-n0,1);
  next=acc({c:B('mine','g')}); await ui.pollAccess();
  eq('puis le nôtre fini : rechargé, suivi terminé',[calls.reload.slice(n0),'c' in ui.pending],[['c','c'],false]);
  // état illisible au clic (pas de /access, nick absent) : première lecture lisible = référence, sans recharge
  n0=R(); ui.set(acc({})); ui.notePendingBkp('u');
  eq('état inconnu au clic',[ui.pending.u.known,ui.pending.u.prev],[false,null]);
  next=acc({u:{bkp_running:null,bkp_last:null}}); await ui.pollAccess();
  next=acc({u:B('old','x')}); await ui.pollAccess();
  eq('première lecture lisible : référence, pas de recharge',[R()-n0,(ui.pending.u||{}).known,(ui.pending.u||{}).prev],[0,true,'old']);
  next=acc({u:B('new','y')}); await ui.pollAccess();
  eq('puis Bkp nouveau fini : une recharge',calls.reload.slice(n0),['u']);
  // deux ▶ Backup avant la fin du premier : deux fins suivies
  n0=R(); ui.set(acc({d:B('old','x')})); ui.notePendingBkp('d'); ui.notePendingBkp('d');
  next=acc({d:B('a1','y')}); await ui.pollAccess();
  eq('deux lancements, premier fini : rechargé, suivi gardé',[R()-n0,!!ui.pending.d,(ui.pending.d||{}).prev],[1,true,'a1']);
  next=acc({d:B('a1','y')}); await ui.pollAccess();
  next=acc({d:B('a2','z')}); await ui.pollAccess();
  eq('second fini : rechargé, suivi terminé',[R()-n0,'d' in ui.pending],[2,false]);
  // ▶ Backup (vraie runBackupNow) : /access relu puis dernier Bkp relevé AVANT le lancement ; réussi -> suivi ; échec -> rien
  const rb=new Function('env',`const pendingBkp={}; let myAccess=env.acc;
    const confirm=()=>true, askBackup=async()=>env.ask, getPassphrase=()=>'pw', alert=m=>{ env.alerts.push(m); }, loadMachines=()=>{ env.loads++; }, refreshBkpButtons=()=>{ env.refresh++; };
    const loadMyAccess=async()=>{ env.fetched++; myAccess=env.fresh; return myAccess; };
    const apiCall=async(m,p,params)=>{ env.sent.push([m,p,params]); myAccess=env.after; return env.resp; };
    ${grab('bkpRef')}
    ${grab('notePendingBkp')}
async ${grab('runBackupNow')}
    return {runBackupNow,pendingBkp};`);
  const rbEnv={ask:{prune:false},alerts:[],sent:[],loads:0,fetched:0,refresh:0,resp:{exitcode:0,httpStatus:200},acc:acc({ok:B('périmé','x')}),
               fresh:acc({ok:B('frais','x'),ko:B('frais','x')}),after:acc({ok:B('pendant',null,true)})};
  const rbUi=rb(rbEnv), btn={textContent:'▶',disabled:false};
  step='runBackupNow : /access relu, prev relevé avant le lancement, réussi suivi, échec non suivi, bouton rendu'; await rbUi.runBackupNow('ok',btn);
  step='runBackupNow : /access relu, prev relevé avant le lancement, réussi suivi, échec non suivi, bouton rendu'; rbEnv.resp={exitcode:1,httpStatus:403,detail:'refusé'}; await rbUi.runBackupNow('ko',btn);
  eq('runBackupNow : /access relu, prev relevé avant le lancement, réussi suivi, échec non suivi, bouton rendu',
     [rbEnv.fetched,rbUi.pendingBkp.ok&&rbUi.pendingBkp.ok.prev,'ko' in rbUi.pendingBkp,btn.disabled,btn.textContent,rbEnv.loads,rbEnv.refresh],
     [2,'frais',false,false,'▶',2,2]);
  // UI 1.34.0 (story 125c) : case décochée -> appel d'avant (aucun `prune`) ; cochée -> prune=true ; `suite` du serveur dans le message ; Annuler -> rien lancé ;
  // « Bkp puis Prune » -> badge « Prune à suivre » (suivi marqué) ; « Bkp seul : raison » -> raison dans le message, pas de badge
  eq('runBackupNow : case décochée -> POST /bkp {nick} seul (aucun prune), message sans suite',[rbEnv.sent[0][2],rbEnv.alerts[0].includes('démarré (')],[{nick:'ok'},false]);
  rbEnv.sent.length=0; rbEnv.alerts.length=0; rbEnv.ask={prune:true}; rbEnv.resp={exitcode:0,httpStatus:200,suite:'Bkp puis Prune'};
  step='runBackupNow : case cochée -> prune=true, message « (Bkp puis Prune) », suivi marqué prune'; await rbUi.runBackupNow('ok',btn);
  eq('runBackupNow : case cochée -> prune=true, message « (Bkp puis Prune) », suivi marqué prune',[rbEnv.sent[0][2],rbEnv.alerts[0].includes('démarré (Bkp puis Prune) —'),!!rbUi.pendingBkp.ok.prune],[{nick:'ok',prune:'true'},true,true]);
  delete rbUi.pendingBkp.ok; rbEnv.sent.length=0; rbEnv.alerts.length=0; rbEnv.resp={exitcode:0,httpStatus:200,suite:'Bkp seul : Prune réservé aux admins'};
  step='runBackupNow : serveur « Bkp seul : raison » -> raison dite, pas de badge Prune à suivre'; await rbUi.runBackupNow('ok',btn);
  eq('runBackupNow : serveur « Bkp seul : raison » -> raison dite, pas de badge Prune à suivre',[rbEnv.alerts[0].includes('(Bkp seul : Prune réservé aux admins)'),!!rbUi.pendingBkp.ok.prune],[true,false]);
  delete rbUi.pendingBkp.ok; rbEnv.sent.length=0; rbEnv.ask=null; const fe=rbEnv.fetched;
  step='runBackupNow : Annuler -> rien lancé (ni /access, ni POST)'; await rbUi.runBackupNow('ok',btn);
  eq('runBackupNow : Annuler -> rien lancé (ni /access, ni POST)',[rbEnv.sent.length,rbEnv.fetched-fe,'ok' in rbUi.pendingBkp],[0,0,false]);
  // askBackup (vraie fonction, DOM simulé) : titre, case cochée/grisée selon bkpPruneState, OK/Annuler/fond/Échap rendent {prune}/null et ferment la boîte
  const mkEl=()=>({textContent:'',checked:false,disabled:false,title:'',hidden:true,onclick:null,focused:0,focus(){ this.focused++; }});
  const bdom={}; const askIds=['bkpModalTitle','bkpModalPrune','bkpModalHint','bkpModalOk','bkpModalCancel','bkpModal','bkpOverlay'];
  askIds.forEach(i=>{ bdom[i]=mkEl(); });
  const keyHs=new Set(); const btnFocus={focused:0,focus(){ this.focused++; }}; const fakeDoc={activeElement:btnFocus,getElementById:i=>bdom[i],addEventListener:(t,h)=>{ if(t==='keydown') keyHs.add(h); },removeEventListener:(t,h)=>{ if(t==='keydown') keyHs.delete(h); }};
  let stState={reason:null,checked:true};
  const ab=new Function('env',`const document=env.doc; const bkpPruneState=()=>env.st();
${grab('askBackup')}
    return askBackup;`)({doc:fakeDoc,st:()=>stState});
  // les identifiants que la VRAIE fonction utilise (extraits de son source) existent tous dans la page, et la boîte est une boîte de dialogue modale
  const usedIds=[...new Set([...grab('askBackup').matchAll(/\$\('(\w+)'\)/g)].map(m=>m[1]))].sort();
  eq('askBackup : chaque id utilisé existe dans la page ET dans le décor des tests',[usedIds,usedIds.every(i=>src.includes(`id="${i}"`)),usedIds.every(i=>askIds.includes(i))],[[...askIds].sort(),true,true]);
  eq('boîte « puis Prune » : role=dialog, aria-modal, aria-labelledby vers son titre',/<div id="bkpModal"[^>]*role="dialog"[^>]*aria-modal="true"[^>]*aria-labelledby="bkpModalTitle"/.test(src),true);
  let pr=ab('srv');
  eq('askBackup : boîte ouverte, titre, case cochée et active, focus sur OK, Échap écouté',[bdom.bkpModal.hidden,bdom.bkpOverlay.hidden,bdom.bkpModalTitle.textContent,bdom.bkpModalPrune.checked,bdom.bkpModalPrune.disabled,bdom.bkpModalOk.focused,keyHs.size],[false,false,'Lancer un backup immédiat pour srv ?',true,false,1,1]);
  step='askBackup : OK -> {prune:true}, boîte fermée, gestionnaires et écoute d\'Échap retirés'; bdom.bkpModalOk.onclick(); let v=await pr;
  eq('askBackup : OK -> {prune:true}, boîte fermée, gestionnaires et écoute d\'Échap retirés',[v,bdom.bkpModal.hidden,bdom.bkpOverlay.hidden,bdom.bkpModalOk.onclick,keyHs.size],[{prune:true},true,true,null,0]);
  step='askBackup : case décochée par l\'utilisateur -> {prune:false}'; pr=ab('srv'); bdom.bkpModalPrune.checked=false; bdom.bkpModalOk.onclick(); v=await pr;
  eq('askBackup : case décochée par l\'utilisateur -> {prune:false}',v,{prune:false});
  step='askBackup : Échap = Annuler (null), une autre touche ne ferme pas ; boîte fermée, écoute retirée'; pr=ab('srv'); [...keyHs][0]({key:'Enter'}); [...keyHs][0]({key:'Escape'}); v=await pr;
  eq('askBackup : Échap = Annuler (null), une autre touche ne ferme pas ; boîte fermée, écoute retirée',[v,bdom.bkpModal.hidden,keyHs.size],[null,true,0]);
  // 2e ▶ Backup pendant que la boîte est ouverte : la 1re promesse est résolue (annulée) avant de rebrancher ; la 2e fonctionne seule
  step='askBackup : 2e appel boîte ouverte -> 1er résolu null, boîte ouverte pour le 2e (titre), une seule écoute d\'Échap'; let first; const p1=ab('un').then(x=>{ first=x; }); const p2=ab('deux'); await p1;
  eq('askBackup : 2e appel boîte ouverte -> 1er résolu null, boîte ouverte pour le 2e (titre), une seule écoute d\'Échap',[first,bdom.bkpModal.hidden,bdom.bkpModalTitle.textContent,keyHs.size],[null,false,'Lancer un backup immédiat pour deux ?',1]);
  step='askBackup : le 2e appel se résout normalement, plus rien d\'ouvert'; bdom.bkpModalOk.onclick(); v=await p2;
  eq('askBackup : le 2e appel se résout normalement, plus rien d\'ouvert',[v,bdom.bkpModal.hidden,keyHs.size],[{prune:true},true,0]);
  // focus rendu à l'élément d'avant l'ouverture (le bouton ▶) : OK, Annuler, Échap, fond, et 2e appel (l'élément actif est alors la boîte, jamais retenu)
  btnFocus.focused=0; fakeDoc.activeElement=btnFocus;
  step='askBackup : le focus revient au bouton après OK, Annuler, Échap, fond et 2e appel (jamais à la boîte)'; let q=ab('s'); bdom.bkpModalOk.onclick(); await q; const f1=btnFocus.focused;
  step='askBackup : le focus revient au bouton après OK, Annuler, Échap, fond et 2e appel (jamais à la boîte)'; q=ab('s'); bdom.bkpModalCancel.onclick(); await q; const f2=btnFocus.focused;
  step='askBackup : le focus revient au bouton après OK, Annuler, Échap, fond et 2e appel (jamais à la boîte)'; q=ab('s'); [...keyHs][0]({key:'Escape'}); await q; const f3=btnFocus.focused;
  step='askBackup : le focus revient au bouton après OK, Annuler, Échap, fond et 2e appel (jamais à la boîte)'; q=ab('s'); bdom.bkpOverlay.onclick(); await q; const f4=btnFocus.focused;
  step='askBackup : le focus revient au bouton après OK, Annuler, Échap, fond et 2e appel (jamais à la boîte)'; q=ab('s'); fakeDoc.activeElement=bdom.bkpModalOk; const q2=ab('s2'); await q; bdom.bkpModalOk.onclick(); await q2; const f5=btnFocus.focused;
  fakeDoc.activeElement=btnFocus;
  eq('askBackup : le focus revient au bouton après OK, Annuler, Échap, fond et 2e appel (jamais à la boîte)',[f1,f2,f3,f4,f5],[1,2,3,4,6]);
  stState={reason:'Prune réservé aux admins',checked:false};
  pr=ab('srv');
  eq('askBackup : Prune impossible -> case grisée, raison en infobulle et dans le texte',[bdom.bkpModalPrune.disabled,bdom.bkpModalPrune.checked,bdom.bkpModalPrune.title,bdom.bkpModalHint.textContent.includes('Prune réservé aux admins')],[true,false,'Prune réservé aux admins',true]);
  step='askBackup : case grisée -> OK rend {prune:false}'; bdom.bkpModalOk.onclick(); v=await pr;
  eq('askBackup : case grisée -> OK rend {prune:false}',v,{prune:false});
  step='askBackup : Annuler et clic sur le fond -> null, boîte fermée'; pr=ab('srv'); bdom.bkpModalCancel.onclick(); v=await pr;
  step='askBackup : Annuler et clic sur le fond -> null, boîte fermée'; const pr2=ab('srv'); bdom.bkpOverlay.onclick(); const v2=await pr2;
  eq('askBackup : Annuler et clic sur le fond -> null, boîte fermée',[v,v2,bdom.bkpModal.hidden],[null,null,true]);
  // UI 1.34.0 (story 125c) : action générique « Lancer un backup » (vraie runAction) — suite « Bkp puis Prune » : suivi noté avec la référence d'AVANT le lancement et prune ; autre réponse : rien de plus
  const raEnv={resp:null,noted:[],refs:[],order:[]};
  const raUi=new Function('env',`const ACTIONS=[{id:'bkp',method:'POST',path:'/bkp',needsPass:false,params:[{name:'prune',type:'bool'}]}];
    let currentActionId='bkp', currentNick='srv'; const els={}; const el=i=>els[i]||(els[i]={textContent:'',innerHTML:'',hidden:true,checked:true});
    const document={getElementById:i=>el(i)}; const alert=()=>{}, confirm=()=>true, getPassphrase=()=>'p';
    const loadMyAccess=async()=>{ env.order.push('load'); }, bkpRef=n=>{ env.order.push('ref'); return {prev:'r0',prevFin:true}; }, notePendingBkp=(n,ref,pr)=>{ env.order.push('note'); env.noted.push([n,ref,pr]); };
    const apiCall=async()=>{ env.order.push('api'); return env.resp; }, restoreCliHtml=()=>'';
async ${grab('runAction')}
    return {runAction,els};`)(raEnv);
  step='action Backup : « Bkp puis Prune » -> suivi noté (ref d\'avant le lancement, prune), suite affichée'; raEnv.resp={exitcode:0,httpStatus:200,stdout:'Sauvegarde démarrée',stderr:'',suite:'Bkp puis Prune'}; await raUi.runAction();
  eq('action Backup : « Bkp puis Prune » -> suivi noté (ref d\'avant le lancement, prune), suite affichée',[raEnv.noted,raEnv.order,raUi.els.resultStdout.textContent],[[['srv',{prev:'r0',prevFin:true},true]],['load','ref','api','note'],'Sauvegarde démarrée\nBkp puis Prune']);
  step='action Backup : Bkp seul, échec ou ancien serveur (sans suite) -> aucun suivi (comportement d\'avant)'; raEnv.noted.length=0; raEnv.resp={exitcode:0,httpStatus:200,stdout:'ok',stderr:'',suite:'Bkp seul : Prune réservé aux admins'}; await raUi.runAction();
  step='action Backup : Bkp seul, échec ou ancien serveur (sans suite) -> aucun suivi (comportement d\'avant)'; raEnv.resp={exitcode:1,httpStatus:403,stdout:'',stderr:'',suite:'Bkp puis Prune'}; await raUi.runAction();
  step='action Backup : Bkp seul, échec ou ancien serveur (sans suite) -> aucun suivi (comportement d\'avant)'; raEnv.resp={exitcode:0,httpStatus:200,stdout:'ok',stderr:''}; await raUi.runAction();
  eq('action Backup : Bkp seul, échec ou ancien serveur (sans suite) -> aucun suivi (comportement d\'avant)',raEnv.noted,[]);
  // UI 1.28.0 (story 118) : probePullNicks — GET /bkp/probe pour les nicks tirés (bkp_pull true) dont l'appelant peut lancer un Bkp,
  // jamais les autres ; résultat gardé par nick, refus/erreur -> oublié ; badges et boutons rafraîchis ; refreshBkpButtons : boutons
  // de la page grisés/rendus (un bouton en cours de lancement laissé tel quel)
  const pp=new Function('env',`let myAccess=env.acc; const bkpProbe={};
    const apiCall=async(m,p,params)=>{ env.sent.push([m,p,params.nick]); return env.resp[params.nick]; };
    const refreshStateBadges=()=>{ env.badges++; }, renderActionList=()=>{ env.actions++; };
    const document={querySelectorAll:()=>env.btns,getElementById:id=>id==='runActionBtn'?env.run:null};
    let bkpProbeBusy=false, currentViewId='view-machines', currentNick=null, currentActionId=null;
    ${grab('opAllowed')}
${grab('bkpAbsentTitle')}
${grab('refreshBkpButtons')}
${grab('refreshBkpViews')}
async ${grab('probePullNicks')}
    return {probePullNicks,refreshBkpButtons,bkpProbe,set:(acc,v,n,a)=>{ myAccess=acc; currentViewId=v; currentNick=n; currentActionId=a; }};`);
  const mkBtn=(n,t)=>({dataset:{nick:n},textContent:t||'▶ Backup',disabled:false,title:'',removeAttribute(a){ if(a==='title') this.title=''; }});
  const ppEnv={sent:[],badges:0,actions:0,run:mkBtn('d','Exécuter'),btns:[mkBtn('a'),mkBtn('b'),mkBtn('c','Lancement…')],
    acc:acc({a:{ops:['read','bkp'],bkp_pull:true},b:{ops:['read','bkp'],bkp_pull:true},c:{ops:['read','bkp'],bkp_pull:true},
             n:{ops:['read','bkp'],bkp_pull:false},r:{ops:['read'],bkp_pull:true},o:{ops:['read','bkp']}}),
    resp:{a:{httpStatus:200,pull:true,state:'absent',message:'ssh: connect to host a port 22: Connection timed out'},
          b:{httpStatus:200,pull:true,state:'joignable',message:null},c:{httpStatus:403,detail:'refusé'}}};
  const ppUi=pp(ppEnv);
  await ppUi.probePullNicks();
  eq('probePullNicks : sondés = nicks tirés avec op bkp seulement (ni non tiré, ni lecture seule, ni ancien serveur)',
     ppEnv.sent.map(x=>x.join(' ')).sort(),['GET /bkp/probe a','GET /bkp/probe b','GET /bkp/probe c']);
  eq('probePullNicks : absent et joignable gardés, refus oublié ; badges rafraîchis',
     [ppUi.bkpProbe.a&&ppUi.bkpProbe.a.state,ppUi.bkpProbe.b&&ppUi.bkpProbe.b.state,'c' in ppUi.bkpProbe,ppEnv.badges],['absent','joignable',false,1]);
  eq('refreshBkpButtons : a grisé (info-bulle), b actif, c en lancement laissé tel quel',
     [ppEnv.btns[0].disabled,ppEnv.btns[0].title.includes('Connection timed out'),ppEnv.btns[1].disabled,ppEnv.btns[2].textContent],[true,true,false,'Lancement…']);
  ppEnv.resp.a={httpStatus:200,pull:true,state:'joignable',message:null}; await ppUi.probePullNicks();
  eq('client revenu : bouton rendu, info-bulle retirée',[ppEnv.btns[0].disabled,ppEnv.btns[0].title],[false,'']);
  // revue 1 row 10 : plus aucun nick tiré -> boutons rafraîchis quand même (un grisé d'un nick oublié est rendu)
  ppEnv.resp.a={httpStatus:200,pull:true,state:'absent',message:'x'}; await ppUi.probePullNicks();
  const acc0=ppEnv.acc; ppUi.set(acc({a:{ops:['read','bkp'],bkp_pull:false}}),'view-machines',null,null); const nSent=ppEnv.sent.length;
  await ppUi.probePullNicks();
  eq('plus aucun nick tiré : aucune sonde, sonde oubliée, bouton rendu',[ppEnv.sent.length-nSent,'a' in ppUi.bkpProbe,ppEnv.btns[0].disabled],[0,false,false]);
  // revue 1 row 2 (décision de l'utilisateur) : page détail — liste d'actions redessinée et Exécuter de « Lancer un backup » grisé
  ppEnv.resp.d={httpStatus:200,pull:true,state:'absent',message:'ssh: connect to host d port 22: Connection refused'};
  ppUi.set(acc({d:{ops:['read','bkp'],bkp_pull:true}}),'view-detail','d','bkp'); const act0=ppEnv.actions;
  await ppUi.probePullNicks();
  eq('page détail, client absent : actions redessinées, Exécuter grisé (info-bulle)',
     [ppEnv.actions-act0,ppEnv.run.disabled,ppEnv.run.title.includes('Connection refused')],[1,true,true]);
  ppEnv.resp.d={httpStatus:200,pull:true,state:'inconnu',message:null}; await ppUi.probePullNicks();
  eq('page détail, client inconnu : Exécuter actif',[ppEnv.run.disabled,ppEnv.run.title],[false,'']);
  // revue 2 row 30 : probePullNicks(nick) — ce nick seul sondé, résultats des autres gardés
  ppUi.set(acc({d:{ops:['read','bkp'],bkp_pull:true},e:{ops:['read','bkp'],bkp_pull:true}}),'view-machines',null,null);
  ppEnv.resp.e={httpStatus:200,pull:true,state:'absent',message:'m'}; await ppUi.probePullNicks();
  const nS=ppEnv.sent.length; ppEnv.resp.d={httpStatus:200,pull:true,state:'joignable',message:null};
  await ppUi.probePullNicks('d');
  eq('probePullNicks(nick) : ce nick seul sondé, résultat des autres gardé',
     [ppEnv.sent.slice(nS).map(x=>x[2]),ppUi.bkpProbe.d&&ppUi.bkpProbe.d.state,ppUi.bkpProbe.e&&ppUi.bkpProbe.e.state],[['d'],'joignable','absent']);
  // openMachine (vraie fonction) : une sonde, du nick ouvert seulement
  const om=new Function('env',`let currentNick=null, currentActionId='x';
    const document={getElementById:id=>env.els[id]||(env.els[id]={textContent:'',innerHTML:'',value:''})};
    const plainDbBadge=()=>'', stateBadges=()=>'', getPassphrase=()=>'', updateDetailPassStatus=()=>{}, renderActionList=()=>{},
          showView=v=>{ env.view=v; }, probePullNicks=(...a)=>{ env.probes.push(a); }, syncDepotLinks=()=>{};
    ${grab('openMachine')}
    return openMachine;`);
  const omEnv={els:{},probes:[]}; om(omEnv)('srv-x');
  eq('openMachine : une sonde, du nick ouvert seulement',[omEnv.probes,omEnv.view],[[['srv-x']],'view-detail']);
  ppUi.set(acc0,'view-machines',null,null);
  // Service worker (SW 1.5.0, revue 2 row 25) : alerte de retard d'un nick sans Bkp réussi (no_backup) -> « Aucune sauvegarde — client
  // absent depuis X » ; sans le drapeau : texte d'avant
  {
    const swSrc=fs.readFileSync(path.join(path.dirname(htmlPath),'borgHelperWWW_sw.js'),'utf8');
    const sgrab=n=>{ const i=swSrc.indexOf('function '+n+'('); if(i<0) throw new Error('sw: '+n); let d=0,j=swSrc.indexOf('{',i);
      for(;;j++){ if(swSrc[j]==='{') d++; else if(swSrc[j]==='}' && --d===0) break; } return swSrc.slice(i,j+1); };
    const describe=new Function(['warningsText','hours','bytes','describe'].map(sgrab).join('\n')+'\nreturn describe;')();
    const nb=describe({event:'overdue',nick:'n1',age_hours:30,max_age_hours:25,no_backup:true,reminder:false});
    const ob=describe({event:'overdue',nick:'n1',age_hours:30,max_age_hours:25,reminder:false});
    eq('service worker : retard sans Bkp réussi -> « Aucune sauvegarde — client absent depuis 30 h » ; sinon texte d\'avant',
       [nb.title,nb.body,ob.body],['⏰ Sauvegarde en retard — n1','Aucune sauvegarde — client absent depuis 30 h (seuil : 25 h). Vérifier que le client est joignable.',
        'Dernière sauvegarde il y a 30 h (seuil : 25 h). Vérifier la planification des sauvegardes.']);
  }
  // Actions, historique et carte (UI 1.19.0) : vraies fonctions de la page, DOM minimal simulé.
  const grabConst=name=>{ const i=src.indexOf('const '+name+'=[');
    if(i<0) throw new Error('const '+name+'=[ introuvable dans '+htmlPath); let d=0,j=src.indexOf('[',i);
    for(;;j++){ if(src[j]==='[') d++; else if(src[j]===']' && --d===0) break; } return src.slice(i,j+1)+';'; };
  const dom={els:{},byId(id){ return this.els[id]||(this.els[id]={innerHTML:'',textContent:'',classList:{toggle(){},add(){},remove(){}}}); }};
  let frontResp={}, frontPolled=[], histLoads=[], versionJson={}; const pageProbe={};   // frontResp : réponse de GET /frontpage (UI 1.30.0)
  const page=new Function('dom','hooks',`
    const document={getElementById:id=>dom.byId(id),querySelectorAll:()=>[],
      createElement:()=>{ const el={set innerHTML(h){ this._h=h; this.firstElementChild={html:h,querySelector:()=>'panel',closest:()=>null}; }}; return el; }};
    let myAccess=null, currentNick=null, currentActionId=null, allowDestructive=true, restoreEnabled=true, machineCardsByNick={}, machineCardLabels={};
    let allowDownloads=true, API_PREFIX='/api', pushInfo=null, depotAvail=true;
    const versionAtLeast=()=>true;   // UI 1.35.0 (story 123b) : testée à part
    const fetch=async()=>({ok:true,json:async()=>hooks.version}), applyBadges=()=>{}, updateNotifBtn=()=>{};
    const SPINNER='…';
    const getPassphrase=()=>'', apiCall=async(m,p,q)=>{ hooks.sent.push([m,p,q]); return hooks.front(); };
    const addFrontPoll=n=>{ hooks.polled.push(n); };   // UI 1.30.0 (story 104d) : relecture des cartes en recalcul, testée à part
    const syncDepotLinks=()=>{};   // UI 1.35.0 (story 123b) : liens « 📦 Dépôt » des cartes, testés à part
    const bkpProbe=hooks.probe, pendingBkp={};   // UI 1.34.0 : stateBadges lit pendingBkp (« Prune à suivre »)
    ${grab('escapeHtml')}
${grab('escapeAttr')}
const LEVEL_RANK={none:0,read:1,write:2,admin:3};
${grab('opAllowed')}
${grab('bkpPruneState')}
${grab('bkpAbsentTitle')}
${grab('bkpButtonAttrs')}
${grab('stateBadges')}
${grab('badgeFor')}
${grab('plainDbBadge')}
    ${grabConst('ACTIONS')}
${grab('renderActionList')}
${grab('selectAction')}
async ${grab('loadFooterVersions')}
${grab('_renderHistoryRows')}
${grab('machineHeadHtml')}
${grab('liveNote')}
${grab('bkpLive')}
${grab('machineRowHtml')}
${grab('machineCardHtml')}
${grab('rcGroupRefresh')}
${grab('syncMachineErr')}
async ${grab('reloadMachineCard')}
    return {renderActionList,selectAction,loadFooterVersions,_renderHistoryRows,reloadMachineCard,
      set:(a,n)=>{ myAccess=a; currentNick=n; }, actions:()=>ACTIONS, cards:()=>machineCardsByNick, machineCardHtml};`)(dom,{sent:histLoads,front:()=>frontResp,polled:frontPolled,get version(){ return versionJson; },probe:pageProbe});
  // UI 1.28.0 (story 118) : carte d'un nick tiré dont la sonde dit le client absent -> ▶ Backup grisé (disabled, info-bulle)
  page.set(acc({tp:{ops:['read','bkp'],bkp_pull:true}}),null);
  const cOk=page.machineCardHtml('tp',{},false,false);
  pageProbe.tp={state:'absent',message:'kex_exchange_identification: read: Connection reset by peer'};
  const cAbs=page.machineCardHtml('tp',{},false,false);
  pageProbe.tp={state:'inconnu',message:'Host key verification failed.'};
  const cInc=page.machineCardHtml('tp',{},false,false); delete pageProbe.tp;
  const bkpTag=h=>(h.match(/<button class="secondary bkp-now-btn"[^>]*>/)||[''])[0];
  eq('carte : ▶ Backup actif sans sonde, grisé si client absent (info-bulle), actif si inconnu ; badge gris',
     [bkpTag(cOk).includes('disabled'),bkpTag(cAbs).includes(' disabled title="Client absent — injoignable par ssh (ssh : kex_exchange_identification: read: Connection reset by peer)'),
      bkpTag(cInc).includes('disabled'),cAbs.includes('🔌 client absent'),cOk.includes('client absent')],[false,true,false,true,false]);
  // revue 1 row 2 : page détail — « Lancer un backup » grisé (et son Exécuter) quand la sonde dit absent ; inconnu/joignable : actifs
  const bkpBtnOf=h=>(h.match(/<button[^>]*id="abtn_bkp"[^>]*>/)||[''])[0], runBtnOf=h=>(h.match(/<button[^>]*id="runActionBtn"[^>]*>/)||[''])[0];
  const detail={};
  for(const st of ['absent','inconnu','joignable']){
    pageProbe.int={state:st,message:'ssh: connect to host int port 22: No route to host'};
    page.set(acc({int:{ops:['read','restore','prune','delete','bkp'],bkp_pull:true}}),'int');
    page.renderActionList(); const l=bkpBtnOf(dom.byId('actionList').innerHTML);
    page.selectAction('bkp'); const r=runBtnOf(dom.byId('actionPanel').innerHTML);
    detail[st]=[l.includes(' disabled title="Client absent — injoignable par ssh (ssh : ssh: connect to host int port 22: No route to host)'),
                r.includes(' disabled title="Client absent'),!!l,!!r];
  }
  delete pageProbe.int;
  // UI 1.34.0 (story 125c) : action générique « Lancer un backup » — case `prune` cochée si AFTER_BKP contient Prune, grisée avec la raison sinon
  page.set(acc({int:{level:'admin',ops:['read','restore','prune','delete','bkp'],after_bkp:['prune']}}),'int'); page.renderActionList(); page.selectAction('bkp');
  const pc1=[dom.byId('p_prune').checked,dom.byId('p_prune').disabled];
  page.set(acc({int:{level:'write',ops:['read','restore','prune','delete','bkp'],after_bkp:['prune']}}),'int'); page.renderActionList(); page.selectAction('bkp');
  eq('action Backup : case prune cochée (admin, AFTER_BKP = Prune) ; niveau écriture : décochée, grisée, raison en infobulle',
     [pc1,[dom.byId('p_prune').checked,dom.byId('p_prune').disabled,dom.byId('p_prune').title]],[[true,false],[false,true,'Prune réservé aux admins']]);
  eq('page détail : « Lancer un backup » et Exécuter grisés si absent (info-bulle), actifs si inconnu ou joignable',
     [detail.absent,detail.inconnu,detail.joignable],[[true,true,true,true],[false,false,true,true],[false,false,true,true]]);
  page.set(acc({ext:{external:true,ops:['read','restore']},int:{ops:['read','restore','prune','delete','bkp']}}),'ext');
  page.renderActionList();
  const listExt=dom.byId('actionList').innerHTML;
  eq('page serveur externe : ni Bkp, ni Init, ni Prune, ni DelBkp ; Restore et Index proposés',
     ['abtn_bkp','abtn_init','abtn_prune','abtn_delbkp'].map(id=>listExt.includes(id)).concat(['abtn_restore','abtn_index'].map(id=>listExt.includes(id))),
     [false,false,false,false,true,true]);
  page.set(acc({ext:{external:true,ops:['read','restore']},int:{ops:['read','restore','prune','delete','bkp']}}),'int');
  page.renderActionList();
  eq('page serveur interne : toutes les actions',['abtn_bkp','abtn_prune','abtn_delbkp'].every(id=>dom.byId('actionList').innerHTML.includes(id)),true);
  // UI 1.21.0 (A68) : sans racine de restauration (/version restore_enabled) « Restaurer » masqué ; libellé = racine de /access
  versionJson={borghelperwww_version:'x',allow_destructive:true,allow_downloads:true,restore_enabled:false}; await page.loadFooterVersions();   // vraie lecture de /version
  page.renderActionList(); const noRoot=dom.byId('actionList').innerHTML;
  versionJson={borghelperwww_version:'x',allow_destructive:true,allow_downloads:true,restore_enabled:true}; await page.loadFooterVersions();
  page.renderActionList(); const withRoot=dom.byId('actionList').innerHTML;
  const whereP=page.actions().find(a=>a.id==='restore').params.find(p=>p.name==='where');
  const a0=acc({int:{ops:['read','restore']}}); a0.restore_root='/srv/restaurations'; page.set(a0,'int'); const lbl=whereP.labelFn();
  page.selectAction('restore'); const panel=dom.byId('actionPanel').innerHTML;   // vrai formulaire : libellé affiché
  page.set(acc({int:{ops:['read','restore']}}),'int'); const lbl0=whereP.labelFn();
  // UI 1.22.0 (A71) : refus de POST /login (400, detail) affiché tel quel ; aucun keyfile/mountpoint envoyé
  const ns=new Function('vals','hooks',`
    const document={getElementById:id=>vals[id]||(vals[id]={value:'',hidden:true,textContent:''})};
    const apiCall=async(m,p,params)=>{ hooks.sent=params; return hooks.resp; }, loadMachines=()=>{ hooks.loaded=true; };
    async ${grab('submitNewServer')}
    return submitNewServer;`);
  const nsVals={ns_servername:{value:'srv'},ns_nickname:{value:''},ns_repo:{value:'/srv/r'},ns_passphrase:{value:'pw'}}, nsHooks={resp:{httpStatus:400,detail:'Dépôt local refusé via l\'API : /srv/r'}};
  await ns(nsVals,nsHooks)();
  eq('nouveau serveur : refus de l\'API affiché, ni keyfile ni mountpoint envoyés',
     [nsVals.newServerResult.textContent,'keyfile' in nsHooks.sent,'mountpoint' in nsHooks.sent,!!nsHooks.loaded],
     ["Refusé (HTTP 400) : Dépôt local refusé via l'API : /srv/r",false,false,false]);
  eq('restauration : masquée sans racine, libellé sous-dossier de la racine',
     [noRoot.includes('id="abtn_restore"'),noRoot.includes('id="abtn_restoreperms"'),withRoot.includes('id="abtn_restore"'),
      panel.includes('Destination (sous-dossier de /srv/restaurations) *'),lbl,lbl0],
     [false,true,true,true,'Destination (sous-dossier de /srv/restaurations)','Destination (sous-dossier de la racine de restauration du serveur)']);
  const bk={'a-1':{duration:'1s'},Totaux:{}};
  page.set(acc({ext:{ops:['read','restore']}}),'ext');
  eq('historique externe sans delete : pas de 🗑',page._renderHistoryRows(bk).html.includes('hist-delete-btn'),false);
  page.set(acc({ext:{ops:['read','restore','delete']}}),'ext');
  eq('historique avec delete : 🗑 proposé',page._renderHistoryRows(bk).html.includes('hist-delete-btn'),true);
  // UI 1.20.0 (borgHelper 1.0.165, A44) : colonne « borg » = champ borg de Report, « — » si absent
  const bv={'a-1':{duration:'1s',modifications:'M1',borg:'1.2.6 / srv 1.2.4'},'a-2':{duration:'1s',modifications:'M2'},Totaux:{}};
  const hv=page._renderHistoryRows(bv).html;
  // ordre : … Modifs puis borg, puis la colonne Actions (la vue Historique réelle ; UI 1.29.0, revue 1 story 104 : plus de variante sans actions)
  eq('historique : colonne borg après Modifs (version, « — » si inconnue), puis Actions',
     [/>M1<\/td><td[^>]*>1\.2\.6 \/ srv 1\.2\.4<\/td><td class="hist-actions">/.test(hv),/>M2<\/td><td[^>]*>—<\/td><td class="hist-actions">/.test(hv),
      (hv.match(/hist-explore-btn/g)||[]).length],[true,true,2]);
  // Carte rechargée à la fin d'un Bkp : nouveau rapport affiché, sans ▶ Backup pour un externe ; UI 1.29.0 (story 104) : un seul
  // appel (celui du nick), plus de relecture de l'historique ni de bloc « 10 dernières sauvegardes » ; UI 1.30.0 (story 104d) : GET
  // /frontpage?nick=… ; ligne `stale` : carte remplacée avec la marque « ⏳ » et relue (addFrontPoll), `pending` : carte gardée, relue ; `ok` : rien
  let replaced=null; page.cards().ext={isConnected:true,replaceWith(c){ replaced=c; }};
  page.set(acc({ext:{external:true,ops:['read','restore']}}),'ext');
  const rowExt={nom:'ext','date derniere':'2026-09-28 10:00','depuis':'0.1 h'};
  frontResp={httpStatus:200,nicks:{ext:{state:'ok',row:rowExt}},errors:[]};
  await page.reloadMachineCard('ext');
  eq('fin de Bkp : carte remplacée avec le nouveau rapport, un seul /frontpage?nick (sans n=10), sans historique, sans ▶ Backup, aucune relecture (ok)',
     [!!replaced && replaced.html.includes('2026-09-28 10:00'), histLoads.map(x=>x[1]+' '+JSON.stringify(x[2])), !!replaced && replaced.html.includes('bkp-now-btn'),
      !!replaced && replaced.html.includes('🔗 externe'),!!replaced && /10 dernières|history-panel/.test(replaced.html),!!replaced && /stale-mark|card-row-stale/.test(replaced.html),frontPolled.slice()],
     [true,['/frontpage {"nick":"ext"}'],false,true,false,false,[]]);
  replaced=null; page.cards().ext={isConnected:true,replaceWith(c){ replaced=c; }};
  frontResp={httpStatus:200,nicks:{ext:{state:'stale',row:rowExt}},errors:[]}; await page.reloadMachineCard('ext');
  eq('fin de Bkp, recalcul pas encore fait (stale) : carte remplacée par la ligne précédente marquée « ⏳ », nick à relire',
     [!!replaced && /<tr class="card-row-stale">/.test(replaced.html),!!replaced && /class="stale-mark" role="img" aria-label="mise à jour en cours"/.test(replaced.html),frontPolled.slice()],[true,true,['ext']]);
  replaced=null; frontPolled.length=0; const keep={isConnected:true,replaceWith(c){ replaced=c; }}; page.cards().ext=keep;
  frontResp={httpStatus:200,nicks:{ext:{state:'pending',row:null}},errors:[]}; await page.reloadMachineCard('ext');
  eq('fin de Bkp, aucune ligne encore (pending) : carte gardée, nick à relire',[replaced,page.cards().ext===keep,frontPolled.slice()],[null,true,['ext']]);
  frontPolled.length=0; replaced=null; frontResp={httpStatus:500,detail:'x'}; await page.reloadMachineCard('ext');
  eq('fin de Bkp, /frontpage en erreur : carte gardée, rien relu',[replaced,frontPolled.slice()],[null,[]]);
  // Graphiques de la page Historique (borgHelper 1.0.158, story 21) : vraies fonctions de la page ; faux DOM limité aux
  // id="…" du HTML (getElementById rend null pour un id absent, comme un navigateur) ; faux Chart qui garde canvas et
  // configuration ; apiCall simulé (/repohistory, /archivehistory).
  const markup=src.replace(/<script\b[\s\S]*?<\/script>/g,'');   // balises seulement, jamais les chaînes du script
  const htmlIds=new Set([...markup.matchAll(/\sid="([^"]+)"/g)].map(m=>m[1]));
  const grabLine=name=>{ const m=src.match(new RegExp('^(?:let|const) '+name+'=.*$','m'));
    if(!m) throw new Error(name+' introuvable dans '+htmlPath); return m[0]; };
  const chartIds=['chartRepoSize','chartPruneGain','chartArchiveSize','chartFileChanges','chartDuration'];
  const cdom={els:{},byId(id){
    if(!htmlIds.has(id)) return null;
    return this.els[id]||(this.els[id]={id,hidden:false,className:'',_h:'',
      get innerHTML(){ return this._h; }, set innerHTML(h){ this._h=String(h); },
      get textContent(){ return this._h; }, set textContent(t){ this._h=String(t); },
      querySelector(sel){ return sel==='.spinner' && this._h.includes('class="spinner"') ? {} : null; }});
  }};
  // Faux Chart (story 22) : refuse un canvas encore utilisé, comme Chart.js (« Canvas is already in use ») ; compte les destroy().
  // hooks.noChart : page sans bibliothèque (typeof Chart === 'undefined').
  const built=[], apiCalls=[], live=new Set(), destroyed=[], adapters=[]; let resp={};
  const mkCharts=noChart=>new Function('cdom','hooks',`
    const document={getElementById:id=>cdom.byId(id)};
    class FakeChart{ constructor(canvas,cfg){ if(hooks.live.has(canvas.id)) throw new Error('Canvas is already in use');
      hooks.live.add(canvas.id); this.id=canvas.id; hooks.built.push({id:canvas.id,cfg}); }
      destroy(){ hooks.live.delete(this.id); hooks.destroyed.push(this.id); } }
    FakeChart._adapters={_date:{override(m){ hooks.adapter.push(m); }}};   // UI 1.24.0 : adaptateur de dates posé par la page
    const Chart=hooks.noChart?undefined:FakeChart;
    const apiCall=async(m,p,q)=>{ hooks.calls.push([m,p,q&&q.nick]); const r=hooks.resp(); return (r[q&&q.nick]||r)[p]; };
    ${grabLine('SPINNER')}
    ${grabLine('chartRepoSizeInstance')}
    ${grabConst('ARCHIVE_EXTRA_CHARTS')}
    ${grabLine('chartExtraInstances')}
    ${grabLine('chartsLoadSeq')}
    ${grabLine('dateAdapterReady')}
${grab('_parseTs')}
${grab('_fmtTs')}
${grab('_dateAdapter')}
${grab('_installDateAdapter')}
${grab('_timeAxis')}
${grab('_yAxis')}
${grab('_alignedCfg')}
${grab('_commonTimeRange')}
${grab('_tsTitle')}
${grab('_datedRows')}
${grab('_fmtBytes')}
${grab('_fmtDuration')}
${grab('_showChartMsg')}
${grab('_hideChartMsg')}
async ${grab('loadCharts')}
${grab('_safeRender')}
${grab('_errLine')}
${grab('respError')}
${grab('_parseHistoryResponse')}
${grab('_pruneGain')}
${grab('_renderRepoSizeAndPruneGainCharts')}
${grab('_fadeFor')}
${grab('_renderArchiveSizeChart')}
${grab('_renderArchiveExtraChart')}
    return {loadCharts,_safeRender,extra:ARCHIVE_EXTRA_CHARTS,SPINNER};`)(cdom,{built,live,destroyed,noChart,calls:apiCalls,resp:()=>resp,adapter:adapters});
  const charts=mkCharts(false);
  const ok=rows=>({exitcode:0,httpStatus:200,stdout:JSON.stringify({rows}),stderr:''});
  const allIds=['chartRepoSize','chartPruneGain','chartArchiveSize',...charts.extra];
  eq('graphiques : chaque id a son bloc HTML (canvas et message)',
     allIds.filter(id=>!new RegExp('<canvas id="'+id+'"').test(markup)||!htmlIds.has(id+'Msg')),[]);
  const spinners=()=>allIds.filter(id=>{ const m=cdom.byId(id+'Msg'); return !m||(!m.hidden&&m.querySelector('.spinner')); });
  const tryLoad=async()=>{ try{ await charts.loadCharts('n'); return null; } catch(e){ return String(e); } };
  // UI 1.24.0 : dates au format réel (updated_at : datetime('now') de SQLite, UTC ; archive_date : borg, heure locale)
  const repoRows=[{updated_at:'2026-09-01 08:00:05',op:'bkp',unique_csize:100,total_size:300,total_csize:200},
                   {updated_at:'2026-09-03 08:30:00',op:'prune',unique_csize:60,total_size:250,total_csize:150}];
  const archRows=k=>[{archive_date:'2026-09-01T10:00:00.000000',original_size:1000*k,compressed_size:600,deduplicated_size:50,files_added:1,
                      files_modified:2,files_removed:0,changed_during_backup:0,read_errors:0,duration:12,pruned:true},
                     {archive_date:'2026-09-03T10:30:00.000000',original_size:1100*k,compressed_size:650,deduplicated_size:40,files_added:0,
                      files_modified:3,files_removed:1,changed_during_backup:0,read_errors:0,duration:15,pruned:false}];
  resp={'/repohistory':ok(repoRows),'/archivehistory':ok(archRows(1))};
  const err1=await tryLoad();
  eq('graphiques avec lignes : sans exception, les 5 construits et eux seuls',[err1,built.map(b=>b.id).sort()],[null,[...chartIds].sort()]);
  eq('graphiques : /repohistory et /archivehistory demandés en GET pour le nick affiché',apiCalls.slice().sort(),
     [['GET','/archivehistory','n'],['GET','/repohistory','n']]);
  eq('graphiques avec lignes : aucun indicateur de chargement laissé',spinners(),[]);
  const cfgOf=id=>(built.find(b=>b.id===id)||{cfg:{data:{datasets:[]},options:{plugins:{tooltip:{callbacks:{}}}}}}).cfg;
  const as=cfgOf('chartArchiveSize');
  eq('courbe des tailles : original_size, compressed_size, deduplicated_size, chacune avec sa donnée',
     as.data.datasets.map(d=>[d.label,d.data.map(p=>p.y)]),
     [['original_size',[1000,1100]],['compressed_size',[600,650]],['deduplicated_size',[50,40]]]);
  const faded=cfg=>cfg.data.datasets.length>0 && cfg.data.datasets.every(d=>{ const c=d.pointBackgroundColor||d.backgroundColor;
    return Array.isArray(c) && c[0].endsWith('4D') && !c[1].endsWith('4D'); });
  // UI 1.24.0 : titre = date du point en heure locale ISO (plus le libellé de catégorie)
  const titled=cfg=>{ const t=cfg.options.plugins.tooltip.callbacks.title;
    return !!t && t([{label:'x',dataIndex:0}])==='2026-09-01 10:00 (supprimée)' && t([{label:'x',dataIndex:1}])==='2026-09-03 10:30'; };
  eq('archive supprimée (pruned) : atténuée (…4D) et « (supprimée) » dans l\'infobulle, graphiques par archive',
     ['chartArchiveSize',...charts.extra].map(id=>[id,faded(cfgOf(id)),titled(cfgOf(id))]),
     ['chartArchiveSize',...charts.extra].map(id=>[id,true,true]));
  built.length=0;
  resp={'/repohistory':ok([]),'/archivehistory':ok([])};
  const err2=await tryLoad();
  const msgs=allIds.map(id=>{ const m=cdom.byId(id+'Msg'), c=cdom.byId(id);
    return !!m && !m.hidden && m.textContent.length>0 && m.textContent!=='Aucune donnée.' && !m.querySelector('.spinner') && !!c && c.hidden; });
  const texts=allIds.map(id=>(cdom.byId(id+'Msg')||{}).textContent);
  eq('graphiques sans lignes (rows: []) : sans exception, rien construit, le message propre à chaque graphique',
     [err2,built.length,msgs,new Set(texts).size],[null,0,allIds.map(()=>true),allIds.length]);
  // Filet de _safeRender : un rendu qui ne dessine rien ni n'affiche de message -> « Aucune donnée. », jamais un spinner
  const dm=cdom.byId('chartDurationMsg'); dm.innerHTML=charts.SPINNER; dm.hidden=false;
  eq('faux DOM : l\'indicateur de chargement de la page est bien reconnu',!!dm.querySelector('.spinner'),true);
  charts._safeRender(()=>{},['chartDuration']);
  eq('filet : rendu muet -> « Aucune donnée. » à la place du spinner',[dm.textContent,!!dm.querySelector('.spinner')],['Aucune donnée.',false]);
  // Rechargement (story 22) : les instances précédentes sont détruites avant de redessiner, sinon Chart.js refuse le canvas.
  resp={'/repohistory':ok(repoRows),'/archivehistory':ok(archRows(1))};
  await tryLoad(); built.length=0; destroyed.length=0;
  const err3=await tryLoad();
  eq('rechargement avec lignes : sans exception, 5 destroy() puis 5 graphiques',[err3,destroyed.slice().sort(),built.length],
     [null,[...chartIds].sort(),5]);
  // Chargements qui se croisent : le premier (nick a) répond après le second (nick b) -> seul b est dessiné, a ignoré.
  // Réponses par nick (a : 7x, b : 3x) : un dessin tardif de a se verrait à ses données, quel que soit l'ordre des appels.
  let release; const gate=new Promise(r=>{ release=r; });
  resp={a:{'/repohistory':gate.then(()=>ok(repoRows)),'/archivehistory':gate.then(()=>ok(archRows(7)))},
        b:{'/repohistory':ok(repoRows),'/archivehistory':ok(archRows(3))}};
  built.length=0; apiCalls.length=0; let e5=null;
  try{ const first=charts.loadCharts('a'); await charts.loadCharts('b'); release(); await first; } catch(e){ e5=String(e); }
  eq('chargements croisés : seul le dernier dessine, avec ses données, page finale propre',
     [e5,built.length,cfgOf('chartArchiveSize').data.datasets[0].data.map(p=>p.y),spinners(),
      allIds.map(id=>!cdom.byId(id).hidden && cdom.byId(id+'Msg').hidden),apiCalls.filter(c=>c[2]==='b').length],
     [null,5,[3000,3300],[],allIds.map(()=>true),2]);
  // UI 1.24.1 (story 70, D154) : réponse réelle capturée (2026-10-10) — borgHelperWWW (tools/www_server.py, bac à sable lk)
  // lancé avec BORGHELPERWWW_REQUIRE_USER=1 ; GET /api/treehist sans l'en-tête X-User -> HTTP 403, corps {"detail": DETAIL403}
  // (ni exitcode ni stderr ; témoin avec l'en-tête : 200). Même middleware pour toute route sauf /healthz.
  const DETAIL403='Identité utilisateur absente (header X-User) — accès refusé (require_user)';
  // Erreurs de /repohistory et /archivehistory : un message d'erreur par graphique, rien construit, aucune exception.
  for(const [name,r,want] of [['403 capturé (require_user) : le detail du serveur',{httpStatus:403,detail:DETAIL403},DETAIL403],
      ['403 sans detail',{httpStatus:403},'HTTP 403'],['HTTP 500',{httpStatus:500,stdout:'',stderr:''},'HTTP 500'],
      ['HTTP 502 avec code 0',{exitcode:0,httpStatus:502,stdout:'',stderr:''},'HTTP 502'],
      ['code 0, stderr seul',{exitcode:0,httpStatus:200,stdout:'',stderr:'dépôt verrouillé'},'dépôt verrouillé'],
      ['champ error',{exitcode:0,httpStatus:200,stdout:'{"error":"nick inconnu"}',stderr:''},'nick inconnu'],
      ['sans champ rows',{exitcode:0,httpStatus:200,stdout:'{}',stderr:''},'Réponse inattendue'],
      ['exitcode 1, sortie JSON lisible',{exitcode:1,httpStatus:200,stdout:'{"rows":[]}',stderr:'borg en échec'},'borg en échec'],
      ['JSON illisible',{exitcode:0,httpStatus:200,stdout:'pas du json',stderr:''},'Réponse illisible'],
      ['401',{httpStatus:401},'Session expirée — reconnectez-vous.']]){
    resp={'/repohistory':r,'/archivehistory':r}; built.length=0;
    const e=await tryLoad();
    const shown=allIds.map(id=>{ const m=cdom.byId(id+'Msg'), c=cdom.byId(id);
      return !m.hidden && m.className==='error' && m.textContent.includes(want) && c.hidden; });
    eq('graphiques, réponse en erreur ('+name+') : message d\'erreur sur les cinq, rien construit, anciennes instances détruites',
       [e,built.length,shown,spinners(),live.size],[null,0,allIds.map(()=>true),[],0]);
  }
  // Échec partiel : dépôt lisible, archives en erreur -> deux graphiques du dépôt, erreur sur les trois par archive.
  resp={'/repohistory':ok(repoRows),'/archivehistory':{httpStatus:500,stdout:'',stderr:''}}; built.length=0;
  const e6=await tryLoad();
  eq('échec partiel : graphiques du dépôt dessinés, erreur sur ceux des archives',
     [e6,built.map(b=>b.id).sort(),['chartArchiveSize',...charts.extra].map(id=>cdom.byId(id+'Msg').className==='error'
       && !cdom.byId(id+'Msg').hidden)],[null,['chartPruneGain','chartRepoSize'],[true,true,true]]);
  // UI 1.23.0 (A87) : code 1 avec des lignes (history.db illisible) -> graphiques dessinés ET erreur dite dessous ; code 1 sans
  // ligne -> l'erreur seule (jamais « aucune statistique »).
  const part={exitcode:1,httpStatus:400,stdout:JSON.stringify({rows:archRows(1)}),
              stderr:'[ERREUR] SQLite error (h.db): database is locked  [borgHelper v1.0.178]\n'};
  resp={'/repohistory':ok(repoRows),'/archivehistory':part}; built.length=0;
  const e8=await tryLoad();
  const archIds=['chartArchiveSize',...charts.extra];
  eq('code 1 avec lignes : cinq graphiques dessinés, « Données partielles : <erreur> » sous ceux des archives seulement',
     [e8,built.length,archIds.map(id=>!cdom.byId(id).hidden && !cdom.byId(id+'Msg').hidden && cdom.byId(id+'Msg').className==='error'
       && cdom.byId(id+'Msg').textContent==='Données partielles : SQLite error (h.db): database is locked'),
      ['chartRepoSize','chartPruneGain'].map(id=>cdom.byId(id+'Msg').hidden)],[null,5,archIds.map(()=>true),[true,true]]);
  resp={'/repohistory':ok(repoRows),'/archivehistory':{...part,stdout:'{"rows":[]}'}}; built.length=0;
  const e9=await tryLoad();
  eq('code 1 sans ligne : erreur sur les graphiques des archives, jamais « aucune statistique »',
     [e9,archIds.map(id=>cdom.byId(id+'Msg').className==='error' && cdom.byId(id+'Msg').textContent==='SQLite error (h.db): database is locked')],
     [null,archIds.map(()=>true)]);
  // Reprise après une erreur : les messages d'erreur disparaissent, les cinq canvas sont réaffichés.
  resp={'/repohistory':ok(repoRows),'/archivehistory':ok(archRows(1))}; built.length=0;
  const e7=await tryLoad();
  eq('reprise après erreur : cinq graphiques, canvas visibles, messages masqués',
     [e7,built.length,allIds.map(id=>!cdom.byId(id).hidden && cdom.byId(id+'Msg').hidden)],[null,5,allIds.map(()=>true)]);
  // Bibliothèque absente (ni copie locale ni CDN) : message sur les cinq graphiques, rien construit.
  resp={'/repohistory':ok(repoRows),'/archivehistory':ok(archRows(1))}; built.length=0;
  let e4=null; try{ await mkCharts(true).loadCharts('n'); } catch(e){ e4=String(e); }
  eq('bibliothèque de graphiques absente : message sur les cinq, rien construit, sans exception',
     [e4,built.length,allIds.map(id=>{ const m=cdom.byId(id+'Msg'); return !m.hidden && m.className==='error' && cdom.byId(id).hidden
       && m.textContent.startsWith('Bibliothèque de graphiques indisponible'); }),spinners()],[null,0,allIds.map(()=>true),[]]);
  // ── UI 1.24.0 (story 67) : axe temporel réel, premier Prune (D034, D035, D040, D050, D197, D192) ──
  // Faux Chart : échelle `time` sur les cinq graphiques, points {x: horodatage, y}, adaptateur de dates posé une fois.
  resp={'/repohistory':ok(repoRows),'/archivehistory':ok(archRows(1))}; built.length=0;
  await tryLoad();
  const ad=adapters[0]||{};
  eq('axe temporel : adaptateur de dates posé (une fois), complet',
     [adapters.length,['formats','parse','format','add','diff','startOf','endOf'].filter(k=>typeof ad[k]!=='function')],[1,[]]);
  eq('axe temporel : échelle time sur les cinq graphiques, x = horodatages numériques, sans labels de catégorie',
     chartIds.map(id=>{ const c=cfgOf(id); return [id,c.options.scales.x.type,!c.data.labels,
       c.data.datasets.every(d=>d.data.every(p=>typeof p.x==='number'&&isFinite(p.x)))]; }),chartIds.map(id=>[id,'time',true,true]));
  const TU0=globalThis.Date.UTC(2026,8,1,8,0,5);
  const fmtLocal=t=>{ const d=new globalThis.Date(t), p=n=>String(n).padStart(2,'0');   // heure locale ISO, écrite indépendamment de la page
    return d.getFullYear()+'-'+p(d.getMonth()+1)+'-'+p(d.getDate())+' '+p(d.getHours())+':'+p(d.getMinutes()); };
  eq('axe temporel : updated_at lu en UTC, archive_date en heure locale',
     [cfgOf('chartRepoSize').data.datasets[0].data[0].x,cfgOf('chartArchiveSize').data.datasets[0].data[0].x],
     [TU0,new globalThis.Date(2026,8,1,10,0,0).getTime()]);
  // Adaptateur : interface de Chart.js en heure locale (graduations ISO selon l'unité).
  {
    const L=(...a)=>new globalThis.Date(...a).getTime(), t=L(2026,9,4,10,46,17);
    eq('adaptateur : formats ISO par unité (jour, mois, année, heure, minute, seconde)',
       ['day','month','year','hour','minute','second','week','quarter','datetime'].map(u=>ad.format(t,ad.formats()[u])),
       ['2026-10-04','2026-10','2026','2026-10-04 10:46','2026-10-04 10:46','2026-10-04 10:46:17','2026-10-04','2026-10','2026-10-04 10:46']);
    eq('adaptateur : startOf / endOf / add / diff',
       [ad.startOf(t,'hour')===L(2026,9,4,10),ad.startOf(t,'day')===L(2026,9,4),ad.startOf(t,'month')===L(2026,9,1),
        ad.startOf(t,'quarter')===L(2026,9,1),ad.startOf(t,'year')===L(2026,0,1),ad.startOf(t,'isoWeek',1)===L(2026,8,28),
        ad.startOf(t,'week')===L(2026,9,4),ad.endOf(t,'day')===L(2026,9,5)-1,ad.add(t,1,'month')===L(2026,10,4,10,46,17),
        ad.add(t,2,'day')===L(2026,9,6,10,46,17),ad.diff(L(2026,9,14),L(2026,9,4),'day'),ad.diff(L(2027,0,1),L(2026,9,1),'month'),
        ad.parse(t),ad.parse(null),ad.parse('n\'importe quoi')],
       [true,true,true,true,true,true,true,true,true,true,10,3,t,null,null]);
  }
  // Premier Prune : mesure précédente = baseline (borgHelper ≥ 1.0.192) ; sans elle : marqué sans barre, note.
  const firstPrune=[{id:9,op:'prune',unique_csize:60,total_size:1,total_csize:1,updated_at:'2026-09-03 08:30:00'},
                    {id:10,op:'bkp',unique_csize:70,total_size:1,total_csize:1,updated_at:'2026-09-04 08:30:00'}];
  const okB=(rows,extra)=>({exitcode:0,httpStatus:200,stderr:'',stdout:JSON.stringify(Object.assign({rows},extra))});
  const pgNote=()=>{ const n=cdom.byId('chartPruneGainNote'); return n.hidden?null:n.textContent; };
  resp={'/repohistory':okB(firstPrune,{baseline:{id:8,op:'bkp',unique_csize:100,total_size:1,total_csize:1,updated_at:'2026-07-01 00:00:00'}}),
        '/archivehistory':ok(archRows(1))}; built.length=0;
  const eB=await tryLoad(); const gB=cfgOf('chartPruneGain');
  eq('premier Prune, base gardée : barre = baseline.unique_csize - prune.unique_csize, base jamais dessinée, aucune note',
     [eB,gB.data.datasets.map(d=>d.data.map(p=>p.y)),cfgOf('chartRepoSize').data.datasets[0].data.map(p=>p.y),pgNote()],
     [null,[[40]],[60,70],null]);
  for(const [nm,extra] of [['baseline null',{baseline:null}],['champ baseline absent (borgHelper < 1.0.192)',{}]]){
    resp={'/repohistory':okB(firstPrune,extra),'/archivehistory':ok(archRows(1))}; built.length=0;
    const e=await tryLoad(); const g=cfgOf('chartPruneGain'), cb=g.options.plugins.tooltip.callbacks;
    eq('premier Prune sans base ('+nm+') : marqué sans barre (croix à 0), infobulle et ligne sous le graphique',
       [e,g.data.datasets.map(d=>[d.type||'bar',d.data.map(p=>[p.x,p.y])]),cb.label({datasetIndex:1,parsed:{y:0}}),
        cb.title([{datasetIndex:1,dataIndex:0}]),pgNote(),!cdom.byId('chartPruneGain').hidden,cdom.byId('chartPruneGainMsg').hidden],
       [null,[['bar',[]],['line',[[globalThis.Date.UTC(2026,8,3,8,30),0]]]],'Prune : gain inconnu : aucune mesure précédente',
        fmtLocal(globalThis.Date.UTC(2026,8,3,8,30)),'Prune du '+fmtLocal(globalThis.Date.UTC(2026,8,3,8,30))+' : gain inconnu : aucune mesure précédente.',
        true,true]);
  }
  resp={'/repohistory':ok(repoRows),'/archivehistory':ok(archRows(1))}; built.length=0; await tryLoad();
  eq('note « gain inconnu » retirée au rechargement suivant (Prune précédé d\'une mesure)',[pgNote(),cfgOf('chartPruneGain').data.datasets.length],[null,1]);
  // Story 101 : gain d'un Prune = before_unique_csize - unique_csize (mesure d'avant borg prune) ; ligne ancienne : calcul d'avant, mais
  // un résultat négatif devient un point « gain inconnu (Bkp d'un autre nick ?) », jamais une barre négative.
  {
    const mk=(prune)=>[{id:1,op:'bkp',unique_csize:1080,total_size:1,total_csize:1,updated_at:'2026-09-01 08:00:00'},
                       Object.assign({id:2,op:'prune',total_size:1,total_csize:1,updated_at:'2026-09-02 08:30:00'},prune)];
    const run101=async(prune)=>{ resp={'/repohistory':ok(mk(prune)),'/archivehistory':ok(archRows(1))}; built.length=0;
      const e=await tryLoad(); const g=cfgOf('chartPruneGain'); return [e,g.data.datasets.map(d=>[d.type||'bar',d.data.map(p=>p.y)]),pgNote()]; };
    eq('101 : dépôt partagé, Prune sans suppression (avant = après, Bkp d\'un autre nick entre-temps) : barre de gain 0, jamais négative',
       await run101({unique_csize:3002446,before_unique_csize:3002446}),[null,[['bar',[0]]],null]);
    eq('101 : Prune qui libère 3 Mo propres au nick : gain = avant - après, même si la ligne précédente du nick est plus petite',
       await run101({unique_csize:3000,before_unique_csize:3003000}),[null,[['bar',[3000000]]],null]);
    eq('101 : ligne ancienne (sans mesure d\'avant), calcul négatif : point « gain inconnu (Bkp d\'un autre nick ?) », aucune barre',
       await run101({unique_csize:3002446}),[null,[['bar',[]],['line',[0]]],'Prune du '+fmtLocal(globalThis.Date.UTC(2026,8,2,8,30))+' : gain inconnu (Bkp d\'un autre nick ?).']);
    // #1/#2/#8 : avant < après (Bkp concurrent d'un autre nick) = croix, jamais de barre négative ; légende générique, cause dans l'infobulle et la note
    const tips=async(rowsX)=>{ resp={'/repohistory':ok(rowsX),'/archivehistory':ok(archRows(1))}; built.length=0;
      const e=await tryLoad(); const g=cfgOf('chartPruneGain'), cb=g.options.plugins.tooltip.callbacks, ds=g.data.datasets;
      return [e,ds.map(d=>[d.type||'bar',d.data.map(p=>p.y)]),ds[1]?ds[1].label:null,
              ds[1]?ds[1].data.map((_p,i)=>cb.label({datasetIndex:1,dataIndex:i,parsed:{y:0}})):[],pgNote()]; };
    const N1='Prune : gain inconnu (Bkp concurrent ?)', N2='Prune : gain inconnu (Bkp d\'un autre nick ?)', N3='Prune : gain inconnu : aucune mesure précédente';
    const tm=t=>fmtLocal(globalThis.Date.UTC(2026,8,t,8,30));
    eq('101 : before < after (Bkp concurrent) : croix, légende générique, infobulle et note « Bkp concurrent ? », aucune barre',
       await tips(mk({unique_csize:3002446,before_unique_csize:1000})),
       [null,[['bar',[]],['line',[0]]],'Prune (gain inconnu)',[N1],'Prune du '+tm(2)+' : gain inconnu (Bkp concurrent ?).']);
    eq('101 : cause « ligne ancienne négative » : légende générique, infobulle « autre nick »',
       await tips(mk({unique_csize:3002446})),[null,[['bar',[]],['line',[0]]],'Prune (gain inconnu)',[N2],'Prune du '+tm(2)+' : gain inconnu (Bkp d\'un autre nick ?).']);
    // fenêtre mêlée : sans mesure précédente (baseline absente), ancienne négative, concurrent, puis une barre
    const mixed=[{id:1,op:'prune',unique_csize:10,total_size:1,total_csize:1,updated_at:'2026-09-01 08:30:00'},
                 {id:2,op:'bkp',unique_csize:5,total_size:1,total_csize:1,updated_at:'2026-09-02 08:30:00'},
                 {id:3,op:'prune',unique_csize:50,total_size:1,total_csize:1,updated_at:'2026-09-03 08:30:00'},
                 {id:4,op:'prune',unique_csize:60,before_unique_csize:20,total_size:1,total_csize:1,updated_at:'2026-09-04 08:30:00'},
                 {id:5,op:'prune',unique_csize:30,before_unique_csize:90,total_size:1,total_csize:1,updated_at:'2026-09-05 08:30:00'}];
    eq('101 : fenêtre mêlée (aucune mesure, négative ancienne, concurrent, barre) : légende générique, trois infobulles de causes, une barre',
       await tips(mixed),[null,[['bar',[60]],['line',[0,0,0]]],'Prune (gain inconnu)',[N3,N2,N1],
        'Prune du '+tm(1)+' : gain inconnu : aucune mesure précédente. Prune du '+tm(3)+' : gain inconnu (Bkp d\'un autre nick ?). Prune du '+tm(4)+' : gain inconnu (Bkp concurrent ?).']);
    eq('101 : ligne ancienne, calcul positif : barre comme avant',await run101({unique_csize:80}),[null,[['bar',[1000]]],null]);
    eq('101 : before_unique_csize null (mesure d\'avant en échec) = ligne ancienne',await run101({unique_csize:80,before_unique_csize:null}),[null,[['bar',[1000]]],null]);
  }
  // Date illisible : ligne hors de l'axe, graphique dessiné, jamais d'exception ; même updated_at : deux points.
  const badRepo=[{op:'bkp',unique_csize:1,updated_at:''},{op:'bkp',unique_csize:2,updated_at:'2026-09-01 08:00:00'},
                 {op:'index',unique_csize:3,updated_at:'2026-09-01 08:00:00'},{op:'bkp',unique_csize:4,updated_at:'pas une date'},
                 {op:'bkp',unique_csize:5,updated_at:'2026-02-30 08:00:00'},{op:'prune',unique_csize:6,updated_at:null},
                 {op:'prune',unique_csize:1,updated_at:'2026-09-02 08:00:00'}];
  const badArch=archRows(1).concat([{archive_date:'2026-13-01T00:00:00',original_size:9,duration:9,files_added:9},{archive_date:'',duration:9}]);
  resp={'/repohistory':ok(badRepo),'/archivehistory':ok(badArch)}; built.length=0;
  const eBad=await tryLoad();
  eq('date illisible : lignes hors de l\'axe, cinq graphiques dessinés, sans exception ; même updated_at : deux points distincts',
     [eBad,built.length,cfgOf('chartRepoSize').data.datasets[0].data.map(p=>p.y),
      cfgOf('chartPruneGain').data.datasets.map(d=>d.data.map(p=>p.y)),['chartArchiveSize',...charts.extra].map(id=>cfgOf(id).data.datasets[0].data.length)],
     [null,5,[2,3,1],[[5]],[2,2,2]]);
  // Valeurs portées seulement par une ligne à date illisible : graphique par archive vide -> son message (jamais un canvas vide).
  resp={'/repohistory':ok(repoRows),'/archivehistory':ok([{archive_date:'2026-09-01T10:00:00',original_size:1,compressed_size:1,deduplicated_size:1,
    duration:null,files_added:null,files_modified:null,files_removed:null,changed_during_backup:null,read_errors:null},
    {archive_date:'',original_size:2,duration:7,files_added:3,files_modified:1,files_removed:1,changed_during_backup:1,read_errors:1}])};
  built.length=0;
  const eUnd=await tryLoad();
  eq('valeurs seulement sur une ligne non datée : Durée et Fichiers modifiés -> leur message « Aucun… », rien construit pour eux',
     [eUnd,built.map(b=>b.id).sort(),charts.extra.map(id=>[cdom.byId(id).hidden,cdom.byId(id+'Msg').hidden,cdom.byId(id+'Msg').textContent.startsWith('Aucun')])],
     [null,['chartArchiveSize','chartPruneGain','chartRepoSize'],charts.extra.map(()=>[true,false,true])]);
  // Une seule ligne par source, à la même date : un point, axe d'un jour centré sur lui, une graduation à sa date (story 132 :
  // une seule date sur la PAGE -> fenêtre d'un jour pour les cinq graphiques).
  const locStr=t=>{ const d=new globalThis.Date(t), p=n=>String(n).padStart(2,'0');   // archive_date (heure locale) du même instant
    return d.getFullYear()+'-'+p(d.getMonth()+1)+'-'+p(d.getDate())+'T'+p(d.getHours())+':'+p(d.getMinutes())+':'+p(d.getSeconds())+'.000000'; };
  const arch1={archive_date:locStr(TU0),original_size:1100,compressed_size:650,deduplicated_size:40,files_added:0,
               files_modified:3,files_removed:1,changed_during_backup:0,read_errors:0,duration:15,pruned:false};
  resp={'/repohistory':ok([repoRows[0]]),'/archivehistory':ok([arch1])}; built.length=0;
  const e1=await tryLoad(); const x1=cfgOf('chartRepoSize').options.scales.x;
  eq('une seule ligne : graphiques dessinés, axe d\'un jour centré sur le point, graduation à sa date',
     [e1,built.map(b=>b.id).sort(),x1.max-TU0,TU0-x1.min,x1.ticks.source,x1.time.unit],
     [null,['chartArchiveSize','chartDuration','chartFileChanges','chartRepoSize'],432e5,432e5,'data','minute']);
  // ── UI 1.31.0 (story 132) : même échelle temporelle sur tous les graphiques de la page ──
  // Lectures de configuration / d'échelle : jamais d'exception si une clé manque (le code de l'UI change) — l'écart sort en FAIL du contrôle visé.
  const opt=(o,...ks)=>ks.reduce((a,k)=>a==null?undefined:a[k],o);
  const sxv=(c,k)=>opt(c,'scales','x',k);   // vraie Chart.js : min / max de l'axe X d'un graphique (undefined si absent)
  const pxv=(c,t)=>{ const sc=opt(c,'scales','x'); return sc&&typeof sc.getPixelForValue==='function'?sc.getPixelForValue(t):NaN; };
  const spreadOf=a=>Math.max(...a)-Math.min(...a);   // NaN si une valeur manque
  const xs=()=>chartIds.filter(id=>built.some(b=>b.id===id)).map(id=>{ const x=opt(cfgOf(id),'options','scales','x')||{}; return [id,x.min,x.max]; });
  const sameXY=a=>a.length>0 && a.every(r=>r[1]===a[0][1] && r[2]===a[0][2]);
  const loc=(y,m,d,h,mi,sec)=>new globalThis.Date(y,m,d,h||0,mi||0,sec||0).getTime();
  const archAt=(dates,extra)=>dates.map((d,i)=>Object.assign({archive_date:d,original_size:1000+i,compressed_size:600,deduplicated_size:50,files_added:1,
    files_modified:2,files_removed:0,changed_during_backup:0,read_errors:0,duration:10+i,pruned:false},extra||{}));
  const repoAt=dates=>dates.map((d,i)=>({id:i+1,op:i>0?'prune':'bkp',unique_csize:100+i,total_size:300,total_csize:200,updated_at:d}));
  const pad=(a,b)=>Math.max(1000,Math.round((b-a)*0.03));
  // Sources décalées : dépôt depuis janvier, archives depuis mars -> les cinq axes vont de janvier à la date la plus récente.
  {
    const rMin=globalThis.Date.UTC(2026,0,5,8,0,0), rMax=globalThis.Date.UTC(2026,3,20,8,0,0);
    const aMax=loc(2026,4,2,10);   // la plus récente : une archive de mai
    resp={'/repohistory':ok(repoAt(['2026-01-05 08:00:00','2026-04-20 08:00:00'])),'/archivehistory':ok(archAt(['2026-03-01T10:00:00.000000','2026-05-02T10:00:00.000000']))};
    built.length=0; const e=await tryLoad(); const lo=rMin, hi=Math.max(rMax,aMax);
    eq('plage commune, sources décalées : les cinq axes X ont les mêmes min/max = plus ancienne et plus récente date de la page (+ marge)',
       [e,xs().length,sameXY(xs()),(xs()[0]||[])[1],(xs()[0]||[])[2]],[null,5,true,lo-pad(lo,hi),hi+pad(lo,hi)]);
    const cs=chartIds.map(id=>opt(cfgOf(id),'options','scales')||{});
    eq('plage commune : axe X sans offset (barres comme lignes) ni décalage de grille, axe Y de largeur fixe commune, sur les cinq',
       [cs.map(sc=>[opt(sc,'x','offset'),opt(sc,'x','grid','offset'),opt(sc,'x','type')]),cs.map(sc=>{ const o={width:1}; const f=opt(sc,'y','afterFit'); if(typeof f!=='function') return null; try{ f(o); }catch(e){ return null; } return o.width; })],
       [chartIds.map(()=>[false,false,'time']),chartIds.map(()=>88)]);
    eq('plage commune : zone de tracé identique (autoPadding coupé) et marqueurs des extrémités non rognés (clip 10 px, 10 px réservés à droite), sur les cinq',
       chartIds.map(id=>{ const c=cfgOf(id); return [opt(c,'options','layout','autoPadding'),opt(c,'options','layout','padding'),
         (opt(c,'data','datasets')||[]).length>0&&c.data.datasets.every(d=>!!d&&!!d.clip&&['left','right','top','bottom'].every(k=>d.clip[k]===10))]; }),
       chartIds.map(()=>[false,{left:0,top:0,bottom:0,right:10},true]));
  }
  // Une date sur la page « à la minute près » (matrice) : étendue < 60 s -> fenêtre d'un jour centrée sur le milieu, identique sur les cinq ;
  // étendue >= 60 s -> plage avec marge, pas la fenêtre.
  for(const [gap,window1j] of [[0,true],[30,true],[59,true],[60,false],[61,false]]){
    const t0=globalThis.Date.UTC(2026,5,10,8,0,0), tA=t0+gap*1000;
    resp={'/repohistory':ok(repoAt(['2026-06-10 08:00:00']).concat([{id:2,op:'prune',unique_csize:50,total_size:1,total_csize:1,updated_at:'2026-06-10 08:00:00'}])),
          '/archivehistory':ok(archAt([locStr(tA)]))};
    built.length=0; const e=await tryLoad(); const x=(xs()[0]||[]);
    const mid=Math.round((t0+tA)/2), p=pad(t0,tA);
    eq('plage commune, écart de '+gap+' s entre la mesure et l\'archive : '+(window1j?'fenêtre d\'un jour centrée sur le milieu':'plage avec marge, pas la fenêtre'),
       [e,xs().length,sameXY(xs()),x[1],x[2],opt(cfgOf('chartRepoSize'),'options','scales','x','time','unit')||null],
       window1j?[null,5,true,mid-432e5,mid+432e5,'minute']:[null,5,true,t0-p,tA+p,null]);
  }
  // Une source en erreur : dépôt en erreur -> deux messages, trois graphiques d'archives sur la plage des archives seule.
  {
    const a0=loc(2026,2,1,10), a1=loc(2026,4,2,10);
    resp={'/repohistory':{httpStatus:500,stdout:'',stderr:''},'/archivehistory':ok(archAt(['2026-03-01T10:00:00.000000','2026-05-02T10:00:00.000000']))};
    built.length=0; const e=await tryLoad();
    eq('plage commune, /repohistory en erreur : les trois graphiques d\'archives sur la plage des archives seule',
       [e,built.map(b=>b.id).sort(),sameXY(xs()),(xs()[0]||[])[1],(xs()[0]||[])[2],['chartRepoSize','chartPruneGain'].map(id=>cdom.byId(id+'Msg').className)],
       [null,['chartArchiveSize','chartDuration','chartFileChanges'],true,a0-pad(a0,a1),a1+pad(a0,a1),['error','error']]);
    // et l'inverse : archives en erreur -> les deux graphiques du dépôt sur la plage du dépôt
    const r0=globalThis.Date.UTC(2026,0,5,8), r1=globalThis.Date.UTC(2026,3,20,8);
    resp={'/repohistory':ok(repoAt(['2026-01-05 08:00:00','2026-04-20 08:00:00'])),'/archivehistory':{httpStatus:500,stdout:'',stderr:''}};
    built.length=0; await tryLoad();
    eq('plage commune, /archivehistory en erreur : les deux graphiques du dépôt sur la plage du dépôt seule',
       [built.map(b=>b.id).sort(),(xs()[0]||[])[1],(xs()[0]||[])[2]],[['chartPruneGain','chartRepoSize'].sort(),r0-pad(r0,r1),r1+pad(r0,r1)]);
  }
  // Graphique vide : aucune durée enregistrée -> message propre, les quatre autres sur la plage de la page (dates de ses archives comprises).
  {
    const r0=globalThis.Date.UTC(2026,0,5,8), a1=loc(2026,4,2,10);
    resp={'/repohistory':ok(repoAt(['2026-01-05 08:00:00'])),'/archivehistory':ok(archAt(['2026-03-01T10:00:00.000000','2026-05-02T10:00:00.000000'],{duration:null}))};
    built.length=0; const e=await tryLoad();
    eq('plage commune, graphique vide (aucune durée) : son message, les autres axes sur la plage de la page',
       [e,built.map(b=>b.id).sort(),sameXY(xs()),(xs()[0]||[])[1],(xs()[0]||[])[2],cdom.byId('chartDurationMsg').textContent.startsWith('Aucune durée'),cdom.byId('chartDuration').hidden],
       [null,['chartArchiveSize','chartFileChanges','chartRepoSize'],true,r0-pad(r0,a1),a1+pad(r0,a1),true,true]);
  }
  // Dates illisibles : écartées de la plage ; données partielles (code 1 avec lignes) : comptées dans la plage.
  {
    const r0=globalThis.Date.UTC(2026,5,10,8), r1=globalThis.Date.UTC(2026,5,12,8);
    resp={'/repohistory':ok(repoAt(['','2026-06-10 08:00:00','pas une date','2026-06-12 08:00:00','2026-02-30 08:00:00'])),
          '/archivehistory':ok(archAt(['2026-13-01T00:00:00','2026-06-11T10:00:00.000000','']))};
    built.length=0; const e=await tryLoad();
    eq('plage commune, dates illisibles : hors axe et hors plage, sans exception',
       [e,sameXY(xs()),(xs()[0]||[])[1],(xs()[0]||[])[2]],[null,true,r0-pad(r0,r1),r1+pad(r0,r1)]);
    const a0=loc(2026,5,1,10);
    const partR={exitcode:1,httpStatus:400,stdout:JSON.stringify({rows:archAt(['2026-06-01T10:00:00.000000'])}),stderr:'[ERREUR] SQLite error (h.db): database is locked\n'};
    resp={'/repohistory':ok(repoAt(['2026-06-10 08:00:00','2026-06-12 08:00:00'])),'/archivehistory':partR};
    built.length=0; const e2=await tryLoad();
    eq('plage commune, données partielles : les lignes servies comptent dans la plage, le message reste dessous',
       [e2,sameXY(xs()),(xs()[0]||[])[1],(xs()[0]||[])[2],cdom.byId('chartDurationMsg').textContent],
       [null,true,a0-pad(a0,r1),r1+pad(a0,r1),'Données partielles : SQLite error (h.db): database is locked']);
  }
  // Une date sur la page (graphique vide compris) et navigation : la plage est recalculée, rien gardé d'un chargement à l'autre.
  {
    resp={'/repohistory':ok(repoAt(['2026-01-05 08:00:00','2026-04-20 08:00:00'])),'/archivehistory':ok(archAt(['2026-03-01T10:00:00.000000']))};
    built.length=0; await tryLoad(); const first=(xs()[0]||[]).slice(1);
    resp={'/repohistory':ok(repoAt(['2026-07-05 08:00:00','2026-07-06 08:00:00'])),'/archivehistory':ok(archAt(['2026-07-05T10:00:00.000000']))};
    built.length=0; await tryLoad(); const second=xs();
    const aL=loc(2026,6,5,10), r0=Math.min(globalThis.Date.UTC(2026,6,5,8),aL), r1=Math.max(globalThis.Date.UTC(2026,6,6,8),aL);   // archive en heure locale : indépendant du fuseau
    eq('plage commune : recalculée à chaque chargement (autre nick : aucune borne de la page précédente)',
       [first[0]!==(second[0]||[])[1],sameXY(second),(second[0]||[])[1],(second[0]||[])[2]],[true,true,r0-pad(r0,r1),r1+pad(r0,r1)]);
  }

  // Vraie Chart.js (vendor/chartjs, servie par borgHelperWWW) sur un canvas simulé, avec l'adaptateur de la page : graduations,
  // position des points. TZ Europe/Paris : updated_at (UTC) et archive_date (local) diffèrent de 2 h dans le texte.
  const tzPrev=process.env.TZ; process.env.TZ='Europe/Paris';
  try{
    const cjs=fs.readFileSync(path.join(__dirname,'vendor','chartjs','chart.umd.min.js'),'utf8');
    const mod={exports:{}}; new Function('module','exports',cjs)(mod,mod.exports); const RealChart=mod.exports;
    const rdom={els:{},byId(id){
      if(!htmlIds.has(id)) return null;
      if(this.els[id]) return this.els[id];
      const el={id,hidden:false,className:'',textContent:'',innerHTML:'',width:800,height:300,style:{},querySelector:()=>null};
      const ctx=new Proxy({canvas:el},{get(t,k){ if(k==='measureText') return x=>({width:String(x).length*6}); return k in t?t[k]:()=>{}; },
                                       set(t,k,v){ t[k]=v; return true; }});
      el.getContext=()=>ctx; return this.els[id]=el; }};
    const real=new Function('rdom','Chart',`
      const document={getElementById:id=>rdom.byId(id)};
      ${grabLine('chartRepoSizeInstance')}
      ${grabLine('chartExtraInstances')}
      ${grabLine('dateAdapterReady')}
${grab('_parseTs')}
${grab('_fmtTs')}
${grab('_dateAdapter')}
${grab('_installDateAdapter')}
${grab('_timeAxis')}
${grab('_yAxis')}
${grab('_alignedCfg')}
${grab('_commonTimeRange')}
${grab('_tsTitle')}
${grab('_datedRows')}
${grab('_fmtBytes')}
${grab('_fmtDuration')}
${grab('_showChartMsg')}
${grab('_hideChartMsg')}
${grab('_errLine')}
${grab('respError')}
${grab('_parseHistoryResponse')}
${grab('_pruneGain')}
${grab('_renderRepoSizeAndPruneGainCharts')}
${grab('_fadeFor')}
${grab('_renderArchiveSizeChart')}
${grab('_renderArchiveExtraChart')}
      _installDateAdapter();
      return {repo:(r,g)=>_renderRepoSizeAndPruneGainCharts(r,g),arch:(r,g)=>_renderArchiveSizeChart(r,g),extra:(id,r,g)=>_renderArchiveExtraChart(id,r,g),range:(a,b)=>_commonTimeRange(a,b),
              get:id=>({chartRepoSize:chartRepoSizeInstance,chartPruneGain:chartPruneGainInstance,chartArchiveSize:chartArchiveSizeInstance})[id]||chartExtraInstances[id]};`)(rdom,RealChart);
    const tryR=f=>{ try{ f(); return null; } catch(e){ return String(e); } };
    const px=(c,ds=0)=>c.getDatasetMeta(ds).data.map(e=>e.x);
    const ticks=c=>c.scales.x.ticks.map(t=>t.label);
    const titleOf=(c,i,ds=0)=>c.options.plugins.tooltip.callbacks.title([{dataIndex:i,datasetIndex:ds}]);
    // Espacement proportionnel au temps : (x_i - x_0) / (t_i - t_0) constant.
    const proportional=(xs,ts)=>{ const k=(xs[xs.length-1]-xs[0])/(ts[ts.length-1]-ts[0]);
      return k>0 && xs.every((x,i)=>Math.abs((x-xs[0])-k*(ts[i]-ts[0]))<1e-6*Math.abs(xs[xs.length-1]-xs[0])+1e-9); };
    // Réponses réelles capturées (story 67, 2026-10-09) : borgHelper 1.0.192 servi par borgHelperWWW (tools/www_server.py), bac à
    // sable à dépôts neufs — sa : Bkp à J, J+5 s, J+35 s puis Prune (KEEP_DAILY=1) ; sb (STATS_RETENTION_MONTHS=1) : mesures
    // reculées hors fenêtre, Bkp puis Prune réels -> rows = [prune], baseline = mesure du Bkp.
    const CAP={
    'sa/repohistory':{exitcode:0,httpStatus:200,stderr:"",stdout:JSON.stringify({"borghelper_version":"1.0.192","nick":"sa","rows":[{"id":1,"op":"bkp","unique_csize":21085,"total_size":20000,"total_csize":20043,"updated_at":"2026-10-09 13:50:16"},{"id":2,"op":"bkp","unique_csize":52246,"total_size":70000,"total_csize":70129,"updated_at":"2026-10-09 13:50:21"},{"id":3,"op":"bkp","unique_csize":93478,"total_size":160000,"total_csize":160258,"updated_at":"2026-10-09 13:50:51"},{"id":4,"op":"prune","unique_csize":91318,"total_size":90000,"total_csize":90129,"updated_at":"2026-10-09 13:51:17"}],"baseline":null})},
    'sa/archivehistory':{exitcode:0,httpStatus:200,stderr:"",stdout:JSON.stringify({"borghelper_version":"1.0.192","nick":"sa","rows":[{"archive":"p-sxb-35-a-2026-10-09T155015","archive_date":"2026-10-09T15:50:15.000000","duration":0.025564,"original_size":20808,"compressed_size":20803,"deduplicated_size":20803,"nfiles":1,"changed_during_backup":0,"read_errors":0,"files_added":null,"files_modified":null,"files_removed":null,"borg_version":null,"borg_server_version":null,"reconciled":false,"pruned":true},{"archive":"p-sxb-35-a-2026-10-09T155021","archive_date":"2026-10-09T15:50:21.000000","duration":0.026639,"original_size":50808,"compressed_size":50843,"deduplicated_size":30800,"nfiles":2,"changed_during_backup":0,"read_errors":0,"files_added":1,"files_modified":0,"files_removed":0,"borg_version":null,"borg_server_version":null,"reconciled":false,"pruned":true},{"archive":"p-sxb-35-a-2026-10-09T155050","archive_date":"2026-10-09T15:50:50.000000","duration":0.026962,"original_size":90812,"compressed_size":90889,"deduplicated_size":40803,"nfiles":3,"changed_during_backup":0,"read_errors":0,"borg_version":"1.2.6","borg_server_version":"1.2.6","reconciled":false,"files_added":1,"files_modified":0,"files_removed":0,"pruned":false}]})},
    'sb/repohistory':{exitcode:0,httpStatus:200,stderr:"",stdout:JSON.stringify({"borghelper_version":"1.0.192","nick":"sb","rows":[{"id":9,"op":"prune","unique_csize":76324,"total_size":75000,"total_csize":75129,"updated_at":"2026-10-09 13:51:55"}],"baseline":{"id":8,"op":"bkp","unique_csize":77444,"total_size":125000,"total_csize":125215,"updated_at":"2026-09-08 13:51:49"}})},
    'sb/archivehistory':{exitcode:0,httpStatus:200,stderr:"",stdout:JSON.stringify({"borghelper_version":"1.0.192","nick":"sb","rows":[{"archive":"p-sxb-35-b-2026-10-09T155057","archive_date":"2026-10-09T15:50:57.000000","duration":0.024958,"original_size":20808,"compressed_size":20800,"deduplicated_size":20800,"nfiles":1,"changed_during_backup":0,"read_errors":0,"files_added":null,"files_modified":null,"files_removed":null,"borg_version":null,"borg_server_version":null,"reconciled":false,"pruned":true},{"archive":"p-sxb-35-b-2026-10-09T155102","archive_date":"2026-10-09T15:51:02.000000","duration":0.026051,"original_size":50808,"compressed_size":50843,"deduplicated_size":30800,"nfiles":2,"changed_during_backup":0,"read_errors":0,"files_added":1,"files_modified":0,"files_removed":0,"borg_version":null,"borg_server_version":null,"reconciled":false,"pruned":true},{"archive":"p-sxb-35-b-2026-10-09T155149","archive_date":"2026-10-09T15:51:49.000000","duration":0.032272,"original_size":75812,"compressed_size":75889,"deduplicated_size":25803,"nfiles":3,"changed_during_backup":0,"read_errors":0,"borg_version":"1.2.6","borg_server_version":"1.2.6","reconciled":false,"files_added":1,"files_modified":0,"files_removed":0,"pruned":false}]})}
    };
    const capRows=k=>JSON.parse(CAP[k].stdout).rows;
    // Plage réelle de la page (_commonTimeRange des mêmes réponses, comme loadCharts) ; source absente = réponse vide explicite.
    const rg=(r,a)=>real.range(r||ok([]),a||ok([]));
    const extraR=(id,a)=>real.extra(id,a,rg(null,a)), repoR=r=>real.repo(r,rg(r));
    const gSa=rg(CAP['sa/repohistory'],CAP['sa/archivehistory']);
    const eR=[tryR(()=>real.repo(CAP['sa/repohistory'],gSa)),tryR(()=>real.arch(CAP['sa/archivehistory'],gSa)),
              ...charts.extra.map(id=>tryR(()=>real.extra(id,CAP['sa/archivehistory'],gSa)))];
    const rc=real.get('chartRepoSize'), ac=real.get('chartArchiveSize'), du=real.get('chartDuration');
    const rT=capRows('sa/repohistory').map(r=>globalThis.Date.parse(r.updated_at.replace(' ','T')+'Z'));
    const aT=capRows('sa/archivehistory').map(r=>new globalThis.Date(r.archive_date).getTime());
    eq('vraie Chart.js, réponses capturées (sa) : cinq graphiques sans exception, intervalles inégaux -> espacement proportionnel au temps',
       [eR,proportional(px(rc),rT),proportional(px(ac),aT),proportional(px(du),aT),
        (px(rc)[1]-px(rc)[0])<(px(rc)[2]-px(rc)[1])/3],[[null,null,null,null],true,true,true,true]);
    // Concordance des deux familles : un même Bkp a la même heure locale dans l'infobulle (updated_at 13:50 UTC = archive 15:50)
    eq('vraie Chart.js : heures des deux familles concordantes (Bkp n -> même minute locale), graduations ISO',
       [[0,1,2].map(i=>titleOf(rc,i)),[0,1,2].map(i=>titleOf(ac,i).replace(' (supprimée)','')),
        ticks(rc).every(l=>/^\d{4}-\d{2}-\d{2} \d{2}:\d{2}(:\d{2})?$/.test(l)),ticks(rc).length>1],
       [['2026-10-09 15:50','2026-10-09 15:50','2026-10-09 15:50'],['2026-10-09 15:50','2026-10-09 15:50','2026-10-09 15:50'],true,true]);
    const g=real.get('chartPruneGain'), rowsSa=capRows('sa/repohistory');
    eq('vraie Chart.js : gain Prune à la date du Prune (unique_csize précédent - celui du Prune)',
       [g.data.datasets[0].data.map(p=>p.y),titleOf(g,0)],[[rowsSa[2].unique_csize-rowsSa[3].unique_csize],'2026-10-09 15:51']);
    // sb : premier Prune de la fenêtre, gain tiré de baseline (réponse réelle)
    const sb=JSON.parse(CAP['sb/repohistory'].stdout);
    const eS=tryR(()=>repoR(CAP['sb/repohistory'])); const gs=real.get('chartPruneGain'), rs=real.get('chartRepoSize');
    eq('vraie Chart.js, réponse capturée (sb) : premier Prune chiffré par baseline, baseline jamais dessinée, une graduation lisible',
       [eS,gs.data.datasets.map(d=>d.data.map(p=>p.y)),rs.data.datasets[0].data.map(p=>p.y),ticks(rs),
        px(rs)[0]>rs.chartArea.left && px(rs)[0]<rs.chartArea.right,rdom.byId('chartPruneGainNote').hidden],
       [null,[[sb.baseline.unique_csize-sb.rows[0].unique_csize]],[sb.rows[0].unique_csize],['2026-10-09 15:51'],true,true]);
    // Matrice : J, J+1, J+10 (barres) ; même minute ; une ligne ; graduations par unité (heures, mois)
    const arch=dates=>({exitcode:0,httpStatus:200,stderr:'',stdout:JSON.stringify({rows:dates.map((d,i)=>({archive_date:d,duration:10+i,original_size:1,compressed_size:1,deduplicated_size:1,
      files_added:1,files_modified:2,files_removed:1}))})});
    tryR(()=>extraR('chartDuration',arch(['2026-09-01T10:00:00','2026-09-02T10:00:00','2026-09-11T10:00:00'])));
    const dj=real.get('chartDuration'), J=new globalThis.Date(2026,8,1,10).getTime(), D=864e5;
    eq('matrice : barres à J, J+1, J+10 -> espacement proportionnel, graduations « AAAA-MM-JJ »',
       [proportional(px(dj),[J,J+D,J+10*D]),ticks(dj).every(l=>/^\d{4}-\d{2}-\d{2}$/.test(l))],[true,true]);
    const same={exitcode:0,httpStatus:200,stderr:'',stdout:JSON.stringify({rows:[{op:'bkp',unique_csize:5,updated_at:'2026-10-04 08:46:17'},
      {op:'index',unique_csize:7,updated_at:'2026-10-04 08:46:17'}],baseline:null})};
    const eSame=tryR(()=>repoR(same)); const sm=real.get('chartRepoSize');
    eq('matrice : même minute -> deux points distincts (même x, deux valeurs), aucun perdu ; graduation « 2026-10-04 10:46 »',
       [eSame,px(sm).length,px(sm)[0]===px(sm)[1],sm.getDatasetMeta(0).data.map(e=>Math.round(e.y)).filter((y,i,a)=>a.indexOf(y)===i).length,ticks(sm)],
       [null,2,true,2,['2026-10-04 10:46']]);
    tryR(()=>extraR('chartDuration',arch(['2026-10-04T10:00:00','2026-10-04T15:00:00','2026-10-04T19:00:00'])));
    const hh=ticks(real.get('chartDuration'));
    tryR(()=>extraR('chartDuration',arch(['2026-01-15T10:00:00','2026-04-15T10:00:00','2026-09-15T10:00:00'])));
    const mm=ticks(real.get('chartDuration'));
    eq('graduations selon l\'unité : heures « AAAA-MM-JJ HH:00 », mois « AAAA-MM »',
       [hh.length>1&&hh.every(l=>/^\d{4}-\d{2}-\d{2} \d{2}:00$/.test(l)),mm.length>1&&mm.every(l=>/^\d{4}-\d{2}$/.test(l))],[true,true]);
    // Barres à largeur fixe (barThickness 8) : J, J+5 s, J+30 j (plus petit écart 5 s sur un axe d'un mois : 0 px sans elle),
    // et une seule barre (toute la largeur sans elle) — Durée, Fichiers modifiés (3 séries empilées), Gain Prune.
    const widths=()=>{ const w=[];
      for(const id of ['chartDuration','chartFileChanges']){ const c=real.get(id);
        (id==='chartDuration'?[0]:[0,1,2]).forEach(ds=>c.getDatasetMeta(ds).data.forEach(e=>w.push(Math.round(e.width*100)/100))); }
      real.get('chartPruneGain').getDatasetMeta(0).data.forEach(e=>w.push(Math.round(e.width*100)/100)); return w; };
    const pr=dates=>({exitcode:0,httpStatus:200,stderr:'',stdout:JSON.stringify({rows:[{op:'bkp',unique_csize:100,updated_at:'2026-08-01 00:00:00'}]
      .concat(dates.map((d,i)=>({op:'prune',unique_csize:90-i,updated_at:d}))),baseline:null})});
    const wErr=[];
    const spread=['2026-09-01T10:00:00','2026-09-01T10:00:05','2026-10-01T10:00:00'];
    wErr.push(...['chartDuration','chartFileChanges'].map(id=>tryR(()=>extraR(id,arch(spread)))),tryR(()=>repoR(pr(['2026-09-01 08:00:00','2026-09-01 08:00:05','2026-10-01 08:00:00']))));
    const w3=widths();
    wErr.push(...['chartDuration','chartFileChanges'].map(id=>tryR(()=>extraR(id,arch(['2026-09-01T10:00:00'])))),tryR(()=>repoR(pr(['2026-09-01 08:00:00']))));
    const w1=widths();
    eq('barres de largeur fixe 8 px : J, J+5 s, J+30 j et barre seule (Durée, Fichiers modifiés empilés, Gain Prune)',
       [wErr.every(e=>e===null),w3,w1],[true,Array(15).fill(8),Array(5).fill(8)]);
    // ── Story 132 : même échelle temporelle, vraie Chart.js, cinq graphiques, canvas de même largeur (800 px) ──
    {
      const dd=(y,m,d,h)=>new globalThis.Date(y,m,d,h||0).getTime();
      const repoJ={exitcode:0,httpStatus:200,stderr:'',stdout:JSON.stringify({rows:[
        {op:'bkp',unique_csize:100,total_size:300,total_csize:200,updated_at:'2026-01-05 08:00:00'},
        {op:'prune',unique_csize:60,total_size:250,total_csize:150,updated_at:'2026-02-10 08:00:00'},
        {op:'bkp',unique_csize:90,total_size:350,total_csize:250,updated_at:'2026-04-20 08:00:00'}],baseline:null})};
      const archJ={exitcode:0,httpStatus:200,stderr:'',stdout:JSON.stringify({rows:[
        {archive_date:'2026-03-01T10:00:00.000000',original_size:1e12,compressed_size:6e11,deduplicated_size:5e10,files_added:12000,files_modified:2,files_removed:1,
         changed_during_backup:0,read_errors:0,duration:3700,pruned:false},
        {archive_date:'2026-05-02T10:00:00.000000',original_size:1.1e12,compressed_size:6.5e11,deduplicated_size:4e10,files_added:0,files_modified:3,files_removed:1,
         changed_during_backup:0,read_errors:0,duration:15,pruned:false}]})};
      const draw=(rR,aR)=>{ const g=real.range(rR,aR); return [tryR(()=>real.repo(rR,g)),tryR(()=>real.arch(aR,g)),
        ...charts.extra.map(id=>tryR(()=>real.extra(id,aR,g)))]; };
      const errs=draw(repoJ,archJ);
      const five=chartIds.map(id=>real.get(id));
      const lo=globalThis.Date.UTC(2026,0,5,8), hi=dd(2026,4,2,10);
      eq('vraie Chart.js, plage commune : cinq graphiques dessinés, scales.x.min/max identiques, début = date la plus ancienne de la page',
         [errs,five.every(c=>!!c),new Set(five.map(c=>sxv(c,'min'))).size,new Set(five.map(c=>sxv(c,'max'))).size,
          sxv(five[0],'min')<lo,sxv(five[0],'min')>lo-0.05*(hi-lo),sxv(five[0],'max')>hi,sxv(five[0],'max')<hi+0.05*(hi-lo)],
         [[null,null,null,null],true,1,1,true,true,true,true]);
      // Alignement visuel (Q132-1) : une même date tombe au même endroit, largeur d'axe Y et zone de tracé communes.
      const probe=[lo,dd(2026,2,1,10),hi,dd(2026,3,1)];
      const maxGap=Math.max(...probe.map(t=>spreadOf(five.map(c=>pxv(c,t)))));
      eq('vraie Chart.js, alignement : getPixelForValue à ≤ 1 px d\'un graphique à l\'autre, même largeur d\'axe Y, même zone de tracé',
         [maxGap<=1,new Set(five.map(c=>opt(c,'scales','y','width'))).size,new Set(five.map(c=>Math.round(opt(c,'chartArea','left')))).size,
          new Set(five.map(c=>Math.round(opt(c,'chartArea','right')))).size,opt(five[0],'scales','y','width')],[true,1,1,1,88]);
      // Marqueurs des extrémités (points, croix « gain inconnu », barres de 8 px) : visibles dans le canvas ET dans la zone de tracé
      // élargie du débord autorisé (clip 10 px), à 800 et à 360 px de large ; Prune sans baseline à la date la plus ancienne de la page.
      const half=e=>(e.options&&e.options.radius!==undefined)?e.options.radius+(e.options.borderWidth||0)/2:(e.width||0)/2;
      const edgeRepo={exitcode:0,httpStatus:200,stderr:'',stdout:JSON.stringify({rows:[
        {op:'prune',unique_csize:60,total_size:250,total_csize:150,updated_at:'2026-01-05 08:00:00'},
        {op:'bkp',unique_csize:90,total_size:350,total_csize:250,updated_at:'2026-04-20 08:00:00'}],baseline:null})};
      const edgeAt=async w=>{ chartIds.forEach(id=>{ rdom.byId(id).width=w; });
        const errsW=draw(edgeRepo,archJ), cs=chartIds.map(id=>real.get(id)); let n=0, worst=Infinity, marks=0;
        cs.filter(c=>!!c&&!!c.chartArea).forEach(c=>(c.data.datasets||[]).forEach((d,i)=>c.getDatasetMeta(i).data.forEach(e=>{ if(!isFinite(e.x)) return; n++;
          if(e.options&&e.options.radius!==undefined&&half(e)>=9) marks++;
          const cl=d.clip||{left:0,right:0};   // débord réellement configuré du dataset
          worst=Math.min(worst,e.x-half(e)-Math.max(c.chartArea.left-cl.left,0),Math.min(c.chartArea.right+cl.right,w)-(e.x+half(e))); })));
        return [errsW,cs.every(c=>!!c&&!!c.chartArea),n>0,marks>0,worst>=-1e-6,new Set(cs.map(c=>Math.round(opt(c,'chartArea','right')))).size]; };
      eq('vraie Chart.js, extrémités à 800 px et à 360 px (croix « gain inconnu » r8 à la date la plus ancienne comprise) : marqueurs et barres visibles, zone de tracé commune',
         [await edgeAt(800),await edgeAt(360)],
         [[[null,null,null,null],true,true,true,true,1],[[null,null,null,null],true,true,true,true,1]]);
      chartIds.forEach(id=>{ rdom.byId(id).width=800; });
      draw(repoJ,archJ);
      // Série masquée par la légende : Y recadré, X inchangé
      const rcc=real.get('chartRepoSize'), acc=real.get('chartArchiveSize');
      const ends=c=>[sxv(c,'min'),sxv(c,'max'),opt(c,'scales','y','max')];
      const before=[rcc,acc].map(ends);
      const hide=(c,...is)=>tryR(()=>{ is.forEach(i=>c.setDatasetVisibility(i,false)); c.update(); });
      const eHide=[hide(acc,0,1),hide(rcc,1)];
      const after=[rcc,acc].map(ends);
      eq('vraie Chart.js, série masquée (légende) : axe Y recadré, axe X identique sur les cinq',
         [after.map((a,i)=>a[0]===before[i][0]&&a[1]===before[i][1]),after.map((a,i)=>a[2]<before[i][2]),
          new Set(five.map(c=>sxv(c,'min'))).size,new Set(five.map(c=>sxv(c,'max'))).size,eHide],[[true,true],[true,true],1,1,[null,null]]);
      // Graphique vide (aucune durée) : les quatre autres gardent la plage, alignés
      const archNoDur={...archJ,stdout:JSON.stringify({rows:JSON.parse(archJ.stdout).rows.map(r=>({...r,duration:null}))})};
      draw(repoJ,archNoDur);
      const four=['chartRepoSize','chartPruneGain','chartArchiveSize','chartFileChanges'].map(id=>real.get(id));
      eq('vraie Chart.js, graphique vide : message « Aucune durée… », les quatre autres sur la plage de la page, alignés',
         [rdom.byId('chartDurationMsg').textContent.startsWith('Aucune durée'),new Set(four.map(c=>sxv(c,'min'))).size,new Set(four.map(c=>sxv(c,'max'))).size,
          sxv(four[0],'min')<lo,spreadOf(four.map(c=>pxv(c,hi)))<=1],
         [true,1,1,true,true]);
      // Une seule date sur la page : fenêtre d'un jour centrée sur les cinq, alignés
      const t1=globalThis.Date.UTC(2026,5,10,8,0,0), lstr=dt=>{ const p=n=>String(n).padStart(2,'0'), d=new globalThis.Date(dt);
        return d.getFullYear()+'-'+p(d.getMonth()+1)+'-'+p(d.getDate())+'T'+p(d.getHours())+':'+p(d.getMinutes())+':'+p(d.getSeconds())+'.000000'; };
      const r1={exitcode:0,httpStatus:200,stderr:'',stdout:JSON.stringify({rows:[{op:'prune',unique_csize:60,total_size:1,total_csize:1,updated_at:'2026-06-10 08:00:00'}],baseline:{unique_csize:90,op:'bkp'}})};
      const a1={exitcode:0,httpStatus:200,stderr:'',stdout:JSON.stringify({rows:[{archive_date:lstr(t1),original_size:5,compressed_size:4,deduplicated_size:3,files_added:1,files_modified:1,files_removed:1,changed_during_backup:0,read_errors:0,duration:9}]})};
      const e1=draw(r1,a1); const one=chartIds.map(id=>real.get(id));
      eq('vraie Chart.js, une seule date sur la page : fenêtre d\'un jour centrée sur les cinq, une date au même pixel (±1 px)',
         [e1,one.every(c=>!!c),one.map(c=>[sxv(c,'min')-t1,sxv(c,'max')-t1]),
          spreadOf(one.map(c=>pxv(c,t1)))<=1],
         [[null,null,null,null],true,one.map(()=>[-432e5,432e5]),true]);
    }
    const eBadR=[tryR(()=>real.repo(ok(badRepo),rg(ok(badRepo),ok(badArch)))),tryR(()=>real.extra('chartFileChanges',ok(badArch),rg(ok(badRepo),ok(badArch))))];
    eq('vraie Chart.js : dates illisibles ignorées, sans exception',[eBadR,real.get('chartRepoSize').getDatasetMeta(0).data.length],[[null,null],3]);
  } finally { if(tzPrev===undefined) delete process.env.TZ; else process.env.TZ=tzPrev; }

  // UI 1.23.0 (A87) : explorateur (/treehist, /treefind) — code 1 avec JSON lu (erreur du nick), code 1 sans sortie ou >= 2 : stderr
  {
    const rj=new Function(grab('_readerJson')+'\nreturn _readerJson;')();
    eq('explorateur : réponse lue en JSON en code 0 et en code 1 avec sortie seulement',
       [rj({exitcode:0,stdout:''}),rj({exitcode:1,stdout:'{"n":{"error":"SQLite error"}}'}),rj({exitcode:1,stdout:''}),rj({exitcode:2,stdout:'{}'}),rj({httpStatus:403})],
       [true,true,false,false,false]);
    eq('explorateur : les deux appels passent par _readerJson',(src.match(/if\(!_readerJson\(r\)\)/g)||[]).length,2);
  }
  // UI 1.24.1 (story 70, D154) : message d'erreur commun (respError : stderr, sinon detail du serveur, sinon « HTTP <code> ») ;
  // explorateur et recherche : tableau / résultats et entrées vidés sur toute erreur, jamais « undefined » ni spinner.
  {
    // DETAIL403 : réponse réelle capturée (voir sa définition, avant les graphiques).
    const ah={};
    const api=new Function('hooks',`
      const API_PREFIX='/api'; const location={origin:'http://x'};
      const getApiKey=()=>'k', getPassphrase=()=>null, logout=()=>{ hooks.loggedOut=true; };
      const document={getElementById:()=>({textContent:''})};
      const fetch=async()=>({status:hooks.status,json:async()=>hooks.body});
async ${grab('apiCall')}
      return apiCall;`)(ah);
    // Passée par le vrai apiCall (forme {httpStatus, ...corps}) avant d'être rendue.
    const capture=async(path,status,body)=>{ ah.status=status; ah.body=body; return api('GET',path,{nick:'n'},false); };
    const r403=await capture('/treehist',403,{detail:DETAIL403}), f403=await capture('/treefind',403,{detail:DETAIL403});
    const r403e=await capture('/treehist',403,{});
    eq('403 capturé : apiCall rend {httpStatus:403, detail} sans exitcode ni stderr, pas de déconnexion',
       [r403,ah.loggedOut===true],[{httpStatus:403,detail:DETAIL403},false]);
    const re=new Function(grab('respError')+'\nreturn respError;')();
    eq('respError : stderr, sinon detail, sinon repli, sinon « HTTP <code> » ; detail non textuel sérialisé',
       [re({httpStatus:400,exitcode:1,stderr:'e',detail:'d'}),re(r403),re(r403e),re({httpStatus:403},'exitcode 2'),
        re({httpStatus:422,detail:[{msg:'x'}]}),re({httpStatus:200,exitcode:2,stdout:'',stderr:''},'exitcode 2'),
        re({httpStatus:403,detail:''}),re({httpStatus:403,detail:''},'exitcode 3')],
       ['e',DETAIL403,'HTTP 403','exitcode 2','HTTP 422 — [{"msg":"x"}]','exitcode 2','HTTP 403','exitcode 3']);
    const usersOf=['loadMyAccess','loadMachines','loadHistoryFull','_parseHistoryResponse','loadBrowse','runBrowseSearch'];
    eq('respError appelée par les six affichages (droits/périmètre, machines, historique, graphiques, explorateur, recherche)',
       usersOf.filter(f=>!grab(f).includes('respError(')),[]);
    // DETAIL403 = texte du middleware require_user de borgHelperWWW, en-tête X-User (celui de la mesure).
    const wwwSrc=fs.readFileSync(path.join(__dirname,'borgHelperWWW'),'utf8');
    const TPL403='Identité utilisateur absente (header {USER_HEADER}) — accès refusé (require_user)';
    eq('403 capturé : texte du middleware require_user de borgHelperWWW (en-tête X-User)',
       [wwwSrc.includes('f"'+TPL403+'"'),TPL403.replace('{USER_HEADER}','X-User')],[true,DETAIL403]);

    // Explorateur et recherche : vraies fonctions de la page, DOM simulé.
    const bdom={els:{},byId(id){ return this.els[id]||(this.els[id]={id,hidden:false,value:'',textContent:'',innerHTML:''}); }};
    const bh={resp:null,calls:[]};
    const br=new Function('bdom','hooks',`
      const document={getElementById:id=>bdom.byId(id)};
      ${grabLine('SPINNER')}
      const syncUrl=()=>{}, syncBrowseModeControls=()=>{}, renderBreadcrumb=()=>{};
      const opAllowed=()=>true, downloadInScope=()=>true; let allowDownloads=true;
      let browseNick='n', browsePath='', browseArchive=null, browseChanges=null, browseEntriesByPath={}, browseLoadSeq=0;
      const apiCall=async(m,p,q)=>{ hooks.calls.push([p,q.prefix]); const d=hooks.defer; return d?await d:hooks.resp; };
${grab('escapeHtml')}
${grab('escapeAttr')}
${grab('respError')}
${grab('_readerJson')}
${grab('clearBrowseSearch')}
async ${grab('loadBrowse')}
async ${grab('runBrowseSearch')}
      return {loadBrowse,runBrowseSearch,entries:()=>Object.keys(browseEntriesByPath).sort(),entry:p=>browseEntriesByPath[p],go:p=>{ browsePath=p; },
              view:(a,c)=>{ browseArchive=a; browseChanges=c; }};`)(bdom,bh);
    const ent=(p,x)=>Object.assign({name:p.split('/').pop(),full_path:p,parent:p.split('/').slice(0,-1).join('/'),is_dir:false,
      genre:'f',mode:'-rw-r--r--',owner:'u',events:[{type:'added',archive:'a1'}]},x||{});
    const okTree=(...ps)=>({httpStatus:200,exitcode:0,stderr:'',stdout:JSON.stringify({n:{entries:ps.map(p=>ent(p))}})});
    const errEl=bdom.byId('browseError'), body=bdom.byId('browseBody'), res=bdom.byId('browseSearchResults');
    const view=()=>({err:errEl.textContent,body:body.innerHTML,entries:br.entries()});
    const SP='<span class="spinner">';
    // Chaque erreur suit un affichage réussi du répertoire « a » (entrées présentes) : leur effacement est donc mesuré.
    const afterA=async(resp,path)=>{
      br.go('a'); bh.resp=okTree('a/f','a/g'); await br.loadBrowse();
      const before=br.entries();
      br.go(path||'b'); bh.resp=resp;
      try{ await br.loadBrowse(); }catch(e){ return {before,...view(),err:'EXCEPTION '+e}; }
      return {before,...view()};
    };
    const vA={before:['a/f','a/g'],body:''};
    const v1=await afterA(r403);
    eq('explorateur, 403 capturé : le detail du serveur, tableau vide, entrées vidées, jamais « undefined »',
       [v1.before,v1.err,v1.body,v1.entries,/undefined/.test(v1.err)],[vA.before,DETAIL403,'',[],false]);
    const v2=await afterA(r403e);
    eq('explorateur, 403 sans detail : « HTTP 403 », tableau vide, entrées vidées',[v2.err,v2.body,v2.entries],['HTTP 403','',[]]);
    const v3=await afterA({httpStatus:200,exitcode:0,stdout:'<html>pas du json',stderr:''});
    eq('explorateur, JSON illisible : « Réponse illisible : … », tableau vide (plus de spinner), entrées vidées',
       [v3.err,v3.body,v3.body.includes(SP),v3.entries],['Réponse illisible : <html>pas du json','',false,[]]);
    const v4=await afterA({httpStatus:400,exitcode:1,stdout:'',stderr:'[ERREUR] base illisible'});
    eq('explorateur, erreur borgHelper (code 1, stderr) : stderr inchangé, tableau vide, entrées vidées',
       [v4.err,v4.body,v4.entries],['[ERREUR] base illisible','',[]]);
    const v5=await afterA({httpStatus:400,exitcode:2,stdout:'',stderr:''});
    eq('explorateur, code 2 sans stderr : « exitcode 2 » inchangé, entrées vidées',[v5.err,v5.entries],['exitcode 2',[]]);
    const v6=await afterA({httpStatus:200,exitcode:1,stdout:'{"n":{"error":"SQLite error"}}',stderr:'x'});
    const v7=await afterA({httpStatus:200,exitcode:0,stdout:'{}',stderr:''});
    const v7b=await afterA({httpStatus:200,exitcode:0,stdout:'null',stderr:''});
    eq('explorateur, erreur du nick / « Aucune donnée » (messages inchangés) / JSON null : tableau et entrées vidés',
       [[v6.err,v6.body,v6.entries],[v7.err,v7.body,v7.entries],[v7b.err,v7b.body,v7b.entries]],
       [['SQLite error','',[]],['Aucune donnée','',[]],['Aucune donnée','',[]]]);
    // Réussite après erreur : entrées et tableau du nouveau répertoire, message vidé.
    br.go('b'); bh.resp=r403; await br.loadBrowse();
    br.go('c'); bh.resp=okTree('c/x','c/y','c/z'); await br.loadBrowse();
    eq('explorateur, réussite après erreur : tableau et entrées du nouveau répertoire, message vidé',
       [errEl.textContent,br.entries(),(body.innerHTML.match(/class="browse-row"/g)||[]).length],['',['c/x','c/y','c/z'],3]);
    // Réponse en erreur arrivée après une navigation plus récente réussie : ignorée (tableau, entrées, message intacts).
    for(const late of [r403,{httpStatus:200,exitcode:0,stdout:'pas du json',stderr:''}]){
      let release; bh.defer=new Promise(ok=>{ release=ok; });
      br.go('old'); const pOld=br.loadBrowse(); bh.defer=null;
      br.go('c'); bh.resp=okTree('c/x','c/y','c/z'); await br.loadBrowse();
      const bodyBefore=body.innerHTML;
      release(late); await pOld;
      eq('explorateur, erreur ('+(late.detail?'403':'JSON illisible')+') arrivée après une navigation plus récente : ignorée',
         [errEl.textContent,br.entries(),body.innerHTML===bodyBefore],['',['c/x','c/y','c/z'],true]);
    }
    br.go('d'); bh.resp={httpStatus:200,exitcode:0,stderr:'',stdout:JSON.stringify({n:{entries:[]}})}; await br.loadBrowse();
    eq('explorateur, répertoire vide : « Répertoire vide » inchangé, aucune entrée',[errEl.textContent,body.innerHTML.includes('Répertoire vide'),br.entries()],
       ['',true,[]]);
    // UI 1.28.1 (story 121, décision de l'utilisateur) : notice des droits — vue épinglée = ceux de l'archive affichée ; autres vues : dernier état connu
    const noticeOf=async(a,c)=>{ br.view(a,c); br.go('a'); bh.resp=okTree('a/f'); await br.loadBrowse(); return bdom.byId('browseRightsNotice').innerHTML; };
    const nPin=await noticeOf('a1',null), nAll=await noticeOf(null,null), nChg=await noticeOf(null,{from:'a1',to:'a2'});
    br.view(null,null);
    eq('notice des droits : épinglée = « ceux de l\'archive affichée » (la définition « plus récente sauvegarde » n y est pas ; les résultats de recherche y sont dits dernier état connu) ; sans archive : dernier état connu ; changements : aussi « pas forcément celui des sauvegardes comparées »',
       [nPin.includes("ceux de l'archive affichée"),nPin.includes('plus récente sauvegarde'),nAll.includes('dernier état connu'),nAll.includes('comparées'),
        nAll.includes('épinglée'),nChg.includes('dernier état connu'),nChg.includes('sauvegardes comparées')],[true,false,true,false,false,true,true]);
    // Boîte de téléchargement en vue épinglée : l'archive affichée est présélectionnée (fichier et dossier)
    const dd={els:{},byId(id){ return this.els[id]||(this.els[id]={id,hidden:false,value:'',textContent:'',innerHTML:'',checked:false}); }};
    const mkSel=()=>({options:[],value:'',set innerHTML(h){ this.options=h.includes('dernière archive')?[{value:'',textContent:'dernière archive'}]:[]; this.value=''; },appendChild(o){ this.options.push(o); }});
    dd.els.dlArchiveSelect=mkSel();
    const dlh={lst:null};
    const dl=new Function('dd','hooks',`
      const document={getElementById:id=>dd.byId(id),createElement:()=>({})};
      const downloadInScope=()=>true, opAllowed=()=>true; let allowDownloads=true, dlPending=null;
      let browseNick='n', browseArchive=null, browseChanges=null, browseEntriesByPath={};
      const apiCall=async()=>hooks.lst;
${grab('updateEquivCmd')}
${grab('shQuote')}
async ${grab('openDownloadDialog')}
      return {open:openDownloadDialog,set:(a,c,e)=>{ browseArchive=a; browseChanges=c; browseEntriesByPath=e||{}; }};`)(dd,dlh);
    const selv=()=>dd.els.dlArchiveSelect;
    dlh.lst={exitcode:0,stdout:'a1 2026-01-01\na2 2026-01-02\na3 2026-01-03\n'};
    const E=(p,ev,x)=>Object.assign({full_path:p,events:ev},x||{});
    const P2={listedAt:'a2'};   // marqueur posé par loadBrowse pour les entrées du listage épinglé
    dl.set('a2',null,{'d/f':E('d/f',[{type:'modified',archive:'a3',date:'2026-01-03'}],P2),'d/g':E('d/g',[],P2),'d/gone':E('d/gone',[],{deleted:true,last_seen_archive:'a1',listedAt:'a2'}),
                      'd':E('d',[],P2),'s/rech':E('s/rech',[])});   // s/rech : résultat de recherche (dernier snapshot), sans marqueur
    await dl.open('d/f',false); const f1=selv().value;
    await dl.open('d/g',false); const f2=selv().value;
    await dl.open('d/gone',false); const f3=selv().value;
    await dl.open('d',true); const f4=selv().value;
    await dl.open('s/rech',false); const fR=selv().value; await dl.open('s/rech',true); const fRd=selv().value;
    dl.set(null,null,{'d/f':E('d/f',[{type:'modified',archive:'a3',date:'2026-01-03'}])});
    await dl.open('d/f',false); const f5=selv().value;
    await dl.open('d',true); const f6=selv().value;
    dl.set(null,{from:'a1',to:'a2'},{'d/f':E('d/f',[{type:'modified',archive:'a3',date:'2026-01-03'}])});
    await dl.open('d/f',false); const f7=selv().value;
    eq('téléchargement en vue épinglée : archive affichée présélectionnée pour une entrée du listage épinglé (fichier avec/sans mouvement, dossier) ; entrée supprimée : sa dernière présence ; résultat de recherche (sans marqueur) et autres vues : inchangé',
       [f1,f2,f3,f4,f5,f6,f7,fR,fRd],['a2','a2','a1','a2','','','','','']);
    // Recherche (/treefind) : depuis un répertoire affiché.
    const search=async resp=>{
      br.go('a'); bh.resp=okTree('a/f','a/g'); await br.loadBrowse();
      bdom.byId('browseSearchInput').value='f'; bh.resp=resp;
      try{ await br.runBrowseSearch(); }catch(e){ return {err:'EXCEPTION '+e,res:res.innerHTML}; }   // exception = FAIL, jamais un plantage du test
      return {err:errEl.textContent,res:res.innerHTML,hidden:res.hidden};
    };
    const s1=await search(f403);
    eq('recherche, 403 capturé : le detail du serveur, résultats vides, jamais « undefined »',[s1.err,s1.res,/undefined/.test(s1.err)],[DETAIL403,'',false]);
    const s2=await search(r403e);
    eq('recherche, 403 sans detail : « HTTP 403 », résultats vides',[s2.err,s2.res],['HTTP 403','']);
    const s3=await search({httpStatus:200,exitcode:0,stdout:'pas du json',stderr:''});
    eq('recherche, JSON illisible : « Réponse illisible : … », résultats vides',[s3.err,s3.res],['Réponse illisible : pas du json','']);
    const s5=await search({httpStatus:200,exitcode:0,stdout:'null',stderr:''});
    eq('recherche, JSON null : « Aucune donnée », résultats vides',[s5.err,s5.res],['Aucune donnée','']);
    const s6=await search({httpStatus:400,exitcode:2,stdout:'',stderr:''});
    eq('recherche, code 2 sans stderr : « exitcode 2 », résultats vides',[s6.err,s6.res],['exitcode 2','']);
    const s4=await search({httpStatus:200,exitcode:0,stderr:'',stdout:JSON.stringify({n:{matches:[ent('a/f')]}})});
    eq('recherche réussie : message vidé, un résultat',[s4.err,(s4.res.match(/sr-goto-btn/g)||[]).length],['',1]);

    // revue 3 (ligne 44) : une recherche ne remplace pas une entrée du listage épinglé (marqueur listedAt) — « supprimée à la date de X » reste, même si le résultat
    // de recherche (dernier snapshot) la montre présente ; une entrée absente du listage est publiée normalement (sans marqueur)
    br.view('a2',null); br.go('a'); bh.resp={httpStatus:200,exitcode:0,stderr:'',stdout:JSON.stringify({n:{entries:[ent('a/gone',{deleted:true,last_seen_archive:'a1'}),ent('a/f')]}})};
    await br.loadBrowse();
    bdom.byId('browseSearchInput').value='g'; bh.resp={httpStatus:200,exitcode:0,stderr:'',stdout:JSON.stringify({n:{matches:[ent('a/gone'),ent('a/f'),ent('a/neuf')]}})};
    await br.runBrowseSearch();
    const og=br.entry('a/gone'), of=br.entry('a/f'), on=br.entry('a/neuf');
    br.view(null,null);
    eq('recherche en vue épinglée : l\'entrée du listage (supprimée à la date de X, marqueur listedAt) n\'est pas écrasée par le résultat ; un résultat hors listage est publié sans marqueur',
       [og.deleted,og.last_seen_archive,og.listedAt,of.listedAt,on.listedAt],[true,'a1','a2','a2',undefined]);
    // Cinq autres affichages, 403 capturé : le detail (préfixes « Erreur : » gardés).
    const odom={els:{},byId(id){ return this.els[id]||(this.els[id]={id,hidden:false,textContent:'',innerHTML:'',setAttribute(){},removeAttribute(){}}); }};
    const oh={resp:null};
    const other=new Function('odom','hooks',`
      const document={getElementById:id=>odom.byId(id)};
      ${grabLine('SPINNER')}
      let myAccess=null, http10=false, machinesLoadSeq=0, historyLoadSeq=0, machineCardLabels={}, machineCardsByNick={}, accessError='', machinesLoading=false;
      const machinesReloadAfter=new Set(), reloadMachineCard=()=>{};
      const applyBadges=()=>{}, renderCleanupNotice=()=>{}, loadStorage=()=>{}, probePullNicks=()=>{}, drawMachineList=()=>{};   // UI 1.26.0 : bloc Stockages, testé à part
      const stopFrontPoll=()=>{}, startFrontPoll=()=>{}, fillMachineCard=()=>{}, redrawMachineList=()=>{};   // UI 1.30.0 (story 104d) : relecture des cartes, testée à part
      const apiCall=async()=>hooks.resp;
${grab('escapeHtml')}
${grab('respError')}
async ${grab('loadMyAccess')}
${grab('rcOrder')}
${grab('nickGroups')}
${grab('endMachinesLoad')}
${grab('addMachinesError')}
${grab('partialReportLines')}
async ${grab('loadMachines')}
async ${grab('loadHistoryFull')}
      return {loadMyAccess,loadMachines,loadHistoryFull};`)(odom,oh);
    oh.resp=r403; await other.loadMachines();
    const mach=[odom.byId('machinesError').textContent,odom.byId('machinesList').textContent];
    await other.loadHistoryFull('n');
    const hist=[odom.byId('historyError').textContent,odom.byId('historyBody').innerHTML];
    odom.byId('machinesError').textContent='';
    oh.resp={httpStatus:500,detail:'GROUPS_PATHS ambigu'}; const acc500=await other.loadMyAccess();
    const acc=odom.byId('machinesError').textContent;
    oh.resp={httpStatus:500,stdout:'',stderr:''}; await other.loadMyAccess();
    const acc500e=odom.byId('machinesError').textContent;
    eq('autres affichages, 403 capturé : machines, historique -> « Erreur : <detail> » ; droits/périmètre (500) : detail',
       [mach,hist,[acc500,acc],acc500e],
       [['Erreur : '+DETAIL403,''],['Erreur : '+DETAIL403,''],
        [null,'Erreur : GROUPS_PATHS ambigu — droits/périmètre indisponibles (configuration serveur invalide ?).'],
        'Erreur : HTTP 500 — droits/périmètre indisponibles (configuration serveur invalide ?).']);
    oh.resp={httpStatus:403}; await other.loadHistoryFull('n');
    eq('autres affichages, 403 sans detail : « Erreur : HTTP 403 » (inchangé)',odom.byId('historyError').textContent,'Erreur : HTTP 403');
    // Graphiques (_parseHistoryResponse) : couverts par la boucle « graphiques, réponse en erreur » (403 capturé ajouté).
  }
  // UI 1.23.0 (A85) : /version http_version « 1.0 » (proxy en HTTP/1.0) -> badge, seulement si les téléchargements sont permis.
  {
    const bd={els:{},byId(id){ return this.els[id]||(this.els[id]={hidden:false,textContent:''}); }};
    const b=new Function('bd','hooks',`
      const document={getElementById:id=>bd.byId(id)};
      let myAccess=null, currentViewId='', currentNick=null, allowDestructive=false, allowDownloads=true, restoreEnabled=true, API_PREFIX='/api', pushInfo=null;
      let http10=false, depotAvail=true; const versionAtLeast=()=>true;   // UI 1.35.0 (story 123b) : testés à part
      const fetch=async()=>({ok:true,json:async()=>hooks.v}), updateNotifBtn=()=>{}, opAllowed=()=>true;
      ${grabLine('LEVEL_RANK')}
${grab('applyBadges')}
async ${grab('loadFooterVersions')}
      return {loadFooterVersions,setAccess:a=>{ myAccess=a; }};`);
    const hooks={v:null}; const pg=b(bd,hooks); const seen=[];
    for(const [hv,dl] of [['1.0',true],['1.1',true],['1.0',false],[undefined,true]]){
      hooks.v={borghelperwww_version:'x',allow_downloads:dl,http_version:hv}; await pg.loadFooterVersions();
      seen.push(bd.byId('http10Badge').hidden);
    }
    pg.setAccess({nicks:{n:{level:'none'}}}); hooks.v={borghelperwww_version:'x',allow_downloads:true,http_version:'1.0'}; await pg.loadFooterVersions();
    seen.push(bd.byId('http10Badge').hidden);
    eq('badge HTTP/1.0 : visible seulement en 1.0 avec téléchargements permis et un accès',seen,[false,true,true,true,true]);
    eq('badge HTTP/1.0 : bloc HTML présent',/<span class="badge warn" id="http10Badge" hidden/.test(markup),true);
  }
  // Bandeau de nettoyage (UI 1.19.5, story 23) : /access borg_cleanup -> texte sur la page des machines, masqué sinon.
  eq('bandeau de nettoyage : bloc HTML présent',htmlIds.has('borgCleanupNotice'),true);
  const note=new Function('cdom','hooks',`
    const document={getElementById:id=>cdom.byId(id)};
    let myAccess=null;
${grab('_fmtBytes')}
${grab('cleanupNoticeText')}
${grab('renderCleanupNotice')}
    return {render:a=>{ myAccess=a; renderCleanupNotice(); }};`)(cdom,{});
  const nel=cdom.byId('borgCleanupNotice');
  note.render({nicks:{},borg_cleanup:null});
  const hid1=[nel.hidden,nel.textContent];
  note.render({nicks:{},borg_cleanup:{borg_entries:26,borg_size:6300000,keys:1,keys_size:500,bh_files:2,bh_size:2048,history:1,history_size:4096}});
  const t=nel.textContent;
  note.render({nicks:{}});
  eq('bandeau de nettoyage : absent sans données, texte complet avec, sans chemin, masqué à nouveau',
     [hid1,[t.includes('26 entrée(s) borg'),t.includes('6.30 MB'),t.includes('1 clé(s)'),t.includes('2 fichier(s) borgHelper'),
       t.includes('1 historique(s)'),t.includes('borgHelper -c BorgCleanup'),t.includes('/')&&/\/(tmp|home)\//.test(t)],nel.hidden],
     [[true,''],[true,true,true,true,true,true,false],true]);
  // Chemin réel : loadMyAccess (relue à chaque liste des serveurs et par pollAccess) affiche le bandeau.
  const lma=new Function('cdom','hooks',`
    const document={getElementById:id=>cdom.byId(id)};
    let myAccess=null, http10=false; const applyBadges=()=>{};
    const apiCall=async()=>hooks.resp;
${grab('_fmtBytes')}
${grab('cleanupNoticeText')}
${grab('renderCleanupNotice')}
${grab('respError')}
async ${grab('loadMyAccess')}
    return {loadMyAccess,set:r=>{ hooks.resp=r; },http10:()=>http10};`)(cdom,{resp:{nicks:{},borg_cleanup:{borg_entries:3,borg_size:1000,keys:0,bh_files:0,history:0},httpStatus:200}});
  nel.hidden=true; nel.textContent='';
  await lma.loadMyAccess();
  const shown=[nel.hidden,nel.textContent.includes('3 entrée(s) borg')];
  lma.set({httpStatus:500,stderr:'x'}); await lma.loadMyAccess();
  eq('bandeau de nettoyage : affiché par loadMyAccess (/access borg_cleanup), masqué si /access échoue ensuite',
     [shown,nel.hidden],[[false,true],true]);
  // UI 1.23.0 (A85) : http_version de /access (vu sous le préfixe d'API, comme /download/*) -> badge
  const hv10=[];
  for(const v of ['1.0','1.1',undefined]){ lma.set({nicks:{},borg_cleanup:null,httpStatus:200,http_version:v}); await lma.loadMyAccess(); hv10.push(lma.http10()); }
  eq('badge HTTP/1.0 : /access http_version lu par loadMyAccess (absent : valeur gardée)',hv10,[true,false,false]);
  // UI 1.22.1 (story 40, A83) : flux coupé par le serveur (borg en échec pendant l'envoi) -> res.blob() rejeté -> message clair,
  // aucun fichier proposé ; erreur HTTP (502/404) -> détail du serveur, inchangé.
  const dlf=new Function('hooks',`
    const API_PREFIX='/api'; const location={origin:'http://x'};
    const getApiKey=()=>'k', getPassphrase=()=>null, logout=()=>{};
    const fetch=async()=>hooks.res;
    const document={createElement:()=>{ hooks.saved=true; return {click(){},remove(){}}; },body:{appendChild(){}}};
    const URL=class extends globalThis.URL{ static createObjectURL(){ return 'blob:x'; } static revokeObjectURL(){} };
    const setTimeout=()=>{};
async ${grab('downloadViaFetch')}
    return downloadViaFetch;`);
  const hk={}; const dl=dlf(hk); const msgOf=async()=>{ try{ await dl('/download/tar',{nick:'n'},'n','f.tar'); return 'ok'; }catch(e){ return e.message; } };
  hk.res={status:200,ok:true,headers:{get:()=>''},blob:()=>Promise.reject(new TypeError('network error'))}; hk.saved=false;
  const cut=[await msgOf(),hk.saved];
  hk.res={status:502,ok:false,headers:{get:()=>''},json:async()=>({detail:'borg export-tar a échoué : x'})}; hk.saved=false;
  const e502=[await msgOf(),hk.saved];
  hk.res={status:200,ok:true,headers:{get:()=>''},blob:async()=>new Blob(['x'])}; hk.saved=false;
  const okd=[await msgOf(),hk.saved];
  eq('téléchargement : flux coupé -> « interrompu », rien enregistré ; 502 -> détail du serveur ; succès -> fichier proposé',
     [cut,e502,okd],[["Téléchargement interrompu (échec de borg pendant l'envoi, ou coupure réseau) — fichier non enregistré.",false],
                     ['Téléchargement échoué : borg export-tar a échoué : x',false],['ok',true]]);
  // UI 1.25.0 (borgHelperWWW 1.32.1, story 86b) : mode dossier — liste des serveurs, barre de liens et Notifications groupées par
  // fichier de conf (/access rc_order), repli mémorisé (localStorage) ; mode -C (rc_order absent) : rendu de 1.24.3 à l'octet près
  // (empreintes relevées en passant ce même décor sur borgHelperWWW_ui.html de e790e8b, UI 1.24.3).
  // >>> 86b-harness (bloc relu tel quel pour relever les empreintes de 1.24.3 : ne dépend que de `s`)
  const grabIn=(s,name)=>{ const i=s.indexOf('function '+name+'('); if(i<0) return '';
    let d=0,j=s.indexOf('{',i); for(;;j++){ if(s[j]==='{') d++; else if(s[j]==='}' && --d===0) break; } return s.slice(i,j+1); };
  // Faux DOM tiré du HTML produit : groupes (data-prefix, corps replié, bouton, compte, signe d'erreur) et cartes retrouvées par le
  // nom complet de leurs boutons (data-nick désechappé, comme dataset) — closest, replaceWith, scrollIntoView comme le vrai.
  const unesc=x=>x.replace(/&lt;/g,'<').replace(/&gt;/g,'>').replace(/&quot;/g,'"').replace(/&#39;/g,"'").replace(/&amp;/g,'&');
  // Carte du faux DOM : querySelector/outerHTML/innerHTML/className juste assez pour la mise à jour SUR PLACE (story 104, revue 1) —
  // la carte reste le MÊME objet, son html est réécrit (la liste le relit : voir listDom) ; bkp = faux bouton ▶ Backup (état gardé).
  const mkCard=(html,group,h)=>{
    const c={html,_orig:html,group,isConnected:true,nick:unesc((/class="secondary explore-btn" data-nick="([^"]*)"/.exec(html)||[,''])[1]),
      querySelector(sel){
        if(sel==='.card-row-pending, .card-row-stale'){   // UI 1.30.0 (story 104d) : ligne « ⏳ » (aucune ligne encore, ou ligne précédente en recalcul)
          const m=/<tr class="card-row-(?:pending|stale)">[\s\S]*?<\/tr>/.exec(this.html); if(!m) return null;
          return {set outerHTML(v){ c.html=c.html.replace(m[0],()=>v); }};
        }
        if(sel==='h3') return {set innerHTML(v){ c.html=c.html.replace(/(<h3[^>]*>)[\s\S]*?(<\/h3>)/,(a,o,e)=>o+v+e); },
                               set className(v){ c.html=c.html.replace(/<h3[^>]*>/,()=>v?`<h3 class="${v}">`:'<h3>'); }};
        return null; },
      closest(sel){ return sel==='.rc-group'?this.group:null; },
      scrollIntoView(){ h.scrolled.push(this.nick); },
      replaceWith(n){ n.group=this.group; if(this.group){ const i=this.group.cards.indexOf(this); this.group.cards[i]=n; } this.isConnected=false; }};
    const bm=/<button class="secondary bkp-now-btn" data-nick="([^"]*)"/.exec(html);
    if(bm) c.bkp={dataset:{nick:unesc(bm[1])},textContent:'▶ Backup',disabled:false};
    return c; };
  const mkGroup=(seg)=>{
    const part=()=>({hidden:false,textContent:'',attrs:{},setAttribute(k,v){ this.attrs[k]=v; }});
    const g={dataset:{prefix:unesc(/^data-prefix="([^"]*)"/.exec(seg)[1])},cards:[],caret:part(),sum:part(),err:part(),
      body:Object.assign(part(),{hidden:/class="rc-group-body"[^>]*hidden>/.test(seg),
        querySelector(sel){ return sel==='.machine-card h3.nick-err' && g.cards.some(c=>c.html.includes('<h3 class="nick-err">')) ? {} : null; }})};
    g.btn=Object.assign(part(),{querySelector:sel=>sel==='.rc-group-caret'?g.caret:null});
    g.btn.attrs['aria-expanded']=(/aria-expanded="(\w+)"/.exec(seg)||[])[1];
    g.caret.textContent=(/class="rc-group-caret"[^>]*>([^<]*)</.exec(seg)||[])[1];
    g.sum.hidden=/class="rc-group-sum" hidden>/.test(seg); g.err.hidden=/class="rc-group-err"[^>]* hidden>/.test(seg);
    g.querySelector=sel=>({'.rc-group-body':g.body,'.rc-group-btn':g.btn,'.rc-group-sum':g.sum,'.rc-group-err':g.err})[sel]||null;
    return g; };
  // textContent remplace tout le contenu (innerHTML compris), comme un navigateur (story 104 : liste vidée sur erreur). Le HTML relu
  // (innerHTML) reflète les mises à jour sur place des cartes ; les cartes, groupes et boutons sont les mêmes objets tant que la liste
  // n'est pas réécrite ; aria-busy et liens rapides (jump-err) simulés.
  const listDom=(h)=>({els:{},byId(id){ return this.els[id]||(this.els[id]={id,hidden:false,_t:'',_h:'',groups:[],_cards:[],_p:false,attrs:{},
    setAttribute(k,v){ this.attrs[k]=String(v); }, removeAttribute(k){ delete this.attrs[k]; },
    get textContent(){ return this._t; }, set textContent(v){ this._t=String(v); this._h=String(v).replace(/&/g,'&amp;').replace(/</g,'&lt;'); this._p=false; this.groups=[]; this._cards=[]; },
    get innerHTML(){ let x=this._h; if(this._p) for(const c of this._cards) if(c.isConnected && c.html!==c._orig) x=x.replace(c._orig,()=>c.html); return x; },
    set innerHTML(v){ this._h=String(v); this._t=String(v).replace(/<[^>]*>/g,''); this._p=false; this.groups=[]; this._cards=[]; },
    _parse(){
      if(this._p) return; this._p=true; this.groups=[]; this._cards=[];
      const segs=this._h.includes('<div class="rc-group" ') ? this._h.split('<div class="rc-group" ').slice(1) : [null];
      segs.forEach(seg=>{ const g=seg===null?null:mkGroup(seg); if(g) this.groups.push(g);
        (seg===null?this._h:seg).split('<div class="machine-card ').slice(1).forEach(c=>{ const k=mkCard(c,g,h); if(g) g.cards.push(k); this._cards.push(k); }); });
    },
    links(){   // faux liens rapides (#machinesJump .jump-link) : nom complet, classe jump-err relue/réécrite dans le HTML
      const el=this; return [...el._h.matchAll(/<a href="#" class="jump-link( jump-err)?" data-nick="([^"]*)"/g)].map(m=>({dataset:{nick:unesc(m[2])},
        classList:{toggle(c,on){ const re=new RegExp('class="jump-link( jump-err)?" data-nick="'+m[2].replace(/[.*+?^${}()|[\]\\]/g,'\\$&')+'"');
          el._h=el._h.replace(re,()=>`class="jump-link${on?' jump-err':''}" data-nick="${m[2]}"`); }}})); },
    querySelectorAll(sel){
      this._parse();
      if(sel==='.machine-card') return this._cards;
      if(sel==='.bkp-now-btn') return this._cards.map(c=>c.bkp).filter(Boolean);
      if(sel==='.rc-group') return this.groups;
      return []; }}); }});
  const listHarness=(s,h)=>{
    const ls=(s.match(/^const LS_RC_COLLAPSED=.*$/m)||[''])[0], fpc=(s.match(/^const FRONT_POLL_MS=.*$/m)||['const FRONT_POLL_MS=0, FRONT_POLL_MAX_MS=0;'])[0];
    return new Function('h',`
    const document={getElementById:id=>h.dom.byId(id),querySelectorAll:sel=>sel==='#machinesJump .jump-link'?h.dom.byId('machinesJump').links():[],
      createElement:()=>({set innerHTML(v){ this.firstElementChild=h.mkCard(String(v),null,h); }})};
    const SPINNER='…', NOTIF_KINDS=['start','success','error'], NOTIF_DEFAULT_HOST={start:false,success:true,error:true};
    ${fpc} let frontPoll=null;   // UI 1.30.0 (story 104d) : relecture des cartes en recalcul, horloge simulée ; constantes LUES dans la source (jamais recopiées dans le harnais)
    const uiNow=()=>h.clock.now, uiLater=(fn,ms)=>h.clock.add(fn,ms), uiCancel=t=>h.clock.cancel(t);
    let myAccess=null, machinesLoadSeq=0, machineCardsByNick={}, machineCardLabels={}, notifServer=null, accessError='', machinesLoading=false;
    const syncDepotLinks=()=>{};   // UI 1.35.0 (story 123b) : liens « 📦 Dépôt » des cartes, testés à part
    const machinesReloadAfter=new Set();
    const localStorage=h.localStorage; ${ls}
    const loadMyAccess=async()=>{ h.fetched=(h.fetched||0)+1; myAccess=h.access; accessError=h.accessErr||''; if(accessError) h.dom.byId('machinesError').textContent=accessError; return h.access; };   // comme le vrai : message écrit dans la page   // UI 1.29.0 : /access relus comptés
    const apiCall=async(m,p,params,np,nfp,opts)=>{ h.sent.push(params.nick); h.paths.push(p); (h.opts=h.opts||[]).push(opts); if(h.gate) await h.gate; const r=h.report(params); return p==='/frontpage'?h.front(r,params):r; };
    let routeSeq=0, routeApplying=false, currentViewId='view-machines', currentNick=null, pushInfo={available:false};   // applyRoute (story 104)
    const versionsReady=Promise.resolve(), getApiKey=()=>'k', showView=v=>{ currentViewId=v; h.views.push(v); };
    const history={replaceState(){}}, currentRoutePath=()=>'/'; let location={pathname:'/',search:''};
    const openNotifications=()=>{}, loadBrowse=()=>{}, browseNick=null;
    let browsePath='', browseArchive=null, browseChanges=null;
    const getPassphrases=()=>h.passes, getPassphrase=()=>'', loadHistoryInline=n=>h.hist.push(n), updateNotifAll=()=>{};
    const loadStorage=()=>{ h.storage=(h.storage||0)+1; };   // UI 1.26.0 (story 87a) : bloc Stockages, testé à part
    const bkpProbe={}, pendingBkp={}, probePullNicks=()=>{ h.probes=(h.probes||0)+1; };   // UI 1.28.0 (story 118) : sonde, testée à part
    ${['bkpAbsentTitle','bkpButtonAttrs'].filter(n=>s.includes('function '+n+'(')).map(n=>grabIn(s,n)).join('\n')}
    const openMachine=n=>h.opened.push(n), openHistory=n=>h.opened.push('hist '+n), openBrowse=()=>{}, runBackupNow=n=>h.opened.push('bkp '+n);
    ${['routePath','parseRoute','pageTitle','showMachines'].map(n=>grabIn(s,n)).join('\n')}
    async ${grabIn(s,'nickAccessible')}
    ${['escapeHtml','escapeAttr','respError','opAllowed','stateBadges','badgeFor','dbEncryptCmd','plainDbBadge','machineHeadHtml','machineRowHtml','machineCardHtml','drawMachineList','redrawMachineList','fillMachineCard','syncMachineErr','requestCardReload','endMachinesLoad','addMachinesError','partialReportLines',
       'rcOrder','nickGroups','rcGroupLabel','rcCollapsed','rcCollapsedSave','setRcCollapsed','rcGroupHtml','showRcGroup','setRcGroupCollapsed',
       'rcGroupRefresh','onMachinesJumpClick','onMachinesListClick','notifHostList','renderHostsTable',
       'liveNote','bkpLive','setFrontHint','stopFrontPoll','startFrontPoll','addFrontPoll','scheduleFrontPoll'].map(n=>grabIn(s,n)).join('\n')}
    async ${grabIn(s,'frontPollTick')}
    async ${grabIn(s,'loadMachines')}
    async ${grabIn(s,'reloadMachineCard')}
    async ${grabIn(s,'applyRoute')}
    return {loadMachines,applyRoute,showMachines,requestCardReload,stopFrontPoll,poll:()=>frontPoll,setLocation:(p,q)=>{ location={pathname:p,search:q||''}; },setAccessError:v=>{ accessError=v; },renderHostsTable,setAccess:a=>{ myAccess=a; },setNotif:x=>{ notifServer=x; },cards:()=>machineCardsByNick,
            fn:n=>{ try{ return eval(n); }catch(e){ return null; } }};`)(h);
  };
  const summaryOf=(nicks,err)=>JSON.stringify({summary:Object.assign({Totaux:{}},...nicks.map(n=>({[n]:
    {nom:(err.includes(n)?'***':'')+n,'date derniere':'2026-10-20 02:00',depuis:err.includes(n)?'60.00 h':'3.00 h',duree:'0:01:00',
     taille:'1.00 GB',recuperable:'—',reste:'9 GB',modifications:'1%nb / 1.00 MB'}})))});
  // Horloge simulée de la relecture des cartes (UI 1.30.0, story 104d) : jamais un délai réel — advance(ms) exécute les minuteries échues dans
  // l'ordre, en laissant chaque réponse simulée se poser (microtâches)
  const mkClock=()=>{ const c={now:1_000_000,seq:0,timers:new Map(),add(fn,ms){ const id=++c.seq; c.timers.set(id,{fn,at:c.now+ms}); return id; },cancel(id){ c.timers.delete(id); },
    async advance(ms){ const end=c.now+ms;
      for(;;){ const due=[...c.timers.entries()].filter(([,t])=>t.at<=end).sort((a,b)=>a[1].at-b[1].at)[0]; if(!due) break;
        c.timers.delete(due[0]); c.now=due[1].at; due[1].fn(); for(let i=0;i<5;i++) await new Promise(r=>setTimeout(r,0)); }
      c.now=end; }}; return c; };
  const runList=async(s,o)=>{
    const h={access:o.access,sent:[],paths:[],views:[],hist:[],opened:[],scrolled:[],passes:o.passes||{},localStorage:o.ls,mkCard,err:o.err||[],gate:o.gate,
      accessErr:o.accessErr,clock:mkClock(),states:o.states||{},lives:o.lives||{},
      // sans `nick` (UI 1.30.0 : /frontpage ne prend aucun nick à la liste) : le serveur sert les nicks LISIBLES — tous (o.all) sans groupes, sinon ceux de /access
      report:p=>o.respFn?o.respFn(p):o.resp||({httpStatus:200,exitcode:0,stderr:'',stdout:summaryOf(((!p.nick||p.nick==='ALL')
        ?((o.access&&o.access.groups_auth_enabled)?Object.keys(o.access.nicks).filter(n=>o.access.nicks[n].level!=='none').sort():o.all):p.nick.split(',')),h.err)}),
      // GET /frontpage simulé depuis la réponse de Report du décor : une ligne par nick (sans Totaux), `h.states` : état de chaque nick (ok par défaut ;
      // pending : sans ligne) ; erreurs [ERREUR] de stderr reprises ; réponse d'erreur ou illisible : telle quelle / sans `nicks`
      front:(r,params)=>{
        if(r.httpStatus>=500 || r.httpStatus===undefined || r.httpStatus===304 || (r.httpStatus>=400 && r.detail!==undefined)) return r;   // erreurs (5xx, 4xx avec detail) et 304 : telles quelles
        let d; try{ d=JSON.parse(r.stdout); }catch(e){ return {httpStatus:200}; }
        if(!d || !d.summary) return {httpStatus:200};
        const want=params.nick?params.nick.split(','):null, nicks={};
        Object.keys(d.summary).filter(n=>n!=='Totaux' && (!want||want.includes(n))).forEach(n=>{
          const st=h.states[n]||'ok'; nicks[n]={state:st,computed_at:'2026-10-20T01:00:00Z',row:st==='pending'?null:d.summary[n],live:Object.assign({presence:'ok',bkp_running:false,bkp_detail:null},(h.lives||{})[n])}; });
        return {httpStatus:200,borghelper_version:'x',nicks,errors:String(r.stderr||'').split('\n').filter(l=>l.startsWith('[ERREUR]'))}; }};
    h.dom=listDom(h);
    const ui=listHarness(s,h); if(o.noLoad) return {ui,h}; await ui.loadMachines();
    let notif=null, notifSub=null;
    if(ui.renderHostsTable){
      ui.renderHostsTable(o.prefs||null); notif=h.dom.byId('notifHostsBody').innerHTML;
      if(o.scope){ ui.setNotif({scope_nicks:o.scope,hosts:{}}); ui.renderHostsTable({}); notifSub=h.dom.byId('notifHostsBody').innerHTML; }
    }
    return {list:h.dom.byId('machinesList').innerHTML,jump:h.dom.byId('machinesJump').innerHTML,hist:h.hist,sent:h.sent,
            cards:Object.keys(ui.cards()),notif,notifSub,ui,h};
  };
  const cFix={access:{groups_auth_enabled:false,nicks:{'srv-b':{level:'admin',db_plain:['diff.db']},'srv-a':{level:'admin',external:true,ops:['read','restore']},
                                                       "o'k&<x>":{level:'admin',bkp_running:{started_at:'x'}}}},
              all:['srv-b','srv-a',"o'k&<x>"],err:['srv-b'],passes:{'srv-a':'pw'},ls:{getItem:()=>'["srv-a"]',setItem(){}},
              prefs:{'srv-a':{start:true,success:false,error:true}},scope:['srv-b','zz:old','srv-a']};
  // <<< 86b-harness
  try{
    const crypto=require('crypto'), sha=x=>crypto.createHash('sha256').update(String(x)).digest('hex').slice(0,16);
    const c=await runList(src,cFix);
    // UI 1.29.0 (story 104) : plus de bloc « 10 dernières sauvegardes » sous la carte (ni appel par carte : c.hist vide). Preuve que le
    // reste est inchangé : le bloc retiré, remis à sa place (SPINNER du décor : « … »), redonne l'empreinte de 1.24.3 à l'octet près.
    const withHist=c.list.split('        </table>\n        <div class="pass-row">').join(
      '        </table>\n        <p class="hint" style="margin-bottom:4px">10 dernières sauvegardes :</p>\n        <div class="history-panel" style="margin-bottom:4px">…</div>\n        <div class="pass-row">');
    const got=[sha(withHist),sha(c.jump),sha(c.notif),sha(c.notifSub),c.hist,c.sent,c.cards];
    eq('mode -C (rc_order absent) : liste (hors bloc « 10 dernières sauvegardes » retiré), barre de liens, Notifications (avant/après abonnement) identiques à 1.24.3, aucun groupe',
       [...got,/rc-group|jump-group|notif-group/.test(c.list+c.jump+c.notif+c.notifSub),/10 dernières|history-panel/.test(c.list)],
       ['f2e34317c8bb866c','7a19973977a458f2','f8f5e7fd718be40c','7295f89b8623f2d2',[],[undefined],["o'k&<x>",'srv-a','srv-b'],false,false]);   // UI 1.30.0 : /frontpage sans nick (le serveur sert les nicks lisibles)
    eq('mode -C : chaque carte rangée sous le nom de ses boutons ; aucun groupe dans le faux DOM',
       [c.cards.every(n=>c.ui.cards()[n].nick===n),c.h.dom.byId('machinesList').groups.length],[true,0]);
    eq('liste dessinée : sonde des nicks tirés lancée une fois (UI 1.28.0, story 118), jamais attendue',c.h.probes,1);
  }catch(e){ eq('mode -C (story 86b) : rendu sans exception',String(e&&e.stack||e),''); }
  try{
    // Mode dossier : ordre du maître web puis mail (jamais alphabétique), préfixe hors de l'ordre (zz) en dernier, nicks nus triés.
    const mem={v:null,w:0}; const store={getItem:()=>mem.v,setItem:(k,v)=>{ mem.k=k; mem.v=v; mem.w++; }};
    const dAcc=(order,mailLevel)=>({groups_auth_enabled:true,rc_order:order,nicks:{'web:front':{level:'read'},'web:db':{level:'read'},
      'mail:imap':{level:mailLevel},'mail:db':{level:mailLevel},'zz:x':{level:'read'},'secret:y':{level:'none'}}});
    const dFix=(o)=>Object.assign({access:dAcc(['web','mail'],'read'),all:[],err:['mail:db'],ls:store},o||{});
    const heads=h=>[...h.matchAll(/<div class="rc-group" data-prefix="([^"]*)">/g)].map(m=>m[1]);
    const text=h=>h.replace(/<[^>]*>/g,'').replace(/\s+/g,' ').trim();
    const grp=(r,p)=>r.h.dom.byId('machinesList').groups.find(g=>g.dataset.prefix===p);
    const folded=(r,p)=>{ const g=grp(r,p); return [g.body.hidden,g.sum.hidden?null:'compte',!g.err.hidden]; };
    // clic réel sur le titre (onMachinesListClick) et sur un lien rapide (onMachinesJumpClick)
    const clickTitle=(r,p)=>r.ui.fn('onMachinesListClick')({target:{closest:sel=>sel==='.rc-group-btn'?{closest:s2=>s2==='.rc-group'?grp(r,p):null}:null}});
    const clickJump=(r,n)=>{ let prevented=false; r.ui.fn('onMachinesJumpClick')({target:{closest:sel=>sel==='.jump-link'?{dataset:{nick:n}}:null},preventDefault(){ prevented=true; }}); return prevented; };
    const d=await runList(src,dFix());
    eq('mode dossier : /frontpage demandé sans nick (UI 1.30.0 : le serveur ne sert que les nicks lisibles, jamais un autre)',d.sent,[undefined]);
    eq('mode dossier : groupes dans l\'ordre du maître (web, mail), préfixe absent de rc_order en dernier',heads(d.list),['web','mail','zz']);
    const lst=d.h.dom.byId('machinesList');
    eq('mode dossier : cartes dans l\'ordre des groupes, nicks nus triés ; chaque carte rangée sous le nom complet de SES boutons, dans son groupe',
       [d.hist,d.cards,d.cards.every(n=>d.ui.cards()[n].nick===n),lst.groups.map(g=>g.dataset.prefix+'='+g.cards.map(c=>c.nick).join(','))],
       [[],['web:db','web:front','mail:db','mail:imap','zz:x'],true,
        ['web=web:db,web:front','mail=mail:db,mail:imap','zz=zz:x']]);
    const titles=[...d.list.matchAll(/<h3[^>]*><span title="([^"]*)">([^<]*)<\/span>/g)].map(m=>m[1]+'='+m[2]);
    const btns=[...new Set([...d.list.matchAll(/class="open-machine-btn" data-nick="([^"]*)"/g)].map(m=>m[1]))];
    eq('mode dossier : carte titrée du nick nu (nom complet en infobulle), boutons au nom complet, nick sans droit absent',
       [titles,btns,/secret|data-nick="db"/.test(d.list+d.jump)],
       [['web:db=db','web:front=front','mail:db=db','mail:imap=imap','zz:x=x'],['web:db','web:front','mail:db','mail:imap','zz:x'],false]);
    eq('mode dossier : barre de liens groupée « web : db · front │ mail : db · imap │ zz : x », liens au nom complet, erreur marquée',
       [text(d.jump),[...d.jump.matchAll(/data-nick="([^"]*)"/g)].map(m=>m[1]),[...d.jump.matchAll(/jump-err" data-nick="([^"]*)"/g)].map(m=>m[1])],
       ['web : db · front │ mail : db · imap │ zz : x',['web:db','web:front','mail:db','mail:imap','zz:x'],['mail:db']]);
    const gh=/<div class="rc-group" data-prefix="web"><h3 class="rc-group-head"><button type="button" class="rc-group-btn" aria-expanded="true" aria-controls="(rcg-\d+)"[^>]*><span class="rc-group-caret" aria-hidden="true">/.exec(d.list);
    eq('titre de groupe : h3 gardé, bouton natif (aria-expanded, aria-controls = id du corps), flèche aria-hidden ; aucun keydown maison',
       [!!gh,!!gh && d.list.includes(`<div class="rc-group-body" id="${gh[1]}">`),/machinesList'\)\.addEventListener\('keydown'/.test(src)],[true,true,false]);
    eq('mode dossier : tout déplié par défaut (rien de mémorisé)',['web','mail','zz'].map(p=>folded(d,p)),[[false,null,false],[false,null,false],[false,null,false]]);
    // Clic réel sur « mail » -> replié, mémorisé ; ouverture d'une carte au nom complet par le même gestionnaire
    clickTitle(d,'mail'); const gm=grp(d,'mail');
    d.ui.fn('onMachinesListClick')({target:{closest:sel=>sel==='.open-machine-btn'?{dataset:{nick:'mail:imap'}}:null}});
    eq('clic sur le titre « mail » : corps masqué, aria-expanded false, ▸, compte et ⚠ visibles, mémorisé ; bouton Ouvrir -> nom complet',
       [gm.body.hidden,gm.btn.attrs['aria-expanded'],gm.caret.textContent,gm.sum.hidden,gm.err.hidden,mem.k,mem.v,d.h.opened],
       [true,'false','▸',false,false,'bhww_rc_collapsed','["mail"]',['mail:imap']]);
    const d2=await runList(src,dFix());
    eq('rechargement : mail replié (« 2 serveurs », ⚠ erreur), web et zz dépliés ; cartes de mail toujours rendues',
       [['web','mail','zz'].map(p=>folded(d2,p)),/class="rc-group-sum">2 serveurs</.test(d2.list),d2.cards.length],
       [[[false,null,false],[true,'compte',true],[false,null,false]],true,5]);
    // Lien rapide vers mail:imap (groupe replié) : déplié à l'écran seulement, défilement vers SA carte, choix gardé
    const w0=mem.w; const prev=clickJump(d2,'mail:imap'); const gm2=grp(d2,'mail');
    eq('lien rapide vers un groupe replié : déplié à l\'écran (▾, compte masqué), défilement vers la carte visée, mémoire inchangée',
       [prev,gm2.body.hidden,gm2.caret.textContent,gm2.sum.hidden,d2.h.scrolled,mem.v,mem.w-w0],[true,false,'▾',true,['mail:imap'],'["mail"]',0]);
    const d3=await runList(src,dFix());
    eq('rechargement après le lien rapide : mail toujours replié',folded(d3,'mail')[0],true);
    clickTitle(d3,'web'); const v1=mem.v; clickTitle(d3,'web'); const v2=mem.v;
    eq('clic sur « web » deux fois : mémorisé avec mail puis retiré',[v1,v2],['["mail","web"]','["mail"]']);
    // Mémoire réduite aux préfixes affichés (préfixe disparu oublié) ; rien réécrit quand il n'y a rien à retirer
    mem.v='["gone","mail"]'; const w1=mem.w; await runList(src,dFix());
    const w2=mem.w; await runList(src,dFix());
    eq('mémoire réduite aux préfixes affichés : préfixe disparu retiré ; aucune écriture s\'il n\'y a rien à retirer',[mem.v,w2-w1,mem.w-w2],['["mail"]',1,0]);
    // Rechargement d'une carte en fin de Bkp (vrai reloadMachineCard, mode dossier) : titre nu de la liste dessinée même si un
    // /access plus récent n'a plus rc_order (row 6) ; carte remplacée sous son nom complet ; ⚠ du groupe replié à jour
    const r4=await runList(src,dFix({err:[]})); const gm4=grp(r4,'mail'); const old4=r4.ui.cards()['mail:imap'];
    const before4=[gm4.body.hidden,gm4.err.hidden];
    r4.ui.setAccess({groups_auth_enabled:true,nicks:dAcc([],'read').nicks}); r4.h.err=['mail:imap'];
    await r4.ui.fn('reloadMachineCard')('mail:imap'); const new4=r4.ui.cards()['mail:imap'];
    eq('reloadMachineCard (mode dossier) : titre nu dessiné (pas relu sur /access), carte remplacée dans son groupe, ⚠ du groupe replié affiché',
       [before4,new4!==old4,new4.nick,/<h3 class="nick-err"><span title="mail:imap">imap<\/span>/.test(new4.html),gm4.cards.includes(new4),gm4.err.hidden,
        r4.h.hist.slice(-1)],[[true,true],true,'mail:imap',true,true,false,[]]);
    const boom={getItem(){ throw new Error('SecurityError'); },setItem(){ throw new Error('SecurityError'); }};
    const d4=await runList(src,dFix({ls:boom})); const open4=['web','mail','zz'].map(p=>folded(d4,p)[0]);
    let thrown=false; try{ clickTitle(d4,'web'); }catch(e){ thrown=true; }
    eq('stockage indisponible : tout déplié, clic sur un titre sans exception (replié à l\'écran)',
       [open4,thrown,grp(d4,'web').body.hidden],[[false,false,false],false,true]);
    mem.v='{"pas":"un tableau"}'; const d5=await runList(src,dFix());
    eq('mémoire illisible (pas un tableau) : tout déplié',['web','mail','zz'].map(p=>folded(d5,p)[0]),[false,false,false]);
    mem.v=null;
    // Droits : appelant sans droit sur mail -> groupe mail absent partout (liste, barre, Notifications)
    const r=await runList(src,dFix({access:dAcc(['web'],'none')}));
    eq('droits : sans droit sur mail, rc_order sans mail -> groupe mail absent (liste, barre, Notifications), /frontpage sans nick (le serveur filtre)',
       [heads(r.list),/mail/.test(r.list+r.jump+r.notif),r.sent],[['web','zz'],false,[undefined]]);
    // Notifications : sous-titres par fichier de conf dans le même ordre, nick nu affiché, cases au nom complet
    const subt=h=>[...h.matchAll(/<tr class="notif-group"><th colspan="4">([^<]*)<\/th><\/tr>/g)].map(m=>m[1]);
    const rows=h=>[...h.matchAll(/<tr><td title="([^"]*)">([^<]*)<\/td>/g)].map(m=>m[1]+'='+m[2]);
    const boxes=h=>[...new Set([...h.matchAll(/data-nick="([^"]*)" data-kind/g)].map(m=>m[1]))];
    eq('Notifications : sous-titres web, mail, zz ; nicks nus triés ; cases au nom complet',[subt(d.notif),rows(d.notif),boxes(d.notif)],
       [['web','mail','zz'],['web:db=db','web:front=front','mail:db=db','mail:imap=imap','zz:x=x'],['web:db','web:front','mail:db','mail:imap','zz:x']]);
    const ds=await runList(src,dFix({scope:['zz:x','old','mail:db','gone:z','web:front']}));
    eq('Notifications abonné (portée figée de l\'abonnement) : ordre du maître, préfixes hors ordre triés, nom sans préfixe en dernier',
       [subt(ds.notifSub),boxes(ds.notifSub)],[['web','mail','gone','zz','(sans préfixe)'],['web:front','mail:db','gone:z','zz:x','old']]);
    // Noms hostiles (préfixe et nick nu) : échappés dans les titres de groupe, la barre, les cartes et les Notifications
    const HP=`p<"&'x`, HN=`${HP}:n<b>&"'`, eHP='p&lt;&quot;&amp;&#39;x', eHB='n&lt;b&gt;&amp;&quot;&#39;';
    const hz=await runList(src,dFix({access:{groups_auth_enabled:true,rc_order:[HP],nicks:{[HN]:{level:'read'}}},err:[]}));
    const all=hz.list+hz.jump+hz.notif;
    eq('noms hostiles : échappés partout (titre de groupe, barre, titre de carte, Notifications), jamais bruts ; carte retrouvée par son nom',
       [/<b>|p<"/.test(all),hz.list.includes(`data-prefix="${eHP}"`),hz.list.includes(`<span class="rc-group-name">${eHP}</span>`),
        hz.list.includes(`<span title="${eHP}:${eHB}">${eHB}</span>`),hz.jump.includes(`<span class="jump-prefix">${eHP} :</span>`),
        hz.jump.includes(`title="${eHP}:${eHB}">${eHB}</a>`),hz.notif.includes(`<th colspan="4">${eHP}</th>`),
        hz.notif.includes(`<td title="${eHP}:${eHB}">${eHB}</td>`),hz.ui.cards()[HN] && hz.ui.cards()[HN].nick===HN],
       [false,true,true,true,true,true,true,true,true]);
    // Utilitaire de regroupement
    const ng=d.ui.fn('nickGroups');
    eq('nickGroups : null sans rc_order (mode -C) ; ordre exposé, puis hors ordre triés ; nicks nus triés ; doublon de l\'ordre ignoré',
       [ng(['a','b'],undefined),ng(['m:b','w:z','w:a','q:c','m:a'],['w','m','w']).map(g=>g.prefix+'='+g.items.map(i=>i.bare).join(','))],
       [null,['w=a,z','m=a,b','q=c']]);
  }catch(e){ eq('mode dossier (story 86b) : rendu sans exception',String(e&&e.stack||e),''); }   // exception = FAIL, jamais un plantage du test
  // UI 1.26.0 (borgHelperWWW 1.33.0, story 87a) : bloc « Stockages » au-dessus de la liste des serveurs — GET /storage (le serveur
  // ne compte que les nicks lisibles), une ligne par stockage et une par dépôt, erreurs par nick, échappement ; 404 de route : masqué.
  try{
    const vm=src.indexOf('<section id="view-machines"'), sc=src.indexOf('id="storageCard"'), sv=src.indexOf('<h2 style="margin:0">Serveurs</h2>');
    eq('Stockages : bloc dans la vue des serveurs, au-dessus de la liste (masqué au départ)',
       [vm>0 && vm<sc && sc<sv,/<div class="card" id="storageCard" hidden>/.test(src)],[true,true]);
    const sh=new Function(grab('escapeHtml')+'\n'+grab('escapeAttr')+'\n'+grab('_fmtBytes')+'\n'+grab('storageSpaceHtml')+'\n'+grab('depotLinkHtml')+'\n'+grab('storageHtml')+'\nreturn storageHtml;')();
    const text=h=>h.replace(/<br>/g,' | ').replace(/<\/tr>/g,' ¶ ').replace(/<[^>]*>/g,' ').replace(/\s+/g,' ').trim();
    const D={borghelper_version:'1.0.208',errors:{'web:x':'BORG_REPO absent du rc'},storages:[
      {storage:'backup@nas',nicks:['web:a','web:b','mail:c'],size:1440,growth:340,growth_per_month:115,first_at:'2026-01-01 00:00:00',
       last_at:'2026-04-01 00:00:00',days:90,repos:[
        {repo:'backup@nas:/r2',nicks:['mail:c'],size:1300,measured_at:'2026-04-01 00:00:00'},
        {repo:'backup@nas:r1',nicks:['web:a','web:b'],size:140,measured_at:'2026-03-02 00:00:00'},
        {repo:'backup@nas:/r3',nicks:['web:n'],size:null,measured_at:null}]},
      {storage:'local /srv',nicks:['l'],size:5000,growth:-50,growth_per_month:null,first_at:'2026-05-01 00:00:00',days:0.5,
       repos:[{repo:'/srv/borg/l',nicks:['l'],size:5000,measured_at:'2026-05-01 00:00:00'}]},
      {storage:'baie1',nicks:['g'],size:null,growth:null,growth_per_month:null,first_at:null,days:null,
       repos:[{repo:'u@h:/r',nicks:['g'],size:null,measured_at:null}]}]};
    const h1=sh(D);
    eq('Stockages : une ligne par stockage (dépôts, taille, croissance, par mois, depuis) et une par dépôt (nicks, taille, mesure)',
       text(h1).split(' ¶ ').map(x=>x.trim()).filter(Boolean),
       ['Stockage Dépôts Taille Croissance Par mois Depuis',
        'backup@nas 3 1.44 KB +340.00 B +115.00 B/mois 2026-01-01 (90 j)',
        'backup@nas:/r2 — mail:c 1.30 KB mesurée le 2026-04-01',
        'backup@nas:r1 — web:a, web:b 140.00 B mesurée le 2026-03-02',
        'backup@nas:/r3 — web:n — aucune mesure',
        'local /srv 1 5.00 KB -50.00 B — 2026-05-01 (1 j)',
        '/srv/borg/l — l 5.00 KB mesurée le 2026-05-01',
        'baie1 1 — — — —',
        'u@h:/r — g — aucune mesure',
        '⚠ web:x : BORG_REPO absent du rc']);
    // UI 1.27.0 (borgHelperWWW 1.34.0, story 87b) : ligne « place » sous CHAQUE dépôt mesuré (décision 8 : libre sur taille, % occupé,
    // jours restants, source, date UTC ; « ~ » : capacité déclarée), « ⚠ stockage presque plein » sous le stockage et sous le dépôt
    // qui dépasse ; décision 15 : place inconnue -> « depuis », raison, dernière mesure connue
    const D2={storages:[
      {storage:'backup@nas',nicks:['a','b','c'],size:1440,growth:340,growth_per_month:115,first_at:'2026-01-01 00:00:00',days:90,alert:true,
       repos:[{repo:'backup@nas:/v1/r',nicks:['a','b'],size:1440,measured_at:'2026-10-20 12:03:09',alert:true,
               space:{source:'df_ssh',source_text:'df ssh',free:150e9,size:1875e9,pct:92,days_left:12.2,measured_at:'2026-10-20 12:03:09',approx:false}},
              {repo:'backup@nas:/v2/r',nicks:['c'],size:7,measured_at:'2026-10-20 12:03:09',alert:false,
               space:{source:'df_ssh',source_text:'df ssh',free:900e9,size:1000e9,pct:10,days_left:null,measured_at:'2026-10-20 12:05:00',approx:false}}]},
      {storage:'baie1',nicks:['g'],size:7,growth:0,growth_per_month:null,first_at:'2026-01-01 00:00:00',days:1,alert:false,
       repos:[{repo:'u@h:/r',nicks:['g'],size:7,measured_at:'2026-10-20 12:00:00',alert:false,
               space:{source:'declared',source_text:'capacité déclarée',free:1e12,size:1e12,pct:0,days_left:null,measured_at:'2026-10-20 12:00:00',approx:true}}]},
      {storage:'u@srv',nicks:['k'],size:7,growth:0,growth_per_month:null,first_at:'2026-01-01 00:00:00',days:1,alert:true,
       repos:[{repo:'u@srv:/r',nicks:['k'],size:7,measured_at:'2026-10-20 12:00:00',alert:true,
               space:{source:'unknown',source_text:'place inconnue',free:null,size:null,pct:null,days_left:null,measured_at:'2026-10-20 12:00:00',
                      unknown_since:'2026-10-19 08:00:00',reason:'df ssh : refusé (code 2)',
                      last_known:{source:'df_ssh',source_text:'df ssh',free:5e9,size:100e9,pct:95,measured_at:'2026-10-18 08:00:00'}}}]},
      {storage:'n',nicks:['z'],size:null,growth:null,growth_per_month:null,first_at:null,days:null,alert:false,
       repos:[{repo:'z@n:/r',nicks:['z'],size:null,measured_at:null,space:null}]}],errors:{}};
    const r2=text(sh(D2)).split(' ¶ ').map(x=>x.trim()).filter(Boolean);
    eq('Stockages (87b) : place de chaque dépôt (libre sur taille, % occupé, jours restants, source, date UTC), « ~ » si déclarée, inconnue depuis + dernière connue, ⚠ du stockage et du dépôt qui dépasse',
       r2.filter(x=>/Place|⚠/.test(x)),
       ['⚠ stockage presque plein',
        'Place : 92 % occupé, 150.00 GB libres sur 1.88 TB, ~12 j restants — df ssh, 2026-10-20 12:03 UTC ⚠ stockage presque plein',
        'Place : 10 % occupé, 900.00 GB libres sur 1.00 TB — df ssh, 2026-10-20 12:05 UTC',
        'Place : 0 % occupé, ~1.00 TB libres sur ~1.00 TB — capacité déclarée, 2026-10-20 12:00 UTC',
        '⚠ stockage presque plein',
        'Place inconnue depuis 2026-10-19 08:00 UTC (df ssh : refusé (code 2)) — dernière mesure connue : 95 % occupé, 5.00 GB libres sur 100.00 GB — df ssh, 2026-10-18 08:00 UTC ⚠ stockage presque plein']);
    eq('Stockages : aucun dépôt -> « Aucun dépôt. », sans tableau ni erreur',[sh({storages:[],errors:{}})],['<p class="hint">Aucun dépôt.</p>']);
    const HX=`<b>&"'`, eX='&lt;b&gt;&amp;&quot;&#39;';
    const h3=sh({storages:[{storage:'s',size:1,growth:0,growth_per_month:null,first_at:null,days:null,alert:false,
                            repos:[{repo:'r',nicks:['n'],size:1,measured_at:null,space:{source_text:'x'+HX,free:1,measured_at:HX,reason:'r'+HX}},
                                   {repo:'r2',nicks:['n2'],size:1,measured_at:null,space:{free:null,unknown_since:HX,reason:'q'+HX,last_known:{source_text:'y'+HX,free:1}}}]}],errors:{}});
    eq('Stockages (87b) : source et date hostiles échappées dans la ligne « place »',[/<b>|&"/.test(h3.replace(/<\/?(table|tr|th|td|strong|p|span)[^>]*>|<br>/g,'')),['x','q','y'].every(c=>h3.includes(c+eX))],[false,true]);
    // dates hostiles de moins de 10 caractères : jamais tronquées par l'affichage du jour (revue 87a, row 10)
    const h2=sh({storages:[{storage:'s'+HX,size:1,growth:0,growth_per_month:null,first_at:HX,days:1,
                            repos:[{repo:'r'+HX,nicks:['n'+HX],size:1,measured_at:HX}]}],errors:{['e'+HX]:'m'+HX}});
    eq('Stockages : noms hostiles échappés partout (stockage, dépôt, nick, dates, erreur), jamais bruts',
       [/<b>|&"|"'/.test(h2.replace(/<\/?(table|tr|th|td|strong|p)[^>]*>|<br>/g,'')),['s','r','n','e','m'].every(c=>h2.includes(c+eX)),
        h2.includes('<td>'+eX+' (1 j)</td>'),h2.includes('mesurée le '+eX+'</td>')],[false,true,true,true]);
    // loadStorage : vraie fonction, DOM et API simulés
    // élément fidèle : textContent remplace tout le contenu (innerHTML compris), comme un navigateur
    const sdom={els:{},byId(id){ return this.els[id]||(this.els[id]={id,hidden:true,_t:'',_h:'',
      get textContent(){ return this._t; }, set textContent(v){ this._t=String(v); this._h=String(v).replace(/&/g,'&amp;').replace(/</g,'&lt;'); },
      get innerHTML(){ return this._h; }, set innerHTML(v){ this._h=String(v); this._t=String(v).replace(/<[^>]*>/g,''); }}); }};
    const shk={calls:[],resp:null,defer:null};
    const ls=new Function('sdom','hooks',`
      const document={getElementById:id=>sdom.byId(id)};
      ${grabLine('SPINNER')}
      const apiCall=async(m,p,q)=>{ hooks.calls.push([m,p,JSON.stringify(q)]); const d=hooks.defer; if(d){ hooks.defer=null; return await d; } return hooks.resp; };
${grab('escapeHtml')}
${grab('escapeAttr')}
${grab('respError')}
${grab('_fmtBytes')}
${grab('storageSpaceHtml')}
${grab('depotLinkHtml')}
${grab('depotKeysByNick')}
${grab('storageHtml')}
      const syncDepotLinks=()=>{ sdom.synced=(sdom.synced||0)+1; }; let storageRepoKeys={}; sdom.keys=()=>storageRepoKeys;
      let storageLoadSeq=0;
async ${grab('loadStorage')}
      return loadStorage;`)(sdom,shk);
    const st=()=>[sdom.byId('storageCard').hidden,sdom.byId('storageError').textContent,sdom.byId('storageList').innerHTML];
    shk.resp={httpStatus:200,exitcode:0,stderr:'',stdout:JSON.stringify(D)}; await ls();
    const a=st();
    eq('loadStorage : GET /storage sans paramètre ; bloc affiché, tableau rendu, aucune erreur',
       [shk.calls,a[0],a[1],a[2]===sh(D)],[[['GET','/storage','{}']],false,'',true]);
    shk.resp={httpStatus:400,exitcode:1,stderr:'',stdout:JSON.stringify(D)}; await ls();
    eq('loadStorage : code 1 (nick en erreur, HTTP 400) -> vue affichée avec ses erreurs',[st()[0],st()[1],st()[2]===sh(D)],[false,'',true]);
    shk.resp={httpStatus:404,detail:'Not Found'}; await ls();
    eq('loadStorage : serveur sans /storage (404 de route) -> bloc masqué',[st()[0],st()[2]],[true,'']);
    shk.resp={httpStatus:404,detail:'Nick inconnu : web:x'}; await ls();
    eq('loadStorage : autre 404 (detail du serveur) -> erreur dite, bloc affiché',[st()[0],st()[1],st()[2]],[false,'Erreur : Nick inconnu : web:x','']);
    shk.resp={httpStatus:403,detail:DETAIL403}; await ls();
    eq('loadStorage : 403 -> « Erreur : <detail> », liste vide',[st()[1],st()[2]],['Erreur : '+DETAIL403,'']);
    shk.resp={httpStatus:200,exitcode:0,stderr:'',stdout:'pas du json'}; await ls();
    eq('loadStorage : stdout illisible -> erreur, jamais « undefined »',[/^Erreur : /.test(st()[1]),/undefined/.test(st()[1]),st()[2]],[true,false,'']);
    // réponse d'un chargement dépassé par un plus récent : ignorée
    let release; shk.defer=new Promise(r=>{ release=r; });
    const p1=ls(); shk.resp={httpStatus:200,exitcode:0,stderr:'',stdout:JSON.stringify({storages:[],errors:{}})}; await ls();
    release({httpStatus:200,exitcode:0,stderr:'',stdout:JSON.stringify(D)}); await p1;
    eq('loadStorage : réponse d\'un chargement dépassé ignorée (le plus récent reste affiché)',st()[2],'<p class="hint">Aucun dépôt.</p>');
    const c87=await runList(src,cFix);
    eq('loadMachines lance loadStorage une fois par chargement de la liste',c87.h.storage,1);
  }catch(e){ eq('Stockages (story 87a) : rendu sans exception',String(e&&e.stack||e),''); }
  // UI 1.29.0 (story 104) : page de garde rapide — un seul /access et un seul /report bloquants par chargement, aucun appel par carte,
  // cartes dessinées dès /access (« ⏳ » en guise de ligne), lignes remplies à la réponse de /report ; connexion validée par /access.
  try{
    const acc4={groups_auth_enabled:false,nicks:{'srv-b':{level:'admin',db_plain:['diff.db']},'srv-a':{level:'admin',bkp_running:{started_at:'x'}},'srv-c':{level:'admin'}}};
    const b4={access:acc4,all:['srv-a','srv-b','srv-c'],err:['srv-b'],ls:{getItem:()=>'[]',setItem(){}}};
    const pend=h=>(h.match(/class="card-row-pending"/g)||[]).length, rows=h=>(h.match(/<td>2026-10-20 02:00<\/td>/g)||[]).length;
    // chargement sans /access du chargement en cours (Rafraîchir, ← Serveurs, fin de ▶ Backup) : /access relu une fois
    const r1=await runList(src,b4);
    eq('chargement : un /access, un /frontpage, un /storage, aucun appel par carte',[r1.h.fetched,r1.h.paths,r1.h.storage,r1.h.hist],[1,['/frontpage'],1,[]]);
    eq('liste finale : trois lignes remplies, plus de « ⏳ », erreur marquée, aucun bloc « 10 dernières sauvegardes »',
       [rows(r1.list),pend(r1.list),/<h3 class="nick-err">srv-b/.test(r1.list),/jump-err" data-nick="srv-b"/.test(r1.jump),/10 dernières|history-panel/.test(r1.list)],[3,0,true,true,false]);
    // /access du même chargement fourni (seed) : jamais relu
    const r2=await runList(src,{...b4,noLoad:true}); r2.ui.setAccess(acc4); await r2.ui.loadMachines(acc4);
    eq('chargement avec le /access du même chargement : aucun /access de plus, un /frontpage',[r2.h.fetched||0,r2.h.paths,r2.h.storage],[0,['/frontpage'],1]);
    // enchaînement réel applyRoute -> showMachines -> loadMachines
    const r3=await runList(src,{...b4,noLoad:true});
    await r3.ui.applyRoute();   // ouverture / F5 : droits inconnus
    eq('ouverture de la page (F5) : UN /access (celui d\'applyRoute, réutilisé), un /frontpage, un /storage, aucun appel par carte',
       [r3.h.fetched,r3.h.paths,r3.h.storage,r3.h.hist,r3.h.views],[1,['/frontpage'],1,[],['view-machines']]);
    const f0=r3.h.fetched; await r3.ui.applyRoute(acc4);   // connexion : /access lu par doLogin, transmis
    eq('connexion : le /access de doLogin est réutilisé (aucun /access de plus), un /frontpage',[r3.h.fetched-f0,r3.h.paths.length],[0,2]);
    r3.ui.setAccess(acc4); const f1=r3.h.fetched; await r3.ui.applyRoute();   // Précédent/Suivant : droits connus
    eq('Précédent/Suivant, droits connus : un seul /access (celui de la liste)',r3.h.fetched-f1,1);
    const f2=r3.h.fetched; await r3.ui.loadMachines(); await r3.ui.loadMachines();
    eq('bouton « Rafraîchir » : /access, /report et /storage rejoués à chaque clic',[r3.h.fetched-f2,r3.h.storage,r3.h.paths.length],[2,5,5]);
    eq('boutons Rafraîchir et Serveurs : appel sans argument (jamais le /access d\'un autre chargement)',
       [/<button class="secondary" onclick="loadMachines\(\)">Rafraîchir<\/button>/.test(src),/id="serversBtn" hidden onclick="showMachines\(\)"/.test(src)],[true,true]);
    // cartes avant /report : /report retenu
    let release; const gate=new Promise(r=>{ release=r; });
    const r4=await runList(src,{...b4,noLoad:true,gate}); const p4=r4.ui.loadMachines();
    await new Promise(r=>setTimeout(r,0));
    const early=r4.h.dom.byId('machinesList').innerHTML, earlyJump=r4.h.dom.byId('machinesJump').innerHTML;
    eq('cartes dessinées dès /access, avant la réponse de /report : trois cartes « ⏳ » sans ligne, badges de /access (Bkp en cours, base non chiffrée), liens rapides, sonde lancée',
       [pend(early),rows(early),early.includes('⏳ Bkp en cours'),early.includes('🔓 base non chiffrée'),/nick-err/.test(early),(earlyJump.match(/class="jump-link"/g)||[]).length,
        Object.keys(r4.ui.cards()).join(),r4.h.probes,r4.h.sent],[3,0,true,true,false,3,'srv-a,srv-b,srv-c',1,[undefined]]);
    release(); await p4;
    eq('réponse de /report : lignes remplies (mêmes cartes), badges et erreur `***` ajoutés, sonde pas relancée, liste identique à un chargement sans attente',
       [pend(r4.h.dom.byId('machinesList').innerHTML),rows(r4.h.dom.byId('machinesList').innerHTML),r4.h.dom.byId('machinesList').innerHTML===r1.list,
        r4.h.dom.byId('machinesJump').innerHTML===r1.jump,r4.h.probes],[0,3,true,true,1]);
    // mode dossier : même chose par groupe, un nick sans droit jamais dessiné
    const gAcc={groups_auth_enabled:true,rc_order:['web','mail'],nicks:{'web:db':{level:'read'},'mail:imap':{level:'read'},'secret:y':{level:'none'}}};
    let rel2; const gate2=new Promise(r=>{ rel2=r; });
    const r5=await runList(src,{access:gAcc,all:[],err:[],ls:{getItem:()=>'[]',setItem(){}},noLoad:true,gate:gate2}); const p5=r5.ui.loadMachines();
    await new Promise(r=>setTimeout(r,0));
    const e5=r5.h.dom.byId('machinesList').innerHTML;
    eq('mode dossier : groupes et cartes « ⏳ » dessinés dès /access, nick sans droit absent, /frontpage demandé sans nick (le serveur filtre)',
       [(e5.match(/class="rc-group" data-prefix="([^"]*)"/g)||[]).join(),pend(e5),/secret/.test(e5+r5.h.dom.byId('machinesJump').innerHTML),r5.h.sent],
       [['class="rc-group" data-prefix="web"','class="rc-group" data-prefix="mail"'].join(),2,false,[undefined]]);
    rel2(); await p5;
    eq('mode dossier : lignes remplies à la réponse',[pend(r5.h.dom.byId('machinesList').innerHTML),rows(r5.h.dom.byId('machinesList').innerHTML)],[0,2]);
    // /report ne rend pas les mêmes nicks que /access : la liste de Report fait foi (comme avant)
    const r6=await runList(src,{...b4,all:['srv-a','srv-b','srv-d']});
    eq('nicks de /report différents de ceux de /access : liste de /report, aucune carte « ⏳ » restante',
       [Object.keys(r6.ui.cards()).join(),pend(r6.list),rows(r6.list),/srv-c/.test(r6.list+r6.jump)],['srv-a,srv-b,srv-d',0,3,false]);
    // /report en erreur : message, plus de carte « ⏳ » ni de lien rapide laissés sans réponse ; code inchangé (Erreur : stderr)
    const r7=await runList(src,{...b4,resp:{httpStatus:500,stdout:'',stderr:'boom'}});
    eq('/report en erreur : « Erreur : boom », liste, barre de liens et cartes vidées (aucune carte « ⏳ » orpheline)',
       [r7.h.dom.byId('machinesError').textContent,r7.list,r7.jump,Object.keys(r7.ui.cards()).length],['Erreur : boom','','',0]);
    const r8=await runList(src,{...b4,resp:{httpStatus:200,exitcode:0,stderr:'',stdout:'pas du json'}});
    eq('/report illisible : message, liste, barre de liens et cartes vidées (cartes « ⏳ » dessinées avant)',
       [/^Réponse \/frontpage illisible$/.test(r8.h.dom.byId('machinesError').textContent),r8.list,r8.jump,Object.keys(r8.ui.cards()).length,r8.h.dom.byId('machinesList').attrs['aria-busy']],[true,'','',0,undefined]);
    const r8b=await runList(src,{...b4,resp:{httpStatus:200,exitcode:0,stderr:'',stdout:JSON.stringify({summary:{Totaux:{}}})}});
    eq('/report sans aucun serveur : « Aucun serveur déclaré… », barre de liens et cartes « ⏳ » dessinées avant vidées',
       [/Aucun serveur déclaré/.test(r8b.list),pend(r8b.list),r8b.jump,Object.keys(r8b.ui.cards()).length],[true,0,'',0]);
    // /access indisponible (null) : pas de cartes avant /report, liste dessinée à sa réponse (comme avant)
    const r9=await runList(src,{...b4,access:null});
    eq('/access indisponible : liste dessinée à la réponse de /frontpage, un seul appel',[rows(r9.list),r9.h.paths,pend(r9.list)],[3,['/frontpage'],0]);
    // ── Revue 1 de la story 104 ─────────────────────────────────────────────────────────────────────────────────────────────────
    const tick=()=>new Promise(r=>setTimeout(r,0));
    // row 1 (B-1, E-1) : la réponse de /report remplit les cartes SUR PLACE — même objet carte, bouton « Lancement… » gardé, groupe
    // déplié par un lien rapide gardé ; badge « depuis », nick-err et lien rapide d'erreur ajoutés quand même
    let relA; const gateA=new Promise(r=>{ relA=r; });
    const rA=await runList(src,{...b4,noLoad:true,gate:gateA}); const pA=rA.ui.loadMachines(); await tick();
    const cardA0=rA.ui.cards()['srv-a'], cardB0=rA.ui.cards()['srv-b'], btnA0=cardA0.bkp;
    btnA0.textContent='Lancement…'; btnA0.disabled=true;   // ▶ Backup confirmé et en cours (runBackupNow)
    relA(); await pA;
    eq('/report, mêmes nicks : cartes remplies SUR PLACE — mêmes objets carte, bouton « Lancement… » désactivé gardé (pas de second ▶ Backup), titre et lien rapide en erreur mis à jour',
       [rA.ui.cards()['srv-a']===cardA0,rA.ui.cards()['srv-b']===cardB0,cardA0.bkp===btnA0,btnA0.textContent,btnA0.disabled,
        /<h3 class="nick-err">srv-b/.test(cardB0.html),/<h3>srv-a/.test(cardA0.html),/badge ok">3.00 h/.test(cardA0.html),/badge err">60.00 h/.test(cardB0.html),
        rA.h.dom.byId('machinesList').innerHTML===r1.list,/jump-err" data-nick="srv-b"/.test(rA.h.dom.byId('machinesJump').innerHTML)],
       [true,true,true,'Lancement…',true,true,true,true,true,true,true]);
    // mode dossier, groupe replié (mémoire) déplié à l'écran par un lien rapide pendant l'attente : toujours déplié, même objet groupe, ⚠ du groupe replié à jour
    const dA={groups_auth_enabled:true,rc_order:['web','mail'],nicks:{'web:db':{level:'read'},'mail:imap':{level:'read'},'mail:db':{level:'read'}}};
    const lsMail={getItem:()=>'["mail"]',setItem(){}};
    let relG; const gateG=new Promise(r=>{ relG=r; });
    const rG=await runList(src,{access:dA,all:[],err:['mail:db'],ls:lsMail,noLoad:true,gate:gateG}); const pG=rG.ui.loadMachines(); await tick();
    const gMail0=rG.h.dom.byId('machinesList').groups.find(g=>g.dataset.prefix==='mail'), hid0=gMail0.body.hidden;
    rG.ui.fn('onMachinesJumpClick')({target:{closest:sel=>sel==='.jump-link'?{dataset:{nick:'mail:imap'}}:null},preventDefault(){}});
    const opened0=gMail0.body.hidden; relG(); await pG;
    const gMail1=rG.h.dom.byId('machinesList').groups.find(g=>g.dataset.prefix==='mail');
    // ⚠ du groupe : masqué tant que le groupe est déplié (ici) ; son affichage groupe replié + erreur remplie sur place : test « rechargement : mail replié … » (d2)
    eq('/report, mêmes nicks, mode dossier : groupe replié déplié par un lien rapide pendant l\'attente reste déplié (même objet), titre en erreur mis à jour, ⚠ du groupe masqué (déplié)',
       [hid0,opened0,gMail1===gMail0,gMail0.body.hidden,gMail0.err.hidden,/<h3 class="nick-err"><span title="mail:db">/.test(gMail0.cards.map(c=>c.html).join(''))],
       [true,false,true,false,true,true]);
    // nicks différents : redessin complet, mais « Lancement… » et groupe déplié conservés sur la nouvelle liste
    let relD; const gateD=new Promise(r=>{ relD=r; });
    const rD=await runList(src,{...b4,all:['srv-a','srv-b','srv-d'],noLoad:true,gate:gateD}); const pD=rD.ui.loadMachines(); await tick();
    const oldA=rD.ui.cards()['srv-a'].bkp; oldA.textContent='Lancement…'; oldA.disabled=true; relD(); await pD;
    const newA=rD.ui.cards()['srv-a'].bkp;
    eq('/report, nicks différents : liste de /report redessinée, mais le lancement en cours (« Lancement… », désactivé) est conservé sur la nouvelle carte',
       [newA!==oldA,newA.textContent,newA.disabled,rD.ui.cards()['srv-b'].bkp.textContent,Object.keys(rD.ui.cards()).join()],[true,'Lancement…',true,'▶ Backup','srv-a,srv-b,srv-d']);
    let relE; const gateE=new Promise(r=>{ relE=r; });
    const rE=await runList(src,{access:dA,all:[],err:[],ls:lsMail,noLoad:true,gate:gateE,respFn:()=>({httpStatus:200,exitcode:0,stderr:'',stdout:summaryOf(['web:db','mail:imap','zz:x'],[])})});
    const pE=rE.ui.loadMachines(); await tick();
    rE.ui.fn('onMachinesJumpClick')({target:{closest:sel=>sel==='.jump-link'?{dataset:{nick:'mail:imap'}}:null},preventDefault(){}});
    relE(); await pE;
    const gm=rE.h.dom.byId('machinesList').groups.find(g=>g.dataset.prefix==='mail');
    eq('/report, nicks différents, mode dossier : groupe déplié par un lien rapide conservé après le redessin',[gm.body.hidden,rE.h.dom.byId('machinesList').groups.map(g=>g.dataset.prefix).join()],[false,'web,mail,zz']);

    // row 2 (B-2, V-3, E-2) : /access en échec (null) lu UNE fois par chargement, jamais relu ; son message reste affiché
    const MSG='Erreur : GROUPS_PATHS ambigu — droits/périmètre indisponibles (configuration serveur invalide ?).';
    const f5=await runList(src,{...b4,access:null,accessErr:MSG,noLoad:true}); await f5.ui.applyRoute();
    eq('ouverture (F5) avec /access en échec : UN /access (pas deux), /frontpage demandé, message « droits/périmètre indisponibles » gardé, liste dessinée',
       [f5.h.fetched,f5.h.paths,f5.h.dom.byId('machinesError').textContent,rows(f5.h.dom.byId('machinesList').innerHTML)],[1,['/frontpage'],MSG,3]);
    const lg=await runList(src,{...b4,access:null,accessErr:MSG,noLoad:true}); lg.ui.setAccessError(MSG); await lg.ui.applyRoute(null);   // doLogin a déjà essayé (null), et posé son message
    eq('connexion avec /access en échec (doLogin a rendu null) : aucun /access de plus ; message gardé',[lg.h.fetched||0,lg.h.dom.byId('machinesError').textContent],[0,MSG]);
    const dl=await runList(src,{...b4,access:null,accessErr:MSG,noLoad:true}); dl.ui.setLocation('/serveur/zz'); dl.ui.setAccessError(MSG); await dl.ui.applyRoute(null);
    eq('connexion sur un lien profond avec /access en échec : aucun /access de plus (nickAccessible ne relit pas), page du serveur ouverte (l\'API tranche)',
       [dl.h.fetched||0,dl.h.opened,dl.h.paths],[0,['zz'],[]]);
    const dl2=await runList(src,{...b4,access:null,accessErr:MSG,noLoad:true}); dl2.ui.setLocation('/serveur/zz'); await dl2.ui.applyRoute();
    eq('F5 sur un lien profond avec /access en échec : UN /access au total',[dl2.h.fetched,dl2.h.opened],[1,['zz']]);

    // row 9 (V-4) : liens profonds sur la vraie applyRoute
    const dp=await runList(src,{...b4,noLoad:true}); dp.ui.setLocation('/serveur/srv-a'); await dp.ui.applyRoute();
    eq('lien profond /serveur/srv-a (F5) : un seul /access, la page du serveur s\'ouvre, aucun /report de liste ni /storage',[dp.h.fetched,dp.h.opened,dp.h.paths,dp.h.storage||0,dp.h.views],[1,['srv-a'],[],0,[]]);
    const dr=await runList(src,{...b4,noLoad:true}); dr.ui.setLocation('/serveur/inconnu'); await dr.ui.applyRoute();
    eq('lien profond vers un serveur inconnu ou sans droit : liste affichée, message « Serveur inconnu ou inaccessible avec vos droits : … » gardé jusqu\'au bout, un seul /access, rien ouvert',
       [dr.h.dom.byId('machinesError').textContent,dr.h.fetched,dr.h.opened,dr.h.views,rows(dr.h.dom.byId('machinesList').innerHTML)],
       ['Serveur inconnu ou inaccessible avec vos droits : inconnu',1,[],['view-machines'],3]);
    const dq=await runList(src,{...b4,noLoad:true}); dq.ui.setLocation('/serveur/srv-a'); dq.ui.setAccess(acc4); await dq.ui.applyRoute(acc4);
    eq('lien profond à la connexion (/access de doLogin transmis) : aucun /access de plus, page du serveur ouverte',[dq.h.fetched||0,dq.h.opened],[0,['srv-a']]);

    // row 3 (B-3) : rien de la session ou du chargement précédent pendant l'attente de /access
    const sA=await runList(src,b4); sA.h.access=null; let relS; sA.h.gate=new Promise(r=>{ relS=r; }); sA.h.accessErr='';
    const pS=sA.ui.loadMachines(); await tick();
    eq('début de chargement sans /access : barre de liens et cartes du chargement précédent vidées (liste = « Chargement… »)',
       [sA.h.dom.byId('machinesJump').innerHTML,Object.keys(sA.ui.cards()).length,pend(sA.h.dom.byId('machinesList').innerHTML)],['',0,0]); relS(); await pS;

    // row 4 (B-4) : aria-busy pendant l'attente (retiré à la fin, aussi sur erreur), emoji ⏳ masqué aux lecteurs d'écran
    let relB; const gateB=new Promise(r=>{ relB=r; });
    const rB=await runList(src,{...b4,noLoad:true,gate:gateB}); const pB=rB.ui.loadMachines(); await tick();
    const lstB=rB.h.dom.byId('machinesList'), busyDuring=lstB.attrs['aria-busy'], pendHtml=lstB.innerHTML;
    relB(); await pB;
    const rBe=await runList(src,{...b4,resp:{httpStatus:500,stdout:'',stderr:'boom'}});
    eq('aria-busy="true" sur la liste pendant l\'attente, retiré après la réponse (et sur erreur) ; ⏳ de la ligne en attente masqué (aria-hidden)',
       [busyDuring,lstB.attrs['aria-busy'],rBe.h.dom.byId('machinesList').attrs['aria-busy'],/<span aria-hidden="true">⏳<\/span> état en cours/.test(pendHtml)],['true',undefined,undefined,true]);

    // row 5 (E-3) : fin de Bkp vue par pollAccess pendant le chargement : rechargée APRÈS la mise à jour finale, la ligne fraîche l'emporte
    let relR; const gateR=new Promise(r=>{ relR=r; });
    const fresh=p=>(!p.nick||p.nick==='ALL')?{httpStatus:200,exitcode:0,stderr:'',stdout:summaryOf(['srv-a','srv-b','srv-c'],['srv-b'])}
      :{httpStatus:200,exitcode:0,stderr:'',stdout:JSON.stringify({summary:{[p.nick]:{nom:p.nick,'date derniere':'2026-10-21 03:33',depuis:'0.10 h',duree:'0:02:00',taille:'1 GB',recuperable:'—',reste:'9 GB',modifications:'0%nb / 0 B'}}})};
    const rR=await runList(src,{...b4,noLoad:true,gate:gateR,respFn:fresh}); const pR=rR.ui.loadMachines(); await tick();
    rR.ui.requestCardReload('srv-a');   // pollAccess : fin de Bkp de srv-a, /report ALL encore en vol
    const sentDuring=rR.h.sent.slice();
    relR(); await pR; await tick(); await tick();
    eq('fin de Bkp pendant le chargement : pas de rechargement avant la réponse de /report ; après la mise à jour finale la carte est rechargée (ligne fraîche gardée, autres lignes de /report)',
       [sentDuring,rR.h.sent,/2026-10-21 03:33/.test(rR.ui.cards()['srv-a'].html),/2026-10-20 02:00/.test(rR.ui.cards()['srv-c'].html)],[[undefined],[undefined,'srv-a'],true,true]);
    const rR2=await runList(src,{...b4,respFn:fresh}); rR2.ui.requestCardReload('srv-c'); await tick();
    eq('fin de Bkp hors chargement : carte rechargée aussitôt',rR2.h.sent,[undefined,'srv-c']);

    // rows 6 -> 13 (E-4, revue 2 R2-1) : message seulement pour un VRAI rapport partiel — nicks lisibles de /access absents du résumé, lignes
    // [ERREUR] du stderr ; jamais les [WARN] ni les lignes d'état, même avec un code 1 ou 2 (nick en retard, sans archive, stockage plein…)
    const sum3=summaryOf(['srv-a','srv-b','srv-c'],['srv-b']);
    const okErr=async(code,stderr,extra)=>{ const r=await runList(src,{...b4,resp:{httpStatus:code===1?400:200,exitcode:code,stderr,stdout:sum3},...(extra||{})}); return [rows(r.list),r.h.dom.byId('machinesError').textContent]; };
    eq('code 1 + « Bkp en cours depuis … » dans stderr (ordinaire) : liste dessinée, AUCUN message',
       await okErr(1,'  srv-a : Bkp en cours depuis 10:02 (0h12min) — rapport tiré de la base, borg non interrogé\n'),[3,'']);
    eq('code 1 + [WARN] base non chiffrée dans stderr (ordinaire) : AUCUN message',
       await okErr(1,"[WARN] srv-b: base non chiffrée alors que DB_ENCRYPT est actif — lancer 'borgHelper -c DbEncrypt -n srv-b'\n"),[3,'']);
    eq('code 2 + [WARN] rc accessible au groupe/autres, migration en attente : AUCUN message',
       await okErr(2,'[WARN] /etc/x/rc est accessible au groupe/autres\n[WARN] srv-a: mesures d\'avant 1.0.139 pas encore migrées\n'),[3,'']);
    eq('code 1 sans stderr (un nick en erreur `***`) : AUCUN message',await okErr(1,''),[3,'']);
    // /access connaît un nick que le résumé ne porte pas : « Serveurs absents du rapport »
    const rM=await runList(src,{...b4,resp:{httpStatus:200,exitcode:0,stderr:'',stdout:summaryOf(['srv-a'],[])}});
    eq('nicks lisibles de /access absents du résumé de /report : liste dessinée (ceux du rapport) + « Serveurs absents du rapport : srv-b, srv-c »',
       [Object.keys(rM.ui.cards()).join(),rM.h.dom.byId('machinesError').textContent],['srv-a','Serveurs absents du rapport : srv-b, srv-c']);
    // délai réel d'un rc en mode dossier (borgHelperWWW _exec_dir/_merge_parts : code 124, « ── mail ── » puis la ligne [ERREUR])
    const TO='[ERREUR] Commande report : timeout après 600s sur ce rc — arrêtée ; rc non lancés : zz';
    const rT=await runList(src,{access:dA,all:[],err:[],ls:lsMail,resp:{httpStatus:200,exitcode:124,stderr:'── mail ──\n'+TO+'\n',stdout:summaryOf(['web:db'],[])}});
    eq('mode dossier, délai du rc « mail » (code 124, « ── mail ── », [ERREUR] … timeout) : liste du rc fait dessinée + nicks absents ET ligne [ERREUR] affichés, sans l\'en-tête',
       [Object.keys(rT.ui.cards()).join(),rT.h.dom.byId('machinesError').textContent],['web:db','Serveurs absents du rapport : mail:db, mail:imap\n'+TO]);
    // row 14 (R2-2) : ajouté à la suite des messages déjà posés, jamais en remplacement
    const dr2=await runList(src,{...b4,noLoad:true,resp:{httpStatus:200,exitcode:0,stderr:'',stdout:summaryOf(['srv-a','srv-b'],[])}}); dr2.ui.setLocation('/serveur/inconnu'); await dr2.ui.applyRoute();
    eq('lien refusé + rapport partiel : « Serveur inconnu ou inaccessible… » puis « Serveurs absents du rapport » (une ligne de plus)',
       dr2.h.dom.byId('machinesError').textContent,'Serveur inconnu ou inaccessible avec vos droits : inconnu\nServeurs absents du rapport : srv-c');
    const dr3=await runList(src,{...b4,access:null,accessErr:MSG,noLoad:true,resp:{httpStatus:200,exitcode:124,stderr:'── mail ──\n'+TO+'\n',stdout:sum3}}); await dr3.ui.applyRoute();
    eq('/access indisponible + ligne [ERREUR] du rapport : « droits/périmètre indisponibles » puis la ligne [ERREUR] (jamais remplacé)',
       dr3.h.dom.byId('machinesError').textContent,MSG+'\n'+TO);
    eq('page : le conteneur des messages garde les lignes (white-space: pre-line)',/#machinesError\{white-space:pre-line\}/.test(src),true);
    // fin de Bkp : la carte est rechargée sans historique (voir plus haut) ; page serveur et Historique complet inchangés
    eq('plus de loadHistoryInline ni de bloc historique sur la carte ; boutons « 📜 Historique complet » et « Ouvrir → » gardés',
       [src.includes('loadHistoryInline'),/history-panel/.test(src),/class="secondary history-btn"[^>]*>📜 Historique complet</.test(src),/class="open-machine-btn"/.test(src)],[false,false,true,true]);
    // connexion par /access (vraies doLogin, loadMyAccess, apiCall, logout ; fetch simulé)
    const mkLogin=()=>{
      const env={ss:{},els:{},fetched:[],routed:[],views:[],script:null};
      const f=new Function('env',`
        const API_PREFIX='/api', location={origin:'http://x'}; ${grabLine('SS_KEY')} ${grabLine('SS_PASS')}
        const sessionStorage={getItem:k=>(k in env.ss)?env.ss[k]:null,setItem:(k,v)=>{ env.ss[k]=v; },removeItem:k=>{ delete env.ss[k]; }};
        const document={getElementById:id=>env.els[id]||(env.els[id]={textContent:'',value:id==='apiKeyInput'?env.typed:'',disabled:false,hidden:false})};
        let myAccess=null, http10=false, accessError='', machineCardsByNick={a:1}; const applyBadges=()=>{}, renderCleanupNotice=()=>{}, showView=v=>{ env.views.push(v); };
        const applyRoute=a=>{ env.routed.push(a); }, getPassphrase=()=>'', stopFrontPoll=()=>{ env.stopped=(env.stopped||0)+1; };   // UI 1.30.0 : logout arrête la relecture des cartes
        const fetch=async u=>{ const x=new URL(u); env.fetched.push(x.pathname+x.search); const r=env.script(x.pathname); if(r.throws) throw new Error(r.throws); return {status:r.status,json:async()=>r.body}; };
        ${grab('getApiKey')}
        ${grab('setApiKey')}
        ${grab('clearApiKey')}
        ${grab('respError')}
        ${grab('logout')}
        async ${grab('apiCall')}
        async ${grab('loadMyAccess')}
        async ${grab('doLogin')}
        return {doLogin,get access(){ return myAccess; },cardsCount:()=>Object.keys(machineCardsByNick).length};`)(env);
      return {env,ui:f};
    };
    const L1=mkLogin(); L1.env.typed=' mauvaise '; L1.env.script=()=>({status:401,body:{detail:'x'}});
    L1.env.els.machinesJump={innerHTML:'<a>nick-de-A</a>'}; L1.env.els.machinesList={innerHTML:'<div>carte de A</div>'};
    await L1.ui.doLogin();
    eq('déconnexion (401) : liste des serveurs, barre de liens et cartes de la session précédente vidées (rien pour la connexion suivante)',
       [L1.env.els.machinesList.innerHTML,L1.env.els.machinesJump.innerHTML,L1.ui.cardsCount()],['','',0]);
    eq('connexion, clé refusée (401 de /access) : « Clé API invalide. », clé oubliée, un seul appel (/access), aucun /report, page non ouverte',
       [L1.env.els.loginError.textContent,L1.env.ss.bhww_apikey,L1.env.fetched,L1.env.routed,L1.env.els.loginBtn.disabled],['Clé API invalide.',undefined,['/api/access'],[],false]);
    const L2=mkLogin(); L2.env.typed='bonne'; const ACC={groups_auth_enabled:false,nicks:{n:{level:'admin'}},borg_cleanup:null};
    L2.env.script=()=>({status:200,body:ACC});
    await L2.ui.doLogin();
    eq('connexion, clé acceptée : un seul appel (/access), clé gardée, page ouverte aussitôt avec ce /access (applyRoute), aucune erreur',
       [L2.env.fetched,L2.env.ss.bhww_apikey,L2.env.routed.length,L2.env.routed[0]&&L2.env.routed[0].nicks.n.level,L2.ui.access&&Object.keys(L2.ui.access.nicks),L2.env.els.loginError.textContent],
       [['/api/access'],'bonne',1,'admin',['n'],'']);
    const L3=mkLogin(); L3.env.typed='k'; L3.env.script=()=>({throws:'réseau coupé'});
    await L3.ui.doLogin();
    eq('connexion, erreur réseau : message de la requête, clé oubliée, page non ouverte',
       [L3.env.els.loginError.textContent,L3.env.ss.bhww_apikey,L3.env.routed.length],['Requête impossible : réseau coupé',undefined,0]);
    const L4=mkLogin(); L4.env.typed='k'; L4.env.script=()=>({status:500,body:{detail:'GROUPS_PATHS ambigu'}});
    await L4.ui.doLogin();
    eq('connexion, erreur serveur (500) : comme avant, page ouverte (applyRoute appelé avec null : « lu en vain »), clé gardée, message « droits/périmètre indisponibles » posé, un seul appel',
       [L4.env.routed.length,L4.env.routed[0],L4.env.ss.bhww_apikey,L4.env.els.loginError.textContent,L4.env.els.machinesError.textContent,L4.env.fetched],
       [1,null,'k','','Erreur : GROUPS_PATHS ambigu — droits/périmètre indisponibles (configuration serveur invalide ?).',['/api/access']]);
    const L5=mkLogin(); L5.env.typed=''; L5.env.script=()=>({status:200,body:ACC}); await L5.ui.doLogin();
    eq('connexion sans clé : « Clé requise. », aucun appel',[L5.env.els.loginError.textContent,L5.env.fetched],['Clé requise.',[]]);
  }catch(e){ eq('page de garde rapide (story 104) : rendu sans exception',String(e&&e.stack||e),''); }
  // UI 1.30.0 (borgHelperWWW 1.37.0, story 104d) : la liste lit GET /frontpage (facettes) — carte `stale` : ligne PRÉCÉDENTE gardée et marquée « ⏳ »
  // (jamais une ligne périmée sans marque), `pending` : « ⏳ » sans ligne ; relecture toutes les 2 s tant qu'une carte n'est pas ok, au plus 60 s
  // (horloge SIMULÉE : aucun délai réel), puis message et bouton Rafraîchir ; Rafraîchir relit ; autre page, nouveau chargement, déconnexion : arrêt.
  try{
    const acc4={groups_auth_enabled:false,nicks:{'srv-a':{level:'admin'},'srv-b':{level:'admin'},'srv-c':{level:'admin'}}};
    const b4={access:acc4,all:['srv-a','srv-b','srv-c'],err:['srv-b'],ls:{getItem:()=>'[]',setItem(){}}};
    const marks=h=>(h.match(/class="stale-mark"/g)||[]).length, stale=h=>(h.match(/<tr class="card-row-stale">/g)||[]).length, pendN=h=>(h.match(/class="card-row-pending"/g)||[]).length;
    const rowsN=h=>(h.match(/<td>(?:<span class="stale-mark"[^>]*>⏳<\/span> )?2026-10-20 02:00<\/td>/g)||[]).length;
    const hint=r=>{ const e=r.h.dom.byId('machinesPending'); return [e.textContent,e.hidden]; };
    const ref=await runList(src,b4);   // chargement direct : tout ok
    eq('liste ok : trois lignes, aucune marque « ⏳ », aucune relecture programmée',[rowsN(ref.list),marks(ref.list),stale(ref.list),pendN(ref.list),ref.h.clock.timers.size,ref.ui.poll()],[3,0,0,0,0,null]);
    // 1. états servis
    const s1=await runList(src,{...b4,states:{'srv-a':'stale','srv-b':'pending'}});
    eq('états servis : stale = ligne précédente gardée avec « ⏳ » (info-bulle, aria), pending = « ⏳ » sans ligne, ok sans marque',
       [stale(s1.list),marks(s1.list),pendN(s1.list),rowsN(s1.list),/<span class="stale-mark" role="img" aria-label="mise à jour en cours" title="[^"]+">⏳<\/span> 2026-10-20 02:00/.test(s1.list)],[1,1,1,2,true]);
    eq('relecture programmée : une minuterie de 2 s, ces deux nicks',[s1.h.clock.timers.size,[...s1.ui.poll().nicks].sort(),[...s1.h.clock.timers.values()].map(t=>t.at-s1.h.clock.now)],[1,['srv-a','srv-b'],[2000]]);
    // 2. relecture : seulement les nicks pas ok, toutes les 2 s, jusqu'à ok ; ligne finale == chargement direct
    const n0=s1.h.sent.length; s1.h.states['srv-a']='ok';
    await s1.h.clock.advance(1999); const early=s1.h.sent.length;
    await s1.h.clock.advance(1);
    eq('à 2 s : un seul appel, ces deux nicks seulement ; srv-a ok : « ⏳ » retiré, ligne gardée ; srv-b encore sans ligne',
       [early-n0,s1.h.sent.slice(n0),marks(s1.ui.cards()['srv-a'].html),stale(s1.ui.cards()['srv-a'].html),pendN(s1.ui.cards()['srv-b'].html),[...s1.ui.poll().nicks]],
       [0,['srv-a,srv-b'],0,0,1,['srv-b']]);
    await s1.h.clock.advance(2000);
    eq('à 4 s : srv-b seul relu',s1.h.sent.slice(n0),['srv-a,srv-b','srv-b']);
    s1.h.states['srv-b']='ok'; await s1.h.clock.advance(2000);
    eq('srv-b ok : ligne et erreur `***` en place, relecture terminée (plus de minuterie), liste et barre de liens identiques à un chargement direct, aucun message',
       [s1.h.sent.slice(n0),s1.ui.poll(),s1.h.clock.timers.size,s1.h.dom.byId('machinesList').innerHTML===ref.list,s1.h.dom.byId('machinesJump').innerHTML===ref.jump,hint(s1)],
       [['srv-a,srv-b','srv-b','srv-b'],null,0,true,true,['',true]]);
    // 3. au plus 60 s, puis message ; plus aucun appel ; Rafraîchir relit et reprend
    const s2=await runList(src,{...b4,states:{'srv-c':'pending'}});
    await s2.h.clock.advance(59999); const at59=s2.h.sent.length-1; await s2.h.clock.advance(1); const at60=s2.h.sent.length-1; await s2.h.clock.advance(120000);
    eq('jamais d\'attente sans fin : 29 relectures avant 60 s, la 30e à 60 s, plus aucune ensuite ; message avec le nick et « Rafraîchir »',
       [at59,at60,s2.h.sent.length-1,s2.h.clock.timers.size,s2.ui.poll(),/^Mise à jour en cours côté serveur \(srv-c\).*Rafraîchir/.test(hint(s2)[0]),hint(s2)[1]],[29,30,30,0,null,true,false]);
    const f2=s2.h.fetched; await s2.ui.loadMachines();
    eq('bouton Rafraîchir : /access et /frontpage relus, message retiré, relecture reprise (le nick est toujours en recalcul)',
       [s2.h.fetched-f2,s2.h.sent.length-1,hint(s2),s2.h.clock.timers.size,[...s2.ui.poll().nicks]],[1,31,['',true],1,['srv-c']]);
    s2.h.states['srv-c']='ok'; await s2.h.clock.advance(2000);
    eq('Rafraîchir puis recalcul fini : ligne remplie, relecture terminée',[pendN(s2.h.dom.byId('machinesList').innerHTML),s2.ui.poll(),s2.h.clock.timers.size],[0,null,0]);
    // 4. arrêts : autre page, nouveau chargement, réponse en erreur passagère
    const s3=await runList(src,{...b4,states:{'srv-c':'pending'}}); const n3=s3.h.sent.length;
    s3.ui.fn('showView')('view-detail'); await s3.h.clock.advance(4000);
    eq('autre page affichée : plus aucun appel, relecture arrêtée, aucun message',[s3.h.sent.length-n3,s3.ui.poll(),s3.h.clock.timers.size,hint(s3)],[0,null,0,['',true]]);
    const s4=await runList(src,{...b4,states:{'srv-c':'pending'}}); const t0=[...s4.h.clock.timers.keys()];
    await s4.ui.loadMachines();
    eq('nouveau chargement : la minuterie précédente annulée, une seule en cours',[t0.length,s4.h.clock.timers.size,t0.every(t=>!s4.h.clock.timers.has(t))],[1,1,true]);
    s4.ui.stopFrontPoll();
    eq('déconnexion / arrêt : plus de minuterie ni de relecture',[s4.h.clock.timers.size,s4.ui.poll()],[0,null]);
    let call5=0;
    const s5=await runList(src,{...b4,states:{'srv-c':'pending'},noLoad:true,respFn:p=>{ call5++; return call5===2?{httpStatus:500,detail:'x'}:{httpStatus:200,exitcode:0,stderr:'',stdout:summaryOf(((!p.nick||p.nick==='ALL')?['srv-a','srv-b','srv-c']:p.nick.split(',')),[])}; }});
    await s5.ui.loadMachines(); await s5.h.clock.advance(2000);
    eq('relecture en erreur passagère (500) : la carte attend, la relecture continue',[pendN(s5.h.dom.byId('machinesList').innerHTML),s5.h.clock.timers.size,[...s5.ui.poll().nicks]],[1,1,['srv-c']]);
    s5.h.states['srv-c']='ok'; await s5.h.clock.advance(2000);
    eq('puis réponse saine : ligne remplie, terminé',[pendN(s5.h.dom.byId('machinesList').innerHTML),s5.ui.poll()],[0,null]);
    // 5. fin de Bkp : carte rechargée (reloadMachineCard réelle de la liste) — stale marquée et relue jusqu'à ok
    const s6=await runList(src,b4); s6.h.states['srv-a']='stale';
    await s6.ui.fn('reloadMachineCard')('srv-a');
    eq('fin de Bkp, recalcul pas fait : carte remplacée par la ligne précédente marquée « ⏳ », relecture de srv-a',
       [marks(s6.ui.cards()['srv-a'].html),stale(s6.ui.cards()['srv-a'].html),[...s6.ui.poll().nicks],s6.h.clock.timers.size,s6.h.sent.slice(-1)],[1,1,['srv-a'],1,['srv-a']]);
    s6.h.states['srv-a']='ok'; await s6.h.clock.advance(2000);
    eq('recalcul fini : « ⏳ » retiré de la carte, relecture terminée',[marks(s6.ui.cards()['srv-a'].html),stale(s6.ui.cards()['srv-a'].html),s6.ui.poll(),s6.h.clock.timers.size],[0,0,null,0]);
    // 5b. revue 1 (rows 8, 9, 11, 20) — une branche, un cas
    const tick=async(r,ms=2000)=>{ await r.h.clock.advance(ms); }, settle=async()=>{ for(let i=0;i<8;i++) await new Promise(r=>setTimeout(r,0)); };
    // 9a. nick ajouté (fin de Bkp) PENDANT une requête en vol : jamais jugé « disparu » par une réponse qui ne l'a pas demandé
    const v1=await runList(src,{...b4,states:{'srv-c':'pending'}}); let rel1; v1.h.gate=new Promise(r=>{ rel1=r; });
    await v1.h.clock.advance(2000); v1.ui.fn('addFrontPoll')('srv-a'); v1.h.states['srv-c']='ok'; rel1(); v1.h.gate=null; await settle();
    eq('nick ajouté pendant la requête en vol : gardé (srv-c ok retiré, srv-a toujours attendu), relecture continue',
       [[...v1.ui.poll().nicks],v1.h.clock.timers.size,v1.h.sent.slice(-1)],[['srv-a'],1,['srv-c']]);
    // 9b. addFrontPoll avec une relecture déjà active : le nick est AJOUTÉ (une seule minuterie), relu avec les autres
    const v2=await runList(src,{...b4,states:{'srv-c':'pending'}}); v2.ui.fn('addFrontPoll')('srv-a'); const n2=v2.h.sent.length;
    await tick(v2);
    eq('addFrontPoll pendant une relecture : une seule minuterie, les deux nicks relus ensemble',[v2.h.sent.slice(n2),[...v2.ui.poll().nicks]],[['srv-c,srv-a'],['srv-c']]);
    // 9c. nick disparu de la réponse : plus attendu, relecture terminée sans message
    let drop=false; const v3=await runList(src,{...b4,states:{'srv-c':'pending'},noLoad:true,respFn:p=>({httpStatus:200,exitcode:0,stderr:'',stdout:summaryOf(((!p.nick||p.nick==='ALL')?['srv-a','srv-b','srv-c']:p.nick.split(',')).filter(n=>!(drop&&n==='srv-c')),[])})});
    await v3.ui.loadMachines(); drop=true; await tick(v3);
    eq('nick disparu de la réponse : retiré, relecture terminée, aucun message',[v3.ui.poll(),v3.h.clock.timers.size,hint(v3)],[null,0,['',true]]);
    // 9d. réponse en vol quand un nouveau chargement a eu lieu : ignorée (une seule minuterie, celle du nouveau chargement)
    const v4=await runList(src,{...b4,states:{'srv-c':'pending'}}); let rel4; v4.h.gate=new Promise(r=>{ rel4=r; });
    await v4.h.clock.advance(2000);                       // le tick est parti : sa requête attend la gate
    v4.h.gate=null; await v4.ui.loadMachines();           // le nouveau chargement n'est PAS retenu : sa relecture est déjà programmée
    rel4(); await settle();                               // la réponse en vol n'arrive qu'APRÈS le startFrontPoll du nouveau chargement (ordre imposé, pas deviné)
    eq('réponse en vol après un nouveau chargement : ignorée, une seule minuterie en cours',[v4.h.clock.timers.size,[...v4.ui.poll().nicks]],[1,['srv-c']]);
    // 9e. message d'expiration effacé quand la relecture repart (fin de Bkp), et au nouveau chargement
    const v5=await runList(src,{...b4,states:{'srv-c':'pending'}}); await tick(v5,61000);
    const msg5=hint(v5)[1]; v5.ui.fn('addFrontPoll')('srv-a');
    eq('message d\'expiration résiduel : effacé quand la relecture repart',[msg5,hint(v5),v5.h.clock.timers.size],[false,['',true],1]);
    // 9f. ligne `stale` dans une liste redessinée (nicks du serveur différents de /access)
    const v6=await runList(src,{...b4,access:{groups_auth_enabled:false,nicks:{'srv-a':{level:'admin'}}},states:{'srv-b':'stale'}});
    eq('liste redessinée (nicks du serveur ≠ /access) : la ligne stale garde sa marque « ⏳ », relecture programmée',[stale(v6.list),marks(v6.list),rowsN(v6.list),[...v6.ui.poll().nicks]],[1,1,3,['srv-b']]);
    // 9g. erreur 4xx avec detail et réponse sans nicks
    const v7=await runList(src,{...b4,respFn:()=>({httpStatus:403,detail:'Groupe insuffisant'})});
    eq('/frontpage refusée (403, detail) : « Erreur : <detail> », liste vidée, aucune relecture',[v7.h.dom.byId('machinesError').textContent,v7.h.dom.byId('machinesList').textContent,v7.h.clock.timers.size],['Erreur : Groupe insuffisant','',0]);
    // 8. liste vide : erreur du serveur (rc illisible) ≠ « aucun serveur déclaré »
    const accNone={groups_auth_enabled:false,nicks:{}};
    const emptyResp=err=>()=>({httpStatus:200,exitcode:0,stderr:err,stdout:JSON.stringify({summary:{Totaux:{}}})});
    const v8=await runList(src,{...b4,access:accNone,respFn:emptyResp('[ERREUR] fichier de conf illisible (détail : journal du serveur)')});
    const v9=await runList(src,{...b4,access:accNone,respFn:emptyResp('')});
    eq('rc illisible (liste vide + [ERREUR]) : l\'erreur est dite, jamais « Aucun serveur déclaré » ; sans erreur : « Aucun serveur déclaré »',
       [v8.h.dom.byId('machinesError').textContent,/indisponible/.test(v8.h.dom.byId('machinesList').innerHTML),/Aucun serveur déclaré/.test(v8.h.dom.byId('machinesList').innerHTML),
        v9.h.dom.byId('machinesError').textContent,/Aucun serveur déclaré/.test(v9.h.dom.byId('machinesList').innerHTML)],
       ['[ERREUR] fichier de conf illisible (détail : journal du serveur)',true,false,'',true]);
    // 11. nick à Bkp vivant : « ⏳ Bkp en cours : ligne mise à jour à sa fin », jamais relu ni compté dans les 60 s, repris à la fin du Bkp
    const NOTE='Bkp en cours : ligne mise à jour à sa fin';
    const w1=await runList(src,{...b4,states:{'srv-a':'stale','srv-b':'pending','srv-c':'pending'},lives:{'srv-a':{bkp_running:true},'srv-b':{bkp_running:true}}});
    eq('Bkp vivant : carte stale et carte pending marquées « '+NOTE+' » ; srv-c (pas de Bkp) seul relu',
       [w1.list.includes('<span class="stale-note">'+NOTE+'</span>'),w1.ui.cards()['srv-b'].html.includes('⏳</span> '+NOTE),pendN(w1.list),[...w1.ui.poll().nicks]],[true,true,2,['srv-c']]);
    await tick(w1,61000);
    eq('au bout de 60 s : le message ne nomme que srv-c (jamais un nick à Bkp vivant)',[/\(srv-c\)/.test(hint(w1)[0]),/srv-a|srv-b/.test(hint(w1)[0])],[true,false]);
    const w2=await runList(src,{...b4,states:{'srv-a':'stale'},lives:{'srv-a':{bkp_running:true}}});
    eq('seul un nick à Bkp vivant : aucune relecture, aucune minuterie, aucun message',[w2.ui.poll(),w2.h.clock.timers.size,hint(w2)],[null,0,['',true]]);
    w2.h.lives={}; await w2.ui.fn('reloadMachineCard')('srv-a');
    eq('fin du Bkp (carte rechargée, recalcul pas fait) : le nick est de nouveau relu',[[...w2.ui.poll().nicks],w2.h.clock.timers.size],[['srv-a'],1]);
    const w3=await runList(src,{...b4,states:{'srv-b':'stale'}}); w3.h.lives={'srv-b':{bkp_running:true}}; await tick(w3);
    eq('Bkp qui démarre pendant la relecture : carte marquée, nick retiré de la relecture',[w3.ui.cards()['srv-b'].html.includes(NOTE),w3.ui.poll(),w3.h.clock.timers.size],[true,null,0]);
    const w4=await runList(src,{...b4,states:{'srv-b':'ok'},lives:{'srv-b':{bkp_running:true}}});
    eq('nick ok : jamais de mention de Bkp sur sa ligne',[w4.list.includes(NOTE)],[false]);
    // 20. 304 : traité explicitement, l'état affiché est gardé
    const apiF=new Function('hooks',`const API_PREFIX='/api', location={origin:'http://x'}; const getApiKey=()=>'k', getPassphrase=()=>null, logout=()=>{ hooks.out=true; };
      const document={getElementById:()=>({})}; const fetch=async()=>hooks.res;
      async ${grab('apiCall')}
      return apiCall;`);
    const hk={res:{status:304,json:async()=>{ throw new Error('JSON lu sur un 304'); }}}; const a304=await apiF(hk)('GET','/frontpage',{},false);
    eq('apiCall : 304 = « inchangé » (jamais lu comme JSON, pas de « Réponse invalide »)',[a304,hk.out],[{httpStatus:304,notModified:true},undefined]);
    let r304=false; const x1=await runList(src,{...b4,states:{'srv-c':'pending'},noLoad:true,respFn:p=>r304?{httpStatus:304,notModified:true}:{httpStatus:200,exitcode:0,stderr:'',stdout:summaryOf(((!p.nick||p.nick==='ALL')?['srv-a','srv-b','srv-c']:p.nick.split(',')),[])}});
    await x1.ui.loadMachines(); r304=true; await tick(x1);
    eq('304 à la relecture : cartes inchangées (srv-c toujours « ⏳ »), aucune erreur, relecture continue',[pendN(x1.h.dom.byId('machinesList').innerHTML),x1.h.dom.byId('machinesError').textContent,[...x1.ui.poll().nicks],x1.h.clock.timers.size],[1,'',['srv-c'],1]);
    let calls304=0; const x2=await runList(src,{...b4,respFn:p=>(++calls304===1)?{httpStatus:304,notModified:true}:{httpStatus:200,exitcode:0,stderr:'',stdout:summaryOf(['srv-a','srv-b','srv-c'],[])}});
    eq('304 au chargement (rien d\'affiché encore) : relu SANS en-tête conditionnel (cache:reload), lignes posées, aucune erreur',[x2.h.dom.byId('machinesError').textContent,rowsN(x2.h.dom.byId('machinesList').innerHTML),pendN(x2.h.dom.byId('machinesList').innerHTML),x2.h.opts.filter(o=>o).map(o=>o.cache)],['',3,0,['reload']]);
    const x3=await runList(src,{...b4,respFn:()=>({httpStatus:304,notModified:true})});
    eq('304 deux fois de suite : erreur dite, liste vidée (jamais des cartes « ⏳ » sans relecture)',[x3.h.dom.byId('machinesError').textContent,x3.h.dom.byId('machinesList').textContent,x3.h.clock.timers.size],['Erreur : réponse « inchangé » sans état à garder','',0]);
    // 39. Index en cours ; nick pending dont le Bkp démarre ; note retirée sans ligne
    const NOTE_I='Index en cours : ligne mise à jour à sa fin';
    const y1=await runList(src,{...b4,states:{'srv-a':'stale','srv-b':'pending'},lives:{'srv-a':{index_running:true},'srv-b':{index_running:true}}});
    eq('Index en cours (index_running) : mêmes cartes que pour un Bkp, texte « Index en cours », aucune relecture, aucun message',
       [y1.list.includes('<span class="stale-note">'+NOTE_I+'</span>'),y1.ui.cards()['srv-b'].html.includes('⏳</span> '+NOTE_I),y1.list.includes('Bkp en cours'),y1.ui.poll(),y1.h.clock.timers.size,hint(y1)],[true,true,false,null,0,['',true]]);
    const y2=await runList(src,{...b4,states:{'srv-c':'pending'}});   // pending, relu : le Bkp démarre pendant la relecture, aucune ligne
    y2.h.lives={'srv-c':{bkp_running:true}}; await tick(y2);
    eq('nick pending dont le Bkp démarre : la carte passe de « chargement… » à la note Bkp, relecture arrêtée pour lui',[y2.ui.cards()['srv-c'].html.includes('⏳</span> Bkp en cours : ligne mise à jour à sa fin'),y2.ui.cards()['srv-c'].html.includes('chargement'),y2.ui.poll()],[true,false,null]);
    const y3=await runList(src,{...b4,states:{'srv-c':'pending'},lives:{'srv-c':{bkp_running:true}}});
    y3.h.lives={}; await y3.ui.fn('reloadMachineCard')('srv-c'); await tick(y3);
    eq('Bkp fini, toujours aucune ligne : la note disparaît, texte neutre « état en cours de chargement… », relecture reprise',[y3.ui.cards()['srv-c'].html.includes('Bkp en cours'),y3.ui.cards()['srv-c'].html.includes('chargement…')],[false,true]);
    eq('liveNote : Bkp avant Index, rien sinon',[['bkp_running','index_running'].map(k=>new Function(grab('liveNote')+'; return liveNote;')()({[k]:true})),new Function(grab('liveNote')+'; return liveNote;')()({bkp_running:false,index_running:false}),new Function(grab('liveNote')+'; return liveNote;')()(null)],
       [['Bkp en cours : ligne mise à jour à sa fin','Index en cours : ligne mise à jour à sa fin'],'','']);
    // 14. hooks d'arrêt RÉELS : showView (hors de la liste) et logout
    const hkv={stopped:0};
    const sv=new Function('hk',`const document={getElementById:()=>({hidden:false,textContent:''}),querySelectorAll:()=>[]}; let currentViewId='', currentNick='n', pushInfo={available:false};
      const stopFrontPoll=()=>{ hk.stopped++; }, syncUrl=()=>{}, updateNotifBtn=()=>{};
      ${grab('showView')}
      return showView;`)(hkv);
    sv('view-machines'); const afterList=hkv.stopped; sv('view-detail'); sv('view-notifications');
    eq('showView réel : la liste n\'arrête pas la relecture, toute autre page l\'arrête',[afterList,hkv.stopped],[0,2]);
    const lo=new Function('hk',`const document={getElementById:()=>({hidden:false,textContent:'',value:'',innerHTML:''})}; let myAccess={}, machineCardsByNick={a:1}; const SS_PASS='p'; const sessionStorage={removeItem(){}};
      const clearApiKey=()=>{}, stopFrontPoll=()=>{ hk.stopped++; }, showView=()=>{};
      ${grab('logout')}
      return logout;`)(hkv); const b4s=hkv.stopped; lo();
    eq('logout réel : la relecture est arrêtée',[hkv.stopped-b4s],[1]);
    // 6. source : constantes de la décision (Q104d-2 A), horloge injectable, version, message accessible
    eq('décision Q104d-2 A : 2 s, 60 s ; horloge et minuterie par uiNow/uiLater/uiCancel (jamais Date/setTimeout directs dans la relecture) ; message en région vivante',
       [/const FRONT_POLL_MS=2000, FRONT_POLL_MAX_MS=60000;/.test(src),/function uiNow\(\)\{ return Date\.now\(\); \}/.test(src),
        !/Date\.now|setTimeout|clearTimeout/.test(grab('scheduleFrontPoll')+grab('frontPollTick')+grab('startFrontPoll')+grab('addFrontPoll')+grab('stopFrontPoll')),
        /<div id="machinesPending" class="hint" role="status" aria-live="polite" hidden><\/div>/.test(src),/^<!-- UI_VERSION: \d+\.\d+\.\d+ -->$/m.test(src)],[true,true,true,true,true]);
  }catch(e){ eq('page de garde, facettes (story 104d) : rendu sans exception',String(e&&e.stack||e),''); }
  // UI 1.27.1 (story 114) : POST /restore -> commandes CLI équivalentes (sûr, --fidele), texte échappé, bouton copier par commande
  try{
    const rc=new Function(`${grab('escapeHtml')}; ${grab('escapeAttr')}; ${grab('restoreCliHtml')}; return restoreCliHtml;`)();
    const h=rc({sur:"/opt/borgHelper -C /etc/rc -c Restore -n s -f 'a b<x>' -w /r",fidele:"/opt/borgHelper -C /etc/rc -c Restore -n s -f 'a\"b' -w /r --fidele"});
    eq('restoreCliHtml : deux commandes échappées, deux boutons copier (data-cmd = commande), mode fidèle sans protection dit',
       [h.includes("-f &#39;a b&lt;x&gt;&#39; -w /r</pre>"),(h.match(/class="secondary copy-cli-btn"/g)||[]).length,h.includes('data-cmd="/opt/borgHelper -C /etc/rc -c Restore -n s -f &#39;a&quot;b&#39; -w /r --fidele"'),
        h.includes('AUCUNE protection'),h.includes('<x>')],[true,2,true,true,false]);
    const ra=src.slice(src.indexOf('async function runAction('),src.indexOf('// UI 1.27.1 (story 114, décisions 6'));
    eq('runAction : bloc resultCli rempli par restoreCliHtml(r.cli), masqué sans r.cli',
       [ra.includes("cliBox.hidden=!r.cli"),ra.includes("r.cli?restoreCliHtml(r.cli):''"),src.includes('<div id="resultCli" hidden></div>')],[true,true,true]);
  }catch(e){ eq('restoreCliHtml : rendu sans exception',String(e&&e.stack||e),''); }
  // UI 1.35.0 (borgHelperWWW 1.43.0, story 123b) : page Dépôt — tableau (tri au clic, aria-sort), pagination, filtre, « sans nick » réservé à l'admin,
  // ligne « base chiffrée », tout texte du serveur échappé, liens (Stockages, cartes, page d'un nick)
  try{
    const F=new Function([grab('escapeHtml'),grab('escapeAttr'),grab('_fmtBytes'),grab('_fmtDuration'),grab('fmtUtc'),grab('versionAtLeast'),grab('depotLinkHtml'),
      grab('depotKeysByNick'),grab('depotCols'),grab('depotNextSort'),grab('depotDate'),grab('depotRowHtml'),grab('depotTableHtml'),grab('depotPagerHtml'),
      grab('depotFilterHtml'),grab('depotPruneText'),grab('depotBkpText'),grab('depotSpaceText'),grab('depotHeaderHtml'),grab('depotLegendHtml'),
      'let depotAvail=true; return {depotLinkHtml,depotKeysByNick,depotNextSort,depotRowHtml,depotTableHtml,depotPagerHtml,depotFilterHtml,depotHeaderHtml,depotPruneText,'
      +'depotBkpText,versionAtLeast,depotLegendHtml,off:()=>{ depotAvail=false; }};'].join('\n'))();
    const row=(o)=>Object.assign({archive:'a-1',nicks:['n1'],sans_nick:false,date:'2026-12-01T10:00:00.123456',duration:65,original_size:2000,compressed_size:1000,
      deduplicated_size:500,dedup_kind:'creation',nfiles:12,files_added:3,files_modified:2,files_removed:1,files_approx:false,comment:'borgHelper run 7',origin:'borgHelper'},o||{});
    const rh=F.depotRowHtml(row());
    eq('ligne : valeurs formatées, date sans fuseau, origine et commentaire',
       [rh.includes('<td>a-1</td><td>n1</td>'),rh.includes('2026-12-01 10:00'),rh.includes('1 min 05 s'),rh.includes('2.00 KB'),rh.includes('500.00 B'),rh.includes('>borgHelper<'),!rh.includes('†')],[true,true,true,true,true,true,true]);
    const rx=F.depotRowHtml(row({archive:'<img src=x onerror=alert(1)>',comment:'<b>x</b>',nicks:['<i>n</i>','m']}));
    eq('texte du serveur échappé : nom d\'archive, commentaire, nick (jamais de balise)',[rx.includes('<img'),rx.includes('<b>'),rx.includes('<i>'),rx.includes('&lt;img src=x onerror=alert(1)&gt;'),rx.includes('&lt;b&gt;x&lt;/b&gt;'),rx.includes('&lt;i&gt;n&lt;/i&gt;, m')],[false,false,false,true,true,true]);
    const rs=F.depotRowHtml(row({archive:'foreign-1',nicks:[],sans_nick:true,duration:null,files_added:null,files_modified:null,files_removed:null,dedup_kind:'today',comment:null,origin:null,nfiles:null}));
    eq('archive sans nick : libellé dit, durée et fichiers « — », taille unique aujourd\'hui marquée †, commentaire « — »',
       [rs.includes('sans nick'),rs.includes('depot-sans'),(rs.match(/<td class="num">—<\/td>/g)||[]).length,rs.includes('500.00 B †'),rs.endsWith('<td>—</td><td class="cm">—</td></tr>')],[true,true,5,true,true]);
    eq('approximation : ~ devant les comptes',F.depotRowHtml(row({files_approx:true})).includes('>~3<'),true);
    const d0={tri:'date',ordre:'desc',rows:[row(),row({archive:'a-2'})],page:2,pages:3,total:120,per_page:50,nicks:[{nick:'n1',state:'ok'},{nick:'n2',state:'encrypted'}],admin:false};
    const th=F.depotTableHtml(d0);
    eq('tableau : 12 colonnes triables (aria-sort sur la colonne courante seulement), Commentaire non triable',
       [(th.match(/data-tri=/g)||[]).length,(th.match(/aria-sort="descending"/g)||[]).length,(th.match(/aria-sort="none"/g)||[]).length,th.includes('data-tri="date" tabindex="0" role="columnheader" aria-sort="descending"'),th.includes('<th>Commentaire</th>')],[12,1,11,true,true]);
    eq('tableau : ascendant, vide',[F.depotTableHtml(Object.assign({},d0,{tri:'orig',ordre:'asc'})).includes('data-tri="orig" tabindex="0" role="columnheader" aria-sort="ascending"'),F.depotTableHtml({tri:'date',ordre:'desc',rows:[]}).includes('Aucune archive.')],[true,true]);
    // tri au clic : même colonne = sens inversé ; autre colonne = sens naturel ; page 1 ; inconnue ignorée
    const q0={page:3,tri:'date',ordre:'desc',nick:'n1',sans:false};
    eq('tri : même colonne inversée, retour page 1, filtre gardé',F.depotNextSort(q0,'date'),{page:1,tri:'date',ordre:'asc',nick:'n1',sans:false});
    eq('tri : autre colonne, sens naturel (texte croissant, nombre décroissant)',[F.depotNextSort(q0,'archive').ordre,F.depotNextSort(q0,'orig').ordre,F.depotNextSort(q0,'nick').ordre],['asc','desc','asc']);
    eq('tri : colonne inconnue ignorée',F.depotNextSort(q0,'secret'),q0);
    const pg=F.depotPagerHtml(d0);
    eq('pagination : page 2/3, 120 archives, précédente et suivante actives ; bornes désactivées',
       [pg.includes('page 2 / 3 — 120 archives (50 par page)'),(pg.match(/ disabled/g)||[]).length,F.depotPagerHtml(Object.assign({},d0,{page:1})).includes('data-page="0" disabled'),F.depotPagerHtml(Object.assign({},d0,{page:3})).includes('data-page="4" disabled')],[true,0,true,true]);
    const fl=F.depotFilterHtml(d0,{nick:'n1',sans:false}), fa=F.depotFilterHtml(Object.assign({},d0,{admin:true}),{nick:'',sans:true});
    eq('filtre : « Tous » et les nicks lisibles dont la base se lit ; « sans nick » pour l\'admin seulement',
       [fl.includes('<option value="">Tous</option>'),fl.includes('<option value="n1" selected>n1</option>'),fl.includes('n2'),fl.includes('sans nick'),fa.includes('<option value="__sans__" selected>sans nick</option>')],[true,true,false,false,true]);
    // en-tête : nicks, base chiffrée, fraîcheur, dernier Bkp et dernier Prune (gain) de /access, totaux seulement s'ils sont donnés
    const acc={nicks:{n1:{bkp_last:{started_at:'2026-12-01 09:00:00',finished_at:'2026-12-01 09:30:00',result:'success'},prune_last:{state:'ok',finished_at:'2026-12-02T03:00:00',gain:3000000}}}};
    const hd=F.depotHeaderHtml({scanned_at:'2026-12-01 10:00:00',unmeasured:2,archives_total:5,nicks:[{nick:'n1',state:'ok',archives:5,oldest:'2026-11-01T01:00:00',newest:'2026-12-01T10:00:00',original_size:2000,deduplicated_size:0},
       {nick:'n2',state:'encrypted'},{nick:'<n3>',state:'error',error:'base illisible (détail : journal du serveur)'}]},acc);
    eq('en-tête : fraîcheur, tailles non mesurées, ligne par nick, base chiffrée, Bkp et Prune de /access, aucun total',
       [hd.includes('Relevé du dépôt du'),hd.includes('Tailles non encore mesurées : 2 archives'),hd.includes('<td>n1</td><td class="num">5</td><td>2026-11-01 01:00</td><td>2026-12-01 10:00</td>'),
        hd.includes('<td>2026-12-01 09:30</td>'),hd.includes('2026-12-02 03:00 · gain −3.00 MB'),hd.includes('<em>base chiffrée : passphrase absente du rc</em>'),hd.includes('&lt;n3&gt;'),!hd.includes('<n3>'),!hd.includes('Taille dédupliquée'),!hd.includes('Ratio')],
       [true,true,true,true,true,true,true,true,true,true]);
    eq('en-tête : aucun relevé',F.depotHeaderHtml({scanned_at:null,unmeasured:0,nicks:[]},acc).includes('Aucun relevé : il sera fait au prochain Index.'),true);
    const ht=F.depotHeaderHtml({scanned_at:'2026-12-01 10:00:00',archives_total:7,nicks:[],totals:{oldest:'2026-11-01T01:00:00',newest:'2026-12-01T10:00:00',ratio:3.5,size:5e9,size_measured_at:'2026-12-01 00:00:00',
       growth_per_month:2e8,space:{free:1e12,size:2e12,pct:50,days_left:300},alert:true}},acc);
    eq('en-tête avec totaux (lecteur de tous les nicks) : taille dédupliquée, ratio, croissance, place, alerte',
       [ht.includes('Archives : 7 (de 2026-11-01 01:00 à 2026-12-01 10:00)'),ht.includes('Taille dédupliquée : 5.00 GB (mesurée le 2026-12-01)'),ht.includes('Ratio de déduplication : ×3.5'),
        ht.includes('Croissance : +200.00 MB/mois'),ht.includes('1.00 TB libres sur 2.00 TB, 50 % occupé, ~300 j restants'),ht.includes('stockage presque plein')],[true,true,true,true,true,true]);
    eq('dernier Prune : en cours, interrompu, en échec, gain inconnu, aucun ; dernier Bkp en échec',
       [F.depotPruneText({state:'running'}),F.depotPruneText({state:'interrupted',started_at:'2026-12-01T01:00:00'}),F.depotPruneText({state:'error',finished_at:'2026-12-01T02:00:00'}),
        F.depotPruneText({state:'ok',finished_at:'2026-12-01T02:00:00',gain:null}),F.depotPruneText(null),F.depotBkpText({started_at:'2026-12-01 09:00:00',result:'error'})],
       ['en cours','⚠ interrompu (2026-12-01 01:00)','⚠ en échec (2026-12-01 02:00)','2026-12-01 02:00 · gain inconnu','—','2026-12-01 09:00 ⚠']);
    eq('légende : † et « — » expliqués',[F.depotLegendHtml().includes('†'),F.depotLegendHtml().includes('« — »')],[true,true]);
    // liens : Stockages (repo_key), cartes et page d'un nick (nick -> repo_key), jamais pour un borgHelper < 1.0.234 ni une clé mal formée
    const sd={storages:[{repos:[{repo_key:RK,nicks:['a','b']},{nicks:['c']},{repo_key:'zz',nicks:['d']}]}]};
    eq('nick -> repo_key de /storage',F.depotKeysByNick(sd),{a:RK,b:RK,d:'zz'});
    const lk=F.depotLinkHtml(RK);
    eq('lien « 📦 Dépôt » : adresse /depot/<id>, data-depot, jamais pour une clé mal formée ou absente',[lk.includes('href="/depot/'+RK+'"'),lk.includes('data-depot="'+RK+'"'),F.depotLinkHtml('zz'),F.depotLinkHtml(undefined),F.depotLinkHtml('<x>'+RK.slice(3))],[true,true,'','','']);
    F.off(); eq('borgHelper < 1.0.234 : lien absent',F.depotLinkHtml(RK),'');
    eq('versionAtLeast : 1.0.234 oui, 1.0.233 non, 1.1.0 oui, 2.0.0 oui, 0.9.9 non, illisible oui (la page dit « non disponible » si besoin)',
       [F.versionAtLeast('1.0.234',[1,0,234]),F.versionAtLeast('1.0.233',[1,0,234]),F.versionAtLeast('1.1.0',[1,0,234]),F.versionAtLeast('2.0.0',[1,0,234]),F.versionAtLeast('0.9.9',[1,0,234]),F.versionAtLeast('abc',[1,0,234]),F.versionAtLeast('1.0.234rc1',[1,0,234])],
       [true,false,true,true,false,true,true]);
    // storageHtml : le lien de chaque dépôt (repo_key)
    const shl=new Function([grab('escapeHtml'),grab('escapeAttr'),grab('_fmtBytes'),grab('storageSpaceHtml'),grab('depotLinkHtml'),grab('storageHtml'),'return storageHtml;'].join('\n'))();
    const shh=shl({storages:[{storage:'s',repos:[{repo:'/r',repo_id:'x',repo_key:RK,nicks:['a'],size:1},{repo:'/q',repo_id:'y',nicks:['b'],size:2}],errors:{}}],errors:{}});
    eq('Stockages : un lien par dépôt qui a un repo_key',[(shh.match(/class="depot-link"/g)||[]).length,shh.includes('href="/depot/'+RK+'"')],[1,true]);
    // routage et chargement : apiCall /repo, 404 = même message pour inconnu et hors droits, 501 = borgHelper trop ancien, texte échappé
    const dd={els:{},byId(id){ return this.els[id]||(this.els[id]={textContent:'',innerHTML:''}); }}; const sent=[]; const hk={resp:null};
    const L=new Function('dd','sent','hk',`const document={getElementById:id=>dd.byId(id)}; const SPINNER='…'; let myAccess={nicks:{}}, currentDepot='${RK}', depotLoadSeq=0;
      let depotQ={page:1,tri:'date',ordre:'desc',nick:'',sans:false};
      const apiCall=async(m,p,q)=>{ sent.push([m,p,q]); return hk.resp; };
      ${grab('escapeHtml')}\n${grab('escapeAttr')}\n${grab('respError')}\n${grab('_fmtBytes')}\n${grab('_fmtDuration')}\n${grab('fmtUtc')}\n${grab('depotCols')}\n${grab('depotDate')}\n${grab('depotRowHtml')}\n${grab('depotTableHtml')}
      ${grab('depotPagerHtml')}\n${grab('depotFilterHtml')}\n${grab('depotPruneText')}\n${grab('depotBkpText')}\n${grab('depotSpaceText')}\n${grab('depotHeaderHtml')}\n${grab('depotLegendHtml')}
      async ${grab('loadDepot')}
      return {loadDepot,q:()=>depotQ,setQ:v=>{ depotQ=v; }};`)(dd,sent,hk);
    const ok={exitcode:0,stderr:'',stdout:JSON.stringify({scanned_at:'2026-12-01 10:00:00',unmeasured:0,archives_total:1,total:1,page:1,pages:1,per_page:50,tri:'date',ordre:'desc',admin:true,
      nicks:[{nick:'n1',state:'ok',archives:1}],rows:[row({archive:'<script>x</script>'})],errors:{}})};
    hk.resp=Object.assign({httpStatus:200},ok); await L.loadDepot();
    const bodyH=dd.byId('depotBody').innerHTML;
    eq('chargement : GET /repo avec id, page, tri, ordre (aucun filtre) ; en-tête, tableau, pagination ; nom d\'archive échappé',
       [sent[0],bodyH.includes('depot-table'),bodyH.includes('depot-pager'),bodyH.includes('&lt;script&gt;x&lt;/script&gt;'),bodyH.includes('<script>')],
       [['GET','/repo',{id:RK,page:1,tri:'date',ordre:'desc',nick:undefined,sans_nick:undefined}],true,true,true,false]);
    L.setQ({page:2,tri:'orig',ordre:'asc',nick:'n1',sans:false}); await L.loadDepot();
    eq('chargement avec filtre : nick et page transmis',sent[1][2],{id:RK,page:2,tri:'orig',ordre:'asc',nick:'n1',sans_nick:undefined});
    L.setQ({page:1,tri:'date',ordre:'desc',nick:'',sans:true}); await L.loadDepot();
    eq('chargement « sans nick » : sans_nick=true',sent[2][2].sans_nick,'true');
    // filtre devenu sans objet (nick plus lisible) ou « sans nick » sans être admin : filtre vidé, rechargé UNE fois
    const n0=sent.length; hk.resp=Object.assign({httpStatus:200},ok); L.setQ({page:3,tri:'date',ordre:'desc',nick:'parti',sans:false}); await L.loadDepot();
    eq('filtre sur un nick qui n\'est plus « ok » : rechargé une fois sans filtre, page 1',[sent.length-n0,(sent[n0]||[])[2]&&sent[n0][2].nick,((sent[n0+1]||[])[2]||{}).nick,((sent[n0+1]||[])[2]||{}).page,L.q().nick],[2,'parti',undefined,1,'']);
    const n1=sent.length; hk.resp=Object.assign({httpStatus:200},ok,{stdout:JSON.stringify(Object.assign(JSON.parse(ok.stdout),{admin:false}))}); L.setQ({page:1,tri:'date',ordre:'desc',nick:'',sans:true}); await L.loadDepot();
    eq('« sans nick » sans être admin : rechargé une fois sans filtre',[sent.length-n1,((sent[n1+1]||[])[2]||{}).sans_nick,L.q().sans],[2,undefined,false]);
    hk.resp=Object.assign({httpStatus:200},{exitcode:0,stderr:'',stdout:JSON.stringify({rows:[],total:0,page:1,pages:1,admin:false,nicks:[]})}); const n2=sent.length; L.setQ({page:1,tri:'date',ordre:'desc',nick:'x',sans:false}); await L.loadDepot();
    eq('filtre inexistant à chaque lecture : une seule relance, jamais de boucle',sent.length-n2,2);
    hk.resp={httpStatus:404,detail:'Dépôt inconnu ou hors de vos droits'}; await L.loadDepot();
    eq('404 (inconnu, sans relevé lisible, hors droits : une réponse) : message neutre, page vidée',[dd.byId('depotError').textContent,dd.byId('depotBody').innerHTML],['Dépôt inconnu ou inaccessible avec vos droits.','']);
    hk.resp={httpStatus:404,detail:'Not Found'}; await L.loadDepot();
    eq('404 de route (borgHelperWWW ancien) : dit',dd.byId('depotError').textContent,'Page non disponible : borgHelperWWW trop ancien.');
    hk.resp={httpStatus:501,detail:'non disponible (borgHelper trop ancien)'}; await L.loadDepot();
    eq('501 : « non disponible (borgHelper trop ancien) », jamais une erreur brute',dd.byId('depotError').textContent,'non disponible (borgHelper trop ancien)');
    hk.resp={httpStatus:503,detail:'lecture du dépôt impossible (détail : journal du serveur)'}; await L.loadDepot();
    eq('503 : détail neutre du serveur affiché',dd.byId('depotError').textContent,'Erreur : lecture du dépôt impossible (détail : journal du serveur)');
    hk.resp=Object.assign({httpStatus:200},ok,{stdout:'pas du json'}); await L.loadDepot();
    eq('réponse illisible : erreur dite',dd.byId('depotError').textContent.startsWith('Erreur : '),true);
    hk.resp=Object.assign({httpStatus:200},{exitcode:0,stderr:'',stdout:JSON.stringify({rows:[],total:0,page:1,pages:1,errors:{'*':'lecture du dépôt impossible (détail : journal du serveur)'},nicks:[]})}); await L.loadDepot();
    eq('erreur partielle (errors[*]) : dite en tête, tableau affiché',[dd.byId('depotError').textContent,dd.byId('depotBody').innerHTML.includes('depot-table')],['⚠ lecture du dépôt impossible (détail : journal du serveur)',true]);
    // liens des cartes et de la page d'un nick : posés après /storage, retirés si le dépôt n'est plus connu
    const cards={}; const mkCard=()=>{ const box={children:[],insertBefore(a){ this.children.unshift(a); },}; const el={isConnected:true,_box:box,ex:null,
        querySelector(sel){ if(sel==='.depot-card-btn') return this.ex; if(sel==='.machine-head > div') return box; return null; }}; return el; };
    cards.a=mkCard(); cards.b=mkCard(); const dl2={hidden:true,dataset:{},href:''};
    const SY2=new Function('cards','dl',`const machineCardsByNick=cards; const storageRepoKeys={a:'${RK}'}; let currentNick='a', depotAvail=true;
      const document={getElementById:id=>id==='detailDepotLink'?dl:null, createElement:()=>({set innerHTML(h){ this.firstElementChild={html:h,classList:{add(){},remove(){}},remove(){}}; }})};
      ${grab('escapeHtml')}\n${grab('escapeAttr')}\n${grab('depotLinkHtml')}\n${grab('syncDepotLinks')}
      return {syncDepotLinks,setAvail:v=>{ depotAvail=v; }};`)(cards,dl2);
    SY2.syncDepotLinks();
    eq('cartes : lien posé pour le nick dont /storage donne un repo_key, rien pour les autres ; lien de la page du nick',
       [cards.a._box.children.length,cards.b._box.children.length,cards.a._box.children[0].html.includes('/depot/'+RK),dl2.hidden,dl2.href,dl2.dataset.depot],[1,0,true,false,'/depot/'+RK,RK]);
    // repo_key changé : le lien posé est refait (jamais l'ancien gardé)
    const old1={dataset:{depot:'0'.repeat(24)},removed:false,remove(){ this.removed=true; cards.a.ex=null; }}; cards.a.ex=old1; const before=cards.a._box.children.length;
    SY2.syncDepotLinks();
    eq('lien de carte d\'un autre repo_key : retiré et refait',[old1.removed,cards.a._box.children.length-before],[true,1]);
    cards.a.ex={dataset:{depot:RK},remove(){ throw new Error('retiré à tort'); }}; const b2n=cards.a._box.children.length; SY2.syncDepotLinks();
    eq('lien de carte du bon repo_key : gardé',cards.a._box.children.length,b2n);
    SY2.setAvail(false); cards.a.ex=null; SY2.syncDepotLinks();
    eq('borgHelper < 1.0.234 : aucun lien de plus, lien de la page du nick masqué',[cards.a._box.children.length,dl2.hidden],[2,true]);
    eq('source : vue, route de l\'API, adresse (champ depot), échappement, jamais innerHTML brut d\'un texte du serveur',
       [/<section id="view-depot" hidden>/.test(src),src.includes("'/repo',{id,page:q.page"),src.includes("case 'view-depot': openDepot(r.depot); break;"),/^<!-- UI_VERSION: 1\.35\.\d+ -->$/m.test(src),
        /\['view-login','view-machines','view-detail','view-browse','view-history','view-notifications','view-depot'\]/.test(src)],[true,true,true,true,true]);
  }catch(e){ eq('page Dépôt (story 123b) : rendu sans exception',String(e&&e.stack||e),''); }
  finished=true;
  console.log(fail?fail+' FAIL':'TOUT OK');
  process.exit(fail?1:0);
})();
