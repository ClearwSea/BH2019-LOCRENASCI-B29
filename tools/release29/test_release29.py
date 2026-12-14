"""Run with the Windows builder Python. No device or user settings needed."""
import json
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock,patch

APP=Path(__file__).resolve().parent/'app'
sys.path.insert(0,str(APP))
import build29
import launch_gui as gui


class ReleaseTests(unittest.TestCase):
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
