"""CV and application kits. Claude writes the texts; this file checks and saves them."""

import re
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models.database import ApplicationKit, Database, Job, MasterCv
from ..models.schemas import CvIn, KitIn
from ..utils.documents import save_resume
from ..utils.responses import AppError, ErrorCode

BLANK = re.compile(r"\[(?:השלימי|fill in)[^\]]*\]", re.IGNORECASE)
TECH_WORD = re.compile(r"[A-Za-z][A-Za-z0-9+#.]*[A-Za-z0-9+#]|\bC\b")


def words_to_check(resume: str, master: str, job: Job) -> list[str]:
    """English words (usually technologies) in the new resume that the master CV never mentions."""
    known = {w.casefold() for w in TECH_WORD.findall(f"{master} {job.title} {job.company.name}")}
    return sorted({w for w in TECH_WORD.findall(resume) if w.casefold() not in known}, key=str.casefold)[:40]


class KitService:
    def __init__(self, db: Database) -> None:
        self.db = db

    def set_master_cv(self, data: CvIn) -> dict:
        with self.db.session() as s:
            s.add(MasterCv(content=data.content))  # older versions stay in the database
            s.flush()
            return {"version": s.scalar(select(func.count(MasterCv.id))), "characters": len(data.content),
                    "blanks_to_fill": BLANK.findall(data.content)}

    def get_master_cv(self) -> dict:
        with self.db.session() as s:
            cv = self._cv(s)
            return {"content": cv.content, "saved_at": cv.created_at.isoformat(timespec="minutes"),
                    "blanks_to_fill": BLANK.findall(cv.content)}

    def create_kit(self, data: KitIn) -> dict:
        with self.db.session() as s:
            master = self._cv(s)
            job = s.get(Job, data.job_id)
            if job is None:
                raise AppError(ErrorCode.JOB_NOT_FOUND, f"No job with id {data.job_id}.", "Use search_jobs to find valid ids.")
            if blanks := BLANK.findall(data.resume + data.recruiter_message):
                raise AppError(ErrorCode.BLANKS_LEFT, f"Not ready to send: {', '.join(blanks[:10])}",
                               "Ask the user for the missing details, or leave those lines out. Do not invent them.")
            version = 1 + (s.scalar(select(func.max(ApplicationKit.version))
                                    .where(ApplicationKit.job_id == job.id)) or 0)
            company = re.sub(r"[^\w-]+", "_", job.company.name).strip("_")[:40]
            folder = self.db.folder / "kits" / f"{job.id:04d}_{company}_v{version}"
            kit = ApplicationKit(**data.model_dump(), version=version, folder=str(folder))
            s.add(kit)
            s.flush()
            self._write_files(folder, kit, job)
            return {"job": job.title, "company": job.company.name, "version": version, "folder": str(folder),
                    "files": sorted(p.name for p in folder.iterdir()), "apply_url": job.url,
                    "check_with_user": words_to_check(data.resume, master.content, job)}

    def get_kit(self, job_id: int) -> dict:
        with self.db.session() as s:
            kit = s.scalar(select(ApplicationKit).where(ApplicationKit.job_id == job_id)
                           .order_by(ApplicationKit.version.desc()).limit(1))
            if kit is None:
                raise AppError(ErrorCode.KIT_NOT_FOUND, f"No kit for job {job_id}.", "Use create_application_kit first.")
            return {"job_id": job_id, "version": kit.version, "folder": kit.folder, "resume": kit.resume,
                    "recruiter_message": kit.recruiter_message, "match_summary": kit.match_summary}

    # ---------- helpers ----------
    @staticmethod
    def _cv(s: Session) -> MasterCv:
        cv = s.scalar(select(MasterCv).order_by(MasterCv.id.desc()).limit(1))
        if cv is None:
            raise AppError(ErrorCode.NO_MASTER_CV, "No CV is saved yet.",
                           "Ask the user for their CV and save it with set_master_cv.")
        return cv

    @staticmethod
    def _write_files(folder: Path, kit: ApplicationKit, job: Job) -> None:
        folder.mkdir(parents=True, exist_ok=True)
        save_resume(kit.resume, folder / "resume.docx")
        texts = {"recruiter_message.txt": kit.recruiter_message, "match_summary.txt": kit.match_summary,
                 "job_description.txt": f"{job.title}\n{job.company.name} | {job.location or ''}\n{job.url}\n\n"
                                        f"{job.description or 'No description was saved. Open the link.'}",
                 "apply_link.url": f"[InternetShortcut]\nURL={''.join(job.url.split())}\n"}
        for name, text in texts.items():
            (folder / name).write_text(text, encoding="utf-8-sig" if name.endswith(".txt") else "utf-8")
