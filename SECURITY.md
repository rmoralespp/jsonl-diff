# Security Policy

## Supported versions

Security fixes are released for the latest published version only. Upgrade to
the most recent release on [PyPI](https://pypi.org/project/jsonl-diff/) before
reporting an issue.

| Version         | Supported |
|-----------------|-----------|
| Latest release  | Yes       |
| Older releases  | No        |

## Reporting a vulnerability

**Do not open a public issue, pull request, or discussion for a security
problem.**

Report it privately through GitHub's
[private vulnerability reporting](https://github.com/rmoralespp/jsonl-diff/security/advisories/new)
(*Security* tab → *Report a vulnerability*). Include:

- the affected version and Python version;
- a description of the issue and its impact;
- the steps, inputs, or a minimal proof of concept to reproduce it.

## Response process

- **Acknowledgement:** within 7 days of the report.
- **Assessment:** confirmation or rejection, with a severity estimate, within
  14 days.
- **Fix and disclosure:** a patched release and a GitHub Security Advisory
  (with a CVE when applicable), coordinated with the reporter. The reporter is
  credited unless they ask otherwise.

This is a volunteer-maintained project; timelines are best-effort.

## Scope

In scope: vulnerabilities in the `jsonl-diff` package and its command-line
interface, for example in reading, decompressing (gzip, bzip2, xz, zstd), or
downloading (HTTP/HTTPS) inputs, or in writing reports.

Known, documented limitations are not vulnerabilities by themselves: URL
sources have no timeout, authentication, or decompressed-size limit, and there
are no record-size or memory limits. Download and validate untrusted inputs
before comparing them (see the
[architecture guide](https://rmoralespp.github.io/jsonl-diff/architecture/)).
