"""Analysis Worker - Extract content and analyze files."""
import io
import json
from typing import Dict, Any, Optional, Tuple
from PyPDF2 import PdfReader
from docx import Document
from src.auth import get_drive_service, get_gemini
from src.logger import logger
from src.config import get_config
from src.utils import rate_limit, chunk_text

config = get_config()


class FileAnalyzer:
    """Analyzes individual files for ideal location and naming."""

    def __init__(self):
        """Initialize the file analyzer."""
        self.service = get_drive_service()
        self.genai = get_gemini()
        self.model = config.get_model()

    @rate_limit
    def _download_file_content(self, file_id: str, mime_type: str = "") -> Optional[bytes]:
        """Download file content from Drive with support for Google Docs files.
        
        Args:
            file_id: ID of file to download
            mime_type: MIME type of file (used to determine download vs export)
            
        Returns:
            File content as bytes or None if failed
        """
        try:
            # Google Docs/Sheets/Slides need to be exported, not downloaded directly
            google_docs_mime_types = {
                'application/vnd.google-apps.document': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
                'application/vnd.google-apps.spreadsheet': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                'application/vnd.google-apps.presentation': 'application/vnd.openxmlformats-officedocument.presentationml.presentation',
            }
            
            if mime_type in google_docs_mime_types:
                # Export Google Docs file in appropriate format
                export_mime = google_docs_mime_types[mime_type]
                try:
                    request = self.service.files().export_media(fileId=file_id, mimeType=export_mime)
                    file_content = request.execute()
                    return file_content
                except Exception as e:
                    logger.debug(f"Could not export Google Docs file {file_id} as {export_mime}: {e}")
                    return None
            else:
                # Regular file download
                request = self.service.files().get_media(fileId=file_id)
                file_content = request.execute()
                return file_content
        except Exception as e:
            # Log at debug level since some files may legitimately be undownloadable
            logger.debug(f"Could not download file {file_id} (mime_type: {mime_type}): {type(e).__name__}")
            return None

    def _extract_text_from_pdf(self, content: bytes, max_chars: int = 1000) -> str:
        """Extract text from PDF."""
        try:
            pdf_reader = PdfReader(io.BytesIO(content))
            text = ""
            for page in pdf_reader.pages[:3]:  # First 3 pages
                text += page.extract_text()
            return chunk_text(text, max_chars)
        except Exception as e:
            logger.warning(f"Failed to extract PDF text: {e}")
            return "[Could not extract PDF content]"

    def _extract_text_from_docx(self, content: bytes, max_chars: int = 1000) -> str:
        """Extract text from DOCX."""
        try:
            doc = Document(io.BytesIO(content))
            text = "\n".join([para.text for para in doc.paragraphs])
            return chunk_text(text, max_chars)
        except Exception as e:
            logger.warning(f"Failed to extract DOCX text: {e}")
            return "[Could not extract DOCX content]"

    def _extract_text_from_txt(self, content: bytes, max_chars: int = 1000) -> str:
        """Extract text from plain text file."""
        try:
            text = content.decode("utf-8")
            return chunk_text(text, max_chars)
        except Exception as e:
            logger.warning(f"Failed to extract TXT text: {e}")
            return "[Could not extract text content]"

    def extract_file_content(self, file_id: str, mime_type: str) -> Tuple[bool, str]:
        """Extract content from a file.
        
        Args:
            file_id: ID of file to extract from
            mime_type: MIME type of file
            
        Returns:
            Tuple of (success, content_text)
        """
        content = self._download_file_content(file_id, mime_type)
        if not content:
            return False, ""

        try:
            if mime_type == "application/pdf":
                text = self._extract_text_from_pdf(content)
            elif mime_type == "application/vnd.openxmlformats-officedocument.wordprocessingml.document":
                text = self._extract_text_from_docx(content)
            elif mime_type == "text/plain":
                text = self._extract_text_from_txt(content)
            else:
                return False, ""

            return True, text
        except Exception as e:
            logger.warning(f"Failed to extract content from {file_id}: {e}")
            return False, ""

    def analyze_file(
        self,
        file_id: str,
        file_name: str,
        mime_type: str,
        current_folder: str,
        metadata_map: dict,
        naming_convention: str,
        modified_time: str = None
    ) -> Dict[str, Any]:
        """Analyze file and propose improvements within existing structure.
        
        Args:
            file_id: ID of file
            file_name: Current filename
            mime_type: MIME type
            current_folder: Current folder name
            metadata_map: Full metadata map with existing structure
            naming_convention: Naming convention from blueprint
            modified_time: Last modified timestamp
            
        Returns:
            Dictionary with proposed location and name
        """
        logger.info(f"Analyzing '{file_name}' in '{current_folder}'")
        
        # Check if file is in a protected folder
        for fid, meta in metadata_map.items():
            if meta.get("name") == current_folder and meta.get("is_protected", False):
                logger.info(f"Skipping '{file_name}' - in protected folder '{current_folder}'")
                return {
                    "file_id": file_id,
                    "current_name": file_name,
                    "current_folder": current_folder,
                    "should_move": False,
                    "target_folder": "KEEP",
                    "should_rename": False,
                    "proposed_name": file_name,
                    "confidence": 0.0,
                    "reasoning": "File in protected folder (.nomodify)"
                }
        
        # Extract content if possible
        success, content = self.extract_file_content(file_id, mime_type)
        
        if not success:
            # For non-extractable files, use filename and location context
            logger.debug(f"Using filename/location analysis for '{file_name}' ({mime_type})")
            content = f"Filename: {file_name}\nFile type: {mime_type}\nCurrent location: {current_folder}"
        
        # Get available folders in existing structure (exclude protected folders)
        available_folders = [
            f"{meta.get('parent_name', 'root')}/{meta['name']}"
            for fid, meta in metadata_map.items()
            if meta["mimeType"] == "application/vnd.google-apps.folder"
            and not meta.get("is_protected", False)
        ]
        
        # Format modified date for better readability
        date_str = modified_time.split('T')[0] if modified_time and 'T' in modified_time else modified_time
        
        # Limit content preview and folder list for cleaner prompt
        content_preview = content[:800] + "..." if len(content) > 800 else content
        folder_list = "\n".join([f"  • {f}" for f in available_folders[:25]])
        
        # Build optimized analysis prompt
        prompt = f"""# Role
You are an expert document categorization specialist. Your task is to analyze files and suggest optimal organization within existing folder structures.

# File to Analyze

**Filename:** `{file_name}`  
**Current Location:** `{current_folder}`  
**Last Modified:** {date_str or 'Unknown'}  
**File Type:** `{mime_type}`

**Content Preview:**
```
{content_preview}
```

# Available Folder Structure
You can ONLY suggest moving files to these existing folders:

{folder_list}

# Naming Convention Standard
```
{naming_convention}
```

# Task
Analyze this file and determine if it should be:
1. **Moved** to a more appropriate existing folder
2. **Renamed** to follow the naming convention better

# Decision Criteria

**For Moving:**
- File content/purpose clearly matches a different existing folder
- Current location is illogical for this file type
- High confidence that the target folder is more appropriate

**For Renaming:**
- Filename doesn't follow convention (missing dates, unclear description)
- Can be more descriptive or standardized
- Use the modified date ({date_str}) if implementing date-based naming

**When to Keep As-Is:**
- File is already well-organized
- Naming is clear and follows convention
- Current location makes sense
- Low confidence in alternative suggestions

# Output Format
Return ONLY a valid JSON object with these exact keys:

```json
{{
  "should_move": false,
  "target_folder": "KEEP",
  "should_rename": false,
  "proposed_name": "{file_name}",
  "confidence": 0.0,
  "reasoning": "Brief explanation"
}}
```

# Field Specifications

- **should_move** (boolean): `true` only if confident file belongs elsewhere
- **target_folder** (string): Full path from available folders, or `"KEEP"` to stay
- **should_rename** (boolean): `true` if filename can be improved
- **proposed_name** (string): New filename with extension, or keep original
- **confidence** (float): 0.0 to 1.0 confidence score
  - 0.9-1.0: Very confident, clear mismatch
  - 0.7-0.9: Confident, good reason to change
  - 0.5-0.7: Moderate, improvement possible
  - Below 0.5: Low confidence, better to keep as-is
- **reasoning** (string): Clear, concise explanation (1-2 sentences)

# Examples

**Example 1 - Move and Rename:**
```json
{{
  "should_move": true,
  "target_folder": "/Finance/Invoices",
  "should_rename": true,
  "proposed_name": "{date_str}_Comcast_Internet_Invoice.pdf",
  "confidence": 0.95,
  "reasoning": "File is an ISP invoice based on content analysis. Should be in Finance/Invoices with date-prefixed naming."
}}
```

**Example 2 - Keep As-Is:**
```json
{{
  "should_move": false,
  "target_folder": "KEEP",
  "should_rename": false,
  "proposed_name": "{file_name}",
  "confidence": 0.85,
  "reasoning": "File is appropriately located and named. No changes needed."
}}
```

**Example 3 - Rename Only:**
```json
{{
  "should_move": false,
  "target_folder": "KEEP",
  "should_rename": true,
  "proposed_name": "{date_str}_Meeting_Notes_Q4_Review.docx",
  "confidence": 0.75,
  "reasoning": "Location is correct, but filename should include date and be more descriptive per convention."
}}
```

# Critical Rules
1. Only suggest folders that exist in the available structure above
2. Always include file extension in proposed_name
3. Use the modified date ({date_str}) for date-based naming
4. Return ONLY the JSON object, no markdown code blocks or extra text
5. Be conservative - when in doubt, keep as-is with lower confidence
"""
        
        try:
            # Configure model with optimal parameters for structured output
            generation_config = {
                "temperature": 0.2,  # Low temperature for consistent, factual analysis
                "top_p": 0.9,
                "top_k": 40,
                "max_output_tokens": 2048,
            }
            
            model = self.genai.GenerativeModel(
                model_name=self.model,
                generation_config=generation_config
            )
            logger.debug(f"Sending file analysis prompt for '{file_name}' to {self.model}:\n{prompt[:500]}...")
            response = model.generate_content(prompt)
            
            # Parse response
            response_text = response.text
            logger.debug(f"Received file analysis response from {self.model}:\n{response_text[:500]}...")
            json_start = response_text.find("{")
            json_end = response_text.rfind("}") + 1
            
            if json_start >= 0 and json_end > json_start:
                json_str = response_text[json_start:json_end]
                analysis = json.loads(json_str)
                
                # Convert to consistent format
                return {
                    "file_id": file_id,
                    "current_name": file_name,
                    "current_folder": current_folder,
                    "should_move": analysis.get("should_move", False),
                    "target_folder": analysis.get("target_folder", "KEEP"),
                    "should_rename": analysis.get("should_rename", False),
                    "proposed_name": analysis.get("proposed_name", file_name),
                    "confidence": analysis.get("confidence", 0.0),
                    "reasoning": analysis.get("reasoning", "")
                }
            
        except Exception as e:
            logger.error(f"Failed to analyze '{file_name}': {e}")
        
        # Return default analysis - keep file as is
        return {
            "file_id": file_id,
            "current_name": file_name,
            "current_folder": current_folder,
            "should_move": False,
            "target_folder": "KEEP",
            "should_rename": False,
            "proposed_name": file_name,
            "confidence": 0.0,
            "reasoning": "Analysis failed, keeping original"
        }
