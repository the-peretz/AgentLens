# Release AgentLens Collector

The collector has its own version in `collector/pyproject.toml`. Dashboard releases do not publish Python packages.

1. Update the version and merge the change into `main`. Check the Collector package workflow for a successful build and installed CLI test.
2. For the first release, configure a [pending PyPI publisher](https://docs.pypi.org/trusted-publishers/creating-a-project-through-oidc/) for `agentlens-collector`, owner `the-peretz`, repository `AgentLens`, workflow `publish-collector.yml`, environment `pypi`. Restrict this GitHub environment to the main branch. Forks must use their own project name and update the repository guard before publishing.
3. In GitHub Actions, select **Collector package → Run workflow**, choose `main`, and enter the exact version. The job checks the version, builds both distributions, tests the installed wheel with fictional data, and uploads the tested artifacts using GitHub OIDC. No PyPI token is needed.
4. Check the project links and attestations on PyPI. Install the exact version in a fresh virtual environment and run `python scripts/check-collector.py` with that environment active. PyPI does not allow replacement of uploaded files. For corrections, release a new version.
