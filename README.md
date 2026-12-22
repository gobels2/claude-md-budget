# claude-md-budget

A check for people who use Claude Code every day: it fails when `CLAUDE.md` grows over your budget, or when a rule file stops loading with the files it is about.

Português: [README.pt-BR.md](README.pt-BR.md)

![On the left, one long CLAUDE.md fails the check. On the right, a short CLAUDE.md with three rule files passes](assets/cover.png)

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
| A file imported with `@path` loads together with the file that imports it. It organizes the text and saves no context. | [Write effective instructions](https://code.claude.com/docs/en/memory#write-effective-instructions) |
| Imports go four hops deep at most. An import in a code span or a fenced code block is skipped. On Windows, an import path with backslashes between folders is not loaded. | [Import additional files](https://code.claude.com/docs/en/memory#import-additional-files) |
| A rule file with no `paths` loads at the start. | [Set up rules](https://code.claude.com/docs/en/memory#set-up-rules) |
| A rule with `paths` loads when Claude uses the Read, Write or Edit tool on a matching file, or views one with a Bash command such as `cat`. A change made with a command such as `sed -i` does not load it. | [Path-specific rules](https://code.claude.com/docs/en/memory#path-specific-rules) |
| If the YAML of a rule does not parse, the rule loads as if it had no `paths`. | [Rule frontmatter reference](https://code.claude.com/docs/en/memory#rule-frontmatter-reference) |
| The target is under 200 lines for each `CLAUDE.md`. | [Write effective instructions](https://code.claude.com/docs/en/memory#write-effective-instructions) |
| With a 200K context window, `/status` shows a warning from 40,000 characters in one file. A second warning is about all files added up, and the page gives no number for it. | [My CLAUDE.md is too large](https://code.claude.com/docs/en/memory#my-claude-md-is-too-large) |
| With the same window, 40,000 characters is also the limit of one rule file that loads on demand. Claude receives only the start of a larger one. | [Claude ignores the end of my subdirectory CLAUDE.md](https://code.claude.com/docs/en/memory#claude-ignores-the-end-of-my-subdirectory-claude-md) |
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

8 checks passed, 1 failed, 0 off, 0 warnings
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

9 checks passed, 0 failed, 0 off, 0 warnings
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

The last line ends with `9 checks passed, 0 failed, 0 off, 0 warnings`.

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
| 2 | The config is bad, or there is no `CLAUDE.md`. |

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
| `max_file_chars` | `40000` | The limit for each `CLAUDE.md`, import and rule file. |
| `max_total_chars` | `0` (off) | The budget for all text that loads in every session. Start with your number of today. |
| `warn_lines` | `200` | Over this number of lines, a `CLAUDE.md` gets a warning. |
| `always_loaded` | `["CLAUDE.md"]` | The files to start from. The first one is the root file. |
| `rules_dir` | `".claude/rules"` | The folder of the rule files. |
| `require_paths` | `true` | A rule with no `paths` fails. |
| `always_on_rules` | `[]` | Rules that load in every session on purpose. They count in the total. |
| `must_stay_in_root` | `[]` | Headings or phrases that the root file must keep. |

### The checks

| Id | It fails when |
|---|---|
| `FILE_OVER_LIMIT` | One file has more characters than `max_file_chars`. |
| `TOTAL_OVER_BUDGET` | The files that load in every session have more characters than `max_total_chars`. |
| `RULE_NO_PATHS` | A rule has no `paths` and is not in `always_on_rules`. |
| `FRONTMATTER_INVALID` | The YAML of a rule does not parse. A common cause is `- **/*.py` with no quotes. |
| `DEAD_PATTERN` | A pattern matches no file of the project. |
| `ROOT_ANCHOR_MISSING` | A heading or phrase of `must_stay_in_root` left the root file. |
| `IMPORT_NOT_FOUND` | An `@path` import points to no file. |
| `IMPORT_BACKSLASH` | An import path has backslashes between folders. |
| `IMPORT_TOO_DEEP` | An import is more than four hops away. |

Two more lines are warnings: `FILE_LONG` for `warn_lines`, and `IMPORT_OUTSIDE` for an import that leaves the project, such as `@~/.claude/mine.md`. The tool does not read that file and does not count it.

## What it does not do

- It counts characters, not tokens.
- It sees one project. It does not see your user files in `~/.claude`, a managed policy file or a `CLAUDE.md` in a folder above.
- It does not look for a `CLAUDE.md` or a `.claude/rules/` in subfolders. Run it again with another `--root` for those.
- It does not follow imports inside a rule that has `paths`.
- It does not follow a folder in `.claude/rules/` that is a symbolic link.
- It reads the part of YAML that a rule needs, not all of YAML.
- It cannot see if Claude loaded a rule. The [`InstructionsLoaded` hook](https://code.claude.com/docs/en/hooks#instructionsloaded) logs that.
- Some details are not documented, and the tool selects the strict reading. A pattern that names a folder with no wildcard, such as `src/api`, matches no file: write `src/api/**/*`. Upper and lower case must match. An import counts only at the start of a line or after a space, and a full stop or comma at its end is ignored.

## How it works

The count is decoded characters, after the BOM is removed and with each CRLF counted as LF, so Windows and Linux give the same number. Frontmatter and HTML comments are in the count.

The files of the project come from `git ls-files`, so a file that only exists on your computer does not keep a pattern alive. With no git, the tool walks the folder and skips `.git` and `node_modules`.

A pattern starts at the folder that holds `.claude`. A pattern with no slash, such as `*.md`, matches at any depth, as in the [documentation](https://code.claude.com/docs/en/memory#path-specific-rules).

The tests are in [tests](tests). Run them with `python -m unittest discover tests`. One of them compares the two outputs in this README with a real run.

## Credits and licence

MIT. See [LICENSE](LICENSE).

- [Claude Code documentation](https://code.claude.com/docs/en/memory): the source of each fact about loading. This project is independent and is not made by Anthropic.

The Ohna name, mark and cover art are not part of the MIT licence.

Built by [Leo Göbel](https://github.com/gobels2) with Claude Code · [ohna.net](https://ohna.net)
