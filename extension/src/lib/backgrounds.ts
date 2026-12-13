/**
 * CSS background image translation.
 * Ported from legacy content.js translateBackgrounds() with TypeScript types.
 *
 * Scans visible elements for computed background-image URLs, translates them
 * via the server-side image pipeline, and replaces the style inline.
 * Original styles are preserved for revert.
 */
import { isVisible, type Settings } from './shared';

/** Stored original background style for revert. */
export interface BackgroundOriginal {
  style: string | null;
}

/** Options for translateBackgrounds(). */
export interface TranslateBackgroundsOptions {
  settings: Settings;
  /** Map storing originals for revert. */
  originals: Map<Element, BackgroundOriginal>;
  /** Callback to send PG_FETCH_IMAGE message to background. */
  fetchImage: (url: string) => Promise<string>;
  /** Callback to send PG_TRANSLATE_IMAGE message to background. */
  translateImage: (
    dataUrl: string,
    sourceLang: string,
    targetLang: string,
  ) => Promise<{ image?: string; mediaType?: string } | null>;
  /** Maximum elements to scan (default 1000). */
  maxScan?: number;
  /** Maximum candidates to process (default 300). */
  maxCandidates?: number;
}

/**
 * Translate CSS background images on visible elements under the given root.
 *
 * @returns Number of backgrounds successfully translated
 */
export async function translateBackgrounds(
  root: Element | Document,
  options: TranslateBackgroundsOptions,
): Promise<number> {
  const {
    settings,
    originals,
    fetchImage,
    translateImage,
    maxScan = 1000,
    maxCandidates = 300,
  } = options;

  if (!settings.translateImages) return 0;

  const nodes = root.querySelectorAll
    ? Array.from(root.querySelectorAll('*')).slice(0, maxScan)
    : [];

  const candidates: Element[] = [];
  for (const element of nodes) {
    if (candidates.length >= maxCandidates) break;
    if ((element as HTMLElement).dataset.pgBackground === '1') continue;
    if (
      element.hasAttribute('data-pg-ignore') ||
      element.classList.contains('pg-ignore') ||
      element.classList.contains('notranslate')
    )
      continue;
    if (!isVisible(element)) continue;

    const rect = element.getBoundingClientRect();
    if (rect.width < 48 || rect.height < 32) continue;

    const bg = globalThis.getComputedStyle(element).backgroundImage || '';
    if (!bg || bg === 'none' || !bg.includes('url(')) continue;

    candidates.push(element);
  }

  let done = 0;

  for (const element of candidates) {
    const htmlEl = element as HTMLElement;
    const background = globalThis.getComputedStyle(element).backgroundImage || '';
    const match = background.match(/url\(["']?([^"')]+)["']?\)/i);
    if (!match) continue;

    let url = match[1];
    try {
      url = new URL(url, location.href).href;
    } catch {
      continue;
    }
    if (url.startsWith('data:')) continue;

    try {
      const dataUrl = await fetchImage(url);
      if (!dataUrl) continue;

      const result = await translateImage(
        dataUrl,
        settings.sourceLang,
        settings.targetLang,
      );
      if (!result || !result.image) continue;

      // Save original for revert
      originals.set(element, {
        style: htmlEl.getAttribute('style'),
      });

      const translatedUrl = `data:${result.mediaType || 'image/jpeg'};base64,${result.image}`;
      htmlEl.style.backgroundImage = `url("${translatedUrl}")`;
      htmlEl.dataset.pgBackground = '1';
      htmlEl.dataset.pgIgnore = '1';
      done++;
    } catch (error) {
      console.debug('PageGlyph background skipped', error);
    }

    // Yield control
    await new Promise((resolve) => setTimeout(resolve, 0));
  }

  return done;
}
