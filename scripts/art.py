"""Offline SVG jackets and opt-in, manuscript-relative PNG/JPEG illustrations."""
from html import escape
from pathlib import Path
import hashlib
import math
import unicodedata


def lettering(value, center, width, height, largest, color):
    value = ' '.join(value.split())
    if not value:
        return ''
    weights = [1 if unicodedata.east_asian_width(c) in 'WF' else 0.62 for c in value]
    size = min(largest, int(math.sqrt(width * height / (sum(weights)*1.4))))
    while size > 5:
        lines, length, line = [], 0, ''
        for char, weight in zip(value,weights):
            if (length+weight)*size > width:
                lines.append(line.strip())
                line, length = '', 0
            line += char
            length += weight
        lines.append(line.strip())
        if len(lines)*size*1.24 <= height:
            break
        size -= 1
    return ''.join(
        f'<text x="600" y="{int(center+(i-(len(lines)-1)/2)*size*1.24+size*.34)}" '
        f'fill="{color}" font-size="{size}">{escape(s)}</text>'
        for i,s in enumerate(lines))


def jacket(book):
    """Typeset a deterministic night landscape without system font dependencies."""
    title=book.get('cover_title') or book['title']
    seed=hashlib.sha256(title.encode()).digest()
    ink,mid,light,gold = (
        ('#102e35','#29605c','#8db7a0','#f6ca85'),
        ('#291c32','#65405a','#bd837e','#ffd39c'),
        ('#10243c','#254c70','#7d9aa6','#eec487'),
    )[seed[0]%3]
    paper='#fff1d7'
    items=[f'<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="1800" viewBox="0 0 1200 1800">'
           f'<title>{escape(title)}</title><defs><linearGradient id="sky" x2="0" y2="1">'
           f'<stop stop-color="{ink}"/><stop offset="1" stop-color="{mid}"/></linearGradient></defs>'
           '<rect width="1200" height="1800" fill="url(#sky)"/>']
    for i,byte in enumerate(seed):
        x=104+(byte*17+i*53)%992
        y=690+seed[i-1]*2
        items.append(f'<circle cx="{x}" cy="{y}" r="{i%3+1}" fill="{paper}"/>')
    for r in (211,248,325):
        items.append(f'<circle cx="600" cy="1070" r="{r}" fill="none" stroke="{gold}" stroke-opacity=".46" stroke-width="2"/>')
    items.append(f'<circle cx="600" cy="1070" r="177" fill="{gold}"/>')
    for layer,tone in enumerate((light,mid,ink)):
        path='M0 1800'
        for i in range(61):
            y=1020+layer*120+175*math.sin(math.pi*i/60)+45*math.sin(i/4+layer*2)+seed[(i+layer*5)%32]//6
            path+=f' L{i*20} {int(y)}'
        items.append(f'<path d="{path} L1200 1800Z" fill="{tone}"/>')
    items += [f'<rect x="55" y="55" width="1090" height="1690" stroke="{gold}" stroke-width="3" fill="none"/>',
              f'<path d="M486 194h91m46 0h91M600 176l18 18-18 18-18-18Z" stroke="{gold}" fill="{gold}" stroke-width="2"/>',
              '<g text-anchor="middle" font-family="Songti SC, STSong, SimSun, serif">',
              lettering(title,438,960,352,142,paper),
              lettering(book.get('subtitle',''),670,920,105,48,gold),
              lettering(book['author'],1570,955,137,54,paper),
              '</g></svg>']
    return ''.join(items).encode('utf8')


def read_art(b, base):
    """Return {safe EPUB path: (media type, bytes)} and map block positions to files."""
    assets, positions = {}, {}
    base=Path(base).resolve()

    def load(key, obj):
        if not obj.get('alt','').strip() or not obj.get('credit','').strip():
            raise ValueError(f'{key} 缺少图片替代文本或来源说明')
        path=Path(obj['file'])
        full=(base/path).resolve()
        if path.is_absolute() or base not in full.parents or full.suffix.lower() not in ('.jpg','.jpeg','.png'):
            raise ValueError('图片仅接受书稿目录内相对路径的 PNG 或 JPEG')
        raw=full.read_bytes()
        if raw.startswith(b'\x89PNG\r\n\x1a\n') and raw.endswith(b'IEND\xaeB\x60\x82'):
            ext,mime='png','image/png'
        elif raw.startswith(b'\xff\xd8\xff') and raw.endswith(b'\xff\xd9'):
            ext,mime='jpg','image/jpeg'
        else:
            raise ValueError('图片格式或数据异常 '+str(path))
        name=f'images/{key}.{ext}'
        assets[name]=mime,raw
        return name

    if b.get('cover'):
        positions['cover']=load('cover',b['cover'])
    else:
        positions['cover']='images/cover.svg'
        assets['images/cover.svg']='image/svg+xml',jacket(b)
    for ci,chapter in enumerate(b['chapters'],1):
        for bi,block in enumerate(chapter['blocks'],1):
            if block.get('image'):
                positions[ci,bi]=load(f'plate-{ci}-{bi}',block['image'])
    return assets,positions
