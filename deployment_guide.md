# Deployment Guide: Financial Report Analyzer

This guide explains how to deploy the PDF Financial Statement Analyzer as a free web app using Hugging Face Spaces (Docker).

## Prerequisites

- A [Hugging Face account](https://huggingface.co/join).
- An [OpenRouter API Key](https://openrouter.ai/).

## Step 1: Create a Hugging Face Space

1. Go to **[Hugging Face Spaces](https://huggingface.co/spaces)**.
2. Click **"Create new Space"**.
3. **Owner**: Select your username.
4. **Space Name**: Enter a name (e.g., `financial-report-analyzer`).
5. **License**: OpenRAIL or MIT (optional).
6. **SDK**: Select **Docker** (this is crucial for Tesseract OCR support).
7. **Visibility**: Public or Private.
8. Click **"Create Space"**.

## Step 2: Configure Environment Variables

1. In your new Space, go to **Settings**.
2. Scroll down to **"Variables and secrets"**.
3. Click **"New Secret"** (Secrets are hidden from logs):
   - **Name**: `OPENROUTER_API_KEY`
   - **Value**: Your actual OpenRouter API Key (starting with `sk-or-v1-...`).
4. (Optional) You can add other configuration variables here as "Variables" (public) or "Secrets":
   - `OPENROUTER_MODEL`: e.g. `google/gemini-2.0-flash-exp:free` (defaults to auto-select free models).
   - `MAX_IMAGES`: Max pages to render (default `12`).

## Step 3: Upload Code

You can upload the files via the web interface or Git.

### Option A: Web Interface (Easiest for quick start)
1. Go to the **Files** tab of your Space.
2. Click **"Add file"** -> **"Upload files"**.
3. Drag and drop **ALL** files from your project folder:
   - `app.py`
   - `main.py`
   - `config.py`
   - `pdf_io.py`
   - `openrouter_client.py`
   - `statement_candidates.py`
   - `Dockerfile`
   - `requirements.txt`
   - `index.html`
4. Commit the changes.

### Option B: Git (Recommended for updates)
1. Clone your Space locally (command shown on the Space page):
   ```bash
   git clone https://huggingface.co/spaces/YOUR_USERNAME/YOUR_SPACE_NAME
   ```
2. Copy your project files into that folder.
3. Push to Hugging Face:
   ```bash
   git add .
   git commit -m "Initial deploy"
   git push
   ```

## Step 4: Access Your App

- After pushing, click the **App** tab.
- You will see "Building..." status. This takes 1-2 minutes to install dependencies and Tesseract.
- Once "Running", you will see your "Financial Report Analyzer" interface.
- Upload a PDF and click "Analyze"!

## Troubleshooting

- **"Runtime Error"**: Check the **Logs** tab.
- **"Tesseract not found"**: Ensure you selected **Docker** as the SDK when creating the Space, and included the `Dockerfile` provided.
- **"400 File must be a PDF"**: Ensure you uploaded a valid PDF file.
- **"OpenRouter Error"**: Check your API key secret and credit balance (though free models are used, an account is required).
