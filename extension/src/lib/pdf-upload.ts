/**
 * PDF upload and translation via server API.
 * Task 18: Upload PDF to server, display translated PDF stream.
 *
 * Wraps the legacy public/pdf.js upload flow with TypeScript types.
 * Sends a PDF file to the server for translation and returns
 * a blob URL for displaying the translated result.
 */
import { apiFetch, type Settings } from './shared';

/** Result of a server-side PDF translation. */
export interface PdfUploadResult {
  /** Blob URL for the translated PDF (caller must revoke when done). */
  url: string;
  /** Number of pages processed (from X-PageGlyph-Pages header). */
  pages: number;
  /** Original Response object for advanced handling. */
  response: Response;
}

/** Options for translatePdfFile(). */
export interface TranslatePdfFileOptions {
  settings: Settings;
  /** Source language code (defaults to settings.sourceLang). */
  sourceLang?: string;
  /** Target language code (defaults to settings.targetLang). */
  targetLang?: string;
}

/**
 * Upload a PDF file to the server for translation and return a blob URL.
 *
 * The server translates the PDF page-by-page and returns the rebuilt
 * translated PDF as a binary stream. The caller is responsible for
 * revoking the returned blob URL when no longer needed.
 *
 * @param file - The PDF File object to translate
 * @param options - Translation options including settings and languages
 * @returns Promise resolving to the translated PDF blob URL and metadata
 * @throws ApiError if the server returns a non-OK response
 */
export async function translatePdfFile(
  file: File,
  options: TranslatePdfFileOptions,
): Promise<PdfUploadResult> {
  const { settings, sourceLang, targetLang } = options;

  const body = new FormData();
  body.append('file', file);
  body.append('sourceLang', sourceLang || settings.sourceLang);
  body.append('targetLang', targetLang || settings.targetLang);

  const response = await apiFetch(settings, '/api/v1/translate/pdf', {
    method: 'POST',
    body,
  });

  const blob = await response.blob();
  const url = URL.createObjectURL(blob);
  const pagesHeader = response.headers.get('X-PageGlyph-Pages');
  const pages = pagesHeader ? parseInt(pagesHeader, 10) || 0 : 0;

  return { url, pages, response };
}

/**
 * Revoke a blob URL previously returned by translatePdfFile().
 *
 * Call this when the translated PDF is no longer displayed to free memory.
 *
 * @param url - The blob URL to revoke
 */
export function revokePdfUrl(url: string): void {
  try {
    URL.revokeObjectURL(url);
  } catch {
    // Ignore errors from already-revoked or invalid URLs
  }
}
