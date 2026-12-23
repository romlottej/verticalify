import subprocess, sys, xml.etree.ElementTree as ET
from pathlib import Path
import numpy as np, pytest
sys.path.insert(0, str(Path(__file__).parents[1]))
import crop, make, media, project, videos
N = 90

@pytest.fixture(scope='session')
def wide(tmp_path_factory):
    """three shots; a grey ramp from left to right tells which part of the picture is seen"""
    p = tmp_path_factory.mktemp('src') / 'My talk é.mp4'
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi', '-i', "nullsrc=s=1280x720:r=30000/1001,geq=lum='if(lt(N,30),40+140*X/W,if(lt(N,60),230-140*X/W,40+140*X/W))':cb=128:cr=128", '-f', 'lavfi', '-i', 'sine=f=440:r=48000', '-frames:v', str(N), '-t', '3.003', '-ac', '2', '-c:v', 'libx264', '-crf', '8', '-pix_fmt', 'yuv420p', '-colorspace', 'bt709', '-color_range', 'tv', str(p)], check=True); return p
@pytest.fixture
def v(wide, tmp_path): (tmp_path / 'in').mkdir(); q = tmp_path / 'in' / wide.name; q.write_bytes(wide.read_bytes()); v = videos.add(tmp_path / 'home', q); v.look(); return v
def grey(p, n): b = subprocess.run(['ffmpeg', '-v', 'error', '-i', str(p), '-vf', f'select=eq(n\\,{n})', '-frames:v', '1', '-f', 'rawvideo', '-pix_fmt', 'yuv420p', '-'], capture_output=True).stdout; return b[:len(b) * 2 // 3]       # brightness as stored
def mid(p, n, w=1080): a = np.frombuffer(grey(p, n), np.uint8).reshape(-1, w); return float(a[900:1000, w // 2 - 20:w // 2 + 20].mean())

def test_the_shots_cover_every_picture(v):
    S = v.s['shots']; assert [(s['a'], s['b']) for s in S] == [(0, 30), (30, 60), (60, N)]
def test_corrections_and_undo(v):
    v.move(0, 2.0); assert v.s['shots'][0]['keys'][0][1] == pytest.approx(1 - v.cw / 2, abs=1e-5) and v.s['shots'][0]['mine'] and v.s['shots'][0]['ok']
    v.split(0, 12); assert [(s['a'], s['b']) for s in v.s['shots'][:2]] == [(0, 12), (12, 30)]; v.whole(1, True); assert v.s['shots'][1]['whole']
    v.undo(); v.undo(); assert len(v.s['shots']) == 3; v.undo(); assert not v.s['shots'][0]['mine']
    with pytest.raises(ValueError): v.split(0, 1)
def test_split_keeps_the_movement(v):
    v.s['shots'][0]['keys'] = [[0.0, .3, .5, 1.0], [1.0, .7, .5, 1.0]]; v.split(0, 15); a, b = v.s['shots'][:2]; t = 15 / float(v.rate); assert b['keys'][0][1] == pytest.approx(.3 + .4 * t, abs=1e-6) and videos.at(b['keys'], .2)[0] == pytest.approx(.3 + .4 * (t + .2), abs=1e-6)
def test_the_same_angle_gets_the_same_correction(v): v.move(0, .3, same=True); assert [s['keys'][0][1] for s in v.s['shots']] == [.3, v.s['shots'][1]['auto']['keys'][0][1], .3]

def test_the_video_shows_what_was_chosen(v):
    v.move(0, .25); v.move(1, .7); v.s['shots'][2]['keys'] = [[0.0, .3, .5, 1.0], [.9, .7, .5, 1.0]]; r = make.package(v); p = Path(r['folder']) / r['video']; m = media.probe(p)
    assert (m.frames, m.width, m.height, m.rate, m.channels) == (N, 1080, 1920, (30000, 1001), 2) and r['lost'] == 0
    full = lambda x: 40 + 140 * x
    assert mid(p, 0) == pytest.approx(full(.25), abs=2) and mid(p, 29) == pytest.approx(full(.25), abs=2) and mid(p, 30) == pytest.approx(230 - 140 * .7, abs=2) and mid(p, 59) == pytest.approx(230 - 140 * .7, abs=2)
    assert mid(p, 60 + 15) == pytest.approx(full(.3 + .4 * (15 / 29.97) / .9), abs=2)
    x = ET.parse(Path(r['folder']) / 'My talk é vertical.xml').getroot(); assert project.validate(Path(r['folder']) / 'My talk é vertical.xml') == []; q = x.find('.//sequence'); C = q.findall('./media/video/track/clipitem'); assert [(c.findtext('start'), c.findtext('end')) for c in C] == [('0', '30'), ('30', '60'), ('60', '90')]
    assert (Path(r['folder']) / 'Footage' / v.path.name).stat().st_size == v.path.stat().st_size and 'Footage' in x.findtext('.//pathurl')
    # the project shows the same spot in the middle as the video: Center * clip width moves the wanted spot to the middle
    for c, want in zip(C, (.25, .7)): sc = float(c.findtext('.//parameter[parameterid="scale"]/value')) / 100; h = float(c.findtext('.//parameter[parameterid="center"]/value/horiz')); assert .5 - h / sc == pytest.approx(want, abs=1e-3) and sc == pytest.approx(1920 / 720, abs=1e-3)
    assert len(C[2].findall('.//keyframe')) == 2
def test_nothing_is_overwritten(v): a, b = make.package(v, False), make.package(v, False); assert a['folder'] != b['folder'] and not list(Path(a['folder']).glob('*.xml'))
def test_the_whole_picture_is_on_a_soft_background(v):
    v.whole(0, True); p = make.package(v, False); a = np.frombuffer(grey(Path(p['folder']) / p['video'], 5), np.uint8).reshape(-1, 1080).astype(int); assert abs(a[960, 20] - 42) < 5 and abs(a[960, 1060] - 178) < 5 and a[200, 540] < 80
def test_stop_leaves_nothing_half(v):
    v.run.stop()
    with pytest.raises(videos.Stopped): make.package(v)
    assert [p.name for p in v.path.parent.iterdir()] == [v.path.name]
def test_a_changed_or_missing_original_is_said(v):
    v.path.write_bytes(b'x')
    with pytest.raises(ValueError, match='changed'): make.package(v)
    v.path.unlink()
    with pytest.raises(ValueError, match='not there'): make.package(v)
def test_no_sound_and_a_copy_when_the_page_cannot_play_it(tmp_path):
    p = tmp_path / 'a.mkv'; subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi', '-i', 'testsrc2=s=1920x1080:r=25', '-t', '1', '-c:v', 'mpeg4', '-q:v', '3', str(p)], check=True); v = videos.add(tmp_path / 'home', p); assert v.s['copy']; v.look(); assert v.small.exists() and v.s['frames'] == 25; r = make.package(v); m = media.probe(Path(r['folder']) / r['video']); assert (m.frames, m.channels) == (25, 0)
def test_upright_is_refused(tmp_path):
    p = tmp_path / 'a.mp4'; subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi', '-i', 'testsrc2=s=360x640:r=25', '-t', '1', str(p)], check=True)
    with pytest.raises(ValueError, match='upright already'): videos.add(tmp_path / 'home', p)
def test_same_name_twice_and_removing(v, tmp_path): b = videos.add(tmp_path / 'home', v.path); assert b.dir != v.dir; videos.remove(b); assert not b.dir.exists() and v.path.exists() and (tmp_path / 'home' / '.removed' / b.dir.name / 'video.json').exists()
def test_hidden_pictures_before_a_quick_cut_are_not_counted(tmp_path):
    """a file cut without encoding again keeps pictures from before the cut, which no player shows"""
    a, b = tmp_path / 'a.mp4', tmp_path / 'b.mp4'; subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi', '-i', 'testsrc2=s=640x360:r=25', '-t', '4', '-g', '50', str(a)], check=True); subprocess.run(['ffmpeg', '-v', 'error', '-y', '-ss', '1.2', '-i', str(a), '-c', 'copy', str(b)], check=True)
    v = videos.add(tmp_path / 'home', b); assert v.s['frames'] == 70; v.look(); r = make.package(v); assert r['lost'] == 0 and media.probe(Path(r['folder']) / r['video']).frames == 70
