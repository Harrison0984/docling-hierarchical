from __future__ import annotations

from io import BytesIO
from pathlib import PurePath
from typing import Optional, Union

from docling.datamodel.base_models import DocumentStream
from docling.datamodel.document import ConversionResult
from docling.document_converter import DocumentConverter

from hierarchical.postprocessor import ResultPostprocessor

SourceArg = Optional[Union[PurePath, str, DocumentStream, BytesIO]]


def postprocess_result(
    result: ConversionResult,
    *,
    source: SourceArg = None,
    raise_on_error: bool = False,
) -> ConversionResult:
    ResultPostprocessor(result, source=source, raise_on_error=raise_on_error).process()
    return result


def convert_pdf(
    source: Union[PurePath, str, DocumentStream, BytesIO],
    *,
    converter: DocumentConverter | None = None,
    raise_on_error: bool = False,
) -> ConversionResult:
    active_converter = converter or DocumentConverter()
    result = active_converter.convert(source)
    return postprocess_result(result, source=source, raise_on_error=raise_on_error)
