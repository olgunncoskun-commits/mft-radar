import os
import re
import time
import sqlite3

import glob as _glob

def _purge_corrupt_db():
    for db_file in _glob.glob("*.db*"):
        try:
            os.remove(db_file)
        except Exception:
            pass

def _verify_sqlite_health():
    for db_file in _glob.glob("*.db"):
        try:
            conn = sqlite3.connect(db_file, timeout=10)
            res = conn.execute("PRAGMA integrity_check;").fetchone()
            conn.close()
            if not res or res[0] != "ok":
                _purge_corrupt_db()
                break
        except Exception:
            _purge_corrupt_db()
            break

_verify_sqlite_health()

def _enable_wal():
    for db_f in _glob.glob("*.db"):
        try:
            c = sqlite3.connect(db_f, timeout=30)
            c.execute("PRAGMA journal_mode=WAL;")
            c.execute("PRAGMA synchronous=NORMAL;")
            c.close()
        except Exception:
            pass

_enable_wal()

import threading
import requests
from datetime import datetime, timedelta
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
            minute_text TEXT,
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
                        minute_text = f"{minute}'"
                    elif status_code in ("38", "46") or elapsed >= 46:
                        minute = 45
                        minute_text = "İY"
                    else:
                        minute = min(45, elapsed)
                        minute_text = f"{minute}'"
                    matches.append({
                        "id": m_id, "home": home, "away": away,
                        "league": league, "hs": hs, "as": as_,
                        "minute": minute, "minute_text": minute_text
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
    hosts = ["https://global.flashscore.ninja", "https://d.flashscore.ninja", "https://2.flashscore.ninja"]
    r = None
    for h in hosts:
        try:
            cand = requests.get(f"{h}/2/x/feed/df_st_1_{match_id}?_t={int(time.time()*1000)}", headers={**HEADERS, "Cache-Control": "no-cache", "Pragma": "no-cache"}, timeout=7)
            if cand.status_code == 200 and len(cand.text) >= 20:
                r = cand
                break
        except Exception:
            continue
    if r is None:
        return stats
    try:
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
            if "expected goals" in name or re.search(r"\bxg\b", name):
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


def fast_score_loop():
    while True:
        try:
            r = None
            for h in ["https://global.flashscore.ninja", "https://d.flashscore.ninja", "https://2.flashscore.ninja"]:
                try:
                    cand = requests.get(
                        f"{h}/2/x/feed/f_1_0_3_en_1?_t={int(time.time()*1000)}",
                        headers={**HEADERS, "Cache-Control": "no-cache", "Pragma": "no-cache"},
                        timeout=6,
                    )
                    if cand.status_code == 200 and len(cand.text) > 50:
                        r = cand
                        break
                except Exception:
                    continue
            if r is not None:
                live_list = parse_fs_feed(r.text)
                if live_list:
                    conn = sqlite3.connect("mft_data.db", timeout=10)
                    c = conn.cursor()
                    now_ts = int(time.time())
                    for m in live_list:
                        mid = m.get("match_id")
                        if not mid:
                            continue
                        hs = int(m.get("home_score") or 0)
                        as_ = int(m.get("away_score") or 0)
                        mn = int(m.get("minute") or 0)
                        mt = str(m.get("minute_text") or "")
                        c.execute(
                            """
                            UPDATE snapshots
                            SET home_score = ?, away_score = ?, minute = ?, minute_text = ?, ts = ?
                            WHERE id = (SELECT MAX(id) FROM snapshots WHERE match_id = ?)
                            """,
                            (hs, as_, mn, mt, now_ts, mid),
                        )
                    conn.commit()
                    conn.close()
        except Exception:
            pass
        time.sleep(5)

def run_cycle():
    r = None
    for h in ["https://global.flashscore.ninja", "https://d.flashscore.ninja", "https://2.flashscore.ninja"]:
        try:
            cand = requests.get(f"{h}/2/x/feed/f_1_0_3_en_1?_t={int(time.time()*1000)}", headers={**HEADERS, "Cache-Control": "no-cache", "Pragma": "no-cache"}, timeout=10)
            if cand.status_code == 200 and len(cand.text) > 50:
                r = cand
                break
        except Exception:
            continue
    if r is None:
        return
    try:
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

    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=8) as _pool:
        _stats_list = list(_pool.map(lambda _m: get_fs_stats(_m["id"]), matches))

    live_ids = {str(m["id"]) for m in matches}
    # Canli listeden cikan (biten) maclari aninda MS olarak isaretle
    c.execute("SELECT DISTINCT match_id FROM snapshots WHERE ts >= ? AND (minute_text IS NULL OR minute_text != 'MS')", (now_ts - 600,))
    for (_old_mid,) in c.fetchall():
        if str(_old_mid) not in live_ids:
            c.execute("UPDATE snapshots SET minute_text = 'MS', minute = 90 WHERE match_id = ? AND ts >= ?", (str(_old_mid), now_ts - 600))

    for m, st in zip(matches, _stats_list):
        minute = m["minute"]
        m_txt = m.get("minute_text") or ("90+'" if minute >= 90 else f"{minute}'")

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

            diff = abs(mft_h - mft_a)
            advantage = "YOK"
            if mft_h - mft_a >= 8:
                advantage = "EV SAHİBİ"
            elif mft_a - mft_h >= 8:
                advantage = "DEPLASMAN"

            rel = int(min(96, max(45, 52 + (diff * 1.4) + (max(xg_delta_h, xg_delta_a) * 0.8) + (8 if minute >= 65 else 0))))
            goal_gap = abs(int(m["hs"]) - int(m["as"]))
            fresh_ok = (goal_gap <= 1) or (max(xg_delta_h, xg_delta_a) >= 2.8 and max(mom_delta_h, mom_delta_a) >= 1.5 and max(st["xg_h"], st["xg_a"]) >= 1.1)
            signal = 1 if (mft_total >= 58 and diff >= 10 and rel >= 78 and 20 <= minute <= 82 and fresh_ok) else 0

        c.execute('''
            INSERT INTO snapshots (
                match_id, ts, minute, minute_text, home_team, away_team, league,
                home_score, away_score, xg_h, xg_a, mom_h, mom_a,
                tempo_h, tempo_a, mft_h, mft_a, mft_total,
                xg_delta_h, xg_delta_a, mom_delta_h, mom_delta_a,
                reliability, advantage, signal,
                raw_xg_h, raw_xg_a, pos_h, pos_a, tot_s_h, tot_s_a,
                sot_h, sot_a, box_h, box_a, cor_h, cor_a, da_h, da_a
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        ''', (
            m["id"], now_ts, minute, m_txt, m["home"], m["away"], m["league"],
            m["hs"], m["as"], xg_comp_h, xg_comp_a, mom_comp_h, mom_comp_a,
            tempo_h, tempo_a, mft_h, mft_a, mft_total,
            xg_delta_h, xg_delta_a, mom_delta_h, mom_delta_a,
            rel, advantage, signal,
            st["xg_h"], st["xg_a"], st["pos_h"], st["pos_a"],
            st["tot_s_h"], st["tot_s_a"], st["sot_h"], st["sot_a"],
            st["box_h"], st["box_a"], st["cor_h"], st["cor_a"],
            st["da_h"], st["da_a"]
        ))

    c.execute("DELETE FROM snapshots WHERE ts < ?", (now_ts - 10800,))
    conn.commit()
    conn.close()
    try:
        with app.test_request_context('/api/matches'):
            api_matches()
    except Exception as _bg_e:
        print("BG_SYNC_ERR:", _bg_e)

def background_worker():
    init_db()
    while True:
        try:
            run_cycle()
        except Exception as e:
            print("Worker hata:", e)
        time.sleep(10)

init_db()
threading.Thread(target=background_worker, daemon=True).start()

@app.after_request
def add_no_cache(response):
    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    response.headers["Pragma"] = "no-cache"
    return response

@app.route("/sw.js")
def service_worker():
    from flask import send_from_directory, make_response
    resp = make_response(send_from_directory("static", "sw.js"))
    resp.headers["Content-Type"] = "application/javascript"
    resp.headers["Service-Worker-Allowed"] = "/"
    return resp


@app.route("/reset-db")
def reset_db_route():
    _purge_corrupt_db()
    if "init_db" in globals():
        init_db()
    return "DB_RESET_OK", 200

@app.route("/")
def index():
    return render_template("index.html")

@app.route("/ping")
def ping():
    return "OK", 200

def compute_xg_analytics(c, match_id, cur_row):
    try:
        raw_c = c.connection.cursor()
        raw_c.row_factory = None
        raw_c.execute("""
            SELECT ts, minute, home_score, away_score,
                   COALESCE(raw_xg_h, 0), COALESCE(raw_xg_a, 0),
                   COALESCE(mom_h, 0), COALESCE(mom_a, 0)
            FROM snapshots
            WHERE CAST(match_id AS TEXT) = ?
            ORDER BY ts ASC
        """, (str(match_id),))
        rows = raw_c.fetchall()
    except Exception:
        rows = []

    cur_min = int(cur_row.get("minute") or 0)
    tot_h = float(cur_row.get("raw_xg_h") or 0.0)
    tot_a = float(cur_row.get("raw_xg_a") or 0.0)
    cur_hs = int(cur_row.get("home_score") or 0)
    cur_as = int(cur_row.get("away_score") or 0)

    if not rows:
        return {
            "h1_xg_h": round(tot_h, 2), "h1_xg_a": round(tot_a, 2),
            "h2_xg_h": 0.0, "h2_xg_a": 0.0,
            "cyc15_h": round(tot_h, 2), "cyc15_a": round(tot_a, 2),
            "d10_h": 0.0, "d10_a": 0.0,
            "ng_mins": cur_min, "ng_xg_h": round(tot_h, 2), "ng_xg_a": round(tot_a, 2),
            "d5_h": 0.0, "d5_a": 0.0, "high_pressure": 0, "hp_side": "",
            "xg_timeline": [{"m": cur_min, "h": round(tot_h, 2), "a": round(tot_a, 2)}]
        }

    now_ts = int(rows[-1][0] or cur_row.get("ts") or int(time.time()))

    # 1. Yari / 2. Yari xG ayrimi
    ht_h, ht_a = tot_h, tot_a
    if cur_min > 45:
        for r in rows:
            if int(r[1] or 0) >= 45:
                ht_h = float(r[4] or 0.0)
                ht_a = float(r[5] or 0.0)
                break
    h1_xg_h = round(ht_h, 2)
    h1_xg_a = round(ht_a, 2)
    h2_xg_h = round(max(0.0, tot_h - ht_h), 2) if cur_min > 45 else 0.0
    h2_xg_a = round(max(0.0, tot_a - ht_a), 2) if cur_min > 45 else 0.0

    def get_xg_delta(sec_back, min_back):
        target_ts = now_ts - sec_back
        target_min = max(0, cur_min - min_back)
        base = rows[0]
        for r in rows:
            if int(r[0] or 0) <= target_ts or int(r[1] or 0) <= target_min:
                base = r
            else:
                break
        return round(max(0.0, tot_h - float(base[4] or 0.0)), 2), round(max(0.0, tot_a - float(base[5] or 0.0)), 2)

    cyc15_h, cyc15_a = get_xg_delta(900, 15)
    d10_h, d10_a = get_xg_delta(600, 10)
    d5_h, d5_a = get_xg_delta(300, 5)

    # Son golden sonraki xG ve dakika
    ng_base = rows[0]
    for r in reversed(rows):
        if int(r[2] or 0) != cur_hs or int(r[3] or 0) != cur_as:
            break
        ng_base = r
    ng_mins = max(0, cur_min - int(ng_base[1] or 0)) if (cur_hs + cur_as) > 0 else cur_min
    ng_xg_h = round(max(0.0, tot_h - float(ng_base[4] or 0.0)), 2) if (cur_hs + cur_as) > 0 else round(tot_h, 2)
    ng_xg_a = round(max(0.0, tot_a - float(ng_base[5] or 0.0)), 2) if (cur_hs + cur_as) > 0 else round(tot_a, 2)

    # Basamakli xG zaman cizelgesi (dakika bazli tekillestirilmis)
    by_min = {}
    for r in rows:
        m_val = int(r[1] or 0)
        by_min[m_val] = {"m": m_val, "h": round(float(r[4] or 0.0), 2), "a": round(float(r[5] or 0.0), 2)}
    by_min[cur_min] = {"m": cur_min, "h": round(tot_h, 2), "a": round(tot_a, 2)}
    xg_timeline = [by_min[k] for k in sorted(by_min.keys())]

    # 1Y Abluka Sinyali (15'-37' arasi erken tek tarafli baski + isabetli sut + xG)
    mft_h_v = float(cur_row.get("mft_h") or 0.0)
    mft_a_v = float(cur_row.get("mft_a") or 0.0)
    sot_h_v = int(cur_row.get("sot_h") or 0)
    sot_a_v = int(cur_row.get("sot_a") or 0)
    rel_v = int(cur_row.get("reliability") or 0)
    slope_h = round(float(cur_row.get("xg_delta_h") or 0) + float(cur_row.get("mom_delta_h") or 0), 1)
    slope_a = round(float(cur_row.get("xg_delta_a") or 0) + float(cur_row.get("mom_delta_a") or 0), 1)
    pace_tot = round((float(cur_row.get("tempo_h") or 0) + float(cur_row.get("tempo_a") or 0)) / 14.0, 2)

    abluka_1y = 0
    abluka_side = ""
    if 15 <= cur_min <= 37 and cur_hs == cur_as and rel_v >= 80:
        if (mft_h_v - mft_a_v) >= 18.0 and mft_h_v >= 28.0 and sot_h_v >= 2 and tot_h >= 0.30 and slope_h >= 1.5:
            abluka_1y = 1
            abluka_side = f"EV ({cur_row.get('home_team', 'Ev')})"
        elif (mft_a_v - mft_h_v) >= 18.0 and mft_a_v >= 28.0 and sot_a_v >= 2 and tot_a >= 0.30 and slope_a >= 1.5:
            abluka_1y = 1
            abluka_side = f"DEP ({cur_row.get('away_team', 'Dep')})"

    return {
        "h1_xg_h": h1_xg_h, "h1_xg_a": h1_xg_a,
        "h2_xg_h": h2_xg_h, "h2_xg_a": h2_xg_a,
        "cyc15_h": cyc15_h, "cyc15_a": cyc15_a,
        "d10_h": d10_h, "d10_a": d10_a,
        "ng_mins": ng_mins, "ng_xg_h": ng_xg_h, "ng_xg_a": ng_xg_a,
        "d5_h": d5_h, "d5_a": d5_a,
        "abluka_1y": abluka_1y,
        "abluka_side": abluka_side,
        "pace_total": pace_tot,
        "mft_slope": max(slope_h, slope_a),
        "xg_timeline": xg_timeline
    }



import subprocess

def send_android_notification(match_id, sig_window, sig_tier, minute, home_team, away_team):
    try:
        icon = "👑" if sig_tier == "ULTRA" else ("⚡" if sig_tier == "1Y_ABLUKA" else "💎")
        title = f"{icon} {sig_window} • {minute}'"
        content = f"{home_team} - {away_team}"
        nid = f"golradar_{match_id}_{sig_tier}"
        subprocess.Popen([
            "termux-notification",
            "--id", nid,
            "--title", title,
            "--content", content,
            "--priority", "high",
            "--vibrate", "300,150,300",
            "--action", "am start -a android.intent.action.VIEW -d http://127.0.0.1:5055"
        ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception as e:
        print("NOTIF_ERR:", e)

import threading
_tracker_lock = threading.Lock()

def ensure_signal_table(conn):
    c = conn.cursor()
    c.execute("""
        CREATE TABLE IF NOT EXISTS signal_tracker (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            match_id TEXT,
            league TEXT,
            home_team TEXT,
            away_team TEXT,
            sig_min INTEGER,
            sig_score TEXT,
            hp_side TEXT,
            status TEXT DEFAULT 'ACTIVE',
            goal_min INTEGER,
            goal_score TEXT,
            created_ts INTEGER,
            signal_window TEXT DEFAULT 'PREMİUM SİNYAL',
            signal_tier TEXT DEFAULT 'PREMIUM'
        )
    """)
    for col in ("signal_window", "signal_tier"):
        try:
            c.execute(f"ALTER TABLE signal_tracker ADD COLUMN {col} TEXT")
        except Exception:
            pass
    conn.commit()

def update_signal_tracker(conn, rows):
    ensure_signal_table(conn)
    c = conn.cursor()
    now_ts = int(time.time())
    c.execute("SELECT id, match_id, sig_min, sig_score, signal_tier FROM signal_tracker WHERE status='ACTIVE'")
    active_rows = c.fetchall()
    active_map = {str(r[1]): r for r in active_rows}
    live_map = {str(m.get("match_id")): m for m in rows}

    # Aktif sinyalleri guncelle (WON / EXPIRED)
    for mid, rec in active_map.items():
        rec_id, _, sig_min, sig_score, sig_tier = rec
        try:
            sh0, sa0 = [int(x) for x in str(sig_score or "0-0").split("-")]
        except Exception:
            sh0, sa0 = 0, 0
        lm = live_map.get(mid)
        if not lm:
            # Yayindan dustuyse bitmis say
            c.execute("UPDATE signal_tracker SET status='EXPIRED' WHERE id=?", (rec_id,))
            continue
        cur_hs = int(lm.get("home_score") or 0)
        cur_as = int(lm.get("away_score") or 0)
        cur_min = int(lm.get("minute") or 0)
        m_txt = str(lm.get("minute_text") or "").upper()

        if (cur_hs + cur_as) > (sh0 + sa0):
            # Gol geldi -> gercek gol dakikasini cek
            g_min = cur_min
            try:
                rgs = get_real_goal_minutes(mid)
                if rgs:
                    mm = re.search(r"(\d+)", rgs[-1])
                    if mm:
                        g_min = int(mm.group(1))
            except Exception:
                pass
            c.execute(
                "UPDATE signal_tracker SET status='WON', goal_min=?, goal_score=? WHERE id=?",
                (g_min, f"{cur_hs}-{cur_as}", rec_id)
            )
        elif m_txt == "MS" or cur_min >= 90:
            c.execute("UPDATE signal_tracker SET status='EXPIRED' WHERE id=?", (rec_id,))
        elif sig_tier == "1Y_ABLUKA" and (cur_min >= 46 or m_txt in ("IY", "HT")):
            c.execute("UPDATE signal_tracker SET status='EXPIRED' WHERE id=?", (rec_id,))

    # Yeni sinyal uretilen maclari takibe al
    for m in rows:
        mid = str(m.get("match_id"))
        if mid in active_map:
            continue
        if int(m.get("high_pressure") or 0) == 1 or int(m.get("signal") or 0) == 1:
            _stier = m.get("signal_tier") or "PREMIUM"
            c.execute("SELECT 1 FROM signal_tracker WHERE match_id=? AND COALESCE(signal_tier, 'PREMIUM')=?", (mid, _stier))
            if c.fetchone():
                continue
            hs = int(m.get("home_score") or 0)
            as_ = int(m.get("away_score") or 0)
            c.execute("""
                INSERT INTO signal_tracker (
                    match_id, league, home_team, away_team, sig_min, sig_score,
                    hp_side, status, created_ts, signal_window, signal_tier
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?)
            """, (
                mid, m.get("league", ""), m.get("home_team", ""), m.get("away_team", ""),
                int(m.get("minute") or 0), f"{hs}-{as_}",
                m.get("hp_side") or m.get("advantage") or "",
                "ACTIVE", now_ts,
                m.get("signal_window") or "PREMİUM SİNYAL",
                m.get("signal_tier") or "PREMIUM"
            ))
            send_android_notification(
                mid,
                m.get("signal_window") or "PREMİUM SİNYAL",
                m.get("signal_tier") or "PREMIUM",
                int(m.get("minute") or 0),
                m.get("home_team", ""),
                m.get("away_team", "")
            )
    conn.commit()

@app.route("/api/signals_stats")
def api_signals_stats():
    conn = sqlite3.connect(DB_PATH)
    ensure_signal_table(conn)
    c = conn.cursor()
    cutoff_24h = int(time.time()) - 86400
    c.execute("SELECT COUNT(*) FROM signal_tracker WHERE created_ts>=? AND status='WON'", (cutoff_24h,))
    won_today = c.fetchone()[0]
    c.execute("SELECT COUNT(*) FROM signal_tracker WHERE created_ts>=? AND status IN ('WON', 'EXPIRED')", (cutoff_24h,))
    closed_today = c.fetchone()[0]
    c.execute("SELECT COUNT(*) FROM signal_tracker WHERE status='ACTIVE'")
    active_cnt = c.fetchone()[0]
    rate = int(round((won_today / closed_today) * 100)) if closed_today > 0 else 0
    c.execute("""
        SELECT id, league, home_team, away_team, sig_min, sig_score, hp_side, status, goal_min, goal_score,
               COALESCE(signal_window, 'PREMİUM SİNYAL'), COALESCE(signal_tier, 'PREMIUM')
        FROM signal_tracker
        WHERE created_ts >= ? AND status IN ('WON', 'EXPIRED')
        ORDER BY id DESC
    """, (cutoff_24h,))
    won_list = []
    for r in c.fetchall():
        won_list.append({
            "id": r[0], "league": r[1], "home_team": r[2], "away_team": r[3],
            "sig_min": r[4], "sig_score": r[5], "hp_side": r[6],
            "status": r[7], "goal_min": r[8], "goal_score": r[9],
            "signal_window": r[10], "signal_tier": r[11]
        })
    conn.close()
    return jsonify({
        "won_today": won_today,
        "closed_today": closed_today,
        "active_cnt": active_cnt,
        "active_today": active_cnt,
        "rate": rate,
        "won_list": won_list
    })

@app.route("/api/matches")
def api_matches():
    try:
        conn = sqlite3.connect(DB_PATH, timeout=30.0, check_same_thread=False)
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        conn.row_factory = sqlite3.Row
        c = conn.cursor()
        cutoff_ts = int(time.time()) - 180
        c.execute("""
            SELECT s.* FROM snapshots s
            INNER JOIN (
                SELECT match_id, MAX(ts) AS max_ts
                FROM snapshots
                WHERE ts >= ?
                GROUP BY match_id
            ) latest ON s.match_id = latest.match_id AND s.ts = latest.max_ts
            ORDER BY s.signal DESC, s.reliability DESC, s.mft_total DESC
        """, (cutoff_ts,))
        rows = []
        for r in c.fetchall():
            d = dict(r)
            d.update(compute_xg_analytics(c, d["match_id"], d))
            rows.append(d)
        try:
            c.execute("SELECT DISTINCT match_id FROM signal_tracker WHERE status='WON'")
            won_mids = {str(r[0]) for r in c.fetchall()}
            c.execute("SELECT match_id, sig_min, hp_side, signal_window, signal_tier FROM signal_tracker WHERE status='ACTIVE'")
            active_sig_map = {
                str(r[0]): {
                    "sig_min": r[1],
                    "hp_side": r[2] or "",
                    "signal_window": r[3] or "PREMİUM SİNYAL",
                    "signal_tier": r[4] or "PREMIUM",
                }
                for r in c.fetchall()
            }
        except Exception:
            won_mids = set()
            active_sig_map = {}

        # Mevcut tabloda eksik kolon varsa sessizce ekle
        for _col in ("signal_window", "signal_tier"):
            try:
                c.execute(f"ALTER TABLE signal_tracker ADD COLUMN {_col} TEXT")
                conn.commit()
            except Exception:
                pass

        for _r in rows:
            _mid = str(_r.get("match_id"))
            _min = int(_r.get("minute") or 0)
            _age = int(time.time()) - int(_r.get("ts") or 0)
            if _age >= 150:
                _r["minute_text"] = "MS"
            elif _min >= 90 and _r.get("minute_text") != "MS":
                _r["minute_text"] = "90+'"
            elif not _r.get("minute_text"):
                _r["minute_text"] = f"{_min}'"

            is_ms = (_r.get("minute_text") == "MS")
            _is_1y_sig = (_r.get("signal_tier") == "1Y_ABLUKA") or (_mid in active_sig_map and active_sig_map[_mid].get("signal_tier") == "1Y_ABLUKA")
            _1y_ended = _is_1y_sig and (_min >= 46 or str(_r.get("minute_text") or "").upper() in ("IY", "HT"))

            if int(_r.get("signal") or 0) == 1 and int(_r.get("high_pressure") or 0) == 0 and _mid not in won_mids and not is_ms:
                _r["high_pressure"] = 1
                if not _r.get("hp_side"):
                    _r["hp_side"] = _r.get("advantage") or "BASKI"
                if not _r.get("signal_window"):
                    _r["signal_window"] = "PREMİUM SİNYAL"
                if not _r.get("signal_tier"):
                    _r["signal_tier"] = "PREMIUM"

            # Son 3 dakika icinde gol olmussa golun kendi istatistik sicramasina hayalet sinyal uretme
            _recent_goal = False
            if _mid not in active_sig_map and (int(_r.get("high_pressure") or 0) == 1 or int(_r.get("signal") or 0) == 1 or _r.get("abluka_1y") == 1):
                try:
                    _rgs = get_real_goal_minutes(_mid)
                    if _rgs:
                        _gm = re.search(r"(\d+)", _rgs[-1])
                        if _gm and abs(_min - int(_gm.group(1))) <= 3:
                            _recent_goal = True
                except Exception:
                    pass
            if _recent_goal:
                _r["high_pressure"] = 0
                _r["signal"] = 0
                _r["abluka_1y"] = 0

            # BASKIN MFT & CEZA SAHASI ABLUKASI (Al-Ahli tipi mutlak ustunluk)
            _mft_h = float(_r.get("mft_h") or 0)
            _mft_a = float(_r.get("mft_a") or 0)
            _mft_diff = abs(_mft_h - _mft_a)
            _rel = int(_r.get("reliability") or 0)
            _box_dom = max(int(_r.get("box_h") or 0), int(_r.get("box_a") or 0))
            _sot_dom = max(int(_r.get("sot_h") or 0), int(_r.get("sot_a") or 0))
            _score_diff = abs(int(_r.get("home_score") or 0) - int(_r.get("away_score") or 0))
            if (
                int(_r.get("signal") or 0) == 1
                and _mid not in won_mids
                and not is_ms
                and "İY" not in str(_r.get("minute_text") or "").upper()
                and 50 <= _min <= 84
                and _score_diff <= 1
                and max(_mft_h, _mft_a) >= 58
                and _mft_diff >= 22
                and _rel >= 88
                and (_box_dom >= 10 or _sot_dom >= 7)
            ):
                _r["high_pressure"] = 1
                if not _r.get("signal_window"):
                    _r["signal_window"] = "BASKIN MFT SİNYALİ"
                if not _r.get("signal_tier"):
                    _r["signal_tier"] = "ULTRA"

            if _r.get("abluka_1y") == 1 and _mid not in won_mids and not is_ms:
                _r["high_pressure"] = 1
                _r["signal"] = 1
                _r["hp_side"] = _r.get("abluka_side") or _r.get("advantage")
                _r["signal_window"] = "1Y ABLUKA SİNYALİ"
                _r["signal_tier"] = "1Y_ABLUKA"

            if _mid in won_mids or is_ms or _1y_ended:
                # Gol geldiyse (WON) veya mac bittiyse (MS) Sinyaller sekmesinden kaldir
                _r["high_pressure"] = 0
                _r["signal"] = 0
            elif _mid in active_sig_map:
                # 10'-82' arasi sinyal almis mac: arka planda degerler olculmeye devam eder, mac bitene veya gol olana kadar Sinyaller sekmesinde kilitli kalir
                _saved = active_sig_map[_mid]
                _r["high_pressure"] = 1
                _r["signal"] = 1
                if not _r.get("hp_side"):
                    _r["hp_side"] = _saved["hp_side"]
                if not _r.get("signal_window"):
                    _r["signal_window"] = _saved["signal_window"]
                if not _r.get("signal_tier"):
                    _r["signal_tier"] = _saved["signal_tier"]
            elif _min >= 83:
                # 83'ten sonra sifirdan yeni sinyal uretme
                _r["high_pressure"] = 0
                _r["signal"] = 0
        for _r in rows:
            _mid = str(_r.get("match_id"))
            if _mid in active_sig_map or int(_r.get("high_pressure") or 0) == 1:
                try:
                    _rg = get_real_goal_minutes(_mid)
                    if _rg:
                        _msc = re.search(r"\((\d+)-(\d+)\)", _rg[-1])
                        if _msc:
                            _gh, _ga = int(_msc.group(1)), int(_msc.group(2))
                            _r["home_score"] = max(int(_r.get("home_score") or 0), _gh)
                            _r["away_score"] = max(int(_r.get("away_score") or 0), _ga)
                except Exception:
                    pass
        rows.sort(key=lambda x: (1 if x.get("signal_tier") == "ULTRA" else 0, x.get("high_pressure", 0), x.get("signal", 0), x.get("reliability", 0), x.get("mft_total", 0)), reverse=True)
        try:
            with _tracker_lock:
                update_signal_tracker(conn, rows)
        except Exception as _e:
            print("TRACKER_ERR:", _e)
        conn.close()
        if len(rows) == 0:
            try:
                threading.Thread(target=update_loop_once if 'update_loop_once' in globals() else lambda: None, daemon=True).start()
            except Exception:
                pass
        return jsonify(rows)
    except Exception as e:
        return jsonify({"error": str(e)}), 200

def get_real_goal_minutes(match_id):
    try:
        ts_bust = int(time.time() * 1000)
        raw_txt = ""
        for host in ("global.flashscore.ninja", "d.flashscore.com", "local-global.flashscore.ninja"):
            try:
                url = f"https://{host}/2/x/feed/df_sui_1_{match_id}?_t={ts_bust}"
                hdrs = {**HEADERS, "Cache-Control": "no-cache", "Pragma": "no-cache"}
                r = requests.get(url, headers=hdrs, timeout=5)
                if r.status_code == 200 and r.text and "~III÷" in r.text:
                    raw_txt = r.text
                    break
            except Exception:
                continue
        if not raw_txt:
            return []
        raw_events = []
        blocks = raw_txt.split("~III÷")
        for idx, b in enumerate(blocks[1:]):
            fields = {}
            for item in b.split("¬"):
                if "÷" in item:
                    k, v = item.split("÷", 1)
                    fields[k] = v
            if fields.get("IK") == "Goal":
                m_str = str(fields.get("IB", "0")).replace("'", "").strip()
                parts = m_str.split("+")
                base_m = int(re.sub(r"\D", "", parts[0]) or 0)
                extra_m = int(re.sub(r"\D", "", parts[1]) or 0) if len(parts) > 1 else 0
                raw_events.append((base_m, extra_m, idx, m_str, fields.get("IA", "")))
        raw_events.sort(key=lambda x: (x[0], x[1], x[2]))
        goals = []
        h_cnt, a_cnt = 0, 0
        for _, _, _, m_str, side in raw_events:
            if side == "1":
                h_cnt += 1
                goals.append(f"⚽ {m_str}' Ev ({h_cnt}-{a_cnt})")
            elif side == "2":
                a_cnt += 1
                goals.append(f"⚽ {m_str}' Dep ({h_cnt}-{a_cnt})")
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
        
        db_goals = []
        prev_h, prev_a = 0, 0
        for idx, r in enumerate(all_rows):
            h, a = r["home_score"], r["away_score"]
            if idx > 0:
                if h > prev_h:
                    db_goals.append(f"⚽ {r['minute']}' Ev ({h}-{a})")
                if a > prev_a:
                    db_goals.append(f"⚽ {r['minute']}' Dep ({h}-{a})")
            prev_h, prev_a = h, a

        real_goals = get_real_goal_minutes(match_id)
        final_goals = real_goals if real_goals else db_goals
        live_hs = all_rows[-1]["home_score"] if all_rows else 0
        live_as = all_rows[-1]["away_score"] if all_rows else 0
        if real_goals:
            m_sc = re.search(r"\((\d+)-(\d+)\)", real_goals[-1])
            if m_sc:
                gh, ga = int(m_sc.group(1)), int(m_sc.group(2))
                if gh > live_hs or ga > live_as:
                    live_hs = max(live_hs, gh)
                    live_as = max(live_as, ga)
                    c.execute(
                        "UPDATE snapshots SET home_score = ?, away_score = ? WHERE id = (SELECT id FROM snapshots WHERE match_id = ? ORDER BY ts DESC LIMIT 1)",
                        (live_hs, live_as, match_id),
                    )
                    conn.commit()
                    if all_rows:
                        all_rows[-1]["home_score"] = live_hs
                        all_rows[-1]["away_score"] = live_as
        conn.close()
        return jsonify({
            "history": all_rows[-30:],
            "goals": final_goals,
            "home_score": live_hs,
            "away_score": live_as,
        })
    except Exception:
        return jsonify([])

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5055))
    app.run(host="0.0.0.0", port=port)
