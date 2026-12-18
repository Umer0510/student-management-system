import os
import secrets
import base64
import hashlib
import io
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, HTTPException, Depends, Header
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from pymongo import MongoClient, ASCENDING
from bson import ObjectId
from jose import jwt, JWTError
from cryptography.fernet import Fernet
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from dotenv import load_dotenv
import boto3
from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseUpload

load_dotenv()
MONGO_URI = os.getenv("MONGODB_URI", "")
DB_NAME = os.getenv("MONGODB_DB", "student_biometric")
JWT_SECRET = os.getenv("JWT_SECRET", "")
BIO_KEY = os.getenv("BIOMETRIC_ENCRYPTION_KEY", "")
JWT_ALG = "HS256"
TOKEN_MINUTES = 480
STORE = os.getenv("BIOMETRIC_STORAGE", "local").lower()
LOCAL_DIR = Path(os.getenv("BIOMETRIC_LOCAL_DIR", "./data/biometrics"))
DRIVE_FOLDER_ID = os.getenv("GOOGLE_DRIVE_FOLDER_ID", "").strip()
DRIVE_TOKEN_FILE = os.getenv("GOOGLE_DRIVE_TOKEN_FILE", "./google-drive-token.json").strip()
_drive_service = None
ph = PasswordHasher()

app = FastAPI(title="Student Management System API", version="1.1.0")
app.mount("/static", StaticFiles(directory="app/static"), name="static")
client = None
db = None


def now():
    return datetime.now(timezone.utc)


def proper_name(value):
    return " ".join(part[:1].upper() + part[1:] for part in value.strip().split())


def oid(value):
    try:
        return ObjectId(value)
    except Exception:
        raise HTTPException(400, "Invalid identifier")


def public_user(user):
    return {
        "id": str(user["_id"]),
        "username": user["username"],
        "name": proper_name(user.get("name", "")),
        "role": user["role"],
        "active": user.get("active", True),
        "created_at": user["created_at"].isoformat(),
    }


@app.on_event("startup")
def startup():
    global client, db
    if not MONGO_URI or not JWT_SECRET:
        return
    client = MongoClient(MONGO_URI, serverSelectionTimeoutMS=8000)
    client.admin.command("ping")
    db = client[DB_NAME]
    db.users.create_index([("username", ASCENDING)], unique=True)
    db.students.create_index(
        [("scope_id", ASCENDING), ("student_code", ASCENDING)], unique=True
    )
    db.batches.create_index(
        [("scope_id", ASCENDING), ("name", ASCENDING)], unique=True
    )


def database():
    if db is None:
        raise HTTPException(
            503, "Database is not configured. Set MONGODB_URI and JWT_SECRET, then restart."
        )
    return db


class Login(BaseModel):
    username: str
    password: str


class AccountIn(BaseModel):
    username: str = Field(min_length=3, max_length=64)
    name: str = Field(min_length=1, max_length=120)
    role: str
    password_mode: str = "set"
    password: Optional[str] = None
    max_centers: Optional[int] = Field(default=None, ge=1, le=10000)


class AdminLimitsIn(BaseModel):
    max_batches_per_center: int = Field(ge=1, le=10000)
    max_candidates_per_batch: int = Field(default=35, ge=35, le=100000)


class BatchIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)


class FingerIn(BaseModel):
    finger_index: int = Field(ge=1, le=5)
    image_base64: str
    iso_template: str
    quality: int = Field(default=0, ge=0, le=100)
    nfiq: Optional[int] = None


class StudentIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    student_code: str = Field(min_length=1, max_length=80)
    mobile: str = ""
    batch_id: str
    fingers: list[FingerIn] = Field(default_factory=list)


def current_user(authorization: str = Header(default=""), d=Depends(database)):
    if not authorization.startswith("Bearer "):
        raise HTTPException(401, "Sign in required")
    try:
        payload = jwt.decode(
            authorization[7:], JWT_SECRET, algorithms=[JWT_ALG]
        )
        user = d.users.find_one(
            {"_id": ObjectId(payload["sub"]), "active": True}
        )
        if not user:
            raise HTTPException(401, "Account is inactive")
        return user
    except (JWTError, KeyError, ValueError):
        raise HTTPException(401, "Invalid or expired session")


def account_scope_query(user, d):
    if user["role"] == "super_admin":
        return {}
    if user["role"] == "admin":
        center_ids = [
            row["_id"]
            for row in d.users.find(
                {"parent_id": user["_id"], "role": "center"},
                {"_id": 1},
            )
        ]
        return {"scope_id": {"$in": [user["_id"], *center_ids]}}
    return {"scope_id": user["_id"]}


def create_token(user):
    return jwt.encode(
        {
            "sub": str(user["_id"]),
            "exp": now() + timedelta(minutes=TOKEN_MINUTES),
        },
        JWT_SECRET,
        algorithm=JWT_ALG,
    )


def allowed_accounts(user, d):
    if user["role"] == "super_admin":
        query = {"role": "admin"}
    elif user["role"] == "admin":
        query = {"parent_id": user["_id"], "role": "center"}
    else:
        raise HTTPException(403, "Not allowed")
    return list(d.users.find(query).sort("created_at", -1))


def drive_service():
    global _drive_service
    if _drive_service is not None:
        return _drive_service
    if not DRIVE_FOLDER_ID or not Path(DRIVE_TOKEN_FILE).is_file():
        raise HTTPException(503, "Google Drive is not authorized. Run scripts/authorize_google_drive.py and set GOOGLE_DRIVE_FOLDER_ID.")
    try:
        credentials = Credentials.from_authorized_user_file(
            DRIVE_TOKEN_FILE, scopes=["https://www.googleapis.com/auth/drive"]
        )
        if credentials.expired and credentials.refresh_token:
            credentials.refresh(Request())
            Path(DRIVE_TOKEN_FILE).write_text(credentials.to_json(), encoding="utf-8")
        if not credentials.valid:
            raise RuntimeError("Google Drive token is expired or invalid. Run the authorization script again.")
        _drive_service = build("drive", "v3", credentials=credentials, cache_discovery=False)
        _drive_service.files().get(fileId=DRIVE_FOLDER_ID, fields="id,mimeType").execute()
        return _drive_service
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(503, "Google Drive connection failed. Check service-account access and folder sharing: " + str(exc))


def drive_candidate_folder(student_name, student_code):
    service = drive_service()
    safe_name = "".join(ch if ch.isalnum() or ch in " -_" else "_" for ch in student_name).strip()
    folder_name = (safe_name + "_" + student_code.strip()).strip("_")[:150]
    escaped_name = folder_name.replace("\\", "\\\\").replace("'", "\\'")
    query = (f"name = '{escaped_name}' and '{DRIVE_FOLDER_ID}' in parents "
             "and mimeType = 'application/vnd.google-apps.folder' and trashed = false")
    found = service.files().list(q=query, pageSize=10, fields="files(id,name)").execute().get("files", [])
    if found:
        return found[0]["id"]
    created = service.files().create(
        body={"name": folder_name, "mimeType": "application/vnd.google-apps.folder", "parents": [DRIVE_FOLDER_ID]},
        fields="id",
    ).execute()
    return created["id"]


def drive_upload(encrypted_data, student_name, student_code, finger_index):
    service = drive_service()
    folder_id = drive_candidate_folder(student_name, student_code)
    filename = f"Finger_{finger_index:02d}.enc"
    media = MediaIoBaseUpload(io.BytesIO(encrypted_data), mimetype="application/octet-stream", resumable=True)
    query = f"name = '{filename}' and '{folder_id}' in parents and trashed = false"
    old = service.files().list(q=query, pageSize=5, fields="files(id)").execute().get("files", [])
    for item in old:
        service.files().delete(fileId=item["id"]).execute()
    created = service.files().create(
        body={"name": filename, "parents": [folder_id]}, media_body=media, fields="id,name"
    ).execute()
    return {"storage": "google_drive", "file_id": created["id"], "folder_id": folder_id, "encrypted": True}


def save_bio(student_id, student_name, student_code, finger):
    if not BIO_KEY:
        raise HTTPException(
            503,
            "BIOMETRIC_ENCRYPTION_KEY is required before storing fingerprint data.",
        )
    try:
        image = base64.b64decode(finger.image_base64, validate=True)
    except Exception:
        raise HTTPException(
            400, f"Finger {finger.finger_index}: invalid image data"
        )
    if len(image) < 100:
        raise HTTPException(
            400, f"Finger {finger.finger_index}: image payload is too small"
        )
    try:
        cipher = Fernet(BIO_KEY.encode())
        encrypted_template = cipher.encrypt(finger.iso_template.encode()).decode()
        encrypted_image = cipher.encrypt(image)
    except Exception:
        raise HTTPException(
            500,
            "Invalid BIOMETRIC_ENCRYPTION_KEY; generate a Fernet key and restart.",
        )

    digest = hashlib.sha256(image).hexdigest()
    if STORE == "google_drive":
        location = drive_upload(encrypted_image, student_name, student_code, finger.finger_index)
    elif STORE == "s3":
        bucket = os.getenv("S3_BUCKET")
        endpoint = os.getenv("S3_ENDPOINT")
        if not bucket:
            raise HTTPException(503, "S3_BUCKET is missing")
        s3 = boto3.client(
            "s3",
            endpoint_url=endpoint or None,
            aws_access_key_id=os.getenv("S3_ACCESS_KEY"),
            aws_secret_access_key=os.getenv("S3_SECRET_KEY"),
            region_name=os.getenv("S3_REGION", "auto"),
        )
        key = f"biometrics/{student_id}/finger-{finger.finger_index}.bin"
        s3.put_object(
            Bucket=bucket,
            Key=key,
            Body=encrypted_image,
            ContentType="application/octet-stream",
            ServerSideEncryption="AES256",
        )
        location = {"storage": "s3", "key": key, "encrypted": True}
    elif STORE == "local":
        folder = LOCAL_DIR / str(student_id)
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / f"finger-{finger.finger_index}.enc"
        target.write_bytes(encrypted_image)
        location = {"storage": "local", "path": str(target), "encrypted": True}
    else:
        raise HTTPException(503, "Unsupported BIOMETRIC_STORAGE. Use google_drive, s3, or local.")

    return {
        "finger_index": finger.finger_index,
        "image_sha256": digest,
        "image_location": location,
        "template_encrypted": encrypted_template,
        "quality": finger.quality,
        "nfiq": finger.nfiq,
    }


@app.get("/")
def home():
    return FileResponse("app/static/index.html")


@app.get("/health")
def health():
    return {"ok": True, "database_connected": db is not None}


@app.post("/api/auth/login")
def login(payload: Login, d=Depends(database)):
    user = d.users.find_one({"username": payload.username.strip().lower()})
    if not user or not user.get("active", True):
        raise HTTPException(401, "Incorrect username or password")
    try:
        ph.verify(user["password_hash"], payload.password)
    except VerifyMismatchError:
        raise HTTPException(401, "Incorrect username or password")
    return {"access_token": create_token(user), "token_type": "bearer"}


@app.get("/api/auth/me")
def me(user=Depends(current_user)):
    return public_user(user)


@app.get("/api/dashboard")
def dashboard(user=Depends(current_user), d=Depends(database)):
    if user["role"] == "super_admin":
        return {
            "students": d.students.count_documents({}),
            "batches": d.batches.count_documents({}),
            "accounts": d.users.count_documents({"role": {"$in": ["admin", "center"]}}),
        }
    query = account_scope_query(user, d)
    if user["role"] == "admin":
        center_count = d.users.count_documents(
            {"parent_id": user["_id"], "role": "center"}
        )
        return {
            "students": d.students.count_documents(query),
            "batches": d.batches.count_documents(query),
            "accounts": center_count,
        }
    return {
        "students": d.students.count_documents(query),
        "batches": d.batches.count_documents(query),
        "accounts": 0,
    }


@app.get("/api/limits")
def get_limits(user=Depends(current_user), d=Depends(database)):
    if user["role"] == "super_admin":
        return {"role": "super_admin"}
    if user["role"] == "admin":
        return {
            "role": "admin",
            "max_centers": user.get("max_centers", 0),
            "centers_created": d.users.count_documents(
                {"parent_id": user["_id"], "role": "center"}
            ),
            "max_batches_per_center": user.get("max_batches_per_center", 0),
            "max_candidates_per_batch": user.get("max_candidates_per_batch", 35),
        }
    admin = d.users.find_one({"_id": user.get("parent_id"), "role": "admin"})
    if not admin:
        raise HTTPException(403, "Your parent Admin account is unavailable")
    return {
        "role": "center",
        "max_batches_per_center": admin.get("max_batches_per_center", 0),
        "max_candidates_per_batch": admin.get("max_candidates_per_batch", 35),
        "batches_created": d.batches.count_documents({"scope_id": user["_id"]}),
    }


@app.patch("/api/admin/limits")
def set_admin_limits(payload: AdminLimitsIn, user=Depends(current_user), d=Depends(database)):
    if user["role"] != "admin":
        raise HTTPException(403, "Only Admin can set Center batch limits")
    d.users.update_one(
        {"_id": user["_id"]},
        {
            "$set": {
                "max_batches_per_center": payload.max_batches_per_center,
                "max_candidates_per_batch": payload.max_candidates_per_batch,
                "limits_updated_at": now(),
            }
        },
    )
    return {
        "max_batches_per_center": payload.max_batches_per_center,
        "max_candidates_per_batch": payload.max_candidates_per_batch,
    }


@app.post("/api/accounts")
def create_account(payload: AccountIn, user=Depends(current_user), d=Depends(database)):
    if user["role"] not in ("super_admin", "admin"):
        raise HTTPException(403, "Only Super Admin or Admin can create accounts")
    if user["role"] == "super_admin" and payload.role != "admin":
        raise HTTPException(403, "Super Admin can create Admin accounts only")
    if user["role"] == "admin" and payload.role != "center":
        raise HTTPException(403, "Admin can create Center accounts only")

    username = payload.username.strip().lower()
    if d.users.find_one({"username": username}):
        raise HTTPException(409, "Username already exists")

    temporary_password = None
    if payload.password_mode == "generate":
        temporary_password = secrets.token_urlsafe(14)
        password = temporary_password
    elif payload.password_mode == "set" and payload.password and len(payload.password) >= 12:
        password = payload.password
    else:
        raise HTTPException(
            400, "Set a password of at least 12 characters or choose generate"
        )

    if user["role"] == "super_admin":
        if payload.max_centers is None:
            raise HTTPException(
                400, "Super Admin must set the maximum number of Centers for this Admin"
            )
        parent_id = user["_id"]
        extra = {"max_centers": payload.max_centers}
    else:
        allowed = user.get("max_centers", 0)
        current = d.users.count_documents(
            {"parent_id": user["_id"], "role": "center"}
        )
        if current >= allowed:
            raise HTTPException(
                409, f"Center quota reached ({current}/{allowed}). Contact Super Admin."
            )
        parent_id = user["_id"]
        extra = {}

    doc = {
        "_id": ObjectId(),
        "username": username,
        "name": proper_name(payload.name),
        "role": payload.role,
        "password_hash": ph.hash(password),
        "active": True,
        "parent_id": parent_id,
        "created_at": now(),
        "must_change_password": True,
        **extra,
    }
    d.users.insert_one(doc)
    return {
        "account": public_user(doc),
        "temporary_password": temporary_password,
        "max_centers": doc.get("max_centers"),
    }


@app.get("/api/accounts")
def list_accounts(user=Depends(current_user), d=Depends(database)):
    return [public_user(row) for row in allowed_accounts(user, d)]


@app.post("/api/batches")
def create_batch(payload: BatchIn, user=Depends(current_user), d=Depends(database)):
    if user["role"] != "center":
        raise HTTPException(403, "Only Center accounts can create batches")
    admin = d.users.find_one({"_id": user.get("parent_id"), "role": "admin"})
    if not admin:
        raise HTTPException(403, "Your parent Admin account is unavailable")
    max_batches = admin.get("max_batches_per_center", 0)
    if max_batches < 1:
        raise HTTPException(
            403, "Your Admin must configure the batch limits before you can create batches"
        )
    existing = d.batches.count_documents({"scope_id": user["_id"]})
    if existing >= max_batches:
        raise HTTPException(
            409, f"Batch quota reached ({existing}/{max_batches}). Contact your Admin."
        )
    candidate_limit = admin.get("max_candidates_per_batch", 35)
    batch = {
        "name": payload.name.strip(),
        "limit": candidate_limit,
        "scope_id": user["_id"],
        "admin_id": admin["_id"],
        "created_by": user["_id"],
        "created_at": now(),
    }
    try:
        d.batches.insert_one(batch)
    except Exception:
        raise HTTPException(409, "A batch with this name already exists")
    return {
        "id": str(batch["_id"]),
        "name": batch["name"],
        "limit": candidate_limit,
    }


@app.get("/api/batches")
def list_batches(user=Depends(current_user), d=Depends(database)):
    query = account_scope_query(user, d)
    rows = list(d.batches.find(query).sort("created_at", -1))
    return [
        {
            "id": str(batch["_id"]),
            "name": batch["name"],
            "limit": batch["limit"],
            "enrolled": d.students.count_documents({"batch_id": batch["_id"]}),
        }
        for batch in rows
    ]


@app.post("/api/students")
def create_student(payload: StudentIn, user=Depends(current_user), d=Depends(database)):
    if user["role"] != "center":
        raise HTTPException(403, "Only Center accounts can enroll students")
    finger_indices = [finger.finger_index for finger in payload.fingers]
    if not finger_indices:
        raise HTTPException(400, "Capture at least one finger before saving the student")
    if len(finger_indices) != len(set(finger_indices)):
        raise HTTPException(400, "Duplicate finger numbers were submitted")

    batch_id = oid(payload.batch_id)
    batch = d.batches.find_one({"_id": batch_id, "scope_id": user["_id"]})
    if not batch:
        raise HTTPException(404, "Batch not found in your Center account")
    enrolled = d.students.count_documents({"batch_id": batch_id})
    if enrolled >= batch["limit"]:
        raise HTTPException(409, "Batch student limit reached")

    student_id = ObjectId()
    biometrics = [save_bio(student_id, payload.name, payload.student_code, finger) for finger in payload.fingers]
    student = {
        "_id": student_id,
        "name": proper_name(payload.name),
        "student_code": payload.student_code.strip(),
        "mobile": payload.mobile.strip(),
        "batch_id": batch_id,
        "batch_name": batch["name"],
        "scope_id": user["_id"],
        "center_id": user["_id"],
        "admin_id": user["parent_id"],
        "fingerprints": biometrics,
        "fingerprint_count": len(biometrics),
        "created_by": user["_id"],
        "created_at": now(),
    }
    try:
        d.students.insert_one(student)
    except Exception:
        raise HTTPException(409, "Student ID already exists in this Center")
    return {"id": str(student_id), "message": "Student enrolled"}


@app.get("/api/students")
def list_students(user=Depends(current_user), d=Depends(database)):
    query = account_scope_query(user, d)
    return [
        {
            "id": str(student["_id"]),
            "name": student["name"],
            "student_code": student["student_code"],
            "mobile": student.get("mobile", ""),
            "batch_name": student.get("batch_name", ""),
            "fingerprint_count": len(student.get("fingerprints", [])),
            "finger_indices": sorted(
                item.get("finger_index") for item in student.get("fingerprints", [])
                if item.get("finger_index") in (1, 2, 3, 4, 5)
            ),
            "created_at": student["created_at"].isoformat(),
        }
        for student in d.students.find(query).sort("created_at", -1).limit(1000)
    ]


def read_biometric_image(fingerprint):
    location = fingerprint.get("image_location", {})
    if location.get("storage") == "google_drive":
        try:
            encrypted = drive_service().files().get_media(fileId=location["file_id"]).execute()
        except Exception as exc:
            raise HTTPException(404, "Fingerprint file is missing or inaccessible in Google Drive: " + str(exc))
    elif location.get("storage") == "s3":
        bucket = os.getenv("S3_BUCKET")
        if not bucket:
            raise HTTPException(503, "S3_BUCKET is not configured")
        s3 = boto3.client(
            "s3",
            endpoint_url=os.getenv("S3_ENDPOINT") or None,
            aws_access_key_id=os.getenv("S3_ACCESS_KEY"),
            aws_secret_access_key=os.getenv("S3_SECRET_KEY"),
            region_name=os.getenv("S3_REGION", "auto"),
        )
        encrypted = s3.get_object(Bucket=bucket, Key=location["key"])["Body"].read()
    else:
        path = Path(location.get("path", "")).resolve()
        root = LOCAL_DIR.resolve()
        if root not in path.parents or not path.is_file():
            raise HTTPException(404, "Fingerprint image file is unavailable")
        encrypted = path.read_bytes()
    try:
        return Fernet(BIO_KEY.encode()).decrypt(encrypted)
    except Exception:
        raise HTTPException(500, "Could not decrypt fingerprint image")


def biometric_image_type(data):
    if data.startswith(bytes([137, 80, 78, 71, 13, 10, 26, 10])):
        return "image/png", "png"
    if data.startswith(bytes([255, 216, 255])):
        return "image/jpeg", "jpg"
    if data.startswith(b"BM"):
        return "image/bmp", "bmp"
    return "application/octet-stream", "bin"


@app.get("/api/students/{student_id}/fingerprints")
def get_student_fingerprints(student_id: str, user=Depends(current_user), d=Depends(database)):
    student = d.students.find_one({"_id": oid(student_id), **account_scope_query(user, d)})
    if not student:
        raise HTTPException(404, "Student not found")
    result = []
    for item in sorted(student.get("fingerprints", []), key=lambda x: x.get("finger_index", 0)):
        raw = read_biometric_image(item)
        media_type, extension = biometric_image_type(raw)
        result.append({
            "finger_index": item["finger_index"],
            "image_base64": base64.b64encode(raw).decode("ascii"),
            "media_type": media_type,
            "extension": extension,
            "quality": item.get("quality", 0),
            "nfiq": item.get("nfiq"),
        })
    return {"student_id": student_id, "fingerprints": result}


@app.post("/api/students/{student_id}/fingers")
def add_missing_finger(student_id: str, payload: FingerIn, user=Depends(current_user), d=Depends(database)):
    if user["role"] != "center":
        raise HTTPException(403, "Only Center accounts can add missing fingerprints")
    student = d.students.find_one({"_id": oid(student_id), "scope_id": user["_id"]})
    if not student:
        raise HTTPException(404, "Student not found in your Center account")
    existing = student.get("fingerprints", [])
    if any(item.get("finger_index") == payload.finger_index for item in existing):
        raise HTTPException(409, "This finger is already captured")
    saved = save_bio(student["_id"], student["name"], student["student_code"], payload)
    count = len(existing) + 1
    d.students.update_one(
        {"_id": student["_id"], "scope_id": user["_id"]},
        {"$push": {"fingerprints": saved}, "$set": {
            "fingerprint_count": count, "fingerprints_updated_at": now()
        }},
    )
    return {"message": "Missing fingerprint added successfully", "fingerprint_count": count}
