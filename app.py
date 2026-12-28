#!/usr/bin/env python3
"""ShipStreak — a personal agent in a snow globe.

Built during Fly.io Hack-mas 2026 (Dec 26 - Jan 1). The agent lives on a
Fly.io Sprite, remembers the owner's daily streaks and deadlines on the
Sprite's disk, and scouts GitHub through a Sprites connector: the gateway
attaches the credential, so the GitHub token never enters the Sprite.

Python standard library only. No dependencies, no model cost.
"""

import json
import os
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import date, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

BASE = Path(__file__).resolve().parent
DATA_FILE = Path(os.environ.get("SHIPSTREAK_DATA", BASE / "data" / "tasks.json"))
PORT = int(os.environ.get("PORT", "8080"))
LOCK = threading.Lock()
_BRIEF_CACHE = {"at": 0.0, "data": None}

SEED = [
    {"name": "Ship one small repo", "emoji": "🚀", "deadline": None,
     "prize": "a greener contribution graph", "checkins": []},
    {"name": "Post one short video", "emoji": "🎬", "deadline": None,
     "prize": "the algorithm notices you exist", "checkins": []},
    {"name": "Daily check-in quest", "emoji": "🎁", "deadline": None,
     "prize": "streak rewards", "checkins": []},
    {"name": "Hack-mas submission", "emoji": "🎄", "deadline": "2027-01-01",
     "prize": "$2,500 grand prize", "checkins": []},
]


# ---------------------------------------------------------------- store
def load_tasks():
    if DATA_FILE.exists():
        try:
            data = json.loads(DATA_FILE.read_text())
            if isinstance(data, list):
                return data
        except (ValueError, OSError):
            pass
    tasks = []
    for seed in SEED:
        task = dict(seed)
        task["id"] = uuid.uuid4().hex[:8]
        task["created"] = date.today().isoformat()
        tasks.append(task)
    save_tasks(tasks)
    return tasks


def save_tasks(tasks):
    DATA_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = DATA_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(tasks, indent=2))
    tmp.replace(DATA_FILE)


# ---------------------------------------------------------------- logic
def streak_of(checkins, today=None):
    """Consecutive check-in days ending today (or yesterday, still alive)."""
    today = today or date.today()
    days = set()
    for raw in checkins or []:
        try:
            days.add(date.fromisoformat(str(raw)[:10]))
        except ValueError:
            continue
    cursor = today if today in days else today - timedelta(days=1)
    if cursor not in days:
        return 0
    streak = 0
    while cursor in days:
        streak += 1
        cursor -= timedelta(days=1)
    return streak


def enrich(task, today=None):
    today = today or date.today()
    checkins = task.get("checkins") or []
    done_today = today.isoformat() in checkins
    deadline = task.get("deadline")
    days_left = None
    if deadline:
        try:
            days_left = (date.fromisoformat(str(deadline)[:10]) - today).days
        except ValueError:
            days_left = None
    return {
        **task,
        "streak": streak_of(checkins, today),
        "done_today": done_today,
        "at_risk": not done_today,
        "days_left": days_left,
    }


def rank_plan(tasks, today=None):
    """Today's plan: streaks at risk first (longest streak = most to lose),
    then nearest deadline, then the rest. Done-today tasks sink."""
    enriched = [enrich(t, today) for t in tasks]

    def key(task):
        deadline_rank = task["days_left"] if task["days_left"] is not None else 10_000
        return (
            0 if task["at_risk"] else 1,
            -task["streak"] if task["at_risk"] else 0,
            deadline_rank,
            task["name"].lower(),
        )

    return sorted(enriched, key=key)


def ship_idea(recent_repos, opportunities):
    """One concrete 'ship today' idea from live GitHub signals."""
    language = None
    for repo in recent_repos or []:
        if repo.get("language"):
            language = repo["language"]
            break
    language = language or "Python"
    if opportunities:
        top = opportunities[0]
        return (
            f"Fork the momentum of {top.get('full_name', 'a trending repo')}: "
            f"ship a tiny {language} agent that does one job well, "
            f"README first, demo link by tonight."
        )
    return (
        f"Ship a tiny {language} tool today: one file, one job, "
        f"a README with a demo GIF, pushed before midnight."
    )


# ------------------------------------------------------------- connector
def gateway_base():
    """Discover the GitHub connector gateway from inside the Sprite.

    The gateway attaches the credential; this process never sees a token.
    """
    env = os.environ.get("GITHUB_GATEWAY")
    if env:
        return env.rstrip("/")
    try:
        out = subprocess.run(
            ["sprite-env", "connectors", "find", "github"],
            capture_output=True, text=True, timeout=15,
        )
        info = json.loads(out.stdout)
        connector = info.get("connector") or {}
        base = connector.get("gateway_base_url")
        if base:
            return base.rstrip("/")
    except Exception:
        pass
    return None


def gateway_get(base, path, timeout=20):
    # Deliberately NO Authorization header: the Sprites gateway injects it.
    request = urllib.request.Request(
        base + path,
        headers={"Accept": "application/vnd.github+json",
                 "User-Agent": "shipstreak-hackmas"},
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def agent_brief(tasks, force=False):
    now = time.time()
    if not force and _BRIEF_CACHE["data"] and now - _BRIEF_CACHE["at"] < 300:
        cached = dict(_BRIEF_CACHE["data"])
        cached["plan"] = rank_plan(tasks)
        return cached

    brief = {
        "agent": "ShipStreak",
        "connector": {"provider": "github", "ok": False,
                      "note": "key stays outside the Sprite"},
        "plan": rank_plan(tasks),
        "recent_repos": [],
        "opportunities": [],
        "ship_today": None,
        "error": None,
    }
    base = gateway_base()
    if not base:
        brief["error"] = "GitHub connector not found from inside this Sprite."
        brief["ship_today"] = ship_idea([], [])
        return brief
    try:
        user = gateway_get(base, "/user")
        repos = gateway_get(base, "/user/repos?sort=updated&per_page=10")
        query = urllib.parse.quote("hackathon agent in:name,description")
        search = gateway_get(
            base, f"/search/repositories?q={query}&sort=updated&per_page=5")
        brief["connector"].update({
            "ok": True,
            "login": user.get("login"),
            "public_repos": user.get("public_repos"),
            "via": "Sprites connector gateway (no Authorization header sent)",
        })
        brief["recent_repos"] = [
            {"name": r.get("name"), "full_name": r.get("full_name"),
             "language": r.get("language"), "updated_at": r.get("updated_at"),
             "html_url": r.get("html_url")}
            for r in (repos or [])[:5]
        ]
        brief["opportunities"] = [
            {"full_name": r.get("full_name"),
             "description": (r.get("description") or "")[:140],
             "stars": r.get("stargazers_count"),
             "html_url": r.get("html_url")}
            for r in (search.get("items") or [])[:5]
        ]
    except Exception as exc:  # graceful fallback: demo still works
        brief["error"] = f"Connector call failed plainly: {exc}"
    brief["ship_today"] = ship_idea(brief["recent_repos"], brief["opportunities"])
    _BRIEF_CACHE.update({"at": now, "data": brief})
    return brief


# ------------------------------------------------------------------ web
PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>ShipStreak — a personal agent in a snow globe</title>
<style>
 body{font-family:ui-rounded,system-ui,sans-serif;margin:0;color:#fff7e6;
  background:repeating-linear-gradient(45deg,#7a0c0c 0 42px,#0d5c2e 42px 84px,#7a0c0c 84px 126px)}
 .wrap{max-width:880px;margin:0 auto;padding:20px 14px 60px}
 h1{font-size:clamp(30px,7vw,56px);text-align:center;margin:8px 0 2px;
  text-shadow:3px 3px 0 #0d5c2e,-2px -2px 0 #c9a227}
 .sub{text-align:center;font-weight:700;background:#fff7e6;color:#7a0c0c;
  border:4px dashed #0d5c2e;border-radius:18px;padding:10px}
 .card{background:#fffdf4;color:#332211;border:5px solid #c9a227;
  border-radius:22px;padding:16px;margin:16px 0;box-shadow:8px 8px 0 #0006}
 .task{display:flex;gap:10px;align-items:center;justify-content:space-between;
  border-bottom:3px dotted #c9a227;padding:10px 0}
 .risk{color:#b00020;font-weight:900}.done{color:#0d5c2e;font-weight:900}
 button{background:#b00020;color:white;border:3px solid #fff7e6;border-radius:999px;
  padding:9px 15px;font-weight:900;cursor:pointer}
 button.alt{background:#0d5c2e} input{padding:9px;border-radius:10px;border:2px solid #c9a227}
 .blink{animation:blink 1.1s steps(2) infinite}@keyframes blink{50%{opacity:.25}}
 .snow{position:fixed;inset:0;pointer-events:none;font-size:22px;opacity:.85}
 small{opacity:.85} a{color:#7a0c0c;font-weight:700}
</style></head><body>
<div class="snow" id="snow"></div>
<div class="wrap">
<h1>🎄 ShipStreak 🧦</h1>
<p class="sub">A personal agent in a snow globe, living on a Fly.io Sprite.
It guards your daily streaks, counts your deadlines down, and scouts GitHub
through a Sprites connector — <span class="blink">the key stays outside the Sprite.</span></p>

<section class="card"><h2>🔥 Today's plan (agent-ranked)</h2>
<div id="tasks">Loading streaks…</div>
<form id="add"><input id="name" placeholder="New daily streak…" required>
<input id="deadline" type="date" title="Optional deadline">
<button>Add streak</button></form></section>

<section class="card"><h2>🤖 Agent brief via GitHub connector</h2>
<button class="alt" id="briefBtn">Ask the agent</button>
<div id="brief"><small>The agent calls GitHub through the Sprites gateway
with no Authorization header. No token ever enters this Sprite.</small></div>
</section>
<p style="text-align:center"><small>Built during Fly.io Hack-mas 2026 ·
Python stdlib only · state persisted on the Sprite disk</small></p>
</div>
<script>
const snow=document.getElementById('snow');
snow.textContent=Array.from({length:90},()=>'❄').join(' ');
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
async function load(){
 const r=await fetch('/api/tasks'); const d=await r.json();
 document.getElementById('tasks').innerHTML=d.plan.map(t=>`
  <div class="task"><div>${esc(t.emoji||'⭐')} <b>${esc(t.name)}</b><br>
  <small>🔥 streak ${t.streak} · prize: ${esc(t.prize||'glory')}
  ${t.days_left!==null?` · ⏳ ${t.days_left} day(s) left`:''}</small><br>
  ${t.done_today?'<span class="done">✅ done today</span>':'<span class="risk">⚠️ at risk today</span>'}
  </div><button onclick="checkin('${t.id}')" ${t.done_today?'disabled':''}>Check in</button></div>`).join('');
}
async function checkin(id){await fetch('/api/checkin',{method:'POST',
 headers:{'Content-Type':'application/json'},body:JSON.stringify({id})});load();}
document.getElementById('add').onsubmit=async e=>{e.preventDefault();
 await fetch('/api/tasks',{method:'POST',headers:{'Content-Type':'application/json'},
 body:JSON.stringify({name:document.getElementById('name').value,
 deadline:document.getElementById('deadline').value||null})});
 e.target.reset();load();};
document.getElementById('briefBtn').onclick=async()=>{
 const box=document.getElementById('brief');box.textContent='Agent is scouting GitHub…';
 const r=await fetch('/api/brief');const d=await r.json();
 const c=d.connector||{};
 box.innerHTML=`
  <p>${c.ok?`✅ Connector proof: GitHub login <b>${esc(c.login)}</b>,
   ${esc(c.public_repos)} public repos, via ${esc(c.via)}.`:
   `⚠️ Connector unavailable: ${esc(d.error||'unknown')}`}<br>
  <b>🔐 ${esc(c.note||'key stays outside the Sprite')}</b></p>
  <p>🚀 <b>Ship today:</b> ${esc(d.ship_today)}</p>
  <h3>Recent repos</h3><ul>${(d.recent_repos||[]).map(x=>
   `<li><a href="${esc(x.html_url)}">${esc(x.full_name)}</a> ${esc(x.language||'')}</li>`).join('')}</ul>
  <h3>Opportunities scouted</h3><ul>${(d.opportunities||[]).map(x=>
   `<li><a href="${esc(x.html_url)}">${esc(x.full_name)}</a> ⭐${esc(x.stars)}
    <small>${esc(x.description)}</small></li>`).join('')}</ul>`;};
load();
</script></body></html>"""


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send_json(self, payload, status=200):
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def read_json(self):
        length = int(self.headers.get("Content-Length") or 0)
        if not length:
            return {}
        try:
            return json.loads(self.rfile.read(length) or b"{}")
        except ValueError:
            return {}

    def do_GET(self):
        path = urllib.parse.urlparse(self.path).path
        if path == "/":
            body = PAGE.encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif path == "/health":
            self.send_json({"ok": True, "agent": "ShipStreak"})
        elif path == "/api/tasks":
            with LOCK:
                tasks = load_tasks()
            self.send_json({"plan": rank_plan(tasks)})
        elif path == "/api/brief":
            with LOCK:
                tasks = load_tasks()
            self.send_json(agent_brief(tasks))
        else:
            self.send_json({"error": "not found"}, 404)

    def do_POST(self):
        path = urllib.parse.urlparse(self.path).path
        payload = self.read_json()
        with LOCK:
            tasks = load_tasks()
            if path == "/api/tasks":
                name = str(payload.get("name") or "").strip()[:120]
                if not name:
                    return self.send_json({"error": "name required"}, 400)
                tasks.append({
                    "id": uuid.uuid4().hex[:8], "name": name, "emoji": "⭐",
                    "deadline": payload.get("deadline") or None,
                    "prize": "glory", "checkins": [],
                    "created": date.today().isoformat(),
                })
            elif path == "/api/checkin":
                today = date.today().isoformat()
                for task in tasks:
                    if task.get("id") == payload.get("id"):
                        checkins = task.setdefault("checkins", [])
                        if today not in checkins:
                            checkins.append(today)
                        break
                else:
                    return self.send_json({"error": "task not found"}, 404)
            else:
                return self.send_json({"error": "not found"}, 404)
            save_tasks(tasks)
        self.send_json({"plan": rank_plan(tasks)})


if __name__ == "__main__":
    load_tasks()
    print(f"ShipStreak listening on :{PORT}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
