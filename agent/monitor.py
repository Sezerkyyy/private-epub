"""Windows per-book floating control. No manuscript access."""
from pathlib import Path
import json, time, os, sys, subprocess
import ctypes
import tkinter as tk
try:
    from PIL import ImageTk
    from panel_art import render
except ImportError:
    render=None

def enable_dpi():
    user=ctypes.windll.user32
    try:
        context=ctypes.c_void_p(-4)
        if not user.SetProcessDpiAwarenessContext(context):
            user.SetThreadDpiAwarenessContext(context)
    except AttributeError:
        user.SetProcessDPIAware()

from tkinter import messagebox
from task_control import busy,lock,launch_id
from tray_win import Tray

HERE=Path(__file__).resolve().parent
STALE=180
TAG='private-epub-panel'

class Task:
    def __init__(self,path,title,mode,*args):
        self.base=Path(path).resolve()
        self.title=title
        self.custom=mode=='custom'
        self.script=self.base/'run.py' if self.custom else HERE/'book.py'
        self.resume_on_open=self.custom and args==('--resume',)
        self.args=[] if self.custom else list(args)
        self.status=self.base/'progress.json'
        self.pause=self.base/'暂停.txt'
        self.guard=self.base/'worker.lock'
        self.signal=self.base/'panel.show'
        self.proc=None
    def read(self):
        p=json.loads(self.status.read_bytes())
        age=max(0,int(time.time()-self.status.stat().st_mtime))
        active=busy(self.guard)
        if self.proc and self.proc.poll() is None and not active:
            return p,'启动中',True
        if not active:
            if p['state']=='draft complete':s='已完成'
            elif self.pause.exists() or p['state']=='paused':s='已暂停'
            else:s='已停止'
        elif age>=STALE:s='长时未更新'
        elif self.pause.exists():s='暂停中'
        else:s={'loading':'加载中','headings':'标题','analysis':'整理中'}.get(p['state'],'翻译中')
        return p,s,active
    def request_pause(self):
        if busy(self.guard) and not self.pause.exists():
            with self.pause.open('x',encoding='utf8') as f:f.write(TAG)
    def check_launch(self):
        if not self.custom and self.read()[0].get('launch')!=launch_id(self.args):
            raise RuntimeError('启动参数已变更，请退出旧悬浮球并用最新命令续译。')
    def resume(self):
        self.check_launch()
        if self.pause.exists():
            if self.pause.read_text('utf8')!=TAG:raise RuntimeError('另有手动暂停标记，请先检查暂停.txt')
            self.pause.unlink()
        if busy(self.guard) or self.proc and self.proc.poll() is None:return
        with (self.base/'panel.log').open('ab') as f:
            self.proc=subprocess.Popen([str(Path(sys.executable).with_name('python.exe')),'-B','-X','utf8',
                    str(self.script),*self.args],stdin=subprocess.DEVNULL,stdout=f,stderr=f,
                    creationflags=subprocess.CREATE_NO_WINDOW,cwd=self.base if self.custom else None)
    def force(self,pid):
        self.check_launch()
        try:import psutil
        except ImportError:raise RuntimeError('强制继续需要 psutil，普通暂停和继续仍可用。')
        p,s,active=self.read()
        if not active or p['pid']!=pid or s=='启动中':raise RuntimeError('任务已变化，请刷新')
        w=psutil.Process(pid)
        parent=w.parent() if self.custom else None
        if self.custom and not parent:raise RuntimeError('未找到本书的启动进程')
        for proc in ([parent,w] if parent else [w]):
            cmd=proc.cmdline()
            if Path(proc.exe()).name.lower()!='python.exe':raise RuntimeError('进程类型不匹配')
            script_index=next((i for i,a in enumerate(cmd) if a.endswith(self.script.name)
                 and (Path(proc.cwd())/a).resolve()==self.script.resolve()),None)
            expected=(['--worker'] if proc==w else []) if self.custom else self.args
            if script_index is None or cmd[script_index+1:]!=expected:raise RuntimeError('未核实本书进程，未结束任何任务')
        children=w.children()
        if any(Path(c.exe()).name.lower()!='llama-server.exe' or '-m' not in c.cmdline() for c in children):
            raise RuntimeError('存在未知子进程，未结束任务')
        if parent:parent.terminate();parent.wait(5)
        if w.is_running():w.terminate();w.wait(5)
        for c in children:
            if c.is_running():c.terminate();c.wait(5)
        self.proc=None
        self.resume()

class Ball:
    def __init__(self,root,task):
        self.r,self.task=root,task
        dpi=getattr(ctypes.windll.user32,'GetDpiForWindow',lambda _:96)(root.winfo_id())
        self.scale=max(1,dpi/96) if render else 1
        self.side=round((76 if render else 66)*self.scale)
        self.hover=self.last_frame=None
        self.expanded=self.hidden=self.dragged=self.docked=False
        self.origin=None
        self.idle=None
        self.mini=None
        self.edge=None
        self.sw,self.sh=root.winfo_screenwidth(),root.winfo_screenheight()
        self.x,self.y=self.sw-self.side-round(20*self.scale),max(12,self.sh//3)
        self.start=None
        root.title(task.title+' · 翻译进度')
        root.overrideredirect(True)
        root.attributes('-topmost',True)
        root.attributes('-toolwindow',True)
        root.attributes('-transparentcolor','#fe00fe')
        self.c=tk.Canvas(root,highlightthickness=0,bg='#fe00fe',width=self.side,height=self.side)
        self.c.pack()
        self.position()
        root.update_idletasks()
        self.tray=Tray(root,self.toggle,self.menu)
        self.c.bind('<ButtonPress-1>',self.press)
        self.c.bind('<B1-Motion>',self.drag)
        self.c.bind('<ButtonRelease-1>',self.release)
        self.c.bind('<Button-3>',self.menu)
        self.c.bind('<Enter>',self.enter)
        self.c.bind('<Motion>',self.motion)
        self.c.bind('<Leave>',self.leave)
        root.bind('<Escape>',lambda e:self.hide())
        root.protocol('WM_DELETE_WINDOW',self.hide)
        self.tick()
        self.leave()
    def position(self):
        w,h=(round(352*self.scale),round(244*self.scale)) if render else (320,158)
        if not self.expanded:w=h=self.side
        x=min(max(0,self.x),self.sw-w)
        y=min(max(0,self.y),self.sh-h-round(42*self.scale))
        if self.docked and not self.expanded:x=round(21*self.scale)-w if self.edge=='left' else self.sw-round(21*self.scale)
        self.c.config(width=w,height=h)
        self.r.geometry(f'{w}x{h}+{x}+{y}')
    def show(self):
        if self.mini is not None:
            window,self.mini=self.mini,None
            window.destroy()
        self.hidden=self.expanded=self.docked=False
        self.position();self.r.deiconify();self.r.lift();self.enter();self.draw();self.leave()
    def hide(self):
        if not self.tray.ok and self.mini is None:
            self.mini=tk.Toplevel(self.r)
            self.mini.title(self.task.title+' · 翻译进度')
            self.mini.geometry('230x55')
            tk.Button(self.mini,text='恢复悬浮球',command=self.show).pack(fill='both',expand=True)
            self.mini.protocol('WM_DELETE_WINDOW',self.show)
            self.mini.iconify()
            def restore(event):
                if self.mini and event.widget is self.mini and self.mini.state()=='normal':
                    self.r.after_idle(self.show)
            self.mini.bind('<Map>',restore)
        self.hidden=True;self.r.withdraw()
    def toggle(self):
        if self.hidden:self.show()
        else:self.hide()
    def enter(self,event=None):
        if self.idle:self.r.after_cancel(self.idle);self.idle=None
        self.r.attributes('-alpha',1.0)
        if self.docked:self.docked=False;self.position()
    def leave(self,event=None):
        if self.hover is not None:
            self.hover=None
            self.c.config(cursor='')
            self.draw()
        if self.idle:self.r.after_cancel(self.idle)
        self.idle=self.r.after(900,self.dim)
    def dim(self):
        self.idle=None
        if self.expanded or self.origin:return
        self.r.attributes('-alpha',.94)
        if self.edge:self.docked=True;self.position()
    def press(self,e):
        self.origin=(e.x_root,e.y_root,self.r.winfo_x(),self.r.winfo_y())
        self.dragged=False
    def drag(self,e):
        if not self.origin:return
        a,b,x,y=self.origin
        if abs(e.x_root-a)+abs(e.y_root-b)<5:return
        self.dragged=True;self.edge=None
        self.x,self.y=e.x_root-a+x,e.y_root-b+y
        self.position()
    def hit(self,e):
        if not self.expanded or not render:return None
        x,y=e.x/self.scale,e.y/self.scale
        if 304<=x<=339 and 10<=y<=49:return 'hide'
        if 196<=y<=228:
            for i,(a,b) in enumerate(((17,115),(123,221),(229,335))):
                if a<=x<=b:return i
        return None
    def motion(self,e):
        hit=self.hit(e)
        if self.hover!=hit:
            self.hover=hit
            self.c.config(cursor='hand2' if hit is not None else '')
            self.draw()
    def release(self,e):
        self.origin=None
        if self.dragged:
            self.x=max(0,min(self.sw-self.side,self.x));self.y=max(0,min(self.sh-self.side-round(42*self.scale),self.y))
            if self.x<30*self.scale:self.edge='left';self.x=0
            elif self.x>self.sw-self.side-30*self.scale:self.edge='right';self.x=self.sw-self.side
            self.position();self.leave();return
        if self.expanded and render:
            hit=self.hit(e)
            if hit=='hide':self.hide();return
            if hit is not None:
                self.action(('暂停','继续','强制继续')[hit]);return
        elif self.expanded:
            if e.y>=112:
                self.action('暂停' if e.x<105 else '继续' if e.x<207 else '强制继续');return
            if e.x>=256 and e.y<42:self.hide();return
        self.expanded=not self.expanded
        self.position();self.draw()
        if not self.expanded:self.leave()
    def menu(self,event=None):
        menu=tk.Menu(self.r,tearoff=0)
        menu.add_command(label='显示悬浮球' if self.hidden else ('隐藏到托盘' if self.tray.ok else '最小化到任务栏'),command=self.toggle)
        menu.add_separator()
        for item in ['暂停','继续','强制继续']:
            menu.add_command(label=item,command=lambda i=item:self.action(i))
        menu.add_separator()
        menu.add_command(label='退出悬浮球（翻译继续）',command=self.close)
        try:menu.tk_popup(*self.r.winfo_pointerxy())
        finally:menu.grab_release()
    def action(self,name):
        try:
            p,s,active=self.task.read()
            if name=='暂停':self.task.request_pause()
            elif s=='已完成' or s=='启动中':return
            elif name=='强制继续' and active:
                if messagebox.askyesno('强制继续','仅重启本书的翻译进程。当前未保存的段落会重新计算，已保存的进度保留。继续吗？',parent=self.r):
                    self.task.force(p['pid'])
            else:self.task.resume()
            self.draw()
        except Exception as err:
            if self.hidden:self.show()
            messagebox.showerror('操作未完成',str(err),parent=self.r)
    def draw(self):
        c=self.c
        try:p,s,active=self.task.read()
        except (OSError,ValueError,KeyError):
            p=dict(done=0,total=0,review=0,failed=0,updated='—');s='等待记录'
        done,total=p['done'],p['total']
        ratio=done/max(total,1)
        now=time.monotonic()
        if not self.start or done<self.start[0]:self.start=done,now
        rate=(done-self.start[0])*60/max(1,now-self.start[1])
        speed='正在估算速度'
        if s=='翻译中' and rate>0 and now-self.start[1]>=45:
            mins=round((total-done)/rate)
            speed=f'{rate:.1f} 段/分   余约 {mins//60} 时 {mins%60} 分'
        elif s!='翻译中':self.start=done,now;speed=s
        color='#ff786b' if s in ('长时未更新','已停止','等待记录') else '#ffcd72' if s.startswith(('暂停','已暂停')) else '#65e6c1'
        self.tray.update(f'{self.task.title} · {s}  {ratio:.2%}  {done}/{total}')
        if self.hidden and (self.tray.ok or self.mini is not None):return
        if self.hidden:self.hidden=False;self.r.deiconify()
        if render:
            frame=(self.expanded,s,p,speed,color,self.hover) if self.expanded else (False,s,done,total,color)
            if frame==self.last_frame:return
            surface=render(self.scale,self.expanded,self.task.title,s,p,speed,color,self.hover)
            self.photo=ImageTk.PhotoImage(surface,master=self.r)
            c.delete('all')
            c.create_image(0,0,image=self.photo,anchor='nw')
            self.last_frame=frame
            return
        c.delete('all')
        bg='#152638'
        def label(x,y,text,size=10,fg='white',anchor='center'):
            c.create_text(x,y,text=text,font=('Microsoft YaHei UI',size,'bold'),fill=fg,anchor=anchor)
        if not self.expanded:
            c.create_oval(1,1,65,65,fill=bg,outline='')
            c.create_oval(5,5,61,61,outline='#354c61',width=4)
            c.create_arc(5,5,61,61,start=90,extent=-min(359.99,360*ratio),style='arc',outline=color,width=4)
            label(33,32,'暂停' if s=='已暂停' else '100%' if done==total and total else f'{ratio:.1%}',9,color)
            return
        c.create_rectangle(0,0,320,158,fill=bg,outline='')
        label(13,19,self.task.title[:12],10,'white','w')
        label(239,19,s,9,color,'e');label(287,19,'隐藏',9,'#c7d8e8')
        label(13,46,f'{ratio:.2%}    {done:,} / {total:,}',12,'white','w')
        label(307,46,p['updated'][-8:],9,'#bdcede','e')
        c.create_rectangle(13,62,307,68,fill='#354c61',outline='')
        c.create_rectangle(13,62,13+294*ratio,68,fill=color,outline='')
        label(13,81,speed,9,'#c7d8e8','w')
        label(13,100,f"待核 {p['review']}   失败 {p['failed']}    "+p.get('current',''),9,'#c7d8e8','w')
        for a,b,name,ink in [(9,101,'暂停','white'),(106,202,'继续','#65e6c1'),(208,311,'强制继续','#ffcd72')]:
            c.create_rectangle(a,115,b,149,fill='#284056',outline='')
            label((a+b)//2,132,name,10,ink)
    def tick(self):
        quit_file=self.task.base/'panel.quit'
        if quit_file.exists():
            quit_file.unlink(missing_ok=True)
            self.close()
            return
        signal=self.task.base/'panel.resume'
        if signal.exists():
            signal.unlink(missing_ok=True);self.action('继续')
        if self.task.signal.exists():
            self.task.signal.unlink(missing_ok=True);self.show()
        self.draw()
        self.r.after(2500,self.tick)
    def close(self):
        self.tray.close();self.r.destroy()

def main(task):
    guard=lock(task.base/'panel.lock')
    if not guard:
        task.signal.touch()
        if task.resume_on_open:(task.base/'panel.resume').touch()
        return
    try:
        enable_dpi()
        r=tk.Tk();app=Ball(r,task)
        if task.resume_on_open:app.action('继续')
        r.mainloop()
    finally:guard.close()

if __name__=='__main__':main(Task(*sys.argv[1:]))
