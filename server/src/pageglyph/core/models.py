"""Recommended local model catalogue and install helpers."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import uuid
from dataclasses import dataclass
from pathlib import Path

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
    hf_revision: str = ""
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
            "hfRevision": self.hf_revision,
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
        sha256="7a7d65a16b386818dea081ac262f16a960c048772b3ced6fd9e8b5c94d8c2845",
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
        hf_revision="50d427756c6b1b2fe0c0a10f67fbda1fc8e82c1b",
        note="Zero-config MLX fallback when Ollama is not installed.",
    ),
    ModelSpec(
        alias="qwen3-1.7b",
        name="Qwen3-1.7B (MLX)",
        licence="Apache-2.0",
        size="~1 GB 4-bit",
        backend="mlx",
        hf_repo="mlx-community/Qwen3-1.7B-4bit",
        hf_revision="3b1b1768f8f8cf8351c712464f906e86c2b8269e",
        note="Smallest useful general model for low-memory machines.",
    ),
    ModelSpec(
        alias="gemma4-12b",
        name="Gemma 4 12B (Apache-2.0, general)",
        licence="Apache-2.0",
        size="7.7 GB Q4",
        backend="ollama",
        ollama_tag="gemma4:12b",
        sha256="c7597fc90b86aff6965317f37dd5465402284e26382d9b4bf2dfe3ef1491f4b6",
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
        sha256="eb2177adf7646d15faead94fdad6d3e170dc8015653418a3b7d5d52a6380be5b",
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
        hf_revision="5788ec08c047f3f2e17808101b8d9566ac930d58",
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


def installed_ollama_digests(host: str = "http://127.0.0.1:11434") -> dict[str, str]:
    """Map Ollama model name -> manifest digest (``sha256:...`` stripped)."""
    try:
        import httpx

        with httpx.Client(timeout=2.0, trust_env=False) as client:
            response = client.get(host.rstrip("/") + "/api/tags")
        response.raise_for_status()
        return {
            str(item.get("name", "")): str(item.get("digest", "")).removeprefix("sha256:")
            for item in response.json().get("models", [])
        }
    except Exception:
        return {}


def installed_ollama_models(host: str = "http://127.0.0.1:11434") -> list[str]:
    return list(installed_ollama_digests(host))


def installed_mlx_models(settings: Settings) -> list[str]:
    root = settings.home / "models"
    try:
        candidates = sorted(path for path in root.iterdir() if path.is_dir())
    except OSError:
        return []
    return [
        path.name
        for path in candidates
        if not path.name.startswith(".") and ".tmp-" not in path.name and _is_complete_mlx(path)
    ]


def _mlx_dir_name(alias: str) -> str:
    return alias.replace("-", "_").replace(".", "_") + "-4bit"


def is_gated(spec: ModelSpec) -> bool:
    return spec.status == "gated"


def _valid_safetensors(path: Path) -> bool:
    try:
        size = path.stat().st_size
        if size < 16:
            return False
        with path.open("rb") as handle:
            header_len = int.from_bytes(handle.read(8), "little")
            if header_len <= 0 or 8 + header_len > size:
                return False
            header = json.loads(handle.read(header_len).decode("utf-8"))
        return isinstance(header, dict) and bool(header)
    except (OSError, ValueError, UnicodeDecodeError):
        return False


def _has_valid_weights(path: Path) -> bool:
    shards = sorted(path.glob("*.safetensors"))
    if shards:
        return all(_valid_safetensors(shard) for shard in shards)
    index = path / "model.safetensors.index.json"
    if index.is_file() and index.stat().st_size > 0:
        try:
            listed = set(
                json.loads(index.read_text(encoding="utf-8")).get("weight_map", {}).values()
            )
        except (OSError, ValueError, AttributeError):
            return False
        return bool(listed) and all(
            (path / name).is_file() and (path / name).stat().st_size > 0 for name in listed
        )
    for pattern in ("*.npz", "*.bin"):
        for candidate in path.glob(pattern):
            try:
                if candidate.stat().st_size > 0:
                    return True
            except OSError:
                continue
    return False


def _is_complete_mlx(path: Path) -> bool:
    if not path.is_dir():
        return False
    config = path / "config.json"
    try:
        if config.stat().st_size == 0:
            return False
        parsed = json.loads(config.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    if not isinstance(parsed, dict) or not parsed:
        return False
    has_tokenizer = any(
        (path / name).is_file() and (path / name).stat().st_size > 0
        for name in (
            "tokenizer.json",
            "tokenizer.model",
            "tokenizer_config.json",
            "vocab.json",
            "merges.txt",
        )
    )
    return _has_valid_weights(path) and has_tokenizer


def _remove_path(path: Path) -> None:
    if path.is_symlink() or path.is_file():
        path.unlink(missing_ok=True)
    elif path.is_dir():
        shutil.rmtree(path)


def _download_mlx_repo(spec: ModelSpec, target: Path) -> None:
    try:
        from huggingface_hub import snapshot_download
    except ImportError as exc:  # pragma: no cover - depends on optional extra
        raise RuntimeError("MLX install requires: pip install 'pageglyph[mlx]'") from exc
    snapshot_download(
        repo_id=spec.hf_repo,
        revision=spec.hf_revision or None,
        local_dir=str(target),
    )


def install(
    spec: ModelSpec,
    settings: Settings,
    *,
    backend: str | None = None,
    allow_gated: bool = False,
) -> str:
    if is_gated(spec) and not allow_gated:
        raise ValueError(f"{spec.alias} is gated ({spec.licence}); accept the upstream terms first")
    backend = backend or spec.backend
    if backend == "ollama":
        if not spec.ollama_tag:
            raise ValueError(f"{spec.alias} has no Ollama tag")
        if not shutil.which("ollama"):
            raise RuntimeError("ollama is not installed; install it from https://ollama.com")
        subprocess.run(["ollama", "pull", spec.ollama_tag], check=True)
        if spec.sha256:
            host = settings.translate.base_url or "http://127.0.0.1:11434"
            actual = installed_ollama_digests(host).get(spec.ollama_tag, "")
            if actual and actual.lower() != spec.sha256.lower():
                raise RuntimeError(
                    f"ollama digest mismatch for {spec.ollama_tag}: "
                    f"expected {spec.sha256}, got {actual}; refusing to trust this pull"
                )
            if not actual:
                raise RuntimeError(
                    f"could not verify ollama digest for {spec.ollama_tag} via {host}/api/tags"
                )
        return spec.ollama_tag
    if backend == "mlx":
        if not spec.hf_repo:
            raise ValueError(f"{spec.alias} has no Hugging Face repo")
        target = settings.home / "models" / _mlx_dir_name(spec.alias)
        if _is_complete_mlx(target):
            return str(target)
        # Download into a temporary sibling and rename only after validation, so
        # an interrupted install never looks complete and concurrent installs
        # cannot corrupt the final directory.
        temporary = target.with_name(f".{target.name}.tmp-{uuid.uuid4().hex[:8]}")
        backup = target.with_name(f".{target.name}.old-{uuid.uuid4().hex[:8]}")
        moved_aside = False
        try:
            _download_mlx_repo(spec, temporary)
            if not _is_complete_mlx(temporary):
                raise RuntimeError("model download did not produce a complete MLX directory")
            if target.is_dir() and not target.is_symlink():
                os.replace(target, backup)
                moved_aside = True
            else:
                _remove_path(target)
            try:
                os.replace(temporary, target)
            except BaseException:
                if moved_aside and not target.exists():
                    os.replace(backup, target)
                    moved_aside = False
                raise
            if moved_aside:
                _remove_path(backup)
        except BaseException:
            _remove_path(temporary)
            if moved_aside and backup.exists() and not target.exists():
                os.replace(backup, target)
            raise
        return str(target)
    raise ValueError(f"unknown backend {backend!r}")


def recommendation(settings: Settings) -> str:
    """Return a suggested `translate.model` value for first run."""
    host = settings.translate.base_url or "http://127.0.0.1:11434"
    ollama = installed_ollama_models(host)
    for spec in CATALOG:
        if is_gated(spec):
            continue
        if spec.ollama_tag and spec.ollama_tag in ollama:
            return spec.ollama_tag
    for spec in CATALOG:
        if is_gated(spec) or spec.backend != "mlx":
            continue
        path = settings.home / "models" / _mlx_dir_name(spec.alias)
        if _is_complete_mlx(path):
            return str(path)
    gated_names = {_mlx_dir_name(spec.alias) for spec in CATALOG if is_gated(spec)}
    for name in installed_mlx_models(settings):
        if name not in gated_names:
            return str(settings.home / "models" / name)
    return ""
