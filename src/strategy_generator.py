"""Strategy Module - Generate reorganization blueprint."""
import json
from typing import Dict, Any, List, Tuple, Optional
from collections import defaultdict
import google.generativeai as genai
from src.auth import get_gemini, get_drive_service
from src.logger import logger
from src.config import get_config
from src.file_analyzer import FileAnalyzer
from src.vector_store import GeminiVectorStore

config = get_config()


class StrategyGenerator:
    """Uses Gemini to generate folder organization strategy with scalable folder-by-folder processing."""

    def __init__(self, enable_vector_store: bool = True):
        """Initialize the strategy generator.
        
        Args:
            enable_vector_store: Enable semantic search via vector database
        """
        self.genai = get_gemini()
        self.model = config.get_model()
        self.drive_service = get_drive_service()
        self.file_analyzer = FileAnalyzer()
        self.chunk_size = 100  # Max files per chunk
        self.content_cache = {}  # Cache file contents during analysis
        
        # Initialize vector store for semantic search
        self.enable_vector_store = enable_vector_store
        self.vector_store = GeminiVectorStore() if enable_vector_store else None
        if self.vector_store:
            logger.info("Vector store enabled for semantic file analysis")

    def generate_blueprint(self, metadata_map: Dict[str, Any], file_samples: Dict[str, Any]) -> Dict[str, Any]:
        """Generate reorganization blueprint using scalable folder-by-folder processing.
        
        This method processes the Drive incrementally:
        1. Analyzes top-level structure and creates global taxonomy
        2. Processes each folder individually with its direct children
        3. Uses chunking for large folders
        4. AI decides which file contents to examine
        5. Aggregates results into comprehensive blueprint
        
        Args:
            metadata_map: Complete map of file metadata
            file_samples: Sample files from each folder
            
        Returns:
            Dictionary containing the reorganization blueprint
        """
        logger.info(f"Starting scalable blueprint generation for {len(metadata_map)} items...")
        
        try:
            # Step 0: Index files in vector store if enabled
            if self.vector_store:
                logger.info("Indexing files in vector database for semantic search...")
                indexed_count = self._index_files_in_vector_store(metadata_map)
                logger.info(f"Indexed {indexed_count} files in vector database")
            
            # Step 1: Create Drive overview and global taxonomy
            drive_summary = self._create_drive_summary(metadata_map)
            logger.info(f"Drive summary: {drive_summary['total_folders']} folders, {drive_summary['total_files']} files")
            
            # Step 2: Generate global naming convention and top-level structure
            global_strategy = self._generate_global_strategy(drive_summary, metadata_map)
            logger.info("Generated global strategy and naming convention")
            
            # Step 3: Build folder tree for processing
            folder_tree = self._build_folder_tree(metadata_map)
            logger.info(f"Built folder tree with {len(folder_tree)} folders")
            
            # Step 4: Process each folder individually
            folder_strategies = []
            processed_count = 0
            
            for folder_id, folder_info in folder_tree.items():
                # Skip protected folders
                if folder_info['meta'].get('is_protected', False):
                    logger.info(f"Skipping protected folder: {folder_info['meta']['name']}")
                    continue
                
                # Process folder
                strategy = self._process_folder(
                    folder_id=folder_id,
                    folder_info=folder_info,
                    metadata_map=metadata_map,
                    global_context=global_strategy
                )
                
                if strategy:
                    folder_strategies.append(strategy)
                
                processed_count += 1
                if processed_count % 10 == 0:
                    logger.info(f"Processed {processed_count}/{len(folder_tree)} folders...")
            
            logger.info(f"Completed folder-by-folder analysis for {processed_count} folders")
            
            # Step 5: Aggregate all strategies into final blueprint
            blueprint = self._aggregate_strategies(global_strategy, folder_strategies, drive_summary)
            logger.info("Successfully generated comprehensive reorganization blueprint")
            
            return blueprint
            
        except Exception as e:
            logger.error(f"Failed to generate blueprint: {e}", exc_info=True)
            return self._get_default_blueprint()

    def _create_drive_summary(self, metadata_map: Dict[str, Any]) -> Dict[str, Any]:
        """Create statistical summary of entire Drive structure.
        
        Args:
            metadata_map: Complete metadata map
            
        Returns:
            Dictionary with Drive statistics and patterns
        """
        from collections import Counter
        
        file_types = Counter()
        depth_distribution = Counter()
        folder_sizes = defaultdict(int)
        total_folders = 0
        total_files = 0
        
        for file_id, meta in metadata_map.items():
            mime_type = meta.get('mimeType', 'unknown')
            
            if mime_type == 'application/vnd.google-apps.folder':
                total_folders += 1
            else:
                total_files += 1
                file_types[mime_type] += 1
            
            depth = meta.get('depth', 0)
            depth_distribution[depth] += 1
            
            parent_id = meta.get('parent')
            if parent_id:
                folder_sizes[parent_id] += 1
        
        # Find largest folders
        largest_folders = sorted(folder_sizes.items(), key=lambda x: x[1], reverse=True)[:20]
        
        return {
            'total_folders': total_folders,
            'total_files': total_files,
            'file_types': dict(file_types.most_common(15)),
            'depth_distribution': dict(depth_distribution),
            'largest_folders': largest_folders,
            'max_depth': max(depth_distribution.keys()) if depth_distribution else 0
        }

    def _build_folder_tree(self, metadata_map: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
        """Build a tree structure of folders with their direct file children.
        
        Args:
            metadata_map: Complete metadata map
            
        Returns:
            Dictionary mapping folder_id to folder info with direct children
        """
        folder_tree = {}
        
        for file_id, meta in metadata_map.items():
            if meta.get('mimeType') == 'application/vnd.google-apps.folder':
                # Find direct children (files only, not subfolders)
                direct_files = [
                    (fid, fmeta) for fid, fmeta in metadata_map.items()
                    if fmeta.get('parent') == file_id
                    and fmeta.get('mimeType') != 'application/vnd.google-apps.folder'
                ]
                
                # Find subfolders
                subfolders = [
                    (fid, fmeta) for fid, fmeta in metadata_map.items()
                    if fmeta.get('parent') == file_id
                    and fmeta.get('mimeType') == 'application/vnd.google-apps.folder'
                ]
                
                folder_tree[file_id] = {
                    'meta': meta,
                    'direct_files': direct_files,
                    'subfolder_count': len(subfolders),
                    'file_count': len(direct_files)
                }
        
        return folder_tree

    def _generate_global_strategy(self, drive_summary: Dict[str, Any], metadata_map: Dict[str, Any]) -> Dict[str, Any]:
        """Generate global taxonomy and naming convention based on Drive overview.
        
        Args:
            drive_summary: Statistical summary of Drive
            metadata_map: Complete metadata map
            
        Returns:
            Dictionary with global strategy including taxonomy and naming convention
        """
        # Build top-level folder structure
        top_level_folders = [
            meta['name'] for fid, meta in metadata_map.items()
            if meta.get('mimeType') == 'application/vnd.google-apps.folder'
            and meta.get('parent') == 'root'
            and not meta.get('is_protected', False)
        ]
        
        # Get file type distribution
        file_types_text = "\n".join([
            f"  • {mime.split('/')[-1]}: {count} files"
            for mime, count in list(drive_summary['file_types'].items())[:10]
        ])
        
        prompt = f"""# Role
You are a Google Drive organization expert analyzing a large Drive structure.

# Drive Overview
- **Total Folders:** {drive_summary['total_folders']}
- **Total Files:** {drive_summary['total_files']}
- **Maximum Depth:** {drive_summary['max_depth']} levels
- **Top-Level Folders:** {', '.join(top_level_folders[:15])}

# File Types Distribution
{file_types_text}

# Task
Create a global organization strategy for this Drive. Generate:

1. **naming_convention**: Standard file naming format (e.g., YYYY-MM-DD_Category_Description.ext)
2. **recommended_categories**: 5-8 top-level category names that work well for this content
3. **organization_principles**: 3-5 key principles for organizing this Drive

# Output Format
Return ONLY valid JSON:

```json
{{
  "naming_convention": "YYYY-MM-DD_Category_Description.ext",
  "recommended_categories": ["Finance", "Documents", "Projects", "Archive", "Media"],
  "organization_principles": [
    "Group by content type (invoices, receipts, reports)",
    "Use date prefixes for time-sensitive files",
    "Keep folder hierarchy 2-3 levels max",
    "Separate active work from archived content"
  ]
}}
```

Return ONLY the JSON object."""
        
        try:
            generation_config = {
                "temperature": 0.3,
                "top_p": 0.95,
                "top_k": 40,
                "max_output_tokens": 2048,
            }
            
            model = self.genai.GenerativeModel(
                model_name=self.model,
                generation_config=generation_config
            )
            logger.debug(f"Sending global strategy prompt to {self.model}:\n{prompt[:500]}...")
            response = model.generate_content(prompt)
            
            # Parse JSON
            response_text = response.text
            logger.debug(f"Received response from {self.model}:\n{response_text[:500]}...")
            json_start = response_text.find("{")
            json_end = response_text.rfind("}") + 1
            
            if json_start >= 0 and json_end > json_start:
                strategy = json.loads(response_text[json_start:json_end])
                logger.debug(f"Generated global strategy: {strategy}")
                return strategy
                
        except Exception as e:
            logger.error(f"Failed to generate global strategy: {e}")
        
        # Default strategy
        return {
            "naming_convention": "YYYY-MM-DD_Category_Description.ext",
            "recommended_categories": ["Documents", "Finance", "Projects", "Media", "Archive"],
            "organization_principles": [
                "Group by content type",
                "Use clear, descriptive folder names",
                "Keep hierarchy shallow"
            ]
        }

    def _process_folder(
        self,
        folder_id: str,
        folder_info: Dict[str, Any],
        metadata_map: Dict[str, Any],
        global_context: Dict[str, Any]
    ) -> Optional[Dict[str, Any]]:
        """Process a single folder and its direct file children.
        
        AI analyzes the folder and decides which files need content examination.
        Handles large folders with chunking.
        
        Args:
            folder_id: ID of folder to process
            folder_info: Folder metadata and children
            metadata_map: Complete metadata map
            global_context: Global strategy context
            
        Returns:
            Dictionary with folder-specific strategy or None if no changes needed
        """
        folder_meta = folder_info['meta']
        folder_name = folder_meta['name']
        direct_files = folder_info['direct_files']
        
        # Skip if no files
        if not direct_files:
            return None
        
        logger.info(f"Processing folder '{folder_name}' with {len(direct_files)} files")
        
        # Use chunking for large folders
        if len(direct_files) > self.chunk_size:
            return self._process_large_folder(folder_id, folder_info, metadata_map, global_context)
        
        # Process normal-sized folder
        return self._analyze_folder_contents(
            folder_id=folder_id,
            folder_name=folder_name,
            files=direct_files,
            global_context=global_context,
            metadata_map=metadata_map
        )

    def _process_large_folder(
        self,
        folder_id: str,
        folder_info: Dict[str, Any],
        metadata_map: Dict[str, Any],
        global_context: Dict[str, Any]
    ) -> Dict[str, Any]:
        """Process a large folder using chunking strategy.
        
        Args:
            folder_id: Folder ID
            folder_info: Folder metadata
            metadata_map: Complete metadata map
            global_context: Global strategy
            
        Returns:
            Aggregated strategy for the folder
        """
        folder_name = folder_info['meta']['name']
        direct_files = folder_info['direct_files']
        
        logger.info(f"Processing large folder '{folder_name}' with {len(direct_files)} files using chunking")
        
        chunk_strategies = []
        
        # Split into chunks
        for i in range(0, len(direct_files), self.chunk_size):
            chunk = direct_files[i:i + self.chunk_size]
            chunk_num = i // self.chunk_size + 1
            
            logger.info(f"  Processing chunk {chunk_num} ({len(chunk)} files)")
            
            strategy = self._analyze_folder_contents(
                folder_id=folder_id,
                folder_name=f"{folder_name} (chunk {chunk_num})",
                files=chunk,
                global_context=global_context,
                metadata_map=metadata_map
            )
            
            if strategy:
                chunk_strategies.append(strategy)
        
        # Merge chunk strategies
        return self._merge_chunk_strategies(folder_name, chunk_strategies)

    def _analyze_folder_contents(
        self,
        folder_id: str,
        folder_name: str,
        files: List[Tuple[str, Dict[str, Any]]],
        global_context: Dict[str, Any],
        metadata_map: Dict[str, Any]
    ) -> Optional[Dict[str, Any]]:
        """Analyze folder contents and let AI decide which files need content inspection.
        
        Args:
            folder_id: Folder ID
            folder_name: Folder name
            files: List of (file_id, metadata) tuples
            global_context: Global strategy
            metadata_map: Complete metadata map
            
        Returns:
            Strategy for this folder or None
        """
        # Build file list for AI
        file_list = []
        for file_id, file_meta in files[:50]:  # Limit to 50 files per analysis
            file_list.append({
                'id': file_id,
                'name': file_meta['name'],
                'type': file_meta.get('mimeType', 'unknown').split('/')[-1],
                'modified': file_meta.get('modifiedTime', 'unknown'),
                'size': file_meta.get('size', 0)
            })
        
        # Get folder path
        folder_path = self._get_folder_path(folder_id, metadata_map)
        
        prompt = f"""# Role
You are analyzing a specific folder in a Google Drive to suggest improvements.

# Folder Context
- **Path:** {folder_path}
- **Name:** {folder_name}
- **File Count:** {len(files)}

# Global Strategy
- **Naming Convention:** {global_context.get('naming_convention', 'YYYY-MM-DD_Description')}
- **Recommended Categories:** {', '.join(global_context.get('recommended_categories', []))}

{self._get_vector_context(folder_name, files) if self.vector_store else ""}

# Files in This Folder (showing up to 50)
{self._format_file_list(file_list)}

# Task
Analyze this folder and determine:

1. **needs_subfolder**: Should files be organized into subfolders? (true/false)
2. **suggested_subfolders**: If yes, list 2-5 subfolder names
3. **files_need_content_review**: List file IDs that need content examination to categorize properly (max 10)
4. **rename_suggestions**: Files that should be renamed (file_id and new name)
5. **should_consolidate**: Should this folder be merged with another? (name of target folder or null)
6. **reasoning**: Brief explanation

# Output Format
Return ONLY valid JSON:

```json
{{
  "needs_subfolder": false,
  "suggested_subfolders": [],
  "files_need_content_review": ["file_id_1", "file_id_2"],
  "rename_suggestions": [
    {{"file_id": "abc123", "current_name": "Document.pdf", "suggested_name": "2024-01-15_Report.pdf"}}
  ],
  "should_consolidate": null,
  "reasoning": "Files are well-organized. A few filenames need standardization."
}}
```

Return ONLY the JSON."""

        try:
            generation_config = {
                "temperature": 0.2,
                "top_p": 0.9,
                "top_k": 40,
                "max_output_tokens": 4096,
            }
            
            model = self.genai.GenerativeModel(
                model_name=self.model,
                generation_config=generation_config
            )
            logger.debug(f"Sending folder analysis prompt for '{folder_name}' to {self.model}:\n{prompt[:500]}...")
            response = model.generate_content(prompt)
            
            # Parse response
            response_text = response.text
            logger.debug(f"Received folder analysis response from {self.model}:\n{response_text[:500]}...")
            json_start = response_text.find("{")
            json_end = response_text.rfind("}") + 1
            
            if json_start >= 0 and json_end > json_start:
                analysis = json.loads(response_text[json_start:json_end])
                
                # If AI requests content review, fetch and re-analyze
                if analysis.get('files_need_content_review'):
                    analysis = self._enhance_with_content_analysis(
                        analysis, files, global_context, folder_name
                    )
                
                analysis['folder_id'] = folder_id
                analysis['folder_name'] = folder_name
                return analysis
                
        except Exception as e:
            logger.error(f"Failed to analyze folder '{folder_name}': {e}")
        
        return None

    def _enhance_with_content_analysis(
        self,
        initial_analysis: Dict[str, Any],
        files: List[Tuple[str, Dict[str, Any]]],
        global_context: Dict[str, Any],
        folder_name: str
    ) -> Dict[str, Any]:
        """Fetch content for requested files and enhance analysis.
        
        Args:
            initial_analysis: Initial AI analysis
            files: List of files
            global_context: Global strategy
            folder_name: Folder name
            
        Returns:
            Enhanced analysis with content-based insights
        """
        requested_ids = initial_analysis.get('files_need_content_review', [])
        logger.info(f"AI requested content review for {len(requested_ids)} files in '{folder_name}'")
        
        content_summaries = []
        
        for file_id, file_meta in files:
            if file_id in requested_ids:
                try:
                    # Extract content using FileAnalyzer
                    mime_type = file_meta.get('mimeType', '')
                    success, content = self.file_analyzer.extract_file_content(file_id, mime_type)
                    
                    if success:
                        # Store in cache
                        self.content_cache[file_id] = content
                        content_summaries.append({
                            'file_id': file_id,
                            'name': file_meta['name'],
                            'content_preview': content[:300]
                        })
                        logger.debug(f"Extracted content from '{file_meta['name']}'")
                except Exception as e:
                    # Skip files that can't be extracted - this is expected for some file types
                    logger.debug(f"Could not extract content from '{file_meta.get('name', file_id)}': {type(e).__name__}")
                    continue
        
        if content_summaries:
            # Re-analyze with content
            enhanced_prompt = f"""# Enhanced Analysis with File Content

Based on previous analysis, you requested content from {len(content_summaries)} files.

# File Contents
{self._format_content_summaries(content_summaries)}

# Previous Analysis
{json.dumps(initial_analysis, indent=2)}

# Task
Update the analysis with content-based insights. Return improved JSON with same structure but better rename_suggestions and subfolder recommendations based on actual content.

Return ONLY the JSON."""
            
            try:
                generation_config = {
                    "temperature": 0.2,
                    "top_p": 0.9,
                    "max_output_tokens": 4096,
                }
                
                model = self.genai.GenerativeModel(
                    model_name=self.model,
                    generation_config=generation_config
                )
                logger.debug(f"Sending enhanced analysis prompt for '{folder_name}' with {len(content_summaries)} file contents to {self.model}:\n{enhanced_prompt[:500]}...")
                response = model.generate_content(enhanced_prompt)
                
                response_text = response.text
                logger.debug(f"Received enhanced analysis response from {self.model}:\n{response_text[:500]}...")
                json_start = response_text.find("{")
                json_end = response_text.rfind("}") + 1
                
                if json_start >= 0 and json_end > json_start:
                    enhanced = json.loads(response_text[json_start:json_end])
                    logger.info(f"Enhanced analysis with content insights for '{folder_name}'")
                    return enhanced
                    
            except Exception as e:
                logger.error(f"Failed to enhance analysis: {e}")
        
        return initial_analysis

    def _aggregate_strategies(
        self,
        global_strategy: Dict[str, Any],
        folder_strategies: List[Dict[str, Any]],
        drive_summary: Dict[str, Any]
    ) -> Dict[str, Any]:
        """Aggregate folder-by-folder strategies into comprehensive blueprint.
        
        Args:
            global_strategy: Global taxonomy and conventions
            folder_strategies: List of per-folder strategies
            drive_summary: Drive statistics
            
        Returns:
            Complete reorganization blueprint
        """
        blueprint = {
            'naming_convention': global_strategy.get('naming_convention', 'YYYY-MM-DD_Description.ext'),
            'recommended_categories': global_strategy.get('recommended_categories', []),
            'organization_principles': global_strategy.get('organization_principles', []),
            'folder_renames': {},
            'new_folders': [],
            'file_moves': [],
            'file_renames': [],
            'consolidations': [],
            'recommendations': []
        }
        
        # Aggregate from all folder strategies
        for strategy in folder_strategies:
            folder_name = strategy.get('folder_name', 'Unknown')
            
            # New subfolders
            if strategy.get('needs_subfolder') and strategy.get('suggested_subfolders'):
                for subfolder in strategy['suggested_subfolders']:
                    blueprint['new_folders'].append({
                        'parent': strategy['folder_id'],
                        'name': subfolder,
                        'reason': f"Organize files in {folder_name}"
                    })
            
            # File renames
            if strategy.get('rename_suggestions'):
                for rename in strategy['rename_suggestions']:
                    blueprint['file_renames'].append({
                        'file_id': rename['file_id'],
                        'current_name': rename['current_name'],
                        'new_name': rename['suggested_name'],
                        'folder': folder_name
                    })
            
            # Consolidations
            if strategy.get('should_consolidate'):
                blueprint['consolidations'].append({
                    'source': folder_name,
                    'target': strategy['should_consolidate'],
                    'reason': strategy.get('reasoning', '')
                })
            
            # Add to recommendations
            if strategy.get('reasoning'):
                blueprint['recommendations'].append(
                    f"{folder_name}: {strategy['reasoning']}"
                )
        
        # Summary stats
        blueprint['summary'] = {
            'total_folders_analyzed': len(folder_strategies),
            'new_subfolders_suggested': len(blueprint['new_folders']),
            'files_to_rename': len(blueprint['file_renames']),
            'folders_to_consolidate': len(blueprint['consolidations']),
            'total_items_in_drive': drive_summary['total_files'] + drive_summary['total_folders']
        }
        
        logger.info(f"Blueprint summary: {blueprint['summary']}")
        return blueprint

    def _merge_chunk_strategies(self, folder_name: str, chunk_strategies: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Merge strategies from multiple chunks of the same folder.
        
        Args:
            folder_name: Name of the folder
            chunk_strategies: List of strategies from each chunk
            
        Returns:
            Merged strategy
        """
        merged = {
            'folder_name': folder_name,
            'needs_subfolder': any(s.get('needs_subfolder') for s in chunk_strategies),
            'suggested_subfolders': [],
            'rename_suggestions': [],
            'should_consolidate': None,
            'reasoning': f"Large folder analyzed in {len(chunk_strategies)} chunks"
        }
        
        # Aggregate subfolder suggestions (deduplicate)
        all_subfolders = set()
        for strategy in chunk_strategies:
            if strategy.get('suggested_subfolders'):
                all_subfolders.update(strategy['suggested_subfolders'])
        merged['suggested_subfolders'] = list(all_subfolders)
        
        # Aggregate renames
        for strategy in chunk_strategies:
            if strategy.get('rename_suggestions'):
                merged['rename_suggestions'].extend(strategy['rename_suggestions'])
        
        # Take first consolidation suggestion
        for strategy in chunk_strategies:
            if strategy.get('should_consolidate'):
                merged['should_consolidate'] = strategy['should_consolidate']
                break
        
        return merged

    def _get_folder_path(self, folder_id: str, metadata_map: Dict[str, Any]) -> str:
        """Get full path of a folder.
        
        Args:
            folder_id: Folder ID
            metadata_map: Complete metadata map
            
        Returns:
            Full folder path (e.g., /root/Documents/Work)
        """
        if folder_id not in metadata_map:
            return "/unknown"
        
        path_parts = []
        current_id = folder_id
        
        while current_id and current_id in metadata_map:
            meta = metadata_map[current_id]
            path_parts.insert(0, meta.get('name', 'unknown'))
            current_id = meta.get('parent')
            
            # Prevent infinite loops
            if len(path_parts) > 20:
                break
        
        return '/' + '/'.join(path_parts)

    def _format_file_list(self, file_list: List[Dict[str, Any]]) -> str:
        """Format file list for AI prompt.
        
        Args:
            file_list: List of file dictionaries
            
        Returns:
            Formatted string
        """
        lines = []
        for f in file_list:
            size_str = f"{int(f['size']) // 1024}KB" if f['size'] else "0KB"
            lines.append(f"  • [{f['id']}] {f['name']} ({f['type']}, {size_str})")
        return '\n'.join(lines)

    def _format_content_summaries(self, summaries: List[Dict[str, Any]]) -> str:
        """Format content summaries for AI prompt.
        
        Args:
            summaries: List of content summaries
            
        Returns:
            Formatted string
        """
        lines = []
        for s in summaries:
            lines.append(f"\n**File:** {s['name']} (ID: {s['file_id']})")
            lines.append(f"```\n{s['content_preview']}\n```")
        return '\n'.join(lines)

    def _build_prompt(self, metadata_map: Dict[str, Any], file_samples: Dict[str, Any]) -> str:
        """Build optimized Gemini prompt with clear structure and examples."""
        # Add metadata summary
        total_items = len(metadata_map)
        folders = sum(1 for f in metadata_map.values() if f["mimeType"] == "application/vnd.google-apps.folder")
        files = total_items - folders
        
        # Build folder structure preview with names
        folder_names = []
        for fid, meta in list(metadata_map.items())[:50]:  # Show more context
            if meta["mimeType"] == "application/vnd.google-apps.folder":
                folder_names.append(f"{meta.get('parent_name', 'root')}/{meta['name']}")
        
        # Build file samples section
        samples_text = ""
        if file_samples:
            samples_text = "\n### File Samples by Folder\n"
            for folder_id, samples in list(file_samples.items())[:10]:  # Show more samples
                folder_meta = metadata_map.get(folder_id, {})
                folder_name = folder_meta.get('name', 'Unknown')
                samples_text += f"\n**{folder_name}:**\n"
                for sample in samples[:8]:  # Show more files per folder
                    samples_text += f"  • {sample['name']}\n"
        
        prompt = f"""# Role
You are an expert document organization consultant specializing in Google Drive structures. Your expertise includes:
- Identifying optimal folder hierarchies for different content types
- Creating clear, intuitive naming conventions
- Recognizing redundancies and consolidation opportunities
- Suggesting improvements while respecting user context

# Current Drive Structure Analysis

## Statistics
- **Total Items:** {total_items}
- **Folders:** {folders}
- **Files:** {files}

## Existing Folder Structure
```
{chr(10).join(folder_names[:40])}
```
{samples_text}

# Task
Analyze this Google Drive structure and generate an organization blueprint. Focus on:

1. **global_taxonomy** - Recommended folder hierarchy paths (e.g., /Finance/Invoices, /Finance/Receipts)
   - Suggest clear, logical categories
   - Use intuitive names
   - Keep hierarchy shallow (2-3 levels deep max)
   - Build on existing good structures

2. **naming_convention** - File naming standard (e.g., YYYY-MM-DD_Category_Description.ext)
   - Include date format if relevant
   - Make it human-readable
   - Ensure sortability

3. **recommendations** - Specific actionable improvements
   - Be concrete and specific
   - Focus on high-impact changes
   - Prioritize clarity over complexity

4. **empty_folders** - Folders that appear unused or can be removed
   - Only suggest if truly empty or redundant

5. **consolidation_candidates** - Pairs/groups of folders that should be merged
   - Only when folders have similar purposes
   - Provide clear rationale

# Output Format
Return ONLY a valid JSON object. No markdown, no explanation text, just the JSON.

# Example Output
```json
{{
  "global_taxonomy": [
    "/Finance/Invoices",
    "/Finance/Receipts",
    "/Finance/Tax Documents",
    "/Documents/Personal",
    "/Documents/Work",
    "/Media/Photos",
    "/Media/Videos"
  ],
  "naming_convention": "YYYY-MM-DD_Category_Description.ext",
  "recommendations": [
    "Consolidate invoice-related files into /Finance/Invoices for better organization",
    "Standardize date format in filenames to YYYY-MM-DD for better sorting",
    "Create /Archive folder for files older than 2 years",
    "Group similar project files into dedicated subfolders"
  ],
  "empty_folders": [
    "Temp",
    "OldBackup"
  ],
  "consolidation_candidates": [
    ["Bills", "Invoices", "Both contain invoice documents"],
    ["Archive_Old", "Archive", "Redundant archive folders"]
  ]
}}
```

# Important Guidelines
- Respect existing good organization patterns
- Suggest incremental improvements, not complete overhauls
- Be conservative with consolidation suggestions
- Return ONLY the JSON object, no other text
"""
        return prompt

    def _parse_blueprint(self, response_text: str) -> Dict[str, Any]:
        """Parse Gemini JSON response."""
        try:
            # Extract JSON from response (handle cases where Gemini adds extra text)
            json_start = response_text.find("{")
            json_end = response_text.rfind("}") + 1
            
            if json_start >= 0 and json_end > json_start:
                json_str = response_text[json_start:json_end]
                blueprint = json.loads(json_str)
                return blueprint
            
            logger.warning("Could not extract JSON from Gemini response")
            return self._get_default_blueprint()
            
        except json.JSONDecodeError as e:
            logger.error(f"Failed to parse blueprint JSON: {e}")
            return self._get_default_blueprint()

    def _get_default_blueprint(self) -> Dict[str, Any]:
        """Return default blueprint if generation fails."""
        return {
            "folder_renames": {},
            "file_naming_convention": "YYYY-MM-DD_Description",
            "consolidations": [],
            "new_folders": [],
            "recommendations": [
                "Standardize folder naming (remove special characters)",
                "Use consistent date format in filenames",
                "Group related files in existing folders"
            ]
        }
    
    def _index_files_in_vector_store(self, metadata_map: Dict[str, Any]) -> int:
        """Index all files and folders in the vector store for semantic search.
        
        Args:
            metadata_map: Complete metadata map
        
        Returns:
            Number of items indexed
        """
        if not self.vector_store:
            return 0
        
        indexed_count = 0
        
        # Index files
        for file_id, meta in metadata_map.items():
            mime_type = meta.get('mimeType', '')
            
            # Skip folders (we'll index them separately)
            if mime_type == 'application/vnd.google-apps.folder':
                continue
            
            # Create content summary for embedding
            file_name = meta.get('name', '')
            parent_name = meta.get('parent_name', 'root')
            
            # Include cached content if available
            content = self.content_cache.get(file_id, '')
            
            content_summary = f"{file_name} | Location: {parent_name}"
            if content:
                content_summary += f" | Content: {content[:200]}"
            
            # Index in vector store
            success = self.vector_store.add_file(
                file_id=file_id,
                file_name=file_name,
                mime_type=mime_type,
                content_summary=content_summary,
                parent_folder=parent_name
            )
            
            if success:
                indexed_count += 1
        
        # Index folders with their file lists
        for folder_id, meta in metadata_map.items():
            if meta.get('mimeType') != 'application/vnd.google-apps.folder':
                continue
            
            folder_name = meta.get('name', '')
            
            # Get files in this folder
            files_in_folder = [
                (fid, fmeta.get('name', ''))
                for fid, fmeta in metadata_map.items()
                if fmeta.get('parent') == folder_id
                and fmeta.get('mimeType') != 'application/vnd.google-apps.folder'
            ]
            
            if files_in_folder:
                success = self.vector_store.add_folder(
                    folder_id=folder_id,
                    folder_name=folder_name,
                    files=files_in_folder
                )
                if success:
                    indexed_count += 1
        
        return indexed_count
    
    def _get_vector_context(self, folder_name: str, files: List[Tuple[str, Dict]]) -> str:
        """Generate semantic search context for folder analysis.
        
        Args:
            folder_name: Name of the folder being analyzed
            files: List of (file_id, metadata) tuples in the folder
        
        Returns:
            Formatted context string with similar files/folders from vector search
        """
        if not self.vector_store:
            return ""
        
        context_parts = ["\n# Semantic Search Context"]
        
        # Search for similar folders elsewhere in the Drive
        similar_folders = self.vector_store.search_similar_folders(folder_name, limit=3)
        if similar_folders:
            context_parts.append("\n**Similar Folders Found:**")
            for folder in similar_folders:
                if folder['similarity'] > 0.6:  # Only show meaningful matches
                    context_parts.append(
                        f"  - '{folder['name']}' ({folder['file_count']} files, "
                        f"{folder['similarity']:.0%} similar)"
                    )
        
        # Search for files that might belong in this folder
        if len(files) > 0:
            # Use first few file names as search query
            sample_names = [meta.get('name', '') for _, meta in files[:3]]
            query = f"{folder_name} " + " ".join(sample_names)
            
            similar_files = self.vector_store.search_similar_files(query, limit=5)
            misplaced_files = [
                f for f in similar_files 
                if f['similarity'] > 0.7 and f['parent_folder'] != folder_name
            ]
            
            if misplaced_files:
                context_parts.append("\n**Potentially Misplaced Files (from other folders):**")
                for file in misplaced_files[:3]:
                    context_parts.append(
                        f"  - '{file['name']}' currently in '{file['parent_folder']}' "
                        f"({file['similarity']:.0%} similar)"
                    )
        
        return "\n".join(context_parts) if len(context_parts) > 1 else ""
