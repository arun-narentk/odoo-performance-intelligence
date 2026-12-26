"""Find the application line that sent a query."""

from opit.model import Frame

_FRAMEWORK = (
    "/odoo/orm/",
    "/odoo/tools/",
    "/odoo/sql_db.py",
    "/odoo/service/",
    "/odoo/http/",
    "/lib/python",  # standard library and installed packages
    "/site-packages/",
)


def application_frame(stack: tuple[Frame, ...]) -> Frame | None:
    """Innermost frame outside the framework, or ``None``."""
    for frame in reversed(stack):
        path = frame.file.replace("\\", "/")
        generated = path.startswith("<") and frame.function == "<lambda>"
        if not generated and not any(part in path for part in _FRAMEWORK):
            return frame
    return None


def short_path(path: str) -> str:
    """Path from the addons folder, so reports hold no local folder names."""
    normal = path.replace("\\", "/")
    if normal.startswith("<"):
        return normal
    _, found, rest = normal.rpartition("/addons/")
    return rest if found else normal.rsplit("/", 1)[-1]
