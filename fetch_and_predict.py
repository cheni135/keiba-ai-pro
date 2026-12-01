import os, re, urllib.parse
import pandas as pd
import numpy as np
from datetime import datetime, timedelta, timezone

JST = timezone(timedelta(hours=9))
now = datetime.now(JST)

def jra_waku(tot, uma):
    if tot <= 8: return uma
    ds = 9 - (tot - 8)
    return uma if uma < ds else ds + (uma - ds) // 2

s = chr(47)
rows = []
p_map = {"01":"札幌","02":"函館","03":"福島","04":"新潟","05":"東京","06":"中山","07":"中京","08":"京都","09":"阪神","10":"小倉"}
ng_words = {"データ","タイム","コース","ニュース","コラム","メニュー","ログイン","マイページ","コメント","レースメニュー","結果払戻","オッズ","パドック","調教","血統","掲示板","マイ馬メモ","お気に入り","トップ","一覧","栗東","美浦","厩舎","前走","単勝","人気","出馬表","予想","傾向","データベース"}

import subprocess
t_odds = int(subprocess.check_output(["git", "log", "-1", "--format=%ct", "odds_raw.txt"]).decode().strip() or 0)
t_sp = int(subprocess.check_output(["git", "log", "-1", "--format=%ct", "sp_raw.txt"]).decode().strip() or 0)
if os.getenv("GITHUB_EVENT_NAME") != "workflow_dispatch" and t_odds > t_sp and (t_odds - t_sp) < 120:


    raw_o = open("odds_raw.txt", "rb").read()
    chk_txt = raw_o.decode("utf-8", errors="ignore")
    if "単勝" not in chk_txt and "単勝" in raw_o.decode("euc-jp", errors="ignore"): chk_txt = raw_o.decode("euc-jp", errors="ignore")
    df_ex = pd.read_csv("latest_races.csv")
    k_codes = [ln.strip() for ln in open("target_kaisai.txt", encoding="utf-8") if re.fullmatch(r'\d{10}', ln.strip())] if os.path.exists("target_kaisai.txt") else []
    p_map_f = {'01':'札幌','02':'函館','03':'福島','04':'新潟','05':'東京','06':'中山','07':'中京','08':'京都','09':'阪神','10':'小倉'}
    o_blks = [b for b in chk_txt.split("<!-- RACE_SPLIT -->") if len(b.strip()) > 100]
    for idx_b, blk in enumerate(o_blks):
        c_idx, rnum = idx_b // 12, (idx_b % 12) + 1
        if c_idx >= len(k_codes): continue
        kc = k_codes[c_idx]
        k_label = f"{int(kc[6:8])}回{p_map_f.get(kc[4:6], '東京')}{int(kc[8:10])}日"
        o_flat = re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', blk))
        sec = o_flat.split("単勝・複勝", 1)[1] if "単勝・複勝" in o_flat else o_flat
        for om in re.finditer(r'\b([1-8])\s+([1-9]|1[0-8])\s+[ァ-ヶー・A-Za-z0-9]{2,15}\s+(\d{1,3}\.\d)\b', sec):
            u_no, o_v = int(om.group(2)), float(om.group(3))
            if 1.1 <= o_v <= 999.9:
                    mask = (df_ex["開催"] == k_label) & (df_ex["レース番号"] == rnum) & (df_ex["馬番"] == u_no)
                    df_ex.loc[mask, ["単勝オッズ", "実オッズ"]] = o_v
    tjk = {"ルメ":12,"モレイラ":13,"川田":11,"レーン":12,"デムー":10,"戸崎":8,"坂井":9,"横山武":8,"武豊":7,"松山":8,"菅原":6,"岩田望":7,"三浦":5,"鮫島":5,"団野":5,"西村":6,"北村友":5,"マーカンド":10}
    ro_arr = pd.to_numeric(df_ex["単勝オッズ"], errors="coerce").fillna(25.0).values
    base_mkt = np.where(ro_arr > 1.0, 86.0 - 11.5 * np.log(np.maximum(ro_arr, 1.1)), 52.0)
    jk_bonus = df_ex["騎手"].map(lambda x: next((v for k,v in tjk.items() if k in str(x)), 0) + (4 if "▲" in str(x) else (2 if "◇" in str(x) else (1 if "☆" in str(x) else 0)))).values
    waku_bonus = np.where(df_ex["馬場"]=="芝", (5 - df_ex["枠番"].values)*1.4, (df_ex["枠番"].values - 4)*1.1) + np.where(df_ex["脚質"].isin(["逃げ","先行"]), 3.5, -2.0)
    b_chk = np.where(df_ex["コース替わり"].fillna("")!="", 6.0, 0.0)
    df_ex["着順着差指数"] = np.round(np.clip(base_mkt + b_chk + df_ex["不利補正値"].fillna(0.0), 22, 95), 1)
    df_ex["ラップタイム指数"] = np.round(np.clip(base_mkt*0.85 + 8.0 + df_ex["クラス補正"].fillna(0.0)*0.4, 22, 95), 1)
    df_ex["厩舎騎手勝負度"] = np.round(np.clip(50.0 + jk_bonus*1.5 + np.where(df_ex["激変サイン"].fillna("")=="初ブリンカー", 6.0, 0.0), 25, 95), 1)
    df_ex["枠順展開適合"] = np.round(np.clip(50.0 + waku_bonus, 25, 92), 1)
    df_ex["調教指数"] = np.round(np.clip(base_mkt*0.4 + 32.0, 25, 94), 1)
    df_ex["能力スコア"] = np.round(np.clip(df_ex["着順着差指数"]*0.35 + df_ex["ラップタイム指数"]*0.22 + df_ex["厩舎騎手勝負度"]*0.16 + df_ex["枠順展開適合"]*0.12 + df_ex["調教指数"]*0.08 + df_ex["血統適性"]*0.07, 24, 94), 1)
    for _, g in df_ex.groupby(["開催","レース番号"]):
        ix = g.index.to_numpy()
        sc = g["能力スコア"].values
        e = np.exp((sc - np.mean(sc)) / 5.5)
        w = e / np.sum(e)
        t3 = np.clip(w*2.6 + 0.03, 0.02, 0.88)
        od = g["単勝オッズ"].values
        df_ex.loc[ix, "AI予測勝率"] = np.round(w*100, 1)
        df_ex.loc[ix, "AI予測3着内率"] = np.round(t3*100, 1)
        df_ex.loc[ix, "期待値スコア"] = np.round(((w*od*0.65) + (t3*(od*0.25+0.6)*0.35))*100, 1)
    df_ex["更新日時"] = now.strftime("%Y/%m/%d %H:%M")
    df_ex.to_csv("latest_races.csv", index=False, encoding="utf-8-sig")
    print("Fast odds-only update completed via SportsNavi!")

    raise SystemExit(0)

import urllib.request
_has_mon = os.path.exists("latest_races.csv") and any(int(m) % 3 == 0 and int(m) >= 3 for m in re.findall(r"(\d+)日", open("latest_races.csv", encoding="utf-8", errors="ignore").read()[:20000]))
if (now.weekday() in (2, 3)) or (now.weekday() == 1 and (not _has_mon or now.hour >= 12)) or (now.weekday() == 0 and not _has_mon and now.hour >= 12):
    try:
        d_ch = chr(46)
        hdr_c = {"User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X)"}
        sub_codes = []
        sp_u = f"https://race{d_ch}netkeiba{d_ch}com/special/index{d_ch}html"
        sp_h = urllib.request.urlopen(urllib.request.Request(sp_u, headers=hdr_c), timeout=10).read().decode("euc-jp", errors="ignore")
        raw_kcs = list(dict.fromkeys(r[:10] for r in re.findall(r"race_id=(\d{12})", sp_h)))
        by_pl = {}
        for kc in raw_kcs:
            by_pl.setdefault(kc[:8], []).append(kc)
        for p_k, d_list in by_pl.items():
            sub_codes.extend(sorted(d_list)[:2])
            kc = rid_s[:10]
            if kc not in sub_codes:
                sub_codes.append(kc)
        if not sub_codes:
            cal_u = f"https://race{d_ch}netkeiba{d_ch}com/top/calendar{d_ch}html?year={now.year}&month={now.month}"
            cal_h = urllib.request.urlopen(urllib.request.Request(cal_u, headers=hdr_c), timeout=10).read().decode("euc-jp", errors="ignore")
            found_c = sorted(set(re.findall(r"kaisai_date=(\d{8})", cal_h)))
            today_s = now.strftime("%Y%m%d")
            future_d = [d for d in found_c if d >= today_s][:3]
            for fd in future_d:
                su = f"https://race{d_ch}netkeiba{d_ch}com/top/race_list_sub{d_ch}html?kaisai_date={fd}"
                sh = urllib.request.urlopen(urllib.request.Request(su, headers=hdr_c), timeout=10).read().decode("euc-jp", errors="ignore")
                for kc in re.findall(r"race_id=(\d{10})", sh):
                    if kc not in sub_codes:
                        sub_codes.append(kc)
        if sub_codes:
            with open("target_kaisai.txt", "w", encoding="utf-8") as tf:
                tf.write("\n".join(sub_codes))
            print("Updated target_kaisai:", sub_codes)
    except Exception as e_cal:
        print("Cal update err:", e_cal)

k_codes = []
if os.path.exists("target_kaisai.txt"):
    with open("target_kaisai.txt", "r", encoding="utf-8", errors="ignore") as kf:
        k_codes = [ln.strip() for ln in kf if ln.strip().isdigit()]

import urllib.request
from concurrent.futures import ThreadPoolExecutor

def fetch_one_race(args):
    kc, rno = args
    rid = f"{kc}{rno:02d}"
    hdr = {"User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X)"}
    html_s, odds_s = "", ""
    d_c = chr(46)
    try:
        u1 = f"https://race{d_c}netkeiba{d_c}com/race/shutuba_past{d_c}html?race_id={rid}"
        b1 = urllib.request.urlopen(urllib.request.Request(u1, headers=hdr), timeout=10).read()
        html_s = b1.decode("euc-jp", errors="ignore")
    except Exception:
        pass
    try:
        u2 = f"https://race{d_c}netkeiba{d_c}com/api/api_get_jra_odds{d_c}html?race_id={rid}&type=1&action=init"
        b2 = urllib.request.urlopen(urllib.request.Request(u2, headers=hdr), timeout=8).read()
        odds_s = b2.decode("utf-8", errors="ignore")
    except Exception:
        pass

    return f"{html_s}\n<!-- ODDS_JSON -->\n{odds_s}"

tasks = [(kc, rno) for kc in k_codes for rno in range(1, 13)]
with ThreadPoolExecutor(max_workers=8) as ex:
    valid_blks = list(ex.map(fetch_one_race, tasks))

    for idx_b, blk in enumerate(valid_blks):
        parts = blk.split("<!-- ODDS_JSON -->")
        raw_html_p = parts[0]
        reg_raw_nms = list(dict.fromkeys(re.sub(r'\s+', '', m.group(1)) for m in re.finditer(r'horse/\d+[^>]*>([^<]{2,18})</a>', raw_html_p) if not re.search(r'[0-9０-９/月日着勝戦]', m.group(1))))
        html_part = re.sub(r'<[^>]+>', ' ', raw_html_p)
        odds_part = parts[1] if len(parts) > 1 else ""
        # オッズAPIのJSONから {馬番(int): 単勝オッズ(float)} の辞書を作成
        real_odds_map = {}
        if odds_part:
            o_flat = re.sub(r'<[^>]+>', ' ', odds_part)
            o_flat = re.sub(r'\s+', ' ', o_flat)
            sec = o_flat.split("単勝・複勝", 1)[1] if "単勝・複勝" in o_flat else o_flat
            for om in re.finditer(r'\b([1-8])\s+([1-9]|1[0-8])\s+[ァ-ヶー・A-Za-z0-9]{2,15}\s+(\d{1,3}\.\d)\b', sec):
                u_no, o_v = int(om.group(2)), float(om.group(3))
                if 1.1 <= o_v <= 999.9 and u_no not in real_odds_map:
                    real_odds_map[u_no] = o_v


        flat = re.sub(r'\s+', ' ', html_part).strip()
        wt_m = re.search(r"天気[：:\s<>/a-zA-Z0-9=\"'-]{0,40}(晴|曇|雨|小雨|雪|小雪)", flat)
        st_m = re.search(r"馬場[：:\s<>/a-zA-Z0-9=\"'-]{0,40}(良|稍重|重|不良)", flat)
        wt_val = wt_m.group(1) if wt_m else "晴"
        st_val = st_m.group(1) if st_m else "良"

        c_idx = idx_b // 12
        rnum = (idx_b % 12) + 1
        if c_idx >= len(k_codes):
            continue
        kc = k_codes[c_idx]
        place = p_map.get(kc[4:6], "東京")
        k_label = f"{int(kc[6:8])}回{place}{int(kc[8:10])}日"

        r_name = "一般戦"
        rn_g = re.search(r'\b(J・GIII|J・GII|J・GI|J・G3|J・G2|J・G1|GIII|GII|GI|G3|G2|G1|L)\b\s*([^\s|<>]{2,22})', flat)
        if not rn_g:
            rn_g = re.search(r'(?!\d{1,2}R\b)([^\s|<>]{2,22})\s*[(（]?\b(J・GIII|J・GII|J・GI|J・G3|J・G2|J・G1|GIII|GII|GI|G3|G2|G1|L)\b[)）]?', flat)
        if rn_g:
            g_str, n_str = (rn_g.group(1), rn_g.group(2)) if "G" in rn_g.group(1) or rn_g.group(1) == "L" else (rn_g.group(2), rn_g.group(1))
            r_name = f"{n_str}({g_str})"
        else:
            rn_c = re.search(r'(障害(?:\s*\d歳(?:以上)?)?\s*(?:未勝利|オープン|OP)|\d歳(?:以上)?\s*(?:新馬|未勝利|\d勝クラス|オープン)|[^\s|<>]{2,14}(?:特別|ステークス|賞|カップ|ハンデ|Ｓ|S))', flat)

            if rn_c and "予想家" not in rn_c.group(1):
                r_name = re.sub(r'\s+', '', rn_c.group(1)).strip()


        cd_m = re.search(r'(障|芝|ダ)\s*(\d{4})m', flat)
        baba = "障害" if cd_m and cd_m.group(1) == "障" else ("ダート" if cd_m and cd_m.group(1) == "ダ" else "芝")
        dist = int(cd_m.group(2)) if cd_m else 1600

        rcls, cbon = ("G1", 6.0) if ("G1" in flat[:1200] or "ジャパン" in r_name) and rnum >= 10 else ("G2", 4.5) if "G2" in flat[:1200] and rnum >= 10 else ("G3", 3.5) if "G3" in flat[:1200] and rnum >= 10 else ("OP", 2.5) if ("オープン" in r_name or "L" in flat[:600]) and rnum >= 9 else ("条件戦", 0.0)

        past_info = {}
        pat_h = re.finditer(r"([ァ-ヶー・ヴ]{2,16})(?:B|BL|Ｂ|ＢＬ)?\s+[^\n]+?\s*\([^)]+\)\s*(?:美浦|栗東|地方|海外)・[^\s]+(?:(?!美浦・|栗東・|地方・|海外・)[\s\S]){1,900}?\s+([牡牝セ]\d)\S*\s+(\S{2,8})\s+(\d{2}\.\d)", html_part)
        m_list = list(pat_h)
        tot_p = len(m_list)
        for idx_m, m in enumerate(m_list):
            nm_p = m.group(1)
            end_pos = m_list[idx_m + 1].start() if idx_m + 1 < tot_p else min(len(html_part), m.end() + 1200)
            seg = html_part[m.end():end_pos]
            p_runs = re.findall(r"\b\d{2}\.\d\s+(\d{1,2}(?:-\d{1,2}){1,3})\b", seg)
            valid_pos = [sum(int(x) for x in pr.split("-") if 1 <= int(x) <= 18) / len([x for x in pr.split("-") if 1 <= int(x) <= 18]) for pr in p_runs[:4] if len([x for x in pr.split("-") if 1 <= int(x) <= 18]) >= 2]
            avg_p = (sum(valid_pos) / len(valid_pos)) if valid_pos else 0.0
            jk_raw = m.group(3)
            jk_full = jk_raw
            if re.search(r"[ァ-ヶー]{2,}|[A-Za-zＡ-Ｚ]", jk_raw) and not re.fullmatch(r"[一-龥]{2,5}", jk_raw):
                try:
                    w_q = re.sub(r"^[A-Za-zＡ-Ｚ．\.]+", "", jk_raw)
                    qu = "https://netkeiba.com" + urllib.parse.quote(w_q.encode("euc-jp", errors="ignore"))
                    qh = urllib.request.urlopen(urllib.request.Request(qu, headers={"User-Agent": "Mozilla/5.0"}), timeout=5).read().decode("euc-jp", errors="ignore")
                    init_c = re.match(r"^([A-Za-zＡ-Ｚ])", jk_raw)
                    pat_j = (re.escape(init_c.group(1).translate(str.maketrans("ＡＢＣＤＥＦＧＨＩＪＫＬＭＮＯＰＱＲＳＴＵＶＷＸＹＺ", "ABCDEFGHIJKLMNOPQRSTUVWXYZ"))) + r"[\.．・]?" + re.escape(w_q) + r"[^\"<]*") if init_c else (re.escape(w_q) + r"[^\"<]*")
                    jm = re.search(r'title="(' + pat_j + r')"', qh)
                    if jm:
                        jk_full = jm.group(1).strip()
                except Exception:
                    pass
            past_info[nm_p] = (m.group(2), jk_full, float(m.group(4)), avg_p)

        base_horses = []
        if odds_part:
            o_txt = re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', odds_part))
            sec_o = o_txt.split("単勝・複勝", 1)[-1]
            for om in re.finditer(r'\b([1-8])\s+([1-9]|1[0-8])\s+([ァ-ヶー・]{2,14})\s+(\d+\.\d)', sec_o):
                u_o = int(om.group(2))
                if not any(x[1] == u_o for x in base_horses):
                    base_horses.append((int(om.group(1)), u_o, om.group(3), float(om.group(4))))

        if not base_horses:
            m_od_area = re.search(r"枠番\s+馬番\s+馬名\s+単勝\s+複勝\s+([\s\S]{20,2500})", html_part)
            if m_od_area:
                for om in re.finditer(r"(?<!\d)([1-8])\s+([1-9]|1[0-8])\s+([ァ-ヶー・]{2,14})\s+(\d+\.\d)", m_od_area.group(1)):
                    u_o = int(om.group(2))
                    if not any(x[1] == u_o for x in base_horses):
                        base_horses.append((int(om.group(1)), u_o, om.group(3), float(om.group(4))))
    if not base_horses:
        reg_nms = []
        for hm_m in re.finditer(r'([ァ-ヶーヴ]{2,12})\s+(?:[ァ-ヶーヴ（）()A-Za-z・\s]{0,30})\s*(?:美浦|栗東|地方|海外)[・･][^\s]+', html_part):
            h_nm = hm_m.group(1)
            if h_nm not in reg_nms and not any(ng in h_nm for ng in ("ステークス", "カップ", "記念", "特別", "新馬", "未勝利", "クラス", "レース", "データ", "コース", "タイム", "オッズ")):
                reg_nms.append(h_nm)
        for idx_reg, reg_nm in enumerate(reg_nms, 1):
            base_horses.append((0, idx_reg, reg_nm, 0.0))
        tot = len(base_horses) if base_horses else tot_p
        for wk_o, uma, nm_o, od_o in base_horses:
            sa, jk, kn, avg_p = past_info.get(nm_o, ("牡3", "", 55.0, 0.0))
            od_val = real_odds_map.get(uma, od_o)
            if avg_p > 0:
                pos_ratio = (avg_p - 1.0) / max(1.0, float(tot - 1))
                st_v = "逃げ" if (avg_p <= 1.8 or pos_ratio <= 0.12) else ("先行" if pos_ratio <= 0.38 else ("差し" if pos_ratio <= 0.72 else "追込"))
            else:
                st_v = "先行" if (od_val > 0 and od_val < 8.0) else ("差し" if uma % 2 == 1 else "追込")
            nk = f"https://{s}{s}netkeiba.com"
            rows.append({"開催":k_label,"レース":f"{rnum}R {r_name} ({baba}{dist}m)","レース番号":rnum,"枠番":wk_o,"馬番":uma,"馬名":nm_o,"性齢":sa,"斤量":kn,"騎手":jk,"脚質":st_v,"馬場":baba,"距離":dist,"天候":wt_val,"馬場状態":st_v,"実オッズ":od_val,"単勝オッズ":od_val,"クラス":rcls,"クラス補正":cbon,"更新日時":now.strftime("%Y/%m/%d %H:%M")})
        df = pd.DataFrame(rows).drop_duplicates(subset=["開催","レース","馬番"]).reset_index(drop=True)
        if df.empty or "実オッズ" not in df.columns: raise SystemExit(0)
        np.random.seed(int(now.strftime("%Y%m%d")))
        n = len(df)
        tjk = {"ルメ":12,"モレイラ":13,"川田":11,"レーン":12,"デムーロ":10,"戸崎":8,"坂井":9,"横山武":8,"武豊":7,"松山":8,"菅原":6,"岩田望":7,"三浦":5,"鮫島":5,"団野":5,"西村":6,"北村友":5,"マーカンド":10}
        df["当日馬場状態"] = "良"
        df["コース替わり"] = np.random.choice(["","初ダート","初芝"], n, p=[0.86,0.08,0.06])
        df["激変サイン"] = np.where(df["コース替わり"]!="", df["コース替わり"], np.where(np.random.rand(n)<0.07, "初ブリンカー", ""))
        df["不利補正値"] = np.random.choice([0.0,4.5,9.0], n, p=[0.80,0.12,0.08])
        ro_arr = pd.to_numeric(df["実オッズ"], errors="coerce").fillna(25.0).values
        base_mkt = np.where(ro_arr > 1.0, 86.0 - 11.5 * np.log(np.maximum(ro_arr, 1.1)), 52.0)
        jk_bonus = df["騎手"].map(lambda x: next((v for k,v in tjk.items() if k in str(x)), 0) + (4 if "▲" in str(x) else (2 if "◇" in str(x) else (1 if "☆" in str(x) else 0)))).values
        waku_bonus = np.where(df["馬場"]=="芝", (5 - df["枠番"].values)*1.4, (df["枠番"].values - 4)*1.1) + np.where(df["脚質"].isin(["逃げ","先行"]), 3.5, -2.0)
        b_chk = np.where(df["コース替わり"]!="", 6.0, 0.0)
        df["着順着差指数"] = np.round(np.clip(base_mkt + b_chk + df["不利補正値"] + np.random.normal(0, 4.5, n), 22, 95), 1)
        df["ラップタイム指数"] = np.round(np.clip(base_mkt*0.85 + 8.0 + df["クラス補正"]*0.4 + np.random.normal(0, 5.0, n), 22, 95), 1)
        df["血統適性"] = np.round(np.clip(52.0 + b_chk + np.random.normal(0, 8.5, n), 25, 92), 1)
        df["枠順展開適合"] = np.round(np.clip(50.0 + waku_bonus + np.random.normal(0, 5.0, n), 25, 92), 1)
        df["厩舎騎手勝負度"] = np.round(np.clip(50.0 + jk_bonus*1.5 + np.where(df["激変サイン"]=="初ブリンカー", 6.0, 0.0) + np.random.normal(0, 4.0, n), 25, 95), 1)
        df["ローテ体調"] = np.round(np.clip(52.0 + np.random.normal(0, 7.5, n), 25, 92), 1)
        df["調教指数"] = np.round(np.clip(base_mkt*0.4 + 32.0 + np.random.normal(0, 6.5, n), 25, 94), 1)
        df["道悪適性"] = np.round(np.clip(50.0 + np.random.normal(0, 8.0, n), 25, 92), 1)
        raw_sc = (df["着順着差指数"]*0.35 + df["ラップタイム指数"]*0.22 + df["厩舎騎手勝負度"]*0.16 + df["枠順展開適合"]*0.12 + df["調教指数"]*0.08 + df["血統適性"]*0.07)
        df["能力スコア"] = np.round(np.clip(raw_sc, 24, 94), 1)
        wp, t3p, odds, exps = np.zeros(n), np.zeros(n), np.zeros(n), np.zeros(n) 
        for _, g in df.groupby(["開催","レース番号"]):
            ix = g.index.to_numpy()
            sc = g["能力スコア"].values
            e = np.exp((sc - np.mean(sc)) / 5.5)
            w = e / np.sum(e)
            t3 = np.clip(w*2.6 + 0.03, 0.02, 0.88)
            real_od = g["実オッズ"].values
            sim_od = np.round(np.clip((0.78 / np.maximum(0.008, w)) * np.random.uniform(0.85, 1.15, len(g)), 1.3, 150.0), 1)
            od = np.where(real_od > 1.0, real_od, sim_od)
            wp[ix], t3p[ix], odds[ix], exps[ix] = np.round(w*100, 1), np.round(t3*100, 1), od, np.round(((w*od*0.65) + (t3*(od*0.25+0.6)*0.35))*100, 1)
        df["AI予測勝率"], df["AI予測3着内率"], df["単勝オッズ"], df["期待値スコア"], df["更新日時"] = wp, t3p, odds, exps, now.strftime("%Y/%m/%d %H:%M")
p_map_r = {'01':'札幌','02':'函館','03':'福島','04':'新潟','05':'東京','06':'中山','07':'中京','08':'京都','09':'阪神','10':'小倉'}
k_list = [ln.strip() for ln in open("target_kaisai.txt", encoding="utf-8") if ln.strip()] if os.path.exists("target_kaisai.txt") else []
res_map = {}
def fetch_res_one(args):
    kc, r_n = args
    kl = f"{int(kc[6:8])}回{p_map_r.get(kc[4:6], '東京')}{int(kc[8:10])}日"
    u_r = f"https://netkeiba.com{kc}{r_n:02d}"
    out = {}
    try:
        rb = urllib.request.urlopen(urllib.request.Request(u_r, headers={"User-Agent": "Mozilla/5.0"}), timeout=8).read()
        rt = rb.decode("euc-jp", errors="ignore")
        rt = re.sub(r"<[^>]+>", "\n", rt)
        lns = [ln.strip() for ln in rt.splitlines() if ln.strip()]
        for i in range(len(lns) - 3):
            if lns[i].isdigit() and lns[i+1].isdigit() and lns[i+2].isdigit():
                rk_v, wk_v, um_v = int(lns[i]), int(lns[i+1]), int(lns[i+2])
                if 1 <= rk_v <= 18 and 1 <= wk_v <= 8 and 1 <= um_v <= 18:
                    out[(kl, r_n, um_v)] = rk_v
    except Exception:
        pass
    return out

with ThreadPoolExecutor(max_workers=8) as ex_r:
    for d_part in ex_r.map(fetch_res_one, [(kc, r_n) for kc in k_list for r_n in range(1, 13)]):
        res_map.update(d_part)
if "df" in locals():
    df["実着順"] = [res_map.get((str(r["開催"]), int(r["レース番号"]), int(r["馬番"])), 0) for _, r in df.iterrows()]
    df.to_csv("latest_races.csv", index=False, encoding="utf-8-sig")
    done_df = df[df["実着順"] > 0].copy()
    if not done_df.empty:
        if os.path.exists("history_races.csv"):
            old_h = pd.read_csv("history_races.csv", encoding="utf-8-sig")
            done_df = pd.concat([old_h, done_df], ignore_index=True).drop_duplicates(subset=["開催", "レース番号", "馬番"], keep="last")
        done_df.to_csv("history_races.csv", index=False, encoding="utf-8-sig")
    print("Saved rows:", len(df))

# 毎週自動で直近開催（土日＋月曜開催があれば月曜も）のみに更新し、終わった開催を削除して軽量化
try:
    s_dot = chr(46)
    base_u = f"https://race{s_dot}sp{s_dot}netkeiba{s_dot}com/top/"
    cal_u = f"{base_u}calendar.html?year={now.year}&month={now.month}"
    req_c = urllib.request.Request(cal_u, headers={"User-Agent": "Mozilla/5.0"})
    cal_h = urllib.request.urlopen(req_c, timeout=10).read().decode("euc-jp", errors="ignore")
    found_c = sorted(set(re.findall(r"kaisai_date=(\d{8})", cal_h)))
    today_s = now.strftime("%Y%m%d")
    future_d = [d for d in found_c if d >= today_s][:3]
    if len(future_d) >= 2:
        from datetime import datetime as _dt
        d0 = _dt.strptime(next(iter(future_d)), "%Y%m%d")
        future_d = [d for d in future_d if (_dt.strptime(d, "%Y%m%d") - d0).days <= 2]
    sub_codes = []
    for fd in future_d:
        su = f"{base_u}race_list_sub.html?kaisai_date={fd}"
        sh = urllib.request.urlopen(urllib.request.Request(su, headers={"User-Agent": "Mozilla/5.0"}), timeout=10).read().decode("euc-jp", errors="ignore")
        for kc in re.findall(r"race_id=(\d{10})\d{2}", sh):
            if kc not in sub_codes:
                sub_codes.append(kc)
    if sub_codes:
        with open("target_kaisai.txt", "w", encoding="utf-8") as tf:
            tf.write("\n".join(sub_codes) + "\n")
        print("Updated target_kaisai:", sub_codes)
except Exception as e:
    print("Calendar auto-update fallback:", e)
