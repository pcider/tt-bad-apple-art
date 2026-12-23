# sheet of source + silicon for a frame range: near.py first last step out.png
import sys, cv2, subprocess, numpy as np
from pick import paths, g
a,b,st=map(int,sys.argv[1:4]); T=[]
for f in range(a,b,st):
    s,_=paths(f); x=cv2.cvtColor(cv2.resize(np.uint8(g[f]),(200,188)),cv2.COLOR_GRAY2BGR); y=cv2.resize(cv2.imread(s),(200,188),interpolation=cv2.INTER_AREA); t=np.hstack([x,y]); cv2.putText(t,str(f),(4,18),0,.6,(0,200,255),2); T.append(t)
while len(T)%6: T.append(np.zeros_like(T[0]))
cv2.imwrite(sys.argv[4],np.vstack([np.hstack(T[i:i+6]) for i in range(0,len(T),6)]))
