"""Allow running `python -m uap serve` cleanly on Windows, macOS, and Linux."""

from uap.cli.main import main

if __name__ == "__main__":
    raise SystemExit(main())
