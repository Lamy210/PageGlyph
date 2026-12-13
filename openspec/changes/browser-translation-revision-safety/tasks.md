# Tasks

## 1. 現状確認

- [ ] 最新mainとWXT移行中のPRを確認し、配布されるentrypointおよび既存Changeとの重複を確定する。
- [ ] Chromeの遅延モック応答を用いた解除・ソース変更の再現テストを先に追加する。
- [ ] Firefoxの実拡張テスト手段を確認し、未実施の場合は明示的ブロッカーとして記録する。

## 2. 実装

- [ ] 翻訳世代・設定snapshot・対象source identityを全text/image/background/canvas/SVG適用経路へ伝播する。
- [ ] await後とDOM適用直前に世代・接続・source identityを検証する。バッジ、observer、タイマーにも適用する。
- [ ] サイト側のDOM更新を処理中も追跡し、拡張由来のmutationは抑制する。再評価は有界にする。
- [ ] 属性の不在を含む条件付き復元と状態の破棄を実装する。
- [ ] 既存WXT移行と整合させ、旧実装と新実装の保守を二重化しない。

## 3. 検証

- [ ] 遅延応答、解除後再翻訳、設定変更、ノード切断、SPA更新、画像src/srcset変更、canvas更新、SVG変更の回帰テスト。
- [ ] 元の属性不在、サイト側更新、拡張の自己mutationを検証する。
- [ ] 連続スクロールと反復解除でキュー・observer・タイマー・DOM参照の増加が有界であることを確認する。
- [ ] 既存lint、typecheck、unit、build、実ブラウザE2E、OpenSpec strict validateを実行し、実際の終了コードを記録する。
- [ ] 独立レビューで既存契約、セキュリティ、競合条件、配布成果物を確認する。必須ゲート未実施をPASSと扱わない。
