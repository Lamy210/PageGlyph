/**
 * Typed options page controller for PageGlyph.
 * Task 22: Options page — server URL, token, auto-translate domains, shortcuts.
 *
 * Ports the legacy public/options.js behavior to TypeScript with the typed
 * messaging protocol from messaging.ts. Manages settings persistence,
 * server health testing, browser AI model loading, and permission grants.
 */
import { sendToBackground } from './messaging';
import {
  DEFAULT_SETTINGS,
  saveSettingsLegacy,
  getSettingsLegacy,
  health,
  type Settings,
} from './shared';

/** UI element IDs used by the options HTML. */
interface OptionsElements {
  form: HTMLFormElement;
  serverUrl: HTMLInputElement;
  token: HTMLInputElement;
  sourceLang: HTMLSelectElement;
  targetLang: HTMLSelectElement;
  displayMode: HTMLSelectElement;
  translateText: HTMLInputElement;
  translateImages: HTMLInputElement;
  translateCanvas: HTMLInputElement;
  translateSvg: HTMLInputElement;
  lazyTranslate: HTMLInputElement;
  minImageSize: HTMLInputElement;
  browserBackend: HTMLSelectElement;
  browserModel: HTMLInputElement;
  browserConsent: HTMLInputElement;
  browserLoad: HTMLButtonElement;
  browserStatus: HTMLElement;
  autoTranslateSites: HTMLTextAreaElement;
  test: HTMLButtonElement;
  testStatus: HTMLElement;
  grant: HTMLButtonElement;
  grantStatus: HTMLElement;
  saveStatus: HTMLElement;
  pdf: HTMLButtonElement;
  version: HTMLElement;
}

function byId<T extends HTMLElement>(id: string): T {
  const el = document.getElementById(id);
  if (!el) throw new Error(`options element #${id} not found`);
  return el as T;
}

function elements(): OptionsElements {
  return {
    form: byId<HTMLFormElement>('form'),
    serverUrl: byId<HTMLInputElement>('serverUrl'),
    token: byId<HTMLInputElement>('token'),
    sourceLang: byId<HTMLSelectElement>('sourceLang'),
    targetLang: byId<HTMLSelectElement>('targetLang'),
    displayMode: byId<HTMLSelectElement>('displayMode'),
    translateText: byId<HTMLInputElement>('translateText'),
    translateImages: byId<HTMLInputElement>('translateImages'),
    translateCanvas: byId<HTMLInputElement>('translateCanvas'),
    translateSvg: byId<HTMLInputElement>('translateSvg'),
    lazyTranslate: byId<HTMLInputElement>('lazyTranslate'),
    minImageSize: byId<HTMLInputElement>('minImageSize'),
    browserBackend: byId<HTMLSelectElement>('browserBackend'),
    browserModel: byId<HTMLInputElement>('browserModel'),
    browserConsent: byId<HTMLInputElement>('browserConsent'),
    browserLoad: byId<HTMLButtonElement>('browserLoad'),
    browserStatus: byId<HTMLElement>('browserStatus'),
    autoTranslateSites: byId<HTMLTextAreaElement>('autoTranslateSites'),
    test: byId<HTMLButtonElement>('test'),
    testStatus: byId<HTMLElement>('testStatus'),
    grant: byId<HTMLButtonElement>('grant'),
    grantStatus: byId<HTMLElement>('grantStatus'),
    saveStatus: byId<HTMLElement>('saveStatus'),
    pdf: byId<HTMLButtonElement>('pdf'),
    version: byId<HTMLElement>('version'),
  };
}

/** Fill form fields from settings. */
function fill(els: OptionsElements, settings: Settings): void {
  els.serverUrl.value = settings.serverUrl;
  els.token.value = settings.token || '';
  els.sourceLang.value = settings.sourceLang;
  els.targetLang.value = settings.targetLang;
  els.displayMode.value = settings.displayMode;
  els.translateText.checked = settings.translateText;
  els.translateImages.checked = settings.translateImages;
  els.translateCanvas.checked = settings.translateCanvas;
  els.translateSvg.checked = settings.translateSvg;
  els.lazyTranslate.checked = Boolean(settings.lazyTranslate);
  els.browserBackend.value = settings.browserBackend || 'server';
  els.browserModel.value = settings.browserModel || '';
  els.browserConsent.checked = Boolean(settings.browserConsent);
  els.minImageSize.value = String(settings.minImageSize);
  els.autoTranslateSites.value = (settings.autoTranslateSites || []).join('\n');
}

/** Collect form values into a partial settings object. */
function collect(els: OptionsElements): Partial<Settings> {
  return {
    serverUrl: els.serverUrl.value.trim() || 'http://127.0.0.1:51042',
    token: els.token.value.trim(),
    sourceLang: els.sourceLang.value,
    targetLang: els.targetLang.value,
    displayMode: els.displayMode.value as Settings['displayMode'],
    translateText: els.translateText.checked,
    translateImages: els.translateImages.checked,
    translateCanvas: els.translateCanvas.checked,
    translateSvg: els.translateSvg.checked,
    lazyTranslate: els.lazyTranslate.checked,
    browserBackend: els.browserBackend.value as Settings['browserBackend'],
    browserModel: els.browserModel.value.trim(),
    browserConsent: els.browserConsent.checked,
    minImageSize: Math.max(16, Number(els.minImageSize.value) || 100),
    autoTranslateSites: els.autoTranslateSites.value
      .split(/\n+/)
      .map((line) => line.trim().replace(/^https?:\/\//, '').replace(/\/.*$/, ''))
      .filter(Boolean),
  };
}

function setStatus(el: HTMLElement, text: string, ok?: boolean): void {
  el.textContent = text;
  el.className = `status ${ok ? 'ok' : ok === false ? 'error' : ''}`.trim();
}

/** Initialize and wire up the options page UI. */
export async function initOptions(): Promise<void> {
  const els = elements();
  const settings = await getSettingsLegacy();
  fill(els, settings);

  try {
    els.version.textContent = chrome.runtime.getManifest().version;
  } catch {
    /* ignore in contexts where manifest is unavailable */
  }

  // Save on form submit
  els.form.addEventListener('submit', async (event) => {
    event.preventDefault();
    const values = collect(els);
    await saveSettingsLegacy(values);
    setStatus(els.saveStatus, 'Saved.', true);
    setTimeout(() => {
      els.saveStatus.textContent = '';
    }, 2500);
  });

  // Test server connection
  els.test.addEventListener('click', async () => {
    setStatus(els.testStatus, 'Connecting…', true);
    try {
      const current = { ...(await getSettingsLegacy()), ...collect(els) } as Settings;
      const result = await health(current);
      const info = result as { translation?: string; ocr?: string };
      setStatus(
        els.testStatus,
        `Connected: ${info.translation || '?'} + ${info.ocr || '?'}`,
        true,
      );
    } catch (error) {
      setStatus(els.testStatus, String((error as Error).message || error), false);
    }
  });

  // Grant cross-origin image permissions
  els.grant.addEventListener('click', async () => {
    try {
      const granted = await chrome.permissions.request({
        origins: ['http://*/*', 'https://*/*'],
      });
      setStatus(
        els.grantStatus,
        granted ? 'Granted for this browser.' : 'Not granted.',
        granted,
      );
    } catch (error) {
      setStatus(els.grantStatus, String((error as Error).message || error), false);
    }
  });

  // Browser AI model loading
  els.browserLoad.addEventListener('click', async () => {
    const values = collect(els);
    await saveSettingsLegacy(values);

    if (!values.browserConsent || values.browserBackend === 'server') {
      setStatus(
        els.browserStatus,
        'Choose a browser backend and allow the download first.',
        false,
      );
      return;
    }

    setStatus(els.browserStatus, 'Requesting model host permission…', true);
    try {
      await chrome.permissions.request({ origins: ['https://*/*'] });
    } catch {
      /* user may deny; load below reports real error */
    }

    setStatus(els.browserStatus, 'Loading model… this can take several minutes.', true);
    const response = await sendToBackground('PG_BROWSER_AI_LOAD', {
      engine: values.browserBackend as 'webllm' | 'wasm',
      model: values.browserModel || '',
    });

    if (!response.ok) {
      setStatus(els.browserStatus, response.error || 'load failed', false);
      return;
    }

    // Poll for progress
    const timer = setInterval(async () => {
      try {
        const state = await sendToBackground('PG_BROWSER_AI_STATUS');
        const progress = state.progress as { state?: string; text?: string } | undefined;
        const text = `${progress?.state || 'working'}${progress?.text ? ': ' + progress.text : ''}`;
        setStatus(els.browserStatus, text, progress?.state !== 'error');
        if (progress?.state === 'ready' || progress?.state === 'error') {
          clearInterval(timer);
        }
      } catch {
        /* keep polling */
      }
    }, 1500);
  });

  // Open PDF translator
  els.pdf.addEventListener('click', () => {
    chrome.tabs.create({ url: chrome.runtime.getURL('pdf.html') });
  });
}

// Auto-init when loaded as an options page script
if (typeof document !== 'undefined' && document.readyState !== 'loading') {
  void initOptions().catch((error) => {
    console.debug('PageGlyph options init failed', error);
  });
} else if (typeof document !== 'undefined') {
  document.addEventListener('DOMContentLoaded', () => {
    void initOptions().catch((error) => {
      console.debug('PageGlyph options init failed', error);
    });
  });
}

export { DEFAULT_SETTINGS };
