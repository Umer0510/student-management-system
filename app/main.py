import os, secrets, base64, hashlib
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

load_dotenv()
MONGO_URI=os.getenv("MONGODB_URI","")
DB_NAME=os.getenv("MONGODB_DB","student_biometric")
JWT_SECRET=os.getenv("JWT_SECRET","")
BIO_KEY=os.getenv("BIOMETRIC_ENCRYPTION_KEY","")
JWT_ALG="HS256"; TOKEN_MINUTES=480
STORE=os.getenv("BIOMETRIC_STORAGE","local").lower()
LOCAL_DIR=Path(os.getenv("BIOMETRIC_LOCAL_DIR","./data/biometrics"))
ph=PasswordHasher()
app=FastAPI(title="Student Biometric API",version="1.0.0")
app.mount("/static",StaticFiles(directory="app/static"),name="static")
client=None; db=None
def now(): return datetime.now(timezone.utc)
def oid(x):
    try:return ObjectId(x)
    except Exception: raise HTTPException(400,"Invalid identifier")
def public_user(u):
    return {"id":str(u["_id"]),"username":u["username"],"name":u["name"],"role":u["role"],"active":u.get("active",True),"created_at":u["created_at"].isoformat()}
@app.on_event("startup")
def startup():
    global client,db
    if not MONGO_URI or not JWT_SECRET: return
    client=MongoClient(MONGO_URI,serverSelectionTimeoutMS=8000)
    client.admin.command("ping");db=client[DB_NAME]
    db.users.create_index([("username",ASCENDING)],unique=True)
    db.students.create_index([("scope_id",ASCENDING),("student_code",ASCENDING)],unique=True)
    db.batches.create_index([("scope_id",ASCENDING),("name",ASCENDING)],unique=True)
def database():
    if db is None: raise HTTPException(503,"Database is not configured. Set MONGODB_URI and JWT_SECRET, then restart.")
    return db
class Login(BaseModel): username:str;password:str
class AccountIn(BaseModel):
    username:str=Field(min_length=3,max_length=64);name:str=Field(min_length=1,max_length=120)
    role:str;password_mode:str="set";password:Optional[str]=None
class BatchIn(BaseModel): name:str;limit:int=Field(ge=1,le=100000)
class FingerIn(BaseModel):
    finger_index:int=Field(ge=1,le=5);image_base64:str;iso_template:str;quality:int=0;nfiq:Optional[int]=None
class StudentIn(BaseModel):
    name:str;student_code:str;mobile:str="";batch_id:str;fingers:list[FingerIn]
def current_user(authorization:str=Header(default=""),d=Depends(database)):
    if not authorization.startswith("Bearer "):raise HTTPException(401,"Sign in required")
    try:
        p=jwt.decode(authorization[7:],JWT_SECRET,algorithms=[JWT_ALG]);u=d.users.find_one({"_id":ObjectId(p["sub"]),"active":True})
        if not u:raise HTTPException(401,"Account is inactive")
        return u
    except (JWTError,KeyError,ValueError):raise HTTPException(401,"Invalid or expired session")
def scope(u): return u["_id"] if u["role"]=="center" else u.get("parent_id",u["_id"])
def create_token(u):
    return jwt.encode({"sub":str(u["_id"]),"exp":now()+timedelta(minutes=TOKEN_MINUTES)},JWT_SECRET,algorithm=JWT_ALG)
def allowed_accounts(u,d):
    if u["role"]=="super_admin": q={"role":{"$in":["admin","center"]}}
    elif u["role"]=="admin": q={"parent_id":u["_id"]}
    else: raise HTTPException(403,"Not allowed")
    return list(d.users.find(q).sort("created_at",-1))
def save_bio(student_id,idx,encoded,template):
    try: image=base64.b64decode(encoded,validate=True)
    except Exception: raise HTTPException(400,f"Finger {idx}: invalid image data")
    if len(image)<100:raise HTTPException(400,f"Finger {idx}: image payload is too small")
    digest=hashlib.sha256(image).hexdigest()
    if STORE=="s3":
        bucket=os.getenv("S3_BUCKET");endpoint=os.getenv("S3_ENDPOINT")
        if not bucket:raise HTTPException(503,"S3_BUCKET is missing")
        s3=boto3.client("s3",endpoint_url=endpoint or None,aws_access_key_id=os.getenv("S3_ACCESS_KEY"),aws_secret_access_key=os.getenv("S3_SECRET_KEY"),region_name=os.getenv("S3_REGION","auto"))
        key=f"biometrics/{student_id}/finger-{idx}.bmp";s3.put_object(Bucket=bucket,Key=key,Body=image,ContentType="image/bmp")
        location={"storage":"s3","key":key}
    else:
        path=LOCAL_DIR/str(student_id);path.mkdir(parents=True,exist_ok=True);target=path/f"finger-{idx}.bmp";target.write_bytes(image)
        location={"storage":"local","path":str(target)}
    if not BIO_KEY: raise HTTPException(503,"BIOMETRIC_ENCRYPTION_KEY is required before storing fingerprint templates")
    try: encrypted_template=Fernet(BIO_KEY.encode()).encrypt(template.encode()).decode()
    except Exception: raise HTTPException(500,"Invalid BIOMETRIC_ENCRYPTION_KEY; generate a Fernet key and restart")
    return {"finger_index":idx,"image_sha256":digest,"image_location":location,"template_encrypted":encrypted_template,"quality":0}
@app.get("/")
def home():return FileResponse("app/static/index.html")
@app.get("/health")
def health():return {"ok":True,"database_connected":db is not None}
@app.post("/api/auth/login")
def login(x:Login,d=Depends(database)):
    u=d.users.find_one({"username":x.username.strip().lower()})
    if not u or not u.get("active",True):raise HTTPException(401,"Incorrect username or password")
    try:ph.verify(u["password_hash"],x.password)
    except VerifyMismatchError:raise HTTPException(401,"Incorrect username or password")
    return {"access_token":create_token(u),"token_type":"bearer"}
@app.get("/api/auth/me")
def me(u=Depends(current_user)):return public_user(u)
@app.get("/api/dashboard")
def dashboard(u=Depends(current_user),d=Depends(database)):
    sid=scope(u);q={"scope_id":sid}
    if u["role"]=="super_admin":
        return {"students":d.students.count_documents({}),"batches":d.batches.count_documents({}),"accounts":d.users.count_documents({"role":{"$in":["admin","center"]}})}
    if u["role"]=="admin":
        center_ids=[x["_id"] for x in d.users.find({"parent_id":u["_id"]},{"_id":1})]
        q={"scope_id":{"$in":[u["_id"],*center_ids]}}
        return {"students":d.students.count_documents(q),"batches":d.batches.count_documents(q),"accounts":len(center_ids)}
    return {"students":d.students.count_documents(q),"batches":d.batches.count_documents(q),"accounts":0}
@app.post("/api/accounts")
def create_account(x:AccountIn,u=Depends(current_user),d=Depends(database)):
    if u["role"] not in ("super_admin","admin"):raise HTTPException(403,"Only Super Admin or Admin can create accounts")
    if u["role"]=="super_admin" and x.role!="admin":raise HTTPException(403,"Super Admin can create Admin accounts only")
    if u["role"]=="admin" and x.role!="center":raise HTTPException(403,"Admin can create Center accounts only")
    uname=x.username.strip().lower()
    if d.users.find_one({"username":uname}):raise HTTPException(409,"Username already exists")
    temp=None
    if x.password_mode=="generate":temp=secrets.token_urlsafe(12);password=temp
    elif x.password_mode=="set" and x.password and len(x.password)>=10:password=x.password
    else:raise HTTPException(400,"Set a password of at least 10 characters or choose generate")
    doc={"username":uname,"name":x.name.strip(),"role":x.role,"password_hash":ph.hash(password),"active":True,"parent_id":u["_id"],"created_at":now(),"must_change_password":True}
    d.users.insert_one(doc)
    return {"account":public_user(doc|{"_id":doc.get("_id",ObjectId())}),"temporary_password":temp}
@app.get("/api/accounts")
def list_accounts(u=Depends(current_user),d=Depends(database)):return [public_user(x) for x in allowed_accounts(u,d)]
@app.post("/api/batches")
def create_batch(x:BatchIn,u=Depends(current_user),d=Depends(database)):
    if u["role"]=="super_admin":raise HTTPException(403,"Create batches from an Admin or Center account")
    sid=u["_id"] if u["role"]=="center" else u["_id"]
    doc={"name":x.name.strip(),"limit":x.limit,"scope_id":sid,"created_by":u["_id"],"created_at":now()}
    try:d.batches.insert_one(doc)
    except Exception:raise HTTPException(409,"Batch name already exists")
    return {"id":str(doc["_id"]),"name":doc["name"]}
@app.get("/api/batches")
def list_batches(u=Depends(current_user),d=Depends(database)):
    if u["role"]=="super_admin":return []
    rows=list(d.batches.find({"scope_id":scope(u)}))
    return [{"id":str(b["_id"]),"name":b["name"],"limit":b["limit"],"enrolled":d.students.count_documents({"batch_id":b["_id"]})} for b in rows]
@app.post("/api/students")
def create_student(x:StudentIn,u=Depends(current_user),d=Depends(database)):
    if u["role"] not in ("admin","center"):raise HTTPException(403,"Only Admin/Center can enroll students")
    if len(x.fingers)!=5 or {f.finger_index for f in x.fingers}!={1,2,3,4,5}:raise HTTPException(400,"Exactly five distinct finger captures are required")
    bid=oid(x.batch_id);batch=d.batches.find_one({"_id":bid,"scope_id":scope(u)})
    if not batch:raise HTTPException(404,"Batch not found in your account scope")
    count=d.students.count_documents({"batch_id":bid})
    if count>=batch["limit"]:raise HTTPException(409,"Batch student limit reached")
    sid=ObjectId();bio=[]
    for f in x.fingers:bio.append(save_bio(sid,f.finger_index,f.image_base64,f.iso_template))
    doc={"_id":sid,"name":x.name.strip(),"student_code":x.student_code.strip(),"mobile":x.mobile,"batch_id":bid,"batch_name":batch["name"],"scope_id":scope(u),"center_id":u["_id"] if u["role"]=="center" else None,"fingerprints":bio,"fingerprint_count":5,"created_by":u["_id"],"created_at":now()}
    try:d.students.insert_one(doc)
    except Exception:raise HTTPException(409,"Student ID already exists in this scope")
    return {"id":str(sid),"message":"Student enrolled"}
@app.get("/api/students")
def list_students(u=Depends(current_user),d=Depends(database)):
    q={} if u["role"]=="super_admin" else {"scope_id":scope(u)}
    return [{"id":str(s["_id"]),"name":s["name"],"student_code":s["student_code"],"mobile":s.get("mobile",""),"batch_name":s.get("batch_name",""),"fingerprint_count":s.get("fingerprint_count",0),"created_at":s["created_at"].isoformat()} for s in d.students.find(q).sort("created_at",-1).limit(1000)]
