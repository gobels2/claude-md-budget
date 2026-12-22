# claude-md-budget

A check for people who use Claude Code every day: it fails when `CLAUDE.md` grows over your budget, or when a rule file stops loading with the files it is about.

Português: [README.pt-BR.md](README.pt-BR.md)

![Two results, one above the other: one long CLAUDE.md fails the check, then a short CLAUDE.md with rule files passes](assets/cover.png)

Point it at a project and it will:

1. **Count.** It adds up the characters that load in every session: `CLAUDE.md`, its `@path` imports and each rule with no `paths`.
2. **Test the rules.** It reads the `paths` of each file in `.claude/rules/` and matches each pattern against the files of the project.
3. **Fail with a reason.** It names the file, the number and the limit, and it exits with code 1.

One Python file. No package to install. No network. No model, so a run has no cost.

## Why this exists

Claude Code [reads `CLAUDE.md` at the start of every session](https://code.claude.com/docs/en/memory#claude-md-files), so each line you add uses context in all your work. The pattern that I use has two parts: a small `CLAUDE.md` for what is always true, and one rule file in `.claude/rules/` for each part of the code.

The pattern decays without a test. The root file grows again. A rule loses its frontmatter and loads in every session. A folder gets a new name, and the pattern of a rule matches nothing. None of these shows an error in your code. I built this so that the commit fails when one of them happens.

### Is this `/doctor prompt-audit`?

No. [`/doctor prompt-audit`](https://code.claude.com/docs/en/memory#audit-your-instruction-files) is a command inside a Claude Code session. Claude reads your instruction files, looks for outdated or conflicting content, and proposes edits. Use it to improve the text.

This tool is a fixed check for CI and for a pre-commit hook. It has no model, it gives the same answer each time, and it does not judge what your rules say. The two work well together.

## What Claude Code loads, and when

I read these facts in the official documentation on 2026-12-21. Several of them depend on the version, so follow the links.

| Fact | Source |
|---|---|
| `CLAUDE.md` in the working directory and in the directories above it loads at the start. One in a subfolder loads when Claude works with a file there. | [How CLAUDE.md files load](https://code.claude.com/docs/en/memory#how-claude-md-files-load) |
| The project file can be `CLAUDE.md` or `.claude/CLAUDE.md`. `CLAUDE.local.md` holds your personal notes for the project and loads at the start too. | [Choose where to put CLAUDE.md files](https://code.claude.com/docs/en/memory#choose-where-to-put-claude-md-files) |
| A file imported with `@path` loads together with the file that imports it. It organizes the text and saves no context. | [Write effective instructions](https://code.claude.com/docs/en/memory#write-effective-instructions) |
| Imports go four hops deep at most. An import in a code span or a fenced code block is skipped. On Windows, an import path with backslashes between folders is not loaded. | [Import additional files](https://code.claude.com/docs/en/memory#import-additional-files) |
| A rule file with no `paths` loads at the start. | [Set up rules](https://code.claude.com/docs/en/memory#set-up-rules) |
| A rule with `paths` loads when Claude uses the Read, Write or Edit tool on a matching file, or views one with a Bash command such as `cat`. A change made with a command such as `sed -i` does not load it. | [Path-specific rules](https://code.claude.com/docs/en/memory#path-specific-rules) |
| If the YAML of a rule does not parse, the rule loads as if it had no `paths`. | [Rule frontmatter reference](https://code.claude.com/docs/en/memory#rule-frontmatter-reference) |
| The target is under 200 lines for each `CLAUDE.md`. | [Write effective instructions](https://code.claude.com/docs/en/memory#write-effective-instructions) |
| With a 200K context window, `/status` shows a warning from 40,000 characters in one file. A second warning is about all files added up, and the page gives no number for it. | [My CLAUDE.md is too large](https://code.claude.com/docs/en/memory#my-claude-md-is-too-large) |
| With the same window, 40,000 characters is also the limit of one rule file that loads on demand. Claude receives only the start of a larger one. With a 1M window, that limit is 200,000 characters on Claude Opus 4.6 and Claude Sonnet 4.6, and 150,000 on later models. | [Claude ignores the end of my subdirectory CLAUDE.md](https://code.claude.com/docs/en/memory#claude-ignores-the-end-of-my-subdirectory-claude-md) |
| After `/compact`, the `CLAUDE.md` of the project root is read again from disk. A rule with `paths` comes back only on demand. | [What survives compaction](https://code.claude.com/docs/en/context-window#what-survives-compaction) |

The last row is the reason for `must_stay_in_root`. A rule that must hold at any time ("never charge a card") belongs in the root file, not in a file that may not be loaded.

`CLAUDE.md` is [context, not enforced configuration](https://code.claude.com/docs/en/memory#write-effective-instructions). This check keeps the text in place. It does not make Claude obey it.

## The pattern, before and after

The folder [example](example) holds an invented pet shop. The source files in it are short stubs.

**Before.** One [CLAUDE.md](example/before/CLAUDE.md) holds the rules for the checkout, the stock and the e-mails. All of it loads, also when you only correct a typo in an e-mail. The file is short so that you can read it here, and the example sets a budget of 4000 characters to match.

```
python check_claude_md.py --root example/before --config example/after/claude-md-budget.toml
```

```
Loads in every session
    5220 chars   112 lines  CLAUDE.md
    5220 chars total, budget 4000

FAIL  TOTAL_OVER_BUDGET    5220 characters load in every session, the budget is 4000

9 checks passed, 1 failed, 0 off, 0 warnings
```

**After.** The same rules, in four files. The [root file](example/after/CLAUDE.md) keeps the commands, the layout, the style and the "Never" list. Each other part is a rule with its own `paths`:

```markdown
---
paths:
  - "src/checkout/**/*.py"
  - "tests/test_cart.py"
---

# Checkout
```

```
python check_claude_md.py --root example/after
```

```
Loads in every session
    1316 chars    34 lines  CLAUDE.md
    1316 chars total, budget 4000

Loads with a matching file
    1717 chars    37 lines  .claude/rules/checkout.md
    1161 chars    27 lines  .claude/rules/emails.md
    1354 chars    32 lines  .claude/rules/stock.md

10 checks passed, 0 failed, 0 off, 0 warnings
```

![The two runs in a terminal: the first ends with 1 failed, the second with 0 failed](assets/before-after.png)

## What you need

- [Python 3.11](https://www.python.org/downloads/) or later
- [Git](https://git-scm.com/downloads), for the install below
- A project with a `CLAUDE.md`

## Install

```
git clone https://github.com/gobels2/claude-md-budget
cd claude-md-budget
python check_claude_md.py --root example/after
```

The last line ends with `10 checks passed, 0 failed, 0 off, 0 warnings`.

To use it in a project, copy `check_claude_md.py` into that project. It is one file with no dependency.

### Never used a terminal?

**Windows**

1. Press the Windows key, type `powershell` and press Enter.
2. Copy the block above, right-click in the window to paste it, and press Enter.
3. Wait until the window shows a new empty line. Compare the text with the sentence above.

**macOS**

1. Press Command and Space, type `terminal` and press Enter.
2. Copy the block above, press Command and V to paste it, and press Enter.
3. Wait until the window shows a new empty line. Compare the text with the sentence above. If `python` is not found, write `python3`.

## Use

```
python check_claude_md.py [--root PATH] [--config FILE] [--json]
```

It asks nothing and it changes no file. The result goes to the terminal. `--json` prints the same result for another program.

| Exit code | Meaning |
|---|---|
| 0 | All checks pass. A warning does not change this. |
| 1 | A check failed. |
| 2 | The config is bad, or there is no `CLAUDE.md` and no `.claude/CLAUDE.md`. |

### In CI

A step for GitHub Actions, after the checkout and the Python setup:

```yaml
- run: python check_claude_md.py
```

### Before each commit

Save this as `.git/hooks/pre-commit`. On macOS and Linux, also run `chmod +x .git/hooks/pre-commit`.

```sh
#!/bin/sh
python check_claude_md.py
```

### The config

Copy [claude-md-budget.example.toml](claude-md-budget.example.toml) to the root of your project as `claude-md-budget.toml`. Each key is optional.

| Key | Default | What it does |
|---|---|---|
| `max_file_chars` | `40000` | The limit for each `CLAUDE.md`, import and rule file. If your team works with a 1M window only, set the limit of your model here. |
| `max_total_chars` | `0` (off) | The budget for all text that loads in every session. Start with your number of today. |
| `warn_lines` | `200` | Over this number of lines, a `CLAUDE.md` gets a warning. |
| `always_loaded` | `["CLAUDE.md"]` | The files to start from. The first one is the root file. `.claude/CLAUDE.md` is added when it exists. |
| `rules_dir` | `".claude/rules"` | The folder of the rule files. A folder that you set here must exist, or the exit code is 2. |
| `require_paths` | `true` | A rule with no `paths` fails. |
| `always_on_rules` | `[]` | Rules that load in every session on purpose. They count in the total. |
| `must_stay_in_root` | `[]` | Headings or phrases that the root file must keep. |

### The checks

| Id | It fails when |
|---|---|
| `FILE_OVER_LIMIT` | One file has more characters than `max_file_chars`. |
| `TOTAL_OVER_BUDGET` | The files that load in every session have more characters than `max_total_chars`. |
| `RULE_NO_PATHS` | A rule has no `paths` and is not in `always_on_rules`. |
| `FRONTMATTER_INVALID` | The YAML of a rule does not parse, or this tool cannot read it. One cause is `- **/*.py` with no quotes. |
| `DEAD_PATTERN` | A pattern matches no file of the project. |
| `ROOT_ANCHOR_MISSING` | A heading or phrase of `must_stay_in_root` left the root file. |
| `IMPORT_NOT_FOUND` | An `@path` import points to no file, or the letter case is wrong. |
| `IMPORT_BACKSLASH` | An import path has backslashes between folders. |
| `IMPORT_TOO_DEEP` | An import is more than four hops away. |
| `NOT_UTF8` | A file is not UTF-8 text. It is not counted and not checked. |

Three more lines are warnings:

- `FILE_LONG`: a file has more lines than `warn_lines`.
- `IMPORT_OUTSIDE`: an import leaves the project or has a full path, such as `@~/.claude/mine.md`. The tool does not read that file and does not count it.
- `LOCAL_NOT_COUNTED`: there is a `CLAUDE.local.md`, and it is not in `always_loaded`.

Put a package name such as `@types/node` in backticks. Outside backticks it has the form of an import, because [import parsing skips code spans and fenced code blocks](https://code.claude.com/docs/en/memory#import-additional-files), and the check fails with `IMPORT_NOT_FOUND`.

## What it does not do

- It counts characters, not tokens.
- It sees one project. It does not see your user files in `~/.claude`, a managed policy file or a `CLAUDE.md` in a folder above.
- It does not count `CLAUDE.local.md`, because CI does not have that personal file. It prints a warning. To count it on your computer, add it to `always_loaded`. Where the file does not exist, that config gives exit code 2.
- It does not look for a `CLAUDE.md` or a `.claude/rules/` in subfolders. Run it again with another `--root` for those.
- It does not follow imports inside a rule that has `paths`.
- It does not follow a folder in `.claude/rules/` that is a symbolic link.
- It does not read all of YAML. It reads maps, lists, quoted text and block text. For another form, it fails with "this tool cannot read", also when the YAML is valid. Examples:
  - An anchor, a tag, the merge key `<<`, a complex key (`? key`), or a key that is there twice.
  - A list item on the line after its `-`, a quoted text on more than one line, or an escape in double quotes, such as `\n` or `\x41`.
  - Text with no quotes on more than one line with a blank line inside, a tab inside block text or in a comment, or a block header with a number, such as `|2`.
  - Inside `[ ]` or `{ }`: a comment, a value on more than one line, a `key: value` in a list, a value that starts with `-` with no quotes, a map entry with no value (`{a, b}`), a map with no space after its colons (`{"a":1}`), or a line that has no more indent than its key. A closing bracket can have the indent of its key.
- It cannot see if Claude loaded a rule. The [`InstructionsLoaded` hook](https://code.claude.com/docs/en/hooks#instructionsloaded) logs that.
- Some details are not documented. The tool selects one reading, and Claude Code can be different:
  - A pattern that names a folder with no wildcard, such as `src/api`, matches no file. Write `src/api/**/*`.
  - A pattern with `./` at the start matches no file. Write `src/**/*.ts`, not `./src/**/*.ts`.
  - Upper and lower case must match, in patterns, in imports and in the name `CLAUDE.md`. Windows and Linux give the same answer.
  - An import counts only at the start of a line or after a space. A full stop or comma at its end is ignored.
  - An import inside an HTML comment is followed. Its file is counted, and an absent file fails the check.

## How it works

The count is decoded characters, after the BOM is removed and with each CRLF counted as LF, so Windows and Linux give the same number. Frontmatter and HTML comments are in the count. Claude Code [removes block-level HTML comments](https://code.claude.com/docs/en/memory#how-claude-md-files-load) from `CLAUDE.md`, and the [frontmatter of a rule](https://code.claude.com/docs/en/memory#rule-frontmatter-reference), before Claude sees the text. So the total can be higher than what Claude receives.

The files of the project come from `git ls-files`, so a file that git does not know does not keep a pattern alive. A tracked file that is gone from the disk does not count either. With no git, the tool walks the folder and skips `.git` and `node_modules`.

A pattern starts at the folder that holds `.claude`. A pattern with no slash, such as `*.md`, matches at any depth, as in the [documentation](https://code.claude.com/docs/en/memory#path-specific-rules).

The tests are in [tests](tests). Run them with `python -m unittest discover tests`. One of them compares the two outputs in this README with a real run.

## Credits and licence

MIT. See [LICENSE](LICENSE).

- [Claude Code documentation](https://code.claude.com/docs/en/memory): the source of each fact about loading. This project is independent and is not made by Anthropic.

The Ohna name, mark and cover art are not part of the MIT licence.

Built by [Leo Göbel](https://github.com/gobels2) with Claude Code · [ohna.net](https://ohna.net)
