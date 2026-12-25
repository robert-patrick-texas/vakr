/**
 * What happened stands first in a narrow line (E.62 #26).
 *
 * @packageDocumentation
 */
import { expect, it } from 'vitest';
import { eventParts, type EventRow } from './events.ts';

const NAME = 'hou-dc1-core-sw-01.net.example.com';
const event = (
	kind: string,
	subject: string,
	text: string,
	over: Partial<EventRow> = {}
): EventRow => ({
	kind,
	subject,
	text,
	at: '2026-10-20T12:00:00Z',
	position: '',
	device_id: 'd',
	interface_id: null,
	change: null,
	...over
});
const told = (e: EventRow) => Object.values(eventParts(e));

it('puts the words of a turn before the name, and the reason after it', () => {
	const port = { interface_id: 'i' };
	expect(
		told(event('link_state', `${NAME} Te1/0/24`, 'went down: it lost its link', port))
	).toEqual([...['went down', NAME, 'Te1/0/24', 'it lost its link']]);
	expect(told(event('device_state', NAME, 'came back after 12 min'))).toEqual([
		...['came back', NAME, '', 'after 12 min']
	]);
});

it('knows the other kinds, and names no device where there is none', () => {
	expect(
		told(event('identity_review', NAME, 'Te0/0/5: identity awaits review (2 candidates)'))
	).toEqual(['identity awaits review', NAME, 'Te0/0/5', '(2 candidates)']);
	expect(told(event('restart', NAME, 'management agent restarted (sysUpTime reset)'))[0]).toBe(
		'management agent restarted'
	);
	expect(
		told(event('telemetry_loss', 'segment-7', 'dropped: 3 records', { device_id: null }))
	).toEqual([...['dropped', null, 'segment-7', '3 records']]);
});
