/**
 * Show as many rows of a block as fit on a wall, and count the others (UI-013; Appendix E.62 #26).
 *
 * Nobody scrolls a wall. The block has the height that the screen gives it, and a row marked `data-fit`
 * that would not be whole in it is hidden. One marked `data-fit="quiet"` is hidden too but not counted,
 * for what it says stands in the block already. A row that stands for many has `data-count`. The rows are
 * measured again when they or the block change.
 *
 * @example
 * ```svelte
 * <div {@attach fitRows((n) => (hidden = n))}>…</div>
 * ```
 *
 * @packageDocumentation
 */

/**
 * Make an attachment that hides the rows that do not fit.
 *
 * @param tell - Called with how many the hidden rows stand for, when it changes.
 * @returns The attachment.
 */
export function fitRows(tell: (hidden: number) => void): (block: HTMLElement) => () => void {
	return (block) => {
		let told = -1;
		const settle = () => {
			const rows = [...block.querySelectorAll<HTMLElement>('[data-fit]')];
			for (const row of rows) row.hidden = false;
			// What stands under the rows, such as the key of the marks, keeps its room.
			const all = document.createRange();
			all.selectNodeContents(block);
			const last = rows.at(-1)?.getBoundingClientRect().bottom ?? 0;
			const under = Math.max(0, all.getBoundingClientRect().bottom - last);
			const end = block.getBoundingClientRect().bottom - under;
			// The first row that does not fit ends the list: a smaller one below it would jump the queue.
			const first = rows.findIndex((row) => row.getBoundingClientRect().bottom > end + 0.5);
			const cut = first < 0 ? [] : rows.slice(first);
			for (const row of cut) row.hidden = true;
			const hidden = cut
				.filter((row) => row.dataset['fit'] !== 'quiet')
				.reduce((n, row) => n + Number(row.dataset['count'] ?? 1), 0);
			if (hidden !== told) tell((told = hidden));
		};
		const size = new ResizeObserver(settle);
		const content = new MutationObserver(settle);
		size.observe(block);
		content.observe(block, { childList: true, characterData: true, subtree: true });
		return () => {
			size.disconnect();
			content.disconnect();
		};
	};
}
