"""Configuration management for the Drive Organizer."""
import os
from dotenv import load_dotenv

load_dotenv()


class Config:
    """Base configuration."""

    # Google API
    GOOGLE_CREDENTIALS_FILE = os.getenv("GOOGLE_CREDENTIALS_FILE", "credentials.json")
    GOOGLE_TOKEN_FILE = os.getenv("GOOGLE_TOKEN_FILE", "token.json")
    
    # Gemini
    GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
    GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-1.5-pro")
    _selected_model = None  # Can be set at runtime
    
    # Drive
    ROOT_FOLDER_ID = os.getenv("ROOT_FOLDER_ID", "root")
    TARGET_MIME_TYPES = os.getenv(
        "TARGET_MIME_TYPES",
        "application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document,text/plain"
    ).split(",")
    
    # Logging
    LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")
    LOG_FILE = os.getenv("LOG_FILE", "logs/drive_organizer.log")
    
    # Rate Limiting
    RATE_LIMIT_REQUESTS_PER_MINUTE = int(os.getenv("RATE_LIMIT_REQUESTS_PER_MINUTE", "100"))
    TOKEN_BUCKET_CAPACITY = int(os.getenv("TOKEN_BUCKET_CAPACITY", "100"))
    
    # Safety Settings
    DRY_RUN_MODE = os.getenv("DRY_RUN_MODE", "true").lower() == "true"
    CREATE_SHADOW_STRUCTURE = os.getenv("CREATE_SHADOW_STRUCTURE", "true").lower() == "true"
    MAX_FILE_SAMPLE_SIZE = int(os.getenv("MAX_FILE_SAMPLE_SIZE", "1000"))
    CONFIRMATION_REQUIRED = os.getenv("CONFIRMATION_REQUIRED", "true").lower() == "true"
    
    # Database
    DB_FILE = "logs/drive_organizer.db"
    
    @classmethod
    def set_model(cls, model: str):
        """Set the Gemini model to use."""
        cls._selected_model = model
    
    @classmethod
    def get_model(cls) -> str:
        """Get the selected or default Gemini model."""
        if cls._selected_model:
            return cls._selected_model
        return cls.GEMINI_MODEL


class DevelopmentConfig(Config):
    """Development configuration."""
    DEBUG = True
    DRY_RUN_MODE = True


class ProductionConfig(Config):
    """Production configuration."""
    DEBUG = False
    DRY_RUN_MODE = False


def get_config():
    """Get config based on environment."""
    env = os.getenv("ENVIRONMENT", "development")
    if env == "production":
        return ProductionConfig()
    return DevelopmentConfig()
