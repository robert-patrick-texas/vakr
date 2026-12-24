<!--
@component
The errors of a port and, under them, its dropped packets, each in and out since the sample before
(12.5, UI-002, E.57 #12, E.59 #1).

They are two counts and are never added up (E.57 #13): a full circuit drops packets without one
error. Each row that has this cell says its age in another one. A count that is missing is "—" with its reason, such as "not supported", and never 0.

Example: `<ErrorsCell current={row.current} />`
-->
<script lang="ts">
	import type { InterfaceListRow } from '#lib/api/types.ts';
	import ValueText from './ValueText.svelte';

	interface Props {
		current: Pick<InterfaceListRow['current'], 'errors' | 'discards'>;
	}

	const { current }: Props = $props();
</script>

<div><ValueText reading={current.errors} side="errors in/out" agedRow /></div>
<div><ValueText reading={current.discards} side="drops in/out" agedRow /></div>
