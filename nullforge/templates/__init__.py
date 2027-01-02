"""NullForge templates package."""

from pathlib import Path
from typing import Any

from jinja2 import FileSystemLoader
from pyinfra.api.util import get_template


TEMPLATES_DIR = Path(__file__).parent
_DEFAULT_ENV: dict[str, Any] = {"loader": FileSystemLoader(TEMPLATES_DIR)}
"""Default Jinja options with package-relative template loader."""

BLOCK_TRIM_ENV: dict[str, Any] = {
    **_DEFAULT_ENV,
    "trim_blocks": True,
    "lstrip_blocks": True,
}
"""Jinja options for line-oriented templates."""


def get_template_path(template_name: str) -> str:
    """Get the full path to a template file."""

    template_path = TEMPLATES_DIR / template_name

    if not template_path.exists():
        raise FileNotFoundError(f"Template not found: {template_name}")

    return str(template_path)


def render_template(
    template_name: str,
    jinja_env_kwargs: dict[str, Any] | None = None,
    **data: Any,
) -> str:
    """Render a template on the control node, for operations that take content instead of a source file."""

    env = {**_DEFAULT_ENV, **jinja_env_kwargs} if jinja_env_kwargs is not None else _DEFAULT_ENV
    return get_template(get_template_path(template_name), env).render(data)
