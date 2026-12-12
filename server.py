import json
import sqlite3
import threading
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path

import paho.mqtt.client as mqtt
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse

BROKER = "broker.hivemq.com"
PORT = 1883
TOPIC = "pm/v1/machines/+/telemetry"
STALE_SECONDS = 10  # a machine counts as offline after this many seconds without data

BASE = Path(__file__).parent
DB_PATH = BASE / "data" / "readings.db"
INDEX_PATH = BASE / "static" / "index.html"

db_lock = threading.Lock()


def init_db():
    DB_PATH.parent.mkdir(exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS readings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            machine_id TEXT NOT NULL,
            received_at TEXT NOT NULL,
            temperature REAL,
            humidity REAL,
            vibration REAL,
            acceleration_x REAL,
            acceleration_y REAL,
            acceleration_z REAL,
            current_a REAL,
            rpm REAL,
            load_pct REAL,
            critical INTEGER
        )
    """)
    conn.commit()
    conn.close()


def save_reading(data):
    s = data.get("sensors", {})
    o = data.get("operating", {})
    with db_lock:
        conn = sqlite3.connect(DB_PATH)
        conn.execute(
            """INSERT INTO readings (machine_id, received_at, temperature, humidity, vibration,
               acceleration_x, acceleration_y, acceleration_z, current_a, rpm, load_pct, critical)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                data["machine_id"],
                datetime.now(timezone.utc).isoformat(),
                s.get("temperature"),
                s.get("humidity"),
                s.get("vibration"),
                s.get("acceleration_x"),
                s.get("acceleration_y"),
                s.get("acceleration_z"),
                s.get("current"),
                o.get("rpm"),
                o.get("load"),
                1 if data.get("critical") else 0,
            ),
        )
        conn.commit()
        conn.close()


def query(sql, params=()):
    with db_lock:
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        rows = [dict(r) for r in conn.execute(sql, params).fetchall()]
        conn.close()
    return rows


def is_online(received_at):
    last = datetime.fromisoformat(received_at)
    return (datetime.now(timezone.utc) - last).total_seconds() <= STALE_SECONDS


# ---------- MQTT ----------
def on_connect(client, _userdata, _flags, reason_code, _properties):
    del _userdata, _flags, _properties
    print(f"MQTT connected: {reason_code}")
    client.subscribe(TOPIC)
    print(f"Subscribed to {TOPIC}")


def on_message(_client, _userdata, msg):
    del _client, _userdata
    try:
        data = json.loads(msg.payload.decode("utf-8"))
        save_reading(data)
        print(f"Saved reading from {data['machine_id']}")
    except Exception as exc:
        print(f"Bad message on {msg.topic}: {exc}")


def start_mqtt():
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    client.on_connect = on_connect
    client.on_message = on_message
    client.connect(BROKER, PORT, 60)
    client.loop_start()  # runs in the background and reconnects automatically
    return client


# ---------- Web server ----------
@asynccontextmanager
async def lifespan(_app):
    del _app
    init_db()
    client = start_mqtt()
    yield
    client.loop_stop()
    client.disconnect()


app = FastAPI(title="Wokwi Motor Monitor", lifespan=lifespan)


@app.get("/")
def index():
    return FileResponse(INDEX_PATH)


@app.get("/api/machines")
def machines():
    rows = query("""
        SELECT machine_id, MAX(received_at) AS last_seen, COUNT(*) AS readings
        FROM readings GROUP BY machine_id ORDER BY machine_id
    """)
    for r in rows:
        r["online"] = is_online(r["last_seen"])
    return rows


@app.get("/api/latest/{machine_id}")
def latest(machine_id: str):
    rows = query(
        "SELECT * FROM readings WHERE machine_id = ? ORDER BY id DESC LIMIT 1",
        (machine_id,),
    )
    if not rows:
        raise HTTPException(404, "No readings for this machine yet")
    row = rows[0]
    row["online"] = is_online(row["received_at"])
    return row


@app.get("/api/history/{machine_id}")
def history(machine_id: str, limit: int = 100):
    rows = query(
        "SELECT * FROM readings WHERE machine_id = ? ORDER BY id DESC LIMIT ?",
        (machine_id, limit),
    )
    return list(reversed(rows))  # oldest first, for charts
