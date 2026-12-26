// texas2step themes: the types of theme.js, which puts one object on window.

/** The id of a theme, or "system" for the device's light or dark. */
type ThemeId = "system" | "light" | "dark" | "lightcb" | "darkcb" | "america" | "energy" | "federal" | "military" | "texas";

interface ThemeApi {
  /** What the menu offers, in its order. The first is "system". */
  readonly list: readonly { id: ThemeId; label: string; scheme?: "light" | "dark"; colorblind?: boolean }[];
  /** What the reader chose, or the page's default. */
  readonly chosen: ThemeId;
  /** The theme on the page now: never "system". */
  readonly shown: Exclude<ThemeId, "system">;
  /** True where the theme on the page draws on dark surfaces. */
  readonly dark: boolean;
  /** True where the browser blocks local storage. No choice could be kept, so <theme-menu> is hidden. */
  readonly blocked: boolean;
  /** Choose a theme and save the choice, as the menu does. */
  choose(id: ThemeId): void;
  /** Show this theme whatever is chosen, until release(). The choice is kept. */
  hold(id: ThemeId): void;
  /** End hold(): show what is chosen. */
  release(): void;
}

interface Window {
  readonly theme: ThemeApi;
}

interface WindowEventMap {
  /** The look changed: by the menu, another tab, the device, hold() or a print. Draw charts and maps again. */
  themechange: Event;
}

interface HTMLElementTagNameMap {
  "theme-menu": HTMLElement;
}
