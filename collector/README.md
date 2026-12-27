# Personal usage without a server

Use Python 3.11 or newer. No packages, account, Docker, or Coralogix credentials are needed. From the checkout, provide only files you are authorized to analyze.

```sh
python3 collector/agentlens.py --claude /path/to/session.jsonl --out agentlens-report.html
```

Open the HTML file locally. For an interactive view in an existing AgentLens dashboard, generate a JSON report, then choose **Activity → Personal usage** and open the file.

```sh
python3 collector/agentlens.py --days 14 --models --json \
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
