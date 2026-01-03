"""Discovery Engine - Recursive Drive crawler."""
import json
import os
import threading
import time
from datetime import datetime
from typing import Dict, List, Any, Optional, Set
from concurrent.futures import ThreadPoolExecutor, as_completed
from src.auth import get_drive_service
from src.logger import logger
from src.utils import rate_limit, is_target_mime_type


class DiscoveryEngine:
    """Crawls Google Drive and builds metadata map."""

    def __init__(self, metadata_map: Optional[Dict[str, Any]] = None, max_workers: int = 5, cache_file: str = "data/crawl_cache.json"):
        """Initialize the discovery engine.
        
        Args:
            metadata_map: Reuse existing metadata map for speed
            max_workers: Number of threads for parallel crawling
            cache_file: Path to cache file for persistent storage
        """
        self.service = get_drive_service()
        self.cache_file = cache_file
        self.cached_folder_ids = set()  # Track which folders were loaded from cache
        self.metadata_map = metadata_map or self._load_cache()  # Load from cache if no metadata provided
        self.file_samples = {}
        self.visited_shortcuts: Set[str] = set()
        self.visited_folders: Set[str] = set()  # Track visited folders to avoid loops
        self.max_workers = max_workers
        self.skipped_cached_folders = 0
        self.skipped_cached_folders = 0
        
        # Background cache flushing
        self._cache_lock = threading.Lock()
        self._cache_dirty = False
        self._flush_interval = 180  # 3 minutes
        self._stop_background_flush = threading.Event()
        self._background_thread = None
        self._start_background_flush()

    def _load_cache(self) -> Dict[str, Any]:
        """Load cached metadata from disk.
        
        Returns:
            Cached metadata map or empty dict
        """
        if os.path.exists(self.cache_file):
            try:
                with open(self.cache_file, 'r') as f:
                    cache_data = json.load(f)
                    cached_metadata = cache_data.get('metadata', {})
                    # Store which folders were in the cache
                    self.cached_folder_ids = set(
                        fid for fid, meta in cached_metadata.items()
                        if meta.get('mimeType') == 'application/vnd.google-apps.folder'
                    )
                    logger.info(f"Loaded {len(cached_metadata)} items from cache ({len(self.cached_folder_ids)} folders)")
                    return cached_metadata
            except Exception as e:
                logger.warning(f"Failed to load cache: {e}")
        return {}

    def _save_cache(self):
        """Save metadata to cache file."""
        try:
            with self._cache_lock:
                os.makedirs(os.path.dirname(self.cache_file), exist_ok=True)
                cache_data = {
                    'last_updated': datetime.now().isoformat(),
                    'metadata': self.metadata_map
                }
                with open(self.cache_file, 'w') as f:
                    json.dump(cache_data, f, indent=2)
                self._cache_dirty = False
                logger.info(f"Saved {len(self.metadata_map)} items to cache")
        except Exception as e:
            logger.error(f"Failed to save cache: {e}")

    def _start_background_flush(self):
        """Start background thread to periodically flush cache to disk."""
        def background_flush_worker():
            logger.info(f"Background cache flushing started (interval: {self._flush_interval}s)")
            while not self._stop_background_flush.is_set():
                # Wait for flush interval or until stopped
                if self._stop_background_flush.wait(timeout=self._flush_interval):
                    break
                
                # Check if cache needs flushing
                if self._cache_dirty:
                    logger.debug("Background cache flush triggered")
                    self._save_cache()
            
            logger.info("Background cache flushing stopped")
        
        self._background_thread = threading.Thread(target=background_flush_worker, daemon=True)
        self._background_thread.start()

    def _mark_cache_dirty(self):
        """Mark cache as dirty (needs flushing)."""
        self._cache_dirty = True

    def stop_background_flush(self):
        """Stop the background cache flushing thread and perform final flush."""
        if self._background_thread and self._background_thread.is_alive():
            logger.info("Stopping background cache flushing...")
            self._stop_background_flush.set()
            self._background_thread.join(timeout=5)
            
            # Final flush if needed
            if self._cache_dirty:
                logger.info("Performing final cache flush...")
                self._save_cache()

    @rate_limit
    def _list_files(self, folder_id: str) -> List[Dict[str, Any]]:
        """List files in a folder."""
        try:
            results = self.service.files().list(
                q=f"'{folder_id}' in parents and trashed=false",
                spaces="drive",
                fields="files(id, name, mimeType, modifiedTime, size, parents, shortcutDetails)",
                pageSize=100,
                supportsAllDrives=True,
            ).execute()
            return results.get("files", [])
        except Exception as e:
            logger.error(f"Failed to list files in {folder_id}: {e}")
            return []

    @rate_limit
    def _check_folder_protected(self, folder_id: str, folder_name: str) -> bool:
        """Check if folder contains .nomodify marker file.
        
        Args:
            folder_id: ID of folder to check
            folder_name: Name of folder for logging
            
        Returns:
            True if folder is protected, False otherwise
        """
        try:
            results = self.service.files().list(
                q=f"'{folder_id}' in parents and name='.nomodify' and trashed=false",
                spaces="drive",
                fields="files(id, name)",
                pageSize=1,
                supportsAllDrives=True,
            ).execute()
            
            files = results.get("files", [])
            if files:
                logger.info(f"Folder '{folder_name}' is protected (.nomodify found) - skipping")
                return True
            return False
        except Exception as e:
            logger.warning(f"Error checking protection for '{folder_name}': {e}")
            return False

    def _should_crawl_folder(self, folder_id: str, folder_name: str, modified_time: str) -> bool:
        """Check if folder needs to be crawled (new or modified since last crawl).
        
        Args:
            folder_id: ID of folder
            folder_name: Name of folder
            modified_time: Current modified time from API
            
        Returns:
            True if folder should be crawled, False if cached version is still valid
        """
        # Always crawl if not in the original cache
        if folder_id not in self.cached_folder_ids:
            return True
        
        # Check if it's in metadata map (should be if it was cached)
        if folder_id not in self.metadata_map:
            return True
        
        cached = self.metadata_map[folder_id]
        cached_modified = cached.get('modifiedTime')
        
        # Crawl if modified time has changed
        if cached_modified != modified_time:
            logger.debug(f"Folder '{folder_name}' modified since last crawl, re-crawling")
            return True
        
        # Skip if unchanged
        logger.debug(f"Folder '{folder_name}' unchanged, using cached data")
        self.skipped_cached_folders += 1
        return False

    @rate_limit
    def _resolve_shortcut(self, shortcut_id: str) -> Optional[str]:
        """Resolve a shortcut to its target folder ID.
        
        Args:
            shortcut_id: ID of the shortcut file
            
        Returns:
            Target folder ID if valid, None otherwise
        """
        try:
            file = self.service.files().get(
                fileId=shortcut_id,
                fields="shortcutDetails(targetId, targetMimeType)",
                supportsAllDrives=True
            ).execute()
            
            details = file.get("shortcutDetails", {})
            target_id = details.get("targetId")
            target_mime = details.get("targetMimeType")
            
            # Only follow shortcuts that point to folders
            if target_id and target_mime == "application/vnd.google-apps.folder":
                return target_id
            
            return None
        except Exception as e:
            logger.warning(f"Failed to resolve shortcut {shortcut_id}: {e}")
            return None

    def crawl(self, folder_id: str = "root", depth: int = 0, folder_name: str = "root") -> Dict[str, Any]:
        """Recursively crawl Drive structure using DFS.
        
        Args:
            folder_id: ID of folder to crawl
            depth: Current recursion depth (for display only)
            folder_name: Name of folder for logging
            
        Returns:
            Dictionary containing metadata map
        """
        # Skip if already visited to avoid loops
        if folder_id in self.visited_folders:
            logger.debug(f"Skipping already visited folder: {folder_name}")
            return self.metadata_map
        
        self.visited_folders.add(folder_id)
        logger.info(f"Crawling '{folder_name}' (depth {depth})")
        
        files = self._list_files(folder_id)
        
        for file in files:
            file_id = file["id"]
            file_name = file["name"]
            mime_type = file.get("mimeType", "")
            
            # Handle shortcuts to shared folders
            if mime_type == "application/vnd.google-apps.shortcut":
                if file_id not in self.visited_shortcuts:
                    self.visited_shortcuts.add(file_id)
                    target_id = self._resolve_shortcut(file_id)
                    
                    if target_id and target_id not in self.visited_folders:
                        logger.info(f"Following shortcut '{file_name}' to shared folder")
                        # Store shortcut metadata
                        self.metadata_map[file_id] = {
                            "name": file_name,
                            "mimeType": mime_type,
                            "parent": folder_id,
                            "parent_name": folder_name,
                            "modifiedTime": file.get("modifiedTime"),
                            "size": 0,
                            "depth": depth,
                            "target_id": target_id,
                            "is_shortcut": True,
                        }
                        self._mark_cache_dirty()  # Mark cache as dirty
                        # Crawl the shared folder that the shortcut points to
                        self.crawl(target_id, depth + 1, file_name)
                    else:
                        # Store shortcut metadata even if target is invalid
                        self.metadata_map[file_id] = {
                            "name": file_name,
                            "mimeType": mime_type,
                            "parent": folder_id,
                            "modifiedTime": file.get("modifiedTime"),
                            "size": 0,
                            "depth": depth,
                            "is_shortcut": True,
                            "is_protected": False,
                        }
                        self._mark_cache_dirty()  # Mark cache as dirty
                continue
            
            # Store metadata
            self.metadata_map[file_id] = {
                "name": file_name,
                "mimeType": mime_type,
                "parent": folder_id,
                "parent_name": folder_name,
                "modifiedTime": file.get("modifiedTime"),
                "size": file.get("size", 0),
                "depth": depth,
                "is_shortcut": False,
                "is_protected": False,
            }
            self._mark_cache_dirty()  # Mark cache as dirty after adding metadata
            
            # Recursively crawl subfolders (unless protected)
            if mime_type == "application/vnd.google-apps.folder":
                # Check for .nomodify protection marker
                is_protected = self._check_folder_protected(file_id, file_name)
                self.metadata_map[file_id]["is_protected"] = is_protected
                
                if is_protected:
                    logger.info(f"Skipping protected folder '{file_name}' and its contents")
                elif self._should_crawl_folder(file_id, file_name, file.get("modifiedTime")):
                    # Only crawl if folder is new or modified
                    self.crawl(file_id, depth + 1, file_name)
                else:
                    # Folder unchanged, mark as visited to use cached data
                    self.visited_folders.add(file_id)
            # Track samples of all files (not just target types)
            elif mime_type != "application/vnd.google-apps.shortcut":
                if folder_id not in self.file_samples:
                    self.file_samples[folder_id] = []
                if len(self.file_samples[folder_id]) < 10:
                    self.file_samples[folder_id].append({
                        "id": file_id,
                        "name": file_name,
                        "mimeType": mime_type
                    })
        
        logger.info(f"Found {len(files)} items in '{folder_name}'")
        return self.metadata_map

    def crawl_parallel(self, folder_id: str = "root") -> Dict[str, Any]:
        """Crawl Drive with multi-threading for better performance.
        
        Args:
            folder_id: Root folder ID to start crawling
            
        Returns:
            Dictionary containing metadata map
        """
        logger.info(f"Starting parallel crawl with {self.max_workers} workers")
        
        # First crawl the root level
        self.crawl(folder_id, 0, "root")
        
        # Get all folders to crawl in parallel (excluding protected folders)
        folders_to_crawl = [
            (fid, meta["name"], meta["depth"] + 1) 
            for fid, meta in self.metadata_map.items()
            if meta["mimeType"] == "application/vnd.google-apps.folder" 
            and fid not in self.visited_folders
            and not meta.get("is_protected", False)  # Skip protected folders
        ]
        
        # Crawl folders in parallel
        with ThreadPoolExecutor(max_workers=self.max_workers) as executor:
            futures = {
                executor.submit(self.crawl, fid, depth, fname): (fid, fname)
                for fid, fname, depth in folders_to_crawl
            }
            
            for future in as_completed(futures):
                fid, fname = futures[future]
                try:
                    future.result()
                    logger.debug(f"Completed crawling '{fname}'")
                except Exception as e:
                    logger.error(f"Error crawling '{fname}': {e}")
        
        logger.info(f"Parallel crawl completed: {len(self.metadata_map)} items indexed, {self.skipped_cached_folders} folders skipped (cached)")
        
        # Perform a final save to ensure all data is persisted
        # Background thread will continue to flush any future changes
        if self._cache_dirty:
            logger.info("Performing post-crawl cache save...")
            self._save_cache()
        
        return self.metadata_map

    def get_folder_structure_text(self) -> str:
        """Generate text representation of folder structure."""
        root_files = [f for f in self.metadata_map.values() if f["parent"] == "root"]
        
        def build_tree(files, parent_id, indent=0):
            tree = ""
            for file in files:
                if file["parent"] == parent_id:
                    prefix = "  " * indent
                    if file["mimeType"] == "application/vnd.google-apps.folder":
                        tree += f"{prefix}📁 {file['name']}/\n"
                        children = [f for f in self.metadata_map.values() if f["parent"] == file['mimeType']]
                        tree += build_tree(self.metadata_map.values(), file['name'], indent + 1)
                    else:
                        tree += f"{prefix}📄 {file['name']}\n"
            return tree
        
        return build_tree(self.metadata_map.values(), "root")

    def get_summary(self) -> Dict[str, Any]:
        """Get summary statistics of crawled structure."""
        total_files = len(self.metadata_map)
        folders = sum(1 for f in self.metadata_map.values() 
                     if f["mimeType"] == "application/vnd.google-apps.folder")
        protected_folders = sum(1 for f in self.metadata_map.values() 
                               if f.get("is_protected", False))
        shortcuts = sum(1 for f in self.metadata_map.values() 
                       if f.get("is_shortcut", False))
        
        # Count all actual files (not folders/shortcuts)
        all_files = sum(1 for f in self.metadata_map.values() 
                       if f["mimeType"] not in ["application/vnd.google-apps.folder", 
                                                 "application/vnd.google-apps.shortcut"])
        
        # Also count files with extractable content
        extractable_files = sum(1 for f in self.metadata_map.values() 
                               if is_target_mime_type(f["mimeType"]))
        
        max_depth = max((f["depth"] for f in self.metadata_map.values()), default=0)
        
        return {
            "total_items": total_files,
            "folders": folders,
            "protected_folders": protected_folders,
            "shortcuts": shortcuts,
            "all_files": all_files,
            "extractable_files": extractable_files,
            "max_depth": max_depth,
            "skipped_cached_folders": self.skipped_cached_folders,
            "file_samples": self.file_samples,
        }
