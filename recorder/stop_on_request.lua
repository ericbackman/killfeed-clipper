-- Loaded inside OBS. When watch.py creates the stop file, stop the recording;
-- once the recording is fully written, delete the file to confirm.
-- A file is used instead of obs-websocket so OBS opens no network port.
local obs = obslua
local stop_file = os.getenv("VALORANT_STOP_FILE")

local function check()
    local f = io.open(stop_file, "r")
    if not f then return end
    f:close()
    if obs.obs_frontend_recording_active() then
        obs.obs_frontend_recording_stop()
    else
        os.remove(stop_file)
    end
end

function script_description()
    return "Stops the recording when Valorant closes. Used by the Valorant recorder."
end

function script_load(settings)
    if not stop_file then
        obs.script_log(obs.LOG_INFO, "OBS was opened by hand, automatic stop is off")
        return
    end
    obs.script_log(obs.LOG_INFO, "watching " .. stop_file)
    obs.timer_add(check, 1000)
end
