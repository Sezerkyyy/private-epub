"""Small Shell_NotifyIcon adapter for the Tk event loop."""
import ctypes as c
from ctypes import wintypes as w
import io,time
try:
    from PIL import Image,ImageDraw
except ImportError:
    Image=None

user,shell,ctl=c.windll.user32,c.windll.shell32,c.windll.comctl32
ptr=c.c_size_t
result=c.c_ssize_t
callback=c.WINFUNCTYPE(result,w.HWND,w.UINT,ptr,result,ptr,ptr)
class IconData(c.Structure):
    _fields_=[('size',w.DWORD),('hwnd',w.HWND),('id',w.UINT),('flags',w.UINT),
              ('message',w.UINT),('icon',w.HICON),('tip',w.WCHAR*128),
              ('state',w.DWORD),('mask',w.DWORD),('info',w.WCHAR*256),
              ('version',w.UINT),('title',w.WCHAR*64),('infoflags',w.DWORD),
              ('guid',c.c_byte*16),('balloon',w.HICON)]
def bind(fn,rest,*args):
    fn.restype=rest
    fn.argtypes=args
    return fn
notify=bind(shell.Shell_NotifyIconW,w.BOOL,w.DWORD,c.POINTER(IconData))
sub=bind(ctl.SetWindowSubclass,w.BOOL,w.HWND,callback,ptr,ptr)
unsub=bind(ctl.RemoveWindowSubclass,w.BOOL,w.HWND,callback,ptr)
default=bind(ctl.DefSubclassProc,result,w.HWND,w.UINT,ptr,result)
make=bind(user.CreateIconFromResourceEx,w.HICON,c.c_char_p,w.DWORD,w.BOOL,w.DWORD,c.c_int,c.c_int,w.UINT)
destroy=bind(user.DestroyIcon,w.BOOL,w.HICON)
foreground=bind(user.SetForegroundWindow,w.BOOL,w.HWND)
def icon():
    if Image is None:
        load=bind(user.LoadIconW,w.HICON,w.HINSTANCE,ptr)
        return bind(user.CopyIcon,w.HICON,w.HICON)(load(None,32512))
    image=Image.new('RGBA',(32,32))
    pen=ImageDraw.Draw(image)
    pen.ellipse((0,0,31,31),fill='#172b41')
    pen.arc((2,2,29,29),-90,180,fill='#60ebca',width=4)
    pen.polygon([(12,9),(23,16),(12,23)],fill='white')
    buf=io.BytesIO()
    image.save(buf,'PNG')
    b=buf.getvalue()
    return make(b,len(b),True,0x30000,32,32,0)
class Tray:
    def __init__(self,root,left,right):
        self.data=d=IconData()
        d.size=c.sizeof(d)
        d.hwnd=root.winfo_id()
        d.id,d.flags,d.message=1,7,0x8000+87
        d.icon=icon()
        d.tip='Private EPUB · 翻译进度'
        recreate=user.RegisterWindowMessageW('TaskbarCreated')
        def proc(hwnd,msg,wp,lp,uid,ref):
            if msg==d.message:
                if lp in (0x202,0x205):
                    foreground(hwnd)
                    root.after_idle(left if lp==0x202 else right)
                return 0
            if msg==recreate:
                self.ok=bool(notify(0,c.byref(d)))
            return default(hwnd,msg,wp,lp)
        self.proc=callback(proc)
        self.bound=sub(d.hwnd,self.proc,1,0)
        self.ok=bool(self.bound and d.icon and notify(0,c.byref(d)))
        self.retry=time.monotonic()+120
    def update(self,tip):
        if not self.ok and time.monotonic()<self.retry:return
        self.retry=time.monotonic()+120
        d=self.data
        if tip==d.tip and self.ok:return
        d.tip=tip[:120]
        self.ok=bool(self.bound and d.icon and (notify(1,c.byref(d)) or notify(0,c.byref(d))))
    def close(self):
        d=self.data
        if self.bound:
            notify(2,c.byref(d))
            unsub(d.hwnd,self.proc,1)
        if d.icon:destroy(d.icon)
