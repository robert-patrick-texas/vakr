<!--
@component
The comment or the tags of a device or an interface, changed where they stand by an operator or an admin
(META-007, META-013, SEC-006; Appendix E.62 #23 to #25).

It takes the record that the page has read, and says nothing more while there is none. A change goes to that
record, by its own UUID, whatever the page shows by then.

Example: `<NoteInPlace kind="device" note="comment" of="core1" record={record.data} />`
-->
<script lang="ts">
	import type { Snippet } from 'svelte';
	import { useQueryClient } from '@tanstack/svelte-query';
	import { canAnnotate } from '#lib/api/session.svelte.ts';
	import type { Target } from './box-in-place.svelte.ts';
	import { deviceNotes, interfaceNotes, noteText, type Note, type Noted } from './notes.ts';
	import ValueInPlace from './ValueInPlace.svelte';

	interface Props {
		/** What the record is. */
		kind: 'device' | 'interface';
		note: Note;
		/** The device or the interface, by name. */
		of: string;
		record: Noted | undefined;
		/** The value as the page draws it, such as tags that are links. */
		children?: Snippet;
	}

	const { kind, note, of, record, children }: Props = $props();
	const client = useQueryClient();
	const target = $derived.by((): Target | null => {
		if (!record) return null;
		// Fixed here, and not read again when the box saves: the page may show another record by then.
		const [id, which] = [record.id, note];
		const notes = (kind === 'device' ? deviceNotes : interfaceNotes)(client, id);
		return {
			id,
			of,
			record: noteText(record, which),
			save: (value, version) => notes.save(which, value, version),
			read: () => notes.read(which)
		};
	});
</script>

<ValueInPlace
	name={note === 'tags' ? 'Tags' : 'Comment'}
	{of}
	{target}
	editable={canAnnotate()}
	hint={note === 'tags' ? 'A comma between two tags.' : undefined}
	{children}
/>
