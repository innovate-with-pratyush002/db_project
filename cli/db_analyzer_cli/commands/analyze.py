"""Analyze command: triggers database analysis and prints report summary."""

import json
from pathlib import Path
from typing import Any, Dict

import typer
import yaml
from rich.console import Console

from db_analyzer_cli.client import trigger_and_await_analysis, update_target_database

console = Console()


def run_start_or_analyze(project_dir: Path) -> None:
    """Execute target database validation, upload config, trigger analysis, and print report."""
    target_dir = project_dir.resolve()
    analyzer_dir = target_dir / ".db-analyzer"
    config_path = analyzer_dir / "config.yaml"
    creds_path = analyzer_dir / ".credentials"

    # Step 1: Read .db-analyzer/config.yaml and validate placeholders
    if not config_path.is_file():
        typer.secho(
            f"Error: Configuration file not found at '{config_path}'.\n"
            "Please run `db-analyzer init` first to initialize your project.",
            fg=typer.colors.RED,
            err=True,
        )
        raise typer.Exit(code=1)

    try:
        config_data = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
    except Exception as exc:
        typer.secho(f"Error reading '{config_path}': {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=1)

    target_db = config_data.get("target_database")
    if not target_db or not isinstance(target_db, dict):
        typer.secho(
            "Error: Missing 'target_database' section in .db-analyzer/config.yaml.",
            fg=typer.colors.RED,
            err=True,
        )
        raise typer.Exit(code=1)

    # Check for REPLACE_WITH_ placeholders
    placeholders = [
        k for k, v in target_db.items()
        if isinstance(v, str) and "REPLACE_WITH_" in v
    ]
    if placeholders:
        typer.secho(
            f"Error: .db-analyzer/config.yaml contains placeholder values for: {', '.join(placeholders)}.\n"
            "Please finish editing the config file with your actual database connection details before proceeding.",
            fg=typer.colors.RED,
            err=True,
        )
        raise typer.Exit(code=1)

    # Step 2: Read .db-analyzer/.credentials
    if not creds_path.is_file():
        typer.secho(
            f"Error: Credentials file not found at '{creds_path}'.\n"
            "Please run `db-analyzer init` first to set up your project credentials.",
            fg=typer.colors.RED,
            err=True,
        )
        raise typer.Exit(code=1)

    try:
        creds_data = json.loads(creds_path.read_text(encoding="utf-8"))
        project_id = creds_data.get("project_id") or creds_data.get("id")
        api_key = creds_data.get("api_key")
        if not project_id or not api_key:
            raise ValueError("Credentials file missing 'project_id' or 'api_key'.")
    except Exception as exc:
        typer.secho(f"Error reading '{creds_path}': {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=1)

    # Prepare database connection configuration for backend
    target_db_payload = {
        "host": target_db.get("host"),
        "port": int(target_db.get("port", 5432)),
        "database": target_db.get("database"),
        "user": target_db.get("username") or target_db.get("user"),
        "password": str(target_db.get("password")),
    }
    if target_db.get("ssl_mode"):
        target_db_payload["ssl_mode"] = target_db.get("ssl_mode")

    # Step 3 & 4: Send DB config & trigger analysis under spinner
    try:
        with console.status("[bold green]Syncing database configuration and running analysis..."):
            update_target_database(project_id, api_key, target_db_payload)
            analysis_result = trigger_and_await_analysis(project_id, api_key)
    except Exception as exc:
        typer.secho(f"Error: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=1)

    # Step 5: Check for zero new queries case
    if (
        analysis_result.get("status") in ("NO_NEW_QUERIES", "NO_QUERIES")
        or analysis_result.get("new_queries_found") is False
    ):
        prev_report_url = (
            analysis_result.get("previous_report_url")
            or analysis_result.get("report_url")
            or analysis_result.get("dashboard_url")
        )
        typer.echo("========================================")
        typer.echo("Database Performance Analysis")
        typer.echo("========================================")
        typer.echo("No new queries captured since your last analysis run.\n")
        typer.echo("This usually means your application hasn't executed any new database")
        typer.echo("queries through the SDK since you last ran `db-analyzer start`.\n")
        typer.echo("To generate a new report:")
        typer.echo("1. Run your application again so it executes some queries")
        typer.echo("2. Then run `db-analyzer start` again")
        if prev_report_url:
            typer.echo()
            typer.echo("Your previous report is still available:")
            typer.echo(prev_report_url)
        return

    # Step 6: Format and print summary block
    queries_analyzed = (
        analysis_result.get("total_queries_analyzed")
        or analysis_result.get("queries_analyzed")
        or 0
    )
    summary: Dict[str, Any] = (
        analysis_result.get("findings_summary")
        or analysis_result.get("severity_counts")
        or analysis_result.get("summary")
        or {}
    )

    high = summary.get("HIGH", analysis_result.get("high_count", analysis_result.get("high", 0)))
    medium = summary.get("MEDIUM", analysis_result.get("medium_count", analysis_result.get("medium", 0)))
    low = summary.get("LOW", analysis_result.get("low_count", analysis_result.get("low", 0)))
    healthy = summary.get(
        "HEALTHY",
        analysis_result.get(
            "healthy_count",
            analysis_result.get("healthy", max(0, queries_analyzed - (high + medium + low))),
        ),
    )

    # Step 6: Extract dashboard URL directly from backend response
    dashboard_url = (
        analysis_result.get("dashboard_url")
        or analysis_result.get("report_url")
        or analysis_result.get("dashboard_report_url")
        or analysis_result.get("view_url")
        or analysis_result.get("url")
        or ""
    )

    typer.echo("========================================")
    typer.echo("Database Performance Analysis")
    typer.echo("========================================")
    typer.echo(f"Queries Analyzed: {queries_analyzed}")
    typer.echo(f"{'HIGH':<10}{high}")
    typer.echo(f"{'MEDIUM':<10}{medium}")
    typer.echo(f"{'LOW':<10}{low}")
    typer.echo(f"{'HEALTHY':<10}{healthy}")
    typer.echo("----------------------------------------")
    typer.echo("Analysis completed.")
    typer.echo()
    typer.echo("View detailed report:")
    typer.echo(dashboard_url)


def analyze_command(
    directory: Path = typer.Option(
        Path("."),
        "--dir",
        "-d",
        help="Project root directory (defaults to current directory).",
        file_okay=False,
        dir_okay=True,
    ),
) -> None:
    """Trigger on-demand query performance analysis."""
    run_start_or_analyze(directory)
