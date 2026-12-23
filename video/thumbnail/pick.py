# score every 12th frame: how well the blurred silicon and Metal4 panels match the source picture
import csv, glob, os, subprocess, cv2, numpy as np
from concurrent.futures import ThreadPoolExecutor
cv2.setNumThreads(1)
raw = subprocess.run(["ffmpeg","-v","error","-i","../../v1/src/bad_apple.mp4","-vf","scale=96:90","-pix_fmt","gray","-f","rawvideo","-"],stdout=subprocess.PIPE).stdout
g = np.frombuffer(raw,np.uint8).reshape(-1,90,96).astype(np.float32)
R = {int(r["frame"]): r for r in csv.DictReader(open("../chips_final.csv"))}
def paths(f):
    r=R[f]; d="../../farm/res/%s/%s/delayered.png"%(r["archive"],r["fdir"]); return (d if os.path.exists(d) else None), "../k4/fast/%05d.png"%int(r["shown"])
def sm(p): return cv2.GaussianBlur(cv2.resize(cv2.imread(p,0),(96,90),interpolation=cv2.INTER_AREA).astype(np.float32),(0,0),1.2)
def one(f):
    s,m=paths(f); fr=g[f].mean()/255
    if not s or not os.path.exists(m) or not .2<fr<.8: return None
    c=lambda a:abs(np.corrcoef(a.ravel(),g[f].ravel())[0,1]); return f,c(sm(s)),c(sm(m))
if __name__=="__main__":
    print(R[1687], paths(1687))
    L=[x for x in ThreadPoolExecutor(8).map(one,range(0,6572,16)) if x]; L.sort(key=lambda x:-(x[1]+.6*x[2])); P=[]
    for x in L:
        if all(abs(x[0]-y[0])>70 for y in P): P.append(x)
        if len(P)==20: break
    rows=[]
    for f,a,b in P:
        s,m=paths(f); t=[cv2.resize(cv2.imread(q),(240,225),interpolation=cv2.INTER_AREA) for q in (s,m)]; t=np.hstack(t); cv2.putText(t,"%d %.2f %.2f"%(f,a,b),(4,18),0,.55,(0,255,255),2); rows.append(t)
    cv2.imwrite("pick.png",np.vstack([np.hstack(rows[i:i+4]) for i in range(0,len(rows)//4*4,4)])); print(len(L),P[:8])
