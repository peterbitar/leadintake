# Lead Intake Processing - Phase 1

System for processing raw lead intake submissions into a clean, deduplicated data model.

## Overview

This system converts raw Google Sheet submissions into structured data:
- **RawIntake** → **Parents** → **Students** → **Subscriptions**

## Two Implementation Options

### Option 1: Google Apps Script (Runs in Google Sheets)

Files: `*.gs` (JavaScript/Apps Script)

**Setup:**
1. Open your Google Sheet
2. Go to Extensions → Apps Script
3. Create new script files and copy the contents of each `.gs` file
4. Ensure your RawIntake sheet has the required columns (see below)

**Usage:**
```javascript
processNewRawIntake();
```

### Option 2: Python with Google Sheets API (Runs locally/server)

Files: `*.py` (Python)

**Setup:**
1. Install dependencies: `pip install -r requirements.txt`
2. Follow the setup guide in `SETUP.md`
3. Configure `config.py` with your spreadsheet ID and credentials

**Usage:**
```bash
python main.py
# Or with service account:
python main.py --service-account
```

## File Structure

### Apps Script Files (Option 1)
- `util.gs` - Utility functions (phone/email normalization, UUID generation, age parsing)
- `sheet.gs` - Sheet management and schema operations
- `intake.gs` - Parent deduplication and upsert logic
- `students.gs` - Student parsing and deduplication logic
- `main.gs` - Main processing function `processNewRawIntake()`

### Python Files (Option 2)
- `util.py` - Utility functions
- `sheet.py` - Sheet management and schema operations
- `intake.py` - Parent deduplication and upsert logic
- `students.py` - Student parsing and deduplication logic
- `main.py` - Main processing script
- `sheets_api.py` - Google Sheets API client wrapper
- `config.example.py` - Configuration template
- `requirements.txt` - Python dependencies

## Usage

### Apps Script (Option 1)

**Initialize Schemas:**
```javascript
initializeSchemas(SpreadsheetApp.getActiveSpreadsheet());
```

**Process New Intake:**
```javascript
processNewRawIntake();
```

### Python API (Option 2)

**First-time setup:** See `SETUP.md` for detailed instructions

**Process New Intake:**
```bash
python main.py
```

**Note:** Both implementations are **idempotent** - safe to run multiple times without creating duplicates.

## Sheet Schemas

### RawIntake (Source)
- Form Name
- Submission Date
- First Name
- Last Name
- Email
- Number
- Student
- Age
- Program
- Language
- Postal Code
- Lead
- Notes
- Preferred
- intake_id (auto-generated)
- processing_status
- processed_at
- processing_error

### Parents
- parent_id (UUID)
- primary_phone_e164
- primary_email
- first_name
- last_name
- preferred_channel
- language
- postal_code
- status (default: new)
- created_at
- updated_at
- error

### Students
- student_id (UUID)
- parent_id
- first_name
- last_name (optional)
- age_text
- age_years
- program_interest
- created_at
- updated_at

### Subscriptions
- subscription_id (UUID)
- student_id
- type (lead_form or trial)
- status (lead or trial_booked)
- instrument_or_program
- source_form_name
- source_submission_date
- source_intake_id
- notes
- created_at
- updated_at

## Deduplication Rules

### Parents
- Match by normalized phone (E.164 format)
- Else match by normalized email
- Never create duplicate parents

### Students
- Deduplicate within same parent by normalized name
- Multiple students created from multi-age/multi-name entries

### Subscriptions
- Deduplicate by (source_intake_id + student_id)
- Safe to re-run processing without duplicates

## Student Parsing

Handles complex cases:
- **Multi-age**: "10 and 7" → creates 2 students
- **Multi-name**: "Yeshua and Ashkii" → creates 2 students
- **Age formats**: "8 ans", "3.5y", "10" → all parsed correctly
- **Missing data**: Creates placeholder names if needed

## Testing

See `docs/TESTING.md` for detailed test cases with real examples.

## Phase 1 Scope

✅ Data parsing and normalization  
✅ Parent deduplication  
✅ Student parsing (multi-age/multi-name)  
✅ Subscription creation  
✅ Idempotent processing  

❌ Messaging (WhatsApp, SMS, Email)  
❌ Twilio integration  
❌ Webhooks  
❌ Sequencing/followups  
❌ Google Contacts  

