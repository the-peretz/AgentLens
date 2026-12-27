# Public dashboard tour

This Vite entry point uses the application’s analytics routes, including Security, Seat Adoption, Extra Usage and engineering reports. The Pull Requests page combines the impact summary and PR list. Follow a PR to its linked tickets, sessions, repository and author. Connections, personal setup and uploads are excluded. It loads a synthetic snapshot instead of calling an API. The public site has no database, login form or upload endpoints. The sample date is fixed. Select 7, 14 or 30 days to switch between precomputed results.

From the repository root, install the [test prerequisites](../../backend/tests/README.md) and run the following commands.

```sh
npm --prefix frontend run build:tour
(cd backend && uv run --locked python ../frontend/tour/check.py)
```

The browser check runs against the built files without opening a listening port. Pass the deployed URL as an argument for a live check. Set `RENDER_PREVIEW=1` for a local check to regenerate the social preview from the repository's logo, fonts and demo screenshot, then rebuild.

To refresh the snapshot, run `python3 scripts/snapshot-tour.py` with Docker running. It creates a temporary internal network and PostgreSQL instance, generates fictional data in the published application container, exports the selected responses, and removes the resources. Inspect the snapshot and build before publishing. Publish only the contents of `frontend/dist-tour/` to the root of the GitHub Pages branch `gh-pages`.

The silent 27-second walkthrough uses the local example dataset. Its on-screen text shows how to read the Overview, find the most-used skills, and check MCP connections and failures.
