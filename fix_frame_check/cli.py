import json
import sys
from typing import Callable, Dict, List, NamedTuple, Optional, TextIO

from .framing import split_messages
from .model import DEFAULT_GROUPS, DELIM_TEXT, DELIMS, ENCODINGS, MAX_LOG_BYTES, Finding
from .rules import TAG_RE, check_message

USAGE = "expected [--delim soh|pipe|caret-a|auto] [--encoding latin-1|utf-8] [--groups FILE] [--json] LOG..."


class Options(NamedTuple):
    delim: str
    encoding: str
    groups: Optional[str]
    as_json: bool
    logs: List[str]


class UsageError(Exception):
    pass


def parse_args(argv: List[str]) -> Options:
    delim, encoding, groups, as_json = "auto", "latin-1", None, False
    seen_flags: List[str] = []
    logs: List[str] = []
    i = 0
    while i < len(argv):
        arg = argv[i]
        if arg in ("--delim", "--encoding", "--groups"):
            if arg in seen_flags or i + 1 >= len(argv):
                raise UsageError(USAGE)
            seen_flags.append(arg)
            value = argv[i + 1]
            i += 2
            if arg == "--delim" and value in DELIMS:
                delim = value
            elif arg == "--encoding" and value in ENCODINGS:
                encoding = value
            elif arg == "--groups":
                groups = value
            else:
                raise UsageError(USAGE)
        elif arg == "--json":
            if as_json:
                raise UsageError(USAGE)
            as_json = True
            i += 1
        elif arg.startswith("--"):
            raise UsageError(USAGE)
        else:
            logs.append(arg)
            i += 1
    if not logs:
        raise UsageError(USAGE)
    return Options(delim, encoding, groups, as_json, logs)


def default_read(path: str) -> bytes:
    with open(path, "rb") as handle:
        return handle.read(MAX_LOG_BYTES + 1)


def read_text(path: str, read: Callable[[str], bytes]) -> str:
    try:
        data = read(path)
    except OSError:
        raise UsageError("cannot read %s" % path)
    if len(data) > MAX_LOG_BYTES:
        raise UsageError("%s is larger than %d bytes" % (path, MAX_LOG_BYTES))
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        raise UsageError("%s is not valid UTF-8 text" % path)


def reject_constant(name: str) -> None:
    raise ValueError(name)


def load_groups(path: Optional[str], read: Callable[[str], bytes]) -> Dict[str, List[str]]:
    if path is None:
        return DEFAULT_GROUPS
    try:
        data = json.loads(read_text(path, read), parse_constant=reject_constant)
    except ValueError:
        raise UsageError("%s is not a valid groups file" % path)
    ok = isinstance(data, dict) and 0 < len(data) <= 50
    if ok:
        for key, members in data.items():
            ok = ok and TAG_RE.fullmatch(key) is not None and isinstance(members, list) and 0 < len(members) <= 20
            ok = ok and all(isinstance(m, str) and TAG_RE.fullmatch(m) is not None for m in members)
    if not ok:
        raise UsageError("%s is not a valid groups file" % path)
    return data


def pick_delim(choice: str, first_line: str, path: str) -> str:
    if choice != "auto":
        return DELIM_TEXT[choice]
    spots = [(first_line.find(text), text) for text in DELIM_TEXT.values() if text in first_line]
    if not spots:
        raise UsageError("cannot detect the delimiter in %s" % path)
    return min(spots)[1]


def scan_log(path: str, options: Options, groups: Dict[str, List[str]], read: Callable[[str], bytes]) -> List[Finding]:
    lines = [line[:-1] if line.endswith(chr(13)) else line for line in read_text(path, read).split("\n")]
    lines = [line for line in lines if line != ""]
    if not lines:
        raise UsageError("%s holds no messages" % path)
    delim = pick_delim(options.delim, lines[0], path)
    findings: List[Finding] = []
    count = 0
    for line in lines:
        for msg in split_messages(line, delim, options.encoding):
            count += 1
            for check, severity, text in check_message(msg, delim, options.encoding, groups):
                findings.append(Finding(path, count, check, severity, text))
    findings.append(Finding(path, count, "summary", "info", ""))
    return findings


def render_text(findings: List[Finding]) -> str:
    out: List[str] = []
    for path in dict.fromkeys(f.log for f in findings):
        mine = [f for f in findings if f.log == path]
        for f in mine:
            if f.check != "summary":
                out.append("%s:%d %s %s: %s" % (f.log, f.msg, f.check, f.severity, f.message))
        errors = sum(1 for f in mine if f.severity == "error")
        warnings = sum(1 for f in mine if f.severity == "warning")
        out.append("%s: %d messages, %d errors, %d warnings" % (path, mine[-1].msg, errors, warnings))
    return "\n".join(out) + "\n"


def render_json(findings: List[Finding]) -> str:
    rows = [{"log": f.log, "msg": f.msg, "check": f.check, "severity": f.severity, "message": f.message} for f in findings if f.check != "summary"]
    return json.dumps(rows, indent=2) + "\n"


def main(argv: List[str], out: Optional[TextIO] = None, err: Optional[TextIO] = None, read: Callable[[str], bytes] = default_read) -> int:
    out = out if out is not None else sys.stdout
    err = err if err is not None else sys.stderr
    try:
        options = parse_args(argv)
        groups = load_groups(options.groups, read)
        findings: List[Finding] = []
        for path in options.logs:
            findings.extend(scan_log(path, options, groups, read))
    except UsageError as exc:
        err.write("error: %s\n" % exc)
        return 2
    out.write(render_json(findings) if options.as_json else render_text(findings))
    return 1 if any(f.severity == "error" for f in findings) else 0

def main_cli() -> int:
    return main(sys.argv[1:])
