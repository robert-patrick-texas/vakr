<!--
@component
One square of a board: a device or a whole site, with its sign and its name (UI-011, WEB-T09;
Appendix E.62 #6).

The sign is the API's icon, so the state is never told by its colour alone. Its name and its state are
what a screen reader hears, and `data-says` is what the board shows in words for the square under the
pointer or the keyboard. A square with its room is 24 px, also a small one. On a kiosk display it is a
picture and no link (UI-013).

Example: `<Square href={deviceHref(d.id)} name={d.name} state={d.state} large />`
-->
<script lang="ts">
	import type { Mark } from '#lib/sites/board.ts';
	import { inKiosk } from '#lib/state/kiosk-context.ts';

	interface Props {
		href: string;
		name: string;
		state: Mark;
		/** Something else to say than the state, such as how many devices a site has. */
		note?: string;
		/** Drawn large, for what needs a look. */
		large?: boolean;
	}

	const { href, name, state, note, large = false }: Props = $props();
	const wall = inKiosk();
	const says = $derived([name, state.label, note].filter(Boolean).join(', '));
	const tone = $derived(
		state.color === 'amber' && state.icon === '?' ? 'unknown' : String(state.color)
	);
</script>

{#snippet face()}
	<span class={['face', tone, { large }]} aria-hidden="true">{state.icon}</span>
{/snippet}

{#if wall}
	<span class="square" role="img" aria-label={says} data-says={says}>{@render face()}</span>
{:else}
	<a class="square" {href} aria-label={says} data-says={says} data-stop>{@render face()}</a>
{/if}

<style>
	.square {
		display: grid;
		place-items: center;
		width: 24px;
		height: 24px;
		text-decoration: none;
	}
	.face {
		display: grid;
		place-items: center;
		width: 14px;
		height: 14px;
		border: 1px solid transparent;
		border-radius: 3px;
		font-family: var(--font-body);
		font-size: 9px;
		line-height: 1;
	}
	.large {
		width: 22px;
		height: 22px;
		border-radius: 4px;
		font-size: 12px;
	}
	.red {
		background: var(--edge-error);
		color: var(--page);
	}
	.amber {
		background: var(--edge-attention);
		color: var(--page);
	}
	.unknown {
		background: var(--fill-attention);
		border-color: var(--edge-attention);
		color: var(--ink-attention);
	}
	.green {
		background: var(--fill-good);
		color: var(--ink-good);
	}
	.gray {
		background: var(--fill-neutral);
		border: 1px dashed var(--edge-neutral);
		color: var(--ink-neutral);
	}
</style>
