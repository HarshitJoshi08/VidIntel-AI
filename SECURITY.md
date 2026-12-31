# Security policy

## Report a concern privately

If a problem could expose private media, credentials or local files, cause
data loss or allow unintended access, keep the details out of public issues,
pull requests and screenshots.

1. Open the repository’s [Security tab](https://github.com/HarshitJoshi08/VidIntel-AI/security).
   If **Report a vulnerability** is available, use that private form.
2. If the button is missing, open a public issue requesting a private
   reporting channel. Use only a generic message such as “Could you enable
   GitHub private vulnerability reporting for this repository?” Leave out
   the affected component, impact, steps and attachments.
3. Wait for a private channel confirmed by the repository owner before
   sending details. A public issue remains visible even after it is closed.

In the private report, include the commit, operating system, affected
workflow, expected and observed behavior, and potential impact. Use a
minimal example with synthetic data. Mention whether the behavior occurs
with the default local configuration.

Keep credentials, personal videos, filenames, search queries, database
dumps, model files and raw logs out of reports. If a credential has already
been exposed, revoke or rotate it promptly.

## Intended use

VidIntel AI is designed for one trusted user on a local machine. The API
has no user authentication. Other processes that can reach the local ports
may be able to access the library. Host and browser origin checks cannot
identify a caller.

- Keep the API, frontend, PostgreSQL and Qdrant on loopback. Avoid public
  tunnels, port forwarding and shared network bindings.
- Process media from trusted sources. File validation and processing limits
  cannot guarantee that every decoder or dependency is safe.
- Restrict access to local settings, originals, thumbnails, database volumes
  and backups. Treat embeddings and search results as private library data.
- If the library looks wrong, pause writes and follow the
  [recovery guide](docs/recovery.md) before attempting repairs.

## Versions and known limitations

Include the exact commit in a report. If safe, check whether the behavior
also occurs on current `main` using disposable data. Historical checkpoints
record tested states and carry no promise of ongoing security updates.

The [security review](docs/development-status.md#phase-189-review) records
open dependency advisories and test limitations. A scan result alone does
not establish whether an affected code path is used. For a dependency
concern, include the package or image version and advisory ID if known.
