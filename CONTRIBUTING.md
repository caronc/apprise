# 🤝 Contributing to Apprise

Thank you for your interest in contributing to Apprise!

We welcome bug reports, feature requests, documentation improvements, and new
notification plugins. Please follow the guidelines below to help us review and
merge your contributions smoothly.

---

## ✅ Quick Checklist Before You Submit

- ✔️ Your code passes all lint and style checks:
  ```bash
  tox -e lint
  ```
  If it reports issues, auto-fix them with:
  ```bash
  tox -e format
  ```

- ✔️ Your changes are covered by tests:
  ```bash
  tox -e qa
  ```


- ✔️ You followed the plugin template (if adding a new plugin).
- ✔️ A new or changed multi-target plugin records each success with
  `mark_delivered()`.
- ✔️ You included inline docstrings and respected the BSD 2-Clause license.
- ✔️ Your commit message is descriptive.

---

## 📌 How to Contribute

1. **Fork the repository** and create a new branch.
2. Set up your environment by following [DEVELOPMENT.md](./DEVELOPMENT.md).
3. Make your changes.
4. Run the checks listed above.
5. Submit a pull request (PR) to the `master` branch.

GitHub Actions will run tests and lint checks on your PR automatically.

---

## 🌍 Translations

Translations are always welcome, and you do not need to know Python to help.
See [Translations](./DEVELOPMENT.md#translations) in the development guide to
improve a language or start a new one.

---

## 🧪 Need Help?

[DEVELOPMENT.md](./DEVELOPMENT.md) has the commands for everything else:

- Setting up your environment
- Running Apprise, its tests and the lint checks
- Adding a plugin
- Rebuilding the man page
- Building packages

The same information, along with the full plugin guide, is on the
[Apprise documentation site](https://appriseit.com/contributing/core/).

---

## 🙏 Thank You

Your contributions make Apprise better for everyone — thank you!

📝 See [ACKNOWLEDGEMENTS.md](./ACKNOWLEDGEMENTS.md) for a list of contributors.
