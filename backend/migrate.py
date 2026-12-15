"""Run local migrations and explain an unrecognized database revision."""
from pathlib import Path
import sys

from alembic import command
from alembic.config import Config
from alembic.util.exc import CommandError

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))


def main() -> int:
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", (ROOT / "alembic").as_posix())
    try:
        command.upgrade(config, "head")
    except CommandError as exc:
        if "Can't locate revision identified by" in str(exc):
            print(
                "This project copy is missing a migration already recorded in "
                "Supabase. Update the project files from the current MarketPulse "
                "release. Keep your .env and do not change alembic_version.",
                file=sys.stderr,
            )
            return 1
        raise
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
