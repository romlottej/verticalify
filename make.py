"""The upright video. One decoder, one encoder, fed picture by picture: the length is exact and there are no seams."""
import os, shutil, subprocess, threading
from pathlib import Path
import cv2, numpy as np
import media, project
from videos import SIZE, at, make_hdr
_encoder = None

def encoder():
    """the graphics card if a test picture really works, else the processor"""
    global _encoder
    if _encoder is None:
        nv = ['-c:v', 'h264_nvenc', '-preset', 'p5', '-rc', 'vbr', '-cq', '19', '-b:v', '0']
        r = subprocess.run([media.tool('ffmpeg'), '-v', 'error', '-f', 'lavfi', '-i', 'color=s=640x360:d=0.2', *nv, '-f', 'null', '-'], capture_output=True, stdin=subprocess.DEVNULL, **media.FLAGS); _encoder = nv if r.returncode == 0 else ['-c:v', 'libx264', '-preset', 'fast', '-crf', '18']
    return _encoder

def planes(b, w, h):
    y = w * h; q = y // 4; return b[:y].reshape(h, w), b[y:y + q].reshape(h // 2, w // 2), b[y + q:].reshape(h // 2, w // 2)

def upright(P, x, y, z, cw):
    """the window around x, y as a full upright picture; moves by parts of a pixel, so slow moves do not jump"""
    out = []
    for i, p in enumerate(P):
        H, W = p.shape; w, h = (SIZE[0], SIZE[1]) if i == 0 else (SIZE[0] // 2, SIZE[1] // 2); a, b = cw * W / z / w, H / z / h
        m = np.float64([[a, 0, x * W - cw * W / z / 2 + a / 2 - .5], [0, b, y * H - H / z / 2 + b / 2 - .5]]); out.append(cv2.warpAffine(p, m, (w, h), flags=(cv2.INTER_CUBIC if a < 1 else cv2.INTER_LINEAR) | cv2.WARP_INVERSE_MAP, borderMode=cv2.BORDER_REPLICATE))
    return out

def whole(P, cw):
    """the whole wide picture over a soft, darker copy of itself"""
    out = []
    for i, (p, bg) in enumerate(zip(P, upright(P, .5, .5, 1, cw))):
        h, w = bg.shape; s = cv2.GaussianBlur(cv2.resize(bg, (w // 12, h // 12), interpolation=cv2.INTER_AREA), (0, 0), 4); bg = cv2.resize(s, (w, h), interpolation=cv2.INTER_CUBIC)
        if i == 0: bg = (16 + (bg.astype(np.float32) - 16) * .5).clip(16, 235).astype(np.uint8)
        fh = round(SIZE[0] * P[0].shape[0] / P[0].shape[1] / 4) * 4 // (1 if i == 0 else 2); t = (h - fh) // 2 // 2 * 2 if i == 0 else ((SIZE[1] - fh * 2) // 2 // 2 * 2) // 2
        bg[t:t + fh] = cv2.resize(p, (w, fh), interpolation=cv2.INTER_AREA if p.shape[1] > w else cv2.INTER_CUBIC); out.append(bg)
    return out

def video(v, out):
    """-> writes out; every picture of the original is in it"""
    s, n, r = v.s, v.s['frames'], float(v.rate); H = min(s['h'], round(SIZE[1] * 1.25)) // 2 * 2; W = round(s['w'] * H / s['h'] / 2) * 2; size = W * H * 3 // 2; tmp = Path(str(out) + '.partial.mp4'); step = 'Making the upright video'; v.tell(step)
    log = open(v.dir / 'make.txt', 'w+b')
    try:
        dec = v.run.popen(['ffmpeg', '-v', 'error', '-nostdin', '-i', v.path, '-map', '0:v:0', '-vf', f'fps={v.rate}:start_time=0{make_hdr() if s["hdr"] else ""},scale={W}:{H}:flags=bicubic:out_color_matrix=bt709:out_range=tv,setsar=1,format=yuv420p', '-f', 'rawvideo', '-'], stdout=subprocess.PIPE, stderr=log, stdin=subprocess.DEVNULL, bufsize=size)
        enc = v.run.popen(['ffmpeg', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'yuv420p', '-color_range', 'tv', '-colorspace', 'bt709', '-s', f'{SIZE[0]}x{SIZE[1]}', '-r', v.rate, '-i', '-', '-i', v.path, '-map', '0:v', '-map', '1:a:0?', *encoder(), '-pix_fmt', 'yuv420p', '-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709', '-color_range', 'tv', '-c:a', 'aac', '-b:a', '256k', '-ac', '2', '-af', 'aresample=async=1:first_pts=0', '-t', f'{n / r:.6f}', '-movflags', '+faststart', tmp], stdin=subprocess.PIPE, stderr=log)
        last, lost, k = None, 0, 0
        try:
            for t in s['shots']:
                for f in range(t['a'], t['b']):
                    b = dec.stdout.read(size)
                    if len(b) < size:
                        if last is None: break
                        lost += 1
                    else: last = planes(np.frombuffer(b, np.uint8), W, H)
                    P = whole(last, v.cw) if t['whole'] else upright(last, *at(t['keys'], (f - t['a']) / r), v.cw)
                    for p in P: enc.stdin.write(np.ascontiguousarray(p).data)
                    k += 1
                    if k % 10 == 0: v.tell(step, k / n)
            enc.stdin.close()
        except OSError: pass                                       # the encoder died: its own message is below
        dec.stdout.close(); dec.wait(); enc.wait(); v.run.check(); log.seek(0); text = log.read().decode('utf-8', 'replace').strip()[-300:]
        if enc.returncode or k != n: raise ValueError(f'The video could not be finished at picture {k} of {n}. {text}')
        tmp.replace(out); return lost
    finally: log.close(); tmp.unlink(missing_ok=True)

def package(v, with_project=True, with_original=True):
    """<name> vertical/ beside the original: the video, the project, and the original for the project"""
    v.same_file(); home = v.path.parent if os.access(v.path.parent, os.W_OK) else v.dir; name = v.path.stem; d, i = home / f'{name} vertical', 2
    while d.exists(): d = home / f'{name} vertical {i}'; i += 1
    d.mkdir()
    try:
        lost = video(v, d / f'{name} vertical.mp4'); src = v.path
        if with_project:
            v.tell('Writing the project', 1)
            if with_original:
                src = d / 'Footage' / v.path.name; src.parent.mkdir()
                try: os.link(v.path, src)                          # the same file under a second name: takes no space
                except OSError:
                    if shutil.disk_usage(d).free < v.s['bytes'] * 1.02: raise ValueError(f'There is not enough space on the disk to put {v.path.name} into the package. Free some, or leave the original out.')
                    shutil.copy2(v.path, src)
            project.write(v, src, d / f'{name} vertical.xml')
        return dict(folder=str(d), video=f'{name} vertical.mp4', project=with_project, lost=lost)
    except BaseException: shutil.rmtree(d, ignore_errors=True); raise                       # made by us a moment ago, nothing else is in it
