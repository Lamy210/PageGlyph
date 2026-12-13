# 競合・OSS動作分析と改善計画 (2026-12-14)

## 調査範囲・確度

PageGlyph の基準コミット: `737169307b48d0676e4cc99f66f39966b07f9d55`。既存の [OSS統合調査](2026-12-08-oss-integration.md) を置き換えず、差分を整理する。PageGlyph のソースを静的に確認し、競合は公開ドキュメント・README に記載された動作を確認した。競合の実機実行、比較測定、最新コミット単位のコード監査は未実施。性能優位性やライセンス適合を断定しない。

## 競合と採用候補

| 参照 | 公開情報で確認した動作 | 改善候補 |
|---|---|---|
| [ImageTrans](https://www.basiccat.org/imagetrans/), [拡張](https://www.basiccat.org/translate-images-on-webpages-with-extension/) | OCR、文字除去、色・回転・組版、手動編集、ブラウザOCR | API互換の実機契約テスト、領域単位修正 |
| [Immersive Translate](https://immersivetranslate.com/docs/usage/), [画像](https://immersivetranslate.com/ja/docs/features/image/) | 二言語表示、ホバー翻訳、画像のクイック翻訳 | ページの状態に応じた段階処理と復元の信頼性 |
| [Koharu](https://github.com/koharu-rs/koharu) | コマ・文字・吹き出し・擬音の検出、分離された推論モデル | 吹き出し境界、専用OCR、難しい領域のみ再処理 |
| [KOMA Studio](https://github.com/klaus-2/koma-studio) | 工程別編集、比較レビュー、章管理、各種出力 | 非破壊的編集と工程単位再実行 |
| [Libre Manga Translator](https://github.com/Mardhianto/Libre-Manga-Translator) | ブラウザ内検出・OCR・画像修復・翻訳（公開READMEベース） | 既存ブラウザOCR PoCに基づく軽量実行の評価 |
| [manga-image-translator](https://github.com/zyddnys/manga-image-translator), [BallonsTranslator](https://github.com/dmMaze/BallonsTranslator) | 分離された画像翻訳工程、漫画編集 | 検出・認識・マスク・組版の責務分離 |
| [BabelDOC](https://funstory-ai.github.io/BabelDOC/DEVELOPMENT/), [論文](https://aclanthology.org/2026.acl-demo.25/) | PDF中間表現、段落・スタイル・数式の分析と再構築 | デジタルPDFとスキャンPDFの分岐、構造保持 |
| [PaddleOCR](https://github.com/PaddlePaddle/PaddleOCR), [PP-StructureV3](https://github.com/PaddlePaddle/PaddleOCR/blob/main/docs/version3.x/pipeline_usage/PP-StructureV3.en.md) | 文書領域、表、数式の認識 | 既存の罫線表・OCRで処理困難な場合の比較候補 |
| [TWP](https://github.com/FilipePS/Traduzir-paginas-web) | リアルタイムのWebページ翻訳 | 動的DOMの翻訳体験を比較する候補 |

## PageGlyphの現状と静的に確認した問題

- `extension/public/content.js` の translateTextEntries / translateImages は await 後に翻訳世代、DOMの接続状態、元の内容や画像URLの一致を確認せずに適用する経路がある。revertPage は observer を解除するが、すでに開始したPromiseを無効にしない。解除後に古い結果が復活する可能性がある。再現テスト未実施。
- startObserver は characterData:false で、実行中の mutation を破棄する。SPAの同一ノード更新や翻訳中の追加を取りこぼす可能性がある。
- revertPage は画像属性が元々nullの場合に除去しない経路があり、元の状態やサイト側の更新を壊さない条件の検証が必要。
- `core/types.py` は TextLine / TextGroup / PageResult を既に備える。大規模な新IRを直ちに追加せず、既存型に安定ID・由来・版・修正の契約を段階的に追加する。
- `core/pipeline.py` はOCR・グルーピング・文脈付き翻訳・描画・キャッシュを既に分離している。ページ横断の明示的文脈スコープや編集時の無効化を評価する。
- `image/inpaint.py` は適応的dilation、glyph mask、平坦領域のfill、OpenCV inpaintを既に実装。学習モデルは複雑な領域に限定して比較する。
- `pdf/translate.py` は全ページをラスタライズしてJPEGベースのPDFへ再構築する。デジタルPDFのテキスト、ベクトル、リンク、フォーム等を保持することはこの経路では保証されない。既存スキャン経路を壊さず別方式を検討する。

## 順序と検証

1. P0: ブラウザの翻訳世代・ソース同一性・条件付き復元。既存WXT移行と同一作業を二重実装しない。実際に配布されるChrome/Firefox entrypointで検証する。詳細は browser-translation-revision-safety Change。
2. P1: 既存 p1-inference-optimization の未完了項目で吹き出し検出、認識fallback、文脈、画像修復を評価する。既存の合成fixtureと権利確認済み実データを使用し、OCR CER/Recall、領域IoU、読順、翻訳の欠落、画像の非対象領域差分、p50/p95、peak RSSを比較する。
3. P1: 既存のPDF changeを棚卸しし、デジタル/スキャン/混在ページを別評価する。文字選択、検索、ページ寸法、リンク・数式の扱い、画像化への明示的fallbackを検証する。BabelDOCのAGPLコードを移植しない。
4. P1: 既存型を活用した工程単位の編集・再実行、文脈スコープ、glossary版・モデルdigest・設定・入力digestによるキャッシュ無効化を設計する。既存APIとの互換性を保持。
5. P2: ブラウザ内推論、章管理、SDK等はP0/P1の合格後に評価する。

### 採否ゲート

- ベースラインと同じ入力、端末、モデル、キャッシュ条件で比較し、既存品質ゲートを満たす。速度だけで採用しない。
- コード、モデル重み、フォント、データセットを別々にライセンス確認。GPL/AGPLは仕組みの参考に留め、コードをコピーしない。互換性未確認の依存・モデルは追加しない。
- 既定ローカル処理、外部送信の明示的opt-in、既存API互換を維持。
- 生の文書、翻訳内容、認証情報を公開ログ・fixtureに含めない。
- 新規の重複Changeを乱立させない。既存Changeの責務と未消化タスクを先に確認する。

## 未確認事項

競合の内部実装詳細、現行ライセンスの個別確認、同一環境での実測、実ブラウザでの競合条件の再現は未完了。ここでは機能採用・新依存導入・リリース判定を行わない。
