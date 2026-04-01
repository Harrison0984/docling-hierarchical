from __future__ import annotations

import sys
from pathlib import Path

from docling.document_converter import DocumentConverter

from hierarchical import postprocess_result


def main() -> int:
    if len(sys.argv) != 2:
        print("Usage: python examples/postprocess_existing_result.py /path/to/file.pdf")
        return 1

    source = Path(sys.argv[1]).expanduser().resolve()
    converter = DocumentConverter()
    result = converter.convert(str(source))
    postprocess_result(result, source=str(source))
    print(result.document.export_to_markdown())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
