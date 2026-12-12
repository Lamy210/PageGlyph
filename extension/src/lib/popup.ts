/**
 * Typed popup controller for PageGlyph toolbar popup.
 * Task 21: Popup translate page, revert, language select, image/canvas toggles.
 *
 * Ports the legacy public/popup.js behavior to TypeScript with the typed
 * messaging protocol from messaging.ts. Manages settings persistence,
 * page translate/revert actions, and server health display.
 */
import { sendToBackground, sendToTab } from './messaging';
import {
  DEFAULT_SETTINGS,
  saveSettingsLegacy,
  getSettingsLegacy,
  type Settings,
} from './shared';

/** UI element IDs used by the popup HTML. */
interface PopupElements {
  translate: HTMLButtonElement;
  revert: HTMLButtonElement;
  status: HTMLElement;
  source: HTMLSelectElement;
  target: HTMLSelectElement;
  text: HTMLInputElement;
  images: HTMLInputElement;
  canvas: HTMLInputElement;
  svg: HTMLInputElement;
  mode: HTMLSelectElement;
  server: HTMLElement;
  options: HTMLAnchorElement;
}

function byId(id: string): HTMLElement {
  const el = document.getElementById(id);
  if (!el) throw new Error(`popup element #${id} not found`);
  return el;
}

function elements(): PopupElements {
  return {
    translate: byId('translate') as HTMLButtonElement,
    revert: byId('revert') as HTMLButtonElement,
    status: byId('status'),
    source: byId('source') as HTMLSelectElement,
    target: byId('target') as HTMLSelectElement,
    text: byId('text') as HTMLInputElement,
    images: byId('images') as HTMLInputElement,
    canvas: byId('canvas') as HTMLInputElement,
    svg: byId('svg') as HTMLInputElement,
    mode: byId('mode') as HTMLSelectElement,
    server: byId('server'),
    options: byId('options') as HTMLAnchorElement,
  };
}

/** Fill form fields from settings. */
function fill(els: PopupElements, settings: Settings): void {
  els.source.value = settings.sourceLang;
  els.target.value = settings.targetLang;
  els.text.checked = settings.translateText;
  els.images.checked = settings.translateImages;
  els.canvas.checked = settings.translateCanvas;
  els.svg.checked = settings.translateSvg;
  els.mode.value = settings.displayMode;
}

/** Collect form values into a partial settings object. */
function collect(els: PopupElements): Partial<Settings> {
  return {
    sourceLang: els.source.value,
    targetLang: els.target.value,
    translateText: els.text.checked,
    translateImages: els.images.checked,
    translateCanvas: els.canvas.checked,
    translateSvg: els.svg.checked,
    displayMode: els.mode.value as Settings['displayMode'],
  };
}

function setStatus(els: PopupElements, text: string, kind?: string): void {
  els.status.textContent = text || '';
  els.status.className = `status ${kind || ''}`.trim();
}

async function activeTab(): Promise<chrome.tabs.Tab | undefined> {
  const tabs = await chrome.tabs.query({ active: true, currentWindow: true });
  return tabs[0];
}

async function health(els: PopupElements): Promise<void> {
  const response = await sendToBackground('PG_HEALTH');
  if (response.ok) {
    const parts = [response.version, response.latencyMs != null ? `${response.latencyMs}ms` : null]
      .filter(Boolean);
    els.server.textContent = parts.length ? parts.join(' · ') : 'online';
    els.server.className = 'status ok';
  } else {
    els.server.textContent = 'server offline';
    els.server.className = 'status error';
    setStatus(els, 'Start PageGlyph with `pageglyph serve`.', 'error');
  }
}

/** Initialize and wire up the popup UI. */
export async function initPopup(): Promise<void> {
  const els = elements();
  const settings = await getSettingsLegacy();

  fill(els, settings);
  void health(els);

  for (const id of ['source', 'target', 'text', 'images', 'canvas', 'svg', 'mode'] as const) {
    els[id].addEventListener('change', async () => {
      await saveSettingsLegacy(collect(els));
    });
  }

  els.translate.addEventListener('click', async () => {
    await saveSettingsLegacy(collect(els));
    const tab = await activeTab();
    if (!tab || tab.id == null) return;
    els.translate.disabled = true;
    setStatus(els, 'Translating…');
    try {
      await sendToTab(tab.id, 'PG_TRANSLATE_PAGE');
      setStatus(els, 'Started. Watch the page.', 'ok');
    } catch (error) {
      setStatus(els, `Cannot translate this page: ${(error as Error).message || error}`, 'error');
    } finally {
      els.translate.disabled = false;
    }
  });

  els.revert.addEventListener('click', async () => {
    const tab = await activeTab();
    if (!tab || tab.id == null) return;
    try {
      await sendToTab(tab.id, 'PG_REVERT_PAGE');
      setStatus(els, 'Original restored.', 'ok');
    } catch (error) {
      setStatus(els, String((error as Error).message || error), 'error');
    }
  });

  els.options.addEventListener('click', (event) => {
    event.preventDefault();
    chrome.runtime.openOptionsPage();
  });
}

// Auto-init when loaded as a popup script
if (typeof document !== 'undefined' && document.readyState !== 'loading') {
  void initPopup().catch((error) => {
    console.debug('PageGlyph popup init failed', error);
  });
} else if (typeof document !== 'undefined') {
  document.addEventListener('DOMContentLoaded', () => {
    void initPopup().catch((error) => {
      console.debug('PageGlyph popup init failed', error);
    });
  });
}

export { DEFAULT_SETTINGS };
