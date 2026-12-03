"""Extractors implementing the shared ``Extractor.extract(since)`` interface."""

from ingestion.extractors.base import Extractor
from ingestion.extractors.files import FileDropExtractor
from ingestion.extractors.relational import RelationalExtractor
from ingestion.extractors.rest import RestApiExtractor

__all__ = ["Extractor", "FileDropExtractor", "RelationalExtractor", "RestApiExtractor"]
