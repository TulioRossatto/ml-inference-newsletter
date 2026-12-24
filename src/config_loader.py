"""Configuration loading and Pydantic validation for global settings and themes."""

from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, Field, model_validator


class GlobalSettings(BaseModel):
    """Global application settings loaded from config/settings.yaml."""

    active_theme: str = "ml-inference"
    preview_mode: bool = True
    language_mode: Literal["original", "pt-br"] = "original"
    lookback_days: int = Field(default=7, ge=1, le=90)
    max_items_per_block: int = Field(default=8, ge=1, le=30)
    request_timeout_seconds: int = Field(default=15, ge=3, le=120)
    state_file: str = "state/sent_history.json"
    output_dir: str = "output"
    portal_base_url: str = "https://ml.otuliao.com.br"
    api_base_url: str = ""
    subscriber_source: Literal["env", "firestore"] = "env"


class BlockConfig(BaseModel):
    """Editorial section inside a newsletter theme."""

    id: str
    title: str
    description: str = ""
    featured: bool = False
    empty_message: str = "No updates this week."


class SourceConfig(BaseModel):
    """Single content source belonging to a block."""

    name: str
    block: str
    type: Literal["rss", "github_releases", "web_changelog"]
    url: str
    keywords: list[str] = Field(default_factory=list)
    enabled: bool = True


class ThemeConfig(BaseModel):
    """Theme configuration loaded from config/themes/<theme>.yaml."""

    theme_id: str
    brand_tag: str = "ML EM FOCO"
    title: str
    subtitle: str = ""
    disciplines: list[str] = Field(default_factory=list)
    persona_prompt: str
    blocks: list[BlockConfig]
    sources: list[SourceConfig]

    @model_validator(mode="after")
    def validate_source_blocks(self) -> "ThemeConfig":
        """Ensure every source references a declared block id."""
        block_ids = {block.id for block in self.blocks}
        invalid = [s.name for s in self.sources if s.block not in block_ids]
        if invalid:
            raise ValueError(
                f"Sources reference unknown block ids: {', '.join(invalid)}. "
                f"Valid blocks: {', '.join(sorted(block_ids))}"
            )
        return self


def load_settings(settings_path: Path | str = "config/settings.yaml") -> GlobalSettings:
    """Load and validate global settings from YAML."""
    path = Path(settings_path)
    if not path.exists():
        raise FileNotFoundError(f"Settings file not found: {path}")
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return GlobalSettings(**data)


def load_theme(
    theme_name: str, themes_dir: Path | str = "config/themes"
) -> ThemeConfig:
    """Load and validate a theme YAML file by theme name."""
    path = Path(themes_dir) / f"{theme_name}.yaml"
    if not path.exists():
        raise FileNotFoundError(f"Theme file not found: {path}")
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return ThemeConfig(**data)
