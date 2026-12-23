"""FCP7 XML, which Premiere imports: the original wide clip, cut into its shots, with scale and position to move by hand."""
import html, re, urllib.parse, uuid
import xml.etree.ElementTree as ET
from fractions import Fraction
from pathlib import Path
from media import tc_frame
from videos import SIZE, at
esc = lambda s: html.escape(str(s), quote=False)

def url(p):
    """the way Premiere writes paths; D:\\x becomes D%3a/x"""
    p = str(p).replace('\\', '/')
    if len(p) > 1 and p[1] == ':': return 'file://localhost/' + p[0] + '%3a' + urllib.parse.quote(p[2:], safe='/')
    if p.startswith('//'): return 'file:' + urllib.parse.quote(p, safe='/')
    return 'file://localhost' + urllib.parse.quote(p, safe='/')
def rate_xml(r): return f'<rate><timebase>{round(r)}</timebase><ntsc>{"FALSE" if r.denominator == 1 else "TRUE"}</ntsc></rate>'
def tc_xml(r, t='00:00:00:00'): return f'<timecode>{rate_xml(r)}<string>{t}</string><frame>{tc_frame(t, (r.numerator, r.denominator))}</frame><displayformat>{"DF" if ";" in t else "NDF"}</displayformat></timecode>'

def motion(s, w, h, rate):
    """Center is counted in clip widths and heights from the middle; keyframes in pictures of the clip"""
    full = max(SIZE[0] / w, SIZE[1] / h); fit = min(SIZE[0] / w, SIZE[1] / h)
    def par(id, name, extra, val, keys): return f'<parameter authoringApp="PremierePro"><parameterid>{id}</parameterid><name>{name}</name>{extra}<value>{val}</value>{"".join(f"<keyframe><when>{t}</when><value>{x}</value></keyframe>" for t, x in keys)}</parameter>'
    if s['whole']: K = [(s['a'], fit, 0.0, 0.0)]
    else: K = [(min(s['a'] + round(k[0] * rate), s['b'] - 1), full * k[3], (.5 - k[1]) * full * k[3], (.5 - k[2]) * full * k[3]) for k in s['keys']]
    K = list({k[0]: k for k in K}.values()); pos = lambda k: f'<horiz>{k[2]:.5f}</horiz><vert>{k[3]:.5f}</vert>'; sc = lambda k: f'{k[1] * 100:.3f}'
    return ('<filter><effect><name>Basic Motion</name><effectid>basic</effectid><effectcategory>motion</effectcategory><effecttype>motion</effecttype><mediatype>video</mediatype>'
            + par('scale', 'Scale', '<valuemin>0</valuemin><valuemax>1000</valuemax>', sc(K[0]), [(k[0], sc(k)) for k in K] if len({sc(k) for k in K}) > 1 else [])
            + par('center', 'Center', '', pos(K[0]), [(k[0], pos(k)) for k in K] if len(K) > 1 else []) + '</effect></filter>')

def write(v, src, path):
    s, R, n = v.s, v.rate, v.s['frames']; rate = rate_xml(R); name = esc(Path(src).name); ch = min(2, s['channels']); full = [False]; ids = [0]
    def file():
        if full[0]: return '<file id="file-1"/>'
        full[0] = True; a = f'<audio><samplecharacteristics><depth>16</depth><samplerate>{s["sample_rate"]}</samplerate></samplecharacteristics><channelcount>{s["channels"]}</channelcount></audio>' if ch else ''
        return f'<file id="file-1"><name>{name}</name><pathurl>{esc(url(src))}</pathurl>{rate}<duration>{n}</duration>{tc_xml(R, s["tc"] or "00:00:00:00")}<media><video><samplecharacteristics>{rate}<width>{s["w"]}</width><height>{s["h"]}</height><anamorphic>FALSE</anamorphic><pixelaspectratio>square</pixelaspectratio><fielddominance>none</fielddominance></samplecharacteristics></video>{a}</media></file>'
    def id(): ids[0] += 1; return f'clipitem-{ids[0]}'
    def clip(i, a, b, channel=0, extra='', attr=''):
        kind = f'<sourcetrack><mediatype>audio</mediatype><trackindex>{channel}</trackindex></sourcetrack>' if channel else '<alphatype>none</alphatype><pixelaspectratio>square</pixelaspectratio><anamorphic>FALSE</anamorphic>'
        return f'<clipitem id="{i}"{attr}><masterclipid>master-1</masterclipid><name>{name}</name><enabled>TRUE</enabled><duration>{n}</duration>{rate}<start>{a}</start><end>{b}</end><in>{a}</in><out>{b}</out>{file()}{kind}{extra}</clipitem>'
    end = '<enabled>TRUE</enabled><locked>FALSE</locked>'; master = lambda c: f'<track><clipitem id="{id()}"><masterclipid>master-1</masterclipid><name>{name}</name>{rate}{file()}' + (f'<sourcetrack><mediatype>audio</mediatype><trackindex>{c}</trackindex></sourcetrack>' if c else '') + '</clipitem></track>'
    bin = f'<bin><name>Original</name><children><clip id="master-1"><uuid>{uuid.uuid4()}</uuid><masterclipid>master-1</masterclipid><ismasterclip>TRUE</ismasterclip><duration>{n}</duration>{rate}<name>{name}</name><media><video>{master(0)}</video>' + (f'<audio>{"".join(master(c + 1) for c in range(ch))}</audio>' if ch else '') + '</media></clip></children></bin>'
    picture = ''.join(clip(id(), t['a'], t['b'], extra=motion(t, s['w'], s['h'], float(R)) + (f'<comments><mastercomment1>{esc(t["why"])}</mastercomment1></comments>')) for t in s['shots']); A = [id() for _ in range(ch)]
    links = ''.join(f'<link><linkclipref>{x}</linkclipref><mediatype>audio</mediatype><trackindex>{j + 1}</trackindex><clipindex>1</clipindex></link>' for j, x in enumerate(A)) if ch == 2 else ''
    sound = ''.join(f'<track' + (f' currentExplodedTrackIndex="{j}" totalExplodedTrackCount="2" premiereTrackType="Stereo"' if ch == 2 else '') + f'>{clip(x, 0, n, j + 1, links, chr(32) + "premiereChannelType=" + chr(34) + "stereo" + chr(34) if ch == 2 else "")}{end}<outputchannelindex>{j + 1}</outputchannelindex></track>' for j, x in enumerate(A))
    marks = ''.join(f'<marker><name>Look here</name><comment>{esc(t["why"])}</comment><in>{t["a"]}</in><out>-1</out></marker>' for t in s['shots'] if not t['ok'])
    text = (f'<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE xmeml>\n<xmeml version="4"><project><name>{esc(s["name"])} vertical</name><children>{bin}<sequence id="sequence-1"><uuid>{uuid.uuid4()}</uuid><duration>{n}</duration>{rate}<name>{esc(s["name"])} vertical</name><media>'
            f'<video><format><samplecharacteristics>{rate}<width>{SIZE[0]}</width><height>{SIZE[1]}</height><anamorphic>FALSE</anamorphic><pixelaspectratio>square</pixelaspectratio><fielddominance>none</fielddominance><colordepth>24</colordepth></samplecharacteristics></format><track>{picture}{end}</track></video>'
            f'<audio><numOutputChannels>2</numOutputChannels><format><samplecharacteristics><depth>16</depth><samplerate>48000</samplerate></samplecharacteristics></format><outputs><group><index>1</index><numchannels>2</numchannels><downmix>0</downmix><channel><index>1</index></channel><channel><index>2</index></channel></group></outputs>{sound}</audio></media>{tc_xml(R)}{marks}</sequence></children></project></xmeml>\n')
    path = Path(path); path.write_text(text, encoding='utf-8'); bad = validate(path)
    if bad: raise ValueError(f'The project came out wrong: {bad[0]}')

def validate(path):
    """what Premiere refuses"""
    root = ET.parse(path).getroot(); err, known = [], set()
    for f in root.iter('file'):
        if len(f):
            u = f.findtext('pathurl') or ''; known.add(f.get('id')); p = urllib.parse.unquote(u.removeprefix('file://localhost').removeprefix('file:')); p = p[1:] if re.match(r'/[A-Za-z]:', p) else p
            if not u.isascii() or ' ' in u: err.append(f'path is not encoded: {u}')
            if not Path(p).exists(): err.append(f'{p} is missing')
        elif f.get('id') not in known: err.append('the file is used before it is described')
    ids = [c.get('id') for c in root.iter('clipitem')]; q = root.find('.//sequence'); n = int(q.findtext('duration'))
    if len(ids) != len(set(ids)): err.append('a clip id is used twice')
    for t in q.iter('track'):
        end = 0
        for c in t.findall('clipitem'):
            a, b, i, o, d = (int(c.findtext(k)) for k in ('start', 'end', 'in', 'out', 'duration'))
            if a < end or o - i != b - a or not 0 <= i < o <= d or b > n: err.append(f'clip at {a}: wrong in or out')
            if any(not i <= int(k.findtext('when')) <= o for k in c.iter('keyframe')): err.append(f'clip at {a}: keyframe outside the clip')
            end = b
    return err
