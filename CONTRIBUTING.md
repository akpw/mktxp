# Contributing to MKTXP

Contributions, bug reports, and documentation improvements are welcome. Before opening a pull request, please review the guidelines below.

---

## Pull Request Guidelines

### Real-Device Testing & Unit Tests

Changes affecting RouterOS API queries, collectors, or diagnostics should be verified against real RouterOS hardware rather than mocked responses alone. Automated unit tests via `pytest` are strongly encouraged alongside code changes.

### No Untested Drive-By / Bot-Scanned PRs

Automated scanners and AI tools are fine for identifying bugs and filing GitHub Issues, but unsolicited pull requests containing untested code will not be accepted.

### Documentation

When adding or modifying user-facing options, flags, or collector behavior, update the relevant documentation in `docs/`, `README.md`, or the canonical config templates under `mktxp/cli/config/`.

### License Header

Every new `.py` file must begin with `# coding=utf8` followed by the exact [LICENSE](LICENSE) header.

---

## Policy on Claude Contributions — `#DeClaude`

In response to Anthropic's [December 2026 policy](https://www.anthropic.com/news/expanding-safeguards-ai-research) restricting public Claude models from assisting external LLM pretraining research while exempting its own internal models, MKTXP does not accept new pull requests authored or assisted by Claude until Anthropic reverses that stance.

Existing contributions already merged into `main` remain untouched.
