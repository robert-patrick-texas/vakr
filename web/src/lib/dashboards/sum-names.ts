/**
 * The names of the interfaces of a sum, and the warning that two of them may count the same traffic
 * (UI-011, RATE-004; Appendix E.80 #6, #7).
 *
 * @packageDocumentation
 */
import type { InterfaceListRow } from '#lib/api/types.ts';
import { collectorName } from '#lib/format/collector-name.ts';
import { plotName } from '#lib/plots/plot-names.svelte.ts';

/** One interface of a sum, as its page names it. */
export interface Named {
	id: string;
	/** In the room of a graph's key. */
	name: string;
	/** Nothing left out, for a title and a screen reader (E.62 #14). */
	whole: string;
}

/** A port-channel alone: one with a sub-interface, such as `Po1.100`, counts a part of it again. */
const PORT_CHANNEL = /^(port-?channel|po)\s*\d+$/i;

/**
 * Name interfaces so that no two of them read the same.
 *
 * @param rows - The interfaces.
 * @param marked - Name the collector of an interface that the page's own collector does not read. Leave it out
 * where the reader chose one for all of them.
 * @returns The carrier with its circuit ID, where that names one of them alone; else the device with
 * the port. Then the collector, such as `Globex GLX-2002 (West)`.
 */
export function sumNames(rows: readonly InterfaceListRow[], marked = true): Named[] {
	const circuitOf = ({ ref }: InterfaceListRow) =>
		[ref.carrier, ref.carrier_circuit_id].filter(Boolean).join(' ');
	const same = Map.groupBy(rows, circuitOf);
	return rows.map((r) => {
		const circuit = circuitOf(r);
		const alone = circuit !== '' && same.get(circuit)?.length === 1;
		const from = marked && r.position ? ` (${collectorName({ position: r.position })})` : '';
		return {
			id: r.ref.interface_id,
			name: `${alone ? circuit : `${plotName(r.ref.device)} ${r.ref.name}`}${from}`,
			whole: `${alone ? circuit : `${r.ref.device} ${r.ref.name}`}${from}`
		};
	});
}

/**
 * Warn of a port-channel in a sum beside another port of its device: a member of the port-channel would
 * count the same traffic again. vakr does not store the members, so it cannot be sure.
 *
 * @param rows - The interfaces of the sum.
 * @returns A sentence for each such device.
 */
export function countedTwice(rows: readonly InterfaceListRow[]): string[] {
	return [...Map.groupBy(rows, (r) => r.ref.device_id).values()].flatMap((ports) => {
		const [channels, others] = [true, false].map((is) =>
			ports.filter((r) => PORT_CHANNEL.test(r.ref.name) === is).map((r) => r.ref.name)
		);
		if (!channels?.length || !others?.length) return [];
		const device = plotName(ports[0]?.ref.device ?? '');
		return [
			`${device}: ${channels.join(', ')} and ${others.join(', ')} may count the same traffic twice. ` +
				'vakr does not know which ports belong to a port-channel.'
		];
	});
}
