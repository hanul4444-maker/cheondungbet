"""바닥벳 신호 계산 기본 함수. 일봉 배열 i일까지의 정보만 사용."""
import numpy as np

WATCH = 20          # 감시 거래일 (도달일 포함)

def pivots(x, high=False):
    """앞뒤 2일보다 모두 낮은(높은) 날. 같은 값 제외. 확정일 = i+2"""
    v = -x if high else x
    n = len(v); m = np.zeros(n, bool)
    if n >= 5:
        c = v[2:-2]
        m[2:-2] = (c < v[:-4]) & (c < v[1:-3]) & (c < v[3:-1]) & (c < v[4:])
    return np.flatnonzero(m)

def rsi(close, p=14):
    n = len(close); out = np.full(n, np.nan)
    if n <= p: return out
    d = np.diff(close); g = np.maximum(d, 0); l = np.maximum(-d, 0)
    ag, al = g[:p].mean(), l[:p].mean()
    for i in range(p, n):
        if i > p:
            ag = (ag*(p-1)+g[i-1])/p; al = (al*(p-1)+l[i-1])/p
        out[i] = 100*ag/(ag+al) if ag+al > 0 else np.nan
    return out

class Series:
    def __init__(s, o, h, l, c, v):
        s.o, s.h, s.l, s.c, s.v = (np.asarray(a, float) for a in (o, h, l, c, v))
        s.n = len(s.c); s.rsi = rsi(s.c); s.pl = pivots(s.l); s.ph = pivots(s.h, True)

def s1_recover(s, d0, end):
    """전저점 이탈 후 회복: P=도달일 직전 20일 최저가, 이탈 당일~+2일 안에 종가가 P 초과"""
    if d0 < 20: return None
    P = s.l[d0-20:d0].min()
    for b in range(d0, end+1):
        if s.l[b] <= P*0.995:
            for t in range(b, min(b+3, s.n)):
                if s.c[t] > P: return t
            return None          # 기한 내 미회복이면 종료 (기한 연장 없음)
    return None

def s2_rsi(s, d0, end):
    for k in range(1, len(s.pl)):
        a, b = s.pl[k-1], s.pl[k]; t = b+2
        if t < d0: continue
        if t > end or t >= s.n: break
        if 5 <= b-a <= 40 and s.l[b] <= s.l[a]*0.995 and s.rsi[b]-s.rsi[a] >= 5:
            return int(t)
    return None

def s3_volume(s, d0, end):
    for t in range(max(d0, 25), end+1):
        V = s.v[t-25:t-5].mean()
        if V > 0 and s.v[t-5:t].mean() <= 0.5*V and s.v[t] >= 2*V and s.c[t] > s.o[t] and s.c[t] > s.h[t-1]:
            return t
    return None

def s4_structure(s, d0, end):
    """(저점 상승 알림일, 고점 돌파 알림일). 돌파는 L2 확정일부터 10거래일, 감시 중 시작한 판정은 기한까지 유지"""
    low_alert = brk = None
    for k in range(1, len(s.pl)):
        a, b = s.pl[k-1], s.pl[k]; t0 = int(b+2)
        if t0 < d0: continue
        if t0 > end or t0 >= s.n: break
        mid = s.ph[(s.ph > a) & (s.ph < b)]
        if not len(mid) or s.l[b] < s.l[a]*1.005: continue
        H = s.h[mid].max()
        if low_alert is None: low_alert = t0
        if (s.c[b+1:t0] < s.l[b]).any(): continue
        for t in range(t0, min(t0+10, s.n)):
            if s.c[t] < s.l[b]: break
            if s.c[t] > H:
                if brk is None or t < brk: brk = t
                break
    return low_alert, brk

def s5_trend(s, d0, end):
    for t in range(max(d0, 60), end+1):
        hs = s.ph[(s.ph+2 <= t-1) & (s.ph >= t-59)]   # 어제까지 확정 = '확정 다음 날부터'
        if len(hs) < 2: continue
        i, j = hs[-2], hs[-1]
        if not (s.h[j] < s.h[i] and j-i >= 5): continue
        slope = (s.h[j]-s.h[i])/(j-i)
        y, now = s.h[j]+slope*(t-1-j), s.h[j]+slope*(t-j)
        if now > 0 and s.c[t-1] <= y and s.c[t] >= now*1.005:
            return t
    return None

def detect(s, d0):
    end = min(d0+WATCH-1, s.n-1)
    low4, brk4 = s4_structure(s, d0, end)
    return {"S1": s1_recover(s, d0, end), "S2": s2_rsi(s, d0, end), "S3": s3_volume(s, d0, end),
            "S4": brk4, "S4a": low4, "S5": s5_trend(s, d0, end)}
