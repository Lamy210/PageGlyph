/**
 * Tests for the legacy shared.js createTranslationContext.
 * Uses node:test with ESM imports (package.json has "type": "module").
 */
import { describe, it } from 'node:test';
import assert from 'node:assert/strict';
import '../lib/shared.js';

const S = globalThis.PageGlyphShared;

function makeSettings(overrides) {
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

describe('createTranslationContext (legacy shared.js)', () => {
  it('creates a valid context', () => {
    const settings = makeSettings();
    const ctx = S.createTranslationContext(settings);
    assert.equal(ctx.invalidated, false);
    assert.equal(ctx.isValid(settings), true);
    assert.equal(typeof ctx.generation, 'number');
  });

  it('increments generation counter', () => {
    const ctx1 = S.createTranslationContext(makeSettings());
    const ctx2 = S.createTranslationContext(makeSettings());
    assert.ok(ctx2.generation > ctx1.generation);
  });

  it('invalidate makes context invalid', () => {
    const ctx = S.createTranslationContext(makeSettings());
    ctx.invalidate();
    assert.equal(ctx.invalidated, true);
    assert.equal(ctx.isValid(), false);
  });

  it('detects settings mismatch', () => {
    const settings = makeSettings({ targetLang: 'en' });
    const ctx = S.createTranslationContext(settings);
    const changed = makeSettings({ targetLang: 'ja' });
    assert.equal(ctx.isValid(changed), false);
  });

  it('accepts matching settings', () => {
    const settings = makeSettings({ sourceLang: 'ja', targetLang: 'en' });
    const ctx = S.createTranslationContext(settings);
    const same = makeSettings({ sourceLang: 'ja', targetLang: 'en' });
    assert.equal(ctx.isValid(same), true);
  });

  it('snapshot is frozen', () => {
    const ctx = S.createTranslationContext(makeSettings());
    assert.ok(Object.isFrozen(ctx.snapshot));
  });

  it('simulates stale response discard after disable', () => {
    const settings = makeSettings();
    const ctx = S.createTranslationContext(settings);
    assert.equal(ctx.isValid(settings), true);
    // User disables translation
    ctx.invalidate();
    // Late response arrives
    assert.equal(ctx.isValid(settings), false);
  });

  it('simulates stale response after settings change', () => {
    const settings = makeSettings({ targetLang: 'en' });
    const ctx = S.createTranslationContext(settings);
    // User changes language
    const newSettings = makeSettings({ targetLang: 'ko' });
    assert.equal(ctx.isValid(newSettings), false);
  });
});
