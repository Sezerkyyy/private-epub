"""Create a numbered draft and separate reading aids from matching text exports."""
import argparse
import html
import json
import re
from pathlib import Path

from engine import load
from workflow import fingerprint


def text(value):
    if not isinstance(value, str):
        raise ValueError('节必须是字符串，空节用空字符串占位')
    return ' '.join(html.unescape(re.sub(r'<[^>]+>', ' ', value)).split())


def pair(book, primary, secondary):
    if not isinstance(primary, dict) or not isinstance(secondary, dict):
        raise ValueError('两份 text 都应按篇名分组')
    if book.get('chapters'):
        raise ValueError('元数据不应包含已有书稿正文')
    chapters = []
    refs = {}
    missing, extra = [], []
    for name in dict.fromkeys([*primary, *secondary]):
        left, right = primary.get(name, []), secondary.get(name, [])
        if not isinstance(left,list) or not isinstance(right,list):
            raise ValueError('篇下应为章数组')
        for n in range(max(len(left), len(right))):
            a = left[n] if n<len(left) else []
            b = right[n] if n<len(right) else []
            if not isinstance(a,list) or not isinstance(b,list):
                raise ValueError('章下应为节数组')
            blocks=[]
            for k in range(max(len(a),len(b))):
                h = text(a[k]) if k<len(a) else ''
                e = text(b[k]) if k<len(b) else ''
                address = [name,n+1,k+1]
                if not h:
                    if e:extra.append(address)
                    continue
                if not e:missing.append(address)
                blocks.append(dict(num=str(k+1),text=h))
                ref=f'C{len(chapters)+1:03}P{len(blocks):05}'
                refs[ref]=dict(address=address,reference=e)
            if blocks:
                chapters.append(dict(part=name.strip(),title=f'{name.strip()} · {n+1}',blocks=blocks))
    if not chapters:raise ValueError('原文为空')
    draft=dict(book,chapters=chapters)
    return draft,dict(source_id=fingerprint(draft),blocks=refs,missing=missing,extra=extra,
                      inputs=[fingerprint(primary),fingerprint(secondary)])


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    for key in ('metadata','primary','secondary','output'):
        ap.add_argument(key,type=Path)
    args=ap.parse_args()
    draft,refs=pair(load(args.metadata),load(args.primary)['text'],load(args.secondary)['text'])
    args.output.mkdir(parents=True,exist_ok=False)
    for name,data in [('draft',draft),('reference',refs)]:
        (args.output/(name+'.json')).write_text(json.dumps(data,ensure_ascii=False,indent=2),'utf8')
    print('原文章节',len(draft['chapters']),'原文段',len(refs['blocks']),
          '缺参照',len(refs['missing']),'仅参照',len(refs['extra']))


if __name__=='__main__':main()
