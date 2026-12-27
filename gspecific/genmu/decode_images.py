"""Decode the currently verified GENMU screen images."""

import argparse
from pathlib import Path

from gspecific.genmu.extract_assets import DEFAULT_WORKSPACE, extract_image, members


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=DEFAULT_WORKSPACE)
    workspace = parser.parse_args().workspace
    for archive in ("GENM1.NSX", "GENM2.NSX"):
        entries = members(workspace / "jpn-pc98" / archive)
        for name in entries:
            if not name.endswith(".E16"):
                continue
            try:
                extract_image(workspace, archive, entries, name[:-4])
            except ValueError as error:
                print(f"Skipped: {archive}:{error}")


if __name__ == "__main__":
    main()
