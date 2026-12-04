import os, re, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor
import pandas as pd
import numpy as np
from datetime import datetime, timedelta, timezone

JST = timezone(timedelta(hours=9))
now = datetime.now(JST)
d_c = chr(46)

def jra_waku(tot, uma):
    if tot <= 8: return uma
    ds = 9 - (tot - 8)
    return uma if uma < ds else ds + (uma - ds) // 2

rows = []
p_map = {"01":"札幌","02":"函館","03":"福島","04":"新潟","05":"東京","06":"中山","07":"中京","08":"京都","09":"阪神","10":"小倉"}
ng_words = {"データ","タイム","コース","ニュース","コラム","メニュー","ログイン","マイページ","コメント","レースメニュー","結果払戻","オッズ","パドック","調教","血統","掲示板","マイ馬メモ","お気に入り","トップ","一覧","栗東","美浦","厩舎","前走","単勝","人気","出馬表","予想","傾向","データベース"}

_has_mon = os.path.exists("latest_races.csv") and any(int(m) % 3 == 0 and int(m) >= 3 for m in re.findall(r"(\d+)日", open("latest_races.csv", encoding="utf-8", errors="ignore").read()[:20000]))
is_pre_reg = (now.weekday() in (2, 3)) or (now.weekday() == 1 and (not _has_mon or now.hour >= 12)) or (now.weekday() == 0 and not _has_mon and now.hour >= 12)
sp_race_ids = []

if is_pre_reg:
    try:
        hdr_c = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
        sp_u = f"https://race{d_c}netkeiba{d_c}com/special/index{d_c}html"
        sp_b = urllib.request.urlopen(urllib.request.Request(sp_u, headers=hdr_c), timeout=10).read()
        sp_h = sp_b.decode("utf-8", errors="ignore") if "特別登録" in sp_b.decode("utf-8", errors="ignore") else sp_b.decode("euc-jp", errors="ignore")
        raw_rids = list(dict.fromkeys(re.findall(r"race_id=(\d{12})", sp_h)))
        by_pl = {}
        for r12 in raw_rids:
            by_pl.setdefault(r12[:8], []).append(r12)
        sub_codes = []
        for p_k, r_list in by_pl.items():
            sr = sorted(r_list)
            cur_r = [x for x in sr if int(x[8:10]) <= 2]
            sp_race_ids.extend(cur_r)
            for x in cur_r:
                if x[:10] not in sub_codes:
                    sub_codes.append(x[:10])
        if sub_codes:
            with open("target_kaisai.txt", "w", encoding="utf-8") as tf:
                tf.write("\n".join(sub_codes))
            print("Special race_ids:", sp_race_ids)
    except Exception as e_cal:
        print("Special err:", e_cal)

k_codes = []
if os.path.exists("target_kaisai.txt"):
    with open("target_kaisai.txt", "r", encoding="utf-8", errors="ignore") as kf:
        k_codes = [ln.strip() for ln in kf if ln.strip().isdigit()]

def fetch_one_race(args):
    kc, rno = args
    rid = f"{kc}{rno:02d}"
    hdr = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
    html_s, odds_s = "", ""
    try:
        u1 = f"https://race{d_c}netkeiba{d_c}com/race/shutuba_past{d_c}html?race_id={rid}"
        b1 = urllib.request.urlopen(urllib.request.Request(u1, headers=hdr), timeout=10).read()
        html_s = b1.decode("utf-8", errors="ignore") if ("馬名" in b1.decode("utf-8", errors="ignore") or "枠" in b1.decode("utf-8", errors="ignore")) else b1.decode("euc-jp", errors="ignore")
    except Exception:
        pass
    if "HorseName" not in html_s and "Horse_Name" not in html_s:
        try:
            u1b = f"https://race{d_c}netkeiba{d_c}com/race/shutuba{d_c}html?race_id={rid}"
            b1b = urllib.request.urlopen(urllib.request.Request(u1b, headers=hdr), timeout=10).read()
            html_s = b1b.decode("utf-8", errors="ignore") if ("馬名" in b1b.decode("utf-8", errors="ignore") or "枠" in b1b.decode("utf-8", errors="ignore")) else b1b.decode("euc-jp", errors="ignore")
        except Exception:
            pass
    try:
        u2 = f"https://race{d_c}netkeiba{d_c}com/api/api_get_jra_odds{d_c}html?race_id={rid}&type=1&action=init"
        b2 = urllib.request.urlopen(urllib.request.Request(u2, headers=hdr), timeout=8).read()
        odds_s = b2.decode("utf-8", errors="ignore")
    except Exception:
        pass
    return f"{html_s}\n<!-- ODDS_JSON -->\n{odds_s}"

tasks = [(r[:10], int(r[10:12])) for r in sp_race_ids] if sp_race_ids else [(kc, rno) for kc in k_codes for rno in range(1, 13)]
with ThreadPoolExecutor(max_workers=8) as ex:
    valid_blks = list(ex.map(fetch_one_race, tasks))

from bs4 import BeautifulSoup
for idx_b, blk in enumerate(valid_blks):
    parts = blk.split("<!-- ODDS_JSON -->")
    raw_html_p = parts[0]
    soup_p = BeautifulSoup(raw_html_p, "lxml")
    reg_raw_nms = []
    pre_tr_info = {}
    tr_base_horses = []
    for tr in soup_p.select('tr.HorseList'):
        a_tag = tr.select_one('a[href*="/horse/"]')
        if not a_tag:
            continue
        nm = re.sub(r'\s+', '', a_tag.get_text())
        if 2 <= len(nm) <= 18 and nm not in reg_raw_nms and nm not in ng_words and re.fullmatch(r'[ァ-ヶーヴ一-龠A-Za-z0-9・]+', nm):
            reg_raw_nms.append(nm)
            row_txt = tr.get_text(" ")
            sa_m = re.search(r'\b([牡牝セ]\d)\b', row_txt)
            kn_m = re.search(r'\b(4[89]\.0|5\d\.[05]|6[0-5]\.[05])\b', row_txt)
            jk_el = tr.select_one('.Jockey a, .Jockey')
            jk_v = re.sub(r'\s+', '', jk_el.get_text()) if jk_el else ""
            pre_tr_info[nm] = (sa_m.group(1) if sa_m else "牡3", jk_v, float(kn_m.group(1)) if kn_m else 55.0, 0.0)
            wk_el = tr.select_one('td[class^="Waku"]')
            um_el = tr.select_one('td[class^="Umaban"]')
            od_el = tr.select_one('td.Popular span, td.Txt_R.Popular')
            wk_i = int(wk_el.get_text(strip=True)) if wk_el and wk_el.get_text(strip=True).isdigit() else 0
            um_i = int(um_el.get_text(strip=True)) if um_el and um_el.get_text(strip=True).isdigit() else 0
            od_f = float(od_el.get_text(strip=True)) if od_el and re.fullmatch(r'\d+\.\d', od_el.get_text(strip=True)) else 0.0
            if 1 <= um_i <= 18:
                tr_base_horses.append((wk_i, um_i, nm, od_f))
    html_part = soup_p.get_text(" ")
    odds_part = parts[1] if len(parts) > 1 else ""

    real_odds_map = {}
    if odds_part:
        o_flat = re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', odds_part))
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

    kc, rnum = tasks[idx_b]
    place = p_map.get(kc[4:6], "東京")
    k_label = f"{int(kc[6:8])}回{place}{int(kc[8:10])}日"

    r_name = "一般戦"
    rn_g = re.search(r'\b(J・GIII|J・GII|J・GI|J・G3|J・G2|J・G1|GIII|GII|GI|G3|G2|G1|L)\b\s*([^\s|<>]{2,22})', flat)
    if not rn_g:
        rn_g = re.search(r'(?!\d{1,2}R\b)([^\s|<>]{2,22})\s*[(（]?\b(J・GIII|J・GII|J・GI|J・G3|J・G2|J・G1|GIII|GII|GI|G3|G2|G1|L)\b[)）]?', flat)
    if rn_g:
        g_str, n_str = (rn_g.group(1), rn_g.group(2)) if "G" in rn_g.group(1) or rn_g.group(1) == "L" else (rn_g.group(2), rn_g.group(1))
        n_str = n_str.strip("()（）")
        r_name = f"{n_str}({g_str})"
        if re.search(r'[a-z]{3,}', r_name): r_name = "特別登録"
    else:
        rn_c = re.search(r'(障害(?:\s*\d歳(?:以上)?)?\s*(?:未勝利|オープン|OP)|\d歳(?:以上)?\s*(?:新馬|未勝利|\d勝クラス|オープン)|[^\s|<>]{2,14}(?:特別|ステークス|賞|カップ|ハンデ|Ｓ|S))', flat)
        if rn_c and "予想家" not in rn_c.group(1):
            r_name = re.sub(r'\s+', '', rn_c.group(1)).strip()
            if re.search(r'[a-z]{3,}', r_name): r_name = "特別登録"

    cd_m = re.search(r'(障|芝|ダ)\s*(\d{4})m', flat)
    baba = "障害" if cd_m and cd_m.group(1) == "障" else ("ダート" if cd_m and cd_m.group(1) == "ダ" else "芝")
    dist = int(cd_m.group(2)) if cd_m else 1600

    rcls, cbon = ("G1", 6.0) if ("G1" in flat[:1200] or "チャンピオンズ" in r_name) and rnum >= 10 else ("G2", 4.5) if ("G2" in flat[:1200] or "ステイヤーズ" in r_name) and rnum >= 10 else ("G3", 3.5) if ("G3" in flat[:1200] or "鳴尾記念" in r_name) and rnum >= 10 else ("OP", 2.5) if ("オープン" in r_name or "(L)" in r_name or "ラピスラズリ" in r_name or "りんくう" in r_name or "師走" in r_name) and rnum >= 9 else ("条件戦", 0.0)
    if is_pre_reg and rcls == "条件戦":
        continue
    min_d = min(int(t[0][8:10]) for t in tasks)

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
        past_info[nm_p] = (m.group(2), jk_raw, float(m.group(4)), avg_p)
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
    if not base_horses and tr_base_horses:
    base_horses = tr_base_horses

    if not base_horses and reg_raw_nms:
        base_horses = [(0, i, n, 0.0) for i, n in enumerate(reg_raw_nms, 1)]
    if len(base_horses) < 2:
        continue

    tot = len(base_horses)
    for wk_o, uma, nm_o, od_o in base_horses:
        sa, jk, kn, avg_p = past_info.get(nm_o, pre_tr_info.get(nm_o, ("牡3", "", 55.0, 0.0)))
        od_val = real_odds_map.get(uma, od_o)
        if avg_p > 0:
            pos_ratio = (avg_p - 1.0) / max(1.0, float(tot - 1))
            st_v = "逃げ" if (avg_p <= 1.8 or pos_ratio <= 0.12) else ("先行" if pos_ratio <= 0.38 else ("差し" if pos_ratio <= 0.72 else "追込"))
        else:
            st_v = "先行" if (od_val > 0 and od_val < 8.0) else ("差し" if uma % 2 == 1 else "追込")
        rows.append({"開催":k_label,"レース":f"{rnum}R {r_name} ({baba}{dist}m)","レース番号":rnum,"枠番":wk_o,"馬番":uma,"馬名":nm_o,"性齢":sa,"斤量":kn,"騎手":jk,"脚質":st_v,"馬場":baba,"距離":dist,"天候":wt_val,"馬場状態":st_val,"実オッズ":od_val,"単勝オッズ":od_val,"クラス":rcls,"クラス補正":cbon,"更新日時":now.strftime("%Y/%m/%d %H:%M")})

if not rows:
    raise SystemExit(0)

df = pd.DataFrame(rows).drop_duplicates(subset=["開催","レース番号","馬番"]).reset_index(drop=True)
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
    u_r = f"https://race{d_c}netkeiba{d_c}com/race/result{d_c}html?race_id={kc}{r_n:02d}"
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

df["実着順"] = [res_map.get((str(r["開催"]), int(r["レース番号"]), int(r["馬番"])), 0) for _, r in df.iterrows()]
df.to_csv("latest_races.csv", index=False, encoding="utf-8-sig")
print("Saved rows:", len(df))

if (df["実着順"] > 0).any():
    done_df = df[df["実着順"] > 0].copy()
    if os.path.exists("history_races.csv"):
        old_h = pd.read_csv("history_races.csv", encoding="utf-8-sig")
        comb = pd.concat([old_h, done_df], ignore_index=True).drop_duplicates(subset=["開催","レース番号","馬番"], keep="last")
    else:
        comb = done_df
    comb.to_csv("history_races.csv", index=False, encoding="utf-8-sig")
