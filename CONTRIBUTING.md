# Contributing to VidIntel AI

For a possible security issue, follow the [security policy](SECURITY.md)
before posting anything publicly.

## Start with a small change

For an ordinary bug, describe the expected behavior, what happened and how
to reproduce it with synthetic data. Check [troubleshooting](docs/troubleshooting.md)
first. For a larger feature, discuss the intended behavior and compatibility
impact before changing the API, database schema or storage layout.

1. Fork the repository if you need a writable copy. Start a topic branch
   from current `main` and keep the pull request focused on one change.
2. Follow the [Windows installation guide](docs/windows-install.md). Check
   existing Docker volumes first. A second checkout can still use the
   same Compose project and databases.
3. Use a disposable library for experiments. The installation guide includes
   a generated sample video. Keep the API and database ports on loopback.
4. Read the [architecture guide](docs/architecture.md) for the data flow
   and the [API guide](docs/api.md) for client-visible behavior.

## Protect local data

Keep real settings in the ignored `.env` file. Use placeholders in
`.env.example`. Never commit credentials, personal media, embeddings,
database backups, model caches or raw diagnostic reports. Review screenshots
for private paths, filenames, browser tokens and search terms.

For changes to processing or storage, explain what happens when a job fails
and how a retry treats existing files and records. Include a recovery plan
for migrations. If adding a dependency or asset, explain why it is needed,
check its license and update [third-party notices](THIRD_PARTY_NOTICES.md)
and relevant lockfiles as appropriate.

## Choose checks for the change

Follow the [testing guide](docs/testing.md) from the repository root.
Report what you ran, including skipped tests and unavailable hardware.

| Change | Checks to include |
| --- | --- |
| Documentation | Check links, headings and examples against the implementation. Identify any untested commands. |
| Backend or API | Add a regression test, run Ruff and run all five backend groups. Default discovery misses four groups. |
| Upload, media or persistence | Include valid and rejected inputs, cleanup and retries. Compare library reports before and after tests. |
| Frontend | Run lint, the production build and the Playwright smoke test. Check live API behavior separately when relevant. |
| CLIP or ranking | Check embeddings and compare retrieval results with the [evaluation protocol](evaluation/README.md). Record device and settings. |

## Open a pull request

Review the staged changes locally before committing. These read-only
commands show the files and patch and check for whitespace errors.

~~~powershell
git status --short
git --no-pager diff --cached
git diff --cached --check
~~~

Target `main`. Include the following in the pull request.

- What problem does the change solve? Link a public issue if applicable.
- Which behaviors or settings change? Mention any compatibility impact.
- Which checks passed, failed or were skipped? Include the environment.
- How can a reviewer verify the change and roll it back safely?

Use redacted excerpts when sharing results. Keep unrelated formatting
changes and generated build output out of the patch.
