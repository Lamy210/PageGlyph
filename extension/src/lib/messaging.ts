/**
 * Typed messaging protocol for content script ↔ background communication.
 *
 * Uses raw chrome.runtime messaging with TypeScript type safety.
 * WXT 0.19 does not include a built-in messaging module.
 */
import type { Settings } from './shared';

// --- Message Type Definitions ---

export interface HealthResponse {
  ok: boolean;
  version?: string;
  error?: string;
  latencyMs?: number;
}

export interface SettingsResponse {
  ok: boolean;
  settings?: Settings;
  error?: string;
}

export interface TranslateTextRequest {
  texts: string[];
  sourceLang?: string;
  targetLang?: string;
}

export interface TranslateTextResponse {
  ok: boolean;
  translations?: string[];
  backend?: 'server' | 'webllm' | 'wasm';
  browserError?: string;
  error?: string;
}

export interface TranslateImageRequest {
  dataUrl: string;
  sourceLang?: string;
  targetLang?: string;
}

export interface TranslateImageResponse {
  ok: boolean;
  result?: {
    image?: string;
    mediaType?: string;
  };
  error?: string;
}

export interface FetchImageRequest {
  url: string;
}

export interface FetchImageResponse {
  ok: boolean;
  dataUrl?: string;
  error?: string;
}

export interface SetBadgeRequest {
  text: string;
}

export interface BrowserAiStatusResponse {
  ok: boolean;
  available?: boolean;
  progress?: number;
  lastError?: string;
  error?: string;
}

export interface BrowserAiLoadRequest {
  engine: 'webllm' | 'wasm';
  model: string;
}

export interface PageStatusResponse {
  ok: boolean;
  active?: boolean;
  texts?: number;
  images?: number;
  overlays?: number;
}

/**
 * Protocol map: message type string → { request, response }.
 * Used to derive types for sendMessage and onMessage handlers.
 */
export interface MessageProtocol {
  PG_GET_SETTINGS: { request: undefined; response: SettingsResponse };
  PG_SAVE_SETTINGS: { request: { settings: Partial<Settings> }; response: SettingsResponse };
  PG_HEALTH: { request: undefined; response: HealthResponse };
  PG_TRANSLATE_TEXT: { request: TranslateTextRequest; response: TranslateTextResponse };
  PG_TRANSLATE_IMAGE: { request: TranslateImageRequest; response: TranslateImageResponse };
  PG_FETCH_IMAGE: { request: FetchImageRequest; response: FetchImageResponse };
  PG_TRANSLATE_PAGE: { request: undefined; response: { ok: boolean } };
  PG_REVERT_PAGE: { request: undefined; response: { ok: boolean } };
  PG_TRANSLATE_IMAGE_URL: { request: { url: string }; response: { ok: boolean; error?: string } };
  PG_SET_BADGE: { request: SetBadgeRequest; response: { ok: boolean } };
  PG_OPEN_OPTIONS: { request: undefined; response: { ok: boolean } };
  PG_BROWSER_AI_STATUS: { request: undefined; response: BrowserAiStatusResponse };
  PG_BROWSER_AI_LOAD: { request: BrowserAiLoadRequest; response: { ok: boolean; error?: string } };
  PG_PAGE_STATUS: { request: undefined; response: PageStatusResponse };
}

export type MessageType = keyof MessageProtocol;

// --- Typed Client (for content scripts) ---

/**
 * Send a typed message to the background script.
 * Returns a properly typed response based on the message type.
 */
export async function sendToBackground<T extends MessageType>(
  type: T,
  ...args: MessageProtocol[T]['request'] extends undefined
    ? []
    : [MessageProtocol[T]['request']]
): Promise<MessageProtocol[T]['response']> {
  const payload = args.length > 0 ? args[0] : undefined;
  return new Promise((resolve) => {
    try {
      chrome.runtime.sendMessage({ type, ...payload }, (response) => {
        if (chrome.runtime.lastError) {
          resolve({ ok: false, error: chrome.runtime.lastError.message } as any);
        } else {
          resolve(response || { ok: false, error: 'no response' });
        }
      });
    } catch (error) {
      resolve({ ok: false, error: String(error) } as any);
    }
  });
}

// --- Typed Handler Registration (for background) ---

export type MessageHandler<T extends MessageType> = (
  data: MessageProtocol[T]['request'],
  sender: chrome.runtime.MessageSender,
) => Promise<MessageProtocol[T]['response']> | MessageProtocol[T]['response'];

/**
 * Register a typed message handler in the background script.
 * Call this once per message type during background initialization.
 */
export function registerHandler<T extends MessageType>(
  type: T,
  handler: MessageHandler<T>,
): void {
  // Handlers are stored in a global registry that the single onMessage
  // listener dispatches to. This avoids multiple addListener calls.
  const registry = (globalThis as any).__pgHandlers as Map<string, MessageHandler<any>>;
  if (!registry) {
    throw new Error('Message handler registry not initialized. Call initBackgroundMessaging() first.');
  }
  registry.set(type, handler);
}

/**
 * Initialize the background messaging dispatcher.
 * Must be called once at the top of background.ts before registering handlers.
 */
export function initBackgroundMessaging(): void {
  const registry = new Map<string, MessageHandler<any>>();
  (globalThis as any).__pgHandlers = registry;

  chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {
    if (!message || !message.type) return false;
    // Offscreen AI messages are handled separately
    if (String(message.type).startsWith('PG_AI_')) return false;

    const handler = registry.get(message.type);
    if (!handler) return false;

    // Extract data by removing the 'type' field
    const { type: _, ...data } = message;

    handler(data, sender)
      .then(sendResponse)
      .catch((error: unknown) => sendResponse({ ok: false, error: String((error as Error)?.message || error) }));

    return true; // Keep channel open for async response
  });
}

// --- Tab Messaging (background → content script) ---

/**
 * Send a typed message to a specific tab's content script.
 * Used by context menu handlers and popup actions.
 */
export async function sendToTab<T extends MessageType>(
  tabId: number,
  type: T,
  ...args: MessageProtocol[T]['request'] extends undefined
    ? []
    : [MessageProtocol[T]['request']]
): Promise<MessageProtocol[T]['response']> {
  const payload = args.length > 0 ? args[0] : undefined;
  return new Promise((resolve) => {
    try {
      chrome.tabs.sendMessage(tabId, { type, ...payload }, (response) => {
        if (chrome.runtime.lastError) {
          resolve({ ok: false, error: chrome.runtime.lastError.message } as any);
        } else {
          resolve(response || { ok: false, error: 'no response' });
        }
      });
    } catch (error) {
      resolve({ ok: false, error: String(error) } as any);
    }
  });
}
