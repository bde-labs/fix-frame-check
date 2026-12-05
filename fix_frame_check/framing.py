from typing import List, Optional


def split_messages(line: str, delim: str) -> List[str]:
    """Split one log line into messages; a new one starts at delim+8= right after a closed 10= field."""
    out: List[str] = []
    start = 0
    pos = 0
    marker = delim + "8="
    while True:
        found = line.find(marker, pos)
        if found == -1:
            break
        before = line.rfind(delim, start, found)
        if line.startswith("10=", before + len(delim) if before != -1 else start):
            out.append(line[start:found + len(delim)])
            start = found + len(delim)
        pos = found + 1
    out.append(line[start:])
    return out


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
