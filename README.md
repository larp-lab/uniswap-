# UniSwap – MAJU Campus Exchange Prototype

A semester-project prototype for a student-to-student marketplace at Muhammad Ali Jinnah University.

## Included features
- MAJU email format restriction (`@maju.edu.pk`)
- Registration with full name, university ID, email and student-created password
- Six-digit email OTP verification with a five-minute expiry
- Password hashing and session-based login
- SQLite database
- Marketplace listings for sale or available to borrow
- Search and category/type filters
- Create listings with optional images
- My Listings page and owner-only delete
- Navy/blue responsive interface

## Run on Windows
1. Install Python 3.10 or newer.
2. Extract this ZIP.
3. Open the extracted `UniSwap_MAJU_Prototype` folder.
4. Click the address bar in File Explorer, type `cmd`, and press Enter.
5. Run:

   ```bat
   py -m venv venv
   venv\Scripts\activate
   pip install -r requirements.txt
   py app.py
   ```

6. Open `http://127.0.0.1:5000` in Chrome.

## OTP testing
By default, the app runs in **local demo mode**. When someone registers, the six-digit OTP is printed in the CMD/PowerShell window where `py app.py` is running. Enter that code on the verification page.

This is intentional for an offline classroom demo. It does not pretend to send email when SMTP credentials have not been configured.

## Enable actual email delivery
Configure SMTP environment variables before starting Flask. Use an SMTP provider/account you are authorised to use. Do not put credentials in source code or share them.

PowerShell example (replace values with your provider's settings):

```powershell
$env:SMTP_HOST="smtp.example.com"
$env:SMTP_PORT="587"
$env:SMTP_USERNAME="your-authorised-sender@example.com"
$env:SMTP_PASSWORD="your-app-password"
$env:SMTP_FROM="your-authorised-sender@example.com"
py app.py
```

The sender must be permitted to send mail through that SMTP service. A university email suffix check only validates the address format; this prototype does not verify student records with MAJU. The user must be able to receive the OTP at the entered mailbox.

## Important prototype limitations
- University ID is collected but not checked against an official MAJU database.
- SMTP email delivery requires authorised SMTP credentials; demo mode prints the code in the terminal.
- No password reset, admin moderation, messaging inbox, payment system or hosting is included.
- The development secret key is a placeholder. Set `UNISWAP_SECRET_KEY` to a long random secret before any deployment.
- Flask debug mode is for local development only. Do not expose this development server to the public internet.

## Database
The SQLite database `uniswap.db` is created automatically the first time `app.py` runs.
