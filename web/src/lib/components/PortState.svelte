<!--
@component
The state of a port in one word, with its level, and what is known of it (E.56 #1 to #7, UI-011,
WEB-T09; Appendix E.58 #16).

The API gives the word, the level and the times; nothing is decided here. Each level has a sign of
its own beside its colour. A port of tier Other that is down has the level `none`: plain text,
because nobody watches it. The pair of admin and oper states stands beside the word, never alone.

Example: `<PortState link={row.current.link} pair={row.current.state} {zone} />`
-->
<script lang="ts">
	import type { LinkView, Reading } from '#lib/api/types.ts';
	import { shortTime, sinceWords } from '#lib/format/since.ts';

	interface Props {
		link: LinkView;
		/** The admin and oper state, such as `up/down`. */
		pair: Reading | null;
		zone: string;
	}

	const { link, pair, zone }: Props = $props();
	const LOOK: Record<LinkView['level'], [family: string, sign: string]> = {
		good: ['t-good', '✔'],
		error: ['t-error', '✖'],
		warning: ['t-warning', '◆'],
		attention: ['t-attention', '▲'],
		neutral: ['t-neutral', '○'],
		none: ['', '']
	};
	const look = $derived(LOOK[link.level]);
	/** Nobody knows an Unknown port's state, which is not the same as a port that a person shut. */
	const sign = $derived(link.word === 'Unknown' ? '?' : look[1]);
	const words = $derived.by(() => {
		const now = new Date();
		if (link.word === 'Up') return [];
		const traffic = link.last_traffic_at
			? `last traffic ${shortTime(link.last_traffic_at, zone, now)}`
			: null;
		return [sinceWords(link.since, zone, now), traffic, link.reason].filter((w) => w !== null);
	});
</script>

<span class="port" data-testid="port-state" data-level={link.level}>
	{#if link.level === 'none'}
		<span class="word">{link.word}</span>
	{:else}
		<span class={['word t-badge', look[0]]}>
			<span aria-hidden="true">{sign}</span>
			{link.word}
		</span>
	{/if}
	{#if pair && pair.value !== null}<span class="muted">{pair.text}</span>{/if}
	{#if words.length > 0}<span class="more">{words.join('; ')}</span>{/if}
</span>

<style>
	.port {
		display: inline-flex;
		flex-wrap: wrap;
		gap: 0 0.5rem;
		align-items: center;
		font-size: 0.93rem;
	}
	.t-badge {
		padding: 0.05rem 0.55rem;
		font-weight: 600;
		white-space: nowrap;
	}
	.t-neutral {
		border-style: dashed;
	}
</style>
