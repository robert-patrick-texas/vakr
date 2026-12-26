/**
 * The shared themes in `static/themes/`: the copy is whole, and vakr's colour pairs can be read in
 * every one (UI-018, UI-011, WEB-T12; Appendix E.53).
 *
 * `WORDS` and `EDGES` hold the pairs that vakr uses. The last tests read vakr's own styles, so a
 * rule that colours words or an edge with anything else fails here until its pair is in a table.
 *
 * @packageDocumentation
 */
import { createHash } from 'node:crypto';
import { readFileSync, readdirSync } from 'node:fs';
import { describe, expect, it } from 'vitest';
import { colours, looksWell, luminance, over } from './contrast.js';

const COPY = new URL('../static/themes/', import.meta.url);
const SOURCE = new URL('../src/', import.meta.url);
/** Every theme the copy holds, so that a new one is measured too. */
const THEMES = [
	...readFileSync(new URL('themes.css', COPY), 'utf8').matchAll(/^\[data-theme="([\w-]+)"\]/gm)
].map(([, id]) => id);

const PLAIN = ['--page', '--surface', '--surface-alt', '--fill-selected', 'row under the pointer'];
const FILLS = ['--fill-good', '--fill-attention', '--fill-error', '--fill-neutral'];
const HEADER = ['--header-background', '--header-surface'];
/** The tints of app.css behind a marker on a graph, over the page or a box. */
const BANDS = ['--band', '--band-gap'];

/** Each colour that words have in vakr, and what they stand on: 4.5 to 1 (WCAG 1.4.3). */
const WORDS = {
	'--ink': [...PLAIN, ...FILLS],
	// Also the letters and the capacity lines' labels that a graph's canvas shows.
	'--ink-secondary': [...PLAIN, ...FILLS, ...BANDS],
	'--ink-muted': [...PLAIN, ...FILLS],
	'--ink-link': [...PLAIN, ...FILLS],
	'--ink-good': [...PLAIN, '--fill-good'],
	'--ink-attention': [...PLAIN, '--fill-attention'],
	'--ink-error': [...PLAIN, '--fill-error'],
	'--ink-neutral': [...PLAIN, '--fill-neutral'],
	// On a pressed button, and on a bar of the state timeline.
	'--on-brand': ['--action'],
	'--page': ['--ink-good', '--ink-attention', '--ink-error', '--ink-neutral'],
	'--header-ink': HEADER,
	'--header-ink-secondary': HEADER
};

/** The lines whose peaks a graph draws thinly, at the opacity in `peak-lines.ts` (E.72). */
const PEAKS = ['in', 'out', 'error-in', 'error-out', 'drop-in', 'drop-out'];
const PEAK_ALPHA = /PEAK_ALPHA = ([\d.]+)/.exec(
	readFileSync(new URL('lib/charts/peak-lines.ts', SOURCE), 'utf8')
)?.[1];

/** Each edge, mark and line that must be seen, and what is beside it: 3 to 1 (WCAG 1.4.11). */
const EDGES = {
	'--edge-control': PLAIN,
	'--edge-good': PLAIN,
	'--edge-attention': PLAIN,
	'--edge-error': PLAIN,
	'--edge-neutral': PLAIN,
	// The sign on a square of the overview's board: a picture, for its name says the state (E.62).
	'--page': ['--edge-attention', '--edge-error'],
	'--focus-ring': PLAIN,
	'--action': PLAIN,
	'--ink-link': PLAIN,
	...Object.fromEntries(
		[
			...['in', 'out', '3', '4', '5', '6', 'error-in', 'error-out', 'drop-in', 'drop-out'],
			...['latency-1', 'latency-2']
		].map((line) => [`--series-${line}`, ['--page', '--surface']])
	),
	...Object.fromEntries(PEAKS.map((line) => [`--peak-${line}`, ['--page', '--surface']])),
	...Object.fromEntries([1, 2, 3, 4].map((n) => [`--loss-scale-${n}`, ['--page', '--surface']])),
	'--header-edge-control': HEADER,
	'--header-ink': HEADER
};

/** Lines that only divide: nothing is lost where they are faint. */
const DIVIDERS = ['--border'];

/**
 * Read the variables a block of CSS declares.
 *
 * @param css - The declarations.
 * @returns Values by name.
 */
function declared(css) {
	return new Map([...css.matchAll(/(--[\w-]+):\s*([^;}]+)/g)].map((m) => [m[1], m[2].trim()]));
}

/**
 * Read one theme of the copy.
 *
 * @param id - The theme.
 * @returns Values by variable, with `--peak-in` and the others that a graph makes of them.
 */
function readTheme(id) {
	const css = readFileSync(new URL('themes.css', COPY), 'utf8');
	const block = new RegExp(`\\[data-theme="${id}"\\]\\s*\\{([^}]*)\\}`).exec(css);
	const theme = declared(block?.[1] ?? '');
	for (const line of PEAKS) {
		const [colour] = colours(theme.get(`--series-${line}`));
		theme.set(`--peak-${line}`, `rgba(${colour.slice(0, 3)}, ${PEAK_ALPHA})`);
	}
	return theme;
}

/**
 * Say what is seen behind words or an edge in one theme.
 *
 * @param theme - The theme.
 * @param back - The variable behind them, or `row under the pointer`.
 * @returns Each opaque colour that it can be.
 */
function backgrounds(theme, back) {
	const [[page], [surface]] = ['--page', '--surface'].map((name) => colours(theme.get(name)));
	const share = (name, part) => [...colours(theme.get(name))[0].slice(0, 3), part];
	if (back === 'row under the pointer') return [over(share('--ink', 0.06), surface)];
	if (BANDS.includes(back)) {
		const own = declared(readFileSync(new URL('app.css', SOURCE), 'utf8')).get(back);
		const [, name, percent] = /var\((--[\w-]+)\) (\d+)%/.exec(own);
		return [page, surface].map((under) => over(share(name, percent / 100), under));
	}
	return colours(theme.get(back)).map((colour) => over(colour, page));
}

/**
 * Measure a pair in one theme, at the lowest contrast of the background's colours.
 *
 * @param theme - The theme.
 * @param front - The variable of the words or the edge.
 * @param back - The variable behind it, or `row under the pointer`.
 * @returns The contrast, 1 to 21.
 */
function contrast(theme, front, back) {
	const ratios = backgrounds(theme, back).map((under) => {
		const [a, b] = [luminance(over(colours(theme.get(front))[0], under)), luminance(under)];
		return (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
	});
	return Math.min(...ratios);
}

/**
 * List the pairs under a limit, in every theme.
 *
 * @param pairs - Backgrounds by front colour.
 * @param limit - The least contrast.
 * @returns One line for each pair that fails.
 */
function tooFaint(pairs, limit) {
	return THEMES.flatMap((id) => {
		const theme = readTheme(id);
		return Object.entries(pairs).flatMap(([front, backs]) =>
			backs
				.map((back) => ({ back, ratio: contrast(theme, front, back) }))
				.filter(({ ratio }) => !(ratio >= limit))
				.map(({ back, ratio }) => `${id}: ${front} on ${back} is ${ratio.toFixed(2)}`)
		);
	});
}

/**
 * Read vakr's own styles: `app.css` and the style block of each component.
 *
 * @returns Of each file its name, its styles without comments, and the variables that its
 * markup sets (`style:--name`).
 */
function ownStyles() {
	return readdirSync(SOURCE, { recursive: true })
		.filter((name) => /\.(css|svelte)$/.test(name))
		.map((name) => {
			const text = readFileSync(new URL(name, SOURCE), 'utf8');
			const css = name.endsWith('.css')
				? text
				: (/<style>([\s\S]*)<\/style>/.exec(text)?.[1] ?? '');
			const set = [...text.matchAll(/style:(--[\w-]+)/g)].map((m) => m[1]);
			return { name, css: css.replace(/\/\*[\s\S]*?\*\//g, ''), set };
		});
}

/**
 * List the theme colours that vakr's rules give to one property and no table allows.
 *
 * @param property - The property, in a form that captures its value.
 * @param allowed - Variables that a table holds.
 * @returns File and variable.
 */
function notInTable(property, allowed) {
	const theme = readTheme('light');
	return ownStyles().flatMap(({ name, css }) =>
		[...css.matchAll(property)]
			.flatMap(([, value]) => [...value.matchAll(/var\((--[\w-]+)/g)].map((m) => m[1]))
			.filter((variable) => theme.has(variable) && !allowed.includes(variable))
			.map((variable) => `${name}: ${variable}`)
	);
}

describe('the copy of the shared themes', () => {
	it('is whole and unchanged: each file matches SHA256SUMS, and no other file is there', () => {
		const sums = readFileSync(new URL('SHA256SUMS', COPY), 'utf8').trim().split('\n');
		const listed = Object.fromEntries(sums.map((line) => line.split(/\s+/).reverse()));
		const names = readdirSync(COPY).filter((name) => !['SHA256SUMS', 'SOURCE'].includes(name));
		const found = names.map((name) => [
			name,
			createHash('sha256')
				.update(readFileSync(new URL(name, COPY)))
				.digest('hex')
		]);
		expect(Object.fromEntries(found)).toEqual(listed);
	});

	it('holds the nine themes, and measures every one that the menu offers', () => {
		const nine = [
			...['light', 'dark', 'lightcb', 'darkcb'],
			...['america', 'energy', 'federal', 'military', 'texas']
		];
		expect(THEMES).toEqual(expect.arrayContaining(nine));
		const menu = /THEMES = (\[.*?\]);/.exec(readFileSync(new URL('theme.js', COPY), 'utf8'));
		const offered = JSON.parse(menu?.[1] ?? '[]').map(({ id }) => id);
		expect(offered.filter((id) => id !== 'system').sort()).toEqual([...THEMES].sort());
		for (const id of THEMES) expect(readTheme(id).size, id).toBeGreaterThan(100);
	});
});

describe('contrast in every theme (UI-011)', () => {
	it('measures as WCAG does', () => {
		const theme = declared(
			'--page: #ffffff; --surface: #ffffff; --ink: #767676; --veil: rgba(0, 0, 0, 0.5);'
		);
		expect(contrast(theme, '--ink', '--page')).toBeCloseTo(4.54, 2);
		expect(contrast(theme, '--page', '--page')).toBe(1);
		expect(contrast(theme, '--veil', '--page')).toBeCloseTo(3.98, 1);
	});

	it('gives words 4.5 to 1', () => {
		expect(tooFaint(WORDS, 4.5)).toEqual([]);
	});

	it('gives errors, drops and losses no green and no blue (E.70 #7)', () => {
		const trouble = [
			...['error-in', 'error-out', 'drop-in', 'drop-out'].map((line) => `--series-${line}`),
			...[2, 3, 4].map((step) => `--loss-scale-${step}`)
		];
		const well = (id, name) => looksWell(colours(readTheme(id).get(name))[0]);
		expect(THEMES.flatMap((id) => trouble.filter((name) => well(id, name)))).toEqual([]);
		// The judge knows a green and a blue: the traffic and "no loss" have them.
		for (const name of ['--series-in', '--series-out', '--loss-scale-1'])
			expect(THEMES.filter((id) => !well(id, name))).toEqual([]);
	});

	it('gives edges, marks and lines 3 to 1', () => {
		expect(tooFaint(EDGES, 3)).toEqual([]);
	});
});

describe("vakr's own styles", () => {
	it('colour words only as the table says', () => {
		expect(notInTable(/(?<![\w-])color:([^;}]+)/g, Object.keys(WORDS))).toEqual([]);
	});

	it('colour edges only as the table says', () => {
		const property = /(?<![\w-])(?:border(?!-radius)|outline)[\w-]*:([^;}]+)/g;
		expect(notInTable(property, [...Object.keys(EDGES), ...DIVIDERS])).toEqual([]);
	});

	it('write no colour out, and give none a second value for dark', () => {
		const literal =
			/#[0-9a-f]{3,8}\b|\b(?:rgb|hsl|hwb|lab|lch|oklab|oklch)a?\(|:[^;{}]*\b(?:white|black|gr[ae]y|silver|red|green|blue|orange|yellow)\b[^;{}]*;|prefers-color-scheme/gi;
		const written = ownStyles().flatMap(({ name, css }) =>
			[...css.matchAll(literal)].map(([found]) => `${name}: ${found}`)
		);
		expect(written).toEqual([]);
	});

	it('read no variable that nothing declares', () => {
		const styles = ownStyles();
		const known = new Set([
			...readTheme('light').keys(),
			...styles.flatMap(({ css, set }) => [...declared(css).keys(), ...set])
		]);
		const unknown = styles.flatMap(({ name, css }) =>
			[...css.matchAll(/var\((--[\w-]+)/g)]
				.filter(([, variable]) => !known.has(variable))
				.map(([, variable]) => `${name}: ${variable}`)
		);
		expect(unknown).toEqual([]);
	});
});
