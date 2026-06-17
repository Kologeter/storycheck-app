# Security Policy

## Reporting a vulnerability

Please **do not** open a public issue for security problems. Instead, report them
privately via [GitHub Security Advisories](https://github.com/) ("Report a vulnerability"
on the repository's Security tab), or by emailing the maintainers.

We aim to acknowledge reports within a few business days and will keep you informed
about the fix and disclosure timeline.

## Secrets & configuration

- No real secrets are stored in this repository. All credentials are supplied at runtime
  through gitignored `.env*` files or CI/CD secrets.
- The public history of this repository was rebuilt before release. Any credentials that
  may have appeared in earlier history have been **revoked and rotated** and are no longer valid.
- If you fork or deploy StoryCheck, generate your own credentials and keep them out of
  version control. See `backend/.env.example` and `frontend/.env.example`.

## Supported versions

This is a community project; security fixes are applied to the default branch.
