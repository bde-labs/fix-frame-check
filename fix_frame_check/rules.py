import re
from typing import Callable, Dict, List, Optional, Set, Tuple

from .framing import find_trailer, shown, take_bytes, wire_len, wire_sum
from .model import BEGIN_STRINGS, CHECKS, LENGTH_TO_DATA, MAX_MESSAGE_CHARS, Field

TAG_RE = re.compile(r"[0-9]{1,9}")
DIGITS_RE = re.compile(r"[0-9]+")
CHECKSUM_RE = re.compile(r"[0-9]{3}")
MAX_NUMBER_DIGITS = 40
Item = Tuple[str, str, str]
Adder = Callable[[str, str, str], None]
DATA_TO_LENGTH: Dict[str, str] = {v: k for k, v in LENGTH_TO_DATA.items()}


def parse_fields(msg: str, delim: str, enc: str, limit: int, add: Adder) -> List[Field]:
    fields: List[Field] = []
    pos = 0
    while pos < len(msg):
        end = msg.find(delim, pos)
        if end == -1:
            end = len(msg)
        raw = msg[pos:end]
        eq = raw.find("=")
        prev = fields[-1] if fields else None
        if prev is not None and prev.tag in LENGTH_TO_DATA and (eq == -1 or raw[:eq] != LENGTH_TO_DATA[prev.tag]):
            add("tags-and-data", "error", "length tag %s is not followed by data tag %s" % (prev.tag, LENGTH_TO_DATA[prev.tag]))
        if eq == -1:
            add("tags-and-data", "error", "field %d has no '=' (%s)" % (len(fields) + 1, shown(raw)))
            fields.append(Field(raw, None, pos, end))
            pos = end + len(delim)
            continue
        tag, value = raw[:eq], raw[eq + 1:]
        by_length = False
        if tag in DATA_TO_LENGTH:
            expected_len = DATA_TO_LENGTH[tag]
            if prev is None or prev.tag != expected_len:
                add("tags-and-data", "error", "data tag %s is not preceded by length tag %s" % (tag, expected_len))
            elif prev.value is not None and DIGITS_RE.fullmatch(prev.value) and len(prev.value) <= 9:
                stop = take_bytes(msg, pos + eq + 1, int(prev.value), delim, enc)
                if stop is None or stop > limit:
                    add("tags-and-data", "error", "data field %s declares %s bytes, which runs past the 10= field" % (tag, prev.value))
                elif not msg.startswith(delim, stop):
                    add("tags-and-data", "error", "data field %s is not followed by a delimiter" % tag)
                else:
                    value, end, by_length = msg[pos + eq + 1:stop], stop, True
        if not TAG_RE.fullmatch(tag):
            add("tags-and-data", "error", "tag %s is not 1 to 9 digits" % shown(tag))
        elif value == "" and not by_length:
            add("tags-and-data", "error", "tag %s has an empty value" % tag)
        elif tag in LENGTH_TO_DATA and not (DIGITS_RE.fullmatch(value) and len(value) <= 9):
            add("tags-and-data", "error", "length tag %s value %s is not a number" % (tag, shown(value)))
        fields.append(Field(tag, value, pos, end))
        pos = end + len(delim)
    if not msg.endswith(delim):
        add("tags-and-data", "error", "the last field is not terminated by the delimiter")
    return fields


def check_groups(fields: List[Field], groups: Dict[str, List[str]], add: Adder) -> None:
    seen: Dict[str, int] = {}
    i = 0
    while i < len(fields):
        field = fields[i]
        i += 1
        if field.value is None or not TAG_RE.fullmatch(field.tag):
            continue
        if field.tag in seen:
            add("tags-and-data", "error", "tag %s appears twice (fields %d and %d)" % (field.tag, seen[field.tag], i))
        else:
            seen[field.tag] = i
        if field.tag not in groups:
            continue
        members = groups[field.tag]
        declared: Optional[int] = None
        if DIGITS_RE.fullmatch(field.value) and len(field.value) <= 6:
            declared = int(field.value)
        else:
            add("tags-and-data", "error", "group count tag %s value %s is not a count" % (field.tag, shown(field.value)))
        entries = 0
        current: Set[str] = set()
        while i < len(fields) and fields[i].tag in members:
            tag = fields[i].tag
            if tag == members[0]:
                entries += 1
                current = set()
            elif entries == 0:
                add("tags-and-data", "error", "group %s member %s comes before the first tag %s" % (field.tag, tag, members[0]))
            if tag in current:
                add("tags-and-data", "error", "tag %s appears twice in one entry of group %s" % (tag, field.tag))
            current.add(tag)
            i += 1
        if declared is not None and declared != entries:
            add("tags-and-data", "error", "group %s declares %d entries but %d were found" % (field.tag, declared, entries))


def check_message(msg: str, delim: str, enc: str, groups: Dict[str, List[str]]) -> List[Item]:
    if len(msg) > MAX_MESSAGE_CHARS:
        return [("tags-and-data", "error", "the message is longer than %d characters and was not checked" % MAX_MESSAGE_CHARS)]
    try:
        msg.encode(enc)
    except UnicodeEncodeError:
        return [("tags-and-data", "error", "a character cannot be encoded as %s (try --encoding utf-8)" % enc)]
    found: Dict[str, List[Item]] = {c: [] for c in CHECKS}

    def add(check: str, severity: str, text: str) -> None:
        found[check].append((check, severity, text))

    trailer = find_trailer(msg, delim, enc)
    limit = trailer - len(delim) if trailer > 0 else (0 if trailer == 0 else len(msg))
    fields = parse_fields(msg, delim, enc, limit, add)
    check_groups(fields, groups, add)
    tags = [f.tag for f in fields]
    if tags[:3] != ["8", "9", "35"]:
        add("header-order", "error", "the first three tags must be 8, 9, 35 in that order (found %s)" % ", ".join(shown(t) for t in tags[:3]))
    if not fields or fields[-1].tag != "10":
        add("header-order", "error", "the last tag must be 10 (found %s)" % (shown(fields[-1].tag) if fields else "nothing"))
    begin = next((f.value for f in fields if f.tag == "8"), None)
    if begin is not None and begin not in BEGIN_STRINGS:
        add("header-order", "warning", "BeginString %s is not one of %s" % (shown(begin), ", ".join(BEGIN_STRINGS)))
    length_field = next((f for f in fields if f.tag == "9"), None)
    if length_field is None:
        add("body-length", "error", "there is no BodyLength (9) field")
    elif trailer != -1:
        text = length_field.value or ""
        body_start = length_field.end + len(delim)
        if not DIGITS_RE.fullmatch(text):
            add("body-length", "error", "BodyLength %s is not a number" % shown(text))
        elif len(text) > MAX_NUMBER_DIGITS:
            add("body-length", "error", "BodyLength has more than %d digits" % MAX_NUMBER_DIGITS)
        elif body_start > trailer:
            add("body-length", "error", "the BodyLength field is not before the 10= field")
        else:
            declared = int(text)
            counted = wire_len(msg[body_start:trailer], delim, enc)
            if declared != counted:
                first = msg.find(delim, body_start)
                first_len = wire_len(msg[body_start:first + len(delim)], delim, enc) if first != -1 else counted
                how = "larger than the bytes present" if declared > counted else ("smaller than the first field after 9 alone" if declared < first_len else "smaller than the bytes present")
                add("body-length", "error", "BodyLength declared %d, counted %d (the declared length is %s)" % (declared, counted, how))
    if trailer != -1:
        stop = msg.find(delim, trailer)
        text = msg[trailer + 3:stop if stop != -1 else len(msg)]
        if not CHECKSUM_RE.fullmatch(text):
            add("checksum", "error", "CheckSum %s is not exactly three digits (for example 007)" % shown(text))
        else:
            computed = "%03d" % wire_sum(msg[:trailer], delim, enc)
            if text != computed:
                add("checksum", "error", "CheckSum declared %s, computed %s" % (text, computed))
    return [item for check in CHECKS for item in found[check]]
