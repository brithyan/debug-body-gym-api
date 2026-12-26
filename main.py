from datetime import date
from typing import Optional

import psycopg2
from fastapi import FastAPI, HTTPException, status
from fastapi.responses import JSONResponse
from psycopg2 import errors
from pydantic import BaseModel, Field

from database import get_db_cursor

app = FastAPI(title="Debug Body Gym API", version="1.0.0")


@app.exception_handler(psycopg2.OperationalError)
def db_connection_error_handler(request, exc):
    return JSONResponse(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        content={
            "detail": "Gagal terhubung ke PostgreSQL. Cek konfigurasi .env dan pastikan service PostgreSQL aktif."
        },
    )


# ==============================
# SCHEMAS (Validasi Input CRUD)
# ==============================
class TrainerCreate(BaseModel):
    full_name: str = Field(..., min_length=1, max_length=100)
    specialty: Optional[str] = Field(None, max_length=100)
    phone: Optional[str] = Field(None, max_length=20)
    hire_date: Optional[date] = None


class TrainerUpdate(BaseModel):
    full_name: Optional[str] = Field(None, min_length=1, max_length=100)
    specialty: Optional[str] = Field(None, max_length=100)
    phone: Optional[str] = Field(None, max_length=20)
    hire_date: Optional[date] = None


# ==============================
# HELPER
# ==============================
def group_members_subscriptions(rows: list[dict]) -> list[dict]:
    members_map = {}
    for row in rows:
        mid = row["member_id"]
        if mid not in members_map:
            members_map[mid] = {
                "member_id": mid,
                "full_name": row["full_name"],
                "email": row["email"],
                "phone": row["phone"],
                "join_date": row["join_date"],
                "trainer_id": row["trainer_id"],
                "subscriptions": [],
            }

        if row["subscription_id"] is not None:
            members_map[mid]["subscriptions"].append(
                {
                    "subscription_id": row["subscription_id"],
                    "plan_id": row["plan_id"],
                    "plan_name": row["plan_name"],
                    "duration_months": row["duration_months"],
                    "price": row["price"],
                    "start_date": row["start_date"],
                    "end_date": row["end_date"],
                    "status": row["status"],
                }
            )
    return list(members_map.values())


# ==============================
# ROOT CHECK
# ==============================
@app.get("/")
def root():
    return {"message": "API debug_body_gym berjalan!"}


# ==============================
# 1. CRUD TABEL TRAINERS
# ==============================
@app.get("/api/trainers")
def get_all_trainers():
    with get_db_cursor() as cur:
        cur.execute(
            """
            SELECT trainer_id, full_name, specialty, phone, hire_date
            FROM trainers
            ORDER BY trainer_id;
            """
        )
        rows = cur.fetchall()
    return {"total": len(rows), "data": rows}


@app.get("/api/trainers/{trainer_id}")
def get_trainer_by_id(trainer_id: int):
    with get_db_cursor() as cur:
        cur.execute(
            """
            SELECT trainer_id, full_name, specialty, phone, hire_date
            FROM trainers
            WHERE trainer_id = %s;
            """,
            (trainer_id,),
        )
        row = cur.fetchone()

    if not row:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Trainer dengan ID {trainer_id} tidak ditemukan.",
        )
    return {"data": row}


@app.post("/api/trainers", status_code=status.HTTP_201_CREATED)
def create_trainer(payload: TrainerCreate):
    clean_name = payload.full_name.strip()
    if not clean_name:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="full_name tidak boleh kosong.",
        )

    try:
        with get_db_cursor(commit=True) as cur:
            if payload.hire_date is not None:
                cur.execute(
                    """
                    INSERT INTO trainers (full_name, specialty, phone, hire_date)
                    VALUES (%s, %s, %s, %s)
                    RETURNING trainer_id, full_name, specialty, phone, hire_date;
                    """,
                    (clean_name, payload.specialty, payload.phone, payload.hire_date),
                )
            else:
                cur.execute(
                    """
                    INSERT INTO trainers (full_name, specialty, phone)
                    VALUES (%s, %s, %s)
                    RETURNING trainer_id, full_name, specialty, phone, hire_date;
                    """,
                    (clean_name, payload.specialty, payload.phone),
                )
            created = cur.fetchone()
    except errors.UniqueViolation:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Nomor telepon trainer sudah terdaftar.",
        )

    return {"message": "Trainer berhasil ditambahkan.", "data": created}


@app.put("/api/trainers/{trainer_id}")
def update_trainer(trainer_id: int, payload: TrainerUpdate):
    update_data = payload.model_dump(exclude_unset=True)
    if not update_data:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Tidak ada field yang dikirim untuk diperbarui.",
        )

    if "full_name" in update_data:
        if update_data["full_name"] is None or not update_data["full_name"].strip():
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="full_name tidak boleh kosong.",
            )
        update_data["full_name"] = update_data["full_name"].strip()

    allowed_fields = {"full_name", "specialty", "phone", "hire_date"}
    set_parts = []
    values = []

    for field, value in update_data.items():
        if field in allowed_fields:
            set_parts.append(f"{field} = %s")
            values.append(value)

    values.append(trainer_id)
    query = f"""
        UPDATE trainers
        SET {', '.join(set_parts)}
        WHERE trainer_id = %s
        RETURNING trainer_id, full_name, specialty, phone, hire_date;
    """

    try:
        with get_db_cursor(commit=True) as cur:
            cur.execute(query, tuple(values))
            updated = cur.fetchone()
    except errors.UniqueViolation:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Nomor telepon tersebut sudah digunakan trainer lain.",
        )

    if not updated:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Trainer dengan ID {trainer_id} tidak ditemukan.",
        )
    return {"message": "Trainer berhasil diperbarui.", "data": updated}


@app.delete("/api/trainers/{trainer_id}")
def delete_trainer(trainer_id: int):
    with get_db_cursor(commit=True) as cur:
        cur.execute(
            """
            DELETE FROM trainers
            WHERE trainer_id = %s
            RETURNING trainer_id, full_name, specialty, phone, hire_date;
            """,
            (trainer_id,),
        )
        deleted = cur.fetchone()

    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Trainer dengan ID {trainer_id} tidak ditemukan.",
        )
    return {"message": "Trainer berhasil dihapus.", "data": deleted}


# ==============================
# 2. TAMPIL DATA TABEL MEMBERSHIP_PLANS
# ==============================
@app.get("/api/plans")
def get_all_plans():
    with get_db_cursor() as cur:
        cur.execute(
            """
            SELECT plan_id, plan_name, duration_months, price, description
            FROM membership_plans
            ORDER BY plan_id;
            """
        )
        rows = cur.fetchall()
    return {"total": len(rows), "data": rows}


@app.get("/api/plans/{plan_id}")
def get_plan_by_id(plan_id: int):
    with get_db_cursor() as cur:
        cur.execute(
            """
            SELECT plan_id, plan_name, duration_months, price, description
            FROM membership_plans
            WHERE plan_id = %s;
            """,
            (plan_id,),
        )
        row = cur.fetchone()

    if not row:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Paket membership dengan ID {plan_id} tidak ditemukan.",
        )
    return {"data": row}


# ==============================
# 3. MEMBER DENGAN SUBSCRIPTIONNYA
# ==============================
MEMBER_SUB_QUERY = """
    SELECT
        m.member_id,
        m.full_name,
        m.email,
        m.phone,
        m.join_date,
        m.trainer_id,
        s.subscription_id,
        s.plan_id,
        mp.plan_name,
        mp.duration_months,
        mp.price,
        s.start_date,
        s.end_date,
        s.status
    FROM members m
    LEFT JOIN subscriptions s ON m.member_id = s.member_id
    LEFT JOIN membership_plans mp ON s.plan_id = mp.plan_id
"""


@app.get("/api/members-subscriptions")
def get_all_members_subscriptions():
    query = MEMBER_SUB_QUERY + " ORDER BY m.member_id, s.subscription_id;"
    with get_db_cursor() as cur:
        cur.execute(query)
        rows = cur.fetchall()

    result = group_members_subscriptions(rows)
    return {"total_members": len(result), "data": result}


@app.get("/api/members-subscriptions/{member_id}")
def get_member_subscriptions_by_id(member_id: int):
    query = (
        MEMBER_SUB_QUERY
        + " WHERE m.member_id = %s ORDER BY s.subscription_id;"
    )
    with get_db_cursor() as cur:
        cur.execute(query, (member_id,))
        rows = cur.fetchall()

    if not rows:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Member dengan ID {member_id} tidak ditemukan.",
        )

    result = group_members_subscriptions(rows)
    return {"data": result[0]}