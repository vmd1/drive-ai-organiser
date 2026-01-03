"""Execution Controller - Perform Drive operations."""
import sqlite3
import json
from datetime import datetime
from typing import Dict, List, Any
from src.auth import get_drive_service
from src.logger import logger
from src.config import get_config
from src.utils import rate_limit, save_execution_log

config = get_config()


class ExecutionController:
    """Manages file moves and renames on Google Drive."""

    def __init__(self):
        """Initialize the execution controller."""
        self.service = get_drive_service()
        self.db_file = config.DB_FILE
        self._init_database()

    def _init_database(self):
        """Initialize SQLite database for logging."""
        try:
            conn = sqlite3.connect(self.db_file)
            cursor = conn.cursor()
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS operations (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT,
                    file_id TEXT,
                    action TEXT,
                    old_name TEXT,
                    new_name TEXT,
                    old_parent TEXT,
                    new_parent TEXT,
                    status TEXT,
                    error TEXT
                )
            """)
            conn.commit()
            conn.close()
            logger.info("Database initialized")
        except Exception as e:
            logger.error(f"Failed to initialize database: {e}")

    def _log_operation(
        self,
        file_id: str,
        action: str,
        old_name: str,
        new_name: str,
        old_parent: str,
        new_parent: str,
        status: str,
        error: str = None
    ):
        """Log operation to database."""
        try:
            conn = sqlite3.connect(self.db_file)
            cursor = conn.cursor()
            cursor.execute("""
                INSERT INTO operations 
                (timestamp, file_id, action, old_name, new_name, old_parent, new_parent, status, error)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                datetime.now().isoformat(),
                file_id,
                action,
                old_name,
                new_name,
                old_parent,
                new_parent,
                status,
                error
            ))
            conn.commit()
            conn.close()
        except Exception as e:
            logger.error(f"Failed to log operation: {e}")

    @rate_limit
    def _get_file_info(self, file_id: str) -> Dict[str, Any]:
        """Get file information."""
        try:
            file = self.service.files().get(
                fileId=file_id,
                fields="id, name, parents, mimeType",
                supportsAllDrives=True
            ).execute()
            return file
        except Exception as e:
            logger.error(f"Failed to get file info for {file_id}: {e}")
            return None

    @rate_limit
    def _create_folder(self, folder_name: str, parent_id: str) -> str:
        """Create a folder and return its ID."""
        try:
            file_metadata = {
                "name": folder_name,
                "mimeType": "application/vnd.google-apps.folder",
                "parents": [parent_id]
            }
            folder = self.service.files().create(
                body=file_metadata,
                fields="id",
                supportsAllDrives=True
            ).execute()
            folder_id = folder.get("id")
            logger.info(f"Created folder: '{folder_name}'")
            return folder_id
        except Exception as e:
            logger.error(f"Failed to create folder '{folder_name}': {e}")
            return None

    @rate_limit
    def _rename_file(self, file_id: str, new_name: str, current_name: str) -> bool:
        """Rename a file."""
        try:
            self.service.files().update(
                fileId=file_id,
                body={"name": new_name},
                supportsAllDrives=True
            ).execute()
            logger.info(f"Renamed '{current_name}' → '{new_name}'")
            return True
        except Exception as e:
            logger.error(f"Failed to rename '{current_name}': {e}")
            return False

    @rate_limit
    def _move_file(self, file_id: str, new_parent_id: str, file_name: str, target_folder_name: str) -> bool:
        """Move file to new parent folder."""
        try:
            file = self._get_file_info(file_id)
            if not file:
                return False

            previous_parents = ",".join(file.get("parents", []))
            
            self.service.files().update(
                fileId=file_id,
                addParents=new_parent_id,
                removeParents=previous_parents,
                fields="id, parents",
                supportsAllDrives=True
            ).execute()
            logger.info(f"Moved '{file_name}' → '{target_folder_name}'")
            return True
        except Exception as e:
            logger.error(f"Failed to move '{file_name}': {e}")
            return False

    def get_or_create_folder_path(self, path: str) -> str:
        """Get or create a folder path and return the leaf folder ID.
        
        Args:
            path: Path like "/Finance/Invoices"
            
        Returns:
            Folder ID of the leaf folder
        """
        parts = [p for p in path.split("/") if p]
        current_parent = config.ROOT_FOLDER_ID
        
        for part in parts:
            # Check if folder exists
            try:
                results = self.service.files().list(
                    q=f"'{current_parent}' in parents and name='{part}' and mimeType='application/vnd.google-apps.folder' and trashed=false",
                    spaces="drive",
                    fields="files(id)",
                    pageSize=1,
                    supportsAllDrives=True,
                ).execute()
                
                files = results.get("files", [])
                if files:
                    current_parent = files[0]["id"]
                else:
                    # Create folder if it doesn't exist
                    folder_id = self._create_folder(part, current_parent)
                    if folder_id:
                        current_parent = folder_id
                    else:
                        logger.error(f"Failed to create or find folder {part}")
                        return None
            except Exception as e:
                logger.error(f"Error checking folder {part}: {e}")
                return None
        
        return current_parent

    def execute_changes(self, proposed_changes: List[Dict[str, Any]], metadata_map: Dict[str, Any]) -> Dict[str, Any]:
        """Execute all proposed changes.
        
        Args:
            proposed_changes: List of proposed file changes
            metadata_map: Full metadata map for folder lookups
            
        Returns:
            Summary of execution results
        """
        logger.info(f"Starting execution of {len(proposed_changes)} changes")
        
        results = {
            "total": len(proposed_changes),
            "successful": 0,
            "failed": 0,
            "skipped": 0,
            "errors": []
        }
        
        for change in proposed_changes:
            try:
                file_id = change.get("file_id")
                old_name = change.get("current_name")
                new_name = change.get("proposed_name")
                current_folder = change.get("current_folder", "")
                target_folder = change.get("target_folder", "KEEP")
                should_move = change.get("should_move", False)
                should_rename = change.get("should_rename", False)
                confidence = change.get("confidence", 0)
                
                if confidence < 0.5:
                    logger.warning(f"Skipping '{old_name}' - low confidence ({confidence:.0%})")
                    results["skipped"] += 1
                    continue
                
                # Skip if no changes needed
                if not should_move and not should_rename:
                    logger.debug(f"No changes needed for '{old_name}'")
                    results["skipped"] += 1
                    continue
                
                # Check if file or target folder is protected
                for fid, meta in metadata_map.items():
                    folder_name = meta.get("name", "")
                    # Check if current folder is protected
                    if folder_name == current_folder and meta.get("is_protected", False):
                        logger.warning(f"Skipping '{old_name}' - in protected folder")
                        results["skipped"] += 1
                        continue
                    # Check if target folder is protected
                    if should_move and folder_name in target_folder and meta.get("is_protected", False):
                        logger.warning(f"Skipping '{old_name}' - target folder is protected")
                        results["skipped"] += 1
                        results["errors"].append(f"Cannot move to protected folder: {target_folder}")
                        continue
                
                # Rename file if needed
                if should_rename and old_name != new_name:
                    if not self._rename_file(file_id, new_name, old_name):
                        results["failed"] += 1
                        self._log_operation(file_id, "rename", old_name, new_name, current_folder, current_folder, "failed")
                        continue
                
                # Move file if needed
                if should_move and target_folder != "KEEP":
                    # Find target folder ID from metadata
                    target_folder_id = None
                    for fid, meta in metadata_map.items():
                        if meta.get("mimeType") == "application/vnd.google-apps.folder":
                            folder_path = f"{meta.get('parent_name', 'root')}/{meta['name']}"
                            if folder_path == target_folder or meta["name"] == target_folder.split("/")[-1]:
                                target_folder_id = fid
                                break
                    
                    if not target_folder_id:
                        logger.error(f"Could not find target folder '{target_folder}' for '{old_name}'")
                        results["failed"] += 1
                        results["errors"].append(f"Target folder not found: {target_folder}")
                        continue
                    
                    if not self._move_file(file_id, target_folder_id, new_name or old_name, target_folder):
                        results["failed"] += 1
                        self._log_operation(file_id, "move", old_name, new_name or old_name, current_folder, target_folder, "failed")
                        continue
                
                results["successful"] += 1
                action = "rename+move" if (should_rename and should_move) else ("rename" if should_rename else "move")
                self._log_operation(file_id, action, old_name, new_name or old_name, current_folder, target_folder, "success")
                
            except Exception as e:
                logger.error(f"Error executing change for '{change.get('current_name')}': {e}")
                results["failed"] += 1
                results["errors"].append(str(e))
        
        logger.info(f"Execution complete: {results['successful']} successful, {results['failed']} failed, {results['skipped']} skipped")
        return results

    def get_rollback_log(self) -> List[Dict[str, Any]]:
        """Get execution log for potential rollback."""
        try:
            conn = sqlite3.connect(self.db_file)
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM operations WHERE status='success'")
            rows = cursor.fetchall()
            conn.close()
            
            logs = []
            for row in rows:
                logs.append({
                    "timestamp": row[1],
                    "file_id": row[2],
                    "action": row[3],
                    "old_name": row[4],
                    "new_name": row[5],
                    "old_parent": row[6],
                    "new_parent": row[7]
                })
            return logs
        except Exception as e:
            logger.error(f"Failed to get rollback log: {e}")
            return []
