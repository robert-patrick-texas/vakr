/**
 * URL state, ranges, units, links, and refresh policy (12.3, 12.6, E.28, E.31, ADR-035 #6).
 *
 * @packageDocumentation
 */
import { describe, expect, it } from 'vitest';
import { bitRate, count, overCapacity, perMillion, percent } from '#lib/format/units.ts';
import { age, formatInstant, knownZone, zoneLabel } from '#lib/format/time.ts';
import { query, safeNext } from '#lib/links.ts';
import { MAX_RETRIES, retryDelay, shouldRetry } from '#lib/query/policy.ts';
import { ApiFailure } from '#lib/api/errors.ts';
import { ignoredParams, readDeviceFilters, readInterfaceFilters, toQuery } from './filters.ts';
import {
	checkCustom,
	epochToWall,
	readRange,
	rangeParams,
	sameRange,
	wallToEpoch
} from './range.ts';

const UUID = '0190a3c4-0000-7000-8000-00000000002a';

describe('12.3: device and interface filters from the URL', () => {
	it('keeps only values the API accepts', () => {
		const f = readDeviceFilters(
			new URLSearchParams(`bucket=attention&bucket=bogus&sort=evil&site=${UUID}&tag=x&limit=7`)
		);
		expect(f.bucket).toEqual(['attention']);
		expect(f.sort).toBe('status');
		expect(f.site).toBe(UUID);
		expect(f.tag).toBeNull();
		expect(f.region).toBeNull();
		expect(f.limit).toBe(100);
	});

	it('reads freshness, collector, and admin state', () => {
		const f = readDeviceFilters(
			new URLSearchParams(`freshness=stale&freshness=never&collector=${UUID}&admin_state=disabled`)
		);
		expect(f.freshness).toEqual(['stale', 'never']);
		expect(f.collector).toBe(UUID);
		expect(f.admin_state).toBe('disabled');
	});

	it('reads a region, in both lists (META-014)', () => {
		for (const read of [readDeviceFilters, readInterfaceFilters]) {
			expect(read(new URLSearchParams(`region=${UUID}`)).region).toBe(UUID);
			expect(read(new URLSearchParams('region=Americas')).region).toBeNull();
			// The choices are in small letters, so the address is read that way too.
			expect(read(new URLSearchParams(`region=${UUID.toUpperCase()}`)).region).toBe(UUID);
		}
	});

	it('reads the carrier, and no longer its old name (ADR-037)', () => {
		for (const read of [readDeviceFilters, readInterfaceFilters]) {
			const f = read(new URLSearchParams('carrier=Example ISP'));
			expect(f.carrier).toBe('Example ISP');
			expect(toQuery(f, f.sort ?? '')).toBe('carrier=Example+ISP');
			const old = read(new URLSearchParams('provider=Example ISP'));
			expect(toQuery(old, old.sort ?? '')).toBe('');
		}
	});
});

describe('12.3, UI-009: filters written back and read again', () => {
	it('writes back only what differs from the defaults', () => {
		const f = readDeviceFilters(new URLSearchParams('bucket=active&sort=name'));
		expect(toQuery(f, 'status')).toBe('bucket=active&sort=name');
		expect(toQuery(readDeviceFilters(new URLSearchParams('')), 'status')).toBe('');
	});

	it('reads interface filters with WAN and interest', () => {
		const f = readInterfaceFilters(new URLSearchParams('wan=true&interest=primary&sort=traffic'));
		expect(f).toMatchObject({ wan: true, interest: 'primary', sort: 'traffic' });
		const tier = (q: string) => readInterfaceFilters(new URLSearchParams(q)).interest;
		expect([tier('interest=high'), tier('interest=low')]).toEqual(['high', null]);
		expect(readInterfaceFilters(new URLSearchParams('wan=maybe')).wan).toBeUndefined();
		const open = readInterfaceFilters(new URLSearchParams('unclassified=true'));
		expect(open.unclassified).toBe(true); // META-013
		expect(toQuery(open, 'priority')).toBe('unclassified=true');
		expect(
			readInterfaceFilters(new URLSearchParams('unclassified=1')).unclassified
		).toBeUndefined();
	});
});

describe('12.3, E.31: address parameters that a page does not use', () => {
	const ignored = (query: string) => {
		const params = new URLSearchParams(query);
		return ignoredParams(params, readInterfaceFilters(params));
	};

	it('names each one once, and none that the page reads', () => {
		expect(ignored('carrier=a&search=b&wan=false&limit=25')).toEqual({ names: [], more: 0 });
		expect(ignored('provider=a&carrier=b&provider=c')).toEqual({ names: ['provider'], more: 0 });
	});

	it('names a filter whose value the page cannot read', () => {
		const bad = 'region=not-a-uuid&wan=maybe&limit=7&carrier=a';
		expect(ignored(bad).names).toEqual(['region', 'wan', 'limit']);
		const params = new URLSearchParams('bucket=active&bucket=bogus');
		expect(ignoredParams(params, readDeviceFilters(params)).names).toEqual(['bucket']);
		// Nothing was asked for, and capitals in a UUID are read.
		expect(ignored(`region=&site=${UUID.toUpperCase()}`).names).toEqual([]);
	});

	it('does not call a long text ignored: its first 256 characters are used', () => {
		expect(ignored(`search=${'x'.repeat(300)}&carrier=${'Y'.repeat(257)}`).names).toEqual([]);
	});

	it('bounds what it repeats: 5 names of 64 characters, and counts the rest', () => {
		expect(ignored('a&b&c&d&e&f&g')).toEqual({ names: ['a', 'b', 'c', 'd', 'e'], more: 2 });
		expect(ignored('x'.repeat(300)).names).toEqual(['x'.repeat(64)]);
	});

	it('replaces characters that do not print, as the API does', () => {
		expect(ignored('a%0Ab%E2%80%AEc%20d').names).toEqual(['a?b?c d']);
	});
});

describe('12.6, E.28: graph ranges', () => {
	it('defaults to 24h and keeps a preset or a custom range', () => {
		expect(readRange(new URLSearchParams(''))).toEqual({ preset: '24h' });
		expect(rangeParams(readRange(new URLSearchParams('range=400d')))).toEqual({ range: '400d' });
		const custom = readRange(
			new URLSearchParams('start=2026-10-01T00:00:00Z&end=2026-10-02T00:00:00Z')
		);
		expect(rangeParams(custom)).toEqual({
			start: '2026-10-01T00:00:00Z',
			end: '2026-10-02T00:00:00Z'
		});
	});

	it('E.77 #6: tells the range of now from another one, however its times are written', () => {
		const [start, end] = ['2026-12-31T19:30:00.000Z', '2026-12-31T22:30:00.000Z'];
		const now = { preset: null, start, end };
		expect(sameRange({ preset: null, start: '2026-12-31T19:30Z', end }, now)).toBe(true);
		expect(sameRange({ preset: null, start, end: '2026-12-31T22:31:00Z' }, now)).toBe(false);
		expect(sameRange({ preset: '6h' }, { preset: '6h' })).toBe(true);
		expect(sameRange({ preset: '6h' }, { preset: '1h' })).toBe(false);
		expect(sameRange({ preset: '6h' }, now)).toBe(false);
	});

	it('refuses custom ranges outside the E.28 bounds', () => {
		const now = Date.UTC(2026, 9, 20);
		expect(checkCustom(now - 30_000, now, now)).toBe('A range is at least 1 minute.');
		expect(checkCustom(now - 401 * 86_400_000, now, now)).toBe('A range is at most 400 days.');
		expect(checkCustom(now, now + 3_600_000, now)).toBe(
			'A range may end at most 5 minutes from now.'
		);
		expect(checkCustom(now, now - 60_000, now)).toBe('The end must be after the start.');
		expect(checkCustom(now - 3_600_000, now, now)).toBeNull();
	});

	it('converts wall time in the display zone, across daylight saving', () => {
		expect(wallToEpoch('2026-07-01T12:00', 'America/Chicago')).toBe(Date.UTC(2026, 6, 1, 17));
		expect(wallToEpoch('2026-12-01T12:00', 'America/Chicago')).toBe(Date.UTC(2026, 11, 1, 18));
		expect(epochToWall(Date.UTC(2026, 6, 1, 17), 'America/Chicago')).toBe('2026-07-01T12:00');
		expect(Number.isNaN(wallToEpoch('nonsense', 'UTC'))).toBe(true);
	});
});

describe('TIME-003: times in the display zone', () => {
	it('formats in the named zone and falls back to UTC for an unknown one', () => {
		expect(formatInstant('2026-10-20T11:20:00Z', 'America/Chicago')).toBe('2026-10-20 06:20:00');
		expect(formatInstant('2026-10-20T11:20:00Z', 'Mars/Olympus')).toBe('2026-10-20 11:20:00');
		expect(knownZone('Mars/Olympus')).toBe(false);
		expect(zoneLabel('Mars/Olympus')).toContain('UTC (the browser does not know Mars/Olympus)');
		expect(zoneLabel('UTC', 'Europe/Berlin')).toBe('Times in UTC (site zone: Europe/Berlin)');
		expect(formatInstant(null, 'UTC')).toBe('—');
	});

	it('words ages', () => {
		expect([age(30), age(600), age(7200), age(259200), age(null)]).toEqual([
			'30 s',
			'10 min',
			'2 h',
			'3 d',
			'—'
		]);
	});
});

describe('12.6: SI network units; missing is a dash', () => {
	it('formats rates, percentages, and counts', () => {
		expect(bitRate(950)).toBe('950 b/s');
		expect(bitRate(1_250_000)).toBe('1.25 Mb/s');
		expect(bitRate(10e9)).toBe('10.0 Gb/s');
		expect(bitRate(null)).toBe('—');
		expect(percent(42.123)).toBe('42.1%');
		expect(count(12345)).toBe('12,345');
		expect(count(undefined)).toBe('—');
	});

	it('finds use over the capacity in either direction, and never in a missing value (RATE-008)', () => {
		expect(overCapacity([16, 281.2])).toBe(true);
		expect(overCapacity([100, 99.9])).toBe(false);
		expect(overCapacity([null, undefined, '—'])).toBe(false);
	});

	it('never shows a rate per million above zero as 0 (DASH-004)', () => {
		expect(perMillion(0.4)).toBe('0.40');
		expect(perMillion(12.34)).toBe('12.3');
		expect(perMillion(12345.6)).toBe('12,346');
		expect(perMillion(0.0004)).toBe('under 0.01');
		expect(perMillion(0)).toBe('0');
		expect(perMillion(null)).toBe('—');
	});
});

describe('links and sign-in return paths', () => {
	it('builds query strings without empty values', () => {
		expect(query({ a: '1', b: null, c: ['x', 'y'], d: false, e: '' })).toBe('?a=1&c=x&c=y');
	});

	it('returns only to same-origin paths after sign-in', () => {
		expect(safeNext('/devices?bucket=attention')).toBe('/devices?bucket=attention');
		for (const bad of [
			'//evil.example',
			'https://evil.example',
			'/\\evil',
			null,
			'/login?next=/'
		]) {
			expect(safeNext(bad)).toBe('/');
		}
	});
});

describe('ADR-035 #6, E.31: retry policy', () => {
	it('retries a backend outage at most twice, with growing delays', () => {
		const outage = new ApiFailure('unavailable', 503, {});
		expect(shouldRetry(0, outage)).toBe(true);
		expect(shouldRetry(MAX_RETRIES, outage)).toBe(false);
		expect(shouldRetry(0, new ApiFailure('invalid', 422, {}))).toBe(false);
		expect([0, 1, 2, 5].map(retryDelay)).toEqual([1000, 2000, 4000, 4000]);
	});
});
