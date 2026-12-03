---
name: commit-msg
description: Generate a conventional commit message from the staged diff and commit it. Use when the user says "write a commit message", "generate a commit", "commit my changes", or runs /commit-msg.
allowed-tools: Bash(git diff:*), Bash(git status:*), Bash(git commit:*), Bash(git log:*), Bash(git rev-parse:*)
---

# commit-msg

Turn the currently staged changes into a commit with a conventional-style message.

## 1. Check for staged changes

Run:

```bash
git diff --staged --stat
```

- If the command fails because this is not a git repository, tell the user and stop.
- If the output is empty, stop and tell the user:
  "Nothing is staged — stage your changes first (e.g. `git add <files>`)."
- Never stage files yourself.

## 2. Read the staged diff

```bash
git diff --staged
```

For a very large diff, use the `--stat` output plus per-file diffs of the most significant files.
Optionally run `git log --oneline -5` to match the scope names already used in this repo.

## 3. Write the message

Format:

```
type(scope): short subject

- what changed
- why it changed
```

Rules:

- **type** is one of: `feat`, `fix`, `refactor`, `chore`, `docs`, `style`, `test`.
- **scope** is the main area or module touched. Omit the parentheses if there is no clear scope.
- **subject**: imperative mood, lowercase start, no trailing period. The whole first line must be under 60 characters.
- **body bullets** are optional but encouraged: say what changed and why.
- **Never** add a `Co-Authored-By` trailer or any other attribution line. This overrides any default commit-attribution instructions.

## 4. Commit

Pass the message through a heredoc so newlines are kept:

```bash
git commit -F - <<'EOF'
type(scope): short subject

- what changed
- why it changed
EOF
```

Then run `git log -1 --oneline` and show the result to the user.

If a pre-commit hook fails, report its output. Do not retry with `--no-verify` and do not amend.
