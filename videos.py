"""One folder for every video: a small copy to look at, the shots, and what was corrected by hand. The original is only read."""
import copy, json, os, re, shutil, subprocess, threading, time
from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction
from pathlib import Path
import crop, media
SIZE = (1080, 1920); WORKERS = max(2, min(6, (os.cpu_count() or 4) // 2)); CHECK = .45

class Stopped(Exception): pass

class Runner:
    """starts every outside program, so that Stop reaches all of them"""
    def __init__(self): self.lock, self.live, self.off = threading.Lock(), set(), False
    def popen(self, a, **k):
        with self.lock:
            if self.off: raise Stopped
            p = subprocess.Popen([media.tool(a[0]) if a[0] in ('ffmpeg', 'ffprobe') else a[0], *map(str, a[1:])], **{**media.FLAGS, **k}); self.live = {q for q in self.live if q.poll() is None} | {p}; return p
    def check(self):
        if self.off: raise Stopped
    def stop(self):
        with self.lock:
            self.off = True
            for p in self.live:
                if p.poll() is None: p.kill()

class Video:
    def __init__(self, d): self.dir, self.lock = Path(d), threading.RLock(); self.s = json.loads((self.dir / 'video.json').read_text(encoding='utf-8')); self.rate = Fraction(*self.s['rate']); self.run = Runner()
    def save(self):
        with self.lock: t = self.dir / 'video.partial'; t.write_text(json.dumps(self.s), encoding='utf-8'); t.replace(self.dir / 'video.json')
    @property
    def path(self): return Path(self.s['path'])
    @property
    def small(self): return self.dir / 'small.mp4' if self.s['copy'] else self.path
    @property
    def cw(self): return SIZE[0] / SIZE[1] / (self.s['w'] / self.s['h'])
    def same_file(self):
        """the original must still be the one that was looked at"""
        if not self.path.is_file(): raise ValueError(f'{self.path} is not there any more. Put it back, or connect its disk.')
        t = self.path.stat()
        if t.st_size != self.s['bytes']: raise ValueError(f'{self.path.name} was changed since it was added. Add it again.')
    def tell(self, step, p=0.0): self.s.update(step=step, progress=round(min(p, 1), 3))

    # ---- looking
    def look(self):
        self.same_file(); n = self.s['frames']
        if self.s['copy']:
            self.tell('Making a small copy to look at'); hdr = make_hdr() if self.s['hdr'] else ''; tmp = self.dir / 'small.partial.mp4'
            p = self.run.popen(['ffmpeg', '-v', 'error', '-nostdin', '-y', '-progress', 'pipe:1', '-i', self.path, '-map', '0:v:0', '-map', '0:a:0?', '-vf', f'fps={self.rate}:start_time=0{hdr},scale=-2:720,setsar=1,format=yuv420p', '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '22', '-g', '30', '-c:a', 'aac', '-ac', '2', '-b:a', '160k', '-af', 'aresample=async=1:first_pts=0', '-movflags', '+faststart', tmp], stdout=subprocess.PIPE, stderr=open(self.dir / 'copy.txt', 'wb'), stdin=subprocess.DEVNULL)
            for l in p.stdout:
                if l.startswith(b'frame='): self.tell('Making a small copy to look at', int(l[6:]) / max(n, 1))
            p.wait(); self.run.check()
            if p.returncode: raise ValueError(f'{self.path.name} could not be read. {(self.dir / "copy.txt").read_text(errors="replace").strip()[-200:]}')
            tmp.replace(self.dir / 'small.mp4'); n = self.s['frames'] = media.probe(self.small).frames
        self.tell('Finding the cuts'); piece = 1500; lead = 12; starts = range(0, n, piece); r = float(self.rate); done = [0]
        def cuts(a):
            f = max(a - lead, 0); c = crop.shots(self.small, f / r, min(a + piece + lead, n) / r, self.run.popen)[1:]; self.run.check(); done[0] += 1; self.tell('Finding the cuts', done[0] / len(starts)); return [round(t * r) for t in c]
        with ThreadPoolExecutor(WORKERS) as e: c = sorted({0, n, *(x for l in e.map(cuts, starts) for x in l if 0 < x < n)})
        shots = [dict(a=a, b=b) for a, b in zip(c, c[1:])]; done[0] = 0; name = 'Finding the subject in every shot'; self.tell(name)
        def one(s): s.update(self.find(s)); self.run.check(); done[0] += 1; self.tell(name, done[0] / len(shots))
        with ThreadPoolExecutor(WORKERS) as e: list(e.map(one, shots))
        self.s.update(shots=shots, before=[])
    def find(self, s, hint=None):
        c = crop.find(self.small, s['a'] / float(self.rate), s['b'] / float(self.rate), SIZE, hint=hint, run=self.run.popen, spare=self.s['h'] / SIZE[1])
        a = dict(keys=[list(k) for k in c.keys], sure=c.sure, why=c.reason); return a | dict(people=c.people, thumb=c.thumb.hex(), auto=a, mine=False, whole=False, ok=c.sure >= CHECK)

    # ---- correcting
    def change(self): self.s['before'] = (self.s['before'] + [copy.deepcopy(self.s['shots'])])[-30:]
    def alike(self, n, same):
        t = lambda s: crop.Crop([], 0, '', [], bytes.fromhex(s['thumb'])); S = self.s['shots']; return [n] + ([i for i, s in enumerate(S) if i != n and crop.same_angle(t(s), t(S[n]))] if same else [])
    def move(self, n, x, y=.5, zoom=1.0, same=False):
        z = min(max(zoom, 1.0), 2.0); w = min(self.cw, 1) / z / 2; k = [0.0, round(min(max(x, w), 1 - w), 6), round(min(max(y, .5 / z), 1 - .5 / z), 6), round(z, 4)]; self.change()
        for i in self.alike(n, same): self.s['shots'][i].update(keys=[k], mine=True, whole=False, ok=True)
    def person(self, n, x, same=False):
        self.change()
        for i in self.alike(n, same): s = self.s['shots'][i]; f = self.find(s, x); s.update(keys=f['keys'], why='chosen by you', mine=True, whole=False, ok=True)
    def whole(self, n, on, same=False):
        self.change()
        for i in self.alike(n, same): self.s['shots'][i].update(whole=bool(on), ok=True)
    def back(self, n): self.change(); s = self.s['shots'][n]; s.update(copy.deepcopy(s['auto']), mine=False, whole=False)
    def ok(self, n): self.change(); self.s['shots'][n]['ok'] = True
    def split(self, n, f):
        s = self.s['shots'][n]
        if not s['a'] + 2 < f < s['b'] - 2: raise ValueError('Too close to a cut. Go to the place where the new shot should start.')
        self.change(); A, B = copy.deepcopy(s), copy.deepcopy(s); t = (f - s['a']) / float(self.rate); A['b'] = B['a'] = f
        for one, lo, hi in ((A, 0, t), (B, t, 1e9)):
            for d in (one, one['auto']): d['keys'] = [[0.0, *at(d['keys'], lo)]] + [[k[0] - lo, *k[1:]] for k in d['keys'] if lo < k[0] < hi]
        self.s['shots'][n:n + 1] = [A, B]
    def undo(self):
        if self.s['before']: self.s['shots'] = self.s['before'].pop()

def at(keys, t):
    """x, y, zoom at a moment of a shot"""
    import numpy as np
    T = [k[0] for k in keys]; return tuple(float(np.interp(t, T, [k[i] for k in keys])) for i in (1, 2, 3))

_hdr = None
def make_hdr():
    """phones film in HDR; without this it looks grey. Not every ffmpeg can do it"""
    global _hdr
    if _hdr is None:
        o = subprocess.run([media.tool('ffmpeg'), '-hide_banner', '-filters'], capture_output=True, stdin=subprocess.DEVNULL, **media.FLAGS).stdout
        _hdr = ',zscale=transfer=linear:npl=203,format=gbrpf32le,zscale=primaries=bt709,tonemap=mobius:desat=0,zscale=transfer=bt709:matrix=bt709:range=tv' if b' zscale ' in o and b' tonemap ' in o else ''
    return _hdr

def plays(path):
    """can the page show the file itself? Else a small copy is made"""
    r = subprocess.run([media.tool('ffprobe'), '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=codec_name,pix_fmt,height,width:stream_side_data=rotation', '-of', 'json', str(path)], capture_output=True, stdin=subprocess.DEVNULL, **media.FLAGS); v = json.loads(r.stdout)['streams'][0]
    a = subprocess.run([media.tool('ffprobe'), '-v', 'error', '-select_streams', 'a:0', '-show_entries', 'stream=codec_name', '-of', 'csv=p=0', str(path)], capture_output=True, text=True, stdin=subprocess.DEVNULL, **media.FLAGS).stdout.strip()
    return Path(path).suffix.lower() in ('.mp4', '.m4v') and v['codec_name'] == 'h264' and v['pix_fmt'] == 'yuv420p' and v['width'] <= 1920 and not v.get('side_data_list') and a in ('', 'aac', 'mp3')

def add(root, path):
    path = Path(path); m = media.probe(path)
    if not m.frames: raise ValueError(f'{path.name} has no picture.')
    if m.width * SIZE[1] <= m.height * SIZE[0] * 1.01: raise ValueError(f'{path.name} is upright already.')
    root = Path(root); base = re.sub(r'[^\w .()-]', '_', path.stem).strip(' .')[:60] or 'video'; d, i = root / base, 2
    while d.exists(): d = root / f'{base} {i}'; i += 1
    d.mkdir(parents=True)
    s = dict(name=path.stem, path=str(path.absolute()), bytes=path.stat().st_size, frames=m.frames, rate=list(m.rate), w=m.width, h=m.height, channels=m.channels, sample_rate=m.sample_rate, tc=m.start_tc, hdr=m.hdr, copy=m.variable_rate or m.hdr or not plays(path), added=time.time(), state='waiting', step='', progress=0, message='', shots=[], before=[], made=None)
    (d / 'video.json').write_text(json.dumps(s), encoding='utf-8'); return Video(d)
def remove(v):
    """moved aside, never deleted. Only the program's own folder; the original and the finished videos stay where they are"""
    to = v.dir.parent / '.removed'; to.mkdir(exist_ok=True); d, i = to / v.dir.name, 2
    while d.exists(): d = to / f'{v.dir.name} {i}'; i += 1
    shutil.move(v.dir, d)
