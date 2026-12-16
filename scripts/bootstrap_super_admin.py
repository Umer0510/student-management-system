import os
from datetime import datetime,timezone
from pymongo import MongoClient
from argon2 import PasswordHasher
from getpass import getpass
from dotenv import load_dotenv
load_dotenv()
uri=os.environ["MONGODB_URI"];db=MongoClient(uri)[os.getenv("MONGODB_DB","student_biometric")]
username=input("Super Admin username: ").strip().lower()
password=getpass("Set Super Admin password (min 12 characters): ")
if len(password)<12:raise SystemExit("Use at least 12 characters.")
if db.users.find_one({"role":"super_admin"}):raise SystemExit("A Super Admin already exists. Refusing to create another.")
db.users.insert_one({"username":username,"name":"Super Admin","role":"super_admin","password_hash":PasswordHasher().hash(password),"active":True,"created_at":datetime.now(timezone.utc),"must_change_password":False})
print("Super Admin created. Store the password securely.")
