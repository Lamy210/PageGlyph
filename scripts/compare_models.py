#!/usr/bin/env python3
"""Compare local translation models on one image, without writing page data.

All output stays in the path you pass to ``--out`` (or stdout).  OCR is reused
across models when the OCR cache is enabled, so the comparison focuses on MT.

Example:
    python scripts/compare_models.py --image /tmp/page.png \
      --models gemma4:e4b,gemma4:12b --source en --target ja \
      --out /tmp/model-compare.json
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "server" / "src"))

from pageglyph.config import load_settings  # noqa: E402
from pageglyph.core.pipeline import Pipeline  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--image", required=True)
    parser.add_argument("--models", default="gemma4:e4b,gemma4:12b")
    parser.add_argument("--provider", default="ollama")
    parser.add_argument("--source", default="auto")
    parser.add_argument("--target", default="ja")
    parser.add_argument("--context", default="")
    parser.add_argument("--no-cache", action="store_true")
    parser.add_argument("--out", default=None)
    args = parser.parse_args()

    models = [item.strip() for item in args.models.split(",") if item.strip()]
    image = Path(args.image).read_bytes()
    rows = []
    for model in models:
        settings = load_settings()
        settings.translate.provider = args.provider
        settings.translate.model = model
        settings.cache.enabled = not args.no_cache
        pipeline = Pipeline(settings)
        started = time.perf_counter()
        result = pipeline.translate_image(
            image,
            source_lang=args.source,
            target_lang=args.target,
            without_image=True,
            context=args.context,
            no_cache=args.no_cache,
        )
        elapsed = (time.perf_counter() - started) * 1000
        rows.append(
            {
                "model": model,
                "engine": result.engine,
                "elapsed_ms": round(elapsed, 1),
                "timings": result.timings,
                "cached": result.cached,
                "groups": [
                    {
                        "text": group.text,
                        "target": group.target,
                        "geometry": group.rect.to_dict(),
                    }
                    for group in result.groups
                ],
            }
        )
        pipeline.close()
    payload = {
        "date": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "source": args.source,
        "target": args.target,
        "context": args.context,
        "models": rows,
    }
    text = json.dumps(payload, ensure_ascii=False, indent=2)
    print(text)
    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text + "\n", encoding="utf-8")
        print(f"wrote {out}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
