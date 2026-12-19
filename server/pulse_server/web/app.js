/* PULSE on a phone: a thin client for the account server that serves it.
 *
 * No framework, no build step, no dependencies. The whole thing is this file,
 * and it talks to the same API the desktop application uses - there are no
 * routes here that exist only for the web.
 *
 * Two details matter more than they look:
 *
 * 1. Timestamps. The desktop stamps sync_updated_at with SQLite's
 *    strftime('%Y-%m-%d %H:%M:%f','now') - UTC, a space between the date and
 *    the time, milliseconds. Whichever edit sorts higher as a *string* wins a
 *    conflict, so an ISO timestamp with a "T" in it would beat every record
 *    the desktop ever wrote, because "T" sorts above " ". stamp() produces the
 *    desktop's format exactly.
 *
 * 2. Payload shape. Arriving records are validated against the Pydantic model
 *    that owns the table, so a record this page sends has to satisfy the same
 *    rules as one the desktop writes. Anything it cannot satisfy is not
 *    offered: a distance field appears only for the activity kinds that may
 *    carry one, because PULSE refuses the rest.
 */

'use strict';

const API = '/api/v1';
const PULL_PAGE = 500;

/* Session, not local: a phone gets handed around, and a student who signs in
   on a friend's should not still be signed in tomorrow. The cost is signing
   in again after closing the tab, which is the right way round. */
const store = window.sessionStorage;

const state = {
  account: null,
  records: new Map(),   // uuid -> record, newest copy of each
};

/* ------------------------------------------------------------- plumbing */

const $ = (id) => document.getElementById(id);

function say(text, bad = false) {
  const line = $('status');
  line.textContent = text || '';
  line.classList.toggle('bad', Boolean(bad && text));
}

function show(viewId) {
  for (const view of document.querySelectorAll('.view')) {
    view.hidden = view.id !== viewId;
  }
  $('sign-out').hidden = viewId === 'view-sign-in';
  window.scrollTo(0, 0);
}

/** The desktop's timestamp format, to the millisecond, in UTC. */
function stamp() {
  const now = new Date();
  const pad = (n, width = 2) => String(n).padStart(width, '0');
  return (
    `${now.getUTCFullYear()}-${pad(now.getUTCMonth() + 1)}-${pad(now.getUTCDate())} ` +
    `${pad(now.getUTCHours())}:${pad(now.getUTCMinutes())}:` +
    `${pad(now.getUTCSeconds())}.${pad(now.getUTCMilliseconds(), 3)}`
  );
}

/** 32 lowercase hex characters, the shape the desktop's triggers generate. */
function newUuid() {
  const bytes = new Uint8Array(16);
  crypto.getRandomValues(bytes);
  return Array.from(bytes, (b) => b.toString(16).padStart(2, '0')).join('');
}

/** "1 record", "2 records" - never "1 record(s)". */
function count(n, one, many = `${one}s`) {
  return `${n} ${n === 1 ? one : many}`;
}

function today() {
  const now = new Date();
  const pad = (n) => String(n).padStart(2, '0');
  return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
}

/* ------------------------------------------------------------------ api */

class Failed extends Error {}

async function call(path, { method = 'GET', body = null, auth = true } = {}) {
  const headers = {};
  if (body !== null) headers['Content-Type'] = 'application/json';
  if (auth) {
    const token = store.getItem('access');
    if (!token) throw new Failed('You are not signed in.');
    headers['Authorization'] = `Bearer ${token}`;
  }

  let response;
  try {
    response = await fetch(API + path, {
      method,
      headers,
      body: body === null ? null : JSON.stringify(body),
    });
  } catch (err) {
    // A dropped connection is the common case on a phone, and it is not the
    // same as being refused. Say which one happened.
    throw new Failed('The server could not be reached. Check your connection.');
  }

  if (response.status === 204) return {};

  let payload = {};
  try {
    payload = await response.json();
  } catch (err) {
    payload = {};
  }

  if (!response.ok) {
    throw new Failed(payload.detail || `The server refused that (${response.status}).`);
  }
  return payload;
}

/** Call, and on a stale access token refresh once and call again. */
async function authed(path, options = {}) {
  try {
    return await call(path, options);
  } catch (err) {
    if (!(err instanceof Failed) || !store.getItem('refresh')) throw err;
    const refreshed = await refresh();
    if (!refreshed) throw err;
    return call(path, options);
  }
}

async function refresh() {
  try {
    const answer = await call('/auth/refresh', {
      method: 'POST',
      auth: false,
      body: { refresh_token: store.getItem('refresh') },
    });
    keep(answer);
    return true;
  } catch (err) {
    return false;
  }
}

function keep(answer) {
  if (answer.tokens) {
    store.setItem('access', answer.tokens.access_token);
    store.setItem('refresh', answer.tokens.refresh_token);
  }
  if (answer.account) {
    state.account = answer.account;
    store.setItem('account', JSON.stringify(answer.account));
  }
}

/* -------------------------------------------------------------- signing */

async function signIn(event) {
  event.preventDefault();
  const button = event.target.querySelector('button[type=submit]');
  const email = $('email').value.trim();
  const password = $('password').value;
  if (!email || !password) {
    say('Enter your email address and your password.', true);
    return;
  }

  button.disabled = true;
  say('Signing in…');
  try {
    const answer = await call('/auth/login', {
      method: 'POST',
      auth: false,
      body: { email, password, device_label: 'Phone browser' },
    });
    keep(answer);
    $('password').value = '';
    say('');
    await openHome();
  } catch (err) {
    say(err.message, true);
  } finally {
    button.disabled = false;
  }
}

function signOut() {
  // The refresh token is told to the server so the session really ends, but
  // the local keys go first: a student pressing this on a borrowed phone must
  // end up signed out whether or not the network answers.
  const token = store.getItem('refresh');
  store.clear();
  state.account = null;
  state.records.clear();
  if (token) {
    call('/auth/logout', { method: 'POST', auth: false, body: { refresh_token: token } })
      .catch(() => {});
  }
  show('view-sign-in');
  say('Signed out.');
}

/* ------------------------------------------------------------- the data */

async function pullEverything() {
  state.records.clear();
  let since = 0;
  for (let page = 0; page < 40; page += 1) {
    const answer = await authed(`/sync/pull?since=${since}&limit=${PULL_PAGE}`);
    for (const record of answer.records || []) {
      if (record.deleted) state.records.delete(record.uuid);
      else state.records.set(record.uuid, record);
    }
    if (!answer.more) return;
    if (answer.revision === since) return;  // no progress: stop rather than spin
    since = answer.revision;
  }
}

async function push(kind, payload) {
  return authed('/sync/push', {
    method: 'POST',
    body: {
      device_label: 'Phone browser',
      records: [
        { kind, uuid: newUuid(), payload, updated_at: stamp(), deleted: false },
      ],
    },
  });
}

/* -------------------------------------------------------------- drawing */

const KIND_LABEL = {
  activity: 'Activity',
  journal_entry: 'Journal',
};

/** The date a record happened on, which is not when it was synced. */
function happenedOn(record) {
  const payload = record.payload || {};
  return payload.occurred_on || payload.entry_date || '';
}

function describe(record) {
  const payload = record.payload || {};
  if (record.kind === 'activity') {
    const bits = [];
    if (payload.duration_minutes) bits.push(`${payload.duration_minutes} min`);
    if (payload.distance_km) bits.push(`${payload.distance_km} km`);
    if (payload.intensity) bits.push(String(payload.intensity));
    return { what: payload.title || 'Untitled activity', detail: bits.join(' · ') };
  }
  const first = String(payload.body || '').split('\n')[0];
  return {
    what: payload.title || (first.length > 60 ? `${first.slice(0, 60)}…` : first) || 'Entry',
    detail: payload.mood ? `mood ${payload.mood}` : '',
  };
}

function drawRecent() {
  const list = $('recent');
  list.textContent = '';

  const shown = Array.from(state.records.values())
    .filter((record) => KIND_LABEL[record.kind])
    .sort((a, b) => happenedOn(b).localeCompare(happenedOn(a)))
    .slice(0, 20);

  for (const record of shown) {
    const { what, detail } = describe(record);
    const item = document.createElement('li');

    const kind = document.createElement('span');
    kind.className = 'kind';
    kind.textContent = KIND_LABEL[record.kind];

    const title = document.createElement('span');
    title.className = 'what';
    title.textContent = what;

    const when = document.createElement('span');
    when.className = 'when';
    when.textContent = [happenedOn(record), detail].filter(Boolean).join(' · ');

    item.append(kind, title, when);
    list.append(item);
  }

  const total = state.records.size;
  const others = total - shown.length;
  $('recent-note').textContent = shown.length === 0
    ? (total === 0
        ? 'Nothing has been synced to this account yet. Press Sync now in the desktop application, then check again here.'
        : `Nothing to list here. The ${count(total, 'record')} on this account `
          + 'are kinds this page does not show yet.')
    : (others > 0
        ? `Showing ${shown.length} of ${count(total, 'record')}. The rest are `
          + 'kinds this page does not show yet - training plans, exercises, '
          + 'quests and the others are on the desktop.'
        : `Showing ${count(shown.length, 'record')}, which is all of them.`);
}

async function openHome() {
  show('view-home');
  const account = state.account || JSON.parse(store.getItem('account') || 'null');
  state.account = account;
  $('account-line').textContent = account
    ? `Signed in as ${account.email || 'your account'}.`
    : '';
  await load();
}

async function load() {
  const button = $('refresh');
  button.disabled = true;
  say('Reading from the server…');
  try {
    await pullEverything();
    drawRecent();
    say('');
  } catch (err) {
    // Nothing is cached, so there is nothing to show instead. Say so plainly
    // rather than leaving an empty list that looks like an empty account.
    drawRecent();
    say(`${err.message} Nothing could be read, so this list may be incomplete.`, true);
  } finally {
    button.disabled = false;
  }
}

/* --------------------------------------------------------------- adding */

const DISTANCE_KINDS = new Set(['walk', 'run', 'cycle', 'treadmill']);
const INCLINE_KINDS = new Set(['treadmill']);

function syncActivityFields() {
  const kind = $('activity-type').value;
  const distance = DISTANCE_KINDS.has(kind);
  const incline = INCLINE_KINDS.has(kind);
  $('distance-wrap').hidden = !distance;
  $('incline-wrap').hidden = !incline;
  if (!distance) $('activity-distance').value = '';
  if (!incline) $('activity-incline').value = '';
}

function numberOrNull(id) {
  const raw = $(id).value.trim();
  if (raw === '') return null;
  const value = Number(raw);
  return Number.isFinite(value) ? value : null;
}

async function addActivity(event) {
  event.preventDefault();
  const button = event.target.querySelector('button[type=submit]');
  const title = $('activity-title').value.trim();
  const when = $('activity-date').value;
  if (!title) { say('Give the activity a name.', true); return; }
  if (!when) { say('Choose the day it happened.', true); return; }

  const kind = $('activity-type').value;
  const payload = {
    title,
    activity_type: kind,
    occurred_on: when,
    duration_minutes: Number($('activity-minutes').value || 0),
    distance_km: DISTANCE_KINDS.has(kind) ? numberOrNull('activity-distance') : null,
    incline_percent: INCLINE_KINDS.has(kind) ? numberOrNull('activity-incline') : null,
    intensity: $('activity-intensity').value,
    notes: $('activity-notes').value.trim() || null,
    workout_id: null,
    created_at: stamp(),
  };

  button.disabled = true;
  say('Sending…');
  try {
    await push('activity', payload);
    event.target.reset();
    $('activity-date').value = today();
    syncActivityFields();
    await openHome();
    say('Saved on the server. It will reach your computers on their next sync.');
  } catch (err) {
    say(`${err.message} Nothing was saved.`, true);
  } finally {
    button.disabled = false;
  }
}

async function addJournal(event) {
  event.preventDefault();
  const button = event.target.querySelector('button[type=submit]');
  const body = $('journal-body').value.trim();
  const when = $('journal-date').value;
  if (!body) { say('Write something before sending it.', true); return; }
  if (!when) { say('Choose the day this entry is about.', true); return; }

  const mood = $('journal-mood').value;
  const payload = {
    entry_date: when,
    title: $('journal-title').value.trim() || null,
    body,
    mood: mood === '' ? null : Number(mood),
    is_milestone: $('journal-milestone').checked,
    activity_id: null,
    created_at: stamp(),
    updated_at: stamp(),
  };

  button.disabled = true;
  say('Sending…');
  try {
    await push('journal_entry', payload);
    event.target.reset();
    $('journal-date').value = today();
    await openHome();
    say('Saved on the server. It will reach your computers on their next sync.');
  } catch (err) {
    say(`${err.message} Nothing was saved.`, true);
  } finally {
    button.disabled = false;
  }
}

/* ----------------------------------------------------------------- wire */

function start() {
  $('activity-date').value = today();
  $('journal-date').value = today();

  $('sign-in-form').addEventListener('submit', signIn);
  $('activity-form').addEventListener('submit', addActivity);
  $('journal-form').addEventListener('submit', addJournal);
  $('activity-type').addEventListener('change', syncActivityFields);
  $('sign-out').addEventListener('click', signOut);
  $('refresh').addEventListener('click', load);

  for (const button of document.querySelectorAll('[data-go]')) {
    button.addEventListener('click', () => {
      say('');
      show(button.dataset.go);
    });
  }

  syncActivityFields();

  if (store.getItem('access')) {
    openHome().catch((err) => say(err.message, true));
  } else {
    show('view-sign-in');
  }
}

document.addEventListener('DOMContentLoaded', start);
