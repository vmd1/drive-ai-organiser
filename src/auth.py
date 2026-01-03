"""Authentication and Google Drive API setup."""
import os
import pickle
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from src.config import get_config
from src.logger import logger

config = get_config()

# OAuth scopes - using full Drive access to read all files
# This allows the app to access all files in the user's Google Drive
# Note: Users must re-authenticate when scopes change
SCOPES = [
    "https://www.googleapis.com/auth/drive",  # Full Drive access
]


def authenticate_drive_api():
    """Authenticate and return Google Drive service."""
    creds = None

    # Load saved credentials
    if os.path.exists(config.GOOGLE_TOKEN_FILE):
        with open(config.GOOGLE_TOKEN_FILE, "rb") as token:
            creds = pickle.load(token)

    # Refresh or create new credentials
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
            logger.info("Refreshed existing credentials")
        else:
            if not os.path.exists(config.GOOGLE_CREDENTIALS_FILE):
                raise FileNotFoundError(
                    f"Please download credentials.json from Google Cloud Console "
                    f"and place it at {config.GOOGLE_CREDENTIALS_FILE}"
                )
            
            flow = InstalledAppFlow.from_client_secrets_file(
                config.GOOGLE_CREDENTIALS_FILE, SCOPES
            )
            creds = flow.run_local_server(port=0)
            logger.info("Created new credentials via OAuth flow")

        # Save credentials for next time
        with open(config.GOOGLE_TOKEN_FILE, "wb") as token:
            pickle.dump(creds, token)

    service = build("drive", "v3", credentials=creds)
    logger.info("Successfully authenticated with Google Drive API")
    return service


def authenticate_gemini():
    """Configure Gemini API."""
    import google.generativeai as genai
    
    if not config.GEMINI_API_KEY:
        raise ValueError(
            "GEMINI_API_KEY not set. Please add it to .env file"
        )
    
    genai.configure(api_key=config.GEMINI_API_KEY)
    logger.info("Successfully configured Gemini API")
    return genai


# Global instances
drive_service = None
gemini_ai = None


def get_drive_service():
    """Get or create Drive service."""
    global drive_service
    if drive_service is None:
        drive_service = authenticate_drive_api()
    return drive_service


def get_gemini():
    """Get or create Gemini instance."""
    global gemini_ai
    if gemini_ai is None:
        gemini_ai = authenticate_gemini()
    return gemini_ai


def list_available_models() -> list:
    """List all available Gemini models.
    
    Returns:
        List of available model names
    """
    try:
        genai = get_gemini()
        models = genai.list_models()
        # Filter for models that support generateContent
        available_models = [
            m.name.split('/')[-1]  # Extract model name from full path
            for m in models 
            if 'generateContent' in m.supported_generation_methods
        ]
        return sorted(available_models)
    except Exception as e:
        logger.error(f"Failed to list models: {e}")
        # Return common fallback models
        return ["gemini-1.5-pro", "gemini-1.5-flash", "gemini-pro"]
