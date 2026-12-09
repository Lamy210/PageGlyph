"""Command-line interface."""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path
from typing import Any

from pageglyph import __version__
from pageglyph.config import Settings, load_settings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="pageglyph",
        description="Local-first translation for images, pages and scanned PDFs.",
    )
    parser.add_argument("--version", action="version", version=f"PageGlyph {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    serve = sub.add_parser("serve", help="start the local API server and workbench")
    serve.add_argument("--host", default=None)
    serve.add_argument("--port", type=int, default=None)
    serve.add_argument("--config", default=None)
    serve.add_argument(
        "--public", action="store_true", help="bind publicly (requires an API token)"
    )

    translate = sub.add_parser("translate", help="translate image files")
    translate.add_argument("files", nargs="+")
    translate.add_argument("-s", "--source", default="auto")
    translate.add_argument("-t", "--target", default="en")
    translate.add_argument("-o", "--output", default=None, help="output directory")
    translate.add_argument("--config", default=None)
    translate.add_argument("--json", action="store_true", help="print boxes as JSON")

    ocr = sub.add_parser("ocr", help="recognise text without translating")
    ocr.add_argument("file")
    ocr.add_argument("-s", "--source", default="auto")
    ocr.add_argument("--config", default=None)
    ocr.add_argument("--json", action="store_true")

    pdf = sub.add_parser("pdf", help="translate a scanned PDF")
    pdf.add_argument("file")
    pdf.add_argument("-o", "--output", default=None)
    pdf.add_argument("-s", "--source", default="auto")
    pdf.add_argument("-t", "--target", default="en")
    pdf.add_argument("--config", default=None)

    models = sub.add_parser("models", help="list or install recommended local models")
    models.add_argument("action", nargs="?", default="list", choices=["list", "install"])
    models.add_argument("alias", nargs="?")
    models.add_argument("--backend", choices=["ollama", "mlx"], default=None)
    models.add_argument(
        "--accept-licence",
        action="store_true",
        help="allow installing a gated, non-Apache-2.0 model after accepting its terms",
    )

    sub.add_parser("doctor", help="check local OCR/translation backends")
    sub.add_parser("config", help="print the effective configuration (secrets redacted)")

    args = parser.parse_args(argv)
    if args.command == "serve":
        return _serve(args)
    if args.command == "translate":
        return _translate(args)
    if args.command == "ocr":
        return _ocr(args)
    if args.command == "pdf":
        return _translate_pdf_cmd(args)
    if args.command == "models":
        return _models(args)
    if args.command == "doctor":
        return _doctor()
    if args.command == "config":
        return _print_config()
    return 2


def _settings(args) -> Settings:
    overrides = {}
    if getattr(args, "host", None):
        overrides["server"] = {"host": args.host}
    if getattr(args, "port", None):
        overrides.setdefault("server", {})["port"] = args.port
    if getattr(args, "public", False):
        overrides.setdefault("server", {})["public"] = True
    return load_settings(getattr(args, "config", None), overrides=overrides or None)


def _serve(args) -> int:
    import uvicorn

    from pageglyph.app import create_app

    settings = _settings(args)
    if settings.server.public and not settings.server.api_token:
        print("error: --public requires server.api_token", file=sys.stderr)
        return 2
    app = create_app(settings)
    uvicorn.run(
        app,
        host=settings.server.host,
        port=settings.server.port,
        log_level=settings.observability.log_level.lower(),
        access_log=settings.server.access_log,
        ssl_certfile=settings.server.tls_cert or None,
        ssl_keyfile=settings.server.tls_key or None,
    )
    return 0


def _pipeline(settings: Settings) -> Any:
    from pageglyph.core.pipeline import Pipeline

    return Pipeline(settings)


def _translate(args) -> int:
    settings = _settings(args)
    pipeline = _pipeline(settings)
    output_dir = Path(args.output) if args.output else None
    if output_dir:
        output_dir.mkdir(parents=True, exist_ok=True)
    failures = 0
    for name in args.files:
        path = Path(name)
        try:
            result = pipeline.translate_image(
                path.read_bytes(), source_lang=args.source, target_lang=args.target
            )
            if output_dir:
                extension = "jpg" if result.media_type == "image/jpeg" else "png"
                out = output_dir / f"{path.stem}.{extension}"
                out.write_bytes(result.image)
                print(f"{path} -> {out}")
            if args.json:
                print(json.dumps(result.img_map(), ensure_ascii=False, indent=2))
        except Exception as exc:
            failures += 1
            print(f"{path}: {exc}", file=sys.stderr)
    return 1 if failures else 0


def _ocr(args) -> int:
    settings = _settings(args)
    pipeline = _pipeline(settings)
    from pageglyph.image.io import decode_image

    decoded = decode_image(Path(args.file).read_bytes())
    result = pipeline.ocr_image(decoded, source_lang=args.source, cache=False)
    payload = [
        {
            "text": line.text,
            "confidence": line.score,
            "geometry": line.rect.to_dict(),
            "direction": line.direction,
        }
        for line in result.lines
    ]
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        for item in payload:
            print(item["text"])
    return 0


def _translate_pdf_cmd(args) -> int:
    settings = _settings(args)
    pipeline = _pipeline(settings)
    from pageglyph.pdf.translate import translate_pdf

    source = Path(args.file)
    output, pages = translate_pdf(
        source.read_bytes(),
        pipeline,
        settings,
        source_lang=args.source,
        target_lang=args.target,
    )
    target = Path(args.output) if args.output else source.with_name(source.stem + "-translated.pdf")
    target.write_bytes(output)
    print(f"{source} -> {target} ({len(pages)} pages)")
    return 0


def _models(args) -> int:
    from pageglyph.core import models

    settings = load_settings()
    if args.action == "list" or not args.alias:
        print("Recommended models:\n")
        for spec in models.CATALOG:
            print(f"  {spec.alias:20} {spec.licence:22} {spec.size:14} {spec.name}")
            print(f"  {'':20} {spec.note}")
        ollama = models.installed_ollama_models()
        mlx = models.installed_mlx_models(settings)
        print("\nInstalled:")
        print("  Ollama:", ", ".join(ollama) if ollama else "none")
        print("  MLX   :", ", ".join(mlx) if mlx else "none")
        suggestion = models.recommendation(settings)
        if suggestion:
            print(f"\nSuggested translate.model = {suggestion}")
        return 0
    try:
        spec = models.find(args.alias)
    except KeyError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    if models.is_gated(spec) and not args.accept_licence:
        print(
            f"{spec.name} is gated ({spec.licence}). Re-run with "
            "--accept-licence after accepting the upstream terms.",
            file=sys.stderr,
        )
        return 2
    try:
        location = models.install(spec, settings, backend=args.backend, allow_gated=True)
    except Exception as exc:
        print(f"install failed: {exc}", file=sys.stderr)
        return 1
    print(f"installed {spec.alias}: {location}")
    if spec.backend == "mlx":
        print(f"set translate.model = {json.dumps(location)}")
    else:
        print(f"set translate.model = {json.dumps(location)} (or use auto-detection)")
    return 0


def _doctor() -> int:
    settings = load_settings()
    print(f"PageGlyph {__version__}")
    print(f"Home: {settings.home}")
    ok = True
    try:
        from pageglyph.ocr import build_ocr

        ocr = build_ocr(settings.ocr)
        available = getattr(ocr, "available", True)
        print(f"OCR: {ocr.name} ({'ready' if available else 'not available'})")
        ok = ok and bool(available)
    except Exception as exc:
        ok = False
        print(f"OCR: unavailable ({exc})")
    try:
        from pageglyph.translate import build_translator

        translator = build_translator(settings.translate)
        print(f"Translation: {translator.name} model={translator.model or 'auto'}")
    except Exception as exc:
        ok = False
        print(f"Translation: unavailable ({exc})")
    print(f"Cache: {settings.cache_path()}")
    return 0 if ok else 1


def _print_config() -> int:
    settings = load_settings()
    data = settings.model_dump(mode="json")
    # Secret values are replaced before printing.
    if data.get("server", {}).get("api_token"):
        data["server"]["api_token"] = "***"
    if data.get("translate", {}).get("api_key"):
        data["translate"]["api_key"] = "***"
    print(json.dumps(data, indent=2, ensure_ascii=False, default=str))
    return 0


if __name__ == "__main__":  # pragma: no cover
    logging.basicConfig(level=logging.INFO)
    raise SystemExit(main())
