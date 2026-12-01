# wHACKiest tools

Two reusable pieces for any repository. Pure Python standard library, nothing to install.

## 1. Commit classification (git hooks)

```bash
tools/whackiest/install.sh          # installs pre-commit, prepare-commit-msg and commit-msg hooks
tools/whackiest/install.sh --remove
```

On `git commit` the hooks read the staged diff and score every file (paths, extensions, added and removed lines, new
functions, renames) against the nine prefixes: `whack unbreak polish brainwave experiment blueprint scribble tune checkpoint`.

- **pre-commit** shows the classification, with percentages. If the change spans categories it lists a split plan.
- **prepare-commit-msg** suggests `<prefix>: <description>`. In a terminal you press Enter to accept, `e` to edit the text,
  `t` to change the type, or `a` to skip; ambiguous changes list the runner-up categories. The editor then opens as usual.
- **commit-msg** rejects messages that do not follow the convention (offers to add the right prefix). `--no-verify` skips everything.

Set `GEMINI_API_KEY` to let Gemini refine the type and wording (the staged diff is sent to Gemini; off by default).
`WHACK_NO_AI=1` turns it off, `WHACK_NONINTERACTIVE=1` disables prompts. For the pre-commit framework see `.pre-commit-hooks.yaml`.

`python3 tools/whackiest/hooks.py suggest` prints the suggestion for whatever is staged.

## 2. Personalised README (GitHub Action)

`.github/workflows/whackiest-readme.yml` runs `readme_gen.py` on every push to `main` and commits the README if it changed.

```bash
python3 tools/whackiest/readme_gen.py --dry-run        # preview
python3 tools/whackiest/readme_gen.py --problem PROBLEM_STATEMENT.md
```

It reads the problem statement (`PROBLEM_STATEMENT.md`), manifests, folders, docstrings, API routes and `.env.example`,
decides the project type (AI/ML, fintech, web app, developer tool, mobile) and writes the sections that type needs, for
example Models / Datasets / Evaluation metrics for AI projects, or Financial use case / Transaction workflow / Security
considerations for fintech. Sections it writes carry an invisible marker and are refreshed on the next run; sections a human
wrote are kept untouched. Add a `GEMINI_API_KEY` repository secret for an AI-written overview and feature list.

For other repositories, reuse it as an action: `uses: <owner>/<repo>/tools/whackiest@main`.

Tests: `pytest tools/whackiest/tests`.
