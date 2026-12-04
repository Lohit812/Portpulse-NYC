"""Configuration loading. All paths are resolved relative to the repository root."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]


class Config(dict):
    """A dict with path helpers. Kept deliberately thin: YAML is the single source of truth."""

    root: Path = REPO_ROOT

    def path(self, key: str) -> Path:
        """Resolve ``paths.<key>`` against the repository root."""
        value = self["paths"][key]
        if value is None:
            raise KeyError(f"paths.{key} is not set for mode={self['mode']}")
        return self.root / value

    def out(self, kind: str, name: str) -> Path:
        """Path of an output file inside ``paths.<kind>``, creating the directory."""
        directory = self.path(kind)
        directory.mkdir(parents=True, exist_ok=True)
        return directory / name

    @property
    def is_synthetic(self) -> bool:
        return self["mode"] == "synthetic"

    @property
    def data_label(self) -> str:
        return "SYNTHETIC DEMO DATA — not real observations" if self.is_synthetic else "Real data"


def load_config(path: str | Path = "configs/demo.yaml") -> Config:
    """Load a YAML configuration file."""
    p = Path(path)
    if not p.is_absolute():
        p = REPO_ROOT / p
    with p.open() as fh:
        raw: dict[str, Any] = yaml.safe_load(fh)
    if raw.get("mode") not in {"synthetic", "real"}:
        raise ValueError("config 'mode' must be 'synthetic' or 'real'")
    cfg = Config(raw)
    if raw.get("root"):                      # optional override, used by tests and deployments
        cfg.root = Path(raw["root"])
    return cfg
