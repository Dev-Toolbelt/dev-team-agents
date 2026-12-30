# GSAP

For a web UI that already uses GSAP, or has a concrete reason to add it.

Sources: [`greensock/gsap-skills`](https://github.com/greensock/gsap-skills) (MIT) at commit `aed9cfd3277740755f6bfc1155c7aa645403b760`, the [GSAP docs](https://gsap.com/docs/v3/) and the [license page](https://gsap.com/community/standard-license/).

## When GSAP is justified

Use what the project already ships first.

| Need | Use |
|------|-----|
| Hover, focus, enter/exit, one-property state change | CSS transitions or animations |
| Component enter/exit and layout animation in a project that already has Motion | Motion |
| Long sequences with runtime control (seek, reverse, retime), scrubbed or pinned scroll scenes, text splitting, SVG morphing | GSAP |

Adding GSAP is a dependency and bundle decision: name the requirement CSS cannot meet. Do not add it beside another animation library for a job that library already does.

## Setup and cleanup

Register plugins once, at module level: `gsap.registerPlugin(ScrollTrigger)`. Create animations after the DOM exists, scope selectors to the component root, and revert on teardown.

| Stack | Create | Revert |
|-------|--------|--------|
| React | `useGSAP(fn, { scope: ref })` from `@gsap/react` | Automatic on unmount |
| React without `@gsap/react` | `gsap.context(fn, ref)` in an effect | Return `() => ctx.revert()` |
| Vue / Nuxt | `gsap.context(fn, el.value)` in `onMounted` | `ctx.revert()` in `onUnmounted` |
| Svelte | `gsap.context(fn, el)` in `onMount` | Return `() => ctx.revert()` from `onMount` |
| Plain JS | `gsap.context(fn, root)` | `ctx.revert()` when the view is removed |

- Animations created later (click handler, timeout, after `await`) are not collected. In React wrap the handler in `contextSafe`; elsewhere add it through the context's `add()`. Remove your own event listeners in the cleanup.
- When dependencies change, `useGSAP` does not revert; only unmount does. Set `revertOnUpdate: true` if each change must start clean.
- Never clean up with `ScrollTrigger.getAll().forEach(t => t.kill())` inside a component: it kills other components' triggers.

## Sequencing

Use a timeline with the position parameter. Chained `delay` values break as soon as one duration changes.

```js
const tl = gsap.timeline({ defaults: { duration: 0.4, ease: "power2.out" } });
tl.from(".title", { y: 24, autoAlpha: 0 })
  .from(".item", { y: 16, autoAlpha: 0, stagger: 0.06 }, "<0.1");
```

For a value updated on every pointer move, reuse one tween with `gsap.quickTo()`.

## ScrollTrigger

| Pitfall | Rule |
|---------|------|
| Positions go stale | It refreshes on `DOMContentLoaded`, `load`, `resize` and `visibilitychange`. Call `ScrollTrigger.refresh()` after anything else moves layout: web fonts (`document.fonts.ready`), lazy images without dimensions, fetched content, accordions |
| Triggers created out of page order, with pins | Create top to bottom, or set `refreshPriority` (a higher value refreshes earlier) |
| `scrub` with `toggleActions` | Pick one |
| `scrollTrigger` on a tween inside a timeline | Put it on the timeline or on a top-level tween |
| Pin jumps | Do not animate the pinned element, animate its children. A `transform` or `will-change` on an ancestor breaks `position: fixed` |
| Several elements, one trigger | Loop and create one trigger per element, or use `ScrollTrigger.batch()` |
| Values that depend on viewport size | Function-based values plus `invalidateOnRefresh: true` |
| `markers: true` | Development only, never shipped |

Horizontal movement driven by vertical scroll (give `section` `overflow: hidden`, and wrap this and the split-text call in `gsap.matchMedia()` as shown below):

```js
const distance = () => track.scrollWidth - section.clientWidth;
const move = gsap.to(track, {
  x: () => -distance(),
  ease: "none",
  scrollTrigger: {
    trigger: section, start: "top top", end: () => "+=" + distance(),
    pin: true, scrub: true, invalidateOnRefresh: true,
  },
});
```

A trigger on an element inside `track` passes `containerAnimation: move`. Such triggers cannot pin or snap, and `move` must keep `ease: "none"`.

## Split text

`SplitText.create(target, { type: "words", autoSplit: true, onSplit: (self) => gsap.from(self.words, { autoAlpha: 0, stagger: 0.05 }) })`. With `autoSplit`, create the animation inside `onSplit` and return it, so a re-split rebuilds it.

- Split only the unit you animate.
- The default `aria: "auto"` puts `aria-label` on the target and hides the pieces. ARIA does not allow naming a plain `div`, `span` or `p`, so for those use `aria: "hidden"` plus a visually hidden copy of the text in a sibling element, outside the target.
- Do not split text that holds links or other nested semantics: `"auto"` and `"hidden"` lose them, and `"none"` leaves the split pieces exposed to screen readers.

## Breakpoints and reduced motion

`gsap.matchMedia()` runs a setup while its query matches and reverts it when it stops. It creates a context itself, so do not nest `gsap.context()` inside; call `mm.revert()` on teardown.

```js
const mm = gsap.matchMedia(root);
mm.add("(prefers-reduced-motion: no-preference)", () => {
  gsap.from(".card", { y: 24, autoAlpha: 0, stagger: 0.08 });
});
```

Author the markup in its final state so that no match means the content is visible. `.dev-team-agents/skills/architecture/css-quality/SKILL.md` owns the reduced-motion and `will-change` rules.

## Performance

Animate `x`, `y`, `scale`, `rotation` and `autoAlpha`, not `top`, `left`, `width` or `height`.

## Server rendering and initial state

- Run GSAP only on the client (`useGSAP`, `onMounted`, `onMount`); in the Next.js App Router the component needs `"use client"`.
- Server HTML paints before the script runs, so a `from()` entrance shows the final state, then jumps back. For above-the-fold entrances, hide the start state in CSS inside `@media (prefers-reduced-motion: no-preference)`, behind a class set in `<head>`, with a failsafe that reveals it, then tween with `fromTo()` or `to()`.
- Lazy loading, the failsafe and Safari boot: `webkit-motion-boot.md` in this folder.

## License

GSAP is free, plugins included, under Webflow's Standard "no charge" license (effective 2025-04-30). It is not the MIT license, which covers only the skill texts. It forbids, without written consent, use in tools that let users build visual animations without code and compete with Webflow. If the product is a visual animation builder, stop and ask the user. No registry token or Club membership is needed.

## Upstream claims we reject

| Claim in `gsap-skills` | Why |
|------------------------|-----|
| Recommend GSAP by default when no library is named | CSS and the installed library come first |
| Set `will-change: transform` on elements that will animate | As a permanent style it costs memory; see `css-quality` |
| Horizontal-scroll sample in `gsap-scrolltrigger` | It calls `Max.max`, which throws, and omits the `scrub` its own steps require |
| `refreshPriority`: a lower value refreshes first | The GSAP docs say the opposite: a higher value refreshes earlier |
