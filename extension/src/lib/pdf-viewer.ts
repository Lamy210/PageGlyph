/**
 * PDF viewer module using pdfjs-dist (Apache-2.0).
 * Task 17: Bundle pdf.js viewer for client-side PDF translation.
 *
 * Extracts text from PDF pages, batches translations via the shared API,
 * and renders translated pages to canvas elements with a text overlay.
 * Original content is preserved for revert.
 */
import * as pdfjsLib from 'pdfjs-dist';
import { hasTranslatableChars, type Settings } from './shared';

// Configure the worker for extension context.
// In MV3 service workers / extension pages, we use the bundled worker.
pdfjsLib.GlobalWorkerOptions.workerSrc = new URL(
  'pdfjs-dist/build/pdf.worker.mjs',
  import.meta.url,
).toString();

/** A single extracted text item from a PDF page. */
export interface PdfTextItem {
  str: string;
  transform: number[];
  width: number;
  height: number;
  dir: string;
}

/** Stored original state for a translated PDF page. */
export interface PdfPageOriginal {
  items: PdfTextItem[];
}

/** Options for translatePdf(). */
export interface TranslatePdfOptions {
  settings: Settings;
  /** Callback to send batch translation requests. */
  translateTexts: (
    texts: string[],
    sourceLang: string,
    targetLang: string,
  ) => Promise<string[]>;
  /** Maximum batch size per API call (default 30). */
  batchSize?: number;
  /** Optional progress callback (page, totalPages). */
  onProgress?: (page: number, totalPages: number) => void;
}

/** Result of translating a PDF document. */
export interface PdfTranslationResult {
  /** Number of pages processed. */
  pagesProcessed: number;
  /** Total text items translated. */
  itemsTranslated: number;
  /** Map of page index -> original items for revert. */
  originals: Map<number, PdfPageOriginal>;
  /** Translated text items per page. */
  translatedPages: Map<number, PdfTextItem[]>;
}

/**
 * Load a PDF from an ArrayBuffer or URL and extract all text items.
 *
 * @param source - ArrayBuffer, Uint8Array, or URL string pointing to a PDF
 * @returns The loaded PDF document proxy
 */
export async function loadPdf(
  source: ArrayBuffer | Uint8Array | string,
): Promise<pdfjsLib.PDFDocumentProxy> {
  const loadingTask = typeof source === 'string'
    ? pdfjsLib.getDocument({ url: source })
    : pdfjsLib.getDocument({ data: source });
  return loadingTask.promise;
}

/**
 * Extract translatable text items from a single PDF page.
 * Filters out whitespace-only strings and items without translatable characters.
 */
export async function extractPageText(
  page: pdfjsLib.PDFPageProxy,
): Promise<PdfTextItem[]> {
  const textContent = await page.getTextContent();
  const items: PdfTextItem[] = [];

  for (const item of textContent.items) {
    // pdfjs-dist TextItem has a `str` property
    const textItem = item as unknown as PdfTextItem;
    if (!textItem.str) continue;
    const trimmed = textItem.str.trim();
    if (!trimmed || trimmed.length < 2) continue;
    if (!hasTranslatableChars(trimmed)) continue;
    items.push(textItem);
  }

  return items;
}

/**
 * Translate all text in a PDF document page by page.
 *
 * Extracts text items, batches them for translation, and stores
 * both originals (for revert) and translated results.
 *
 * @param pdf - Loaded PDF document proxy
 * @param options - Translation options
 * @returns Translation result with originals and translated pages
 */
export async function translatePdf(
  pdf: pdfjsLib.PDFDocumentProxy,
  options: TranslatePdfOptions,
): Promise<PdfTranslationResult> {
  const { settings, translateTexts, batchSize = 30, onProgress } = options;
  const totalPages = pdf.numPages;
  const originals = new Map<number, PdfPageOriginal>();
  const translatedPages = new Map<number, PdfTextItem[]>();
  let itemsTranslated = 0;

  for (let pageNum = 1; pageNum <= totalPages; pageNum++) {
    const page = await pdf.getPage(pageNum);
    const items = await extractPageText(page);

    if (!items.length) {
      onProgress?.(pageNum, totalPages);
      continue;
    }

    // Store originals for revert
    originals.set(pageNum - 1, { items: [...items] });

    // Collect translatable strings
    const strings = items.map((item) => item.str.trim());

    // Batch translate
    const translatedItems: PdfTextItem[] = items.map((item) => ({ ...item }));
    for (let i = 0; i < strings.length; i += batchSize) {
      const batch = strings.slice(i, i + batchSize);
      try {
        const translations = await translateTexts(
          batch,
          settings.sourceLang,
          settings.targetLang,
        );

        for (let j = 0; j < batch.length; j++) {
          const translation = translations[j];
          if (translation && translation !== batch[j]) {
            translatedItems[i + j].str = translation;
            itemsTranslated++;
          }
        }
      } catch (error) {
        console.debug(`PageGlyph PDF page ${pageNum} batch skipped`, error);
      }

      // Yield control between batches
      await new Promise((resolve) => setTimeout(resolve, 0));
    }

    translatedPages.set(pageNum - 1, translatedItems);
    onProgress?.(pageNum, totalPages);
  }

  return {
    pagesProcessed: totalPages,
    itemsTranslated,
    originals,
    translatedPages,
  };
}

/**
 * Render a single PDF page to a canvas element.
 *
 * @param pdf - Loaded PDF document proxy
 * @param pageNum - 1-based page number
 * @param canvas - Target canvas element
 * @param scale - Render scale (default 1.5 for readability)
 */
export async function renderPageToCanvas(
  pdf: pdfjsLib.PDFDocumentProxy,
  pageNum: number,
  canvas: HTMLCanvasElement,
  scale = 1.5,
): Promise<void> {
  const page = await pdf.getPage(pageNum);
  const viewport = page.getViewport({ scale });

  canvas.width = Math.floor(viewport.width);
  canvas.height = Math.floor(viewport.height);

  const ctx = canvas.getContext('2d');
  if (!ctx) throw new Error('Cannot get 2D context from canvas');

  await page.render({
    canvasContext: ctx,
    viewport,
  }).promise;
}

/**
 * Render all pages of a PDF to a container element, creating one canvas per page.
 *
 * @param pdf - Loaded PDF document proxy
 * @param container - DOM element to append canvases to
 * @param scale - Render scale (default 1.5)
 * @returns Array of created canvas elements
 */
export async function renderAllPages(
  pdf: pdfjsLib.PDFDocumentProxy,
  container: HTMLElement,
  scale = 1.5,
): Promise<HTMLCanvasElement[]> {
  const canvases: HTMLCanvasElement[] = [];

  for (let pageNum = 1; pageNum <= pdf.numPages; pageNum++) {
    const canvas = document.createElement('canvas');
    canvas.className = 'pageglyph-pdf-page';
    canvas.dataset.pageIndex = String(pageNum - 1);
    container.appendChild(canvas);

    await renderPageToCanvas(pdf, pageNum, canvas, scale);
    canvases.push(canvas);

    // Yield control between pages
    await new Promise((resolve) => setTimeout(resolve, 0));
  }

  return canvases;
}

/**
 * Revert translated PDF pages to their original text.
 * Clears the translated pages map and returns originals.
 *
 * @param result - Previous translation result to revert
 * @returns Number of pages reverted
 */
export function revertPdf(result: PdfTranslationResult): number {
  const count = result.translatedPages.size;
  result.translatedPages.clear();
  result.originals.clear();
  return count;
}
