// SW_VERSION: 1.7.0
// borgHelperWWW — Service Worker des notifications push (spec-push-ui-prefs-json).
// Servi par borgHelperWWW sur /sw.js (portée : toute l'origine). Ne fait qu'afficher les notifications
// envoyées par le serveur (watcher bkp_status ou POST /push/test) et, au clic, amener l'onglet
// borgHelperWWW sur la page du serveur concerné — aucun cache hors-ligne, aucune interception de requête.
'use strict';

self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', e => e.waitUntil(self.clients.claim()));

// « 2 fichiers modifiés pendant la sauvegarde, 1 erreur de lecture » — '' si aucun avertissement.
function warningsText(d) {
  const parts = [];
  const c = d.changed_during_backup, e = d.read_errors;
  if (c > 0) parts.push(`${c} fichier${c > 1 ? 's' : ''} modifié${c > 1 ? 's' : ''} pendant la sauvegarde`);
  if (e > 0) parts.push(`${e} erreur${e > 1 ? 's' : ''} de lecture`);
  return parts.join(', ');
}

// 30.5 -> « 30 h », 49 -> « 2 j 1 h », 0.5 -> « 30 min »
function hours(h) {
  if (typeof h !== 'number' || isNaN(h)) return '?';
  if (h < 1) return `${Math.round(h * 60)} min`;
  const r = Math.round(h);
  return r >= 48 ? `${Math.floor(r / 24)} j${r % 24 ? ` ${r % 24} h` : ''}` : `${r} h`;
}

// 150000000000 -> « 150.00 GB » (base 1000, comme borgHelper)
function bytes(n) {
  const u = ['B', 'KB', 'MB', 'GB', 'TB', 'PB'];
  let i = 0, v = n;
  while (v >= 1000 && i < u.length - 1) { v /= 1000; i++; }
  return `${v.toFixed(2)} ${u[i]}`;
}

function describe(d) {
  // Payload serveur : {nick, event: 'start'|'end'|'overdue'|'long'|'prune'|'storage'|'test', result: 'success'|'error'|null, timestamp,
  //                    changed_during_backup?, read_errors?}  (compteurs : fin de sauvegarde, SW >= 1.1.0)
  const nick = d.nick || '?';
  if (d.event === 'test') return {title: 'borgHelper — test', body: 'Les notifications fonctionnent.'};
  if (d.event === 'start') return {title: `Sauvegarde démarrée — ${nick}`, body: 'Bkp en cours.'};
  if (d.event === 'overdue') {
    // Aucune sauvegarde depuis plus de MAX_AGE_BKP heures (SW >= 1.2.0) : alerte, puis rappels.
    const age = hours(d.age_hours), max = hours(d.max_age_hours);
    // SW >= 1.5.0 (borgHelperWWW >= 1.35.0, story 118) : no_backup — aucun Bkp réussi, client d'un Bkp tiré absent depuis la 1re tentative
    if (d.no_backup) return {title: `⏰ ${d.reminder ? 'Toujours aucune sauvegarde' : 'Sauvegarde en retard'} — ${nick}`,
                             body: `Aucune sauvegarde — client absent depuis ${age} (seuil : ${max}). Vérifier que le client est joignable.`};
    return {title: `⏰ ${d.reminder ? 'Toujours aucune sauvegarde' : 'Sauvegarde en retard'} — ${nick}`,
            body: `Dernière sauvegarde il y a ${age} (seuil : ${max}). Vérifier la planification des sauvegardes.`};
  }
  if (d.event === 'long') {
    // Bkp VIVANT anormalement long (SW >= 1.6.0, borgHelperWWW >= 1.39.0, story 122) : en cours depuis plus de 4 x BKP_STATUS_TIMEOUT —
    // une notification par Bkp, ni échec ni fin ; le Bkp tourne encore, vérifier qu'il n'est pas bloqué (borg pendu, montage mort).
    return {title: `⏳ Bkp anormalement long — ${nick}`,
            body: `Bkp ${nick} en cours depuis ${hours(d.running_hours)} (anormalement long). Vérifier qu'il n'est pas bloqué.`};
  }
  if (d.event === 'prune') {
    // Prune en échec, refusé ou interrompu (SW >= 1.7.0, borgHelperWWW >= 1.41.0, story 125b) : une notification par Prune ;
    // corps « code N : raison » / « Prune refusé : raison » / « Prune interrompu le JJ/MM HH:MM » (heure du serveur, telle qu'écrite).
    let body;
    if (d.state === 'interrupted') {
      const m = /^\d{4}-(\d\d)-(\d\d)T(\d\d):(\d\d)/.exec(d.started_at || '');   // heure ISO de borgHelper telle qu'écrite
      body = m ? `Prune interrompu le ${m[2]}/${m[1]} ${m[3]}:${m[4]}` : 'Prune interrompu.';
    } else if (d.state === 'refused') body = `Prune refusé : ${d.message || 'raison inconnue'}`;
    else body = `code ${d.code == null ? '?' : d.code} : ${d.message || 'raison inconnue'}`;
    return {title: `❌ Échec de Prune — ${nick}`, body};
  }
  if (d.event === 'storage') {
    // Stockage presque plein (SW >= 1.4.0, borgHelperWWW >= 1.34.0) : une notification par franchissement du seuil, qui cite les
    // nicks suivis par cet abonnement.
    const parts = [];
    if (typeof d.pct === 'number') parts.push(`${Math.round(d.pct)} % occupé`);
    if (typeof d.free === 'number') parts.push(`${bytes(d.free)} libres`);
    if (typeof d.days_left === 'number') parts.push(`~${Math.round(d.days_left)} j restants`);
    const ns = Array.isArray(d.nicks) && d.nicks.length ? d.nicks.join(', ') : nick;
    return {title: `⚠ Stockage presque plein — ${d.storage || '?'}`,
            body: (parts.length ? parts.join(', ') + '. ' : '') + `Nicks : ${ns}.`};
  }
  const w = warningsText(d);
  if (d.event === 'end' && d.result === 'success') {
    if (w) return {title: `⚠️ Sauvegarde terminée avec avertissements — ${nick}`,
                   body: `Bkp réussi — ${w}. Voir l'Historique complet.`};
    return {title: `✅ Sauvegarde terminée — ${nick}`, body: 'Bkp réussi.'};
  }
  if (d.event === 'end')
    return {title: `❌ Échec de sauvegarde — ${nick}`,
            body: 'Bkp en échec (ou interrompu).' + (w ? ` ${w[0].toUpperCase()}${w.slice(1)}.` : '') + ' Voir borgHelperWWW.'};
  return {title: 'borgHelper', body: 'Notification reçue.'};
}

self.addEventListener('push', e => {
  let d = {};
  try { d = e.data ? e.data.json() : {}; } catch (_) { d = {}; }
  const {title, body} = describe(d);
  let when = Date.now();
  if (d.timestamp) { const t = Date.parse(d.timestamp); if (!isNaN(t)) when = t; }
  e.waitUntil(self.registration.showNotification(title, {
    body,
    // Même tag par nick : une fin de sauvegarde remplace la notif de début au lieu de s'empiler ; stockage : son propre tag.
    // Stockage : tag par rc et identité de stockage (storage_key, revue 87b row 49) — deux rc au même nom de stockage distincts.
    tag: d.event === 'storage' ? `storage-${d.storage_key || d.storage || '?'}` : (d.nick ? `${d.event === 'prune' ? 'prune' : 'bkp'}-${d.nick}` : 'bkp-test'),
    renotify: true,
    timestamp: when,
    data: d,
  }));
});

// Adresse ouverte au clic (SW >= 1.3.0) : page du serveur (/serveur/<nick>, UI >= 1.14.0), liste sinon.
function targetUrl(d) {
  return d && d.nick ? '/serveur/' + encodeURIComponent(d.nick) : '/';
}

// Onglet borgHelperWWW déjà ouvert : premier plan + message 'navigate' — la page change d'adresse sans
// se recharger (état et clé de session de l'onglet conservés ; sans session : connexion puis la page).
// Aucun onglet : nouvel onglet sur l'adresse (connexion d'abord, la clé API étant par onglet).
async function onNotificationClick(e) {
  e.notification.close();
  const url = targetUrl(e.notification.data);
  const wins = await self.clients.matchAll({type: 'window', includeUncontrolled: true});
  const w = wins.find(c => c.focused) || wins[0];
  if (w) {
    w.postMessage({type: 'navigate', url});
    // focus() peut être refusé (délai d'activation dépassé…) : la page a déjà reçu l'adresse.
    return 'focus' in w ? w.focus().catch(() => w) : undefined;
  }
  if (self.clients.openWindow) return self.clients.openWindow(url);
}
self.addEventListener('notificationclick', e => e.waitUntil(onNotificationClick(e)));
