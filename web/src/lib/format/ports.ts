/**
 * The state of a port: the API's word, with what a reader wants to know of it (12.5, UI-011,
 * E.56, E.58 #16, E.59 #6). Every list and the page of an interface take their sign, their words
 * and their times from here.
 *
 * The word and its level are the API's (`link`), so the web UI, `vakr status` and `vakr tui`
 * agree. This adds the sign and the shared style's family of each level, and says since when
 * a port is down and when its last traffic passed. What the store does not know is said so,
 * never guessed. The level `none` is a port that nobody watches: plain text, no colour.
 *
 * @example
 * ```ts
 * portWords(row.current.link, 'America/Chicago').notes; // ['since 09:18', 'last traffic 09:17']
 * ```
 *
 * @packageDocumentation
 */
import type { LinkView, Reading } from '#lib/api/types.ts';
import { sinceWords } from './since.ts';
import { formatZoned, shortInstant } from './time.ts';

/** The levels of a watched port that is down and carried traffic lately (E.56 #2). */
const CONCERNS: readonly LinkView['level'][] = ['error', 'warning', 'attention'];
/** The sign and the shared style's family of each level; a sign differs where a colour does. */
const LOOK: Record<LinkView['level'], [icon: string | null, family: string | null]> = {
	good: ['✔', 't-good'],
	error: ['✖', 't-error'],
	warning: ['◆', 't-warning'],
	attention: ['▲', 't-attention'],
	neutral: ['○', 't-neutral'],
	none: [null, null]
};

/** What a cell shows of a port's state, in two lines. */
export interface PortWords {
	/** The sign beside the word; none for a port that nobody watches. */
	icon: string | null;
	/** The class of the shared style's family; none for plain text. */
	family: string | null;
	/** Whether the port is down and somebody watches it. */
	concern: boolean;
	/** Beside the word: since when the port is not up. */
	since: string | null;
	/** Under the word, after the admin and oper state: the last traffic, or why nobody knows. */
	note: string | null;
	/** The whole times with their zone, for the title. */
	title: string | null;
}

/** What a row says where the telemetry store can't be read. */
const NO_TELEMETRY = 'telemetry unavailable';
/** How the API begins the whole reason (`vakr.query.detail`). */
const STORE_TROUBLE = /^(telemetry unreadable|no telemetry database)\b/;

/**
 * A reason in the few words that a row has room for (E.59 #17).
 *
 * Lost telemetry is one trouble of vakr, and not one of each port: the notice over the list has the
 * whole reason, and so has the title of each row.
 *
 * @param reason - The API's reason.
 * @returns It, or `telemetry unavailable` for a store that can't be read.
 */
function brief(reason: string): string {
	return STORE_TROUBLE.test(reason) ? NO_TELEMETRY : reason;
}

/**
 * Say what a cell shows of a port's state.
 *
 * @param link - The API's state of the port.
 * @param zone - The master time zone.
 * @param now - The present; tests pass their own.
 * @returns The sign, the family, the times, and the title.
 */
export function portWords(link: LinkView, zone: string, now: Date = new Date()): PortWords {
	const { word, level, since, last_traffic_at: traffic, reason } = link;
	const [icon, family] = LOOK[level];
	const down = word === 'Down';
	// A port that nobody watches says only what is known: "not known" twice is no news there.
	const gaps = down && level !== 'none';
	const last = traffic ? `last traffic ${shortInstant(traffic, zone, now)}` : null;
	const title = [
		since ? `Since ${formatZoned(since, zone)}.` : null,
		traffic ? `Last traffic ${formatZoned(traffic, zone)}.` : null,
		reason
	];
	return {
		// Nobody knows this one, which is not the same as a port that is shut.
		icon: word === 'Unknown' ? '?' : icon,
		family,
		concern: CONCERNS.includes(level),
		since: since ? `since ${shortInstant(since, zone, now)}` : gaps ? 'since: not known' : null,
		note:
			word === 'Unknown'
				? brief(reason ?? 'no reading')
				: down
					? (last ?? (gaps ? 'last traffic not known' : null))
					: null,
		title: title.filter(Boolean).join(' ') || null
	};
}

/** The value of a row's `state`. */
type LinkPair = Reading['value'] | undefined;

/**
 * The admin and oper state beside the word, in small print.
 *
 * @param link - The API's state of the port.
 * @param pair - The `admin/oper` pair that was last read; null when none was.
 * @returns Such as `up/down`. For a state that nobody knows, `was up/up`: it is only the last one
 *   read.
 */
export function pairWords(link: LinkView, pair: LinkPair): string | null {
	if (pair == null) return null;
	return link.word === 'Unknown' ? `was ${pair}` : String(pair);
}

/**
 * Say in one line what is known of a port that is not up, for a page with room: since when and how
 * long, the last traffic, and what is not known. `portWords` has the whole for the title.
 *
 * @param link - The API's state of the port.
 * @param zone - The master time zone.
 * @param now - The present.
 * @returns Such as `since 09:18, 42 min; last traffic 09:17`; null for a port that is up.
 */
export function portTimes(link: LinkView, zone: string, now: Date): string | null {
	if (link.word === 'Up') return null;
	const traffic = link.last_traffic_at;
	const last = traffic ? `last traffic ${shortInstant(traffic, zone, now, true)}` : null;
	const why = link.reason && brief(link.reason);
	const words = [sinceWords(link.since, zone, now), last, why].filter(Boolean);
	return words.length > 0 ? words.join('; ') : null;
}

/**
 * Say that a port lost its link several times in the last 24 hours (E.62 #28). The word of its state says only
 * how it is now: "Up", also a minute after the fourth loss.
 *
 * @param times - How often it lost its link; null when nobody can tell.
 * @returns Such as `lost its link 4 times in the last 24 h`; null for one loss, which "since" and the timeline tell.
 */
export const lossesText = (times: number | null | undefined): string | null =>
	times && times > 1 ? `lost its link ${times} times in the last 24 h` : null;
