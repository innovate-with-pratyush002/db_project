"""Init command for initializing a local db-analyzer project."""

import json
import os
import sys
from pathlib import Path
from typing import Optional

import typer
from rich.console import Console

from db_analyzer_cli.client import register_project

console = Console()

GITIGNORE_ENTRIES = [
    ".db-analyzer/.credentials",
    ".db-analyzer/config.yaml",
]

CONFIG_YAML_TEMPLATE = """# Fill in your application's PostgreSQL connection details below.
# This analyzer will connect read-only to run EXPLAIN and inspect metadata.
target_database:
  host: "REPLACE_WITH_YOUR_DB_HOST"
  port: 5432
  database: "REPLACE_WITH_DB_NAME"
  username: "REPLACE_WITH_READONLY_USER"
  password: "REPLACE_WITH_PASSWORD"

project:
  name: "{project_name}"
"""


def update_gitignore(project_dir: Path) -> bool:
    """Append credentials and config.yaml to .gitignore without duplicating existing entries."""
    gitignore_path = project_dir / ".gitignore"

    if gitignore_path.exists():
        content = gitignore_path.read_text(encoding="utf-8")
        existing_lines = [line.strip() for line in content.splitlines()]
    else:
        content = ""
        existing_lines = []

    missing_entries = [entry for entry in GITIGNORE_ENTRIES if entry not in existing_lines]
    if not missing_entries:
        return False

    append_text = ""
    if content and not content.endswith("\n"):
        append_text += "\n"

    append_text += "\n# db-analyzer credentials and database connection details\n"
    for entry in missing_entries:
        append_text += f"{entry}\n"

    gitignore_path.write_text(content + append_text, encoding="utf-8")
    return True


def init_command(
    name: Optional[str] = typer.Option(
        None,
        "--name",
        "-n",
        help="Project name (defaults to current directory name).",
    ),
    directory: Path = typer.Option(
        Path("."),
        "--dir",
        "-d",
        help="Project directory to initialize (defaults to current directory).",
        file_okay=False,
        dir_okay=True,
    ),
    force: bool = typer.Option(
        False,
        "--force",
        "-f",
        help="Overwrite existing configuration without confirmation.",
    ),
    yes: bool = typer.Option(
        False,
        "--yes",
        "-y",
        help="Accept default project name without prompting.",
    ),
) -> None:
    """Initialize a new db-analyzer project configuration in the current directory."""
    target_dir = directory.resolve()
    analyzer_dir = target_dir / ".db-analyzer"
    creds_path = analyzer_dir / ".credentials"
    config_path = analyzer_dir / "config.yaml"

    # Step 6: Detect existing .db-analyzer/.credentials and ask for confirmation before overwriting
    if creds_path.is_file() and not force:
        confirm = typer.confirm(
            "Project is already initialized (.db-analyzer/.credentials exists). Overwrite and register a new project?",
            default=False,
        )
        if not confirm:
            typer.secho("Init aborted. Existing project configuration was kept intact.", fg=typer.colors.YELLOW)
            raise typer.Exit(code=0)

    # Step 1: Determine project name
    default_name = target_dir.name or "my-database-project"
    if name:
        project_name = name.strip()
    elif yes or not sys.stdin.isatty():
        project_name = default_name
    else:
        project_name = typer.prompt("Project name", default=default_name).strip()

    # Step 2: Silently call backend project-registration endpoint
    try:
        with console.status("[bold green]Setting up your project..."):
            project_id, api_key = register_project(project_name)
    except Exception as exc:
        typer.secho(f"Error: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=1)

    # Step 3: Create .db-analyzer/ folder and files
    analyzer_dir.mkdir(parents=True, exist_ok=True)

    # 3a: config.yaml
    config_yaml_content = CONFIG_YAML_TEMPLATE.format(project_name=project_name)
    config_path.write_text(config_yaml_content, encoding="utf-8")

    # 3b: .credentials (JSON with 0600 permissions)
    creds_data = {
        "project_id": project_id,
        "api_key": api_key,
    }
    creds_path.write_text(json.dumps(creds_data, indent=2), encoding="utf-8")
    try:
        os.chmod(creds_path, 0o600)
    except OSError:
        pass

    # Step 4: Automatically append to .gitignore
    update_gitignore(target_dir)

    # Step 5: Print friendly final message
    typer.secho("✔ Project registered.", fg=typer.colors.GREEN, bold=True)
    typer.secho(
        "✔ Config created at .db-analyzer/config.yaml — please fill in your database connection details.",
        fg=typer.colors.GREEN,
    )
    typer.secho(
        "✔ .db-analyzer/.credentials and config.yaml have been added to .gitignore.",
        fg=typer.colors.GREEN,
    )
    typer.echo()
    typer.secho("Next step: edit .db-analyzer/config.yaml, then run `db-analyzer start`.", bold=True)
