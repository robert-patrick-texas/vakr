/**
 * The comment and the tags of a device or an interface, for a change in place (META-007, META-013,
 * SEC-006, DB-003; Appendix E.56 #15, E.62 #23 to #25).
 *
 * Each change sends one field with the version that it is based on. The answer goes on the page at once,
 * and every list that shows the note is read again. The notes are those of one record for good: a page that
 * goes on to another record makes new ones, so no text ever goes to a record that it was not typed for.
 *
 * @example
 * ```ts
 * const notes = deviceNotes(client, id);
 * await notes.save('comment', 'rack 2', 7);
 * ```
 *
 * @packageDocumentation
 */
import type { QueryClient } from '@tanstack/svelte-query';
import { api, unwrap } from '#lib/api/client.ts';
import { showSaved } from '#lib/query/records.ts';
import { annotationQuery, deviceRecordQuery } from '#lib/query/reads-inventory.ts';
import { names } from './bodies.ts';
import type { Versioned } from './box-in-place.svelte.ts';

/** The two notes that an operator writes. */
export type Note = 'comment' | 'tags';

/** What the notes of a record have in common. */
export interface Noted {
	id: string;
	version: number;
	comment: string;
	tags: string[];
}

/** Reads and writes the notes of one record. */
export interface Notes {
	read: (note: Note) => Promise<Versioned>;
	save: (note: Note, value: string, version: number) => Promise<Versioned>;
}

/**
 * One note of a record as text.
 *
 * @param record - The stored record.
 * @param note - Which note.
 * @returns The text with the record's version.
 */
export function noteText(record: Noted, note: Note): Versioned {
	const value = note === 'tags' ? record.tags.join(', ') : record.comment;
	return { value, version: record.version };
}

/**
 * The body that changes one note.
 *
 * @param note - Which note.
 * @param value - The text; tags are names with commas between them.
 * @param version - The version that the change is based on.
 * @returns The `PATCH` body.
 */
export function noteBody(note: Note, value: string, version: number) {
	return note === 'tags' ? { version, tags: names(value) } : { version, comment: value };
}

/**
 * Join a record's read and write.
 *
 * @param client - The page's query client.
 * @param key - The record's read.
 * @param shownIn - The reads that show the note.
 * @param get - Reads the record from vakr.
 * @param patch - Sends the change.
 * @returns The notes.
 */
function notesOf(
	client: QueryClient,
	key: 'annotation' | 'device-record',
	shownIn: readonly string[],
	get: () => Promise<Noted>,
	patch: (body: ReturnType<typeof noteBody>) => Promise<Noted>
): Notes {
	const shown = async (record: Noted, note: Note) => {
		await showSaved(client, key, record);
		return noteText(record, note);
	};
	return {
		read: async (note) => shown(await get(), note),
		save: async (note, value, version) => {
			const stored = await shown(await patch(noteBody(note, value, version)), note);
			for (const name of shownIn) void client.invalidateQueries({ queryKey: [name] });
			return stored;
		}
	};
}

/**
 * The notes of a device.
 *
 * @param client - The page's query client.
 * @param id - The device's UUID.
 * @returns The notes.
 */
export function deviceNotes(client: QueryClient, id: string): Notes {
	return notesOf(
		client,
		'device-record',
		['device', 'devices', 'dashboard-view'],
		() => deviceRecordQuery(id).queryFn(),
		(body) =>
			unwrap(
				api.PATCH('/api/v1/devices/{device_uuid}', {
					params: { path: { device_uuid: id } },
					body
				})
			)
	);
}

/**
 * The notes of an interface.
 *
 * @param client - The page's query client.
 * @param id - The interface's UUID.
 * @returns The notes.
 */
export function interfaceNotes(client: QueryClient, id: string): Notes {
	return notesOf(
		client,
		'annotation',
		['interface', 'interfaces', 'device-interfaces', 'high-priority', 'wan', 'dashboard-view'],
		() => annotationQuery(id).queryFn(),
		(body) =>
			unwrap(
				api.PATCH('/api/v1/interfaces/{interface_uuid}/annotation', {
					params: { path: { interface_uuid: id } },
					body
				})
			)
	);
}
