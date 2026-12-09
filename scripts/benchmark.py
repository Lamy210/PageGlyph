#!/usr/bin/env python3
"""Benchmark the local pipeline and write a reproducible condition record.

Every report records the git revision, model identity, image digests, runtime
versions, cache state and warm-up/repeat counts, so a result can be reproduced
and compared instead of being an unexplained number.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import resource
import statistics
import subprocess
import sys
import time
from importlib.metadata import PackageNotFoundError
from importlib.metadata import version as package_version
from pathlib import Path
from urllib.parse import urlparse
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "server" / "src"))

from PIL import Image  # noqa: E402

from pageglyph import __version__  # noqa: E402
from pageglyph.config import load_settings  # noqa: E402
from pageglyph.core.pipeline import Pipeline  # noqa: E402


def max_rss_mb() -> float:
    usage = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    if sys.platform == "darwin":
        return usage / (1024 * 1024)
    return usage / 1024


def rss_mb() -> float:
    """Current resident set size, without adding a dependency."""
    try:
        with open("/proc/self/statm", encoding="ascii") as handle:
            pages = int(handle.read().split()[1])
        return pages * os.sysconf("SC_PAGE_SIZE") / (1024 * 1024)
    except OSError:
        pass
    try:
        output = subprocess.check_output(
            ["ps", "-o", "rss=", "-p", str(os.getpid())],
            text=True,
            stderr=subprocess.DEVNULL,
        )
        return float(output.strip()) / 1024
    except Exception:
        return max_rss_mb()


def stage_progress() -> tuple[dict[str, dict[str, float]], object]:
    """Return a progress callback that records per-stage elapsed time and RSS."""
    state: dict[str, object] = {"stage": "", "started": 0.0, "start_mb": 0.0}
    data: dict[str, dict[str, float]] = {}

    def callback(stage: str, done: int = 0, total: int = 1) -> None:
        del done, total
        now = time.monotonic()
        current_mb = rss_mb()
        previous = str(state["stage"])
        if previous and stage != previous:
            started = float(state["started"])
            start_mb = float(state["start_mb"])
            data[previous] = {
                "ms": round((now - started) * 1000, 1),
                "start_mb": round(start_mb, 1),
                "end_mb": round(current_mb, 1),
                "delta_mb": round(current_mb - start_mb, 1),
            }
        if stage != previous:
            state["stage"] = stage
            state["started"] = now
            state["start_mb"] = current_mb

    return data, callback


def package(name: str) -> str:
    try:
        return package_version(name)
    except PackageNotFoundError:
        return ""


def git_sha() -> str:
    try:
        return subprocess.check_output(
            ["git", "-C", str(ROOT), "rev-parse", "HEAD"],
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
    except Exception:
        return ""


def image_record(path: Path) -> dict[str, object]:
    data = path.read_bytes()
    with Image.open(path) as image:
        width, height = image.size
    return {
        "name": path.name,
        "bytes": len(data),
        "width": width,
        "height": height,
        "sha256": hashlib.sha256(data).hexdigest(),
    }


def ollama_digest(settings: object, provider: str, model: str) -> str:
    """Best-effort local Ollama manifest digest; never contacts the internet."""
    if provider != "ollama" or not model:
        return ""
    base = getattr(getattr(settings, "translate", None), "base_url", "") or ""
    root = "http://127.0.0.1:11434"
    if base:
        parsed = urlparse(base)
        if parsed.scheme and parsed.netloc:
            root = f"{parsed.scheme}://{parsed.netloc}"
    try:
        with urlopen(root.rstrip("/") + "/api/tags", timeout=2) as response:
            payload = json.load(response)
        for item in payload.get("models", []):
            if model in {item.get("name"), item.get("model")}:
                return str(item.get("digest") or "")
    except Exception:
        return ""
    return ""


def summarize(values: list[float]) -> dict[str, float]:
    if not values:
        return {}
    ordered = sorted(values)
    return {
        "p50_ms": round(statistics.median(ordered), 1),
        "p95_ms": round(ordered[math_index(0.95, len(ordered))], 1),
        "mean_ms": round(statistics.mean(ordered), 1),
        "max_ms": round(ordered[-1], 1),
    }


def math_index(quantile: float, length: int) -> int:
    return max(0, min(length - 1, round(quantile * (length - 1))))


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
    translator = pipeline.translator
    images = [image_record(path) for path in files]
    cache_before = pipeline.cache.stats()

    for _ in range(args.warmup):
        for file in files:
            pipeline.translate_image(
                file.read_bytes(), source_lang=args.source, target_lang=args.target
            )

    timings: list[float] = []
    stage_values: dict[str, list[float]] = {"ocr": [], "translate": [], "render": []}
    stage_memory: dict[str, list[float]] = {"ocr": [], "translate": [], "render": []}
    rows: list[dict[str, object]] = []
    failures: list[dict[str, object]] = []
    started = time.perf_counter()
    for run in range(args.repeat):
        for file in files:
            memory, progress = stage_progress()
            t0 = time.perf_counter()
            try:
                result = pipeline.translate_image(
                    file.read_bytes(),
                    source_lang=args.source,
                    target_lang=args.target,
                    progress=progress,
                )
            except Exception as exc:
                failures.append({"run": run, "file": file.name, "error": str(exc)})
                continue
            elapsed = (time.perf_counter() - t0) * 1000
            timings.append(elapsed)
            for stage in stage_values:
                value = result.timings.get(f"{stage}_ms")
                if value is not None:
                    stage_values[stage].append(float(value))
                sample = memory.get(stage)
                if sample is not None:
                    stage_memory[stage].append(sample["delta_mb"])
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
                    "memory": memory,
                }
            )
    total = time.perf_counter() - started

    condition = {
        "git_sha": git_sha(),
        "pageglyph_version": __version__,
        "platform": platform.platform(),
        "machine": platform.machine(),
        "python": platform.python_version(),
        "cpu_count": os.cpu_count(),
        "source": args.source,
        "target": args.target,
        "provider": translator.name,
        "model": translator.model,
        "model_digest": ollama_digest(settings, translator.name, translator.model),
        "prompt_profile": getattr(translator, "prompt_profile", ""),
        "ocr_engine": pipeline.ocr.name,
        "ocr_identity": pipeline.ocr.cache_identity,
        "cache_enabled": pipeline.cache.enabled,
        "cache_mode": "cold" if args.no_cache else "warm",
        "warmup": args.warmup,
        "repeat": args.repeat,
        "images": images,
        "runtime": {
            "rapidocr": package("rapidocr"),
            "onnxruntime": package("onnxruntime"),
            "pillow": package("pillow"),
            "numpy": package("numpy"),
            "opencv": package("opencv-python-headless"),
            "pypdfium2": package("pypdfium2"),
        },
    }
    durations = sorted(timings)
    summary = {
        "date": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "condition": condition,
        "provider": translator.name,
        "model": translator.model,
        "ocr": pipeline.ocr.name,
        "images": len(files),
        "repeat": args.repeat,
        "requests": len(timings),
        "errors": len(failures),
        "p50_ms": round(statistics.median(durations), 1) if durations else 0.0,
        "p95_ms": round(durations[math_index(0.95, len(durations))], 1) if durations else 0.0,
        "mean_ms": round(statistics.mean(durations), 1) if durations else 0.0,
        "pages_per_minute": round(len(timings) / total * 60, 1) if total else 0.0,
        "max_rss_mb": round(max_rss_mb(), 1),
        "stages": {stage: summarize(values) for stage, values in stage_values.items()},
        "memory": {
            "peak_rss_mb": round(max_rss_mb(), 1),
            "stages": {
                stage: {
                    "mean_delta_mb": round(statistics.mean(values), 1),
                    "max_delta_mb": round(max(values), 1),
                }
                for stage, values in stage_memory.items()
                if values
            },
        },
        "cache": {"before": cache_before, "after": pipeline.cache.stats()},
        "results": rows,
        "failures": failures,
    }
    text = json.dumps(summary, ensure_ascii=False, indent=2)
    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text + "\n", encoding="utf-8")
        print(f"wrote {out}")
    print(text)
    return 0 if timings else 2


if __name__ == "__main__":
    raise SystemExit(main())
