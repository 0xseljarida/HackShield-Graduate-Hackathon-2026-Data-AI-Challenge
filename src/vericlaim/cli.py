"""Command-line entry point for VeriClaim."""

from argparse import ArgumentParser
from collections.abc import Sequence


def main(argv: Sequence[str] | None = None) -> None:
    parser = ArgumentParser(
        prog="vericlaim",
        description="Traceable automobile insurance claim processing.",
    )
    parser.parse_args(argv)
    parser.print_help()


if __name__ == "__main__":
    main()
