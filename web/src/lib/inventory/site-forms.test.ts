/**
 * Unit tests of the site form's drafts and bodies (META-006, DB-003, E.37).
 *
 * @packageDocumentation
 */
import { describe, expect, it } from 'vitest';
import type { SiteRecordOut } from '#lib/api/types.ts';
import { emptySite, siteDraft, toSiteCreate, toSitePatch } from './site-forms.ts';

const RECORD: SiteRecordOut = {
	id: '0190a3c4-0000-7000-8000-00000000003a',
	name: 'dal1',
	code: 'DAL1',
	region: { id: '0190a3c4-0000-7000-8000-00000000003b', name: 'US-South', path: 'US-South' },
	time_zone: null,
	description: 'Dallas primary',
	retired: false,
	devices: 2,
	managed_by: 'api',
	managed_by_source: 'api',
	editable: true,
	version: 4,
	changes: [],
	warnings: []
};

describe('META-006: site bodies', () => {
	it('adds with only the fields filled in', () => {
		const draft = { ...emptySite(), name: ' dal1 ', region: ' US-South ', code: ' ' };
		expect(toSiteCreate(draft)).toEqual({ name: 'dal1', region: 'US-South' });
		expect(siteDraft({ ...RECORD, code: null }).code).toBe('');
	});

	it('changes only what the admin changed, null for an emptied field (DB-003)', () => {
		const before = siteDraft(RECORD);
		expect(before.time_zone).toBe('');
		expect(toSitePatch(before, before, 4)).toEqual({ version: 4 });
		const now = { ...before, region: '', code: 'DFW1', description: ' Dallas primary ' };
		expect(toSitePatch(now, before, 4)).toEqual({ version: 4, region: null, code: 'DFW1' });
		expect(toSitePatch({ ...before, description: '' }, before, 4)).toEqual({
			version: 4,
			description: ''
		});
		expect(toSitePatch({ ...before, time_zone: 'Europe/Berlin' }, before, 4)).toEqual({
			version: 4,
			time_zone: 'Europe/Berlin'
		});
	});
});
