/**
 * Unit tests of the links to the inventory source (META-020, E.43 #23).
 *
 * @packageDocumentation
 */
import { afterEach, describe, expect, it } from 'vitest';
import { session } from '#lib/api/session.svelte.ts';
import type { SessionInfo } from '#lib/api/types.ts';
import { inventorySource, listed, sourceHref } from './source.ts';

const HID = '0193a8e2-6c1f-7a10-8b2c-000000000001';
const ALONE: SessionInfo = {
	kind: 'user',
	name: 'alice',
	role: 'admin',
	timezone: 'UTC',
	inventory_source: null
};

afterEach(() => {
	session.info = null;
});

describe('E.43 #23: the page of a record in the source', () => {
	it('is the address of its kind with its key', () => {
		const pages = { single: 'https://h.example.net/items/', site: 'https://h.example.net/s/' };
		session.info = { ...ALONE, inventory_source: { name: 'hirdir', pages } };
		expect(sourceHref(null, HID)).toBe(`https://h.example.net/items/${HID}`);
		expect(sourceHref('site', HID)).toBe(`https://h.example.net/s/${HID}`);
		expect(sourceHref('circuit', HID)).toBeNull();
		expect(sourceHref('site', null)).toBeNull();
	});

	it('is nowhere without a source or its address', () => {
		expect([inventorySource(), sourceHref('site', HID)]).toEqual([null, null]);
		session.info = ALONE;
		expect([inventorySource(), sourceHref('site', HID)]).toEqual([null, null]);
		session.info = { ...ALONE, inventory_source: { name: 'hirdir', pages: {} } };
		expect(inventorySource()?.name).toBe('hirdir');
		expect(sourceHref('site', HID)).toBeNull();
	});

	it('names fields as a sentence does', () => {
		expect(listed(['Name', 'Poll address', 'Site'])).toBe('name, poll address, and site');
		expect(listed(['WAN circuit', 'Carrier'])).toBe('WAN circuit and carrier');
	});
});
