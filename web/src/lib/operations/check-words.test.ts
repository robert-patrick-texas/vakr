/**
 * The words of a check say for each collector what it got, and never that a device is down
 * (MPOS-011, E.85).
 *
 * @packageDocumentation
 */
import { describe, expect, it } from 'vitest';
import { answerText, checkText, halfText } from './check-words.ts';

const BASE = { collector_id: 'c', asked_at: '2026-10-21T12:00:00Z', error: null };
const SEEN = { name: 'edge1', description: null, uptime_ticks: 100, object_id: null };
const EAST = {
	...BASE,
	position: 'east',
	ping: { sent: 1, rtt_us: 900, error: null },
	snmp: { ...SEEN, rtt_us: 12_400, error: null }
};
const WEST = {
	...BASE,
	position: 'west',
	ping: { sent: 3, rtt_us: null, error: 'no answer to 3 pings' },
	snmp: { ...SEEN, rtt_us: 61_000, error: null }
};
const GONE = {
	...BASE,
	position: 'west',
	ping: null,
	snmp: null,
	error: "the other node can't be reached"
};

describe('the words of a check', () => {
	it('gives each half a time, or its reason', () => {
		expect(halfText(WEST.ping)).toBe('no answer to 3 pings');
		expect(halfText({ sent: 2, rtt_us: 61_000, error: null })).toBe('61 ms, at ping 2');
		expect(halfText(null)).toBe('—');
	});
	it('says what each collector got, or that the collector gave no answer', () => {
		expect(answerText(EAST)).toBe('east: ping 0.9 ms, SNMP 12 ms');
		expect(answerText(WEST)).toBe('west: no ping, SNMP 61 ms');
		expect(answerText(GONE)).toBe('west: no answer of this collector');
	});
	it('says where a check is, and why one ended without an answer', () => {
		const op = { result: null, error: null, answer: [] };
		expect(checkText({ ...op, state: 'queued' })).toMatch(/^Queued/);
		expect(checkText({ ...op, state: 'running' })).toBe('Running: waiting for the answers');
		expect(checkText({ ...op, state: 'expired', error: 'no collector' })).toBe(
			'Check: Expired: no collector'
		);
		expect(checkText({ ...op, state: 'succeeded', answer: [EAST, GONE] })).toBe(
			'Check: east: ping 0.9 ms, SNMP 12 ms; west: no answer of this collector'
		);
	});
});
