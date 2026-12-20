"""Run the practice coroutine under Lua 5.1 with a temporary storage failure."""
from pathlib import Path
import unittest


class PracticeReceipts(unittest.TestCase):
    def test_retry_receipts_without_reapplying_settings_or_sp(self):
        from lupa.lua51 import LuaRuntime

        source = Path(__file__).with_name('battle-lab.lua').read_text(encoding='utf8')
        for fault in ('open', 'write', 'close', 'rename'):
            with self.subTest(fault=fault):
                lua = LuaRuntime()
                lua.globals().fault = fault
                lua.execute("""
                    function require() end
                    token = string.rep('b', 32)
                    rev, sp, created, filled, removed = 1, 1, 0, 0, 0
                    written, receipts = {}, {}
                    LevelDesign = {
                        GetNPCHardLevel = function() return 1 end,
                        IsMonsterAlive = function() return true end,
                        ClearAllMonsters = function() end,
                        AddNewAbilityToAvatar = function() filled = filled + 1 end,
                        RemoveLevelActorAbility = function() removed = removed + 1 end
                    }
                    function reset_monster_name_table() end
                    function create_monster()
                        created = created + 1
                        return {created}
                    end
                    io.open = function(path, mode)
                        if mode == 'w' and fault == 'open' then return nil, 'not ready' end
                        return {
                            read = function()
                                if path:match('battle%-sp$') then return token .. ' ' .. sp end
                                return token .. ' ' .. rev .. ' DeadWalker 1 100 normal none'
                            end,
                            write = function(_, ...)
                                if fault == 'write' then return nil, 'no space' end
                                written[path] = table.concat({...})
                                return true
                            end,
                            close = function() return mode == 'r' or fault ~= 'close' end
                        }
                    end
                    os.rename = function(tmp, path)
                        if fault == 'rename' then return nil, 'busy' end
                        receipts[path:match('[^/]+$')] = written[tmp]
                        return true
                    end
                """)
                lua.execute(source)
                lua.execute(r"""
                    local task = coroutine.create(level.practice)
                    local function ticks(n)
                        for i = 1, n do
                            local ok, event = coroutine.resume(task)
                            assert(ok, tostring(event))
                            assert(coroutine.status(task) == 'suspended')
                        end
                    end
                    ticks(10)
                    assert(created == 1 and filled == 1 and removed == 1)
                    assert(next(receipts) == nil)
                    fault = nil
                    ticks(10)
                    assert(receipts['battle-ack'] == token .. ' 1\n')
                    assert(receipts['battle-sp-ack'] == token .. ' 1\n')
                    assert(created == 1 and filled == 1 and removed == 1)
                    rev, sp = 2, 2
                    ticks(10)
                    assert(receipts['battle-ack'] == token .. ' 2\n')
                    assert(receipts['battle-sp-ack'] == token .. ' 2\n')
                    assert(created == 2 and filled == 2 and removed == 2)
                """)
