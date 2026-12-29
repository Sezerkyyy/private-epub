"""High resolution surfaces for the Windows task monitor, in logical pixels."""
from functools import lru_cache
from pathlib import Path
import os
from PIL import Image, ImageDraw, ImageFont

KEY = '#fe00fe'
BG = '#101a29'
TEXT = '#f4f8ff'
MUTED = '#a4b7ce'
MINT = '#66e6c6'
FONTS = Path(os.environ.get('WINDIR','C:/Windows'))/'Fonts'


@lru_cache(maxsize=48)
def font(size, bold, numeric):
    name = 'seguisb.ttf' if numeric else 'msyhbd.ttc' if bold else 'msyh.ttc'
    try:
        return ImageFont.truetype(str(FONTS/name),size)
    except OSError:
        return ImageFont.truetype(str(FONTS/'simsun.ttc'),size)


def render(scale, expanded, title, state, p, speed, color, hover=None):
    w,h = (352,244) if expanded else (76,76)
    size = round(w*scale),round(h*scale)
    k = 3 if scale<2 else 2
    z = scale*k
    im = Image.new('RGB',(size[0]*k,size[1]*k),BG)
    d = ImageDraw.Draw(im)
    def box(*v):
        return tuple(round(a*z) for a in v)
    def rect(x,y,x2,y2,r,fill,outline=None):
        d.rounded_rectangle(box(x,y,x2,y2),round(r*z),fill,outline,width=round(z))
    def line(points,ink,width=1.6):
        d.line(box(*points),ink,round(width*z),joint='curve')
    def label(x,y,s,pt,ink=TEXT,bold=False,anchor='l',num=False,limit=None):
        f = font(round(pt*z),bold,num)
        if limit and d.textlength(s,f)>limit*z:
            while s and d.textlength(s+'…',f)>limit*z:s=s[:-1]
            s+='…'
        a,b,c,e = d.textbbox((0,0),s,font=f)
        xx = x*z-{'l':a,'m':(a+c)/2,'r':c}[anchor]
        d.text((round(xx),round(y*z-(b+e)/2)),s,ink,font=f)
    done,total = p['done'],p['total']
    frac = min(1,max(0,done/max(1,total)))
    if not expanded:
        d.ellipse(box(1,1,75,75),'#101c2c','#435569',round(z))
        ring = box(6,6,70,70)
        d.ellipse(ring,outline='#304357',width=round(4*z))
        if frac:
            d.arc(ring,-90,360*frac-90,color,round(4*z))
            from math import sin,cos,tau
            for angle in (0,frac*tau):
                x,y=38+30*sin(angle),38-30*cos(angle)
                d.ellipse(box(x-2,y-2,x+2,y+2),color)
        paused = state=='已暂停'
        value = '暂停' if paused else '100%' if frac==1 else f'{frac:.1%}'
        label(38,38,value,16 if len(value)<5 else 14,color if paused else TEXT,True,'m',not paused)
    else:
        rect(0,0,351.8,243.8,19,BG,'#35465c')
        rect(17,15,47,45,9,'#193b40')
        for sign in [-1,1]:
            line([32,25,32+sign*4,23.5,32+sign*9,23.5,32+sign*9,36,32+sign*4,36,32,37.5,32,25],MINT,1.45)
        label(56,30,title,15,TEXT,True,limit=140)
        rect(203,18,298,42,12,'#1c2c3c')
        d.ellipse(box(213,27,219,33),color)
        label(255,30,state,11.5,color,True,'m')
        if hover=='hide':rect(307,16,335,44,9,'#29394d')
        line([314,30,328,30],TEXT,2)
        label(18,76,f'{frac:.2%}',30,TEXT,num=True)
        label(333,80,f'{done:,} / {total:,} 段',14,MUTED,anchor='r')
        rect(18,103,334,110,3.5,'#29394e')
        if frac:rect(18,103,18+max(7,316*frac),110,3.5,color)
        label(18,130,speed,12,MUTED,limit=222)
        label(334,130,p['updated'][-8:],12,MUTED,anchor='r',num=True)
        rect(17,149,335,184,9,'#192637')
        label(27,166,p.get('current') or '—',12,'#c7d8ee',num=True,limit=144)
        label(249,166,f"待核  {p['review']}",12,'#ffcf89' if p['review'] else MUTED,anchor='r')
        label(323,166,f"失败  {p['failed']}",12,'#ff938b' if p['failed'] else MUTED,anchor='r')
        for i,(a,b,name) in enumerate([(17,115,'暂停'),(123,221,'继续'),(229,335,'强制继续')]):
            primary = i==(0 if state in ('翻译中','加载中','整理中','标题','长时未更新') else 1)
            fill = ('#99f7dd' if hover==i else MINT) if primary else ('#32465e' if hover==i else '#223247')
            ink = '#0a302b' if primary else TEXT if i!=2 else '#ffc9ad'
            rect(a,196,b,228,9,fill)
            x = (a+b)/2-(25 if i==0 else 24 if i==1 else 38)
            if i==0:
                for dx in (0,5):line([x+dx,207,x+dx,217],ink,2.6)
            elif i==1:d.polygon(box(x,206,x+9,212,x,218),ink)
            else:
                d.arc(box(x,206,x+12,218),-60,220,ink,round(1.65*z))
                line([x,206,x,211,x+5,211],ink)
            label((a+b)/2+9,212,name,13,ink,True,'m')
    out = im.resize(size,Image.Resampling.LANCZOS)
    mask = Image.new('1',size)
    md = ImageDraw.Draw(mask)
    bounds = (0,0,size[0]-1,size[1]-1)
    if expanded:md.rounded_rectangle(bounds,round(19*scale),1)
    else:md.ellipse(bounds,1)
    out.paste(KEY,(0,0,*size),mask.point(lambda v:0 if v else 255))
    return out
