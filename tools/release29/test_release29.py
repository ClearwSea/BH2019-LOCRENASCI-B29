"""Run with the Windows builder Python. No device or user settings needed."""
import io
import json
import os
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock,patch
from zipfile import ZipFile

APP=Path(os.environ.get('B29_RELEASE_APP',Path(__file__).resolve().parent/'app'))
sys.path.insert(0,str(APP))
import build29
import launch_gui as gui


class ReleaseTests(unittest.TestCase):
    def test_dual_names(self):
        self.assertEqual(build29.OUTPUT,'B29-v0.3.0')
        self.assertEqual(build29.APK,'BH2019-LOCRENASCI-B29-v0.3.0-A32.apk')
        self.assertEqual(build29.X86,'BH2019-LOCRENASCI-B29-v0.3.0-X86.apk')
        self.assertEqual(gui.OUTPUT,build29.OUTPUT)

    def test_dual_recipe(self):
        plan=json.loads((APP/'plan.json').read_bytes())
        self.assertEqual(plan.get('version'),build29.VERSION,'Set B29_RELEASE_APP to the materialized v0.3.0 app')
        self.assertEqual(plan['x86_host'],build29.filehash(APP/'x86-host.zip'))
        self.assertEqual(plan['host'],build29.filehash(APP/'host.zip'))
        for abi,entries in [('armeabi-v7a',plan['apk']),('x86',plan['x86'])]:
            libs=[n for n in entries if n.startswith('lib/')]
            self.assertEqual(len(libs),19)
            self.assertEqual({n.split('/')[1] for n in libs},{abi})
        for name,row in plan['apk'].items():
            if name.startswith(('lib/','assets/chaquopy/','META-INF/','assets/server29-runtime.')):
                continue
            self.assertEqual(row['sha256'],plan['x86'][name],name)

    def test_runtime_boundary(self):
        plan=json.loads((APP/'plan.json').read_bytes())
        sources={p.relative_to(APP).as_posix() for p in (APP/'server29').rglob('*.py')}
        self.assertEqual(sources,{n for n in plan['runtime'] if n.endswith('.py')})
        self.assertEqual({n for n in sources if n.count('/')==1},
                         {'server29/'+n+'.py' for n in ('frame29','game29','handshake29','save29','server29')})
        for name in sources:
            raw=(APP/name).read_bytes()
            self.assertEqual(build29.sha(raw),plan['runtime'][name]['sha256'])
            self.assertNotRegex(raw,rb'(?i)(?:[a-z]:[\\/](?:Temp-Plat|Dev-Assets|Users|Platform))')

    def test_shared_movies_and_scripts(self):
        plan=json.loads((APP/'plan.json').read_bytes())
        media=plan['media']
        self.assertEqual(len(media),263)
        self.assertEqual(sum(r['route']=='OBB.full' for r in media.values()),1)
        prefix='external/assets/Video/'
        added={name[len(prefix):] for name,row in media.items()
               if name.startswith(prefix) and row['route']=='SUP.media'}
        self.assertEqual(added,{'Version.txt','PV.mp4','2.0_CG_SP_mux.mp4'} |
                         {f'2.6_CG{i}_mux.mp4' for i in (*range(101,112),*range(201,206))})
        self.assertEqual(media[prefix+'Version.txt']['sha256'],
                         '43ab69119a3a583f7f68d60bc9178601ef2cc2b245b34291b20d4c73ff938355')
        for name in ('tower_jump03.lua','battle-lab.lua'):
            self.assertGreater((APP/name).stat().st_size,0)

    def test_mismatched_supplements_are_rejected(self):
        plan=json.loads((APP/'plan.json').read_bytes())
        raw=json.dumps(dict(project='bh3-2019',schema=1,version='0.1.0',files={},uses={})).encode()
        data=io.BytesIO()
        with ZipFile(data,'w') as z:
            z.writestr('supplements.json',raw)
        with ZipFile(data) as z:
            with self.assertRaisesRegex(ValueError,'旧版补充包无法沿用'):
                build29.verify_sup(z,plan)
            with self.assertRaisesRegex(ValueError,'项目或版本不匹配'):
                build29.verify_sup(z,dict(supplements=build29.sha(raw)))

    def test_disk_space(self):
        plan=json.loads((APP/'plan.json').read_bytes())
        tmp=Path('C:/temp')
        out=Path('D:/output')
        plenty=SimpleNamespace(free=15*10**9)
        little=SimpleNamespace(free=1000)
        with patch.object(Path,'resolve',lambda p:p):
            for target,values,label in [(tmp,[SimpleNamespace(free=5*10**9)],'临时目录和输出'),
                                        (out,[little],'系统临时'),
                                        (out,[plenty,little],'输出目录')]:
                with patch.object(build29.shutil,'disk_usage',side_effect=values):
                    with self.assertRaisesRegex(RuntimeError,label):
                        build29.check_space(plan,tmp,target)
            with patch.object(build29.shutil,'disk_usage',return_value=plenty) as usage:
                build29.check_space(plan,tmp,build29.extended(tmp))
                self.assertEqual(usage.call_count,1)
                build29.check_space(plan,tmp,out)
                self.assertEqual(usage.call_count,3)

    def test_output_actions(self):
        window=object.__new__(gui.Window)
        window.destination='C:/'+('长路径 测试/'*50)
        window.root=Mock()
        window.status=Mock()
        with patch.object(gui.os,'startfile',side_effect=OSError('path too long')), \
                patch.object(gui.messagebox,'showwarning') as warning:
            window.open_output()
            warning.assert_called_once()
            window.root.clipboard_clear.assert_not_called()
            window.copy_output()
            window.root.clipboard_append.assert_called_once_with(window.destination)
            window.root.clipboard_clear.side_effect=gui.tk.TclError()
            window.copy_output()
            self.assertEqual(warning.call_count,2)


if __name__=='__main__':
    unittest.main()
