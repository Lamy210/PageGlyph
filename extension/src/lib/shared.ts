/** Shared helpers for background, popup, options and content scripts. */

export interface Settings {
  serverUrl: string;
  token: string;
  sourceLang: string;
  targetLang: string;
  translateText: boolean;
  translateImages: boolean;
  translateCanvas: boolean;
  translateSvg: boolean;
  displayMode: 'replace' | 'bilingual';
  autoTranslateSites: string[];
  minImageSize: number;
  lazyTranslate: boolean;
  browserBackend: 'server' | 'webllm' | 'wasm';
  browserModel: string;
  browserConsent: boolean;
}

export const DEFAULT_SETTINGS: Settings = {
  serverUrl: 'http://127.0.0.1:51042',
  token: '',
  sourceLang: 'auto',
  targetLang: 'en',
  translateText: true,
  translateImages: true,
  translateCanvas: true,
  translateSvg: true,
  displayMode: 'replace',
  autoTranslateSites: [],
  minImageSize: 100,
  lazyTranslate: false,
  browserBackend: 'server',
  browserModel: 'Qwen2.5-1.5B-Instruct-q4f16_1-MLC',
  browserConsent: false,
};

/**
 * @deprecated Use `getSettings` from './storage' for WXT-compatible typed storage.
 * Kept for backward compatibility during migration.
 */
export async function getSettingsLegacy(): Promise<Settings> {
  const stored = await chrome.storage.sync.get(DEFAULT_SETTINGS);
  return { ...DEFAULT_SETTINGS, ...stored } as Settings;
}

/**
 * @deprecated Use `saveSettings` from './storage' for WXT-compatible typed storage.
 * Kept for backward compatibility during migration.
 */
export async function saveSettingsLegacy(values: Partial<Settings>): Promise<Settings> {
  await chrome.storage.sync.set(values);
  return getSettingsLegacy();
}

export function apiUrl(settings: Settings, path: string): string {
  return String(settings.serverUrl || DEFAULT_SETTINGS.serverUrl).replace(/\/+$/, '') + path;
}

export function headers(settings: Settings, extra?: Record<string, string>): Record<string, string> {
  const out: Record<string, string> = { ...(extra || {}) };
  if (settings.token) out['Authorization'] = `Bearer ${settings.token}`;
  return out;
}

const RETRYABLE_STATUS = new Set([429, 503]);
const MAX_RETRIES = 2;
const MAX_RETRY_WAIT_MS = 5000;

function retryDelayMs(response: Response): number {
  const header = response.headers.get('retry-after');
  const seconds = Number(header);
  if (Number.isFinite(seconds) && seconds > 0) {
    return Math.min(seconds * 1000, MAX_RETRY_WAIT_MS);
  }
  return 1000;
}

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

export async function apiFetch(
  settings: Settings,
  path: string,
  options?: RequestInit,
): Promise<Response> {
  let attempt = 0;
  for (;;) {
    const response = await fetch(apiUrl(settings, path), {
      ...options,
      headers: headers(settings, options?.headers as Record<string, string>),
    });
    if (response.ok) return response;
    if (RETRYABLE_STATUS.has(response.status) && attempt < MAX_RETRIES) {
      attempt += 1;
      await new Promise((resolve) => setTimeout(resolve, retryDelayMs(response)));
      continue;
    }
    let message = `HTTP ${response.status}`;
    try {
      const body = await response.json();
      message = (body.error && body.error.message) || body.detail || message;
    } catch {
      /* not JSON */
    }
    throw new ApiError(message, response.status);
  }
}

export async function health(settings: Settings): Promise<unknown> {
  const response = await apiFetch(settings, '/api/v1/health');
  return response.json();
}

export async function translateTexts(
  settings: Settings,
  texts: string[],
  sourceLang?: string,
  targetLang?: string,
): Promise<string[]> {
  if (!texts.length) return [];
  const response = await apiFetch(settings, '/api/v1/translate/text', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      texts,
      sourceLang: sourceLang || settings.sourceLang,
      targetLang: targetLang || settings.targetLang,
    }),
  });
  const data = await response.json();
  return data.translations || [];
}

export interface TranslateImageResult {
  image?: string;
  mediaType?: string;
}

export async function translateImage(
  settings: Settings,
  dataUrl: string,
  sourceLang?: string,
  targetLang?: string,
): Promise<TranslateImageResult> {
  const response = await apiFetch(settings, '/api/v1/translate/image', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      image: dataUrl,
      sourceLang: sourceLang || settings.sourceLang,
      targetLang: targetLang || settings.targetLang,
    }),
  });
  return response.json();
}

export async function fetchImageDataUrl(settings: Settings, url: string): Promise<string> {
  const response = await apiFetch(settings, '/api/v1/fetch-image', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ url }),
  });
  const data = await response.json();
  return data.dataUrl;
}

export function chunk<T>(items: T[], size: number): T[][] {
  const out: T[][] = [];
  for (let i = 0; i < items.length; i += size) out.push(items.slice(i, i + size));
  return out;
}

export function hashString(value: string): string {
  let hash = 2166136261;
  for (let i = 0; i < value.length; i++) {
    hash ^= value.charCodeAt(i);
    hash = Math.imul(hash, 16777619);
  }
  return (hash >>> 0).toString(16);
}

export function hasTranslatableChars(text: string): boolean {
  return /[\p{L}\p{N}]/u.test(String(text || ''));
}

export function isVisible(element: Element | null): boolean {
  if (!element || !element.isConnected) return false;
  const style = globalThis.getComputedStyle ? globalThis.getComputedStyle(element) : null;
  if (style && (style.display === 'none' || style.visibility === 'hidden')) return false;
  const rect = element.getBoundingClientRect ? element.getBoundingClientRect() : null;
  return !rect || rect.width > 1 || rect.height > 1;
}

export interface ViewportPriority {
  band: number;
  distance: number;
}

export function viewportPriority(
  rect: DOMRect | null,
  viewportHeight: number,
  margin?: number,
): ViewportPriority {
  const top = Number(rect && rect.top) || 0;
  const bottom = Number(rect && rect.bottom) || 0;
  const height = Math.max(1, Number(viewportHeight) || 800);
  const prefetch = margin == null ? 600 : Math.max(0, Number(margin) || 0);
  if (bottom >= 0 && top <= height) {
    return { band: 0, distance: 0 };
  }
  const distance = bottom < 0 ? -bottom : Math.max(0, top - height);
  if (bottom >= -prefetch && top <= height + prefetch) {
    return { band: 1, distance };
  }
  return { band: 2, distance };
}

export function isAllowedImageUrl(value: string): boolean {
  try {
    const parsed = new URL(String(value));
    return parsed.protocol === 'http:' || parsed.protocol === 'https:';
  } catch {
    return false;
  }
}
