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
    hosts = ["https://global.flashscore.ninja", "https://d.flashscore.ninja", "https://2.flashscore.ninja"]
    r = None
    for h in hosts:
        try:
            cand = requests.get(f"{h}/2/x/feed/df_st_1_{match_id}", headers=HEADERS, timeout=7)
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

def run_cycle():
    r = None
    for h in ["https://global.flashscore.ninja", "https://d.flashscore.ninja", "https://2.flashscore.ninja"]:
        try:
            cand = requests.get(f"{h}/2/x/feed/f_1_0_3_en_1", headers=HEADERS, timeout=10)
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

            diff = abs(mft_h - mft_a)
            advantage = "YOK"
            if mft_h - mft_a >= 8:
                advantage = "EV SAHİBİ"
            elif mft_a - mft_h >= 8:
                advantage = "DEPLASMAN"

            rel = int(min(96, max(45, 52 + (diff * 1.4) + (max(xg_delta_h, xg_delta_a) * 0.8) + (8 if minute >= 65 else 0))))
            signal = 1 if (mft_total >= 55 and diff >= 9 and rel >= 76 and 20 <= minute <= 85) else 0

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
        c.execute("""
            SELECT ts, minute, home_score, away_score, raw_xg_h, raw_xg_a, mom_h, mom_a
            FROM snapshots
            WHERE match_id = ?
            ORDER BY ts ASC
        """, (match_id,))
        rows = c.fetchall()
    except Exception:
        rows = []

    now_ts = cur_row.get("ts", int(time.time()))
    cur_min = cur_row.get("minute", 0)
    tot_h = float(cur_row.get("raw_xg_h") or 0.0)
    tot_a = float(cur_row.get("raw_xg_a") or 0.0)
    cur_hs = int(cur_row.get("home_score") or 0)
    cur_as = int(cur_row.get("away_score") or 0)

    if not rows:
        return {
            "h1_xg_h": tot_h, "h1_xg_a": tot_a, "h2_xg_h": 0.0, "h2_xg_a": 0.0,
            "cyc15_h": 0.0, "cyc15_a": 0.0, "d10_h": 0.0, "d10_a": 0.0,
            "ng_mins": cur_min, "ng_xg_h": tot_h, "ng_xg_a": tot_a,
            "d5_h": 0.0, "d5_a": 0.0, "high_pressure": 0, "hp_side": "",
            "xg_timeline": [{"m": cur_min, "h": round(tot_h, 2), "a": round(tot_a, 2)}]
        }

    # 1. Yari / 2. Yari xG ayrimi
    ht_h, ht_a = tot_h, tot_a
    if cur_min > 45:
        for r in rows:
            if r[1] >= 45:
                ht_h = float(r[4] or 0.0)
                ht_a = float(r[5] or 0.0)
                break
    h1_xg_h = round(ht_h, 2)
    h1_xg_a = round(ht_a, 2)
    h2_xg_h = round(max(0.0, tot_h - ht_h), 2) if cur_min > 45 else 0.0
    h2_xg_a = round(max(0.0, tot_a - ht_a), 2) if cur_min > 45 else 0.0

    def get_delta(sec_back):
        target_ts = now_ts - sec_back
        base = rows[0]
        for r in rows:
            if r[0] <= target_ts:
                base = r
            else:
                break
        if now_ts - rows[0][0] < 45:
            return 0.0, 0.0, 0.0, 0.0
        dx_h = max(0.0, tot_h - float(base[4] or 0.0))
        dx_a = max(0.0, tot_a - float(base[5] or 0.0))
        dm_h = max(0.0, float(cur_row.get("mom_h") or 0.0) - float(base[6] or 0.0))
        dm_a = max(0.0, float(cur_row.get("mom_a") or 0.0) - float(base[7] or 0.0))
        return round(dx_h, 2), round(dx_a, 2), round(dm_h, 1), round(dm_a, 1)

    cyc15_h, cyc15_a, _, _ = get_delta(900)
    d10_h, d10_a, dm10_h, dm10_a = get_delta(600)
    d5_h, d5_a, dm5_h, dm5_a = get_delta(300)

    # Sonraki Gol (Son golden sonraki pencere)
    last_goal_row = None
    for r in rows:
        if int(r[2] or 0) == cur_hs and int(r[3] or 0) == cur_as:
            last_goal_row = r
            break

    if last_goal_row and (cur_hs > 0 or cur_as > 0):
        ng_mins = max(0, cur_min - int(last_goal_row[1] or 0))
        ng_xg_h = round(max(0.0, tot_h - float(last_goal_row[4] or 0.0)), 2)
        ng_xg_a = round(max(0.0, tot_a - float(last_goal_row[5] or 0.0)), 2)
    else:
        ng_mins = cur_min
        ng_xg_h = round(tot_h, 2)
        ng_xg_a = round(tot_a, 2)

    # 5dk Delta Sonraki Gol penceresini asmasin
    d5_h = min(d5_h, ng_xg_h)
    d5_a = min(d5_a, ng_xg_a)

    # Yuksek Gol Baskisi ("Gol Geldi Gelecek") Tespiti (Shutli MFT + xG + Momentum hibrit esik)
    # --- YAPISAL VE SONMEYEN GOL BASKISI MOTORU (V4.4 SHUTLI SG xG PATLAMASI + KALICI TEMPO) ---
    high_pressure = 0
    hp_side = ""
    signal_window = ""

    mft_h = float(cur_row.get("mft_h") or 0.0)
    mft_a = float(cur_row.get("mft_a") or 0.0)
    mft_tot = float(cur_row.get("mft_total") or 0.0)
    mft_avg = round(mft_tot / 2.0, 1)
    rel = int(cur_row.get("reliability") or 0)

    tot_s_h = int(cur_row.get("tot_s_h") or 0)
    tot_s_a = int(cur_row.get("tot_s_a") or 0)
    sot_h = int(cur_row.get("sot_h") or 0)
    sot_a = int(cur_row.get("sot_a") or 0)
    box_h = int(cur_row.get("box_h") or 0)
    box_a = int(cur_row.get("box_a") or 0)
    cor_h = int(cur_row.get("cor_h") or 0)
    cor_a = int(cur_row.get("cor_a") or 0)
    da_h = int(cur_row.get("da_h") or 0)
    da_a = int(cur_row.get("da_a") or 0)

    # 1. Yapisal Tempo Hizi (Aksiyon / Dakika)
    eff_min = max(1, cur_min)
    act_h = tot_s_h + (box_h * 1.2) + (sot_h * 1.5) + cor_h + (da_h * 0.25)
    act_a = tot_s_a + (box_a * 1.2) + (sot_a * 1.5) + cor_a + (da_a * 0.25)
    pace_h = act_h / eff_min
    pace_a = act_a / eff_min
    total_pace = round(pace_h + pace_a, 2)

    b10_ref = base10 if 'base10' in locals() and base10 else None
    has_b10 = b10_ref is not None and int(b10_ref.get("minute") or 0) < cur_min
    b10_s_h = int(b10_ref.get("tot_s_h") or 0) if has_b10 else tot_s_h
    b10_s_a = int(b10_ref.get("tot_s_a") or 0) if has_b10 else tot_s_a
    b10_box_h = int(b10_ref.get("box_h") or 0) if has_b10 else box_h
    b10_box_a = int(b10_ref.get("box_a") or 0) if has_b10 else box_a
    b10_cor_h = int(b10_ref.get("cor_h") or 0) if has_b10 else cor_h
    b10_cor_a = int(b10_ref.get("cor_a") or 0) if has_b10 else cor_a

    d10_act_h = (tot_s_h - b10_s_h) + (box_h - b10_box_h) + (cor_h - b10_cor_h) if has_b10 else 0
    d10_act_a = (tot_s_a - b10_s_a) + (box_a - b10_box_a) + (cor_a - b10_cor_a) if has_b10 else 0

    # 5dk Delta xG kontrolu (varsa d5_h / d5_a kullan)
    d5_xg_h = float(cur_row.get("d5_h") or 0.0)
    d5_xg_a = float(cur_row.get("d5_a") or 0.0)

    # 2. Shutli Tarzi MFT Egri Kirilmasi & Dikey Sicrama Analizi
    prev_snap = dict(snaps[-2]) if ('snaps' in locals() and len(snaps) >= 2) else None
    mft_slope = 0.0
    prev_ok = True
    if prev_snap:
        p_mft = float(prev_snap.get("mft_total") or 0.0)
        mft_slope = round(mft_tot - p_mft, 1)
        prev_ok = (p_mft >= 70) or (mft_slope >= 2.5)

    # Shutli Dikey Kirilma (MFT >= 90 ve egri +5 puan yukari kirdiysa)
    mft_breakout = (mft_tot >= 90 or mft_avg >= 45.0) and (mft_slope >= 5.0) and (rel >= 80)

    # Shutli "Sonraki Gol (SG) Kisa Pencere Patlamasi":
    # Genel tempo orta/dusuk (0.40+) olsa bile MFT >= 78, Guven >= %80 ve son 5-10 dk'da tek taraf >= +0.12 xG urettiyse
    sg_burst_h = (mft_tot >= 78 and rel >= 80 and mft_h >= 44 and total_pace >= 0.40) and (d5_xg_h >= 0.12 or d10_h >= 0.13)
    sg_burst_a = (mft_tot >= 78 and rel >= 80 and mft_a >= 44 and total_pace >= 0.40) and (d5_xg_a >= 0.12 or d10_a >= 0.13)

    h2_xg_sum = float(cur_row.get("h2_xg_h") or 0.0) + float(cur_row.get("h2_xg_a") or 0.0)

    # DENGELI KALITE ESIGI (%80 Guvenilirlik + 0.45 Tempo) VEYA SHUTLI DIKEY KIRILMA VEYA SG KISA PENCERE PATLAMASI
    high_h2_xg_quality = (cur_min >= 55 and mft_tot >= 72 and rel >= 80 and h2_xg_sum >= 0.85 and total_pace >= 0.38)
    base_quality = ((mft_tot >= 78 and rel >= 80 and total_pace >= 0.45 and prev_ok) or mft_breakout or sg_burst_h or sg_burst_a or high_h2_xg_quality)

    surge_h = (mft_h >= 42) and (
        (d10_h >= 0.13 or d5_xg_h >= 0.12 or d10_act_h >= 2 or mft_slope >= 2.0) or (mft_tot >= 86 and pace_h >= 0.28) or mft_breakout
    )
    surge_a = (mft_a >= 42) and (
        (d10_a >= 0.13 or d5_xg_a >= 0.12 or d10_act_a >= 2 or mft_slope >= 2.0) or (mft_tot >= 86 and pace_a >= 0.28) or mft_breakout
    )

    cooldown_ok = (cur_hs == 0 and cur_as == 0) or (ng_mins >= 2)

    # KESINTISIZ GOL SINYALI PENCERESI (1Y / 2Y DK SINIRI KALDIRILDI: 10' - 82')
    if 10 <= cur_min <= 82 and cooldown_ok and base_quality:
        half_tag = "1Y" if cur_min <= 45 else "2Y"
        if (surge_h or sg_burst_h) and (mft_h >= mft_a or pace_h > pace_a):
            high_pressure = 1
            signal_window = f"{half_tag} GOL"
            hp_side = f"{half_tag} • EV SAHİBİ"
        elif (surge_a or sg_burst_a):
            high_pressure = 1
            signal_window = f"{half_tag} GOL"
            hp_side = f"{half_tag} • DEPLASMAN"

    sig_val = 1 if high_pressure == 1 else 0

    return {
        **cur_row,
        "signal": sig_val,
        "high_pressure": high_pressure,
        "hp_side": hp_side,
        "signal_window": signal_window,
        "pace_total": total_pace,
        "mft_slope": mft_slope,
        "xg_timeline": timeline if "timeline" in locals() else []
    }



# --- SINYAL BASARI TAKIP MOTORU ---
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
            sig_tot_goals INTEGER,
            hp_side TEXT,
            status TEXT DEFAULT 'ACTIVE',
            goal_min INTEGER,
            goal_score TEXT,
            created_ts INTEGER,
            day_str TEXT
        )
    """)
    conn.commit()

_tracker_lock = threading.Lock()
def update_signal_tracker(conn, rows):
    ensure_signal_table(conn)
    c = conn.cursor()
    now_ts = int(time.time())
    day_str = time.strftime("%Y-%m-%d", time.localtime(now_ts + 3 * 3600))

    # 1. Yeni sinyalleri kaydet (ayni mac icin son 15 dk icinde aktif sinyal yoksa)
    for m in rows:
        if int(m.get("high_pressure") or 0) == 1 or int(m.get("signal") or 0) == 1:
            mid = str(m.get("match_id"))
            cur_min = int(m.get("minute") or 0)
            hs = int(m.get("home_score") or 0)
            as_ = int(m.get("away_score") or 0)
            tot_g = hs + as_
            c.execute("SELECT id, sig_min, status FROM signal_tracker WHERE match_id=? ORDER BY id DESC LIMIT 1", (mid,))
            prev = c.fetchone()
            if not prev or (prev[2] == 'EXPIRED' and cur_min - int(prev[1] or 0) >= 20):
                side = m.get("hp_side") or m.get("advantage") or "BASKI"
                c.execute("""
                    INSERT INTO signal_tracker (match_id, league, home_team, away_team, sig_min, sig_score, sig_tot_goals, hp_side, status, created_ts, day_str)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'ACTIVE', ?, ?)
                """, (mid, m.get("league", ""), m.get("home_team", ""), m.get("away_team", ""), cur_min, f"{hs}-{as_}", tot_g, side, now_ts, day_str))

    # 2. Aktif sinyalleri canli skorlarla karsilastir
    live_map = {str(m.get("match_id")): m for m in rows}
    c.execute("SELECT id, match_id, sig_min, sig_tot_goals, created_ts FROM signal_tracker WHERE status='ACTIVE'")
    actives = c.fetchall()
    for sid, mid, s_min, s_tot, c_ts in actives:
        if mid in live_map:
            lm = live_map[mid]
            cur_min = int(lm.get("minute") or s_min)
            hs = int(lm.get("home_score") or 0)
            as_ = int(lm.get("away_score") or 0)
            if (hs + as_) > int(s_tot):
                c.execute("""
                    UPDATE signal_tracker
                    SET status='WON', goal_min=?, goal_score=?
                    WHERE id=?
                """, (cur_min, f"{hs}-{as_}", sid))
            elif (int(s_min) <= 45 and cur_min > 45) or (cur_min >= 90) or (now_ts - int(c_ts)) > 2400:
                c.execute("UPDATE signal_tracker SET status='EXPIRED' WHERE id=?", (sid,))
        else:
            if (now_ts - int(c_ts)) > 1500:
                c.execute("UPDATE signal_tracker SET status='EXPIRED' WHERE id=?", (sid,))
    conn.commit()

@app.route("/api/signals_stats")
def api_signals_stats():
    conn = sqlite3.connect(DB_PATH)
    ensure_signal_table(conn)
    c = conn.cursor()
    day_str = time.strftime("%Y-%m-%d", time.localtime(int(time.time()) + 3 * 3600))
    cutoff_24h = int(time.time()) - 86400
    c.execute("SELECT COUNT(*) FROM signal_tracker WHERE created_ts>=? AND status='WON'", (cutoff_24h,))
    won_today = c.fetchone()[0]
    c.execute("SELECT COUNT(*) FROM signal_tracker WHERE created_ts>=? AND status IN ('WON', 'EXPIRED')", (cutoff_24h,))
    closed_today = c.fetchone()[0]
    c.execute("SELECT COUNT(*) FROM signal_tracker WHERE status='ACTIVE'")
    active_cnt = c.fetchone()[0]

    c.execute("""
        SELECT id, league, home_team, away_team, sig_min, sig_score, hp_side, status, goal_min, goal_score
        FROM signal_tracker
        WHERE status='WON'
        ORDER BY id DESC LIMIT 20
    """)
    won_list = [
        {
            "id": r[0], "league": r[1], "home_team": r[2], "away_team": r[3],
            "sig_min": r[4], "sig_score": r[5], "hp_side": r[6],
            "status": r[7], "goal_min": r[8], "goal_score": r[9]
        }
        for r in c.fetchall()
    ]
    conn.close()
    rate = round((won_today / closed_today) * 100) if closed_today > 0 else 0
    return jsonify({
        "won_today": won_today,
        "closed_today": closed_today,
        "active": active_cnt,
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
        cutoff_ts = int(time.time()) - 600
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
        except Exception:
            won_mids = set()
        for _r in rows:
            _mid = str(_r.get("match_id"))
            _min = int(_r.get("minute") or 0)
            if _mid in won_mids or _min >= 83:
                _r["high_pressure"] = 0
                _r["signal"] = 0
        rows.sort(key=lambda x: (x.get("high_pressure", 0), x.get("signal", 0), x.get("reliability", 0), x.get("mft_total", 0)), reverse=True)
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

        conn.close()
        real_goals = get_real_goal_minutes(match_id)
        final_goals = real_goals if real_goals else db_goals
        return jsonify({"history": all_rows[-30:], "goals": final_goals})
    except Exception:
        return jsonify([])

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5055))
    app.run(host="0.0.0.0", port=port)
