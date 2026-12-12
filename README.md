# Wokwi Motor Monitor

Backend and web dashboard for the Wokwi ESP32 motor circuit.

Wokwi ESP32 --MQTT (broker.hivemq.com)--> server.py (SQLite) --> web page at http://127.0.0.1:8000

## Run

```powershell
python -m venv venv
venv\Scripts\activate
python -m pip install -r requirements.txt
uvicorn server:app --reload
```

Start the Wokwi simulation, then open http://127.0.0.1:8000/

## Files
- server.py: MQTT subscriber, SQLite storage, JSON API
- static/index.html: web dashboard (auto-refreshes every 2 seconds)
- data/readings.db: created automatically on first run
- requirements.txt: Python dependencies

## API
- /api/machines: list of machines and online status
- /api/latest/{machine_id}: most recent reading
- /api/history/{machine_id}?limit=100: recent readings for charts
