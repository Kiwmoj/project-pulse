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
/* Where the sign-in is kept on this phone. "Keep me signed in" puts it in
 * localStorage, which survives closing the browser. Without it the sign-in
 * goes in sessionStorage, which is gone when the tab closes. It is only ever
 * in one of the two, never both, so signing out cannot leave a copy behind. */
const SIGN_IN_KEYS = ['access', 'refresh', 'account'];
let store = window.localStorage.getItem('access') !== null
  ? window.localStorage
  : window.sessionStorage;

/** Move the sign-in to where the person asked for it. */
function keepSignedIn(remember) {
  const chosen = remember ? window.localStorage : window.sessionStorage;
  const other = remember ? window.sessionStorage : window.localStorage;
  for (const key of SIGN_IN_KEYS) {
    const value = store.getItem(key);
    if (value !== null) chosen.setItem(key, value);
    other.removeItem(key);
  }
  store = chosen;
}

/** Remove the sign-in from both places, whichever one it was in. */
function forgetSignIn() {
  for (const key of SIGN_IN_KEYS) {
    window.localStorage.removeItem(key);
    window.sessionStorage.removeItem(key);
  }
}

const state = {
  account: null,
  records: new Map(),   // uuid -> record, newest copy of each
};

/* What this particular server allows. Read from /health rather than written
   in here, because the ages are the server's settings and a second copy of
   them would eventually disagree with the first.

   registrationOpen starts null, meaning "not asked yet". Null is not false:
   a server we could not reach is not a server that refuses new accounts, and
   the page says neither thing until it knows. */
const limits = {
  minAge: null,
  consentAge: null,
  registrationOpen: null,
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
  // Nothing to sign out of on the two views you reach before having a
  // session; the confirm view carries a sign-out of its own, in the group of
  // actions it offers, so the header one would be a second copy.
  $('sign-out').hidden = (
    viewId === 'view-sign-in' || viewId === 'view-sign-up' || viewId === 'view-confirm'
  );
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

class Failed extends Error {
  constructor(message, code = '') {
    super(message);
    this.code = code;   // the server's machine-readable "error", when it sent one
  }
}

/* The message to show for a refusal.
 *
 * The server's own errors arrive as {"error": code, "detail": "a sentence"}.
 * FastAPI's request validation does not go through that handler, so a body
 * the schema rejects arrives as {"detail": [ {...}, {...} ]} instead. Reading
 * .detail blindly puts "[object Object]" on the screen, which tells a student
 * nothing. Handle both shapes.
 */
function refusal(payload, status) {
  const detail = payload && payload.detail;
  if (typeof detail === 'string' && detail.trim()) return detail;
  if (Array.isArray(detail)) {
    const first = detail.find((item) => item && typeof item.msg === 'string');
    if (first) {
      const where = Array.isArray(first.loc) ? first.loc[first.loc.length - 1] : '';
      return where
        ? `${first.msg} (${where}).`
        : `${first.msg}.`;
    }
  }
  return `The server refused that (${status}).`;
}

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
    throw new Failed(
      refusal(payload, response.status),
      typeof payload.error === 'string' ? payload.error : '',
    );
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

/* ------------------------------------------------- what this server allows */

/** Ask the server its rules, and shape the sign-up offer to match. */
async function askWhatIsAllowed() {
  try {
    const health = await call('/health', { auth: false });
    if (Number.isFinite(health.min_age)) limits.minAge = health.min_age;
    if (Number.isFinite(health.consent_age)) limits.consentAge = health.consent_age;
    limits.registrationOpen = Boolean(health.registration_open);
  } catch (err) {
    // Leave registrationOpen null. Saying "this server is not taking new
    // accounts" because a phone lost signal for a second would be a lie.
    limits.registrationOpen = null;
  }
  applyLimits();
}

function applyLimits() {
  $('sign-up-offer').hidden = limits.registrationOpen !== true;
  $('sign-up-closed').hidden = limits.registrationOpen !== false;

  $('age-hint').textContent = limits.minAge === null
    ? ''
    : `PULSE accounts are for students aged ${limits.minAge} and over.`
      + (limits.consentAge !== null && limits.consentAge > limits.minAge
          ? ` Under ${limits.consentAge}, a parent or guardian has to approve it.`
          : '');

  syncGuardianField();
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
    keepSignedIn($('keep-signed-in').checked);
    $('password').value = '';
    say('');
    await afterAuth();
  } catch (err) {
    say(err.message, true);
  } finally {
    button.disabled = false;
  }
}

/* Where to go once there is a session.
 *
 * Signing in succeeds before the address is confirmed - deliberately, so the
 * person can get in and see why they are stuck. But the server refuses every
 * sync route until it is, so sending them to the home view would show an
 * empty list under an error. Send them to the view that says what is left to
 * do instead. */
async function afterAuth() {
  const account = state.account;
  if (account && account.can_sync === false) {
    openConfirm();
    return;
  }
  await openHome();
}

/* -------------------------------------------------------------- signing up */

/** The server's own arithmetic: a birthday that has not happened this year
 *  must not round a fifteen year old up to sixteen. The server decides for
 *  real - this only decides whether to show the guardian field. */
function ageFromYear(year) {
  return new Date().getFullYear() - year - 1;
}

function syncGuardianField() {
  const raw = $('new-birth-year').value.trim();
  const year = Number(raw);
  const known = raw !== '' && Number.isInteger(year) && limits.consentAge !== null;
  const needed = known && ageFromYear(year) < limits.consentAge;
  $('guardian-wrap').hidden = !needed;
  if (!needed) $('new-guardian').value = '';
}

async function signUp(event) {
  event.preventDefault();
  const button = event.target.querySelector('button[type=submit]');

  const name = $('new-name').value.trim();
  const email = $('new-email').value.trim();
  const password = $('new-password').value;
  const yearRaw = $('new-birth-year').value.trim();
  const guardian = $('new-guardian').value.trim();

  /* Registering is rate limited to a handful of attempts an hour, so a
     mistake that is obvious here should not cost one of them. The server
     checks all of this again and has the final say. */
  if (!name) { say('Enter the name you want to be called.', true); return; }
  if (!email) { say('Enter your email address.', true); return; }
  if (!password) { say('Choose a password.', true); return; }
  if (password.length < 10) {
    say('Use at least 10 characters in the password.', true);
    return;
  }
  if (!yearRaw) { say('Enter the year you were born.', true); return; }
  const year = Number(yearRaw);
  const thisYear = new Date().getFullYear();
  if (!Number.isInteger(year) || year < thisYear - 120 || year > thisYear) {
    say('Enter the year you were born, as four digits.', true);
    return;
  }
  if (!$('guardian-wrap').hidden && !guardian) {
    say('Enter an email address for your parent or guardian.', true);
    return;
  }

  const body = {
    email,
    password,
    display_name: name,
    birth_year: year,
    device_label: 'Phone browser',
  };
  if (guardian) body.guardian_email = guardian;

  button.disabled = true;
  say('Creating your account…');
  try {
    const answer = await call('/auth/register', {
      method: 'POST',
      auth: false,
      body,
    });
    keep(answer);
    keepSignedIn($('new-keep-signed-in').checked);
    $('new-password').value = '';
    say('');
    openConfirm();
  } catch (err) {
    // If the server disagrees about the age - its clock and this phone's can
    // fall on different sides of a new year - reveal the field it is asking
    // for instead of leaving the person to guess.
    if (err.code === 'guardian_email_required') $('guardian-wrap').hidden = false;
    say(err.message, true);
  } finally {
    button.disabled = false;
  }
}

/* ------------------------------------------------------ confirming email */

function openConfirm() {
  const account = state.account || {};
  show('view-confirm');

  $('confirm-what').textContent = account.email
    ? `Open the email we sent to ${account.email} and follow the link in it.`
    : 'Open the email we sent you and follow the link in it.';

  const waiting = account.guardian_consent_required && !account.guardian_consent_given;
  const line = $('confirm-guardian');
  line.hidden = !waiting;
  line.textContent = waiting
    ? 'A parent or guardian also has to approve this account. They have been '
      + 'sent a link of their own.'
    : '';
}

/** Ask the server what the account looks like now, and keep the answer. */
async function reloadAccount() {
  const account = await authed('/auth/me');
  state.account = account;
  store.setItem('account', JSON.stringify(account));
  return account;
}

async function recheckConfirmation() {
  const button = $('confirm-again');
  button.disabled = true;
  say('Checking…');
  try {
    const account = await reloadAccount();
    if (account.can_sync) {
      say('');
      await openHome();
      return;
    }
    openConfirm();
    say('That is not confirmed yet. Follow the link in the email, then press this again.', true);
  } catch (err) {
    say(err.message, true);
  } finally {
    button.disabled = false;
  }
}

async function resendConfirmation() {
  const button = $('confirm-resend');
  button.disabled = true;
  say('Sending…');
  try {
    const answer = await authed('/auth/resend-verification', { method: 'POST' });
    say(answer.sent
      ? 'Sent. It can take a minute to arrive.'
      : (answer.detail || 'That address is already confirmed.'));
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
  forgetSignIn();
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
  $('sign-up-form').addEventListener('submit', signUp);
  $('activity-form').addEventListener('submit', addActivity);
  $('journal-form').addEventListener('submit', addJournal);
  $('activity-type').addEventListener('change', syncActivityFields);
  $('new-birth-year').addEventListener('input', syncGuardianField);
  $('sign-out').addEventListener('click', signOut);
  $('confirm-sign-out').addEventListener('click', signOut);
  $('confirm-again').addEventListener('click', recheckConfirmation);
  $('confirm-resend').addEventListener('click', resendConfirmation);
  $('refresh').addEventListener('click', load);

  for (const button of document.querySelectorAll('[data-go]')) {
    button.addEventListener('click', () => {
      say('');
      show(button.dataset.go);
    });
  }

  syncActivityFields();
  syncGuardianField();
  askWhatIsAllowed();

  if (store.getItem('access')) {
    // The stored copy of the account can be out of date - the address may
    // have been confirmed on another device since. Ask before deciding which
    // view this person belongs on.
    reloadAccount()
      .then(afterAuth)
      .catch((err) => {
        show('view-sign-in');
        say(err.message, true);
      });
  } else {
    show('view-sign-in');
  }
}

document.addEventListener('DOMContentLoaded', start);
