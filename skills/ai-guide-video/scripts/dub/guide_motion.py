"""NODA 1.1. Original screenshots. All coordinates are logical 1920 x 1080."""
from PIL import Image,ImageDraw,ImageFilter
from functools import lru_cache
import math
from pathlib import Path
import os,json
profile=json.loads(Path(os.environ.get("GUIDE_BRAND") or Path(__file__).resolve().parents[2]/"references/brands/noda.json").read_text())
navy=profile['navy']; gold=profile['gold']
def q(*v):return tuple(round(2*x) for x in v)
def ease(t):
 t=max(0,min(1,t));return t*t*(3-2*t)
@lru_cache(32)
def cursor(percent):
 # Measured arrow height 17.3 points at standard size x 4.
 k=69.2/41*percent/100
 pts=[(0,0),(2,31),(10,23),(17,37),(23,34),(16,20),(27,19),(0,0)]
 m=6;p=[(round((10+x*k)*m),round((10+y*k)*m)) for x,y in pts]
 s=Image.new('RGBA',(70*m,90*m))
 d=ImageDraw.Draw(s);d.line(p,'white',round(4*k*m),joint='curve');d.ellipse((p[0][0]-2*k*m,p[0][1]-2*k*m,p[0][0]+2*k*m,p[0][1]+2*k*m),'white')
 d.polygon(p,navy)
 sh=Image.new('RGBA',s.size,(5,33,65,0))
 sh.putalpha(s.getchannel('A').filter(ImageFilter.GaussianBlur(2*m)).point(lambda x:round(.29*x)))
 bg=Image.new('RGBA',s.size);bg.alpha_composite(sh,(0,2*m));bg.alpha_composite(s)
 return bg.resize((140,180),Image.Resampling.LANCZOS)
@lru_cache(36)
def mask(r):
 w=round(r+26)
 mask=Image.new('L',(w*4,w*4),0)
 ImageDraw.Draw(mask).ellipse(q(w-r-6,w-r-6,w+r+6,w+r+6),fill=255)
 return mask.filter(ImageFilter.GaussianBlur(12)),w
"""30 fps. Both shapes have their active point exactly at the origin."""
import math
from functools import lru_cache
from PIL import Image,ImageDraw,ImageFilter
@lru_cache(20)
def hand(k):
 # Rounded glove with the index finger at (0,0), outline and three short finger creases.
 m=6;w=100;h=94;scale=k/100
 def xy(x,y):return (round((40+x*scale)*m),round((10+y*scale)*m))
 pts=[xy(0,0)]
 def line(x,y):pts.append(xy(x,y))
 def curve(a,b,c,d,e,f):
  x,y=pts[-1];A,B=xy(a,b);C,D=xy(c,d);E,F=xy(e,f)
  for i in range(1,21):
   t=i/20;s=1-t
   pts.append((round(x*s**3+3*A*s*s*t+3*C*s*t*t+E*t**3),round(y*s**3+3*B*s*s*t+3*D*s*t*t+F*t**3)))
 curve(3.8,0,6,2.9,6,6);line(6,21)
 curve(8,17.3,15.5,17.7,17,23);curve(20,19.9,27,21.8,28,26.4);curve(32,23,38,26.3,38,32)
 line(38,41);curve(38,48,35,53,33,57);curve(31,60,33,66,29,66)
 line(4,66);curve(1,66,2,62,-1,59);line(-21,38)
 curve(-27,31,-20,25,-14,29);line(-6,35);line(-6,6);curve(-6,2,-3,0,0,0)
 img=Image.new('RGBA',(w*m,h*m));d=ImageDraw.Draw(img)
 d.line(pts,'white',width=round(6*m*scale),joint='curve');d.polygon(pts,navy)
 for x,y,end in [(6.4,19,32),(17.2,20,32.5),(28,23,34)]:
  d.line([xy(x,y),xy(x,end)],'white',width=round(2.25*scale*m));d.ellipse([xy(x-1,end-1),xy(x+1,end+1)],'white')
 sh=Image.new('RGBA',img.size,(5,28,53,0));sh.putalpha(img.getchannel('A').filter(ImageFilter.GaussianBlur(2.1*m)).point(lambda x:round(.30*x)))
 out=Image.new('RGBA',img.size);out.alpha_composite(sh,(0,2*m));out.alpha_composite(img)
 return out.resize((w*2,h*2),Image.Resampling.LANCZOS)
def stamp_pointer(im,px,py,opacity,finger,z,cursor):
 if opacity<=0:return
 def stamp(img,ox,oy,q=opacity):
  mask=img.getchannel('A')
  if q<1:mask=mask.point(lambda v:round(v*q))
  im.paste(img,(round(2*(px-ox)),round(2*(py-oy))),mask)
 if finger:
  # A quick press and a small release, pivoted at the fingertip.
  k=100-round(11*math.sin(math.pi*max(0,min(1,(z+.06667)/.16667))))+round(2*math.sin(math.pi*max(0,min(1,(z-.10)/.13))))
  stamp(hand(k),40,10)
 else:stamp(cursor(100),10,10)
"""Single 5 px pen path on a UHD plate. The tip stays implicit."""
from PIL import Image,ImageFilter,ImageDraw
import numpy as np,math,cv2

CIRCLE_FRAMES = profile['ring_frames']  # 0.6 s at 30 fps
class MarkConflict(ValueError):
    """The intended pen path needs a different target or more space."""


def check_border(im, bounds, view, circle=False):
    """Check the entire final stroke on the clean plate, before shading or pointer."""
    x,y,X,Y = bounds
    l,t,r,b = q(*view)
    gap = max(5, math.ceil(profile['pen_px']/2)+2)
    if (X<=x or Y<=y or x-gap<max(0,l) or y-gap<max(0,t)
            or X+gap>=min(im.width,r) or Y+gap>=min(im.height,b)):
        raise MarkConflict(f"강조선이 화면을 벗어납니다. {bounds}")
    # Use a band on both sides of the pen, including the rounded corners.
    w,h = X-x,Y-y
    p = gap+1
    if circle:
        # Pixel centre distance avoids a one-pixel dilation error on diagonals.
        ys,xs = np.ogrid[-p:h+p+1,-p:w+p+1]
        band = np.abs(np.hypot(xs-w/2,ys-h/2)-w/2) < gap
    else:
        path = Image.new('L',(w+2*p+1,h+2*p+1))
        ImageDraw.Draw(path).rounded_rectangle((p,p,w+p,h+p),min(22,w//2,h//2),outline=255)
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE,(2*gap+1,2*gap+1))
        band = cv2.dilate(np.asarray(path),kernel)>0
    gray = np.asarray(im.crop((x-p,y-p,X+p+1,Y+p+1)).convert('L'))
    samples = gray[band]
    # Light and dark UI. Flag strong contrast, not an OCR verdict.
    bg = float(np.median(samples))
    ink = (samples < bg-62) | (samples > bg+62)
    if ink.any():
        yy,xx = np.nonzero(band)
        j = ink.argmax()
        raise MarkConflict(f"강조선과 화면 요소가 겹칠 수 있습니다. {bounds} / ({int(xx[j])+x-p}, {int(yy[j])+y-p})")


def history(im,n,x,y,rr=88,view=(136,10,1783.5,910.5)):
 if n<0:return
 cx,cy=q(x,y);radius=2*rr
 check_border(im,(cx-radius,cy-radius,cx+radius,cy+radius),view,True)
 # Ease from the first point to the completed ring.
 t=min(1,n/CIRCLE_FRAMES)
 progress=(1-math.cos(math.pi*t))/2
 opacity=.29+.71*ease(t)
 m,w=mask(rr)
 shade=Image.new('L',im.size,0)
 ImageDraw.Draw(shade).rectangle(q(*view),round(102*opacity))
 shade.paste(0,q(x-w,y-w),m)
 im.paste('#041e38',(0,0,*im.size),shade)
 # Draw a single antialiased gold arc at a fixed radius. Avoid any animated scaling.
 radius=2*rr; pad=10; center=radius+pad; W=center*2
 ink=np.zeros((W*4,W*4),dtype=np.uint8)
 a0=-math.pi/2
 angles=a0+np.linspace(0,math.tau*progress,max(2,round(progress*640)))
 pts=np.rint(4*(center+radius*np.stack((np.cos(angles),np.sin(angles)),axis=1))).astype('int32')
 cv2.polylines(ink,[pts],n>=CIRCLE_FRAMES,255,4*profile['pen_px']-1,cv2.LINE_AA)
 for pt in (pts[0],pts[-1]):cv2.circle(ink,tuple(pt),10,255,-1,cv2.LINE_AA)
 alpha=Image.fromarray(cv2.resize(ink,(W,W),interpolation=cv2.INTER_AREA))
 cx,cy=q(x,y)
 im.paste(profile['pen'],(cx-center,cy-center,cx+center,cy+center),alpha)
def row(im,frame,bounds,view=(136,10,1783.5,910.5)):
 if frame<0:return
 check_border(im,bounds,view)
 u=ease((frame)/22);alpha=ease((frame)/16)
 # Native UHD coordinates, one antialiased 5-pixel-wide stroke.
 L,T,R,B=bounds
 shade=Image.new('L',im.size,0);sd=ImageDraw.Draw(shade)
 sd.rectangle(q(*view),round(89*alpha))
 p=48;r=min(22,(B-T)//2,(R-L)//2)
 cut=Image.new('L',(R-L+p*2,B-T+p*2));ImageDraw.Draw(cut).rounded_rectangle((p,p,R-L+p,B-T+p),r,255)
 shade.paste(0,(L-p,T-p),cut.filter(ImageFilter.GaussianBlur(7)))
 im.paste('#041e38',(0,0,*im.size),shade)
 im.paste(gold,(L-p,T-p,R+p,B+p),cut.point(lambda a:round(a*.055*alpha)))
 if not u:return
 # Clockwise from the top left corner. Rounded turns and a constant width.
 path=[(L+r,T)]
 for x,y,deg in [(R-r,T+r,-90),(R-r,B-r,0),(L+r,B-r,90),(L+r,T+r,180)]:
  for a in np.deg2rad(np.linspace(deg,deg+90,28)):path.append((x+r*np.cos(a),y+r*np.sin(a)))
 arr=np.array(path);dist=np.r_[0,np.cumsum(np.hypot(*np.diff(arr,axis=0).T))]
 s=dist[-1]*u
 points=np.vstack([arr[dist<s],[np.interp(s,dist,arr[:,i]) for i in range(2)]])
 # Supersampling at 4x with a single closed contour removes the end seam.
 a=np.zeros((cut.height*4,cut.width*4),'uint8')
 pts=np.rint((points-[L-p,T-p])*4).astype('int32')
 cv2.polylines(a,[pts],u==1,255,4*profile['pen_px']-1,cv2.LINE_AA)
 line=Image.fromarray(cv2.resize(a,cut.size,interpolation=cv2.INTER_AREA))
 im.paste(profile['pen'],(L-p,T-p,R+p,B+p),line)

from math import sin,cos,pi,hypot


def pointer_position(n,r):
   u=max(0,min(1,(n-r['start'])/max(1,r['arrival']-r['start'])))
   v=(1-cos(pi*u))/2
   dx=r['x']-r['sx'];dy=r['y']-r['sy']
   return r['sx']+dx*v,r['sy']+dy*v+min(48,hypot(dx,dy)*.069)*sin(pi*v)

def cursor_track(rows,frames,fps=30):
    """Convert synthetic pointer paths into edited-time 960x540 samples."""
    out=[]
    for n in range(frames):
        for r in rows:
            if r['show']<=n<r['hide']:
                x,y=pointer_position(n,r)
                out.append([n/fps,x/2,y/2,0])
                break
    return out

def draw(im,n,rows):
 for j,r in enumerate(rows):
  if r['show']<=n<r['hide']:
   x,y=pointer_position(n,r)
   alpha=1
   if r['show']==r['start']-12:alpha=ease((n-r['show'])/6)
   if n>=r['end']:alpha=ease((r['hide']-n)/9)
   stamp_pointer(im,x,y,alpha,r.get('hand', True) and r['hit']-9<=n<r['end'],(n-r['hit']-1.55)/30,cursor)
   if 0<=n-r['hit']<7:
    from PIL import ImageDraw
    d=ImageDraw.Draw(im,'RGBA');a=n-r['hit']
    d.ellipse((2*x-8,2*y-8,2*x+8,2*y+8),fill=(255,205,28,round(240*(1-ease(a/7)))))
   return

def mark_bgr(frame, mark, t, dx, dy, zoom):
    x,y,X,Y = [round((v-(dx if i%2==0 else dy))*zoom) for i,v in enumerate(mark['box'])]
    h,w = frame.shape[:2]
    view = (0,0,w/2,h/2)
    img = Image.fromarray(cv2.cvtColor(frame,cv2.COLOR_BGR2RGB))
    n = max(0,round(30*(t-mark['t0'])))
    # Lock the chosen treatment for the cue. Never silently jump or drop it.
    if X<=x or Y<=y:
        raise MarkConflict(f"빈 강조 대상 {t:.3f}s {mark['box']}")
    options = []
    if mark['shape']=='circle':
        options.append(('circle',0,0))
    options.extend([('row',18,14),('row',14,10),('row',9,7),('row',6,6)])
    last = None
    for kind,px,py in ([mark['pen_layout']] if 'pen_layout' in mark else options):
        try:
            if kind=='circle':
                radius = min(125,max(63,round(max(X-x,Y-y)*.34)))
                # A circle must contain the full target, not adjacent rows.
                if 2*radius < math.hypot(X-x,Y-y)/2+6 or 4*radius > 2.6*(Y-y):
                    raise MarkConflict("원 안에 대상만 담을 수 없습니다.")
                history(img,n,(x+X)/4,(y+Y)/4,radius,view)
            else:
                row(img,n,(x-px,y-py,X+px,Y+py),view)
        except MarkConflict as exc:
            last = exc
            continue
        mark['pen_layout'] = [kind,px,py]
        frame[:] = cv2.cvtColor(np.asarray(img),cv2.COLOR_RGB2BGR)
        return
    raise MarkConflict(f"{t:.3f}s / {mark.get('scene','')} / {mark.get('phrase','')} / {last}")
