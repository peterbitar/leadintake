# Fix OAuth Access Blocked Error

You're seeing "Access blocked" because your OAuth app is in testing mode and your email isn't added as a test user.

## Quick Fix: Add Your Email as Test User

1. Go to [Google Cloud Console](https://console.cloud.google.com/)
2. Select your project
3. Go to **APIs & Services** → **OAuth consent screen**
4. Scroll down to **Test users** section
5. Click **+ ADD USERS**
6. Add your email: `thebeatbunchca@gmail.com`
7. Click **ADD**
8. Try running the script again

## Alternative: Use Service Account (No OAuth Needed)

If you want to avoid OAuth entirely, use a service account:

1. Go to [Credentials](https://console.cloud.google.com/apis/credentials)
2. Click **Create Credentials** → **Service account**
3. Fill in details and create
4. Go to **Keys** tab → **Add Key** → **Create new key** → **JSON**
5. Download and save as `service_account.json`
6. **Important**: Share your Google Sheet with the service account email (found in the JSON)
7. Update `config.py`:
   ```python
   SERVICE_ACCOUNT_FILE = 'service_account.json'
   ```
8. Run with service account flag:
   ```bash
   python3 main.py --service-account
   ```

Service accounts don't require OAuth consent and work great for automation!

