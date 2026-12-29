"""Run from the skill directory with python -B -X utf8 agent/book.py --help."""
import argparse
import json
import re
import sys
import time
from copy import deepcopy
from pathlib import Path

from engine import Engine, HOME, inventory, load, settings
from workflow import Job, canonical, fingerprint, source_rows, suspicious, locate

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import publish
from render import require, translations


def display(obj):
    print(json.dumps(obj,ensure_ascii=False,indent=2),flush=True)


def prepare_work(book,root):
    require(root.resolve()!=HOME.resolve(),'请指定独立工作目录')
    if root.exists() and any(root.iterdir()):
        marker=root/'manifest.json'
        require(marker.is_file() and load(marker).get('source_id')==fingerprint(book),
                '目录非空或原稿已变更，请用新工作目录')


def assemble(book,root,patch=None):
    b=deepcopy(book)
    meta=load(root/'manifest.json')
    require(meta['status']=='complete' and meta['source_id']==fingerprint(b),'任务未完成或原稿已改变')
    if patch is not None:
        require(patch.get('source_id')==meta['source_id'],'批注与原稿版本不符')
    patch=patch or {}
    allowed={'source_id','notes','essay','essay_title','zh_end','revisit','guide','translator',
             'cover','cover_title','images','zh_titles'}
    require(not set(patch)-allowed,'未知补丁字段 '+str(set(patch)-allowed))
    t2=b['template']=='T02'
    rows=list(source_rows(b))
    ids={row[2] for row in rows}
    require(set(meta['blocks'])==ids and len(rows)==meta['completed']==meta['total'],'清单不完整')
    for key in ('notes','images'):
        require(set(patch.get(key,{}))<=ids,'补丁编号无效 '+key)
    require(set(patch.get('zh_titles',{}))<={str(i) for i in range(1,len(b['chapters'])+1)},'章号无效')
    for ci,bi,ref,block in rows:
        item=meta['blocks'][ref]
        src=load(root/'original'/(ref+'.json'))
        result=load(root/'translation'/(ref+'.json'))
        require((item['chapter'],item['index'])==(ci,bi) and src==canonical(block)
                and item['source_hash']==fingerprint(src) and item['result_hash']==fingerprint(result),
                ref+' 工作文件已变，重新运行 run')
        tr=result['tr']
        require(len(item['units'])==len(tr)>0 and (t2 or len(tr)==1),ref+' 对译条数异常')
        start=0
        for unit,(end,_) in zip(item['units'],translations(dict(text=block['text'],tr=tr))):
            require(unit['start']==start and unit['end']==end and all(n>0 for n in unit['parts'])
                    and sum(unit['parts'])==end-start,ref+' 切分位置不一致')
            start=end
        if t2:
            block['tr']=tr
        else:
            block.pop('tr',None)
            block['text']=tr[0]['zh']
            block['lang']='zh-Hans'
        if 'zh_heading' in result:
            block['zh_heading' if t2 else 'heading']=result['zh_heading']
        if ref in patch.get('images',{}):
            block['image']=patch['images'][ref]
        added=patch.get('notes',{}).get(ref,result.get('notes',[]))
        require(isinstance(added,list),ref+' 的批注应为数组')
        block.setdefault('notes',[]).extend(added)
    for ci,c in enumerate(b['chapters'],1):
        for key in ('title','heading','part'):
            val=meta.get('headings',{}).get(f'{ci}/{key}')
            if key=='title':
                val=patch.get('zh_titles',{}).get(str(ci),val)
            if val:
                c['zh_title' if t2 else key]=val
    if t2 and meta.get('essay_hash'):
        essay=load(root/'essay.json')
        require(fingerprint(essay)==meta['essay_hash'],'读后评已改变')
        b['essay']=essay
    if not t2:
        b['lang']='zh-Hans'
    if not b.get('translator') and (t2 or not book['lang'].startswith('zh')):
        b['translator']='机器翻译（'+Path(meta['model']).name+'）'
    for key in allowed-{'source_id','notes','images','zh_titles'}:
        if key in patch:
            b[key]=patch[key]
    if meta['mode']=='local':
        b['production_note']='本版由本地 Agent 自动处理，译注及解读可能有误。'
    return b


def write_new(path,data):
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open('xb') as f:
        f.write(data)
    print(path.resolve())


def search(root,term,area,limit):
    meta=load(root/'manifest.json')
    pattern=re.compile(re.escape(term),re.I)
    require(term.strip() and 0<limit<=100,'检索词为空或数量超限')
    hits=[]
    for ref in meta['blocks']:
        require(re.fullmatch(r'C\d+P\d+',ref),'编号异常')
        obj=load(root/area/(ref+'.json'))
        raw=obj['text'] if area=='original' else ''.join(x['zh'] for x in obj['tr'])
        m=pattern.search(raw)
        if m:
            hits.append(dict(id=ref,count=len(pattern.findall(raw)),snippet=raw[max(0,m.start()-75):m.end()+75]))
    return sorted(hits,key=lambda h:-h['count'])[:limit]


def probe(cfg):
    start=time.monotonic()
    with Engine(cfg) as e:
        loaded=time.monotonic()
        src='Everyone was aboard. Still we waited for a light.'
        zh=e.generate('将下列句子翻译成简体中文，只给译文。\n'+src,150)
        mid=time.monotonic()
        count=e.stats['output_tokens']
        obj=e.generate('只返回一个 JSON 对象，其中字段 word 的值是 light。',100,True)
        return dict(model=e.model,load_seconds=round(loaded-start,2),
            translation_seconds=round(mid-loaded,2),translation=zh,
            translation_tokens_per_second=round(count/max(.001,mid-loaded),1),
            flags=suspicious(src,zh),json_ok=isinstance(obj,dict) and obj.get('word')=='light',**e.stats)


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    sub=cli.add_subparsers(dest='action',required=True)
    sub.add_parser('doctor')
    for op in ['probe','run','assemble','search','read','align']:
        p=sub.add_parser(op)
        if op in ('run','assemble'):
            p.add_argument('draft',type=Path)
        if op!='probe':
            p.add_argument('work',type=Path)
        if op in ('run','probe','align'):
            p.add_argument('--config',type=Path)
            p.add_argument('--model')
        if op=='probe':
            p.add_argument('--all',action='store_true')
        elif op=='align':
            p.add_argument('patch',type=Path)
            p.add_argument('out',type=Path)
        elif op=='run':
            p.add_argument('--reference',type=Path)
            p.add_argument('--review',action='store_true')
            p.add_argument('--auto-terms',action='store_true')
            p.add_argument('--mode',choices=['hybrid','local'],default='hybrid')
            p.add_argument('--terms',type=Path)
            p.add_argument('--overrides',type=Path)
        elif op=='assemble':
            p.add_argument('out',type=Path)
            p.add_argument('--patch',type=Path)
            p.add_argument('--epub',type=Path)
        elif op=='read':
            p.add_argument('--chapter',type=int)
            p.add_argument('--start',type=int,default=1)
            p.add_argument('--count',type=int,default=30)
        else:
            p.add_argument('term')
            p.add_argument('--area',choices=['original','translation'],default='original')
            p.add_argument('--limit',type=int,default=6)
    a=cli.parse_args()
    if a.action=='doctor':
        display(dict(home=str(HOME),**inventory()))
    elif a.action=='search':
        display(search(a.work,a.term,a.area,a.limit))
    elif a.action=='read':
        meta=load(a.work/'manifest.json')
        print('source_id',meta['source_id'])
        rows=[(ref,item) for ref,item in meta['blocks'].items()
              if a.chapter is None or item['chapter']==a.chapter]
        require(1<=a.start<=len(rows) and a.count>0,'编号超出范围')
        for ref,item in rows[a.start-1:a.start-1+a.count]:
            require(re.fullmatch(r'C\d+P\d+',ref),'编号异常')
            row=load(a.work/'original'/(ref+'.json'))
            require(fingerprint(row)==item['source_hash'],'原文已改变')
            print(ref,' '.join(str(row[k]) for k in ('heading','num','text') if k in row))
    elif a.action=='assemble':
        require(a.out.suffix.lower()=='.json' and not a.out.exists(),'请使用新 JSON 文件名')
        if a.epub:
            require(a.epub.suffix.lower()=='.epub' and not a.epub.exists(),'请使用新 EPUB 文件名')
        b=assemble(load(a.draft),a.work,load(a.patch) if a.patch else None)
        data=publish.package(b,a.out.parent)
        publish.verify(b,data,a.out.parent)
        write_new(a.out,(json.dumps(b,ensure_ascii=False,indent=2)+'\n').encode())
        if a.epub:
            write_new(a.epub,data)
    else:
        cfg=settings(a.config)
        if a.model:
            cfg['model']=a.model
        if a.action=='align':
            meta=load(a.work/'manifest.json')
            patch=load(a.patch)
            require(meta['status']=='complete' and meta['source_id']==patch['source_id'],'批注版本不符')
            require(not a.out.exists() and a.out.suffix.lower()=='.json','请使用新 JSON 文件名')
            with Engine(cfg) as e:
                for ref,notes in patch['notes'].items():
                    require(re.fullmatch(r'C\d+P\d+',ref) and ref in meta['blocks'],'段号异常')
                    src=load(a.work/'original'/(ref+'.json'))
                    result=load(a.work/'translation'/(ref+'.json'))
                    item=meta['blocks'][ref]
                    require(fingerprint(src)==item['source_hash'] and fingerprint(result)==item['result_hash'],'工作文件已变')
                    for note in notes:
                        if 'source_anchor' in note:
                            raw=note.pop('source_anchor')
                            note['anchor']=locate(e.generate,src['text'],result['tr'][0]['zh'],raw)
                            if result['tr'][0]['zh'].count(note['anchor'])>1 and 'occurrence' not in note:
                                raise ValueError(ref+' 译词重复，需指定 occurrence')
            write_new(a.out,(json.dumps(patch,ensure_ascii=False,indent=2)+'\n').encode())
            return
        if a.action=='probe':
            if not a.all:
                display(probe(cfg))
                return
            require(cfg['provider']=='llama' and not cfg.get('url'),'--all 仅扫描本机 GGUF')
            models=inventory()['models']
            require(models,'本机模型目录为空')
            failed=[]
            for model in models:
                try:
                    display(probe(dict(cfg,model=model)))
                except (RuntimeError,ValueError,OSError,KeyError,TypeError) as err:
                    failed.append((model,str(err)))
            require(not failed,str(failed))
            return
        book=load(a.draft)
        if a.mode=='local':
            cfg['allow_remote']=False
        prepare_work(book,a.work)
        terms=load(a.terms) if a.terms else {}
        require(isinstance(terms,dict) and all(isinstance(s,str) and s.strip()
                for pair in terms.items() for s in pair),'术语表应为非空词到非空译名的映射')
        aids=load(a.reference) if a.reference else None
        if a.reference:
            require(aids.get('source_id')==fingerprint(book)
                    and set(aids['blocks'])=={r[2] for r in source_rows(book)},'参照文件与书稿不匹配')
        from task_control import control
        with control(a.work,book['title'],sum(1 for _ in source_rows(book))) as checkpoint:
            with Engine(cfg) as e:
                job=Job(book,a.work,e,a.mode,terms)
                job.aids=aids
                job.auto_terms=a.auto_terms
                job.review=a.review
                job.checkpoint=checkpoint
                job.execute(load(a.overrides) if a.overrides else None)
        display({k:v for k,v in load(a.work/'report.json').items() if k!='warnings'})
        print('warnings',len(job.record['warnings']),a.work.resolve()/'report.json')


if __name__=='__main__':
    try:
        main()
    except InterruptedError:
        print('任务已中断，请查阅进度记录。')
        sys.exit(130)
    except (RuntimeError,ValueError,KeyError,TypeError,OSError) as err:
        sys.exit('未完成 '+str(err))
