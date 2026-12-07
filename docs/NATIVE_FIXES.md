# Native fixes, scope safety and plugin integrations (Connector 1.4)

## Where a fix is written

| Fix | Where it lands in WordPress | Undo |
|---|---|---|
| Updates, removals, settings, database, image optimization | WordPress itself (same as before) | restore point |
| Text contrast on an **Elementor** heading, button or text widget | That element's own setting in the page's `_elementor_data` (e.g. `title_color`). If it used a **global colour**, only this element is detached from it; the global colour and every other element using it are unchanged. Elementor's CSS is regenerated. | original Elementor data restored |
| Any other design fix (phone overflow, tap targets, small text, contrast elsewhere) | **WordPress Additional CSS** (Appearance → Customize → Additional CSS) in a block marked `/* iSigma fix: <id> … */ … /* iSigma fix end: <id> */` | only that block is removed; your own later edits stay |
| Markup fixes (iframe titles, link/button names, form labels, page language, zoom) | Applied as the page is sent | restore point |

Theme and plugin template files are never edited: a theme update would overwrite the change, and a PHP
mistake there takes the whole site down. Connectors older than 1.4 receive the same CSS as an iSigma style block.

## Scope safety ("don't break the other elements that share the CSS")

1. **Exact selectors.** The browser check records each problem element with a selector that matches only
   that element: its id, its Elementor element id (`.elementor-element-3f2a1b9`), or an exact path with
   `:nth-of-type`. Shared classes alone are never used.
2. **No site-wide rules.** Phone fixes only target the flagged elements. Without exact elements (e.g. small
   text), the agent does not offer a fix.
3. **Blast-radius count before applying.** iSigma loads every key page and counts how many elements each
   selector reaches. If any selector reaches more than one element on a page, the fix stops with
   *Not applied: the change would reach other elements* and nothing changes. The same check appears in the preview.
4. **Visual verification after applying**, as for every fix: pages load, layout, JavaScript errors, images,
   phone fit, speed. If anything changed unexpectedly, the fix is rolled back.

## Approving: live connection check

Pressing **Approve** (one fix, selected, all, or all waiting) first opens a dialog that checks the site live with a
signed request (`POST /api/sites/{id}/handshake`): WordPress answers, the Connector version, whether the owner
allows fixes, and where design fixes will be written (Elementor detected, Additional CSS available, active theme).
The **Approve and fix** button only unlocks when every check passes; otherwise the dialog says what to do and
nothing changes. The preview shows the same check as one line.

## Live progress

Every fix reports its stage and percentage: Prepare & baseline → Restore point → Change in WordPress →
Clear caches → Verify pages → Result. It is shown:

- in a progress window after **Apply**, **Approve** or **Approve all/selected**;
- in the Fix center rows;
- on the receipt;
- in the live panel (bottom right) and the **N fixes running** pill on every page.

## Plugins the site already uses

| Plugin | What iSigma does |
|---|---|
| **Wordfence** | Reads its open scan issues (read-only) and adds them to the report and Fix center |
| Sucuri, Solid Security, All-In-One Security, MalCare, Jetpack Protect | Detected and shown as a second protection layer |
| Smush, ShortPixel, EWWW, Imagify, Optimole, Converter for Media | Detected. They keep optimizing new uploads; iSigma handles oversized originals |
| LiteSpeed, WP Rocket, W3TC, WP Super Cache, WP Fastest Cache, Elementor CSS | Purged after every fix |

**Image optimization** (`optimize_images`, approval required) uses WordPress's own image editor (GD or
Imagick). It scales originals to 2048 px at most and recompresses at quality 82. Each original is backed up
first. A result that is not at least 5% smaller is discarded. Undo restores every original.
