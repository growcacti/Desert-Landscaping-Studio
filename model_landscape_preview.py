"""Tk landscape preview using a private, background Blender snapshot.
No bpy in the Studio interpreter; no Blender desktop window is opened.
"""
import json
import math
import os
import time
from pathlib import Path
import shutil
import subprocess
import tempfile
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
import plan_images
from live_preview_mesh import LiveScene
from preview_camera import (ZOOM_MIN,ZOOM_MAX,FT,clamp_zoom,frame,fit_width,midpoint,zoom_anchor,pan_target)

try:
    from PIL import Image, ImageTk
except ImportError:
    Image=ImageTk=None

HERE=Path(__file__).resolve().parent
SCENE_WORKER=HERE/'blender_scene_worker.py'
RENDER_WORKER=HERE/'blender_preview_worker.py'
QUALITY={
    'Draft':(640,432,4),
    'Normal':(960,648,16),
    'Detailed':(1440,972,32),
}

def preview_payload(project, models, builder):
    """Permit missing associated files as clearly reported placeholders."""
    valid={}
    for key,path in models.items():
        if path and Path(path).is_file():
            valid[key]=path
    payload=builder(project,valid)
    missing=set()
    for o in payload['objects']:
        if o['kind']=='Plant':
            key=o['name'].strip().casefold()
            if models.get(key) and key not in valid:
                missing.add(o['name'])
    return payload, sorted(missing)

class ModelLandscapePreview(tk.Toplevel):
    def __init__(self,app,payload_builder):
        super().__init__(app)
        self.app=app;self.payload_builder=payload_builder
        self.title('3D Landscape Preview — associated models')
        self.geometry('1120x810');self.minsize(1060,550)
        self.transient(app)
        self.temp=tempfile.TemporaryDirectory(prefix='landscape_preview_')
        self.folder=Path(self.temp.name);self.scene=self.folder/'scene.blend'
        self.process=None;self.job=None;self.poll_id=None;self.debounce=None
        self.closed=False;self.ready=False;self.current_image=None;self.photo=None
        self.live_scene=None;self.live_after=None;self.refine_after=None
        self.showing_render=False;self.rendered_key=None;self.last_navigation=0.
        self.live=tk.BooleanVar(value=True)
        self.pending=None;self.active_key=None;self.cache={};self.exe=None
        self.heading=tk.DoubleVar(value=145);self.elevation=tk.DoubleVar(value=40)
        self.zoom=tk.DoubleVar(value=1);self.zoom_log=tk.DoubleVar(value=0);self.quality=tk.StringVar(value='Normal')
        self.auto=tk.BooleanVar(value=True);self.status=tk.StringVar(value='Preparing preview…')
        self.summary=tk.StringVar(value='')
        self.drag_start=None;self.pan_start=None;self.target=None;self.meta=None
        self.payload=None;self.models={};self.focus_ids=[];self.image_rect=None;self.render_seq=0
        self.height_ft=tk.StringVar(value='0.0')
        self.protocol('WM_DELETE_WINDOW',self.close)
        self.bind('<Destroy>',self.on_destroy,add='+')
        toolbar=ttk.Frame(self,padding=8);toolbar.pack(fill='x')
        self.refresh_button=ttk.Button(toolbar,text='Refresh from plan',command=self.refresh_scene)
        self.refresh_button.pack(side='left',padx=3)
        self.render_button=ttk.Button(toolbar,text='Render view',command=self.request_render)
        self.render_button.pack(side='left',padx=3)
        for label,handler in [('Top',lambda:self.preset(180,90)),('Angled',lambda:self.preset(145,40)),('Low angle',lambda:self.preset(180,18)),('Ground level',self.eye_level),('Fit',self.fit)]:
            ttk.Button(toolbar,text=label,command=handler).pack(side='left',padx=3)
        ttk.Label(toolbar,text='Quality').pack(side='left',padx=(12,3))
        q=ttk.Combobox(toolbar,textvariable=self.quality,values=list(QUALITY),state='readonly',width=10)
        q.pack(side='left');q.bind('<<ComboboxSelected>>',self.changed)
        self.save_button=ttk.Button(toolbar,text='Save PNG…',command=self.save_png);self.save_button.pack(side='right',padx=3);self.save_button.state(['disabled'])
        controls=ttk.Frame(self,padding=(8,0,8,5));controls.pack(fill='x')
        for label,var,minimum,maximum,fmt in [('Rotate',self.heading,0,360,'.0f'),('Tilt',self.elevation,0,90,'.0f')]:
            ttk.Label(controls,text=label).pack(side='left',padx=(6,3))
            ttk.Scale(controls,variable=var,from_=minimum,to=maximum,length=110,command=self.changed).pack(side='left')
            value=ttk.Label(controls,width=4,anchor='center');value.pack(side='left')
            def update(*args,v=var,l=value,f=fmt):l.configure(text=format(v.get(),f))
            var.trace_add('write',update);update()
        ttk.Label(controls,text='Zoom').pack(side='left',padx=(8,3))
        ttk.Button(controls,text='−',width=3,command=lambda:self.zoom_step(1/1.25)).pack(side='left')
        ttk.Scale(controls,variable=self.zoom_log,from_=math.log(ZOOM_MIN),to=math.log(ZOOM_MAX),
                  length=155,command=self.zoom_slider).pack(side='left',padx=3)
        ttk.Button(controls,text='+',width=3,command=lambda:self.zoom_step(1.25)).pack(side='left')
        zoom_value=ttk.Label(controls,width=7,anchor='center');zoom_value.pack(side='left')
        def update_zoom(*_):zoom_value.configure(text=f'{self.zoom.get():.2f}×')
        self.zoom.trace_add('write',update_zoom);update_zoom()
        ttk.Checkbutton(controls,text='Live navigation',variable=self.live,command=self.mode_changed).pack(side='left',padx=5)
        self.auto_button=ttk.Checkbutton(controls,text='Auto render',variable=self.auto,command=self.changed)
        self.auto_button.pack(side='left',padx=5);self.auto_button.state(['disabled'])
        nav=ttk.Frame(self,padding=(8,0,8,5));nav.pack(fill='x')
        ttk.Label(nav,text='Focus object').pack(side='left',padx=(5,3))
        self.focus_combo=ttk.Combobox(nav,state='readonly',width=30);self.focus_combo.pack(side='left')
        ttk.Button(nav,text='Focus',command=self.focus_object).pack(side='left',padx=3)
        ttk.Button(nav,text='Focus plan selection',command=self.focus_plan_selection).pack(side='left',padx=3)
        ttk.Label(nav,text='View height (ft)').pack(side='left',padx=(10,3))
        height=ttk.Spinbox(nav,textvariable=self.height_ft,from_=-10,to=1000,increment=.5,width=7,command=self.apply_height)
        height.pack(side='left');height.bind('<Return>',lambda _:self.apply_height())
        ttk.Button(nav,text='Apply',command=self.apply_height).pack(side='left',padx=3)
        ttk.Label(nav,text='At 0° tilt: eye height').pack(side='left',padx=5)
        ttk.Label(self,text='Left drag rotates  •  Right/middle or Shift + left drag pans  •  Wheel zooms  •  Render view for final quality',padding=(8,0,8,5)).pack(anchor='w')
        self.canvas=tk.Canvas(self,bg='#20272d',highlightthickness=0)
        self.canvas.pack(fill='both',expand=True,padx=8)
        self.canvas.bind('<Configure>',self.show_image)
        self.canvas.bind('<ButtonPress-1>',self.drag_begin)
        self.canvas.bind('<B1-Motion>',self.drag_move)
        self.canvas.bind('<ButtonRelease-1>',self.drag_end)
        self.canvas.bind('<MouseWheel>',self.wheel)
        self.canvas.bind('<Button-4>',lambda e:self.zoom_step(1.18,e))
        self.canvas.bind('<Button-5>',lambda e:self.zoom_step(1/1.18,e))
        for button in (2,3):
            self.canvas.bind(f'<ButtonPress-{button}>',self.pan_begin)
            self.canvas.bind(f'<B{button}-Motion>',self.pan_move)
            self.canvas.bind(f'<ButtonRelease-{button}>',self.pan_end)
        self.canvas.create_text(12,12,anchor='nw',fill='#dce5e3',text='Building preview. Please wait…',tags='placeholder')
        footer=ttk.Frame(self,padding=8);footer.pack(fill='x')
        ttk.Label(footer,textvariable=self.summary,wraplength=920).pack(anchor='w')
        ttk.Label(footer,textvariable=self.status,wraplength=920).pack(anchor='w',pady=3)
        self.busybar=ttk.Progressbar(footer,mode='indeterminate');self.busybar.pack(fill='x',pady=2)
        ttk.Button(footer,text='Close',command=self.close).pack(anchor='e')
        self.after_idle(self.refresh_scene)

    def view_frame(self,zoom=None,target=None):
        if not self.meta:return None
        w,h,_=QUALITY[self.quality.get()]
        return frame(self.meta['bounds'],round(self.heading.get(),2)%360,round(self.elevation.get(),2),
                     self.zoom.get() if zoom is None else zoom,w,h,
                     self.target if target is None else target)

    def sync_height(self):
        f=self.view_frame()
        if f:self.height_ft.set(f'{f[0][2]/FT:.2f}')

    def set_zoom(self,value):
        value=clamp_zoom(value)
        self.zoom.set(value);self.zoom_log.set(math.log(value))

    def fit(self):
        self.target=None;self.set_zoom(1);self.sync_height();self.navigate()

    def preset(self,h,e):
        self.heading.set(h);self.elevation.set(e);self.fit()

    def eye_level(self):
        f=self.view_frame()
        if f is None:return
        self.elevation.set(0)
        self.target=(f[0][0],f[0][1],5.5*FT)
        self.sync_height();self.navigate()

    def apply_height(self):
        f=self.view_frame()
        if f is None:return
        try:
            value=float(self.height_ft.get())
            if not math.isfinite(value) or not -10<=value<=1000:raise ValueError()
        except ValueError:
            messagebox.showinfo('View height','Enter a height from -10 to 1000 feet.',parent=self);self.sync_height();return
        self.target=(f[0][0],f[0][1],value*FT)
        self.sync_height();self.navigate()

    def drag_begin(self,e):
        if e.state&1:self.pan_begin(e);return
        self.drag_start=(e.x,e.y,self.heading.get(),self.elevation.get())

    def drag_move(self,e):
        if self.pan_start is not None:self.pan_move(e);return
        if self.drag_start is None:return
        x,y,h,t=self.drag_start
        self.heading.set((h+(e.x-x)*.45)%360)
        self.elevation.set(max(0,min(90,t+(e.y-y)*.35)))
        if self.live.get():self.changed()

    def drag_end(self,e):
        if self.pan_start is not None:self.pan_end(e);return
        if self.drag_start:
            self.drag_move(e);self.drag_start=None;self.changed()

    def pan_begin(self,e):
        f=self.view_frame()
        if f is None or self.image_rect is None:return
        self.drag_start=None
        _,_,pw,ph=self.image_rect
        self.pan_start=(e.x,e.y,f,pw,ph)
        self.canvas.configure(cursor='fleur')

    def pan_move(self,e):
        if self.pan_start is None:return
        x,y,f,pw,ph=self.pan_start
        center,right,up,_,width,height=f
        self.target=pan_target(center,right,up,width,height,e.x-x,e.y-y,pw,ph)
        self.sync_height()
        if self.live.get():self.changed()
        else:self.status.set('Panning camera — release to render the new view.' if self.auto.get() else 'Panning camera — click Render view when finished.')

    def pan_end(self,e):
        if self.pan_start is None:return
        self.pan_move(e);self.pan_start=None;self.canvas.configure(cursor='');self.changed()

    def wheel(self,e):
        if e.delta:self.zoom_step(1.18 if e.delta>0 else 1/1.18,e)

    def zoom_slider(self,value):
        self.zoom.set(clamp_zoom(math.exp(float(value))))
        self.changed()

    def zoom_step(self,factor,event=None):
        old=self.zoom.get();new=clamp_zoom(old*factor)
        if abs(old-new)<1e-9:return
        f=self.view_frame()
        if event is not None and f is not None and self.image_rect is not None:
            cx,cy,pw,ph=self.image_rect
            u=(event.x-cx)/pw;v=(cy-event.y)/ph
            if abs(u)<=.5 and abs(v)<=.5:
                center,right,up,_,width,height=f
                self.target=zoom_anchor(center,right,up,width,height,width*old/new,height*old/new,u,v)
        self.set_zoom(new);self.sync_height()
        self.changed()

    def populate_focus(self):
        self.focus_ids=sorted(int(i) for i in self.meta.get('objects',{}))
        labels=[]
        for i in self.focus_ids:
            o=self.payload['objects'][i]
            labels.append(f"{i+1}. {o['name']} ({o['kind']})")
        self.focus_combo.configure(values=labels)
        if labels:self.focus_combo.current(0)
        else:self.focus_combo.set('')

    def focus_index(self,index):
        if not self.meta:return
        bounds=self.meta.get('objects',{}).get(str(index))
        if bounds is None:
            self.status.set('This object has no rendered geometry. Refresh the preview if needed.');return
        w,h,_=QUALITY[self.quality.get()]
        az,el=self.heading.get(),self.elevation.get()
        full=fit_width(self.meta['bounds'],az,el,w/h)
        detail=fit_width(bounds,az,el,w/h)
        self.target=midpoint(bounds);self.set_zoom(full/detail*.85)
        if index in self.focus_ids:self.focus_combo.current(self.focus_ids.index(index))
        self.sync_height();self.navigate()

    def focus_object(self):
        pos=self.focus_combo.current()
        if 0<=pos<len(self.focus_ids):self.focus_index(self.focus_ids[pos])
        else:self.status.set('Select an object from the focus list first.')

    def focus_plan_selection(self):
        # Match the main plan's visible selection to the cached payload.
        # The main program preserves the order of visible objects.
        idx=getattr(self.app,'selected',None)
        objects=self.app.project['objects']
        if idx is None or not 0<=idx<len(objects):
            messagebox.showinfo('Focus plan selection','Select a placed plant or structure in the 2D plan first, or use the focus list.',parent=self);return
        visible=[i for i,o in enumerate(objects) if plan_images.is_visible(o) and
                 (self.app.structures_visible.get() or o['kind']!='Structure')]
        if idx not in visible:
            self.status.set('The selected object is hidden in this preview.');return
        project=self.app.visible_plan()
        try:
            o=project['objects'][visible.index(idx)]
            single=self.payload_builder({**project,'objects':[o]},self.models)['objects']
            if single and self.payload:
                index=self.payload['objects'].index(single[0])
                self.focus_index(index);return
        except (ValueError,KeyError,TypeError,IndexError):pass
        self.status.set('Selection not in this rendered scene. Refresh from plan, or select an object from the focus list.')

    def cancel_debounce(self):
        if self.debounce is not None:
            self.after_cancel(self.debounce);self.debounce=None

    def navigate(self):
        if self.live.get():self.changed()
        else:self.request_render()

    def mode_changed(self):
        self.cancel_debounce()
        if self.live.get():
            self.auto_button.state(['disabled'])
            if self.ready and not self.live_scene:
                self.live.set(False);self.auto_button.state(['!disabled'])
                self.status.set('Live geometry is not available. Refresh from plan to retry.');return
            self.changed()
        else:
            self.auto_button.state(['!disabled'])
            self.cancel_live_timers()
            if self.ready and self.auto.get():self.request_render()
            else:self.status.set('Still render mode — click Render view to update.')

    def changed(self,*_):
        self.cancel_debounce()
        if self.closed:return
        if self.rendered_key!=self.camera_key():self.save_button.state(['disabled'])
        if self.live.get():
            self.pending=None;self.showing_render=False
            self.last_navigation=time.monotonic()
            self.schedule_live(refine=True)
        elif self.auto.get():
            self.debounce=self.after(450,self.request_render)

    def cancel_live_timers(self):
        for name in ('live_after','refine_after'):
            timer=getattr(self,name)
            if timer is not None:
                try:self.after_cancel(timer)
                except tk.TclError:pass
                setattr(self,name,None)

    def schedule_live(self,refine=False):
        if self.closed or not self.ready or not self.live_scene or not self.live.get():return
        if self.live_after is None:self.live_after=self.after(12,self.draw_live)
        if refine:
            if self.refine_after is not None:self.after_cancel(self.refine_after)
            self.refine_after=self.after(190,self.refine_live)

    def refine_live(self):
        self.refine_after=None
        self.schedule_live()

    def draw_live(self):
        self.live_after=None
        if self.closed or not self.ready or not self.live_scene or not self.live.get() or self.showing_render:return
        f=self.view_frame()
        if not f:return
        cw,ch=self.canvas.winfo_width(),self.canvas.winfo_height()
        if min(cw,ch)<20:return
        moving=self.drag_start is not None or self.pan_start is not None or time.monotonic()-self.last_navigation<.15
        qw,qh,_=QUALITY[self.quality.get()]
        w=max(2,int(min(cw-8,(ch-8)*qw/qh,1120)));h=max(2,round(w*qh/qw))
        try:
            picture=self.live_scene.render(f,w,h,moving=moving)
            self.photo=ImageTk.PhotoImage(picture,master=self)
            cx,cy=cw//2,ch//2
            self.image_rect=(cx,cy,w,h)
            self.canvas.delete('all');self.canvas.create_image(cx,cy,image=self.photo)
            self.canvas.create_text(cx-w//2+10,cy-h//2+10,text='LIVE 3D · '+f'{self.zoom.get():.2f}×',
                                    fill='#e2f2eb',anchor='nw',font=('Sans',10,'bold'))
            if self.process is None:
                self.status.set(f'Live navigation · {self.live_scene.last_count:,} triangles drawn · approximate materials | Render view for full detail')
        except (OSError,ValueError,RuntimeError,tk.TclError) as e:
            self.live.set(False);self.auto_button.state(['!disabled'])
            self.status.set('Live preview unavailable: '+str(e)+'. Click Render view for full detail.')

    def camera_key(self):
        return (round(self.heading.get(),2)%360,round(self.elevation.get(),2),
                round(self.zoom.get(),4),self.quality.get(),
                tuple(round(x,6) for x in self.target) if self.target is not None else None)

    def refresh_scene(self):
        if self.closed:return
        if self.process is not None:
            self.status.set('Preview is busy. Wait for the current render, then refresh from plan.')
            return
        self.cancel_debounce();self.cancel_live_timers()
        data=self.app.guarded_config()
        if data is None:return
        self.exe=self.app.executable(data)
        if not self.exe:return
        try:
            self.models={k:v for k,v in data.get('models',{}).items() if v and Path(v).is_file()}
            payload,missing=preview_payload(self.app.visible_plan(),data.get('models',{}),self.payload_builder)
            self.payload=payload;self.meta=None;self.live_scene=None;self.rendered_key=None;self.showing_render=False;self.focus_ids=[];self.focus_combo.set('')
            self.focus_combo.configure(values=[])
            plants=[o for o in payload['objects'] if o['kind']=='Plant']
            associated=sum(bool(o.get('model')) for o in plants)
            hardscape=[o for o in payload['objects'] if o['kind'] in ('Structure','Image')]
            images=sum(bool(o.get('surface',{}).get('texture')) and not o.get('model') for o in hardscape)
            models_count=sum(bool(o.get('model')) for o in hardscape)
            missing_structures=[o['name'] for o in hardscape if o.get('structure_model_requested') and not o.get('model')]
            detail=f'{associated}/{len(plants)} placed plants have associated models · {models_count} structure GLBs · {images} hardscape artwork surfaces' 
            unlinked=sorted({o['name'] for o in plants if not o.get('model')} - set(missing))
            if unlinked:detail+=' · No linked model: '+', '.join(unlinked[:5])+('…' if len(unlinked)>5 else '')
            if missing_structures:detail+=' · Missing structure GLB (picture fallback): '+', '.join(missing_structures[:5])
            if missing:detail+=' · Missing files (shown as placeholders): '+', '.join(missing[:8])+('…' if len(missing)>8 else '')
            self.summary.set(detail)
            (self.folder/'plan.json').write_text(json.dumps(payload),encoding='utf-8')
            # Keep existing displayed image until new one succeeds, but invalidate cached angles.
            self.ready=False;self.pending=None;self.active_key=None
            self.current_image=None;self.image_rect=None;self.save_button.state(['disabled'])
            for file in self.cache.values():file.unlink(missing_ok=True)
            self.cache.clear();self.scene.unlink(missing_ok=True)
            (self.folder/'live_mesh.json.gz').unlink(missing_ok=True)
            self.start_job('build',[self.exe,'--background','--factory-startup','--python-exit-code','1',
                '--python',str(SCENE_WORKER),'--',str(self.folder/'plan.json'),str(self.scene),str(self.folder/'camera_meta.json'),str(self.folder/'live_mesh.json.gz')])
            self.status.set('Preparing models and live mesh cache (once per scene refresh)…')
        except (OSError,ValueError,KeyError,TypeError) as e:
            self.status.set('Unable to build preview: '+str(e))
            messagebox.showerror('3D preview',str(e),parent=self)

    def request_render(self):
        if self.closed:return
        self.cancel_debounce()
        key=self.camera_key()
        if self.process is not None:
            self.pending=key
            self.status.set('View change queued. Waiting for current background task…')
            return
        if not self.ready:
            self.refresh_scene();return
        self.pending=None
        if key in self.cache and self.cache[key].is_file():
            self.display(self.cache[key],key);self.status.set('Full-detail cached image · move the mouse controls to resume live navigation');return
        heading,elevation,zoom,quality,target=key
        w,h,samples=QUALITY[quality]
        options=dict(heading=heading,elevation=elevation,zoom=zoom,width=w,height=h,samples=samples,
                     bounds=self.meta['bounds'],target=target)
        self.render_seq+=1
        path=self.folder/f'view_{self.render_seq:06d}.png'
        path.unlink(missing_ok=True)
        try:
            config=self.folder/'camera.json';config.write_text(json.dumps(options),encoding='utf-8')
            self.active_key=key;self.active_path=path
            threads=max(1,min(8,os.cpu_count() or 2))
            self.start_job('render',[self.exe,'--background',str(self.scene),'--threads',str(threads),
                '--python-exit-code','1','--python',str(RENDER_WORKER),'--',str(config),str(path)])
            self.status.set(f'Rendering {quality.lower()} full-detail image in background…')
        except (OSError,ValueError) as e:
            self.status.set('Render could not start: '+str(e))

    def start_job(self,kind,args):
        if self.process is not None:raise RuntimeError('Preview task already running')
        log=self.folder/'preview.log'
        with log.open('w',encoding='utf-8') as f:
            self.process=subprocess.Popen(args,stdout=f,stderr=subprocess.STDOUT)
        self.job=kind;self.busybar.start(14);self.refresh_button.state(['disabled'])
        self.poll_id=self.after(250,self.poll)

    def poll(self):
        self.poll_id=None
        if self.closed or self.process is None:return
        code=self.process.poll()
        if code is None:
            self.poll_id=self.after(250,self.poll);return
        self.process=None;kind=self.job;self.job=None
        self.busybar.stop();self.refresh_button.state(['!disabled'])
        expected=self.scene if kind=='build' else self.active_path
        if code or not expected.is_file():
            self.pending=None
            if kind=='build':self.ready=False
            try:log=(self.folder/'preview.log').read_text(errors='replace')[-3500:]
            except OSError:log='No Blender log was available.'
            self.status.set('Preview failed. You can refresh and retry, or use the fast preview.')
            messagebox.showerror('Background Blender preview failed',log,parent=self)
            return
        if kind=='build':
            try:
                self.meta=json.loads((self.folder/'camera_meta.json').read_text(encoding='utf8'))
                if not self.meta.get('bounds'):raise ValueError('No visible geometry bounds.')
                self.populate_focus();self.sync_height()
            except (OSError,ValueError,KeyError,TypeError) as e:
                self.ready=False;self.status.set('Could not read preview bounds: '+str(e));return
            explicit=self.pending is not None
            self.ready=True;self.pending=None
            try:
                if Image is None:raise ImportError('Pillow not installed')
                self.live_scene=LiveScene(self.folder/'live_mesh.json.gz')
            except (OSError,ValueError,KeyError,ImportError) as e:
                self.live_scene=None;self.live.set(False);self.auto_button.state(['!disabled'])
                self.status.set('Live mesh could not load; rendering a full-detail still instead.')
            if self.live.get() and self.live_scene:
                self.changed()
                if explicit:self.request_render()
            else:self.request_render()
            return
        self.cache[self.active_key]=self.active_path
        # Limit disk growth when orbiting. Keep 24 recent rendered views.
        while len(self.cache)>24:
            old=next(iter(self.cache));p=self.cache.pop(old);p.unlink(missing_ok=True)
        # Never replace a moved live viewport with a completed stale still.
        if not self.live.get() or self.active_key==self.camera_key():
            self.display(self.active_path,self.active_key)
            self.status.set('Full-detail image ready · Save PNG or move to resume live navigation.')
        else:
            self.status.set('Earlier render finished. Current live camera is unchanged; Render view to update the PNG.')
        pending=self.pending;self.pending=None
        if pending is not None and pending!=self.active_key:self.request_render()

    def display(self,path,key):
        self.current_image=path;self.rendered_key=key;self.showing_render=True
        self.cancel_live_timers()
        self.save_button.state(['!disabled'] if key==self.camera_key() else ['disabled'])
        self.show_image()

    def show_image(self,event=None):
        if self.live.get() and self.live_scene and not self.showing_render:
            self.schedule_live();return
        if self.current_image is None or not self.current_image.is_file():return
        try:
            if Image is not None:
                with Image.open(self.current_image) as im:
                    picture=im.copy()
                # Keep the same on-screen framing as navigation, including Draft.
                cw,ch=self.canvas.winfo_width(),self.canvas.winfo_height()
                w=max(2,int(min(cw-8,(ch-8)*picture.width/picture.height,1120)))
                h=max(2,round(w*picture.height/picture.width))
                if picture.size!=(w,h):picture=picture.resize((w,h),Image.Resampling.LANCZOS)
                self.photo=ImageTk.PhotoImage(picture,master=self)
            else:
                photo=tk.PhotoImage(file=str(self.current_image),master=self)
                factor=max(1,(photo.width()+max(1,self.canvas.winfo_width()-8)-1)//max(1,self.canvas.winfo_width()-8),
                    (photo.height()+max(1,self.canvas.winfo_height()-8)-1)//max(1,self.canvas.winfo_height()-8))
                self.photo=photo.subsample(factor,factor)
            self.canvas.delete('all')
            cx,cy=self.canvas.winfo_width()//2,self.canvas.winfo_height()//2
            self.image_rect=(cx,cy,self.photo.width(),self.photo.height())
            self.canvas.create_image(cx,cy,image=self.photo)
        except (OSError,tk.TclError,ValueError) as e:
            self.status.set('Could not display rendered PNG: '+str(e))

    def save_png(self):
        if self.current_image is None or not self.current_image.is_file() or self.rendered_key!=self.camera_key():
            messagebox.showinfo('No current full-detail image','Click Render view to render the current camera, then Save PNG.',parent=self);return
        dest=filedialog.asksaveasfilename(parent=self,defaultextension='.png',initialfile='Landscape_preview.png',filetypes=[('PNG image','*.png')])
        if dest:
            try:shutil.copyfile(self.current_image,dest);self.status.set('Saved '+dest)
            except OSError as e:messagebox.showerror('Save PNG',str(e),parent=self)

    def cleanup(self):
        if self.closed:return
        self.closed=True;self.cancel_live_timers()
        for timer in (self.poll_id,self.debounce):
            if timer is not None:
                try:self.after_cancel(timer)
                except tk.TclError:pass
        if self.process is not None and self.process.poll() is None:
            try:
                self.process.terminate();self.process.wait(timeout=1)
            except subprocess.TimeoutExpired:
                self.process.kill();self.process.wait()
            except OSError:pass
        self.temp.cleanup()

    def close(self):
        self.cleanup();self.destroy()

    def on_destroy(self,event):
        if event.widget is self:self.cleanup()
