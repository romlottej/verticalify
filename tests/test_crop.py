import subprocess, sys
from pathlib import Path
import numpy as np, pytest
sys.path.insert(0, str(Path(__file__).parents[1]))
import crop
from crop import Face, Look
CW = 9 / 16 / (16 / 9)

def make(path, vf, size='640x360', rate='25', sec=4, src=None, sound=False):
    a = ['-f', 'lavfi', '-i', 'sine=f=300'] if sound else []
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi', '-i', src or f'testsrc2=s={size}:r={rate}', *a, '-t', str(sec), '-vf', vf, '-c:v', 'libx264', '-preset', 'ultrafast', '-crf', '12', '-pix_fmt', 'yuv420p', str(path)], check=True); return path

def looks(xs, n=30, w=.08, y=.33, turn=0.0, cam=None, alive=None, eyes=None):
    """xs: for each person a number, a function of the look, or None where not seen"""
    rng = np.random.default_rng(1); out = []; still = rng.integers(0, 255, (24, 24)).astype(np.float32)
    for k in range(n):
        f = []
        for j, x in enumerate(xs):
            v = x(k) if callable(x) else x
            if v is not None: f.append(Face(v, y, w[j] if isinstance(w, list) else w, .14, .9, turn, y if eyes is None else eyes, still + (rng.normal(0, 12, (24, 24)) if alive is None or alive[j] else 0)))
        out.append(Look(k / 5, f, cam(k) if cam else 0.0, None))
    return out
def at(c, t): return float(np.interp(t, [k[0] for k in c.keys], [k[1] for k in c.keys]))
def inside(c, t, x, w=.08): return abs(at(c, t) - x) + w / 2 <= CW / 2 + .01
def safe(c): return all(CW / 2 / z - 1e-5 <= x <= 1 - CW / 2 / z + 1e-5 and .5 / z - 1e-5 <= y <= 1 - .5 / z + 1e-5 for _, x, y, z in c.keys)
decide = lambda l, **k: crop.decide(l, l[-1].t + .2, CW, **k)

# --- cuts
@pytest.mark.parametrize('rate,fps', [('25', 25), ('30000/1001', 30000 / 1001)])
def test_cuts_are_on_the_exact_frame(tmp_path, rate, fps):
    v = make(tmp_path / 'a.mp4', "hue=h='if(lt(n,31),0,if(lt(n,64),120,240))':s=2,negate=enable='between(n,31,63)'", rate=rate)
    assert crop.shots(v) == pytest.approx([0, 31 / fps, 64 / fps], abs=.002)
def test_a_flash_is_no_cut(tmp_path):
    assert crop.shots(make(tmp_path / 'a.mp4', "drawbox=c=white:t=fill:enable='eq(n,40)'")) == [0]
def test_a_missing_file_is_named(tmp_path):
    with pytest.raises(RuntimeError, match='nothere.mp4'): crop.shots(tmp_path / 'nothere.mp4')
    with pytest.raises(RuntimeError, match='nothere.mp4'): crop.find(tmp_path / 'nothere.mp4', 0, 1)

# --- from looks to a crop
def test_a_still_face_gets_a_still_crop():
    c = decide(looks([.7])); assert len(c.keys) == 1 and inside(c, 0, .7) and c.sure > .9 and safe(c)
def test_small_movements_do_not_move_the_crop(): assert len(decide(looks([lambda k: .5 + .03 * np.sin(k)])).keys) == 1
def test_somebody_walking_is_followed():
    f = lambda k: .1 + .8 * k / 49; c = decide(looks([f], 50)); assert len(c.keys) > 1 and safe(c) and all(inside(c, k / 5, f(k)) for k in range(50))
def test_a_fast_swing_is_kept():
    f = lambda k: .3 if k < 25 else .3 + .1 * (k - 25) if k < 29 else .7; c = decide(looks([f], 50)); assert np.mean([inside(c, k / 5, f(k)) for k in range(50)]) > .92
def test_two_close_people_are_both_in():
    c = decide(looks([.45, .6])); assert inside(c, 0, .45) and inside(c, 0, .6)
def test_two_far_people_the_known_speaker_wins():
    l = looks([.2, .8], w=[.09, .08]); assert inside(decide(l, hint='right'), 0, .8, .08) and inside(decide(l, hint='left'), 0, .2) and inside(decide(l, hint=.8), 0, .8, .08)
    c = decide(l); assert inside(c, 0, .2) and c.sure < .5 and c.people == pytest.approx([.2, .8])
def test_the_lips_decide_and_a_near_tie_is_not_sure():
    l = looks([.2, .8], w=[.09, .08]); c = decide(l, lips=lambda tr: [-2., 1.]); assert inside(c, 0, .8) and c.sure > .7
    assert decide(l, lips=lambda tr: [.1, .3]).sure < .5
    assert inside(decide(l, lips=lambda tr: None), 0, .2)
def test_looking_sideways_leaves_room_in_front():
    for turn, s in ((.25, 1), (-.25, -1)): assert decide(looks([.5], turn=turn)).keys[0][1] == pytest.approx(.5 + s * CW / 6, abs=.005)
    assert decide(looks([.5], turn=.25), grid=False).keys[0][1] == pytest.approx(.5, abs=.005)
def test_low_eyes_are_lifted_only_with_pixels_to_spare():
    l = looks([.5], y=.45, eyes=.45); a = decide(l, spare=1.0); b = decide(l, spare=1.125); assert a.keys[0][3] == 1 and 1 < b.keys[0][3] <= 1.125 and safe(b)
    _, _, y, z = b.keys[0]; assert abs((.45 - (y - .5 / z)) * z - 1 / 3) < .45 - 1 / 3
def test_goes_on_with_the_camera_when_the_face_is_lost():
    c = decide(looks([lambda k: .3 if k < 30 else None], 50, cam=lambda k: .04 if 30 <= k < 40 else 0.0)); assert at(c, 9.6) == pytest.approx(.7, abs=.08) and safe(c)
def test_a_printed_face_loses(): assert inside(decide(looks([.2, .8], w=[.12, .08], alive=[False, True])), 0, .8)
def test_a_face_seen_for_a_moment_does_not_count(): assert inside(decide(looks([.3, lambda k: .8 if k < 4 else None], w=[.07, .15])), 0, .3)
def test_nothing_clear_is_the_middle():
    c = decide(looks([])); assert c.keys == [(0.0, .5, .5, 1.0)] and c.sure == 0 and c.reason

# --- real files
def test_a_thing_moving_over_a_soft_background_is_found(tmp_path):
    src = "testsrc2=s=1280x720:r=25,trim=end_frame=1,loop=-1:1,gblur=20[b];testsrc2=s=110x110:r=25[t];[b][t]overlay=x='950+40*sin(3*t)':y='400+30*cos(4*t)'"
    v = make(tmp_path / 'a.mp4', 'null', src=src); c = crop.find(v, 0, 4); assert abs(at(c, 2) - 1005 / 1280) < .11 and c.sure >= .45, c
def test_upright_source_stays_as_it_is(tmp_path):
    c = crop.find(make(tmp_path / 'a.mp4', 'null', '360x640', sec=1), 0, 1); assert c.keys == [(0.0, .5, .5, 1.0)] and c.sure == 1
def test_black_needs_no_checking(tmp_path):
    c = crop.find(make(tmp_path / 'a.mp4', 'null', sec=1, src='color=black:s=640x360:r=25'), 0, 1); assert c.sure == 1 and c.reason == 'black'
def test_a_very_short_shot_without_sound(tmp_path):
    v = make(tmp_path / 'a.mp4', 'null', sec=1); c = crop.find(v, .5, .54); assert len(c.keys) == 1 and safe(c)
def test_works_without_opencv(tmp_path, monkeypatch):
    v = make(tmp_path / 'a.mp4', 'null', sec=1); monkeypatch.setattr(crop, 'cv2', None); c = crop.find(v, 0, 1); assert c.keys == [(0.0, .5, .5, 1.0)] and c.sure == 0
def test_same_angle(tmp_path):
    a, b = make(tmp_path / 'a.mp4', 'null'), make(tmp_path / 'b.mp4', 'negate,hflip'); x, y, z = crop.find(a, 0, 1), crop.find(a, 2, 3), crop.find(b, 0, 1)
    assert crop.same_angle(x, y) and not crop.same_angle(x, z)

# --- who speaks
def test_the_sound_numbers_are_the_ones_the_model_learned_with():
    t = np.arange(8000) / 16000; x = (8000 * np.sin(2 * np.pi * (200 + 900 * t) * t) * (1 + np.sin(2 * np.pi * 4 * t)) / 2).astype(np.int16)
    m = crop.mfcc(x); assert m.shape == (49, 13); assert np.abs(m[::7] - np.load(Path(__file__).parent / 'mfcc.npy')).max() < 1e-3
def test_without_the_model_or_sound_nobody_is_named(tmp_path, monkeypatch):
    v = make(tmp_path / 'a.mp4', 'null'); two = looks([.2, .8], 15); tr = crop.tracks(two); assert len(tr) == 2
    assert crop.lips(v, 0, 3, two, tr) is None
    monkeypatch.setattr(crop, 'SPEAKER', tmp_path / 'none.onnx'); assert crop.lips(make(tmp_path / 'b.mp4', 'null', sound=True), 0, 3, two, tr) is None
def test_the_model_runs(tmp_path):
    pytest.importorskip('onnxruntime'); two = looks([.2, .8], 15); s = crop.lips(make(tmp_path / 'b.mp4', 'null', sound=True), 0, 3, two, crop.tracks(two)); assert len(s) == 2 and np.isfinite(s).all()
def test_a_face_that_is_there_only_half_the_time_is_to_be_checked():
    f = lambda k: crop.Face(.5, .4, .1, .2, 1.0, 0.0, .35, np.full((24, 24), float(k % 2 * 9), np.float32)); L = [crop.Look(k / 5, [f(k)] if k < 10 else [], 0.0, None) for k in range(20)]
    c = crop.decide(L, 4.0, .316); assert c.sure < .45 and 'part' in c.reason; L = [crop.Look(k / 5, [f(k)] if k < 14 else [], 0.0, None) for k in range(20)]; assert crop.decide(L, 4.0, .316).sure >= .45
