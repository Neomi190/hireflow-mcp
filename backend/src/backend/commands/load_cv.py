"""Save a CV from a file:  uv run python -m backend.commands.load_cv my_cv.docx"""

import sys
from pathlib import Path

from ..models.database import Database
from ..models.schemas import CvIn
from ..services.kits import KitService
from ..utils.documents import read_document


def main() -> None:
    if len(sys.argv) != 2:
        sys.exit("Usage: uv run python -m backend.commands.load_cv <file.docx | file.md | file.txt>")
    try:
        result = KitService(Database()).set_master_cv(CvIn(content=read_document(Path(sys.argv[1]))))
    except (OSError, ValueError) as error:
        sys.exit(f"The CV was not saved: {error}")
    print(f"CV saved (version {result['version']}). Blanks left to fill: {len(result['blanks_to_fill'])}")


if __name__ == "__main__":
    main()
