"""
Pydantic request/response models for the Nativity.ai API.
"""

from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field

from config import LANGUAGES

# Enum built from config.LANGUAGES so the API validates exactly the supported codes.
TargetLanguage = Enum("TargetLanguage", {code.upper(): code for code in LANGUAGES}, type=str)


class VideoUploadRequest(BaseModel):
    file_name: str = Field(..., description="Original name of the video file")
    content_type: str = Field(default="video/mp4", description="MIME type")


class VideoUploadResponse(BaseModel):
    upload_url: str
    file_key: str
    bucket: str
    expires_in: int


class LocalizationRequest(BaseModel):
    file_key: str = Field(..., description="Storage key of the uploaded video")
    target_language: TargetLanguage = Field(default=TargetLanguage.HINDI)
    review: bool = Field(default=False, description="Pause after translation so the creator can edit the script")
    # Dub one upload into several languages: one job each. Overrides target_language when given.
    target_languages: Optional[list[TargetLanguage]] = Field(default=None, max_length=len(LANGUAGES))
    # The language spoken in the video, if the creator knows it; otherwise Gemini detects it.
    source_language: Optional[str] = Field(default=None, pattern=r"^[a-z][a-z ]{1,29}$")


class ReanalyzeRequest(BaseModel):
    source_language: str = Field(..., pattern=r"^[a-z][a-z ]{1,29}$")


class JobStatus(str, Enum):
    PENDING = "pending"
    ANALYZING = "analyzing"
    GENERATING_AUDIO = "generating_audio"
    STITCHING = "stitching"
    REVIEW = "review"            # paused: the creator is checking the script
    COMPLETE = "complete"
    FAILED = "failed"


TERMINAL_STATUSES = (JobStatus.COMPLETE, JobStatus.FAILED)


class LocalizationJob(BaseModel):
    job_id: str
    status: JobStatus
    progress: int = Field(ge=0, le=100)
    message: str
    input_file: str = ""
    target_language: str = ""
    error: Optional[str] = None
