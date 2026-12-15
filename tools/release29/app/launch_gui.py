"""Standalone B29 entry. The public host passes its root as argv[1]."""
import json,os,queue,sys,threading,tkinter as tk
from pathlib import Path
from tkinter import filedialog,ttk,messagebox
from types import SimpleNamespace
from build29 import build, OUTPUT, VERSION

FIELDS={'apk':('日服 2.9 APK','*.apk'),'obb':('日服 190 OBB','*.obb'),
        'cn':('国服 2.9 资源目录',None),'sup':('B29 补充包','*.zip'),'out':('输出目录',None)}

class Window:
    def __init__(self,root,base):
        self.base=base
        self.root=root
        self.path=base/'user-data/settings-bh2019.local.json'
        self.events=queue.Queue()
        self.running=False
        root.title(f'崩坏3·2019 独立版  |  B29-V{VERSION}')
        root.geometry('790x510')
        root.minsize(700,490)
        root.configure(bg='#f3f6fb')
        header=tk.Frame(root,bg='#142c49',padx=26,pady=17)
        header.pack(fill='x')
        tk.Label(header,text='崩坏3·2019 独立版',fg='white',bg='#142c49',
                 font=('Microsoft YaHei UI',17,'bold')).pack(side='left')
        tk.Label(header,text=f'B29-V{VERSION}    /    A32 + X86',bg='#142c49',fg='#9adffe').pack(side='right')
        body=tk.Frame(root,bg='#f3f6fb',padx=24,pady=12)
        body.pack(fill='both',expand=True)
        body.columnconfigure(1,weight=1)
        tk.Label(body,text='选择原始安装包和资源。国服目录可直接选择包含 Data、assets、StreamingAsb 的 files 文件夹。',
                 bg='#f3f6fb',fg='#415674').grid(row=0,columnspan=3,sticky='w',pady=(0,10))
        self.values={}
        try:
            saved=json.loads(self.path.read_bytes())
            if not isinstance(saved,dict):saved={}
        except (OSError,ValueError):saved={}
        for i,(key,(label,pattern)) in enumerate(FIELDS.items(),1):
            tk.Label(body,text=label,bg='#f3f6fb',fg='#162e48').grid(row=i,column=0,sticky='w',pady=8)
            v=self.values[key]=tk.StringVar(value=saved.get(key,''))
            ttk.Entry(body,textvariable=v).grid(row=i,column=1,sticky='ew',padx=12,ipady=3)
            ttk.Button(body,text='选择…',command=lambda k=key:self.pick(k)).grid(row=i,column=2)
        self.bar=ttk.Progressbar(body,maximum=5)
        self.bar.grid(row=6,columnspan=3,sticky='ew',pady=(15,8))
        self.status=tk.StringVar(value='一次生成 A32、X86 两份 APK 和共用资源包。请保留 user-data 下的本地签名，供日后覆盖安装。')
        tk.Label(body,textvariable=self.status,bg='#f3f6fb',fg='#23527e',anchor='w',justify='left',
                 wraplength=625).grid(row=7,columnspan=3,sticky='ew')
        self.start=ttk.Button(body,text='开始构建',command=self.submit)
        self.start.grid(row=8,column=2,pady=13,ipady=4)
        self.open=ttk.Button(body,text='打开输出目录',command=self.open_output,state='disabled')
        self.open.grid(row=8,column=0,sticky='w',ipady=4)
        self.copy=ttk.Button(body,text='复制输出路径',command=self.copy_output,state='disabled')
        self.copy.grid(row=8,column=1,sticky='w',padx=12,ipady=4)
        root.protocol('WM_DELETE_WINDOW',self.close)

    def open_output(self):
        try:
            os.startfile(self.destination)
        except OSError as error:
            messagebox.showwarning('构建已完成',
                f'无法打开输出目录。请点击「复制输出路径」，或改用较短的输出目录。\n{self.destination}\n{error}')

    def copy_output(self):
        try:
            self.root.clipboard_clear()
            self.root.clipboard_append(self.destination)
            self.status.set('已复制输出路径。')
        except tk.TclError:
            messagebox.showwarning('无法复制路径',self.destination)

    def close(self):
        if self.running:messagebox.showinfo('正在构建','请等待本次构建完成。')
        else:self.root.destroy()

    def pick(self,key):
        label,pattern=FIELDS[key]
        name=filedialog.askopenfilename(title=label,filetypes=[(label,pattern)]) if pattern else filedialog.askdirectory(title=label)
        if name:self.values[key].set(name)

    def submit(self):
        if self.running:return
        entries={k:v.get().strip().strip('"') for k,v in self.values.items()}
        if not all(entries.values()):
            messagebox.showwarning('缺少输入','请填写所有路径。')
            return
        self.running=True
        self.start.configure(state='disabled')
        self.open.configure(state='disabled')
        self.copy.configure(state='disabled')
        self.status.set('正在检查输入和补充包…')
        self.bar['value']=0
        def run():
            try:
                self.path.parent.mkdir(parents=True,exist_ok=True)
                self.path.write_text(json.dumps(entries,ensure_ascii=False,indent=2),'utf8')
                build(SimpleNamespace(base=self.base,**{k:Path(v) for k,v in entries.items()}),
                      lambda text:self.events.put(('progress',text)))
                self.events.put(('done',entries['out']))
            except Exception as e:self.events.put(('error',str(e)))
        threading.Thread(target=run).start()
        self.poll()

    def poll(self):
        while not self.events.empty():
            kind,text=self.events.get()
            if kind=='progress':
                self.status.set(text)
                if text[:1].isdigit():self.bar['value']=int(text[0])-1
                continue
            self.start.configure(state='normal')
            self.running=False
            if kind=='error':
                self.status.set('构建失败，请检查输入。')
                messagebox.showerror('构建失败',text)
            else:
                self.destination=str(Path(text)/OUTPUT)
                self.status.set('手机安装 A32，模拟器安装 X86。两端均导入 client-resources.zip。')
                self.open.configure(state='normal')
                self.copy.configure(state='normal')
                self.bar['value']=5
        if self.running:self.root.after(150,self.poll)

if __name__=='__main__':
    root=tk.Tk()
    Window(root,Path(sys.argv[1]).resolve())
    root.mainloop()

