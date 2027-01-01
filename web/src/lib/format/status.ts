/**
 * A device's status in the few words of a list's narrow state column (12.8, UI-011, E.59 #5).
 *
 * The words are the API's label (Appendix E.2): this only cuts it. An amber state that has a
 * reason shows the reason alone, and `heard` tells a screen reader that the device is degraded.
 * What follows a dash or stands in brackets, such as why a state is unknown, goes under the word.
 *
 * @example
 * ```ts
 * statusWords({ color: 'amber', label: 'Packet loss' });
 * // { word: 'packet loss', why: null, heard: 'Degraded: ' }
 * ```
 *
 * @packageDocumentation
 */
import type { DeviceRow, StatusView } from '#lib/api/types.ts';

/** The parts of a status in a list. */
export interface StatusWords {
	/** What the badge says beside its icon. */
	word: string;
	/** What stands under the badge, if the label says more. */
	why: string | null;
	/** What a screen reader hears before the word; empty where the word says it all. */
	heard: string;
}

/**
 * Cut a status label for a list.
 *
 * @param status - The API's status.
 * @returns The word, the reason under it, and what is only heard.
 */
export function statusWords(status: Pick<StatusView, 'color' | 'label'>): StatusWords {
	const [, word = status.label, dash, bracket] =
		/^(.*?)(?: — (.*)| \((.*)\))?$/.exec(status.label) ?? [];
	const why = dash ?? bracket ?? null;
	if (status.color !== 'amber' || /^(Ping: )?Unknown$/.test(word)) return { word, why, heard: '' };
	const [, ping = '', reason = word] = /^(Ping: )?(.*)$/.exec(word) ?? [];
	// "Packet loss" goes on after the icon in small letters; "SNMP failing" keeps its capitals.
	const small = /^[A-Z][a-z]/.test(reason)
		? reason.charAt(0).toLowerCase() + reason.slice(1)
		: reason;
	return { word: ping + small, why, heard: 'Degraded: ' };
}

/**
 * Pick the collectors that a list names under the state of a device (E.86 #4).
 *
 * @param positions - Each collector's entry of a device's row.
 * @returns Every one where a person chose for a collector, because the state then rests on some of
 * them alone; else those with a reading. None where that is one, which the state says already.
 */
export function positionsNamed<
	T extends { mode: DeviceRow['positions'][number]['mode']; age: { value?: unknown } }
>(positions: readonly T[]): readonly T[] {
	const chosen = positions.some((p) => p.mode !== 'on');
	const named = chosen ? positions : positions.filter((p) => p.age.value !== null);
	return named.length > 1 ? named : [];
}

/**
 * Say in a list what one collector sees of a device, and what a person chose for it (E.86 #4).
 *
 * @param position - The collector's entry of a device's row.
 * @returns Such as `✔ OK`, `Ping only, ✔ OK` or `Off`.
 */
export function positionWords(
	position: Pick<DeviceRow['positions'][number], 'mode' | 'status'>
): string {
	const { mode, status } = position;
	if (mode === 'off') return status.label;
	const { word, why } = statusWords(status);
	const seen = `${status.icon} ${[word, why].filter(Boolean).join(', ')}`;
	return mode === 'ping' ? `Ping only, ${seen}` : seen;
}
