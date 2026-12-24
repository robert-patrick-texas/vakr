<!--
@component
The state of a port in a list: one word, how much it matters, since when it is down, and when its
last traffic passed (12.5, UI-011, E.56, E.59 #6).

"Up" is a quiet word. A watched port that is down has a badge: red ✖, orange ◆, amber ▲, then
grey ○, the older its last traffic is; the line under it says when that was, so the
colour never stands alone. A port that nobody watches is plain text. The admin and oper
state, such as "up/down", follows in small print. `brief` leaves out all but the word, and for a
watched port that is down the time of its last traffic, for a row of one line.

Example: `<PortCell current={row.current} />`
-->
<script lang="ts">
	import { masterZone } from '#lib/api/session.svelte.ts';
	import type { InterfaceListRow } from '#lib/api/types.ts';
	import { portWords } from '#lib/format/ports.ts';

	interface Props {
		current: Pick<InterfaceListRow['current'], 'link' | 'state'>;
		brief?: boolean;
	}

	const { current, brief = false }: Props = $props();
	const port = $derived(portWords(current.link, masterZone()));
	const badge = $derived(port.icon !== null);
	const notes = $derived(brief ? (port.concern ? port.notes.slice(-1) : []) : port.notes);
	/** With a state that nobody knows, the pair is only the last one read. */
	const before = $derived(current.link.word === 'Unknown' ? 'was ' : '');
	const pair = $derived(brief ? null : current.state.value);
</script>

<span
	class={['word', port.family, port.family && (badge ? 't-badge' : 't-family-ink')]}
	title={port.title}
	data-link={current.link.level}
>
	{#if port.icon}<span aria-hidden="true">{port.icon}&nbsp;</span>{/if}{current.link.word}
</span>
{#if pair}<span class="small muted">{before}{pair}</span>{/if}
{#each notes as note (note)}
	<div class="small note">{note}</div>
{/each}

<style>
	.word {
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
	.note {
		max-width: 12rem;
	}
</style>
