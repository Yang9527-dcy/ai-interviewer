"""简历与岗位相关的服务（FR-02 / FR-03 / FR-04）。"""

from app.resume.extract import ExtractOutcome, extract_profile
from app.resume.job import JobOutcome, build_job_profile
from app.resume.match import match_resume
from app.resume.schemas import JobProfile, MatchResult, ResumeProfile, Span

__all__ = [
    "ExtractOutcome",
    "JobOutcome",
    "JobProfile",
    "MatchResult",
    "ResumeProfile",
    "Span",
    "build_job_profile",
    "extract_profile",
    "match_resume",
]
