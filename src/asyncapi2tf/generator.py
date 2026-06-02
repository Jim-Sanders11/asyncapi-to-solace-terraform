"""Render the internal model to Solace Terraform (HCL) using Jinja2 templates.

The generator is deliberately dumb: all HCL conventions live in the ``.tf.j2``
templates so that the output can be kept faithful to Solace's real provider and
modules without touching Python.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Dict

from jinja2 import Environment, PackageLoader, StrictUndefined, select_autoescape

from asyncapi2tf import __version__
from asyncapi2tf.model import SolaceModel

# Output filename -> template name. Order is cosmetic.
_TEMPLATES: Dict[str, str] = {
    "provider.tf": "provider.tf.j2",
    "variables.tf": "variables.tf.j2",
    "queues.tf": "queues.tf.j2",
    "subscriptions.tf": "subscriptions.tf.j2",
    "client.tf": "client.tf.j2",
    "outputs.tf": "outputs.tf.j2",
}


def _make_env() -> Environment:
    env = Environment(
        loader=PackageLoader("asyncapi2tf", "templates"),
        autoescape=select_autoescape(enabled_extensions=()),
        trim_blocks=True,
        lstrip_blocks=True,
        keep_trailing_newline=True,
        undefined=StrictUndefined,
    )
    return env


def _tidy(text: str) -> str:
    """Collapse runs of blank lines so generated HCL stays clean."""
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip("\n") + "\n"


def render(model: SolaceModel, module_style: bool = True) -> Dict[str, str]:
    """Render the model and return a mapping of ``filename -> file contents``.

    :param model: the normalized AsyncAPI model.
    :param module_style: if ``True`` use Solace's ``terraform-solacebroker-*``
        registry modules; if ``False`` emit raw ``solacebroker_*`` resources.
    """
    env = _make_env()
    context = {
        "model": model,
        "module_style": module_style,
        "server": model.primary_server,
        "tool_version": __version__,
    }

    rendered: Dict[str, str] = {}
    for filename, template_name in _TEMPLATES.items():
        template = env.get_template(template_name)
        rendered[filename] = _tidy(template.render(**context))
    return rendered


def write(model: SolaceModel, output_dir: Path, module_style: bool = True) -> Dict[str, Path]:
    """Render and write the Terraform files into ``output_dir``.

    Returns a mapping of ``filename -> written path``.
    """
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    written: Dict[str, Path] = {}
    for filename, contents in render(model, module_style=module_style).items():
        target = output_dir / filename
        target.write_text(contents, encoding="utf-8")
        written[filename] = target
    return written


__all__ = ["render", "write"]
