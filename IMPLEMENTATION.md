# Gemini-Powered Google Drive Organizer

An intelligent Python application that uses Google Gemini AI to analyze and automatically organize your Google Drive. The system crawls your Drive, analyzes file content, generates a reorganization strategy, and safely executes file moves and renames.

## Features

### Core Capabilities
- **Recursive Drive Scanning**: Crawls entire Drive structure with depth-first search (DFS)
- **AI-Powered Strategy Generation**: Uses Gemini 1.5 Pro to generate optimal folder hierarchies and naming conventions
- **Content-Aware Analysis**: Extracts and analyzes file content (PDF, DOCX, TXT) to determine ideal locations
- **Safe Execution**: Implements dry-run mode, confirmation prompts, and complete operation logging
- **Rate Limiting**: Token bucket algorithm respects Google Drive API quotas
- **Rollback Logging**: SQLite database tracks all operations for potential rollback

### Safety Features
- Dry-run mode to preview all changes before execution
- Human-in-the-loop confirmation before any modifications
- Complete audit trail in SQLite and JSON logs
- Low-confidence file protection (skips files with <50% confidence)
- MIME-type filtering to avoid processing incompatible files

## Project Structure

```
drive-ai-organiser/
├── src/
│   ├── __init__.py
│   ├── main.py                 # CLI interface and orchestration
│   ├── config.py               # Configuration management
│   ├── logger.py               # Logging setup
│   ├── auth.py                 # OAuth 2.0 and API authentication
│   ├── drive_crawler.py        # Discovery engine
│   ├── strategy_generator.py   # Strategy module with Gemini
│   ├── file_analyzer.py        # Content extraction and analysis
│   ├── execution.py            # File operations controller
│   └── utils.py                # Utilities (rate limiting, logging, etc.)
├── logs/                       # Application logs
├── data/                       # Data files and reports
├── requirements.txt            # Python dependencies
├── .env.example                # Environment variables template
├── setup.py                    # Setup script
└── README.md                   # This file
```

## Installation

### Prerequisites
- Python 3.10 or higher
- Google Account with Drive
- Google Cloud Project with Drive API enabled
- Gemini API key

### Setup Steps

1. **Clone and install dependencies**:
```bash
cd drive-ai-organiser
python setup.py
```

2. **Google Cloud Setup**:
   - Go to [Google Cloud Console](https://console.cloud.google.com)
   - Create a new project
   - Enable the Google Drive API
   - Create OAuth 2.0 Desktop Application credentials
   - Download `credentials.json` and place in project root

3. **Get Gemini API Key**:
   - Go to [Google AI Studio](https://aistudio.google.com/app/apikey)
   - Create a new API key
   - Add to `.env` file as `GEMINI_API_KEY`

4. **Configure Environment**:
```bash
cp .env.example .env
# Edit .env with your API keys and settings
```

## Usage

### Interactive Mode (Recommended)
```bash
python -m src.main
```

This launches an interactive menu where you can:
- Run the full pipeline
- Run individual stages
- Generate dry-run reports
- Execute changes

### Command Line Arguments
```bash
# Run full pipeline non-interactively
python -m src.main --mode full

# Discovery only
python -m src.main --mode discovery

# Dry-run without confirmation
python -m src.main --dry-run --skip-confirmation
```

## Workflow

### Stage 1: Discovery
Recursively scans your Google Drive and builds a metadata map containing:
- All folders and files
- File types and sizes
- Folder depth
- Sample files from each folder

**Output**: Metadata map, summary statistics

### Stage 2: Strategy Generation
Uses Gemini to analyze the current structure and propose:
- **Global Taxonomy**: Optimized folder hierarchy
- **Naming Convention**: Standardized file naming rules
- **Recommendations**: Specific improvements
- **Consolidation Candidates**: Redundant folders to merge

**Output**: JSON blueprint with reorganization strategy

### Stage 3: File Analysis
For each target file (PDF, DOCX, TXT):
- Extracts text content
- Sends to Gemini for categorization
- Receives proposed location and filename
- Confidence score for each recommendation

**Output**: Proposed changes with confidence scores

### Stage 4: Dry-Run Report
Generates CSV report of all proposed changes:
- Current filename and location
- Proposed filename and location
- Action type (move, rename, both)

**Output**: `logs/dry_run_report.csv`

### Stage 5: Execution
Performs actual changes with safety checks:
- Requires confirmation (unless skipped)
- Creates folder structure as needed
- Renames files
- Moves files to final locations
- Logs all operations

**Output**: Execution log with results

## Configuration

### Environment Variables (.env)

```env
# Google API
GOOGLE_CREDENTIALS_FILE=credentials.json
GOOGLE_TOKEN_FILE=token.json

# Gemini
GEMINI_API_KEY=your_key_here
GEMINI_MODEL=gemini-1.5-pro

# Drive
ROOT_FOLDER_ID=root
TARGET_MIME_TYPES=application/pdf,...

# Rate Limiting
RATE_LIMIT_REQUESTS_PER_MINUTE=100
TOKEN_BUCKET_CAPACITY=100

# Safety
DRY_RUN_MODE=true
CREATE_SHADOW_STRUCTURE=true
CONFIRMATION_REQUIRED=true
```

## File Support

Currently supports:
- **PDF** (`application/pdf`)
- **Word Documents** (`application/vnd.openxmlformats-officedocument.wordprocessingml.document`)
- **Text Files** (`text/plain`)

Extend `src/file_analyzer.py` to add support for more file types.

## Logging

The application logs to:
- **Console**: Real-time feedback during execution
- **File**: `logs/drive_organizer.log` for detailed records
- **Database**: `logs/drive_organizer.db` for operation history
- **JSON**: `logs/execution_log.json` for structured logs
- **CSV**: `logs/dry_run_report.csv` for proposed changes

## Error Handling

- **API Rate Limits**: Automatic exponential backoff via token bucket
- **Permission Errors**: Logged and skipped
- **File Extraction Failures**: Falls back to filename-only analysis
- **Network Issues**: Retry logic with logging

## Safety Protocols

1. **Dry-Run Mode**: Preview all changes without modifying Drive
2. **Confirmation Prompts**: Require user approval before execution
3. **Low Confidence Skip**: Files with <50% confidence are skipped
4. **Operation Logging**: Every change is logged to database
5. **Rollback Information**: Complete logs enable manual rollback if needed

## Advanced Features

### Custom Taxonomy
Modify the default taxonomy in `strategy_generator.py` to match your needs.

### Prompt Engineering
Customize Gemini prompts in `strategy_generator.py` and `file_analyzer.py` for better results.

### Rate Limiting
Adjust `RATE_LIMIT_REQUESTS_PER_MINUTE` in `.env` based on your API quota.

### Extending File Types
1. Add extraction method in `file_analyzer.py`
2. Update `TARGET_MIME_TYPES` in `.env`
3. Add condition in `extract_file_content()`

## Troubleshooting

### "GEMINI_API_KEY not set"
- Ensure `.env` file has `GEMINI_API_KEY=your_key`
- Verify API key is valid in Google AI Studio

### "credentials.json not found"
- Download from Google Cloud Console
- Place in project root directory
- Ensure file name is exactly `credentials.json`

### API Rate Limit Errors
- Reduce `RATE_LIMIT_REQUESTS_PER_MINUTE` in `.env`
- Increase `TOKEN_BUCKET_CAPACITY`
- Run analysis on smaller subsets

### PDF/DOCX Extraction Fails
- Verify file is not encrypted
- Check file size (large files may timeout)
- Check logs for specific error details

## Performance

- **Small Drive** (<1000 files): 5-10 minutes
- **Medium Drive** (1000-10000 files): 20-60 minutes
- **Large Drive** (10000+ files): Recommend running in stages

Execution time depends on:
- Number of files to analyze
- File sizes (for content extraction)
- Network latency
- Gemini API response times
- Google Drive API quotas

## Cost

- **Google Drive API**: Free tier (1M requests/day per user)
- **Gemini API**: Free tier available, then ~$0.05 per 1M input tokens
- **Estimated Cost**: Minimal (<$1) for typical organization task

## Contributing

To contribute improvements:

1. Fork the repository
2. Create a feature branch
3. Make your changes
4. Test thoroughly
5. Submit a pull request

## License

MIT License - See LICENSE file for details

## Support

For issues, questions, or suggestions:
- Check logs in `logs/` directory
- Review error messages in console output
- Consult Google Drive API documentation
- Check Gemini API rate limits

## Disclaimer

This tool makes changes to your Google Drive. While all operations are logged and the tool includes safety checks, **please**:

- Run in dry-run mode first to preview changes
- Review the CSV report before execution
- Test on a subset of files before full deployment
- Keep backups of important files
- Verify changes after execution

The authors are not responsible for any data loss or unintended modifications.

## Roadmap

Planned features:
- [ ] Duplicate file detection
- [ ] Image file support
- [ ] Video file support
- [ ] Email export to Drive organization
- [ ] Web UI dashboard
- [ ] Scheduling (cron jobs)
- [ ] Slack notifications
- [ ] Custom rule engine
- [ ] Rollback command
- [ ] Batch processing for large Drives

## Architecture Notes

### Design Decisions

1. **Modular Structure**: Each component (crawler, strategy, analyzer, executor) is independent
2. **Rate Limiting**: Token bucket prevents API quota exhaustion
3. **Dry-Run First**: All proposed changes can be reviewed before execution
4. **DFS Traversal**: Efficiently handles deeply nested folder structures
5. **Content-Aware**: Analyzes actual file content, not just names

### API Integration

- **Google Drive API v3**: File listing, moving, renaming
- **Gemini API**: Strategy generation and file content analysis
- **SQLite**: Local operation logging for audit trail

### Extensibility

The modular design allows easy extension:
- Add new file type extractors in `FileAnalyzer`
- Customize Gemini prompts for your use case
- Add new execution actions in `ExecutionController`
- Create custom strategies in `StrategyGenerator`
