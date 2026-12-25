<!--
@component
What a bulk add did: how many devices it added, any warnings, and a link to each device (E.45).

It takes the keyboard's place, as `SavedNotice` does, since the form and its
button go away (UI-011).

Example: `<BulkAdded answer={added} />`
-->
<script lang="ts">
	import { onMount } from 'svelte';
	import type { DeviceBatchOut } from '#lib/api/types.ts';
	import { deviceHref } from '#lib/links.ts';
	import { some } from '#lib/format/counts.ts';

	interface Props {
		answer: DeviceBatchOut;
	}

	const { answer }: Props = $props();
	let box: HTMLElement;

	onMount(() => box.focus());
</script>

<div
	class="notice t-message t-neutral"
	role="status"
	tabindex="-1"
	data-testid="bulk-added"
	bind:this={box}
>
	<p>Added {some(answer.added, 'device')}. Collectors discover them within a minute.</p>
	{#each answer.warnings as w (w.field)}<p><strong>Warning:</strong> {w.message}</p>{/each}
	<ul class="added">
		{#each answer.devices as d (d.id)}
			{#if d.id}<li><a href={deviceHref(d.id)}>{d.name}</a></li>{/if}
		{/each}
	</ul>
</div>

<style>
	.added {
		columns: 16rem;
		margin: 0;
	}
</style>
