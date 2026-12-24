/**
 * A gate for the requests of a page with many graphs: only so many run at one time
 * (Appendix E.61 #16, E.63 #3).
 *
 * The others wait in the order in which they came. One whose graph goes out of sight before its
 * turn leaves the line, and asks nothing.
 *
 * @example
 * ```ts
 * queryFn: ({ signal }) => graphGate.run(() => ask(signal), signal);
 * ```
 *
 * @packageDocumentation
 */

/** Requests for graphs and plots that run at one time. */
export const GRAPH_REQUESTS = 4;

/** Lets a bounded number of tasks run at one time. */
export class Gate {
	#free: number;
	#waiting: (() => void)[] = [];

	/**
	 * Open the gate.
	 *
	 * @param most - Tasks that run at one time.
	 */
	constructor(most: number) {
		this.#free = most;
	}

	/**
	 * Run a task when its turn comes.
	 *
	 * @param task - Starts the work.
	 * @param signal - Takes the task out of the line while it waits.
	 * @returns What the task answers.
	 * @throws The signal's reason, when it was given up before its turn; else the task's own error.
	 */
	async run<T>(task: () => Promise<T>, signal?: AbortSignal): Promise<T> {
		await this.#enter(signal);
		try {
			return await task();
		} finally {
			this.#leave();
		}
	}

	/**
	 * Wait for a turn.
	 *
	 * @param signal - Gives the turn up.
	 * @returns When the turn has come.
	 */
	#enter(signal: AbortSignal | undefined): Promise<void> {
		signal?.throwIfAborted();
		if (this.#free > 0) {
			this.#free -= 1;
			return Promise.resolve();
		}
		return new Promise((resolve, reject) => {
			const go = () => {
				signal?.removeEventListener('abort', stop);
				resolve();
			};
			const stop = () => {
				this.#waiting = this.#waiting.filter((w) => w !== go);
				reject(signal?.reason as Error);
			};
			signal?.addEventListener('abort', stop, { once: true });
			this.#waiting.push(go);
		});
	}

	/** Give the turn to the next one in the line. */
	#leave(): void {
		const next = this.#waiting.shift();
		if (next) next();
		else this.#free += 1;
	}
}

/** The one gate of every graph and plot of a custom page. */
export const graphGate = new Gate(GRAPH_REQUESTS);
