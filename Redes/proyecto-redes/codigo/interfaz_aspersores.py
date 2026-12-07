# -*- coding: utf-8 -*-
"""Interfaz de escritorio para ESP32 + DHT11 + MQTT. El histórico Excel corre aparte."""
import os, sys, time, socket, queue, subprocess
from pathlib import Path
from datetime import datetime, timedelta
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
import paho.mqtt.client as mqtt
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter
import matplotlib
matplotlib.use('TkAgg')
from matplotlib.figure import Figure
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg

HERE=Path(__file__).resolve().parent
DEFAULT_XLSX=HERE/'historial_aspersores_5min.xlsx'
PROJECT='bodega'; INTERVAL=300; REFRESH=500
ASPERSOR_ID='aspersor01'; HIST=1.5; RISE_C=4.0; RISE_S=20; RETRY_S=6
LEVEL_COLORS={'normal':'#2b8a3e','alerta':'#e67700','alarma':'#c92a2a'}

def local_ip():
    s=socket.socket(socket.AF_INET,socket.SOCK_DGRAM)
    try: s.connect(('192.0.2.1',80)); return s.getsockname()[0]
    except OSError: return '192.168.1.100'
    finally: s.close()

class Rules:
    """Misma lógica que reglas.py: niveles normal/alerta/alarma con histéresis y subida rápida."""
    def __init__(self,alerta=29.0,alarma=32.0): self.alerta=alerta; self.alarma=alarma
    def level(self,t,prev,samples=()):
        if t is None: return prev
        if t>=self.alarma or (prev=='alarma' and t>self.alarma-HIST): return 'alarma'
        recent=[v for ts,v in samples if (samples[-1][0]-ts).total_seconds()<=RISE_S] if samples else []
        rising=bool(recent) and t-min(recent)>=RISE_C
        if t>=self.alerta or (prev in ('alerta','alarma') and t>self.alerta-HIST) or rising: return 'alerta'
        return 'normal'

class Zone:
    def __init__(self,n):
        self.name=n; self.temp=None; self.hum=None; self.node='desconocido'; self.sprinkler='desconocido'; self.alert='sin datos'; self.seen=None; self.level='normal'; self.last_cmd=0.0
        self.samples=[]; self.window_t=[]; self.window_h=[]
        p=f'{PROJECT}/{n}/'
        self.topics={'Temperatura':p+'sensor01/temperatura','Humedad':p+'sensor01/humedad','Nodo':p+'sensor01/estado','Aspersor':p+'aspersor01/estado','Alerta':p+'alerta','Comando aspersor':p+'aspersor01/comando'}

class History:
    HEAD=['Fecha/hora corte','Zona','Temperatura final °C','Media 5 min °C','Mínima °C','Máxima °C','Humedad final %','Media humedad %','Aspersor','Nodo','SSID','Tópico temperatura','Tópico humedad']
    def __init__(self,path): self.path=Path(path)
    def append(self,rows):
        if self.path.exists():
            wb=load_workbook(self.path); ws=wb['Historial_5min']
        else:
            self.path.parent.mkdir(parents=True,exist_ok=True); wb=Workbook(); ws=wb.active; ws.title='Historial_5min'; ws.append(self.HEAD)
            for c in ws[1]: c.font=Font(bold=True,color='FFFFFF'); c.fill=PatternFill('solid',fgColor='17365D'); c.alignment=Alignment(wrap_text=True)
        for r in rows: ws.append(r)
        ws.freeze_panes='A2'; ws.auto_filter.ref=ws.dimensions
        for i,w in enumerate([22,14,19,18,14,14,17,18,16,14,22,42,38],1): ws.column_dimensions[get_column_letter(i)].width=w
        wb.save(self.path)
    def read(self):
        if not self.path.exists(): return []
        wb=load_workbook(self.path,read_only=True,data_only=True); ws=wb['Historial_5min']; data=list(ws.iter_rows(values_only=True)); wb.close(); return data[1:]

class App(tk.Tk):
    def __init__(self):
        super().__init__(); self.title('Centro de monitoreo · Aspersores IoT'); self.geometry('1360x850'); self.minsize(1050,700); self.configure(bg='#edf3f8')
        self.q=queue.Queue(); self.client=None; self.zones={}; self.connected=False; self.last_cut=time.monotonic()
        self.ssid=tk.StringVar(); self.password=tk.StringVar(); self.com=tk.StringVar(value='COM5'); self.esp_ip=tk.StringVar(value=local_ip()); self.broker=tk.StringVar(value='127.0.0.1'); self.port=tk.StringVar(value='1883'); self.zone=tk.StringVar(value='zona1'); self.xlsx=tk.StringVar(value=str(DEFAULT_XLSX))
        self.broker_status=tk.StringVar(value='Desconectado'); self.wifi_status=tk.StringVar(value='Sin configurar'); self.node_status=tk.StringVar(value='Sin datos'); self.sprinkler_status=tk.StringVar(value='Sin datos'); self.temp=tk.StringVar(value='— °C'); self.hum=tk.StringVar(value='— %'); self.mean=tk.StringVar(value='— °C'); self.trend=tk.StringVar(value='Esperando lecturas'); self.alert=tk.StringVar(value='SIN DATOS'); self.topic_text=tk.StringVar(value='Esperando datos MQTT'); self.msg=tk.StringVar(value='Listo. Configura Wi-Fi y conecta Mosquitto.'); self.rules=Rules(); self.thr_a=tk.StringVar(value='29'); self.thr_b=tk.StringVar(value='32'); self.thr_info=tk.StringVar(value='Umbrales: alerta 29 °C · alarma 32 °C'); self.auto=tk.BooleanVar(value=True)
        self._style(); self._ui(); self.protocol('WM_DELETE_WINDOW',self.close); self.after(REFRESH,self.drain); self.after(1000,self.tick)
    def _style(self):
        st=ttk.Style(self)
        try: st.theme_use('clam')
        except tk.TclError: pass
        st.configure('TFrame',background='#edf3f8'); st.configure('Card.TFrame',background='white'); st.configure('TLabel',background='#edf3f8',foreground='#24384b',font=('Segoe UI',10)); st.configure('Title.TLabel',font=('Segoe UI',19,'bold'),foreground='#132b40'); st.configure('CardTitle.TLabel',background='white',foreground='#637789',font=('Segoe UI',9,'bold')); st.configure('Metric.TLabel',background='white',foreground='#123d5a',font=('Segoe UI',20,'bold')); st.configure('Treeview',rowheight=25)
    def _ui(self):
        head=ttk.Frame(self,padding=14); head.pack(fill='x'); ttk.Label(head,text='CENTRO DE MONITOREO · SISTEMA DE ASPERSORES IoT',style='Title.TLabel').pack(side='left'); ttk.Label(head,text='ESP32 · DHT11 · MQTT').pack(side='right')
        nb=ttk.Notebook(self); nb.pack(fill='both',expand=True,padx=12,pady=5); live=ttk.Frame(nb,padding=10); hist=ttk.Frame(nb,padding=10); nb.add(live,text='Monitoreo en vivo'); nb.add(hist,text='Historial cada 5 minutos')
        cfg=ttk.LabelFrame(live,text='Configuración Wi-Fi / MQTT',padding=9); cfg.pack(fill='x',pady=(0,8))
        items=[('SSID Wi-Fi 2.4 GHz',self.ssid,20,False),('Contraseña',self.password,20,True),('Puerto COM',self.com,9,False),('IP LAN de esta PC para ESP32',self.esp_ip,18,False),('Broker MQTT en esta PC',self.broker,15,False),('Puerto',self.port,7,False),('Zona',self.zone,10,False)]
        for i,(lab,var,w,secret) in enumerate(items):
            f=ttk.Frame(cfg); f.grid(row=i//4,column=i%4,sticky='ew',padx=5,pady=3); ttk.Label(f,text=lab).pack(anchor='w'); ttk.Entry(f,textvariable=var,width=w,show='•' if secret else '').pack(fill='x')
        for i in range(4): cfg.columnconfigure(i,weight=1)
        btn=ttk.Frame(cfg); btn.grid(row=2,column=0,columnspan=4,sticky='w',padx=5,pady=5)
        ttk.Button(btn,text='Enviar Wi-Fi al ESP32 por USB',command=self.deploy).pack(side='left',padx=(0,8)); ttk.Button(btn,text='Conectar MQTT',command=self.connect).pack(side='left',padx=8); ttk.Button(btn,text='Desconectar',command=self.disconnect).pack(side='left',padx=8); ttk.Label(btn,text='El ESP32 necesita 2.4 GHz y USB conectado para recibir la configuración.').pack(side='left',padx=10)
        cards=ttk.Frame(live); cards.pack(fill='x',pady=4)
        for i in range(4): cards.columnconfigure(i,weight=1)
        self.card(cards,0,'BROKER',self.broker_status); self.card(cards,1,'RED CONFIGURADA',self.wifi_status); self.card(cards,2,'NODO ESP32',self.node_status); self.card(cards,3,'ASPERSOR',self.sprinkler_status)
        cards2=ttk.Frame(live); cards2.pack(fill='x',pady=4)
        for i in range(4): cards2.columnconfigure(i,weight=1)
        self.card(cards2,0,'TEMPERATURA ACTUAL',self.temp,True); self.card(cards2,1,'HUMEDAD',self.hum,True); self.card(cards2,2,'MEDIA HORA ACTUAL',self.mean,True); self.card(cards2,3,'TENDENCIA',self.trend,True)
        bottom=ttk.Frame(live); bottom.pack(fill='both',expand=True,pady=6); plot=ttk.LabelFrame(bottom,text='Temperatura en tiempo real',padding=5); plot.pack(side='left',fill='both',expand=True,padx=(0,8)); self.fig=Figure(figsize=(8,4),dpi=95); self.ax=self.fig.add_subplot(111); self.ax.set_ylabel('°C'); self.ax.set_xlabel('Hora'); self.ax.grid(True,alpha=.25); self.canvas=FigureCanvasTkAgg(self.fig,master=plot); self.canvas.get_tk_widget().pack(fill='both',expand=True)
        side=ttk.LabelFrame(bottom,text='Estado y tópicos de la zona',padding=10); side.pack(side='right',fill='y'); self.alert_label=ttk.Label(side,textvariable=self.alert,font=('Segoe UI',15,'bold'),foreground='#6c7a89'); self.alert_label.pack(anchor='w',pady=(0,2)); ttk.Label(side,textvariable=self.thr_info).pack(anchor='w'); self._controls(side); ttk.Label(side,textvariable=self.topic_text,justify='left',wraplength=300).pack(anchor='w'); ttk.Separator(side).pack(fill='x',pady=10); ttk.Label(side,text='Excel histórico de 5 minutos').pack(anchor='w'); ttk.Entry(side,textvariable=self.xlsx,width=38).pack(fill='x',pady=3); ttk.Button(side,text='Elegir Excel',command=self.pick_xlsx).pack(anchor='w')
        top=ttk.Frame(hist); top.pack(fill='x',pady=5); ttk.Label(top,text='Archivo:').pack(side='left'); ttk.Entry(top,textvariable=self.xlsx,width=55).pack(side='left',padx=5); ttk.Button(top,text='Examinar',command=self.pick_xlsx).pack(side='left'); ttk.Label(top,text='Zona:').pack(side='left',padx=(15,4)); self.hist_zone=tk.StringVar(value='Todas'); self.zone_box=ttk.Combobox(top,textvariable=self.hist_zone,values=['Todas','zona1'],width=12,state='readonly'); self.zone_box.pack(side='left'); ttk.Button(top,text='Consultar',command=self.load_history).pack(side='left',padx=8); ttk.Button(top,text='Abrir Excel',command=self.open_xlsx).pack(side='left')
        cols=('fecha','zona','final','media','min','max','hum','hum_media','aspersor','nodo'); self.tree=ttk.Treeview(hist,columns=cols,show='headings',height=12); names=['Fecha/hora','Zona','Temp. final','Media 5 min','Mínima','Máxima','Humedad','Media hum.','Aspersor','Nodo']; widths=[155,70,90,95,75,75,90,95,90,80]
        for c,n,w in zip(cols,names,widths): self.tree.heading(c,text=n); self.tree.column(c,width=w,anchor='center')
        self.tree.pack(fill='both',expand=True); self.hfig=Figure(figsize=(9,2.7),dpi=95); self.hax=self.hfig.add_subplot(111); self.hax.set_title('Histórico de temperatura (promedio de cada intervalo)'); self.hax.set_ylabel('°C'); self.hax.grid(True,alpha=.25); self.hcanvas=FigureCanvasTkAgg(self.hfig,master=hist); self.hcanvas.get_tk_widget().pack(fill='both',expand=True,pady=6)
        ttk.Label(self,textvariable=self.msg,anchor='w',padding=7,background='#dce7f0').pack(fill='x',side='bottom')
    def card(self,parent,col,title,var,metric=False):
        f=ttk.Frame(parent,style='Card.TFrame',padding=10); f.grid(row=0,column=col,sticky='nsew',padx=4); ttk.Label(f,text=title,style='CardTitle.TLabel').pack(anchor='w'); ttk.Label(f,textvariable=var,style='Metric.TLabel' if metric else 'TLabel',wraplength=260).pack(anchor='w',pady=5)
    def deploy(self):
        ssid=self.ssid.get().strip(); com=self.com.get().strip(); ip=self.esp_ip.get().strip()
        if not ssid or not com or not ip: messagebox.showwarning('Datos faltantes','Escribe SSID, puerto COM e IP LAN de esta PC.'); return
        try: port=int(self.port.get())
        except ValueError: messagebox.showerror('Puerto','El puerto MQTT debe ser numérico.'); return
        zone=self.zone.get().strip() or 'zona1'
        # PERIODO_S se conserva en 1 segundo, igual que el settings.py subido. No se altera el loop de lectura.
        text=f'''# Configuración generada por la interfaz. Contiene credenciales privadas.\nWIFI_SSID = {ssid!r}\nWIFI_PASS = {self.password.get()!r}\nBROKER_IP = {ip!r}\nBROKER_PORT = {port}\nMQTT_USER = None\nMQTT_PASS = None\nZONA = {zone!r}\nSENSOR = "sensor01"\nASPERSOR = "aspersor01"\nPIN_DHT = 4\nPIN_LED_LOCAL = 2\nPIN_LED_ASPERSOR = 5\nPERIODO_S = 1\nUMBRAL_ALERTA = {self.rules.alerta}\nUMBRAL_ALARMA = {self.rules.alarma}\nHISTERESIS = 1.0\n'''
        settings=HERE/'settings.py'; settings.write_text(text,encoding='utf-8'); self.msg.set('Copiando settings.py al ESP32…')
        try:
            a=subprocess.run([sys.executable,'-m','mpremote','connect',com,'fs','cp',str(settings),':settings.py'],capture_output=True,text=True,timeout=25)
            if a.returncode: raise RuntimeError(a.stderr or a.stdout)
            b=subprocess.run([sys.executable,'-m','mpremote','connect',com,'reset'],capture_output=True,text=True,timeout=20)
            if b.returncode: raise RuntimeError(b.stderr or b.stdout)
            self.wifi_status.set(ssid+' · enviado al ESP32'); self.msg.set('Configuración enviada; el ESP32 se reinició e intentará conectarse.')
            messagebox.showinfo('Listo','Se copió settings.py y se reinició el ESP32. Ahora conecta MQTT en esta interfaz.')
        except FileNotFoundError: messagebox.showerror('Falta mpremote','Ejecuta: python -m pip install -r requirements.txt')
        except Exception as e: messagebox.showerror('No se pudo configurar',str(e))
    def connect(self):
        self.disconnect()
        try:
            self.client=mqtt.Client(mqtt.CallbackAPIVersion.VERSION2,client_id='gui_aspersores'); self.client.on_connect=self.on_connect; self.client.on_disconnect=self.on_disconnect; self.client.on_message=self.on_message
            self.client.connect(self.broker.get().strip(),int(self.port.get()),keepalive=30); self.client.loop_start(); self.broker_status.set('Conectando…')
        except Exception as e: self.client=None; messagebox.showerror('MQTT',str(e))
    def disconnect(self):
        if self.client:
            try: self.client.loop_stop(); self.client.disconnect()
            except Exception: pass
        self.client=None; self.connected=False; self.broker_status.set('Desconectado')
    def on_connect(self,c,u,f,rc,p):
        if rc.is_failure: self.q.put(('broker','Conexión rechazada')); return
        c.subscribe([(f'{PROJECT}/+/+/temperatura',0),(f'{PROJECT}/+/+/humedad',0),(f'{PROJECT}/+/+/estado',1),(f'{PROJECT}/+/alerta',1),(f'{PROJECT}/sistema/umbrales/+',1)]); self.q.put(('ok',None))
    def on_disconnect(self,c,u,flags,rc,p): self.q.put(('broker','Broker desconectado'))
    def on_message(self,c,u,m): self.q.put(('mqtt',(m.topic,m.payload.decode(errors='replace').strip())))
    def drain(self):
        changed=False
        while True:
            try: kind,data=self.q.get_nowait()
            except queue.Empty: break
            if kind=='ok': self.connected=True; self.broker_status.set('Conectado a Mosquitto'); self.msg.set('Broker conectado; escuchando bodega/#.')
            elif kind=='broker': self.connected=False; self.broker_status.set(data); self.msg.set(data)
            else: self.update_message(*data); changed=True
        if changed: self.refresh()
        self.after(REFRESH,self.drain)
    def update_message(self,topic,payload):
        p=topic.split('/')
        if len(p)<3 or p[0]!=PROJECT: return
        if p[1]=='sistema': self.thresholds_from_broker(p,payload); return
        z=self.zones.setdefault(p[1],Zone(p[1])); now=datetime.now()
        try:
            if len(p)==4 and p[2]=='sensor01' and p[3]=='temperatura':
                v=float(payload); z.temp=v; z.seen=now; z.samples.append((now,v)); z.samples=[x for x in z.samples if x[0]>=now-timedelta(hours=1)][-600:]; z.window_t.append(v); z.node='online'; self.evaluate(z)
            elif len(p)==4 and p[2]=='sensor01' and p[3]=='humedad':
                v=float(payload); z.hum=v; z.seen=now; z.window_h.append(v)
            elif len(p)==4 and p[3]=='estado':
                if p[2]=='sensor01': z.node=payload.lower()
                elif p[2].startswith('aspersor'): z.sprinkler=payload.lower()
            elif len(p)==3 and p[2]=='alerta': z.alert=payload.lower()
        except ValueError: return
        vals=list(self.zone_box['values']);
        if p[1] not in vals: self.zone_box['values']=vals+[p[1]]
    def refresh(self):
        name=self.zone.get().strip() or 'zona1'; z=self.zones.get(name) or (next(iter(self.zones.values())) if self.zones else None)
        if not z: return
        self.temp.set('— °C' if z.temp is None else f'{z.temp:.1f} °C'); self.hum.set('— %' if z.hum is None else f'{z.hum:.1f} %'); self.node_status.set(z.node.upper()); self.sprinkler_status.set(z.sprinkler.upper()); self.alert.set('SIN DATOS' if z.temp is None else 'NIVEL: '+z.level.upper()); self.alert_label.configure(foreground='#6c7a89' if z.temp is None else LEVEL_COLORS[z.level])
        self.wifi_status.set((self.ssid.get().strip() or 'SSID no indicado')+' · '+z.node)
        hour=datetime.now().replace(minute=0,second=0,microsecond=0); vals=[v for t,v in z.samples if t>=hour]; self.mean.set(f'{sum(vals)/len(vals):.1f} °C' if vals else '— °C')
        if len(z.samples)>1:
            d=z.samples[-1][1]-z.samples[-2][1]; self.trend.set(f'↑ Subiendo {d:+.1f} °C' if d>0 else f'↓ Bajando {d:+.1f} °C' if d<0 else '→ Estable')
        self.topic_text.set('Zona: '+z.name+'\n'+'\n'.join(f'{k}:\n{v}' for k,v in z.topics.items())+f'\n\nAlerta publicada por reglas.py: {z.alert}')
        self.ax.clear(); self.ax.set_ylabel('Temperatura (°C)'); self.ax.set_xlabel('Hora'); self.ax.grid(True,alpha=.25)
        for zn,zz in self.zones.items():
            if zz.samples: self.ax.plot([x[0] for x in zz.samples],[x[1] for x in zz.samples],label=zn)
        if self.zones: self.ax.legend(loc='upper left')
        self.fig.autofmt_xdate(); self.fig.tight_layout(); self.canvas.draw_idle()
    def tick(self):
        now=datetime.now()
        for z in self.zones.values():
            if z.seen and (now-z.seen).total_seconds()>10 and z.node=='online': z.node='sin datos'
            if z.level=='alarma' and self.auto.get() and z.sprinkler!='abierto' and z.node=='online' and time.monotonic()-z.last_cmd>RETRY_S: self.command(z.name,'abrir')
        if self.zones: self.refresh()
        if time.monotonic()-self.last_cut>=INTERVAL: self.save_cut(); self.last_cut=time.monotonic()
        self.after(1000,self.tick)
    def save_cut(self):
        stamp=datetime.now().strftime('%Y-%m-%d %H:%M:%S'); rows=[]
        for z in self.zones.values():
            if not z.window_t: continue
            ts=z.window_t; hs=z.window_h
            rows.append([stamp,z.name,z.temp,round(sum(ts)/len(ts),2),min(ts),max(ts),z.hum,round(sum(hs)/len(hs),2) if hs else None,z.sprinkler,z.node,self.ssid.get().strip(),z.topics['Temperatura'],z.topics['Humedad']])
        if rows:
            try:
                History(self.xlsx.get()).append(rows)
                for z in self.zones.values(): z.window_t.clear(); z.window_h.clear()
                self.msg.set('Corte de 5 minutos guardado en '+self.xlsx.get())
            except PermissionError: self.msg.set('No se pudo guardar: cierra el Excel abierto y espera al siguiente corte.')
            except Exception as e: self.msg.set('Error guardando Excel: '+str(e))
    def pick_xlsx(self):
        p=filedialog.asksaveasfilename(defaultextension='.xlsx',filetypes=[('Excel','*.xlsx')],initialfile=Path(self.xlsx.get()).name)
        if p: self.xlsx.set(p)
    def load_history(self):
        try:
            rows=History(self.xlsx.get()).read(); zone=self.hist_zone.get(); rows=[r for r in rows if zone=='Todas' or str(r[1])==zone]
            for item in self.tree.get_children(): self.tree.delete(item)
            for r in rows: self.tree.insert('','end',values=[r[0],r[1],r[2],r[3],r[4],r[5],r[6],r[7],r[8],r[9]])
            self.hax.clear(); self.hax.set_title('Temperatura histórica (media de cada bloque de 5 min)'); self.hax.set_ylabel('°C'); self.hax.grid(True,alpha=.25); groups={}
            for r in rows:
                if r[0] is not None and r[3] is not None: groups.setdefault(str(r[1]),[]).append((str(r[0]),float(r[3])))
            for zn,arr in groups.items(): self.hax.plot([a[0] for a in arr],[a[1] for a in arr],marker='o',label=zn)
            if groups: self.hax.legend()
            self.hax.tick_params(axis='x',labelrotation=35,labelsize=8); self.hfig.tight_layout(); self.hcanvas.draw_idle(); self.msg.set(f'Historial consultado: {len(rows)} registros.')
        except Exception as e: messagebox.showerror('Historial',str(e))
    def open_xlsx(self):
        p=Path(self.xlsx.get())
        if not p.exists(): messagebox.showinfo('Sin historial','Aún no se crea el Excel; espera el primer corte de 5 minutos.'); return
        try:
            if sys.platform.startswith('win'): os.startfile(p)
            elif sys.platform=='darwin': subprocess.Popen(['open',str(p)])
            else: subprocess.Popen(['xdg-open',str(p)])
        except Exception as e: messagebox.showerror('Excel',str(e))
    def _controls(self,parent):
        box=ttk.LabelFrame(parent,text='Umbrales y aspersor',padding=6); box.pack(fill='x',pady=6)
        row=ttk.Frame(box); row.pack(fill='x')
        ttk.Label(row,text='Alerta °C').grid(row=0,column=0,sticky='w'); ttk.Entry(row,textvariable=self.thr_a,width=6).grid(row=0,column=1,padx=4)
        ttk.Label(row,text='Alarma °C').grid(row=0,column=2,sticky='w',padx=(8,0)); ttk.Entry(row,textvariable=self.thr_b,width=6).grid(row=0,column=3,padx=4)
        ttk.Button(row,text='Aplicar',command=self.apply_thresholds).grid(row=0,column=4,padx=4)
        ttk.Checkbutton(box,text='Abrir/cerrar el aspersor automáticamente',variable=self.auto).pack(anchor='w',pady=(6,2))
        b=ttk.Frame(box); b.pack(fill='x')
        ttk.Button(b,text='Abrir aspersor',command=lambda:self.command_selected('abrir')).pack(side='left',padx=(0,6))
        ttk.Button(b,text='Cerrar aspersor',command=lambda:self.command_selected('cerrar')).pack(side='left')
    def _thr_text(self): self.thr_info.set(f'Umbrales: alerta {self.rules.alerta:g} °C · alarma {self.rules.alarma:g} °C')
    def thresholds_from_broker(self,p,payload):
        if len(p)!=4 or p[2]!='umbrales' or p[3] not in ('alerta','alarma'): return
        try: v=float(payload)
        except ValueError: return
        setattr(self.rules,p[3],v); (self.thr_a if p[3]=='alerta' else self.thr_b).set(f'{v:g}'); self._thr_text()
        for z in self.zones.values(): self.evaluate(z)
    def apply_thresholds(self):
        try: a=float(self.thr_a.get().replace(',','.')); b=float(self.thr_b.get().replace(',','.'))
        except ValueError: messagebox.showerror('Umbrales','Escribe números válidos, por ejemplo 29 y 32.'); return
        if a>=b: messagebox.showerror('Umbrales','El umbral de alerta debe ser menor que el de alarma.'); return
        self.rules.alerta,self.rules.alarma=a,b; self._thr_text()
        if self.client and self.connected:
            self.client.publish(f'{PROJECT}/sistema/umbrales/alerta',f'{a:g}',qos=1,retain=True); self.client.publish(f'{PROJECT}/sistema/umbrales/alarma',f'{b:g}',qos=1,retain=True)
            self.msg.set(f'Umbrales {a:g} / {b:g} °C enviados al broker (ESP32 y reglas.py los aplican).')
        else: self.msg.set('Umbrales aplicados solo en la interfaz: conecta MQTT para enviarlos al ESP32 y a reglas.py.')
        for z in self.zones.values(): self.evaluate(z)
    def command(self,zone,order):
        if not (self.client and self.connected): self.msg.set('No se envió el comando: la interfaz no está conectada al broker.'); return False
        z=self.zones.get(zone)
        if z: z.last_cmd=time.monotonic()
        self.client.publish(f'{PROJECT}/{zone}/{ASPERSOR_ID}/comando',order,qos=1); return True
    def command_selected(self,order):
        zone=self.zone.get().strip() or 'zona1'
        if self.command(zone,order): self.msg.set(f'Comando "{order}" enviado a {zone}.')
    def evaluate(self,z):
        new=self.rules.level(z.temp,z.level,z.samples)
        if new==z.level: return
        old,z.level=z.level,new; txt=f'{z.name}: {old.upper()} → {new.upper()} ({z.temp:.1f} °C, umbrales {self.rules.alerta:g}/{self.rules.alarma:g})'
        if self.auto.get():
            if new=='alarma' and z.sprinkler!='abierto' and self.command(z.name,'abrir'): txt+=' · aspersor: ABRIR'
            elif new=='normal' and z.sprinkler=='abierto' and self.command(z.name,'cerrar'): txt+=' · aspersor: CERRAR'
        self.msg.set(txt)
    def close(self): self.disconnect(); self.destroy()

if __name__=='__main__': App().mainloop()
