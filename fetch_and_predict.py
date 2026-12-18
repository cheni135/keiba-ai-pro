import os, re, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor
import pandas as pd
import numpy as np
from datetime import datetime, timedelta, timezone

JST = timezone(timedelta(hours=9))
now = datetime.now(JST)
d_c = chr(46)
import os
import re
import sys
import hashlib
import tempfile
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from unittest.mock import patch

class _KaisaiHeaderParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []

    def handle_starttag(self, tag, attrs):
        self.parts.append(" ")

    def handle_endtag(self, tag):
        self.parts.append(" ")

    def handle_data(self, data):
        if data:
            self.parts.append(data)

def extract_kaisai_headers_from_html(raw_html):
    parser = _KaisaiHeaderParser()
    parser.feed(raw_html)
    flat_text = re.sub(r"\s+", " ", "".join(parser.parts)).strip()
    pat = re.compile(r"(\d+)\s*回\s*(札幌|函館|福島|新潟|東京|中山|中京|京都|阪神|小倉)\s*(\d+)\s*日目?")
    found_labels = set()
    for m in pat.finditer(flat_text):
        found_labels.add(f"{int(m.group(1))}回{m.group(2)}{int(m.group(3))}日")
    return found_labels

def fetch_and_sync_jra_kaisai(now_jst, d_c_char=".", kaisai_file="target_kaisai.txt"):
    jra_places = {
        "01": "札幌", "02": "函館", "03": "福島", "04": "新潟", "05": "東京",
        "06": "中山", "07": "中京", "08": "京都", "09": "阪神", "10": "小倉"
    }
    days_to_sat = (5 - now_jst.weekday()) % 7 if now_jst.weekday() != 6 else -1
    sat_dt = (now_jst + timedelta(days=days_to_sat)).strftime("%Y%m%d")
    sun_dt = (now_jst + timedelta(days=days_to_sat + 1)).strftime("%Y%m%d")
    target_dates = [sat_dt, sun_dt]

    hdr = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    }
    valid_kaisai_all = set()

    for dt_s in target_dates:
        req_url = "".join([
            "https", "://", "race", d_c_char, "netkeiba", d_c_char, "com",
            "/top/race_list_sub.html?kaisai_date=", dt_s
        ])
        req = urllib.request.Request(req_url, headers=hdr)
        with urllib.request.urlopen(req, timeout=15) as resp:
            status = getattr(resp, "status", resp.getcode())
            if status != 200:
                raise RuntimeError(f"HTTP status {status} for {dt_s}")
            raw_bytes = resp.read()
            html = None
            for enc in ("utf-8", "euc-jp", "cp932"):
                try:
                    dec = raw_bytes.decode(enc)
                    if "\ufffd" not in dec:
                        html = dec
                        break
                except Exception:
                    continue
            if html is None or len(html) < 200:
                raise RuntimeError(f"Decode failed or empty HTML for {dt_s}")

            raw_r12 = list(dict.fromkeys(re.findall(r"race_id=(\d{12})", html)))
            jra_r12 = [
                r for r in raw_r12
                if r[0:4] == dt_s[0:4]
                and r[4:6] in jra_places
                and 1 <= int(r[6:8]) <= 12
                and 1 <= int(r[8:10]) <= 12
                and 1 <= int(r[10:12]) <= 12
            ]
            day_k10 = sorted(list({r[:10] for r in jra_r12}))
            html_labels = extract_kaisai_headers_from_html(html)

            if len(day_k10) == 0:
                raise RuntimeError(f"No valid JRA kaisai_id found for {dt_s}")
            if len(day_k10) != len(html_labels):
                raise RuntimeError(f"Header count mismatch for {dt_s}: ids={day_k10}, headers={html_labels}")

            for k10 in day_k10:
                expected_lbl = f"{int(k10[6:8])}回{jra_places[k10[4:6]]}{int(k10[8:10])}日"
                if expected_lbl not in html_labels:
                    raise RuntimeError(f"Kaisai label mismatch for {dt_s}: expected {expected_lbl} not in {html_labels}")
                valid_kaisai_all.add(k10)

    sorted_codes = sorted(list(valid_kaisai_all))
    if not sorted_codes:
        raise RuntimeError("Empty valid_kaisai_all")
    for code in sorted_codes:
        if not (len(code) == 10 and code.isdigit() and code[4:6] in jra_places):
            raise RuntimeError(f"Invalid kaisai code format: {code}")

    target_dir = os.path.dirname(os.path.abspath(kaisai_file)) or "."
    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=target_dir, prefix=".tmp_kaisai_", delete=False) as tf:
            tmp_path = tf.name
            tf.write("\n".join(sorted_codes) + "\n")
            tf.flush()
            os.fsync(tf.fileno())
        os.replace(tmp_path, kaisai_file)
        tmp_path = None
    finally:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except Exception:
                pass

    return sorted_codes
class _MockHTTPResponse:
    def __init__(self, body_bytes, status=200):
        self._body = body_bytes
        self.status = status

    def getcode(self):
        return self.status

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        return False

def _snapshot_cwd_files(paths=("target_kaisai.txt", "latest_races.csv", "history_races.csv", "pre_race_snapshots.csv")):
    snap = {}
    for p in paths:
        if os.path.exists(p):
            with open(p, "rb") as f:
                data = f.read()
            snap[p] = (True, os.path.getmtime(p), hashlib.sha256(data).hexdigest())
        else:
            snap[p] = (False, None, None)
    return snap

def _assert_raises_expected(expected_exc_types, label, func, *args, **kwargs):
    try:
        func(*args, **kwargs)
    except expected_exc_types as e:
        print(f"[OK] {label}: {e}")
        return
    raise AssertionError(f"{label} failed: expected {expected_exc_types} was not raised")

def run_candidate_isolated_tests():
    print("=== 候補実装の独立テスト開始（本番fetch_and_predict.py未組み込み・TemporaryDirectory隔離実行） ===")
    cwd_before = _snapshot_cwd_files()
    jst = timezone(timedelta(hours=9))
    test_now = datetime(2026, 12, 11, 23, 0, tzinfo=jst)

    with tempfile.TemporaryDirectory(prefix="kaisai_test_") as tmp_dir:
        test_kaisai_path = os.path.join(tmp_dir, "target_kaisai.txt")
        initial_dummy = "2026060501\n2026090501\n"
        with open(test_kaisai_path, "w", encoding="utf-8") as wf:
            wf.write(initial_dummy)

        # [テスト1] 異常系：不正HTML（見出しとrace_id不一致）
        bad_html = ("<div>5回中山3日目</div><a href='?race_id=202609050301'>1R</a>" + (" " * 250)).encode("utf-8")
        with patch("urllib.request.urlopen", return_value=_MockHTTPResponse(bad_html, status=200)):
            _assert_raises_expected(RuntimeError, "テスト1(不正HTML・見出し不一致)", fetch_and_sync_jra_kaisai, test_now, kaisai_file=test_kaisai_path)
        with open(test_kaisai_path, "r", encoding="utf-8") as rf:
            assert rf.read() == initial_dummy
        assert not [f for f in os.listdir(tmp_dir) if f.startswith(".tmp_kaisai_")]

        # [テスト2] 異常系：HTTP 500エラー
        with patch("urllib.request.urlopen", return_value=_MockHTTPResponse(b"Server Error", status=500)):
            _assert_raises_expected(RuntimeError, "テスト2(HTTP 500エラー)", fetch_and_sync_jra_kaisai, test_now, kaisai_file=test_kaisai_path)
        with open(test_kaisai_path, "r", encoding="utf-8") as rf:
            assert rf.read() == initial_dummy
        assert not [f for f in os.listdir(tmp_dir) if f.startswith(".tmp_kaisai_")]

        # [テスト3] 異常系：TimeoutError および URLError
        for err_obj, label in [
            (TimeoutError("timed out"), "TimeoutError"),
            (urllib.error.URLError("Name or service not known"), "URLError"),
        ]:
            with patch("urllib.request.urlopen", side_effect=err_obj):
                _assert_raises_expected(type(err_obj), f"テスト3({label})", fetch_and_sync_jra_kaisai, test_now, kaisai_file=test_kaisai_path)
            with open(test_kaisai_path, "r", encoding="utf-8") as rf:
                assert rf.read() == initial_dummy
            assert not [f for f in os.listdir(tmp_dir) if f.startswith(".tmp_kaisai_")]

        # [テスト4] 異常系：os.replace() 失敗時のファイル維持および一時ファイル自動削除
        mock_valid_sat = ("<div>5回中山3日目</div><a href='?race_id=202606050301'>1R</a>" + (" " * 250)).encode("utf-8")
        mock_valid_sun = ("<div>5回中山4日目</div><a href='?race_id=202606050401'>1R</a>" + (" " * 250)).encode("utf-8")
        with patch("urllib.request.urlopen", side_effect=[_MockHTTPResponse(mock_valid_sat), _MockHTTPResponse(mock_valid_sun)]):
            with patch("os.replace", side_effect=OSError("Permission denied during os.replace")):
                _assert_raises_expected(OSError, "テスト4(os.replace失敗時の原子性保護)", fetch_and_sync_jra_kaisai, test_now, kaisai_file=test_kaisai_path)
        with open(test_kaisai_path, "r", encoding="utf-8") as rf:
            assert rf.read() == initial_dummy
        leftover_tmps = [f for f in os.listdir(tmp_dir) if f.startswith(".tmp_kaisai_")]
        assert len(leftover_tmps) == 0, f"一時ファイルが残存しています: {leftover_tmps}"

        # [テスト5] 正常系：2026/12/12・12/13日程専用の実URL取得テスト（6件固定期待値）
        synced = fetch_and_sync_jra_kaisai(test_now, kaisai_file=test_kaisai_path)
        expected_dec12_13 = ["2026060503", "2026060504", "2026070403", "2026070404", "2026090503", "2026090504"]
        assert synced == expected_dec12_13, f"2026/12/12-13専用期待値と不一致: {synced}"
        with open(test_kaisai_path, "r", encoding="utf-8") as rf:
            saved_lines = [ln.strip() for ln in rf if ln.strip()]
        assert saved_lines == expected_dec12_13
        assert not [f for f in os.listdir(tmp_dir) if f.startswith(".tmp_kaisai_")]
        print(f"[OK] テスト5(2026/12/12-13日程専用・正常系実URL取得): {synced}")

    # [テスト6] Colab作業ディレクトリ(カレントディレクトリ)内の同名ファイルが未変更であることを検証
    cwd_after = _snapshot_cwd_files()
    assert cwd_before == cwd_after, f"作業ディレクトリ内ファイルに変化があります: before={cwd_before}, after={cwd_after}"
    print("[OK] テスト6(Colab作業ディレクトリ保護検証): 作業ディレクトリ内の対象ファイルが未変更であることを確認完了")

if __name__ == "__main__":
    run_candidate_isolated_tests()

def jra_waku(tot, uma):
    if tot <= 8: return uma
    ds = 9 - (tot - 8)
    return uma if uma < ds else ds + (uma - ds) // 2
def _parse_past_runs_final(seg_txt, cur_baba, cur_dist):
    res = {"過去走有無": False, "前走着順": 0, "近3走平均着順": 0.0, "前走着差": 9.9, "近3走平均着差": 9.9, "前走上がり": 0.0, "近3走平均上がり": 0.0, "過去走コース替わり": "", "前走距離差": 0, "異常走数": 0}
    try:
        txt = re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', str(seg_txt)))
        blocks = [b for b in re.split(r'(?=20\d{2}\.\d{2}\.\d{2})', txt) if re.match(r'^20\d{2}\.\d{2}\.\d{2}', b)][:5]
        if not blocks:
            return res
        valid_runs, abn_cnt = [], 0
        for b in blocks:
            if re.search(r'^20\d{2}\.\d{2}\.\d{2}\s+\d*[^\d\s]+\d*\s*(?:中|除|取|失)(?=\s|$|[^\d])', b):
                abn_cnt += 1
                continue
            rm = re.search(r'^20\d{2}\.\d{2}\.\d{2}\s+\d*[^\d\s]+\d*\s*([1-9]|1[0-8])(?=\s|$|[^\d])', b)
            if not rm:
                continue
            rec = {"rank": int(rm.group(1)), "diff": None, "agari": None, "baba": "", "dist": 0}
            cm = re.search(r'([芝ダ障])(\d{4})', b)
            if cm:
                rec["baba"] = "芝" if cm.group(1) == "芝" else ("ダート" if cm.group(1) == "ダ" else "障害")
                rec["dist"] = int(cm.group(2))
            am = re.search(r'\b\d{1,2}(?:-\d{1,2}){1,3}\b.*?\(\s*(3[2-9]\.\d|4[0-4]\.\d)\s*\)', b)
            if am:
                rec["agari"] = float(am.group(1))
                dm = re.search(r'\(\s*([+-]?\d{1,2}\.\d)\s*\)', b[am.end():])
                if dm and -5.0 <= float(dm.group(1)) <= 20.0:
                    rec["diff"] = min(9.9, float(dm.group(1)))
            else:
                pm = re.search(r'\b\d{1,2}(?:-\d{1,2}){1,3}\b', b)
                if pm:
                    for dm in re.finditer(r'\(\s*([+-]?\d{1,2}\.\d)\s*\)', b[pm.end():]):
                        dv = float(dm.group(1))
                        if -5.0 <= dv <= 20.0 and not (11.5 <= dv <= 15.5):
                            rec["diff"] = min(9.9, dv)
                            break
            valid_runs.append(rec)
        if not valid_runs:
            res["異常走数"] = abn_cnt
            return res
        r3 = [r["rank"] for r in valid_runs[:3] if r["rank"] is not None]
        d3 = [r["diff"] for r in valid_runs[:3] if r["diff"] is not None]
        a3 = [r["agari"] for r in valid_runs[:3] if r["agari"] is not None]
        pb, pd_v = valid_runs[0]["baba"], valid_runs[0]["dist"]
        cc = ("初ダート" if cur_baba == "ダート" else "初芝") if (pb and pb in ("芝", "ダート") and pb != cur_baba) else (("距離延長" if cur_dist > pd_v else "距離短縮") if (pd_v > 0 and abs(cur_dist - pd_v) >= 400) else "")
        return {"過去走有無": (len(r3) > 0 or len(a3) > 0), "前走着順": valid_runs[0]["rank"], "近3走平均着順": round(float(np.mean(r3)), 2) if r3 else 0.0, "前走着差": valid_runs[0]["diff"] if valid_runs[0]["diff"] is not None else 9.9, "近3走平均着差": round(float(np.mean(d3)), 2) if d3 else 9.9, "前走上がり": valid_runs[0]["agari"] if valid_runs[0]["agari"] is not None else 0.0, "近3走平均上がり": round(float(np.mean(a3)), 2) if a3 else 0.0, "過去走コース替わり": cc, "前走距離差": (cur_dist - pd_v) if pd_v > 0 else 0, "異常走数": abn_cnt}
    except Exception:
        return res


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
def update_graded_race_history():
    import os
    import re
    import time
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
                if m_k and m_k.group(2) in place_map and clean_n and all(x[0] != clean_n for x in g_races):
                    g_races.append((clean_n, place_map[m_k.group(2)], int(m_k.group(1)), int(m_k.group(3)), rno))
        if not g_races:
            return

        gh_file = "graded_history.csv"
        old_gh = pd.read_csv(gh_file) if os.path.exists(gh_file) else pd.DataFrame()
        done_races = set(old_gh["対象重賞"].dropna().unique()) if (not old_gh.empty and "対象重賞" in old_gh.columns) else set()
        target_races = [x for x in g_races if x[0] not in done_races]
        if not target_races:
            print("重賞過去データ: すべて取得済み")
            return

        hdr = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
        base_db = "".join(["https", "://", "db", ".", "netkeiba", ".", "com"])
        new_rows = []

        for r_title, p_cd, kai_n, day_n, rno in target_races[:3]:
            for yr in range(2025, 2015, -1):
                found_yr = False
                for d_cand in [day_n, max(1, day_n - 1), day_n + 1, max(1, day_n - 2), day_n + 2]:
                    rid = f"{yr}{p_cd}{kai_n:02d}{d_cand:02d}{rno:02d}"
                    r_url = f"{base_db}/race/{rid}/"
                    try:
                        req = urllib.request.Request(r_url, headers=hdr)
                        with urllib.request.urlopen(req, timeout=12) as resp:
                            r_html = resp.read().decode("euc-jp", errors="replace")
                    except Exception:
                        continue
                    if r_title[:4] not in r_html:
                        continue

                    san_m = re.search(r"3連単.*?<td[^>]*>([\d,]+)</td>", r_html, re.S)
                    san_pay = int(san_m.group(1).replace(",", "")) if san_m else 0
                    tbl_m = re.search(r"<table[^>]*class=\"race_table_01[^\"]*\"[^>]*>(.*?)</table>", r_html, re.S)
                    if not tbl_m:
                        continue
                    trs = re.findall(r"<tr[^>]*>(.*?)</tr>", tbl_m.group(1), re.S)
                    for tr in trs[1:]:
                        tds = [re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", td).strip()) for td in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", tr, re.S)]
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
                        odds_v = float(tds[9]) if re.match(r"^\d+(\.\d+)?$", tds[9]) else 0.0
                        ninki = int(re.sub(r"\D", "", tds[10])) if re.sub(r"\D", "", tds[10]) else 99
                        tsuka = tds[11]
                        agari = float(tds[12]) if re.match(r"^\d+(\.\d+)?$", tds[12]) else 0.0
                        shozoku = "栗東" if "栗東" in tr else ("美浦" if "美浦" in tr else "地方")
                        new_rows.append({
                            "対象重賞": r_title, "開催年": yr, "race_id": rid,
                            "着順": jyuni, "枠番": waku, "馬番": umaban, "馬名": bamei,
                            "性齢": seirei, "年齢": age_v, "斤量": kinryo, "騎手": kishu,
                            "所属": shozoku, "単勝オッズ": odds_v, "人気": ninki,
                            "通過順": tsuka, "上がり3F": agari, "3連単配当": san_pay,
                        })
                    found_yr = True
                    time.sleep(0.2)
                    break
                if found_yr:
                    continue

        if new_rows:
            new_df = pd.DataFrame(new_rows)
            comb_gh = pd.concat([old_gh, new_df], ignore_index=True) if not old_gh.empty else new_df
            comb_gh = comb_gh.drop_duplicates(subset=["対象重賞", "開催年", "馬番"], keep="last")
            comb_gh.to_csv(gh_file, index=False)
            print(f"重賞過去データ更新完了: {len(new_rows)}件追加")
    except Exception as e:
        print(f"重賞過去データ取得スキップ: {e}")


if not is_pre_reg:
    try:
        synced_codes = fetch_and_sync_jra_kaisai(now, d_c_char=d_c, kaisai_file="target_kaisai.txt")
        print("Synced JRA kaisai IDs:", synced_codes)
    except Exception as e_sync:
        print("Kaisai sync failed (existing...", e_sync)
        update_graded_race_history()
        sys.exit(1)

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
    if "Waku" not in html_s:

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
            wk_el = tr.select_one('td[class*="Waku"]')
            um_el = tr.select_one('td[class*="Umaban"]')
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
        import json as _js
        try:
            _jd = _js.loads(odds_part)
            _tansho = _jd.get("data", {}).get("odds", {}).get("1", {})
            for _k_u, _v_arr in _tansho.items():
                if _k_u.isdigit() and isinstance(_v_arr, list) and _v_arr:
                    _ov = float(_v_arr[0])
                    if 1.0 <= _ov <= 999.9:
                        real_odds_map[int(_k_u)] = _ov
        except Exception:
            pass

    flat = re.sub(r'\s+', ' ', html_part).strip()
    wt_m = re.search(r"天気[：:\s<>/a-zA-Z0-9=\"'-]{0,40}(晴|曇|雨|小雨|雪|小雪)", flat)
    st_m = re.search(r"馬場[：:\s<>/a-zA-Z0-9=\"'-]{0,40}(良|稍重|重|不良)", flat)
    wt_val = wt_m.group(1) if wt_m else "晴"
    st_val = st_m.group(1) if st_m else "良"

    kc, rnum = tasks[idx_b]
    place = p_map.get(kc[4:6], "東京")
    k_label = f"{int(kc[6:8])}回{place}{int(kc[8:10])}日"

    r_name = "一般戦"
    h1_el = soup_p.select_one('.RaceName')
    if h1_el:
        r_name = re.sub(r'\s+', '', h1_el.get_text()).strip()
    elif soup_p.title:
        tm = re.search(r'^([^|｜\s]+)', soup_p.title.get_text(strip=True))
        if tm:
            r_name = tm.group(1)
    if not r_name or re.search(r'[a-z]{3,}', r_name):
        r_name = "一般戦"

    cd_m = re.search(r'(障|芝|ダ)\s*(\d{4})m', flat)
    baba = "障害" if cd_m and cd_m.group(1) == "障" else ("ダート" if cd_m and cd_m.group(1) == "ダ" else "芝")
    dist = int(cd_m.group(2)) if cd_m else 1600

    title_box = soup_p.select_one('.RaceList_NameBox, .RaceName')
    g_cls = ""
    if title_box and rnum >= 10:
        if title_box.select_one('.Icon_GradeType1'):
            g_cls = "G1"
        elif title_box.select_one('.Icon_GradeType2'):
            g_cls = "G2"
        elif title_box.select_one('.Icon_GradeType3'):
            g_cls = "G3"
        elif title_box.select_one('.Icon_GradeType15') or "(L)" in r_name or "オープン" in r_name:
            g_cls = "OP"


    if g_cls in ("G1", "G2", "G3") and f"({g_cls})" not in r_name:
        r_name = f"{r_name}({g_cls})"
    rcls, cbon = ("G1", 6.0) if g_cls == "G1" else ("G2", 4.5) if g_cls == "G2" else ("G3", 3.5) if g_cls == "G3" else ("OP", 2.5) if g_cls == "OP" else ("条件戦", 0.0)


    past_detail_info = {}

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
        past_detail_info[nm_p] = _parse_past_runs_final(seg, baba, dist)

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
    if not base_horses and tr_base_horses: base_horses = tr_base_horses

    if not base_horses and reg_raw_nms:
        base_horses = [(0, i, n, 0.0) for i, n in enumerate(reg_raw_nms, 1)]
    if len(base_horses) < 2:
        continue

    tot = len(base_horses)
    base_horses = [(wk if wk > 0 else (jra_waku(tot, um) if real_odds_map else 0), um, nm, od) for wk, um, nm, od in base_horses]
    for wk_o, uma, nm_o, od_o in base_horses:
        sa, jk, kn, avg_p = past_info.get(nm_o, pre_tr_info.get(nm_o, ("牡3", "", 55.0, 0.0)))
        od_val = real_odds_map.get(uma, od_o)
        if avg_p > 0:
            pos_ratio = (avg_p - 1.0) / max(1.0, float(tot - 1))
            st_v = "逃げ" if (avg_p <= 1.8 or pos_ratio <= 0.12) else ("先行" if pos_ratio <= 0.38 else ("差し" if pos_ratio <= 0.72 else "追込"))
        else:
            st_v = "先行" if (od_val > 0 and od_val < 8.0) else ("差し" if uma % 2 == 1 else "追込")
        pr_d = past_detail_info.get(nm_o, _parse_past_runs_final("", baba, dist))
            
        rows.append({"開催":k_label,"レース":f"{rnum}R {r_name} ({baba}{dist}m)","レース番号":rnum,"枠番":wk_o,"馬番":uma,"馬名":nm_o,"性齢":sa,"斤量":kn,"騎手":jk,"脚質":st_v,"馬場":baba,"距離":dist,"天候":wt_val,"馬場状態":st_val,"実オッズ":od_val,"単勝オッズ":od_val,"クラス":rcls,"クラス補正":cbon,"更新日時":now.strftime("%Y/%m/%d %H:%M"), **pr_d})

if not rows:
    raise SystemExit(0)

df = pd.DataFrame(rows).drop_duplicates(subset=["開催","レース番号","馬番"]).reset_index(drop=True)
n = len(df)
tjk = {"ルメ":12,"モレイラ":13,"川田":11,"レーン":12,"デムーロ":10,"戸崎":8,"坂井":9,"横山武":8,"武豊":7,"松山":8,"菅原":6,"岩田望":7,"三浦":5,"鮫島":5,"団野":5,"西村":6,"北村友":5,"マーカンド":10}
df["当日馬場状態"] = df["馬場状態"] if "馬場状態" in df.columns else "良"
df["コース替わり"] = ""
df["激変サイン"] = ""
df["不利補正値"] = 0.0

pace_col = np.empty(n, dtype=object)
interact_bonus = np.zeros(n)
for _, g in df.groupby(["開催", "レース番号"]):
    ix = g.index.to_numpy()
    tot_g = max(1, len(g))
    n_nige = int((g["脚質"] == "逃げ").sum())
    n_senko = int((g["脚質"] == "先行").sum())
    front_ratio = (n_nige * 1.5 + n_senko) / tot_g
    if n_nige >= 3 or front_ratio >= 0.55:
        p_lbl = "ハイペース"
    elif n_nige == 0 or front_ratio <= 0.28:
        p_lbl = "スローペース"
    else:
        p_lbl = "ミドルペース"
    pace_col[ix] = p_lbl
    wk_g = pd.to_numeric(g["枠番"], errors="coerce").fillna(4).values
    baba_g = str(g["馬場"].iloc[0])
    dist_g = int(pd.to_numeric(g["距離"].iloc[0], errors="coerce") or 1600)
    st_g = g["脚質"].values
    w_base = np.where(baba_g == "芝", (5.0 - wk_g) * 1.3, (wk_g - 4.0) * 1.0)
    if dist_g >= 1800 and baba_g == "芝":
        w_base += np.where(wk_g >= 7, -3.0, np.where(wk_g <= 3, 2.0, 0.0))
    if p_lbl == "スローペース":
        st_adj = np.where(st_g == "逃げ", 7.5, np.where(st_g == "先行", 4.5, np.where(st_g == "差し", -2.5, -5.0)))
    elif p_lbl == "ハイペース":
        st_adj = np.where(st_g == "逃げ", -6.0, np.where(st_g == "先行", -1.5, np.where(st_g == "差し", 5.5, 4.0)))
    else:
        st_adj = np.where(st_g == "先行", 2.5, np.where(st_g == "差し", 1.5, 0.0))
    interact_bonus[ix] = w_base + st_adj

df["予測ペース"] = pace_col
ro_arr = pd.to_numeric(df["実オッズ"], errors="coerce").fillna(25.0).values
base_mkt = np.where(ro_arr > 1.0, 86.0 - 11.5 * np.log(np.maximum(ro_arr, 1.1)), 52.0)

def _jra_genryo(j_str):
    s = str(j_str)
    if "★" in s: return 4.0
    if "▲" in s: return 3.0
    if "△" in s or "◇" in s: return 2.0
    if "☆" in s: return 1.0
    return 0.0

jk_base = df["騎手"].map(lambda x: next((v for k,v in tjk.items() if k in str(x)), 0)).values
gen_kg = df["騎手"].map(_jra_genryo).values
kn_arr = pd.to_numeric(df["斤量"], errors="coerce").fillna(55.0).values
race_mean_kn = df.groupby(["開催", "レース番号"])["斤量"].transform(lambda s: pd.to_numeric(s, errors="coerce").fillna(55.0).mean()).values
rel_kn_adv = (race_mean_kn - kn_arr) * 1.8 + gen_kg * 1.2

cond_synergy = interact_bonus * 1.35 + rel_kn_adv
df["激変サイン"] = np.where((interact_bonus >= 4.5) & (rel_kn_adv >= 2.5), "展開利×軽斤量", np.where(gen_kg >= 4.0, "減量4kg利", np.where(gen_kg >= 3.0, "減量3kg利", np.where(gen_kg >= 2.0, "減量2kg利", np.where(interact_bonus >= 5.5, "展開・枠順利", "")))))
df["不利補正値"] = np.round(np.maximum(0.0, cond_synergy), 1)

df["着順着差指数"] = np.round(np.clip(base_mkt + np.maximum(0.0, cond_synergy) * 0.45, 22, 95), 1)
df["ラップタイム指数"] = np.round(np.clip(base_mkt * 0.85 + 8.0 + df["クラス補正"] * 0.6 + np.maximum(0.0, interact_bonus) * 0.4, 22, 95), 1)
df["血統適性"] = np.round(np.clip(52.0 + np.where(df["馬場"] == "ダート", (pd.to_numeric(df["枠番"], errors="coerce").fillna(4) - 4.5) * 1.3, (4.5 - pd.to_numeric(df["枠番"], errors="coerce").fillna(4)) * 1.3), 25, 92), 1)
df["枠順展開適合"] = np.round(np.clip(50.0 + interact_bonus * 1.4, 25, 92), 1)
df["厩舎騎手勝負度"] = np.round(np.clip(50.0 + jk_base * 1.6 + rel_kn_adv, 25, 95), 1)
df["ローテ体調"] = np.round(np.clip(52.0 + rel_kn_adv * 0.7, 25, 92), 1)
df["調教指数"] = np.round(np.clip(base_mkt * 0.4 + 32.0 + jk_base * 0.6 + np.maximum(0.0, rel_kn_adv) * 0.4, 25, 94), 1)
df["道悪適性"] = np.round(np.clip(50.0 + np.where(df["馬場"] == "ダート", 3.0, 0.0), 25, 92), 1)

raw_sc = (df["着順着差指数"]*0.35 + df["ラップタイム指数"]*0.22 + df["厩舎騎手勝負度"]*0.16 + df["枠順展開適合"]*0.12 + df["調教指数"]*0.08 + df["血統適性"]*0.07)
df["能力スコア"] = np.round(np.clip(raw_sc, 24, 94), 1)
wp, t3p, odds, exps = np.zeros(n), np.zeros(n), np.zeros(n), np.zeros(n)
for _, g in df.groupby(["開催","レース番号"]):
    ix = g.index.to_numpy()
    sc = g["能力スコア"].values
    e = np.exp((sc - np.mean(sc)) / 5.5)
    w = e / np.sum(e)
    t3 = np.clip(w * 2.6 + 0.03, 0.02, 0.88)
    real_od = g["実オッズ"].values
    sim_od = np.round(np.clip(0.78 / np.maximum(0.008, w), 1.3, 150.0), 1)
    od = np.where(real_od > 1.0, real_od, sim_od)
    wp[ix], t3p[ix], odds[ix], exps[ix] = np.round(w*100, 1), np.round(t3*100, 1), od, np.round(((w*od*0.65) + (t3*(od*0.25+0.6)*0.35))*100, 1)
df["AI予測勝率"], df["AI予測3着内率"], df["単勝オッズ"], df["期待値スコア"], df["更新日時"] = wp, t3p, odds, exps, now.strftime("%Y/%m/%d %H:%M")

p_map_r = {'01':'札幌','02':'函館','03':'福島','04':'新潟','05':'東京','06':'中山','07':'中京','08':'京都','09':'阪神','10':'小倉'}
k_list = [ln.strip() for ln in open("target_kaisai.txt", encoding="utf-8") if ln.strip()] if os.path.exists("target_kaisai.txt") else []
res_map = {}
def fetch_res_one(args):
    kc, r_n = args
    kl = f"{int(kc[6:8])}回{p_map_r.get(kc[4:6],'東京')}{int(kc[8:10])}日"
    u_r = f"https://race{d_c}netkeiba{d_c}com/race/result.html?race_id={kc}{r_n:02d}"
    out = {}
    try:
        rb = urllib.request.urlopen(urllib.request.Request(u_r, headers={"User-Agent": "Mozilla/5.0"}), timeout=10).read()
        rt = rb.decode("euc-jp", errors="ignore")
        sp_r = BeautifulSoup(rt, "lxml")
        for tr in sp_r.select("tr.HorseList"):
            tds = [re.sub(r"\s+", "", td.get_text()) for td in tr.find_all("td")]
            if len(tds) >= 3 and tds[0].isdigit() and tds[1].isdigit() and tds[2].isdigit():
                rk_v, wk_v, um_v = int(tds[0]), int(tds[1]), int(tds[2])
                if 1 <= rk_v <= 18 and 1 <= wk_v <= 8 and 1 <= um_v <= 18:
                    out[(kl, r_n, um_v)] = rk_v
    except Exception:
        pass
    return out

with ThreadPoolExecutor(max_workers=8) as ex_r:
    for d_part in ex_r.map(fetch_res_one, [(kc, r_n) for kc in k_list for r_n in range(1, 13)]):
        res_map.update(d_part)

df["実着順"] = [res_map.get((str(r["開催"]), int(r["レース番号"]), int(r["馬番"])), 0) for _, r in df.iterrows()]
done_keys = set(df[df["実着順"] > 0][["開催", "レース番号"]].drop_duplicates().itertuples(index=False, name=None))
is_done_race = df.apply(lambda r: (r["開催"], r["レース番号"]) in done_keys, axis=1)

snap_file = "pre_race_snapshots.csv"
snap_df = pd.read_csv(snap_file) if os.path.exists(snap_file) else pd.DataFrame()
pre_df = df[~is_done_race].copy()
if not pre_df.empty:
    pre_df["予測区分"] = "発走前固定"
    if not snap_df.empty:
        all_cols_s = list(dict.fromkeys(list(snap_df.columns) + list(pre_df.columns)))
        snap_df = pd.concat([snap_df.reindex(columns=all_cols_s), pre_df.reindex(columns=all_cols_s)], ignore_index=True)
    else:
        snap_df = pre_df.copy()
    snap_df = snap_df.drop_duplicates(subset=["開催", "レース番号", "馬番"], keep="last")
    snap_df.to_csv(snap_file, index=False, encoding="utf-8-sig")

df["予測区分"] = np.where(is_done_race, "事後取得(検証除外)", "発走前固定")
df.to_csv("latest_races.csv", index=False, encoding="utf-8-sig")
print("Saved rows:", len(df))

done_df = df[is_done_race].copy()
if not done_df.empty:
    if not snap_df.empty:
        snap_done = snap_df[snap_df.apply(lambda r: (r["開催"], r["レース番号"]) in done_keys, axis=1)].copy()
    else:
        snap_done = pd.DataFrame()

    if not snap_done.empty:
        drop_old = [c for c in ["実着順", "確定オッズ", "予測区分"] if c in snap_done.columns]
        snap_base = snap_done.drop(columns=drop_old)
        res_only = done_df[["開催", "レース番号", "馬番", "実着順", "実オッズ"]].rename(columns={"実オッズ": "確定オッズ"}).drop_duplicates(subset=["開催", "レース番号", "馬番"], keep="last")
        merged_done = pd.merge(snap_base, res_only, on=["開催", "レース番号", "馬番"], how="left")
        merged_done["実着順"] = merged_done["実着順"].fillna(0).astype(int)
        merged_done["予測区分"] = "発走前固定"
        matched_idx = set(merged_done[["開催", "レース番号", "馬番"]].itertuples(index=False, name=None))
        unmatched = done_df[~done_df.apply(lambda r: (r["開催"], r["レース番号"], r["馬番"]) in matched_idx, axis=1)].copy()
        unmatched["確定オッズ"] = unmatched["実オッズ"]
        unmatched["予測区分"] = "事後取得(検証除外)"
        all_cols_d = list(dict.fromkeys(list(merged_done.columns) + list(unmatched.columns)))
        final_done = pd.concat([merged_done.reindex(columns=all_cols_d), unmatched.reindex(columns=all_cols_d)], ignore_index=True)
    else:
        final_done = done_df.copy()
        final_done["確定オッズ"] = final_done["実オッズ"]
        final_done["予測区分"] = "事後取得(検証除外)"

    hist_file = "history_races.csv"
    if os.path.exists(hist_file):
        old_h = pd.read_csv(hist_file)
        if "予測区分" not in old_h.columns:
            old_h["予測区分"] = "従来蓄積"
        all_cols_h = list(dict.fromkeys(list(old_h.columns) + list(final_done.columns)))
        old_h = old_h.reindex(columns=all_cols_h)
        final_done = final_done.reindex(columns=all_cols_h)
        old_h["_prio"] = np.where(old_h["予測区分"] == "発走前固定", 2, np.where(old_h["予測区分"] == "従来蓄積", 1, 0))
        final_done["_prio"] = np.where(final_done["予測区分"] == "発走前固定", 2, 0)
        comb_h = pd.concat([old_h, final_done], ignore_index=True)
        sort_cols = ["_prio"] + (["更新日時"] if "更新日時" in comb_h.columns else [])
        comb_h = comb_h.sort_values(sort_cols, na_position="first").drop_duplicates(subset=["開催", "レース番号", "馬番"], keep="last").drop(columns=["_prio"])
        comb_h.to_csv(hist_file, index=False, encoding="utf-8-sig")
    else:
        final_done.to_csv(hist_file, index=False, encoding="utf-8-sig")

    if not snap_df.empty:
        snap_remain = snap_df[~snap_df.apply(lambda r: (r["開催"], r["レース番号"]) in done_keys, axis=1)].copy()
        snap_remain.to_csv(snap_file, index=False, encoding="utf-8-sig")
def update_graded_race_history():
    import os
    import re
    import urllib.parse
    import urllib.request
    import pandas as pd

    try:
        if not os.path.exists("latest_races.csv"):
            print("latest_races.csv が見つかりません")
            return
        ldf = pd.read_csv("latest_races.csv")
        if ldf.empty or "レース名" not in ldf.columns:
            return
        g_races = []
        for rn in ldf["レース名"].dropna().unique():
            s = str(rn)
            if any(g in s for g in ("(G1)", "(G2)", "(G3)", "（G1）", "（G2）", "（G3）")):
                clean_n = re.sub(r"^\d+R\s*", "", s)
                clean_n = re.sub(r"[\(（]G[123][\)）]", "", clean_n).strip()
                if clean_n and clean_n not in g_races:
                    g_races.append(clean_n)
        if not g_races:
            print("対象重賞なし")
            return

        gh_file = "graded_history.csv"
        old_gh = pd.read_csv(gh_file) if os.path.exists(gh_file) else pd.DataFrame()
        done_races = set(old_gh["対象重賞"].dropna().unique()) if (not old_gh.empty and "対象重賞" in old_gh.columns) else set()
        target_races = [r for r in g_races if r not in done_races]
        if not target_races:
            print("重賞過去データ: すべて取得済み")
            return

        hdr = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
        new_rows = []
        base_db = "".join(["https", "://", "db", ".", "netkeiba", ".", "com"])

        for r_title in target_races[:3]:
            q_enc = urllib.parse.quote(r_title.encode("euc-jp", errors="ignore"))
            search_url = f"{base_db}/?pid=race_list&word={q_enc}&list=100"
            req = urllib.request.Request(search_url, headers=hdr)
            with urllib.request.urlopen(req, timeout=15) as resp:
                raw = resp.read()
            html_s = raw.decode("euc-jp", errors="replace")
            rids = list(dict.fromkeys(re.findall(r"/race/(\d{12})/", html_s)))[:10]

            for rid in rids:
                r_url = f"{base_db}/race/{rid}/"
                r_req = urllib.request.Request(r_url, headers=hdr)
                with urllib.request.urlopen(r_req, timeout=15) as r_resp:
                    r_html = r_resp.read().decode("euc-jp", errors="replace")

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
        else:
            print("重賞過去データ: 該当0件")
    except Exception as e:
        print(f"重賞過去データ取得スキップ: {e}")

update_graded_race_history()
