"""Recommended local model catalogue and install helpers."""

from __future__ import annotations

import shutil
import subprocess
import sys
from dataclasses import dataclass

from pageglyph.config import Settings


@dataclass(frozen=True)
class ModelSpec:
    alias: str
    name: str
    licence: str
    size: str
    backend: str
    ollama_tag: str = ""
    hf_repo: str = ""
    note: str = ""
    revision: str = ""
    sha256: str = ""
    languages: tuple[str, ...] = ()
    precision: str = ""
    quality: str = ""
    #: "approved", "experimental" or "gated".
    status: str = "experimental"

    def to_dict(self) -> dict[str, object]:
        return {
            "alias": self.alias,
            "name": self.name,
            "licence": self.licence,
            "size": self.size,
            "backend": self.backend,
            "ollamaTag": self.ollama_tag,
            "hfRepo": self.hf_repo,
            "note": self.note,
            "revision": self.revision,
            "sha256": self.sha256,
            "languages": list(self.languages),
            "precision": self.precision,
            "quality": self.quality,
            "status": self.status,
        }


CATALOG: tuple[ModelSpec, ...] = (
    ModelSpec(
        alias="hymt3-1.8b",
        name="Hy-MT3-1.8B (translation-specialised)",
        licence="Apache-2.0",
        size="1.3 GB Q4_K_M",
        backend="ollama",
        ollama_tag="hf.co/tencent/Hy-MT3-1.8B-GGUF:Q4_K_M",
        hf_repo="tencent/Hy-MT3-1.8B",
        note="Best quality/size for image translation; recommended default.",
        revision="Q4_K_M",
        languages=("ja", "en", "zh", "ko"),
        precision="int4",
        quality="token F1 0.877 on the internal 20-segment JA→EN fixture",
        status="approved",
    ),
    ModelSpec(
        alias="hymt3-7b",
        name="Hy-MT3-7B (translation-specialised)",
        licence="Apache-2.0",
        size="~4.5 GB Q4",
        backend="ollama",
        ollama_tag="hf.co/tencent/Hy-MT3-7B-GGUF:Q4_K_M",
        hf_repo="tencent/Hy-MT3-7B",
        note="Higher quality, ~2x slower; needs ~8 GB free.",
    ),
    ModelSpec(
        alias="qwen3-4b",
        name="Qwen3-4B-Instruct-2507 (MLX)",
        licence="Apache-2.0",
        size="~2.2 GB 4-bit",
        backend="mlx",
        hf_repo="mlx-community/Qwen3-4B-Instruct-2507-4bit",
        note="Zero-config MLX fallback when Ollama is not installed.",
    ),
    ModelSpec(
        alias="qwen3-1.7b",
        name="Qwen3-1.7B (MLX)",
        licence="Apache-2.0",
        size="~1 GB 4-bit",
        backend="mlx",
        hf_repo="mlx-community/Qwen3-1.7B-4bit",
        note="Smallest useful general model for low-memory machines.",
    ),
    ModelSpec(
        alias="gemma4-12b",
        name="Gemma 4 12B (Apache-2.0, general)",
        licence="Apache-2.0",
        size="7.7 GB Q4",
        backend="ollama",
        ollama_tag="gemma4:12b",
        hf_repo="google/gemma-4-12B-it",
        note="Strong English/Japanese quality; disable thinking; ~13 tok/s on M4.",
        revision="Q4",
        languages=("ja", "en"),
        precision="int4",
        quality="token F1 0.899 on the internal 20-segment JA→EN fixture",
        status="approved",
    ),
    ModelSpec(
        alias="gemma4-e4b",
        name="Gemma 4 E4B (Apache-2.0, fast)",
        licence="Apache-2.0",
        size="~7 GB Q4",
        backend="ollama",
        ollama_tag="gemma4:e4b",
        hf_repo="google/gemma-4-E4B-it",
        note="Much faster than 12B; lower quality; good everyday local option.",
    ),
    ModelSpec(
        alias="gemma4-26b-a4b",
        name="Gemma 4 26B-A4B (Apache-2.0, best local)",
        licence="Apache-2.0",
        size="~16 GB Q4",
        backend="ollama",
        ollama_tag="gemma4:26b-a4b",
        hf_repo="google/gemma-4-26B-A4B-it",
        note="Best local quality, but needs ~18-20 GB GPU memory on a 24 GB Mac.",
    ),
    ModelSpec(
        alias="translategemma-4b",
        name="TranslateGemma-4B (opt-in)",
        licence="Gemma Terms (gated)",
        size="~2.5 GB 4-bit",
        backend="mlx",
        hf_repo="mlx-community/translategemma-4b-it-4bit",
        note="High quality, but not Apache-2.0; requires accepting Google's terms.",
        revision="4bit",
        languages=("ja", "en"),
        precision="int4",
        status="gated",
    ),
)


def find(alias: str) -> ModelSpec:
    for spec in CATALOG:
        if spec.alias == alias:
            return spec
    aliases = ", ".join(spec.alias for spec in CATALOG)
    raise KeyError(f"unknown model {alias!r}; choose one of: {aliases}")


def registry() -> list[dict[str, object]]:
    """Licence/status/quality profile for every catalogued model."""
    return [spec.to_dict() for spec in CATALOG]


def installed_ollama_models(host: str = "http://127.0.0.1:11434") -> list[str]:
    try:
        import httpx

        with httpx.Client(timeout=2.0) as client:
            response = client.get(host.rstrip("/") + "/api/tags")
        response.raise_for_status()
        return [str(item.get("name", "")) for item in response.json().get("models", [])]
    except Exception:
        return []


def installed_mlx_models(settings: Settings) -> list[str]:
    root = settings.home / "models"
    if not root.is_dir():
        return []
    return sorted(path.name for path in root.iterdir() if path.is_dir())


def _mlx_dir_name(alias: str) -> str:
    return alias.replace("-", "_").replace(".", "_") + "-4bit"


def install(spec: ModelSpec, settings: Settings, *, backend: str | None = None) -> str:
    backend = backend or spec.backend
    if backend == "ollama":
        if not spec.ollama_tag:
            raise ValueError(f"{spec.alias} has no Ollama tag")
        if not shutil.which("ollama"):
            raise RuntimeError("ollama is not installed; install it from https://ollama.com")
        subprocess.run(["ollama", "pull", spec.ollama_tag], check=True)
        return spec.ollama_tag
    if backend == "mlx":
        if not spec.hf_repo:
            raise ValueError(f"{spec.alias} has no Hugging Face repo")
        target = settings.home / "models" / _mlx_dir_name(spec.alias)
        if target.is_dir() and (target / "config.json").is_file():
            return str(target)
        # A previous conversion may have failed after creating the directory.
        # Never report a directory without a model config as installed.
        if target.exists():
            shutil.rmtree(target)
        subprocess.run(
            [
                sys.executable,
                "-m",
                "mlx_lm",
                "convert",
                "--hf-path",
                spec.hf_repo,
                "--mlx-path",
                str(target),
                "-q",
                "--q-bits",
                "4",
            ],
            check=True,
        )
        if not (target / "config.json").is_file():
            shutil.rmtree(target, ignore_errors=True)
            raise RuntimeError("mlx_lm convert did not produce a model config")
        return str(target)
    raise ValueError(f"unknown backend {backend!r}")


def recommendation(settings: Settings) -> str:
    """Return a suggested `translate.model` value for first run."""
    ollama = installed_ollama_models()
    for spec in CATALOG:
        if spec.ollama_tag and spec.ollama_tag in ollama:
            return spec.ollama_tag
    mlx = installed_mlx_models(settings)
    if mlx:
        return str(settings.home / "models" / mlx[0])
    return ""
