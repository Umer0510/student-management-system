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

## Google Drive biometric storage

The app stores encrypted fingerprint image files in Google Drive, with one folder per candidate. For a normal personal Google Drive folder, use OAuth with your own Google account (rather than a service account, which may not have Drive storage quota).

1. In Google Cloud Console, create/select a project and enable **Google Drive API**.
2. Configure the OAuth consent screen. If the app is in Testing mode, add your own Google account as a test user.
3. Create an OAuth Client ID with application type **Desktop app** and download its JSON file.
4. Save that file in the project root as `google-oauth-client.json`. Never commit it or send it in chat.
5. Install updated requirements and authorize Drive once:
   ```powershell
   pip install -r requirements.txt
   python scripts/authorize_google_drive.py
   ```
   A browser window opens. Sign in with the Google account that owns the target folder and approve Drive access. The script creates `google-drive-token.json`.
6. In your private local `.env`, set:
   ```env
   BIOMETRIC_STORAGE=google_drive
   GOOGLE_DRIVE_FOLDER_ID=1X32_1ALz0SnlMTfQo5yY12RJfv4tkVvc
   GOOGLE_DRIVE_TOKEN_FILE=./google-drive-token.json
   ```
7. Restart the app and enroll a test candidate with one finger. Confirm a folder named `Candidate Name_CandidateID` and an encrypted `.enc` file appear in your Drive folder.

Drive files are encrypted before upload and are not directly viewable as images in Drive. The application decrypts them only after an authenticated request. Fingerprint templates remain encrypted in MongoDB. Keep the Fernet encryption key and OAuth token file private and backed up securely. For hosted deployment, transfer the OAuth token file securely to the server and set the token path in its environment.

**Important:** Changing `BIOMETRIC_STORAGE` affects new captures only. Existing fingerprints stored locally or in S3 remain at their original locations and are not automatically copied to Drive. If a candidate's fingerprint count is nonzero but the image fails to load, the student list now displays the retrieval error instead of silently showing an empty state.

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
