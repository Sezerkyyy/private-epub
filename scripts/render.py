"""Render one book's structured, plain-text manuscript as EPUB XHTML."""
from html import escape as esc
from itertools import groupby
import re
from urllib.parse import urlsplit


def require(ok, message):
    if not ok:
        raise ValueError(message)


def external(label, url):
    u = urlsplit(url)
    require(u.scheme in ('https', 'http') and u.netloc, '来源网址无效 '+url)
    return f'<a href="{esc(url)}">{esc(label)}</a>'


def links(obj):
    return '　'.join(external(k, v) for k, v in obj.get('links', {}).items())


def prose(raw):
    return esc(raw).replace('\n', '<br/>')


def lang_attr(code):
    require(re.fullmatch(r'[a-zA-Z]{2,8}(-[a-zA-Z0-9]+)*', code), '无效语言 '+code)
    return f'lang="{code}" xml:lang="{code}"'


def page(title, body, lang='zh-Hans'):
    return ('<?xml version="1.0" encoding="UTF-8"?>'
            '<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" '
            f'{lang_attr(lang)}><head><title>{esc(title)}</title>'
            '<link rel="stylesheet" type="text/css" href="style.css"/></head>'
            f'<body>{body}</body></html>')


def translations(block):
    start = 0
    text = block['text']
    items = block.get('tr', [])
    require(items, '缺少整段译文')
    for index, item in enumerate(items):
        require(item.get('zh','').strip(), '译文为空')
        if index == len(items)-1:
            require(not item.get('end'), '最后一条译文应一直译到段末，省略 end')
            end = len(text)
        else:
            marker = item.get('end', '')
            require(marker and text.count(marker, start) == 1, '译文断点缺失或不唯一 '+marker)
            end = text.index(marker, start)+len(marker)
        require(text[start:end].strip(), '原文分段为空')
        yield end, item['zh']
        start = end


def render_block(b, chapter, ci, block, bi, footnotes, zh):
    t2 = b['template']=='T02'
    source = block['text']
    require(source.strip(), '空正文')
    pid = f'p{bi}'
    number = str(block.get('num',''))
    heading = block.get('heading', '')
    lang = block.get('lang', b['lang'])
    body = f'<h2>{esc(heading)}</h2>' if heading else ''
    events, tools = [], []

    def reference(note, label, style):
        key = f'{pid}-{len(footnotes)+1}'
        tag, value = note['kind'], note['body']
        require(value.strip(), '注释为空')
        where = chapter['title'] + (' · '+number if number else '')
        if not t2:
            where += '　'+label
        info = (f'<p class="tag">{esc(tag)}　{esc(where)}</p>' if not t2
                else f'<p class="tag">{esc(tag)}</p>')
        credit = links(note)
        if credit:
            credit = '<p class="links">'+credit+'</p>'
        back = '返回原段' if t2 else '返回原句'
        footnotes.append(
            f'<aside epub:type="footnote" id="n{key}" {lang_attr("zh-Hans")}>{info}'
            f'<p class="note-text" dir="auto">{prose(value)}</p>{credit}'
            f'<p class="back"><a href="#r{key}">{back}</a></p></aside>')
        attrs = lang_attr("zh-Hans") if style in ('tr','tool') else ''
        return (f'<a epub:type="noteref" id="r{key}" href="#n{key}" '
                f'class="{style}" {attrs}>{esc(label)}</a>')

    for note in block.get('notes', []):
        tag = note['kind']
        valid = ('词','句','注','评','原注') if t2 else ('古文','译法','异文','读解','原注')
        require(tag in valid, '无效注释类别 '+tag)
        anchor = note.get('anchor','')
        if t2 and tag != '词':
            require(not anchor, '段尾注无需 anchor')
            tools.append(note)
            continue
        require(anchor.strip(), '缺少词句定位')
        pattern = re.escape(anchor)
        # Latin words such as "wit" must not capture the start of "with".
        if t2 and not re.match(r'^(zh|ja|th|lo|km|my)(-|$)', lang, re.I):
            if re.match(r'\w',anchor[0]):
                pattern = r'(?<!\w)' + pattern
            if re.match(r'\w',anchor[-1]):
                pattern += r'(?!\w)'
        hits = list(re.finditer(pattern, source))
        rank = note.get('occurrence', 1)
        require(isinstance(rank,int) and 1 <= rank <= len(hits), '找不到指定词句 '+anchor)
        events.append((*hits[rank-1].span(),note))
    if t2:
        if heading:
            zh.append(f'<h2>{esc(block.get("zh_heading",heading))}</h2>')
        for i,(end, value) in enumerate(translations(block)):
            events.append((end, end, dict(kind='译',body=value)))
            back = '' if i else f'<a class="back" href="c{ci}.xhtml#{pid}">◇</a> '
            zh.append(f'<p class="cn">{back}{prose(value)}</p>')
    else:
        require('tr' not in block, 'T01 正文应直接写中文')
    cursor = 0
    pieces = []
    for start,end,note in sorted(events,key=lambda e:e[:2]):
        require(start>=cursor, '词注重叠或跨越译文断点')
        raw = source[cursor:start]
        if start<end:
            pieces.append(prose(raw))
            pieces.append(reference(note,source[start:end],'word' if t2 else 'noted'))
        else:
            button = reference(note,'〔译〕','tr')
            last = re.search(r'\S{1,22}$',raw)
            if last and re.search(r'\w',last[0]) and (not last.start() or raw[last.start()-1].isspace()):
                pieces.extend([prose(raw[:last.start()]),'<span class="join">'+prose(last[0])+button+'</span>'])
            elif pieces and re.fullmatch(r'[^\w\s]{0,4}',raw) and pieces[-1].startswith('<a '):
                pieces[-1] = '<span class="join">'+pieces[-1]+prose(raw)+button+'</span>'
            else:
                pieces.append(prose(raw)+button)
        cursor=end
    pieces.append(prose(source[cursor:]))
    cls = ('poem' if block.get('poem') else 'prose') if t2 else 'verse'
    prefix = f'<span class="num">{esc(number)}</span>' if number else ''
    body += f'<p id="{pid}" class="{cls}" {lang_attr(lang)}>{prefix}{"".join(pieces)}</p>'
    if tools:
        body += '<p class="tools">'+' '.join(reference(n,'〔'+n['kind']+'〕','tool') for n in tools)+'</p>'
    return body


def render(b, images=None):
    for key in ('title','author','source','rights','lang','template'):
        require(b.get(key,'').strip(), '缺少 '+key)
    require(b['template'] in ('T01','T02') and b['chapters'], '模板或章节为空')
    t2 = b['template']=='T02'
    require(b.get('translator','').strip(), '请注明翻译者或译文归属')
    docs, toc, zh = {}, [], []
    title = esc(b['title'])
    author = esc(b['author'])
    translator = esc(b['translator'])
    subtitle = esc(b.get('subtitle',''))
    cover = (f'<section epub:type="titlepage" class="{"title" if t2 else "cover"}">'
             f'<p>{author}</p><hr class="rule"/><h1>{title}</h1>'
             f'<p class="subtitle">{subtitle}</p><p>{translator} 译</p>'
             '<hr class="rule"/><p><a href="c1.xhtml">开始阅读</a>　'
             '<a href="guide.xhtml">版本说明</a>　<a href="nav.xhtml">目录</a></p></section>')
    if images:
        alt=esc(b.get('cover',{}).get('alt',b['title']+' · 封面'))
        docs['cover']=page('封面',f'<section epub:type="cover" class="jacket"><img src="{images["cover"]}" alt="{alt}"/></section>')
    docs['title']=page(b['title'],cover)
    default = ('轻点下划线词语查词。每个〔译〕对应从上一处标记后或段首到这里的文字。文末可连读中文全译，再看读后评。'
               if t2 else '轻点带细下划线的中文查看随注，点“返回原句”可回到阅读处。')
    guide = '<h1>阅读与版本说明</h1>'+''.join('<p>'+prose(s)+'</p>' for s in b.get('guide',[]) or [default])
    if b.get('production_note'):
        guide+='<p>'+prose(b['production_note'])+'</p>'
    src = b['source']
    credit = external('底本',src) if src.startswith(('https://','http://')) else esc(src)
    guide += f'<p>{credit}　{translator} 译</p><p>{prose(b["rights"])}</p><p class="links">{links(b)}</p>'
    if images and b.get('cover'):
        guide+='<p class="source">封面　'+esc(b['cover']['credit'])+'</p>'
    docs['guide']=page('阅读与版本说明',guide)
    toc.append(('', 'guide','阅读与版本说明'))
    docs['nav']=''
    for ci,chapter in enumerate(b['chapters'],1):
        part, name = chapter.get('part',''), chapter['title']
        require(name.strip() and chapter['blocks'],f'第{ci}章为空')
        key=f'c{ci}'
        toc.append((part,key,name))
        body = f'<p class="part">{esc(part)}</p>' if part else ''
        heading = chapter.get('heading',name)
        body += f'<h1>{esc(heading)}</h1>' if heading else '<hr/>'
        if t2 and chapter.get('zh_title'):
            zh.append('<h2>'+esc(chapter['zh_title'])+'</h2>')
        footnotes=[]
        for bi,block in enumerate(chapter['blocks'],1):
            try:
                body += render_block(b,chapter,ci,block,bi,footnotes,zh)
                if images and (ci,bi) in images:
                    art=block['image']
                    caption='　'.join(filter(None,[art.get('caption'),art['credit']]))
                    body += (f'<figure><img src="{images[ci,bi]}" alt="{esc(art["alt"])}"/>'
                             f'<figcaption>{esc(caption)}</figcaption></figure>')
            except (ValueError,KeyError,TypeError) as exc:
                raise ValueError(f'{name} 第{bi}段 {exc}') from exc
        if chapter.get('source'):
            body += f'<p class="source">{translator} 译 · {external("本章出处",chapter["source"])}</p>'
        docs[key]=page(name,body+''.join(footnotes),b['lang'])
    if t2:
        if b.get('zh_end'):
            zh.append('<p>'+prose(b['zh_end'])+'</p>')
        docs['zh']=page('中文连读','<h1>中文连读</h1>'+''.join(zh))
        require(any(s.strip() and not s.startswith('## ') for s in b.get('essay',[])), '缺少独立读后评')
        name=b.get('essay_title','读后评')
        body='<h1>'+esc(name)+'</h1><p class="back">读后评　·　涉及结局</p>'
        for s in b['essay']:
            body += '<h2>'+esc(s[3:])+'</h2>' if s.startswith('## ') else '<p>'+prose(s)+'</p>'
        for label,(ci,bi) in b.get('revisit',{}).items():
            body+=f'<p><a href="c{int(ci)}.xhtml#p{int(bi)}">{esc(label)}</a></p>'
        docs['essay']=page(name,body)
        toc.extend([('','zh','中文连读'),('','essay','读后评')])
    nav='<nav epub:type="toc" id="toc"><h1>目录</h1><ol>'
    for part, group in groupby(toc,lambda v:v[0]):
        group=list(group)
        if part:
            nav+=f'<li><a href="{group[0][1]}.xhtml">{esc(part)}</a><ol>'
        nav+=''.join(f'<li><a href="{key}.xhtml">{esc(name)}</a></li>' for _,key,name in group)
        if part:
            nav+='</ol></li>'
    docs['nav']=page('目录',nav+'</ol></nav>')
    return docs,toc
