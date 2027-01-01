<!--
@component
East, West and Both on a section, when two collectors give data (Appendix E.63 #14; MPOS-008).

With one collector that gives data there is no choice. One line then says whose data these are, and why
another one is silent. A section of traffic has no Both: each collector counts the same traffic. Where its
interfaces come from several collectors, the first choice is that mix, such as East and West (E.87 #6). On
a wall display the line stands alone.

Example: `<CollectorSwitch value={who} together onChoose={(next) => (who = next)} />`
-->
<script lang="ts">
	import ViewSwitch from '#lib/components/ViewSwitch.svelte';
	import { collectorName } from '#lib/format/collector-name.ts';
	import { inKiosk } from '#lib/state/kiosk-context.ts';
	import { frameOf } from './page-frame.ts';

	interface Props {
		/** The collectors that are drawn. */
		value: readonly string[];
		/** Several can be drawn beside each other. */
		together?: boolean;
		/** The collectors that the interfaces come from while nobody chose one. */
		mix?: readonly string[];
		onChoose: (collectors: string[]) => void;
	}

	const { value, together = false, mix = [], onChoose }: Props = $props();
	const ALL = 'all';
	const page = frameOf();
	const kiosk = inKiosk();
	const giving = $derived(page().collectors.filter((c) => c.gives_data));
	const silent = $derived(page().collectors.filter((c) => !c.gives_data));
	const namesOf = (ids: readonly string[]) =>
		page()
			.collectors.filter((c) => ids.includes(c.collector_id))
			.map(collectorName)
			.join(' and ');
	const mixed = $derived(mix.length > 1);
	const choices = $derived([
		...(mixed ? [[ALL, namesOf(mix)] as const] : []),
		...giving.map((c) => [c.collector_id, collectorName(c)] as const),
		...(together ? [[ALL, giving.length > 2 ? 'All' : 'Both'] as const] : [])
	]);
	const words = $derived.by(() => {
		if (giving.length === 0) return 'No collector gives data now.';
		const from = `From ${namesOf(value) || 'no collector'}`;
		if (silent.length === 0)
			return page().collectors.length > 1 ? `${from}.` : `${from}, the only collector.`;
		const why = silent.map(
			(c) => `${collectorName(c)} gives no data now${c.reason ? ` (${c.reason})` : ''}`
		);
		return `${from}. ${why.join('. ')}.`;
	});
</script>

{#if giving.length > 1 && !kiosk}
	<ViewSwitch
		label="Collector"
		{choices}
		value={value.length > 1 ? ALL : (value[0] ?? '')}
		onChoose={(next) =>
			onChoose(next !== ALL ? [next] : mixed ? [...mix] : giving.map((c) => c.collector_id))}
	/>
{:else}
	<span class="muted words" data-testid="collector-words">{words}</span>
{/if}

<style>
	.words {
		font-size: 0.87rem;
	}
</style>
