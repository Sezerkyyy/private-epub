"""Offline contract tests. No model, network or personal manuscripts required."""
import base64
import sys
import unittest
from copy import deepcopy
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'agent'))
from book import assemble, prepare_work, publish, search, write_new
from engine import BudgetError, Engine, load
from workflow import Job, fingerprint, save, reading, locate

TEXT='The bell rang. Nobody moved. The last lamp went out.'
ID='C001P00001'


def draft(template='T02'):
    return dict(template=template,title='灯 & 船',author='甲',translator='',source='自拟',
                rights='测试',lang='en',chapters=[dict(title='渡口',blocks=[dict(text=TEXT)])])


class Fake:
    context=2048
    identity='fixture'
    model='test'
    cfg={'max_chunk':64,'reading_chars':21,'analysis':True}

    def __init__(self):
        self.stats={'calls':0}

    def tokens(self,text):
        return len(text)

    def generate(self,prompt,limit,structured=False):
        self.stats['calls']+=1
        if '读后评' in prompt:
            return '「bell」点出声音，而回应它的是沉默。'
        if structured and 'notes' in prompt:
            if '中文正文' in prompt or '中文译文' in prompt:
                return {'notes':[dict(kind='读解',anchor='钟声',body='声响。',source='bell')]}
            return {'notes':[dict(kind='词',anchor='bell',body='钟。'),
                             dict(kind='词',anchor='missing',body='无效')]}
        if structured:
            return {'summary':'钟响。','events':'钟响'}
        if limit>100:
            raise BudgetError('short context')
        return '钟声响起。'


class Pipeline(unittest.TestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)

    def test_local(self):
        for t in ('T01','T02'):
            src=draft(t)
            root=self.root/t
            Job(src,root,Fake(),'local').execute()
            b=assemble(src,root)
            block=b['chapters'][0]['blocks'][0]
            self.assertEqual(block['notes'][0]['anchor'],'钟声' if t=='T01' else 'bell')
            self.assertEqual(b['lang'],'zh-Hans' if t=='T01' else 'en')
            package=publish.package(b)
            publish.verify(b,package)
            with ZipFile(BytesIO(package)) as z:
                self.assertIn('OEBPS/images/cover.svg',z.namelist())
                if t=='T02':
                    self.assertEqual(z.read('OEBPS/c1.xhtml').decode().count('〔译〕'),len(block['tr']))
                    self.assertEqual(TEXT,block['text'])
                else:
                    self.assertNotIn('tr',block)
                    self.assertIn('bell',block['notes'][0]['body'])

    def test_hybrid_and_cache(self):
        src=draft()
        job=Job(src,self.root,Fake(),'hybrid')
        job.execute()
        stats=load(self.root/'report.json')
        self.assertGreater(stats['model_parts'],stats['translation_sections'])
        fresh=Fake()
        Job(src,self.root,fresh,'hybrid').execute()
        self.assertEqual(fresh.stats['calls'],0)
        patch=dict(source_id=fingerprint(src),notes={ID:[dict(kind='词',anchor='lamp',body='灯。')]},essay=['独立评论。'])
        b=assemble(src,self.root,patch)
        publish.verify(b,publish.package(b))
        self.assertEqual(search(self.root,'bell','original',1)[0]['id'],ID)
        self.assertEqual(search(self.root,'钟声','translation',1)[0]['id'],ID)
        with self.assertRaises(ValueError):
            assemble(src,self.root,dict(patch,source_id='wrong'))
        changed=dict(src,title='别的书')
        with self.assertRaises(ValueError):
            prepare_work(changed,self.root)
        with self.assertRaises(ValueError):
            assemble(changed,self.root)
        path=self.root/'translation'/(ID+'.json')
        save(path,{'tr':[]})
        with self.assertRaises(ValueError):
            assemble(src,self.root,patch)

    def test_error_and_resume(self):
        src=draft()
        with self.assertRaises(ValueError):
            Job(src,self.root,Fake(),'hybrid').execute({ID:[]})
        self.assertEqual(load(self.root/'manifest.json')['status'],'failed')
        with self.assertRaises(ValueError):
            assemble(src,self.root)
        n=len(list(reading(TEXT,21)))
        prepare_work(src,self.root)
        Job(src,self.root,Fake(),'hybrid').execute({ID:['已核。']*n})
        b=assemble(src,self.root,dict(source_id=fingerprint(src),essay=['短评']))
        self.assertEqual([r['zh'] for r in b['chapters'][0]['blocks'][0]['tr']],['已核。']*n)
        with self.assertRaises(FileExistsError):
            write_new(self.root/'manifest.json',b'')

    def test_art(self):
        b=draft('T01')
        b.update(translator='乙',lang='zh-Hans')
        png=base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=')
        (self.root/'a.png').write_bytes(png)
        b['cover']=dict(file='a.png',alt='灯',credit='测试')
        b['chapters'][0]['blocks'][0]['image']=dict(b['cover'],caption='岸边')
        data=publish.package(b,self.root)
        publish.verify(b,data,self.root)
        with ZipFile(BytesIO(data)) as z:
            self.assertEqual(z.read('OEBPS/images/plate-1-1.png'),png)
        for item in (dict(alt=''),dict(credit=''),dict(file='../outside.png')):
            bad=deepcopy(b)
            bad['cover'].update(item)
            with self.assertRaises(ValueError):
                publish.package(bad,self.root)

    def test_guardrails(self):
        e=Engine(dict(provider='openai',url='https://example.invalid/v1',model='example',context=1024,margin=128))
        with self.assertRaises(ValueError):
            with e:
                pass
        with self.assertRaises(BudgetError):
            e.generate('文'*300,50)
        src=draft('T01')
        src.update(translator='已有译本',lang='zh-Hans')
        src['chapters'][0]['blocks'][0]['text']='钟声响起。'
        Job(src,self.root,Fake(),'hybrid').execute()
        self.assertEqual(assemble(src,self.root)['chapters'][0]['blocks'][0]['text'],'钟声响起。')

    def test_anchor_alignment(self):
        self.assertEqual(locate(lambda *_:'钟声',TEXT,'钟声响起。','bell'),'钟声')
        with self.assertRaises(ValueError):
            locate(lambda *_:'凭空编造',TEXT,'钟声响起。','bell')
        with self.assertRaises(ValueError):
            locate(lambda *_:'钟声',TEXT,'钟声响起。','absent')

    def test_tampered_package(self):
        b=draft('T01')
        b.update(translator='乙',lang='zh-Hans')
        data=publish.package(b)
        for entry in ('OEBPS/images/cover.svg','OEBPS/content.opf','OEBPS/c1.xhtml'):
            changed=BytesIO()
            with ZipFile(BytesIO(data)) as src, ZipFile(changed,'w') as target:
                for name in src.namelist():
                    value=src.read(name)
                    if name==entry:
                        value=value.replace(b'cover-image',b'wrong') if name.endswith('.opf') else value+b' '
                    target.writestr(name,value)
            with self.assertRaises(ValueError):
                publish.verify(b,changed.getvalue())


if __name__=='__main__':
    unittest.main()

