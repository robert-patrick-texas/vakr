<!--
@component
The figures that a person reads first of a device: loss, delay, jitter, SNMP, the agent's age and its
interfaces (12.4, UI-003; Appendix E.58 #2).

The device page and the section "Key figures" of a custom page both show it (E.63 #1).

Example: `<DeviceFigures detail={d} />`
-->
<script lang="ts">
	import type { DeviceAnswer, Reading } from '#lib/api/types.ts';
	import FigureStrip, { type Figure } from './FigureStrip.svelte';

	interface Props {
		detail: DeviceAnswer;
	}

	const { detail }: Props = $props();

	/**
	 * The figures that a person reads first.
	 *
	 * @param d - The answer.
	 * @returns Six figures, each from the API's own words.
	 */
	function figures(d: DeviceAnswer): Figure[] {
		const { row } = d;
		const fact = (label: string): Reading =>
			(d.facts.find(([name]) => String(name) === label)?.[1] as Reading | undefined) ?? {
				text: '—',
				value: null,
				reason: 'not in the answer',
				stale: false
			};
		const from = row.collector.value === null ? '' : `from ${row.collector.text}`;
		// The count comes from the inventory. Without a fresh SNMP answer it is the last one known.
		const counted = row.freshness.value === 'fresh' && row.snmp.value === 'responding';
		return [
			{ name: 'Loss', reading: row.loss, note: from },
			{ name: 'Delay, median', reading: row.latency, note: from },
			{ name: 'Jitter', reading: fact('Jitter'), note: from },
			{ name: 'SNMP', reading: row.snmp, note: `polled ${row.last_poll.text}` },
			{ name: 'Agent up', reading: row.uptime, note: 'SNMP agent, not chassis' },
			{
				name: 'Interfaces up',
				reading: { ...row.interfaces, stale: !counted },
				note: counted ? 'active / total' : 'last known'
			}
		];
	}
</script>

<FigureStrip label="Newest figures" figures={figures(detail)} />
