"""Terminal-only entry point for the experimental Flipper One ARM64 build."""

from phantom_sec.cli import main


if __name__ == "__main__":
    raise SystemExit(main(["menu"]))
