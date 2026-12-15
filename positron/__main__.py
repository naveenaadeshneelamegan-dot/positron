"""Entry point for `python -m positron`."""

from __future__ import annotations

import argparse
import sys

from positron.app.bootstrap import run_gui


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="positron", description="Positron V2.5 AI Secretary")
    parser.add_argument("--headless-check", action="store_true", help="Verify runtime init & exit")
    args, remaining = parser.parse_known_args(argv)

    if args.headless_check:
        from positron.app.lifecycle import PositronRuntime

        rt = PositronRuntime()
        rt.start_core()
        print(
            f"Positron headless check OK: listener={rt.state.listener_status.value}, "
            f"brain={rt.state.brain_status.value}"
        )
        rt.shutdown()
        return 0

    return run_gui([sys.argv[0], *remaining])


if __name__ == "__main__":
    raise SystemExit(main())
