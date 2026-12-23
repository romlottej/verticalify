"""Starts the program: the local server and its window. --browser shows the page in a normal browser instead."""
import argparse, json, re, secrets, socket, threading, time, webbrowser
from pathlib import Path
import platformdirs, uvicorn
import server
NAME = 'Verticalify'; HOME = Path(platformdirs.user_videos_dir()) / NAME

def serve(root, port=0):
    token = secrets.token_urlsafe(24); s = socket.socket(); s.bind(('127.0.0.1', port)); app = server.make_app(root, token)
    srv = uvicorn.Server(uvicorn.Config(app, log_level='warning')); threading.Thread(target=srv.run, kwargs={'sockets': [s]}, daemon=True).start()
    while not srv.started: time.sleep(.02)
    return app.state.kitchen, f'http://127.0.0.1:{s.getsockname()[1]}/?t={token}'

class Pick:
    """the window's own file dialogs, because they give the full path"""
    def pick_files(self): import webview; return list(webview.windows[0].create_file_dialog(webview.FileDialog.OPEN, allow_multiple=True) or [])
    def pick_folder(self): import webview; return list(webview.windows[0].create_file_dialog(webview.FileDialog.FOLDER) or [])

def main():
    a = argparse.ArgumentParser(description=NAME); a.add_argument('--browser', action='store_true'); a.add_argument('--home', type=Path, default=HOME, help='where the program keeps its small copies and your corrections'); a.add_argument('--port', type=int, default=0); o = a.parse_args(); k, url = serve(o.home, o.port)
    def browser():
        print(url, flush=True); webbrowser.open(url)
        try:
            while True: time.sleep(3600)
        except KeyboardInterrupt: end()
    def end():
        for v in k.all.values(): v.run.stop()
    if o.browser: return browser()
    try: import webview
    except ImportError: return browser()
    from webview.dom import DOMEventHandler
    ground = re.search(r'--ground: (#[0-9a-f]{6})', (server.PAGES / 'brand.css').read_text(encoding='utf-8'))[1]
    w = webview.create_window(NAME, url, js_api=Pick(), width=1400, height=920, min_size=(900, 600), background_color=ground)
    def dropped(e): ps = [f.get('pywebviewFullPath') for f in e['dataTransfer']['files']]; w.evaluate_js(f'addPaths({json.dumps([p for p in ps if p])})')
    w.events.closing += lambda: not k.busy() or w.create_confirmation_dialog(NAME, 'A video is still being worked on. Close anyway? Your corrections are kept.')
    w.events.loaded += lambda: w.dom.document.events.__getattr__('drop').__iadd__(DOMEventHandler(dropped, prevent_default=True))
    try: webview.start()
    except webview.errors.WebViewException as e: print(f'No program window on this system ({e}). It opens in the browser.', flush=True); return browser()
    end()

if __name__ == '__main__': main()
