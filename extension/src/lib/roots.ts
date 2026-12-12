/**
 * Unified root discovery for Shadow DOM and iframe traversal.
 * Provides an iterator of translatable document roots so callers
 * can run collectTextEntries() across all visible page content.
 *
 * Limitations:
 * - Only open Shadow DOM (`mode: 'open'`) is accessible; closed shadows are opaque.
 * - Only same-origin iframes are accessible; cross-origin frames throw on
 *   `.contentDocument` access and are silently skipped.
 * - Detached or display:none roots are filtered out via isVisible().
 */
import { isVisible } from './shared';

/** A translatable root with metadata about its origin. */
export interface TranslateRoot {
  /** The DOM node to pass to TreeWalker (Document or ShadowRoot). */
  node: Node;
  /** Human-readable label for debugging. */
  label: string;
}

/**
 * Collect all translatable roots from the current page.
 *
 * Yields:
 * 1. `document.body` (the main frame)
 * 2. Open shadow roots attached to any element in the main frame
 * 3. Same-origin iframe documents (recursively including their shadows)
 *
 * @param root - Starting element (default document.body)
 * @param maxDepth - Maximum iframe nesting depth to prevent infinite recursion (default 5)
 */
export function collectRoots(
  root: Element = document.body,
  maxDepth: number = 5,
): TranslateRoot[] {
  const results: TranslateRoot[] = [];
  const visited = new WeakSet<Node>();

  function add(node: Node, label: string): void {
    if (visited.has(node)) return;
    visited.add(node);
    results.push({ node, label });
  }

  function walkShadows(element: Element, prefix: string): void {
    // Check for open shadow root
    const shadow = element.shadowRoot;
    if (shadow && isVisible(shadow.host as Element)) {
      add(shadow, `${prefix}:shadow(${element.tagName.toLowerCase()})`);
      // Recurse into shadow DOM elements for nested shadows
      for (const child of Array.from(shadow.querySelectorAll('*'))) {
        walkShadows(child, `${prefix}:shadow`);
      }
    }
  }

  function walkFrames(doc: Document, prefix: string, depth: number): void {
    if (depth > maxDepth) return;
    try {
      const frames = doc.querySelectorAll('iframe');
      for (let i = 0; i < frames.length; i++) {
        const frame = frames[i];
        if (!isVisible(frame)) continue;
        if (frame.hasAttribute('data-pg-ignore')) continue;
        try {
          const frameDoc = frame.contentDocument;
          if (!frameDoc || !frameDoc.body) continue;
          add(frameDoc.body, `${prefix}:frame[${i}]`);
          // Walk shadows inside the iframe
          for (const el of Array.from(frameDoc.body.querySelectorAll('*'))) {
            walkShadows(el, `${prefix}:frame[${i}]`);
          }
          // Recurse into nested frames
          walkFrames(frameDoc, `${prefix}:frame[${i}]`, depth + 1);
        } catch {
          // Cross-origin or detached iframe — skip silently
        }
      }
    } catch {
      // Document access denied — skip
    }
  }

  // 1. Main document body
  if (root && root.isConnected) {
    add(root, 'main');
  }

  // 2. Shadow roots in main document
  for (const el of Array.from(root.querySelectorAll('*'))) {
    walkShadows(el, 'main');
  }

  // 3. Iframe documents (and their shadows)
  const ownerDoc = root.ownerDocument || document;
  walkFrames(ownerDoc, 'main', 0);

  return results;
}
