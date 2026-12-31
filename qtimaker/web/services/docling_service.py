# -*- coding: utf-8 -*-
#
# Docling service wrapper using MCP with fallback to basic text extraction
#

import logging
from typing import Dict, Any
from pathlib import Path

logger = logging.getLogger(__name__)


class DoclingService:
    """
    Service for parsing documents using Docling Python library.
    
    Docling supports:
    - Documents: PDF, DOCX, PPTX, XLSX, DOC, PPT, XLS
    - Web/Markup: HTML, HTM, MD, XML
    - Images: PNG, JPG, JPEG, TIFF, TIF, BMP (with OCR)
    - Audio: WAV, MP3, M4A (with transcription)
    """
    
    async def parse_document(self, file_path: str) -> Dict[str, Any]:
        """
        Parse a document using the Docling Python library.

        Args:
            file_path: Path to the document file

        Returns:
            Dictionary with parsed content and metadata
        """
        return await self._parse_with_docling(file_path)

    async def _parse_with_docling(self, file_path: str) -> Dict[str, Any]:
        """
        Parse using Docling Python library.
        Supports all Docling-compatible formats.
        """
        try:
            from docling.document_converter import DocumentConverter
            
            logger.info("Docling: Converting %s", Path(file_path).name)
            
            # Initialize converter
            converter = DocumentConverter()
            
            # Convert document
            result = converter.convert(file_path)
            
            # Export to markdown
            markdown_content = result.document.export_to_markdown()
            
            logger.info("Docling: Extracted %s characters", len(markdown_content))
            
            return {
                "document_key": f"doc_{Path(file_path).stem}",
                "content": markdown_content,
                "method": "docling",
                "file_type": Path(file_path).suffix
            }
        except ImportError:
            raise Exception("Docling not installed. Run: pip install docling")
        except Exception as e:
            logger.info("Docling error: %s", e)
            raise Exception(f"Docling parsing failed: {str(e)}")
