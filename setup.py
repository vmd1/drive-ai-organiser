#!/usr/bin/env python3
"""Setup and installation script."""
import subprocess
import sys
import os

def run_command(cmd, description):
    """Run a shell command."""
    print(f"\n{'='*60}")
    print(f"  {description}")
    print(f"{'='*60}")
    try:
        result = subprocess.run(cmd, shell=True, check=True)
        print(f"✓ {description} completed")
        return True
    except subprocess.CalledProcessError as e:
        print(f"✗ {description} failed")
        return False

def main():
    """Main setup routine."""
    print("\n" + "="*60)
    print("  Drive AI Organizer - Setup Script")
    print("="*60)
    
    # Install dependencies
    if not run_command("pip install -r requirements.txt", "Installing Python dependencies"):
        sys.exit(1)
    
    # Create necessary directories
    os.makedirs("logs", exist_ok=True)
    os.makedirs("data", exist_ok=True)
    print("✓ Created directories")
    
    # Copy .env.example to .env if not exists
    if not os.path.exists(".env"):
        subprocess.run("cp .env.example .env", shell=True)
        print("✓ Created .env file (please update with your credentials)")
    
    print("\n" + "="*60)
    print("  Setup Completed!")
    print("="*60)
    print("\nNext steps:")
    print("1. Go to Google Cloud Console and create a project")
    print("2. Enable Google Drive API")
    print("3. Create OAuth 2.0 Desktop credentials")
    print("4. Download credentials.json and place in project root")
    print("5. Get a Gemini API key from Google AI Studio")
    print("6. Update .env file with your API keys")
    print("7. Run: python -m src.main")

if __name__ == "__main__":
    main()
