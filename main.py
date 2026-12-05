import hmac
import logging
import os
from functools import lru_cache
from datetime import datetime, timedelta, timezone

import jwt
import pandas as pd
from fastapi import FastAPI, HTTPException, Request, Depends
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy import create_engine, text
from sqlalchemy.exc import SQLAlchemyError

logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))
logger = logging.getLogger("dam-assessment-api")

app = FastAPI(title="Dam Assessment API")

allowed_origins = [
    origin.strip()
    for origin in os.getenv(
        "CORS_ORIGINS",
        "https://c-s-abhishek.github.io,http://localhost:3000,http://127.0.0.1:5500"
    ).split(",")
    if origin.strip()
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)

security = HTTPBearer(auto_error=True)


def required_env(name: str) -> str:
    value = os.getenv(name)
    if not value:
        raise HTTPException(
            status_code=503,
            detail=f"Server configuration is incomplete ({name}). Contact the administrator."
        )
    return value


def constant_time_equal(candidate: str, expected: str) -> bool:
    return hmac.compare_digest(candidate.encode("utf-8"), expected.encode("utf-8"))


@lru_cache(maxsize=1)
def get_engine():
    database_url = required_env("DATABASE_URL")
    if database_url.startswith("postgres://"):
        database_url = database_url.replace("postgres://", "postgresql://", 1)
    return create_engine(
        database_url,
        pool_pre_ping=True,
        pool_recycle=300,
        pool_size=3,
        max_overflow=2,
        connect_args={"connect_timeout": 10},
    )


def verify_token(credentials: HTTPAuthorizationCredentials = Depends(security)):
    secret = required_env("SECRET_KEY")
    try:
        payload = jwt.decode(
            credentials.credentials,
            secret,
            algorithms=["HS256"],
            options={"require": ["exp", "iat", "role"]},
        )
        if payload.get("role") not in {"admin", "inspector"}:
            raise HTTPException(status_code=401, detail="Invalid access role.")
        return payload
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Session expired. Please log in again.")
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=401, detail="Invalid session. Please log in again.")


@app.get("/health")
@app.get("/api/health")
async def health():
    return {"status": "ok"}


@app.post("/api/login")
async def login(credentials: dict):
    username = str(credentials.get("username") or "")
    password = str(credentials.get("password") or "")
    if not username or not password:
        raise HTTPException(status_code=400, detail="Username and password are required.")

    admin_user = required_env("ADMIN_USERNAME")
    admin_password = required_env("ADMIN_PASSWORD")
    inspector_user = required_env("INSPECTOR_USERNAME")
    inspector_password = required_env("INSPECTOR_PASSWORD")

    role = None
    if constant_time_equal(username, admin_user) and constant_time_equal(password, admin_password):
        role = "admin"
    elif constant_time_equal(username, inspector_user) and constant_time_equal(password, inspector_password):
        role = "inspector"

    if role is None:
        raise HTTPException(status_code=401, detail="Invalid username or password.")

    now = datetime.now(timezone.utc)
    token = jwt.encode(
        {"role": role, "iat": now, "exp": now + timedelta(hours=8)},
        required_env("SECRET_KEY"),
        algorithm="HS256",
    )
    return {"status": "success", "token": token, "role": role}


@app.post("/api/sync")
async def sync_data(request: Request, token: dict = Depends(verify_token)):
    data = await request.json()
    assessments = data.get("assessments")
    if not isinstance(assessments, list) or not assessments:
        return {"status": "empty"}

    columns = [
        "Dam Name", "Segment/System", "Seg Weight", "Range", "Height", "Location",
        "Component", "Loc Weight", "Defect", "Severity Rank", "Norm Rank",
        "Defect Weight", "DSI", "Weighted DSI", "Image (Base64)"
    ]
    try:
        df = pd.DataFrame(assessments, columns=columns)
        with get_engine().begin() as connection:
            df.to_sql("assessments", connection, if_exists="append", index=False, method="multi", chunksize=250)
        return {"status": "success", "inserted": len(df)}
    except (SQLAlchemyError, ValueError):
        logger.exception("Assessment sync failed")
        raise HTTPException(status_code=503, detail="Could not save assessments. Please retry when the server is available.")


@app.get("/api/assessments")
async def get_assessments(token: dict = Depends(verify_token)):
    try:
        with get_engine().connect() as connection:
            df = pd.read_sql_query(text('SELECT * FROM assessments'), connection)
        df = df.rename(columns={
            "Dam Name": "damName", "Segment/System": "segment", "Seg Weight": "segWeight",
            "Range": "range", "Height": "height", "Location": "location",
            "Component": "component", "Loc Weight": "locWeight", "Defect": "defect",
            "Severity Rank": "rank", "Norm Rank": "normRank", "Defect Weight": "defectWeight",
            "DSI": "dsi", "Weighted DSI": "weightedDsi", "Image (Base64)": "image"
        })
        df = df.fillna("")
        records = df.to_dict(orient="records")
        return {"status": "success", "total_records": len(records), "data": records}
    except SQLAlchemyError:
        logger.exception("Assessment retrieval failed")
        raise HTTPException(status_code=503, detail="Could not retrieve assessments. Please retry later.")
