# STUDENT MANAGEMENT SYSTEM

A FastAPI + MongoDB Atlas student management application with role-based account administration and Mantra MFS100 fingerprint capture integration.

## Role hierarchy and limits

- **Super Admin** creates Admin accounts only and assigns each Admin a maximum Center quota.
- **Admin** creates Center accounts only, within the quota assigned by Super Admin.
- **Admin** configures the maximum number of batches each Center may create and the candidate limit for each new batch. Candidate limit defaults to 35; Admin may increase it.
- **Center** creates its own batches within the Admin-assigned batch quota and enrolls students. A Center cannot set or increase its own limits.
- Admin dashboards and student/batch lists include data belonging to their own Centers. Centers see only their own records.
- Account creation supports creator-set passwords or generated temporary passwords. Set passwords must be at least 12 characters.

These rules are enforced by the API, not only by hiding UI controls.

## Requirements

- Windows 10/11
- Python 3.11+
- MongoDB Atlas (or MongoDB server)
- Mantra MFS100 driver and MFS100 Client Service 9.x installed and running on the PC connected to the scanner.

## Setup

1. Open PowerShell in the project folder.
2. Create and activate a virtual environment:
   ```powershell
   py -3.11 -m venv .venv
   Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
   .\.venv\Scripts\Activate.ps1
   ```
3. Install dependencies and create the environment file:
   ```powershell
   python -m pip install --upgrade pip
   pip install -r requirements.txt
   Copy-Item .env.example .env
   ```
4. Edit `.env` locally. Set `MONGODB_URI`, `MONGODB_DB`, `JWT_SECRET`, and `BIOMETRIC_ENCRYPTION_KEY`. Generate keys with:
   ```powershell
   python -c "import secrets; print(secrets.token_urlsafe(64))"
   python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
   ```
   Keep the Fernet key safe and backed up. If it is lost, encrypted biometric images/templates cannot be decrypted. Never commit or share `.env`.
5. Create the first Super Admin:
   ```powershell
   python scripts/bootstrap_super_admin.py
   ```
   Enter the username and password at the terminal prompt. The password is stored as an Argon2 hash.
6. Start the server:
   ```powershell
   uvicorn app.main:app --host 127.0.0.1 --port 8000
   ```
7. Open http://127.0.0.1:8000

## Google Drive biometric storage through Google Apps Script

The application sends encrypted fingerprint images to a Google Apps Script Web App. Apps Script writes and reads files in your Google Drive folder. The Python server does not need a Google OAuth client JSON file or a local Google Drive token.

1. Open [Google Apps Script](https://script.google.com/) and create a new project.
2. Replace the editor contents with `google-apps-script/Code.gs` from this repository.
3. Open **Project Settings → Script Properties** and add:
   - `DRIVE_ROOT_FOLDER_ID` = `1X32_1ALz0SnlMTfQo5yY12RJfv4tkVvc`
   - `API_SECRET` = a long random secret. Generate one in PowerShell: `[Convert]::ToBase64String([Security.Cryptography.RandomNumberGenerator]::GetBytes(48))`.
4. Select **Deploy → New deployment → Web app**. Set **Execute as: Me** and **Who has access: Anyone**. Deploy and copy the URL ending in `/exec`.
5. In your private project `.env`, set:
   ```env
   BIOMETRIC_STORAGE=google_drive
   GOOGLE_APPS_SCRIPT_URL=https://script.google.com/macros/s/YOUR_DEPLOYMENT_ID/exec
   GOOGLE_APPS_SCRIPT_SECRET=the-same-secret-saved-in-script-properties
   ```
6. Install requirements and restart FastAPI:
   ```powershell
   pip install -r requirements.txt
   uvicorn app.main:app --host 127.0.0.1 --port 8000
   ```
7. Enroll a test candidate. Apps Script creates a folder named `Candidate Name_CandidateID` under the configured Drive root and saves encrypted files such as `Finger_01.enc`. Open the candidate fingerprint view in the app to test retrieval.

The Apps Script Web App executes as the Google account that deployed it. Do not make the Drive folder public. Keep the deployment URL and API secret private. The secret is an application-level shared secret, not a replacement for HTTPS or user authentication. Redeploy a new version after changing Apps Script code.

Existing fingerprints stored locally or through the previous direct-OAuth integration are not automatically migrated. Keep the old OAuth token file until existing records have been tested or migrated. The application stores encrypted image files; they are not directly viewable as normal pictures in Drive.


## MFS100

The included SDK calls the local Mantra service at `https://localhost:8003/mfs100/`. The SDK wraps its JSON response in a `data` property; the app now unwraps that response before checking capture fields. The app expects the service's capture JSON to contain an error code, a fingerprint bitmap (for example `BitmapData` or `IsoImage`), and an ISO/ANSI template (for example `IsoTemplate` or `AnsiTemplate`).

If the scanner test fails:
1. Confirm the MFS100 driver and Client Service are installed and running.
2. On the same Windows PC, open `https://localhost:8003/mfs100/info` in a browser and check whether the local service responds. A browser certificate warning or connection refusal must be resolved locally.
3. Refresh the application and use **Test Scanner Connection**.
4. Test an actual finger capture. If the service responds but its field names differ, share the response JSON with all personal/biometric values removed so the field mapping can be adjusted. Never share actual fingerprint images/templates.

The code change fixes the verified SDK response-envelope bug, but the scanner must still be tested on the actual Windows machine; this repository update cannot verify local driver, service, certificate, or hardware status.

## Biometric data security

- New fingerprint bitmap files are encrypted with Fernet before local or S3-compatible storage. Templates are also encrypted before MongoDB storage.
- For S3-compatible storage, use a private bucket and restricted credentials. The app additionally requests server-side AES256 encryption where supported.
- Keep the encryption key private and backed up. Do not expose biometric files using public URLs.
- **Existing biometric files created by an earlier version are not automatically encrypted or migrated by this update.** If any already exist, restrict access to the old storage folder/bucket and plan a controlled migration before relying on this version.
- This is still a development build. Production use requires a security/privacy review, access audit trails, tested backup/restore, retention and deletion workflows, key rotation/recovery planning, secure HTTPS hosting, and applicable legal/privacy compliance.

## GitHub and secrets

Never commit `.env`, MongoDB credentials, encryption keys, student data, fingerprint images/templates, certificates, or backups. If any secret was ever committed, rotate it; deleting it in a later commit does not remove it from Git history.
