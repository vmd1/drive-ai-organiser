"""Utility functions for rate limiting, logging, and data processing."""
import csv
import json
import time
from datetime import datetime
from collections import deque
from typing import Dict, List, Any
from src.config import get_config
from src.logger import logger

config = get_config()


class TokenBucket:
    """Token bucket implementation for rate limiting."""

    def __init__(self, capacity: int, refill_rate: float = 1.0):
        """Initialize token bucket.
        
        Args:
            capacity: Maximum tokens
            refill_rate: Tokens added per second
        """
        self.capacity = capacity
        self.tokens = capacity
        self.refill_rate = refill_rate
        self.last_refill = time.time()

    def consume(self, tokens: int = 1) -> bool:
        """Try to consume tokens.
        
        Args:
            tokens: Number of tokens to consume
            
        Returns:
            True if tokens were consumed, False otherwise
        """
        self._refill()
        
        if self.tokens >= tokens:
            self.tokens -= tokens
            return True
        return False

    def wait_and_consume(self, tokens: int = 1):
        """Wait until tokens are available and consume them."""
        while not self.consume(tokens):
            time.sleep(0.1)

    def _refill(self):
        """Refill tokens based on time elapsed."""
        now = time.time()
        elapsed = now - self.last_refill
        self.tokens = min(
            self.capacity,
            self.tokens + elapsed * self.refill_rate
        )
        self.last_refill = now


# Global rate limiter
rate_limiter = TokenBucket(
    capacity=config.TOKEN_BUCKET_CAPACITY,
    refill_rate=config.RATE_LIMIT_REQUESTS_PER_MINUTE / 60
)


def rate_limit(func):
    """Decorator for rate limiting."""
    def wrapper(*args, **kwargs):
        rate_limiter.wait_and_consume()
        try:
            return func(*args, **kwargs)
        except Exception as e:
            # Let exceptions propagate but log them
            logger.debug(f"Exception in {func.__name__}: {type(e).__name__}")
            raise
    return wrapper


def is_target_mime_type(mime_type: str) -> bool:
    """Check if MIME type is in target list."""
    return mime_type in config.TARGET_MIME_TYPES


def generate_dry_run_report(proposed_changes: List[Dict[str, Any]], output_file: str):
    """Generate CSV report of proposed changes."""
    if not proposed_changes:
        logger.warning("No proposed changes to report")
        return
    
    try:
        with open(output_file, "w", newline="") as csvfile:
            fieldnames = ["file_id", "current_name", "proposed_name", "current_path", 
                         "proposed_path", "action", "timestamp"]
            writer = csv.DictWriter(csvfile, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(proposed_changes)
        logger.info(f"Dry-run report generated: {output_file}")
    except Exception as e:
        logger.error(f"Failed to generate dry-run report: {e}")


def save_execution_log(file_id: str, action: str, details: Dict[str, Any]):
    """Save execution log to JSON file."""
    log_file = "logs/execution_log.json"
    logs = []
    
    # Load existing logs
    try:
        with open(log_file, "r") as f:
            logs = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        logs = []
    
    # Add new log
    logs.append({
        "timestamp": datetime.now().isoformat(),
        "file_id": file_id,
        "action": action,
        "details": details
    })
    
    # Save logs
    try:
        with open(log_file, "w") as f:
            json.dump(logs, f, indent=2)
    except Exception as e:
        logger.error(f"Failed to save execution log: {e}")


def format_file_tree(files: List[Dict[str, Any]], folder_id: str = "root", indent: int = 0) -> str:
    """Format file tree for Gemini analysis."""
    tree_str = ""
    
    for file in files:
        prefix = "  " * indent
        if file.get("mimeType") == "application/vnd.google-apps.folder":
            tree_str += f"{prefix}📁 {file.get('name')}/\n"
        else:
            tree_str += f"{prefix}📄 {file.get('name')}\n"
    
    return tree_str


def chunk_text(text: str, max_length: int = 1000) -> str:
    """Chunk text to max length."""
    if len(text) <= max_length:
        return text
    return text[:max_length] + "...[truncated]"
