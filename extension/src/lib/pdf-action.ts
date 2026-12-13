/**
 * Browser-specific PDF action handlers.
 * Task 20: Firefox action and Chrome mimeHandler path.
 *
 * Provides a unified interface for opening the PDF translation viewer
 * from browser actions (toolbar click) and context menus, with
 * browser-specific behavior for Firefox and Chrome MV3.
 *
 * Chrome MV3 does not expose a stable mimeHandler API for extensions.
 * Instead, we detect PDF tabs via content-type heuristics and provide
 * translation through the action button and context menu.
 *
 * Firefox uses its built-in PDF.js viewer; we intercept via the
 * browser action and open our custom pdf.html viewer.
 */

/** Result of checking whether a tab is displaying a PDF. */
export interface PdfTabCheck {
  /** Whether the tab appears to be showing a PDF. */
  isPdf: boolean;
  /** The URL of the PDF (may be the tab URL or a detected resource). */
  url: string | null;
}

/**
 * Check if a tab is likely displaying a PDF document.
 *
 * Uses URL extension heuristics since chrome.tabs does not expose
 * Content-Type headers directly in MV3.
 *
 * @param tab - The browser tab to check
 * @returns Whether the tab appears to be a PDF viewer
 */
export function isPdfTab(tab: chrome.tabs.Tab): PdfTabCheck {
  const url = tab.url || tab.pendingUrl || '';
  if (!url) return { isPdf: false, url: null };

  // Direct PDF URL detection
  try {
    const parsed = new URL(url);
    const pathname = parsed.pathname.toLowerCase();
    if (pathname.endsWith('.pdf')) {
      return { isPdf: true, url };
    }
  } catch {
    // Invalid URL, skip
  }

  // Check for common PDF viewer URLs
  // Chrome's built-in PDF viewer uses chrome-extension:// URLs
  // Firefox's PDF.js viewer uses moz-extension:// URLs
  if (
    url.startsWith('chrome-extension://') &&
    url.includes('/content/web/viewer.html')
  ) {
    // Extract the file URL from the viewer's query parameters
    try {
      const parsed = new URL(url);
      const fileUrl = parsed.searchParams.get('file');
      if (fileUrl) return { isPdf: true, url: fileUrl };
    } catch {
      // Ignore parse errors
    }
  }

  return { isPdf: false, url: null };
}

/**
 * Open the PageGlyph PDF translation viewer for a given PDF URL.
 *
 * Creates a new tab with pdf.html, passing the PDF URL as a query parameter
 * so the viewer can load and translate it.
 *
 * @param pdfUrl - The URL of the PDF to translate
 * @param sourceLang - Optional source language override
 * @param targetLang - Optional target language override
 */
export async function openPdfViewer(
  pdfUrl: string,
  sourceLang?: string,
  targetLang?: string,
): Promise<void> {
  const params = new URLSearchParams({ file: pdfUrl });
  if (sourceLang) params.set('source', sourceLang);
  if (targetLang) params.set('target', targetLang);

  const viewerUrl = chrome.runtime.getURL(
    `pdf.html?${params.toString()}`,
  );

  await chrome.tabs.create({ url: viewerUrl });
}

/**
 * Handle the browser action (toolbar button) click for PDF-aware behavior.
 *
 * When the active tab is a PDF, opens the PageGlyph PDF viewer instead of
 * the standard popup. For non-PDF tabs, returns false to indicate the
 * default popup should be shown.
 *
 * Note: To use this, the manifest must NOT set default_popup for the action,
 * or you must use chrome.action.onClicked which only fires when no popup is set.
 * With WXT, configure this in wxt.config.ts.
 *
 * @param tab - The active tab when the action was clicked
 * @returns true if the click was handled (PDF), false if default popup should show
 */
export async function handleActionClick(
  tab: chrome.tabs.Tab,
): Promise<boolean> {
  const check = isPdfTab(tab);
  if (!check.isPdf || !check.url) return false;

  await openPdfViewer(check.url);
  return true;
}

/**
 * Register PDF-related context menu entries.
 *
 * Adds a "Translate this PDF with PageGlyph" context menu item that
 * appears when right-clicking on PDF documents or links to PDFs.
 *
 * Call this during background script initialization (e.g., in onInstalled).
 */
export function registerPdfContextMenu(): void {
  // Context menu for pages that are PDFs
  chrome.contextMenus.create({
    id: 'pageglyph-translate-pdf-page',
    title: 'Translate this PDF with PageGlyph',
    contexts: ['page'],
    documentUrlPatterns: ['*://*/*.pdf', '*://*/*.PDF'],
  });

  // Context menu for links pointing to PDFs
  chrome.contextMenus.create({
    id: 'pageglyph-translate-pdf-link',
    title: 'Translate linked PDF with PageGlyph',
    contexts: ['link'],
    targetUrlPatterns: ['*://*/*.pdf', '*://*/*.PDF'],
  });
}

/**
 * Handle PDF-related context menu clicks.
 *
 * @param info - The context menu click info
 * @param tab - The tab where the click occurred
 * @returns true if handled, false if not a PDF menu item
 */
export async function handleContextMenuClick(
  info: chrome.contextMenus.OnClickData,
  tab?: chrome.tabs.Tab,
): Promise<boolean> {
  if (info.menuItemId === 'pageglyph-translate-pdf-page') {
    const url = tab?.url || info.pageUrl;
    if (url) {
      await openPdfViewer(url);
      return true;
    }
  } else if (info.menuItemId === 'pageglyph-translate-pdf-link') {
    if (info.linkUrl) {
      await openPdfViewer(info.linkUrl);
      return true;
    }
  }
  return false;
}

/**
 * Get browser-specific PDF handling notes for diagnostics.
 *
 * @returns A string describing the current browser's PDF handling capabilities
 */
export function getPdfBrowserInfo(): string {
  // Detect browser by checking for Firefox-specific APIs
  const isFirefox = typeof browser !== 'undefined' && 'runtime' in browser;
  if (isFirefox) {
    return 'Firefox: using action click + context menu for PDF detection';
  }
  return 'Chrome MV3: using URL heuristic + context menu (no mimeHandler API)';
}
