"""바닥벳 현재가 갱신. list.json의 종목을 묶어서 조회해 prices.json을 만든다."""
import json, sys, datetime, urllib.request

URL = "https://polling.finance.naver.com/api/realtime?query=SERVICE_ITEM:"
KST = datetime.timezone(datetime.timedelta(hours=9))


def fetch(codes):
    req = urllib.request.Request(URL + ",".join(codes), headers={"User-Agent": "Mozilla/5.0"})
    raw = urllib.request.urlopen(req, timeout=20).read()
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        text = raw.decode("cp949", "replace")
    out = {}
    for area in json.loads(text)["result"]["areas"]:
        for d in area.get("datas", []):
            out[d["cd"]] = d
    return out


def update(stocks, old, got, now):
    today = now.date().isoformat()
    prices = {}
    for s in stocks:
        code = s["code"]
        prev = old.get(code, {})
        d = got.get(code)
        if not d or not d.get("nv"):
            if prev:
                prices[code] = prev  # 조회 실패: 지난 값과 시각을 그대로 둔다
            continue
        is_open = d.get("ms") == "OPEN"
        open_date = today if is_open else prev.get("openDate")
        hits = dict(prev.get("hits", {}))
        if today >= s["added"]:
            # 저가는 오늘 장이 열린 날에만 인정 (휴장일에 지난 거래일 저가로 도달 처리하지 않기 위함)
            seen = [d["nv"]]
            if open_date == today and d.get("lv"):
                seen.append(d["lv"])
            for level in s["levels"]:
                if min(seen) <= level:
                    hits.setdefault(str(level), today)
        prices[code] = {"price": d["nv"], "low": d.get("lv"), "at": now.strftime("%Y-%m-%d %H:%M"),
                        "openDate": open_date, "hits": hits}
    return prices


def main(list_path, old_path, out_path):
    stocks = json.load(open(list_path, encoding="utf-8"))["stocks"]
    try:
        old = json.load(open(old_path, encoding="utf-8"))["prices"]
    except (OSError, ValueError, KeyError):
        old = {}
    codes = [s["code"] for s in stocks]
    got, failed = {}, 0
    for i in range(0, len(codes), 50):
        try:
            got.update(fetch(codes[i:i + 50]))
        except Exception as e:
            failed += 1
            print("조회 실패:", type(e).__name__, e)
    print(f"등록 {len(codes)} / 조회 {len(got)} / 실패 묶음 {failed}")
    if codes and not got:
        sys.exit(1)
    now = datetime.datetime.now(KST)
    json.dump({"at": now.strftime("%Y-%m-%d %H:%M"), "missing": len(set(codes) - set(got)),
               "prices": update(stocks, old, got, now)},
              open(out_path, "w", encoding="utf-8"), ensure_ascii=False)


if __name__ == "__main__":
    main(*sys.argv[1:4])
