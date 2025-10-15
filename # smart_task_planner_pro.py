# smart_task_planner_pro.py

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from typing import List
import datetime
import sqlite3
import json
import random
import subprocess

app = FastAPI(title="Smart Task Planner Pro")

# ------------------ DATABASE ------------------
def create_tables():
    conn = sqlite3.connect("planner_pro.db")
    cur = conn.cursor()

    cur.execute("""
        CREATE TABLE IF NOT EXISTS objectives (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT,
            deadline INTEGER,
            created_on TEXT
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS subtasks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            objective_id INTEGER,
            name TEXT,
            duration INTEGER,
            start_date TEXT,
            end_date TEXT,
            progress INTEGER DEFAULT 0,
            FOREIGN KEY(objective_id) REFERENCES objectives(id)
        )
    """)
    conn.commit()
    conn.close()

create_tables()

# ------------------ DATA MODELS ------------------
class ObjectiveInput(BaseModel):
    title: str
    total_days: int

class SubTask(BaseModel):
    name: str
    duration: int
    start_date: str
    end_date: str

class PlanResponse(BaseModel):
    objective_id: int
    objective_title: str
    subtasks: List[SubTask]

# ------------------ HELPER FUNCTIONS ------------------

def query_ollama(prompt: str) -> str:
    """Call Ollama locally (returns empty string if fails)."""
    try:
        cmd = ["ollama", "run", "llama3", prompt]
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
        return result.stdout.strip()
    except Exception:
        return ""

def generate_fallback_plan(title: str, total_days: int) -> List[dict]:
    """Unique fallback plan — divides project using Fibonacci-based durations."""
    base_tasks = [
        "Research Phase",
        "Resource Setup",
        "Core Development",
        "Testing & Debugging",
        "Documentation & Wrap-up"
    ]
    fib = [1, 2, 3, 5, 8]
    total_fib = sum(fib)
    scale = total_days / total_fib

    subtasks = []
    for i, task in enumerate(base_tasks):
        days = max(1, round(fib[i] * scale))
        subtasks.append({"name": task, "duration": days})
    return subtasks

def save_objective(title: str, total_days: int, subtasks: List[dict]) -> int:
    conn = sqlite3.connect("planner_pro.db")
    cur = conn.cursor()

    cur.execute(
        "INSERT INTO objectives (title, deadline, created_on) VALUES (?, ?, ?)",
        (title, total_days, str(datetime.date.today()))
    )
    obj_id = cur.lastrowid

    start_date = datetime.date.today()
    for st in subtasks:
        end_date = start_date + datetime.timedelta(days=st["duration"])
        cur.execute(
            "INSERT INTO subtasks (objective_id, name, duration, start_date, end_date) VALUES (?, ?, ?, ?, ?)",
            (obj_id, st["name"], st["duration"], str(start_date), str(end_date))
        )
        start_date = end_date

    conn.commit()
    conn.close()
    return obj_id

def fetch_plan_from_db(obj_id: int):
    conn = sqlite3.connect("planner_pro.db")
    cur = conn.cursor()

    cur.execute("SELECT title FROM objectives WHERE id = ?", (obj_id,))
    title = cur.fetchone()[0]

    cur.execute("""
        SELECT name, duration, start_date, end_date 
        FROM subtasks WHERE objective_id = ?
    """, (obj_id,))
    subtasks = [
        {"name": n, "duration": d, "start_date": s, "end_date": e}
        for (n, d, s, e) in cur.fetchall()
    ]

    conn.close()
    return {"objective_title": title, "subtasks": subtasks}

# ------------------ ROUTES ------------------

@app.post("/plan/generate", response_model=PlanResponse)
def create_plan(data: ObjectiveInput):
    """Generates a project plan using AI or fallback."""
    prompt = f"Break the project '{data.title}' into subtasks over {data.total_days} days."
    ai_response = query_ollama(prompt)

    if ai_response:
        try:
            subtasks = json.loads(ai_response)
            if not isinstance(subtasks, list):
                raise ValueError
        except Exception:
            subtasks = generate_fallback_plan(data.title, data.total_days)
    else:
        subtasks = generate_fallback_plan(data.title, data.total_days)

    obj_id = save_objective(data.title, data.total_days, subtasks)
    result = fetch_plan_from_db(obj_id)

    return {
        "objective_id": obj_id,
        "objective_title": result["objective_title"],
        "subtasks": result["subtasks"]
    }

@app.get("/plan/{objective_id}", response_model=PlanResponse)
def get_existing_plan(objective_id: int):
    """Retrieve stored plan from database."""
    try:
        result = fetch_plan_from_db(objective_id)
        return {
            "objective_id": objective_id,
            "objective_title": result["objective_title"],
            "subtasks": result["subtasks"]
        }
    except Exception:
        raise HTTPException(status_code=404, detail="Plan not found")

# ------------------ RUN (if run directly) ------------------
if __name__ == "__main__":
    import uvicorn
    uvicorn.run("smart_task_planner_pro:app", host="0.0.0.0", port=8001, reload=True)
