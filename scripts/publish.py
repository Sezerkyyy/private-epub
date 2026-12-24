"""Prepare UTF-8 drafts, build EPUB 3 and verify against manuscript data."""
from argparse import ArgumentParser
from pathlib import Path
from collections import Counter
from datetime import datetime, timezone
from io import BytesIO
from xml.etree import ElementTree as ET
from zipfile import ZipFile, ZIP_DEFLATED, ZIP_STORED
from html import escape as esc
import uuid
import json
import re
import sys

from render import render, require
from art import read_art

ASSETS=Path(__file__).resolve().parents[1]/'assets'
EPUB_TYPE='{http://www.idpf.org/2007/ops}type'


def package(b, base=Path('.')):
    media,images=read_art(b,base)
    docs,toc=render(b,images)
    uid='urn:uuid:'+str(uuid.uuid4())
    modified=datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    fields=[('identifier',uid),('title',b['title']),('creator',b['author']),
            ('contributor',b['translator']),('source',b['source']),('rights',b['rights'])]
    fields += [('language',s) for s in dict.fromkeys([b['lang'],'zh-Hans'])]
    meta=''
    for name,value in fields:
        attr=' id="uid"' if name=='identifier' else ''
        meta+=f'<dc:{name}{attr}>{esc(value)}</dc:{name}>'
    manifest=spine=''
    files={'mimetype':'application/epub+zip',
           'META-INF/container.xml':'<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container" version="1.0"><rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles></container>',
           'OEBPS/style.css':(ASSETS/(b['template']+'.css')).read_text(encoding='utf8')}
    for idx,(name,(mime,content)) in enumerate(media.items()):
        files['OEBPS/'+name]=content
        attr=' properties="cover-image"' if name==images['cover'] else ''
        manifest+=f'<item id="art{idx}" href="{name}" media-type="{mime}"{attr}/>'
    meta+='<meta name="cover" content="art0"/>'
    files['OEBPS/style.css']+='\n.jacket,figure{margin:0;text-align:center;break-inside:avoid}.jacket img,figure img{max-width:100%;max-height:86vh;height:auto;width:auto}figure{margin:1.6em 0}figcaption,.source,.tag{font-size:.83em;opacity:.82}.links{overflow-wrap:anywhere}'
    for key,doc in docs.items():
        attr=' properties="nav"' if key=='nav' else ''
        manifest+=f'<item id="{key}" href="{key}.xhtml" media-type="application/xhtml+xml"{attr}/>'
        spine+=f'<itemref idref="{key}"/>'
        files['OEBPS/'+key+'.xhtml']=doc
    files['OEBPS/content.opf']=(
        '<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="uid">'
        f'<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">{meta}<meta property="dcterms:modified">{modified}</meta></metadata>'
        f'<manifest>{manifest}<item id="css" href="style.css" media-type="text/css"/>'
        f'<item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/></manifest><spine toc="ncx">{spine}</spine></package>')
    points=''.join(f'<navPoint id="item{i}" playOrder="{i}"><navLabel><text>{esc(name)}</text></navLabel>'
                   f'<content src="{key}.xhtml"/></navPoint>' for i,(_,key,name) in enumerate(toc,1))
    files['OEBPS/toc.ncx']=(
        '<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1">'
        f'<head><meta name="dtb:uid" content="{uid}"/><meta name="dtb:depth" content="1"/>'
        '<meta name="dtb:totalPageCount" content="0"/><meta name="dtb:maxPageNumber" content="0"/></head>'
        f'<docTitle><text>{esc(b["title"])}</text></docTitle><navMap>{points}</navMap></ncx>')
    data=BytesIO()
    with ZipFile(data,'w') as z:
        for name,value in files.items():
            z.writestr(name,value,ZIP_STORED if name=='mimetype' else ZIP_DEFLATED)
    return data.getvalue()


def verify(b, data, base=Path('.')):
    with ZipFile(BytesIO(data)) as z:
        names=z.namelist()
        # Old regression editions predate graphical covers.
        media,images=read_art(b,base) if 'OEBPS/cover.xhtml' in names else ({},None)
        expected,toc=render(b,images)
        require(not z.testzip() and len(set(names))==len(names),'ZIP 错误或同名条目')
        require(names[0]=='mimetype' and z.getinfo('mimetype').compress_type==0 and
                z.read('mimetype')==b'application/epub+zip','mimetype 错误')
        roots={f:ET.fromstring(z.read(f)) for f in names if f.endswith(('.opf','.ncx','.xml','.xhtml','.svg'))}
        ids={}
        for f,r in roots.items():
            keys=[el.get('id') for el in r.iter() if el.get('id')]
            require(len(keys)==len(set(keys)),f+' 有重复 ID')
            ids[f]=set(keys)
        for f,r in roots.items():
            for el in r.iter():
                href=el.get('href') or el.get('src') or el.get('full-path')
                if not href or href.startswith(('https://','http://')):
                    continue
                target,_,frag=href.partition('#')
                dest=(('OEBPS/' if f.startswith('OEBPS/') else '')+target) if target else f
                require(dest in names and (not frag or frag in ids[dest]),f+' 断链 '+href)
        opf=roots['OEBPS/content.opf']
        if images:
            covers=opf.findall('.//{*}item[@properties="cover-image"]')
            require(len(covers)==1 and covers[0].get('href')==images['cover'],'封面声明错误')
            for name,(mime,raw) in media.items():
                item=opf.find('.//{*}item[@href="'+name+'"]')
                require(item is not None and item.get('media-type')==mime and z.read('OEBPS/'+name)==raw,'图像不符 '+name)
            for r in roots.values():
                for img in r.findall('.//{*}img'):
                    require(img.get('alt','').strip() and img.get('src') in media,'图片缺少替代文本或未打包')
        manifest={e.get('id'):e.get('href') for e in opf.findall('.//{*}item')}
        order=[manifest[e.get('idref')] for e in opf.findall('.//{*}itemref')]
        require(order==[k+'.xhtml' for k in expected],'阅读顺序不符')
        require([e.get('href') for e in opf.findall('.//{*}item[@properties="nav"]')]==['nav.xhtml'],'缺少目录声明')
        require(opf.find('.//{*}title').text==b['title'],'书名不符')
        require([e.get('src') for e in roots['OEBPS/toc.ncx'].findall('.//{*}content')]==
                [k+'.xhtml' for _,k,_ in toc],'NCX 目录不符')
        for key,doc in expected.items():
            file='OEBPS/'+key+'.xhtml'
            require(z.read(file).decode()==doc,file+' 与书稿或模板不符')
    counts=Counter()
    nblocks=0
    full=[]
    for ci,c in enumerate(b['chapters'],1):
        root=roots[f'OEBPS/c{ci}.xhtml']
        refs=[e for e in root.iter() if e.get(EPUB_TYPE)=='noteref']
        fn={'#'+e.get('id'):e for e in root.findall('.//{*}aside')}
        require(len(refs)==len(fn) and set(fn)=={a.get('href') for a in refs}, '注释未一一对应')
        for a in refs:
            n=fn[a.get('href')]
            require(n.get(EPUB_TYPE)=='footnote' and n[-1][0].get('href')=='#'+a.get('id'),'返回位置错误')
        for br in root.findall('.//{*}br'):
            br.text='\n'
        ps=root.findall('.//{*}p[@id]')
        require(len(ps)==len(c['blocks']),'段数不符')
        for p,block in zip(ps,c['blocks']):
            nblocks+=1
            parts=[]
            for a in p.findall('.//{*}a[@class="tr"]'):
                note=fn[a.get('href')].find('{*}p[@class="note-text"]')
                parts.append(''.join(note.itertext()))
                a.text=''
            require(''.join(p.itertext())==str(block.get('num',''))+block['text'], f'原文不符 {ci} {p.get("id")}')
            require(parts==[item['zh'] for item in block.get('tr',[])],'译文不符')
            full.extend(parts)
            counts.update(n['kind'] for n in block.get('notes',[]))
            counts['译']+=len(parts)
    if b['template']=='T02':
        cn=roots['OEBPS/zh.xhtml']
        for tag in cn.iter():
            if tag.get('class')=='back':
                tag.text=''
                tag.tail=(tag.tail or '')[1:]
            if tag.tag.endswith('}br'):
                tag.text='\n'
        require([''.join(p.itertext()) for p in cn.findall('.//{*}p[@class="cn"]')]==full,'中文连读遗漏或顺序不符')
    print(b['template'],b['title'],len(b['chapters']),'章',nblocks,'段/节',dict(+counts),'校验通过')


def prepare(args):
    raw=args.input.read_text(encoding='utf-8-sig').replace('\r\n','\n').strip()
    b=dict(template=args.template,title=args.title,author=args.author,source=args.source,
           rights=args.rights,translator=args.translator,lang=args.lang or ('zh-Hans' if args.template=='T01' else 'en'),chapters=[])
    chapter=None
    for segment in re.split(r'(?m)(?=^# [^\n])',raw):
        if not segment.strip():
            continue
        if segment.startswith('# '):
            line,_,segment=segment.partition('\n')
            name=line[2:].strip()
        else:
            name=args.title
        chapter=dict(title=name,blocks=[])
        for txt in re.split(r'\n[ \t]*\n+',segment.strip()):
            if not txt.strip():
                continue
            x=dict(text=txt,notes=[])
            if args.template=='T02':
                x['tr']=[]
            chapter['blocks'].append(x)
        b['chapters'].append(chapter)
    require(b['chapters'],'原文为空')
    if args.template=='T02':
        b['essay']=[]
    return (json.dumps(b,ensure_ascii=False,indent=2)+'\n').encode()


def main():
    cmd=ArgumentParser(description=__doc__)
    sub=cmd.add_subparsers(dest='action',required=True)
    for name in ('prepare','build','verify'):
        p=sub.add_parser(name)
        p.add_argument('input',type=Path)
        p.add_argument('output',type=Path)
        if name=='prepare':
            p.add_argument('--template',choices=['T01','T02'],required=True)
            for opt in ('title','author','source','rights','translator','lang'):
                p.add_argument('--'+opt,default='')
    a=cmd.parse_args()
    if a.action=='prepare':
        require(a.output.suffix.lower()=='.json','草稿须为 JSON')
        data=prepare(a)
    else:
        require(a.output.suffix.lower()=='.epub','成书须为 EPUB')
        b=json.loads(a.input.read_text(encoding='utf-8-sig'))
        data=a.output.read_bytes() if a.action=='verify' else package(b,a.input.parent)
        verify(b,data,a.input.parent)
        if a.action=='verify':
            return
    a.output.parent.mkdir(parents=True,exist_ok=True)
    with a.output.open('xb') as file:
        file.write(data)
    print(a.output.resolve())


if __name__=='__main__':
    try:
        main()
    except (ValueError,KeyError,TypeError,OSError) as exc:
        sys.exit(f'未完成：{exc}')
