from pathlib import Path
from google_auth_oauthlib.flow import InstalledAppFlow

ROOT = Path(__file__).resolve().parents[1]
CLIENT_FILE = ROOT / "google-oauth-client.json"
TOKEN_FILE = ROOT / "google-drive-token.json"
SCOPES = ["https://www.googleapis.com/auth/drive"]


def main():
    if not CLIENT_FILE.is_file():
        raise SystemExit(
            "Missing google-oauth-client.json. Download an OAuth Desktop app client "
            "JSON from Google Cloud Console and place it in the project root."
        )
    flow = InstalledAppFlow.from_client_secrets_file(str(CLIENT_FILE), SCOPES)
    credentials = flow.run_local_server(
        host="localhost",
        port=0,
        access_type="offline",
        prompt="consent",
    )
    TOKEN_FILE.write_text(credentials.to_json(), encoding="utf-8")
    print("Google Drive authorization saved to:", TOKEN_FILE)
    print("Keep this token private. It is ignored by Git.")


if __name__ == "__main__":
    main()
