"""
Where the package keeps its files.

Code and page templates stay next to this file. Everything the scripts download or create
(Data/, Data_Lookup/, Lookup/, Dashboard.html) goes to the working folder:
    NSE_LOOKUP_HOME environment variable, or ~/NSE-Stock-Lookup if it is not set.
"""

import os
from pathlib import Path

CODE_DIR = Path(__file__).resolve().parent
HOME = Path(os.environ.get("NSE_LOOKUP_HOME") or Path.home() / "NSE-Stock-Lookup")
DATA_DIR = HOME / "Data"
