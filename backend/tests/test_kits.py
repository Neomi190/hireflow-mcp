"""CV and application kits."""

from pathlib import Path

import pytest
from docx import Document

from backend.models.database import Database
from backend.models.schemas import CompanyIn, CvIn, JobIn, KitIn
from backend.services.jobs import JobService
from backend.services.kits import KitService
from backend.utils.documents import read_document
from backend.utils.responses import AppError

MASTER = "# דנה לוי\nסטודנטית לתכנות עם ניסיון בפרויקטים\n## מיומנויות\n- Python, SQL, Git"
RESUME = "# דנה לוי\nסטודנטית לתכנות\n## מיומנויות\n### פרויקט\n- פיתוח ב-Python עם Docker ובסיסי נתונים"


def kit(**changes):
    values = {"job_id": 1, "resume": RESUME, "recruiter_message": "שלום, אשמח להגיש מועמדות למשרה",
              "match_summary": "מתאים: Python. חסר: ניסיון בעבודה"}
    return KitIn(**{**values, **changes})


@pytest.fixture
def system(tmp_path):
    db = Database(tmp_path / "test.db")
    jobs = JobService(db)
    jobs.add_company(CompanyIn(name="Demo / Ltd: ..\\x"))
    jobs.add_job(JobIn(company_id=1, title="Junior Developer", url="https://example.com/1", description="Python"))
    return tmp_path, jobs, KitService(db)


def code_of(action):
    with pytest.raises(AppError) as error:
        action()
    return error.value.code


def test_kit_is_saved_in_its_own_folder(system):
    root, _, kits = system
    kits.set_master_cv(CvIn(content=MASTER))
    first, second = kits.create_kit(kit()), kits.create_kit(kit())
    assert (first["version"], second["version"]) == (1, 2) and first["folder"] != second["folder"]
    folder = Path(first["folder"])
    assert folder.parent == root.resolve() / "kits"  # a strange company name cannot escape the folder
    assert first["files"] == ["apply_link.url", "job_description.txt", "match_summary.txt",
                              "recruiter_message.txt", "resume.docx"]
    text = [p.text for p in Document(str(folder / "resume.docx")).paragraphs]
    assert text[0] == "דנה לוי" and "פיתוח ב-Python עם Docker ובסיסי נתונים" in text
    assert kits.get_kit(1)["version"] == 2


def test_words_that_are_not_in_the_cv_are_reported(system):
    _, _, kits = system
    kits.set_master_cv(CvIn(content=MASTER))
    assert kits.create_kit(kit())["check_with_user"] == ["Docker"]


def test_kit_needs_a_cv_a_job_and_no_blanks(system):
    _, jobs, kits = system
    assert code_of(lambda: kits.create_kit(kit())) == "NO_MASTER_CV"
    kits.set_master_cv(CvIn(content=MASTER))
    assert code_of(lambda: kits.create_kit(kit(job_id=9))) == "JOB_NOT_FOUND"
    assert code_of(lambda: kits.create_kit(kit(resume=RESUME + "\n[השלימי: טלפון]"))) == "BLANKS_LEFT"
    assert code_of(lambda: kits.get_kit(1)) == "KIT_NOT_FOUND"
    kits.create_kit(kit())
    assert code_of(lambda: jobs.remove_company(1)) == "HAS_APPLICATIONS"


def test_newest_cv_is_used(system):
    _, _, kits = system
    kits.set_master_cv(CvIn(content=MASTER))
    assert kits.set_master_cv(CvIn(content=MASTER + "\n- [השלימי: אנגלית]"))["version"] == 2
    assert kits.get_master_cv()["blanks_to_fill"] == ["[השלימי: אנגלית]"]


def test_example_cv_can_be_read():
    text = read_document(Path(__file__).parents[1] / "examples" / "my_cv.md")
    assert text.startswith("# ")
