# middle-ground thumbnails: natural colours, one idea. usage: mid.py <split|strip|wall> <frame> <out.png>
import sys, cv2, numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter
from pick import paths
W,H=2560,1440; mode,f,out=sys.argv[1],int(sys.argv[2]),sys.argv[3]
CUT=[float(c) for c in sys.argv[4:6]] or [.80,.56]   # where the silicon/wiring cut meets the top and bottom edge
def pic(p,w,h,gain=1.22,add=136):
    im=cv2.cvtColor(cv2.resize(cv2.imread(p),(w,h),interpolation=cv2.INTER_AREA),cv2.COLOR_BGR2RGB).astype(np.float32)
    return Image.fromarray(np.uint8(np.clip((im-122)*gain+add-6,0,255)))
def font(n,s): return ImageFont.truetype("/usr/share/fonts/noto/NotoSans-%s.ttf"%n,s)
def split(f,w):
    h=w*1596//1700; s,m=paths(f); a,b=pic(s,w,h),pic(m,w,h); k=Image.new("L",(w,h),0); x1,x2=(int(w*c) for c in CUT)
    ImageDraw.Draw(k).polygon([(x1,0),(w,0),(w,h),(x2,h)],fill=255); a.paste(b,(0,0),k); ImageDraw.Draw(a).line([(x1,0),(x2,h)],fill=(244,238,222),width=9); return a
def shadow(img,box,r=40,op=.75):
    m=Image.new("L",(W,H),0); ImageDraw.Draw(m).rectangle((box[0]-6,box[1]+6,box[2]+6,box[3]+18),fill=int(255*op)); return Image.composite(Image.new("RGB",(W,H),(4,4,6)),img,m.filter(ImageFilter.GaussianBlur(r)))
def wall(level,tw=300,gap=16):
    th=tw*1596//1700; c,r=W//(tw+gap)+2,H//(th+gap)+2; w=Image.new("RGB",(W,H),(17,17,20))
    for i,q in enumerate(np.linspace(180,6400,c*r).astype(int)):
        p=paths(int(q))[0]
        if p: w.paste(pic(p,tw,th),((i%c)*(tw+gap)-60,(i//c)*(th+gap)-70))
    return Image.fromarray(np.uint8(np.asarray(w)*level+np.array([17,17,20])*(1-level)))
def title(d,x,y,s,lh):
    for i,(t,c) in enumerate((("Bad Apple!!",(246,242,232)),("but every",(214,206,190)),("frame is",(214,206,190)),("a chip",(222,178,98)))): d.text((x,y+i*lh),t,font=font("SemiBold",s),fill=c)
if mode=="split":
    img=wall(.27); w=1376; h=w*1596//1700; x,y=W-w-74,(H-h)//2; img=shadow(img,(x,y,x+w,y+h)); img.paste(split(f,w),(x,y))
    v=Image.new("L",(W,H),0); ImageDraw.Draw(v).rectangle((0,300,x-120,1140),fill=170); img=Image.composite(Image.new("RGB",(W,H),(12,12,15)),img,v.filter(ImageFilter.GaussianBlur(120)))
    title(ImageDraw.Draw(img),92,322,152,196)
elif mode=="strip":
    img=Image.new("RGB",(W,H),(17,17,20)); w=1000; h=w*1596//1700; s,m=paths(f); g=60; x=(W-2*w-g)//2; img.paste(pic(s,w,h),(x,60)); img.paste(pic(m,w,h),(x+w+g,60))
    n=8; tw=(W-9*28)//n; th=tw*1596//1700
    for i in range(n): img.paste(pic(paths(f+(i-4)*22)[0],tw,th),(28+i*(tw+28),h+60+(H-h-60-th)//2))
else:
    img=wall(.42,tw=400,gap=18); w=1290; h=w*1596//1700; x,y=(W-w)//2,(H-h)//2; img=shadow(img,(x,y,x+w,y+h),70,.95); img.paste(split(f,w),(x,y))
img.resize((1280,720),Image.LANCZOS).save(out)
