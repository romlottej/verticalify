"""every button, clicked in a real browser"""
import json, re, subprocess, sys, time, urllib.error, urllib.request
from pathlib import Path
import pytest
sys.path.insert(0, str(Path(__file__).parents[1]))
import app, media, videos
from test_program import wide  # noqa: F401
play = pytest.importorskip('playwright.sync_api')

@pytest.fixture
def home(wide, tmp_path):
    d = tmp_path / 'in'; d.mkdir(); q = d / 'My talk.mp4'; q.write_bytes(wide.read_bytes()); k, url = app.serve(tmp_path / 'home'); return k, url, q
@pytest.fixture
def page(home):
    with play.sync_playwright() as p:
        b = p.chromium.launch(); g = b.new_page(viewport=dict(width=1400, height=900)); g.bad = []
        g.on('pageerror', lambda e: g.bad.append(str(e))); g.goto(home[1]); yield g; b.close()
def added(page, home):
    page.get_by_label('Path of a video or a folder').fill(str(home[2])); page.get_by_role('button', name='Add it').click(); page.locator('.desk').wait_for(timeout=40000); page.wait_for_function("document.querySelector('video').readyState >= 2", timeout=15000); return next(iter(home[0].all.values()))
def until(f, s=10):
    t = time.time()
    while not f():
        assert time.time() - t < s, 'did not happen'; time.sleep(.05)
def gone(p):
    try: p.unlink(); return True
    except PermissionError: return False

def test_start_page(page, home):
    page.get_by_text('Nothing here yet').wait_for(); page.get_by_role('button', name='Add it').click(); page.get_by_text('Paste the path first').wait_for()
    page.get_by_label('Path of').fill('/nowhere/x.mp4'); page.get_by_role('button', name='Add it').click(); page.get_by_text('was not found').wait_for()
    added(page, home); page.get_by_role('link', name='Verticalify', exact=True).click(); page.get_by_role('button', name='Remove My talk').click(); page.get_by_text('Nothing here yet').wait_for(); assert home[2].exists() and not home[0].all and page.bad == []
def test_corrections(page, home):
    v = added(page, home); S = lambda: v.s['shots']; page.get_by_role('heading', name='Shot 1 of 3').wait_for()
    b = page.locator('.win').bounding_box(); w = page.locator('.wide').bounding_box(); x = S()[0]['keys'][0][1]
    page.mouse.move(b['x'] + b['width'] / 2, b['y'] + 50); page.mouse.down(); page.mouse.move(b['x'] + b['width'] / 2 + w['width'] * .1, b['y'] + 50, steps=4); page.mouse.up(); until(lambda: S()[0]['mine']); assert S()[0]['keys'][0][1] == pytest.approx(x + .1, abs=.01)
    page.wait_for_function('!drag'); page.get_by_role('button', name='Undo').click(); page.get_by_text('Undone.').wait_for(); assert not S()[0]['mine']
    page.locator('.win').focus(); page.keyboard.press('ArrowRight'); page.get_by_role('button', name='Undo').click(); page.wait_for_timeout(800); assert not S()[0]['mine']          # undone before it was saved
    page.locator('.win').focus(); page.keyboard.press('ArrowLeft'); page.keyboard.press('ArrowLeft'); until(lambda: S()[0]['mine']); assert S()[0]['keys'][0][1] == pytest.approx(x - .02, abs=.003)
    page.get_by_role('button', name='Back to the automatic crop').click(); until(lambda: not S()[0]['mine'])
    page.get_by_label('Also for shots from the same angle').check(); page.get_by_role('button', name='Show the whole picture').click(); until(lambda: [s['whole'] for s in S()] == [True, False, True])
    page.get_by_label('Also for shots from the same angle').uncheck(); page.get_by_role('button', name='Show the whole picture').click(); until(lambda: not S()[0]['whole'])
    page.get_by_label('Closer').fill('1.5'); until(lambda: S()[0]['keys'][0][3] == 1.5)
    page.get_by_role('button', name='Split the shot here').click(); until(lambda: len(S()) == 4); page.get_by_role('heading', name=re.compile('of 4')).wait_for()
    page.get_by_role('button', name='Next shot').click(); page.get_by_role('button', name='Shot before').click(); page.locator('.film').focus(); page.keyboard.press('End'); page.get_by_role('heading', name='Shot 4 of 4').wait_for(); page.keyboard.press('Home'); page.get_by_role('heading', name='Shot 1 of 4').wait_for()
    f = page.locator('.film').bounding_box(); page.mouse.click(f['x'] + f['width'] * .5, f['y'] + 30); page.get_by_role('heading', name='Shot 3 of 4').wait_for()
    page.get_by_role('button', name='Play', exact=True).click(); t = page.evaluate("document.querySelector('video').currentTime"); page.wait_for_function(f"document.querySelector('video').currentTime > {t + .2}"); assert page.bad == []
def test_checking_and_making(page, home):
    v = added(page, home)
    for i, s in enumerate(v.s['shots']): s['ok'] = i == 2
    page.reload(); page.get_by_role('heading', name='2 shots to check').wait_for(); page.locator('#slip li button').nth(1).click(); page.get_by_role('heading', name='Shot 2 of 3').wait_for()
    page.get_by_role('button', name='This one is good').click(); page.get_by_role('heading', name='Shot 1 of 3').wait_for(); page.get_by_role('button', name='This one is good').click(); page.get_by_text('No shots left to check').first.wait_for()
    page.get_by_role('button', name='Make the upright video').click(); page.get_by_role('button', name='Open the folder').wait_for(timeout=40000); d = Path(v.s['made']['folder']); assert media.probe(d / 'My talk vertical.mp4').frames == 90 and (d / 'My talk vertical.xml').exists() and (d / 'Footage' / 'My talk.mp4').exists()
    page.get_by_label('Premiere project').uncheck(); assert page.get_by_label('Put the original into the package').is_disabled() and page.bad == []
def test_two_people_and_what_went_wrong(page, home, monkeypatch):
    v = added(page, home); v.s['shots'][0]['people'] = [.3, .7]; asked = []; monkeypatch.setattr(v, 'find', lambda s, hint=None: asked.append(hint) or dict(keys=[[0.0, .7, .5, 1.0]])); page.reload()
    page.get_by_role('button', name='Right person').click(); until(lambda: v.s['shots'][0]['mine']); assert asked == [.7]
    page.evaluate("const v = document.querySelector('video'); v.removeAttribute('src'); v.load()"); until(lambda: gone(home[2]))          # Windows keeps a playing file
    page.get_by_role('button', name='Make the upright video').click(); page.get_by_text('is not there any more').first.wait_for(); assert page.bad == []
def test_only_with_the_key(home):
    u = home[1].split('?')[0]
    for a, h in ((u, {}), (u + 'api/videos', {}), (home[1], {'Host': 'evil.example'})):
        with pytest.raises(urllib.error.HTTPError) as e: urllib.request.urlopen(urllib.request.Request(a, headers=h))
        assert e.value.code == 403
def test_corrections_are_there_after_a_restart(page, home, tmp_path): v = added(page, home); v.whole(1, True); v.save(); k, _ = app.serve(tmp_path / 'home'); assert next(iter(k.all.values())).s['shots'][1]['whole']
