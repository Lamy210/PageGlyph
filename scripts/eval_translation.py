#!/usr/bin/env python3
"""Evaluate translation quality on a small, copyright-free dataset.

Usage:
    python scripts/eval_translation.py --provider ollama --model ...
    python scripts/eval_translation.py --dataset fixtures/eval-ja-en.jsonl --limit 20

Reports chrF++ when `sacrebleu` is installed, otherwise a token-F1 fallback.
Results are written as JSON so runs can be compared over time.
"""

from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "server" / "src"))

from pageglyph.config import load_settings  # noqa: E402
from pageglyph.core.types import TranslationRequest  # noqa: E402
from pageglyph.translate import build_translator  # noqa: E402

TOKEN_RE = re.compile(r"[\w']+", re.UNICODE)


def tokens(text: str) -> list[str]:
    return TOKEN_RE.findall(text.lower())


def char_f1(prediction: str, reference: str) -> float:
    pred = [ch for ch in prediction.lower() if not ch.isspace() and ch.isalnum()]
    ref = [ch for ch in reference.lower() if not ch.isspace() and ch.isalnum()]
    if not pred or not ref:
        return 0.0
    remaining = list(ref)
    common = 0
    for char in pred:
        if char in remaining:
            remaining.remove(char)
            common += 1
    precision = common / len(pred)
    recall = common / len(ref)
    if precision + recall == 0:
        return 0.0
    return 2 * precision * recall / (precision + recall)


def token_f1(prediction: str, reference: str) -> float:
    pred = tokens(prediction)
    ref = tokens(reference)
    if not pred or not ref:
        return 0.0
    common = 0
    remaining = list(ref)
    for token in pred:
        if token in remaining:
            remaining.remove(token)
            common += 1
    precision = common / len(pred)
    recall = common / len(ref)
    if precision + recall == 0:
        return 0.0
    return 2 * precision * recall / (precision + recall)


def chrf(predictions: list[str], references: list[str]) -> float:
    try:
        from sacrebleu.metrics import CHRF
    except Exception:
        return 0.0
    metric = CHRF(word_order=2)
    score = metric.corpus_score(predictions, [references])
    return float(score.score)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset", default=str(ROOT / "fixtures" / "eval-ja-en.jsonl"))
    parser.add_argument("--provider", default=None)
    parser.add_argument("--model", default=None)
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--out", default=None)
    args = parser.parse_args()

    settings = load_settings()
    if args.provider:
        settings.translate.provider = args.provider
    if args.model:
        settings.translate.model = args.model
    translator = build_translator(settings.translate)

    rows = []
    for line in Path(args.dataset).read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        item = json.loads(line)
        rows.append(
            {
                "source": item["source"],
                "reference": item["target"],
                "source_lang": item.get("source_lang", "ja"),
                "target_lang": item.get("target_lang", "en"),
            }
        )
    if args.limit:
        rows = rows[: args.limit]
    predictions = []
    started = time.perf_counter()
    for row in rows:
        result = translator.translate(
            TranslationRequest(
                texts=[row["source"]],
                source_lang=row["source_lang"],
                target_lang=row["target_lang"],
            )
        )
        row["prediction"] = result.texts[0]
        row["token_f1"] = round(token_f1(row["prediction"], row["reference"]), 4)
        row["char_f1"] = round(char_f1(row["prediction"], row["reference"]), 4)
        predictions.append(row["prediction"])
    elapsed = time.perf_counter() - started
    references = [row["reference"] for row in rows]
    chrf_score = chrf(predictions, references)
    summary = {
        "date": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "provider": translator.name,
        "model": translator.model,
        "segments": len(rows),
        "token_f1_mean": round(statistics.mean(row["token_f1"] for row in rows), 4),
        "char_f1_mean": round(statistics.mean(row["char_f1"] for row in rows), 4),
        "chrf_pp": round(chrf_score, 2),
        "elapsed_s": round(elapsed, 2),
        "segments_per_second": round(len(rows) / elapsed, 2) if elapsed else 0,
        "rows": rows,
    }
    text = json.dumps(summary, ensure_ascii=False, indent=2)
    print(text)
    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text + "\n", encoding="utf-8")
        print(f"wrote {out}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
