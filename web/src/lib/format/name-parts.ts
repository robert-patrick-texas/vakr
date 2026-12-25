/**
 * Which part of a device's name may go where there is no room for all of it (UI-011; Appendix E.62 #14).
 *
 * The names of one network often end in the same domain and begin with the same site. What tells two devices
 * apart stands between them. So the domain that the names on a page share is left out first. Then the
 * middle gives way, or the end, but never the letters by which a name differs from the others.
 *
 * @example
 * ```ts
 * nameParts(['hou-dc1-core-sw-01.example.net', 'hou-dc1-core-sw-02.example.net']).get('hou-dc1-core-sw-01.example.net');
 * // { front: '', middle: 'hou-dc1-co', end: 're-sw-01', domain: '.example.net' }
 * ```
 *
 * @packageDocumentation
 */

/** A name in the order of its letters: `front` and `end` are never cut, `middle` is cut last of the two others. */
export interface NameParts {
	front: string;
	middle: string;
	end: string;
	/** The domain that the names share, with its dot; it goes whole. */
	domain: string;
}

/** Letters at the end that stay, also where fewer would tell two names apart. */
const END = 8;
/** A name of so few letters, without its domain, is never cut. */
const WHOLE = 12;
/** The least that a cut takes away: less than this is not worth a sign. */
const LEAST = 5;
/** Longer than this, an end or a front alone is no way to tell two names apart in a narrow cell. */
const SHORT = 14;
/** Names compared with each other one by one; more of them are compared with their neighbors alone. */
const COMPARED = 300;

const labelsOf = (name: string): string[] =>
	/^[\d.]+$/.test(name) || name.includes(':') || name.includes(' ') ? [] : name.split('.').slice(1);

/**
 * How many letters two names have in common.
 *
 * @param a - A name, as letters.
 * @param b - Another one.
 * @param back - Count from the end.
 * @returns The count.
 */
function common(a: string, b: string, back = false): number {
	const most = Math.min(a.length, b.length);
	let n = 0;
	while (n < most && (back ? a.at(-1 - n) === b.at(-1 - n) : a[n] === b[n])) n++;
	return n;
}

/**
 * Find the domain that names share. A name without a domain, such as `core1`, shares any.
 *
 * @param names - Different names.
 * @returns Such as `.example.net`; empty when they share none, or when two of them would read the same without it.
 */
export function sharedDomain(names: readonly string[]): string {
	const lists = names.map(labelsOf).filter((labels) => labels.length > 0);
	const [first = []] = lists;
	const same = (n: number) =>
		lists.every((labels) => labels.length >= n && labels.at(-n) === first.at(-n));
	let count = 0;
	while (count < first.length && same(count + 1)) count++;
	// One name alone shares nothing: only what looks like a domain may go.
	if (count === 0 || (lists.length === 1 && count < 2)) return '';
	const domain = `.${first.slice(-count).join('.')}`;
	const stems = new Set(names.map((name) => stemOf(name, domain)));
	return stems.size === new Set(names).size ? domain : '';
}

const stemOf = (name: string, domain: string): string =>
	domain !== '' && name.endsWith(domain) ? name.slice(0, -domain.length) : name;

/**
 * The most that each name has in common with another one, from one of its ends.
 *
 * @param stems - Different names.
 * @param back - From the end.
 * @returns The count for each name: the names nearest to it in order have the most.
 */
function mostCommon(stems: readonly string[], back: boolean): Map<string, number> {
	const turned = (s: string) => (back ? [...s].reverse().join('') : s);
	const sorted = [...stems].sort((a, b) => (turned(a) < turned(b) ? -1 : 1));
	return new Map(
		sorted.map((s, i) => [
			s,
			Math.max(0, ...[sorted[i - 1], sorted[i + 1]].map((o) => (o ? common(s, o, back) : 0)))
		])
	);
}

/**
 * How many letters must stay at both ends of a name, the fewest that tell it from every other one.
 *
 * @param stem - The name.
 * @param others - The names.
 * @returns The counts.
 */
function bothEnds(stem: string, others: readonly string[]): { front: number; end: number } {
	const like = others
		.filter((o) => o !== stem)
		.map((o) => ({ front: common(stem, o), end: common(stem, o, true) }));
	let best = { front: 0, end: stem.length };
	for (let end = END; end < stem.length; end++) {
		const front = Math.max(0, ...like.filter((o) => o.end >= end).map((o) => o.front + 1));
		if (front + end < best.front + best.end) best = { front, end };
	}
	return best;
}

/**
 * Part every name of a page.
 *
 * @param names - The names on the page.
 * @returns The parts of each name.
 */
export function nameParts(names: Iterable<string>): Map<string, NameParts> {
	const all = [...new Set(names)];
	const domain = sharedDomain(all);
	const stems = [...new Set(all.map((name) => stemOf(name, domain)))];
	const [fronts, ends] = [mostCommon(stems, false), mostCommon(stems, true)];
	return new Map(
		all.map((name) => {
			const stem = stemOf(name, domain);
			const rest = name.slice(stem.length);
			const whole = { front: '', middle: '', end: stem, domain: rest };
			if (stem.length <= WHOLE) return [name, whole];
			let keep = { front: 0, end: Math.max(END, (ends.get(stem) ?? 0) + 1) };
			const front = (fronts.get(stem) ?? 0) + 1;
			if (keep.end > SHORT && front <= SHORT) keep = { front, end: 0 };
			else if (keep.end > SHORT && stems.length <= COMPARED) keep = bothEnds(stem, stems);
			if (stem.length - keep.front - keep.end < LEAST) return [name, whole];
			const at = stem.length - keep.end;
			return [
				name,
				{
					front: stem.slice(0, keep.front),
					middle: stem.slice(keep.front, at),
					end: stem.slice(at),
					domain: rest
				}
			];
		})
	);
}
