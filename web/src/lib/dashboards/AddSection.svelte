<!--
@component
Every kind of section, to add one at the end of the page (UI-004; Appendix E.61 #4, #5, E.63 #9).

Each has its name and one line on what it shows. The sections about one device are on pages for any
device alone, and the panel says so on the others.

Example: `<AddSection anyDevice={false} full={false} onAdd={add} />`
-->
<script lang="ts">
	import { LIMITS } from './editor.ts';
	import { KINDS, type Kind } from './kinds.ts';

	interface Props {
		/** The page is for any device. */
		anyDevice: boolean;
		/** The page has as many sections as it can. */
		full: boolean;
		onAdd: (kind: Kind) => void;
	}

	const { anyDevice, full, onAdd }: Props = $props();
	const kinds = $derived(
		(Object.entries(KINDS) as [Kind, (typeof KINDS)[Kind]][]).filter(
			([, spec]) => anyDevice || !spec.oneDevice
		)
	);
</script>

<section class="t-panel add" aria-labelledby="add-section">
	<h2 id="add-section">Add a section</h2>
	{#if full}
		<p>A page has at most {LIMITS.widgets} sections.</p>
	{:else}
		<ul>
			{#each kinds as [kind, spec] (kind)}
				<li>
					<button type="button" onclick={() => onAdd(kind)} aria-describedby="add-{kind}">
						+ {spec.name}
					</button>
					<span class="muted" id="add-{kind}">{spec.about}</span>
				</li>
			{/each}
		</ul>
	{/if}
	{#if !anyDevice}
		<p class="muted">Sections about one device, such as its ping, are on pages for any device.</p>
	{/if}
</section>

<style>
	.add {
		margin-top: 0.7rem;
		padding: 0.6rem 0.9rem 0.8rem;
	}
	h2 {
		margin: 0 0 0.3rem;
	}
	ul {
		display: grid;
		grid-template-columns: repeat(auto-fill, minmax(min(24rem, 100%), 1fr));
		gap: 0.35rem 1rem;
		margin: 0;
		padding: 0;
		list-style: none;
	}
	li {
		display: flex;
		gap: 0.6rem;
		align-items: baseline;
		font-size: 0.87rem;
	}
	li button {
		flex: none;
		padding: 0.15rem 0.6rem;
	}
	p {
		margin: 0.4rem 0 0;
		font-size: 0.87rem;
	}
</style>
