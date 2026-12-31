/**
 * Times shown in vakr's master time zone, never in the browser's own (TIME-003, 12.6, ADR-039).
 *
 * The API sends every time as UTC ISO 8601. The session answer names the
 * master time zone (`masterZone()` in the session store), and each graph
 * and ranking answer names it again (`window.timezone`, E.28 #6), with the
 * subject's site zone beside it when the site has one. Pages format times
 * in that zone, on the 24-hour clock, and name the zone: beside each time
 * (`formatZoned`), or once above a graph (`zoneLabel`). A zone the browser
 * does not know falls back to UTC, and the label says so.
 *
 * @example
 * ```ts
 * formatInstant('2026-10-20T11:20:00Z', 'UTC'); // '2026-10-20 11:20:00'
 * formatZoned('2026-12-10T19:03:22Z', 'America/New_York'); // '2026-12-10 14:03:22 EST'
 * ```
 *
 * @packageDocumentation
 */

const cache = new Map<string, Intl.DateTimeFormat>();

/**
 * Tell whether the browser knows an IANA zone name.
 *
 * @param zone - Such as `America/Chicago`.
 * @returns True when `Intl` accepts it.
 */
export function knownZone(zone: string): boolean {
	try {
		new Intl.DateTimeFormat('en-US', { timeZone: zone });
		return true;
	} catch {
		return false;
	}
}

/**
 * Return a cached formatter for a zone (UTC when the zone is unknown).
 *
 * @param zone - The display zone.
 * @returns A 24-hour, numeric formatter that also gives the zone's short name.
 */
function formatter(zone: string): Intl.DateTimeFormat {
	const name = knownZone(zone) ? zone : 'UTC';
	let f = cache.get(name);
	if (f === undefined) {
		f = new Intl.DateTimeFormat('en-US', {
			timeZone: name,
			year: 'numeric',
			month: '2-digit',
			day: '2-digit',
			hour: '2-digit',
			minute: '2-digit',
			second: '2-digit',
			hourCycle: 'h23',
			timeZoneName: 'short'
		});
		cache.set(name, f);
	}
	return f;
}

/**
 * Split an instant into its parts in a zone.
 *
 * @param iso - UTC ISO 8601 time, a `Date`, or nothing.
 * @param zone - The master time zone.
 * @returns The parts by type, `year` to `timeZoneName`; null for a missing or unreadable time.
 */
function parts(iso: string | Date | null | undefined, zone: string): Record<string, string> | null {
	if (iso === null || iso === undefined) return null;
	const date = typeof iso === 'string' ? new Date(iso) : iso;
	if (Number.isNaN(date.getTime())) return null;
	return Object.fromEntries(
		formatter(zone)
			.formatToParts(date)
			.map((p) => [p.type, p.value])
	);
}

/**
 * Format an instant as `YYYY-MM-DD HH:MM:SS` in a zone.
 *
 * @param iso - UTC ISO 8601 time, or a `Date`.
 * @param zone - The display zone.
 * @returns The formatted time, or `—` for a missing time.
 */
export function formatInstant(iso: string | Date | null | undefined, zone: string): string {
	const p = parts(iso, zone);
	if (p === null) return '—';
	return `${p['year']}-${p['month']}-${p['day']} ${p['hour']}:${p['minute']}:${p['second']}`;
}

/**
 * Format an instant in a zone, with the zone's short name, such as `EST`, `UTC`, or `GMT+1`.
 *
 * @param iso - UTC ISO 8601 time, or a `Date`.
 * @param zone - The master time zone.
 * @returns Such as `2026-12-10 14:03:22 EST`, or `—` for a missing time.
 */
export function formatZoned(iso: string | Date | null | undefined, zone: string): string {
	const p = parts(iso, zone);
	return p === null ? '—' : `${formatInstant(iso, zone)} ${p['timeZoneName']}`;
}

const MONTHS = 'Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec'.split(' ');
/** Each clock time comes once in this long, so a time needs no day beside it. */
const DAY_NAMED_AFTER_MS = 86_400_000;
/** A day this long ago says its year: "Dec 21" would read as the last one. */
const YEAR_NAMED_AFTER_MS = 300 * 86_400_000;

/**
 * Format an instant for a narrow cell: its time in the last 24 hours, else its day.
 *
 * A list read just after midnight then has the times of the evening, and not one day over and over.
 *
 * @param iso - UTC ISO 8601 time.
 * @param zone - The master time zone.
 * @param now - The present; tests pass their own.
 * @param clock - Where there is room: give the day of any time that is not of today, with the time.
 * @returns `09:18` for a time less than 24 hours ago, else `Dec 21`; with `clock`, `09:18` for
 *   today and `Dec 21 09:18` for another day. `2025-12-21` for one of long ago; `—` for a
 *   missing time.
 */
export function shortInstant(
	iso: string | null,
	zone: string,
	now: Date = new Date(),
	clock = false
): string {
	const [day = '—', time = ''] = formatInstant(iso, zone).split(' ');
	if (iso === null || day === '—') return '—';
	const ago = now.getTime() - Date.parse(iso);
	const today = day === formatInstant(now, zone).split(' ')[0];
	if (today || (!clock && ago < DAY_NAMED_AFTER_MS)) return time.slice(0, 5);
	const old = ago > YEAR_NAMED_AFTER_MS;
	const date = old ? day : `${MONTHS[Number(day.slice(5, 7)) - 1]} ${Number(day.slice(8, 10))}`;
	return clock ? `${date} ${time.slice(0, 5)}` : date;
}

/**
 * Name the zone for a disclosure line.
 *
 * @param zone - The display zone.
 * @param siteZone - The subject's site zone, if different.
 * @returns Such as `Times in America/Chicago (site: Europe/Berlin)`.
 */
export function zoneLabel(zone: string, siteZone: string | null = null): string {
	const shown = knownZone(zone) ? zone : `UTC (the browser does not know ${zone})`;
	const site = siteZone && siteZone !== zone ? ` (site zone: ${siteZone})` : '';
	return `Times in ${shown}${site}`;
}

/**
 * Say a window of time: its two ends and its length (E.77).
 *
 * The end leaves out the day or the year that it shares with the start, so the words fit beside the range
 * buttons. The two times are exact; a length of a day or more is to the hour.
 *
 * @param start - Epoch milliseconds.
 * @param end - Epoch milliseconds.
 * @param zone - The display zone.
 * @returns Such as `2026-12-31 19:30 to 22:30, 3 h`, or `2026-12-30 19:30 to 12-31 22:30, 1 d 3 h`.
 */
export function rangeWords(start: number, end: number, zone: string): string {
	const [from = '', to = ''] = [start, end].map((at) =>
		formatInstant(new Date(at), zone).slice(0, 16)
	);
	const shared = [11, 5, 0].find((n) => from.slice(0, n) === to.slice(0, n));
	const exact = Math.round((end - start) / 60_000);
	const minutes = exact < 1440 ? exact : Math.round(exact / 60) * 60;
	const length = [
		[Math.floor(minutes / 1440), 'd'],
		[Math.floor(minutes / 60) % 24, 'h'],
		[minutes % 60, 'min']
	].filter(([count]) => count !== 0);
	return `${from} to ${to.slice(shared)}, ${length.map((part) => part.join(' ')).join(' ')}`;
}

/**
 * Express seconds as a short age.
 *
 * @param seconds - Elapsed seconds, or `null`.
 * @returns Such as `45 s`, `12 min`, `3 h`, `2 d`; `—` when unknown.
 */
export function age(seconds: number | null | undefined): string {
	if (seconds === null || seconds === undefined || !Number.isFinite(seconds)) return '—';
	if (seconds < 90) return `${Math.round(seconds)} s`;
	if (seconds < 5400) return `${Math.round(seconds / 60)} min`;
	if (seconds < 172800) return `${Math.round(seconds / 3600)} h`;
	return `${Math.round(seconds / 86400)} d`;
}
