"""Run tests for the Drive Organizer."""
import subprocess
import sys

if __name__ == "__main__":
    print("Running tests...\n")
    
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "tests.py", "-v"],
        capture_output=False
    )
    
    sys.exit(result.returncode)
