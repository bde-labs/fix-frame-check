from array import array
from bisect import bisect_left
from typing import List, Optional

from .model import LENGTH_TO_DATA


class _ByteIndex:
    """Lookup exact wire-byte slices in O(1) for ASCII 1-char delimiters or O(log n) via lazy prefix sums."""

    def __init__(self, text: str, delim: str, enc: str) -> None:
        self._text = text
        self._delim = delim
        self._enc = enc
        self._one_to_one = len(delim) == 1 and text.isascii()
        self._c_off: Optional[array] = None
        self._b_off: Optional[array] = None
        self._bad: List[int] = []

    def _build(self) -> None:
        text, delim, enc = self._text, self._delim, self._enc
        dlen = len(delim)
        c_off = array("I", [0])
        b_off = array("I", [0])
        bad: List[int] = []
        total = 0
        i = 0
        n = len(text)
        while i < n:
            if text.startswith(delim, i):
                total += 1
                i += dlen
            else:
                try:
                    total += len(text[i].encode(enc))
                except UnicodeEncodeError:
                    bad.append(i)
                    total += 1
                i += 1
            c_off.append(i)
            b_off.append(total)
        self._c_off = c_off
        self._b_off = b_off
        self._bad = bad

    def take(self, start: int, count: int) -> Optional[int]:
        if self._one_to_one:
            stop = start + count
            return stop if stop <= len(self._text) else None
        if self._c_off is None:
            self._build()
        assert self._c_off is not None and self._b_off is not None
        idx = bisect_left(self._c_off, start)
        if idx >= len(self._c_off) or self._c_off[idx] != start:
            return None
        target = self._b_off[idx] + count
        if target > self._b_off[-1]:
            return None
        end_idx = bisect_left(self._b_off, target, idx)
        if end_idx >= len(self._b_off) or self._b_off[end_idx] != target:
            return None
        stop = self._c_off[end_idx]
        if self._bad and bisect_left(self._bad, start) != bisect_left(self._bad, stop):
            return None
        return stop


def _data_field_end(text: str, pos: int, eq: int, end: int, prev_tag: Optional[str], prev_val: Optional[str], delim: str, index: _ByteIndex) -> int:
    tag = text[pos:pos + eq]
    if (
        prev_tag is not None
        and prev_tag in LENGTH_TO_DATA
        and tag == LENGTH_TO_DATA[prev_tag]
        and prev_val is not None
        and prev_val.isascii()
        and prev_val.isdigit()
        and len(prev_val) <= 9
    ):
        stop = index.take(pos + eq + 1, int(prev_val))
        if stop is not None and text.startswith(delim, stop):
            return stop
    return end


def split_messages(line: str, delim: str, enc: str = "latin-1") -> List[str]:
    """Split one log line into messages; a new one starts at delim+8= right after a closed 10= field."""
    out: List[str] = []
    start = 0
    pos = 0
    prev_tag: Optional[str] = None
    prev_val: Optional[str] = None
    index = _ByteIndex(line, delim, enc)
    while pos < len(line):
        end = line.find(delim, pos)
        if end == -1:
            end = len(line)
        eq = line.find("=", pos, end)
        if eq != -1:
            rel_eq = eq - pos
            tag = line[pos:eq]
            end = _data_field_end(line, pos, rel_eq, end, prev_tag, prev_val, delim, index)
            val = line[eq + 1:end]
            if tag == "10" and line.startswith(delim, end) and line.startswith("8=", end + len(delim)):
                next_start = end + len(delim)
                out.append(line[start:next_start])
                start = next_start
                pos = next_start
                prev_tag, prev_val = None, None
                continue
            prev_tag, prev_val = tag, val
        else:
            prev_tag, prev_val = None, None
        pos = end + len(delim)
    out.append(line[start:])
    return out


def find_trailer(msg: str, delim: str, enc: str) -> int:
    """Start index of the last top-level 10= field outside length-prefixed data payloads, else -1."""
    pos = 0
    trailer = -1
    prev_tag: Optional[str] = None
    prev_val: Optional[str] = None
    index = _ByteIndex(msg, delim, enc)
    while pos < len(msg):
        end = msg.find(delim, pos)
        if end == -1:
            end = len(msg)
        eq = msg.find("=", pos, end)
        if eq != -1:
            rel_eq = eq - pos
            tag = msg[pos:eq]
            end = _data_field_end(msg, pos, rel_eq, end, prev_tag, prev_val, delim, index)
            val = msg[eq + 1:end]
            if tag == "10":
                trailer = pos
            prev_tag, prev_val = tag, val
        else:
            prev_tag, prev_val = None, None
        pos = end + len(delim)
    return trailer


def wire_bytes(text: str, delim: str, enc: str) -> bytes:
    """The bytes a sender would put on the wire: every delimiter is one SOH byte."""
    return text.replace(delim, chr(1)).encode(enc)


def wire_len(text: str, delim: str, enc: str) -> int:
    return len(wire_bytes(text, delim, enc))


def wire_sum(text: str, delim: str, enc: str) -> int:
    return sum(wire_bytes(text, delim, enc)) % 256


def take_bytes(text: str, start: int, count: int, delim: str, enc: str) -> Optional[int]:
    """Index just after the characters that fill exactly count wire bytes from start, else None."""
    total = 0
    i = start
    while total < count and i < len(text):
        if text.startswith(delim, i):
            total += 1
            i += len(delim)
        else:
            total += len(text[i].encode(enc))
            i += 1
    return i if total == count else None


def shown(text: str) -> str:
    """A short, printable form of a piece of input for messages."""
    chars = "".join(c if 32 <= ord(c) < 127 else "<U+%04X>" % ord(c) for c in text[:30])
    return "'%s%s'" % (chars, "..." if len(text) > 30 else "")
