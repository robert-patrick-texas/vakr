/**
 * Tell when an element comes near the window, and when it is far away again (Appendix E.63 #2).
 *
 * A graph is read and drawn when it comes near. It is taken away only when it is much farther, so
 * that a short way back does not draw it again.
 *
 * @packageDocumentation
 */
import { NEAR } from '#lib/query/reads-history.ts';

/** How far from the window a drawn graph is taken away. */
export const FAR = '1000px';

/**
 * Watch an element.
 *
 * @param element - What to watch.
 * @param set - Hears true when it comes near, and false when it is far away.
 * @returns A function that stops watching.
 */
export function whenNear(element: Element, set: (near: boolean) => void): () => void {
	const watch = (rootMargin: string, on: (inside: boolean) => void) => {
		const seen = new IntersectionObserver(
			(entries) => on(entries.at(-1)?.isIntersecting ?? false),
			{ rootMargin }
		);
		seen.observe(element);
		return seen;
	};
	const near = watch(NEAR, (inside) => inside && set(true));
	const far = watch(FAR, (inside) => !inside && set(false));
	return () => {
		near.disconnect();
		far.disconnect();
	};
}
