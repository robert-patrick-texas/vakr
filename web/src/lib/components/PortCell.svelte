<!--
@component
The state of a port in a list: one word, how much it matters, since when it is down, and when its
last traffic passed (12.5, UI-011, E.56, E.59 #6).

"Up" is a quiet word. A watched port that is down has a badge: red ✖, orange ◆, amber ▲, then
grey ○, the older its last traffic is; the line under it says when that was, so the
colour never stands alone. A port that nobody watches is plain text. The admin and oper
state, such as "up/down", stands in small print beside the word, or first in the line under it.
A port that is down takes two lines, as the other cells of its row do; on a wall, which
has less room and nobody to scroll it, it may take more. `brief` leaves out all
but the word, and for a watched port that is down the time of its last traffic, for a row
of one line.

Example: `<PortCell current={row.current} />`
-->
<script lang="ts">
	import { masterZone } from '#lib/api/session.svelte.ts';
	import type { InterfaceListRow } from '#lib/api/types.ts';
	import { portWords } from '#lib/format/ports.ts';
	import { inKiosk } from '#lib/state/kiosk-context.ts';

	interface Props {
		current: Pick<InterfaceListRow['current'], 'link' | 'state'>;
		brief?: boolean;
	}

	const { current, brief = false }: Props = $props();
	const kiosk = inKiosk();
	const port = $derived(portWords(current.link, masterZone()));
	const badge = $derived(port.icon !== null);
	const word = $derived(current.link.word);
	/** With a state that nobody knows, the pair is only the last one read. */
	const pair = $derived(
		current.state.value === null
			? null
			: `${word === 'Unknown' ? 'was ' : ''}${current.state.value}`
	);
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

<div class={{ whole: word === 'Down' && !brief && !kiosk }}>
	<span
		class={['word', port.family, port.family && (badge ? 't-badge' : 't-family-ink')]}
		title={port.title}
		data-link={current.link.level}
	>
		{#if port.icon}<span aria-hidden="true">{port.icon}&nbsp;</span>{/if}{word}
	</span>
	{#if beside}<span class={['small', { muted: word === 'Up' }]}>{beside}</span>{/if}
	{#if under}<div class="small under">{under}</div>{/if}
</div>

<style>
	.word,
	.whole {
		white-space: nowrap;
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
