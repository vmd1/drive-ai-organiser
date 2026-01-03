This project plan outlines the development of a **Gemini-powered Google Drive Organizer**. The system is designed to act as an intelligent agent that crawls a Drive, analyzes patterns, proposes an optimized architectural taxonomy, and executes file-level reorganization based on content analysis.

### 1. System Architecture & Core Modules

The application will be built as a modular Python service, decoupling the intelligence layer (Gemini) from the storage layer (Google Drive API).

*   **Discovery Engine:** Recursively scans the existing Drive directory tree to build a metadata map (names, nesting depth, file types).
*   **Strategy Module:** Feeds the metadata map to Gemini to generate a "Reorganization Blueprint" (new folder hierarchies and naming conventions).
*   **Analysis Worker:** Processes individual files, extracting text content or metadata to determine the file's "ideal" location and name.
*   **Execution Controller:** Safely performs `move` and `patch` operations via the Drive API, with built-in rollback logging.

### 2. Frameworks & Technologies

| Category | Technology | Purpose |
| :--- | :--- | :--- |
| **Language** | Python 3.10+ | Primary development language. |
| **LLM SDK** | `google-generativeai` | Integration with Gemini 1.5 Pro/Flash for logic and content analysis. |
| **API Client** | `google-api-python-client` | Interaction with Google Drive v3 API. |
| **Auth** | `google-auth-oauthlib` | Managing OAuth 2.0 flow and token refreshing. |
| **Content Extraction** | `PyPDF2`, `python-docx` | Local parsing of document text before sending to LLM. |
| **Data Handling** | `Pandas` | Managing the mapping between old file paths and new proposed paths. |
| **Task Queue** | `Tenacity` | Handling API rate limits with exponential backoff. |

### 3. Engineering Fundamentals

*   **OAuth 2.0 Scopes:** Using the principle of least privilege. Initially `drive.metadata.readonly` for discovery, escalating to `drive.file` for organization.
*   **Prompt Engineering:**
    *   *Few-Shot Prompting:* Providing Gemini with examples of "Messy" vs. "Organized" structures.
    *   *Structured Output:* Enforcing JSON schemas for LLM responses to ensure the Python script can parse proposed folder IDs and names.
*   **Recursive Traversal:** Implementation of Depth-First Search (DFS) to map folders without hitting API timeouts on large Drives.
*   **Idempotency:** Designing the script so it can be stopped and restarted without creating duplicate folders or losing track of progress.
*   **Rate Limit Management:** Implementing a "Token Bucket" strategy to respect Google Drive’s per-user and per-project quotas.

### 4. Logic & Workflow Detail

#### Information Gathering (Learning)
The system will generate a text-based representation of the current Drive (e.g., a Markdown tree). It will extract a sample of 5–10 filenames from each folder to identify current naming trends (e.g., `YYYY-MM-DD_Invoice_Vendor.pdf`).

#### The Strategy Blueprint
Gemini will be tasked with:
1.  Identifying redundant or deeply nested empty folders.
2.  Suggesting a standardized naming convention (e.g., kebab-case vs. PascalCase).
3.  Defining a "Global Taxonomy" (e.g., `/Finance/Invoices/2024` instead of `/Bills/NewFolder1`).

#### Content-Aware Reorganization
For each file in the target directory:
1.  **Read:** Extract the first 1000 tokens of text.
2.  **Analyze:** Gemini compares the content against the Global Taxonomy.
3.  **Execute:** If the content is an "Internet Bill" but the name is `IMG_592.pdf`, the system renames it to `2024-01-05_ISP_Invoice.pdf` and moves it to the `/Finance/Bills` folder.

### 5. Roles & Responsibilities

*   **AI Integration Lead:**
    *   Crafting and tuning system instructions for Gemini.
    *   Managing context window limits when sending large directory trees.
    *   Designing the content-summarization logic for file analysis.
*   **Cloud Operations Engineer:**
    *   Setting up the Google Cloud Project and managing API credentials.
    *   Handling the OAuth consent screen and service account permissions.
    *   Monitoring API quota usage and error logs.
*   **Core Developer:**
    *   Building the recursive crawler and file-moving logic.
    *   Implementing the "Dry Run" mode (logging proposed changes to a CSV before executing).
    *   Handling edge cases (e.g., duplicate filenames, permission errors, Google Doc shortcuts).

### 6. Safety & Integrity Protocols

*   **The "Shadow" Structure:** The system should ideally create the new structure in a "New_Organized_Drive" folder first, rather than moving original files immediately.
*   **Logging:** Every action (Rename, Move, Create) must be logged with the File ID and Timestamp to a local SQLite database or JSON file.
*   **MIME-Type Filtering:** Restricting the organizer to specific types (PDF, Docx, TXT) to avoid attempting to "read" binary files or videos.
*   **Human-in-the-Loop:** A CLI prompt or a summary report that requires user confirmation after the "Learning" stage but before the "Execution" stage.