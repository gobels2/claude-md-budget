#!/usr/bin/env python3
"""Check that CLAUDE.md stays small and that the rule files in .claude/rules/ load when they should.

    python check_claude_md.py [--root PATH] [--config FILE] [--json]

Exit code: 0 all checks pass, 1 a check failed, 2 bad config or no CLAUDE.md.
Python 3.11 or later, standard library only. No network and no model.
What Claude Code loads, and when: https://code.claude.com/docs/en/memory
"""
import argparse
import io
import itertools
import json
import os
import re
import subprocess
import sys
import tomllib
from pathlib import Path

CHECKS = ("FILE_OVER_LIMIT", "TOTAL_OVER_BUDGET", "RULE_NO_PATHS", "FRONTMATTER_INVALID", "DEAD_PATTERN",
          "ROOT_ANCHOR_MISSING", "IMPORT_NOT_FOUND", "IMPORT_BACKSLASH", "IMPORT_TOO_DEEP")
CONFIG_NAME = "claude-md-budget.toml"
DEFAULTS = {
    "max_file_chars": 40000,
    "max_total_chars": 0,
    "warn_lines": 200,
    "always_loaded": ["CLAUDE.md"],
    "rules_dir": ".claude/rules",
    "require_paths": True,
    "always_on_rules": [],
    "must_stay_in_root": [],
}
MAX_HOPS = 4
MAX_EXPANDED = 1000


class ConfigError(Exception):
    """The check cannot run. Exit code 2."""


class FrontmatterError(Exception):
    """The YAML between the --- lines does not parse."""


# Config and files

def load_config(path):
    try:
        given = tomllib.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as error:
        raise ConfigError(f"{path}: {error}") from error
    for key, value in given.items():
        if key not in DEFAULTS:
            raise ConfigError(f"{path}: unknown key `{key}`")
        kind = type(DEFAULTS[key])
        if type(value) is not kind or (kind is list and not all(isinstance(item, str) for item in value)):
            wanted = "list of strings" if kind is list else kind.__name__
            raise ConfigError(f"{path}: `{key}` must be of type {wanted}")
        if kind is int and value < 0:
            raise ConfigError(f"{path}: `{key}` cannot be negative")
    config = {**DEFAULTS, **given}
    if not config["always_loaded"]:
        raise ConfigError(f"{path}: `always_loaded` needs at least one file")
    return config


def read_text(path):
    """The text as it is counted: decoded, no BOM, CRLF as LF."""
    text = path.read_bytes().decode("utf-8", errors="replace")
    return text.removeprefix("\ufeff").replace("\r\n", "\n")


def project_files(root):
    """Paths with `/`, relative to root: the files that git tracks, or a walk of the tree when there is no git."""
    try:
        done = subprocess.run(["git", "-C", str(root), "ls-files", "-z"], capture_output=True)
        tracked = [name for name in done.stdout.decode("utf-8", "replace").split("\0") if name]
    except OSError:
        tracked = []
    if tracked:
        return tracked
    found = []
    for folder, subfolders, names in os.walk(root):
        subfolders[:] = [name for name in subfolders if name not in (".git", "node_modules")]
        found += [(Path(folder) / name).relative_to(root).as_posix() for name in names]
    return found


# Frontmatter: the part of YAML that a rule file needs

DOUBLE_QUOTED = re.compile(r'"((?:[^"\\]|\\.)*)"')
SINGLE_QUOTED = re.compile(r"'((?:[^']|'')*)'")
YAML_ESCAPES = '0abtnvfre "/\\N_LPxuU'


def read_quoted(text):
    """Return (value, rest) for a text that starts with a quote."""
    match = (DOUBLE_QUOTED if text[0] == '"' else SINGLE_QUOTED).match(text)
    if not match:
        raise FrontmatterError(f"the quote never closes: {text}")
    value = match[1]
    if text[0] == "'":
        return value.replace("''", "'"), text[match.end():]
    for escape in re.findall(r"\\(.)", value):
        if escape not in YAML_ESCAPES:
            raise FrontmatterError(f"`\\{escape}` is not a YAML escape, use single quotes: {text}")
    return re.sub(r"\\(.)", r"\1", value), text[match.end():]


def end_of_value(rest, text):
    if rest.strip() and not re.match(r"\s+#", rest):
        raise FrontmatterError(f"text after the end of the value: {text}")


def read_scalar(text):
    text = text.strip()
    if text[:1] in ('"', "'"):
        value, rest = read_quoted(text)
        end_of_value(rest, text)
        return value
    value = re.split(r"(?:^|\s)#", text, maxsplit=1)[0].strip()
    if value and value[0] in "*&!|>%@`{}[],":
        raise FrontmatterError(f"a value that starts with `{value[0]}` needs quotes: {value}")
    if re.search(r":(\s|$)", value):
        raise FrontmatterError(f"a value with a colon and a space needs quotes: {value}")
    return value


def read_flow_list(text):
    """Read `[a, "b"]`."""
    items, rest = [], text[1:].lstrip()
    while not rest.startswith("]"):
        if rest[:1] in ('"', "'"):
            value, rest = read_quoted(rest)
        else:
            plain = re.match(r"[^,\[\]{}]*", rest)[0]
            value, rest = read_scalar(plain), rest[len(plain):]
        items.append(value)
        rest = rest.lstrip()
        if rest.startswith(","):
            rest = rest[1:].lstrip()
        elif not rest.startswith("]"):
            raise FrontmatterError(f"cannot read the list, put each pattern in quotes: {text}")
    end_of_value(rest[1:], text)
    return items


def split_commas(text):
    """Split at each comma that is outside braces."""
    parts, depth = [""], 0
    for char in text:
        depth += (char == "{") - (char == "}")
        if char == "," and depth <= 0:
            parts.append("")
        else:
            parts[-1] += char
    return [part.strip() for part in parts]


def read_paths_value(value, more):
    if value.startswith("#"):
        value = ""
    joined = " ".join([value, *(line.strip() for line in more)]).strip()
    if value.startswith("["):
        items = read_flow_list(joined)
    elif value[:1] in ("|", ">"):
        items = split_commas(" ".join(line.strip() for line in more))
    elif value:
        items = split_commas(read_scalar(joined))
    else:
        items, indents = [], set()
        for line in more:
            item = re.fullmatch(r"( *)-(?:\s+(.*))?", line)
            if not item:
                raise FrontmatterError(f"expected `- pattern` under `paths`: {line.strip()}")
            indents.add(item[1])
            items.append(read_scalar(item[2] or ""))
        if len(indents) > 1:
            raise FrontmatterError("the items under `paths` do not have the same indent")
    return [item for item in items if item]


def rule_paths(text):
    """The patterns of a rule file, or an empty list when it has none. Raises FrontmatterError."""
    lines = text.split("\n")
    if lines[0].rstrip() != "---":
        return []
    end = next((n for n, line in enumerate(lines[1:], 1) if line.rstrip() == "---"), None)
    if end is None:
        raise FrontmatterError("the second `---` line is missing")
    fields = {}
    key = None
    for line in lines[1:end]:
        line = line.rstrip()
        if not line or line.lstrip().startswith("#"):
            continue
        if "\t" in line[:len(line) - len(line.lstrip())]:
            raise FrontmatterError(f"the indent is a tab, YAML needs spaces: {line.strip()}")
        if line[0] in " ]" or re.match(r"-(\s|$)", line):
            if key is None:
                raise FrontmatterError(f"expected `key: value`: {line.strip()}")
            fields[key][1].append(line)
            continue
        field = re.fullmatch(r"""["']?([^\s:"'][^:"']*?)["']?\s*:(?:\s+(.*))?""", line)
        if not field:
            raise FrontmatterError(f"expected `key: value`: {line}")
        key = field[1]
        if key in fields:
            raise FrontmatterError(f"the key `{key}` is there twice")
        fields[key] = (field[2] or "", [])
    for name, (value, more) in fields.items():
        if name != "paths" and value and value[0] not in "|>[{&!":
            read_scalar(" ".join([value, *(line.strip() for line in more)]))
    return read_paths_value(*fields["paths"]) if "paths" in fields else []


# Glob patterns

def brace_group(pattern):
    """The first `{a,b}` as (start, options, end), or None."""
    for start, char in enumerate(pattern):
        if char != "{" or pattern[:start].endswith("\\"):
            continue
        depth, options = 0, [""]
        for end in range(start, len(pattern)):
            char = pattern[end]
            depth += (char == "{") - (char == "}")
            if depth == 0:
                if len(options) > 1:
                    return start, options, end + 1
                break
            if char == "," and depth == 1:
                options.append("")
            elif end > start:
                options[-1] += char
    return None


def expand_braces(pattern):
    group = brace_group(pattern)
    if group is None:
        yield pattern
        return
    start, options, end = group
    for option in options:
        for rest in expand_braces(option + pattern[end:]):
            yield pattern[:start] + rest


def glob_to_regex(pattern):
    """A pattern with no brace group as a regular expression, or None when it is invalid and matches nothing."""
    if pattern.startswith("/"):
        pattern = pattern[1:]
    elif "/" not in pattern:
        pattern = "**/" + pattern
    out, i = "", 0
    while i < len(pattern):
        char = pattern[i]
        at_name_start = i == 0 or pattern[i - 1] == "/"
        if at_name_start and pattern.startswith("**/", i):
            out, i = out + "(?:[^/]+/)*", i + 3
        elif at_name_start and pattern[i:] == "**":
            out, i = out + ".+", i + 2
        elif char == "*":
            out, i = out + "[^/]*", i + 1
        elif char == "?":
            out, i = out + "[^/]", i + 1
        elif char == "[":
            group = re.compile(r"\[([!^]?)(\]?(?:[^\]\\/]|\\[^/])*)\]").match(pattern, i)
            if not group or not group[2]:
                return None
            inside = re.sub(r"\\(.)|([^\w-])", lambda m: re.escape(m[1] or m[2]), group[2])
            out, i = out + (f"(?!/)[^{inside}]" if group[1] else f"[{inside}]"), group.end()
        else:
            if char == "\\" and i + 1 < len(pattern):
                i += 1
            out, i = out + re.escape(pattern[i]), i + 1
    try:
        return re.compile(out)
    except re.error:
        return None


def compile_patterns(patterns):
    """{pattern: function(path) -> bool}. The patterns of one rule share one budget for brace expansion."""
    left, matchers = MAX_EXPANDED, {}
    for pattern in patterns:
        expanded = [pattern]
        if brace_group(pattern):
            expanded = list(itertools.islice(expand_braces(pattern), left + 1))
            if len(expanded) > left:
                expanded = []
            left -= len(expanded)
        regexes = [regex for regex in map(glob_to_regex, expanded) if regex]
        matchers[pattern] = lambda path, regexes=regexes: any(regex.fullmatch(path) for regex in regexes)
    return matchers


# Markdown

FENCE = re.compile(r"[ \t>]*(`{3,}|~{3,})(.*)")
CODE_SPAN = re.compile(r"(?<!`)(`+)(?!`)(?:(?!\n[ \t]*\n).)+?(?<!`)\1(?!`)", re.DOTALL)
IMPORT = re.compile(r"(?<!\S)@((?:\\ |\S)+)")


def without_code(text):
    """The text with its fenced blocks and code spans emptied. The line numbers stay the same."""
    lines, fence = [], None
    for line in text.split("\n"):
        mark = FENCE.match(line)
        if fence:
            if mark and mark[1].startswith(fence) and not mark[2].strip():
                fence = None
            line = ""
        elif mark and not (mark[1][0] == "`" and "`" in mark[2]):
            fence = mark[1]
            line = ""
        lines.append(line)
    return CODE_SPAN.sub(lambda m: "`" + "\n" * m[0].count("\n") + "`", "\n".join(lines))


def find_imports(text):
    """Yield (line number, path as written) for each `@path`."""
    text = without_code(text)
    for match in IMPORT.finditer(text):
        target = match[1].rstrip(".,;:!?)\"'")
        if target:
            yield text.count("\n", 0, match.start()) + 1, target


def missing_anchors(text, anchors):
    """The headings and phrases that Claude cannot see in the text. Block-level HTML comments do not count."""
    visible = re.sub(r"(?ms)^[ \t]*<!--.*?-->", "", text)
    headings = {" ".join(line.split()) for line in without_code(visible).split("\n")}
    flat = " ".join(visible.split())
    for anchor in anchors:
        wanted = " ".join(anchor.split())
        if wanted not in (headings if wanted.startswith("#") else flat):
            yield anchor


# The checks

class Report:
    def __init__(self, root, config):
        self.root = root
        self.config = config
        self.files = []
        self.findings = []

    def add(self, check, file, message, line=None, level="fail"):
        self.findings.append({"id": check, "level": level, "file": file, "line": line, "message": message})

    def name(self, path):
        return path.relative_to(self.root).as_posix() if path.is_relative_to(self.root) else str(path)

    def measure(self, path, text, loads, **extra):
        name, limit = self.name(path), self.config["max_file_chars"]
        lines = text.count("\n") + (not text.endswith("\n") and text != "")
        self.files.append({"file": name, "loads": loads, "chars": len(text), "lines": lines, **extra})
        if len(text) > limit:
            self.add("FILE_OVER_LIMIT", name, f"{len(text)} characters, the limit is {limit}")
        return lines

    def total(self):
        return sum(file["chars"] for file in self.files if file["loads"] == "always")

    def statuses(self):
        off = {"TOTAL_OVER_BUDGET": not self.config["max_total_chars"],
               "RULE_NO_PATHS": not self.config["require_paths"],
               "ROOT_ANCHOR_MISSING": not self.config["must_stay_in_root"]}
        failed = {finding["id"] for finding in self.findings if finding["level"] == "fail"}
        return {check: "off" if off.get(check) else "fail" if check in failed else "pass" for check in CHECKS}


def check_roots(report):
    """The files of `always_loaded`. Returns {path: text}."""
    texts, config = {}, report.config
    for entry in config["always_loaded"]:
        path = (report.root / entry).resolve()
        if not path.is_file():
            raise ConfigError(f"{report.root / entry}: no such file. If your CLAUDE.md is in another place, "
                              f"for example .claude/CLAUDE.md, set `always_loaded` in {CONFIG_NAME}")
        if path in texts:
            continue
        texts[path] = read_text(path)
        lines = report.measure(path, texts[path], "always")
        if lines > config["warn_lines"]:
            report.add("FILE_LONG", report.name(path), f"{lines} lines, over the target of {config['warn_lines']}",
                       level="warning")
    first = next(iter(texts))
    for anchor in missing_anchors(texts[first], config["must_stay_in_root"]):
        report.add("ROOT_ANCHOR_MISSING", report.name(first), f"`{anchor}` is not in this file")
    return texts


def check_rules(report):
    """The files of `rules_dir`. Returns {path: text} for the rules that load in every session."""
    config = report.config
    rules_dir = (report.root / config["rules_dir"]).resolve()
    base = next((folder.parent for folder in rules_dir.parents if folder.name == ".claude"), report.root)
    prefix = "" if base == report.root else report.name(base) + "/"
    rules = sorted(Path(folder) / name for folder, _, names in os.walk(rules_dir) for name in names
                   if name.endswith(".md"))
    names = project_files(report.root) if rules else []
    files = [name[len(prefix):] for name in names if name.startswith(prefix)]
    always = {}
    for path in rules:
        text, name = read_text(path), report.name(path)
        try:
            patterns, error = rule_paths(text), None
        except FrontmatterError as problem:
            patterns, error = [], problem
        if patterns:
            report.measure(path, text, "on demand", paths=patterns)
            for pattern, matches in compile_patterns(patterns).items():
                if not any(map(matches, files)):
                    report.add("DEAD_PATTERN", name, f"`{pattern}` matches no file, so it never loads this rule")
            continue
        always[path] = text
        report.measure(path, text, "always")
        if error:
            report.add("FRONTMATTER_INVALID", name, f"{error}. The rule loads in every session")
        elif config["require_paths"] and not {name, path.relative_to(rules_dir).as_posix()} & set(
                config["always_on_rules"]):
            report.add("RULE_NO_PATHS", name, "no `paths`, so it loads in every session. Add `paths`, or list the "
                                              "file in `always_on_rules`")
    return always


def check_imports(report, texts):
    """Follow each `@path` from the files that always load. Breadth first, so each file is met by its shortest chain."""
    seen = set(texts)
    queue = [(path, text, 0) for path, text in texts.items()]
    for path, text, hops in queue:
        for line, target in find_imports(text):
            name = report.name(path)
            plain = target.replace("\\ ", " ")
            if "\\" in plain:
                report.add("IMPORT_BACKSLASH", name, f"`@{target}` has backslashes, so it is not loaded. Use /", line)
                continue
            found = (path.parent / plain).resolve()
            if plain.startswith("~") or not found.is_relative_to(report.root):
                report.add("IMPORT_OUTSIDE", name, f"`@{target}` is outside the project: not read and not counted",
                           line, level="warning")
            elif not found.is_file():
                if "/" in plain or "." in plain:  # a single word such as @ana is a mention
                    report.add("IMPORT_NOT_FOUND", name, f"`@{target}` is not a file. If it is not an import, put it "
                                                         "in backticks", line)
            elif found not in seen:
                seen.add(found)
                if hops == MAX_HOPS:
                    report.add("IMPORT_TOO_DEEP", name, f"`@{target}` ({report.name(found)}) is hop {hops + 1}, "
                                                        f"imports load up to hop {MAX_HOPS}", line)
                    continue
                imported = read_text(found)
                report.measure(found, imported, "always", imported_by=name)
                queue.append((found, imported, hops + 1))


def check(root, config):
    report = Report(Path(root).resolve(), config)
    texts = check_roots(report)
    texts.update(check_rules(report))
    check_imports(report, texts)
    budget = config["max_total_chars"]
    if budget and report.total() > budget:
        report.add("TOTAL_OVER_BUDGET", None, f"{report.total()} characters load in every session, the budget is "
                                              f"{budget}")
    return report


# Output

def as_text(report):
    out = []
    for loads, title in (("always", "Loads in every session"), ("on demand", "Loads with a matching file")):
        files = [file for file in report.files if file["loads"] == loads]
        if not files:
            continue
        out.append(title)
        for file in files:
            source = f"  (imported by {file['imported_by']})" if "imported_by" in file else ""
            out.append(f"{file['chars']:>8} chars {file['lines']:>5} lines  {file['file']}{source}")
        if loads == "always":
            budget = report.config["max_total_chars"]
            out.append(f"{report.total():>8} chars total" + (f", budget {budget}" if budget else ""))
        out.append("")
    for finding in report.findings:
        place = finding["file"] or ""
        place += f":{finding['line']}" if finding["line"] else ""
        label = "FAIL" if finding["level"] == "fail" else "WARN"
        out.append(f"{label}  {finding['id']:<20} {place + ': ' if place else ''}{finding['message']}")
    if report.findings:
        out.append("")
    states = list(report.statuses().values())
    warnings = sum(finding["level"] == "warning" for finding in report.findings)
    out.append(f"{states.count('pass')} checks passed, {states.count('fail')} failed, {states.count('off')} off, "
               f"{warnings} warnings")
    return "\n".join(out)


def as_json(report):
    statuses = report.statuses()
    return json.dumps({
        "ok": "fail" not in statuses.values(),
        "total_chars": report.total(),
        "checks": [{"id": check, "status": status} for check, status in statuses.items()],
        "findings": report.findings,
        "files": report.files,
    }, indent=2)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Check the size and the structure of CLAUDE.md and .claude/rules/.")
    parser.add_argument("--root", default=".", help="the project folder (default: the current folder)")
    parser.add_argument("--config", help=f"the config file (default: {CONFIG_NAME} in the project folder)")
    parser.add_argument("--json", action="store_true", help="print the result as JSON")
    args = parser.parse_args(argv)
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(errors="replace")  # a file name that the console cannot print
    try:
        default = Path(args.root) / CONFIG_NAME
        source = args.config or (default if default.is_file() else None)
        report = check(args.root, load_config(source) if source else dict(DEFAULTS))
    except ConfigError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    print(as_json(report) if args.json else as_text(report))
    return 1 if "fail" in report.statuses().values() else 0


if __name__ == "__main__":
    sys.exit(main())
