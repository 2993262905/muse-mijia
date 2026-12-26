# Contributing

Thanks for helping improve muse-mijia. This project lets Meta Muse control
Xiaomi Mijia (Mi Home) devices through the Mijia cloud, with safety limits
enforced by the CLI itself rather than left to the AI's discretion. It is
listed in the Muse Gadget SDK community skill catalog; the skill text lives
in `skill/` in this repo and in that catalog.

## Development setup

You need Python 3.10 or newer. From a checkout of this repository:

```sh
python -m pip install -e . pytest
pytest -q
```

CI runs the same test suite on Python 3.10 and 3.12 for every push to `main`
and every pull request. Please make sure `pytest -q` passes before opening a
pull request, and add tests for any behavior you change.

## Safety invariants

These are the core of the project. A change that weakens any of them needs a
very good reason and explicit discussion in the pull request:

- Change limits are cumulative over a 30-minute window, so splitting a large
  adjustment into small steps cannot bypass them.
- Anything beyond the automatic limits returns a single-use confirmation
  code instead of executing; the command runs only after the user confirms.
- Risky device types (plugs, heaters, valves, openers, and unknown types)
  always require confirmation.
- Locks are status-only: whether they are locked can be read, but they
  cannot be locked, unlocked, or reconfigured through this tool.
- Cameras, doorbells, and safes are refused entirely.
- An invalid `policy.json` must fail closed: report the error and stop,
  never silently fall back to looser rules.
- Every command prints exactly one JSON object, so Muse can parse the
  result reliably.

## Pull requests

- Keep each pull request to one logical change.
- If you change the skill text under `skill/`, say so in the pull request:
  the copy in the community skill catalog is updated through a separate
  pull request to that repository, and the two copies should stay in sync.
- Do not commit credentials, login state, device IDs from a real home, or
  audit logs. Tests must not require a real Mijia account or real devices.

## License

By contributing, you agree that your contribution is licensed under
GPL-3.0-or-later, the same license as the project.
