/**
 * Why an order was not saved, in words (E.62 #17).
 *
 * @packageDocumentation
 */
import { expect, it } from 'vitest';
import { ApiFailure } from '#lib/api/errors.ts';
import { orderRefusal } from './refusal.ts';

const names: Record<string, string> = { a: 'core1', b: 'core2' };

it('names the rows that somebody changed, and those that left the site', () => {
	const failure = (fields: [string, string][]) =>
		new ApiFailure('conflict', 409, {
			code: 'conflict',
			message: 'someone else changed the order',
			fields: fields.map(([id, message]) => ({ field: `body.seen.${id}`, message }))
		});
	const words = (fields: [string, string][]) => orderRefusal(failure(fields), (id) => names[id]);
	expect(words([['a', 'the stored place differs']])).toContain(
		'Somebody else changed the order of core1 since you began.'
	);
	expect(words([['b', 'the device is not at this site']])).toMatch(/^core2 left this site/);
});
