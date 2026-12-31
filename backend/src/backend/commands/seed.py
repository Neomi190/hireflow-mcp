"""Loads the starter company list. Safe to run again: existing companies are skipped."""

import json
from pathlib import Path

from ..models.database import Database
from ..models.schemas import CompanyIn
from ..services.jobs import JobService
from ..utils.responses import AppError, ErrorCode

LIST = Path(__file__).with_name("starter_companies.json")


def load(service: JobService) -> tuple[int, int]:
    added = skipped = 0
    for item in json.loads(LIST.read_text(encoding="utf-8"))["companies"]:
        try:
            service.add_company(CompanyIn(name=item["name"], careers_url=item["careers_url"]))
            added += 1
        except AppError as error:
            if error.code != ErrorCode.DUPLICATE_COMPANY:
                raise
            skipped += 1
    return added, skipped


if __name__ == "__main__":
    added, skipped = load(JobService(Database()))
    print(f"Added {added} companies, skipped {skipped} that already existed.")
