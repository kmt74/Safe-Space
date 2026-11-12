import hashlib
import hmac
import secrets
import time
from fastapi import Depends, HTTPException, Request
from .db import get_db
from .models import LoginSession, User

def password_hash(password):
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac('sha256',password.encode(),salt.encode(),260000).hex()
    return salt+':'+digest

def verify_password(password, encoded):
    salt, digest = encoded.split(':')
    return hmac.compare_digest(digest, hashlib.pbkdf2_hmac('sha256',password.encode(),salt.encode(),260000).hex())

def token_hash(token): return hashlib.sha256(token.encode()).hexdigest()

def current_user(request: Request, db=Depends(get_db)):
    session = db.get(LoginSession,token_hash(request.cookies.get('ss_session','')))
    if not session or session.expires < time.time(): raise HTTPException(401,'Vui lòng đăng nhập.')
    return db.get(User,session.user_id)

def moderator(user=Depends(current_user)):
    if user.role not in ('moderator','admin'): raise HTTPException(403,'Chỉ moderator hoặc admin được truy cập.')
    return user

def admin(user=Depends(current_user)):
    if user.role != 'admin': raise HTTPException(403,'Chỉ admin được truy cập.')
    return user

def current_user_optional(request: Request, db=Depends(get_db)):
    tok = request.cookies.get('ss_session')
    if not tok: return None
    session = db.get(LoginSession, token_hash(tok))
    if not session or session.expires < time.time(): return None
    return db.get(User, session.user_id)
