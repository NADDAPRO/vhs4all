-- VHS4all helpers inside mpv:
--  * big "Paused" message (with the name of the event that's playing)
--  * the event name appears for a few seconds whenever a new event starts
--  * Up / Down jump to the previous / next event (bound in input.conf)
-- Events come from a JSON list the menu writes: --script-opts=vhs4all-chapters=<file>
local utils = require "mp.utils"
local options = require "mp.options"

local opts = { chapters = "" }
options.read_options(opts, "vhs4all")

local chapters = {}
if opts.chapters ~= "" then
    local f = io.open(opts.chapters, "r")
    if f then
        chapters = utils.parse_json(f:read("*a")) or {}
        f:close()
    end
end

local function ass_escape(s)
    return (s:gsub("\\", "\\\\"):gsub("{", "\\{"):gsub("}", "\\}"):gsub("\n", " "))
end

local function current_index(pos)
    local idx = 0
    for i, c in ipairs(chapters) do
        if c.start <= pos + 0.5 then idx = i else break end
    end
    return idx
end

-- Overlays ---------------------------------------------------------------
local pause_ov = mp.create_osd_overlay("ass-events")
pause_ov.res_x, pause_ov.res_y = 1920, 1080
local title_ov = mp.create_osd_overlay("ass-events")
title_ov.res_x, title_ov.res_y = 1920, 1080
local title_timer = nil

local function show_title(text, seconds)
    if title_timer then title_timer:kill() end
    title_ov.data = "{\\an2\\pos(960,1000)\\fs64\\bord5\\shad0\\3c&H000000&\\b1}" .. ass_escape(text)
    title_ov:update()
    title_timer = mp.add_timeout(seconds or 5, function() title_ov:remove() end)
end

local function update_pause(paused)
    if not paused then pause_ov:remove(); return end
    local text = "{\\an5\\pos(960,500)\\fs200\\bord8\\b1\\3c&H000000&}Paused"
    local i = current_index(mp.get_property_number("time-pos", 0))
    if i > 0 then
        text = text .. "\\N{\\fs90\\b0}" .. ass_escape(chapters[i].title)
    end
    text = text .. "\\N{\\fs64\\b0}Press OK to keep watching"
    pause_ov.data = text
    pause_ov:update()
end
mp.observe_property("pause", "bool", function(_, p) update_pause(p) end)

-- Announce each event as it starts (and the one we land in at start-up).
local last = -1
mp.add_periodic_timer(1, function()
    if #chapters == 0 then return end
    local pos = mp.get_property_number("time-pos")
    if not pos then return end
    local i = current_index(pos)
    if i ~= last then
        last = i
        if i > 0 then show_title(chapters[i].title, 6) end
    end
end)

-- Up / Down: previous / next event ------------------------------------------
local function jump(delta)
    if #chapters == 0 then return end
    local pos = mp.get_property_number("time-pos", 0)
    local i = current_index(pos)
    local target
    if delta < 0 then
        -- More than 5 s into this event: back to its start; otherwise the one before.
        if i > 0 and pos - chapters[i].start > 5 then target = i else target = math.max(1, i - 1) end
    else
        target = i + 1
        if target > #chapters then show_title("This is the last event on the tape", 3); return end
    end
    mp.commandv("seek", tostring(chapters[target].start), "absolute", "exact")
    last = target
    show_title((delta < 0 and "▲  " or "▼  ") .. chapters[target].title, 5)
    if mp.get_property_bool("pause") then update_pause(true) end
end
mp.add_key_binding(nil, "prev-event", function() jump(-1) end)
mp.add_key_binding(nil, "next-event", function() jump(1) end)

-- OK: pause / play. A second press within half a second of the last one is a wobble, not a
-- wish to undo the first; and the OK that started the movie may still be on its way.
local last_ok = mp.get_time()
mp.add_key_binding(nil, "play-pause", function()
    local now = mp.get_time()
    local wobble = now - last_ok < 0.5
    last_ok = now
    if not wobble then mp.commandv("cycle", "pause") end
end)
