/**
 * Unit tests of the manual inventory forms' drafts, bodies, and refusals (27.4, META-008, DB-003).
 *
 * @packageDocumentation
 */
import { describe, expect, it } from 'vitest';
import { ApiFailure } from '#lib/api/errors.ts';
import type { DeviceRecordOut } from '#lib/api/types.ts';
import {
	credentialKind,
	deviceDraft,
	emptyDevice,
	refusalOf,
	toDeviceCreate,
	toDevicePatch
} from './edit-forms.ts';

const RECORD: DeviceRecordOut = {
	id: '0190a3c4-0000-7000-8000-00000000002a',
	name: 'edge9',
	address: '192.0.2.9',
	address_family: null,
	site: 'dal1',
	site_id: '0190a3c4-0000-7000-8000-00000000002b',
	credential: 'network-v2c',
	tags: ['edge', 'wan'],
	groups: [],
	comment: 'lab',
	admin_state: 'enabled',
	maintenance: false,
	interval: '120s',
	discovery_interval: null,
	reachability: null,
	collectors_off: [],
	collectors_ping_only: [],
	managed_by: 'api',
	managed_by_source: 'api',
	editable: true,
	closed_fields: [],
	own_admin_state: 'enabled',
	source_admin_state: null,
	hid: null,
	hostname: null,
	fqdn: null,
	operator_hid: null,
	operator: null,
	form: null,
	created_at: '2026-10-27T00:00:00Z',
	updated_at: '2026-10-27T00:00:00Z',
	version: 3,
	changes: [],
	warnings: []
};

describe('27.4: device bodies', () => {
	it('creates with only the fields filled in', () => {
		const draft = { ...emptyDevice(), name: ' edge9 ', address: '192.0.2.9', tags: 'wan, ,edge' };
		expect(toDeviceCreate(draft)).toEqual({
			name: 'edge9',
			address: '192.0.2.9',
			tags: ['wan', 'edge'],
			admin_state: 'enabled'
		});
	});

	it('names the site by its UUID, the one text that never fits two sites (E.41 #5)', () => {
		const before = deviceDraft(RECORD);
		expect(before.site).toBe(RECORD.site_id);
		const other = '0190a3c4-0000-7000-8000-00000000002c';
		expect(toDevicePatch({ ...before, site: other }, before, 3)).toEqual({
			version: 3,
			site: other
		});
		expect(toDevicePatch({ ...before, site: '' }, before, 3)).toEqual({ version: 3, site: null });
	});

	it('changes only what the admin changed, null for an emptied field (DB-003)', () => {
		const before = deviceDraft(RECORD);
		expect(toDevicePatch(before, before, 3)).toEqual({ version: 3 });
		const now = { ...before, interval: '', tags: 'wan', comment: ' lab ' };
		expect(toDevicePatch(now, before, 3)).toEqual({ version: 3, interval: null, tags: ['wan'] });
	});
});

describe('SNMP-016, E.51: the credential’s kind, never a secret', () => {
	const listed = [
		{ name: 'core-v3', version: '3', security_level: 'authPriv', port: 1161, context: 'vlan-10' },
		{ name: 'edge-v2c', version: '2c', security_level: null, port: null, context: null }
	];
	it('names SNMPv3 with its level, SNMPv2c alone, and nothing for an unknown name', () => {
		expect(credentialKind(listed, ' core-v3 ')).toBe('SNMPv3, authPriv');
		expect(credentialKind(listed, 'edge-v2c')).toBe('SNMPv2c');
		expect(credentialKind(listed, 'absent')).toBeNull();
		expect(credentialKind([], '')).toBeNull();
	});
});

describe('META-008, MPOS-003: refusals in the form’s words', () => {
	const envelope = (code: string, message: string, fields: string[] = []) => ({
		code,
		message,
		request_id: 'r1',
		fields: fields.map((field) => ({ field, message: 'managed by inventory.toml' }))
	});

	it('names each file-managed field and the file', () => {
		const r = refusalOf(
			new ApiFailure(
				'conflict',
				409,
				envelope('managed_by_file', 'device edge1 is managed by inventory.toml', ['body.address'])
			),
			'device'
		);
		expect(r.summary).toContain('inventory.toml');
		expect(r.fields['address']).toMatch(/^Managed by inventory\.toml/);
	});

	it('offers a reload for a stale version, and repeats a peer’s refusal', () => {
		const stale = envelope('conflict', 'device x was changed by someone else (edited version 1)');
		expect(refusalOf(new ApiFailure('conflict', 409, stale), 'device').conflict).toBe(true);
		const peer = envelope('peer_read_only', 'this node is a peer; its primary is https://east');
		// The form already says "Not saved." before it.
		expect(refusalOf(new ApiFailure('conflict', 409, peer), 'device').summary).toBe(
			'This node is a peer; its primary is https://east'
		);
	});

	it('marks the fields of a 422 and survives anything else', () => {
		const bad = {
			...envelope('invalid_request', 'the change is not valid'),
			fields: [{ field: 'body.address', message: 'not an address' }]
		};
		const r = refusalOf(new ApiFailure('invalid', 422, bad), 'device');
		expect(r.fields).toEqual({ address: 'not an address' });
		expect(r.summary).toBe('Correct the marked fields.');
		expect(refusalOf(new Error('x'), 'device').summary).toBe('Saving failed.');
	});
});
