# Contributing to StoryCheck

Thanks for your interest in improving StoryCheck! Contributions of all kinds are welcome.

## Getting started

1. Fork and clone the repository.
2. Set up the part you want to work on:
   - Backend: see [backend/README.md](backend/README.md).
   - Frontend: see [frontend/README.md](frontend/README.md).
3. Copy the relevant `.env.example` to `.env` and fill in your own values.

## Ground rules

- **Never commit secrets or personal data.** All credentials live in gitignored `.env*`
  files or in CI secrets. Use placeholders in committed code, docs and examples.
- Keep changes focused; one logical change per pull request.
- Match the existing code style of the file you are editing.
- Update documentation and `.env.example` when you add or change configuration.

## Pull requests

1. Create a feature branch off the default branch.
2. Make your change and verify it builds:
   - Backend: `pytest` and `python -c "import main"`.
   - Frontend: `npm run build:docker`.
3. Open a pull request with a clear description of what and why.

## Reporting issues

Use GitHub Issues for bugs and feature requests. For security problems, follow
[SECURITY.md](SECURITY.md) instead of opening a public issue.
