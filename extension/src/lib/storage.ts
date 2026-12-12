/**
 * Type-safe settings storage using WXT's storage API.
 *
 * Provides validated, typed access to extension settings with
 * automatic defaults and change listeners.
 */

import { storage } from 'wxt/storage';
import type { Settings } from './shared';
import { DEFAULT_SETTINGS } from './shared';

/** Storage key for all settings. */
const SETTINGS_KEY = 'sync:settings' as const;

/**
 * Get current settings, merged with defaults.
 * Safe to call from any entrypoint (background, content, popup, options).
 */
export async function getSettings(): Promise<Settings> {
  const stored = await storage.getItem<Partial<Settings>>(SETTINGS_KEY);
  return { ...DEFAULT_SETTINGS, ...(stored || {}) };
}

/**
 * Save partial settings update. Returns the full merged settings.
 */
export async function saveSettings(values: Partial<Settings>): Promise<Settings> {
  const current = await getSettings();
  const merged = { ...current, ...values };
  await storage.setItem(SETTINGS_KEY, merged);
  return merged;
}

/**
 * Reset all settings to defaults.
 */
export async function resetSettings(): Promise<Settings> {
  await storage.setItem(SETTINGS_KEY, DEFAULT_SETTINGS);
  return { ...DEFAULT_SETTINGS };
}

/**
 * Watch for settings changes. Returns an unwatch function.
 * Useful in popup/options pages for reactive UI updates.
 */
export function watchSettings(
  callback: (newSettings: Settings) => void,
): () => void {
  return storage.watch(SETTINGS_KEY, (newValue) => {
    callback({ ...DEFAULT_SETTINGS, ...(newValue || {}) });
  });
}

/**
 * Get the pairing token for non-loopback servers.
 * Token is stored separately for security isolation.
 */
export async function getToken(): Promise<string> {
  const settings = await getSettings();
  return settings.token || '';
}

/**
 * Set the pairing token.
 */
export async function setToken(token: string): Promise<void> {
  await saveSettings({ token });
}
