"""Extract verified GENMU DAT and EXE language documents."""

import argparse
from pathlib import Path

from gspecific.genmu.extract_assets import DEFAULT_WORKSPACE, extract_exe_text, extract_text, members


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=DEFAULT_WORKSPACE)
    workspace = parser.parse_args().workspace
    for archive in ("GENM1.NSX", "GENM2.NSX"):
        extract_text(workspace, archive, members(workspace / "jpn-pc98" / archive))
    print(f"EXE strings: {extract_exe_text(workspace)}")


if __name__ == "__main__":
    main()
