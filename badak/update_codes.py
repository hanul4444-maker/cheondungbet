"""바닥벳 종목 추가용 이름표(종목명→코드)를 하루 한 번 만든다. 가격과 목록은 server.gs(구글)가 맡는다."""
import json, sys, datetime, urllib.request

KST = datetime.timezone(datetime.timedelta(hours=9))


def fetch_codes():
    """종목명 → 코드 이름표 (화면의 종목 추가용)"""
    items = []
    for market in ("KOSPI", "KOSDAQ"):
        for page in range(1, 60):
            req = urllib.request.Request(
                f"https://m.stock.naver.com/api/stocks/marketValue/{market}?page={page}&pageSize=100",
                headers={"User-Agent": "Mozilla/5.0"})
            rows = json.loads(urllib.request.urlopen(req, timeout=20).read().decode("utf-8"))["stocks"]
            items += [[r["stockName"], r["itemCode"]] for r in rows]
            if len(rows) < 100:
                break
    if len(items) < 2000:
        raise ValueError(f"이름표가 너무 적음: {len(items)}")
    return items


def codes_file(path):
    """하루 한 번만 새로 받는다. 실패하면 지난 이름표를 그대로 둔다."""
    today = datetime.datetime.now(KST).date().isoformat()
    try:
        if json.load(open(path, encoding="utf-8"))["date"] == today:
            return
    except (OSError, ValueError, KeyError):
        pass
    try:
        items = fetch_codes()
        json.dump({"date": today, "items": items}, open(path, "w", encoding="utf-8"), ensure_ascii=False)
        print("이름표", len(items))
    except Exception as e:
        print("이름표 조회 실패:", type(e).__name__, e)


if __name__ == "__main__":
    codes_file(sys.argv[1])
