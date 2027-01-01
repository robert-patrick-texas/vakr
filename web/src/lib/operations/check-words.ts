/**
 * Operator words for a check: what each collector got (MPOS-011, E.85).
 *
 * Apart from the words of a rediscovery, because only the answers of a check and the Admin page
 * need them, and a device's page loads the others.
 *
 * @example
 * ```ts
 * checkText(op); // 'Check: east: ping 0.9 ms, SNMP 12 ms; west: no ping, no SNMP'
 * ```
 *
 * @packageDocumentation
 */
import { delayText } from '#lib/format/delays.ts';
import type { CheckAnswer, OperationOut } from '#lib/api/types.ts';
import { outcomeText } from './words.ts';

/**
 * Say what one half of a check got: a time, or the reason where there is none.
 *
 * @param half - The ping or the SNMP read; null when the collector itself gave no answer.
 * @returns Such as `12 ms`, `61 ms, at ping 2`, or `no answer to 3 pings`; `—` for no half.
 */
export function halfText(half: CheckAnswer['ping'] | CheckAnswer['snmp']): string {
	if (!half) return '—';
	if (half.rtt_us == null) return half.error ?? '—';
	const tries = 'sent' in half && half.sent > 1 ? `, at ping ${half.sent}` : '';
	return `${delayText(half.rtt_us / 1000)} ms${tries}`;
}

/**
 * Say in a few words what one collector found.
 *
 * @param a - The collector's answer.
 * @returns Such as `east: ping 0.9 ms, SNMP 12 ms`, or `west: no answer of this collector`.
 */
export function answerText(a: CheckAnswer): string {
	if (a.error !== null) return `${a.position}: no answer of this collector`;
	const ping = a.ping?.rtt_us == null ? 'no ping' : `ping ${halfText(a.ping)}`;
	const snmp = a.snmp?.rtt_us == null ? 'no SNMP' : `SNMP ${halfText(a.snmp)}`;
	return `${a.position}: ${ping}, ${snmp}`;
}

/**
 * Say where a check is, or what came of it.
 *
 * @param op - The check.
 * @returns Such as `Running: waiting for the answers`, or each collector's answer.
 */
export function checkText(op: Pick<OperationOut, 'state' | 'result' | 'error' | 'answer'>): string {
	if (op.state === 'running') return 'Running: waiting for the answers';
	if (op.answer.length) return `Check: ${op.answer.map(answerText).join('; ')}`;
	return op.state === 'queued' ? outcomeText(op) : `Check: ${outcomeText(op)}`;
}
