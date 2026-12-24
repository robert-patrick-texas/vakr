/**
 * The interface list's view: the address first, then this browser's choice (E.59 #2).
 *
 * @packageDocumentation
 */
import { afterEach, describe, expect, it, vi } from 'vitest';
import { interfaceView, keepInterfaceView } from './interface-view.ts';

const at = (query: string) => interfaceView(new URLSearchParams(query));

describe('E.59 #2: the view of the interface list', () => {
	const kept = new Map<string, string>();
	const storage = {
		getItem: (key: string) => kept.get(key) ?? null,
		setItem: (key: string, value: string) => void kept.set(key, value)
	};

	afterEach(() => {
		kept.clear();
		vi.unstubAllGlobals();
	});

	it('starts with two lines, and keeps a choice', () => {
		vi.stubGlobal('localStorage', storage);
		expect(at('')).toBe('two');
		keepInterfaceView('one');
		expect(at('')).toBe('one');
	});

	it('lets an address win, and ignores a view it does not know', () => {
		vi.stubGlobal('localStorage', storage);
		keepInterfaceView('one');
		expect(at('view=two')).toBe('two');
		expect(at('view=three')).toBe('one');
	});

	it('works where the browser blocks storage', () => {
		const blocked = () => {
			throw new Error('blocked');
		};
		vi.stubGlobal('localStorage', { getItem: blocked, setItem: blocked });
		keepInterfaceView('one');
		expect(at('')).toBe('two');
		expect(at('view=one')).toBe('one');
	});
});
