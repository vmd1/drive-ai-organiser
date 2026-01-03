# API Reference

Complete API documentation for the Gemini-powered Google Drive Organizer.

## Core Classes

### DiscoveryEngine

Crawls Google Drive and builds metadata map.

```python
from src.drive_crawler import DiscoveryEngine

# Initialize
engine = DiscoveryEngine()

# Crawl from root folder
metadata = engine.crawl(folder_id="root", depth=0)

# Get summary
summary = engine.get_summary()
# Returns: {
#   "total_items": int,
#   "folders": int,
#   "target_files": int,
#   "max_depth": int,
#   "file_samples": dict
# }

# Get folder structure as text
tree_text = engine.get_folder_structure_text()
```

**Methods:**
- `crawl(folder_id="root", depth=0)` → Dict - Recursively crawl Drive
- `get_summary()` → Dict - Get statistics
- `get_folder_structure_text()` → str - Get tree representation

---

### StrategyGenerator

Generates organization strategy using Gemini.

```python
from src.strategy_generator import StrategyGenerator

# Initialize
generator = StrategyGenerator()

# Generate blueprint
blueprint = generator.generate_blueprint(metadata_map, file_samples)
# Returns: {
#   "global_taxonomy": ["/Finance", "/Documents", ...],
#   "naming_convention": "YYYY-MM-DD_Type_Description",
#   "recommendations": [...],
#   "empty_folders": [...],
#   "consolidation_candidates": [...]
# }
```

**Methods:**
- `generate_blueprint(metadata_map, file_samples)` → Dict - Generate strategy
- `_parse_blueprint(response_text)` → Dict - Parse Gemini response

---

### FileAnalyzer

Extracts and analyzes file content.

```python
from src.file_analyzer import FileAnalyzer

# Initialize
analyzer = FileAnalyzer()

# Analyze a file
analysis = analyzer.analyze_file(
    file_id="abc123",
    file_name="invoice.pdf",
    mime_type="application/pdf",
    taxonomy=["/Finance/Invoices", "/Finance/Receipts"],
    naming_convention="YYYY-MM-DD_Type"
)
# Returns: {
#   "file_id": "abc123",
#   "current_name": "invoice.pdf",
#   "category": "/Finance/Invoices",
#   "proposed_name": "2024-01-15_Invoice.pdf",
#   "confidence": 0.95,
#   "reasoning": "..."
# }

# Extract file content
success, text = analyzer.extract_file_content(
    file_id="abc123",
    mime_type="application/pdf"
)
```

**Methods:**
- `analyze_file(...)` → Dict - Analyze and categorize file
- `extract_file_content(file_id, mime_type)` → Tuple[bool, str] - Extract text
- `_extract_text_from_pdf(content)` → str - PDF extraction
- `_extract_text_from_docx(content)` → str - DOCX extraction
- `_extract_text_from_txt(content)` → str - TXT extraction

---

### ExecutionController

Performs file operations on Drive.

```python
from src.execution import ExecutionController

# Initialize
controller = ExecutionController()

# Execute changes
results = controller.execute_changes(proposed_changes)
# Returns: {
#   "total": int,
#   "successful": int,
#   "failed": int,
#   "skipped": int,
#   "errors": [...]
# }

# Get or create folder path
folder_id = controller.get_or_create_folder_path("/Finance/Invoices")

# Get rollback log
logs = controller.get_rollback_log()
```

**Methods:**
- `execute_changes(proposed_changes)` → Dict - Execute all changes
- `get_or_create_folder_path(path)` → str - Get/create folder
- `_rename_file(file_id, new_name)` → bool - Rename file
- `_move_file(file_id, new_parent_id)` → bool - Move file
- `_create_folder(name, parent_id)` → str - Create folder
- `_log_operation(...)` - Log to database
- `get_rollback_log()` → List - Get operation log

---

## Utility Functions

### TokenBucket (Rate Limiting)

```python
from src.utils import TokenBucket

# Create bucket
bucket = TokenBucket(capacity=100, refill_rate=10)

# Try to consume tokens
if bucket.consume(tokens=5):
    print("Tokens consumed")

# Wait until available
bucket.wait_and_consume(tokens=5)
```

**Methods:**
- `consume(tokens=1)` → bool - Try to consume tokens
- `wait_and_consume(tokens=1)` - Wait and consume

---

### Report Generation

```python
from src.utils import (
    generate_dry_run_report,
    save_execution_log,
    is_target_mime_type,
    chunk_text
)

# Generate dry-run CSV report
proposed_changes = [
    {
        "file_id": "abc123",
        "current_name": "invoice.pdf",
        "proposed_name": "2024-01-15_Invoice.pdf",
        "current_path": "/",
        "proposed_path": "/Finance/Invoices",
        "action": "move_and_rename"
    }
]
generate_dry_run_report(proposed_changes, "report.csv")

# Save execution log
save_execution_log("abc123", "move", {"details": "..."})

# Check MIME type
if is_target_mime_type("application/pdf"):
    print("PDF is target type")

# Chunk text to max length
short_text = chunk_text(long_text, max_length=1000)
```

**Functions:**
- `generate_dry_run_report(changes, output_file)` → None
- `save_execution_log(file_id, action, details)` → None
- `is_target_mime_type(mime_type)` → bool
- `chunk_text(text, max_length)` → str
- `format_file_tree(files)` → str
- `rate_limit(func)` - Decorator

---

## Configuration

### Config Class

```python
from src.config import get_config, DevelopmentConfig, ProductionConfig

# Get environment-based config
config = get_config()

# Or use specific config
from src.config import DevelopmentConfig
dev_config = DevelopmentConfig()

# Access properties
api_key = config.GEMINI_API_KEY
rate_limit = config.RATE_LIMIT_REQUESTS_PER_MINUTE
root_folder = config.ROOT_FOLDER_ID
mime_types = config.TARGET_MIME_TYPES
```

**Properties:**
- `GOOGLE_CREDENTIALS_FILE` - str
- `GOOGLE_TOKEN_FILE` - str
- `GEMINI_API_KEY` - str
- `GEMINI_MODEL` - str
- `ROOT_FOLDER_ID` - str
- `TARGET_MIME_TYPES` - list[str]
- `LOG_LEVEL` - str
- `LOG_FILE` - str
- `RATE_LIMIT_REQUESTS_PER_MINUTE` - int
- `TOKEN_BUCKET_CAPACITY` - int
- `DRY_RUN_MODE` - bool
- `CREATE_SHADOW_STRUCTURE` - bool
- `MAX_FILE_SAMPLE_SIZE` - int
- `CONFIRMATION_REQUIRED` - bool
- `DB_FILE` - str

---

## Authentication

### Auth Functions

```python
from src.auth import (
    get_drive_service,
    get_gemini,
    authenticate_drive_api,
    authenticate_gemini
)

# Get services (lazy initialized)
drive = get_drive_service()
gemini = get_gemini()

# Or explicitly authenticate
drive = authenticate_drive_api()
gemini = authenticate_gemini()
```

**Functions:**
- `get_drive_service()` → googleapiclient.discovery.Resource
- `get_gemini()` → google.generativeai
- `authenticate_drive_api()` → Resource
- `authenticate_gemini()` → Module

---

## CLI Interface

### DriveOrganizerCLI Class

```python
from src.main import DriveOrganizerCLI

# Initialize
cli = DriveOrganizerCLI()

# Run interactive mode
cli.run_interactive()

# Or run stages individually
if cli.stage_discovery():
    if cli.stage_strategy():
        cli.stage_analysis()
        cli.stage_dry_run()
        cli.stage_execution()

# Run full pipeline
cli.run_full_pipeline()
```

**Methods:**
- `stage_discovery()` → bool - Run discovery
- `stage_strategy()` → bool - Run strategy generation
- `stage_analysis()` → bool - Run file analysis
- `stage_dry_run()` → bool - Generate dry-run report
- `stage_execution()` → bool - Execute changes
- `run_full_pipeline()` → None - Run all stages
- `run_interactive()` → None - Interactive menu

---

## Data Structures

### Metadata Map Entry

```python
{
    "name": str,
    "mimeType": str,
    "parent": str,
    "modifiedTime": str,
    "size": int,
    "depth": int
}
```

### File Analysis Result

```python
{
    "file_id": str,
    "current_name": str,
    "category": str,
    "proposed_name": str,
    "confidence": float,  # 0-1
    "reasoning": str
}
```

### Reorganization Blueprint

```python
{
    "global_taxonomy": list[str],
    "naming_convention": str,
    "recommendations": list[str],
    "empty_folders": list[str],
    "consolidation_candidates": list[list[str]]
}
```

### Execution Results

```python
{
    "total": int,
    "successful": int,
    "failed": int,
    "skipped": int,
    "errors": list[str]
}
```

---

## Logging

### Logger Usage

```python
from src.logger import logger

logger.info("Information message")
logger.warning("Warning message")
logger.error("Error message")
logger.debug("Debug message")
```

**Log Outputs:**
- Console: Real-time feedback
- File: `logs/drive_organizer.log`
- Database: `logs/drive_organizer.db`
- JSON: `logs/execution_log.json`

---

## Error Handling

All methods include error handling:

```python
try:
    result = engine.crawl()
except Exception as e:
    logger.error(f"Crawl failed: {e}")
    # Graceful fallback
```

**Common Exceptions:**
- `FileNotFoundError` - Missing credentials file
- `ValueError` - Missing API key
- `Exception` - API errors, permission issues

---

## Rate Limiting

Rate limiting is automatic via decorator:

```python
from src.utils import rate_limit

@rate_limit
def my_api_call():
    # This function is rate limited
    pass
```

Configuration:
- `RATE_LIMIT_REQUESTS_PER_MINUTE` - Requests per minute
- `TOKEN_BUCKET_CAPACITY` - Max tokens

---

## Example: Complete Workflow

```python
from src.drive_crawler import DiscoveryEngine
from src.strategy_generator import StrategyGenerator
from src.file_analyzer import FileAnalyzer
from src.execution import ExecutionController

# Step 1: Discovery
discovery = DiscoveryEngine()
metadata = discovery.crawl()
summary = discovery.get_summary()

# Step 2: Strategy
strategy = StrategyGenerator()
blueprint = strategy.generate_blueprint(metadata, summary['file_samples'])

# Step 3: Analysis
analyzer = FileAnalyzer()
proposed_changes = []
for file_id, meta in list(metadata.items())[:20]:
    if is_target_mime_type(meta['mimeType']):
        analysis = analyzer.analyze_file(
            file_id, meta['name'], meta['mimeType'],
            blueprint['global_taxonomy'],
            blueprint['naming_convention']
        )
        proposed_changes.append(analysis)

# Step 4: Dry-run
from src.utils import generate_dry_run_report
generate_dry_run_report(proposed_changes, "report.csv")

# Step 5: Execute
executor = ExecutionController()
results = executor.execute_changes(proposed_changes)
```

---

## Performance Tips

1. **Rate Limiting**: Adjust based on API quotas
2. **Batch Processing**: Process files in batches
3. **Caching**: Reuse service instances
4. **Sampling**: Analyze sample files first
5. **Async**: Could add async support for I/O

---

## Testing

```python
from tests import *

# Run all tests
python -m pytest tests.py -v

# Or use Makefile
make test
```

---

## Command Line Usage

```bash
# Interactive mode
python -m src.main

# Full pipeline (dry-run)
python -m src.main --mode full --dry-run

# Discovery only
python -m src.main --mode discovery

# With arguments
python -m src.main --skip-confirmation
```

---

## Environment Variables

See `.env.example` for complete list. Key variables:

```bash
GEMINI_API_KEY=your_key
GOOGLE_CREDENTIALS_FILE=credentials.json
DRY_RUN_MODE=true
CONFIRMATION_REQUIRED=true
```

---

## Database Schema

### Operations Table

```sql
CREATE TABLE operations (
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
```

---

*Complete API Reference for Drive AI Organizer*
*For questions, see IMPLEMENTATION.md*
