# Apprise Scripts

These scripts run Apprise and its tests straight from the source code. They do
not use `tox`, so they start faster, but the packages in
`dev-requirements.txt` and `requirements.txt` must already be installed. The
test containers in `docker-compose.yml` come with them.

| Script | What it does |
| ------ | ------------ |
| `bin/apprise` | Runs the `apprise` command from the local code |
| `bin/test.sh` | Runs the tests without coverage |
| `bin/checkdone.sh` | Runs the lint checks, then the tests with coverage |
| `bin/build-rpm.sh` | Builds the RPMs. It is meant to run inside the RPM containers |

Both test scripts accept a name to only run the tests that match it:

```bash
bin/test.sh email
```

See the [Apprise Development Guide](../DEVELOPMENT.md) for everything else.
