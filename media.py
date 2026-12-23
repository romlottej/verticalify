"""Facts about a media file, and the one place that starts ffmpeg."""
import json, os, shutil, subprocess, sys
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

RATES = [Fraction(24000, 1001), Fraction(24), Fraction(25), Fraction(30000, 1001), Fraction(30), Fraction(48), Fraction(50), Fraction(60000, 1001), Fraction(60), Fraction(100), Fraction(120000, 1001), Fraction(120)]
FLAGS = {'creationflags': 0x08000000} if os.name == 'nt' else {}     # no black console window on Windows

class Unreadable(Exception):
    def __init__(self, path, reason): super().__init__(f'{Path(path).name}: {reason}'); self.path, self.reason = Path(path), reason

@dataclass
class Media:
    frames: int                 # pictures in the file's own rate, 0 for a sound file
    rate: tuple
    width: int
    height: int
    channels: int
    sample_rate: int
    samples: int
    start_tc: str | None
    variable_rate: bool
    hdr: bool = False
    @property
    def seconds(self): return Fraction(self.frames * self.rate[1], self.rate[0]) if self.frames else Fraction(self.samples, self.sample_rate or 1)

def tool(name):
    """ffmpeg that came with the program, else the one installed on the PC"""
    here = Path(getattr(sys, '_MEIPASS', Path(__file__).parent)) / 'bin' / (name + ('.exe' if os.name == 'nt' else ''))
    found = str(here) if here.exists() else shutil.which(name)
    if not found: raise FileNotFoundError(f'{name} is missing. Install ffmpeg first.')
    return found

def snap(rate):
    best = min(RATES, key=lambda r: abs(r - rate))
    return best if abs(best - rate) / best < Fraction(1, 200) else None

def probe(path):
    path = Path(path)
    if not path.is_file(): raise Unreadable(path, 'the file is not there')
    r = subprocess.run([tool('ffprobe'), '-v', 'error', '-show_streams', '-show_format', '-of', 'json', str(path)], capture_output=True, stdin=subprocess.DEVNULL, timeout=120, **FLAGS)
    if r.returncode: raise Unreadable(path, 'it is damaged or not a video or sound file')
    d = json.loads(r.stdout); st = d.get('streams', [])
    v = next((s for s in st if s['codec_type'] == 'video' and not s.get('disposition', {}).get('attached_pic')), None)
    a = next((s for s in st if s['codec_type'] == 'audio'), None)
    if not v and not a: raise Unreadable(path, 'there is no picture or sound in it')
    total = Fraction(d['format'].get('duration') or '0'); frames, rate, w, h, vfr, hdr = 0, (0, 1), 0, 0, False, False
    if v:
        base, avg = (Fraction(v[k]) if v.get(k, '0/0') not in ('0/0', '0/1') else Fraction(0) for k in ('r_frame_rate', 'avg_frame_rate'))
        vfr = bool(avg) and abs(base - avg) / avg > Fraction(1, 100)
        true = (snap(base) if vfr else snap(avg or base)) or min(RATES, key=lambda r: abs(r - (avg or base)))
        hdr = v.get('color_transfer') in ('arib-std-b67', 'smpte2084')
        length = Fraction(v.get('duration') or total)
        shown = round(length * true); frames = min(int(v['nb_frames']), shown or 10 ** 9) if not vfr and v.get('nb_frames') else shown           # a file cut without encoding again also holds pictures from before the cut
        rate, w, h = (true.numerator, true.denominator), v['width'], v['height']
        turn = next((x['rotation'] for x in v.get('side_data_list', []) if 'rotation' in x), 0)
        if abs(int(turn)) % 180 == 90: w, h = h, w
        if not frames: raise Unreadable(path, 'there is no picture in it')
    sr = int(a['sample_rate']) if a else 0
    tc = next((s['tags']['timecode'] for s in [d['format'], *st] if s.get('tags', {}).get('timecode')), None)
    return Media(frames, rate, w, h, int(a['channels']) if a else 0, sr, round(Fraction(a.get('duration') or total) * sr) if a else 0, tc, vfr, hdr)

def tc_frame(tc, rate):
    """time code text -> frame number (drop-frame aware)"""
    base = round(Fraction(*rate)); h, m, s, f = (int(x) for x in tc.replace(';', ':').replace('.', ':').split(':'))
    n = ((h * 60 + m) * 60 + s) * base + f
    if ';' in tc: mins = h * 60 + m; n -= round(base / 15) * (mins - mins // 10)
    return n
