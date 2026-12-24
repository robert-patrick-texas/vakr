/**
 * The state of a port in a list: the API's word, with what a reader wants to know of it
 * (12.5, UI-011, E.56, E.59 #6).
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
import type { LinkView } from '#lib/api/types.ts';
import { formatZoned, shortInstant } from './time.ts';

/** The levels of a watched port that is down and carried traffic lately (E.56 #2). */
const CONCERNS: readonly LinkView['level'][] = ['error', 'warning', 'attention'];
/** The sign and the shared style's family of each level; a sign differs where a colour does. */
const LOOK: Record<LinkView['level'], [icon: string | null, family: string | null]> = {
	good: [null, 't-good'],
	error: ['✖', 't-error'],
	warning: ['◆', 't-warning'],
	attention: ['▲', 't-attention'],
	neutral: ['○', 't-neutral'],
	none: [null, null]
};

/** What a cell shows of a port's state, in two lines. */
export interface PortWords {
	/** The sign beside the word; none for a port that is up, or that nobody watches. */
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
				? (reason ?? 'no reading')
				: down
					? (last ?? (gaps ? 'last traffic not known' : null))
					: null,
		title: title.filter(Boolean).join(' ') || null
	};
}
