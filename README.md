# Drive Organiser

A desktop app that renames and files your Google Drive using a model running on your own computer.

- **MLX** on Apple Silicon Macs: the app sets up MLX and downloads the model itself.
- **Any OpenAI-compatible endpoint** on macOS, Windows or Linux: Ollama, LM Studio, vLLM or a hosted API.

## Using it

1. **Drive** – sign in with Google, or try the demo Drive (made-up files).
2. **Model** – choose MLX or an endpoint.
3. **Folders** – let the model suggest a folder structure, then edit it. Tick folders to leave alone.
4. **Review** – edit or untick proposals, then Apply. Undo reverses the last apply.

### Google sign-in (one-time)

In [Google Cloud Console](https://console.cloud.google.com/): create a project, enable the Google Drive API, set up the OAuth consent screen and add yourself as a test user, create an OAuth client ID of type **Desktop app**, and download its JSON. Choose that file in the app. While the consent screen is in "Testing", Google expires the sign-in after 7 days and you will be asked to sign in again.

### MLX

Needs Python 3.10 or newer (`brew install python@3.13`). The first run installs `mlx-lm` into the app's data folder and downloads the model from Hugging Face. The default, `mlx-community/Qwen3.5-4B-4bit`, is about 3 GB.

## Safety

- Nothing changes until you press Apply and confirm.
- Files are renamed and moved, never deleted. Undo may bin an empty folder that Apply created.
- Folders containing a file called `.nomodify`, and their subfolders, are never touched.
- Only files you own in My Drive are considered. Shortcuts and shared drives are skipped.
- A file changed since the scan is skipped.
- Google tokens and API keys are encrypted with the operating system's keychain.
- File names and the first 2,000 characters of each readable file go to the model. You are asked before they are sent to any server that is not on your computer.

Small models make mistakes. Read the proposals before applying them.

## Development

```bash
npm install
```

```bash
npm run dev
```

```bash
npm test
```

`MLX_E2E=1 npm test` also runs the whole flow with a real MLX model on the demo Drive.
`npm run dist` builds an installer for the current platform into `release/`.

Code layout: `src/core` holds all the logic and does not depend on Electron; `src/main`, `src/preload` and `src/renderer` are the app around it.
