"""Opt-in GGUF download. No execution of remote repository code."""
import argparse
import concurrent.futures
import hashlib
import json
import re
import shutil
import time
import urllib.request
from pathlib import Path


def transfer(url, headers=None, limit=8*1024**2):
    request = urllib.request.Request(url, headers=headers or {})
    with urllib.request.urlopen(request, timeout=75) as response:
        return response.read(limit+1), response.headers.get("Content-Range", "")


def digest(path):
    with path.open('rb') as f:
        h = hashlib.sha256()
        for part in iter(lambda: f.read(1024**2), b''):
            h.update(part)
        return h.hexdigest()


def fetch(repo, name, root, workers=4):
    if not re.fullmatch(r'[\w.-]+/[\w.-]+',repo) or not re.fullmatch(r'[\w.-]+\.gguf',name,re.I):
        raise ValueError("Use owner/repo and a single GGUF filename")
    root.mkdir(parents=True,exist_ok=True)
    target = root/name
    for i in range(4):
        try:
            meta=json.loads(transfer(f'https://huggingface.co/api/models/{repo}?blobs=true')[0])
            break
        except OSError:
            if i==3:
                raise
            time.sleep(i+1)
    files={x['rfilename']:x for x in meta['siblings']}
    if name not in files:
        raise ValueError('Missing file. Available: '+str([n for n in files if n.endswith('.gguf')][:40]))
    size=files[name]['size']
    sha=files[name]['lfs']['sha256']
    rev=meta['sha']
    if not re.fullmatch('[a-f0-9]{64}',sha) or not re.fullmatch('[a-f0-9]{40}',rev):
        raise ValueError('Missing hash or revision')
    if target.exists():
        if digest(target)!=sha:
            raise FileExistsError(target)
        print('Already verified',target,flush=True)
        return
    parts=root/('.chunks-'+sha)
    parts.mkdir(exist_ok=True)
    step=16*1024**2
    print('Download',name,size,sha,flush=True)

    def get(lo):
        hi=min(lo+step,size)-1
        path=parts/f'{lo}.chunk'
        if path.is_file() and path.stat().st_size==hi-lo+1:
            return path
        for i in range(7):
            try:
                url=f'https://huggingface.co/{repo}/resolve/{rev}/{name}?download=true&part={lo}'
                buf,cr=transfer(url,{'Range':f'bytes={lo}-{hi}'},hi-lo+1)
                if len(buf)!=hi-lo+1 or (cr!=f'bytes {lo}-{hi}/{size}' and len(buf)!=size):
                    raise IOError(f'Invalid byte range {cr} {len(buf)}')
                path.write_bytes(buf)
                return path
            except OSError as ex:
                if i==6:
                    raise
                print('retry',lo,i,str(ex)[:80],flush=True)
                time.sleep(min(10,2**i))
    starts=range(0,size,step)
    with concurrent.futures.ThreadPoolExecutor(max_workers=min(workers,8)) as pool:
        for i,_ in enumerate(pool.map(get,starts),1):
            if i%5==0 or i==len(starts):
                print(name,i,'/',len(starts),flush=True)
    tmp=parts/'combined'
    with tmp.open('wb') as dst:
        for lo in starts:
            with (parts/f'{lo}.chunk').open('rb') as src:
                shutil.copyfileobj(src,dst)
    if digest(tmp)!=sha:
        raise IOError('SHA-256 mismatch; not installed')
    if target.exists():
        raise FileExistsError(target)
    tmp.rename(target)
    (root/(name+'.json')).write_text(json.dumps(dict(repo=repo,revision=rev,sha256=sha,bytes=size),indent=2),encoding='utf8')
    for lo in starts:
        (parts/f'{lo}.chunk').unlink()
    parts.rmdir()
    print('Verified',target,flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('repo')
    parser.add_argument('file')
    parser.add_argument('folder',type=Path)
    parser.add_argument('--workers',type=int,default=4)
    args=parser.parse_args()
    fetch(args.repo,args.file,args.folder,args.workers)
