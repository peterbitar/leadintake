# Google Sheets API Setup Guide

This guide will help you set up the Google Sheets API connection for the Lead Intake processing system.

## Prerequisites

- Python 3.7 or higher
- A Google account
- Access to the Google Sheet you want to process

## Step 1: Install Dependencies

```bash
pip install -r requirements.txt
```

## Step 2: Create Google Cloud Project and Enable API

1. Go to [Google Cloud Console](https://console.cloud.google.com/)
2. Create a new project (or select an existing one)
3. Enable the Google Sheets API:
   - Go to [API Library](https://console.cloud.google.com/apis/library)
   - Search for "Google Sheets API"
   - Click "Enable"

## Step 3: Create OAuth2 Credentials

### Option A: OAuth2 (Recommended for personal use)

1. Go to [Credentials](https://console.cloud.google.com/apis/credentials)
2. Click "Create Credentials" → "OAuth client ID"
3. If prompted, configure the OAuth consent screen:
   - Choose "External" (unless you have a Google Workspace)
   - Fill in required fields (App name, User support email)
   - Add your email to test users
   - Save
4. Back in Credentials:
   - Application type: "Desktop app"
   - Name: "Lead Intake Processor" (or any name)
   - Click "Create"
5. Download the credentials JSON file
6. Rename it to `credentials.json` and place it in the project root

### Option B: Service Account (Recommended for server/automation)

1. Go to [Credentials](https://console.cloud.google.com/apis/credentials)
2. Click "Create Credentials" → "Service account"
3. Fill in service account details
4. Click "Create and Continue"
5. Skip role assignment (or add "Editor" if needed)
6. Click "Done"
7. Click on the created service account
8. Go to "Keys" tab → "Add Key" → "Create new key"
9. Choose "JSON" format
10. Download the JSON file
11. Rename it to `service_account.json` and place it in the project root
12. **Important**: Share your Google Sheet with the service account email (found in the JSON file)

## Step 4: Get Your Spreadsheet ID

1. Open your Google Sheet
2. Look at the URL: `https://docs.google.com/spreadsheets/d/SPREADSHEET_ID/edit`
3. Copy the `SPREADSHEET_ID` part

## Step 5: Configure the Application

1. Copy `config.example.py` to `config.py`:
   ```bash
   cp config.example.py config.py
   ```

2. Edit `config.py` and set:
   ```python
   SPREADSHEET_ID = 'your_spreadsheet_id_here'
   CREDENTIALS_FILE = 'credentials.json'  # or 'service_account.json' for service account
   ```

## Step 6: Run the Application

### First Run (OAuth2)

If using OAuth2, the first run will:
1. Open a browser window
2. Ask you to sign in to Google
3. Request permissions to access your Google Sheets
4. Save a `token.json` file for future runs

```bash
python main.py
```

### Using Service Account

If using a service account, set in `config.py`:
```python
SERVICE_ACCOUNT_FILE = 'service_account.json'
```

Then modify `main.py` to use service account:
```python
client = SheetsClient(use_service_account=True)
```

## Troubleshooting

### "Credentials file not found"
- Make sure `credentials.json` or `service_account.json` is in the project root
- Check the path in `config.py`

### "Permission denied" or "The caller does not have permission"
- For service accounts: Make sure you've shared the Google Sheet with the service account email
- For OAuth2: Make sure you've granted the necessary permissions

### "Spreadsheet not found"
- Check that `SPREADSHEET_ID` in `config.py` is correct
- Make sure the sheet is accessible with your credentials

### "Module not found"
- Run `pip install -r requirements.txt` again
- Make sure you're using the correct Python environment

## Security Notes

- **Never commit** `credentials.json`, `service_account.json`, `token.json`, or `config.py` to version control
- Add them to `.gitignore`:
  ```
  credentials.json
  service_account.json
  token.json
  config.py
  ```

## Running on a Schedule

You can set up a cron job or scheduled task to run `main.py` periodically:

```bash
# Example cron job (runs every hour)
0 * * * * cd /path/to/LeadIntake && /usr/bin/python3 main.py
```

Or use a task scheduler like:
- **Linux/Mac**: cron
- **Windows**: Task Scheduler
- **Cloud**: Google Cloud Functions, AWS Lambda, etc.
