/**
 * What a plot says beside its marks: what is known to be well, what is not drawn, and what nobody knows
 * (Appendix E.63 #16; UI-014, invariant 1).
 *
 * The words come from the counts of the server, for the collectors that are drawn. "No device stands
 * out" is said only where every device was read and compared.
 *
 * @packageDocumentation
 */
import type { DelayCounts, DelayRow, SelectionView } from '#lib/api/types.ts';
import { markState, SCATTER_MOST, views } from './marks.ts';

/**
 * The counts of what the drawn collectors see.
 *
 * @param selection - The devices of the section.
 * @param who - The collectors that are drawn.
 * @returns The counts of the one collector, or of all of them; null for a section without any.
 */
export function countsFor(
	selection: Pick<SelectionView, 'latency' | 'latency_each'>,
	who: readonly string[]
): DelayCounts | null {
	const each = selection.latency_each ?? [];
	const own = who.length === 1 ? who[0] : null;
	return each.find((c) => c.collector_id === own)?.counts ?? selection.latency ?? null;
}

const some = (n: number, one: string, many: string) =>
	n === 0 ? null : `${n} ${n === 1 ? one : many}`;
const sentences = (parts: readonly (string | null)[]) =>
	parts
		.filter(Boolean)
		.map((s) => `${s}.`)
		.join(' ');

/**
 * Say what the devices of a plot show, in numbers.
 *
 * @param c - The counts.
 * @returns Such as `3 give no answer, 4 are far from their usual delay. 2 have no reading.`
 */
export function countWords(c: DelayCounts): string {
	const odd = [
		some(c.no_answer, 'gives no answer', 'give no answer'),
		some(c.loss, 'loses probes', 'lose probes'),
		some(c.far, 'is far from its usual delay', 'are far from their usual delay'),
		some(c.shaky, 'has much more jitter than usual', 'have much more jitter than usual')
	].filter(Boolean);
	return sentences([
		odd.length > 0 ? odd.join(', ') : allUsual(c) ? 'None stands out' : null,
		some(c.no_reading, 'has no reading', 'have no reading'),
		some(c.usual_unknown, 'has no usual figure yet', 'have no usual figure yet'),
		some(c.quiet, 'is in maintenance or disabled', 'are in maintenance or disabled')
	]);
}

/**
 * Tell whether every device was read, compared, and found within its usual.
 *
 * @param c - The counts.
 * @returns True for nothing but usual devices.
 */
function allUsual(c: DelayCounts): boolean {
	return c.devices > 0 && c.as_usual === c.devices;
}

/** What a scatter plot has to say about. */
export interface Scatter {
	look: string;
	counts: DelayCounts | null;
	/** The devices that were read. */
	rows: readonly DelayRow[];
	/** Those that are drawn. */
	drawn: number;
	who: readonly string[];
	/** A device or some stand for each site, and not every device is asked for. */
	sites: boolean;
	/** Devices that do not stand out are drawn too. */
	normal: boolean;
}

/**
 * Say why a scatter plot has no mark.
 *
 * @param s - What was read.
 * @returns "No device stands out" only where that is known of every device.
 */
export function noneWords(s: Scatter): string {
	const { counts: c, look, rows, who } = s;
	const delay = look === 'usual';
	// A loss or jitter does not matter to "against usual", but each delay must have been compared.
	// Nothing is known of no device: a person may have set this collector to Off for all of them.
	const known =
		c !== null &&
		c.devices > 0 &&
		(allUsual(c) ||
			(delay && c.no_answer + c.no_reading + c.usual_unknown + c.quiet + c.far === 0));
	if (known) return delay ? 'No device is far from its usual delay.' : 'No device stands out.';
	const compared = (row: DelayRow) =>
		views(row, who).some((p) => p.loss_percent !== null) &&
		views(row, who).every(
			(p) => p.loss_percent === null || (p.judged_delay_ms !== null && markState(p) !== 'apart')
		);
	if (s.sites && rows.length > 0 && rows.every(compared))
		return 'The devices that stand for the sites are within their usual. The others are not drawn.';
	return 'Nothing to draw.';
}

/**
 * Say what a scatter plot leaves out, and claim no more than is known.
 *
 * @param s - What was read and drawn.
 * @returns Such as `40 devices are within their usual and not drawn.`; empty with nothing left out.
 */
export function restWords(s: Scatter): string {
	const { counts: c, drawn, look, normal, rows } = s;
	if (!c) return '';
	const over = Math.min(c.stands_out, rows.length) - drawn;
	const more = look === 'usual' && !normal && !s.sites && over > 0 && drawn < SCATTER_MOST;
	return sentences([
		normal
			? null
			: some(
					c.as_usual,
					'device is within its usual and not drawn',
					'devices are within their usual and not drawn'
				),
		more ? `${over} more stand out in another way: see Delay and loss` : null,
		drawn >= SCATTER_MOST ? `The first ${SCATTER_MOST} are drawn, the worst first` : null
	]);
}
