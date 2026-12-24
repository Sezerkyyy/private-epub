"""Loopback-only inference with actual prompt token accounting for llama.cpp."""
import json
import os
import platform
import re
import shutil
import socket
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

HOME=Path(os.environ.get("PRIVATE_EPUB_HOME", "D:/PrivateEPUB" if os.name=="nt" and Path("D:/PrivateEPUB").is_dir() else str(Path.home()/".private-epub")))
FLAGS=getattr(subprocess,'CREATE_NO_WINDOW',0)


def load(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def settings(path=None):
    file=Path(path) if path else HOME/'settings.json'
    cfg=load(file) if path or file.is_file() else {}
    cfg.setdefault('context',4096)
    cfg.setdefault('margin',128)
    cfg.setdefault('max_chunk',384)
    cfg.setdefault('provider','llama')
    if not 1024<=cfg['context'] or not 64<=cfg['margin']<cfg['context']//2 or cfg['max_chunk']<32:
        raise ValueError('invalid context / margin / max_chunk')
    return cfg


def inventory():
    fn='llama-server.exe' if os.name=='nt' else 'llama-server'
    binary=shutil.which('llama-server') or next((str(p) for p in HOME.glob('*/'+fn)),None)
    models=sorted((HOME/'models').glob('*.gguf'),key=lambda p:p.stat().st_size)
    devices=[]
    if binary:
        res=subprocess.run([binary,'--list-devices'],capture_output=True,timeout=25,creationflags=FLAGS)
        devices=[s.strip() for s in (res.stdout+res.stderr).decode(errors='replace').splitlines()
                 if re.match(r'^\s*[\w.]+: .+MiB',s)]
    ram=None
    if os.name=='nt':
        import ctypes
        data=(ctypes.c_ulonglong*8)()
        data[0]=64
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(data)):
            ram=data[2]
    elif hasattr(os,'sysconf'):
        try:
            ram=os.sysconf('SC_AVPHYS_PAGES')*os.sysconf('SC_PAGE_SIZE')
        except (OSError,ValueError):
            pass
    return dict(system=platform.platform(),cpu=os.cpu_count(),available_ram=ram,devices=devices,
                disk_free=shutil.disk_usage(HOME if HOME.exists() else Path.home()).free,
                server=binary,ollama=shutil.which('ollama'),
                models={str(p):p.stat().st_size for p in models})


class BudgetError(ValueError):
    pass


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        return None


class Engine:
    def __init__(self,cfg):
        self.cfg=cfg
        self.context=cfg['context']
        self.margin=cfg['margin']
        self.provider=cfg['provider']
        self.base=cfg.get('url','').rstrip('/')
        self.process=None
        self.model=cfg.get('model','')
        self.http=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect)
        self.stats={'calls':0,'input_tokens':0,'output_tokens':0,'peak_budget':0,
                    'token_accounting':'llama.cpp tokenizer' if self.provider=='llama' else 'estimated budget; server usage when available'}

    def request(self,path,obj=None,timeout=240):
        headers={'Content-Type':'application/json'}
        if self.cfg.get('key_env'):
            headers['Authorization']='Bearer '+os.environ[self.cfg['key_env']]
        req=urllib.request.Request(self.base+path,data=None if obj is None else json.dumps(obj,ensure_ascii=False).encode(),headers=headers)
        try:
            with self.http.open(req,timeout=timeout) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code in (400,413) and b'context' in e.read(4096).lower():
                raise BudgetError('server context overflow') from e
            raise

    def __enter__(self):
        if self.provider not in ('llama','ollama','openai'):
            raise ValueError('provider must be llama/ollama/openai')
        if self.base:
            url=urlsplit(self.base)
            local=url.hostname in ('127.0.0.1','::1','localhost')
            if url.scheme not in ('http','https') or url.username or url.password or url.query or url.fragment:
                raise ValueError('invalid inference URL')
            if not local and not (url.scheme=='https' and self.cfg.get('allow_remote') is True):
                raise ValueError('remote service disabled')
            if not self.model or self.model.endswith(('-cloud',':cloud')):
                raise ValueError('select a named local model or an explicit HTTPS provider')
            self.identity=[self.provider,self.base,self.model,self.cfg.get('revision','')]
            return self
        if self.provider!='llama':
            raise ValueError('missing service URL')
        info=inventory()
        binary=self.cfg.get('server') or info['server']
        if not binary or not (self.model or info['models']):
            raise ValueError('请先运行 doctor，提供本地 llama-server 和 GGUF 或指定现有服务')
        model=Path(self.model or next(iter(info['models']))).resolve()
        if not model.is_file() or model.suffix.lower()!='.gguf':
            raise ValueError('无效模型路径 '+str(model))
        self.model=model.name
        self.identity=[str(model),model.stat().st_size,model.stat().st_mtime_ns,str(binary)]
        with socket.socket() as sock:
            sock.bind(('127.0.0.1',0))
            port=sock.getsockname()[1]
        self.base=f'http://127.0.0.1:{port}'
        argv=[binary,'-m',str(model),'--host','127.0.0.1','--port',str(port),'-c',str(self.context),
              '-np','1','--no-ui','--no-context-shift','--reasoning','off','--jinja','--no-warmup']
        device=self.cfg.get('device','auto')
        if device=='auto':
            device=next((s.split(':')[0] for s in info['devices'] if 'NVIDIA' in s),'')
        if device=='cpu':
            argv+=['-ngl','0','--device','none']
        elif device:
            argv+=['--device',device]
        self.process=subprocess.Popen(argv,creationflags=FLAGS,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        try:
            for _ in range(400):
                if self.process.poll() is not None:
                    raise RuntimeError('llama-server 未启动。检查版本、显存和 GGUF，或配置 device=cpu')
                try:
                    if self.request('/health',timeout=2).get('status')=='ok':
                        return self
                except OSError:
                    pass
                time.sleep(.25)
            raise TimeoutError('模型加载超时')
        except BaseException:
            self.close()
            raise

    def close(self):
        if self.process and self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=8)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()

    def __exit__(self,*args):
        self.close()

    def tokens(self,text):
        if self.provider=='llama':
            return len(self.request('/tokenize',dict(content=text,add_special=False,parse_special=False))['tokens'])
        return len(text.encode('utf8'))

    def prompt(self,text):
        messages=[{'role':'user','content':text}]
        if self.provider=='llama':
            formatted=self.request('/apply-template',dict(messages=messages,chat_template_kwargs={'enable_thinking':False}))['prompt']
            ids=self.request('/tokenize',dict(content=formatted,parse_special=True,add_special=True))['tokens']
            return ids,len(ids)
        # Non-native backends may not expose a tokenizer. Reserve template overhead.
        return messages,len(text.encode('utf8'))+self.cfg.get('template_reserve',192)

    def generate(self,text,limit,structured=False):
        prompt,count=self.prompt(text)
        budget=count+limit+self.margin
        if budget>self.context:
            raise BudgetError(f'{count}+{limit}+{self.margin}>{self.context}')
        s=self.stats
        s['peak_budget']=max(s['peak_budget'],budget)
        s['calls']+=1
        if self.provider=='llama':
            params=dict(prompt=prompt,n_predict=limit,temperature=.15,seed=42,cache_prompt=True,
                        repeat_penalty=1.06,stream=False)
            if structured:
                params['json_schema']={'type':'object'}
            resp=self.request('/completion',params)
            answer=resp['content']
            truncated=resp.get('truncated') or resp.get('stop_type')=='limit' or resp.get('stopped_limit')
            generated=resp.get('tokens_predicted',0)
        elif self.provider=='ollama':
            params=dict(messages=prompt,model=self.model,stream=False,options=dict(num_ctx=self.context,num_predict=limit,temperature=.15))
            if structured:
                params['format']='json'
            if 'think' in self.cfg:
                params['think']=self.cfg['think']
            resp=self.request('/api/chat',params)
            answer=resp['message']['content']
            generated=resp.get('eval_count',0)
            count=resp.get('prompt_eval_count',count)
            truncated=resp.get('done_reason')=='length' or count+limit>self.context
        else:
            params=dict(model=self.model,messages=prompt,max_tokens=limit,temperature=.15)
            if structured:
                params['response_format']={'type':'json_object'}
            resp=self.request('/chat/completions',params)
            choice=resp['choices'][0]
            answer=choice['message']['content']
            generated=resp.get('usage',{}).get('completion_tokens',0)
            count=resp.get('usage',{}).get('prompt_tokens',count)
            truncated=choice['finish_reason']=='length' or count+limit>self.context
        s['input_tokens']+=count
        s['output_tokens']+=generated
        if truncated or generated>=limit:
            raise BudgetError('模型输出被截断')
        answer=re.sub(r'(?s)^.*?</think>','',answer).strip()
        if not answer or '<think>' in answer:
            raise ValueError('模型未返回有效内容')
        return json.loads(answer) if structured else answer
