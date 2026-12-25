/**
 * The place beside a section's title for its own switches (Appendix E.63 #5).
 *
 * A switch there takes no line of its own, so a graph more fits in the window. The section gives a
 * snippet, and its frame draws it.
 *
 * @example
 * ```ts
 * beside(() => who); // in a section, with {#snippet who()}…{/snippet}
 * ```
 *
 * @packageDocumentation
 */
import { getContext, setContext, type Snippet } from 'svelte';

const KEY = Symbol('vakr.section-tools');

/** What stands beside one section's title. */
export class SectionTools {
	content = $state.raw<Snippet | null>(null);
}

/**
 * Give the section inside the calling frame its place.
 *
 * @returns The place.
 */
export function setSectionTools(): SectionTools {
	return setContext(KEY, new SectionTools());
}

/**
 * Put a snippet beside the title of the section around the calling component, as long as that
 * component is there. Call it while the component initialises.
 *
 * @param read - Returns the snippet.
 */
export function beside(read: () => Snippet): void {
	const tools = getContext<SectionTools | undefined>(KEY);
	$effect.pre(() => {
		if (tools) tools.content = read();
		return () => {
			if (tools) tools.content = null;
		};
	});
}
