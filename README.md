# fix-frame-check

Check the framing of FIX tag=value log lines, including BodyLength and CheckSum.

[![Checks](https://github.com/bde-labs/fix-frame-check/actions/workflows/checks.yml/badge.svg)](https://github.com/bde-labs/fix-frame-check/actions/workflows/checks.yml) ![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue) ![Zero Dependencies](https://img.shields.io/badge/dependencies-none-brightgreen) ![MIT License](https://img.shields.io/badge/license-MIT-green)

## Quickstart

Run directly with `uvx` or install with `pipx` (Python 3.9+, zero dependencies):

```sh
# Run without installing. Pass a log file on your machine.
uvx --from git+https://github.com/bde-labs/fix-frame-check fix-frame-check path/to/log.txt

# Or install as a CLI command, then pass a local file
pipx install git+https://github.com/bde-labs/fix-frame-check
fix-frame-check --delim pipe path/to/log.txt

# Or clone the repository and run on a bundled sample
git clone https://github.com/bde-labs/fix-frame-check.git && cd fix-frame-check
python3 -B -m fix_frame_check samples/clean-pipe.log
```

`uvx` and `pipx` do not ship the bundled samples. Pass a file that already exists on your machine. After you clone the repository, `samples/clean-pipe.log` exits 0:

```
samples/clean-pipe.log: 4 messages, 0 errors, 0 warnings
```

Flags are `--delim soh|pipe|caret-a|auto`, `--encoding latin-1|utf-8`, `--groups FILE`, and `--json`. Exit 1 if any finding is an `error`, 0 otherwise, and 2 if an input cannot be read or the arguments are wrong.

An offline checker for the envelope of FIX tag=value log lines. It recomputes BodyLength (tag 9) and CheckSum (tag 10) from the bytes, and flags header order, duplicate tags, repeating-group counts, bad tags and length-prefixed data fields that do not fit. It reads only the log files you name, never opens a socket and prints a plain-words reason for every finding.

**This checks framing only.** It does not check session sequencing, resends, business validity or any venue's rules, and it gives no trading or investment advice. All sample messages are invented (CompIDs `BUYSIDE1` and `SELLSIDE1`, symbol `TEST1`).

```
python3 -B -m fix_frame_check [--delim soh|pipe|caret-a|auto] [--encoding latin-1|utf-8] [--groups FILE] [--json] LOG...
```

- A log holds one message per line, or messages joined with no newline. A new message starts where `8=` follows a closed `10=` field.
- `--delim auto` (the default) picks the first of SOH, `|` or `^A` found in the first line of each log. A displayed `|` or `^A` counts as one byte in length and checksum math, as SOH would on the wire.
- Logs are UTF-8 text. `--encoding` is the wire encoding used to count bytes: `latin-1` (the default; a character outside it is an error) or `utf-8`.
- `--groups FILE` is a small JSON object that maps a NumInGroup tag to its first tag and member tags, for example `{"453": ["448", "447", "452"]}`. The built-in default covers 453 and 78 only, as a demonstration.
- A message longer than 20000 characters is reported as one error and not checked. A log may be at most 8388608 bytes.
- Length-prefixed data fields (95 to 96, 212 to 213, 90 to 91, 93 to 89) are read by their declared byte count, so the data may contain the delimiter.

Output is one line per finding, `<log>:<msg#> <check-id> <severity>: <message>`, then one summary line per log. `--json` prints the findings as a JSON list instead. Exit 1 if any finding is an `error`, 0 otherwise, 2 if an input cannot be read or the arguments are wrong.

Checks: `header-order`, `body-length`, `checksum`, `tags-and-data`. Rules follow the public field definitions (FIXimate tags 8, 9, 35, 10 and 95); no text from the standard and no data dictionary is copied. A BeginString outside `FIX.4.0` to `FIX.4.4` and `FIXT.1.1` is a warning, not an error, because it is not certain which older profiles are still valid.

## Contributing

Bug reports and sanitized fixtures are welcome. Open an [issue](https://github.com/bde-labs/fix-frame-check/issues) or start a [discussion](https://github.com/bde-labs/fix-frame-check/discussions). Run `bash check` from the repository root to verify all tests offline.
