<!--
@component
What a section covers, in the page editor: devices, interfaces, a site, filters, or a person's own words
(UI-004; Appendix E.61 #4, #7, #9, E.63 #9).

Bounds are those of the API, which checks them again.

Example: `<SectionChoices bind:widget {total} {terms} {names} anyDevice={false} />`
-->
<script lang="ts">
	import type { WidgetIn } from '#lib/api/types.ts';
	import { filterOptions } from '#lib/query/options.svelte.ts';
	import CriteriaFields from './CriteriaFields.svelte';
	import DevicePicker from './DevicePicker.svelte';
	import { LIMITS } from './editor.ts';
	import InterfacePicker from './InterfacePicker.svelte';
	import PinPicker from './PinPicker.svelte';
	import { MOST_CIRCUITS, SUMMED } from './sections.ts';

	interface Props {
		widget: WidgetIn;
		total: number | null;
		terms: Record<string, string>;
		names: Record<string, string>;
		anyDevice: boolean;
	}

	let { widget = $bindable(), total, terms, names, anyDevice }: Props = $props();
	const id = $props.id();
	const WINDOWS = ['15m', '1h', '6h', '24h'] as const;
	const options = filterOptions();
	const sites = $derived(options.value.sites.filter((s) => !s.retired));
	/** The names that a search here found, beside those of the preview. */
	const known = $state<Record<string, string>>({});
	$effect(() => void Object.assign(known, names));
</script>

{#if widget.kind === 'interface_graphs' || widget.kind === 'interface_table'}
	{#if widget.which === 'chosen'}
		<InterfacePicker
			bind:interfaces={
				() =>
					widget.kind === 'interface_graphs' || widget.kind === 'interface_table'
						? (widget.interfaces ?? [])
						: [],
				(next) => (widget = { ...widget, interfaces: next } as WidgetIn)
			}
			{names}
			most={LIMITS.pinned}
		/>
	{:else if anyDevice}
		<p class="muted">The interfaces of the page’s device.</p>
	{/if}
{/if}
{#if 'devices' in widget && !(anyDevice && 'which' in widget) && !('which' in widget && widget.which === 'chosen')}
	<DevicePicker
		bind:terms={
			() => ('devices' in widget ? (widget.devices ?? []) : []),
			(next) => (widget = { ...widget, devices: next } as WidgetIn)
		}
		words={terms}
		{total}
	/>
{/if}
{#if widget.kind === 'bands'}
	<InterfacePicker bind:interfaces={widget.interfaces} {names} most={MOST_CIRCUITS} circuits />
{:else if widget.kind === 'combined'}
	<InterfacePicker bind:interfaces={widget.interfaces} {names} most={SUMMED.most} />
{:else if widget.kind === 'site_facts'}
	<label for="{id}-site">
		Site
		<select id="{id}-site" bind:value={widget.site_id}>
			<option value="" disabled>Choose a site</option>
			{#each sites as s (s.id)}<option value={s.id}>{s.name}</option>{/each}
		</select>
	</label>
{:else if widget.kind === 'note'}
	<label for="{id}-text">Your words</label>
	<textarea id="{id}-text" rows="3" maxlength="2000" bind:value={widget.text}></textarea>
{:else if widget.kind === 'pinned_interfaces'}
	<PinPicker bind:interfaces={widget.interfaces} names={known} idPrefix={id} />
	<label>
		<input type="checkbox" bind:checked={widget.graphs} /> Show a graph card per interface
	</label>
{:else if widget.kind === 'interface_selection' || widget.kind === 'device_selection'}
	<CriteriaFields
		bind:criteria={widget.criteria}
		interfaces={widget.kind === 'interface_selection'}
		options={options.value}
		idPrefix={id}
	/>
{:else if widget.kind === 'ranking'}
	<div class="row">
		<label>
			Ranking
			<select bind:value={widget.ranking}>
				<option value="utilization">Top utilization (p95)</option>
				<option value="errors">Top errors</option>
			</select>
		</label>
		<label>
			Window
			<select bind:value={widget.window}>
				{#each WINDOWS as w (w)}<option value={w}>{w}</option>{/each}
			</select>
		</label>
		<label>
			Rows <input type="number" min="1" max={LIMITS.rankingRows} bind:value={widget.limit} />
		</label>
	</div>
	<!-- A new ranking and every stored one carry criteria; the API type only marks them optional. -->
	{#if widget.criteria}
		<CriteriaFields
			bind:criteria={widget.criteria}
			interfaces
			options={options.value}
			idPrefix={id}
		/>
	{/if}
{/if}

<style>
	p {
		margin: 0;
	}
	label {
		font-size: 0.87rem;
	}
	select,
	input {
		padding: 0.12rem 0.45rem;
	}
	textarea {
		width: 100%;
	}
</style>
