// @vitest-environment jsdom
/**
 * Unit tests for TranslationContext generation safety.
 *
 * Verifies that:
 * 1. Contexts are invalidated correctly
 * 2. Settings snapshots detect mismatches
 * 3. Stale responses are discarded after invalidation
 */
import { describe, it, expect } from 'vitest';
import {
  TranslationContext,
  snapshotSettings,
  settingsEqual,
  type SettingsSnapshot,
} from '../../src/lib/translation-context';
import type { Settings } from '../../src/lib/shared';

function makeSettings(overrides?: Partial<Settings>): Settings {
  return {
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
    ...overrides,
  };
}

describe('snapshotSettings', () => {
  it('captures only identity-relevant fields', () => {
    const settings = makeSettings({ sourceLang: 'ja', targetLang: 'en' });
    const snap = snapshotSettings(settings);
    expect(snap.sourceLang).toBe('ja');
    expect(snap.targetLang).toBe('en');
    expect(snap.displayMode).toBe('replace');
    // Should not include non-identity fields
    expect((snap as Record<string, unknown>).serverUrl).toBeUndefined();
    expect((snap as Record<string, unknown>).token).toBeUndefined();
  });

  it('produces frozen objects', () => {
    const snap = snapshotSettings(makeSettings());
    expect(Object.isFrozen(snap)).toBe(true);
  });
});

describe('settingsEqual', () => {
  it('returns true for identical snapshots', () => {
    const a = snapshotSettings(makeSettings());
    const b = snapshotSettings(makeSettings());
    expect(settingsEqual(a, b)).toBe(true);
  });

  it('detects sourceLang mismatch', () => {
    const a = snapshotSettings(makeSettings({ sourceLang: 'ja' }));
    const b = snapshotSettings(makeSettings({ sourceLang: 'en' }));
    expect(settingsEqual(a, b)).toBe(false);
  });

  it('detects targetLang mismatch', () => {
    const a = snapshotSettings(makeSettings({ targetLang: 'en' }));
    const b = snapshotSettings(makeSettings({ targetLang: 'ja' }));
    expect(settingsEqual(a, b)).toBe(false);
  });

  it('detects displayMode mismatch', () => {
    const a = snapshotSettings(makeSettings({ displayMode: 'replace' }));
    const b = snapshotSettings(makeSettings({ displayMode: 'bilingual' }));
    expect(settingsEqual(a, b)).toBe(false);
  });

  it('detects translateText toggle mismatch', () => {
    const a = snapshotSettings(makeSettings({ translateText: true }));
    const b = snapshotSettings(makeSettings({ translateText: false }));
    expect(settingsEqual(a, b)).toBe(false);
  });
});

describe('TranslationContext', () => {
  it('assigns monotonically increasing generations', () => {
    const ctx1 = new TranslationContext(makeSettings());
    const ctx2 = new TranslationContext(makeSettings());
    expect(ctx2.generation).toBeGreaterThan(ctx1.generation);
  });

  it('is valid immediately after creation', () => {
    const ctx = new TranslationContext(makeSettings());
    expect(ctx.isValid()).toBe(true);
    expect(ctx.invalidated).toBe(false);
  });

  it('becomes invalid after invalidate()', () => {
    const ctx = new TranslationContext(makeSettings());
    ctx.invalidate();
    expect(ctx.isValid()).toBe(false);
    expect(ctx.invalidated).toBe(true);
  });

  it('aborts signal on invalidate()', () => {
    const ctx = new TranslationContext(makeSettings());
    expect(ctx.signal.aborted).toBe(false);
    ctx.invalidate();
    expect(ctx.signal.aborted).toBe(true);
  });

  it('isValid detects settings mismatch', () => {
    const settings = makeSettings({ targetLang: 'en' });
    const ctx = new TranslationContext(settings);
    expect(ctx.isValid(settings)).toBe(true);

    const changedSettings = makeSettings({ targetLang: 'ja' });
    expect(ctx.isValid(changedSettings)).toBe(false);
  });

  it('isValid returns false after invalidation even with matching settings', () => {
    const settings = makeSettings();
    const ctx = new TranslationContext(settings);
    ctx.invalidate();
    expect(ctx.isValid(settings)).toBe(false);
  });
});

describe('TranslationContext.validateSource', () => {
  it('validates matching content hash', () => {
    const node = document.createTextNode('hello');
    document.body.appendChild(node);
    const identity = { node, contentHash: 'abc123' };
    expect(TranslationContext.validateSource(identity, 'abc123')).toBe(true);
    document.body.removeChild(node);
  });

  it('rejects mismatched content hash', () => {
    const node = document.createTextNode('hello');
    document.body.appendChild(node);
    const identity = { node, contentHash: 'abc123' };
    expect(TranslationContext.validateSource(identity, 'different')).toBe(false);
    document.body.removeChild(node);
  });

  it('rejects disconnected nodes', () => {
    const node = document.createTextNode('hello');
    // Not appended to document
    const identity = { node, contentHash: 'abc123' };
    expect(TranslationContext.validateSource(identity, 'abc123')).toBe(false);
  });
});

describe('Stale response discard (integration)', () => {
  it('simulates disable-during-translation scenario', async () => {
    const settings = makeSettings();
    const ctx = new TranslationContext(settings);

    // Simulate: translation starts, context is valid
    expect(ctx.isValid(settings)).toBe(true);

    // Simulate: user disables translation mid-flight
    ctx.invalidate();

    // Simulate: API response arrives after disable
    expect(ctx.isValid(settings)).toBe(false);
  });

  it('simulates settings-change-during-translation scenario', async () => {
    const settings = makeSettings({ targetLang: 'en' });
    const ctx = new TranslationContext(settings);

    // Simulate: user changes target language mid-flight
    const newSettings = makeSettings({ targetLang: 'ja' });

    // Old context should detect mismatch
    expect(ctx.isValid(newSettings)).toBe(false);
  });

  it('simulates multiple concurrent generations', () => {
    const settings = makeSettings();
    const ctx1 = new TranslationContext(settings);
    const ctx2 = new TranslationContext(settings);
    const ctx3 = new TranslationContext(settings);

    // Only latest should be considered current
    // Invalidate older ones
    ctx1.invalidate();
    ctx2.invalidate();

    expect(ctx1.isValid()).toBe(false);
    expect(ctx2.isValid()).toBe(false);
    expect(ctx3.isValid()).toBe(true);
  });
});
