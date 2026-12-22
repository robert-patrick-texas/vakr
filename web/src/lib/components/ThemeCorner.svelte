<!--
@component
The theme menu in the top right corner, for a page with no navigation bar: the sign-in page and
the setup of a kiosk display (UI-018, Appendix E.53).

It lies over the page's empty corner and takes no room, so nothing on the page moves. Put it last
in the page: the keyboard then reaches the form first.

Example: `<ThemeCorner />`
-->
<div class="corner"><theme-menu></theme-menu></div>

<style>
	.corner {
		position: absolute;
		top: 1rem;
		right: 1rem;
	}
</style>
