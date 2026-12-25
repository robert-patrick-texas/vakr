/**
 * The devices of the network by state, as the figures of one strip (12.2 item 1; Appendix E.62 #7).
 *
 * @example
 * ```ts
 * stateFigures(overview.devices.by_status)[0]; // { name: 'Down', count: 7, note: 'no answer', … }
 * ```
 *
 * @packageDocumentation
 */
import type { StateCount } from '#lib/api/types.ts';
import type { DeviceQuery } from '#lib/query/reads.ts';
import { isMaintenance, isUnknown } from './trouble.ts';

/** One figure of the strip. */
export interface StateFigure {
	name: string;
	count: number;
	/** Each of the API's states in it, with its count. */
	note: string;
	/** The filter of the device list that finds the same devices. */
	state: NonNullable<DeviceQuery['state']>[number];
}

type Name = 'Down' | 'Degraded' | 'Unknown' | 'Maintenance' | 'OK' | 'Not polled';

/**
 * The figure that a state belongs to, by the same rule as the API's `state` filter (`state_of`).
 *
 * @param s - A state with its count.
 * @returns The figure's name.
 */
function nameOf(s: StateCount): Name {
	if (s.color === 'red') return 'Down';
	if (s.color === 'green') return 'OK';
	if (isUnknown(s.label)) return 'Unknown';
	if (isMaintenance(s.label)) return 'Maintenance';
	return s.bucket === 'offline' ? 'Not polled' : 'Degraded';
}

const STATES: Record<Name, StateFigure['state']> = {
	Down: 'down',
	Degraded: 'degraded',
	Unknown: 'unknown',
	Maintenance: 'maintenance',
	OK: 'ok',
	'Not polled': 'not_polled'
};

/**
 * Say which states a figure holds.
 *
 * @param name - The figure.
 * @param mine - Its states.
 * @param all - Every device.
 * @returns The API's words with the count of each, or what the figure's name does not say.
 */
function noteOf(name: Name, mine: readonly StateCount[], all: number): string {
	const [only] = mine;
	if (!only) return 'none';
	if (mine.length === 1 && only.label === name) return name === 'Down' ? 'no answer' : `of ${all}`;
	return mine
		.map((s) => {
			// "Unknown" and "Maintenance" stand above it already.
			const text = s.label.replace(/^Unknown — /, '').replace(/^Maintenance \((.*)\)$/, '$1');
			return mine.length > 1 ? `${s.count} ${text}` : text;
		})
		.join(', ');
}

/**
 * Turn the counts by state into the figures of the strip.
 *
 * @param states - Every state that the API counts.
 * @returns Six figures in one fixed order; one without a device says "none".
 */
export function stateFigures(states: readonly StateCount[]): StateFigure[] {
	const all = states.reduce((n, s) => n + s.count, 0);
	return (Object.keys(STATES) as Name[]).map((name) => {
		const mine = states.filter((s) => nameOf(s) === name);
		const count = mine.reduce((n, s) => n + s.count, 0);
		return { name, count, note: noteOf(name, mine, all), state: STATES[name] };
	});
}
