"""Run from the repository root: python -m unittest discover tests"""
import contextlib
import io
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from collections import namedtuple
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
FIXTURES = Path(__file__).resolve().parent / "fixtures"
sys.path.insert(0, str(REPO))

import check_claude_md as tool  # noqa: E402

Run = namedtuple("Run", "code out err")


def run(root, *args):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = tool.main(["--root", str(REPO / root), *args])
    return Run(code, out.getvalue(), err.getvalue())


def rule(*patterns, body="Keep it short.\n"):
    listed = "".join(f'  - "{p}"\n' for p in patterns)
    return f"---\npaths:\n{listed}---\n\n{body}"


class ProjectCase(unittest.TestCase):
    """Each test builds a small project in a temporary folder with no git."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.write("CLAUDE.md", "# Project\n")

    def write(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text if isinstance(text, bytes) else text.encode("utf-8"))

    def run_with(self, config="", *args):
        self.write("claude-md-budget.toml", config)
        return run(self.root, *args)

    def report(self, config=""):
        return json.loads(self.run_with(config, "--json").out)

    def statuses(self, config=""):
        return {c["id"]: c["status"] for c in self.report(config)["checks"]}


class ExampleTest(unittest.TestCase):
    def test_example_after_passes(self):
        self.assertEqual(run("example/after").code, 0)

    def test_example_before_fails_with_the_same_config(self):
        result = run("example/before", "--config", str(REPO / "example/after/claude-md-budget.toml"))
        self.assertEqual(result.code, 1)
        self.assertIn("TOTAL_OVER_BUDGET", result.out)

    def test_example_config_holds_the_defaults(self):
        path = REPO / "claude-md-budget.example.toml"
        self.assertEqual({**tool.DEFAULTS, **tool.load_config(path)}, tool.DEFAULTS)
        text = path.read_text(encoding="utf-8")
        for key in tool.DEFAULTS:
            self.assertRegex(text, rf"(?m)^(# )?{key} = ")
        self.assertIn(f'# rules_dir = "{tool.DEFAULTS["rules_dir"]}"', text)

    def test_readme_shows_the_real_output_of_both_runs(self):
        before = run("example/before", "--config", str(REPO / "example/after/claude-md-budget.toml")).out
        after = run("example/after").out
        for name in ("README.md", "README.pt-BR.md"):
            readme = (REPO / name).read_text(encoding="utf-8")
            self.assertIn(before.strip(), readme, name)
            self.assertIn(after.strip(), readme, name)


class SizeTest(ProjectCase):
    def test_one_char_over_the_file_limit_fails_and_shows_both_numbers(self):
        self.write("CLAUDE.md", "x" * 40000)
        self.assertEqual(self.run_with().code, 0)
        self.write("CLAUDE.md", "x" * 40001)
        result = self.run_with()
        self.assertEqual(result.code, 1)
        for text in ("FILE_OVER_LIMIT", "40001", "40000"):
            self.assertIn(text, result.out)

    def test_file_limit_covers_a_rule_that_loads_on_demand(self):
        self.write("src/a.py", "")
        self.write(".claude/rules/big.md", rule("src/*.py", body="x" * 200))
        result = self.run_with("max_file_chars = 100")
        self.assertEqual(result.code, 1)
        self.assertIn(".claude/rules/big.md", result.out.split("FILE_OVER_LIMIT", 1)[1])

    def test_total_budget_is_off_by_default_and_fails_when_set(self):
        self.write("CLAUDE.md", "@extra.md\n" + "x" * 30000)
        self.write("extra.md", "x" * 30000)
        self.assertEqual(self.run_with().code, 0)
        self.assertEqual(self.statuses()["TOTAL_OVER_BUDGET"], "off")
        result = self.run_with("max_total_chars = 60009")
        self.assertEqual(result.code, 1)
        self.assertIn("TOTAL_OVER_BUDGET", result.out)
        self.assertIn("60010", result.out)
        self.assertEqual(self.run_with("max_total_chars = 60010").code, 0)

    def test_more_than_200_lines_is_a_warning_and_exit_0(self):
        self.write("CLAUDE.md", "line\n" * 200)
        self.assertNotIn("WARN", self.run_with().out)
        self.write("CLAUDE.md", "line\n" * 201)
        result = self.run_with()
        self.assertEqual(result.code, 0)
        self.assertRegex(result.out, r"WARN.*201 lines.*200")

    def test_crlf_and_bom_count_like_lf(self):
        text = "# Título\n\nUma linha.\n"
        self.write("CLAUDE.md", text)
        lf = self.report()["total_chars"]
        self.write("CLAUDE.md", b"\xef\xbb\xbf" + text.replace("\n", "\r\n").encode("utf-8"))
        self.assertEqual(self.report()["total_chars"], lf)
        self.assertEqual(lf, len(text))


class RuleTest(ProjectCase):
    def test_rule_without_paths_fails(self):
        for text in ("Be kind.\n", "---\ndescription: tone\n---\nBe kind.\n", "---\npaths: []\n---\nBe kind.\n",
                     "---\npaths:\n---\nBe kind.\n", "---\npaths: ~\n---\nBe kind.\n",
                     "---\npaths: null\n---\nBe kind.\n"):
            with self.subTest(text):
                self.write(".claude/rules/tone.md", text)
                result = self.run_with()
                self.assertEqual(result.code, 1)
                self.assertIn("RULE_NO_PATHS", result.out)
                self.assertNotIn("DEAD_PATTERN", result.out)
                self.assertIn(".claude/rules/tone.md", result.out)

    def test_rule_listed_in_always_on_passes_and_counts_in_the_total(self):
        text = "Be kind.\n"
        self.write(".claude/rules/team/tone.md", text)
        result = self.report('always_on_rules = ["team/tone.md"]')
        self.assertTrue(result["ok"])
        self.assertEqual(result["total_chars"], len("# Project\n") + len(text))

    def test_require_paths_can_be_turned_off(self):
        self.write(".claude/rules/tone.md", "Be kind.\n")
        self.assertEqual(self.run_with("require_paths = false").code, 0)

    def test_scoped_rule_stays_out_of_the_total(self):
        self.write("src/a.py", "")
        self.write(".claude/rules/py.md", rule("src/*.py"))
        self.assertEqual(self.report()["total_chars"], len("# Project\n"))

    def test_paths_as_comma_string_and_with_braces(self):
        self.write("src/a/b.tsx", "")
        self.write("lib/c.py", "")
        for value in ('"src/**/*.{ts,tsx}, lib/*.py"', "src/**/*.{ts,tsx}, lib/*.py",
                      "['src/**/*.{ts,tsx}', \"lib/*.py\"]  # two", '\n- "src/**/*.{ts,tsx}"\n# note\n- lib/*.py',
                      '[\n  "src/**/*.{ts,tsx}",\n  "lib/*.py",\n]'):
            with self.subTest(value):
                self.write(".claude/rules/web.md", f"---\npaths: {value}\n---\nText.\n")
                result = self.report()
                self.assertTrue(result["ok"], result["findings"])
                scoped = [f for f in result["files"] if f["loads"] == "on demand"]
                self.assertEqual(scoped[0]["paths"], ["src/**/*.{ts,tsx}", "lib/*.py"])

    def test_pattern_that_matches_no_file_fails(self):
        self.write("src/stock/count.py", "")
        self.write(".claude/rules/stock.md", rule("src/stock/*.py", "src/inventory/**/*.py"))
        result = self.run_with()
        self.assertEqual(result.code, 1)
        self.assertIn("DEAD_PATTERN", result.out)
        self.assertIn("src/inventory/**/*.py", result.out)
        self.assertNotIn("src/stock/*.py", result.out)

    def test_untracked_file_does_not_keep_a_pattern_alive(self):
        if not shutil.which("git"):
            self.skipTest("git is not on PATH")

        def git(*args):
            subprocess.run(["git", *args], cwd=self.root, check=True, capture_output=True)

        self.write(".claude/rules/py.md", rule("src/*.py"))
        self.write("src/a.py", "")
        git("init", "-q")
        git("add", "CLAUDE.md")
        self.assertEqual(self.statuses()["DEAD_PATTERN"], "fail")
        git("add", "src/a.py")
        self.assertEqual(self.statuses()["DEAD_PATTERN"], "pass")

    def test_moved_file_that_is_not_staged_does_not_keep_a_pattern_alive(self):
        if not shutil.which("git"):
            self.skipTest("git is not on PATH")
        self.write(".claude/rules/py.md", rule("src/*.py"))
        self.write("src/a.py", "")
        for args in (["init", "-q"], ["add", "."]):
            subprocess.run(["git", *args], cwd=self.root, check=True, capture_output=True)
        self.assertEqual(self.statuses()["DEAD_PATTERN"], "pass")
        (self.root / "src").rename(self.root / "lib")
        self.assertEqual(self.statuses()["DEAD_PATTERN"], "fail")

    def test_rules_dir_that_does_not_exist_is_exit_2(self):
        self.write(".claude/rules/tone.md", "Be kind.\n")
        for name in (".claude/rulse", ".claude/Rules"):
            with self.subTest(name):
                result = self.run_with(f'rules_dir = "{name}"')
                self.assertEqual(result.code, 2)
                self.assertIn(name, result.err)

    def test_project_with_no_rules_folder_passes(self):
        self.assertEqual(self.run_with().code, 0)

    def test_dead_pattern_message_claims_only_what_the_tool_knows(self):
        self.write("src/a.ts", "")
        self.write(".claude/rules/web.md", rule("./src/*.ts"))
        out = self.run_with().out
        self.assertIn("matches no file by this tool's reading", out)
        self.assertNotIn("never loads", out)

    def test_walk_without_git_skips_node_modules(self):
        self.write("node_modules/pkg/index.js", "")
        self.write(".claude/rules/js.md", rule("**/*.js"))
        self.assertEqual(self.statuses()["DEAD_PATTERN"], "fail")

    def test_rules_dir_in_a_subfolder_uses_the_folder_that_holds_dot_claude(self):
        self.write("packages/web/src/a.ts", "")
        self.write("packages/web/.claude/rules/web.md", rule("src/*.ts"))
        self.assertEqual(self.run_with('rules_dir = "packages/web/.claude/rules"').code, 0)

    def test_bad_frontmatter_is_named(self):
        result = run(FIXTURES / "bad-frontmatter")
        self.assertEqual(result.code, 1)
        found = re.findall(r"FRONTMATTER_INVALID\s+(\S+):", result.out)
        names = sorted(p.name for p in (FIXTURES / "bad-frontmatter/.claude/rules").glob("*.md"))
        self.assertEqual(len(names), 12)
        self.assertEqual(sorted(Path(f).name for f in found), names)
        self.assertNotIn("RULE_NO_PATHS", result.out)

    def frontmatter_messages(self, fields):
        self.write("src/a.py", "")
        self.write(".claude/rules/py.md", f"---\n{fields}\n---\nText.\n")
        return [f["message"] for f in self.report()["findings"] if f["id"] == "FRONTMATTER_INVALID"]

    def test_valid_yaml_in_other_fields_is_accepted(self):
        for fields in ("don't: x", "description: it's fine\n  and goes on", 'tags: [a, "b, c", [d]]  # note',
                       "map: {a: 1, b: [x, y]}", "hooks:\n  - name: a\n    run: b\n  - name: c", "a:\n  b:\n    c: d",
                       "note: |\n  a: b: c\n\n  [open", "list:\n- a\n- b", "url: https://example.com/a#b",
                       "empty:", "tags: [\n  a,\n  b,\n]", "text:\n  on the next line"):
            with self.subTest(fields):
                self.assertEqual(self.frontmatter_messages(fields + '\npaths:\n  - "src/*.py"'), [])

    def test_list_on_more_than_one_line_is_read(self):
        self.write("src/a/b.ts", "")
        self.write("lib/c.py", "")
        for value in ('[\n  "src/**/*.ts",\n  "lib/*.py"\n]', '[\n  "src/**/*.ts",\n  "lib/*.py",\n]',
                      '["src/**/*.ts",\n  "lib/*.py"]', '[\n  src/**/*.ts,\n  lib/*.py\n  ]',
                      '[\n  "src/**/*.ts"\n  , "lib/*.py"\n]', '[\n  "src/**/*.ts",\n\n  "lib/*.py"\n\n]',
                      '\n  [\n    "src/**/*.ts",\n    "lib/*.py"\n  ]'):
            with self.subTest(value):
                self.write(".claude/rules/web.md", f"---\npaths: {value}\n---\nText.\n")
                result = self.report()
                self.assertTrue(result["ok"], result["findings"])
                scoped = [f for f in result["files"] if f["loads"] == "on demand"]
                self.assertEqual(scoped[0]["paths"], ["src/**/*.ts", "lib/*.py"])

    def test_map_on_more_than_one_line_is_read(self):
        for field in ("x: {\n  a: 1,\n  b: 2\n}", "x: {\n  a: 1,\n  b: 2,\n}", "x: {a: 1,\n  b: 2}",
                      "x: {\n  a: [\n    1,\n    2\n  ],\n  b:\n    2\n}"):
            with self.subTest(field):
                self.assertEqual(self.frontmatter_messages(field + '\npaths:\n  - "src/*.py"'), [])

    def test_plain_value_in_a_list_or_map_cannot_start_with_a_block_sign(self):
        for field in ("engines: {node: >=18}", "python: [>=3.11]", "python: [>=3.11, <4]", "x: [|a]", "x: {>a: 1}"):
            with self.subTest(field):
                messages = self.frontmatter_messages(field + '\npaths:\n  - "src/*.py"')
                self.assertEqual(len(messages), 1)
                self.assertIn("needs quotes", messages[0])

    def test_list_that_never_closes_is_named_as_broken(self):
        for fields in ('tags: [a, b\npaths:\n  - "src/*.py"', 'tags: [a, b\npaths: ["src/*.py"]',
                       'x: {a: 1\npaths: ["src/*.{py,pyi}"]', 'x: [a, "b\npaths: [src/*.py]'):
            with self.subTest(fields):
                messages = self.frontmatter_messages(fields)
                self.assertIn("does not close", messages[0])
                self.assertIn("The rule loads in every session", messages[0])

    def test_yaml_that_the_tool_cannot_read_is_never_passed(self):
        for fields in ('paths:\n  -\n    "src/*.py"', 'paths: "src/\\x41.py"', 'x: &a b\npaths: "src/*.py"',
                       'x: !tag b\npaths: "src/*.py"', "x: " + "[" * 5000, 'x: [a\n  b]\npaths: "src/*.py"',
                       'x: {a\n  : 1}\npaths: "src/*.py"', 'x: {"a"\n  : 1}\npaths: "src/*.py"',
                       'x: [a,\nb]\npaths: "src/*.py"', 'x: [a, # c\n  b]\npaths: "src/*.py"',
                       'x: << # c\npaths: "src/*.py"', 'x: = # c\npaths: "src/*.py"',
                       'x: <<\npaths: "src/*.py"', 'x: [<<]\npaths: "src/*.py"', 'x: {<<: 1}\npaths: "src/*.py"',
                       'x: [b: {c: 1}]\npaths: "src/*.py"', 'x: [b: [c]]\npaths: "src/*.py"',
                       'x: {a: 1, a: 2}\npaths: "src/*.py"',
                       'paths: {a: b}', 'x: 1\nx: 2\npaths: "src/*.py"'):
            with self.subTest(fields):
                messages = self.frontmatter_messages(fields)
                self.assertEqual(len(messages), 1)
                self.assertIn("this tool cannot read", messages[0])
                self.assertNotIn("\n", messages[0])

    def test_other_fields_do_not_break_a_good_rule(self):
        self.write("src/a.py", "")
        self.write(".claude/rules/py.md", '---\ndescription: >\n  two: lines\n  here\ntags: [a, b]\n'
                                          'owner:\n  team: web\npaths:\n  - src/*.py  # code\n---\nText.\n')
        self.assertEqual(self.run_with().code, 0)


class GlobTest(unittest.TestCase):
    """The rows of the pattern table in the Claude Code documentation, and the two bracket cases."""

    def check(self, pattern, yes=(), no=()):
        match = tool.compile_patterns([pattern])[pattern]
        for path in yes:
            self.assertTrue(match(path), f"{pattern} should match {path}")
        for path in no:
            self.assertFalse(match(path), f"{pattern} should not match {path}")

    def test_documented_patterns(self):
        self.check("**/*.ts", yes=["a.ts", "src/deep/a.ts"], no=["a.tsx"])
        self.check("src/**/*", yes=["src/a", "src/b/c.md"], no=["lib/src/a", "src"])
        self.check("*.md", yes=["a.md", "docs/deep/a.md"], no=["a.mdx"])
        self.check("/*.md", yes=["a.md"], no=["docs/a.md"])
        self.check("src/components/*.tsx", yes=["src/components/a.tsx"],
                   no=["src/components/x/a.tsx", "app/src/components/a.tsx"])

    def test_brackets(self):
        self.check("src/[ab].py", yes=["src/a.py"], no=["src/c.py"])
        self.check("src/[!ab].py", yes=["src/c.py"], no=["src/a.py"])
        self.check("src[!-b]a.py", yes=["src_a.py"], no=["src/a.py", "src-a.py"])
        self.check("photos [2024/**", no=["photos [2024/a.png"])
        self.check(r"photos \[2024/**", yes=["photos [2024/a.png"])

    def test_braces(self):
        self.check("{a,b}/{c,d}/*.{ts,tsx}", yes=["a/d/x.ts", "b/c/x.tsx"], no=["a/b/x.ts"])

    def test_pattern_over_the_brace_budget_matches_nothing(self):
        big = "src/" + "{a,b}" * 10 + ".py"
        self.check(big, no=["src/" + "a" * 10 + ".py"])
        self.check("src/" + "{a,b}" * 9 + ".py", yes=["src/" + "a" * 9 + ".py"])


class RootAnchorTest(ProjectCase):
    CONFIG = 'must_stay_in_root = ["## Never", "ask before a refund"]'

    def test_missing_root_anchor_fails(self):
        self.write("CLAUDE.md", "# Project\n\n## Never\n\nAlways ask before\na refund.\n")
        self.assertEqual(self.run_with(self.CONFIG).code, 0)
        self.write("CLAUDE.md", "# Project\n\n### Never\n\nAlways ask before\na refund.\n")
        result = self.run_with(self.CONFIG)
        self.assertEqual(result.code, 1)
        self.assertIn("ROOT_ANCHOR_MISSING", result.out)
        self.assertIn("## Never", result.out)

    def test_anchor_inside_an_html_comment_does_not_count(self):
        self.write("CLAUDE.md", "# Project\n\n<!--\n## Never\nask before a refund\n-->\n")
        found = [f for f in self.report(self.CONFIG)["findings"] if f["id"] == "ROOT_ANCHOR_MISSING"]
        self.assertEqual(len(found), 2)


class StartFilesTest(ProjectCase):
    """The other places of a project file that loads at the start, and files that cannot be counted."""

    def test_claude_md_in_dot_claude_counts_by_default(self):
        self.write(".claude/CLAUDE.md", "12345")
        for config in ("", 'always_loaded = ["CLAUDE.md"]'):
            self.assertEqual(self.report(config)["total_chars"], len("# Project\n") + 5)

    def test_claude_md_in_dot_claude_is_enough(self):
        (self.root / "CLAUDE.md").unlink()
        self.write(".claude/CLAUDE.md", "## Never\n")
        result = self.run_with('must_stay_in_root = ["## Never"]')
        self.assertEqual(result.code, 0, result.err)
        self.assertIn(".claude/CLAUDE.md", result.out)

    def test_claude_local_md_is_a_warning_and_is_not_counted(self):
        self.write("CLAUDE.local.md", "x" * 50000)
        result = self.run_with()
        self.assertEqual(result.code, 0)
        self.assertRegex(result.out, r"WARN .*CLAUDE\.local\.md.*always_loaded")
        self.assertEqual(self.report()["total_chars"], len("# Project\n"))

    def test_claude_local_md_in_always_loaded_is_counted(self):
        self.write("CLAUDE.local.md", "12345")
        result = self.report('always_loaded = ["CLAUDE.md", "CLAUDE.local.md"]')
        self.assertEqual(result["total_chars"], len("# Project\n") + 5)
        self.assertEqual(result["findings"], [])

    def test_wrong_letter_case_of_claude_md_is_exit_2(self):
        (self.root / "CLAUDE.md").unlink()
        self.write("claude.md", "# Project\n")
        result = self.run_with()
        self.assertEqual(result.code, 2)
        self.assertIn("claude.md", result.err)

    def test_wrong_letter_case_in_dot_claude_is_exit_2(self):
        self.write(".claude/claude.md", "12345")
        self.assertEqual(self.run_with().code, 2)
        (self.root / "CLAUDE.md").unlink()
        self.assertEqual(self.run_with().code, 2)

    def test_file_that_is_not_utf_8_fails(self):
        self.write("CLAUDE.md", "@gone.md\n".encode("utf-16"))
        self.write(".claude/rules/tone.md", "caf\u00e9".encode("latin-1"))
        self.write(".claude/rules/more.md", "@gone.md\n".encode("utf-16-le"))
        result = self.run_with()
        self.assertEqual(result.code, 1)
        self.assertEqual(result.out.count("FAIL  NOT_UTF8"), 3)


class ImportTest(ProjectCase):
    def test_import_with_the_wrong_letter_case_fails(self):
        self.write("docs/a.md", "Guide.\n")
        for target in ("Docs/a.md", "docs/A.md"):
            with self.subTest(target):
                self.write("CLAUDE.md", f"@{target}\n")
                result = self.run_with()
                self.assertEqual(result.code, 1)
                self.assertRegex(result.out, r"IMPORT_NOT_FOUND .*docs/a\.md")

    def test_import_inside_an_html_comment_is_followed(self):
        self.write("CLAUDE.md", "<!--\n" "@gone.md\n-->\n")
        self.assertIn("IMPORT_NOT_FOUND", self.run_with().out)

    def test_package_name_outside_backticks_counts_as_an_import(self):
        self.write("CLAUDE.md", "Add @types/node first.\n")
        self.assertIn("IMPORT_NOT_FOUND", self.run_with().out)
        self.write("CLAUDE.md", "Add `@types/node` first.\n")
        self.assertEqual(self.run_with().code, 0)

    def test_import_with_a_full_path_is_a_warning(self):
        self.write("docs/a.md", "Guide.\n")
        self.write("CLAUDE.md", f"@{(self.root / 'docs/a.md').as_posix()}\n".replace(" ", "\\ "))
        result = self.run_with()
        self.assertEqual((result.code, result.out.count("IMPORT_OUTSIDE")), (0, 1))

    def test_import_of_absent_file_fails(self):
        self.write("CLAUDE.md", "# Project\n\nSee @docs/gone.md for more.\n")
        result = self.run_with()
        self.assertEqual(result.code, 1)
        self.assertIn("IMPORT_NOT_FOUND", result.out)
        self.assertIn("CLAUDE.md:3", result.out)

    def test_import_inside_code_block_is_skipped(self):
        self.write("CLAUDE.md", "Use `@docs/a.md` or ``@docs/b.md``.\n\n```text\n@docs/c.md\n```\n\n"
                                "~~~~\n~~~\n@docs/d.md\n~~~~\n")
        self.assertEqual(self.run_with().code, 0)
        self.write("CLAUDE.md", "```\ncode\n```\n@docs/e.md\n")
        self.assertIn("docs/e.md", self.run_with().out)

    def test_mail_and_mention_are_not_imports(self):
        self.write("CLAUDE.md", "Write to shop@example.com or ask @ana.\n")
        self.assertEqual(self.run_with().code, 0)

    def test_import_with_backslashes_fails(self):
        self.write("docs/guide.md", "Guide.\n")
        self.write("CLAUDE.md", "@docs\\guide.md\n")
        result = self.run_with()
        self.assertEqual(result.code, 1)
        self.assertIn("IMPORT_BACKSLASH", result.out)

    def test_import_with_escaped_space_is_read(self):
        self.write("Design Docs/api.md", "12345")
        self.write("CLAUDE.md", "@Design\\ Docs/api.md\n")
        result = self.report()
        self.assertTrue(result["ok"], result["findings"])
        self.assertEqual(result["total_chars"], len("@Design\\ Docs/api.md\n") + 5)

    def test_import_chain_of_five_hops_fails(self):
        result = run(FIXTURES / "five-hops")
        self.assertEqual(result.code, 1)
        self.assertIn("IMPORT_TOO_DEEP", result.out)
        self.assertIn("docs/five.md", result.out)

    def test_import_chain_of_four_hops_passes(self):
        shutil.copytree(FIXTURES / "five-hops", self.root, dirs_exist_ok=True)
        self.write("docs/four.md", "Hop 4, the end.\n")
        self.assertEqual(self.run_with().code, 0)

    def test_import_is_counted_once(self):
        self.write("CLAUDE.md", "@a.md @b.md\n")
        self.write("a.md", "@b.md\n")
        self.write("b.md", "@a.md 12345\n")
        self.assertEqual(self.report()["total_chars"], len("@a.md @b.md\n" "@b.md\n" "@a.md 12345\n"))

    def test_import_from_an_always_on_rule_is_followed(self):
        self.write(".claude/rules/tone.md", "@gone.md\n")
        self.assertIn("IMPORT_NOT_FOUND", self.run_with('always_on_rules = ["tone.md"]').out)

    def test_import_outside_the_root_is_a_warning_and_is_not_read(self):
        self.write("CLAUDE.md", "@~/.claude/mine.md @../other.md\n")
        result = self.run_with()
        self.assertEqual(result.code, 0)
        self.assertEqual(result.out.count("WARN"), 2)


class OutputTest(ProjectCase):
    IDS = ["FILE_OVER_LIMIT", "TOTAL_OVER_BUDGET", "RULE_NO_PATHS", "FRONTMATTER_INVALID", "DEAD_PATTERN",
           "ROOT_ANCHOR_MISSING", "IMPORT_NOT_FOUND", "IMPORT_BACKSLASH", "IMPORT_TOO_DEEP", "NOT_UTF8"]

    def test_json_output_lists_each_check(self):
        self.write("CLAUDE.md", "@gone.md\n")
        result = self.run_with("", "--json")
        data = json.loads(result.out)
        self.assertEqual(result.code, 1)
        self.assertFalse(data["ok"])
        self.assertEqual([c["id"] for c in data["checks"]], self.IDS)
        failed = [c["id"] for c in data["checks"] if c["status"] == "fail"]
        self.assertEqual(failed, ["IMPORT_NOT_FOUND"])
        self.assertEqual(data["findings"][0]["file"], "CLAUDE.md")

    def test_no_claude_md_is_exit_2(self):
        (self.root / "CLAUDE.md").unlink()
        result = self.run_with()
        self.assertEqual(result.code, 2)
        self.assertIn("CLAUDE.md", result.err)

    def test_bad_config_is_exit_2(self):
        for config in ("max_file_chars = ", 'max_file_chars = "big"', "max_file_chars = true", "max_total_chars = -1",
                       "always_loaded = []", 'always_loaded = "CLAUDE.md"', "max_chars = 5"):
            with self.subTest(config):
                result = self.run_with(config)
                self.assertEqual(result.code, 2)
                self.assertIn("claude-md-budget.toml", result.err)
        self.assertEqual(run(self.root, "--config", str(self.root / "gone.toml")).code, 2)

    def test_command_line_exit_code(self):
        self.write(".claude/rules/tone.md", "Be kind.\n")
        done = subprocess.run([sys.executable, str(REPO / "check_claude_md.py"), "--root", str(self.root)],
                              capture_output=True, text=True)
        self.assertEqual((done.returncode, done.stderr), (1, ""))


if __name__ == "__main__":
    unittest.main()
