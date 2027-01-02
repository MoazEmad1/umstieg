const CHECKS = [20, 10, 5];
const MODES = ['S_BAHN', 'U_BAHN', 'TRAM', 'BUS', 'FERRY', 'REGIONAL'];
const MINUTE = 60_000;
const clock = new Intl.DateTimeFormat('en-GB', { timeZone: 'Europe/Berlin', hour: '2-digit', minute: '2-digit' });

export const time = iso => clock.format(new Date(iso));

export const expected = leg => leg.expected ?? leg.planned;

const minute = iso => Math.floor(Date.parse(iso) / MINUTE);

export const delay = leg => (leg.expected ? minute(leg.expected) - minute(leg.planned) : 0);

export function platform(leg) {
  const name = leg.platform?.replace(/ \(.*\)$/, '');
  return name && (/^\d/.test(name) ? `platform ${name}` : name);
}

export const place = name => name.replace(' (Berlin)', '').replaceAll('/', '/\u200b');

export function chance(percent) {
  if (percent === 0) return 'Less than 10%';
  if (percent === 100) return 'More than 90%';
  return `About ${percent}%`;
}

export function nextCheck(connection, now) {
  const arrival = Date.parse(expected(connection.arrival));
  const done = connection.scoredMinutesBefore ?? Infinity;
  const left = CHECKS.find(minutes => minutes < done && arrival - minutes * MINUTE > now);
  return left ? time(arrival - left * MINUTE) : null;
}

export function status(connection, now) {
  const { arrival, departure } = connection;
  switch (connection.state) {
    case 'WAITING': {
      const next = nextCheck(connection, now);
      const live = arrival.expected || departure.expected;
      return {
        tone: 'quiet',
        title: next ? `First check at ${next}` : 'Checking now',
        detail: live ? null : 'There are no live times for these trips yet.',
      };
    }
    case 'WATCHED': {
      const next = nextCheck(connection, now);
      const low = connection.chance < 75;
      return {
        tone: low ? 'risk' : 'good',
        title: `${chance(connection.chance)} to catch the ${departure.line}`,
        detail: next
          ? `Next check at ${next}.${low ? " If it's still this low, I'll alert you." : ''}`
          : 'That was the last check.',
      };
    }
    case 'AT_RISK':
      return {
        tone: 'risk',
        title: `At risk: ${chance(connection.chance).toLowerCase()} to catch the ${departure.line}`,
        detail: later(connection),
      };
    case 'CANCELLED': {
      const off = arrival.cancelled ? arrival : departure;
      return {
        tone: 'off',
        title: `${off.line} at ${time(off.planned)} is cancelled`,
        detail: arrival.cancelled ? null : later(connection),
      };
    }
    case 'TAKEN_BACK':
      return {
        tone: 'quiet',
        title: 'Cancelled, then running again',
        detail: "I've stopped checking this connection.",
      };
    default:
      return {
        tone: 'quiet',
        title: departure.cancelled
          ? `${departure.line} at ${time(departure.planned)} was cancelled`
          : `${departure.line} left at ${time(expected(departure))}`,
        detail: connection.chance === null ? null : `Last check: ${chance(connection.chance).toLowerCase()}.`,
      };
  }
}

function later({ departure, next }) {
  return next
    ? `Next ${next.line}: ${time(expected(next))}.`
    : `No later ${departure.line} in the next 90 minutes.`;
}

export const needsPlanner = connection => ['AT_RISK', 'CANCELLED'].includes(connection.state);

export function between(connection) {
  const gap = minute(expected(connection.departure)) - minute(expected(connection.arrival));
  const spare = Math.floor(gap - connection.walkSeconds / 60);
  const walk = `${minutes(connection.walkSeconds)} walk`;
  if (spare < 0) return `${walk}, ${-spare} min short`;
  return `${walk}, ${spare} min to spare`;
}

export const minutes = seconds => `${Math.round(seconds / 30) / 2} min`;

export function stepWalk(seconds, direction) {
  const next = direction > 0 ? Math.floor(seconds / 60) * 60 + 60 : Math.ceil(seconds / 60) * 60 - 60;
  return Math.min(420, Math.max(60, next));
}

export function lines(legs) {
  const seen = new Map();
  for (const { line, mode } of legs) seen.set(`${mode} ${line}`, { line, mode });
  return [...seen.values()].sort((a, b) => MODES.indexOf(a.mode) - MODES.indexOf(b.mode)
    || a.line.localeCompare(b.line, 'de', { numeric: true }));
}

export function staleness(checkedAt, now) {
  if (!checkedAt) return "There's no live data yet, so I can't warn you.";
  if (now - Date.parse(checkedAt) < 4 * MINUTE) return null;
  return `The last live data is from ${time(checkedAt)}. Until there's new data, I can't warn you.`;
}

export function problem(reason) {
  return {
    'wrong code': "That code isn't right.",
    'too many wrong codes, try again in a minute': 'Too many wrong codes. Try again in a minute.',
    'arrives too soon': 'That trip arrives in less than 5 minutes. Pick a later one.',
    'five connections are open already': 'You already have five open connections. Remove one first.',
    'unknown arrival': 'That trip is no longer in the timetable. Please start again.',
    'unknown departure': 'That departure is no longer available. Please pick another one.',
    offline: "I can't reach the server. Check your connection and try again.",
  }[reason] ?? 'Something went wrong. Please try again.';
}

export const toText = bytes =>
  btoa(String.fromCharCode(...new Uint8Array(bytes))).replaceAll('+', '-').replaceAll('/', '_').replaceAll('=', '');
