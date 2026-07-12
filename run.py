import asyncio
import site
import sys
from pathlib import Path


def _prepend_local_site_packages() -> None:
    """Pterodactyl-style eggs install with `pip --prefix .local`; add that path for imports."""
    bases = (Path(__file__).resolve().parent, Path(__file__).resolve().parent.parent)
    for base in bases:
        local_lib = base / ".local" / "lib"
        if not local_lib.is_dir():
            continue
        for site_dir in sorted(local_lib.glob("python*/site-packages")):
            path = str(site_dir)
            if site_dir.is_dir() and path not in sys.path:
                site.addsitedir(path)


_prepend_local_site_packages()

from bot.main import main

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
