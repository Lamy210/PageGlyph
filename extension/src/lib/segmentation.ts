/**
 * TreeWalker-based block segmentation for page text translation.
 * Ported from legacy content.js textEntries() with TypeScript types.
 */

import { hasTranslatableChars, isVisible } from './shared';

/** Tags whose text content should never be translated. */
export const SKIP_TAGS = new Set([
  'SCRIPT',
  'STYLE',
  'NOSCRIPT',
  'TEXTAREA',
  'INPUT',
  'SELECT',
  'OPTION',
  'CODE',
  'PRE',
  'KBD',
  'SAMP',
  'SVG',
  'CANVAS',
  'IFRAME',
  'VIDEO',
  'AUDIO',
  'HEAD',
  'TITLE',
  'META',
  'LINK',
]);

/** Block-level tags that define translatable segments. */
export const BLOCK_TAGS = new Set([
  'P',
  'LI',
  'H1',
  'H2',
  'H3',
  'H4',
  'H5',
  'H6',
  'TD',
  'TH',
  'DIV',
  'SECTION',
  'ARTICLE',
  'ASIDE',
  'BLOCKQUOTE',
  'FIGCAPTION',
  'BUTTON',
  'LABEL',
  'A',
  'SPAN',
  'DT',
  'DD',
  'SUMMARY',
  'CAPTION',
]);

const BLOCK_SELECTOR = Array.from(BLOCK_TAGS)
  .map((t) => t.toLowerCase())
  .join(',');

/** A single translatable text node with its surrounding whitespace. */
export interface TextEntry {
  node: Text;
  text: string;
  leading: string;
  trailing: string;
}

/**
 * Check whether an element or any of its ancestors should be skipped.
 * Mirrors the legacy isIgnored() check via data attributes and class names.
 */
function isIgnored(element: Element): boolean {
  if (
    element.hasAttribute('data-pg-ignore') ||
    element.classList.contains('pg-ignore') ||
    element.classList.contains('notranslate')
  ) {
    return true;
  }
  // Walk up to catch inherited ignore markers
  let parent = element.parentElement;
  while (parent) {
    if (
      parent.hasAttribute('data-pg-ignore') ||
      parent.classList.contains('pg-ignore') ||
      parent.classList.contains('notranslate')
    ) {
      return true;
    }
    parent = parent.parentElement;
  }
  return false;
}

/**
 * Collect all translatable text entries from the given root using a TreeWalker.
 *
 * Filters out:
 * - Empty or whitespace-only nodes
 * - Nodes shorter than 2 chars or longer than 4000 chars
 * - Nodes without translatable characters (Unicode-aware)
 * - Nodes inside SKIP_TAGS or ignored elements
 * - Nodes not contained within a recognized block element
 * - Nodes inside invisible blocks
 *
 * @param root - The DOM subtree to scan (typically document.body)
 * @param alreadyProcessed - Optional set of nodes to skip (e.g. originals map keys)
 */
export function collectTextEntries(
  root: Node,
  alreadyProcessed?: Set<Node>,
): TextEntry[] {
  const walker = document.createTreeWalker(
    root,
    NodeFilter.SHOW_TEXT,
    {
      acceptNode(node: Node): number {
        const raw = node.nodeValue || '';
        const trimmed = raw.trim();
        if (!trimmed || trimmed.length < 2) return NodeFilter.FILTER_REJECT;
        if (trimmed.length > 4000) return NodeFilter.FILTER_REJECT;
        if (!hasTranslatableChars(trimmed)) return NodeFilter.FILTER_REJECT;

        const parent = node.parentElement;
        if (!parent) return NodeFilter.FILTER_REJECT;
        if (SKIP_TAGS.has(parent.tagName.toUpperCase()))
          return NodeFilter.FILTER_REJECT;
        if (isIgnored(parent)) return NodeFilter.FILTER_REJECT;

        const block = parent.closest(BLOCK_SELECTOR);
        if (!block) return NodeFilter.FILTER_REJECT;
        if (!isVisible(block)) return NodeFilter.FILTER_REJECT;

        return NodeFilter.FILTER_ACCEPT;
      },
    },
  );

  const entries: TextEntry[] = [];
  let current: Text | null;
  while ((current = walker.nextNode() as Text | null)) {
    if (alreadyProcessed && alreadyProcessed.has(current)) continue;
    const raw = current.nodeValue || '';
    const leadingMatch = raw.match(/^\s*/);
    const trailingMatch = raw.match(/\s*$/);
    entries.push({
      node: current,
      text: raw.trim(),
      leading: leadingMatch ? leadingMatch[0] : '',
      trailing: trailingMatch ? trailingMatch[0] : '',
    });
  }
  return entries;
}
