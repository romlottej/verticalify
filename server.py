"""The page talks to this. It listens on this PC only, and every request needs the key made at program start."""
import os, queue, re, secrets, subprocess, sys, threading, traceback
from pathlib import Path
from fastapi import Body, Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
import crop, make, media, videos
PAGES = Path(__file__).parent / 'pages'; KINDS = {'.mp4', '.mov', '.m4v', '.mkv', '.avi', '.mts', '.m2ts', '.mxf', '.webm', '.mpg', '.mpeg', '.wmv'}

class Kitchen:
    """does one thing at a time, in the order it was asked"""
    def __init__(self, root):
        self.root, self.all, self.todo, self.lock = Path(root), {}, queue.Queue(), threading.RLock(); self.root.mkdir(parents=True, exist_ok=True)
        for p in sorted(self.root.glob('*/video.json')):
            if p.parent.name.startswith('.'): continue
            try: v = videos.Video(p.parent)
            except (ValueError, KeyError, TypeError): continue                      # a damaged one must not hide the others
            if v.s['state'] in ('waiting', 'looking', 'making'): v.s.update(state='stopped' if not v.s['shots'] else 'ready', message='The program was closed before this was finished.')
            self.all[p.parent.name] = v
        threading.Thread(target=self.work, daemon=True).start()
    def busy(self): return any(v.s['state'] in ('waiting', 'looking', 'making') for v in self.all.values())
    def ask(self, v, what, *a): v.run = videos.Runner(); v.s.update(state='waiting', step='', progress=0, message=''); v.save(); self.todo.put((v, what, a))
    def work(self):
        while True:
            v, what, a = self.todo.get(); after = 'ready' if v.s['shots'] else 'stopped'
            if v.run.off: continue
            try:
                v.s['state'] = what
                if what == 'looking': v.look()
                else: v.s['made'] = make.package(v, *a)
                v.s.update(state='ready', message='')
            except videos.Stopped: v.s.update(state=after, message='Stopped.')
            except (ValueError, media.Unreadable, RuntimeError, OSError) as e: v.run.stop(); v.s.update(state=after if v.s['shots'] else 'failed', message=str(e))
            except Exception as e: traceback.print_exc(); v.run.stop(); v.s.update(state=after if v.s['shots'] else 'failed', message=f'Something went wrong inside the program: {e}')
            if v.dir.exists(): v.save()

def make_app(root, token):
    k = Kitchen(root); app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None); app.state.kitchen = k
    def allowed(q: Request):
        if (q.headers.get('host') or '').rsplit(':', 1)[0] not in ('127.0.0.1', 'localhost') or not secrets.compare_digest((q.headers.get('x-token') or q.query_params.get('t') or '').encode(), token.encode()): raise HTTPException(403, 'This page is only for the program itself.')
    api = dict(dependencies=[Depends(allowed)])
    @app.middleware('http')
    async def not_kept(q, go): r = await go(q); r.headers['Cache-Control'] = 'no-cache'; return r
    @app.exception_handler(ValueError)
    async def said(q, e): return JSONResponse({'detail': str(e)}, 400)
    def get(id):
        if id not in k.all: raise HTTPException(404, 'This video is not in the list.')
        return k.all[id]
    def idle(id):
        v = get(id)
        if v.s['state'] in ('waiting', 'looking', 'making'): raise HTTPException(409, 'Wait until it is finished, or stop it first.')
        return v
    def brief(id, v): s = v.s; return dict(id=id, seconds=s['frames'] / float(v.rate), check=sum(not t['ok'] for t in s['shots']), count=len(s['shots']), fps=float(v.rate), cw=v.cw, undo=len(s['before']), **{x: s[x] for x in ('name', 'path', 'w', 'h', 'state', 'step', 'progress', 'message', 'made', 'copy')})
    def full(id, v): return brief(id, v) | {'shots': [{x: s[x] for x in ('a', 'b', 'keys', 'sure', 'why', 'people', 'mine', 'whole', 'ok')} for s in v.s['shots']]}

    @app.get('/', response_class=HTMLResponse, **api)
    def page(): return (PAGES / 'index.html').read_text(encoding='utf-8')
    @app.get('/api/videos', **api)
    def every(): return [brief(i, v) for i, v in sorted(k.all.items(), key=lambda x: -x[1].s['added'])]
    @app.post('/api/videos', **api)
    def add(paths: list[str] = Body(embed=True)):
        new, no = [], []
        for t in paths:
            p = Path(t.strip().strip('"'))
            if not t.strip(): continue
            if not p.is_absolute() or not p.exists(): no.append(f'{p} was not found.'); continue
            files = sorted(f for f in p.iterdir() if f.suffix.lower() in KINDS and not f.name.startswith('.')) if p.is_dir() else [p]
            if not files: no.append(f'There is no video in {p.name}.')
            for f in files:
                try: v = videos.add(k.root, f)
                except (ValueError, media.Unreadable, OSError) as e: no.append(str(e)); continue
                k.all[v.dir.name] = v; k.ask(v, 'looking'); new.append(v.dir.name)
        return {'new': new, 'problems': no}
    @app.get('/api/videos/{id}', **api)
    def one(id: str): return full(id, get(id))
    @app.delete('/api/videos/{id}', **api)
    def remove(id: str): videos.remove(idle(id)); del k.all[id]; return {}
    @app.post('/api/videos/{id}/stop', **api)
    def stop(id: str):
        v = get(id); waiting = v.s['state'] == 'waiting'; v.run.stop()
        if waiting: v.s.update(state='ready' if v.s['shots'] else 'stopped', message='Stopped.'); v.save()
        return brief(id, v)
    @app.post('/api/videos/{id}/look', **api)
    def look(id: str): v = idle(id); k.ask(v, 'looking'); return brief(id, v)
    @app.post('/api/videos/{id}/make', **api)
    def cook(id: str, project: bool = Body(True), original: bool = Body(True)):
        v = idle(id)
        if not v.s['shots']: raise HTTPException(400, 'The shots of this video were not found yet.')
        v.same_file(); k.ask(v, 'making', project, original); return brief(id, v)
    @app.post('/api/videos/{id}/undo', **api)
    def undo(id: str): v = idle(id); v.undo(); v.save(); return full(id, v)
    @app.post('/api/videos/{id}/shots/{n}/{what}', **api)
    def fix(id: str, n: int, what: str, b: dict = Body({})):
        with k.lock:
            v = idle(id); f = lambda x, d: float(b.get(x, d)); same = bool(b.get('same'))
            if not 0 <= n < len(v.s['shots']): raise HTTPException(404, 'This shot does not exist.')
            v.run = videos.Runner()
            if what == 'move': v.move(n, f('x', .5), f('y', .5), f('zoom', 1), same)
            elif what == 'person': v.person(n, f('x', .5), same)
            elif what == 'whole': v.whole(n, bool(b.get('on')), same)
            elif what == 'split': v.split(n, int(b.get('frame', 0)))
            elif what == 'back': v.back(n)
            elif what == 'ok': v.ok(n)
            else: raise HTTPException(404, 'Unknown.')
            v.save(); return full(id, v)
    @app.get('/api/videos/{id}/play', **api)
    def play(id: str):
        p = get(id).small
        if not p.exists(): raise HTTPException(404, 'The video is not there any more.')
        return FileResponse(p, media_type='video/mp4')
    @app.get('/api/videos/{id}/picture/{f}', **api)
    def picture(id: str, f: int):
        v = get(id); d = v.dir / 'pictures'; p = d / f'{max(0, min(f, v.s["frames"] - 1))}.jpg'
        if not p.exists():
            d.mkdir(exist_ok=True); subprocess.run([media.tool('ffmpeg'), '-v', 'error', '-nostdin', '-y', '-ss', f'{int(p.stem) / float(v.rate):.4f}', '-i', str(v.small), '-frames:v', '1', '-vf', 'scale=320:-2', str(p)], stdin=subprocess.DEVNULL, timeout=60, **media.FLAGS)
            if not p.exists(): raise HTTPException(404, 'No picture.')
        return FileResponse(p)
    @app.post('/api/videos/{id}/open', **api)
    def show(id: str):
        d = (get(id).s['made'] or {}).get('folder')
        if not d or not Path(d).is_dir(): raise HTTPException(404, 'The folder is not there any more.')
        if sys.platform == 'win32': os.startfile(d)
        else: subprocess.Popen(['open' if sys.platform == 'darwin' else 'xdg-open', d], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return {}
    app.mount('/', StaticFiles(directory=PAGES)); return app
