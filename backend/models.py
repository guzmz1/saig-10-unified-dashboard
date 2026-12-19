"""Pydantic request and response schemas for the Unified Alert Dashboard API."""

from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field, field_validator

from backend.config import ALERT_SOURCES, VALID_SEVERITIES


class AlertIngestRequest(BaseModel):
    """Standard REST payload for ingesting prompts from #01-#09 subsystems."""

    source_code: str = Field(..., description="Alert source code: '01' through '09'")
    camera_id: str = Field(..., description="Camera ID, e.g. 'CAM-JA-01'")
    title: str = Field(..., min_length=2, max_length=120)
    summary: str = Field(..., min_length=2, max_length=500)
    severity: str = Field(default="medium", description="high | medium | low")
    confidence: float = Field(default=0.82, ge=0.0, le=1.0)
    screenshot_path: Optional[str] = Field(
        default=None,
        description="Optional relative path under /screenshots/; auto-generated if omitted",
    )
    triggered_at: Optional[str] = Field(
        default=None,
        description="ISO-8601 timestamp (YYYY-MM-DD HH:MM:SS); defaults to current local time",
    )
    metadata: Optional[Dict[str, Any]] = Field(
        default_factory=dict,
        description="Non-PII technical metadata (e.g., bbox count, density index, trajectory hops)",
    )

    @field_validator("source_code")
    @classmethod
    def validate_source_code(cls, v: str) -> str:
        code = v.strip().lstrip("#").zfill(2)
        if code not in ALERT_SOURCES:
            raise ValueError(f"Unsupported source_code '{v}'. Must be one of 01..09.")
        return code

    @field_validator("severity")
    @classmethod
    def validate_severity(cls, v: str) -> str:
        sev = v.strip().lower()
        if sev not in VALID_SEVERITIES:
            raise ValueError(f"severity must be one of {VALID_SEVERITIES}")
        return sev


class ReviewActionRequest(BaseModel):
    """Human review action payload: strictly confirm / false_positive / resolved."""

    action: str = Field(..., description="confirmed | false_positive | resolved")
    operator_id: str = Field(..., min_length=2, max_length=64, description="值班员代号，如 ZB-01")
    note: str = Field(default="", max_length=500, description="人工复核与处置说明")
    disposal_measure: Optional[str] = Field(
        default="",
        max_length=200,
        description="现场处置措施（如：已通知步巡民警到场核查）",
    )

    @field_validator("action")
    @classmethod
    def validate_action(cls, v: str) -> str:
        act = v.strip().lower()
        if act not in ("confirmed", "false_positive", "resolved"):
            raise ValueError("action must be one of: confirmed, false_positive, resolved")
        return act


class SettingsUpdateRequest(BaseModel):
    """Update runtime system settings (e.g. #08 module toggle, local AI polish toggle)."""

    module_08_enabled: Optional[bool] = None
    ai_polish_enabled: Optional[bool] = None
    ai_local_endpoint: Optional[str] = None
    ai_local_model: Optional[str] = None
    default_operator_id: Optional[str] = None


class ReportGenerateRequest(BaseModel):
    """Request to generate & archive a daily duty report for a specific date."""

    report_date: str = Field(..., description="Date in YYYY-MM-DD format")
    operator_id: str = Field(default="ZB-01", max_length=64)
    use_ai_polish: bool = Field(
        default=False,
        description="Optional local-only 127.0.0.1 AI text polish (default False)",
    )
    include_disabled_modules: bool = Field(
        default=False,
        description="Whether to include #08 alerts when module #08 is disabled",
    )
