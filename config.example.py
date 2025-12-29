"""
Configuration file template
Copy this to config.py and fill in your values
"""

# Google Sheets Configuration
SPREADSHEET_ID = 'YOUR_SPREADSHEET_ID_HERE'  # Get from Google Sheets URL

# OAuth2 Credentials
# Download from: https://console.cloud.google.com/apis/credentials
# Enable Google Sheets API: https://console.cloud.google.com/apis/library/sheets.googleapis.com
CREDENTIALS_FILE = 'credentials.json'  # Path to your OAuth2 credentials JSON

# Optional: Service Account (alternative to OAuth2)
# SERVICE_ACCOUNT_FILE = 'service_account.json'  # Path to service account JSON

# Token storage (for OAuth2)
TOKEN_FILE = 'token.json'

