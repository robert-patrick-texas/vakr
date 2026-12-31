/**
 * The kinds of section of a custom page: their names, and what a person can choose for each
 * (ADR-041; Appendix E.61 #4, E.63 #9).
 *
 * The API has the same table (`vakr.domain.dashboard_kinds`), and refuses a choice that a kind does
 * not take. This one gives the editor its controls and its words.
 *
 * @example
 * ```ts
 * KINDS.devices.looks; // [['radar', 'Radar'], …]
 * ```
 *
 * @packageDocumentation
 */
import type { WidgetIn } from '#lib/api/types.ts';

/** A kind of section. */
export type Kind = WidgetIn['kind'];

/** What a person can choose for a kind. */
export interface KindSpec {
	/** Its name in the editor, and the title of a new section. */
	name: string;
	/** One line on what it shows. */
	about: string;
	/** It is about one device, so only a page for any device can hold it. */
	oneDevice?: true;
	/** Its drawings, the usual one first; a kind with one drawing has none. */
	looks?: readonly (readonly [string, string])[];
	/** It has graphs or a plot, so its height counts. */
	height?: true;
	/** It takes a selection of devices. */
	devices?: true;
	/** It takes a rule for its interfaces. */
	which?: true;
	/** It draws each collector apart, or one at a time. */
	collector?: 'both' | 'one';
	/** Its most rows, graphs or sites, what a new section has, and the word for them. */
	limit?: { most: number; usual: number; noun: string };
}

const PLOTS = [
	['radar', 'Radar'],
	['usual', 'Against usual'],
	['delay_loss', 'Delay and loss'],
	['map', 'Latency map'],
	['bars', 'Ranked bars'],
	['columns', 'Ranked columns'],
	['dots', 'Dots on lines'],
	['squares', 'Squares'],
	['strips', 'Table with strips']
] as const;
const rows = (usual: number, most = 100) => ({ most, usual, noun: 'Rows' });

/** Every kind, in the order in which the editor offers them. */
export const KINDS: Record<Kind, KindSpec> = {
	head: { name: 'Head of the device', about: 'Its state and since when, its place, its comment and its warnings', oneDevice: true },
	key_figures: { name: 'Key figures', about: 'The newest figures of the device', oneDevice: true },
	ping_strips: { name: 'Ping strips', about: 'Its ping over the time range, a strip for each collector', oneDevice: true, collector: 'both' },
	delay_graph: { name: 'Delay graph', about: 'Its delay as a line, as smoke in the colours of its loss, or in steps of colour', oneDevice: true, collector: 'both', height: true, looks: [['line', 'Line'], ['range', 'Smoke'], ['color', 'Colour']] },
	ping_graph: { name: 'Ping graph', about: 'Delay with its spread, jitter and loss in one graph', oneDevice: true, collector: 'both', height: true },
	graph_numbers: { name: 'About these graphs', about: 'The numbers of the ping graphs, their marks, and the CSV and JSON files', oneDevice: true, collector: 'both' },
	facts: { name: 'All facts', about: 'Every fact, and what each collector says', oneDevice: true },
	hardware: { name: 'Hardware', about: 'What the device reports, beside what hirdir declares', oneDevice: true },
	discovery: { name: 'Discovery', about: 'The newest discovery, and the open identity reviews', oneDevice: true },
	devices: { name: 'Devices on a plot', about: 'Radar, latency map, scatter plots, rankings, squares, or a table with strips', devices: true, collector: 'both', height: true, looks: PLOTS },
	site_graphs: { name: 'A graph for each site', about: 'The ping of each site, alone or over the use of its WAN circuits', devices: true, collector: 'both', height: true, looks: [['ping', 'Ping'], ['ping_wan', 'Ping and WAN circuits']], limit: { most: 100, usual: 24, noun: 'Sites' } },
	bands: { name: 'Stacked bands', about: 'What one to four circuits carry together, with the volume of each', collector: 'one', height: true, looks: [['inbound', 'Inbound'], ['outbound', 'Outbound'], ['together', 'Together'], ['three', 'Three graphs']] },
	combined: { name: 'Combined interfaces', about: 'What two to twelve interfaces carry, added up: traffic, use of capacity, packets, errors and drops', collector: 'one', height: true, looks: [['all', 'Every graph'], ['traffic', 'Traffic'], ['use', 'Use of capacity'], ['packets', 'Packets'], ['errors', 'Errors and drops']] },
	group_delay: { name: 'Delay of a group', about: 'The delay of up to eight devices in one graph, a line for each', devices: true, collector: 'one', height: true },
	interface_graphs: { name: 'Interface graphs', about: 'A graph for each interface: traffic, use of capacity, packets, errors, or its state', devices: true, which: true, collector: 'one', height: true, looks: [['traffic', 'Traffic'], ['use', 'Use of capacity'], ['packets', 'Packets'], ['errors', 'Errors and drops'], ['state', 'State over time']], limit: { most: 24, usual: 12, noun: 'Graphs' } },
	interface_table: { name: 'Interface table', about: 'Interfaces with their current values', devices: true, which: true, limit: rows(100, 500) },
	attention: { name: 'Needs attention', about: 'Devices in trouble, the worst first', devices: true, looks: [['names', 'By site, with names'], ['list', 'One line for each device']], limit: rows(25) },
	counts: { name: 'Counts by state', about: 'How many devices are in each state', devices: true },
	wan_circuits: { name: 'WAN circuits', about: 'WAN circuits, those that are down first, then the fullest', devices: true, limit: rows(25) },
	high_priority: { name: 'High-priority interfaces', about: 'High priority interfaces with their current values', devices: true, limit: rows(25) },
	ranking: { name: 'Ranking', about: 'The highest use or the most errors in a window', limit: rows(10, 25) },
	pinned_interfaces: { name: 'Pinned interfaces', about: 'Interfaces that you choose, in your order, with a graph for each' },
	interface_selection: { name: 'Interfaces by filters', about: 'Every interface that fits some filters', limit: rows(25) },
	device_selection: { name: 'Devices by filters', about: 'Every device that fits some filters', limit: rows(25) },
	events: { name: 'Recent events', about: 'What happened last, as on the overview' },
	health: { name: 'Collectors and databases', about: 'The health of vakr itself' },
	browse: { name: 'Browse', about: 'Links to the lists by carrier, region, site, tag and group' },
	site_facts: { name: 'Facts of a site', about: 'The code, the region, the time zone and the description of one site' },
	note: { name: 'Note', about: 'Your own words' }
}; // prettier-ignore

/** Which interfaces a section takes, in the words of the editor (E.61 #9). */
export const WHICH = [
	['wan', 'WAN circuits'],
	['wan_sticky', 'WAN and Sticky'],
	['watched', 'High, Primary, WAN and Sticky'],
	['all', 'Every one'],
	['chosen', 'One by one']
] as const;

/** How many devices of each site a plot draws (E.61 #11). */
export const PER_SITE = [
	['all', 'All'],
	['one', 'One'],
	['two', 'Best and worst two']
] as const;

/**
 * Name the kind of a section, also of one that this release does not know.
 *
 * @param kind - The kind.
 * @returns Its name, such as `Ranking`.
 */
export function kindName(kind: string): string {
	const words = kind.replaceAll('_', ' ');
	return (
		(KINDS as Record<string, KindSpec | undefined>)[kind]?.name ??
		words.charAt(0).toUpperCase() + words.slice(1)
	);
}
