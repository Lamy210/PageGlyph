/**
 * Server health probe with structured response.
 *
 * Used by popup and background to check server availability
 * before attempting translation.
 */

import type { Settings } from './shared';
import { apiFetch, ApiError } from './shared';

export interface HealthStatus {
  ok: boolean;
  version?: string;
  error?: string;
  latencyMs?: number;
}

/**
 * Probe the PageGlyph server health endpoint.
 * Returns structured status without throwing on network errors.
 */
export async function checkHealth(settings: Settings): Promise<HealthStatus> {
  const start = Date.now();
  try {
    const response = await apiFetch(settings, '/api/v1/health');
    const data = await response.json();
    return {
      ok: true,
      version: data.version || data.server_version || undefined,
      latencyMs: Date.now() - start,
    };
  } catch (error) {
    if (error instanceof ApiError) {
      return {
        ok: false,
        error: `Server returned HTTP ${error.status}: ${error.message}`,
        latencyMs: Date.now() - start,
      };
    }
    const message = error instanceof Error ? error.message : String(error);
    // Distinguish network errors from other failures for better UX
    if (
      message.includes('Failed to fetch') ||
      message.includes('NetworkError') ||
      message.includes('ECONNREFUSED') ||
      message.includes('ERR_CONNECTION_REFUSED')
    ) {
      return {
        ok: false,
        error: 'Server unreachable. Is PageGlyph running?',
        latencyMs: Date.now() - start,
      };
    }
    return {
      ok: false,
      error: message,
      latencyMs: Date.now() - start,
    };
  }
}

/**
 * Quick connectivity check with timeout.
 * Faster than full health probe; just verifies TCP reachability.
 */
export async function pingServer(
  settings: Settings,
  timeoutMs = 3000,
): Promise<boolean> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const response = await fetch(`${settings.serverUrl}/api/v1/health`, {
      signal: controller.signal,
      headers: settings.token
        ? { Authorization: `Bearer ${settings.token}` }
        : {},
    });
    return response.ok;
  } catch {
    return false;
  } finally {
    clearTimeout(timer);
  }
}
