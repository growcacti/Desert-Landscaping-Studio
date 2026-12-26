"""Shared orthographic camera math for Tk preview and background Blender."""
import math
from itertools import product

ZOOM_MIN=.25
ZOOM_MAX=50.
FT=.3048

def clamp_zoom(value):
    return max(ZOOM_MIN,min(ZOOM_MAX,float(value)))

def dot(a,b):
    return sum(x*y for x,y in zip(a,b))

def add(a,b):
    return tuple(x+y for x,y in zip(a,b))

def mul(a,s):
    return tuple(x*s for x in a)

def corners(bounds):
    return list(product(*zip(*bounds)))

def midpoint(bounds):
    return tuple((a+b)/2 for a,b in zip(*bounds))

def basis(heading,elevation):
    h=math.radians(float(heading))
    e=math.radians(max(0,min(90,float(elevation))))
    right=(-math.cos(h),math.sin(h),0.)
    back=(math.sin(h)*math.cos(e),math.cos(h)*math.cos(e),math.sin(e))
    up=(math.sin(h)*math.sin(e),math.cos(h)*math.sin(e),-math.cos(e))
    # back cross right, as used by the original camera.
    up=tuple(-v for v in up)
    return right,up,back

def fit_width(bounds,heading,elevation,aspect):
    right,up,_=basis(heading,elevation)
    pts=corners(bounds)
    xs=[dot(p,right) for p in pts];ys=[dot(p,up) for p in pts]
    return max(max(xs)-min(xs),(max(ys)-min(ys))*aspect,.15)*1.13

def frame(bounds,heading,elevation,zoom,width,height,target=None):
    right,up,back=basis(heading,elevation)
    center=tuple(target) if target is not None else midpoint(bounds)
    horizontal=fit_width(bounds,heading,elevation,width/height)/clamp_zoom(zoom)
    return center,right,up,back,horizontal,horizontal*height/width

def zoom_anchor(center,right,up,old_width,old_height,new_width,new_height,u,v):
    # u/v are signed fractions of the actual rendered image width/height,
    # positive right/up. Keep the world ray under that pixel unchanged.
    return add(add(center,mul(right,u*(old_width-new_width))),mul(up,v*(old_height-new_height)))

def pan_target(center,right,up,width,height,dx,dy,pixels_w,pixels_h):
    return add(add(center,mul(right,-dx*width/max(1,pixels_w))),mul(up,dy*height/max(1,pixels_h)))
