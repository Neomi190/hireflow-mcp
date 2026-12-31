"""The tests never open the real browser."""

import os

os.environ["HIREFLOW_AUTO_OPEN"] = "0"
