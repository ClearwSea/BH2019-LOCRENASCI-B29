"""Run with Python 3.13, lupa.lua51 and the extracted 2.9 setting bundle."""
import os
from pathlib import Path
import unittest

if __package__:
    from .tower_jump29 import CALL, CONFIG, patch_script
else:
    from tower_jump29 import CALL, CONFIG, patch_script


class TowerGuard(unittest.TestCase):
    def test_source_drift(self):
        with self.assertRaises(ValueError):
            patch_script(CALL)

    @unittest.skipUnless(os.environ.get('BH29_SETTING_CAB'), 'needs original 2.9 setting CAB')
    def test_guard(self):
        from lupa.lua51 import LuaRuntime
        import UnityPy
        obj, = [x for x in UnityPy.load(os.environ['BH29_SETTING_CAB']).objects
                if x.type.name == 'TextAsset' and x.peek_name() == CONFIG]
        source = obj.read().m_Script
        patched = patch_script(source)
        overlay = Path(__file__).with_name('tower_jump03.lua').read_text(encoding='utf8')
        self.assertEqual(patched.replace(overlay, CALL), source)
        with self.assertRaises(ValueError):
            patch_script(patched)
        lua = LuaRuntime()
        lua.execute("""
            function require() end
            jump_interact = {
                set_jump_shap = function(n) assert(n == 2) end,
                create_static_jumpPointsPair_WithType_ByCustomAbilityID =
                    function(name) assert(name == 'Jump02') end
            }
            LevelDesign = {}
            pads, enabled, tasks, calls, distance = {}, {}, {}, {}, {}
            function LevelDesign:CreatePropObject(kind, point)
                assert(kind == 'FixedJump_Trigger_Line_Database')
                return point
            end
            function LevelDesign:SetObjectLocalScaleX(p, x) assert(x == 3) end
            function LevelDesign:AddOffMeshLink(a,b,two)
                assert(a=='Jump03' and b=='Jump03_S' and two)
            end
            function LevelDesign:RegisterJumpPoint(p,f) pads[p] = f end
            function LevelDesign:SetTriggerRepeat(f, value) enabled[f] = value end
            function LevelDesign:TriggerJumpAction(actor, src, dst, target, angle, dy, a, b)
                assert(dst == target and angle==60 and dy==0 and a==3 and b==3)
                table.insert(calls, {actor,src,dst})
            end
            function LevelDesign:GetLocalAvatarDistanceToSpawnPoint(p) return distance[p] end
            function LevelDesign:CreateCoroutineNextFrame(fn)
                local task = coroutine.create(fn)
                local ok, event = coroutine.resume(task)
                assert(ok and event[1]=='LDWaitLocalAvatarEnterFieldAndReturnAvatarID')
                tasks[event[2]] = task
            end
            function do_wave(w) coroutine.yield(w[1]) end
            function step(name, actor)
                local ok, nextEvent = coroutine.resume(tasks[name], actor)
                assert(ok, tostring(nextEvent))
                return nextEvent
            end
        """)
        lua.execute(patched)
        lua.execute("""
            init_jump_point('OW_Endless_Tower_04')
            local c,d = 'Jump03_S','Jump03'
            assert(pads[c] and pads[d] and enabled[c] and enabled[d])
            assert(step(c, 113)==2 and calls[1][3]==d)
            assert(not enabled[c] and not enabled[d])
            distance[d]=0
            step(d, 113)
            for i=1,50 do
                assert(step(c)==0.1)
                step(d, 312)
            end
            assert(#calls==1)
            distance[d]=5
            step(c)
            assert(enabled[c] and enabled[d])
            assert(step(d,312)==2 and calls[2][1]==312 and calls[2][3]==c)
            distance[c]=1
            step(c,312)
            assert(step(d)==0.1 and #calls==2)
            distance[c]=6
            step(d)
            assert(step(c,312)==2)
            distance[d]=27
            step(c)
            assert(enabled[c] and enabled[d] and step(c,312)==2 and #calls==4)
            step(c)
            local action = LevelDesign.TriggerJumpAction
            function LevelDesign:TriggerJumpAction() error('interrupted jump') end
            assert(step(c,113)==2 and not enabled[c] and not enabled[d])
            step(c)
            assert(enabled[c] and enabled[d] and #calls==4)
            LevelDesign.TriggerJumpAction = action
            assert(step(d,113)==2 and #calls==5)
            local measure = LevelDesign.GetLocalAvatarDistanceToSpawnPoint
            function LevelDesign:GetLocalAvatarDistanceToSpawnPoint() error('lost target') end
            step(d)
            LevelDesign.GetLocalAvatarDistanceToSpawnPoint = measure
            assert(enabled[c] and enabled[d] and step(c,312)==2 and #calls==6)
        """)
