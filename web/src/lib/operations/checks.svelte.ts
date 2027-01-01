/**
 * One request for a check of some devices, followed until each check has ended (MPOS-011, E.85).
 *
 * It asks vakr-api when it is made and gets the operations back at once. One read every 2 s then
 * follows all of them, for one device as for a hundred. The request carries the CSRF token and is
 * never retried.
 *
 * Make it while a component initialises: it makes a query and an effect.
 *
 * @example
 * ```ts
 * const checks = new Checks([deviceId], null, () => (busy = false)); // from every collector
 * ```
 *
 * @packageDocumentation
 */
import { untrack } from 'svelte';
import { createQuery, useQueryClient } from '@tanstack/svelte-query';
import { announce } from '#lib/a11y/announce.svelte.ts';
import { api, unwrap } from '#lib/api/client.ts';
import type { OperationOut } from '#lib/api/types.ts';
import { some } from '#lib/format/counts.ts';
import { REFRESH } from '#lib/query/policy.ts';
import { operationsQuery } from '#lib/query/reads-operations.ts';
import { explain } from './refusal.ts';
import { isActive } from './words.ts';

/** The longest list page: the requests of the other node stand in the same list. */
const MOST_ROWS = 500;

/** One request and its checks. */
export class Checks {
	/** Why the request was refused, or null. */
	refusal = $state<string | null>(null);
	/** The checks in the order of the devices, as they stand now. */
	ops = $state.raw<OperationOut[]>([]);
	#client = useQueryClient();
	#rows;
	#ended: () => void;

	/**
	 * Ask for the checks and follow them.
	 *
	 * @param devices - The devices, 1 to 100.
	 * @param collector - The one collector to check from; null for every one.
	 * @param ended - Called once, when every check has ended or the request was refused.
	 */
	constructor(devices: readonly string[], collector: string | null, ended: () => void) {
		this.#ended = ended;
		const only = devices.length === 1 ? (devices[0] ?? null) : null;
		this.#rows = createQuery(() => ({
			...operationsQuery(only, Math.min(MOST_ROWS, devices.length * 2 + 10), 'check'),
			enabled: this.ops.some(isActive),
			refetchInterval: REFRESH.operation,
			staleTime: 0
		}));
		$effect(() => {
			const rows = this.#rows.data?.rows;
			untrack(() => this.#take(rows));
		});
		void this.#ask(devices, collector);
	}

	/**
	 * Send the request.
	 *
	 * @param devices - The devices.
	 * @param collector - The one collector, or null.
	 */
	async #ask(devices: readonly string[], collector: string | null): Promise<void> {
		try {
			const body = { devices: [...devices], collector };
			const batch = await unwrap(api.POST('/api/v1/devices/check', { body }));
			this.ops = [...batch.queued, ...batch.waiting].sort(
				(a, b) => devices.indexOf(a.device_id) - devices.indexOf(b.device_id)
			);
			announce(`Check requested for ${some(this.ops.length, 'device')}`);
		} catch (error) {
			this.refusal = explain(error);
			announce(this.refusal);
			this.#ended();
		}
	}

	/**
	 * Take the newest state of each check, and say it when the last one has ended.
	 *
	 * @param rows - The newest checks, whoever asked for them.
	 */
	#take(rows: readonly OperationOut[] | undefined): void {
		if (!rows || !this.ops.some(isActive)) return;
		const next = this.ops.map((op) => rows.find((row) => row.id === op.id) ?? op);
		if (next.every((op, n) => op.state === this.ops[n]?.state)) return;
		this.ops = next;
		if (next.some(isActive)) return;
		announce(`Check ended for ${some(next.length, 'device')}`);
		this.#ended();
		void this.#client.invalidateQueries({ queryKey: ['operations', null] });
	}
}
