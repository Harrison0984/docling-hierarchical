from __future__ import annotations

import argparse
from pathlib import Path

from hierarchical.model_cache import warm_docling_models


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Pre-download Docling layout models into the local cache so runtime conversion does not need to hit Hugging Face.",
    )
    parser.add_argument(
        "--cache-dir",
        type=Path,
        default=None,
        help="Optional cache/artifacts directory. If omitted, Docling and Hugging Face default cache locations are used.",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Force a fresh snapshot download even if the model already exists in cache.",
    )
    parser.add_argument(
        "--progress",
        action="store_true",
        help="Show Hugging Face download progress.",
    )
    return parser


def main() -> int:
    args = build_arg_parser().parse_args()
    model_root = warm_docling_models(
        cache_dir=args.cache_dir,
        force=args.force,
        progress=args.progress,
    )

    print("Docling layout model cache ready")
    print(f"model_root={model_root}")
    print("LayoutModel initialization succeeded")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
