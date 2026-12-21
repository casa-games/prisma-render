# Separate the fork from a contribution

[Mac workflow](README.md) · [Local audit](../../casa/audit.py) · [Project guidelines](../../AGENTS.md)

Keep `codex/portable-assets` downstream. Earlier commits on that branch contain fork-specific names, examples and instructions. Restoring the current files leaves those commits in its history. A pull request from this branch would also include unrelated rendering experiments.

| Work | Where it lives |
| --- | --- |
| Original commands and guidance | `./prisma`, `studio/cli.py`, the root README and project instructions follow upstream. |
| Independent site compiler | `./casa-prisma`, `casa/` and `docs/casa/` hold the fork integration, including this checklist, its tests, dependencies and native adapter. |
| Shared experiments | Interchange, portable photo export, editor and WebGPU changes can be tested without the site compiler. Review each on its own merits. |

## Check a committed fork snapshot

From the repository root run `git status --short` and `make -f casa/Makefile audit`. This compares HEAD with the last reviewed development revision pinned in [the local Makefile](../../casa/Makefile). It ignores the three downstream locations, rejects other paths outside a reviewed list and scans changed shared files for known names and local paths. A change to the original launcher, CLI, public examples or project instructions fails this check. Review any new shared path before extending the list. Inspect uncommitted work separately.

Keep additional private names in the local file `info/contribution-terms` inside the Git common directory. Find it with `git rev-parse --git-common-dir`. Enter one literal term per line, including spelling variants. The audit reads this optional file without printing the matching term. It stays outside commits and is shared by worktrees on this Mac. A fresh clone needs its own copy.

To prove that Studio can still build and run on its own, export a clean tree and leave out the fork directories. Use a fresh directory.

```sh
work=$(mktemp -d)
git archive HEAD -- . ':(exclude)casa/**' ':(exclude)docs/casa/**' ':(exclude)casa-prisma' | tar -x -C "$work"
make -C "$work" check-studio check-photo check-portable
```

## Prepare a single fix

Fetch the maintainer's development branch and record its exact commit. Create a worktree from that commit for each new fix. A worktree gives the fix its own directory while sharing the local Git database.

```sh
git fetch --no-tags https://github.com/Mdx2025/prisma-render.git dev
base=$(git rev-parse FETCH_HEAD)
git worktree add -b fix/short-description ../prisma-fix "$base"
```

Reproduce the problem there using a public fixture. Commit just the fix and a focused regression test. Add the project's `Verification:` trailer. A patch from the fork may be useful, but a complete fork commit can carry unrelated files and wording. Keep generated kits, local logs, screenshots with personal paths, agent notes and project-specific examples out. A packaged scene can retain the input data verbatim.

## Review every commit

From the downstream checkout, use the recorded base and the exact expected file list. These examples cover the two existing local candidates.

```sh
python3 casa/audit.py --base "$base" --candidate codex/upstream-editor-darwin \
  --only tests/check_editor.py
python3 casa/audit.py --base "$base" --candidate codex/upstream-webgpu-lifetime \
  --only runtime/webgpu/daemon.mjs tests/check_webgpu_runtime.py
```

This check includes the downstream directories in its rejection rules. Each commit must descend directly along a linear history from the reviewed base. It checks the supplied branch name, authors, committers, messages and each changed file for known markers, including content deleted by a later commit. It rejects merges, out-of-scope files, binary data and unexpected deletions. If the base moves, replay the fix on the new base and rerun the checks.

Inspect the complete patch and metadata yourself. A pattern check cannot recognize every internal reference or decide whether an email address should be public. Check generated metadata and any issue text, PR description or attachments separately. Keep original authorship intact.

```sh
candidate=codex/upstream-editor-darwin
git log --format=fuller --stat -p "$base..$candidate"
git diff --check "$base...$candidate"
git merge-tree --write-tree "$base" "$candidate"
```

Run the relevant tests in the candidate worktree. For these examples use `make check-editor` or, after installing the locked compute dependencies, `make check-webgpu-runtime`. Confirm that the hardware test actually ran. A successful merge simulation establishes that Git can combine the files. It gives no assurance about behavior or maintainer approval.

Only after approval to publish, push the specific topic branch to the fork and target the maintainer's `dev` in the pull request. Review the comparison again before submitting. Keep the integration branch downstream.
