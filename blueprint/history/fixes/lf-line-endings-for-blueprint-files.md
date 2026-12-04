# Fix: LF line endings for blueprint files

**Type:** Fix
**Status:** verified
**Branch:** `fix/lf-line-endings-for-blueprint-files`

## The problem

The global git setting `core.autocrlf=true` checks out every file under
`blueprint/` with CRLF line endings, while the repository stores LF
(`git ls-files --eol blueprint` shows `i/lf w/crlf`). Blueprint computes
checksums from exact file bytes, so they depend on how a file was last written
or checked out:

- The overview fingerprint (`blueprint:source-hash` in
  `blueprint/context/project-overview.md`, a SHA-256 over `project-plan.md` and
  `build-plan.md`) flipped between `48dc…` (LF) in Feature 1's commit and
  `f511…` (CRLF) in Feature 2's, without any plan change.
- Each archive's completion record (`specSha256` in
  `blueprint/history/features/*.md`) was computed from LF spec bytes, so a
  CRLF checkout of the archive no longer matches it.

## The fix

- Add a root `.gitattributes` with one rule: `blueprint/** text eol=lf`. This
  overrides `core.autocrlf` for those paths on every checkout and machine.
  Nothing outside `blueprint/` changes.
- Rewrite the working copies of tracked `blueprint/` files from CRLF to LF.
  The stored content is already LF, so git records no content change for them.
- Recompute the overview fingerprint from the LF plan bytes (the `/overview`
  checkbox-normalized contract) and replace only the `blueprint:source-hash`
  value. No other overview text changes.
- Must not break: `python -m pytest`; ignored files under `blueprint/.state/`
  (e.g. `run.json`) are left alone.

## Build steps

- [x] **Step 1 - Add `.gitattributes` and normalize** - add the rule, rewrite
  CRLF working copies under `blueprint/` to LF, update the overview
  fingerprint. *Done when:* `git ls-files --eol blueprint` shows `w/lf` and
  `attr/text eol=lf` for every tracked file; `git status` lists only
  `.gitattributes`, the overview fingerprint line, and this spec; the
  fingerprint recomputed from the files on disk equals the stored marker; and
  `python -m pytest` passes.
  Note: `git diff` shows only those content changes; `git status` also lists
  the other tracked `blueprint/` files as modified until they are staged,
  because the new attribute asks git to re-store them. Staging them produces
  identical LF blobs, so they drop out of the commit.

## Verify

- `git ls-files --eol blueprint` shows `i/lf w/lf attr/text eol=lf` on each
  line.
- Recompute the fingerprint from disk and compare it with the marker in
  `project-overview.md`; they match.
- After `/complete` merges into `main`, the same two checks still hold (the
  checkout on `main` keeps LF).


<!-- blueprint:completion {"schemaVersion":2,"specBytes":2660,"specSha256":"62a490483cfe9c2e0a3bb64131f144b41efed74acb1909ad77423e475c59e932","branch":"refs/heads/fix/lf-line-endings-for-blueprint-files","head":"bf4acb77c51975f35507fc6db382c38342781e6e","baseRef":"refs/heads/main","baseCommit":"bf4acb77c51975f35507fc6db382c38342781e6e","sourceTree":"40fb358c6a0c3e6e56c4315e2cfbbc8131855234","landing":"local-merge","absentOptional":[]} -->
