from __future__ import annotations

import os
from pathlib import Path

from docling.datamodel.accelerator_options import AcceleratorOptions
from docling.datamodel.pipeline_options import LayoutOptions
from docling.models.stages.layout.layout_model import LayoutModel


def warm_docling_models(
    *,
    cache_dir: Path | None = None,
    force: bool = False,
    progress: bool = False,
) -> Path:
    if cache_dir is not None:
        cache_dir.mkdir(parents=True, exist_ok=True)
        os.environ.setdefault("HF_HOME", str(cache_dir))
        os.environ.setdefault("HUGGINGFACE_HUB_CACHE", str(cache_dir))

    layout_options = LayoutOptions()
    model_root = LayoutModel.download_models(
        local_dir=cache_dir,
        force=force,
        progress=progress,
        layout_model_config=layout_options.model_spec,
    )

    LayoutModel(
        artifacts_path=model_root,
        accelerator_options=AcceleratorOptions(),
        options=layout_options,
    )
    return model_root
