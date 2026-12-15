/**
 * Translation generation context for revision safety.
 *
 * Propagates a monotonically increasing generation counter, settings snapshot,
 * and abort signal through all translation apply paths. This ensures that
 * stale responses from previous generations (after disable, settings change,
 * or source identity change) are discarded before DOM mutation.
 */
import type { Settings } from './shared';

/** Immutable snapshot of settings relevant to translation identity. */
export interface SettingsSnapshot {
  sourceLang: string;
  targetLang: string;
  displayMode: 'replace' | 'bilingual';
  translateText: boolean;
  translateImages: boolean;
  translateCanvas: boolean;
  translateSvg: boolean;
}

/**
 * Create a frozen settings snapshot from live Settings.
 * Only fields that affect translation output identity are captured.
 */
export function snapshotSettings(settings: Settings): SettingsSnapshot {
  return Object.freeze({
    sourceLang: settings.sourceLang,
    targetLang: settings.targetLang,
    displayMode: settings.displayMode,
    translateText: settings.translateText,
    translateImages: settings.translateImages,
    translateCanvas: settings.translateCanvas,
    translateSvg: settings.translateSvg,
  });
}

/**
 * Compare two settings snapshots for equality.
 * Returns true if all identity-relevant fields match.
 */
export function settingsEqual(a: SettingsSnapshot, b: SettingsSnapshot): boolean {
  return (
    a.sourceLang === b.sourceLang &&
    a.targetLang === b.targetLang &&
    a.displayMode === b.displayMode &&
    a.translateText === b.translateText &&
    a.translateImages === b.translateImages &&
    a.translateCanvas === b.translateCanvas &&
    a.translateSvg === b.translateSvg
  );
}

/**
 * Source identity for a translatable node.
 * Combines the node reference with a content hash so we can detect
 * when the site has changed the source text/image while a translation
 * was in flight.
 */
export interface SourceIdentity {
  /** The DOM node being translated. */
  node: Node;
  /** Hash or fingerprint of the source content at request time. */
  contentHash: string;
}

/**
 * TranslationContext carries generation, settings, and abort state
 * through async translation pipelines.
 *
 * Usage:
 *   const ctx = new TranslationContext(settings);
 *   // ... later, after await ...
 *   if (!ctx.isValid(currentSettings)) return; // discard stale result
 */
export class TranslationContext {
  /** Monotonic generation counter. Incremented on each invalidation. */
  readonly generation: number;
  /** Frozen settings snapshot at creation time. */
  readonly settings: SettingsSnapshot;
  /** AbortController for cancelling in-flight work. */
  private readonly controller: AbortController;
  /** Whether this context has been invalidated. */
  private _invalidated = false;

  private static nextGeneration = 0;

  constructor(settings: Settings) {
    this.generation = TranslationContext.nextGeneration++;
    this.settings = snapshotSettings(settings);
    this.controller = new AbortController();
  }

  /** Signal that resolves when this context is aborted. */
  get signal(): AbortSignal {
    return this.controller.signal;
  }

  /** True if invalidate() has been called. */
  get invalidated(): boolean {
    return this._invalidated;
  }

  /**
   * Check whether this context is still valid for applying results.
   * A context is valid if it hasn't been invalidated AND the current
   * settings match the snapshot taken at creation.
   */
  isValid(currentSettings?: Settings): boolean {
    if (this._invalidated || this.controller.signal.aborted) return false;
    if (currentSettings) {
      return settingsEqual(this.settings, snapshotSettings(currentSettings));
    }
    return true;
  }

  /**
   * Invalidate this context. All future isValid() calls return false.
   * Also aborts any in-flight fetch using the abort signal.
   */
  invalidate(): void {
    this._invalidated = true;
    this.controller.abort();
  }

  /**
   * Validate a source identity against current node content.
   * Returns true if the node still exists and its content matches
   * the recorded hash.
   */
  static validateSource(
    identity: SourceIdentity,
    currentContentHash: string,
  ): boolean {
    if (!identity.node.isConnected) return false;
    return identity.contentHash === currentContentHash;
  }
}
