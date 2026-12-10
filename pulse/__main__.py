"""Allow ``python -m pulse``."""

from pulse.main import main

if __name__ == "__main__":
    raise SystemExit(main())
