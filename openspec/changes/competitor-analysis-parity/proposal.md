# Proposal: Competitor Analysis & Feature Parity

## Why

PageGlyphの翻訳品質・性能を向上させるには、既存の競合製品やOSSの実装方式を深く理解し、再利用可能な設計・アルゴリズムを特定する必要がある。表面的な機能比較ではなく、実装レベルでの差分分析が不可欠である。

## Summary
Immersive Translate, Torii, Koharu, BabelDOC等の競合製品・OSSについて、実際の動作・アーキテクチャ・アルゴリズム・使用モデルを調査し、PageGlyphとの機能・性能差分を整理する。

## Motivation
- 表面的な機能比較ではなく、実装方式・性能特性・ライセンスまで含めた深い分析が必要
- 既存OSSで再利用可能なコード・設計・アルゴリズムを特定し、独自実装を最小化する
- 調査結果を他のOpenSpec Change(manga-translation, browser-extension等)の入力とする

## Scope
- 15+競合製品の動作分析・ソースコード確認
- 機能比較マトリクス作成
- ライセンス評価（Apache-2.0との整合性）
- 再利用可能コンポーネントの特定
- PageGlyphへの取り込み優先順位付け

## Out of Scope
- 商用サービスの内部実装の推測（公開仕様のみ）
- GPL/AGPLコードの無条件移植
