# thumbnail: hero silicon chip in front of a wall of other frames chips. usage: thumb.py <hero frame> <out.png> <line1> <line2>
import sys, os, cv2, numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter
from pick import paths
W,H=2560,1440; hero,out,l1,l2=int(sys.argv[1]),sys.argv[2],sys.argv[3],sys.argv[4]
FB=os.environ["FONT_B"]
def grade(p,size):
    im=cv2.cvtColor(cv2.resize(cv2.imread(p),size,interpolation=cv2.INTER_AREA),cv2.COLOR_BGR2RGB).astype(np.float32)
    lum=im.mean(2); lo,hi=np.percentile(lum,4),np.percentile(lum,97); t=np.clip((lum-lo)/(hi-lo),0,1)
    # lift the picture for small sizes: weight by the chip image own local brightness
    k=max(3,size[0]/75); b=cv2.GaussianBlur(t,(0,0),k); lo,hi=np.percentile(b,6),np.percentile(b,80); b=np.clip((b-lo)/(hi-lo),0,1); t=np.clip(t*(.35+.85*b)+.16*b,0,1)[...,None]
    return np.uint8(np.array([20,16,30])*(1-t)+np.array([255,196,84])*t)
def font(s): return ImageFont.truetype(FB,s)
# wall: chips spread over the whole video
tw,th=236,222; gap=14; cols,rows=W//(tw+gap)+1,H//(th+gap)+1; fr=np.linspace(150,6400,cols*rows).astype(int)
wall=Image.new("RGB",(W,H),(10,9,14))
for i,f in enumerate(fr):
    p=paths(int(f))[0]
    if p: wall.paste(Image.fromarray(grade(p,(tw,th))),((i%cols)*(tw+gap)-20,(i//cols)*(th+gap)-20))
a=np.asarray(wall).astype(np.float32); x=np.linspace(0,1,W)[None,:,None]; a=a*(.30+.10*np.clip((x-.35)/.65,0,1)); img=Image.fromarray(np.uint8(a))
# hero
hw,hh=1390,1304; hx,hy=W-hw-68,(H-hh)//2
glow=Image.new("L",(W,H),0); ImageDraw.Draw(glow).rectangle((hx-10,hy-10,hx+hw+10,hy+hh+10),fill=255); glow=glow.filter(ImageFilter.GaussianBlur(70))
img=Image.composite(Image.new("RGB",(W,H),(255,150,40)),img,glow.point(lambda v:int(v*.75)))
img.paste(Image.fromarray(grade(paths(hero)[0],(hw,hh))),(hx,hy)); d=ImageDraw.Draw(img); d.rectangle((hx-8,hy-8,hx+hw+7,hy+hh+7),outline=(255,226,160),width=8)
# headline, each line fitted to the left column
def fit(t,w):
    s=600
    while font(s).getlength(t)>w: s-=4
    return font(s)
x0,cw=80,hx-80-80; f1,f2=fit(l1,cw),fit(l2,cw); b1,b2=f1.getbbox(l1),f2.getbbox(l2); h1,h2=b1[3]-b1[1],b2[3]-b2[1]
y=(H-(h1+h2+70))//2; 
sh=Image.new("L",(W,H),0); q=ImageDraw.Draw(sh); q.text((x0-b1[0],y-b1[1]),l1,font=f1,fill=255,stroke_width=26); q.text((x0-b2[0],y+h1+70-b2[1]),l2,font=f2,fill=255,stroke_width=26)
sh=sh.filter(ImageFilter.GaussianBlur(26)).point(lambda v:min(255,int(v*1.5))); img=Image.composite(Image.new("RGB",(W,H),(6,5,10)),img,sh); d=ImageDraw.Draw(img)
d.text((x0-b1[0],y-b1[1]),l1,font=f1,fill=(255,255,255)); d.text((x0-b2[0],y+h1+70-b2[1]),l2,font=f2,fill=(255,196,84))
img=img.resize((1280,720),Image.LANCZOS); img.save(out)
