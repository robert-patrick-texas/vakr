<!--
@component
Keywords (META-012, E.48; admins only): which words in an interface's description give it a tier, a
tag or a place on the WAN page.

The keywords that admins keep here live in vakr's database, so the peer copies them. The
configuration files' keywords and the packaged ones show beside them, read-only, each with where it
comes from. Each row says how many interfaces it matches now. Saving, changing or removing a
keyword counts at once, from the descriptions vakr has stored. The try box asks the API what the
keyword in the form would match, and stores nothing. A keyword and a description are untrusted
text: the page shows them as text only.
-->
<script lang="ts">
	import { createMutation, createQuery, useQueryClient } from '@tanstack/svelte-query';
	import { announce } from '#lib/a11y/announce.svelte.ts';
	import { api, unwrap } from '#lib/api/client.ts';
	import { ApiFailure } from '#lib/api/errors.ts';
	import { isAdmin } from '#lib/api/session.svelte.ts';
	import type { KeywordOut, KeywordSaved, KeywordTried } from '#lib/api/types.ts';
	import PageStatus from '#lib/components/PageStatus.svelte';
	import { TIERS } from '#lib/format/tiers.ts';
	import {
		KEYWORD_TIERS,
		MATCHES,
		MAX_PATTERN,
		MAX_TEXT,
		SOURCES,
		blankKeyword,
		gives,
		keywordDraft,
		keywordProblem,
		toKeywordBody,
		type KeywordDraft
	} from '#lib/inventory/keyword-forms.ts';
	import { pageState } from '#lib/state/page-state.ts';

	const KEY = ['keywords'] as const;
	const client = useQueryClient();
	const keywords = createQuery(() => ({
		queryKey: KEY,
		queryFn: () => unwrap(api.GET('/api/v1/keywords')),
		enabled: isAdmin()
	}));
	const shown = $derived(pageState(keywords, { isEmpty: (d) => d.rows.length === 0 }));
	let draft = $state<KeywordDraft>(blankKeyword());
	let editing = $state<KeywordOut | null>(null);
	let confirming = $state<KeywordOut | null>(null);
	let sample = $state('');
	let tried = $state<string | null>(null);
	let outcome = $state<string | null>(null);
	const problem = $derived(keywordProblem(draft));

	/**
	 * Say why the API refused a change.
	 *
	 * @param error - What the request threw.
	 * @returns One sentence.
	 */
	function explain(error: unknown): string {
		if (!(error instanceof ApiFailure)) return 'The change failed.';
		if (error.kind === 'forbidden') return 'Permission denied: only an admin changes keywords.';
		if (error.kind === 'conflict')
			return 'Not saved: the keyword exists, or someone changed it. Reload and try again.';
		return `Refused: ${error.message}.`;
	}

	/**
	 * Report an outcome on the page and to screen readers.
	 *
	 * @param text - One sentence.
	 */
	function tell(text: string): void {
		outcome = text;
		announce(text);
	}

	/** Empty the form and stop editing. */
	function reset(): void {
		draft = blankKeyword();
		editing = null;
		tried = null;
	}

	/**
	 * Open a keyword of this page in the form.
	 *
	 * @param k - The keyword.
	 */
	function edit(k: KeywordOut): void {
		editing = k;
		draft = keywordDraft(k);
		tried = null;
	}

	/**
	 * Say what a save did.
	 *
	 * @param verb - `Added`, `Saved` or `Removed`.
	 * @param answer - The API's answer.
	 */
	function done(verb: string, answer: KeywordSaved): void {
		tell(`${verb} ${answer.keyword.text}. Interfaces changed: ${answer.changed}.`);
		void client.invalidateQueries({ queryKey: KEY });
	}

	const save = createMutation(() => ({
		mutationFn: () => {
			const body = toKeywordBody(draft);
			const id = editing?.id;
			return id
				? unwrap(
						api.PATCH('/api/v1/keywords/{keyword_uuid}', {
							params: { path: { keyword_uuid: id } },
							body: { ...body, version: editing?.version ?? 1 }
						})
					)
				: unwrap(api.POST('/api/v1/keywords', { body }));
		},
		onSuccess: (answer: KeywordSaved) => {
			done(editing ? 'Saved' : 'Added', answer);
			reset();
		},
		onError: (error: unknown) => tell(explain(error))
	}));

	const remove = createMutation(() => ({
		mutationFn: (k: KeywordOut) =>
			unwrap(
				api.DELETE('/api/v1/keywords/{keyword_uuid}', {
					params: { path: { keyword_uuid: k.id ?? '' } }
				})
			),
		onSuccess: (answer: KeywordSaved) => {
			confirming = null;
			done('Removed', answer);
		},
		onError: (error: unknown) => tell(explain(error))
	}));

	const attempt = createMutation(() => ({
		mutationFn: () =>
			unwrap(
				api.POST('/api/v1/keywords/try', {
					body: { keyword: toKeywordBody(draft), description: sample }
				})
			),
		onSuccess: (answer: KeywordTried) => {
			tried = answer.matched ? `Matches: ${answer.found}.` : 'No match.';
		},
		onError: (error: unknown) => {
			tried = explain(error);
		}
	}));
</script>

<svelte:head><title>Keywords · vakr</title></svelte:head>

<h1>Keywords</h1>
{#if !isAdmin()}
	<div class="notice t-message t-attention" role="alert" data-state="denied">
		<strong>Permission denied.</strong> This page is for admins.
	</div>
{:else}
	<p>
		A keyword in an interface's description gives it a tier, a tag or a place on the WAN page. A
		mark on the interface still wins. An interface with a circuit is never ignored by a keyword.
	</p>

	<section aria-labelledby="keyword-form-h" class="card t-panel">
		<h2 id="keyword-form-h">{editing ? `Change ${editing.text}` : 'Add a keyword'}</h2>
		<form
			class="grid"
			onsubmit={(e) => {
				e.preventDefault();
				if (problem === null) save.mutate();
			}}
		>
			<label for="kw-text">Text</label>
			<input
				id="kw-text"
				required
				maxlength={draft.match === 'pattern' ? MAX_PATTERN : MAX_TEXT}
				bind:value={draft.text}
				placeholder="shutdown"
				aria-describedby="kw-problem"
			/>
			<fieldset>
				<legend>Match</legend>
				{#each Object.entries(MATCHES) as [value, label] (value)}
					<label>
						<input type="radio" name="kw-match" {value} bind:group={draft.match} />
						{label}
					</label>
				{/each}
			</fieldset>
			<label>
				<input
					type="checkbox"
					bind:checked={draft.match_case}
					disabled={draft.match === 'pattern'}
				/> Match case
			</label>
			<label for="kw-tier">Tier</label>
			<select id="kw-tier" bind:value={draft.interest}>
				<option value="">None</option>
				{#each KEYWORD_TIERS as tier (tier)}<option value={tier}>{TIERS[tier]}</option>{/each}
			</select>
			<label for="kw-tag">Tag</label>
			<input id="kw-tag" maxlength="64" bind:value={draft.tag} placeholder="isp" />
			<label><input type="checkbox" bind:checked={draft.wan_circuit} /> WAN page</label>
			<label><input type="checkbox" bind:checked={draft.sticky} /> Sticky</label>
			<p id="kw-problem" class="muted" data-testid="keyword-problem">{problem ?? ''}</p>
			<p>
				<button type="submit" class="t-primary" disabled={save.isPending || problem !== null}>
					{editing ? 'Save' : 'Add'}
				</button>
				{#if editing}<button type="button" onclick={reset}>Cancel</button>{/if}
			</p>
		</form>
		<form
			class="row"
			onsubmit={(e) => {
				e.preventDefault();
				attempt.mutate();
			}}
		>
			<label for="kw-sample">Try a description</label>
			<input id="kw-sample" maxlength="512" bind:value={sample} placeholder="Te1/0/1 shutdown" />
			<button type="submit" disabled={attempt.isPending || draft.text.trim() === ''}>Try</button>
		</form>
		{#if tried}<p role="status" data-testid="keyword-tried">{tried}</p>{/if}
	</section>
	{#if outcome}<p role="status" data-testid="keyword-outcome">{outcome}</p>{/if}

	<PageStatus state={shown} label="Keywords" emptyText="No keywords.">
		{#snippet children(d)}
			<div class="table-wrap">
				<table class="density-compact">
					<caption>Keywords in the order they apply; Ignored wins, else the last</caption>
					<thead>
						<tr>
							<th scope="col">Text</th>
							<th scope="col">Match</th>
							<th scope="col">Gives</th>
							<th scope="col">Source</th>
							<th scope="col">Interfaces</th>
							<th scope="col"><span class="sr-only">Actions</span></th>
						</tr>
					</thead>
					<tbody>
						{#each d.rows as k, n (k.id ?? `${k.source}-${n}`)}
							<tr>
								<th scope="row"><code>{k.text}</code></th>
								<td>{MATCHES[k.match]}{k.match_case ? ', Match case' : ''}</td>
								<td>{gives(k)}</td>
								<td>{SOURCES[k.source]}</td>
								<td>{k.matches}</td>
								<td>
									{#if k.source !== 'database'}
										<span class="muted">Read-only</span>
									{:else if confirming?.id === k.id}
										<button type="button" class="t-danger" onclick={() => remove.mutate(k)}>
											Yes, remove
										</button>
										<button type="button" onclick={() => (confirming = null)}>Cancel</button>
									{:else}
										<button type="button" onclick={() => edit(k)}>Change</button>
										<button type="button" onclick={() => (confirming = k)}>Remove</button>
									{/if}
								</td>
							</tr>
						{/each}
					</tbody>
				</table>
			</div>
			<p class="muted">
				{d.rows.filter((r) => r.source === 'database').length} of {d.limit} on this page.
			</p>
		{/snippet}
	</PageStatus>
{/if}

<style>
	.grid {
		display: grid;
		grid-template-columns: max-content 1fr;
		gap: 0.4rem 0.8rem;
		align-items: center;
	}
	.grid fieldset,
	.grid > label:has(input[type='checkbox']),
	.grid p {
		grid-column: 1 / -1;
	}
</style>
