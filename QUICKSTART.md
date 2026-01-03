# Quick Start Guide

Get up and running in 5 minutes!

## 1. Install & Setup

```bash
# Clone repository
cd drive-ai-organiser

# Run setup script
python setup.py
```

## 2. Get Google Credentials

### Option A: OAuth 2.0 (Recommended)

1. Go to [Google Cloud Console](https://console.cloud.google.com)
2. Create a new project
3. Enable **Google Drive API**
4. Go to Credentials → Create OAuth 2.0 Desktop credential
5. Download JSON and save as `credentials.json` in project root

### Option B: Service Account (Alternative)

1. In Google Cloud Console, create a Service Account
2. Create and download a JSON key
3. Save as `service_account.json`

## 3. Get Gemini API Key

1. Visit [Google AI Studio](https://aistudio.google.com/app/apikey)
2. Click "Create new API key"
3. Copy the key

## 4. Configure Environment

```bash
# Copy template
cp .env.example .env

# Edit .env and add:
GEMINI_API_KEY=your_gemini_api_key
```

## 5. Run the Tool

```bash
# Interactive mode (recommended for first time)
python -m src.main

# Or direct command
python -m src.main --mode discovery
```

## Example Workflow

```bash
# Step 1: See what would happen (dry run)
python -m src.main --dry-run

# Step 2: Review the proposed changes
cat logs/dry_run_report.csv

# Step 3: Execute if satisfied
python -m src.main --mode full
```

## What Happens

1. **Discovery** (~1-5 min)
   - Scans your entire Google Drive
   - Creates metadata map
   - Identifies file types

2. **Strategy** (~30 sec)
   - Sends structure to Gemini
   - Gets optimization recommendations
   - Generates folder taxonomy

3. **Analysis** (~5-10 min)
   - Reads first 1000 chars of each file
   - Sends content to Gemini
   - Gets ideal location recommendations

4. **Dry-Run** (~10 sec)
   - Creates CSV preview
   - Shows what would change

5. **Execution** (variable)
   - Creates folders if needed
   - Renames files
   - Moves files to ideal locations
   - Logs everything

## Understanding the Output

### Confidence Scores
- **90-100%**: Very confident (e.g., "2024_invoice_Feb.pdf" → Finance/Invoices)
- **70-89%**: Fairly confident 
- **50-69%**: Somewhat confident
- **<50%**: Skipped (too risky)

### Dry-Run Report (CSV)
```
file_id,current_name,proposed_name,current_path,proposed_path,action
...
```

Review this before executing!

### Logs
- `logs/drive_organizer.log` - Complete log of all actions
- `logs/execution_log.json` - Structured execution data
- `logs/drive_organizer.db` - Database with operation history

## Safety Features

✓ **Dry-run mode** - Preview before executing
✓ **Confirmation prompt** - Approve before changes
✓ **Low confidence skip** - Skip risky recommendations
✓ **Complete logging** - Track all changes
✓ **Rollback info** - Data to restore if needed

## Troubleshooting

### "credentials.json not found"
```bash
# Download from Google Cloud Console and place in:
# /workspaces/drive-ai-organiser/credentials.json
```

### "GEMINI_API_KEY not set"
```bash
# Check .env file has:
GEMINI_API_KEY=sk-...
```

### First run gets stuck
- Check network connection
- Verify API keys are valid
- Check Google Cloud Console for errors

### Files not moving as expected
- Check `logs/dry_run_report.csv` first
- Verify confidence scores
- Check `logs/drive_organizer.log` for errors

## Tips & Tricks

### Test on Small Set
```bash
# Modify config to only analyze first 5 files
# Edit src/main.py line 172: change max_files = 20 to max_files = 5
```

### Restore Organization
The system logs all changes. To manually undo:
1. Check `logs/execution_log.json`
2. Move files back manually
3. Use your Drive's native undo (Ctrl+Z) if immediately available

### Improve Results
1. More descriptive filenames help Gemini
2. Well-organized test folder gets better recommendations
3. Custom taxonomy in `strategy_generator.py` for your domain

## Example Use Cases

### Scenario 1: Messy Finance Folder
- Before: Bills, Invoices, Receipts, bank_statements (4 folders with mix of 2023-2024 docs)
- After: Finance/Invoices/2024, Finance/Receipts/2024, Finance/Bank_Statements (organized by type and year)

### Scenario 2: Photo Archive
- Before: random filenames, mixed folders
- After: Photos/2024-01-Travel, Photos/2024-02-Personal (organized by date and event)

### Scenario 3: Work Documents
- Before: scattered across multiple folders
- After: Projects/{ProjectName}/Docs, Projects/{ProjectName}/Presentations

## Next Steps

- Customize the taxonomy in `strategy_generator.py`
- Create organization rules in `file_analyzer.py`
- Add more file type support
- Set up scheduled runs with cron

## Getting Help

Check the detailed guide: [IMPLEMENTATION.md](IMPLEMENTATION.md)

## Important Notes

⚠️ **Always run in dry-run mode first!**
⚠️ **Review the CSV report before executing!**
⚠️ **Keep backups of important files!**
⚠️ **Test on a small subset first!**

---

Questions? Check the main README.md for complete documentation.
