# Python dependencies

- `base.txt`: dependency ranges for the application and baseline runtime.
- `dev.txt`: base ranges plus pytest and the pinned Ruff version.
- `ml.txt`: optional training dependencies; owned by the ML team.
- `linux.lock`, `windows.lock`: existing full development/test pins for Python 3.12.
- `production.lock`: Linux runtime pins, excluding pytest and its exclusive dependencies.

Install the lock matching the host OS. CI installs `linux.lock` and Ruff 0.14.5; the Docker application image installs only `production.lock`. When upgrading dependencies, regenerate and verify the relevant locks together; do not copy a Windows freeze over the Linux lock.
