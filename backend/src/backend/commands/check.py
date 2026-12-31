"""Try a real scan from the terminal, without Claude:  uv run python -m backend.commands.check SolarEdge"""

import sys

from sqlalchemy import select

from ..models.database import Company, Database
from ..models.schemas import JobSearchIn
from ..services.jobs import JobService
from ..services.scanner import ScanService


def main() -> None:
    name = " ".join(sys.argv[1:]) or "SolarEdge"
    db = Database()
    with db.session() as s:
        company_id = s.scalar(select(Company.id).where(Company.name_key == name.casefold()))
    if company_id is None:
        sys.exit(f"{name} is not in the list.")
    result = ScanService(db).scan(company_id)
    if result["failed"]:
        sys.exit(f"The scan failed: {result['failed'][0]['reason']}")
    if result["cannot_scan"]:
        sys.exit("This site is not supported. Open the link yourself.")
    print(f"{name}: {result['new_jobs']} new jobs, {result['closed_jobs']} closed.")
    found = JobService(db).search_jobs(JobSearchIn(text=name, limit=10))
    print(f"Open jobs: {found['total']}. The first ones:")
    for job in found["jobs"]:
        print(f"- {job['title']} | {job['location']}\n  {job['url']}")


if __name__ == "__main__":
    main()
