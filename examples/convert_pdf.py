from __future__ import annotations

import sys
from pathlib import Path

from hierarchical import convert_pdf


def main() -> int:
    if len(sys.argv) != 2:
        print("Usage: python examples/convert_pdf.py /path/to/file.pdf")
        return 1

    source = Path(sys.argv[1]).expanduser().resolve()
    result = convert_pdf(str(source))
    print(result.document.export_to_markdown())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
