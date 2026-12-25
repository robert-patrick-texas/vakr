/**
 * The state of a port: words first, and nothing guessed (12.5, UI-011, E.56, E.58 #16, E.59 #6).
 *
 * @packageDocumentation
 */
import { describe, expect, it } from 'vitest';
import type { LinkView } from '#lib/api/types.ts';
import { lossesText, pairWords, portTimes, portWords } from './ports.ts';
import { shortInstant } from './time.ts';

const ZONE = 'America/Chicago';
const NOW = new Date('2026-12-24T16:00:00Z'); // 10:00 there
const link = (part: Partial<LinkView>): LinkView => ({
	word: 'Down',
	level: 'error',
	since: '2026-12-24T15:18:00Z',
	last_traffic_at: '2026-12-24T15:17:30Z',
	reason: null,
	...part
});

describe('E.59 #6: the state of a port', () => {
	it('says since when a watched port is down, and when its last traffic passed', () => {
		const shown = portWords(link({}), ZONE, NOW);
		expect(shown).toMatchObject({ icon: '✖', family: 't-error', concern: true });
		expect([shown.since, shown.note]).toEqual(['since 09:18', 'last traffic 09:17']);
		expect(shown.title).toBe(
			'Since 2026-12-24 09:18:00 CST. Last traffic 2026-12-24 09:17:30 CST.'
		);
	});

	it('gives the day of an older time, and each level its own sign and family', () => {
		const old = { since: '2026-12-20T03:00:00Z', last_traffic_at: '2026-12-20T02:59:00Z' };
		const amber = portWords(link({ ...old, level: 'attention' }), ZONE, NOW);
		expect([amber.since, amber.note]).toEqual(['since Dec 19', 'last traffic Dec 19']);
		expect(amber).toMatchObject({ icon: '▲', family: 't-attention', concern: true });
		expect(portWords(link({ level: 'warning' }), ZONE, NOW)).toMatchObject({
			icon: '◆',
			family: 't-warning'
		});
		expect(portWords(link({ level: 'neutral' }), ZONE, NOW)).toMatchObject({
			icon: '○',
			family: 't-neutral',
			concern: false
		});
	});

	it('says what is not known, and never guesses it', () => {
		const lost = portWords(
			link({ since: null, last_traffic_at: null, level: 'neutral' }),
			ZONE,
			NOW
		);
		expect([lost.since, lost.note]).toEqual(['since: not known', 'last traffic not known']);
	});
});

describe('E.59 #6: ports that are no fault', () => {
	it('leaves a port that nobody watches plain', () => {
		const other = portWords(link({ level: 'none', last_traffic_at: null }), ZONE, NOW);
		expect(other).toMatchObject({ icon: null, family: null, concern: false });
		expect([other.since, other.note]).toEqual(['since 09:18', null]);
	});

	it('tells a shut port and an unknown one from a lost link', () => {
		const shut = link({ word: 'Admin down', level: 'neutral', last_traffic_at: null });
		expect(portWords(shut, ZONE, NOW)).toMatchObject({
			icon: '○',
			since: 'since 09:18',
			note: null
		});
		const reason = 'the device gives no SNMP answer; the last one was 5 min ago';
		const unknown = link({ word: 'Unknown', level: 'neutral', since: null, reason });
		expect(portWords(unknown, ZONE, NOW)).toMatchObject({
			icon: '?',
			family: 't-neutral',
			note: reason
		});
	});

	it('is quiet for a port that is up', () => {
		const up = portWords(link({ word: 'Up', level: 'good', since: null }), ZONE, NOW);
		expect(up).toMatchObject({
			icon: '✔', // a list leaves it out, and the page of the port has it
			family: 't-good',
			concern: false,
			since: null,
			note: null
		});
	});

	it('shortens a time to its minute for 24 hours, to its day before, and names a year gone by', () => {
		expect(shortInstant('2026-12-24T06:00:00Z', ZONE, NOW)).toBe('00:00');
		// 23:59 of the evening before: at 10:00 no other 23:59 can be meant.
		expect(shortInstant('2026-12-24T05:59:59Z', ZONE, NOW)).toBe('23:59');
		expect(shortInstant('2026-12-23T16:00:01Z', ZONE, NOW)).toBe('10:00');
		expect(shortInstant('2026-12-23T16:00:00Z', ZONE, NOW)).toBe('Dec 23');
		expect(shortInstant('2026-03-05T18:00:00Z', ZONE, NOW)).toBe('Mar 5');
		expect(shortInstant('2025-12-24T18:00:00Z', ZONE, NOW)).toBe('2025-12-24');
		expect(shortInstant(null, ZONE, NOW)).toBe('—');
		expect(shortInstant('2026-12-24T06:00:00Z', ZONE, NOW, true)).toBe('00:00');
		expect(shortInstant('2026-12-24T05:59:59Z', ZONE, NOW, true)).toBe('Dec 23 23:59');
		expect(shortInstant('2025-12-24T18:00:00Z', ZONE, NOW, true)).toBe('2025-12-24 12:00');
	});
});

describe('E.58 #16: the line about a port on its page', () => {
	it('says since when and the last traffic, or the reason why one is not known', () => {
		expect(portTimes(link({ last_traffic_at: '2026-12-24T15:17:00Z' }), ZONE, NOW)).toBe(
			'since 09:18, 42 min; last traffic 09:17'
		);
		const quiet = link({ since: null, last_traffic_at: null, reason: 'last traffic not known' });
		expect(portTimes(quiet, ZONE, NOW)).toBe('last traffic not known');
		expect(portTimes(link({ word: 'Up', level: 'good' }), ZONE, NOW)).toBeNull();
	});

	it('gives the same time as the list, with the clock of another day', () => {
		const old = link({ since: '2026-12-23T15:18:00Z', last_traffic_at: '2026-12-23T15:17:00Z' });
		expect(portWords(old, ZONE, NOW).since).toBe('since Dec 23');
		expect(portTimes(old, ZONE, NOW)).toBe('since Dec 23 09:18, 25 h; last traffic Dec 23 09:17');
	});

	it('says of a state that nobody knows that the pair is only the last one read', () => {
		expect(pairWords(link({}), 'up/down')).toBe('up/down');
		expect(pairWords(link({ word: 'Unknown' }), 'up/up')).toBe('was up/up');
		expect(pairWords(link({ word: 'Unknown' }), null)).toBeNull();
	});
});

describe('E.59 #17: lost telemetry is one trouble, and not one of each port', () => {
	const whole =
		'telemetry unreadable: telemetry database unusable: schema 5 is older than 6; run vakr db migrate';
	const unread = (reason: string) =>
		link({ word: 'Unknown', level: 'neutral', since: null, last_traffic_at: null, reason });

	it('says it in two words in a row and on a line, with the whole in the title', () => {
		for (const reason of [whole, 'no telemetry database yet']) {
			const shown = portWords(unread(reason), ZONE, NOW);
			expect([shown.note, shown.title]).toEqual(['telemetry unavailable', reason]);
			expect(portTimes(unread(reason), ZONE, NOW)).toBe('telemetry unavailable');
		}
	});

	it('keeps every other reason: it is the port’s own', () => {
		const reason = 'the device gives no SNMP answer; the last one was 5 min ago';
		expect(portWords(unread(reason), ZONE, NOW).note).toBe(reason);
		expect(portTimes(unread(reason), ZONE, NOW)).toBe(reason);
	});
});

it('says how often a port lost its link, from twice up (E.62 #28)', () => {
	expect(lossesText(4)).toBe('lost its link 4 times in the last 24 h');
	expect([lossesText(1), lossesText(0), lossesText(null), lossesText(undefined)]).toEqual([
		...[null, null, null, null]
	]);
});
