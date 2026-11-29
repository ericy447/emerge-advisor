#!/usr/bin/env python3
# emerge-advisor entry point: CLI parsing and text output.

import os
import sys

from core import DEFAULT_CONFIG, VERSION, analyze, run_emerge


def parse_args(argv):
    opts = {
        "args": [],
        "test": None,
        "config": DEFAULT_CONFIG,
        "help": False,
        "version": False,
        "error": None,
    }
    i = 0
    while i < len(argv):
        arg = argv[i]
        if arg in ("-h", "--help"):
            opts["help"] = True
            opts["args"].append(arg)
        elif arg in ("-V", "--version"):
            opts["version"] = True
            opts["args"].append(arg)
        elif arg in ("--test", "--portage-config"):
            if i + 1 >= len(argv):
                opts["error"] = arg + " needs a value"
                return opts
            i += 1
            if arg == "--test":
                opts["test"] = argv[i]
            else:
                opts["config"] = argv[i]
        elif arg.startswith("--test="):
            opts["test"] = arg.split("=", 1)[1]
        elif arg.startswith("--portage-config="):
            opts["config"] = arg.split("=", 1)[1]
        elif arg == "--":
            opts["args"].extend(argv[i + 1 :])
            break
        else:
            opts["args"].append(arg)
        i += 1
    return opts


def render(items, code):
    bar = "=" * 72
    source = "offline test" if code == "test" else "emerge exited with %s" % code
    if not items:
        return (
            "\n" + bar + "\n"
            " emerge-advisor: %s, no known actionable pattern matched.\n" % source
            + bar + "\n"
        )
    noun = "hint" if len(items) == 1 else "hints"
    lines = [
        "",
        bar,
        " emerge-advisor: %s, %s actionable %s found" % (source, len(items), noun),
        " Read-only: /etc/portage was not modified; review commands before running",
        bar,
    ]
    for index, item in enumerate(items, 1):
        lines += ["", "[%s] %s" % (index, item["title"]), "    Reason: " + item["why"]]
        if item["command"]:
            lines += ["    Suggested command (review before running):", "      " + item["command"]]
        for label, command in item["choices"]:
            lines.append("    [%s] %s" % (label, command))
    return "\n".join(lines) + "\n"


def main(argv=None):
    opts = parse_args(sys.argv[1:] if argv is None else argv)
    if opts["error"]:
        print("emerge-advisor: " + opts["error"], file=sys.stderr)
        return 2
    if opts["test"] is not None:
        try:
            if opts["test"] == "-":
                text = sys.stdin.read()
            else:
                with open(opts["test"], encoding="utf-8", errors="replace") as handle:
                    text = handle.read()
        except OSError as exc:
            print("emerge-advisor: cannot read %s: %s" % (opts["test"], exc), file=sys.stderr)
            return 2
        print(render(analyze(text, opts["args"], opts["config"]), "test"), end="")
        return 0
    if os.environ.get("EMERGE_ADVISOR_ACTIVE"):
        print(
            "emerge-advisor: refusing to recurse; "
            "set EMERGE_ADVISOR_EMERGE to the real emerge",
            file=sys.stderr,
        )
        return 127
    if opts["help"]:
        print(
            "emerge-advisor %s: read-only advice wrapper for emerge (never modifies /etc/portage).\n"
            "Below is emerge --help:\n%s" % (VERSION, "-" * 72),
            flush=True,
        )
    elif opts["version"]:
        print("emerge-advisor %s" % VERSION, flush=True)
    os.environ["EMERGE_ADVISOR_ACTIVE"] = "1"
    try:
        code, text = run_emerge(opts["args"])
    except OSError as exc:
        print("emerge-advisor: cannot run emerge: %s" % exc, file=sys.stderr)
        return 127
    if code != 0:
        sys.stdout.write(render(analyze(text, opts["args"], opts["config"]), code))
        sys.stdout.flush()
    return code


if __name__ == "__main__":
    raise SystemExit(main())
