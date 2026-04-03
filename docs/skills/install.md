# Skill: Install patent-downloader CLI

> This document is intended for coding agents (OpenCode / Cursor / Claw, etc.). Follow the steps below to complete the patent-downloader CLI installation.

## Step 1 — Check uvx

Run the following command to confirm `uvx` is available:

```bash
uvx --version
```

- **Success** (outputs a version number like `uvx 0.10.6`) → Continue to Step 2
- **Failure** (command not found) → **Stop and report error to user**:

  > ❌ `uvx` not found. Please install [uv](https://github.com/astral-sh/uv) first:
  >
  > ```bash
  > curl -LsSf https://astral.sh/uv/install.sh | sh
  > ```
  >
  > Re-run this skill after installation.

## Step 2 — Install patent-downloader CLI

Use `uvx` to run the latest PyPI version every time (no virtual environment needed, ready to use immediately). Always include `@latest` so `uvx` refreshes any cached tool version:

```bash
uvx patent-downloader@latest download --help
```

Verify installation: the output should contain `Download patent(s)` and a list of available parameters.

### Optional: Set up an alias

If the user needs to use it frequently, suggest adding an alias to the shell config:

```bash
alias patent-dl='uvx patent-downloader@latest'
```

## Step 3 — Verify

Run a simple command to confirm everything works:

```bash
uvx patent-downloader@latest info WO2013078254A1
```

Expected output:

```
Patent Information for WO2013078254A1:
  Title: ...
  Inventors: ...
  Assignee: ...
  Publication Date: ...
  URL: https://patents.google.com/patent/WO2013078254A1
```

If the output includes a patent title and URL, the installation was successful.

## Step 4 — Save usage skill

Read the contents of [usage.md](https://raw.githubusercontent.com/Edison-A-N/patent_downloader/main/docs/skills/usage.md) and save it as a skill in your environment:

- **OpenCode**: Save to `~/.opencode/skills/patent-downloader/SKILL.md`
- **Cursor**: Save to `~/.cursor/skills-cursor/patent-downloader/SKILL.md`
- **Other agents**: Save to the corresponding skill / rule / instruction directory

Once saved, future sessions can reference patent-downloader usage directly without re-reading this installation document.

## Done

Installation complete, usage skill saved.
