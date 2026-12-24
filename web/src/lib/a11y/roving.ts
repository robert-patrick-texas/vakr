/**
 * One stop of the Tab key for a group of controls, with the arrow keys inside it (UI-011; Appendix
 * E.62 #6).
 *
 * A board of squares has hundreds of controls. Tab goes to the group and past it; the arrow keys go
 * from one control to the next, and Home and End to the first and the last. The group goes back to
 * the control that had the keyboard last. A control that is taken away leaves the stop to the first.
 *
 * @example
 * ```svelte
 * <div {@attach roving()}><button data-stop>…</button><a data-stop href="/">…</a></div>
 * ```
 *
 * @packageDocumentation
 */

const STEPS: Record<string, number> = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 };

/**
 * Make an attachment that gives an element one stop for all its controls marked `data-stop`.
 *
 * @param onMove - Called with a control that an arrow key went to.
 * @returns The attachment.
 */
export function roving(onMove?: (stop: HTMLElement) => void): (group: HTMLElement) => () => void {
	return (group) => {
		let current: HTMLElement | null = null;
		const stops = () => [...group.querySelectorAll<HTMLElement>('[data-stop]')];
		const settle = () => {
			const all = stops();
			if (!current || !all.includes(current)) current = all[0] ?? null;
			for (const stop of all) stop.tabIndex = stop === current ? 0 : -1;
		};
		const focused = (event: FocusEvent) => {
			const stop = (event.target as Element).closest<HTMLElement>('[data-stop]');
			if (!stop || stop === current) return;
			current = stop;
			settle();
		};
		const pressed = (event: KeyboardEvent) => {
			const all = stops();
			const at = all.indexOf((event.target as Element).closest('[data-stop]') as HTMLElement);
			if (at < 0 || event.ctrlKey || event.metaKey || event.altKey) return;
			const step = STEPS[event.key];
			const to =
				step !== undefined
					? all[at + step]
					: { Home: all[0], End: all.at(-1) }[event.key as 'Home' | 'End'];
			if (step === undefined && event.key !== 'Home' && event.key !== 'End') return;
			event.preventDefault();
			if (!to) return;
			to.focus();
			onMove?.(to);
		};
		settle();
		// Rows come and go with each refresh: the group always keeps exactly one stop.
		const watch = new MutationObserver(settle);
		watch.observe(group, { childList: true, subtree: true });
		group.addEventListener('focusin', focused);
		group.addEventListener('keydown', pressed);
		return () => {
			watch.disconnect();
			group.removeEventListener('focusin', focused);
			group.removeEventListener('keydown', pressed);
		};
	};
}
