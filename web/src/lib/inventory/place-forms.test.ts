/**
 * Unit tests of the site and region forms' drafts and bodies (META-006, META-014, DB-003, E.41).
 *
 * @packageDocumentation
 */
import { describe, expect, it } from 'vitest';
import type { RegionRecordOut, SiteRecordOut } from '#lib/api/types.ts';
import { createBody, patchBody } from './bodies.ts';
import { REGION_FIELDS, SITE_FIELDS, blank, regionDraft, siteDraft } from './place-forms.ts';

const CENTRAL = {
	id: '0190a3c4-0000-7000-8000-00000000004a',
	name: 'Central',
	path: 'Americas > Central'
};
const OWNER = {
	managed_by: 'api' as const,
	managed_by_source: 'api',
	editable: true,
	closed_fields: [],
	hid: null
};
const SITE: SiteRecordOut = {
	id: '0190a3c4-0000-7000-8000-00000000003a',
	name: 'dal1',
	code: 'DAL1',
	region: CENTRAL,
	time_zone: null,
	description: 'Dallas primary',
	retired: false,
	devices: 2,
	...OWNER,
	version: 4,
	changes: [],
	warnings: []
};
const REGION: RegionRecordOut = {
	id: '0190a3c4-0000-7000-8000-00000000005a',
	name: 'North',
	code: null,
	path: 'Americas > Central > North',
	parent: CENTRAL,
	description: '',
	retired: false,
	sites: 1,
	regions: 0,
	...OWNER,
	version: 2,
	changes: [],
	warnings: []
};

describe('META-006: site bodies', () => {
	it('adds with only the fields filled in', () => {
		const draft = { ...blank(SITE_FIELDS), name: ' dal1 ', region: CENTRAL.id, code: ' ' };
		expect(createBody(SITE_FIELDS, draft)).toEqual({ name: 'dal1', region: CENTRAL.id });
	});

	it('changes only what the admin changed, null for an emptied field (DB-003)', () => {
		const before = siteDraft(SITE);
		expect(before.time_zone).toBe('');
		expect(patchBody(SITE_FIELDS, before, before, 4)).toEqual({ version: 4 });
		const now = { ...before, region: '', code: 'DFW1', description: ' Dallas primary ' };
		expect(patchBody(SITE_FIELDS, now, before, 4)).toEqual({
			version: 4,
			region: null,
			code: 'DFW1'
		});
		expect(patchBody(SITE_FIELDS, { ...before, description: '' }, before, 4)).toEqual({
			version: 4,
			description: ''
		});
		expect(patchBody(SITE_FIELDS, { ...before, time_zone: 'Europe/Berlin' }, before, 4)).toEqual({
			version: 4,
			time_zone: 'Europe/Berlin'
		});
	});
});

describe('META-014, E.41 #5: region bodies', () => {
	it('names the parent by its UUID, the one text that never fits two regions', () => {
		const before = regionDraft(REGION);
		expect(before).toEqual({ name: 'North', code: '', parent: CENTRAL.id, description: '' });
		const moved = { ...before, parent: '', code: 'N' };
		expect(patchBody(REGION_FIELDS, moved, before, 2)).toEqual({
			version: 2,
			code: 'N',
			parent: null
		});
		expect(createBody(REGION_FIELDS, { ...blank(REGION_FIELDS), name: 'Asia' })).toEqual({
			name: 'Asia'
		});
	});
});
