"""Cached scene mesh preview: Blender exports geometry once, Tk draws it locally.

The file format is gzip JSON so standard Python + Pillow suffice. NumPy, when
available in the Studio interpreter, accelerates projection and triangle culling.
"""
import gzip
import json
import math
import time

CACHE_LIMIT=150000
GROUP_LIMIT=24000
FRAME_LIMIT=32000
FALLBACK_LIMIT=10000
BG=(37,47,54)

def _srgb(v):
    v=max(0.,min(1.,float(v)))
    return round(255*(12.92*v if v<=.0031308 else 1.055*v**(1/2.4)-.055))

def material_rgb(mat,cache):
    if mat is None:return (145,155,145)
    key=mat.as_pointer()
    if key in cache:return cache[key]
    rgb=tuple(round(max(0.,min(1.,float(c)))*255) for c in mat.diffuse_color[:3])
    if mat.use_nodes and mat.node_tree:
        shader=next((n for n in mat.node_tree.nodes if n.type=='BSDF_PRINCIPLED'),None)
        if shader:
            base=shader.inputs['Base Color']
            rgb=tuple(_srgb(v) for v in base.default_value[:3])
            # Approximate linked photographic surfaces by their representative color.
            if base.is_linked:
                image_node=next((n for n in mat.node_tree.nodes if n.type=='TEX_IMAGE' and n.image),None)
                if image_node:
                    image=image_node.image
                    try:
                        w,h=image.size;channels=image.channels
                        if w and h and channels>=3:
                            values=[]
                            for yi in range(1,8):
                                for xi in range(1,8):
                                    off=(int(h*yi/8)*w+int(w*xi/8))*channels
                                    pixel=image.pixels[off:off+channels]
                                    if len(pixel)>=3 and (channels<4 or pixel[3]>.35):
                                        values.append(pixel[:3])
                            if values:rgb=tuple(_srgb(sum(v[i] for v in values)/len(values)) for i in range(3))
                    except (RuntimeError,IndexError,ValueError):pass
    cache[key]=rgb
    return rgb

def _budget(counts,limit,cap=None):
    if not counts:return []
    # Square-root weighting keeps detail on smaller placed objects/materials.
    caps=[min(int(n),cap) if cap is not None else int(n) for n in counts]
    if sum(caps)<=limit:return caps
    floor=min(32,max(1,limit//max(1,len(counts))))
    out=[min(n,floor) for n in caps]
    if sum(out)>limit:return [1 if i<limit and n else 0 for i,n in enumerate(caps)]
    remaining=limit-sum(out)
    while remaining:
        active=[i for i,n in enumerate(caps) if out[i]<n]
        if not active:break
        total=sum(math.sqrt(counts[i]) for i in active)
        spent=0
        for i in active:
            add=min(caps[i]-out[i],max(1,int(remaining*math.sqrt(counts[i])/total)),remaining-spent)
            out[i]+=add;spent+=add
            if spent>=remaining:break
        if not spent:break
        remaining-=spent
    return out

def export_scene_mesh(path,groups,bounds):
    """Called inside Blender, never modifies meshes or their materials."""
    import numpy as np
    rng=np.random.default_rng(4862)
    material_cache={};records=[];counts=[]
    for key,obs in groups.items():
        meshes=[]
        for ob in obs:
            if ob.type!='MESH' or ob.hide_render:continue
            mesh=ob.data;mesh.calc_loop_triangles()
            if len(mesh.loop_triangles):meshes.append(ob)
        if meshes:
            records.append((key,meshes))
            counts.append(sum(len(o.data.loop_triangles) for o in meshes))
    result=[]
    for (key,meshes),count,quota in zip(records,counts,_budget(counts,CACHE_LIMIT,GROUP_LIMIT)):
        parts=[]
        mesh_counts=[len(o.data.loop_triangles) for o in meshes]
        for ob,n,q in zip(meshes,mesh_counts,_budget(mesh_counts,quota)):
            if not q:continue
            mesh=ob.data
            verts=np.empty(len(mesh.vertices)*3,dtype=np.float32)
            mesh.vertices.foreach_get('co',verts)
            verts=verts.reshape(-1,3)
            matrix=np.array(ob.matrix_world,dtype=np.float32)
            world=verts@matrix[:3,:3].T+matrix[:3,3]
            triangles=np.empty(n*3,dtype=np.int32)
            mesh.loop_triangles.foreach_get('vertices',triangles);triangles=triangles.reshape(-1,3)
            # Sample stable geometry evenly across the mesh, shuffle to allow
            # different frame budgets without having to re-export from Blender.
            ids=rng.choice(n,q,replace=False) if q<n else np.arange(n)
            ids=rng.permutation(ids)
            xyz=world[triangles[ids]]
            mi=np.empty(n,dtype=np.int32)
            mesh.loop_triangles.foreach_get('material_index',mi)
            mats=[s.material for s in ob.material_slots]
            cols=np.array([material_rgb(m,material_cache) for m in mats] or [(145,155,145)],dtype=np.float32)
            colors=cols[np.clip(mi[ids],0,len(cols)-1)]
            # Direct vertex-color materials: preserve local painted colors when available.
            attr=mesh.color_attributes.active_color
            if attr and any(m and m.use_nodes and any(node.type in ('VERTEX_COLOR','ATTRIBUTE') for node in m.node_tree.nodes) for m in mats):
                try:
                    rgba=np.empty(len(attr.data)*4,dtype=np.float32);attr.data.foreach_get('color',rgba)
                    rgba=rgba.reshape(-1,4)
                    if attr.domain=='POINT':paint=rgba[triangles[ids],:3].mean(axis=1)
                    elif attr.domain=='CORNER':
                        loops=np.empty(n*3,dtype=np.int32);mesh.loop_triangles.foreach_get('loops',loops)
                        paint=rgba[loops.reshape(-1,3)[ids],:3].mean(axis=1)
                    else:paint=None
                    if paint is not None:
                        paint=np.clip(paint,0,1)
                        colors=np.rint(np.where(paint<=.0031308,12.92*paint,1.055*paint**(1/2.4)-.055)*255)
                except (RuntimeError,ValueError,IndexError):pass
            parts.append(np.concatenate((xyz.reshape(-1,9),colors),axis=1))
        if not parts:continue
        rows=np.concatenate(parts,axis=0)
        rows=rows[rng.permutation(len(rows))]
        # AABBs come from complete source meshes, not the sampled polygons.
        box=bounds[str(key)]
        result.append({'id':str(key),'bounds':box,'count':count,'rows':np.round(rows,5).tolist()})
    with gzip.open(path,'wt',encoding='utf8',compresslevel=3) as f:
        json.dump({'version':1,'groups':result},f,separators=(',',':'),allow_nan=False)

def dot(a,b):
    return a[0]*b[0]+a[1]*b[1]+a[2]*b[2]

def _project_box(box,center,right,up,scale,cx,cy):
    pts=[(x-center[0],y-center[1],z-center[2]) for x in (box[0][0],box[1][0])
          for y in (box[0][1],box[1][1]) for z in (box[0][2],box[1][2])]
    xs=[cx+dot(p,right)*scale for p in pts]
    ys=[cy-dot(p,up)*scale for p in pts]
    return min(xs),min(ys),max(xs),max(ys)

class LiveScene:
    def __init__(self,path):
        with gzip.open(path,'rt',encoding='utf8') as f:data=json.load(f)
        if data.get('version')!=1:raise ValueError('Unsupported live mesh cache.')
        self.groups=data['groups'];self.source_count=sum(g['count'] for g in self.groups)
        self.cached_count=sum(len(g['rows']) for g in self.groups)
        self.last_count=0;self.last_ms=0.
        try:import numpy as np
        except ImportError:np=None
        self.np=np
        if np is not None:
            for g in self.groups:g['rows']=np.array(g['rows'],dtype=np.float32)

    def render(self,view,width,height,moving=False):
        from PIL import Image,ImageDraw
        start=time.perf_counter()
        center,right,up,back,horizontal,vertical=view
        width=max(2,int(width));height=max(2,int(height))
        scale=width/horizontal;cx=width/2;cy=height/2
        # Choose triangle budget by on-screen object size; close-up gets more
        # detail, while distant/off-screen plants impose little/no draw cost.
        candidates=[];weights=[]
        for g in self.groups:
            box=g['bounds']
            x,y,X,Y=_project_box(box,center,right,up,scale,cx,cy)
            if X<0 or x>width or Y<0 or y>height:continue
            visible=max(1,min(width,X)-max(0,x))*max(1,min(height,Y)-max(0,y))
            n=len(g['rows'])
            effective=min(n,max(24,int(visible*.9)))
            # Keep flat surface geometry even when viewed almost edge-on.
            if box[1][2]-box[0][2]<.015:effective=n
            candidates.append((g,effective))
            weights.append(effective)
        limit=FRAME_LIMIT if self.np is not None else FALLBACK_LIMIT
        if moving:limit=int(limit*.72)
        budgets=_budget(weights,limit)
        im=Image.new('RGB',(width,height),BG);draw=ImageDraw.Draw(im)
        if self.np is not None:
            count=self._numpy_draw(draw,candidates,budgets,center,right,up,back,scale,cx,cy,width,height)
        else:
            count=self._python_draw(draw,candidates,budgets,center,right,up,back,scale,cx,cy,width,height)
        self.last_count=count;self.last_ms=(time.perf_counter()-start)*1000
        return im

    def _numpy_draw(self,draw,candidates,budgets,center,right,up,back,scale,cx,cy,width,height):
        np=self.np;parts=[];flat=[]
        for (g,_),n in zip(candidates,budgets):
            if n:
                parts.append(g['rows'][:n])
                flat.append(np.full(n,g['bounds'][1][2]-g['bounds'][0][2]<.015,dtype=bool))
        if not parts:return 0
        rows=np.concatenate(parts);flat=np.concatenate(flat)
        xyz=rows[:,:9].reshape(-1,3,3)
        rel=xyz-np.array(center,dtype=np.float32)
        # einsum avoids spawning multi-threaded BLAS for each small matrix product.
        x=cx+np.einsum('ijk,k->ij',rel,right)*scale
        y=cy-np.einsum('ijk,k->ij',rel,up)*scale
        mask=(x.max(axis=1)>=0)&(x.min(axis=1)<width)&(y.max(axis=1)>=0)&(y.min(axis=1)<height)
        if not mask.any():return 0
        xyz,rel,x,y,rows,flat=(a[mask] for a in (xyz,rel,x,y,rows,flat))
        z=np.einsum('ijk,k->ij',rel,back).mean(axis=1)
        norms=np.cross(xyz[:,1]-xyz[:,0],xyz[:,2]-xyz[:,0])
        norm=np.sqrt((norms*norms).sum(axis=1))
        light=.66+.34*np.abs(np.einsum('ij,j->i',norms,(.35,-.45,.821))/np.maximum(norm,1e-12))
        colors=np.clip(rows[:,9:12]*light[:,None],0,255).astype(np.uint8)
        # Flat terrain/decal layers draw first in height order, then solids
        # use far-to-near camera depth. This avoids large ground polygons
        # obscuring plants in the painter renderer.
        order=np.lexsort((np.where(flat,xyz[:,:,2].mean(axis=1),z),~flat))
        coords=np.stack((x,y),axis=2)
        coords=np.rint(np.clip(coords,-100000,100000)).astype(np.int32)
        points=coords[order].tolist();rgb=colors[order].tolist()
        for pts,c in zip(points,rgb):
            draw.polygon([tuple(p) for p in pts],fill=tuple(c))
        return len(points)

    def _python_draw(self,draw,candidates,budgets,center,right,up,back,scale,cx,cy,width,height):
        faces=[]
        for (g,_),n in zip(candidates,budgets):
            flat=g['bounds'][1][2]-g['bounds'][0][2]<.015
            for row in g['rows'][:n]:
                pts=[tuple(row[i:i+3]) for i in (0,3,6)]
                rel=[tuple(p[i]-center[i] for i in range(3)) for p in pts]
                proj=[(cx+dot(p,right)*scale,cy-dot(p,up)*scale) for p in rel]
                xs,ys=zip(*proj)
                if max(xs)<0 or min(xs)>=width or max(ys)<0 or min(ys)>=height:continue
                a=tuple(pts[1][i]-pts[0][i] for i in range(3));b=tuple(pts[2][i]-pts[0][i] for i in range(3))
                normal=(a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0])
                light=.66+.34*abs(dot(normal,(.35,-.45,.821)))/(math.sqrt(dot(normal,normal)) or 1.)
                color=tuple(max(0,min(255,int(v*light))) for v in row[9:12])
                depth=sum(p[2] for p in pts)/3 if flat else sum(dot(p,back) for p in rel)/3
                faces.append((not flat,depth,proj,color))
        for _,_,pts,col in sorted(faces,key=lambda f:f[:2]):
            draw.polygon(pts,fill=col)
        return len(faces)
