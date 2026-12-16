# Student Biometric Management System

This first working build follows the uploaded **Bokaro Biometric Attendance System** design language (dark dashboard, left navigation, colored metric cards, student master, batch manager, search and theme toggle) and connects it to a FastAPI + MongoDB backend.

## Role hierarchy
- Super Admin: creates Admin accounts; sees system-wide student metrics and records.
- Admin: creates Center accounts; manages batches and students within their account scope.
- Center: manages its own batches and enrolls students.
- Both account-password modes are supported: creator sets an initial password, or the system generates a one-time temporary password. Every created account is marked to change its password (password-change endpoint/UI is a follow-up item in this build).

## Requirements
- Windows 10/11
- Python 3.11+
- MongoDB Atlas (or a MongoDB server)
- Mantra MFS100 driver and **MFS100 Client Service 9.x** installed and running on the PC physically connected to the scanner.

## Setup
1. Extract this folder.
2. Open PowerShell in this folder and run:
   ```powershell
   py -3.11 -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   Copy-Item .env.example .env
   ```
3. Edit `.env`: set `MONGODB_URI`, database name, and a long random `JWT_SECRET`. Never share or commit `.env`.
4. Create the first Super Admin interactively:
   ```powershell
   python scripts/bootstrap_super_admin.py
   ```
   The password is entered privately at the terminal and is stored only as an Argon2 hash.
5. Start the server:
   ```powershell
   uvicorn app.main:app --host 127.0.0.1 --port 8000
   ```
6. Open http://127.0.0.1:8000

## MFS100 capture
The project includes the uploaded `mfs100-9.0.2.6.js` SDK and its jQuery dependency. It uses the SDK's documented local HTTPS service at `https://localhost:8003/mfs100/`, not the incorrect port 11100 endpoint from the supplied HTML. Capture calls `CaptureFinger(60, 10000)` and accepts only a real service response containing both an image and ISO/ANSI template. There is deliberately **no fake fingerprint generator or synthetic fallback**.

If localhost HTTPS fails, open the Mantra service's own test page on that same PC, confirm the service and driver, and trust/install its localhost certificate as documented by the vendor. Browser mixed-content/certificate policy can block calls from a non-secure origin; for production, host the app over HTTPS and keep the scanner service on the same client PC.

## Biometric data and storage
- Student metadata and fingerprint templates/metadata are stored in MongoDB.
- Fingerprint templates are encrypted with Fernet before being stored in MongoDB (set a persistent `BIOMETRIC_ENCRYPTION_KEY`). Fingerprint bitmap files are stored in local `data/biometrics/` for development, or S3-compatible object storage when configured.
- For multi-GB production storage, configure a private S3-compatible bucket and restrict access. Do not expose biometric files through public URLs.
- This starter encrypts templates with an application-managed Fernet key; managed KMS integration, biometric retention/deletion workflows, and liveness/identity verification are not yet implemented. Treat it as a development build until those controls and a privacy/security review are completed.

## Important production notes
- Keep `.env`, database credentials, storage credentials and JWT secret out of GitHub.
- Use TLS, backups, least-privilege Atlas database users, private object storage, access logs and retention policies.
- The UI lists student fingerprint counts, not raw biometric templates.
- This initial build has role-scoped account creation and data access. Password change/reset, audit log UI, center-specific user provisioning controls, student editing/deletion, and attendance matching are planned next.
