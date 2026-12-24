<!--
@component
How the newest manual rediscovery of a device goes, or how it ended (DISC-003, DISC-010; operators
and admins; E.32, E.48; Appendix E.58 #8).

**Discover now** stands beside the device's name. `line` is the line under the name: it shows
while a discovery waits or runs, once one has ended, and when a request was refused. While it
waits, **Cancel** takes it back (E.49). Without `line` it is the part **Rediscovery** of the page: what
a discovery does, and the newest one, whoever asked for it. The parent renders both only for
operators and admins.

Example: `<RediscoverPanel {rediscovery} line />`
-->
<script lang="ts">
	import { masterZone } from '#lib/api/session.svelte.ts';
	import { formatZoned } from '#lib/format/time.ts';
	import type { Rediscovery } from '#lib/operations/rediscovery.svelte.ts';
	import { outcomeText } from '#lib/operations/words.ts';
	import { noteOf } from '#lib/state/page-state.ts';
	import OpenPart from './OpenPart.svelte';
	import PageStatus from './PageStatus.svelte';

	interface Props {
		rediscovery: Rediscovery;
		/** The line under the device's name, and not the part. */
		line?: boolean;
	}

	const { rediscovery: r, line = false }: Props = $props();
	const op = $derived(r.op);
</script>

{#snippet outcome()}
	{#if op}
		{outcomeText(op)}.
		<span class="muted">
			Requested by {op.requested_by} at {formatZoned(
				op.requested_at,
				masterZone()
			)}{#if op.finished_at}; ended {formatZoned(op.finished_at, masterZone())}{/if}.
		</span>
	{/if}
{/snippet}

{#if line}
	{#if op && r.news}
		<p class="line" role="status" data-testid="rediscovery-status" data-state={op.state}>
			<b>Discovery</b>
			{@render outcome()}
			{#if op.state === 'queued'}
				<button
					type="button"
					data-testid="rediscovery-cancel"
					disabled={r.cancelling}
					onclick={r.cancel}
				>
					Cancel
				</button>
			{/if}
		</p>
	{/if}
	{#if r.refusal}<p class="notice t-message t-attention" role="alert">{r.refusal}</p>{/if}
{:else}
	<OpenPart
		title="Rediscovery"
		testid="rediscovery"
		note={noteOf(r.read, (newest) =>
			newest ? `last one ${formatZoned(newest.requested_at, masterZone())}` : 'none by hand yet'
		)}
	>
		<p class="muted">
			<b>Discover now</b> walks the device's interface tables now instead of at its next scheduled rediscovery.
			A collector picks the request up within seconds; new, renumbered, and missing interfaces are reconciled
			as in any rediscovery.
		</p>
		<PageStatus state={r.read} label="Rediscovery">
			{#snippet children(newest)}
				{#if newest}<p data-testid="rediscovery-last">{@render outcome()}</p>{/if}
			{/snippet}
		</PageStatus>
	</OpenPart>
{/if}

<style>
	.line {
		margin: 0.3rem 0;
		font-size: 0.93rem;
	}
	.line button {
		padding: 0.1rem 0.6rem;
	}
</style>
