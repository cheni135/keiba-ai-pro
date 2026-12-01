import urllib.request

urls = [
    ("PC出馬表", "https://netkeiba.com"),
    ("SP出馬表", "https://netkeiba.com"),
    ("オッズAPI", "https://netkeiba.com"),
    ("レース結果", "https://netkeiba.com"),
]

for name, u in urls:
    try:
        req = urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X)"})
        res = urllib.request.urlopen(req, timeout=10)
        body = res.read().decode("euc-jp", errors="ignore")
        print(f"OK [{name}] status={res.status} len={len(body)} has_horse={'ドウデュース' in body or '馬名' in body or 'data' in body}")
    except Exception as e:
        print(f"NG [{name}] err={e}")
