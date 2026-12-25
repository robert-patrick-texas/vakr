<!--
@component
A line that stands for many devices of one kind, and opens (UI-005; Appendix E.62 #10).

It says how many there are, of which kind, and their one fault with the time of the first, or that none
of them is in trouble. Devices that nobody polls are never called OK: their line has the state that says why.

Example: `<GroupLine {group} open={false} onToggle={toggle} />`
-->
<script lang="ts">
	import { masterZone } from '#lib/api/session.svelte.ts';
	import { sinceWords } from '#lib/format/since.ts';
	import type { DeviceGroup } from '#lib/sites/groups.ts';
	import { inTrouble, notPolled } from '#lib/sites/groups.ts';
	import { isMaintenance } from '#lib/sites/trouble.ts';

	interface Props {
		group: DeviceGroup;
		open: boolean;
		onToggle: () => void;
	}

	const { group, open, onToggle }: Props = $props();
	const status = $derived(group.rows[0]?.status);
	const trouble = $derived(group.rows[0] !== undefined && inTrouble(group.rows[0]));
	const off = $derived(group.rows[0] !== undefined && notPolled(group.rows[0]));
	const first = $derived(
		group.rows
			.flatMap((r) => r.status_since ?? [])
			.sort((a, b) => Date.parse(a) - Date.parse(b))[0] ?? null
	);
	const offNote = $derived(
		isMaintenance(status?.label ?? '') ? status?.label : `not polled: ${status?.label}`
	);
	const note = $derived(
		trouble
			? [status?.label, sinceWords(first, masterZone(), new Date())].filter(Boolean).join(' ')
			: off
				? offNote
				: 'no trouble'
	);
</script>

<button type="button" class="line" data-stop aria-expanded={open} onclick={onToggle}>
	<span class="arrow" aria-hidden="true">{open ? '▾' : '▸'}</span>
	<span class={['sign', trouble || off ? String(status?.color) : 'green']} aria-hidden="true">
		{trouble || off ? status?.icon : '✔'}
	</span>
	<b>{group.title}</b>
	<span class="note">{note}</span>
</button>

<style>
	.line {
		width: 100%;
		padding: 0.3rem 0.6rem;
		border: 0;
		border-radius: 0;
		background: var(--surface-alt);
		color: var(--ink);
		font-size: 0.93rem;
		text-align: left;
	}
	.sign {
		margin: 0 0.3rem;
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
	.note {
		margin-left: 0.4rem;
		color: var(--ink-secondary);
		font-size: 0.9em;
	}
</style>
