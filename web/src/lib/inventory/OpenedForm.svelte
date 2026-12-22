<!--
@component
Keeps a form on the version of the record that it opened (DB-003, UI-011).

The page goes on reading the record, so its facts and counts stay true.
The form must not follow: a newer version would replace what the admin is
typing. It opens anew only after a save, or after a Reload that really read
the newest version. While it is behind the page, one line says so and offers
that Reload; a stale save is refused and offers it too. When the read fails,
the form stays, and the page's own "Stale" notice says why.

`children` gets the version the form is on, `reload`, and `open` to put the
form on another version, such as a saved one. `open(record, true)` keeps the
form and what was typed in it, for a change that touched none of its fields,
such as a restore. It keeps them only when that change is the one write since
the form opened; otherwise the form opens anew, as Reload does (DB-003). The
form must then read the version from its record as it changes, as the site and
region forms do. After a Reload the keyboard goes to the form, or where
`onReloaded` puts it.

Example: `<OpenedForm record={d} read={() => query.refetch()}>{#snippet children(opened, reload, open)}…`
-->
<script lang="ts" generics="R extends { id: string; version: number }">
	import type { Snippet } from 'svelte';
	import { tick } from 'svelte';
	import { announce } from '#lib/a11y/announce.svelte.ts';

	interface Props {
		/** The record as last read. */
		record: R;
		/** Read it now; TanStack's `refetch`, which keeps the old answer when the read fails. */
		read: () => Promise<{ data: R | undefined; isSuccess: boolean }>;
		/** The newest version was read, and the form is on it. */
		onReloaded?: (record: R) => void;
		children: Snippet<[opened: R, reload: () => void, open: (record: R, keep?: boolean) => void]>;
	}

	const { record, read, onReloaded, children }: Props = $props();
	// The first one read; the form stays on it, unless the page goes to another record.
	// svelte-ignore state_referenced_locally
	let opened = $state.raw(record);
	const on = $derived(opened.id === record.id ? opened : record);
	let times = $state(0);
	let box: HTMLElement;

	/**
	 * Put the form on another version.
	 *
	 * @param version - The version to put it on.
	 * @param keep - Keep the form and what was typed, instead of making it anew.
	 */
	function open(version: R, keep = false): void {
		// After someone else's write as well, a kept form would send their values back as its own.
		if (!keep || version.version !== opened.version + 1) times += 1;
		opened = version;
	}

	/**
	 * Read the newest version, and open the form on it if that worked.
	 */
	async function reload(): Promise<void> {
		const { data, isSuccess } = await read();
		if (!isSuccess || data === undefined) {
			announce('Not reloaded: the newest version could not be read.');
			return;
		}
		open(data);
		if (onReloaded) return onReloaded(data);
		await tick();
		box.focus();
	}
</script>

<div bind:this={box} tabindex="-1">
	{#if record.version > on.version}
		<p class="notice t-message t-attention" role="status" data-testid="newer-version">
			There is a newer version. Reload shows it and replaces what you typed.
			<button type="button" onclick={() => void reload()}>Reload</button>
		</p>
	{/if}
	{#key `${on.id} ${times}`}{@render children(on, () => void reload(), open)}{/key}
</div>
