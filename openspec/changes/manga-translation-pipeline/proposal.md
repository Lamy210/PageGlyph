# Proposal: Manga Translation Pipeline

## Summary
漫画翻訳に特化した統合パイプラインの実装。吹き出し単位の文字認識・翻訳・組版、コマ単位の文脈理解、ページ・章を横断した文脈管理を実現する。

## Motivation
- 既存のOCR・翻訳はページ単位のバッチ処理で、漫画特有の「吹き出し→セリフ→擬音」の構造を扱えない
- 登場人物名・固有名詞・口調の一貫性が翻訳メモリなしでは維持できない
- CBZ/ZIP一括処理や原文比較表示など、漫画翻訳ワークフローに必要な機能が不足

## Scope
### P0: Core Pipeline
- 吹き出し検出 + OCR + 翻訳 + 画像修復の連結
- セリフ/擬音/ナレーションの分類
- 用語集・翻訳メモリの統合
- OCR結果・翻訳結果の手動編集API

### P1: Context & Batch
- コマ単位の文脈理解（前後コマ参照）
- ページ・章横断の登場人物トラッキング
- CBZ/ZIP/画像フォルダの一括処理
- 原文と翻訳結果の比較表示

### P2: Advanced
- 領域単位の再翻訳・再描画
- 縦書き組版の改善
- 低解像度・装飾文字への対応

## Dependencies
- pgv2-foundation-correctness (OCR基盤)
- p1-inference-optimization (推論最適化)
- competitor-analysis-parity (競合調査結果)

## Risks
- 吹き出し検出精度が翻訳品質に直結 → 複数OSS(KOMA/manga-image-translator)の評価が必要
- 文脈管理のメモリ消費増大 → チャンク単位処理で制御
