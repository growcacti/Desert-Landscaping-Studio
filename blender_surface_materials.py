"""Packed photo-based surface materials, created inside Blender only."""
import base64
import json
import math
import tempfile
from pathlib import Path
import bpy

FT = .3048

def linear(c):
    return c/12.92 if c <= .04045 else ((c+.055)/1.055)**2.4

def rgba(color):
    return (*[linear(int(color[i:i+2],16)/255) for i in (1,3,5)],1)

class Surfaces:
    def __init__(self, textures):
        self.textures = textures
        self.images = {}
        self.materials = {}

    def image(self, key):
        if not key or key not in self.textures:
            return None
        if key not in self.images:
            # Load an embedded project image without depending on original artwork path.
            raw = base64.b64decode(self.textures[key],validate=True)
            if not raw.startswith(b'\x89PNG\r\n\x1a\n') or len(raw)>4_000_000:
                raise ValueError('Invalid ground/structure texture.')
            with tempfile.TemporaryDirectory(prefix='studio_texture_') as tmp:
                p=Path(tmp)/'material.png'
                p.write_bytes(raw)
                image=bpy.data.images.load(str(p),check_existing=False)
                image.name='Studio surface '+key[:12]
                image.pack()
                image.filepath='//Studio_surface_'+key[:12]+'.png'
                self.images[key]=image
        return self.images[key]

    def material(self, color, info):
        key=(color,json.dumps(info,sort_keys=True))
        if key in self.materials:
            return self.materials[key]
        name=info.get('name','Surface')
        kind=info.get('kind','solid')
        m=bpy.data.materials.new(name)
        m.diffuse_color=tuple(int(color[i:i+2],16)/255 for i in (1,3,5))+(1,)
        m.use_nodes=True
        nodes=m.node_tree.nodes;links=m.node_tree.links
        bsdf=nodes.get('Principled BSDF')
        base=rgba(color)
        bsdf.inputs['Base Color'].default_value=base
        bsdf.inputs['Roughness'].default_value=.86 if kind!='water' else .23
        image=self.image(info.get('texture'))
        if image:
            tex=nodes.new('ShaderNodeTexImage');tex.image=image;tex.extension='REPEAT';tex.interpolation='Linear'
            tex.label='Embedded surface photo';tex.location=(-500,180)
            coords=nodes.new('ShaderNodeTexCoord')
            if info.get('fit'):
                links.new(coords.outputs['UV'],tex.inputs['Vector'])
                tex.extension='EXTEND'
            else:
                # Reflect alternate tiles to reduce seams on non-seamless source pictures.
                sep=nodes.new('ShaderNodeSeparateXYZ');join=nodes.new('ShaderNodeCombineXYZ')
                links.new(coords.outputs['UV'],sep.inputs[0])
                for axis in ('X','Y'):
                    ping=nodes.new('ShaderNodeMath');ping.operation='PINGPONG';ping.inputs[1].default_value=1
                    links.new(sep.outputs[axis],ping.inputs[0]);links.new(ping.outputs[0],join.inputs[axis])
                links.new(join.outputs[0],tex.inputs['Vector'])
            mix=nodes.new('ShaderNodeMixRGB');mix.blend_type='MIX';mix.inputs[1].default_value=base
            alpha=nodes.new('ShaderNodeMath');alpha.operation='MULTIPLY'
            alpha.inputs[1].default_value=max(0,min(1,info.get('opacity',1)))
            links.new(tex.outputs['Alpha'],alpha.inputs[0]);links.new(alpha.outputs[0],mix.inputs[0])
            links.new(tex.outputs['Color'],mix.inputs[2]);links.new(mix.outputs[0],bsdf.inputs['Base Color'])
            if info.get('decal'):
                # Transparent background and opacity must reveal the ground below.
                links.new(tex.outputs['Color'],bsdf.inputs['Base Color'])
                links.new(alpha.outputs[0],bsdf.inputs['Alpha'])
            if kind not in ('water','solid') and not info.get('fit'):
                bump=nodes.new('ShaderNodeBump');bump.inputs['Strength'].default_value=.30
                bump.inputs['Distance'].default_value=.008 if kind=='gravel' else .003
                links.new(tex.outputs['Color'],bump.inputs['Height']);links.new(bump.outputs['Normal'],bsdf.inputs['Normal'])
            nodes.active=tex
        elif kind in ('paving','wood'):
            # Simple rectangular pavers or planks, actual approximate widths in metres.
            brick=nodes.new('ShaderNodeTexBrick')
            geo=nodes.new('ShaderNodeNewGeometry');links.new(geo.outputs['Position'],brick.inputs['Vector'])
            brick.inputs['Scale'].default_value=1
            brick.inputs['Brick Width'].default_value=2.4 if kind=='wood' else .32
            brick.inputs['Row Height'].default_value=.14 if kind=='wood' else .16
            brick.inputs['Mortar Size'].default_value=.004 if kind=='wood' else .006
            brick.inputs['Mortar Smooth'].default_value=.002
            brick.inputs['Color1'].default_value=tuple(c*.90 for c in base[:3])+(1,)
            brick.inputs['Color2'].default_value=tuple(min(1,c*1.12) for c in base[:3])+(1,)
            brick.inputs['Mortar'].default_value=tuple(c*.6 for c in base[:3])+(1,)
            links.new(brick.outputs['Color'],bsdf.inputs['Base Color'])
            bump=nodes.new('ShaderNodeBump');bump.invert=True
            bump.inputs['Strength'].default_value=.55;bump.inputs['Distance'].default_value=.006
            links.new(brick.outputs['Fac'],bump.inputs['Height']);links.new(bump.outputs['Normal'],bsdf.inputs['Normal'])
        elif kind != 'solid':
            # Lightweight procedural grain/roughness for ground with no saved photo.
            scale={'soil':95,'gravel':65,'stone':11,'paving':45,'wood':14,'water':8}.get(kind,45)
            noise=nodes.new('ShaderNodeTexNoise');noise.inputs['Scale'].default_value=scale
            noise.inputs['Detail'].default_value=2.0
            geo=nodes.new('ShaderNodeNewGeometry');links.new(geo.outputs['Position'],noise.inputs['Vector'])
            ramp=nodes.new('ShaderNodeValToRGB')
            ramp.color_ramp.elements[0].position=.15;ramp.color_ramp.elements[1].position=.85
            ramp.color_ramp.elements[0].color=tuple(c*.65 for c in base[:3])+(1,)
            ramp.color_ramp.elements[1].color=tuple(min(1,c*1.28) for c in base[:3])+(1,)
            links.new(noise.outputs['Fac'],ramp.inputs[0]);links.new(ramp.outputs[0],bsdf.inputs['Base Color'])
            bump=nodes.new('ShaderNodeBump');bump.inputs['Strength'].default_value=.35
            bump.inputs['Distance'].default_value={'stone':.07,'gravel':.01,'water':.008,'wood':.008}.get(kind,.004)
            links.new(noise.outputs['Fac'],bump.inputs['Height']);links.new(bump.outputs['Normal'],bsdf.inputs['Normal'])
        self.materials[key]=m
        return m

    def slab(self, obj, color, info, points):
        if obj is None:return
        mat=self.material(color,info)
        obj.data.materials.append(mat)
        index=len(obj.data.materials)-1
        # Top-only photo materials on extrusions; sides retain solid color.
        uv=obj.data.uv_layers.new(name='Surface UV')
        image=self.image(info.get('texture'))
        tile=max(.1,float(info.get('tile_ft',2)))*FT
        aspect=image.size[1]/image.size[0] if image and image.size[0] else 1
        if info.get('fit') and len(points)==4:
            origin=points[0]
            dx=(points[1][0]-origin[0],points[1][1]-origin[1])
            dy=(points[3][0]-origin[0],points[3][1]-origin[1])
            dx2=max(1e-12,dx[0]**2+dx[1]**2);dy2=max(1e-12,dy[0]**2+dy[1]**2)
        else:
            origin=None
        for poly in obj.data.polygons:
            if poly.normal.z < .5:
                continue
            poly.material_index=index
            for li in poly.loop_indices:
                co=obj.data.vertices[obj.data.loops[li].vertex_index].co
                if origin is not None:
                    x=co.x/FT-origin[0];y=-co.y/FT-origin[1]
                    u=(x*dx[0]+y*dx[1])/dx2;v=1-(x*dy[0]+y*dy[1])/dy2
                    if info.get('flip_horizontal'):u=1-u
                    if info.get('flip_vertical'):v=1-v
                else:
                    u=co.x/tile;v=co.y/(tile*max(aspect,.1))
                uv.data[li].uv=(u,v)
