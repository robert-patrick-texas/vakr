<!--
@component
The UI-014 states of one block of data: loading, empty, stale, partial, permission denied,
signed out, not found, and backend unavailable.

Give it the result of `pageState(...)`. Blocking states replace the content
with a message; `ready` renders `children` with the data, under a stale
note (the last refresh failed, or the evidence is old) and partial notes
(telemetry unavailable, an unhealthy collector, a truncated answer). The
notes are `role="status"`: a screen reader hears them when they appear or
change, not at every refresh, because unchanged text is not re-rendered
(12.8). Nothing here says a device is down: backend trouble is named as
backend trouble (UI-015).

Example:
```svelte
<PageStatus state={pageState(query)} emptyText="No devices match.">
  {#snippet children(data)}<DeviceTable rows={data.rows} />{/snippet}
</PageStatus>
```
-->
<script lang="ts" generics="T">
	import type { Snippet } from 'svelte';
	import type { PageState } from '#lib/state/page-state.ts';

	interface Props {
		state: PageState<T>;
		children: Snippet<[T]>;
		/** Shown instead of `children` when the answer holds nothing. */
		emptyText?: string;
		/** Heading level text for screen readers, such as `Devices`. */
		label?: string;
	}

	const { state, children, emptyText = 'Nothing to show.', label = '' }: Props = $props();
	const tone: Record<string, string> = {
		loading: 't-neutral',
		'signed-out': 't-neutral',
		denied: 't-attention',
		'not-found': 't-neutral',
		unavailable: 't-error',
		failed: 't-attention'
	};
</script>

{#if state.kind === 'ready'}
	{#if state.stale || state.partial.length > 0}
		<!-- Side by side where they fit: they stand above what the reader came for. -->
		<div class="notes">
			{#if state.stale}
				<p class="notice t-message t-attention" role="status" data-state="stale">
					<strong>Stale:</strong>
					{state.stale}
				</p>
			{/if}
			{#if state.partial.length > 0}
				<div class="notice t-message t-attention" role="status" data-state="partial">
					<strong>Partial{label ? ` ${label.toLowerCase()}` : ''}:</strong>
					{#if state.partial.length === 1}
						{state.partial[0]}
					{:else}
						<ul>
							{#each state.partial as note (note)}<li>{note}</li>{/each}
						</ul>
					{/if}
				</div>
			{/if}
		</div>
	{/if}
	{#if state.empty}
		<p class="notice t-message t-neutral" data-state="empty">{emptyText}</p>
	{:else}
		{@render children(state.data)}
	{/if}
{:else if state.kind === 'loading'}
	<p class="notice t-message t-neutral muted" aria-busy="true" data-state="loading">
		Loading{label ? ` ${label.toLowerCase()}` : ''}…
	</p>
{:else}
	<div
		class="notice t-message {tone[state.kind] ?? 't-attention'}"
		role="alert"
		data-state={state.kind}
	>
		<strong>{state.title}.</strong>
		{state.detail}
		{#if state.kind === 'signed-out'}<a href="/login">Sign in</a>{/if}
	</div>
{/if}

<style>
	.notes {
		display: flex;
		flex-wrap: wrap;
		gap: 0.3rem 0.5rem;
		margin-bottom: 0.3rem;
	}
	.notes > * {
		flex: 1 1 auto;
		margin: 0;
		padding-block: 0.2rem;
	}
	ul {
		margin: 0.25rem 0 0;
		padding-left: 1.2rem;
	}
</style>
