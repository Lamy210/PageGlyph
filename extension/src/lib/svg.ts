/**
 * SVG text translation for <text> and <tspan> elements.
 * Ported from legacy content.js translateSvg() with TypeScript types.
 *
 * Walks SVG DOM trees to find text nodes inside <text>/<tspan>,
 * batches them for translation, and applies results in-place.
 * Original values are preserved via a WeakMap for revert.
 */
import { hasTranslatableChars, type Settings } from './shared';

/** Stored original SVG text value for revert. */
export interface SvgOriginal {
  nodeValue: string;
}

/** Options for translateSvg(). */
export interface TranslateSvgOptions {
  settings: Settings;
  /** Map storing originals for revert. */
  originals: Map<Text, SvgOriginal>;
  /** Callback to send PG_TRANSLATE_TEXT message to background. */
  translateTexts: (
    texts: string[],
    sourceLang: string,
    targetLang: string,
  ) => Promise<string[]>;
  /** Maximum batch size per API call (default 30). */
  batchSize?: number;
}

/**
 * Translate all eligible SVG text nodes under the given root.
 *
 * @returns Number of text nodes successfully translated
 */
export async function translateSvg(
  root: Element | Document,
  options: TranslateSvgOptions,
): Promise<number> {
  const { settings, originals, translateTexts, batchSize = 30 } = options;
  if (!settings.translateSvg) return 0;

  const svgs = Array.from(
    root.querySelectorAll ? root.querySelectorAll('svg') : [],
  ) as SVGElement[];

  let done = 0;

  for (const svg of svgs) {
    if (svg.dataset.pgSvg === '1') continue;

    // Collect text nodes inside <text> and <tspan>
    const walker = document.createTreeWalker(
      svg,
      NodeFilter.SHOW_TEXT,
      {
        acceptNode(node: Node): number {
          const parent = node.parentElement;
          if (!parent) return NodeFilter.FILTER_REJECT;
          const tag = parent.tagName.toUpperCase();
          if (tag !== 'TEXT' && tag !== 'TSPAN') return NodeFilter.FILTER_REJECT;
          const raw = node.nodeValue || '';
          if (!raw.trim() || raw.trim().length < 2) return NodeFilter.FILTER_REJECT;
          if (!hasTranslatableChars(raw.trim())) return NodeFilter.FILTER_REJECT;
          return NodeFilter.FILTER_ACCEPT;
        },
      },
    );

    const entries: Text[] = [];
    let current: Text | null;
    while ((current = walker.nextNode() as Text | null)) {
      if (originals.has(current)) continue;
      entries.push(current);
    }

    if (!entries.length) continue;

    // Batch translate
    for (let i = 0; i < entries.length; i += batchSize) {
      const batch = entries.slice(i, i + batchSize);
      const texts = batch.map((node) => node.nodeValue?.trim() || '');

      try {
        const translations = await translateTexts(
          texts,
          settings.sourceLang,
          settings.targetLang,
        );

        for (let j = 0; j < batch.length; j++) {
          const translation = translations[j];
          if (translation && translation !== texts[j]) {
            originals.set(batch[j], { nodeValue: batch[j].nodeValue || '' });
            batch[j].nodeValue = translation;
            done++;
          }
        }
      } catch (error) {
        console.debug('PageGlyph SVG batch skipped', error);
      }

      // Yield control
      await new Promise((resolve) => setTimeout(resolve, 0));
    }

    svg.dataset.pgSvg = '1';
  }

  return done;
}

/**
 * Revert all translated SVG text nodes to their original values.
 *
 * @param originals - Map of original values keyed by text node
 * @returns Number of nodes reverted
 */
export function revertSvg(originals: Map<Text, SvgOriginal>): number {
  let count = 0;
  for (const [node, original] of originals) {
    node.nodeValue = original.nodeValue;
    count++;
  }
  originals.clear();
  return count;
}
