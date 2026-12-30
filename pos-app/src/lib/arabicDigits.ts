import { toArabicIndicDigits } from "./localTime";

/** Codes that people type or compare with a pack stay as printed on it. */
const KEEP = ".code-chip, input, textarea, select, code, pre, script, style";

function textNodes(node: Node, visit: (t: Node) => void) {
  if (node.nodeType === Node.TEXT_NODE) visit(node);
  else node.childNodes.forEach((n) => textNodes(n, visit));
}

/** Shows ٠١٢ instead of 012 all over the page (NFR-07). Returns how to put it back. */
export function showArabicDigits(root: HTMLElement): () => void {
  // What each piece of text said before. React doesn't redraw text that hasn't changed, so it is put back from here.
  const before = new WeakMap<Node, { from: string; to: string }>();
  const convert = (t: Node) => {
    const from = t.nodeValue || "";
    if (!/\d/.test(from) || t.parentElement?.closest(KEEP)) return;
    const to = toArabicIndicDigits(from);
    before.set(t, { from, to });
    t.nodeValue = to;
  };
  textNodes(root, convert);
  const watch = new MutationObserver((changes) => {
    for (const c of changes) c.type === "characterData" ? convert(c.target) : c.addedNodes.forEach((n) => textNodes(n, convert));
  });
  watch.observe(root, { subtree: true, childList: true, characterData: true });
  return () => {
    watch.disconnect();
    textNodes(root, (t) => {
      const was = before.get(t);
      if (was && t.nodeValue === was.to) t.nodeValue = was.from;
    });
  };
}

/** The same for a printed receipt: its words, never the markup or the QR code. */
export const arabicDigitsInHtml = (html: string) => html.replace(/>([^<]+)</g, (_, text: string) => `>${text.replace(/&#?\w+;|\d/g, (m) => (m.length > 1 ? m : toArabicIndicDigits(m)))}<`);
