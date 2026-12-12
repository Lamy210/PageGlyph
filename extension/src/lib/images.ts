/**
 * Image translation with hash-based caching.
 * Ported from legacy content.js translateImages() with TypeScript types.
 *
 * Features:
 * - Hash cache: identical images are translated only once per session
 * - Priority ordering: visible images first, then prefetch band
 * - Canvas fallback + server-side fetch for tainted images
 * - Preserves original src/srcset/sizes for revert
 */
import { hashString, isVisible, viewportPriority, type Settings } from './shared';

/** Stored original attributes for a translated image. */
export interface ImageOriginal {
  src: string | null;
  srcset: string | null;
  sizes: string | null;
}

/** Cache entry: translated data URL + media type. */
interface CacheEntry {
  dataUrl: string;
  mediaType: string;
}

/** Session-scoped image translation cache keyed by content hash. */
const imageCache = new Map<string, CacheEntry>();

/**
 * Convert an <img> element to a data URL.
 * Tries canvas drawImage first; falls back to server-side fetch
 * for cross-origin or tainted canvas scenarios.
 */
async function imageAsDataUrl(
  img: HTMLImageElement,
  url: string,
  fetchViaServer: (url: string) => Promise<string>,
): Promise<string> {
  if (url.startsWith('data:')) return url;
  try {
    const canvas = document.createElement('canvas');
    canvas.width = img.naturalWidth;
    canvas.height = img.naturalHeight;
    const ctx = canvas.getContext('2d');
    if (!ctx) throw new Error('no 2d context');
    ctx.drawImage(img, 0, 0);
    return canvas.toDataURL('image/png');
  } catch {
    return fetchViaServer(url);
  }
}

/**
 * Compute a stable hash for an image element's current source.
 * Uses the resolved currentSrc when available, falling back to src attribute.
 */
function imageHash(img: HTMLImageElement): string {
  const url = img.currentSrc || img.src || '';
  return hashString(url);
}

/**
 * Sort images by viewport priority (visible first, then prefetch, then rest).
 * Stable sort preserves document order within each band.
 */
function prioritySort(images: HTMLImageElement[]): HTMLImageElement[] {
  return images
    .map((el, index) => {
      const rect = el.getBoundingClientRect();
      const vp = viewportPriority(rect, window.innerHeight || 800, 600);
      return { el, band: vp.band, distance: vp.distance, index };
    })
    .sort((a, b) => a.band - b.band || a.distance - b.distance || a.index - b.index)
    .map((item) => item.el);
}

/** Options for translateImages(). */
export interface TranslateImagesOptions {
  settings: Settings;
  /** Map storing originals for revert. */
  originals: Map<HTMLImageElement, ImageOriginal>;
  /** Callback to send PG_FETCH_IMAGE message to background. */
  fetchImage: (url: string) => Promise<string>;
  /** Callback to send PG_TRANSLATE_IMAGE message to background. */
  translateImage: (
    dataUrl: string,
    sourceLang: string,
    targetLang: string,
  ) => Promise<{ image?: string; mediaType?: string } | null>;
  /** Optional predicate to skip specific images. */
  shouldSkip?: (img: HTMLImageElement) => boolean;
}

/**
 * Translate all eligible <img> elements under the given root.
 *
 * @returns Number of images successfully translated
 */
export async function translateImages(
  root: Element | Document,
  options: TranslateImagesOptions,
): Promise<number> {
  const { settings, originals, fetchImage, translateImage, shouldSkip } = options;
  if (!settings.translateImages) return 0;

  const imgs = Array.from(
    root.querySelectorAll ? root.querySelectorAll('img') : [],
  ) as HTMLImageElement[];

  const sorted = prioritySort(imgs);
  let done = 0;

  for (const img of sorted) {
    // Skip already-translated or ignored images
    if (img.dataset.pgImage === '1') continue;
    if (shouldSkip && shouldSkip(img)) continue;
    if (!img.complete || !img.naturalWidth || !img.naturalHeight) continue;
    if (
      img.naturalWidth < settings.minImageSize ||
      img.naturalHeight < settings.minImageSize
    )
      continue;

    const url = img.currentSrc || img.src;
    if (!url || url.startsWith('data:image/svg')) continue;

    try {
      const hash = imageHash(img);
      let cached = imageCache.get(hash);

      if (!cached) {
        const dataUrl = await imageAsDataUrl(img, url, fetchImage);
        const result = await translateImage(
          dataUrl,
          settings.sourceLang,
          settings.targetLang,
        );
        if (!result || !result.image) continue;

        cached = {
          dataUrl: `data:${result.mediaType || 'image/jpeg'};base64,${result.image}`,
          mediaType: result.mediaType || 'image/jpeg',
        };
        imageCache.set(hash, cached);
      }

      // Save originals for revert
      originals.set(img, {
        src: img.getAttribute('src'),
        srcset: img.getAttribute('srcset'),
        sizes: img.getAttribute('sizes'),
      });

      // Apply translated image
      img.removeAttribute('srcset');
      img.removeAttribute('sizes');
      img.src = cached.dataUrl;
      img.dataset.pgImage = '1';
      img.dataset.pgIgnore = '1';
      done++;
    } catch (error) {
      console.debug('PageGlyph image skipped', error);
    }

    // Yield control to keep page responsive
    await new Promise((resolve) => setTimeout(resolve, 0));
  }

  return done;
}

/** Clear the session image cache. */
export function clearImageCache(): void {
  imageCache.clear();
}
