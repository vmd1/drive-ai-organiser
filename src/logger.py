"""Logging configuration."""
import logging
import os
from src.config import get_config

config = get_config()


def setup_logging():
    """Setup application logging."""
    os.makedirs(os.path.dirname(config.LOG_FILE), exist_ok=True)
    
    logger = logging.getLogger("drive_organizer")
    
    # Check for DEBUG_MODE environment variable
    log_level = config.LOG_LEVEL
    if os.getenv('DEBUG_MODE', '').lower() == 'true':
        log_level = 'DEBUG'
        print("🔍 DEBUG_MODE enabled - showing AI prompts and responses")
    
    logger.setLevel(getattr(logging, log_level))
    
    # File handler
    file_handler = logging.FileHandler(config.LOG_FILE)
    file_handler.setLevel(getattr(logging, log_level))
    
    # Console handler
    console_handler = logging.StreamHandler()
    console_handler.setLevel(getattr(logging, log_level))
    
    # Formatter
    formatter = logging.Formatter(
        "%(asctime)s - %(name)s - %(levelname)s - %(message)s"
    )
    file_handler.setFormatter(formatter)
    console_handler.setFormatter(formatter)
    
    logger.addHandler(file_handler)
    logger.addHandler(console_handler)
    
    return logger


logger = setup_logging()
