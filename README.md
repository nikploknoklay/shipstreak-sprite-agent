# 🎄 ShipStreak — a personal agent in a snow globe

Built during **Fly.io Hack-mas 2026** (Dec 26 – Jan 1): a personal agent
that lives on a Fly.io **Sprite**, uses a **Sprites connector**, and wears
the ugliest sweater it could find.

**Live demo:** https://hackmas-agent-capp7.sprites.app

## What it does

ShipStreak guards its owner's daily streaks and deadlines:

- **Remembers** daily streaks, prizes, and deadlines in JSON on the
  Sprite's disk — state survives sleeps and restarts.
- **Ranks today's plan**: streaks at risk first (longest streak = most to
  lose), then nearest deadline. Check in from the web UI.
- **Scouts GitHub** through the Sprites connector gateway: who you are,
  your recent repos, and fresh hackathon/agent opportunities — then picks
  one concrete **"ship today"** idea from those live signals.

## The connector trick

Inside the Sprite, the agent discovers its connector the documented way:

```sh
sprite-env connectors find github   # -> gateway_base_url
```

It then calls `{gateway_base_url}/user`, `/user/repos`, and
`/search/repositories` with **no `Authorization` header at all**. Fly's
gateway identifies the Sprite and attaches the credential, so the GitHub
token never enters the Sprite — code the agent runs cannot read or leak it.
The key stays outside the snow globe. 🔐

If the gateway is unavailable, the brief says so plainly and the streak
board keeps working.

## Run it

Python 3 standard library only — zero dependencies, zero model cost.

```sh
python3 app.py            # serves on :8080 (PORT env to change)
python3 -m unittest discover -s tests -v
```

On a Sprite, run it as a service so it wakes on HTTP requests:

```sh
sprite-env services create shipstreak \
  --cmd python3 --args /home/sprite/shipstreak/app.py --http-port 8080
```

State lives in `data/tasks.json` next to `app.py`
(override with `SHIPSTREAK_DATA`).

## Endpoints

| Route | What |
| --- | --- |
| `GET /` | Ugly-sweater web UI |
| `GET /api/tasks` | Agent-ranked plan with streaks, risk, countdowns |
| `POST /api/tasks` | Add a streak `{"name": "...", "deadline": "2027-01-01"}` |
| `POST /api/checkin` | Check in today `{"id": "..."}` |
| `GET /api/brief` | Agent brief: connector proof, repos, opportunities, ship-today idea |
| `GET /health` | Liveness |

## License

MIT. Merry Hack-mas. 🎁
