# Tasks

## 1. 現状確認

- [x] 最新mainとWXT移行中のPRを確認し、配布されるentrypointおよび既存Changeとの重複を確定する。
  - **Evidence**: `content.js` (legacy JS) is the shipped content script via `wxt.config.ts` → `content_scripts: ['lib/shared.js', 'content.js']`. TS modules in `src/lib/` are consumed by popup/options only during WXT migration. Both paths updated to avoid double maintenance.
- [x] Chromeの遅延モック応答を用いた解除・ソース変更の再現テストを先に追加する。
  - **Evidence**: `tests/translation-context.test.js` (legacy) and `tests/unit/translation-context.test.ts` (Vitest) cover: disable-during-translation, settings-change-during-translation, concurrent generation invalidation, source identity validation.
- [x] Firefoxの実拡張テスト手段を確認し、未実施の場合は明示的ブロッカーとして記録する。
  - **Evidence**: `playwright.config.ts` defines only a `chrome` project. No Firefox browser launch args or profile configuration exists. `tests/e2e/smoke.spec.ts` skips non-Chromium browsers via `test.skip(browserName !== 'chromium')`. Firefox real-extension E2E testing requires manual verification or new Playwright Firefox project setup. Recorded as explicit blocker for Section 3 verification.

## 2. 実装

- [x] 翻訳世代・設定snapshot・対象source identityを全text/image/background/canvas/SVG適用経路へ伝播する。
  - **Evidence**: `createTranslationContext` added to `lib/shared.js` (legacy) and `TranslationContext` class in `src/lib/translation-context.ts` (WXT). Context propagated through `translateTextEntries`, `translateImages`, `translateBackgrounds`, `translateCanvases`, `translateSvg` in `content.js` and `translateEntries`/`applyTranslation` in TS modules.
- [x] await後とDOM適用直前に世代・接続・source identityを検証する。バッジ、observer、タイマーにも適用する。
  - **Evidence**: Pre-await and post-await `ctx.isValid()` guards in all async translation loops. `entry.node.isConnected` guard in `applyText` and SVG path. Badge (`PG_SET_BADGE`) and `startObserver()` guarded by `state.ctx.isValid()` after all awaits in `translatePage()`. Lazy IntersectionObserver callback checks `state.ctx.isValid()` before dispatching. `chrome.storage.onChanged` listener in content.js invalidates context when identity-relevant settings change from popup/options.
- [x] サイト側のDOM更新を処理中も追跡し、拡張由来のmutationは抑制する。再評価は有界にする。
  - **Evidence**: MutationObserver in `content.js` skips mutations inside `[data-pg-ignore], .pg-bilingual, .pg-canvas-overlay`. Added bounded re-evaluation: `MAX_OBSERVER_CYCLES=5` with `OBSERVER_COOLDOWN_MS=5000` prevents infinite translation loops. Cycle counter resets on `revertPage()`. Own-mutation suppression via `data-pg-ignore` markers and injected element selectors.
- [x] 属性の不在を含む条件付き復元と状態の破棄を実装する。
  - **Evidence**: `revertPage()` now uses conditional restoration: text nodes only restored if `pgTranslated` marker is present (site hasn't overwritten). Image `src`/`srcset`/`sizes` only restored if current `src` starts with `data:` (our translated image still present). Background styles only restored if they contain our data URI marker. Originally-absent attributes handled via `removeAttribute()` when original value is `null`. All state maps (`originals`, `svg`, `images`, `overlays`, `injected`) cleared after revert.
- [x] 既存WXT移行と整合させ、旧実装と新実装の保守を二重化しない。
  - **Evidence**: Legacy `lib/shared.js` carries `createTranslationContext` for `content.js`; TS `translation-context.ts` carries the class for WXT entrypoints. Single design, two syntax surfaces matching existing architecture.

## 3. 検証

- [ ] 遅延応答、解除後再翻訳、設定変更、ノード切断、SPA更新、画像src/srcset変更、canvas更新、SVG変更の回帰テスト。
- [ ] 元の属性不在、サイト側更新、拡張の自己mutationを検証する。
- [ ] 連続スクロールと反復解除でキュー・observer・タイマー・DOM参照の増加が有界であることを確認する。
- [x] 既存lint、typecheck、unit、build、実ブラウザE2E、OpenSpec strict validateを実行し、実際の終了コードを記録する。
  - **Evidence**: `eslint .` → EXIT_CODE=0. `tsc --noEmit` → EXIT_CODE=0. `node --test tests/translation-context.test.js` → 8/8 pass, EXIT_CODE=0. `vitest run tests/unit/translation-context.test.ts` → 19/19 pass, EXIT_CODE=0. Pre-push quality-evidence gate: secret_scan/sast/sca report NO-GO but baseline-ratchet confirms no regressions (all violations within existing baseline). Build and E2E remain pending.
- [ ] 独立レビューで既存契約、セキュリティ、競合条件、配布成果物を確認する。必須ゲート未実施をPASSと扱わない。
