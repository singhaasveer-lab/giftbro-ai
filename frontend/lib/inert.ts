/**
 * Make everything outside a modal dialog inert (not focusable, not clickable, hidden from assistive technology) by setting
 * `inert` on every sibling along the path from the dialog up to <body>. Returns a function that restores the page exactly as
 * it was (elements that were already inert stay inert). This is what stops recommendations behind an open dialog from
 * receiving keyboard focus, being read by a screen reader, or being reached by programmatic focus.
 */
export function makeBackgroundInert(dialog: HTMLElement): () => void {
  const changed: HTMLElement[] = [];
  let node: HTMLElement | null = dialog;
  while (node && node !== document.body) {
    const parent: HTMLElement | null = node.parentElement;
    if (!parent) break;
    for (const sibling of Array.from(parent.children)) {
      if (sibling === node || !(sibling instanceof HTMLElement)) continue;
      if (["SCRIPT", "STYLE", "LINK", "TEMPLATE", "META"].includes(sibling.tagName)) continue;
      if (sibling.hasAttribute("inert")) continue; // already inert for another reason: leave it alone
      sibling.setAttribute("inert", "");
      changed.push(sibling);
    }
    node = parent;
  }
  return () => changed.forEach((el) => el.removeAttribute("inert"));
}
