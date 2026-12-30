---
description: CSS canon for stylesheets and style elements — layout, structure, named values, naming and the rules a checker enforces.
---
# CSS Standards
<!-- when: unsure whether the CSS canon covers a style element, or which tool enforces a CSS rule -->

The rules below apply to CSS wherever it is written: in a `.css` file and in a `<style>` element of a page or a template. Where a rule names a check in backticks (`css-layout`), the `hcf` phase of `chk-html` enforces it; a rule without one is judged in review. `lazy-html.checking-guidelines.md` lists every check.

## Layout

### One thing per line (`css-layout`)
<!-- when: writing selectors, braces and declarations of a CSS rule -->

- One declaration per line, each ending with `;` — the last one in a rule too.
- One selector per line in a selector list; every selector but the last ends with a comma. The stops of a keyframe (`0%, 100%`) are not a selector list and stay on one line.
- The opening `{` ends the line of the last selector, after one space. The closing `}` stands alone on its line, in the column of the rule's first line.
- No space before the `:` of a declaration, exactly one after it.

Correct:

```css
.panel-header,
.panel-footer {
  padding: var(--space-small);
  color: var(--color-muted);
}
```

Wrong — packed declarations, packed selectors, no space after the colon:

```css
.panel-header, .panel-footer { padding:8px; color:#8b929b; }
```

### Indentation, length, blank lines
<!-- when: indenting CSS, wrapping a long value or selector list, or spacing rules apart -->

The markup rules apply unchanged (`indent`, `line-length`, `blank-lines`, `whitespace`):

- Two spaces per level: a declaration is two spaces deeper than its rule, a rule inside `@media` two spaces deeper than the at-rule, the content of a `<style>` element two spaces deeper than the element.
- At most `max_line_length` characters — the limit `"${LAZYCORTEX_PYTHON:-python3}" <html-cli> config-get hcf --key max_line_length` prints (`<html-cli>` is the plugin's `bin/lazycortex-html` file under the root `"${LAZYCORTEX_PYTHON:-python3}" cli/cortex/lazy_html_locator.py root lazycortex-html` prints); a line whose overflow is one unbreakable token is accepted.
- A value with several comma-separated parts that does not fit — a transition list, a gradient, a grid template — puts each part on its own line, two spaces deeper than the property (`css-layout`, `indent`). The second and later selectors of a selector list start in the column of the first.
- Exactly one blank line between two rules and between two groups of rules (`blank-lines`). A rule is a block, so each one opens with its purpose comment (`block-comment`). No blank line between the declarations of one rule.

## Structure
<!-- when: choosing where in a stylesheet a rule, import, :root, utility or media query goes -->

A stylesheet reads top to bottom from the general to the specific. An `@import` after a rule is a finding of `css-order`; the rest of this order is judged in review.

1. `@import` and `@layer` statements.
2. The `:root` rule that defines the custom properties.
3. Base rules: element selectors and resets.
4. Components, one group per component, each opened by its purpose comment.
5. Utilities and state modifiers.
6. `@media` and other conditional rules sit directly below the group they adjust, never gathered at the end of the file.

### Declaration order (`css-order`)
<!-- when: adding a property to a CSS rule: which declarations it goes before or after -->

Inside one rule the declarations go from the outside in, group by group. A declaration never follows one of a later group; the order inside a group is free.

| Group | Properties |
|---|---|
| 1. Position and layout | `position`, `inset` and its sides, `top`, `right`, `bottom`, `left`, `z-index`, `display`, `flex` and `flex-*`, `grid` and `grid-*`, `gap`, `row-gap`, `column-gap`, `align-*`, `justify-*`, `place-*`, `order`, `float`, `clear`, `overflow` and `overflow-*`, `visibility` |
| 2. Box model | `box-sizing`, `width`, `height`, `min-*`, `max-*`, `aspect-ratio`, `margin` and `margin-*`, `padding` and `padding-*`, `border` and `border-*` |
| 3. Typography | `font` and `font-*`, `line-height`, `letter-spacing`, `word-spacing`, `text-*`, `white-space`, `word-break`, `overflow-wrap`, `vertical-align`, `list-style` and `list-style-*`, `color` |
| 4. Visual | `background` and `background-*`, `box-shadow`, `opacity`, `outline` and `outline-*`, `filter`, `backdrop-filter`, `transform` and `transform-*`, `cursor`, `pointer-events`, `user-select` |
| 5. Motion | `transition` and `transition-*`, `animation` and `animation-*`, `will-change` |

A custom property declaration and a property the table does not list belong to no group and may stand anywhere.

## Named values
<!-- when: the same literal value shows up in several CSS rules -->

A literal repeated across rules is a magic literal: it has no name, and changing it means finding every copy.

### Colours (`css-colour-literal`)
<!-- when: writing a colour in CSS: hex, named, rgb() or a custom property -->

- A colour literal — a hex value, a named colour such as `red` or `rebeccapurple`, or a colour function such as `rgb()`, `hsl()`, `oklch()`, `color-mix()`, `light-dark()` — appears only in the declaration of a custom property.
- Every other declaration reads the colour through `var(--…)`.
- The keywords `transparent`, `currentColor`, `inherit`, `initial`, `unset`, `revert` and `none` are not literals.

```css
/* palette */
:root {
  --color-surface: #1a1d21;
  --color-accent: #c9a54a;
}

/* panel header */
.panel-header {
  border-bottom: 1px solid var(--color-accent);
  background: var(--color-surface);
}
```

### Sizes, durations, layers
<!-- when: a size, duration or z-index may need a custom property -->

- A size, a duration or a `z-index` used by more than one rule is a custom property too. A value used once stays where it is used: a name for a single use is a useless intermediate. Judged in review: two rules may share a number without sharing its meaning.
- `0`, `1`, `100%` and `auto` never need a name.

## Naming (`name-format`, `language`)
<!-- when: naming a class, id, state modifier or custom property in CSS -->

- Class selectors, id selectors and custom properties are kebab-case, at least three characters, in English.
- A custom property starts with its category: `--color-…`, `--space-…`, `--font-…`, `--radius-…`, `--shadow-…`, `--layer-…`, `--duration-…` (`name-format`).
- A class names what the element is. A modifier is a second class on the element (`.tag.warning`), named for the state, never for the look. Judged in review.

## Rules of use
<!-- when: reaching for !important, an id or deep selector, a vendor prefix, a fallback, or a dead rule -->

- `!important` is an exemption from the cascade and needs a waiver that says what it overrides and why that cannot be fixed at the source (`css-important`).
- A property appears once per rule (`css-duplicate-property`). A deliberate fallback pair — an old value followed by a new one — carries a waiver naming the browsers it serves.
- Styling hooks are classes. An id selector is used only where the id already exists for another reason. Judged in review.
- A selector chains at most three compound selectors (`css-selector-depth`): `.panel .panel-header .panel-title` is the limit, whatever combinators join them. A selector written as the argument of `:is()`, `:not()`, `:where()` or `:has()` is held to the same limit on its own.
- A vendor prefix (`-webkit-…`, `-moz-…`, `-ms-…`, `-o-…`) on a property, a value, an at-rule or a pseudo-element needs a waiver naming the browser it serves (`css-vendor-prefix`): a prefix nobody can justify is removed.
- A rule that no markup uses is removed with the markup that used it. Judged in review.

## AI output contract
<!-- when: CSS work ends with chk-html findings left, or an edit touches a marker comment in CSS -->

- The whole project is left clean: every finding `chk-html` reports in any file is fixed, or waived with a real reason where its check allows a waiver, whether or not the change opened that file or introduced the finding. A finding stays only on the operator's direct order, never on the decision of whoever does the work.
- A check is never switched off, narrowed or waived to make a finding go away. A waiver states why the CSS is right as written.
- Marker comments already in a file are never removed, reworded or moved.
