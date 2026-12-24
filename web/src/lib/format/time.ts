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

/**
 * Format an instant for a narrow cell: its time today, else its day.
 *
 * @param iso - UTC ISO 8601 time.
 * @param zone - The master time zone.
 * @param now - The present; tests pass their own.
 * @returns `09:18` for a time of today, else `2026-12-20`; `—` for a missing time.
 */
export function shortInstant(iso: string | null, zone: string, now: Date = new Date()): string {
	const [day, time = ''] = formatInstant(iso, zone).split(' ');
	return day === formatInstant(now, zone).split(' ')[0] ? time.slice(0, 5) : (day ?? '—');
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
