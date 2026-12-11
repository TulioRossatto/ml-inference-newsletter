"""Shared data models across collection, curation, rendering, and delivery."""

from datetime import UTC, datetime

from pydantic import BaseModel, Field


class RawItem(BaseModel):
    """Normalized item collected from any source before LLM curation."""

    title: str
    url: str
    source_name: str
    block_id: str
    published_at: datetime | None = None
    summary_raw: str = ""
    source_type: str = "rss"


class CuratedItem(BaseModel):
    """Item selected and summarized by the LLM curator."""

    title: str
    url: str
    source_name: str
    why_it_matters: str
    summary: str
    tags: list[str] = Field(default_factory=list)
    relevance_score: int = Field(default=5, ge=1, le=10)


class CuratedBlock(BaseModel):
    """Rendered editorial block containing curated items."""

    id: str
    title: str
    description: str = ""
    featured: bool = False
    empty_message: str = ""
    items: list[CuratedItem] = Field(default_factory=list)


class NewsletterEdition(BaseModel):
    """Complete curated newsletter edition ready for rendering and delivery."""

    theme_id: str
    brand_tag: str = "ML EM FOCO"
    title: str
    subtitle: str
    disciplines: list[str] = Field(default_factory=list)
    edition_date: str
    language_mode: str
    intro_note: str = ""
    blocks: list[CuratedBlock] = Field(default_factory=list)
    generated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    @property
    def all_urls(self) -> list[str]:
        """Return all curated item URLs in this edition."""
        return [item.url for block in self.blocks for item in block.items]


class SourceError(BaseModel):
    """Non-fatal error captured while collecting a single source."""

    source_name: str
    url: str
    error: str


class CollectionReport(BaseModel):
    """Execution summary for observability."""

    total_sources: int = 0
    succeeded_sources: int = 0
    failed_sources: list[SourceError] = Field(default_factory=list)
    raw_items_count: int = 0
    deduped_items_count: int = 0
    selected_items_count: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0
