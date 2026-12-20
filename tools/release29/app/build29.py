"""B29 offline assembler for Builder host_api 1."""
import argparse, hashlib, io, json, os, secrets, shutil, struct, subprocess, tempfile
from pathlib import Path
from zipfile import ZipFile, ZipInfo
from contextlib import ExitStack
from render import render

APP = Path(__file__).resolve().parent
VERSION='0.3.0'
OUTPUT=f'B29-v{VERSION}'
APK=f'BH2019-LOCRENASCI-B29-v{VERSION}-A32.apk'
X86=APK.replace('-A32.apk','-X86.apk')
MEDIA='client-resources.zip'
def require(condition, msg):
    if not condition:
        raise ValueError(msg)

def sha(data):
    return hashlib.sha256(data).hexdigest()

def filehash(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()

def check(data,digest,name):
    require(sha(data)==digest, 'SHA-256 不匹配 '+name)
    return data

def unique(archive):
    names=archive.namelist()
    require(len(names)==len(set(names)), '压缩包内有重名文件 '+str(archive.filename))
    return archive

def verify_sup(sup,plan):
    require(sup.getinfo('supplements.json').file_size<2**20,'补充包清单异常')
    raw=sup.read('supplements.json')
    require(sha(raw)==plan['supplements'], '请使用与主包同版的 B29 V'+VERSION+' 补充包，旧版补充包无法沿用。')
    doc=json.loads(raw)
    require((doc.get('project'),doc.get('schema'),doc.get('version'))==('bh3-2019',1,VERSION),
            '补充包的项目或版本不匹配')
    require(set(sup.namelist())==set(doc['files'])|{'supplements.json'},'补充包文件清单不匹配')
    for name,size in doc['files'].items():
        require(sup.getinfo(name).file_size==size,'补充包长度不符 '+name)
        check(sup.read(name),name.split('/')[1],name)
    return doc['uses']

def edit(data,ops):
    buf=io.BytesIO()
    pos=off=0
    while off<len(ops):
        start,end,size=struct.unpack_from('<III',ops,off)
        off+=12
        require(pos<=start<=end<=len(data) and off+size<=len(ops),'差异范围无效')
        buf.write(data[pos:start])
        buf.write(ops[off:off+size])
        pos=end
        off+=size
    buf.write(data[pos:])
    return buf.getvalue()

def write(z,plan,part,name,data):
    row=plan[part][name]
    require(len(data)==row['size'],'文件长度不符 '+name)
    check(data,row['sha256'],name)
    method,date,attr,system,cv,ev,_=plan['layouts'][part][name]
    zi=ZipInfo(name,tuple(date))
    zi.compress_type,zi.external_attr,zi.create_system=method,attr,system
    zi.create_version,zi.extract_version=cv,ev
    with z.open(zi,'w',force_zip64=ev==45) as f:
        f.write(data)

def add_obb(output, path, name, item):
    # Keep peak memory independent of expansion size, and bind the copied bytes.
    info=ZipInfo(name)
    info.file_size=item['size']
    digest=hashlib.sha256()
    count=0
    with path.open('rb') as src, output.open(info,'w') as dest:
        while chunk:=src.read(2**20):
            digest.update(chunk)
            count+=len(chunk)
            require(count<=item['size'],'OBB 长度超出清单')
            dest.write(chunk)
    require(count==item['size'] and digest.hexdigest()==item['sha256'],'日服 190 OBB 与内置资源清单不符')

def assemble(args,tmp,plan,log):
    cn=args.cn
    for suffix in ['com.miHoYo.enterprise.NGHSoD/files','files']:
        if (cn/suffix/'Data').is_dir():
            cn=cn/suffix
            break
    for name,digest in plan['tables'].items():
        check((cn/name).read_bytes(),digest,name)
    require(filehash(APP/'host.zip')==plan['host'],'宿主组件损坏')
    with ExitStack() as stack:
        def archive(p):
            return unique(stack.enter_context(ZipFile(p)))
        jp,obb,sup,host=map(archive,[args.apk,args.obb,args.sup,APP/'host.zip'])
        uses=verify_sup(sup,plan)
        def extra(h):
            return check(sup.read('objects/'+h),h,'补充素材 '+h)
        def source(origin,path,h):
            raw=(cn/path).read_bytes() if origin=='CN' else obb.read(path)
            return check(raw,h,path)
        for label,path in [('JP',args.apk),('OBB',args.obb)]:
            if filehash(path)!=plan['refs'][label]:
                require(label!='OBB','完整 OBB 作为资源包成员，必须与日服 190 版本一致')
                log('提示：'+label+' 整包摘要变化，将逐项检查所需内容')
        log('1/5  原表和补充包通过，生成外置资源')
        with ZipFile(tmp/MEDIA,'w') as output:
            for name,x in plan['media'].items():
                route=x['route']
                if route=='OBB.full':
                    add_obb(output,args.obb,name,x)
                    continue
                data=extra(uses['media/'+name]) if route=='SUP.media' else source(
                    'CN' if route=='CN29' else 'OBB',x['source'],x['sha256'])
                write(output,plan,'media',name,data)
        require(filehash(tmp/MEDIA)==plan['refs']['media'],'外置资源包整体校验失败')
        log('2/5  正在提取界面图片')
        images={}
        render(plan['artwork'],source,images.__setitem__)
        nested={}
        for part,key in [('artwork','assets/artwork.zip'),('runtime','assets/server29-runtime.zip')]:
            buf=io.BytesIO()
            with ZipFile(buf,'w') as target:
                for name in plan['layouts'][part]:
                    x=plan[part][name]
                    if x['route'].startswith('SUP.'):
                        raw=extra(uses[part+'/'+name])
                    elif part=='runtime':
                        raw=(APP/name).read_bytes()
                    else:
                        raw=images.pop(name)
                    write(target,plan,part,name,raw)
            nested[key]=check(buf.getvalue(),plan['apk'][key]['sha256'],key)
        log('3/5  正在生成 ARMv7 安装包')
        def member(n,x):
            route=x['route']
            if n in nested:return nested.pop(n)
            if route in ('JP.copy','JP.rename'):return jp.read(x.get('source',n))
            if route=='MIX.table':
                import UnityPy, story_cg29
                raw=check(extra(uses['apk/'+n]),x['input_sha256'],n)
                sf,=UnityPy.load(raw).files.values()
                if n.endswith('-excel.assets'):
                    story_cg29.patch_login(sf)
                    story_cg29.patch_act_thresholds(sf)
                    if x.get('onboarding'):
                        return story_cg29.onboarding_assets(sf.save())
                elif n.endswith('-setting.assets'):
                    story_cg29.patch_opening(sf)
                    story_cg29.patch_auto_levels(sf)
                    return story_cg29.gameplay_scripts(sf.save())
                else:raise ValueError('未知数据表 '+n)
                return sf.save()
            if route.startswith('SUP.'):return extra(uses['apk/'+n])
            if route in ('BUILD.host','BUILD.index'):return host.read(n)
            if route in ('MIX.manager','PATCH.jp'):
                raw=check(jp.read(n),x['source_sha256'],n)
            elif route=='OBB.scene':
                raw=b''.join(source('OBB',k,h) for k,h in x['sources'].items())
            else:
                raw=source('OBB',x.get('template') or x['source'],x['source_sha256'])
            data=edit(raw,extra(x['extra']) if 'extra' in x else bytes.fromhex(x['ops']))
            if route=='MIX.sprite':
                at=x['offset']
                data=data[:at]+extra(x['image'])+data[at:]
            return data
        with ZipFile(tmp/'raw.apk','w') as z:
            for name,x in plan['apk'].items():
                if x['route']!='BUILD.signature':
                    write(z,plan,'apk',name,member(name,x))

def sign(base,tmp,filename=None):
    filename=filename or APK
    tools=base/'tools/android'
    bin_dir=tools/'sdk/build-tools/35.0.0'
    jdk=next((tools/'jdk').glob('jdk-17*/bin'))
    keys=base/'user-data/keys/bh2019'
    keys.mkdir(parents=True,exist_ok=True)
    store=keys/'local.p12'
    password=keys/'local.password'
    env=os.environ.copy()
    def call(*args):
        result=subprocess.run(list(map(str,args)),env=env,cwd=tmp,capture_output=True,
                              creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        msg=(result.stdout+result.stderr).decode('utf8','replace')
        if result.returncode:
            raise RuntimeError(Path(args[0]).name+' '+msg[-1300:])
        return msg
    call(bin_dir/'zipalign.exe','-f','-p','4','raw.apk','aligned.apk')
    if (keys/'certificate.txt').exists():
        require(store.exists() and password.exists(),'本地签名文件缺失，请恢复签名目录')
    if not store.exists() and not password.exists():
        with password.open('x',encoding='ascii') as f:f.write(secrets.token_hex(24))
    require(password.exists(),'原签名口令缺失，请恢复签名目录')
    env['B29_KEY_PASS']=password.read_text('ascii').strip()
    if not store.exists():
        require(not (keys/'certificate.txt').exists(),'请恢复原签名文件')
        call(jdk/'keytool.exe','-genkeypair','-keystore',store,'-storetype','PKCS12',
             '-alias','b29','-keyalg','RSA','-keysize','3072','-validity','10000',
             '-dname','CN=B29 Local','-storepass:env','B29_KEY_PASS')
    cmd=[jdk/'java.exe','-jar',bin_dir/'lib/apksigner.jar']
    call(*cmd,'sign','--ks',store,'--ks-pass','env:B29_KEY_PASS','--v4-signing-enabled','false',
         '--out',filename,'aligned.apk')
    call(bin_dir/'zipalign.exe','-c','-p','4',filename)
    cert=call(*cmd,'verify','--verbose','--print-certs',filename)
    fingerprint=next(line.split(': ',1)[1] for line in cert.splitlines() if 'certificate SHA-256 digest:' in line)
    pin=keys/'certificate.txt'
    if pin.exists():require(pin.read_text('ascii')==fingerprint,'签名证书发生变化')
    else:pin.write_text(fingerprint,'ascii')
    return fingerprint

def extended(path):
    path=path.absolute()
    if os.name!='nt' or str(path).startswith('\\\\?\\'):
        return path
    value=os.path.normpath(path)
    return Path('\\\\?\\UNC\\'+value[2:] if value.startswith('\\\\') else '\\\\?\\'+value)

def check_space(plan,tmp,out):
    # B29 A32 signed APK is ~238 MiB. Both architectures need raw, aligned and signed copies.
    mib=1024**2
    apk=256*mib
    media=sum(x['size'] for x in plan['media'].values())+mib
    scratch=media+6*apk+256*mib
    output=media+2*apk+64*mib
    def volume(path):
        # Resolve junctions and use the same extended form for both paths.
        return extended(path.resolve()).anchor.casefold()
    if volume(tmp)==volume(out):
        checks=[('临时目录和输出目录所在盘',out,scratch+output)]
    else:
        checks=[('系统临时目录',tmp,scratch),('输出目录',out,output)]
    for label,path,needed in checks:
        free=shutil.disk_usage(path).free
        if free<needed:
            raise RuntimeError(f'{label}空间不足，预计需要 {needed/10**9:.2f} GB，'
                               f'当前可用 {free/10**9:.2f} GB。请清理空间或更换目录。\n{path}')

def build(args,log=print):
    import msvcrt
    from types import SimpleNamespace
    args=SimpleNamespace(**vars(args))
    for key in ('out','sup','cn','apk','obb'):
        setattr(args,key,extended(getattr(args,key)))
    state=args.base/'user-data'
    state.mkdir(parents=True,exist_ok=True)
    with (state/'bh2019-build.lock').open('a+b') as lock:
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        except OSError:
            raise RuntimeError('此底座正在构建 B29，请等待完成')
        return _build(args,log)

def _build(args,log):
    plan=json.loads((APP/'plan.json').read_bytes())
    base=args.base.resolve()
    m=json.loads((base/'base-manifest.json').read_bytes())
    require(m['toolchain_id']=='windows-x64-04e721f03ff74b74' and m['host_api']==1,'需要 1.1.1 兼容工具链')
    args.out.mkdir(parents=True,exist_ok=True)
    require(plan.get('version')==VERSION and 'x86' in plan,'请使用配套的 B29 双架构主包')
    require(filehash(APP/'x86-host.zip')==plan['x86_host'],'X86 宿主组件损坏')
    final=args.out/OUTPUT
    require(not final.exists(),'输出版本目录已存在，请选择新目录')
    with tempfile.TemporaryDirectory(prefix='B29-') as td:
        tmp=Path(td)
        check_space(plan,tmp,args.out)
        assemble(args,tmp,plan,log)
        log('4/5  正在生成 X86 安装包并校验双端签名')
        import x86_stage
        xdir=tmp/'x86'
        xdir.mkdir()
        with ZipFile(tmp/'raw.apk') as arm, ZipFile(args.apk) as jp, ZipFile(APP/'x86-host.zip') as host:
            staged=x86_stage.stage(arm,jp,host,xdir,base)
        require(staged==plan['x86'],'X86 组件校验失败，请检查日服 APK 及工具链')
        expected={n:x['sha256'] for n,x in plan['apk'].items() if x['route']!='BUILD.signature'}
        cert=sign(base,tmp,APK)
        require(sign(base,xdir,X86)==cert,'两个安装包的签名不一致')
        (xdir/X86).rename(tmp/X86)
        for name,ledger in ((APK,expected),(X86,staged)):
            with ZipFile(tmp/name) as z:
                actual={i.filename:sha(z.read(i)) for i in unique(z).infolist() if not i.filename.startswith('META-INF/')}
                require(actual==ledger,'签名后 APK 内容发生变化 '+name)
        log('5/5  正在核对输出文件')
        with tempfile.TemporaryDirectory(dir=args.out,prefix='b29-stage-') as stage:
            dest=Path(stage)/'result'
            dest.mkdir()
            report=dict(version=VERSION,abis=['armeabi-v7a','x86'],certificate=cert,
                        verified={APK:len(expected),X86:len(staged)},files={})
            for name in [APK,X86,MEDIA]:
                shutil.copyfile(tmp/name,dest/name)
                report['files'][name]=filehash(tmp/name)
                require(filehash(dest/name)==report['files'][name],'复制后摘要不一致')
            (dest/'receipt.json').write_text(json.dumps(report,indent=2),'utf8')
            dest.rename(final)
    log('完成 '+str(final))
    return report

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    for key in ('base','apk','obb','cn','sup','out'):
        parser.add_argument('--'+key,type=Path,required=True)
    build(parser.parse_args(),lambda x:print(x,flush=True))


