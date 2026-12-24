<!--
@component
The state of a port, in a list and at the head of its page: one word, how much it matters, since
when it is down, and when its last traffic passed (12.5, UI-011, WEB-T09, E.56, E.58 #16, E.59 #6).
The API gives the word, the level and the times; `format/ports.ts` words them.

In a list "Up" is a quiet word. A watched port that is down has a badge: red ✖, orange ◆, amber ▲, then
grey ○, the older its last traffic is; the line under it says when that was, so the
colour never stands alone. A port that nobody watches is plain text. The admin and oper
state, such as "up/down", stands in small print beside the word, or first in the line under it.
A port that is down takes two lines, as the other cells of its row do; on a wall, which
has less room and nobody to scroll it, it may take more. `brief` leaves out all
but the word, and for a watched port that is down the time of its last traffic, for a row
of one line. `head` has the word as a badge and the pair, for the first line of a page, which has
the times in its second line (`portTimes`).

Example: `<PortCell current={row.current} />`
-->
<script lang="ts">
	import { masterZone } from '#lib/api/session.svelte.ts';
	import type { InterfaceListRow } from '#lib/api/types.ts';
	import { pairWords, portWords } from '#lib/format/ports.ts';
	import { inKiosk } from '#lib/state/kiosk-context.ts';

	interface Props {
		current: Pick<InterfaceListRow['current'], 'link' | 'state'>;
		brief?: boolean;
		head?: boolean;
	}

	const { current, brief = false, head = false }: Props = $props();
	const kiosk = inKiosk();
	const port = $derived(portWords(current.link, masterZone()));
	const word = $derived(current.link.word);
	const badge = $derived(port.icon !== null && (head || word !== 'Up'));
	const pair = $derived(pairWords(current.link, current.state.value));
	/** Beside the word: since when a port is down. A port that is shut has no room for it there. */
	const beside = $derived(
		brief ? null : word === 'Down' ? port.since : word === 'Up' ? pair : null
	);
	const under = $derived(
		brief
			? port.concern && port.note
			: word !== 'Up' &&
					[pair, word === 'Admin down' ? port.since : null, port.note].filter(Boolean).join(', ')
	);
</script>

{#snippet said()}
	<span
		class={['word', port.family, port.family && (badge ? 't-badge' : 't-family-ink')]}
		title={port.title}
		data-link={current.link.level}
	>
		{#if badge}<span aria-hidden="true">{port.icon}&nbsp;</span>{/if}{word}
	</span>
{/snippet}

{#if head}
	<span class="head" data-testid="port-state">
		{@render said()}
		{#if pair}<span class="muted">{pair}</span>{/if}
	</span>
{:else}
	<div class={{ whole: word === 'Down' && !brief && !kiosk }}>
		{@render said()}
		{#if beside}<span class={['small', { muted: word === 'Up' }]}>{beside}</span>{/if}
		{#if under}<div class="small under">{under}</div>{/if}
	</div>
{/if}

<style>
	.word,
	.head,
	.whole {
		white-space: nowrap;
	}
	.head {
		display: inline-flex;
		flex: none;
		gap: 0.5rem;
		align-items: center;
	}
	.t-badge {
		display: inline-block;
		padding: 0 0.45rem;
		font-size: 0.85em;
		font-weight: 600;
	}
	.t-badge.t-neutral {
		border-style: dashed;
	}
	.small {
		font-size: 0.85em;
	}
	/* Why a state is unknown is a sentence: it wraps here and never widens the table. */
	.under {
		max-width: 12rem;
	}
	.whole .under {
		max-width: none;
	}
</style>
