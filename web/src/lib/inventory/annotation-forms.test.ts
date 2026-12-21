/**
 * Unit tests of the annotation form's drafts and bodies (META-007, META-011, META-013, DB-003).
 *
 * @packageDocumentation
 */
import { describe, expect, it } from 'vitest';
import type { AnnotationOut } from '#lib/api/types.ts';
import {
	annotationDraft,
	mbpsProblem,
	rateProblem,
	toAnnotationPatch
} from './annotation-forms.ts';

const ANNOTATION: AnnotationOut = {
	id: '0190a3c4-0000-7000-8000-00000000003a',
	device_id: '0190a3c4-0000-7000-8000-00000000002a',
	device: 'edge9',
	if_name: 'Gi0/0/0',
	lifecycle: 'active',
	managed_by: 'api',
	managed_by_source: 'api',
	editable: true,
	closed_fields: [],
	circuit_hid: null,
	carrier_hid: null,
	interest: null,
	keyword_interest: 'primary',
	rule_interest: null,
	effective_interest: 'primary',
	unmarked_interest: 'primary',
	sticky: false,
	wan_circuit: false,
	not_wan_circuit: false,
	on_wan_page: false,
	carrier: null,
	carrier_circuit_id: null,
	enterprise_circuit_id: null,
	circuit_type: null,
	port_mbps: null,
	down_mbps: null,
	up_mbps: null,
	capacity_override_bps: 1000000000,
	comment: '',
	tags: [],
	description_tags: ['isp'],
	classified: true,
	version: 2,
	updated_at: '2026-10-27T00:00:00Z',
	changes: []
};

describe('META-011, META-013: annotation bodies', () => {
	it('sends the changed flags, rates as numbers, and vakr tags', () => {
		const before = annotationDraft(ANNOTATION);
		const now = { ...before, interest: 'primary' as const, wan_circuit: true, tags: 'uplink' };
		now.port_mbps = '1000';
		now.capacity_override_bps = '';
		expect(toAnnotationPatch(now, before, 2)).toEqual({
			version: 2,
			interest: 'primary',
			wan_circuit: true,
			port_mbps: 1000,
			capacity_override_bps: null,
			tags: ['uplink']
		});
	});

	it('E.42: marks a tier, and removes the mark when it is set back to not marked', () => {
		const none = annotationDraft(ANNOTATION);
		expect(none.interest).toBe('');
		expect(toAnnotationPatch({ ...none, interest: 'high' }, none, 2)).toEqual({
			version: 2,
			interest: 'high'
		});
		const high = annotationDraft({ ...ANNOTATION, interest: 'high' });
		expect(toAnnotationPatch({ ...high, interest: '' }, high, 2)).toEqual({
			version: 2,
			interest: null
		});
	});

	it('sends the carrier and its circuit ID under their shared names, null when emptied', () => {
		const before = annotationDraft({ ...ANNOTATION, carrier: 'Example ISP' });
		expect(before).toMatchObject({ carrier: 'Example ISP', carrier_circuit_id: '' });
		const now = { ...before, carrier: ' ', carrier_circuit_id: ' EX-1001 ' };
		expect(toAnnotationPatch(now, before, 2)).toEqual({
			version: 2,
			carrier: null,
			carrier_circuit_id: 'EX-1001'
		});
	});
});

describe('META-007, E.41: a circuit’s rates', () => {
	it('keeps a circuit’s two rates apart, and leaves a blank one blank (E.41 #12)', () => {
		const before = annotationDraft({ ...ANNOTATION, down_mbps: 1.54, circuit_type: 'mpls' });
		expect(before).toMatchObject({ down_mbps: '1.54', up_mbps: '', circuit_type: 'mpls' });
		const now = { ...before, up_mbps: ' 0.5 ', circuit_type: '' as const };
		expect(toAnnotationPatch(now, before, 2)).toEqual({
			version: 2,
			up_mbps: 0.5,
			circuit_type: null
		});
		expect(toAnnotationPatch({ ...before, down_mbps: '' }, before, 2)).toEqual({
			version: 2,
			down_mbps: null
		});
	});

	it('checks a circuit’s rates against the E.41 bounds, two decimals at most', () => {
		for (const ok of ['', '0.01', '1.54', '100', '10000000', ' 50.5 ']) {
			expect(mbpsProblem(ok), ok).toBeNull();
		}
		for (const bad of ['0', '0.001', '1.544', '10000000.01', '-5', '1,5', '1e3', '.', '10 Mb']) {
			expect(mbpsProblem(bad), bad).not.toBeNull();
		}
	});

	it('says Mb/s, as the API and the pages do (E.31 #10)', () => {
		expect(mbpsProblem('0')).toContain('Mb/s');
	});

	it('checks rates before sending', () => {
		expect(rateProblem('')).toBeNull();
		expect(rateProblem('1000')).toBeNull();
		expect(rateProblem('0')).not.toBeNull();
		expect(rateProblem('10 Mb/s')).not.toBeNull();
	});
});
