import assert from 'node:assert/strict';
import { test } from 'node:test';

import {
  between, chance, delay, lines, minutes, nextCheck, place, platform, problem, staleness, status, stepWalk, time, toText,
} from '../../main/resources/static/text.js';

const at = clock => `2027-01-09T${clock}:00Z`;
const now = clock => Date.parse(at(clock));
const leg = (line, planned, more) => ({ line, mode: 'BUS', planned: at(planned), expected: at(planned), cancelled: false, ...more });
const connection = more => ({
  state: 'WATCHED', arrival: leg('U8', '07:30'), departure: leg('M41', '07:36'), walkSeconds: 180, chance: 90,
  scoredMinutesBefore: null, next: null, ...more,
});

test('shows Berlin time in summer and winter', () => {
  assert.equal(time('2027-01-09T07:05:00Z'), '08:05');
  assert.equal(time('2027-07-09T07:05:00Z'), '09:05');
});

test('counts the delay in the minutes a rider sees', () => {
  assert.equal(delay(leg('U8', '07:30', { expected: '2027-01-09T07:33:50Z' })), 3);
  assert.equal(delay(leg('U8', '07:30', { expected: '2027-01-09T07:29:50Z' })), -1);
  assert.equal(delay(leg('U8', '07:30', { expected: null })), 0);
});

test('never promises certainty', () => {
  assert.equal(chance(0), 'Less than 10%');
  assert.equal(chance(40), 'About 40%');
  assert.equal(chance(100), 'More than 90%');
});

test('names the next check', () => {
  const c = connection();
  assert.equal(nextCheck(c, now('07:00')), '08:10');
  assert.equal(nextCheck(c, now('07:12')), '08:20');
  assert.equal(nextCheck({ ...c, scoredMinutesBefore: 20 }, now('07:09')), '08:20');
  assert.equal(nextCheck({ ...c, scoredMinutesBefore: 10 }, now('07:21')), '08:25');
  assert.equal(nextCheck({ ...c, scoredMinutesBefore: 5 }, now('07:25')), null);
  assert.equal(nextCheck(connection({ arrival: leg('U8', '07:30', { expected: at('07:34') }), scoredMinutesBefore: 10 }), now('07:21')), '08:29');
});

test('says what it knows before the first check', () => {
  const c = connection({ state: 'WAITING', chance: null });
  assert.deepEqual(status(c, now('07:00')), { tone: 'quiet', title: 'First check at 08:10', detail: null });
  assert.equal(status(c, now('07:26')).title, 'Checking now');
  const none = { expected: null };
  assert.equal(status({ ...c, arrival: leg('U8', '07:30', none), departure: leg('M41', '07:36', none) }, now('07:00')).detail,
    'There are no live times for these trips yet.');
});

test('announces that a low chance needs a second look', () => {
  assert.deepEqual(status(connection({ scoredMinutesBefore: 20 }), now('07:11')),
    { tone: 'good', title: 'About 90% to catch the M41', detail: 'Next check at 08:20.' });
  assert.deepEqual(status(connection({ scoredMinutesBefore: 20, chance: 70 }), now('07:11')),
    { tone: 'risk', title: 'About 70% to catch the M41', detail: "Next check at 08:20. If it's still this low, I'll alert you." });
  assert.equal(status(connection({ scoredMinutesBefore: 5, chance: 80 }), now('07:26')).detail, 'That was the last check.');
});

test('offers the next trip when a connection breaks', () => {
  const next = leg('M41', '07:46');
  assert.deepEqual(status(connection({ state: 'AT_RISK', chance: 0, next }), now('07:26')),
    { tone: 'risk', title: 'At risk: less than 10% to catch the M41', detail: 'Next M41: 08:46.' });
  assert.equal(status(connection({ state: 'AT_RISK', chance: 30 }), now('07:26')).detail, 'No later M41 in the next 90 minutes.');
  assert.deepEqual(status(connection({ state: 'CANCELLED', departure: leg('M41', '07:36', { cancelled: true }), next }), now('07:26')),
    { tone: 'off', title: 'M41 at 08:36 is cancelled', detail: 'Next M41: 08:46.' });
  assert.deepEqual(status(connection({ state: 'CANCELLED', arrival: leg('U8', '07:30', { cancelled: true }) }), now('07:26')),
    { tone: 'off', title: 'U8 at 08:30 is cancelled', detail: null });
});

test('does not say a cancelled trip has left', () => {
  assert.equal(status(connection({ state: 'OVER' }), now('07:40')).title, 'M41 left at 08:36');
  assert.equal(status(connection({ state: 'OVER', departure: leg('M41', '07:36', { cancelled: true }), chance: null }), now('07:40')).title,
    'M41 at 08:36 was cancelled');
  assert.equal(status(connection({ state: 'TAKEN_BACK' }), now('07:20')).tone, 'quiet');
});

test('compares the walk with the time between the trips', () => {
  assert.equal(between(connection()), '3 min walk, 3 min to spare');
  assert.equal(between(connection({ arrival: leg('U8', '07:30', { expected: at('07:35') }) })), '3 min walk, 2 min short');
  assert.equal(between(connection({ walkSeconds: 150 })), '2.5 min walk, 3 min to spare');
});

test('steps the walk in whole minutes between one and seven', () => {
  assert.equal(stepWalk(180, 1), 240);
  assert.equal(stepWalk(150, 1), 180);
  assert.equal(stepWalk(150, -1), 120);
  assert.equal(stepWalk(60, -1), 60);
  assert.equal(stepWalk(420, 1), 420);
  assert.equal(stepWalk(600, -1), 420);
  assert.equal(minutes(90), '1.5 min');
});

test('lists each line once, trains first', () => {
  const legs = [['BUS', 'M41'], ['U_BAHN', 'U8'], ['BUS', '171'], ['S_BAHN', 'S5'], ['U_BAHN', 'U8'], ['BUS', 'M29']];
  assert.deepEqual(lines(legs.map(([mode, line]) => ({ mode, line }))).map(l => l.line), ['S5', 'U8', '171', 'M29', 'M41']);
});

test('admits when the live data is old', () => {
  assert.equal(staleness(at('07:00'), now('07:03')), null);
  assert.match(staleness(at('07:00'), now('07:05')), /from 08:00/);
  assert.match(staleness(null, now('07:05')), /no live data yet/);
});

test('explains what the server refuses', () => {
  for (const reason of ['wrong code', 'too many wrong codes, try again in a minute', 'arrives too soon',
    'five connections are open already', 'unknown arrival', 'unknown departure', 'offline']) {
    assert.notEqual(problem(reason), problem('anything else'));
  }
});

test('writes platforms and keys', () => {
  assert.equal(platform({ platform: '3' }), 'platform 3');
  assert.equal(platform({ platform: 'Pos. 7' }), 'Pos. 7');
  assert.equal(platform({ platform: '2 (U8)' }), 'platform 2');
  assert.ok(!platform({ platform: null }));
  assert.equal(place('S+U Wittenau (Berlin)'), 'S+U Wittenau');
  assert.equal(place('U Alexanderplatz (Berlin) [Tram]'), 'U Alexanderplatz [Tram]');
  assert.equal(place('Eberswalde, Zoo'), 'Eberswalde, Zoo');
  assert.equal(place('Sonnenallee/Baumschulenstr. (Berlin)'), 'Sonnenallee/\u200bBaumschulenstr.');
  assert.equal(toText(Uint8Array.from([251, 255, 254, 1])), '-__-AQ');
});
