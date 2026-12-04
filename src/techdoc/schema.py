"""Strict output data contract (Pydantic v2).

Required by the brief:
  root:    task_id, status, metrics, blocks
  metrics: total_latency_sec, layout_sec, ocr_sec, math_ocr_sec, translation_sec
  block:   order, type, bbox
  text:    source_text, translated_text
  equation: latex
  graph:   asset_url
Everything else is an optional, documented extension.  Unknown keys are rejected
(``extra='forbid'``) so silent schema drift fails loudly.
"""
from __future__ import annotations

import re
from typing import Annotated, Literal, Optional, Union

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from . import SCHEMA_VERSION

Status = Literal["processing", "completed", "partial", "failed"]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", validate_assignment=True)


class Metrics(_Strict):
    # Required by the contract. ``None`` == "not measurable separately" (documented),
    # never a guessed number.
    total_latency_sec: Optional[float] = None
    layout_sec: Optional[float] = None
    ocr_sec: Optional[float] = None
    math_ocr_sec: Optional[float] = None
    translation_sec: Optional[float] = None
    # Extensions
    preprocessing_sec: Optional[float] = None
    parse_combined_sec: Optional[float] = None
    reconstruction_sec: Optional[float] = None
    model_init_sec: Optional[float] = None
    translation_model_init_sec: Optional[float] = None
    peak_rss_mb: Optional[float] = None
    peak_gpu_mem_mb: Optional[float] = None
    timing_notes: list[str] = Field(default_factory=list)

    @field_validator(
        "total_latency_sec", "layout_sec", "ocr_sec", "math_ocr_sec", "translation_sec",
        "preprocessing_sec", "parse_combined_sec", "reconstruction_sec", "model_init_sec",
        "translation_model_init_sec", "peak_rss_mb", "peak_gpu_mem_mb",
    )
    @classmethod
    def _non_negative(cls, v):
        if v is not None and v < 0:
            raise ValueError("metric must be non-negative")
        return v


BBox = Annotated[list[int], Field(min_length=4, max_length=4)]


# result-relative asset path: no absolute paths, drive letters, backslashes or parent segments
ASSET_PATH_RE = re.compile(r"^(?!.*\.\.)[A-Za-z0-9_][A-Za-z0-9_./-]*$")


def _asset_path(v):
    if v is not None and not ASSET_PATH_RE.match(v):
        raise ValueError(f"asset path must be relative to the result directory: {v!r}")
    return v


class _BlockBase(_Strict):
    order: int = Field(ge=1)
    bbox: BBox
    block_id: str
    subtype: Optional[str] = None
    confidence: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    warnings: list[str] = Field(default_factory=list)
    source_asset: Optional[str] = None  # crop of the original region, for verification

    _check_source_asset = field_validator("source_asset")(classmethod(lambda cls, v: _asset_path(v)))

    @field_validator("bbox")
    @classmethod
    def _valid_bbox(cls, v):
        x1, y1, x2, y2 = v
        if min(v) < 0 or x2 <= x1 or y2 <= y1:
            raise ValueError(f"invalid bbox {v}")
        return v


class TextBlock(_BlockBase):
    type: Literal["text"] = "text"
    source_text: str
    translated_text: Optional[str] = None
    inline_math: list[str] = Field(default_factory=list)  # LaTeX of $..$ spans found in source
    translation_method: Optional[Literal["masked", "spanwise", "copied", "failed"]] = None

    @field_validator("source_text")
    @classmethod
    def _non_empty(cls, v):
        if not v.strip():
            raise ValueError("text block with empty source_text")
        return v


class EquationBlock(_BlockBase):
    type: Literal["equation"] = "equation"
    latex: str
    equation_number: Optional[str] = None


class GraphBlock(_BlockBase):
    type: Literal["graph"] = "graph"
    asset_url: str
    caption_block_id: Optional[str] = None

    _check_asset_url = field_validator("asset_url")(classmethod(lambda cls, v: _asset_path(v)))


Block = Annotated[Union[TextBlock, EquationBlock, GraphBlock], Field(discriminator="type")]


class DocumentResult(_Strict):
    task_id: str
    status: Status
    metrics: Metrics
    blocks: list[Block]
    schema_version: str = SCHEMA_VERSION
    image_width: Optional[int] = Field(default=None, gt=0)
    image_height: Optional[int] = Field(default=None, gt=0)
    source_asset: Optional[str] = None  # original (EXIF-normalised) page image

    _check_page_asset = field_validator("source_asset")(classmethod(lambda cls, v: _asset_path(v)))
    model_versions: dict = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)
    stage: Optional[Literal["parsed", "translated", "reconstructed"]] = None

    @model_validator(mode="after")
    def _consistency(self):
        orders = [b.order for b in self.blocks]
        if orders != list(range(1, len(orders) + 1)):
            raise ValueError(f"block order must be 1..n contiguous, got {orders}")
        ids = [b.block_id for b in self.blocks]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate block_id")
        if self.image_width and self.image_height:
            for b in self.blocks:
                if b.bbox[2] > self.image_width or b.bbox[3] > self.image_height:
                    raise ValueError(f"{b.block_id} bbox {b.bbox} outside image")
        if self.status == "completed":
            if self.stage in ("translated", "reconstructed"):
                missing = [b.block_id for b in self.blocks
                           if isinstance(b, TextBlock) and b.translated_text is None]
                if missing:
                    raise ValueError(f"status=completed but untranslated blocks {missing}")
            if self.warnings or any(b.warnings for b in self.blocks):
                raise ValueError("status=completed is only allowed with zero warnings")
        if self.status == "failed" and self.blocks and self.stage == "reconstructed":
            pass  # failed documents may still carry partial blocks for inspection
        return self


def validate_document(obj: dict) -> DocumentResult:
    """Validate a result dict; raises ``pydantic.ValidationError`` on any violation."""
    return DocumentResult.model_validate(obj)


def decide_status(doc: dict) -> Status:
    """completed only when there are zero warnings anywhere; otherwise partial."""
    if doc.get("warnings") or any(b.get("warnings") for b in doc.get("blocks", [])):
        return "partial"
    return "completed"
