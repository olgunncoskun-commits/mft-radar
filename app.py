import os
import time
import sqlite3
import threading
import requests
from datetime import datetime
from flask import Flask, render_template, jsonify

app = Flask(__name__)
DB_PATH = "mft_data.db"

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Linux; Android 13) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Mobile Safari/537.36",
    "Accept": "*/*",
    "x-fsign": "SW9D1eZo",
    "Referer": "https://www.flashscore.com/"
}

def init_db():
    conn = sqlite3.connect(DB_PATH, timeout=30.0, check_same_thread=False); conn.execute("PRAGMA journal_mode=WAL;"); conn.execute("PRAGMA synchronous=NORMAL;")
    c = conn.cursor()
    c.execute('''
        CREATE TABLE IF NOT EXISTS snapshots (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            match_id TEXT,
            ts INTEGER,
            minute INTEGER,
            home_team TEXT,
            away_team TEXT,
            league TEXT,
            home_score INTEGER,
            away_score INTEGER,
            xg_h REAL,
            xg_a REAL,
            mom_h REAL,
            mom_a REAL,
            tempo_h REAL,
            tempo_a REAL,
            mft_h REAL,
            mft_a REAL,
            mft_total REAL,
            xg_delta_h REAL,
            xg_delta_a REAL,
            mom_delta_h REAL,
            mom_delta_a REAL,
            reliability INTEGER,
            advantage TEXT,
            signal INTEGER,
            raw_xg_h REAL,
            raw_xg_a REAL,
            pos_h INTEGER,
            pos_a INTEGER,
            tot_s_h INTEGER,
            tot_s_a INTEGER,
            sot_h INTEGER,
            sot_a INTEGER,
            box_h INTEGER,
            box_a INTEGER,
            cor_h INTEGER,
            cor_a INTEGER,
            da_h INTEGER,
            da_a INTEGER
        )
    ''')
    conn.commit()
    conn.close()

def parse_fs_feed(raw_text):
    matches = []
    league = ""
    blocks = raw_text.split("~")
    for b in blocks:
        if b.startswith("ZA÷"):
            for part in b.split("¬"):
                if part.startswith("ZA÷"):
                    league = part[3:]
        elif b.startswith("AA÷"):
            fields = {}
            for part in b.split("¬"):
                if "÷" in part:
                    k, v = part.split("÷", 1)
                    fields[k] = v
            if fields.get("AB") == "2":
                try:
                    m_id = fields.get("AA", "")
                    home = fields.get("AE", "Ev")
                    away = fields.get("AF", "Dep")
                    hs = int(fields.get("AG", 0))
                    as_ = int(fields.get("AH", 0))
                    start_ts = int(fields.get("AO", int(time.time())))
                    status_code = fields.get("AC", "")
                    now_ts = int(time.time())
                    elapsed = max(1, int((now_ts - start_ts) / 60))
                    if status_code == "13":
                        minute = min(90, 45 + elapsed)
                    elif status_code == "38":
                        minute = 45
                    else:
                        minute = min(45, elapsed)
                    matches.append({
                        "id": m_id, "home": home, "away": away,
                        "league": league, "hs": hs, "as": as_, "minute": minute
                    })
                except:
                    continue
    return matches

def get_fs_stats(match_id):
    stats = {
        "has_data": False, "xg_h": 0.0, "xg_a": 0.0,
        "box_h": 0, "box_a": 0, "sot_h": 0, "sot_a": 0,
        "tot_s_h": 0, "tot_s_a": 0, "cor_h": 0, "cor_a": 0,
        "da_h": 0, "da_a": 0, "pos_h": 0, "pos_a": 0
    }
    url = f"https://global.flashscore.ninja/2/x/feed/df_st_1_{match_id}"
    try:
        r = requests.get(url, headers=HEADERS, timeout=8)
        if r.status_code != 200 or len(r.text) < 20:
            return stats
        sections = r.text.split("SE÷")
        target_block = sections[1] if len(sections) > 1 else r.text
        for block in target_block.split("~"):
            if "SG÷" not in block:
                continue
            parts = {}
            for p in block.split("¬"):
                if "÷" in p:
                    k, v = p.split("÷", 1)
                    parts[k] = v
            name = parts.get("SG", "").lower()
            try:
                hv = float(parts.get("SH", "0").replace("%", "").strip())
                av = float(parts.get("SI", "0").replace("%", "").strip())
            except:
                continue
            stats["has_data"] = True
            if "expected goals" in name or "xg" in name:
                stats["xg_h"], stats["xg_a"] = round(hv, 2), round(av, 2)
            elif "shots inside" in name or "inside box" in name:
                stats["box_h"], stats["box_a"] = int(hv), int(av)
            elif "shots on target" in name or "shots on goal" in name:
                stats["sot_h"], stats["sot_a"] = int(hv), int(av)
            elif "total shots" in name or "goal attempts" in name:
                stats["tot_s_h"], stats["tot_s_a"] = int(hv), int(av)
            elif "corner" in name:
                stats["cor_h"], stats["cor_a"] = int(hv), int(av)
            elif "dangerous attack" in name:
                stats["da_h"], stats["da_a"] = int(hv), int(av)
            elif "possession" in name:
                stats["pos_h"], stats["pos_a"] = int(hv), int(av)

        if stats["has_data"] and stats["xg_h"] == 0 and stats["xg_a"] == 0:
            stats["xg_h"] = round((stats["box_h"] * 0.14) + (stats["sot_h"] * 0.10) + (stats["tot_s_h"] * 0.03), 2)
            stats["xg_a"] = round((stats["box_a"] * 0.14) + (stats["sot_a"] * 0.10) + (stats["tot_s_a"] * 0.03), 2)
    except:
        pass
    return stats

def run_cycle():
    url = "https://global.flashscore.ninja/2/x/feed/f_1_0_3_en_1"
    try:
        r = requests.get(url, headers=HEADERS, timeout=12)
        if r.status_code != 200:
            return
    except:
        return

    matches = parse_fs_feed(r.text)
    if not matches:
        return

    conn = sqlite3.connect(DB_PATH, timeout=30.0, check_same_thread=False); conn.execute("PRAGMA journal_mode=WAL;"); conn.execute("PRAGMA synchronous=NORMAL;")
    c = conn.cursor()
    now_ts = int(time.time())

    for m in matches:
        st = get_fs_stats(m["id"])
        minute = m["minute"]

        if not st["has_data"]:
            xg_comp_h = xg_comp_a = mom_comp_h = mom_comp_a = tempo_h = tempo_a = 0.0
            mft_h = mft_a = mft_total = xg_delta_h = xg_delta_a = mom_delta_h = mom_delta_a = 0.0
            advantage = "VERİ YOK"
            rel = 0
            signal = 0
        else:
            xg_comp_h = min(35.0, round(st["xg_h"] * 12.5 + st["box_h"] * 0.6 + st["sot_h"] * 0.9, 1))
            xg_comp_a = min(35.0, round(st["xg_a"] * 12.5 + st["box_a"] * 0.6 + st["sot_a"] * 0.9, 1))
            mom_comp_h = min(35.0, round((st["da_h"] * 0.25) + (st["cor_h"] * 1.4) + (st["pos_h"] * 0.12) + (st["tot_s_h"] * 0.5), 1))
            mom_comp_a = min(35.0, round((st["da_a"] * 0.25) + (st["cor_a"] * 1.4) + (st["pos_a"] * 0.12) + (st["tot_s_a"] * 0.5), 1))
            m_div = max(1, minute)
            act_h = (st["tot_s_h"] * 1.3 + st["cor_h"] * 1.2 + (st["da_h"] * 0.25)) / m_div
            act_a = (st["tot_s_a"] * 1.3 + st["cor_a"] * 1.2 + (st["da_a"] * 0.25)) / m_div
            tempo_h = min(15.0, round(act_h * 14.0, 1))
            tempo_a = min(15.0, round(act_a * 14.0, 1))
            mft_h = round(xg_comp_h + mom_comp_h + tempo_h, 1)
            mft_a = round(xg_comp_a + mom_comp_a + tempo_a, 1)
            mft_total = round(mft_h + mft_a, 1)

            c.execute('''
                SELECT xg_h, xg_a, mom_h, mom_a FROM snapshots
                WHERE match_id = ? AND ts <= ? AND mft_total > 0
                ORDER BY ts DESC LIMIT 1
            ''', (m["id"], now_ts - 420))
            prev = c.fetchone()
            if prev:
                xg_delta_h = round(xg_comp_h - prev[0], 1)
                xg_delta_a = round(xg_comp_a - prev[1], 1)
                mom_delta_h = round(mom_comp_h - prev[2], 1)
                mom_delta_a = round(mom_comp_a - prev[3], 1)
            else:
                xg_delta_h = round(xg_comp_h * 0.35, 1)
                xg_delta_a = round(xg_comp_a * 0.35, 1)
                mom_delta_h = round(mom_comp_h * 0.30, 1)
                mom_delta_a = round(mom_comp_a * 0.30, 1)

            # V2: Son 8 dakikada (480 sn) gol olup olmadigini kontrol et
            c.execute("""
                SELECT home_score, away_score FROM snapshots
                WHERE match_id = ? AND ts >= ?
                ORDER BY ts ASC LIMIT 1
            """, (m["id"], now_ts - 480))
            past_score = c.fetchone()
            recent_goal = False
            if past_score and (past_score[0] != m["hs"] or past_score[1] != m["as"]):
                recent_goal = True

            diff = abs(mft_h - mft_a)
            advantage = "YOK"
            if recent_goal:
                advantage = "GOL SONRASI"
            elif mft_h - mft_a >= 8:
                advantage = "EV SAHİBİ"
            elif mft_a - mft_h >= 8:
                advantage = "DEPLASMAN"

            # Taze baski kontrolu (Son 7-10 dk artis)
            fresh_h = xg_delta_h + mom_delta_h
            fresh_a = xg_delta_a + mom_delta_a
            active_fresh = fresh_h if mft_h > mft_a else fresh_a

            rel = int(min(96, max(45, 52 + (diff * 1.4) + (max(xg_delta_h, xg_delta_a) * 0.8) + (8 if minute >= 65 else 0))))
            if recent_goal:
                signal = 0
            elif not prev:
                signal = 1 if (mft_total >= 55 and diff >= 9 and rel >= 76 and 20 <= minute <= 85) else 0
            else:
                signal = 1 if (mft_total >= 55 and diff >= 9 and rel >= 76 and active_fresh >= 1.2 and 20 <= minute <= 85) else 0

        c.execute('''
            INSERT INTO snapshots (
                match_id, ts, minute, home_team, away_team, league,
                home_score, away_score, xg_h, xg_a, mom_h, mom_a,
                tempo_h, tempo_a, mft_h, mft_a, mft_total,
                xg_delta_h, xg_delta_a, mom_delta_h, mom_delta_a,
                reliability, advantage, signal,
                raw_xg_h, raw_xg_a, pos_h, pos_a, tot_s_h, tot_s_a,
                sot_h, sot_a, box_h, box_a, cor_h, cor_a, da_h, da_a
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        ''', (
            m["id"], now_ts, minute, m["home"], m["away"], m["league"],
            m["hs"], m["as"], xg_comp_h, xg_comp_a, mom_comp_h, mom_comp_a,
            tempo_h, tempo_a, mft_h, mft_a, mft_total,
            xg_delta_h, xg_delta_a, mom_delta_h, mom_delta_a,
            rel, advantage, signal,
            st["xg_h"], st["xg_a"], st["pos_h"], st["pos_a"],
            st["tot_s_h"], st["tot_s_a"], st["sot_h"], st["sot_a"],
            st["box_h"], st["box_a"], st["cor_h"], st["cor_a"],
            st["da_h"], st["da_a"]
        ))
        time.sleep(0.08)

    c.execute("DELETE FROM snapshots WHERE ts < ?", (now_ts - 10800,))
    conn.commit()
    conn.close()

def background_worker():
    init_db()
    while True:
        try:
            run_cycle()
        except Exception as e:
            print("Worker hata:", e)
        time.sleep(55)

init_db()
threading.Thread(target=background_worker, daemon=True).start()

@app.route("/")
def index():
    return render_template("index.html")

@app.route("/ping")
def ping():
    return "OK", 200

@app.route("/api/matches")
def api_matches():
    try:
        conn = sqlite3.connect(DB_PATH, timeout=30.0, check_same_thread=False)
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        conn.row_factory = sqlite3.Row
        c = conn.cursor()
        c.execute("""
            SELECT s.* FROM snapshots s
            INNER JOIN (
                SELECT match_id, MAX(ts) AS max_ts
                FROM snapshots
                GROUP BY match_id
            ) latest ON s.match_id = latest.match_id AND s.ts = latest.max_ts
            ORDER BY s.signal DESC, s.reliability DESC, s.mft_total DESC
        """)
        rows = [dict(r) for r in c.fetchall()]
        conn.close()
        return jsonify(rows)
    except Exception as e:
        return jsonify({"error": str(e)}), 200

def get_real_goal_minutes(match_id):
    try:
        url = f"https://global.flashscore.ninja/2/x/feed/df_sui_1_{match_id}"
        r = requests.get(url, headers=HEADERS, timeout=6)
        if r.status_code != 200 or not r.text:
            return []
        goals = []
        blocks = r.text.split("~III÷")
        h_cnt, a_cnt = 0, 0
        for b in blocks[1:]:
            fields = {}
            for item in b.split("¬"):
                if "÷" in item:
                    k, v = item.split("÷", 1)
                    fields[k] = v
            if fields.get("IK") == "Goal":
                minute = fields.get("IB", "?")
                side = fields.get("IA", "")
                if side == "1":
                    h_cnt += 1
                    goals.append(f"⚽ {minute}' Ev ({h_cnt}-{a_cnt})")
                elif side == "2":
                    a_cnt += 1
                    goals.append(f"⚽ {minute}' Dep ({h_cnt}-{a_cnt})")
        return goals
    except Exception:
        return []

@app.route("/api/history/<match_id>")
def api_history(match_id):
    try:
        conn = sqlite3.connect(DB_PATH, timeout=30.0, check_same_thread=False)
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        conn.row_factory = sqlite3.Row
        c = conn.cursor()
        c.execute("""
            SELECT minute, home_score, away_score, xg_h, xg_a, mom_h, mom_a, tempo_h, tempo_a, mft_h, mft_a, mft_total
            FROM snapshots
            WHERE match_id = ?
            ORDER BY ts ASC LIMIT 120
        """, (match_id,))
        all_rows = [dict(r) for r in c.fetchall()]
        
        goals = []
        prev_h, prev_a = 0, 0
        for idx, r in enumerate(all_rows):
            h, a = r["home_score"], r["away_score"]
            if idx == 0:
                if h > 0 or a > 0:
                    goals.append(f"⚽ İlk kayıt öncesi ({h}-{a})")
            else:
                if h > prev_h:
                    goals.append(f"⚽ {r['minute']}' Ev ({h}-{a})")
                if a > prev_a:
                    goals.append(f"⚽ {r['minute']}' Dep ({h}-{a})")
            prev_h, prev_a = h, a

        conn.close()
        real_goals = get_real_goal_minutes(match_id)
        final_goals = real_goals if real_goals else goals
        return jsonify({"history": all_rows[-30:], "goals": final_goals})
    except Exception:
        return jsonify([])

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5055))
    app.run(host="0.0.0.0", port=port)
