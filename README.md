# docling-hierarchical

`docling-hierarchical` is a focused PDF postprocessor for [Docling](https://github.com/docling-project/docling).

It takes a normal Docling PDF conversion result and improves the final document structure for downstream use cases such as:

- markdown export
- chunking and retrieval
- step-by-step instruction extraction
- heading-aware document browsing

The module is intentionally narrow: it improves PDF structure after Docling conversion and exposes a small API for converting, postprocessing, and warming required Docling models.

## What it does

After Docling converts a PDF, this package applies a second pass that improves:

- heading hierarchy
- local numbered step groups
- table-of-contents and bookmark alignment
- same-chapter title variants
- markdown-friendly list structure
- cleanup of obvious non-structural blocks

The current processing pipeline is:

```text
extract_blocks
-> classify_layout_blocks
-> build_anchor_pipeline
-> build_constraint_pipeline
-> solve_structure
-> apply_rewrite_plan
-> cleanup
```

In practice this means:

- `outline` signals come from PDF bookmarks and ToC-like page lines
- `numbering` signals interpret chapter numbers, decimal section numbers, and local numbered groups
- `constraints` decide whether a block stays a heading, becomes a list item, or is demoted to body text
- `rewrite` mutates the Docling document tree in place

## Install

```bash
pip install docling-hierarchical
```

Or for local development:

```bash
uv sync
```

## Quick start

### One-shot conversion

```python
from hierarchical import convert_pdf

result = convert_pdf("my_file.pdf")
markdown = result.document.export_to_markdown()
print(markdown)
```

### Postprocess an existing Docling result

```python
from docling.document_converter import DocumentConverter
from hierarchical import postprocess_result

source = "my_file.pdf"
converter = DocumentConverter()
result = converter.convert(source)
postprocess_result(result, source=source)

print(result.document.export_to_markdown())
```

### Warm Docling models locally

Docling may download its layout model on first use. To avoid runtime downloads, warm the cache in advance:

```bash
uv run python warm_models.py
```

Use a dedicated cache directory if needed:

```bash
uv run python warm_models.py --cache-dir .model-cache
```

## Examples

```bash
uv run python examples/convert_pdf.py /path/to/file.pdf
uv run python examples/postprocess_existing_result.py /path/to/file.pdf
uv run python examples/warm_models.py
```

## Public API

Main entry points:

- `hierarchical.convert_pdf`
- `hierarchical.postprocess_result`
- `hierarchical.warm_docling_models`
- `hierarchical.ResultPostprocessor`

## Main modules

- `hierarchical/api.py`
  Stable entry points for external programs.
- `hierarchical/model_cache.py`
  Programmatic model cache warmup.
- `hierarchical/postprocessor.py`
  Main orchestration entry point.
- `hierarchical/anchor_pipeline.py`
  Builds outline, numbering, and visual anchors.
- `hierarchical/constraint_pipeline.py`
  Converts anchors and local groups into structural constraints.
- `hierarchical/structure_solver.py`
  Produces the final heading/list/text structure.
- `hierarchical/doc_rewriter.py`
  Applies the solved structure to the Docling document tree.
- `hierarchical/cleanup.py`
  Normalizes list output and removes non-structural leftovers.

## Correctness notes

The current implementation preserves the PDF-focused fixes that were required to keep real-world parsing stable:

- bookmark / metadata outline support is kept
- same-number top-level chapters are merged into a single canonical chapter
- address-like contact blocks are removed from the structure
- drawing/detail codes do not steal heading context
- page top / bottom region handling is corrected

## Repository

- GitHub: [Harrison0984/docling-hierarchical](https://github.com/Harrison0984/docling-hierarchical)
