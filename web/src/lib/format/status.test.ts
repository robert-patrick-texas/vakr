/**
 * A device's status in a list's narrow column: the API's words, cut (12.8, UI-011, E.59 #5).
 *
 * @packageDocumentation
 */
import { describe, expect, it } from 'vitest';
import { positionsNamed, positionWords, statusWords } from './status.ts';

describe('E.59 #5: the words of a narrow state column', () => {
	it('shows the reason of a degraded device alone, and says Degraded to a screen reader', () => {
		for (const [label, word] of [
			['Packet loss', 'packet loss'],
			['High latency', 'high latency'],
			['Packet loss and high latency', 'packet loss and high latency'],
			['SNMP failing', 'SNMP failing'],
			['ICMP lost, SNMP OK', 'ICMP lost, SNMP OK'],
			['Reachable from east only', 'reachable from east only'],
			['Ping: Packet loss', 'Ping: packet loss']
		] as const) {
			expect(statusWords({ color: 'amber', label })).toEqual({
				word,
				why: null,
				heard: 'Degraded: '
			});
		}
	});

	it('never calls an unknown device degraded, and puts the reason under the word', () => {
		expect(statusWords({ color: 'amber', label: 'Unknown — no fresh observation' })).toEqual({
			word: 'Unknown',
			why: 'no fresh observation',
			heard: ''
		});
		expect(statusWords({ color: 'amber', label: 'Ping: Unknown — no ICMP result' })).toEqual({
			word: 'Ping: Unknown',
			why: 'no ICMP result',
			heard: ''
		});
	});

	it('keeps every other label as the API words it', () => {
		const said = (color: 'red' | 'gray' | 'green', label: string) => statusWords({ color, label });
		expect(said('red', 'Down')).toEqual({ word: 'Down', why: null, heard: '' });
		expect(said('green', 'OK')).toEqual({ word: 'OK', why: null, heard: '' });
		expect(said('gray', 'Maintenance (collection continues)')).toEqual({
			word: 'Maintenance',
			why: 'collection continues',
			heard: ''
		});
	});
});

describe('E.86 #4: what one collector sees, with the choice for it', () => {
	const ok = { color: 'green', icon: '✔', label: 'OK' };

	it('names a choice, and says nothing of one where nobody chose', () => {
		for (const [mode, status, words] of [
			['on', ok, '✔ OK'],
			['ping', ok, 'Ping only, ✔ OK'],
			['on', { color: 'amber', icon: '?', label: 'Unknown — no reading' }, '? Unknown, no reading'],
			['off', { color: 'gray', icon: '○', label: 'Off' }, 'Off']
		] as const) {
			expect(positionWords({ mode, status } as never)).toBe(words);
		}
	});

	it('names every collector where a person chose, also one without a reading', () => {
		const line = (mode: 'on' | 'ping' | 'off', value: number | null) => ({ mode, age: { value } });
		const both = [line('on', 20), line('on', 30)];
		expect(positionsNamed(both)).toEqual(both);
		expect(positionsNamed([line('on', null), line('on', 20)])).toEqual([]);
		for (const chosen of [
			[line('off', null), line('on', null)],
			[line('on', null), line('ping', 20)]
		]) {
			expect(positionsNamed(chosen)).toEqual(chosen);
		}
		expect(positionsNamed([line('ping', 20)])).toEqual([]);
	});
});
