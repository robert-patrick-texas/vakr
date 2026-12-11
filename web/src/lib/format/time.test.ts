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
import { formatInstant, formatZoned, zoneLabel } from './time.ts';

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
		session.info = { kind: 'kiosk', name: 'kiosk:wall', role: 'operator', timezone: 'Asia/Tokyo' };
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
