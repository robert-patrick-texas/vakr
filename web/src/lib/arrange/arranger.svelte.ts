/**
 * What an arranged list does with a move: on the screen, to vakr, and back (UI-005, UI-011, LIFE-007,
 * DB-003; Appendix E.62 #15 to #17).
 *
 * A move is saved at once, in one request, with a way to undo it. While a row is lifted, or a save is on
 * its way, the list shows the order to come; when the save ends, it shows the rows that were read again.
 * After a refusal those are the rows as somebody else left them.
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
import { moved, numbersFor, seenFor, type Placeable } from './moves.ts';
import { orderRefusal } from './refusal.ts';

/** A row with what stands beside its name. */
export interface ArrangeRow extends Placeable {
	/** A few words, such as its kind or its description. */
	about: string;
}

/** One change: the new numbers, and those that the page showed. */
export interface OrderSave {
	numbers: Record<string, number | null>;
	seen: Record<string, number | null>;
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
}

/** The state of one arranged list. */
export class Arranger {
	readonly #parts: ArrangerParts;
	#draft = $state.raw<ArrangeRow[] | null>(null);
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
	 * @returns The order to come while there is one, else the stored one.
	 */
	get list(): ArrangeRow[] {
		return this.#draft ?? this.#parts.rows();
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
			const nameOf = (id: string) => this.#parts.rows().find((r) => r.id === id)?.name;
			this.refused = orderRefusal(error, nameOf);
			announce(`Not saved. ${this.refused}`);
		} finally {
			this.#draft = null;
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
		const rows = this.#parts.rows().map((r, i) => (r.number === null ? { ...r, rank: i } : r));
		const next = moved(rows, row.id, place);
		const band = this.bandOf(row, next);
		const numbers = numbersFor(band, row.id);
		const at = this.placeOf(row, next) + 1;
		const changes = Object.keys(numbers);
		const most = this.#parts.most();
		if (changes.length === 0 || changes.length > most) {
			this.#draft = null;
			if (changes.length > 0) this.refused = `A row can move to the first ${most} places.`;
			announce(this.refused ?? `${row.name} stays at place ${at}.`);
			return this.#parts.focus(row.id, control);
		}
		this.#draft = next;
		const seen = seenFor(this.bandOf(row, rows), numbers, most);
		const before = Object.fromEntries(changes.map((id) => [id, seen[id] ?? null]));
		const back = { numbers: before, seen: { ...seen, ...numbers } };
		void this.#parts.focus(row.id, control);
		const words = `${row.name} is at place ${at} of ${band.length} now. Saved.`;
		await this.#send({ numbers, seen }, words, back);
		await this.#parts.focus(row.id, control);
	}

	/** Put a lifted row back where it was. */
	#putBack(): void {
		this.lifted = null;
		this.#draft = null;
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
			this.lifted = row.id;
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
		if (event.button !== 0 || this.busy) return;
		const from = this.placeOf(row);
		const over = (e: PointerEvent) => {
			const under = document.elementFromPoint(e.clientX, e.clientY)?.closest<HTMLElement>('tr');
			const target = this.list.find((r) => r.id === under?.dataset['row']);
			if (!target || target.id === row.id || target.band !== row.band) return;
			this.lifted = row.id;
			this.#draft = moved(this.list, row.id, this.placeOf(target));
		};
		const watch = new AbortController();
		const { signal } = watch;
		const stop = (save: boolean) => {
			watch.abort();
			const place = this.placeOf(row);
			this.lifted = null;
			if (save && place !== from) void this.moveTo(row, place, 'handle');
			else this.#putBack();
		};
		// On the window: the handle's own row moves while it is dragged.
		window.addEventListener('pointermove', over, { signal });
		window.addEventListener('pointerup', () => stop(true), { signal });
		window.addEventListener('pointercancel', () => stop(false), { signal });
		window.addEventListener('keydown', (e) => e.key === 'Escape' && stop(false), { signal });
	}
}
