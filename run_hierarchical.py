#!/usr/bin/env python3
"""Run docling + docling-hierarchical-pdf on all PDFs."""
import sys
import os
from pathlib import Path

from docling.document_converter import DocumentConverter
from hierarchical.postprocessor import ResultPostprocessor


def convert_pdfs(force: bool = True):
    # Get all PDF files
    poc_dir = Path('/Users/heyunpeng/workstation/src/POC')
    pdf_files = [
        ('guiyan', poc_dir / '贵焱说明书不锈钢双立柱注脂机.pdf'),
        ('maxi', poc_dir / '20101203_CND_SOP_MAXI-REDUCED-BUILDUP-THREADED-CLASP.pdf'),
        ('cf-vertical', poc_dir / 'CF-Vertical-Install-Guide.pdf'),
        ('hbif', poc_dir / 'HBIF2_HBIF3 Combined Install Instructions.pdf'),
        ('littelfuse', poc_dir / 'Littelfuse-DC-Contactor-DCNHF800NH-Instruction-Sheet.pdf'),
        ('battery', poc_dir / '1-2402291I10L46.pdf'),
    ]

    output_dir = Path('/Users/heyunpeng/workstation/src/POC/docling-hierarchical-pdf/results')
    output_dir.mkdir(parents=True, exist_ok=True)

    # Initialize docling converter
    print("Initializing Docling converter...")
    converter = DocumentConverter()

    for name, pdf_path in pdf_files:
        if not pdf_path.exists():
            print(f"PDF not found: {pdf_path}")
            continue

        output_path = output_dir / f"{name}_hierarchical.md"

        if output_path.exists() and not force:
            print(f"Already converted: {name}")
            continue

        print(f"Converting: {name} ({pdf_path.name})")
        try:
            # Convert PDF
            result = converter.convert(str(pdf_path))

            # Apply hierarchical postprocessing
            postprocessor = ResultPostprocessor(result, source=str(pdf_path))
            postprocessor.process()

            # Export to markdown
            markdown = result.document.export_to_markdown()

            # Save result
            output_path.write_text(markdown)
            print(f"  Saved to: {output_path}")
        except Exception as e:
            print(f"  Error: {e}")
            import traceback
            traceback.print_exc()

if __name__ == '__main__':
    convert_pdfs(force=os.environ.get("FORCE_REGENERATE", "1") != "0")
