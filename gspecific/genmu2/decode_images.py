"""Decode GENMU II E16 members and collect review PNGs."""
import argparse
from pathlib import Path

from gspecific.genmu.extract_assets import extract_image, members


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, required=True)
    workspace = parser.parse_args().workspace
    total = 0
    for archive in ("BB1.NSX", "BB2.NSX", "BB3.NSX", "BB4.NSX"):
        entries = members(workspace / "jpn-pc98" / archive)
        for name in entries:
            if name.endswith(".E16"):
                extract_image(workspace, archive, entries, name[:-4])
                total += 1
        print(f"{archive}: decoded {sum(n.endswith('.E16') for n in entries)} images")
    print(f"Total: {total}; collected PNGs: {workspace / 'image-pc98' / 'png'}")


if __name__ == "__main__":
    main()
