/**
 * How a section of a custom page waits for the window: its room before it is drawn, and whether it is
 * taken away again (Appendix E.63 #2).
 *
 * @packageDocumentation
 */
import type { WidgetView } from '#lib/api/types.ts';
import { GRAPH_HEIGHT, PLOT_HEIGHT } from './window.ts';

/** Kinds that read or draw for themselves, for each refresh of the page. */
const DRAWN = new Set([
	'devices',
	'ping_strips',
	'delay_graph',
	'ping_graph',
	'graph_numbers',
	'bands',
	'combined',
	'group_delay'
]);
/** Room of a line of a table, and of a section with a few lines of words, in CSS pixels. */
const LINE = 30;
const WORDS = 120;
/** Room of a ping strip. */
const STRIP = 16;

/**
 * Tell whether a section stays on the page once it was near the window.
 *
 * A plot or a graph asks anew with each refresh, so it goes away when it is far. A table has its rows from the
 * page's own answer. A list of graphs stays too, and each of its graphs comes and goes by itself.
 *
 * @param kind - The kind of the section.
 * @returns False for a plot or a graph.
 */
export function staysDrawn(kind: string): boolean {
	return !DRAWN.has(kind);
}

/**
 * Guess the room of a section before it is first drawn, so that the page moves little when it comes. A section
 * that takes its graphs away while another range loads keeps the room that they had (`KeepRoom`).
 *
 * @param view - The section.
 * @returns CSS pixels.
 */
export function roomOf(view: WidgetView): number {
	if ('rows' in view) return WORDS / 2 + view.rows.length * LINE;
	if ('entries' in view) return WORDS / 2 + view.entries.length * LINE;
	if (!('selection' in view)) return WORDS;
	const rows = view.interfaces.length + view.device_rows.length;
	switch (view.kind) {
		case 'devices':
			return PLOT_HEIGHT[view.height] + WORDS;
		case 'delay_graph':
		case 'ping_graph':
			return GRAPH_HEIGHT[view.height] * Math.max(1, view.collectors.length) + WORDS / 2;
		case 'bands': // one collector, and one graph or three under each other, then the table
			return GRAPH_HEIGHT[view.height] * (view.look === 'three' ? 3 : 1) + WORDS + rows * LINE;
		case 'group_delay': // the graph, and a strip for each device
			return GRAPH_HEIGHT[view.height] + (view.selection?.devices.length ?? 0) * STRIP + WORDS;
		case 'combined': // figures, the graphs (use and errors side by side), a table, and a strip for each
			return (
				GRAPH_HEIGHT[view.height] * (view.look === 'all' ? 3 : 1) + WORDS * 2 + rows * LINE * 2
			);
		case 'interface_graphs':
			return rows * (GRAPH_HEIGHT[view.height] + LINE * 2);
		case 'site_graphs':
			return view.sites.length * (GRAPH_HEIGHT[view.height] + LINE);
		default:
			return WORDS + rows * LINE;
	}
}
