/**
 * Canvas snapshot translation with overlay and ResizeObserver alignment.
 * Ported from legacy content.js translateCanvases() with TypeScript types.
 *
 * Captures canvas content via toDataURL(), sends to translation API,
 * creates an overlay <img> positioned exactly over the original canvas,
 * and uses ResizeObserver to keep alignment on dynamic layouts.
 */
import { isVisible, type Settings } from './shared';

/** Stored state for a translated canvas overlay. */
export interface CanvasOverlay {
  overlay: HTMLImageElement;
  parent: HTMLElement;
  parentPosition: string;
  observer: ResizeObserver | null;
  resize: () => void;
}

/** Options for translateCanvases(). */
export interface TranslateCanvasesOptions {
  settings: Settings;
  /** Array storing overlay entries for cleanup/revert. */
  overlays: CanvasOverlay[];
  /** Callback to send PG_TRANSLATE_IMAGE message to background. */
  translateImage: (
    dataUrl: string,
    sourceLang: string,
    targetLang: string,
  ) => Promise<{ image?: string; mediaType?: string } | null>;
  /** Optional callback to show user-facing toast notifications. */
  showToast?: (message: string, isError?: boolean) => void;
}

/**
 * Translate all eligible <canvas> elements under the given root.
 *
 * @returns Number of canvases successfully translated
 */
export async function translateCanvases(
  root: Element | Document,
  options: TranslateCanvasesOptions,
): Promise<number> {
  const { settings, overlays, translateImage, showToast } = options;
  if (!settings.translateCanvas) return 0;

  const canvases = Array.from(
    root.querySelectorAll ? root.querySelectorAll('canvas') : [],
  ) as HTMLCanvasElement[];

  let done = 0;

  for (const canvas of canvases) {
    if (canvas.dataset.pgCanvas === '1') continue;
    if (canvas.width < 80 || canvas.height < 60) continue;
    if (!isVisible(canvas)) continue;

    let dataUrl: string;
    try {
      dataUrl = canvas.toDataURL('image/png');
    } catch {
      // Tainted canvas — notify user and skip
      showToast?.(
        'This canvas is protected by cross-origin content; it was left unchanged.',
        true,
      );
      console.debug('PageGlyph canvas skipped: tainted');
      continue;
    }

    try {
      const result = await translateImage(
        dataUrl,
        settings.sourceLang,
        settings.targetLang,
      );
      if (!result || !result.image) continue;

      const overlay = document.createElement('img');
      overlay.className = 'pg-canvas-overlay';
      overlay.dataset.pgIgnore = '1';
      overlay.alt = 'PageGlyph translated canvas';
      overlay.src = `data:${result.mediaType || 'image/jpeg'};base64,${result.image}`;

      // Position overlay exactly over the canvas
      const parent = canvas.parentElement;
      if (!parent) continue;

      const parentPosition = parent.style.position || '';
      if (!parentPosition || parentPosition === 'static') {
        parent.style.position = 'relative';
      }

      Object.assign(overlay.style, {
        position: 'absolute',
        left: `${canvas.offsetLeft}px`,
        top: `${canvas.offsetTop}px`,
        width: `${canvas.offsetWidth}px`,
        height: `${canvas.offsetHeight}px`,
        pointerEvents: 'none',
        zIndex: '1',
      });

      parent.appendChild(overlay);

      // ResizeObserver keeps overlay aligned when canvas resizes
      const resize = () => {
        overlay.style.left = `${canvas.offsetLeft}px`;
        overlay.style.top = `${canvas.offsetTop}px`;
        overlay.style.width = `${canvas.offsetWidth}px`;
        overlay.style.height = `${canvas.offsetHeight}px`;
      };

      let observer: ResizeObserver | null = null;
      if (typeof ResizeObserver !== 'undefined') {
        observer = new ResizeObserver(resize);
        observer.observe(canvas);
      }

      overlays.push({ overlay, parent, parentPosition, observer, resize });
      canvas.dataset.pgCanvas = '1';
      canvas.dataset.pgIgnore = '1';
      done++;
    } catch (error) {
      console.debug('PageGlyph canvas skipped', error);
    }

    // Yield control
    await new Promise((resolve) => setTimeout(resolve, 0));
  }

  return done;
}

/**
 * Remove all canvas overlays and disconnect observers.
 * Called during revert.
 */
export function revertCanvases(overlays: CanvasOverlay[]): void {
  for (const entry of overlays) {
    entry.overlay.remove();
    if (entry.observer) {
      entry.observer.disconnect();
    }
    // Restore original parent position if we changed it
    if (!entry.parentPosition || entry.parentPosition === 'static') {
      entry.parent.style.position = entry.parentPosition || '';
    }
  }
  overlays.length = 0;
}
