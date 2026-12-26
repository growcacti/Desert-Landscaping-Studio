"""Executed by Blender itself, never imported by the Studio Python interpreter."""
import bpy
from mathutils import Vector, Matrix, Quaternion
import math
import json
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from blender_surface_materials import Surfaces

FT = 0.3048
MATS = {}


def mat(color):
    if color not in MATS:
        m = bpy.data.materials.new(color)
        m.diffuse_color = tuple(int(color[i:i+2],16)/255 for i in (1,3,5)) + (1,)
        MATS[color] = m
    return MATS[color]


def mesh(name, vertices, faces, color):
    m = bpy.data.meshes.new(name)
    m.from_pydata(vertices, [], faces)
    m.update()
    obj = bpy.data.objects.new(name, m)
    bpy.context.collection.objects.link(obj)
    obj.data.materials.append(mat(color))
    return obj


def xyz(p, z=0):
    return (float(p[0])*FT, -float(p[1])*FT, z*FT)


def slab(name, points, height, color, base=0):
    v = [xyz(p, base) for p in points]
    if len(v) < 3:
        return
    # Ensure counterclockwise top outline.
    if sum(a[0]*b[1]-b[0]*a[1] for a,b in zip(v,v[1:]+v[:1])) < 0:
        v.reverse()
    n = len(v)
    if height > 0:
        top = [(x,y,z+height*FT) for x,y,z in v]
        faces = [tuple(reversed(range(n))), tuple(range(n,2*n))]
        faces += [(i,(i+1)%n,(i+1)%n+n,i+n) for i in range(n)]
        return mesh(name,v+top,faces,color)
    return mesh(name,v,[tuple(range(n))],color)


def sphere(name, loc, radii, color):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=16, ring_count=8, location=loc)
    ob = bpy.context.object
    ob.name = name
    ob.scale = radii
    ob.data.materials.append(mat(color))
    for poly in ob.data.polygons:
        poly.use_smooth = True
    return ob


def cylinder(name, loc, radius, height, color):
    bpy.ops.mesh.primitive_cylinder_add(vertices=16, radius=radius, depth=height, location=loc)
    ob = bpy.context.object
    ob.name = name
    ob.data.materials.append(mat(color))
    return ob


def placeholder(o):
    x,y,_ = xyz(o['point'])
    w,h = float(o['spread'])*FT,float(o['height'])*FT
    c,n = o['color'],o['name']
    if o['category'] == 'Tree':
        cylinder(n+' trunk',(x,y,h*.24),w*.035,h*.48,'#795b3e')
        sphere(n+' canopy',(x,y,h*.66),(w*.5,w*.5,h*.34),c)
    elif o['category'] == 'Cactus' and h > w*1.3:
        cylinder(n,(x,y,h*.47),w*.38,h*.94,c)
        sphere(n+' crown',(x,y,h*.94),(w*.38,w*.38,h*.06),c)
    else:
        sphere(n,(x,y,h*.5),(w*.5,w*.5,h*.5),c)


def import_model(o):
    path = Path(o['model'])
    existing = set(bpy.data.objects)
    suffix = path.suffix.lower()
    if suffix in ('.glb','.gltf'):
        bpy.ops.import_scene.gltf(filepath=str(path))
    elif suffix == '.obj':
        bpy.ops.wm.obj_import(filepath=str(path))
    elif suffix == '.blend':
        with bpy.data.libraries.load(str(path), link=False) as (src, dst):
            dst.objects = src.objects
        for ob in dst.objects:
            if ob is not None and ob.type not in {'CAMERA','LIGHT'}:
                bpy.context.collection.objects.link(ob)
    else:
        raise ValueError(f'Unsupported model: {path}')
    imported = [ob for ob in bpy.data.objects if ob not in existing and ob.name in bpy.context.scene.objects]
    solids = [ob for ob in imported if ob.type == 'MESH']
    if not solids:
        raise ValueError(f'No meshes found in {path}')
    bpy.context.view_layer.update()
    bounds = [ob.matrix_world @ Vector(corner) for ob in solids for corner in ob.bound_box]
    low = Vector(tuple(min(p[i] for p in bounds) for i in range(3)))
    high = Vector(tuple(max(p[i] for p in bounds) for i in range(3)))
    d = high-low
    if o['kind']=='Plant':
        if max(d.x,d.y) <= 1e-8 or d.z <= 1e-8:
            raise ValueError(f'Model has no usable width or height: {path}')
        sx=sy=float(o['spread'])*FT/max(d.x,d.y)
        sz=float(o['height'])*FT/d.z
        base=0
    else:
        if min(d.x,d.y)<=1e-8:
            raise ValueError(f'Structure model needs a usable horizontal footprint: {path}')
        sx=float(o['width_ft'])*FT/d.x
        sy=float(o['depth_ft'])*FT/d.y
        # A zero-height pool/template retains its model proportions instead
        # of flattening. A specified positive height fits the mesh vertically.
        sz=float(o['height'])*FT/d.z if float(o['height'])>0 and d.z>1e-8 else min(sx,sy)
        base=.018*FT
    x,y,_ = xyz(o['point'])
    center = Vector(((low.x+high.x)/2,(low.y+high.y)/2,low.z))
    transform=(Matrix.Translation((x,y,base)) @ Matrix.Rotation(-math.radians(o['rotation']),4,'Z')
        @ Matrix.Diagonal((sx*(-1 if o['flip_horizontal'] else 1),sy*(-1 if o['flip_vertical'] else 1),sz,1))
        @ Matrix.Translation(-center))
    root = bpy.data.objects.new(o['name'],None)
    bpy.context.collection.objects.link(root)
    root.matrix_world = transform
    for ob in imported:
        if ob.parent not in imported:
            old = ob.matrix_world.copy()
            ob.parent = root
            ob.matrix_parent_inverse = Matrix.Identity(4)
            ob.matrix_basis = old
    bpy.context.view_layer.update()


def mesh_bounds(objects):
    lo=[float('inf')]*3;hi=[float('-inf')]*3
    for ob in objects:
        for corner in ob.bound_box:
            p=ob.matrix_world@Vector(corner)
            for i in range(3):
                lo[i]=min(lo[i],p[i]);hi[i]=max(hi[i],p[i])
    return [lo,hi] if objects else None


def main():
    args=sys.argv[sys.argv.index('--')+1:]
    plan_file, output=args[:2]
    camera_meta=Path(args[2]) if len(args)>2 else None
    groups={}; mesh_groups={}
    live_cache=Path(args[3]) if len(args)>3 else None
    plan = json.loads(Path(plan_file).read_text(encoding='utf-8'))
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.unit_settings.system = 'IMPERIAL'
    scene.unit_settings.length_unit = 'FEET'
    w,d = plan['width'],plan['depth']
    surfaces=Surfaces(plan.get('textures', {}))
    site_points=[(0,0),(w,0),(w,d),(0,d)]
    site=slab('Site boundary',site_points,0,'#d8bf91',base=-.025)
    surfaces.slab(site,'#d8bf91',{'name':'Site soil','kind':'soil'},site_points)
    if live_cache:mesh_groups['site']=[site]
    ground_count=sum(o['kind']=='Ground' for o in plan['objects'])
    ground_index=0
    decal_index=0
    decal_count=max(1,sum(o['kind']=='Image' for o in plan['objects']))
    # Match the 2D plan: all ground layers below paths/structures/plants.
    for index,o in sorted(enumerate(plan['objects']),key=lambda item:item[1]['kind']!='Ground'):
        existing=set(bpy.context.scene.objects) if camera_meta else None
        k = o['kind']
        if k == 'Plant':
            if o['model']:
                import_model(o)
            else:
                placeholder(o)
        elif k in ('Structure','Image') and o.get('model'):
            import_model(o)
        elif k == 'Path':
            for a,b in zip(o['points'],o['points'][1:]):
                dx,dy = b[0]-a[0],b[1]-a[1]
                length=math.hypot(dx,dy)
                if length > 1e-9:
                    nx,ny=-dy/length*o['width']/2,dx/length*o['width']/2
                    points=[(a[0]+nx,a[1]+ny),(b[0]+nx,b[1]+ny),
                        (b[0]-nx,b[1]-ny),(a[0]-nx,a[1]-ny)]
                    obj=slab(o['name'],points,0,o['color'],base=.024)
                    surfaces.slab(obj,o['color'],o.get('surface',{'name':'Path','kind':'paving'}),points)
        elif k == 'Boulder':
            pts=o['points']; a,b,c,e=pts
            p=((a[0]+c[0])/2,(a[1]+c[1])/2)
            span=math.dist(a,b)*FT/2; dep=math.dist(b,c)*FT/2
            ob=sphere(o['name'],xyz(p,min(span,dep)/FT*.65),(span,dep,min(span,dep)*.65),o['color'])
            ob.rotation_euler.z=-math.atan2(b[1]-a[1],b[0]-a[0])
            ob.data.materials.clear()
            ob.data.materials.append(surfaces.material(o['color'],o.get('surface',{'name':'Boulder','kind':'stone'})))
        else:
            if k == 'Ground':
                base=.012*ground_index/max(1,ground_count)
                ground_index+=1
            elif k=='Image':
                base=(.026 if o.get('above_objects') else .019)+.003*decal_index/decal_count
                decal_index+=1
            else:
                base=.018
            obj=slab(o['name'],o['points'],float(o['height']),o['color'],base=base)
            if o.get('surface'):
                surfaces.slab(obj,o['color'],o['surface'],o['points'])
        if camera_meta:
            bpy.context.view_layer.update()
            new_meshes=[ob for ob in bpy.context.scene.objects if ob not in existing and ob.type=='MESH' and not ob.hide_render]
            group_bounds=mesh_bounds(new_meshes)
            if group_bounds:
                groups[str(index)]=group_bounds
                if live_cache:mesh_groups[str(index)]=new_meshes
    if camera_meta:
        total_bounds=mesh_bounds([ob for ob in scene.objects if ob.type=='MESH' and not ob.hide_render])
        camera_meta.write_text(json.dumps({'bounds':total_bounds,'objects':groups}),encoding='utf-8')
        if live_cache:
            try:
                from live_preview_mesh import export_scene_mesh
                export_scene_mesh(live_cache,mesh_groups,{**groups,'site':mesh_bounds([site])})
            except Exception as exc:
                # The full Blender scene remains usable if the optional live cache fails.
                live_cache.unlink(missing_ok=True)
                print('LIVE PREVIEW CACHE FAILED:',str(exc),flush=True)
    center=Vector((w*FT/2,-d*FT/2,0))
    size=max(w,d)*FT
    camera_data=bpy.data.cameras.new('Landscape camera')
    camera=bpy.data.objects.new('Landscape camera',camera_data)
    scene.collection.objects.link(camera)
    camera.location=center+Vector((size*.9,-size*1.05,size*1.0))
    camera.rotation_euler=(center-camera.location).to_track_quat('-Z','Y').to_euler()
    camera_data.type='ORTHO'
    camera_data.ortho_scale=size*1.65
    camera_data.clip_end=max(1000,size*10)
    scene.camera=camera
    light_data=bpy.data.lights.new('Sun','SUN')
    light_data.energy=3
    light=bpy.data.objects.new('Sun',light_data)
    scene.collection.objects.link(light)
    light.rotation_euler=(math.radians(28),math.radians(-25),math.radians(-35))
    scene.world=bpy.data.worlds.new('Desert sky')
    scene.world.color=(.35,.35,.35)
    # Retain true node-based surface textures for F12 rendering in Blender.
    scene.render.engine='CYCLES'
    scene.cycles.device='CPU'
    scene.cycles.samples=16
    scene.cycles.use_denoising=False
    scene.display.shading.color_type='MATERIAL'
    scene.display.shading.light='STUDIO'
    scene.display.shading.show_shadows=True
    scene.render.resolution_x=1440
    scene.render.resolution_y=1000
    scene.render.resolution_percentage=100
    bpy.ops.object.select_all(action='DESELECT')
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type=='VIEW_3D':
                space=area.spaces.active
                space.shading.color_type='TEXTURE'
                space.clip_end=max(1000,size*10)
                space.region_3d.view_location=center
                space.region_3d.view_distance=size*1.6
                space.region_3d.view_rotation=camera.rotation_euler.to_quaternion()
    bpy.ops.file.pack_all()
    bpy.ops.wm.save_as_mainfile(filepath=str(Path(output).resolve()))


if __name__ == '__main__':
    main()
