"""Main entry point for db-analyzer CLI application."""

import typer

from db_analyzer_cli.commands.analyze import analyze_command
from db_analyzer_cli.commands.init import init_command
from db_analyzer_cli.commands.start import start_command

app = typer.Typer(
    name="db-analyzer",
    help="db-analyzer — Database Performance & Scalability Analyzer CLI",
    no_args_is_help=True,
    add_completion=False,
)


@app.callback()
def main_callback() -> None:
    """db-analyzer — Database Performance & Scalability Analyzer CLI."""
    pass


# Register commands
app.command(name="init", help="Initialize a new db-analyzer project in the current directory.")(init_command)
app.command(name="start", help="Validate database config and start query performance analysis.")(start_command)
app.command(name="analyze", help="Trigger on-demand query performance analysis.")(analyze_command)


@app.command(name="status", help="Check ongoing analysis and buffer status.")
def status_command() -> None:
    """Check analyzer status."""
    typer.echo("Command not implemented yet. Coming in Phase 3.")


@app.command(name="report", help="Generate performance report in terminal or markdown format.")
def report_command() -> None:
    """Generate analysis report."""
    typer.echo("Command not implemented yet. Coming in Phase 3.")


if __name__ == "__main__":
    app()
