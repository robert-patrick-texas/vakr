/**
 * The gate of a page's requests (E.61 #16, E.63 #3).
 *
 * @packageDocumentation
 */
import { describe, expect, it } from 'vitest';
import { Gate } from './gate.ts';

/**
 * A task that ends when it is told to.
 *
 * @returns The task, and what ends it.
 */
function held() {
	let end = (): void => undefined;
	const done = new Promise<void>((resolve) => (end = resolve));
	return { task: () => done, end: () => end() };
}

describe('Gate (E.63 #3)', () => {
	it('runs no more than its number at one time, in the order they came', async () => {
		const gate = new Gate(2);
		const started: number[] = [];
		const tasks = [0, 1, 2, 3].map(() => held());
		const all = tasks.map(({ task }, n) =>
			gate.run(() => {
				started.push(n);
				return task();
			})
		);
		await Promise.resolve();
		expect(started).toEqual([0, 1]);
		tasks[1]?.end();
		await all[1];
		await Promise.resolve();
		expect(started).toEqual([0, 1, 2]);
		tasks.forEach(({ end }) => end());
		await Promise.all(all);
		expect(started).toEqual([0, 1, 2, 3]);
	});

	it('lets a task leave the line before its turn, and never runs it', async () => {
		const gate = new Gate(1);
		const first = held();
		const running = gate.run(first.task);
		const gone = new AbortController();
		let ran = false;
		const waiting = gate.run(async () => {
			ran = true;
		}, gone.signal);
		gone.abort();
		await expect(waiting).rejects.toThrow();
		first.end();
		await running;
		await expect(gate.run(async () => 'next')).resolves.toBe('next');
		expect(ran).toBe(false);
	});

	it('gives the turn on after a task that failed', async () => {
		const gate = new Gate(1);
		await expect(gate.run(() => Promise.reject(new Error('no')))).rejects.toThrow('no');
		await expect(gate.run(async () => 1)).resolves.toBe(1);
	});
});
