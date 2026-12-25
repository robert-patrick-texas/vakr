<!--
@component
What a save warns of, each with the field that it is about (META-008, META-009, UI-011).

The API's words say only what is wrong, such as "not set; SNMP polling will fail …", and name the field apart.

Example: `<Warnings notes={record.warnings} />`
-->
<script lang="ts">
	import { LABELS } from './DeviceFields.svelte';

	interface Props {
		notes: readonly { field: string; message: string }[];
	}

	const { notes }: Props = $props();

	/**
	 * Name the field of a warning as the forms do.
	 *
	 * @param field - Such as `credential`, or `devices[3].credential` of an add of many devices.
	 * @returns Such as `SNMP credential`.
	 */
	function labelOf(field: string): string {
		const key = field.slice(field.lastIndexOf('.') + 1);
		const words = key.replaceAll('_', ' ');
		return (
			(LABELS as Record<string, string>)[key] ?? words.charAt(0).toUpperCase() + words.slice(1)
		);
	}
</script>

{#each notes as w (w.field)}
	<p><strong>Warning:</strong> {labelOf(w.field)}: {w.message}</p>
{/each}
