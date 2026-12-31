/**
 * Every time in the master time zone, on the 24-hour clock, with the zone named (TIME-003, ADR-039).
 *
 * TIME-T06: the session store names the zone, and pages read it from there,
 * never from the browser. TIME-T07: the formatters name the zone beside each
 * time, follow daylight saving time, and fall back to UTC, named, for a zone
 * the browser does not know.
 *
 * @packageDocumentation
 */
import { afterEach, describe, expect, it } from 'vitest';
import { masterZone, session } from '#lib/api/session.svelte.ts';
import { fetchedAt } from '#lib/state/page-state.ts';
import { formatInstant, formatZoned, rangeWords, zoneLabel } from './time.ts';

const NEW_YORK = 'America/New_York';

describe('TIME-T06: masterZone', () => {
	afterEach(() => {
		session.info = null;
	});

	it('is UTC, named, before the session answer arrives', () => {
		expect(masterZone()).toBe('UTC');
		expect(fetchedAt(Date.UTC(2026, 11, 10, 19, 3, 22))).toBe('19:03:22 UTC');
	});

	it("is the session answer's zone, for people and kiosk displays alike", () => {
		session.info = { kind: 'user', name: 'alice', role: 'operator', timezone: NEW_YORK };
		expect(masterZone()).toBe(NEW_YORK);
		expect(fetchedAt(Date.UTC(2026, 11, 10, 19, 3, 22))).toBe('14:03:22 EST');
		session.info = { kind: 'kiosk', name: 'kiosk:wall', role: 'viewer', timezone: 'Asia/Tokyo' };
		expect(masterZone()).toBe('Asia/Tokyo');
	});
});

describe('TIME-T07: formatZoned', () => {
	it('names the zone on the 24-hour clock and follows daylight saving time', () => {
		expect(formatZoned('2026-12-10T19:03:22Z', NEW_YORK)).toBe('2026-12-10 14:03:22 EST');
		expect(formatZoned('2026-07-01T22:30:00Z', NEW_YORK)).toBe('2026-07-01 18:30:00 EDT');
		expect(formatZoned(new Date(Date.UTC(2026, 11, 10, 0, 5)), 'UTC')).toBe(
			'2026-12-10 00:05:00 UTC'
		);
	});

	it('tells apart the hour that comes twice when clocks go back', () => {
		expect(formatZoned('2026-11-01T05:30:00Z', NEW_YORK)).toBe('2026-11-01 01:30:00 EDT');
		expect(formatZoned('2026-11-01T06:30:00Z', NEW_YORK)).toBe('2026-11-01 01:30:00 EST');
	});

	it('falls back to UTC, named, and shows a dash for no time', () => {
		expect(formatZoned('2026-12-10T19:03:22Z', 'Mars/Olympus')).toBe('2026-12-10 19:03:22 UTC');
		expect(formatZoned(null, NEW_YORK)).toBe('—');
		expect(formatZoned('not a time', NEW_YORK)).toBe('—');
	});

	it('matches formatInstant, and the graph label names the same zone', () => {
		expect(formatInstant('2026-12-10T19:03:22Z', NEW_YORK)).toBe('2026-12-10 14:03:22');
		expect(zoneLabel(NEW_YORK, 'Europe/Berlin')).toBe(
			'Times in America/New_York (site zone: Europe/Berlin)'
		);
	});
});

describe('12.6, E.77 #7: a window of time in words', () => {
	it('says both ends in the display zone and the length, with each day and year once', () => {
		const at = (...of: [number, number, number, number?]) =>
			Date.UTC(2026, of[0] - 1, of[1], of[2], of[3] ?? 0);
		expect(rangeWords(at(12, 31, 19, 30), at(12, 31, 22, 30), 'UTC')).toBe(
			'2026-12-31 19:30 to 22:30, 3 h'
		);
		// The same moments, on both sides of midnight in New York.
		expect(rangeWords(at(12, 31, 3), at(12, 31, 5, 1), NEW_YORK)).toBe(
			'2026-12-30 22:00 to 12-31 00:01, 2 h 1 min'
		);
		expect(rangeWords(at(12, 1, 0), at(12, 3, 0, 5), 'UTC')).toBe(
			'2026-12-01 00:00 to 12-03 00:05, 2 d'
		);
		expect(rangeWords(at(12, 30, 19, 30), at(12, 31, 22, 29), 'UTC')).toBe(
			'2026-12-30 19:30 to 12-31 22:29, 1 d 3 h'
		);
		expect(rangeWords(at(12, 31, 12), at(12, 31, 36), 'UTC')).toBe(
			'2026-12-31 12:00 to 2027-01-01 12:00, 1 d'
		);
	});
});
