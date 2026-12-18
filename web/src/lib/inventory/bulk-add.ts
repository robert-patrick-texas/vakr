/**
 * Bulk add: reading the box of devices, and placing the API's problems on its lines (E.45).
 *
 * The box holds one device a line: a name, then a poll address. A tab, a
 * comma or spaces separate them, so a paste from a spreadsheet, a CSV file
 * or a plain list all work. A cell may be in double quotes (`""` is a quote
 * in it). Blank lines are skipped, and so is a first line that is a header
 * (`name`, or a second cell that says `address`). An IPv6 address has
 * colons, never a separator, so it reads as one cell. More than
 * `MAX_DEVICES` lines are refused before any request.
 *
 * The API names each problem at `body.devices[n].<field>` (the n-th line
 * sent) or at a shared field such as `body.site`; `placeProblems` puts each
 * one on its line of the box or beside its field.
 *
 * @example
 * ```ts
 * readBox('name\taddress\ncore-1\t192.0.2.1').lines; // [{ line: 2, name: 'core-1', address: '192.0.2.1', problem: null }]
 * ```
 *
 * @packageDocumentation
 */
import type { DeviceField } from './edit-forms.ts';

/** Devices one bulk add may hold: the API's bound (E.45 #30). */
export const MAX_DEVICES = 500;
/** The fields every device of a bulk add takes, in the one-device form's order. */
export const SHARED_FIELDS = [
	'site',
	'credential',
	'tags',
	'groups',
	'admin_state',
	'interval',
	'reachability',
	'comment'
] as const satisfies readonly DeviceField[];

/** One device line of the box. */
export interface BoxLine {
	/** Its number in the box, from 1, blank lines counted. */
	line: number;
	name: string;
	address: string;
	/** Why it can't be sent, or `null`. */
	problem: string | null;
}

/** What the box holds. */
export interface Box {
	lines: BoxLine[];
	/** More than `MAX_DEVICES` lines: nothing may be sent. */
	tooMany: boolean;
}

/** A problem the API names: `body.devices[2].address` or `body.site`. */
export interface Named {
	field: string;
	message: string;
}

/** The API's problems, placed. */
export interface Placed {
	/** By line number in the box. */
	lines: Map<number, string[]>;
	/** By shared field. */
	fields: Record<string, string>;
	/** About the whole list. */
	other: string[];
}

/**
 * Say a count with its noun, such as `1 device` or `2 devices`.
 *
 * @param n - The count.
 * @param noun - The noun in the singular.
 * @returns The phrase.
 */
export function some(n: number, noun: string): string {
	return `${n} ${noun}${n === 1 ? '' : 's'}`;
}

/**
 * Split one line into its cells, trimmed.
 *
 * @param text - The line.
 * @returns The cells: by tab if it has one, else by comma, else by spaces.
 */
export function cells(text: string): string[] {
	const tab = text.includes('\t');
	const comma = !tab && text.includes(',');
	const split = (c: string) => (tab ? c === '\t' : comma ? c === ',' : /\s/.test(c));
	const found: string[] = [];
	let cell = '';
	let quoted = false;
	for (let i = 0; i < text.length; i++) {
		const c = text.charAt(i);
		if (quoted && c === '"' && text.charAt(i + 1) === '"') {
			cell += c;
			i++;
		} else if (c === '"' && (quoted || cell.trim() === '')) {
			quoted = !quoted;
			cell = quoted ? '' : cell;
		} else if (!quoted && split(c)) {
			found.push(cell.trim());
			cell = '';
		} else {
			cell += c;
		}
	}
	found.push(cell.trim());
	if (!tab && !comma) return found.filter((c) => c !== '');
	while (found.length && found.at(-1) === '') found.pop(); // a spreadsheet's empty last columns
	return found;
}

/**
 * Say what is wrong with a line's cells, if anything.
 *
 * @param found - Its cells.
 * @returns The problem, or `null`.
 */
function problemOf(found: string[]): string | null {
	if (found.length > 2) return 'More than a name and an address.';
	if (!found[0]) return 'No name.';
	return found[1] ? null : 'No address.';
}

/**
 * Read the box.
 *
 * @param text - What the admin typed or pasted.
 * @returns Its device lines, each with its problem.
 */
export function readBox(text: string): Box {
	const lines: BoxLine[] = [];
	let first = true;
	for (const [n, raw] of text.split(/\r\n|\r|\n/).entries()) {
		if (raw.trim() === '') continue;
		const found = cells(raw);
		const header = /^(device\s*)?name$/i.test(found[0] ?? '') || /address/i.test(found[1] ?? '');
		if (first && header) {
			first = false;
			continue;
		}
		first = false;
		const [name = '', address = ''] = found;
		lines.push({ line: n + 1, name, address, problem: problemOf(found) });
	}
	return { lines, tooMany: lines.length > MAX_DEVICES };
}

/**
 * Place each problem the API named on its line of the box, or beside its field.
 *
 * @param named - The API's problems.
 * @param sent - The lines sent, in order.
 * @returns The problems by line, by field, and for the whole list.
 */
export function placeProblems(named: readonly Named[], sent: readonly BoxLine[]): Placed {
	const placed: Placed = { lines: new Map(), fields: {}, other: [] };
	const words = (m: string) =>
		m.replace(/devices\[(\d+)\]/g, (all, n: string) => {
			const line = sent[Number(n)]?.line;
			return line ? `line ${line}` : all;
		});
	for (const { field, message } of named) {
		const at = /^body\.devices(?:\[(\d+)\]|\.(\d+))/.exec(field); // ours, or the body's bounds
		const line = at ? sent[Number(at[1] ?? at[2])]?.line : undefined;
		const key = field.replace(/^body\.?/, '');
		if (line !== undefined) {
			placed.lines.set(line, [...(placed.lines.get(line) ?? []), words(message)]);
		} else if (key !== '' && !key.startsWith('devices')) {
			placed.fields[key] = words(message);
		} else {
			placed.other.push(words(message));
		}
	}
	return placed;
}
