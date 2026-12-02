"""Fail if a bundled map is invalid."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from corebreak.maps.loader import MapLibrary


if __name__ == "__main__":
    library = MapLibrary()
    print(f"{len(library.maps)} maps ok")
