"""Jobs API tools and posting normalization utilities."""

from talent_scout.tools.jobs_api import (
    deduplicate_postings,
    fetch_job_postings,
    infer_country_code,
    normalize_salary_to_annual,
)

__all__ = [
    "fetch_job_postings",
    "deduplicate_postings",
    "normalize_salary_to_annual",
    "infer_country_code",
]
