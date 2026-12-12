/**
 * Unit tests of the annotation form's drafts and bodies (META-007, META-011, META-013, DB-003).
 *
 * @packageDocumentation
 */
import { describe, expect, it } from 'vitest';
import type { AnnotationOut } from '#lib/api/types.ts';
import { annotationDraft, rateProblem, toAnnotationPatch } from './annotation-forms.ts';

const ANNOTATION: AnnotationOut = {
	id: '0190a3c4-0000-7000-8000-00000000003a',
	device_id: '0190a3c4-0000-7000-8000-00000000002a',
	device: 'edge9',
	if_name: 'Gi0/0/0',
	lifecycle: 'active',
	managed_by: 'api',
	managed_by_source: 'api',
	editable: true,
	interest: 'secondary',
	sticky: false,
	wan_circuit: false,
	carrier: null,
	carrier_circuit_id: null,
	contracted_bps: null,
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
		now.contracted_bps = '100000000';
		now.capacity_override_bps = '';
		expect(toAnnotationPatch(now, before, 2)).toEqual({
			version: 2,
			interest: 'primary',
			wan_circuit: true,
			contracted_bps: 100000000,
			capacity_override_bps: null,
			tags: ['uplink']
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

	it('checks rates before sending', () => {
		expect(rateProblem('')).toBeNull();
		expect(rateProblem('1000')).toBeNull();
		expect(rateProblem('0')).not.toBeNull();
		expect(rateProblem('10 Mb/s')).not.toBeNull();
	});
});
