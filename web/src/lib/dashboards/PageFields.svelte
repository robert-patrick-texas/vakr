<!--
@component
The fields of a custom page itself: its name, its description, and how often it refreshes (UI-004;
Appendix E.31, E.61 #2).

What a page is about is chosen when it is made, and only shown here.

Example: `<PageFields bind:name bind:description bind:refresh about="set" />`
-->
<script lang="ts">
	import type { Draft } from './editor.ts';
	import { LIMITS, REFRESH_CHOICES } from './editor.ts';

	interface Props {
		name: string;
		description: string;
		refresh: number;
		about: Draft['about'];
	}

	let {
		name = $bindable(),
		description = $bindable(),
		refresh = $bindable(),
		about
	}: Props = $props();
	/** A page of the API can have an interval that is none of the choices: it is kept. */
	const choices = $derived(
		[...new Set<number>([...REFRESH_CHOICES, refresh])].sort((a, b) => a - b)
	);
	const words = (s: number) => (s < 60 || s % 60 > 0 ? `${s} s` : `${s / 60} min`);
</script>

<div class="fields">
	<label>Name <input class="name" maxlength={LIMITS.name} required bind:value={name} /></label>
	<label class="long">
		Description <input maxlength={LIMITS.description} bind:value={description} />
	</label>
	<label>
		Refresh every
		<select bind:value={refresh}>
			{#each choices as s (s)}<option value={s}>{words(s)}</option>{/each}
		</select>
	</label>
	<span class="muted">
		{about === 'device' ? 'A page for any device.' : 'A page for a set of devices.'} Everybody sees it,
		and every operator can change it.
	</span>
</div>

<style>
	.fields {
		display: flex;
		flex-wrap: wrap;
		gap: 0.3rem 1rem;
		align-items: center;
		margin-bottom: 0.4rem;
		font-size: 0.93rem;
	}
	.name {
		width: 18rem;
		font-weight: 600;
	}
	.long input {
		width: 24rem;
	}
</style>
