# calm thumbnails: natural colours, plain background. usage: calm.py <pair|one|full> <frame> <out.png>
import sys, cv2, numpy as np
from PIL import Image, ImageDraw, ImageFont
from pick import paths
W,H=2560,1440; mode,f,out=sys.argv[1],int(sys.argv[2]),sys.argv[3]; s,m=paths(f)
def pic(p,w,h,gain=1.12):
    im=cv2.cvtColor(cv2.resize(cv2.imread(p),(w,h),interpolation=cv2.INTER_AREA),cv2.COLOR_BGR2RGB).astype(np.float32)
    return Image.fromarray(np.uint8(np.clip((im-128)*gain+130,0,255)))
def font(n,s): return ImageFont.truetype("/usr/share/fonts/noto/NotoSans-%s.ttf"%n,s)
BG=(17,17,20); img=Image.new("RGB",(W,H),BG); d=ImageDraw.Draw(img)
if mode=="pair":
    w=1190; h=w*1596//1700; g=(W-2*w)//3; y=(H-h)//2; img.paste(pic(s,w,h),(g,y)); img.paste(pic(m,w,h),(2*g+w,y))
elif mode=="one":
    w=1370; h=w*1596//1700; y=(H-h)//2; x=W-w-y; img.paste(pic(s,w,h),(x,y))
    F=font("Medium",128); L=["Bad Apple!!","but every","frame is","a chip"]; lh=172; y0=(H-lh*len(L))//2
    for i,t in enumerate(L): d.text((110,y0+i*lh-20),t,font=F,fill=(236,234,228) if i==0 else (168,164,156))
else:
    h=W*1596//1700; o=int((h-H)*float(sys.argv[4])); img=pic(s,W,h).crop((0,o,W,o+H))
img.resize((1280,720),Image.LANCZOS).save(out)
