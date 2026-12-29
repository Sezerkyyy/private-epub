"""Per-work Windows controls. Resume uses the pipeline's input-keyed cache."""
from contextlib import contextmanager
import os,sys,time,subprocess
from pathlib import Path
from workflow import save, fingerprint

def launch_id(args):
    return fingerprint([str(Path.cwd()),str(Path(__file__).resolve()),list(args)])

def lock(path):
    import msvcrt
    f=path.open('a+b')
    try:
        f.seek(0)
        msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
    except OSError:
        f.close()
        return None
    return f

def busy(path):
    f=lock(path)
    if f is None:return True
    f.close()
    return False

def show(work,title,legacy=False,reveal=False):
    folder=Path(work).resolve()
    if busy(folder/'panel.lock'):
        if reveal:(folder/'panel.show').touch()
        return
    exe=Path(sys.executable).with_name('pythonw.exe')
    subprocess.Popen([str(exe),'-B','-X','utf8',str(Path(__file__).with_name('monitor.py')),
                      str(folder),title,'custom' if legacy else 'standard',*([] if legacy else sys.argv[1:])],
                     creationflags=subprocess.CREATE_NO_WINDOW,stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)

@contextmanager
def control(work,title,total):
    if sys.platform!='win32':
        yield None
        return
    folder=Path(work).resolve()
    ctl=folder.with_name(folder.name+'.control')
    ctl.mkdir(parents=True,exist_ok=True)
    handle=lock(ctl/'worker.lock')
    if handle is None:raise RuntimeError('此工作目录已经有翻译任务')
    progress=ctl/'progress.json'
    pause=ctl/'暂停.txt'
    data=dict(pid=os.getpid(),total=total,done=0,review=0,failed=0,current='',
              launch=launch_id(sys.argv[1:]))
    def update(state):
        data.update(state=state,updated=time.strftime('%Y-%m-%d %H:%M:%S'))
        save(progress,data)
    def checkpoint(record,state,ref):
        data.update(done=record['completed'],review=len(record['warnings']),current=ref)
        update(state)
        if pause.exists():raise InterruptedError('已暂停，可从缓存续译')
    try:
        pause.unlink(missing_ok=True)
        update('loading')
        try:
            if os.getenv('PRIVATE_EPUB_NO_PANEL')!='1':show(ctl,title)
        except OSError as e:print('悬浮窗启动失败',type(e).__name__,file=sys.stderr)
        yield checkpoint
        data.update(done=total,current='')
        update('draft complete')
    except InterruptedError:
        update('paused')
        raise
    except BaseException:
        data['failed']=1
        update('failed')
        raise
    finally:handle.close()
