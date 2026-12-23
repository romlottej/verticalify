"""Finds the cuts of a video, and for every shot where an upright crop should sit.

shots(path) -> [seconds]                 the first picture of every shot
find(path, start, end) -> Crop           where the crop sits during one shot

Needs ffmpeg, numpy and opencv. With onnxruntime and data/speaker.onnx it also hears who speaks.
Reads through a pipe, so the length of the video does not matter."""
import json, subprocess, sys
from collections import deque
from fractions import Fraction
from pathlib import Path
from typing import NamedTuple
import numpy as np
try: import cv2
except ImportError: cv2 = None                                     # then every crop is in the middle

DATA = Path(__file__).parent / 'data'; FACES, SPEAKER = DATA / 'yunet.onnx', DATA / 'speaker.onnx'
QUIET = {'creationflags': 0x08000000} if sys.platform == 'win32' else {}      # no black window
RATE, WIDE, COLS = 5, 960, 48                                      # looks per second, their width, columns of the "what stands out" profile
ZOOM = 1.25

class Face(NamedTuple):
    x: float; y: float; w: float; h: float                         # middle and size, 0..1 of the picture
    score: float; turn: float; eyes: float                         # turn: nose left (-) or right (+) of the eyes, in face widths
    patch: np.ndarray                                              # 24 x 24 grey, to tell a printed face from a living one
class Look(NamedTuple):
    t: float; faces: list; cam: float; stands_out: np.ndarray | None       # cam: how far the picture slid since the last look, in picture widths
class Crop(NamedTuple):
    keys: list                                                     # (seconds from the start, x, y, zoom): x, y = middle of the crop, straight lines between
    sure: float; reason: str; people: list; thumb: bytes = b''

# ---------------------------------------------------------------- reading
def info(path, run=subprocess.Popen):
    p = run(['ffprobe', '-v', 'error', '-show_entries', 'stream=codec_type,width,height,avg_frame_rate,r_frame_rate,sample_aspect_ratio:stream_side_data=rotation:stream_disposition=attached_pic', '-of', 'json', str(path)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, stdin=subprocess.DEVNULL, **QUIET)
    out, err = p.communicate(); S = json.loads(out or b'{}').get('streams', []); v = next((s for s in S if s['codec_type'] == 'video' and not s.get('disposition', {}).get('attached_pic')), None)
    if v is None: raise RuntimeError(f'{path}: no picture could be read. {err.decode("utf-8", "replace").strip()[-300:]}')
    w, h = v['width'], v['height']; sar = v.get('sample_aspect_ratio', '1:1').split(':')
    if len(sar) == 2 and '0' not in sar: w = round(w * int(sar[0]) / int(sar[1]))
    if any(abs(int(float(d.get('rotation', 0)))) % 180 == 90 for d in v.get('side_data_list', [])): w, h = h, w
    rate = next((Fraction(v[k]) for k in ('avg_frame_rate', 'r_frame_rate') if v.get(k, '0/0').split('/')[0] != '0'), Fraction(25))
    return dict(w=w, h=h, rate=rate, sound=any(s['codec_type'] == 'audio' for s in S))

def pictures(path, start, length, vf, w, h, depth, run):
    a = ['ffmpeg', '-v', 'error', '-nostdin', '-threads', '2', '-ss', f'{max(start, 0):.6f}', '-i', str(path)] + (['-t', f'{length:.6f}'] if length else [])
    p = run(a + ['-map', '0:v:0', '-vf', f'{vf},scale={w}:{h}:flags=area,setsar=1', '-f', 'rawvideo', '-pix_fmt', 'gray' if depth == 1 else 'bgr24', '-'], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, bufsize=1 << 20, **QUIET)
    try:
        while len(b := p.stdout.read(w * h * depth)) == w * h * depth: yield np.frombuffer(b, np.uint8).reshape((h, w) if depth == 1 else (h, w, depth))
    finally:
        p.stdout.close()
        if p.poll() is None: p.terminate()
        p.wait()

# ---------------------------------------------------------------- cuts
def shots(path, start=0.0, end=None, run=subprocess.Popen):
    rate = info(path, run)['rate']; last = deque(maxlen=3); one, three = [], []
    for f in pictures(path, start, end - start if end else None, f'fps={rate}:start_time=0', 64, 36, 3, run):
        f = f.astype(np.int16); one.append(np.abs(f - last[-1]).mean() if last else 0.0); three.append(np.abs(f - last[0]).mean() if len(last) == 3 else 1e3); last.append(f)
    if not one: raise RuntimeError(f'{path}: no picture could be read')
    d = np.array(one); three += [1e3, 1e3]; cuts = [float(start)]
    for i in np.flatnonzero(d > 8):
        near = np.r_[d[max(i - 4, 1):i], d[i + 1:i + 5]]
        if d[i] < 3 * (near.mean() if len(near) else 0) + 4: continue              # everything moves: a swing, not a cut
        if min(three[i + 1], three[i + 2]) < .4 * d[i]: continue                    # the old picture is back: a flash
        cuts.append(round(start + float(i / rate), 6))
    return cuts

# ---------------------------------------------------------------- looking
def watch(path, start, end, i, faces, run):
    """-> looks, thumbnail, is it all black"""
    W, H = WIDE, round(WIDE * i['h'] / i['w'] / 2) * 2; fw, fh = 640, round(640 * H / W); gw, gh = 480, H // 2; out, small, old, thumb, black = [], None, None, b'', True
    net = cv2.FaceDetectorYN.create(str(FACES), '', (fw, fh), .7) if faces and FACES.exists() else None
    for k, f in enumerate(pictures(path, start, max(end - start, .04), f'fps={RATE}:start_time=0:round=up', W, H, 3, run)):
        g = cv2.cvtColor(f, cv2.COLOR_BGR2GRAY); s = cv2.resize(g, (gw, gh), interpolation=cv2.INTER_AREA); seen, move = [], None; black = black and int(s.max()) < 40
        if k == 0: thumb = cv2.resize(f, (16, 9), interpolation=cv2.INTER_AREA).tobytes()
        calm = k % 2 and len(out) > 2 and out[-1].faces and len(out[-1].faces) == len(out[-2].faces) and abs(out[-1].cam) < .002 and all(abs(a.x - b.x) < .01 for a, b in zip(out[-1].faces, out[-2].faces))
        if calm: seen = list(out[-1].faces)                         # nobody moves: every second look is enough
        elif net:
            _, q = net.detect(cv2.resize(f, (fw, fh), interpolation=cv2.INTER_AREA))
            for z in ([] if q is None else q):
                x, y, w, h = z[:4]
                if w < .02 * fw: continue
                a, b, c, d = (int(max(v, 0) * W / fw) for v in (x, x + w, y, y + h)); p = g[c:d, a:b]
                if p.size: seen.append(Face(float((x + w / 2) / fw), float((y + h / 2) / fh), float(w / fw), float(h / fh), float(z[14]), float((z[8] - (z[4] + z[6]) / 2) / w), float((z[5] + z[7]) / 2 / fh), cv2.resize(p, (24, 24), interpolation=cv2.INTER_AREA).astype(np.float32)))
        if small is not None:
            pts = points(small)
            if pts is not None and len(pts) >= 8:
                q, ok, _ = cv2.calcOpticalFlowPyrLK(small, s, pts, None, winSize=(25, 25), maxLevel=4); ok = ok[:, 0] == 1
                if ok.sum() >= 8: move, _ = cv2.estimateAffinePartial2D(pts[ok], q[ok], method=cv2.RANSAC, ransacReprojThreshold=2)
        cam = 0.0 if move is None else float((move @ [gw / 2, gh / 2, 1])[0] / gw - .5)
        out.append(Look(k / RATE, seen, cam if abs(cam) < .5 else 0.0, None if seen or old is None else stands_out(f, g, old, move))); small, old = s, g
    return out, thumb, black

def points(g):
    """places to follow, from every part of the picture: over a soft background the sharpest ones all sit on the subject"""
    H, W = g.shape; out = []
    for y in range(3):
        for x in range(4):
            a, b = x * W // 4, y * H // 3; q = cv2.goodFeaturesToTrack(g[b:b + H // 3, a:a + W // 4], 16, .02, 8)
            if q is not None: out.append(q + np.float32([a, b]))
    return np.concatenate(out) if out else None

def stands_out(f, g, before, move):
    """how much every column stands out: sharp, moving by itself, of another colour"""
    H, W = g.shape; rows = max(round(COLS * H / W), 4); pool = lambda m: cv2.resize(m.astype(np.float32), (COLS, rows), interpolation=cv2.INTER_AREA); norm = lambda m: np.clip(m / (np.percentile(m, 98) + 1e-6), 0, 1)
    fine = pool(np.abs(cv2.Laplacian(cv2.GaussianBlur(g, (3, 3), 0), cv2.CV_32F))); sharp = norm(np.maximum(fine - np.median(fine) * .5, 0))
    lab = cv2.cvtColor(cv2.resize(f, (COLS, rows), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2LAB).astype(np.float32); colour = norm(np.linalg.norm(cv2.GaussianBlur(lab, (0, 0), 1) - lab.mean((0, 1)), axis=2))
    m = np.float64([[1, 0, 0], [0, 1, 0]]) if move is None else move * [[1, 1, W / 480], [1, 1, W / 480]]
    w = cv2.warpAffine(before, m, (W, H), borderMode=cv2.BORDER_REPLICATE); k = np.ones((5, 5), np.uint8); lo, hi, now = cv2.erode(w, k).astype(np.int16), cv2.dilate(w, k).astype(np.int16), g.astype(np.int16)
    d = np.maximum(np.maximum(lo - now, now - hi), 0); d[d < 6] = 0; d = pool(d); own = np.clip(d / max(np.percentile(d, 98), 1.5), 0, 1)        # only what the camera does not explain
    s = cv2.GaussianBlur(sharp * (.25 + own) * (.6 + .4 * colour) + .25 * own * colour, (0, 0), 1.2) ** 2; return s.sum(0)

# ---------------------------------------------------------------- deciding
class Track:
    def __init__(s, k, f): s.at, s.f = [k], [f]
    w = property(lambda s: float(np.median([f.w for f in s.f]))); eyes = property(lambda s: float(np.median([f.eyes for f in s.f]))); turn = property(lambda s: float(np.median([f.turn for f in s.f])))
    def alive(s): return float(np.median([np.abs(a.patch - b.patch).mean() for a, b in zip(s.f, s.f[1:]) if a.patch is not b.patch] or [99.0])) if len(s.f) > 2 else 99.0
    def x(s, cam):
        """for every look; where the face is not seen it goes on with the camera"""
        c = np.cumsum(cam); own = np.array([f.x for f in s.f]) - c[s.at]; return np.interp(np.arange(len(c)), s.at, own) + c

def tracks(looks):
    out, slide = [], np.cumsum([l.cam for l in looks])
    for k, l in enumerate(looks):
        pairs = sorted((abs(t.f[-1].x + slide[k] - slide[t.at[-1]] - f.x), n, m) for n, t in enumerate(out) for m, f in enumerate(l.faces)); had, new = set(), set(range(len(l.faces)))
        for d, n, m in pairs:                                      # the nearest pairs first, so two people never swap
            if n not in had and m in new and d < max(2 * l.faces[m].w, .1): had.add(n); new.remove(m); out[n].at.append(k); out[n].f.append(l.faces[m])
        out += [Track(k, l.faces[m]) for m in sorted(new)]
    out = [t for t in out if len(t.at) >= max(.3 * len(looks), 1)]
    if len(out) > 1: top = max(t.alive() for t in out); out = [t for t in out if t.alive() > .2 * top]      # a printed face hardly changes
    return sorted(out, key=lambda t: np.median([f.x for f in t.f]))

def decide(looks, length, cw, grid=True, hint=None, lips=None, spare=1.0):
    """cw: width of the crop, 0..1 of the picture. spare: how far the source can be enlarged without loss. lips: tracks -> a number for each, higher = speaks"""
    tr = tracks(looks); cam = np.array([l.cam for l in looks]); T = np.array([l.t for l in looks]); people = [round(float(np.median([f.x for f in t.f])), 4) for t in tr]
    if not tr: return no_faces(looks, T, length, cw)
    big = max(tr, key=lambda t: t.w * min(len(t.at) / len(looks), .8)); who, sure, why = [big], len(big.at) / len(looks), 'one face'
    if len(tr) > 1:
        near = [t for t in tr if t.w > .5 * big.w]; X = [t.x(cam) for t in near]; span = max(np.percentile(np.max([x + t.w / 2 for x, t in zip(X, near)], 0), 95) - np.percentile(np.min([x - t.w / 2 for x, t in zip(X, near)], 0), 5), 0)
        if hint is not None:
            x = {'left': 0.0, 'right': 1.0}.get(hint, hint); who = [min(tr, key=lambda t: abs(np.median([f.x for f in t.f]) - x))]; sure, why = max(.8, len(who[0].at) / len(looks)), 'the speaker was given'
        elif len(near) > 1 and span < cw * .96: who, why = near, 'everybody fits'
        elif len(near) > 1:
            s = lips(near) if lips else None
            if s is None: sure, why = .4, 'several people, the biggest face was taken'
            else:
                o = np.argsort(s)[::-1]; lead = float(s[o[0]] - s[o[1]]); who = [near[o[0]]]
                sure, why = (.4, 'several people, not clear who speaks') if lead < .4 else (min(.6 + lead / 5, 1.0), 'this one speaks')
    if why == 'one face' and sure < .6: sure, why = min(sure, .4), 'the face is seen only part of the time'
    x = np.mean([t.x(cam) for t in who], 0); w = who[0].w if len(who) == 1 else float(np.median(np.ptp([t.x(cam) for t in who], 0))) + max(t.w for t in who)
    turn = who[0].turn if len(who) == 1 else 0.0; room = np.sign(turn) * cw / 6 if grid and abs(turn) > .12 else 0.0
    eyes = float(np.median([t.eyes for t in who])); z = float(np.clip((2 / 3) / max(1 - eyes, .01), 1, max(min(spare, ZOOM), 1))) if grid else 1.0      # eyes on the upper third
    if w > cw / z * .8: z = 1.0
    top = float(np.clip(eyes - 1 / (3 * z), 0, 1 - 1 / z)); keys = settle(T, x, w, cw / z, room, length)
    return Crop([(t, v, round(top + .5 / z, 6), round(z, 6)) for t, v in keys], round(float(sure), 2), why, people)

def settle(T, x, w, cw, room, length):
    """stands still if the subject stays inside, else follows calmly. -> [(t, x)]"""
    lim = lambda v: np.clip(v, cw / 2, 1 - cw / 2); inside = lambda c: float((np.abs(x - c) + min(w, cw * .9) / 2 <= cw / 2 + .005).mean())
    seen = np.clip(x, w / 2, 1 - w / 2); one = lambda c: [(0.0, round(float(lim(c)), 6))]
    def longest_out(c):
        n = m = 0
        for bad in np.abs(seen - lim(c)) + min(w, cw * .9) / 2 > cw / 2 + .005: n = n + 1 if bad else 0; m = max(m, n)
        return m / RATE
    for c in ([np.median(seen) + room] if room else []) + [np.median(seen), (np.percentile(seen, 2) + np.percentile(seen, 98)) / 2]:
        if inside(lim(c)) >= .95 and longest_out(c) <= .6 or len(x) < 3: return one(c)
    slack = max((cw - w) / 2 * .45, 0); c, path = float(seen[0]), []
    for v in seen: c = min(max(c, v - slack), v + slack); path.append(c)
    for n in (11, 7, 3):                                           # as calm as it can be without losing the subject
        k = np.hanning(n + 2)[1:-1]; p = lim(np.convolve(np.pad(path, n // 2, mode='edge'), k / k.sum(), 'valid'))
        if (np.abs(seen - p) + min(w, cw * .9) / 2 <= cw / 2 + .005).mean() > .97: break
    keep = {0, len(p) - 1}; todo = [(0, len(p) - 1)]               # only the keyframes that matter
    while todo:
        a, b = todo.pop()
        if b - a < 2: continue
        off = np.abs(p[a:b + 1] - np.interp(T[a:b + 1], [T[a], T[b]], [p[a], p[b]])); m = int(off.argmax())
        if off[m] > .003: keep.add(a + m); todo += [(a, a + m), (a + m, b)]
    return [(round(float(T[k]), 3), round(float(p[k]), 6)) for k in sorted(keep)]

def no_faces(looks, T, length, cw):
    middle = Crop([(0.0, .5, .5, 1.0)], 0.0, 'nothing stands out, middle taken', []); L = [(l.t, l.stands_out) for l in looks if l.stands_out is not None]
    if len(L) < 3 or len(L) < .5 * len(looks): return middle
    t = np.array([a for a, _ in L]); acc, P = None, []
    for _, s in L: s = s / (s.sum() + 1e-6); acc = s if acc is None else .7 * acc + .3 * s; P.append(acc)          # steady over about half a second
    xs = np.linspace(cw / 2, 1 - cw / 2, 80); col = (np.arange(COLS) + .5) / COLS
    K = np.clip(1.15 - np.abs(col[None] - xs[:, None]) / (cw / 2), 0, 1) * (1 - .12 * np.abs(xs - .5) * 2)[:, None]; G = np.array(P) @ K.T
    move = .9 * np.abs(xs[:, None] - xs[None]); best, back = G[0].copy(), []                                        # every move costs something
    for g in G[1:]: c = best[None] - move; b = c.argmax(1); back.append(b); best = c.max(1) + g
    p = [int(best.argmax())]
    for b in back[::-1]: p.append(int(b[p[-1]]))
    p = p[::-1]; sure = float(G[np.arange(len(G)), p].mean())
    if sure < .45: return middle._replace(sure=round(min(sure, .3), 2))
    return Crop([(a, x, .5, 1.0) for a, x in settle(t - t[0], xs[p], cw * .5, cw, 0.0, length)], round(sure, 2), 'sharp and moving', [])

# ---------------------------------------------------------------- who speaks
def mfcc(x):
    """13 numbers for every 10 ms of 16 kHz sound, the way the speaker model learned them"""
    x = np.append(x[0], x[1:] - .97 * x[:-1].astype(np.float64)); n = 1 + max(int(np.ceil((len(x) - 400) / 160)), 0); x = np.pad(x, (0, max((n - 1) * 160 + 400 - len(x), 0)))
    p = np.abs(np.fft.rfft(x[np.arange(400)[None] + 160 * np.arange(n)[:, None]], 512)) ** 2 / 512; e = np.maximum(p.sum(1), 1e-10)
    b = np.floor(513 * 700 * (10 ** (np.linspace(0, 2595 * np.log10(1 + 8000 / 700), 28) / 2595) - 1) / 16000); k = np.arange(257)[None]; lo, mid, hi = b[:-2, None], b[1:-1, None], b[2:, None]
    bank = np.where((k >= lo) & (k < mid), (k - lo) / np.maximum(mid - lo, 1), np.where((k >= mid) & (k < hi), (hi - k) / np.maximum(hi - mid, 1), 0)); f = np.log(np.maximum(p @ bank.T, np.finfo(float).eps))
    q = np.arange(13)[:, None]; dct = np.cos(np.pi * q * (2 * np.arange(26)[None] + 1) / 52) * np.sqrt(2 / 26); dct[0] /= np.sqrt(2)
    c = f @ dct.T * (1 + 11 * np.sin(np.pi * np.arange(13) / 22)); c[:, 0] = np.log(e); return c.astype(np.float32)

_net = {}
def lips(path, start, length, looks, tr, run=subprocess.Popen):
    """how well the lips of each person fit the sound; None if it cannot be told"""
    try: import onnxruntime as ort
    except ImportError: return None
    i = info(path, run); a, n = .2, min(length - .4, 10.0)
    if cv2 is None or not i['sound'] or not SPEAKER.exists() or n < 1: return None
    p = run(['ffmpeg', '-v', 'error', '-nostdin', '-ss', f'{start + a:.3f}', '-i', str(path), '-t', f'{n + .1:.3f}', '-map', '0:a:0', '-ac', '1', '-ar', '16000', '-f', 's16le', '-'], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, **QUIET)
    au = np.frombuffer(p.communicate()[0][:int((n + .1) * 16000) * 2], np.int16)
    if len(au) < 16000 or np.abs(au.astype(np.int32)).max() < 100: return None
    W = min(i['w'], 1280); H = round(W * i['h'] / i['w'] / 2) * 2; T = np.array([l.t for l in looks]); cam = np.array([l.cam for l in looks]); t = a + np.arange(int(n * 25)) / 25; box, V = [], [[] for _ in tr]
    for k in tr: tt = T[k.at]; box.append((np.interp(t, T, k.x(cam)) * W, np.interp(t, tt, [f.y for f in k.f]) * H, np.interp(t, tt, [max(f.w * W, f.h * H) for f in k.f]) / 2))
    for m, f in enumerate(pictures(path, start + a, n, 'fps=25', W, H, 1, run)):
        if m >= len(t): break
        for (x, y, r), v in zip(box, V):
            x, y, r = float(x[m]), float(y[m]), max(float(r[m]), 4); q = 112 / (1.4 * r)              # the part of the face around the mouth, 112 x 112
            v.append(cv2.warpAffine(f, np.float64([[q, 0, 56 - q * x], [0, q, 56 - q * (y + .4 * r)]]), (112, 112), flags=cv2.INTER_AREA if q < 1 else cv2.INTER_LINEAR, borderValue=110))
    s = mfcc(au); m = min(len(V[0]), len(s) // 4)
    if m < 25: return None
    if SPEAKER not in _net: o = ort.SessionOptions(); o.intra_op_num_threads = 2; _net[SPEAKER] = ort.InferenceSession(str(SPEAKER), o, providers=['CPUExecutionProvider'])
    return [float(_net[SPEAKER].run(None, {'a': s[None, :m * 4], 'v': np.array(v[:m], np.float32)[None]})[0].mean()) for v in V]

# ---------------------------------------------------------------- the two together
def find(path, start, end, size=(1080, 1920), grid=True, faces=True, sound=True, hint=None, run=subprocess.Popen, spare=None):
    """spare: how far the picture may be enlarged, if path is only a small copy of the real one"""
    i = info(path, run); cw = size[0] / size[1] / (i['w'] / i['h'])
    if cw >= .999: return Crop([(0.0, .5, .5, 1.0)], 1.0, 'already upright', [])
    if cv2 is None: return Crop([(0.0, .5, .5, 1.0)], 0.0, 'opencv is missing, middle taken', [])
    looks, thumb, black = watch(path, start, end, i, faces, run)
    if not looks: return Crop([(0.0, .5, .5, 1.0)], 0.0, 'no picture could be read here', [])
    if black: return Crop([(0.0, .5, .5, 1.0)], 1.0, 'black', [], thumb)
    who = (lambda tr: lips(path, start, end - start, looks, tr, run)) if sound else None
    return decide(looks, end - start, cw, grid, hint, who, i['h'] / size[1] if spare is None else spare)._replace(thumb=thumb)

def same_angle(a, b):
    """the same camera, standing in the same place? Then a correction of one shot fits the other too."""
    if not a.thumb or len(a.thumb) != len(b.thumb): return False
    x, y = (np.frombuffer(c.thumb, np.uint8).astype(np.float32) for c in (a, b)); return float(np.abs(x - y).mean()) < 14 and float(np.corrcoef(x, y)[0, 1]) > .9
