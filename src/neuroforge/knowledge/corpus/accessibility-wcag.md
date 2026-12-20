---
title: Accessibility basics for web interfaces (WCAG)
url: https://www.w3.org/WAI/WCAG22/quickref/
publisher: W3C Web Content Accessibility Guidelines 2.2
category: accessibility
---
## Structure, labels and alternatives
Use semantic HTML first: headings in order, lists for lists, buttons for actions and links for navigation. Every form control needs a programmatically associated label; placeholders are not labels because they disappear when typing. Images that convey meaning need descriptive alt text; decorative images use empty alt. Icon-only buttons need an accessible name (visible text, aria-label, or visually hidden text).

## Keyboard, focus and feedback
All interactive controls must be reachable and operable with a keyboard, with a clearly visible focus indicator. Do not remove outlines without a replacement. Dialogs should move focus into them, keep it inside while open, close with Escape where expected and return focus to the trigger. Errors in forms must be described in text and associated with the field, not signalled by colour alone. Status messages such as "saved" or "added to cart" should be announced to assistive technology (for example with a live region) while not stealing focus unexpectedly.

## Contrast and responsive behaviour
Text should normally have a contrast ratio of at least 4.5:1 against its background (3:1 for large text); essential UI boundaries and focus indicators need 3:1. Content must reflow without horizontal scrolling at 320 CSS pixels width and remain usable when zoomed to 200%. Motion should respect the user's reduced-motion preference. Automated checks catch only some issues; keyboard walk-throughs and manual reading remain necessary.
