/**
 * The bodies of a change in place: one note, with the version it is based on (E.62 #23).
 *
 * @packageDocumentation
 */
import { expect, it } from 'vitest';
import { noteBody, noteText } from './notes.ts';

it('sends one field with the version', () => {
	expect(noteBody('comment', 'rack 2', 7)).toEqual({ version: 7, comment: 'rack 2' });
	expect(noteBody('comment', '', 7)).toEqual({ version: 7, comment: '' });
	expect(noteBody('tags', ' core, , floor-2 ', 7)).toEqual({
		version: 7,
		tags: ['core', 'floor-2']
	});
	expect(noteBody('tags', '', 7)).toEqual({ version: 7, tags: [] });
});

it('writes a stored note as text, and says nothing of a record that is not read', () => {
	const record = { id: 'a', version: 3, comment: 'x', tags: ['a', 'b'] };
	expect(noteText(record, 'tags')).toEqual({ value: 'a, b', version: 3 });
	expect(noteText(record, 'comment')).toEqual({ value: 'x', version: 3 });
	expect(noteText(undefined, 'comment')).toBeNull();
});
