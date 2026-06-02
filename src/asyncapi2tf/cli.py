"""Command-line interface for asyncapi2tf."""

from __future__ import annotations

import sys
from pathlib import Path

import click

from asyncapi2tf import __version__
from asyncapi2tf.generator import write
from asyncapi2tf.parser import AsyncAPIParseError, parse


@click.command(name="asyncapi2tf")
@click.option(
    "--spec",
    "spec",
    required=True,
    type=click.Path(exists=True, dir_okay=False, path_type=Path),
    help="Path to the AsyncAPI specification (YAML or JSON, 2.x or 3.x).",
)
@click.option(
    "--output",
    "output",
    default="./terraform",
    show_default=True,
    type=click.Path(file_okay=False, path_type=Path),
    help="Directory to write the generated Terraform files into.",
)
@click.option(
    "--module-style/--resource-style",
    "module_style",
    default=True,
    show_default=True,
    help="Use Solace registry modules (terraform-solacebroker-*) or raw "
    "solacebroker_* resources.",
)
@click.version_option(__version__, prog_name="asyncapi2tf")
def main(spec: Path, output: Path, module_style: bool) -> None:
    """Generate Solace PubSub+ Terraform from an AsyncAPI specification.

    Reads an AsyncAPI document, maps its channels and operations onto Solace
    queues, topic subscriptions and client authorization, and writes ready-to-run
    Terraform into the OUTPUT directory.
    """
    try:
        model = parse(spec)
    except AsyncAPIParseError as exc:
        raise click.ClickException(str(exc)) from exc

    style = "module" if module_style else "resource"
    click.echo(
        f"Parsed AsyncAPI {model.asyncapi_version}: "
        f"'{model.title}' ({len(model.channels)} channel(s), "
        f"{len(model.servers)} server(s))."
    )

    written = write(model, output, module_style=module_style)

    click.echo(f"Generated {len(written)} Terraform file(s) [{style}-style] in {output}:")
    for path in written.values():
        click.echo(f"  - {path}")
    click.echo("\nNext steps:")
    click.echo(f"  cd {output} && terraform init && terraform plan")


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
