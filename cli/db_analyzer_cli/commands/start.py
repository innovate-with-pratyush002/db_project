"""Start command: syncs database configuration and runs query analysis."""

from pathlib import Path

import typer

from db_analyzer_cli.commands.analyze import run_start_or_analyze


def start_command(
    directory: Path = typer.Option(
        Path("."),
        "--dir",
        "-d",
        help="Project root directory (defaults to current directory).",
        file_okay=False,
        dir_okay=True,
    ),
) -> None:
    """Start query analysis against the configured target database."""
    run_start_or_analyze(directory)
