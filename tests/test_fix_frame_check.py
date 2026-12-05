import io
import json
import unittest
from typing import Dict, List, Optional, Tuple

from fix_frame_check.cli import default_read, main

PIPE = "|"
SOH = chr(1)
EACUTE = chr(0xE9)
NOS = ["35=D", "49=BUYSIDE1", "56=SELLSIDE1", "34=2", "52=20261201-18:30:00", "11=ORD0001", "21=1", "55=TEST1", "54=1", "38=100", "40=2", "44=10.50"]
LOGON = ["35=A", "49=BUYSIDE1", "56=SELLSIDE1", "34=1", "52=20261201-18:29:00", "98=0", "108=30"]
QUOTED = "8=FIX.4.2|9=251|35=D|49=AFUNDMGR|56=ABROKER|34=2|52=2003061501:14:49|11=12345|1=111111|63=0|64=20030621|21=3|110=1000|111=50000|55=IBM|48=459200101|22=1|54=1|60=2003061501:14:49|38=5000|40=1|44=15.75|15=USD|59=0|10=127|"


def seal(prefix: str, delim: str, enc: str = "latin-1") -> str:
    return prefix + "10=%03d%s" % (sum(prefix.replace(delim, SOH).encode(enc)) % 256, delim)


def frame(fields: List[str], delim: str = PIPE, length: Optional[int] = None, enc: str = "latin-1") -> str:
    body = delim.join(fields) + delim
    size = len(body.replace(delim, SOH).encode(enc)) if length is None else length
    return seal("8=FIX.4.4%s9=%d%s%s" % (delim, size, delim, body), delim, enc)


def run(args: List[str], files: Optional[Dict[str, str]] = None) -> Tuple[int, str, str]:
    served = files or {}

    def read(path: str) -> bytes:
        return served[path].encode("utf-8") if path in served else default_read(path)

    out, err = io.StringIO(), io.StringIO()
    code = main(args, out, err, read)
    return code, out.getvalue(), err.getvalue()


def lines(text: str) -> List[str]:
    return text.splitlines()


class FixFrameCheckTests(unittest.TestCase):
    def test_clean_pipe_messages_pass(self) -> None:
        log = frame(LOGON) + "\n" + frame(NOS) + "\n"
        self.assertEqual(run(["m.log"], {"m.log": log}), (0, "m.log: 2 messages, 0 errors, 0 warnings\n", ""))

    def test_clean_soh_messages_pass(self) -> None:
        log = frame(LOGON, SOH) + "\n" + frame(NOS, SOH) + "\n"
        expected = (0, "m.log: 2 messages, 0 errors, 0 warnings\n", "")
        self.assertEqual(run(["m.log"], {"m.log": log}), expected)
        self.assertEqual(run(["--delim", "soh", "m.log"], {"m.log": log}), expected)

    def test_header_order_35_before_9(self) -> None:
        rest = "49=BUYSIDE1|56=SELLSIDE1|"
        log = seal("8=FIX.4.4|35=D|9=%d|%s" % (len(rest), rest), PIPE) + "\n"
        code, out, _ = run(["m.log"], {"m.log": log})
        self.assertEqual(code, 1)
        self.assertEqual(lines(out)[0], "m.log:1 header-order error: the first three tags must be 8, 9, 35 in that order (found '8', '35', '9')")

    def test_quoted_fix42_example_is_recomputed(self) -> None:
        code, out, _ = run(["m.log"], {"m.log": QUOTED + "\n"})
        self.assertEqual(code, 1)
        self.assertEqual(lines(out), [
            "m.log:1 body-length error: BodyLength declared 251, counted 196 (the declared length is larger than the bytes present)",
            "m.log:1 checksum error: CheckSum declared 127, computed 176",
            "m.log: 1 messages, 2 errors, 0 warnings",
        ])

    def test_huge_body_length_exits_1_without_traceback(self) -> None:
        log = frame(LOGON, length=9223372036854775807) + "\n"
        code, out, err = run(["m.log"], {"m.log": log})
        self.assertEqual((code, err), (1, ""))
        self.assertIn("body-length error: BodyLength declared 9223372036854775807, counted 68 (the declared length is larger", out)

    def test_body_length_one(self) -> None:
        code, out, _ = run(["m.log"], {"m.log": frame(LOGON, length=1) + "\n"})
        self.assertEqual(code, 1)
        self.assertEqual(lines(out)[0], "m.log:1 body-length error: BodyLength declared 1, counted 68 (the declared length is smaller than the first field after 9 alone)")

    def test_short_checksum_is_malformed(self) -> None:
        good = frame(LOGON)
        code, out, _ = run(["m.log"], {"m.log": good[:-7] + "10=7|\n"})
        self.assertEqual(code, 1)
        self.assertEqual(lines(out)[0], "m.log:1 checksum error: CheckSum '7' is not exactly three digits (for example 007)")
        self.assertEqual(run(["m.log"], {"m.log": seal("8=FIX.4.4|9=5|35=0|", PIPE) + "\n"})[0], 0)

    def test_duplicate_tag_55(self) -> None:
        code, out, _ = run(["m.log"], {"m.log": frame(NOS + ["55=TEST2"]) + "\n"})
        self.assertEqual(code, 1)
        self.assertEqual(lines(out)[0], "m.log:1 tags-and-data error: tag 55 appears twice (fields 10 and 15)")

    def test_repeating_group_counts(self) -> None:
        group = ["453=2", "448=PARTYA", "447=D", "452=1", "448=PARTYB", "447=D", "452=3"]
        self.assertEqual(run(["m.log"], {"m.log": frame(NOS + group) + "\n"})[0], 0)
        code, out, _ = run(["m.log"], {"m.log": frame(NOS + ["453=3"] + group[1:]) + "\n"})
        self.assertEqual(code, 1)
        self.assertEqual(lines(out)[0], "m.log:1 tags-and-data error: group 453 declares 3 entries but 2 were found")
        custom = {"g.json": json.dumps({"73": ["11", "55"]})}
        code, out, _ = run(["--groups", "g.json", "m.log"], dict(custom, **{"m.log": frame(["35=D", "73=2", "11=A", "55=X", "11=B", "55=Y"]) + "\n"}))
        self.assertEqual((code, out), (0, "m.log: 1 messages, 0 errors, 0 warnings\n"))

    def test_data_field_containing_delimiter_passes(self) -> None:
        self.assertEqual(run(["m.log"], {"m.log": frame(LOGON + ["95=5", "96=ab|cd"]) + "\n"})[0], 0)

    def test_data_field_containing_trailer_and_begin_string_does_not_split(self) -> None:
        payload = "ab|10=123|8=cd|ef"
        first = frame(LOGON + ["95=%d" % len(payload), "96=" + payload])
        self.assertEqual(run(["m.log"], {"m.log": first + "\n"}), (0, "m.log: 1 messages, 0 errors, 0 warnings\n", ""))
        concat = first + frame(NOS) + "\n"
        self.assertEqual(run(["m.log"], {"m.log": concat}), (0, "m.log: 2 messages, 0 errors, 0 warnings\n", ""))
        utf8_payload = "caf" + EACUTE + "|10=123|8=x"
        utf8_bytes = len(utf8_payload.replace("|", SOH).encode("utf-8"))
        utf8_msg = frame(LOGON + ["95=%d" % utf8_bytes, "96=" + utf8_payload], enc="utf-8") + "\n"
        self.assertEqual(run(["--encoding", "utf-8", "m.log"], {"m.log": utf8_msg}), (0, "m.log: 1 messages, 0 errors, 0 warnings\n", ""))

    def test_repeated_oversized_data_lengths_do_not_go_quadratic(self) -> None:
        huge_pipe = "8=FIX.4.4|9=1|35=A|" + "95=999999999|96=x|" * 2000 + "10=000|\n"
        code, out, err = run(["m.log"], {"m.log": huge_pipe})
        self.assertEqual((code, err), (1, ""))
        self.assertIn("longer than 20000 characters", out)

        huge_caret = "8=FIX.4.4^A9=1^A35=A^A" + "95=10000^A96=x^A" * 2000 + "10=000^A\n"
        code2, out2, err2 = run(["--delim", "caret-a", "m.log"], {"m.log": huge_caret})
        self.assertEqual((code2, err2), (1, ""))
        self.assertIn("longer than 20000 characters", out2)

    def test_data_field_without_length_tag_rejected(self) -> None:
        for len_tag, data_tag in (("95", "96"), ("212", "213"), ("90", "91"), ("93", "89")):
            code, out, _ = run(["m.log"], {"m.log": frame(LOGON + ["%s=abc" % data_tag]) + "\n"})
            self.assertEqual(code, 1)
            self.assertEqual(
                lines(out)[0],
                "m.log:1 tags-and-data error: data tag %s is not preceded by length tag %s" % (data_tag, len_tag),
            )
        code, out, _ = run(["m.log"], {"m.log": frame(LOGON + ["95=3", "213=abc"]) + "\n"})
        self.assertEqual(code, 1)
        self.assertEqual(lines(out)[:2], [
            "m.log:1 tags-and-data error: length tag 95 is not followed by data tag 96",
            "m.log:1 tags-and-data error: data tag 213 is not preceded by length tag 212",
        ])

    def test_data_field_runs_past_trailer(self) -> None:
        code, out, _ = run(["m.log"], {"m.log": frame(LOGON + ["95=50", "96=ab"]) + "\n"})
        self.assertEqual(code, 1)
        self.assertEqual(lines(out)[0], "m.log:1 tags-and-data error: data field 96 declares 50 bytes, which runs past the 10= field")
        code, out, _ = run(["m.log"], {"m.log": frame(LOGON + ["95=3", "96=ab|cd"]) + "\n"})
        self.assertEqual(code, 1)
        self.assertEqual(lines(out)[0], "m.log:1 tags-and-data error: data field 96 is not followed by a delimiter")

    def test_non_numeric_tag(self) -> None:
        code, out, _ = run(["m.log"], {"m.log": frame(LOGON + ["12a=1"]) + "\n"})
        self.assertEqual(code, 1)
        self.assertEqual(lines(out)[0], "m.log:1 tags-and-data error: tag '12a' is not 1 to 9 digits")
        code, out, _ = run(["m.log"], {"m.log": frame(LOGON + ["1234567890=1"]) + "\n"})
        self.assertEqual(lines(out)[0], "m.log:1 tags-and-data error: tag '1234567890' is not 1 to 9 digits")

    def test_utf8_encoding_changes_counted_length(self) -> None:
        fields = LOGON + ["58=caf" + EACUTE]
        log = frame(fields, enc="utf-8") + "\n"
        self.assertEqual(run(["--encoding", "utf-8", "m.log"], {"m.log": log})[0], 0)
        code, out, _ = run(["m.log"], {"m.log": log})
        self.assertEqual(code, 1)
        self.assertEqual(lines(out)[0], "m.log:1 body-length error: BodyLength declared 77, counted 76 (the declared length is larger than the bytes present)")
        code, out, _ = run(["m.log"], {"m.log": frame(LOGON + ["58=" + chr(0x20AC)], enc="utf-8") + "\n"})
        self.assertEqual((code, lines(out)[0]), (1, "m.log:1 tags-and-data error: a character cannot be encoded as latin-1 (try --encoding utf-8)"))

    def test_unreadable_input_exits_2(self) -> None:
        self.assertEqual(run(["no-such-file.log"]), (2, "", "error: cannot read no-such-file.log\n"))
        self.assertEqual(run(["m.log"], {"m.log": "\n\n"}), (2, "", "error: m.log holds no messages\n"))
        self.assertEqual(run(["m.log"], {"m.log": "no delimiter here\n"}), (2, "", "error: cannot detect the delimiter in m.log\n"))
        self.assertEqual(run(["--groups", "g.json", "m.log"], {"m.log": frame(LOGON) + "\n", "g.json": "[1]"}), (2, "", "error: g.json is not a valid groups file\n"))
        usage = "error: expected [--delim soh|pipe|caret-a|auto] [--encoding latin-1|utf-8] [--groups FILE] [--json] LOG...\n"
        for args in ([], ["--json"], ["--delim", "tab", "m.log"], ["--bogus", "m.log"], ["--json", "--json", "m.log"]):
            self.assertEqual(run(args), (2, "", usage))
        served: Dict[str, str] = {}
        self.assertEqual(run(["good.log", "missing.log"], dict(served, **{"good.log": frame(LOGON) + "\n"})), (2, "", "error: cannot read missing.log\n"))

    def test_begin_string_warning_and_missing_trailer(self) -> None:
        log = seal("8=FIX.5.0|9=5|35=0|", PIPE) + "\n"
        code, out, _ = run(["m.log"], {"m.log": log})
        self.assertEqual(code, 0)
        self.assertEqual(lines(out)[0], "m.log:1 header-order warning: BeginString 'FIX.5.0' is not one of FIX.4.0, FIX.4.1, FIX.4.2, FIX.4.3, FIX.4.4, FIXT.1.1")
        code, out, _ = run(["m.log"], {"m.log": "8=FIX.4.4|9=5|35=A|\n"})
        self.assertEqual(code, 1)
        self.assertEqual(lines(out)[0], "m.log:1 header-order error: the last tag must be 10 (found '35')")

    def test_empty_value_and_missing_equals(self) -> None:
        code, out, _ = run(["m.log"], {"m.log": frame(LOGON + ["58=", "oops"]) + "\n"})
        self.assertEqual(code, 1)
        self.assertEqual(lines(out)[:2], [
            "m.log:1 tags-and-data error: tag 58 has an empty value",
            "m.log:1 tags-and-data error: field 11 has no '=' ('oops')",
        ])

    def test_concatenated_messages_and_caret_delimiter(self) -> None:
        log = frame(LOGON, "^A") + frame(NOS, "^A") + "\n"
        self.assertEqual(run(["m.log"], {"m.log": log}), (0, "m.log: 2 messages, 0 errors, 0 warnings\n", ""))
        bad = frame(LOGON) + frame(NOS, length=3) + frame(LOGON) + "\n"
        code, out, _ = run(["--delim", "pipe", "m.log"], {"m.log": bad})
        self.assertEqual(code, 1)
        self.assertEqual(lines(out)[0].split(" ")[0], "m.log:2")
        self.assertEqual(lines(out)[-1], "m.log: 3 messages, 1 errors, 0 warnings")

    def test_overlong_message_is_not_checked(self) -> None:
        code, out, _ = run(["m.log"], {"m.log": frame(LOGON + ["58=" + "x" * 20000]) + "\n"})
        self.assertEqual(code, 1)
        self.assertEqual(lines(out)[0], "m.log:1 tags-and-data error: the message is longer than 20000 characters and was not checked")

    def test_json_output(self) -> None:
        code, out, _ = run(["--json", "m.log"], {"m.log": frame(LOGON, length=9) + "\n"})
        self.assertEqual(code, 1)
        self.assertEqual(json.loads(out), [{"log": "m.log", "msg": 1, "check": "body-length", "severity": "error", "message": "BodyLength declared 9, counted 68 (the declared length is smaller than the bytes present)"}])
        self.assertEqual(run(["--json", "m.log"], {"m.log": frame(LOGON) + "\n"}), (0, "[]\n", ""))

    def test_committed_samples(self) -> None:
        self.assertEqual(run(["samples/clean-pipe.log"]), (0, "samples/clean-pipe.log: 4 messages, 0 errors, 0 warnings\n", ""))
        self.assertEqual(run(["samples/clean-concat.log"]), (0, "samples/clean-concat.log: 2 messages, 0 errors, 0 warnings\n", ""))
        code, out, _ = run(["samples/bad-frames.log"])
        self.assertEqual(code, 1)
        self.assertEqual(len(lines(out)), 7)
        self.assertEqual(lines(out)[-1], "samples/bad-frames.log: 6 messages, 6 errors, 0 warnings")


if __name__ == "__main__":
    unittest.main()
