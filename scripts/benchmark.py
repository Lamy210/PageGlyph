#!/usr/bin/env python3
"""Benchmark the local pipeline and write a repeatable report."""

from __future__ import annotations

import argparse
import json
import platform
import resource
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "server" / "src"))

from pageglyph.config import load_settings  # noqa: E402
from pageglyph.core.pipeline import Pipeline  # noqa: E402


def max_rss_mb() -> float:
    usage = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    if sys.platform == "darwin":
        return usage / (1024 * 1024)
    return usage / 1024


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--images", default=str(ROOT / "fixtures"))
    parser.add_argument("--repeat", type=int, default=3)
    parser.add_argument("--warmup", type=int, default=1)
    parser.add_argument("--source", default="ja")
    parser.add_argument("--target", default="en")
    parser.add_argument("--provider", default=None)
    parser.add_argument("--model", default=None)
    parser.add_argument("--no-cache", action="store_true")
    parser.add_argument("--out", default=None)
    args = parser.parse_args()

    settings = load_settings()
    if args.provider:
        settings.translate.provider = args.provider
    if args.model:
        settings.translate.model = args.model
    if args.no_cache:
        settings.cache.enabled = False

    files = sorted(
        p
        for p in Path(args.images).glob("*")
        if p.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}
    )
    if not files:
        print("no images found", file=sys.stderr)
        return 2
    pipeline = Pipeline(settings)
    timings: list[float] = []
    rows: list[dict[str, object]] = []
    for _ in range(args.warmup):
        for file in files:
            pipeline.translate_image(
                file.read_bytes(), source_lang=args.source, target_lang=args.target
            )
    started = time.perf_counter()
    for run in range(args.repeat):
        for file in files:
            t0 = time.perf_counter()
            result = pipeline.translate_image(
                file.read_bytes(), source_lang=args.source, target_lang=args.target
            )
            elapsed = (time.perf_counter() - t0) * 1000
            timings.append(elapsed)
            rows.append(
                {
                    "run": run,
                    "file": file.name,
                    "elapsed_ms": round(elapsed, 1),
                    "groups": len(result.groups),
                    "engine": result.engine,
                    "model": result.model,
                    "bytes": len(result.image),
                    "timings": result.timings,
                }
            )
    total = time.perf_counter() - started
    durations = sorted(timings)
    p50 = statistics.median(durations)
    p95 = durations[min(len(durations) - 1, math_index(0.95, len(durations)))]
    summary = {
        "date": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "platform": platform.platform(),
        "machine": platform.machine(),
        "python": platform.python_version(),
        "provider": pipeline.translator.name,
        "model": pipeline.translator.model,
        "ocr": pipeline.ocr.name,
        "images": len(files),
        "repeat": args.repeat,
        "requests": len(timings),
        "p50_ms": round(p50, 1),
        "p95_ms": round(p95, 1),
        "mean_ms": round(statistics.mean(timings), 1),
        "pages_per_minute": round(len(timings) / total * 60, 1),
        "max_rss_mb": round(max_rss_mb(), 1),
        "cache": pipeline.cache.stats(),
        "results": rows,
    }
    text = json.dumps(summary, ensure_ascii=False, indent=2)
    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text + "\n", encoding="utf-8")
        print(f"wrote {out}")
    print(text)
    return 0


def math_index(quantile: float, length: int) -> int:
    return max(0, min(length - 1, round(quantile * (length - 1))))


if __name__ == "__main__":
    raise SystemExit(main())
