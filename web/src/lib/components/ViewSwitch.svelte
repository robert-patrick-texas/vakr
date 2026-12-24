<!--
@component
A few ways to draw one thing, as a group of buttons with the chosen one pressed (Appendix E.58, E.59 #2).
The page keeps the choice (`state/choice.ts`).

Example: `<ViewSwitch label="View" choices={[['three', 'Three graphs']]} value={view} onChoose={set} />`
-->
<script lang="ts" generics="T extends string">
	import { announce } from '#lib/a11y/announce.svelte.ts';

	interface Props {
		/** Names the group, in sight and for a screen reader. */
		label: string;
		/** Value and words of each choice. */
		choices: readonly (readonly [T, string])[];
		value: T;
		onChoose: (value: T) => void;
	}

	const { label, choices, value, onChoose }: Props = $props();
	const id = $props.id();
</script>

<div class="switch" role="group" aria-labelledby={id}>
	<span class="muted" {id}>{label}</span>
	{#each choices as [choice, words] (choice)}
		<button
			type="button"
			aria-pressed={choice === value}
			onclick={() => {
				onChoose(choice);
				announce(`${label}: ${words}`);
			}}
		>
			{words}
		</button>
	{/each}
</div>

<style>
	.switch {
		display: inline-flex;
		flex-wrap: wrap;
		gap: 0.2rem;
		align-items: center;
		font-size: 0.87rem;
	}
	.switch span {
		margin-right: 0.2rem;
	}
	.switch button {
		padding: 0.15rem 0.55rem;
	}
</style>
