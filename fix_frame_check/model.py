from typing import Dict, List, NamedTuple, Optional

CHECKS = ("header-order", "body-length", "checksum", "tags-and-data")
BEGIN_STRINGS = ("FIX.4.0", "FIX.4.1", "FIX.4.2", "FIX.4.3", "FIX.4.4", "FIXT.1.1")
LENGTH_TO_DATA: Dict[str, str] = {"95": "96", "212": "213", "90": "91", "93": "89"}
DEFAULT_GROUPS: Dict[str, List[str]] = {"453": ["448", "447", "452"], "78": ["79", "80"]}
ENCODINGS = ("latin-1", "utf-8")
DELIMS = ("soh", "pipe", "caret-a", "auto")
DELIM_TEXT: Dict[str, str] = {"soh": chr(1), "pipe": "|", "caret-a": "^A"}
MAX_LOG_BYTES = 8 * 1024 * 1024
MAX_MESSAGE_CHARS = 20000


class Field(NamedTuple):
    tag: str
    value: Optional[str]
    start: int
    end: int


class Finding(NamedTuple):
    log: str
    msg: int
    check: str
    severity: str
    message: str
