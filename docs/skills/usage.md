---
name: patent-downloader
description: Download patents from Google Patents via CLI. Use when the user wants to download patent PDFs, get patent information, or batch download from files. Triggers include "download patent", "patent info", "patent-downloader", "Google Patents", "batch download patents".
---

# patent-downloader CLI

Use `patent-downloader` to download patents from Google Patents and get patent information from the command line.

## Prerequisites

- `uvx` installed (see `docs/skills/install.md` if not)

## Commands

### Download a single patent

```bash
patent-downloader download WO2013078254A1
patent-downloader download WO2013078254A1 --output-dir ./patents
```

### Download multiple patents

```bash
patent-downloader download WO2013078254A1 US20130123448A1 --output-dir ./patents
```

### Download patents from file

Supports TXT (one patent per line) and CSV (single column) files.

```bash
patent-downloader download --file patents.txt
patent-downloader download --file patents.csv --has-header
patent-downloader download --file patents.txt --output-dir ./patents
```

### Get patent information

```bash
patent-downloader info WO2013078254A1
```

## Parameters

### download

| Parameter | Short | Required | Description |
|-----------|-------|----------|-------------|
| `patent_numbers` | — | Yes (if no `--file`) | Patent number(s) to download |
| `--file` | `-f` | Yes (if no patent_numbers) | File containing patent numbers (TXT / CSV) |
| `--output-dir` | `-o` | No | Output directory (default: current directory) |
| `--has-header` | — | No | File has a header row |
| `--max-retries` | — | No | Max retry attempts (default: 3) |

### info

| Parameter | Short | Required | Description |
|-----------|-------|----------|-------------|
| `patent_number` | — | Yes | Patent number to query |
| `--max-retries` | — | No | Max retry attempts (default: 3) |

## Global Options

| Option | Description |
|--------|-------------|
| `-v` | Increase verbosity (INFO) |
| `-vv` | More verbose (DEBUG) |
| `-vvv` | Maximum verbosity (TRACE) |

## File Format

### TXT

One patent number per line:

```
WO2013078254A1
US20130123448A1
EP1234567A1
```

### CSV

Single column of patent numbers with an optional header row:

```csv
patent_number
WO2013078254A1
US20130123448A1
EP1234567A1
```

## Troubleshooting

| Issue | Fix |
|-------|-----|
| Download failed | Add `--max-retries 5` to increase retry attempts |
| Verbose output | Add `-vv` to see DEBUG logs |
| Output directory does not exist | The tool creates it automatically; ensure `--output-dir` path is writable |
