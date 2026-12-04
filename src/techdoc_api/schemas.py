"""API response models: the OpenAPI contract the frontend types are generated from
(`npm run gen:api` in frontend/, from reports/openapi.json)."""
from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field

from techdoc.schema import DocumentResult

TaskState = Literal["queued", "processing", "completed", "partial", "failed", "cancelled"]


class UploadResponse(BaseModel):
    task_id: str
    status: TaskState
    status_url: str
    results_url: str


class ErrorInfo(BaseModel):
    category: str
    message: Optional[str] = None


Mode = Literal["live", "batch", "demo"]


class TaskSummary(BaseModel):
    task_id: str
    status: TaskState
    current_stage: Optional[str] = None
    provider: Optional[str] = None
    live: Optional[bool] = None
    mode: Optional[Mode] = Field(None, description="operating mode of the result: live inference now, offline batch "
                                                   "inference of this upload, or a precomputed demo sample")
    batch_state: Optional[Literal["waiting", "ready"]] = Field(None, description="waiting: queued for an offline "
                                                                                 "batch run; ready: its result was imported")
    filename: Optional[str] = None
    created_at: str
    finished_at: Optional[str] = None
    error: Optional[ErrorInfo] = None


class StageInfo(BaseModel):
    name: str
    label: str
    state: Literal["running", "done"]
    attempt: int
    info: dict
    started_at: str
    finished_at: Optional[str] = None
    seconds: Optional[float] = None


class TranslationProgress(BaseModel):
    blocks_done: int
    blocks_total: int


class Progress(BaseModel):
    plan: list[str]
    stages_done: list[str]
    percent: float
    translation: Optional[TranslationProgress] = None
    basis: str


class AttemptInfo(BaseModel):
    n: int
    provider: Optional[str] = None
    outcome: Optional[str] = None
    error_category: Optional[str] = None
    error_message: Optional[str] = None
    started_at: str
    finished_at: Optional[str] = None


class InputInfo(BaseModel):
    width: Optional[int] = None
    height: Optional[int] = None
    bytes: Optional[int] = None
    content_type: Optional[str] = None


class StatusResponse(TaskSummary):
    attempts: int
    max_attempts: int
    cancel_requested: bool
    updated_at: str
    input: InputInfo
    progress: Progress
    stages: list[StageInfo]
    attempt_history: list[AttemptInfo]


class ProvenanceModel(BaseModel):
    provider: str
    live: bool
    source: str
    image_sha256: str
    model_versions: dict
    note: str
    produced_at: str
    mode: Mode


class ResultResponse(BaseModel):
    task: TaskSummary
    provenance: ProvenanceModel
    document: DocumentResult
    asset_urls: dict[str, str]


class ProviderStatusModel(BaseModel):
    name: str
    available: bool
    live: bool
    reason: str
    details: dict


class ReadyResponse(BaseModel):
    ready: bool
    database: bool
    storage: bool
    providers: list[ProviderStatusModel]
    live_inference_available: bool
    batch_results_available: bool
    demo_results_available: bool
    batch_queue_enabled: bool
    worker_in_process: bool
    queue: dict[str, int]


class HealthResponse(BaseModel):
    status: str
    version: str


class CancelResponse(BaseModel):
    task_id: str
    result: Optional[str] = None


class TasksResponse(BaseModel):
    tasks: list[TaskSummary]
