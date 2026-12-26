/**
 * The colour arithmetic of WCAG 2.2, for the tests of the themes (UI-011, WEB-T12).
 *
 * @packageDocumentation
 */

/**
 * Read each colour of a value: one for a colour, several for a gradient.
 *
 * @param value - A theme's value.
 * @returns Red, green, blue (0 to 255) and opacity.
 */
export function colours(value) {
	return [...value.matchAll(/#([0-9a-f]{6})\b|rgba?\(([^)]+)\)/gi)].map(([, hex, rgb]) =>
		hex
			? [0, 2, 4].map((at) => parseInt(hex.slice(at, at + 2), 16)).concat(1)
			: rgb.split(',').map(Number)
	);
}

/**
 * Lay a colour over an opaque one.
 *
 * @param top - Red, green, blue and opacity.
 * @param under - The opaque colour.
 * @returns The colour that is seen.
 */
export function over(top, under) {
	const alpha = top[3] ?? 1;
	return under.slice(0, 3).map((c, i) => top[i] * alpha + c * (1 - alpha));
}

/**
 * Say how light a colour is (WCAG 2.2, relative luminance).
 *
 * @param colour - Red, green and blue.
 * @returns 0 to 1.
 */
export function luminance(colour) {
	const [r, g, b] = colour.map((c) =>
		c / 255 <= 0.04045 ? c / 255 / 12.92 : ((c / 255 + 0.055) / 1.055) ** 2.4
	);
	return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}
