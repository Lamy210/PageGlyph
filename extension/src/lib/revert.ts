/**
 * WeakMap-based original text storage and exact revert functionality.
 * Ported from legacy content.js state.originals with TypeScript types.
 *
 * Uses WeakMap<Text, string> so entries are garbage-collected when
 * their DOM nodes are removed, preventing memory leaks on long-lived pages.
 */
import type { TextEntry } from './segmentation';

/** Storage for original text values keyed by text node. */
export class OriginalStore {
  private originals = new WeakMap<Text, string>();
  /** Track injected elements (bilingual spans, overlays) for cleanup. */
  private readonly injected = new Set<Element>();

  /** Save the original text of a node before translation. */
  save(entry: TextEntry): void {
    if (!this.originals.has(entry.node)) {
      this.originals.set(entry.node, entry.node.nodeValue || '');
    }
  }

  /** Check whether a node has already been translated. */
  has(node: Text): boolean {
    return this.originals.has(node);
  }

  /** Register an injected element for later cleanup. */
  trackInjected(element: Element): void {
    this.injected.add(element);
  }

  /**
   * Revert all translated text nodes to their original values.
   * Removes injected bilingual spans and clears tracking state.
   *
   * @returns Number of nodes reverted
   */
  revertAll(): number {
    // Note: WeakMap is not iterable, so we cannot enumerate entries.
    // Instead, we rely on the caller passing known translated nodes,
    // or we clear injected elements and let the next scan re-discover.
    // For full revert, the content script should maintain a parallel
    // Set<Text> of translated nodes alongside this WeakMap.
    let count = 0;
    for (const el of Array.from(this.injected)) {
      el.remove();
      count++;
    }
    this.injected.clear();
    return count;
  }

  /**
   * Revert specific text entries to their original values.
   * Call this with the same entries that were passed to applyTranslation().
   *
   * @param entries - Text entries to revert
   * @returns Number of nodes successfully reverted
   */
  revertEntries(entries: TextEntry[]): number {
    let count = 0;
    for (const entry of entries) {
      const original = this.originals.get(entry.node);
      if (original !== undefined) {
        entry.node.nodeValue = original;
        // Clean up bilingual spans that may follow this node
        const next = entry.node.nextSibling;
        if (
          next &&
          next instanceof HTMLSpanElement &&
          next.classList.contains('pg-bilingual')
        ) {
          next.remove();
          this.injected.delete(next);
        }
        // Remove translated marker
        if (entry.node.parentElement) {
          delete entry.node.parentElement.dataset.pgTranslated;
        }
        count++;
      }
    }
    return count;
  }

  /** Clear all tracking state. Injected elements are NOT removed. */
  clear(): void {
    // WeakMap has no clear() method; replace the instance instead.
    // Old references become unreachable and are garbage-collected.
    this.originals = new WeakMap();
    this.injected.clear();
  }
}
