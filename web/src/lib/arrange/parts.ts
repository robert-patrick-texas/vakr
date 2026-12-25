/**
 * What an arranged list is made of: its rows, a change, and what the arranger needs of the page (E.62 #15
 * to #17).
 *
 * @packageDocumentation
 */
import type { RowBox } from './dragging.ts';
import type { Placeable } from './moves.ts';

/** A row with what stands beside its name. */
export interface ArrangeRow extends Placeable {
	/** A few words, such as its kind or its description. */
	about: string;
}

/** One change: the new numbers, and what the page showed. */
export interface OrderSave {
	numbers: Record<string, number | null>;
	seen: Record<string, number | null>;
	/** The rows that the change rests on, as the page showed them. */
	rows: readonly ArrangeRow[];
}

/** Where a list comes from and goes to. */
export interface ArrangerParts {
	/** Every row in our order, band by band. */
	rows: () => ArrangeRow[];
	/** The most rows that one request may name. */
	most: () => number;
	/** Sends a change, and reads the rows again before it ends, also when it is refused. */
	save: () => (change: OrderSave) => Promise<void>;
	/** Puts the keyboard on a control of a row. */
	focus: (id: string, control: string) => Promise<void>;
	/** The rows on the screen, from the top. */
	boxes: () => RowBox[];
	/** Shows more rows of a long list, if there are any. */
	more: () => void;
}
