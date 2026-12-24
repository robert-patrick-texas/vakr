/**
 * The manual rediscovery of one device, for the parts of its page that ask for it and follow it
 * (DISC-003, DISC-010, E.32, E.48, E.49; Appendix E.58 #8).
 *
 * `ask` asks vakr-api for a rediscovery and gets the operation back at once. The page
 * then follows it every 2 s while it is queued or running, and learns how it ended. When it ends,
 * the device's data is read again. The newest operation of the device counts even when someone
 * else started it, and `busy` stays true while one is active, so a second press never queues a
 * second walk. `cancel` takes a queued one back; a running discovery is never stopped. Requests
 * carry the CSRF token and are never retried; the API checks the role again.
 *
 * Make it while a component initialises: it makes queries and effects.
 *
 * @example
 * ```ts
 * const rediscovery = new Rediscovery(() => deviceId, () => canSetState());
 * rediscovery.ask();
 * ```
 *
 * @packageDocumentation
 */
import { untrack } from 'svelte';
import { createMutation, createQuery, useQueryClient } from '@tanstack/svelte-query';
import { announce } from '#lib/a11y/announce.svelte.ts';
import { api, unwrap } from '#lib/api/client.ts';
import { ApiFailure } from '#lib/api/errors.ts';
import type { OperationOut } from '#lib/api/types.ts';
import { operationQuery, operationsQuery } from '#lib/query/reads-operations.ts';
import { pageState, type PageState } from '#lib/state/page-state.ts';
import { isActive, outcomeText } from './words.ts';

/**
 * Say why the API refused a request.
 *
 * @param error - What the request threw.
 * @returns One sentence.
 */
function explain(error: unknown): string {
	if (!(error instanceof ApiFailure)) return 'The request failed.';
	if (error.kind === 'forbidden')
		return 'Permission denied: only an operator or an admin may do this.';
	if (error.kind === 'conflict') return `Not possible: ${error.message}.`;
	if (error.kind === 'unavailable')
		return `vakr-api is unavailable: ${error.message}. Nothing was queued.`;
	return `Refused: ${error.message}.`;
}

/** The newest manual rediscovery of one device, and the two requests about it. */
export class Rediscovery {
	/** Why the last request was refused, or null. */
	refusal = $state<string | null>(null);
	#followId = $state<string | null>(null);
	/** An operation was active while this page was open, so its end is news here. */
	#seenActive = $state(false);
	#deviceId: () => string;
	#client = useQueryClient();
	#latest;
	#followed;
	#cancel;
	#ask;

	/**
	 * Follow a device's rediscoveries.
	 *
	 * @param deviceId - Gives the device's UUID.
	 * @param allowed - Gives whether the person may ask; nothing is read otherwise.
	 */
	constructor(deviceId: () => string, allowed: () => boolean) {
		this.#deviceId = deviceId;
		this.#latest = createQuery(() => ({ ...operationsQuery(deviceId(), 1), enabled: allowed() }));
		this.#followed = createQuery(() => ({
			...operationQuery(this.#followId ?? ''),
			enabled: this.#followId !== null
		}));
		this.#cancel = createMutation(() => ({
			mutationFn: (operationId: string) =>
				unwrap(
					api.POST('/api/v1/operations/{operation_uuid}/cancel', {
						params: { path: { operation_uuid: operationId } }
					})
				),
			onSuccess: this.#follow,
			onError: this.#refused
		}));
		this.#ask = createMutation(() => ({
			mutationFn: () =>
				unwrap(
					api.POST('/api/v1/devices/{device_uuid}/rediscovery', {
						params: { path: { device_uuid: deviceId() } }
					})
				),
			onSuccess: (answer: OperationOut) => {
				this.#follow(answer);
				announce('Discovery requested');
			},
			onError: this.#refused
		}));
		$effect(() => {
			deviceId();
			untrack(this.#forget); // the page went on to another device
		});
		$effect(() => this.#watch());
	}

	/**
	 * The device's newest operation.
	 *
	 * @returns The operation; null when there is none.
	 */
	get op(): OperationOut | null {
		return this.#followed.data ?? this.#latest.data?.rows[0] ?? null;
	}

	/**
	 * What was read of the newest operation: "none" is an answer only once it was (E.58 #3).
	 *
	 * @returns The state of that read, with the operation or null.
	 */
	get read(): PageState<OperationOut | null> {
		const page = pageState(this.#latest);
		return page.kind === 'ready' ? { ...page, data: this.op } : page;
	}

	/**
	 * Whether another request would be one too many.
	 *
	 * @returns True while one is sent, queued or running.
	 */
	get busy(): boolean {
		return this.#ask.isPending || (this.op !== null && isActive(this.op));
	}

	/**
	 * Whether the page has something to say about it now.
	 *
	 * @returns True while one is active, and once one ended while the page was open.
	 */
	get news(): boolean {
		return this.op !== null && (isActive(this.op) || this.#seenActive);
	}

	/**
	 * Whether a cancel is on its way.
	 *
	 * @returns True until the API answers.
	 */
	get cancelling(): boolean {
		return this.#cancel.isPending;
	}

	/** Ask for a rediscovery now. */
	ask = (): void => this.#ask.mutate();

	/** Take the queued rediscovery back. */
	cancel = (): void => {
		if (this.op) this.#cancel.mutate(this.op.id);
	};

	#forget = (): void => {
		this.refusal = null;
		this.#followId = null;
		this.#seenActive = false;
		this.#active = false;
	};

	#follow = (answer: OperationOut): void => {
		this.refusal = null;
		this.#seenActive = true;
		this.#followId = answer.id;
		this.#client.setQueryData(['operation', answer.id], answer);
	};

	#refused = (error: unknown): void => {
		this.refusal = explain(error);
		announce(this.refusal);
	};

	#active = false;

	/** Read the device again when an operation that was active has ended. */
	#watch(): void {
		const op = this.op;
		if (op === null) return;
		if (isActive(op)) {
			this.#active = true;
			this.#seenActive = true;
		} else if (this.#active) {
			this.#active = false;
			announce(outcomeText(op));
			const id = this.#deviceId();
			for (const key of ['device', 'device-hardware', 'device-interfaces']) {
				void this.#client.invalidateQueries({ queryKey: [key, id] });
			}
			void this.#client.invalidateQueries({ queryKey: ['operations'] });
		}
	}
}
