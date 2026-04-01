from __future__ import annotations

from hierarchical import warm_docling_models


def main() -> int:
    cache_dir = warm_docling_models()
    print(f"Docling model cache ready: {cache_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
