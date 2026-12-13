/**
 * PDF original/translated toggle state management.
 * Task 19: Overlay original/translated toggle.
 *
 * Manages blob URLs for both the original uploaded PDF and the
 * server-translated result, providing a clean toggle interface
 * for the PDF viewer UI.
 */
import { revokePdfUrl } from './pdf-upload';

/** Which PDF view is currently active. */
export type PdfViewMode = 'original' | 'translated';

/** State for the PDF toggle controller. */
export interface PdfToggleState {
  /** Currently active view mode. */
  mode: PdfViewMode;
  /** Blob URL for the original uploaded PDF (null if not loaded). */
  originalUrl: string | null;
  /** Blob URL for the translated PDF (null if not translated yet). */
  translatedUrl: string | null;
}

/**
 * Controller for toggling between original and translated PDF views.
 *
 * Manages the lifecycle of blob URLs and ensures proper cleanup
 * when switching views or disposing the controller.
 */
export class PdfToggleController {
  private state: PdfToggleState = {
    mode: 'original',
    originalUrl: null,
    translatedUrl: null,
  };

  /** Optional callback invoked when the view mode changes. */
  onModeChange?: (mode: PdfViewMode, url: string | null) => void;

  /** Get the current toggle state (read-only snapshot). */
  getState(): Readonly<PdfToggleState> {
    return { ...this.state };
  }

  /** Get the URL for the currently active view. */
  getActiveUrl(): string | null {
    return this.state.mode === 'original'
      ? this.state.originalUrl
      : this.state.translatedUrl;
  }

  /**
   * Set the original PDF blob URL.
   *
   * Call this after reading the user-selected file into a blob.
   * Revokes any previously set original URL to prevent memory leaks.
   *
   * @param url - Blob URL created via URL.createObjectURL()
   */
  setOriginalUrl(url: string): void {
    if (this.state.originalUrl && this.state.originalUrl !== url) {
      revokePdfUrl(this.state.originalUrl);
    }
    this.state.originalUrl = url;
    // If we're in original mode, notify the UI
    if (this.state.mode === 'original') {
      this.onModeChange?.('original', url);
    }
  }

  /**
   * Set the translated PDF blob URL.
   *
   * Call this after receiving the translated PDF from the server API.
   * Revokes any previously set translated URL to prevent memory leaks.
   *
   * @param url - Blob URL created via URL.createObjectURL()
   */
  setTranslatedUrl(url: string): void {
    if (this.state.translatedUrl && this.state.translatedUrl !== url) {
      revokePdfUrl(this.state.translatedUrl);
    }
    this.state.translatedUrl = url;
    // If we're in translated mode, notify the UI
    if (this.state.mode === 'translated') {
      this.onModeChange?.('translated', url);
    }
  }

  /**
   * Switch to the specified view mode.
   *
   * No-op if already in the requested mode or if the target URL is null.
   * Invokes the onModeChange callback with the new mode and URL.
   *
   * @param mode - Target view mode ('original' or 'translated')
   * @returns true if the mode changed, false otherwise
   */
  setMode(mode: PdfViewMode): boolean {
    if (this.state.mode === mode) return false;

    const url = mode === 'original'
      ? this.state.originalUrl
      : this.state.translatedUrl;

    // Don't switch to a view that has no URL
    if (!url) return false;

    this.state.mode = mode;
    this.onModeChange?.(mode, url);
    return true;
  }

  /** Toggle between original and translated views. */
  toggle(): boolean {
    const next: PdfViewMode = this.state.mode === 'original' ? 'translated' : 'original';
    return this.setMode(next);
  }

  /** Check whether a translated version is available. */
  hasTranslation(): boolean {
    return this.state.translatedUrl !== null;
  }

  /** Check whether an original PDF is loaded. */
  hasOriginal(): boolean {
    return this.state.originalUrl !== null;
  }

  /**
   * Dispose the controller and revoke all blob URLs.
   *
   * Call this when the PDF viewer page is unloaded or reset.
   * After disposal, the controller should not be reused.
   */
  dispose(): void {
    if (this.state.originalUrl) {
      revokePdfUrl(this.state.originalUrl);
      this.state.originalUrl = null;
    }
    if (this.state.translatedUrl) {
      revokePdfUrl(this.state.translatedUrl);
      this.state.translatedUrl = null;
    }
    this.state.mode = 'original';
    this.onModeChange = undefined;
  }
}
