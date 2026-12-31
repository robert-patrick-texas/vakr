/**
 * The last answer stays on the screen while the next one loads, but only for the same subject
 * (UI-013, UI-015; Appendix E.63 #8).
 *
 * TanStack Query's own `keepPreviousData` keeps the answer of any key. Under the name of another device
 * that is the wrong device's data. So a read of one device, interface or site names here which part of its
 * key is the subject.
 *
 * @example
 * ```ts
 * const queryKey = ['reachability', id, query] as const;
 * return { queryKey, queryFn, placeholderData: keepSame(queryKey, 2) };
 * ```
 *
 * @packageDocumentation
 */
type Key = readonly unknown[];
type Before = { queryKey: Key } | undefined;

/**
 * Keep the last answer while the first parts of the key stay the same.
 *
 * @param key - The key of the read.
 * @param about - How many of its first parts name the subject.
 * @returns A `placeholderData` function.
 */
export function keepSame(key: Key, about: number) {
	const subject = JSON.stringify(key.slice(0, about));
	return <T>(data: T | undefined, before: Before): T | undefined =>
		before && JSON.stringify(before.queryKey.slice(0, about)) === subject ? data : undefined;
}

/**
 * Keep the last answer about a group while it has the subject that is shown.
 *
 * Graphs are read in groups, and a refresh can put a device into another group. The one that shows it finds
 * it in the answer by its ID.
 *
 * @param key - The key of the read: its name, the IDs of the group, and what else tells answers apart.
 * @param about - How many parts of the key after the IDs must stay the same.
 * @param subject - The ID that is shown; null keeps nothing.
 * @returns A `placeholderData` function.
 */
export function keepAmong(key: Key, about: number, subject: string | null) {
	const rest = (k: Key) => JSON.stringify([k[0], ...k.slice(2, 2 + about)]);
	const same = rest(key);
	return <T>(data: T | undefined, before: Before): T | undefined => {
		const ids = before?.queryKey[1];
		const has = Array.isArray(ids) && subject !== null && ids.includes(subject);
		return before && has && rest(before.queryKey) === same ? data : undefined;
	};
}

/**
 * Keep the last whole set of answers while some of the next set are on their way, or failed.
 *
 * What is added up must be of one window. An old answer of one subject beside new ones of the others would
 * make a wrong sum.
 *
 * @returns A function of what tells sets apart, and the answers of the reads, with nothing for one that has none.
 * It gives the answers to show; nothing while no set was whole.
 */
export function keepWhole<T>() {
	let last: T[] | undefined;
	let set = '';
	return (scope: string, now: readonly (T | undefined)[]): T[] | undefined => {
		const there = now.filter((one) => one !== undefined);
		if (there.length === now.length) last = there;
		else if (scope !== set) last = undefined;
		set = scope;
		return last;
	};
}

/**
 * Keep the last answer about each of several subjects, where one component makes many reads.
 *
 * `createQueries` starts each new key without the answer of the one before. This holds what was last read
 * of each subject until the new answers are there, and lets go of a subject that is not asked for any more.
 *
 * @param idOf - The subject of an answer.
 * @returns A function of what tells sets apart, the subjects, the new answers, and whether some are still
 * on their way. It gives the answers to show, in the order of the subjects.
 */
export function keepEach<T>(idOf: (one: T) => string) {
	let last = new Map<string, T>();
	let set = '';
	return (scope: string, ids: readonly string[], now: readonly T[], waiting: boolean): T[] => {
		const before = waiting && scope === set ? last : new Map<string, T>();
		const fresh = new Map(now.map((one) => [idOf(one), one]));
		set = scope;
		last = new Map(
			ids.flatMap((id): [string, T][] => {
				const one = fresh.get(id) ?? before.get(id);
				return one === undefined ? [] : [[id, one]];
			})
		);
		return [...last.values()];
	};
}
