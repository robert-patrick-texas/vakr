/**
 * What a list says of an interface under its name (12.5, E.59 #1).
 *
 * @example
 * ```ts
 * aboutInterface(row.ref); // 'ACME internet · ACME · ACME-1001'
 * ```
 *
 * @packageDocumentation
 */
import type { InterfaceRef } from '#lib/api/types.ts';

/** The orders of the traffic and use columns, for a head with a button for each (E.59 #9). */
export const TRAFFIC_SORTS = [
	{ key: 'traffic', label: 'Traffic', direction: 'descending', words: 'busiest first' },
	{
		key: 'traffic_in',
		label: 'in',
		name: 'Traffic in',
		direction: 'descending',
		words: 'busiest first'
	},
	{
		key: 'traffic_out',
		label: 'out',
		name: 'Traffic out',
		direction: 'descending',
		words: 'busiest first'
	}
] as const;

export const USE_SORTS = [
	{ key: 'utilization', label: 'Use', direction: 'descending', words: 'fullest first' },
	{
		key: 'utilization_in',
		label: 'in',
		name: 'Use in',
		direction: 'descending',
		words: 'fullest first'
	},
	{
		key: 'utilization_out',
		label: 'out',
		name: 'Use out',
		direction: 'descending',
		words: 'fullest first'
	}
] as const;

/** The same for WAN circuits: the main order puts the circuits that are down first (E.59 #8). */
export const WAN_USE_SORTS = [
	{
		...USE_SORTS[0],
		key: 'attention_utilization',
		words: 'circuits that are down first, then the fullest'
	},
	USE_SORTS[1],
	USE_SORTS[2]
] as const;

/** The order of the state column: the page of interfaces starts with it (E.59 #7). */
export const STATE_SORTS = [
	{
		key: 'attention',
		label: 'State',
		direction: 'ascending',
		words: 'watched ports that are down first'
	}
] as const;

/** The two orders of the interface's own column. */
export const NAME_SORTS = [
	{
		key: 'priority',
		label: 'Tier',
		name: 'Interface tier',
		direction: 'ascending',
		words: 'High priority first, then Primary'
	},
	{
		key: 'name',
		label: 'Name',
		name: 'Interface name',
		direction: 'ascending',
		words: 'A to Z'
	}
] as const;

/**
 * The alias, the description where it says more, the carrier and its circuit.
 *
 * @param ref - The interface.
 * @returns The parts it has, or an empty text.
 */
export function aboutInterface(
	ref: Pick<InterfaceRef, 'name' | 'alias' | 'description' | 'carrier' | 'carrier_circuit_id'>
): string {
	const more = ref.description !== ref.name && ref.description !== ref.alias;
	return [ref.alias, more ? ref.description : null, ref.carrier, ref.carrier_circuit_id]
		.filter(Boolean)
		.join(' · ');
}
