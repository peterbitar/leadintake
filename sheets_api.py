"""
Google Sheets API client wrapper
"""

import os
import time
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google.oauth2 import service_account
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
import config

# If modifying these scopes, delete the file token.json.
SCOPES = ['https://www.googleapis.com/auth/spreadsheets']


class SheetsClient:
    """Wrapper for Google Sheets API operations"""
    
    def __init__(self, spreadsheet_id=None, use_service_account=False):
        """
        Initialize the Sheets API client
        
        Args:
            spreadsheet_id: The ID of the spreadsheet (from URL)
            use_service_account: If True, use service account auth instead of OAuth2
        """
        self.spreadsheet_id = spreadsheet_id or config.SPREADSHEET_ID
        self.service = None
        self.last_request_time = 0
        self.min_request_interval = 0.1  # Minimum 100ms between requests (10 req/sec max)
        self._authenticate(use_service_account)
    
    def _rate_limit(self):
        """Ensure we don't exceed rate limits"""
        current_time = time.time()
        time_since_last = current_time - self.last_request_time
        if time_since_last < self.min_request_interval:
            time.sleep(self.min_request_interval - time_since_last)
        self.last_request_time = time.time()
    
    def _retry_request(self, func, max_retries=3, backoff_factor=2):
        """Retry a request with exponential backoff on rate limit errors"""
        for attempt in range(max_retries):
            try:
                self._rate_limit()
                return func()
            except HttpError as error:
                if error.resp.status == 429:  # Rate limit
                    if attempt < max_retries - 1:
                        wait_time = backoff_factor ** attempt
                        print(f"Rate limit hit, waiting {wait_time} seconds...")
                        time.sleep(wait_time)
                        continue
                raise
        return None
    
    def _authenticate(self, use_service_account=False):
        """Authenticate and build the service"""
        creds = None
        
        if use_service_account:
            # Use service account
            if hasattr(config, 'SERVICE_ACCOUNT_FILE') and config.SERVICE_ACCOUNT_FILE:
                creds = service_account.Credentials.from_service_account_file(
                    config.SERVICE_ACCOUNT_FILE, scopes=SCOPES
                )
            else:
                raise ValueError("SERVICE_ACCOUNT_FILE not configured")
        else:
            # Use OAuth2
            token_path = getattr(config, 'TOKEN_FILE', 'token.json')
            creds_path = getattr(config, 'CREDENTIALS_FILE', 'credentials.json')
            
            # Load existing token
            if os.path.exists(token_path):
                creds = Credentials.from_authorized_user_file(token_path, SCOPES)
            
            # If no valid credentials, get new ones
            if not creds or not creds.valid:
                if creds and creds.expired and creds.refresh_token:
                    creds.refresh(Request())
                else:
                    if not os.path.exists(creds_path):
                        raise FileNotFoundError(
                            f"Credentials file not found: {creds_path}\n"
                            "Download from: https://console.cloud.google.com/apis/credentials"
                        )
                    flow = InstalledAppFlow.from_client_secrets_file(creds_path, SCOPES)
                    creds = flow.run_local_server(port=0)
                
                # Save credentials for next run
                with open(token_path, 'w') as token:
                    token.write(creds.to_json())
        
        self.service = build('sheets', 'v4', credentials=creds)
    
    def get_sheet_id_by_name(self, sheet_name):
        """Get sheet ID by name"""
        try:
            spreadsheet = self.service.spreadsheets().get(
                spreadsheetId=self.spreadsheet_id
            ).execute()
            
            for sheet in spreadsheet.get('sheets', []):
                if sheet['properties']['title'] == sheet_name:
                    return sheet['properties']['sheetId']
            return None
        except HttpError as error:
            print(f"Error getting sheet: {error}")
            return None
    
    def get_or_create_sheet(self, sheet_name):
        """Get or create a sheet by name, return sheet ID"""
        sheet_id = self.get_sheet_id_by_name(sheet_name)
        
        if sheet_id is None:
            # Create the sheet
            try:
                request_body = {
                    'requests': [{
                        'addSheet': {
                            'properties': {
                                'title': sheet_name
                            }
                        }
                    }]
                }
                response = self.service.spreadsheets().batchUpdate(
                    spreadsheetId=self.spreadsheet_id,
                    body=request_body
                ).execute()
                sheet_id = response['replies'][0]['addSheet']['properties']['sheetId']
            except HttpError as error:
                print(f"Error creating sheet: {error}")
                return None
        
        return sheet_id
    
    def read_range(self, sheet_name, range_name):
        """
        Read data from a range
        
        Args:
            sheet_name: Name of the sheet
            range_name: A1 notation range (e.g., 'A1:Z100' or 'A:Z')
        
        Returns:
            List of rows (each row is a list of values)
        """
        def _read():
            range_full = f"{sheet_name}!{range_name}"
            result = self.service.spreadsheets().values().get(
                spreadsheetId=self.spreadsheet_id,
                range=range_full
            ).execute()
            return result.get('values', [])
        
        try:
            return self._retry_request(_read) or []
        except HttpError as error:
            print(f"Error reading range: {error}")
            return []
    
    def write_range(self, sheet_name, range_name, values):
        """
        Write data to a range
        
        Args:
            sheet_name: Name of the sheet
            range_name: A1 notation range (e.g., 'A1:Z100')
            values: List of rows (each row is a list of values)
        """
        def _write():
            range_full = f"{sheet_name}!{range_name}"
            body = {'values': values}
            result = self.service.spreadsheets().values().update(
                spreadsheetId=self.spreadsheet_id,
                range=range_full,
                valueInputOption='USER_ENTERED',
                body=body
            ).execute()
            return result
        
        try:
            return self._retry_request(_write)
        except HttpError as error:
            print(f"Error writing range: {error}")
            raise
    
    def append_rows(self, sheet_name, values):
        """
        Append rows to the end of a sheet
        
        Args:
            sheet_name: Name of the sheet
            values: List of rows (each row is a list of values)
        """
        if not values:
            return
        
        def _append():
            range_full = f"{sheet_name}!A:Z"
            body = {'values': values}
            result = self.service.spreadsheets().values().append(
                spreadsheetId=self.spreadsheet_id,
                range=range_full,
                valueInputOption='USER_ENTERED',
                insertDataOption='INSERT_ROWS',
                body=body
            ).execute()
            return result
        
        try:
            return self._retry_request(_append)
        except HttpError as error:
            print(f"Error appending rows: {error}")
            raise
    
    def update_cell(self, sheet_name, row, col, value):
        """
        Update a single cell
        
        Args:
            sheet_name: Name of the sheet
            row: Row number (1-based)
            col: Column number (1-based, A=1, B=2, etc.)
            value: Value to set
        """
        # Convert column number to letter
        col_letter = self._col_number_to_letter(col)
        range_name = f"{col_letter}{row}"
        self.write_range(sheet_name, range_name, [[value]])
    
    def _col_number_to_letter(self, col_num):
        """Convert column number (1-based) to letter (A, B, ..., Z, AA, ...)"""
        result = ""
        while col_num > 0:
            col_num -= 1
            result = chr(65 + (col_num % 26)) + result
            col_num //= 26
        return result
    
    def get_all_data(self, sheet_name):
        """Get all data from a sheet"""
        return self.read_range(sheet_name, 'A:ZZ')
    
    def get_headers(self, sheet_name):
        """Get header row from a sheet"""
        data = self.get_all_data(sheet_name)
        if not data:
            return []
        return [str(h).strip() for h in data[0]]
    
    def get_data_rows(self, sheet_name):
        """Get all data rows (excluding header)"""
        data = self.get_all_data(sheet_name)
        if len(data) <= 1:
            return []
        return data[1:]

