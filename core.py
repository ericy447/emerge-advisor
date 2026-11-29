#!/usr/bin/env python3
# emerge-advisor core: run emerge, parse known failures, build advice.

import locale
import os
import pty
import re
import shlex
import shutil

VERSION = "0.2.0"
DEFAULT_CONFIG = "/etc/portage"

ANSI = re.compile(
    r"\x1b(?:\[[0-?]*[ -/]*[@-~]|\].*?(?:\x07|\x1b\\)|[@-Z\\-_])", re.S
)
ATOM = re.compile(r"^[!<>=~]*[A-Za-z0-9+_.-]+/[A-Za-z0-9+_.-]+")
MASKED = re.compile(
    r'All ebuilds that could satisfy "[^"]+" have been masked\..*?'
    r"One of the following masked packages is required.*?\n"
    r"(?P<body>.*?)(?:\nFor more information|$)",
    re.S,
)
CANDIDATE = re.compile(
    r"^-\s+(?P<cpv>\S+?)::\S+\s+\(masked by:\s*(?P<reason>.*)\)\s*$", re.M
)

# (marker, (config kind, title, reason))
GATES = [
    (
        "The following license changes are necessary to proceed:",
        (
            "license",
            "Unaccepted license -> package.license",
            "Portage stopped because the required license is not accepted (ACCEPT_LICENSE / package.license).",
        ),
    ),
    (
        "The following keyword changes are necessary to proceed:",
        (
            "accept_keywords",
            "Missing keyword -> package.accept_keywords",
            "Portage refused to merge this version because it lacks an accepted keyword for your architecture.",
        ),
    ),
    (
        "The following USE changes are necessary to proceed:",
        (
            "use",
            "USE changes required -> package.use",
            "Portage stopped because required USE flags for dependencies are not enabled.",
        ),
    ),
    (
        "The following mask changes are necessary to proceed:",
        (
            "unmask",
            "Masked by package.mask -> package.unmask",
            "This package or version is masked by package.mask.",
        ),
    ),
]

# (trigger regex, (extraction regex or None, title, reason, choices))
PATTERNS = [
    (
        r"Multiple package instances within a single package slot",
        (
            r"\n\s*(?P<pkg>[A-Za-z0-9+_.-]+/[A-Za-z0-9+_.-]+):",
            "Slot conflict",
            "Multiple package versions are competing for the same slot.",
            [
                ("A", "Increase backtrack limit: sudo emerge --ask --backtrack=100 {target}"),
                ("B", "Update the system to resolve version pins: sudo emerge --ask --update --deep --newuse @world"),
                ("C", "Check reverse dependencies: equery depends {cp}"),
            ],
        ),
    ),
    (
        r"Error: circular dependencies:",
        (
            r"\n\s*-\s+(?P<cpv>\S+)\s+\(Change USE:\s*(?P<use>[^)]+)\)",
            "Circular dependencies",
            "A cycle was detected in the dependency graph.",
            [
                ("A", 'Temporarily break the cycle (recommended): sudo USE="{use}" emerge -1 {cpv}'),
                ("B", 'Write to package.use: echo "={cpv} {use}" | sudo tee -a {use_path} (remove afterward if not needed permanently)'),
            ],
        ),
    ),
    (
        r"\[blocks B\s*\]",
        (
            r"\[blocks B\s*\]\s*(?P<pkg>\S+)",
            "Hard package block",
            "Two packages cannot be installed at the same time.",
            [
                ("A", "Check what depends on the blocking package: equery depends {cp}"),
                ("B", "Remove the blocking package: sudo emerge --ask --depclean {cp} (or sudo emerge -C {cp} if safe)"),
            ],
        ),
    ),
    (
        r"Detected file collision\(s\):",
        (
            r"Detected file collision\(s\):\s*\n\s*(?:\*\s*)?(?P<path>/\S+)",
            "File collision",
            "Two packages attempted to install the same file path.",
            [
                ("A", "Check file ownership: equery belongs {path}"),
                ("B", "If unowned (e.g. manual build leftover), remove it if safe: sudo rm {path}"),
            ],
        ),
    ),
    (
        r'RESTRICT="fetch"|Fetch instructions for',
        (
            None,
            "Fetch restriction",
            "This package restricts automatic source fetching.",
            [("A", "Download manually from the URL above and place it in /var/cache/distfiles/")],
        ),
    ),
]


def short(atom):
    name = re.sub(r"^[!<>=~]+", "", atom).split("::")[0].split(":")[0]
    name = name.rsplit("/", 1)[-1]
    match = re.match(r"(.+?)-\d", name)
    return match.group(1) if match else name


def config_path(kind, atom, root):
    path = os.path.join(root, "package." + kind)
    if os.path.isdir(path):
        path = os.path.join(path, short(atom))
    return shlex.quote(path)


def analyze(text, args, root):
    target = next(
        (
            a
            for a in reversed(args)
            if not a.startswith("-") and ("/" in a or a.startswith("@"))
        ),
        "<target>",
    )
    out = []
    lines = text.splitlines()
    for marker, (kind, title, why) in GATES:
        index = next((i for i, line in enumerate(lines) if marker in line), None)
        if index is None:
            continue
        rules = []
        for line in lines[index + 1 :]:
            value = line.strip()
            if value.startswith(("The following ", "!!!", " * ")):
                break
            if not value or value.startswith(("#", "(")):
                continue
            if ATOM.match(value):
                rules.append(value)
            elif rules:
                break
        for rule in rules:
            command = 'echo "%s" | sudo tee -a %s' % (
                rule.replace("\\", "\\\\").replace('"', '\\"'),
                config_path(kind, rule, root),
            )
            out.append(
                {"title": title, "why": why, "command": command, "choices": []}
            )
    if out:
        return out

    masked = MASKED.search(text)
    if masked:
        best = None
        for match in CANDIDATE.finditer(masked.group("body")):
            reason = match.group("reason")
            kinds = []
            if "package.mask" in reason:
                kinds.append("unmask")
            if "license(s)" in reason:
                kinds.append("license")
            if "keyword" in reason:
                kinds.append("accept_keywords")
            if kinds and (best is None or len(kinds) < len(best[1])):
                best = (match.group("cpv"), kinds, reason)
        if best:
            cpv, kinds, reason = best
            eq = "=" + cpv.lstrip("=")
            meta = {kind: (title, why) for _, (kind, title, why) in GATES}
            for kind in kinds:
                if kind == "license":
                    lic = re.sub(r"\|\||[()?]|->", " ", reason.split("license(s)")[0])
                    tokens = [
                        t for t in lic.split() if re.fullmatch(r"[A-Za-z0-9+_.-]+", t)
                    ]
                    rule = eq + " " + " ".join(dict.fromkeys(tokens))
                elif kind == "accept_keywords":
                    found = re.search(r"([~+-][A-Za-z0-9_]+) keyword", reason)
                    rule = eq + " " + (found.group(1) if found else "**")
                else:
                    rule = eq
                title, why = meta[kind]
                command = 'echo "%s" | sudo tee -a %s' % (
                    rule,
                    config_path(kind, cpv, root),
                )
                out.append(
                    {"title": title, "why": why, "command": command, "choices": []}
                )
            if out:
                return out

    for trigger, (extract, title, why, choices) in PATTERNS:
        found = re.search(trigger, text, re.I)
        if not found:
            continue
        capture = re.search(extract, text[found.start() :], re.S) if extract else None
        values = {k: v.strip() for k, v in capture.groupdict().items()} if capture else {}
        known_cpv = values.get("cpv")
        values["path"] = values.get("path") or "<file-path>"
        values["cpv"] = known_cpv or "<category/pkg-version>"
        values["use"] = values.get("use") or "<use-flags>"
        pkg = values.get("pkg") or known_cpv or ""
        base = pkg.split("::")[0].split(":")[0]
        if "/" in base:
            category, name = base.split("/", 1)
            base = category + "/" + short(name)
        values["target"] = target
        values["cp"] = base or "<blocking-pkg>"
        if known_cpv:
            values["use_path"] = config_path("use", known_cpv, root)
        else:
            values["use_path"] = "<package.use-path>"
        rendered = []
        for label, template in choices:
            for key, value in values.items():
                template = template.replace("{" + key + "}", str(value))
            rendered.append((label, template))
        out.append(
            {"title": title, "why": why, "command": None, "choices": rendered}
        )
    return out


def run_emerge(args):
    exe = os.environ.get("EMERGE_ADVISOR_EMERGE") or shutil.which("emerge") or "emerge"
    if not os.path.exists(exe) and not shutil.which(exe):
        raise FileNotFoundError(exe)
    chunks = []

    def read(fd):
        data = os.read(fd, 4096)
        chunks.append(data)
        return data

    status = pty.spawn([exe] + list(args), read, lambda fd: os.read(fd, 1024))
    code = os.waitstatus_to_exitcode(status)
    text = b"".join(chunks).decode(locale.getpreferredencoding(False) or "utf-8", "replace")
    text = ANSI.sub("", text).replace("\r\n", "\n").replace("\r", "\n")
    return (128 - code if code < 0 else code), text
