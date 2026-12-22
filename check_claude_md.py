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
          "ROOT_ANCHOR_MISSING", "IMPORT_NOT_FOUND", "IMPORT_BACKSLASH", "IMPORT_TOO_DEEP", "NOT_UTF8")
CONFIG_NAME = "claude-md-budget.toml"
ROOT_FILE, OTHER_ROOT_FILE, LOCAL_FILE = "CLAUDE.md", ".claude/CLAUDE.md", "CLAUDE.local.md"
DEFAULTS = {
    "max_file_chars": 40000,
    "max_total_chars": 0,
    "warn_lines": 200,
    "always_loaded": [ROOT_FILE],
    "rules_dir": ".claude/rules",
    "require_paths": True,
    "always_on_rules": [],
    "must_stay_in_root": [],
}
MAX_HOPS = 4
MAX_EXPANDED = 1000


class ConfigError(Exception):
    """The check cannot run. Exit code 2."""


# Config and files

def load_config(path):
    """The keys that the file sets, after a check of their names and types."""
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
    if given.get("always_loaded") == []:
        raise ConfigError(f"{path}: `always_loaded` needs at least one file")
    return given


def read_text(path):
    """The text as it is counted: decoded, no BOM, CRLF as LF. None when the file is not UTF-8."""
    try:
        text = path.read_bytes().decode("utf-8")
    except UnicodeDecodeError:
        return None
    if "\0" in text:  # UTF-16 with no BOM
        return None
    return text.removeprefix("\ufeff").replace("\r\n", "\n")


def find_entry(root, path):
    """The file or folder at `path` with its name as the disk has it, or None. `path` is inside root.

    Windows opens a file whatever the letter case. Linux does not. This gives one answer on both."""
    found = root
    for part in path.relative_to(root).parts:
        try:
            names = sorted(os.listdir(found))
        except OSError:
            return None
        if part not in names:
            part = next((name for name in names if name.casefold() == part.casefold()), None)
            if part is None:
                return None
        found = found / part
    return found


def same_name(path, entry):
    return entry is not None and path.parts == entry.parts


def project_files(root):
    """Paths with `/`, relative to root: the files that git tracks, or a walk of the tree when there is no git."""
    def git_list(*options):
        try:
            done = subprocess.run(["git", "-C", str(root), "ls-files", "-z", *options], capture_output=True)
        except OSError:
            return []
        return [name for name in done.stdout.decode("utf-8", "replace").split("\0") if name]

    tracked = git_list()
    if tracked:
        gone = set(git_list("--deleted"))
        return [name for name in tracked if name not in gone]
    found = []
    for folder, subfolders, names in os.walk(root):
        subfolders[:] = [name for name in subfolders if name not in (".git", "node_modules")]
        found += [(Path(folder) / name).relative_to(root).as_posix() for name in names]
    return found


# Frontmatter: a strict reader for the plain part of YAML

DOUBLE_QUOTED = re.compile(r'"((?:[^"\\]|\\.)*)"')
SINGLE_QUOTED = re.compile(r"'((?:[^']|'')*)'")
YAML_ESCAPES = '0abtnvfre "/\\N_LPxuU'
KEY = re.compile(r"""([^\s\[\]{},#&*!|>%@`"'].*?)[ ]*:(?=[ ]|$)""")
CONTROL = re.compile("[\x00-\x1f\x7f-\x9f\u2028\u2029\ufeff\ufffe\uffff]")


class FrontmatterError(Exception):
    """The YAML is broken, so Claude Code loads the rule as if it had no `paths`."""


class NotReadError(FrontmatterError):
    """The YAML can be valid, but this reader does not know the form. It never guesses a value."""

    def __str__(self):
        return f"this tool cannot read {super().__str__()}"


class UnclosedError(FrontmatterError):
    """The text ends inside a list or map in brackets. The next line can hold the rest."""

    def __init__(self, text):
        super().__init__(f"a list or map does not close: {text}")


def check_end(rest, text):
    """Only a comment can follow the end of a value."""
    if rest.startswith("#"):
        raise NotReadError(f"a comment with no space before it: {text}")
    if rest and not re.match(r"[ ]+#", rest):
        raise FrontmatterError(f"text after the end of the value: {text}")


def quoted_pattern(text):
    return DOUBLE_QUOTED if text[0] == '"' else SINGLE_QUOTED


def read_quoted(text):
    """Return (value, rest) for a text that starts with a quote."""
    match = quoted_pattern(text).match(text)
    if not match:
        raise FrontmatterError(f"the quote never closes: {text}")
    value, rest = match[1], text[match.end():]
    if "\n" in value:
        raise NotReadError(f"a quoted value on more than one line: {text}")
    if text[0] == "'":
        return value.replace("''", "'"), rest
    for escape in re.findall(r"\\(.)", value):
        if escape not in YAML_ESCAPES:
            raise FrontmatterError(f"`\\{escape}` is not a YAML escape, use single quotes: {text}")
        if escape not in '"\\/':
            raise NotReadError(f"the escape `\\{escape}`: {text}")
    return re.sub(r"\\(.)", r"\1", value), rest


def read_plain(text):
    """A value with no quotes, on one line. None for a YAML null."""
    if text[0] in "*@`%],}|>":
        raise FrontmatterError(f"a value that starts with `{text[0]}` needs quotes: {text}")
    if text[0] in "&!" or re.match(r"[?](\s|$)", text):
        raise NotReadError(f"a value that starts with `{text[0]}`: {text}")
    if re.match(r"-(\s|$)", text):
        raise FrontmatterError(f"a list item cannot be on the line of its key: {text}")
    value = re.split(r"[ ]#", text, maxsplit=1)[0].rstrip()
    if value in ("=", "<<"):
        raise NotReadError(f"the value `{value}`, it has a special meaning")
    if re.search(r":([ ]|$)", value):
        raise FrontmatterError(f"a value with a colon and a space needs quotes: {value}")
    return None if value in ("~", "null", "Null", "NULL") else value


class FlowReader:
    """Read `[a, "b"]` and `{a: 1}`. The text can hold line breaks."""

    def __init__(self, text):
        self.text = text
        self.at = 0

    def rest(self):
        """The text from the next character that is not a space."""
        self.at += len(self.text[self.at:]) - len(self.text[self.at:].lstrip(" \n"))
        return self.text[self.at:]

    def value(self):
        rest = self.rest()
        if rest[:1] == "[":
            return self.collection("]", self.value)
        if rest[:1] == "{":
            return self.map()
        return self.scalar()

    def collection(self, close, read_item):
        items = []
        self.at += 1
        while self.rest()[:1] != close:
            items.append(read_item())
            end = self.at
            after = self.rest()[:1]
            if after == ",":
                self.at += 1
            elif not after:
                raise UnclosedError(self.text)
            elif after != close and (after in "#:" or "\n" in self.text[end:self.at]):
                raise NotReadError(f"a comment, a `:` or a value of more than one line in a list or map: {self.text}")
            elif after != close:
                raise FrontmatterError(f"a value in a list or map needs quotes, or a `{close}` is missing: {self.text}")
        self.at += 1
        return items

    def map(self):
        fields = {}
        for key, value in self.collection("}", self.pair):
            if key in fields:
                raise NotReadError(f"the key `{key}`, it is there twice: {self.text}")
            fields[key] = value
        return fields

    def pair(self):
        key = self.scalar(end=r":(?=[ \n])")
        end = self.at
        rest = self.rest()
        if rest in ("", ":"):
            raise UnclosedError(self.text)
        if not re.match(r":[ \n]", rest) or "\n" in self.text[end:self.at]:
            raise NotReadError(f"a map entry that is not `key: value`: {self.text}")
        self.at += 1
        if self.rest()[:1] in (",", "}"):
            raise NotReadError(f"a map entry with no value: {self.text}")
        return key, self.value()

    def scalar(self, end="(?!)"):
        rest = self.rest()
        if rest[:1] in ('"', "'"):
            if not quoted_pattern(rest).match(rest):
                raise UnclosedError(self.text)
            value, left = read_quoted(rest)
            self.at = len(self.text) - len(left)
            return value
        if rest[:1] in ("#", "&", "!", "?"):
            raise NotReadError(f"a value that starts with `{rest[0]}` in a list or map: {self.text}")
        plain = re.match(rf"(?:(?!{end})[^,\[\]{{}}\n])*", rest)[0]
        if len(plain) == len(rest):
            raise UnclosedError(self.text)
        if plain and (plain[0] in "?:-" or re.search(r"[ ]#|:([ ]|$)|[?]", plain)):
            raise NotReadError(f"the value `{plain.strip()}` in a list or map. Put it in quotes: {self.text}")
        if not plain.strip() or rest[len(plain)] in "[{":
            raise FrontmatterError(f"a value in a list or map is empty or needs quotes: {self.text}")
        self.at += len(plain)
        return read_plain(plain.strip())


def brackets_close(text):
    """True when the first bracket of the text can have its closing bracket in the text."""
    for candidate in (text, re.sub(rf"{DOUBLE_QUOTED.pattern}|{SINGLE_QUOTED.pattern}", "", text)):
        depth = 0
        for char in candidate:
            depth += (char in "[{") - (char in "]}")
            if depth == 0:
                return True
    return False


class FrontmatterReader:
    """Block maps, block lists, flow lists and maps, plain, quoted and block text. Other forms raise NotReadError."""

    def __init__(self, lines):
        self.lines = [line.rstrip(" ") for line in lines]
        self.widths = [len(line) for line in lines]
        self.at = 0
        for line in self.lines:
            if re.match(r"[ ]*\t", line):
                raise FrontmatterError(f"the indent is a tab, YAML needs spaces: {line.strip()}")
            if CONTROL.search(line):
                raise NotReadError(f"a tab or a control character: {line.strip()}")
            if re.match(r"(---|\.\.\.)([ ]|$)", line):
                raise NotReadError(f"a second document: {line}")

    def peek(self):
        """(indent, text) of the next line that is not blank and not a comment, or (-1, "") at the end."""
        while self.at < len(self.lines):
            line = self.lines[self.at]
            text = line.lstrip(" ")
            if text and text[0] != "#":
                return len(line) - len(text), text
            self.at += 1
        return -1, ""

    def read(self):
        indent, text = self.peek()
        if not text:
            return {}
        if self.split_key(text) is None:
            raise NotReadError(f"a line that is not `key: value`: {text}")
        fields = self.map(indent)
        if self.peek()[1]:
            raise NotReadError(f"the indent of this line: {self.peek()[1]}")
        return fields

    @staticmethod
    def split_key(text):
        """(key, rest) for `key: rest`, or None."""
        if text[0] in "\"'":
            closed = quoted_pattern(text).match(text)
            if closed and re.match(r"[ ]*:([ ]|$)", text[closed.end():]):
                key, rest = read_quoted(text)
                return key, rest.lstrip(" ")[1:].strip(" ")
            return None
        match = KEY.match(text)
        if not match or " #" in match[1] or re.match(r"[-?:]([ ]|$)", text):
            return None
        return match[1], text[match.end():].strip(" ")

    def map(self, indent):
        fields = {}
        while self.peek()[0] == indent:
            text = self.peek()[1]
            pair = self.split_key(text)
            if pair is None:
                raise NotReadError(f"a line that is not `key: value`: {text}")
            key, rest = pair
            if key in fields or key == "<<":
                raise NotReadError(f"the key `{key}`, it is there twice or has a special meaning")
            self.at += 1
            if rest and rest[0] != "#":
                fields[key] = self.value(rest, indent)
            else:
                fields[key] = self.block(indent)
        self.check_dedent(indent)
        return fields

    def list(self, indent):
        items = []
        while self.peek()[0] == indent and re.match(r"-([ ]|$)", self.peek()[1]):
            text = self.peek()[1]
            rest = text[1:].lstrip(" ")
            if not rest or rest[0] == "#":
                raise NotReadError("a `-` with nothing after it on the same line")
            if re.match(r"-([ ]|$)", rest) or self.split_key(rest):
                inner = indent + len(text) - len(rest)
                self.lines[self.at] = " " * inner + rest  # a list or a map that starts on the line of the `-`
                items.append(self.list(inner) if rest[0] == "-" else self.map(inner))
            else:
                self.at += 1
                items.append(self.value(rest, indent))
        self.check_dedent(indent)
        return items

    def check_dedent(self, indent):
        if self.peek()[0] > indent:
            raise NotReadError(f"the indent of this line: {self.peek()[1]}")

    def block(self, parent):
        """The value under a `key:` line. A list can have the same indent as its key."""
        indent, text = self.peek()
        is_item = re.match(r"-([ ]|$)", text)
        if indent < parent or (indent == parent and not is_item):
            return None
        if is_item:
            return self.list(indent)
        if self.split_key(text):
            return self.map(indent)
        self.at += 1
        return self.value(text, parent)

    def value(self, text, parent):
        """A value that starts with `text`. Its other lines have a larger indent than `parent`."""
        if text[0] in "|>":
            return self.block_text(text, parent)
        if text[0] in "[{":
            return self.flow(text, parent)
        if text[0] in "\"'":
            value, rest = read_quoted(self.with_open_quote(text))
            check_end(rest, text)
            return value
        more = []
        while self.at < len(self.lines):
            line = self.lines[self.at]
            if not line.strip() or line.lstrip()[0] == "#" or len(line) - len(line.lstrip()) <= parent:
                break
            more.append(line.strip())
            self.at += 1
        if more and any(" #" in line for line in [text, *more]):
            raise NotReadError(f"a comment in a value of more than one line: {text}")
        return read_plain(" ".join([text, *more]))

    def with_open_quote(self, text):
        """The text. When its quote closes on a later line, raise NotReadError and not "never closes"."""
        if not quoted_pattern(text).match(text) and any(text[0] in line for line in self.lines[self.at:]):
            raise NotReadError(f"a quoted value that does not close on its line: {text}")
        return text

    def flow(self, text, parent):
        """Add lines until the list or map closes. Only a closing bracket can have the indent of the key."""
        while True:
            reader = FlowReader(text)
            try:
                value = reader.value()
                break
            except UnclosedError:
                while self.at < len(self.lines) and not self.lines[self.at]:
                    self.at += 1
                later = self.lines[self.at:]
                if not later:
                    raise
                line = later[0].lstrip(" ")
                indent = len(later[0]) - len(line)
                if indent < parent or (indent == parent and line[0] not in "]}"):
                    if brackets_close("\n".join([text, *later])):
                        raise NotReadError(f"a line with no indent inside a list or map: {line}") from None
                    raise
                text += "\n" + line
                self.at += 1
        check_end(text[reader.at:], text)
        return value

    def block_text(self, text, parent):
        """`|` keeps the line breaks, `>` makes them spaces."""
        if not re.fullmatch(r"[|>][+-]?([ ]+#.*)?", text):
            raise NotReadError(f"the block text header `{text}`")
        found, first, blank_width = [], None, 0
        while self.at < len(self.lines):
            line = self.lines[self.at]
            indent = len(line) - len(line.lstrip(" "))
            if line.strip():
                if indent <= parent:
                    break
                first = indent if first is None else first
                if indent < first or blank_width > first:
                    raise NotReadError(f"the indent of this line: {line.strip()}")
            elif first is None:
                blank_width = max(blank_width, self.widths[self.at])
            found.append(line.strip(" "))
            self.at += 1
        return ("\n" if text[0] == "|" else " ").join(found).strip()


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


def rule_paths(text):
    """The patterns of a rule file, or an empty list when it has none. Raises FrontmatterError."""
    lines = text.split("\n")
    if lines[0].rstrip() != "---":
        return []
    end = next((n for n, line in enumerate(lines[1:], 1) if line.rstrip() == "---"), None)
    if end is None:
        raise FrontmatterError("the second `---` line is missing")
    try:
        paths = FrontmatterReader(lines[1:end]).read().get("paths")
    except RecursionError:
        raise NotReadError("lists or maps this deep") from None
    if isinstance(paths, str):
        paths = split_commas(paths)
    if not isinstance(paths, (list, type(None))) or not all(isinstance(item, str) for item in paths or []):
        raise NotReadError("`paths`: it must be a list of patterns or one text with commas")
    return [item for item in paths or [] if item]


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
    def __init__(self, root, given):
        self.root = root
        self.config = {**DEFAULTS, **given}
        self.rules_dir_is_set = "rules_dir" in given
        self.files = []
        self.findings = []

    def add(self, check, file, message, line=None, level="fail"):
        self.findings.append({"id": check, "level": level, "file": file, "line": line, "message": message})

    def name(self, path):
        return path.relative_to(self.root).as_posix() if path.is_relative_to(self.root) else str(path)

    def read(self, path):
        """The text of the file, or None after a NOT_UTF8 finding."""
        text = read_text(path)
        if text is None:
            self.add("NOT_UTF8", self.name(path), "is not UTF-8 text, so it is not counted and not checked")
        return text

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


def root_files(report):
    """The files of `always_loaded`, and .claude/CLAUDE.md when it exists."""
    root, entries = report.root, list(report.config["always_loaded"])
    if find_entry(root, root / OTHER_ROOT_FILE):
        if ROOT_FILE in entries and not find_entry(root, root / ROOT_FILE):
            entries.remove(ROOT_FILE)
        entries.append(OTHER_ROOT_FILE)
    for entry in entries:
        path = Path(os.path.normpath(root / entry))
        if path.is_relative_to(root):
            found = find_entry(root, path)
            if found and not same_name(path, found):
                raise ConfigError(f"{path}: the name on the disk is `{report.name(found)}`. The letter case must match")
        if not path.is_file():
            raise ConfigError(f"{path}: no such file. If your CLAUDE.md is in another place, set `always_loaded` in "
                              f"{CONFIG_NAME}")
        yield path.resolve()


def check_roots(report):
    """The files that load at the start by their place. Returns {path: text}."""
    config, paths = report.config, list(dict.fromkeys(root_files(report)))
    texts = {}
    for path in paths:
        text = report.read(path)
        if text is None:
            continue
        texts[path] = text
        lines = report.measure(path, text, "always")
        if lines > config["warn_lines"]:
            report.add("FILE_LONG", report.name(path), f"{lines} lines, over the target of {config['warn_lines']}",
                       level="warning")
    for anchor in missing_anchors(texts.get(paths[0], ""), config["must_stay_in_root"]):
        report.add("ROOT_ANCHOR_MISSING", report.name(paths[0]), f"`{anchor}` is not in this file")
    local = report.root / LOCAL_FILE
    if find_entry(report.root, local) and local.resolve() not in paths:
        report.add("LOCAL_NOT_COUNTED", LOCAL_FILE, "loads at the start on this computer and is not counted. To count "
                                                    "it, add it to `always_loaded`", level="warning")
    return texts


def find_rules_dir(report):
    """The folder of the rules, or None when the project has none."""
    wanted = Path(os.path.normpath(report.root / report.config["rules_dir"]))
    found = find_entry(report.root, wanted) if wanted.is_relative_to(report.root) else wanted
    if found and same_name(wanted, found) and found.is_dir():
        return found.resolve()
    if found or report.rules_dir_is_set:
        hint = f" The name on the disk is `{report.name(found)}`" if found and found != wanted else ""
        raise ConfigError(f"`rules_dir`: there is no folder {report.config['rules_dir']}.{hint}")
    return None


def check_rules(report):
    """The files of `rules_dir`. Returns {path: text} for the rules that load in every session."""
    config = report.config
    rules_dir = find_rules_dir(report)
    if rules_dir is None:
        return {}
    base = next((folder.parent for folder in rules_dir.parents if folder.name == ".claude"), report.root)
    prefix = "" if base == report.root else report.name(base) + "/"
    rules = sorted(Path(folder) / name for folder, _, names in os.walk(rules_dir) for name in names
                   if name.endswith(".md"))
    names = project_files(report.root) if rules else []
    files = [name[len(prefix):] for name in names if name.startswith(prefix)]
    always = {}
    for path in rules:
        text, name = report.read(path), report.name(path)
        if text is None:
            continue
        try:
            patterns, error = rule_paths(text), None
        except FrontmatterError as problem:
            patterns, error = [], problem
        if patterns:
            report.measure(path, text, "on demand", paths=patterns)
            for pattern, matches in compile_patterns(patterns).items():
                if not any(map(matches, files)):
                    report.add("DEAD_PATTERN", name, f"`{pattern}` matches no file by this tool's reading of the "
                                                     "pattern")
            continue
        always[path] = text
        report.measure(path, text, "always")
        if error:
            effect = "It is counted as a rule with no `paths`" if isinstance(error, NotReadError) else \
                "The rule loads in every session"
            reason = " ".join(str(error).split())
            report.add("FRONTMATTER_INVALID", name, f"{reason}. {effect}")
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
            wanted = Path(os.path.normpath(path.parent / plain))
            full_path = re.match(r"~|/|[A-Za-z]:", plain)
            entry = None if full_path or not wanted.is_relative_to(report.root) else find_entry(report.root, wanted)
            found = entry.resolve() if entry else wanted
            if full_path or not found.is_relative_to(report.root):
                report.add("IMPORT_OUTSIDE", name, f"`@{target}` is outside the project or a full path: not read and "
                                                   "not counted", line, level="warning")
            elif entry and entry.is_file() and not same_name(wanted, entry):
                report.add("IMPORT_NOT_FOUND", name, f"`@{target}`: the name on the disk is `{report.name(entry)}`. "
                                                     "The letter case must match", line)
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
                imported = report.read(found)
                if imported is None:
                    continue
                report.measure(found, imported, "always", imported_by=name)
                queue.append((found, imported, hops + 1))


def check(root, given):
    """Run all checks. `given` holds the config keys that are set, the others have their default."""
    report = Report(Path(root).resolve(), given)
    texts = check_roots(report)
    texts.update(check_rules(report))
    check_imports(report, texts)
    budget = report.config["max_total_chars"]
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
        report = check(args.root, load_config(source) if source else {})
    except ConfigError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    print(as_json(report) if args.json else as_text(report))
    return 1 if "fail" in report.statuses().values() else 0


if __name__ == "__main__":
    sys.exit(main())
