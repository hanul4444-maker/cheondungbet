"""바닥벳 「준비 / 반등 확인」 신호 (명세 v3.0 핵심 10개, 기존형).
공개 일봉(FinanceData/marcap)으로 전 종목을 미리 계산해 종목별 파일로 만든다.
회장님의 종목·바닥 가격은 여기서 쓰지 않는다. 감시 시작일은 화면이 정한다.
사용: python3 update_signals.py 일봉폴더 저장폴더"""
import glob, json, os, sys
import numpy as np, pandas as pd
import signals as g

LOWS = 250      # 감시 시작일을 찾는 데 주는 저가 개수
STARTS = 60     # 감시 시작일 후보 (최근 거래일 수)


def adjust(close, changes):
    """분할·병합 등을 최신 가격 기준으로 맞추는 배수"""
    r = np.ones(len(close))
    r[1:] = (close[1:] - changes[1:]) / close[:-1]
    r[~np.isfinite(r) | (r <= 0) | (np.abs(r - 1) < 0.002)] = 1.0
    f = np.ones(len(close))
    f[:-1] = np.cumprod(r[::-1])[::-1][1:]
    return f


def ema(x, n):
    out = np.full(len(x), np.nan)
    ok = np.flatnonzero(np.isfinite(x))
    if len(ok) < n:
        return out
    i = ok[0] + n - 1
    out[i] = x[ok[0]:i + 1].mean()
    for k in range(i + 1, len(x)):
        out[k] = out[k - 1] + 2 / (n + 1) * (x[k] - out[k - 1])
    return out


def prepare(o, h, l, c, v):
    s = g.Series(o, h, l, c, v)
    macd = ema(s.c, 12) - ema(s.c, 26)
    s.hist = macd - ema(macd, 9)
    return s


def first(cond, a, b):
    for t in range(a, b):
        if cond(t):
            return int(t)
    return None


def t01(s, d0, end):
    t = g.s1_recover(s, d0, end)
    if t is None:
        return None
    P = s.l[d0 - 20:d0].min()
    return t, first(lambda k: s.c[k] < P, t + 1, min(t + 4, s.n))


def t02(s, d0, end):
    t = g.s2_rsi(s, d0, end)
    if t is None:
        return None
    return t, first(lambda k: s.c[k] < s.l[t - 2], t + 1, min(end + 1, s.n))


def t03(s, d0, end):
    t = g.s3_volume(s, d0, end)
    if t is None:
        return None
    return t, first(lambda k: s.c[k] < s.l[t], t + 1, min(t + 4, s.n))


def t04_t08(s, d0, end):
    low, brk = g.s4_structure(s, d0, end)
    a = None if low is None else (low, first(lambda k: s.c[k] < s.l[low - 2], low + 1, min(end + 1, s.n)))
    b = None if brk is None else (brk, None)
    return a, b


def t05(s, d0, end):
    h = s.hist
    up = lambda t: t >= 3 and h[t - 2] < h[t - 1] < h[t] < 0
    t = first(lambda t: up(t) and not up(t - 1), d0, end + 1)
    if t is None:
        return None
    return t, first(lambda k: h[k] < 0 and h[k] < h[k - 1], t + 1, min(end + 1, s.n))


def t06(s, d0, end):
    def hit(t):
        if t < 20:
            return False
        body, wick, rng = abs(s.c[t] - s.o[t]), min(s.o[t], s.c[t]) - s.l[t], s.h[t] - s.l[t]
        return rng > 0 and wick >= 2 * body and wick >= 0.5 * rng and s.v[t] >= 2 * s.v[t - 20:t].mean()
    t = first(hit, d0, end + 1)
    if t is None:
        return None
    return t, first(lambda k: s.l[k] < s.l[t], t + 1, min(end + 1, s.n))


def t07(s, d0, end):
    t = g.s5_trend(s, d0, end)
    if t is None:
        return None
    hs = s.ph[(s.ph + 2 <= t - 1) & (s.ph >= t - 59)]
    i, j = hs[-2], hs[-1]
    line = lambda k: s.h[j] + (s.h[j] - s.h[i]) / (j - i) * (k - j)
    return t, first(lambda k: s.c[k] < line(k), t + 1, min(t + 4, s.n))


def t09(s, d0, end):
    best = None
    for k in range(1, len(s.pl)):
        a, b = s.pl[k - 1], s.pl[k]
        if not (5 <= b - a <= 40 and abs(s.l[b] - s.l[a]) <= 0.02 * s.l[a]):
            continue
        mid = s.ph[(s.ph > a) & (s.ph < b)]
        if not len(mid):
            continue
        H, floor = s.h[mid].max(), min(s.l[a], s.l[b])
        if H < 1.05 * max(s.l[a], s.l[b]):
            continue
        for t in range(b + 2, min(end + 1, s.n)):
            if (s.l[b + 1:t + 1] < floor).any():
                break
            if s.c[t] > H and s.c[t - 1] <= H:
                if t >= d0 and (best is None or t < best[0]):
                    best = (t, floor)
                break
    if best is None:
        return None
    t, floor = best
    return int(t), first(lambda k: s.l[k] < floor, t + 1, min(end + 1, s.n))


def t10(s, d0, end):
    """직전 고점 돌파(T08) 뒤 첫 눌림목. 확인된 날만 신호."""
    _, k = g.s4_structure(s, d0, end)
    if k is None:
        return None
    R = None
    for n in range(1, len(s.pl)):
        a, b = s.pl[n - 1], s.pl[n]
        mid = s.ph[(s.ph > a) & (s.ph < b)]
        if len(mid) and s.l[b] >= s.l[a] * 1.005 and b + 2 <= k < b + 12 and s.c[k] > s.h[mid].max():
            R = s.h[mid].max()
            break
    if R is None:
        return None
    reached = False
    for t in range(k, min(k + 16, s.n)):
        if t > k and s.l[t] < 0.99 * R:
            return None
        if reached and s.l[t] <= 1.01 * R:              # 첫 접근일
            for u in range(t + 1, min(t + 4, s.n)):
                if s.l[u] < 0.99 * R:
                    return None
                if s.c[u] > s.o[u] and s.c[u] > s.h[t]:
                    return int(u), first(lambda x: s.l[x] < 0.99 * R, u + 1, min(end + 1, s.n))
            return None
        reached = reached or s.c[t] >= 1.03 * R
    return None


def detect(s, d0):
    """d0 = 바닥에 닿은 날. {신호번호: (신호일, 무효일 또는 None)}"""
    end = min(d0 + g.WATCH - 1, s.n - 1)
    four, eight = t04_t08(s, d0, end)
    got = {1: t01(s, d0, end), 2: t02(s, d0, end), 3: t03(s, d0, end), 4: four, 5: t05(s, d0, end),
           6: t06(s, d0, end), 7: t07(s, d0, end), 8: eight, 9: t09(s, d0, end), 10: t10(s, d0, end)}
    return {k: v for k, v in got.items() if v is not None}


def trend(s, day):
    """추세: down(하락) → try(저점 높아짐) → up(직전 고점 종가 돌파). 종가가 기준 저점 아래면 하락.
    하락 중에도 직전 고점을 종가로 넘으면 바로 up. 하락인데 종가가 60일선 위면 pull(조정).
    직전 고점 = 바닥 이후 확정 고점 중 가장 높은 값 (없으면 바닥 전 마지막 확정 고점)"""
    state, start, b, tried, upday, line, stop = 'down', 0, 0, None, None, None, None
    for t in range(s.n):
        lows, highs = s.pl[s.pl <= t - 2], s.ph[s.ph <= t - 2]
        if state == 'up':
            after = lows[lows >= start]
            if len(after):
                stop = s.l[after[-1]]
            if stop is not None and s.c[t] < stop:
                state, start, b, tried, upday = 'down', t, t, None, None
            continue
        if state == 'try' and s.c[t] < s.l[b]:       # 바닥 아래 마감: 시도 취소
            state, start, b, tried = 'down', t, t, None
        if state == 'down' and (s.l[t] < s.l[b] or b < start):
            b = t
        if state == 'down' and (lows[lows > b] > b).any() and (s.l[lows[lows > b]] >= s.l[b] * 1.005).any():
            state, tried = 'try', t
        after, before = highs[highs > b], highs[highs < b]
        line = s.h[after].max() if len(after) else (s.h[before[-1]] if len(before) else None)
        if line is not None and s.c[t] > line:       # 눌림 없이 V자로 넘는 경우 포함
            state, upday, start = 'up', t, b
            stop = s.l[lows[-1]] if len(lows) and lows[-1] >= b else s.l[b]
    r = lambda v: None if v is None or not np.isfinite(v) else int(round(float(v)))
    ma = {f'm{n}': r(s.c[-n:].mean()) if s.n >= n else None for n in (20, 60, 120)}
    if state == 'down' and ma['m60'] and s.c[-1] >= ma['m60']:
        state = 'pull'
    return {'s': state, 'line': r(line), 'stop': r(stop) if state == 'up' else (r(s.l[b]) if state == 'try' else None),
            'bd': day[b], 'bp': r(s.l[b]), 'td': None if tried is None else day[tried],
            'ud': None if upday is None else day[upday], **ma}


RECENT = 20     # 패턴을 보여 주는 기간 (거래일)
NEAR_LOW = 1.03  # 봉 패턴은 바닥권에서만: 패턴 저가가 20일 최저가의 3% 이내


def candle(s, t):
    """t일에 완성된 봉 패턴 [(번호, 패턴 저가)]. 1 상승 장악형, 2 상승 잉태형, 3 샛별형(모닝스타)"""
    got = []
    if t < 22:
        return got
    o, c, l = s.o, s.c, s.l
    body = lambda k: abs(c[k] - o[k])
    avg = lambda k: np.abs(c[k - 20:k] - o[k - 20:k]).mean()
    a = t - 1
    if c[a] < o[a] and c[t] > o[t]:
        if o[t] <= c[a] and c[t] >= o[a] and (o[t] < c[a] or c[t] > o[a]):
            got.append((1, min(l[a], l[t])))
        if body(a) >= 1.5 * avg(a) and o[t] >= c[a] and c[t] <= o[a] and body(t) < body(a):
            got.append((2, min(l[a], l[t])))
    a, b = t - 2, t - 1
    if (c[a] < o[a] and body(a) >= 1.5 * avg(a) and body(b) <= 0.3 * body(a)
            and max(o[b], c[b]) <= c[a] and c[t] > o[t] and c[t] > (o[a] + c[a]) / 2):
        got.append((3, min(l[a], l[b], l[t])))
    return [(k, low) for k, low in got if low <= NEAR_LOW * l[t - 19:t + 1].min()]


def turns(s, upto):
    """upto일까지 확정된 변곡점을 저점·고점이 번갈아 나오게 정리. 같은 종류가 이어지면 더 극단값"""
    pts = sorted([(i, 'L', s.l[i]) for i in s.pl if i + 2 <= upto] + [(i, 'H', s.h[i]) for i in s.ph if i + 2 <= upto])
    out = []
    for i, k, v in pts:
        if out and out[-1][1] == k:
            if (v <= out[-1][2]) if k == 'L' else (v >= out[-1][2]):
                out[-1] = (i, k, v)
        else:
            out.append((i, k, v))
    return out


def shoulders(s, t):
    """t일 종가가 역헤드앤숄더 목선을 처음 넘으면 우측 어깨 저가, 아니면 None"""
    q = turns(s, t)
    if q and q[-1][1] == 'H':
        q = q[:-1]
    if len(q) < 5:
        return None
    (a, _, L), (i, _, P), (b, _, H), (j, _, Q), (r, _, R) = q[-5:]
    if [x[1] for x in q[-5:]] != ['L', 'H', 'L', 'H', 'L'] or t - a > 60:
        return None
    if not (H <= 0.97 * min(L, R) and abs(R - L) <= 0.03 * L):
        return None
    line = lambda k: Q + (Q - P) * (k - j) / (j - i)
    if s.c[t] > line(t) and s.c[t - 1] <= line(t - 1) and s.l[r + 1:t + 1].min() >= R:
        return R
    return None


def double(s, t):
    """t일 종가가 쌍바닥 중간 고점을 처음 넘으면 두 저점 중 낮은 값, 아니면 None (A33 규칙)"""
    lows = s.pl[s.pl + 2 <= t]
    for k in range(len(lows) - 1, 0, -1):
        a, b = lows[k - 1], lows[k]
        if not (5 <= b - a <= 40 and abs(s.l[b] - s.l[a]) <= 0.02 * s.l[a]):
            continue
        mid = s.ph[(s.ph > a) & (s.ph < b)]
        if not len(mid):
            continue
        H, floor = s.h[mid].max(), min(s.l[a], s.l[b])
        if H < 1.05 * max(s.l[a], s.l[b]) or (s.l[b + 1:t + 1] < floor).any():
            continue
        if s.c[t] > H and s.c[t - 1] <= H and not (s.c[b + 1:t] > H).any():
            return floor
    return None


def patterns(s, day):
    """최근 RECENT일의 패턴 [번호, 날짜, 무효일]. 4 = 역헤드앤숄더, 5 = 쌍바닥"""
    out = []
    for t in range(max(22, s.n - RECENT), s.n):
        got = candle(s, t)
        low = shoulders(s, t)
        if low is not None:
            got.append((4, low))
        low = double(s, t)
        if low is not None:
            got.append((5, low))
        for k, floor in got:
            bad = first(lambda x: s.l[x] < floor, t + 1, s.n)
            out.append([k, day[t], None if bad is None else day[bad]])
    return out


def one(x):
    f = adjust(x.Close.values.astype(float), x.Changes.values.astype(float))
    ok = ((x.Volume > 0) & (x.Open > 0) & (x.Low > 0)).values
    if ok.sum() < 60:
        return None
    o, h, l, c = (x[k].values[ok] * f[ok] for k in ('Open', 'High', 'Low', 'Close'))
    v = x.Volume.values[ok] / f[ok]
    day = [str(d)[:10] for d in x.Date.values[ok]]
    s = prepare(o, h, l, c, v)
    watch = {}
    for d0 in range(max(20, s.n - STARTS), s.n):
        got = detect(s, d0)
        if got:
            watch[day[d0]] = [[k, day[t], None if bad is None else day[bad]] for k, (t, bad) in got.items()]
    return {'d': day[-LOWS:], 'l': [int(round(a)) for a in l[-LOWS:]],
            'h': [int(round(a)) for a in h[-LOWS:]], 'w': watch, 't': trend(s, day), 'p': patterns(s, day),
            'c': [int(round(a)) for a in c[-300:]], 'v': [int(round(a)) for a in v[-LOWS:]]}


def main(data, out):
    cols = ['Code', 'Name', 'Open', 'High', 'Low', 'Close', 'Changes', 'Volume', 'Market', 'Date']
    df = pd.concat([pd.read_parquet(p, columns=cols) for p in sorted(glob.glob(f'{data}/marcap-*.parquet'))])
    df = df[df.Market.isin(['KOSPI', 'KOSDAQ', 'KOSDAQ GLOBAL']) & df.Code.str.endswith('0')]
    df = df.sort_values(['Code', 'Date'])
    last = df.Date.max()
    os.makedirs(out, exist_ok=True)
    n = 0
    for code, x in df.groupby('Code', sort=False):
        if x.Date.iloc[-1] != last:      # 상장폐지 등
            continue
        r = one(x)
        if r:
            json.dump(r, open(f'{out}/{code}.json', 'w'), separators=(',', ':'))
            n += 1
    if n < 2000:
        raise SystemExit(f'계산 종목이 너무 적음: {n}')
    json.dump({'date': str(last)[:10], 'count': n}, open(f'{out}/asof.json', 'w'))
    print('계산', n, str(last)[:10])


if __name__ == '__main__':
    main(*sys.argv[1:3])
