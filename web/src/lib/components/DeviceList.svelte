<!--
@component
The devices of a site as a narrow list, one of them chosen (UI-005, UI-009, UI-011; Appendix E.62 #9,
#10 and #14).

The list is one stop of the Tab key: the arrow keys go from row to row, and the device under the
keyboard is chosen a moment later. A line that opens holds many devices of one kind. The state is
narrow: "✖ Down" in red, else the sign, with the reason under the name. The name has the whole width where it
needs it: the loss and the delay then go under it. A name that is longer still is cut in its middle.

Example: `<DeviceList {groups} {chosen} onChoose={pick} isOpen={…} onToggle={…} />`
-->
<script lang="ts">
	import { onDestroy } from 'svelte';
	import { roving } from '#lib/a11y/roving.ts';
	import type { DeviceRow } from '#lib/api/types.ts';
	import { statusWords } from '#lib/format/status.ts';
	import type { DeviceGroup } from '#lib/sites/groups.ts';
	import { inTrouble } from '#lib/sites/groups.ts';
	import GroupLine from './GroupLine.svelte';
	import MiddleCut from './MiddleCut.svelte';

	/** How long the keyboard rests on a row before the device is read. */
	const REST_MS = 250;

	interface Props {
		groups: DeviceGroup[];
		/** The UUID of the chosen device. */
		chosen: string | null;
		onChoose: (id: string) => void;
		isOpen: (group: DeviceGroup) => boolean;
		onToggle: (group: DeviceGroup) => void;
		/** How many rows of a line that opens are shown. */
		shownOf: (group: DeviceGroup) => number;
		onMore: (group: DeviceGroup) => void;
	}

	const { groups, chosen, onChoose, isOpen, onToggle, shownOf, onMore }: Props = $props();
	let rest: ReturnType<typeof setTimeout> | undefined;
	onDestroy(() => clearTimeout(rest));

	/**
	 * Choose the device that an arrow key went to, once the keyboard rests there.
	 *
	 * @param stop - The control with the keyboard.
	 */
	function follow(stop: HTMLElement): void {
		clearTimeout(rest);
		const id = stop.dataset['id'];
		if (id) rest = setTimeout(() => onChoose(id), REST_MS);
	}
</script>

{#snippet line(r: DeviceRow)}
	{const words = $derived(statusWords(r.status))}
	<li>
		<button
			type="button"
			class="device"
			data-stop
			data-id={r.device_id}
			aria-current={r.device_id === chosen ? 'true' : undefined}
			onclick={() => onChoose(r.device_id)}
		>
			<span class={['state', String(r.status.color)]}>
				<span aria-hidden="true">{r.status.icon}</span>
				{#if r.status.color === 'red'}{words.word}{:else}<span class="sr-only">
						{r.status.label}
					</span>{/if}
			</span>
			<span class="facts">
				<span class="name">
					{#if r.key_device}<span aria-hidden="true">★&nbsp;</span><span class="sr-only">
							Key device
						</span>{/if}<MiddleCut text={r.name} />
				</span>
				<span class="nums">
					<span class="num">{r.loss.value === null ? '—' : r.loss.text}</span>
					<span class="num">{r.latency.value === null ? '—' : r.latency.text}</span>
				</span>
				{#if inTrouble(r) && r.status.color !== 'red'}
					<span class="why" aria-hidden="true">
						{[words.word, words.why].filter(Boolean).join(', ')}
					</span>
				{/if}
			</span>
		</button>
	</li>
{/snippet}

<ul class="list t-panel" aria-label="Devices" {@attach roving(follow)}>
	{#each groups as g (g.key)}
		{#if g.title !== null}
			<li class="group">
				<GroupLine group={g} open={isOpen(g)} onToggle={() => onToggle(g)} />
			</li>
		{:else if g.heading}
			<li class="heading muted">{g.heading}</li>
		{/if}
		{#if isOpen(g)}
			{#each g.rows.slice(0, shownOf(g)) as r (r.device_id)}{@render line(r)}{/each}
			{#if g.rows.length > shownOf(g)}
				<li class="more">
					<button type="button" data-stop onclick={() => onMore(g)}>
						Show more of {g.rows.length - shownOf(g)}
					</button>
				</li>
			{/if}
		{/if}
	{/each}
</ul>

<style>
	.list {
		max-height: max(20rem, calc(100vh - 7rem));
		margin: 0;
		padding: 0;
		overflow-y: auto;
		list-style: none;
	}
	li + li {
		border-top: 1px solid var(--border);
	}
	.device {
		display: grid;
		grid-template-columns: 3.9rem minmax(0, 1fr);
		gap: 0.5rem;
		align-items: center;
		width: 100%;
		padding: 0.3rem 0.6rem;
		border: 0;
		border-radius: 0;
		background: none;
		color: inherit;
		font-size: 0.93rem;
		text-align: left;
	}
	.device[aria-current='true'] {
		background: var(--fill-selected);
		box-shadow: inset 3px 0 0 var(--action);
	}
	/* Inside the list's edge, which would cut an outline around the row. */
	.list :global(button:focus-visible) {
		outline-offset: -2px;
	}
	.state {
		white-space: nowrap;
		font-weight: 600;
		font-size: 0.87rem;
	}
	.red {
		color: var(--ink-error);
	}
	.amber {
		color: var(--ink-attention);
	}
	.green {
		color: var(--ink-good);
	}
	.gray {
		color: var(--ink-neutral);
	}
	/* The numbers stand beside a short name, and go under one that needs their room. */
	.facts {
		display: flex;
		flex-wrap: wrap;
		gap: 0 0.6rem;
		min-width: 0;
	}
	.name {
		display: flex;
		flex: 1 1 auto;
		min-width: 0;
		max-width: 100%;
	}
	.nums {
		display: flex;
		flex: none;
		gap: 0.6rem;
		margin-left: auto;
	}
	.why {
		width: 100%;
		color: var(--ink-secondary);
		font-size: 0.87em;
	}
	.num {
		white-space: nowrap;
	}
	.heading,
	.more {
		padding: 0.2rem 0.6rem;
		font-size: 0.87rem;
	}
</style>
