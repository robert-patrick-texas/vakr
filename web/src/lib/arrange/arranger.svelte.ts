/**
 * What an arranged list does with a move: on the screen, to vakr, and back (UI-005, UI-011, LIFE-007,
 * DB-003; Appendix E.62 #15 to #17).
 *
 * A move is saved at once, in one request, with a way to undo it. From the moment that a row is lifted the
 * list keeps the rows as they stood then: its place and the numbers that the request names both rest on what
 * the screen showed, so another person's change is refused and never written over. When the save ends, the
 * list shows the rows that were read again. After a refusal those are the rows as somebody else left them.
 *
 * @example
 * ```ts
 * const order = new Arranger({ rows: () => rows, most: () => 600, save: () => send, focus });
 * await order.moveTo(row, 0, 'up');
 * ```
 *
 * @packageDocumentation
 */
import { announce } from '#lib/a11y/announce.svelte.ts';
import { follow, placeAt } from './dragging.ts';
import { moved, numbersFor, seenFor } from './moves.ts';
import type { ArrangeRow, ArrangerParts, OrderSave } from './parts.ts';
import { orderRefusal } from './refusal.ts';

/** The state of one arranged list. */
export class Arranger {
	readonly #parts: ArrangerParts;
	#draft = $state.raw<ArrangeRow[] | null>(null);
	/** The rows as they stood when a row was lifted. */
	#from = $state.raw<ArrangeRow[] | null>(null);
	/** The row that is lifted by a key or dragged. */
	lifted = $state<string | null>(null);
	/** A save is on its way. */
	busy = $state(false);
	/** What the last save did, in words. */
	said = $state<string | null>(null);
	/** Why the last save was refused. */
	refused = $state<string | null>(null);
	/** The change that undoes the last move. */
	undo = $state.raw<OrderSave | null>(null);

	/**
	 * Build the list's state.
	 *
	 * @param parts - Its rows, its bound, its save and its focus.
	 */
	constructor(parts: ArrangerParts) {
		this.#parts = parts;
	}

	/**
	 * The rows as the screen shows them.
	 *
	 * @returns The order to come while there is one, else the stored one, which stands still while a row is
	 * lifted.
	 */
	get list(): ArrangeRow[] {
		return this.#draft ?? this.#shown;
	}

	/**
	 * The stored order that the screen shows.
	 *
	 * @returns The rows from the moment of lifting, or the newest ones.
	 */
	get #shown(): ArrangeRow[] {
		return this.#from ?? this.#parts.rows();
	}

	/**
	 * The rows among which a row can move.
	 *
	 * @param row - The row.
	 * @param of - The rows to look in.
	 * @returns Its band, in order.
	 */
	bandOf(row: ArrangeRow, of = this.list): ArrangeRow[] {
		return of.filter((r) => r.band === row.band);
	}

	/**
	 * The place of a row in its band.
	 *
	 * @param row - The row.
	 * @param of - The rows to look in.
	 * @returns From 0.
	 */
	placeOf(row: ArrangeRow, of = this.list): number {
		return this.bandOf(row, of).findIndex((r) => r.id === row.id);
	}

	/** Undo the last move, under the same check as any other. */
	takeBack = (): void => {
		if (this.undo) void this.#send(this.undo, 'The move is undone.', null);
	};

	/**
	 * Save numbers, and say what came of it.
	 *
	 * @param change - The numbers, and those that the page showed.
	 * @param words - What to say when it is saved.
	 * @param back - The change that undoes it; null after an undo.
	 */
	async #send(change: OrderSave, words: string, back: OrderSave | null): Promise<void> {
		this.busy = true;
		this.refused = null;
		try {
			await this.#parts.save()(change);
			this.said = words;
			this.undo = back;
			announce(words);
		} catch (error) {
			this.said = null;
			this.undo = null;
			// By the rows that the change rests on: a device that moved away is in no list that is read now.
			const nameOf = (id: string) => change.rows.find((r) => r.id === id)?.name;
			this.refused = orderRefusal(error, nameOf);
			announce(`Not saved. ${this.refused}`);
		} finally {
			this.#draft = this.#from = null;
			this.busy = false;
		}
	}

	/**
	 * Move a row to a place in its band, and save it.
	 *
	 * @param row - The row.
	 * @param place - From 0.
	 * @param control - The control that keeps the keyboard.
	 * @returns When it is saved or refused, and the keyboard is back.
	 */
	async moveTo(row: ArrangeRow, place: number, control: string): Promise<void> {
		const shown = this.#shown;
		const rows = shown.map((r, i) => (r.number === null ? { ...r, rank: i } : r));
		const next = moved(rows, row.id, place);
		const band = this.bandOf(row, next);
		const numbers = numbersFor(band, row.id);
		const at = this.placeOf(row, next) + 1;
		const changes = Object.keys(numbers);
		const most = this.#parts.most();
		if (changes.length === 0 || changes.length > most) {
			this.#draft = this.#from = null;
			if (changes.length > 0) this.refused = `A row can move to the first ${most} places.`;
			announce(this.refused ?? `${row.name} stays at place ${at}.`);
			return this.#parts.focus(row.id, control);
		}
		this.#draft = next;
		this.#from = shown;
		void this.#parts.focus(row.id, control);
		const words = `${row.name} is at place ${at} of ${band.length} now. Saved.`;
		await this.#change(this.bandOf(row, rows), numbers, words);
		await this.#parts.focus(row.id, control);
	}

	/**
	 * Send numbers with what the page showed, and note how to undo them.
	 *
	 * @param rows - The rows that the change rests on.
	 * @param numbers - The numbers that change.
	 * @param words - What to say when they are saved.
	 */
	async #change(
		rows: readonly ArrangeRow[],
		numbers: OrderSave['numbers'],
		words: string
	): Promise<void> {
		const seen = seenFor(rows, numbers, this.#parts.most());
		const before = Object.fromEntries(Object.keys(numbers).map((id) => [id, seen[id] ?? null]));
		const back = { numbers: before, seen: { ...seen, ...numbers }, rows };
		await this.#send({ numbers, seen, rows }, words, back);
	}

	/**
	 * How many rows have a number of our order.
	 *
	 * @returns The count; without one the standard order stands.
	 */
	get numbered(): number {
		return this.list.filter((r) => r.number !== null).length;
	}

	/**
	 * Take every number away, so that the standard order comes back, with a way to undo it.
	 *
	 * @returns When it is saved or refused.
	 */
	clear = async (): Promise<void> => {
		const rows = this.#shown;
		const most = this.#parts.most();
		if (this.busy || this.lifted !== null) return;
		if (this.numbered === 0)
			return void announce('No row has a number: this is the standard order.');
		if (this.numbered > most) {
			this.refused = `${this.numbered} rows have a number, and one change clears ${most} at most.`;
			return void announce(`Not saved. ${this.refused}`);
		}
		const numbers = Object.fromEntries(
			rows.filter((r) => r.number !== null).map((r) => [r.id, null])
		);
		await this.#change(rows, numbers, 'Our order is cleared. The standard order is back.');
	};

	/**
	 * Lift a row, and keep every row as it stands now.
	 *
	 * @param row - The row.
	 */
	#lift(row: ArrangeRow): void {
		this.#from = this.#parts.rows();
		this.lifted = row.id;
	}

	/** Put a lifted row back where it was. */
	#putBack(): void {
		this.lifted = null;
		this.#draft = this.#from = null;
	}

	/**
	 * The keys of a handle: lift, move, put down, put back.
	 *
	 * @param event - The key.
	 * @param row - The row.
	 */
	keys(event: KeyboardEvent, row: ArrangeRow): void {
		const up = this.lifted === row.id;
		const step = { ArrowDown: 1, ArrowUp: -1 }[event.key];
		const press = event.key === ' ' || event.key === 'Enter';
		if (this.busy || !(press || (up && (step || event.key === 'Escape')))) return;
		event.preventDefault();
		if (press && up) {
			const place = this.placeOf(row);
			this.lifted = null;
			void this.moveTo(row, place, 'handle');
		} else if (press) {
			this.#lift(row);
			announce(`${row.name} is lifted. The arrow keys move it, Space puts it down.`);
		} else if (step) {
			this.#shift(row, step);
		} else {
			this.#putBack();
			announce(`${row.name} is back at place ${this.placeOf(row) + 1}.`);
			void this.#parts.focus(row.id, 'handle');
		}
	}

	/**
	 * Move the lifted row one place, on the screen alone.
	 *
	 * @param row - The row.
	 * @param step - 1 down, -1 up.
	 */
	#shift(row: ArrangeRow, step: number): void {
		const place = this.placeOf(row) + step;
		const count = this.bandOf(row).length;
		if (place < 0 || place >= count) return;
		this.#draft = moved(this.list, row.id, place);
		announce(`${row.name}, place ${place + 1} of ${count}`);
		void this.#parts.focus(row.id, 'handle');
	}

	/**
	 * Drag a row by its handle. The rows make room under the pointer, and letting go saves.
	 *
	 * @param event - The press on the handle.
	 * @param row - The row.
	 */
	drag(event: PointerEvent, row: ArrangeRow): void {
		if (event.button !== 0 || this.busy || this.lifted !== null) return;
		this.#lift(row);
		const from = this.placeOf(row);
		follow(event, {
			over: (y) => {
				const ids = this.bandOf(row).map((r) => r.id);
				const boxes = this.#parts.boxes().filter((box) => ids.includes(box.id));
				const place = placeAt(boxes, ids, row.id, y);
				if (place !== this.placeOf(row)) this.#draft = moved(this.list, row.id, place);
			},
			atEnd: this.#parts.more,
			end: (save) => {
				const place = this.placeOf(row);
				this.lifted = null;
				if (save && place !== from) void this.moveTo(row, place, 'handle');
				else this.#putBack();
			}
		});
	}
}
