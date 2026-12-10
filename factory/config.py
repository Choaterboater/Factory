"""Where the factory keeps its data. Everything lives under FACTORY_HOME (e.g. D:\\factory, a clone of
this repo); without it, the checkout root. Functions read the environment on each call so tests and
long-running processes can point at another home."""
import os
from pathlib import Path

CHECKOUT = Path(__file__).resolve().parent.parent


def home() -> Path:
    if os.environ.get("FACTORY_HOME"):
        return Path(os.environ["FACTORY_HOME"])
    # a source checkout / editable install keeps data beside the code; a plain pip install must not
    # write into site-packages, so it falls back to the current directory
    return CHECKOUT if (CHECKOUT / "pyproject.toml").exists() else Path.cwd()


def db_path() -> Path:
    return Path(os.environ.get("FACTORY_DB") or home() / "factory.db")


def agents_dir() -> Path:
    return home() / "agents"


def projects_dir() -> Path:
    """Shipped work: projects/<customer>/<project>/ in this same repo."""
    return home() / "projects"
