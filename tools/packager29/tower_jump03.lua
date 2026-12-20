-- Local compatibility patch, not an official hotfix. Only tower 3014, C <-> D.
do
    local function pad(name)
        local field = LevelDesign:CreatePropObject("FixedJump_Trigger_Line_Database", name, {}, 100000, 0, false)
        LevelDesign:SetObjectLocalScaleX(field, 3)
        return field
    end
    local upper, lower = pad("Jump03"), pad("Jump03_S")
    LevelDesign:AddOffMeshLink("Jump03", "Jump03_S", true)
    LevelDesign:RegisterJumpPoint("Jump03", upper)
    LevelDesign:RegisterJumpPoint("Jump03_S", lower)
    local function repeatBoth(enabled)
        LevelDesign:SetTriggerRepeat(upper, enabled)
        LevelDesign:SetTriggerRepeat(lower, enabled)
    end
    repeatBoth(true)
    local busy = false
    local function listen(source, dest, target)
        LevelDesign:CreateCoroutineNextFrame(function()
            while true do
                local avatar = coroutine.yield {"LDWaitLocalAvatarEnterFieldAndReturnAvatarID", source}
                if not busy then
                    -- Both ends share the lock, including the destination enter event.
                    busy = true
                    repeatBoth(false)
                    -- Lua 5.1 cannot yield through pcall. Only guard the synchronous
                    -- engine calls, keeping both pads on the same recovery path.
                    local jumped = pcall(LevelDesign.TriggerJumpAction, LevelDesign,
                                         avatar, source, dest, target, 60, 0, 3, 3)
                    do_wave({2})
                    -- Follow the current avatar even after a switch. A rejected jump
                    -- remains far from the destination and can be retried after 2s.
                    while jumped do
                        local ok, distance = pcall(LevelDesign.GetLocalAvatarDistanceToSpawnPoint,
                                                   LevelDesign, target)
                        if not ok or type(distance) ~= "number" or distance > 4 then break end
                        do_wave({0.1})
                    end
                    busy = false
                    repeatBoth(true)
                end
            end
        end)
    end
    listen(upper, lower, "Jump03_S")
    listen(lower, upper, "Jump03")
end
