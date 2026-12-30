# AgentLens Collector

Summarize Claude Code, Codex and Cursor usage in private HTML or JSON reports. Requires Python 3.11 or newer and has no runtime dependencies. Installation starts no services. Only analyze files you have permission to read.

## Install

In a virtual environment, install from the [AgentLens checkout](https://github.com/the-peretz/AgentLens) with `python -m pip install ./collector`. For a released PyPI version, use `python -m pip install agentlens-collector`.

To run directly from a checkout without installation, substitute `python3 collector/agentlens.py` for `agentlens-collector` and `python3 collector/background.py` for `agentlens-background`.

## Create a report

```sh
agentlens-collector --claude /path/to/session.jsonl --out agentlens-report.html
```

Open the HTML file locally. For an interactive view in an existing AgentLens dashboard, generate a JSON report, then choose **Activity → Personal usage** and open the file.

```sh
agentlens-collector --days 14 --models --json \
  --claude /path/to/claude.jsonl \
  --codex /path/to/codex.jsonl \
  --cursor /path/to/usage.csv \
  --out agentlens-report.json
```

Choose any combination of flags. Each flag accepts one or more files. The importer runs once, reads only the selected files and does not send network requests. It rejects symbolic links and refuses to overwrite existing reports. Omit `--out` to print the report.

## Supported inputs

| Flag | Format recognized by this importer |
| --- | --- |
| `--claude` | JSONL assistant messages with timestamp, message ID and usage. For repeated IDs within a file it keeps the last usage record. |
| `--codex` | One complete JSONL session per file. Converts cumulative input and output totals from token-count events into deltas. Repeated totals contribute nothing. Decreasing counters stop the import. |
| `--cursor` | CSV with Date, Model, Output Tokens and one of Input Tokens, Input (w/o Cache Write) or Input (w/o Cache). Use a personal export. A team export combines all rows. |

Use non-overlapping files. Copies of the same records in different files can be counted twice. Timestamps need an explicit UTC offset or Z. The default window covers the current UTC date and 29 preceding days. Set `--days` between 1 and 3650. The filter limits the output and does not delete source history. Provider formats can change. Review totals before relying on them. This importer does not estimate costs or reconstruct sessions from CSV rows.

## Privacy

Only UTC dates, provider names, counts, and optionally model labels are exported. Model labels can reveal internal deployment names. The importer reads raw files in memory but omits messages, commands, user identities, paths and session IDs from output. Treat reports as private. They remain on disk until you remove them.

The Personal usage page reads the generated JSON in browser memory. It accepts up to 5 MiB and 20,000 daily rows, and clears them on navigation away from the page. It never posts them to team APIs or mixes them with the demo. Only open a report in a dashboard instance you trust. Do not select raw transcripts in the browser.

## Automatic background collection

On macOS or Linux, choose the sources to refresh. Omit unused flags. Only select dedicated directories or files you trust. Each run scans the selected trees for Claude `*.jsonl` and Codex `rollout-*.jsonl` files. For Cursor, point `--cursor` at a personal CSV export or a directory containing your exports. Refresh exports yourself. Only the most recently modified CSV per directory is used.

```sh
agentlens-background configure --days 30 \
  --claude "$HOME/.claude/projects" --codex "$HOME/.codex/sessions"
agentlens-background run
```

Open `~/.config/agentlens/report.html` or load `report.json` from the same directory into **Personal usage**. Both reports are private to your OS account. Each successful scan replaces the reports with a fresh snapshot for 1–90 UTC days. The collector ignores files last modified before that period, skips empty sessions and defers incomplete final JSON lines until the next scan.

A scheduled run skips records and files it cannot read and configured sources that are missing, saves and uploads the rest, and prints how many it skipped. Totals can be low by what was skipped. After a Codex counter drops, for example on a reset, it also skips records until the counter reaches its earlier total, so usage after a reset may be missing. The affected file names and counts are in `~/.config/agentlens/skipped.txt`, readable only by you. The next run without problems removes it. If a run finds no usage, it fails and keeps the previous report, so check that report's modification time. `agentlens-collector` still stops at the first unreadable record.

To refresh hourly, use `crontab -e` under your own account. Append this line using the absolute path printed by `command -v agentlens-background` after installation. No daemon or privileged account is needed.

```cron
15 * * * * "/absolute/path/to/agentlens-background" run
```

### Optional team sync

Local collection stays offline by default. To share a snapshot with your own account on a trusted team server, open **Personal usage** and pair an unused device slot. Choose a different slot for each of up to five machines. Existing pairings use Device 1. The server identifies the slot from your token, so you can keep using the same CLI version. Repeat the full `configure` command with the extra flag `--team https://dashboard.example.org` using your server's HTTPS origin. Paste the device token at the hidden prompt. Each configuration replaces all prior settings. The token and input paths are stored in plaintext in `~/.config/agentlens/collector.json` with mode 0600. Keep this directory private and out of shared backups.

Each paired run sends the same daily aggregates as `report.json` over HTTPS, including UTC date, provider, record count and input/output token counts. Model names are hidden. Anyone with database access could read these totals. Uploads replace the previous snapshot. If upload fails, local reports are still saved and the next run sends a new snapshot.

Remove the cron entry to stop automatic runs. Select the matching device on **Personal usage** and revoke pairing to delete only its server snapshot and disable its token. Run `configure` again without `--team` to continue offline, or delete `collector.json`, `report.html`, `report.json`, `skipped.txt` and `collector.lock` from `~/.config/agentlens/` to remove local state.
