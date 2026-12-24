<!--
@component
The comment or the tags of a device or an interface, changed where they stand by an operator or an admin
(META-007, META-013, SEC-006; Appendix E.62 #23 to #25).

It takes the record that the page has read, and says nothing more while there is none.

Example: `<NoteInPlace note="comment" of="core1" record={record.data} {notes} />`
-->
<script lang="ts">
	import type { Snippet } from 'svelte';
	import { canAnnotate } from '#lib/api/session.svelte.ts';
	import { noteText, type Note, type Notes } from './notes.ts';
	import ValueInPlace from './ValueInPlace.svelte';

	interface Props {
		note: Note;
		/** The device or the interface, by name. */
		of: string;
		record: Parameters<typeof noteText>[0];
		notes: Notes;
		/** The value as the page draws it, such as tags that are links. */
		children?: Snippet;
	}

	const { note, of, record, notes, children }: Props = $props();
</script>

<ValueInPlace
	name={note === 'tags' ? 'Tags' : 'Comment'}
	{of}
	record={noteText(record, note)}
	editable={canAnnotate()}
	hint={note === 'tags' ? 'A comma between two tags.' : undefined}
	save={(value, version) => notes.save(note, value, version)}
	read={() => notes.read(note)}
	{children}
/>
