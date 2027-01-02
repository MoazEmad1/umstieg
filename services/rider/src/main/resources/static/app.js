import {
  between, delay, expected, lines, minutes, needsPlanner, place, platform, problem, staleness, status, stepWalk, time, toText,
} from './text.js';

const PLANNER = 'https://fahrinfo.vbb.de/';
const view = document.getElementById('view');
const top = document.getElementById('top');
const store = window.localStorage;
const ios = /iPhone|iPad|iPod/.test(navigator.userAgent) || (navigator.userAgent.includes('Mac') && navigator.maxTouchPoints > 1);
const installed = window.matchMedia('(display-mode: standalone)').matches || navigator.standalone === true;
let canPush = 'serviceWorker' in navigator && 'PushManager' in window && 'Notification' in window;

let publicKey;
let draft = {};
let installPrompt;
let pushProblem;
let registering;
let drawn = 0;

function h(tag, props, ...children) {
  const element = document.createElement(tag);
  for (const [name, value] of Object.entries(props ?? {})) {
    if (name.startsWith('on')) element.addEventListener(name.slice(2), value);
    else if (value !== null && value !== undefined && value !== false) element.setAttribute(name, value === true ? '' : value);
  }
  element.append(...children.flat(2).filter(child => child !== null && child !== undefined && child !== false));
  return element;
}

class Problem extends Error {
  constructor(status, reason) {
    super(problem(reason));
    this.status = status;
  }
}

async function request(method, path, body, token) {
  let response;
  try {
    response = await fetch(`/api${path}`, {
      method,
      cache: 'no-store',
      headers: { Authorization: `Bearer ${token}`, ...(body && { 'Content-Type': 'application/json' }) },
      body: body && JSON.stringify(body),
    });
  } catch {
    throw new Problem(0, 'offline');
  }
  const answer = await response.json().catch(() => null);
  if (!response.ok) throw new Problem(response.status, answer?.error);
  return answer;
}

async function api(method, path, body) {
  const device = store.getItem('device');
  try {
    return await request(method, path, body, device);
  } catch (e) {
    if (e.status !== 401 || !store.getItem('code')) throw e;
    if (store.getItem('device') === device) {
      registering ??= register(store.getItem('code')).finally(() => { registering = null; });
      await registering;
    }
    return request(method, path, body, store.getItem('device'));
  }
}

async function register(code) {
  const device = toText(crypto.getRandomValues(new Uint8Array(32)));
  try {
    publicKey = (await request('PUT', '/device', { code }, device)).publicKey;
  } catch (e) {
    if (e.status === 403) store.clear();
    throw e;
  }
  store.setItem('device', device);
  store.setItem('code', code);
  if (canPush && Notification.permission === 'granted') subscribe().then(refresh);
}

async function subscribe() {
  pushProblem = null;
  try {
    const { pushManager } = await navigator.serviceWorker.ready;
    let subscription = await pushManager.getSubscription();
    if (subscription && toText(subscription.options.applicationServerKey) !== publicKey) {
      await subscription.unsubscribe();
      subscription = null;
    }
    subscription ??= await pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: publicKey });
    const { endpoint, keys } = subscription.toJSON();
    const { test } = await request('PUT', '/subscription',
      { endpoint, keys, test: store.getItem('tested') !== endpoint }, store.getItem('device'));
    if (test === 'FAILED') pushProblem = "The test alert didn't go through.";
    else store.setItem('tested', endpoint);
  } catch {
    pushProblem = "I couldn't turn on alerts.";
  }
}

async function forget() {
  await request('DELETE', '/device', null, store.getItem('device')).catch(e => {
    if (e.status !== 401) throw e;
  });
  store.clear();
  if (canPush) {
    const registration = await navigator.serviceWorker.getRegistration();
    await (await registration?.pushManager.getSubscription())?.unsubscribe();
  }
}

const german = name => name && h('span', { lang: 'de' }, place(name));

const go = step => { location.hash = step; };

function button(label, action, kind = 'plain', props = {}) {
  return h('button', { type: 'button', class: kind, onclick: event => action(event.currentTarget), ...props }, label);
}

const note = (text, tone = 'quiet', ...more) => h('p', { class: `note ${tone}` }, text, ...more);

const badge = ({ line, mode }) => h('span', { class: `line ${mode.toLowerCase().replace('_', '-')}` }, line);

const outside = (label, url) => h('a', { href: url, target: '_blank', rel: 'noopener' }, label);

function page(title, back, ...content) {
  const heading = h('h1', { tabindex: '-1' }, title);
  top.replaceChildren(...[
    back !== null && button('Back', () => go(back), 'back'),
    heading,
  ].filter(Boolean));
  view.replaceChildren(...content.flat().filter(Boolean));
  window.scrollTo(0, 0);
  heading.focus({ preventScroll: true });
}

async function busy(element, action) {
  element.disabled = true;
  try {
    await action();
  } finally {
    element.disabled = false;
  }
}

function welcome() {
  if (ios && !installed && !draft.stay) {
    page('umstieg', null,
      h('p', { class: 'lead' }, 'I warn you when a connection in Berlin is about to break.'),
      h('h2', null, 'Put it on your home screen first'),
      h('p', null, 'An iPhone only shows alerts from apps on the home screen.'),
      h('ol', { class: 'steps' },
        h('li', null, 'Tap the Share button.'),
        h('li', null, 'Choose “Add to Home Screen”.'),
        h('li', null, 'Open umstieg from there.')),
      button('Continue here without alerts', () => { draft.stay = true; welcome(); }, 'link'));
    return;
  }
  const code = h('input', { id: 'code', type: 'text', autocomplete: 'off', autocapitalize: 'off', spellcheck: 'false', required: true });
  const message = h('p', { class: 'problem', role: 'alert' });
  const open = h('button', { type: 'submit', class: 'main' }, 'Open');
  page('umstieg', null,
    h('p', { class: 'lead' }, 'I warn you when a connection in Berlin is about to break.'),
    h('form', {
      onsubmit: event => {
        event.preventDefault();
        message.textContent = '';
        busy(open, async () => {
          try {
            await register(code.value.trim());
            route();
          } catch (e) {
            message.textContent = e.message;
          }
        });
      },
    },
    h('label', { for: 'code' }, 'Your code'), code, message, open),
    note('This is a test with a few people, so you need a code. There is no account. Your connections are deleted a day after they end.'));
}

function alertsNote() {
  if (ios && !installed) return note('Alerts only work after you add umstieg to your home screen.', 'risk');
  if (!canPush) return note("This browser can't show alerts.", 'risk');
  if (Notification.permission === 'denied') {
    return note('Alerts are blocked. Allow notifications for umstieg in the settings of your phone.', 'risk');
  }
  if (Notification.permission === 'default' || pushProblem) {
    return note(pushProblem ?? "Alerts are off, so I can't warn you.", 'risk',
      button(pushProblem ? 'Try again' : 'Turn on alerts', element => busy(element, async () => {
        if (await Notification.requestPermission() === 'granted') await subscribe();
        await refresh();
      }), 'main'));
  }
  return null;
}

function installNote() {
  if (!installPrompt || installed) return null;
  return note('Put umstieg on your home screen to open it like an app.', 'quiet',
    button('Add it', async () => {
      await installPrompt.prompt();
      installPrompt = null;
      refresh();
    }));
}

function times(leg) {
  if (leg.cancelled) return h('span', { class: 'time' }, h('s', null, time(leg.planned)));
  const late = delay(leg);
  return h('span', { class: 'time' }, time(expected(leg)),
    late !== 0 && h('small', { class: late > 0 ? 'late' : 'early' }, `${late > 0 ? '+' : '−'}${Math.abs(late)}`));
}

function trip(leg, verb) {
  return [times(leg), h('span', { class: 'stop' }),
    h('span', { class: 'trip' }, badge(leg), h('span', { class: 'where' },
      h('span', { class: 'hidden' }, `${verb} `), leg.towards && ['to ', german(leg.towards)], platform(leg) && h('small', null, platform(leg))))];
}

function card(connection, now) {
  const { arrival, departure, state } = connection;
  const { tone, title, detail } = status(connection, now);
  return h('li', { class: `card ${state === 'OVER' ? 'over' : ''}` },
    h('p', { class: 'station' }, german(arrival.station)),
    h('div', { class: 'way' },
      trip(arrival, 'arrives'),
      h('span'), h('span', { class: 'rail' }), h('span', { class: 'walk' }, between(connection)),
      trip(departure, 'leaves')),
    departure.station !== arrival.station && h('p', { class: 'small' }, `The ${departure.line} leaves from ${place(departure.station)}.`),
    h('div', { class: `status ${tone}` }, h('strong', null, title), detail && h('span', null, detail)),
    h('div', { class: 'actions' },
      needsPlanner(connection) && outside('VBB journey planner', PLANNER),
      button('Remove', element => busy(element, async () => {
        await api('DELETE', `/connections/${connection.id}`).catch(e => {
          if (e.status !== 404) throw e;
        });
        await refresh();
      }), 'link', { 'data-key': `remove-${connection.id}`, 'aria-label': `Remove ${arrival.line} to ${departure.line}` })));
}

function home() {
  page('umstieg', null, h('div', { id: 'home' }, h('p', { class: 'small' }, 'Loading')));
  refresh();
}

async function refresh() {
  const list = document.getElementById('home');
  if (!list) return;
  const turn = ++drawn;
  let content;
  try {
    const { checkedAt, connections } = await api('GET', '/connections');
    const now = Date.now();
    const open = connections.filter(c => c.state !== 'OVER');
    const over = connections.filter(c => c.state === 'OVER').reverse();
    const stale = open.length > 0 && staleness(checkedAt, now);
    content = [
      alertsNote(),
      stale && note(stale, 'risk'),
      open.length > 0 && h('ul', { class: 'cards' }, open.map(c => card(c, now))),
      open.length === 0 && h('p', { class: 'lead' },
        'Pick the trip you arrive with and the one you change to. I check the connection 20, 10 and 5 minutes before you arrive, and only write when it is at risk.'),
      open.length < 10 && button('Add a connection', () => go('station'), 'main', { 'data-key': 'add' }),
      over.length > 0 && [h('h2', null, 'Earlier'), h('ul', { class: 'cards' }, over.map(c => card(c, now)))],
      installNote(),
      button('About and my data', () => go('about'), 'link', { 'data-key': 'about' }),
    ];
  } catch (e) {
    if (e.status === 401 || e.status === 403) {
      welcome();
      return;
    }
    content = [note(e.message, 'risk', button('Try again', refresh))];
  }
  if (turn !== drawn) return;
  const key = document.activeElement?.dataset?.key;
  list.replaceChildren(...content.flat().filter(Boolean));
  if (key) list.querySelector(`[data-key="${key}"]`)?.focus({ preventScroll: true });
}

function pickStation() {
  const results = h('ul', { class: 'rows' });
  const message = h('p', { class: 'small', role: 'status' });
  let waiting;
  let asked = 0;
  const search = async text => {
    const turn = ++asked;
    try {
      const names = text.length < 2 ? [] : await api('GET', `/stations?q=${encodeURIComponent(text)}`);
      if (turn !== asked) return;
      message.textContent = text.length >= 2 && names.length === 0 ? 'No station with that name.' : '';
      results.replaceChildren(...names.map(name => h('li', null, button(german(name), () => {
        draft = { station: name };
        go('arrival');
      }, 'row'))));
    } catch (e) {
      if (turn === asked) message.textContent = e.message;
    }
  };
  const input = h('input', {
    id: 'station', type: 'search', autocomplete: 'off', spellcheck: 'false', enterkeyhint: 'search',
    oninput: () => {
      clearTimeout(waiting);
      waiting = setTimeout(() => search(input.value.trim()), 150);
    },
  });
  page('Where do you change?', '', h('label', { for: 'station' }, 'Station'), input, message, results);
  input.focus();
}

function tripList(items, legOf, choose) {
  const all = lines(items.map(legOf));
  const rows = h('ul', { class: 'rows' });
  const chips = h('div', { class: 'chips', role: 'group', 'aria-label': 'Lines' });
  let only = null;
  const draw = () => {
    chips.replaceChildren(...(all.length > 1 ? all : []).map(line => {
      const on = only !== null && only.line === line.line && only.mode === line.mode;
      return h('button', {
        type: 'button', 'aria-pressed': String(on), onclick: () => { only = on ? null : line; draw(); },
      }, badge(line));
    }));
    rows.replaceChildren(...items
      .filter(item => only === null || (legOf(item).line === only.line && legOf(item).mode === only.mode))
      .map(item => {
        const leg = legOf(item);
        const where = [leg.cancelled && 'cancelled', platform(leg), leg.station !== draft.station && place(leg.station)].filter(Boolean).join(', ');
        return h('li', null, h('button', { type: 'button', class: 'row', disabled: leg.cancelled, onclick: () => choose(item) },
          times(leg), badge(leg), h('span', { class: 'where' }, german(leg.towards), where && h('small', null, where))));
      }));
  };
  draw();
  return [chips, rows];
}

async function pickArrival() {
  if (!draft.station) return go('');
  page('Which trip do you arrive with?', 'station', h('p', { class: 'small' }, place(draft.station)), h('p', { class: 'small' }, 'Loading'));
  await show('arrival', async () => {
    const arrivals = await api('GET', `/arrivals?station=${encodeURIComponent(draft.station)}`);
    return arrivals.length === 0
      ? [note('Nothing arrives here in the next hour.')]
      : tripList(arrivals, leg => leg, leg => { draft.arrival = leg; go('departure'); });
  });
  return undefined;
}

async function pickDeparture() {
  const { arrival } = draft;
  if (!arrival) return go('');
  page('Which trip do you change to?', 'arrival',
    h('p', { class: 'small' }, `${arrival.line} arrives at ${time(expected(arrival))}, ${place(draft.station)}`), h('p', { class: 'small' }, 'Loading'));
  await show('departure', async () => {
    const query = new URLSearchParams({ routeId: arrival.routeId, stopId: arrival.stopId, planned: arrival.planned });
    const choices = await api('GET', `/departures?${query}`);
    return choices.length === 0
      ? [note('Nothing leaves here in the ten minutes after you have walked over.')]
      : tripList(choices, choice => choice.departure, choice => {
        draft.choice = choice;
        draft.walkSeconds = choice.walkSeconds;
        go('walk');
      });
  });
  return undefined;
}

async function show(step, load) {
  let content;
  try {
    content = await load();
  } catch (e) {
    content = [note(e.message, 'risk', button('Try again', route))];
  }
  if (location.hash === `#${step}`) view.replaceChildren(view.firstChild, ...content);
}

function pickWalk() {
  const { arrival, choice } = draft;
  if (!choice) return go('');
  const { departure } = choice;
  const message = h('p', { class: 'problem', role: 'alert' });
  const way = h('div', { class: 'way' });
  const value = h('output', { class: 'value' });
  const draw = () => {
    value.textContent = minutes(draft.walkSeconds);
    way.replaceChildren(...[
      trip(arrival, 'arrives'),
      h('span'), h('span', { class: 'rail' }), h('span', { class: 'walk' }, between({ arrival, departure, walkSeconds: draft.walkSeconds })),
      trip(departure, 'leaves')].flat());
    less.disabled = draft.walkSeconds <= 60;
    more.disabled = draft.walkSeconds >= 420;
  };
  const change = direction => () => { draft.walkSeconds = stepWalk(draft.walkSeconds, direction); draw(); };
  const less = button('−', change(-1), 'step', { 'aria-label': 'Less walking time' });
  const more = button('+', change(1), 'step', { 'aria-label': 'More walking time' });
  const pick = leg => ({ routeId: leg.routeId, stopId: leg.stopId, planned: leg.planned, lastStopId: leg.lastStopId });
  page('How long do you walk?', 'departure',
    h('div', { class: 'card' }, h('p', { class: 'station' }, german(draft.station)), way),
    h('div', { class: 'stepper' }, less, value, more),
    h('p', { class: 'small' }, choice.walkListed ? 'VBB lists this walking time.' : 'VBB lists no walking time here, so I start with 3 minutes.'),
    message,
    button('Watch this connection', element => busy(element, async () => {
      message.textContent = '';
      try {
        await api('POST', '/connections', { arrival: pick(arrival), departure: pick(departure), walkSeconds: draft.walkSeconds });
        draft = {};
        location.replace('#');
      } catch (e) {
        message.textContent = e.message;
      }
    }), 'main'));
  draw();
  return undefined;
}

function about() {
  const message = h('p', { class: 'problem', role: 'alert' });
  const really = h('div', { class: 'actions', hidden: true },
    button('Yes, delete it', element => busy(element, async () => {
      try {
        await forget();
        draft = {};
        location.replace('#');
      } catch (e) {
        message.textContent = e.message;
      }
    }), 'danger'),
    button('Keep it', () => { really.hidden = true; ask.hidden = false; }));
  const ask = button('Delete my data', () => { ask.hidden = true; really.hidden = false; }, 'danger');
  page('About', '',
    h('h2', null, 'What you get'),
    h('p', null, 'I estimate how likely you are to catch your connection 20, 10 and 5 minutes before you arrive. The estimate comes from live times and from how such connections went before. It can be wrong, so keep an eye on the displays at the station.'),
    h('h2', null, 'What is stored'),
    h('p', null, 'A random ID, the address your phone gets alerts at, and your connections with your walking time. No name, no location. A connection is deleted a day after it ends, and everything else a day after your last one.'),
    h('p', null, 'To show an alert, your phone uses the service of its maker, for example Apple or Google. The text is encrypted on the way.'),
    ask, really, message,
    h('h2', null, 'Data'),
    h('p', null, 'Timetable and live times: VBB Verkehrsverbund Berlin-Brandenburg GmbH, ',
      outside('CC BY 4.0', 'https://creativecommons.org/licenses/by/4.0/'), '. umstieg is not affiliated with VBB.'),
    h('p', null, outside('How it works and how accurate it is', 'https://github.com/MoazEmad1/umstieg')));
}

function route() {
  if (!store.getItem('device')) return welcome();
  const steps = { '': home, station: pickStation, arrival: pickArrival, departure: pickDeparture, walk: pickWalk, about };
  return (steps[location.hash.slice(1)] ?? home)();
}

async function start() {
  route();
  if (canPush) {
    navigator.serviceWorker.addEventListener('message', refresh);
    canPush = await navigator.serviceWorker.register('sw.js').then(() => true, () => false);
    if (!canPush) refresh();
  }
  if (!store.getItem('device')) return;
  try {
    publicKey = (await api('GET', '/device')).publicKey;
    if (canPush && Notification.permission === 'granted') await subscribe();
    if (pushProblem) refresh();
  } catch {
    refresh();
  }
}

window.addEventListener('hashchange', route);
window.addEventListener('beforeinstallprompt', event => {
  event.preventDefault();
  installPrompt = event;
  refresh();
});
document.addEventListener('visibilitychange', () => document.visibilityState === 'visible' && refresh());
setInterval(() => document.visibilityState === 'visible' && refresh(), 30_000);
start();
