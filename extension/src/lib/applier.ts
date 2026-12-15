/**
 * DOM text application with display mode support.
 * Ported from legacy content.js applyText() with TypeScript types.
 */
import type { Settings } from './shared';
import type { TextEntry } from './segmentation';
import type { TranslationContext } from './translation-context';

/** Display modes for translated text. */
export type DisplayMode = 'replace' | 'bilingual';

/**
 * Check whether text already looks like the target language.
 * Used to skip no-op translations where source ≈ target.
 */
function looksLikeTarget(text: string, targetLang: string): boolean {
  if (!text || !targetLang) return false;
  const t = targetLang.toLowerCase();
  if (t === 'ja' && /[\u3040-\u30ff]/.test(text)) return true;
  if (t === 'zh' && /[\u4e00-\u9fff]/.test(text) && !/[\u3040-\u30ff]/.test(text)) return true;
  if (t === 'ko' && /[\uac00-\ud7af]/.test(text)) return true;
  return false;
}

/**
 * Apply a translation to a text entry's DOM node.
 *
 * In 'replace' mode, the node's textContent is replaced in-place.
 * In 'bilingual' mode, a <span class="pg-bilingual"> is inserted
 * after the original text node.
 *
 * @param entry - The text entry to update
 * @param translation - The translated string
 * @param settings - Current extension settings (for displayMode + targetLang)
 * @param originals - Map storing original node values for revert
 * @param injected - Set tracking injected DOM elements for cleanup
 * @returns true if the translation was applied, false if skipped
 */
export function applyTranslation(
  entry: TextEntry,
  translation: string,
  settings: Settings,
  originals: Map<Node, string>,
  injected: Set<Element>,
  context?: TranslationContext,
): boolean {
  // Discard stale results: if context was invalidated (disable, settings change,
  // source identity change), do not apply this translation.
  if (context && !context.isValid(settings)) return false;

  if (!translation || translation === entry.text) return false;
  if (originals.has(entry.node)) return false;
  if (looksLikeTarget(entry.text, settings.targetLang) && translation === entry.text) {
    return false;
  }

  // Pre-mutation guard: verify node is still connected and source hasn't changed
  if (!entry.node.isConnected) return false;

  // Save original for revert
  originals.set(entry.node, entry.node.nodeValue || '');

  const mode: DisplayMode = settings.displayMode || 'replace';

  if (mode === 'bilingual') {
    const span = document.createElement('span');
    span.className = 'pg-bilingual';
    span.dataset.pgIgnore = '1';
    span.textContent = ` ${translation}`;
    entry.node.parentNode?.insertBefore(span, entry.node.nextSibling);
    injected.add(span);
  } else {
    entry.node.nodeValue = entry.leading + translation + entry.trailing;
    if (entry.node.parentElement) {
      entry.node.parentElement.dataset.pgTranslated = '1';
    }
  }

  return true;
}

/**
 * Save the original text of an entry before translation.
 * Callback compatible with translateEntries().
 */
export function saveOriginal(
  entry: TextEntry,
  originals: Map<Node, string>,
): void {
  if (!originals.has(entry.node)) {
    originals.set(entry.node, entry.node.nodeValue || '');
  }
}
