/**
 * Batch text translation with paragraph context.
 * Ported from legacy content.js translateTextEntries() with TypeScript types.
 */
import { chunk, translateTexts, type Settings } from './shared';
import type { TextEntry } from './segmentation';
import type { TranslationContext } from './translation-context';

/** Default number of texts per translation API call. */
const DEFAULT_BATCH_SIZE = 30;

/** Result of applying translations to a set of text entries. */
export interface TranslateEntriesResult {
  /** Number of entries that received a non-empty translation. */
  translated: number;
  /** Entries that failed or returned empty translations. */
  skipped: TextEntry[];
}

/**
 * Group text entries by their closest block-level ancestor.
 * This preserves paragraph context so the translation backend sees
 * related sentences together rather than isolated fragments.
 *
 * @param entries - The text entries to group
 * @returns Array of groups, each containing entries sharing a block ancestor
 */
export function groupByParagraph(entries: TextEntry[]): TextEntry[][] {
  const groups = new Map<Element | null, TextEntry[]>();
  for (const entry of entries) {
    const block = entry.node.parentElement?.closest(
      'p,li,h1,h2,h3,h4,h5,h6,td,th,div,section,article,aside,blockquote,figcaption,button,label,a,span,dt,dd,summary,caption',
    ) ?? null;
    let group = groups.get(block);
    if (!group) {
      group = [];
      groups.set(block, group);
    }
    group.push(entry);
  }
  return Array.from(groups.values());
}

/**
 * Translate a list of text entries in batches, yielding control between
 * batches to avoid blocking the main thread.
 *
 * Translations are applied in-place to each entry's node. The original
 * text is preserved via the provided `saveOriginal` callback so callers
 * can implement revert functionality.
 *
 * @param entries - Text entries to translate
 * @param settings - Current extension settings (server URL, token, languages)
 * @param saveOriginal - Callback to persist the original text before replacement
 * @param applyTranslation - Callback to apply the translated text to the DOM
 * @param batchSize - Number of texts per API call (default 30)
 */
export async function translateEntries(
  entries: TextEntry[],
  settings: Settings,
  saveOriginal: (entry: TextEntry) => void,
  applyTranslation: (entry: TextEntry, translation: string) => void,
  batchSize: number = DEFAULT_BATCH_SIZE,
  context?: TranslationContext,
): Promise<TranslateEntriesResult> {
  if (!entries.length) return { translated: 0, skipped: [] };

  // Group by paragraph to preserve context within each batch
  const paragraphs = groupByParagraph(entries);
  let translated = 0;
  const skipped: TextEntry[] = [];

  for (const paragraph of paragraphs) {
    for (const batch of chunk(paragraph, batchSize)) {
      // Discard stale results: if context was invalidated during await,
      // do not apply any further translations.
      if (context && !context.isValid()) {
        skipped.push(...batch);
        continue;
      }

      const texts = batch.map((e) => e.text);
      try {
        const translations = await translateTexts(
          settings,
          texts,
          settings.sourceLang,
          settings.targetLang,
        );

        // Post-await guard: discard if context invalidated while API was in flight
        if (context && !context.isValid()) {
          skipped.push(...batch);
          continue;
        }

        for (let i = 0; i < batch.length; i++) {
          const translation = translations[i];
          if (translation && translation !== batch[i].text) {
            saveOriginal(batch[i]);
            applyTranslation(batch[i], translation);
            translated++;
          } else {
            skipped.push(batch[i]);
          }
        }
      } catch {
        // Entire batch failed — mark all as skipped
        skipped.push(...batch);
      }
      // Yield control to keep the page responsive
      await new Promise((resolve) => setTimeout(resolve, 0));
    }
  }

  return { translated, skipped };
}
