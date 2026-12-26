"""Render a cached landscape .blend using Blender's own Python in background."""
import bpy
import json
import math
import sys
from pathlib import Path
from mathutils import Matrix, Vector
sys.path.insert(0,str(Path(__file__).resolve().parent))
from preview_camera import frame, corners as box_corners

def _linear(value):
    return value / 12.92 if value <= 0.04045 else ((value + .055)/1.055)**2.4

def configure_scene(options):
    scene=bpy.context.scene
    bpy.context.view_layer.update()
    corners=[ob.matrix_world @ Vector(c) for ob in scene.objects
             if ob.type=='MESH' and not ob.hide_render for c in ob.bound_box]
    if not corners:
        raise ValueError('No visible mesh geometry in this landscape.')
    # Use the same fit and projection math as the Tk navigation controls.
    width=int(options['width']);height=int(options['height'])
    if width<64 or height<64 or width>2400 or height>2400:
        raise ValueError('Invalid render size')
    bounds=options.get('bounds') or [[min(p[i] for p in corners) for i in range(3)],
                                      [max(p[i] for p in corners) for i in range(3)]]
    center,right,up,back,horizontal,_=frame(bounds,options['heading'],options['elevation'],
        options['zoom'],width,height,options.get('target'))
    center,right,up,back=map(Vector,(center,right,up,back))
    span=max(max(b-a for a,b in zip(*bounds)),.5)
    depths=[(Vector(p)-center).dot(back) for p in box_corners(bounds)]
    distance=max(span*2,max(depths)+span*2)
    camera=scene.camera
    if camera is None:
        camera=bpy.data.objects.new('Preview camera',bpy.data.cameras.new('Preview camera'))
        scene.collection.objects.link(camera);scene.camera=camera
    camera.location=center+back*distance
    camera.rotation_euler=Matrix((right,up,back)).transposed().to_euler()
    camera.data.type='ORTHO'
    camera.data.ortho_scale=horizontal
    camera.data.clip_start=max(.001,span*.00001)
    camera.data.clip_end=max(1000,distance-min(depths)+span*2)
    # Existing landscape geometry uses diffuse colors; imported GLBs already
    # have node materials. Convert only non-node materials for Cycles.
    for mat in bpy.data.materials:
        if not mat.use_nodes:
            col=mat.diffuse_color[:]
            mat.use_nodes=True
            bsdf=mat.node_tree.nodes.get('Principled BSDF')
            if bsdf:
                bsdf.inputs['Base Color'].default_value=(*[_linear(c) for c in col[:3]],col[3])
                bsdf.inputs['Roughness'].default_value=.9
    if scene.world is None:scene.world=bpy.data.worlds.new('Preview sky')
    scene.world.use_nodes=True
    bg=scene.world.node_tree.nodes.get('Background')
    if bg:
        bg.inputs[0].default_value=(.38,.42,.49,1)
        bg.inputs[1].default_value=.8
    lights=[ob for ob in scene.objects if ob.type=='LIGHT' and ob.data.type=='SUN']
    if not lights:
        sun=bpy.data.objects.new('Preview sun',bpy.data.lights.new('Preview sun','SUN'))
        scene.collection.objects.link(sun);lights=[sun]
    lights[0].data.energy=2.3
    lights[0].data.angle=math.radians(9)
    lights[0].rotation_euler=(math.radians(27),math.radians(-30),math.radians(-35))
    # A flat studio background, no extra permanent ground objects or textures.
    scene.render.engine='CYCLES'
    scene.cycles.device='CPU'
    scene.cycles.samples=max(1,min(64,int(options['samples'])))
    scene.cycles.use_denoising=False
    scene.cycles.max_bounces=4
    scene.cycles.diffuse_bounces=2
    scene.cycles.glossy_bounces=2
    scene.cycles.transparent_max_bounces=8
    scene.render.resolution_x=width
    scene.render.resolution_y=height
    scene.render.resolution_percentage=100
    scene.render.image_settings.file_format='PNG'
    scene.render.image_settings.color_mode='RGB'
    scene.render.film_transparent=False
    scene.view_settings.view_transform='AgX'
    return scene

def main():
    options_path,output=sys.argv[sys.argv.index('--')+1:]
    scene=configure_scene(json.loads(Path(options_path).read_text(encoding='utf-8')))
    scene.render.filepath=str(Path(output).resolve())
    bpy.ops.render.render(write_still=True)

if __name__=='__main__':
    main()
