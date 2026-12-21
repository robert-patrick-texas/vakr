/**
 * Check every npm package's licence against vakr's one allow list,
 * `packaging/licenses.json` (SEC-017, QG-008, UI-012; ADR-035 decision 17;
 * Appendix E.52). `tools/sbom` holds the Python packages to the same list.
 *
 * - Every locked package (build tools included) must carry a licence from
 *   `ALLOWED`.
 * - Packages that end up in the browser build (`bundled` in
 *   `build/vakr-web.json`) must carry a permissive licence from `BUNDLED`,
 *   and `packaging/copyright` must name each of them, so the .deb's copyright
 *   file always covers what it ships.
 *
 * Usage: `node scripts/check-licenses.js` after `npm run build`.
 *
 * @packageDocumentation
 */
import { readFileSync } from 'node:fs';

const POLICY = JSON.parse(
	readFileSync(new URL('../../packaging/licenses.json', import.meta.url), 'utf8')
);
/** Permissive licences that a shipped package may carry (`shipped` in the allow list). */
export const BUNDLED = new Set(POLICY.shipped);
/** Licences also allowed for build and test tools, which are never shipped. */
export const ALLOWED = new Set([...BUNDLED, ...POLICY.tools]);

/** Characters of a name or licence from package-lock.json shown in a message, as `tools/sbom` shows (E.52). */
export const SHOWN_LIMIT = 100;

/**
 * Return untrusted text fit for one line of a message, as `tools/sbom`'s `shown` does.
 *
 * A package's author writes its name and licence, so a hostile one may hold a
 * terminal escape or flood the log.
 *
 * @param text - A name, version or licence string.
 * @returns Its printable characters, each other one as `?`, cut at `SHOWN_LIMIT`.
 */
export function shown(text) {
	const chars = Array.from(String(text));
	const clean = chars
		.slice(0, SHOWN_LIMIT)
		.map((ch) => (ch === ' ' || !/[\p{C}\p{Z}]/u.test(ch) ? ch : '?'))
		.join('');
	return clean + (chars.length > SHOWN_LIMIT ? '...' : '');
}

/** The characters of an SPDX licence ID, such as `BSD-3-Clause` or `LicenseRef-x`. */
const LICENCE_ID = /^[A-Za-z0-9.+-]+$/;
const OPERATORS = new Set(['AND', 'OR', 'WITH']);

/**
 * Say whether an expression is IDs joined by `AND` or `OR`, in balanced parentheses.
 *
 * @param expression - The whole expression.
 * @param terms - Its tokens at even places, which must be licence IDs.
 * @param operators - Its tokens at odd places, which must be `AND` or `OR`.
 * @returns False for free text such as `MIT License` or `GPL and MIT`.
 */
function wellFormed(expression, terms, operators) {
	let depth = 0;
	for (const ch of expression) {
		depth += ch === '(' ? 1 : ch === ')' ? -1 : 0;
		if (depth < 0) return false;
	}
	return (
		depth === 0 &&
		terms.length === operators.length + 1 &&
		operators.every((op) => op === 'AND' || op === 'OR') &&
		terms.every((t) => LICENCE_ID.test(t) && !OPERATORS.has(t.toUpperCase()))
	);
}

/**
 * Decide whether an SPDX expression is allowed, by the rule `tools/sbom` applies too.
 *
 * Only a well-formed expression can pass: licence IDs joined by `AND` or `OR`,
 * with balanced parentheses. Every term allowed passes; so does a choice (`OR`
 * only) with one allowed term. An `AND` with a term not allowed fails, and so do
 * `WITH` and free text: a person decides those.
 *
 * @param expression - Such as `MIT` or `(MIT OR CC0-1.0)`.
 * @param allowed - Accepted licence identifiers.
 * @returns True when the expression passes.
 */
export function licenseAllowed(expression, allowed) {
	if (!expression) return false;
	const tokens = expression.replace(/[()]/g, ' ').split(/\s+/).filter(Boolean);
	const terms = tokens.filter((_, i) => i % 2 === 0);
	const operators = tokens.filter((_, i) => i % 2 === 1);
	if (!wellFormed(expression, terms, operators)) return false;
	if (terms.every((term) => allowed.has(term))) return true;
	return !operators.includes('AND') && terms.some((term) => allowed.has(term));
}

/**
 * Map each locked package to its licence.
 *
 * @param lock - Parsed `package-lock.json`.
 * @returns Entries of name, version, licence, and whether it is a development package.
 */
export function lockedPackages(lock) {
	return Object.entries(lock.packages ?? {})
		.filter(([path]) => path.includes('node_modules/'))
		.map(([path, entry]) => ({
			name: path.slice(path.lastIndexOf('node_modules/') + 'node_modules/'.length),
			version: entry.version,
			license: entry.license,
			dev: Boolean(entry.dev || entry.devOptional)
		}));
}

/**
 * Find every licence problem.
 *
 * @param lock - Parsed `package-lock.json`.
 * @param bundled - Names of the packages in the browser build.
 * @param copyright - The text of `packaging/copyright`.
 * @returns Problems, one sentence each.
 */
export function licenseProblems(lock, bundled, copyright) {
	const packages = lockedPackages(lock);
	const problems = packages
		.filter((p) => !licenseAllowed(p.license, ALLOWED))
		.map(
			(p) =>
				`${shown(p.name)}@${shown(p.version)}: licence ${shown(p.license ?? 'missing')} is not allowed`
		);
	for (const name of bundled) {
		const entry = packages.find((p) => p.name === name);
		if (!entry) problems.push(`${shown(name)}: bundled but not in package-lock.json`);
		else if (!licenseAllowed(entry.license, BUNDLED)) {
			problems.push(`${shown(name)}: licence ${shown(entry.license)} may not be bundled`);
		}
		if (!copyright.includes(name))
			problems.push(`${shown(name)}: bundled but not named in packaging/copyright`);
	}
	return problems;
}

if (import.meta.url === `file://${process.argv[1]}`) {
	const lock = JSON.parse(readFileSync('package-lock.json', 'utf8'));
	const { bundled } = JSON.parse(readFileSync('build/vakr-web.json', 'utf8'));
	const copyright = readFileSync('../packaging/copyright', 'utf8');
	const problems = licenseProblems(lock, bundled, copyright);
	if (problems.length > 0) {
		console.error(`check-licenses: ${problems.length} problem(s):\n  ${problems.join('\n  ')}`);
		process.exit(1);
	}
	console.log(
		`check-licenses: ${lockedPackages(lock).length} locked packages allowed; ` +
			`${bundled.length} bundled packages permissive and named in packaging/copyright`
	);
}
