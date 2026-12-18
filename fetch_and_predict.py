def update_graded_race_history():
    import os
    import re
    import urllib.parse
    import urllib.request
    import pandas as pd

    try:
        if not os.path.exists("latest_races.csv"):
            return
        ldf = pd.read_csv("latest_races.csv")
        if ldf.empty or "レース" not in ldf.columns:
            return

        place_map = {
            "札幌": "01", "函館": "02", "福島": "03", "新潟": "04", "東京": "05",
            "中山": "06", "中京": "07", "京都": "08", "阪神": "09", "小倉": "10",
        }
        g_races = []
        for _, row in ldf.iterrows():
            s = str(row.get("レース", ""))
            if any(g in s for g in ("(G1)", "(G2)", "(G3)", "（G1）", "（G2）", "（G3）")):
                clean_n = re.sub(r"^\d+R\s*", "", s)
                clean_n = re.sub(r"[\(（]G[123][\)）].*$", "", clean_n).strip()
                kaisai_s = str(row.get("開催", ""))
                rno = int(row.get("レース番号", 11)) if str(row.get("レース番号", "")).isdigit() else 11
                m_k = re.search(r"(\d+)回([^\d]+?)(\d+)日", kaisai_s)
                suffix = ""
                if m_k and m_k.group(2) in place_map:
                    p_cd = place_map[m_k.group(2)]
                    kai_cd = f"{int(m_k.group(1)):02d}"
                    day_cd = f"{int(m_k.group(3)):02d}"
                    r_cd = f"{rno:02d}"
                    suffix = f"{p_cd}{kai_cd}{day_cd}{r_cd}"
                if clean_n and all(x[0] != clean_n for x in g_races):
                    g_races.append((clean_n, suffix))
        if not g_races:
            return

        gh_file = "graded_history.csv"
        old_gh = pd.read_csv(gh_file) if os.path.exists(gh_file) else pd.DataFrame()
        done_races = set(old_gh["対象重賞"].dropna().unique()) if (not old_gh.empty and "対象重賞" in old_gh.columns) else set()
        target_races = [(r, sfx) for r, sfx in g_races if r not in done_races]
        if not target_races:
            print("重賞過去データ: すべて取得済み")
            return

        hdr = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
        new_rows = []
        base_db = "".join(["https", "://", "db", ".", "netkeiba", ".", "com"])
        base_race = "".join(["https", "://", "race", ".", "netkeiba", ".", "com"])

        for r_title, suffix in target_races[:3]:
            rids = []
            # 1) https://netkeiba.com のデータ分析ページから過去10年の race_id を取得
            if suffix:
                cur_rid = f"2026{suffix}"
                d_url = f"{base_race}/race/data_list.html?race_id={cur_rid}"
                try:
                    d_req = urllib.request.Request(d_url, headers=hdr)
                    with urllib.request.urlopen(d_req, timeout=15) as d_resp:
                        d_html = d_resp.read().decode("euc-jp", errors="replace")
                    rids = list(dict.fromkeys(re.findall(r"race_id=(\d{12})", d_html)))
                    rids = [x for x in rids if x != cur_rid][:10]
                except Exception:
                    rids = []

            # 2) 予備: 同開催・同日・同レース番号の過去10年候補を探索
            if not rids and suffix:
                for y in range(2025, 2015, -1):
                    rids.append(f"{y}{suffix}")

            for rid in rids:
                r_url = f"{base_db}/race/{rid}/"
                try:
                    r_req = urllib.request.Request(r_url, headers=hdr)
                    with urllib.request.urlopen(r_req, timeout=15) as r_resp:
                        r_html = r_resp.read().decode("euc-jp", errors="replace")
                except Exception:
                    continue

                if r_title[:4] not in r_html:
                    continue

                yr_m = re.search(r"(\d{4})年\d+月\d+日", r_html)
                yr_val = int(yr_m.group(1)) if yr_m else int(rid[:4])
                san_m = re.search(r"3連単.*?<td[^>]*>([\d,]+)</td>", r_html, re.S)
                san_pay = int(san_m.group(1).replace(",", "")) if san_m else 0

                tbl_m = re.search(r"<table[^>]*class=\"race_table_01[^\"]*\"[^>]*>(.*?)</table>", r_html, re.S)
                if not tbl_m:
                    continue
                trs = re.findall(r"<tr[^>]*>(.*?)</tr>", tbl_m.group(1), re.S)
                for tr in trs[1:]:
                    tds = [re.sub(r"<[^>]+>", " ", td).strip() for td in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", tr, re.S)]
                    tds = [re.sub(r"\s+", " ", x) for x in tds]
                    if len(tds) < 13:
                        continue
                    try:
                        jyuni = int(re.sub(r"\D", "", tds[0]))
                    except Exception:
                        continue
                    waku = int(re.sub(r"\D", "", tds[1])) if re.sub(r"\D", "", tds[1]) else 0
                    umaban = int(re.sub(r"\D", "", tds[2])) if re.sub(r"\D", "", tds[2]) else 0
                    bamei = tds[3]
                    seirei = tds[4]
                    age_m = re.search(r"(\d+)", seirei)
                    age_v = int(age_m.group(1)) if age_m else 0
                    kinryo = float(tds[5]) if re.match(r"^\d+(\.\d+)?$", tds[5]) else 0.0
                    kishu = tds[6]
                    ninki = int(re.sub(r"\D", "", tds[10])) if (len(tds) > 10 and re.sub(r"\D", "", tds[10])) else 99
                    odds_v = float(tds[9]) if (len(tds) > 9 and re.match(r"^\d+(\.\d+)?$", tds[9])) else 0.0
                    tsuka = tds[11] if len(tds) > 11 else ""
                    agari = float(tds[12]) if (len(tds) > 12 and re.match(r"^\d+(\.\d+)?$", tds[12])) else 0.0
                    shozoku = "栗東" if "栗東" in tr else ("美浦" if "美浦" in tr else "地方")

                    new_rows.append({
                        "対象重賞": r_title,
                        "開催年": yr_val,
                        "race_id": rid,
                        "着順": jyuni,
                        "枠番": waku,
                        "馬番": umaban,
                        "馬名": bamei,
                        "性齢": seirei,
                        "年齢": age_v,
                        "斤量": kinryo,
                        "騎手": kishu,
                        "所属": shozoku,
                        "単勝オッズ": odds_v,
                        "人気": ninki,
                        "通過順": tsuka,
                        "上がり3F": agari,
                        "3連単配当": san_pay,
                    })

        if new_rows:
            new_df = pd.DataFrame(new_rows)
            comb_gh = pd.concat([old_gh, new_df], ignore_index=True) if not old_gh.empty else new_df
            comb_gh = comb_gh.drop_duplicates(subset=["対象重賞", "開催年", "馬番"], keep="last")
            comb_gh.to_csv(gh_file, index=False)
            print(f"重賞過去データ更新完了: {len(new_rows)}件追加")
    except Exception as e:
        print(f"重賞過去データ取得スキップ: {e}")

update_graded_race_history()
