-- dir is provided by the scoring host when preparing its own OBS collection.
local obs = obslua
local pending = nil
local function write(name, value)
    local f = io.open(dir .. "/" .. name .. ".tmp", "w")
    if not f then return end
    f:write(value)
    f:close()
    os.rename(dir .. "/" .. name .. ".tmp", dir .. "/" .. name)
end
local function tick()
    local recording = obs.obs_frontend_recording_active()
    local buffer = obs.obs_frontend_replay_buffer_active()
    write("heartbeat", tostring(os.time()) .. " " .. tostring(recording) .. " " .. tostring(buffer) .. " " .. tostring(obs.obs_frontend_streaming_active()) .. " " .. (obs.obs_frontend_get_current_profile() or ""))
    if not buffer or pending then return end
    local f = io.open(dir .. "/request", "r")
    if not f then return end
    local id = f:read("*l")
    f:close()
    os.remove(dir .. "/request")
    if id and id:match("^[0-9a-f%-]+$") then
        pending = id
        obs.obs_frontend_replay_buffer_save()
    end
end
local function event(e)
    if e == obs.OBS_FRONTEND_EVENT_REPLAY_BUFFER_SAVED and pending then
        write("saved-" .. pending, obs.obs_frontend_get_last_replay())
        pending = nil
    elseif e == obs.OBS_FRONTEND_EVENT_REPLAY_BUFFER_STOPPED then
        pending = nil
    end
end
function script_load(settings)
    obs.obs_frontend_add_event_callback(event)
    obs.timer_add(tick, 500)
end
function script_unload()
    obs.timer_remove(tick)
    os.remove(dir .. "/heartbeat")
end
