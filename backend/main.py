from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
import httpx
import psycopg
from psycopg.rows import tuple_row
import json
import hashlib
import base64
import hmac
import secrets
import time
import os
import re
from datetime import datetime, timezone
from fastapi import Depends, Header
from pathlib import Path
import joblib
import pandas as pd

app = FastAPI(
    title="IdeaArena AI",
    description="AI-powered business idea evaluation platform",
    version="1.2.0"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://localhost:5174",
        "http://127.0.0.1:5173",
        "http://127.0.0.1:5174",
        "https://idea-arena-ai.vercel.app"
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

class IdeaRequest(BaseModel):
    title: str = Field(min_length=2, max_length=120)
    founded_year: int = Field(ge=1900, le=2026)
    funding_rounds: int = Field(ge=0, le=100)
    funding_total_usd: float = Field(ge=0, le=1_000_000_000_000)
    seed: float = Field(ge=0, le=1_000_000_000_000)
    venture: float = Field(ge=0, le=1_000_000_000_000)
    angel: float = Field(ge=0, le=1_000_000_000_000)
    grant: float = Field(ge=0, le=1_000_000_000_000)
    market: str = Field(min_length=1, max_length=120)
    category_list: str = Field(min_length=1, max_length=300)
    country_code: str = Field(default="IND", min_length=2, max_length=3)

ML_MODEL = None
ML_MODEL_PATH = Path(os.getenv(
    "ML_MODEL_PATH",
    str(Path(__file__).parent / "models" / "startup_status_model.joblib")
))

def load_ml_model():
    global ML_MODEL
    if not ML_MODEL_PATH.is_file():
        raise RuntimeError(f"Trained ML model file not found: {ML_MODEL_PATH}")
    ML_MODEL = joblib.load(ML_MODEL_PATH)
    print(f"IdeaArena ML model loaded: {ML_MODEL_PATH.name}")

# Fixed rubric: criterion scores are 0-5; Python calculates the final score.
RUBRIC = [
    {"key": "problem_clarity", "label": "Problem clarity", "weight": 15},
    {"key": "market_opportunity", "label": "Market opportunity", "weight": 20},
    {"key": "customer_value", "label": "Customer value", "weight": 15},
    {"key": "technical_feasibility", "label": "Technical feasibility", "weight": 15},
    {"key": "business_model", "label": "Business model", "weight": 15},
    {"key": "differentiation", "label": "Competition and differentiation", "weight": 10},
    {"key": "scalability", "label": "Scalability", "weight": 10},
]
DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
if not DATABASE_URL:
    raise RuntimeError("DATABASE_URL is required. Set it in your environment before starting IdeaArena.")


# ---------------------------------------------------------------------------
# Authentication and role-based access
# Uses only Python's standard library for password hashing and signed tokens.
# Public registration can create USER accounts only. Admins are bootstrapped
# separately from environment variables and cannot be created via signup.
# ---------------------------------------------------------------------------
TOKEN_TTL_SECONDS = 60 * 60 * 12
PASSWORD_ITERATIONS = 310_000


class RegisterRequest(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    email: str = Field(min_length=5, max_length=254)
    password: str = Field(min_length=8, max_length=128)


class LoginRequest(BaseModel):
    email: str = Field(min_length=5, max_length=254)
    password: str = Field(min_length=1, max_length=128)


class PasswordResetRequest(BaseModel):
    email: str = Field(min_length=5, max_length=254)


class PasswordResetVerifyRequest(BaseModel):
    email: str = Field(min_length=5, max_length=254)
    otp: str = Field(pattern=r"^\d{4}$")


class PasswordResetCompleteRequest(BaseModel):
    email: str = Field(min_length=5, max_length=254)
    reset_token: str = Field(min_length=20, max_length=200)
    new_password: str = Field(min_length=8, max_length=128)


def _db():
    # tuple_row preserves the existing row[index] access pattern.
    return psycopg.connect(DATABASE_URL, row_factory=tuple_row)


def _normalise_email(email: str) -> str:
    return email.strip().lower()


def _password_hash(password: str, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt, PASSWORD_ITERATIONS
    )
    return f"pbkdf2_sha256${PASSWORD_ITERATIONS}${base64.urlsafe_b64encode(salt).decode()}${base64.urlsafe_b64encode(digest).decode()}"


def _verify_password(password: str, stored: str) -> bool:
    try:
        algorithm, iterations, salt_text, digest_text = stored.split("$", 3)
        if algorithm != "pbkdf2_sha256":
            return False
        salt = base64.urlsafe_b64decode(salt_text.encode())
        expected = base64.urlsafe_b64decode(digest_text.encode())
        actual = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), salt, int(iterations)
        )
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError):
        return False


def _secret_key() -> bytes:
    # Persist a random local signing key if the operator has not supplied one.
    configured = os.getenv("IDEAARENA_SECRET_KEY", "").strip()
    if configured:
        if len(configured) < 32:
            raise RuntimeError("IDEAARENA_SECRET_KEY must contain at least 32 characters.")
        return configured.encode("utf-8")
    key_path = Path(__file__).with_name(".ideaarena_secret")
    if not key_path.exists():
        key_path.write_text(secrets.token_urlsafe(48), encoding="utf-8")
        try:
            os.chmod(key_path, 0o600)
        except OSError:
            pass
    return key_path.read_text(encoding="utf-8").strip().encode("utf-8")


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _issue_token(user: dict) -> str:
    header = _b64(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())
    payload = _b64(json.dumps({
        "sub": user["id"],
        "email": user["email"],
        "role": user["role"],
        "exp": int(time.time()) + TOKEN_TTL_SECONDS,
    }, separators=(",", ":")).encode())
    signing_input = f"{header}.{payload}".encode("ascii")
    signature = _b64(hmac.new(_secret_key(), signing_input, hashlib.sha256).digest())
    return f"{header}.{payload}.{signature}"


def _decode_token(token: str) -> dict:
    try:
        header, payload, signature = token.split(".")
        signing_input = f"{header}.{payload}".encode("ascii")
        expected = _b64(hmac.new(_secret_key(), signing_input, hashlib.sha256).digest())
        if not hmac.compare_digest(signature, expected):
            raise ValueError("Invalid token signature")
        decoded_header = json.loads(base64.urlsafe_b64decode(header + "=" * (-len(header) % 4)))
        data = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        if decoded_header.get("alg") != "HS256" or int(data.get("exp", 0)) < int(time.time()):
            raise ValueError("Expired or invalid token")
        return data
    except Exception as exc:
        raise HTTPException(status_code=401, detail="Session expired or invalid. Please log in again.") from exc


def _init_auth_db():
    with _db() as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS users (
            id BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
            name TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT 'user' CHECK(role IN ('user','admin')),
            created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
        )""")
        conn.execute("""CREATE TABLE IF NOT EXISTS user_evaluations (
            id BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
            user_id BIGINT NOT NULL REFERENCES users(id),
            cache_key TEXT NOT NULL,
            title TEXT NOT NULL,
            result_json TEXT NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
        )""")
        conn.execute("""CREATE TABLE IF NOT EXISTS evaluations (
            cache_key TEXT PRIMARY KEY,
            title TEXT NOT NULL,
            result_json TEXT NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
        )""")
        conn.execute("""CREATE TABLE IF NOT EXISTS password_reset_codes (
            email TEXT PRIMARY KEY,
            otp_hash TEXT NOT NULL,
            expires_at TIMESTAMPTZ NOT NULL,
            attempts INTEGER NOT NULL DEFAULT 0,
            last_sent_at TIMESTAMPTZ NOT NULL,
            reset_token_hash TEXT,
            reset_expires_at TIMESTAMPTZ
        )""")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_user_evaluations_user ON user_evaluations(user_id, created_at DESC)")

    admin_email = _normalise_email(os.getenv("IDEAARENA_ADMIN_EMAIL", ""))
    admin_password = os.getenv("IDEAARENA_ADMIN_PASSWORD", "")
    if admin_email and admin_password:
        if len(admin_password) < 12:
            raise RuntimeError("IDEAARENA_ADMIN_PASSWORD must be at least 12 characters.")
        with _db() as conn:
            existing = conn.execute(
                "SELECT id, role FROM users WHERE email = %s", (admin_email,)
            ).fetchone()
            if existing is None:
                conn.execute(
                    "INSERT INTO users (name, email, password_hash, role) VALUES (%s, %s, %s, 'admin')",
                    ("IdeaArena Administrator", admin_email, _password_hash(admin_password))
                )
            elif existing[1] != "admin":
                raise RuntimeError("Configured admin email is already registered as a user. Choose a separate admin email.")


@app.on_event("startup")
def startup_auth():
    load_ml_model()
    _init_auth_db()


def _public_user(row) -> dict:
    return {"id": row[0], "name": row[1], "email": row[2], "role": row[3], "created_at": row[4]}


def get_current_user(authorization: str | None = Header(default=None)) -> dict:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="Please log in to continue.")
    claims = _decode_token(authorization.split(" ", 1)[1].strip())
    with _db() as conn:
        row = conn.execute(
            "SELECT id, name, email, role, created_at FROM users WHERE id = %s",
            (claims.get("sub"),)
        ).fetchone()
    if not row or row[3] != claims.get("role"):
        raise HTTPException(status_code=401, detail="Account is unavailable. Please log in again.")
    return _public_user(row)


def require_admin(current_user: dict = Depends(get_current_user)) -> dict:
    if current_user["role"] != "admin":
        raise HTTPException(status_code=403, detail="Administrator access required.")
    return current_user


def _record_user_evaluation(user_id: int, cache_key: str, title: str, result: dict):
    with _db() as conn:
        conn.execute(
            "INSERT INTO user_evaluations (user_id, cache_key, title, result_json) VALUES (%s, %s, %s, %s)",
            (user_id, cache_key, title, json.dumps(result, ensure_ascii=False))
        )


@app.post("/api/auth/register")
def register_user(payload: RegisterRequest):
    email = _normalise_email(payload.email)
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise HTTPException(status_code=400, detail="Enter a valid email address.")
    if len(payload.password) < 8:
        raise HTTPException(status_code=400, detail="Password must be at least 8 characters.")
    with _db() as conn:
        try:
            row = conn.execute(
                "INSERT INTO users (name, email, password_hash, role) VALUES (%s, %s, %s, 'user') RETURNING id, name, email, role, created_at",
                (payload.name.strip(), email, _password_hash(payload.password))
            ).fetchone()
        except psycopg.IntegrityError:
            raise HTTPException(status_code=409, detail="An account with this email already exists.")
    user = _public_user(row)
    return {"success": True, "token": _issue_token(user), "user": user}


@app.post("/api/auth/login")
def login_user(payload: LoginRequest):
    email = _normalise_email(payload.email)
    with _db() as conn:
        row = conn.execute(
            "SELECT id, name, email, password_hash, role, created_at FROM users WHERE email = %s",
            (email,)
        ).fetchone()
    if not row or not _verify_password(payload.password, row[3]):
        raise HTTPException(status_code=401, detail="Incorrect email or password.")
    user = {"id": row[0], "name": row[1], "email": row[2], "role": row[4], "created_at": row[5]}
    if user["role"] != "user":
        raise HTTPException(status_code=403, detail="Use the administrator login for this account.")
    return {"success": True, "token": _issue_token(user), "user": user}


@app.post("/api/auth/admin/login")
def login_admin(payload: LoginRequest):
    email = _normalise_email(payload.email)
    with _db() as conn:
        row = conn.execute(
            "SELECT id, name, email, password_hash, role, created_at FROM users WHERE email = %s",
            (email,)
        ).fetchone()
    if not row or row[4] != "admin" or not _verify_password(payload.password, row[3]):
        raise HTTPException(status_code=401, detail="Invalid administrator credentials.")
    user = {"id": row[0], "name": row[1], "email": row[2], "role": row[4], "created_at": row[5]}
    return {"success": True, "token": _issue_token(user), "user": user}


# ---------------------------------------------------------------------------
# Password reset by email OTP. Codes expire after 5 minutes, have at most
# 5 verification attempts, and can be resent only once every 60 seconds.
# ---------------------------------------------------------------------------
PASSWORD_RESET_OTP_TTL_SECONDS = 5 * 60
PASSWORD_RESET_RESEND_SECONDS = 60
PASSWORD_RESET_MAX_ATTEMPTS = 5
PASSWORD_RESET_TOKEN_TTL_SECONDS = 10 * 60


def _reset_digest(value: str, purpose: str) -> str:
    message = f"{purpose}:{value}".encode("utf-8")
    return hmac.new(_secret_key(), message, hashlib.sha256).hexdigest()


@app.post("/api/auth/password-reset/request")
async def request_password_reset(payload: PasswordResetRequest):
    email = _normalise_email(payload.email)
    generic = {"success": True, "message": "If an account exists for that email, a verification code will be sent."}
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        print("Password reset diagnostic: invalid email format.")
        return generic

    now = datetime.now(timezone.utc)
    with _db() as conn:
        # Allow password reset for both normal users and the configured admin.
        # Email ownership is still verified through the one-time code sent by the configured email script.
        user = conn.execute(
            "SELECT id, role FROM users WHERE email = %s", (email,)
        ).fetchone()
        if not user:
            print("Password reset diagnostic: no matching user account.")
            return generic
        previous = conn.execute(
            "SELECT last_sent_at FROM password_reset_codes WHERE email = %s", (email,)
        ).fetchone()
        if previous and (now - previous[0]).total_seconds() < PASSWORD_RESET_RESEND_SECONDS:
            print("Password reset diagnostic: resend cooldown is active.")
            return generic

        otp = f"{secrets.randbelow(9000) + 1000:04d}"
        otp_hash = _reset_digest(f"{email}:{otp}", "email-otp")
        conn.execute(
            """INSERT INTO password_reset_codes
               (email, otp_hash, expires_at, attempts, last_sent_at, reset_token_hash, reset_expires_at)
               VALUES (%s, %s, %s, 0, %s, NULL, NULL)
               ON CONFLICT (email) DO UPDATE SET
                 otp_hash = EXCLUDED.otp_hash,
                 expires_at = EXCLUDED.expires_at,
                 attempts = 0,
                 last_sent_at = EXCLUDED.last_sent_at,
                 reset_token_hash = NULL,
                 reset_expires_at = NULL""",
            (email, otp_hash, datetime.fromtimestamp(now.timestamp() + PASSWORD_RESET_OTP_TTL_SECONDS, timezone.utc), now)
        )

    script_url = os.getenv("IDEAARENA_EMAIL_SCRIPT_URL", "").strip()
    script_secret = os.getenv("IDEAARENA_EMAIL_SCRIPT_SECRET", "").strip()
    if not script_url or not script_secret:
        print(
            "Password reset diagnostic: missing Apps Script configuration "
            f"(URL set={bool(script_url)}, secret set={bool(script_secret)})."
        )
        with _db() as conn:
            conn.execute("DELETE FROM password_reset_codes WHERE email = %s", (email,))
        return generic

    email_html = (
        "<div style='font-family:Arial,sans-serif;max-width:520px;margin:auto'>"
        "<h2>Reset your IdeaArena password</h2>"
        "<p>Use this verification code to continue:</p>"
        f"<p style='font-size:32px;font-weight:700;letter-spacing:8px'>{otp}</p>"
        "<p>This code expires in 5 minutes. If you did not request this, you can ignore this email.</p>"
        "</div>"
    )
    email_text = (
        f"Your IdeaArena password reset code is {otp}. It expires in 5 minutes. "
        "If you did not request this, ignore this email."
    )
    try:
        async with httpx.AsyncClient(timeout=20.0, follow_redirects=True) as client:
            response = await client.post(
                script_url,
                json={
                    "secret": script_secret,
                    "to": email,
                    "subject": "Your IdeaArena password reset code",
                    "html": email_html,
                    "text": email_text,
                },
            )
            response.raise_for_status()
            try:
                script_result = response.json()
            except ValueError as exc:
                raise RuntimeError("Apps Script returned a non-JSON response.") from exc
            if not isinstance(script_result, dict) or script_result.get("success") is not True:
                raise RuntimeError("Apps Script did not confirm successful email delivery.")
            print("Password reset diagnostic: Apps Script accepted email request.")
    except (httpx.HTTPError, RuntimeError) as exc:
        # Never log the OTP or the shared secret.
        print(f"Password reset diagnostic: Apps Script email failed ({type(exc).__name__}).")
        with _db() as conn:
            conn.execute("DELETE FROM password_reset_codes WHERE email = %s", (email,))

    return generic


@app.post("/api/auth/password-reset/verify")
def verify_password_reset(payload: PasswordResetVerifyRequest):
    email = _normalise_email(payload.email)
    now = datetime.now(timezone.utc)
    invalid_code = False
    with _db() as conn:
        row = conn.execute(
            "SELECT otp_hash, expires_at, attempts FROM password_reset_codes WHERE email = %s",
            (email,)
        ).fetchone()
        if not row or row[2] >= PASSWORD_RESET_MAX_ATTEMPTS or row[1] <= now:
            invalid_code = True
        else:
            expected = _reset_digest(f"{email}:{payload.otp}", "email-otp")
            if not hmac.compare_digest(row[0], expected):
                conn.execute(
                    "UPDATE password_reset_codes SET attempts = attempts + 1 WHERE email = %s", (email,)
                )
                invalid_code = True
            else:
                reset_token = secrets.token_urlsafe(32)
                conn.execute(
                    "UPDATE password_reset_codes SET reset_token_hash = %s, reset_expires_at = %s WHERE email = %s",
                    (_reset_digest(reset_token, "password-reset-token"), datetime.fromtimestamp(now.timestamp() + PASSWORD_RESET_TOKEN_TTL_SECONDS, timezone.utc), email)
                )
    if invalid_code:
        raise HTTPException(status_code=400, detail="The code is invalid or expired. Request a new code.")
    return {"success": True, "reset_token": reset_token, "message": "Code verified. You can now choose a new password."}


@app.post("/api/auth/password-reset/complete")
def complete_password_reset(payload: PasswordResetCompleteRequest):
    email = _normalise_email(payload.email)
    now = datetime.now(timezone.utc)
    supplied_hash = _reset_digest(payload.reset_token, "password-reset-token")
    with _db() as conn:
        row = conn.execute(
            "SELECT reset_token_hash, reset_expires_at FROM password_reset_codes WHERE email = %s",
            (email,)
        ).fetchone()
        if not row or not row[0] or not row[1] or row[1] <= now or not hmac.compare_digest(row[0], supplied_hash):
            raise HTTPException(status_code=400, detail="Password reset session expired. Request a new code.")
        updated = conn.execute(
            "UPDATE users SET password_hash = %s WHERE email = %s RETURNING id",
            (_password_hash(payload.new_password), email)
        ).fetchone()
        if not updated:
            raise HTTPException(status_code=400, detail="Password could not be updated. Request a new code.")
        conn.execute("DELETE FROM password_reset_codes WHERE email = %s", (email,))
    return {"success": True, "message": "Your password has been updated. Please sign in."}


@app.get("/api/auth/me")
def auth_me(current_user: dict = Depends(get_current_user)):
    return {"success": True, "user": current_user}


@app.get("/api/auth/history")
def user_history(current_user: dict = Depends(get_current_user)):
    with _db() as conn:
        rows = conn.execute(
            """SELECT id, title, result_json, created_at
               FROM user_evaluations WHERE user_id = %s
               ORDER BY created_at DESC, id DESC LIMIT 100""",
            (current_user["id"],)
        ).fetchall()
    return {"success": True, "history": [
        {"id": row[0], "title": row[1], "evaluation": json.loads(row[2]), "created_at": row[3]}
        for row in rows
    ]}


@app.get("/api/admin/overview")
def admin_overview(admin: dict = Depends(require_admin)):
    with _db() as conn:
        user_count = conn.execute("SELECT COUNT(*) FROM users WHERE role = 'user'").fetchone()[0]
        evaluation_count = conn.execute("SELECT COUNT(*) FROM user_evaluations").fetchone()[0]
        users = conn.execute(
            """SELECT u.id, u.name, u.email, u.created_at, COUNT(e.id)
               FROM users u LEFT JOIN user_evaluations e ON e.user_id = u.id
               WHERE u.role = 'user' GROUP BY u.id ORDER BY u.created_at DESC LIMIT 100"""
        ).fetchall()
        evaluations = conn.execute(
            """SELECT e.id, e.title, e.created_at, u.name, u.email
               FROM user_evaluations e JOIN users u ON u.id = e.user_id
               ORDER BY e.created_at DESC, e.id DESC LIMIT 100"""
        ).fetchall()
    return {
        "success": True,
        "stats": {"users": user_count, "user_evaluations": evaluation_count},
        "users": [{"id": r[0], "name": r[1], "email": r[2], "created_at": r[3], "evaluation_count": r[4]} for r in users],
        "evaluations": [{"id": r[0], "title": r[1], "created_at": r[2], "user_name": r[3], "user_email": r[4]} for r in evaluations]
    }


def get_cache(key: str):
    with _db() as conn:
        row = conn.execute(
            "SELECT result_json FROM evaluations WHERE cache_key = %s", (key,)
        ).fetchone()
    return json.loads(row[0]) if row else None


def save_cache(key: str, title: str, result: dict):
    with _db() as conn:
        conn.execute(
            """INSERT INTO evaluations (cache_key, title, result_json)
               VALUES (%s, %s, %s)
               ON CONFLICT (cache_key) DO UPDATE SET
                   title = EXCLUDED.title,
                   result_json = EXCLUDED.result_json,
                   created_at = CURRENT_TIMESTAMP""",
            (key, title, json.dumps(result, ensure_ascii=False))
        )

@app.get("/")
def home():
    return {"message": "Welcome to IdeaArena AI Backend", "status": "running"}

@app.get("/api/health")
def health():
    return {
        "status": "healthy" if ML_MODEL is not None else "model_not_loaded",
        "model": "trained-startup-status-classifier",
        "model_loaded": ML_MODEL is not None,
        "scoring": "supervised-ML historical startup status classification"
    }

@app.post("/api/evaluate")
def evaluate_idea(idea: IdeaRequest, current_user: dict = Depends(get_current_user)):
    if ML_MODEL is None:
        raise HTTPException(status_code=503, detail="The trained ML model is not loaded.")

    payload = idea.model_dump()
    title = payload.pop("title")
    payload["country_code"] = payload["country_code"].strip().upper()
    payload["market"] = payload["market"].strip()
    payload["category_list"] = payload["category_list"].strip()

    # Versioned cache identity isolates the new ML classification results.
    cache_material = json.dumps(payload, sort_keys=True, ensure_ascii=False)
    cache_key = hashlib.sha256(
        ("startup-status-ml-v1\\n" + title.casefold().strip() + "\\n" + cache_material).encode("utf-8")
    ).hexdigest()

    cached = get_cache(cache_key)
    if cached:
        _record_user_evaluation(current_user["id"], cache_key, title, cached)
        return {
            "success": True, "idea": title, "evaluation": cached,
            "cached": True, "message": "Loaded the saved ML classification."
        }

    try:
        features = pd.DataFrame([payload], columns=[
            "founded_year", "funding_rounds", "funding_total_usd",
            "seed", "venture", "angel", "grant", "market",
            "category_list", "country_code"
        ])
        predicted = str(ML_MODEL.predict(features)[0])
        probabilities = {}
        if hasattr(ML_MODEL, "predict_proba"):
            raw_probabilities = ML_MODEL.predict_proba(features)[0]
            probabilities = {
                str(label): round(float(value), 4)
                for label, value in zip(ML_MODEL.classes_, raw_probabilities)
            }

        evaluation = {
            "predicted_status": predicted,
            "class_probabilities": probabilities,
            "model_type": "Logistic Regression classification pipeline",
            "training_dataset": "Crunchbase historical startup records",
            "interpretation": (
                "This result classifies a company using patterns learned from historical "
                "startup records. It does not predict whether a new business idea will succeed."
            ),
            "limitations": [
                "The model was trained to classify historical company status (operating, acquired or closed), not to evaluate the future success of a proposed idea.",
                "Input funding values and other fields must be accurate and comparable to the training data.",
                "The class probability scores are model outputs, not verified probabilities of business success.",
                "The dataset is imbalanced, so minority-class predictions require particular caution."
            ],
            "input_summary": payload
        }
        save_cache(cache_key, title, evaluation)
        _record_user_evaluation(current_user["id"], cache_key, title, evaluation)
        return {
            "success": True, "idea": title, "evaluation": evaluation,
            "cached": False, "message": "ML classification completed and saved."
        }
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"ML prediction failed: {type(exc).__name__}: {exc}") from exc
