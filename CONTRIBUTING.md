# Contributing to Perch

Perch needs reproducible desktop tests, accessibility improvements and small fixes. You can help without a provider account.

## Report a problem

Check [existing issues](https://github.com/SpikyOP/Perch/issues) first. Include the version, OS, interface, display scale, language, task mode, expected result and observed result. Say whether the app merely dispatched input or whether you checked the result yourself.

Use invented examples. Remove personal paths, account details, window titles and document content. Follow [SECURITY.md](SECURITY.md) for potential vulnerabilities.

## Submit a change

1. Fork the repository and create a topic branch from main. Follow the [setup instructions](README.md#start-on-windows) and read the [architecture](ARCHITECTURE.md).
2. Keep the change focused. Include a regression test with fake provider responses, synthetic images or simulated desktop events. Avoid real credentials and network calls in automated tests.
3. Run `python -B perch.py --help` and `python -B -m unittest discover -s tests -v`. See [TESTING.md](TESTING.md) before enabling tests that open windows or move the pointer.
4. Check the diff for secrets and local files. In your pull request, describe the problem, fix, tested platforms, skipped checks and any impact on permissions, privacy, billing or interruption.

Keep Guide mode free of desktop input. Preserve target checks, approval boundaries, cancellation and emergency stop. Never retry uncertain input automatically. If you change data sharing or controls, update the user-facing disclosure and documentation.

Submit only work you have the right to contribute. Contributions intentionally submitted for inclusion follow the [Apache License 2.0](LICENSE), including its contribution terms.
