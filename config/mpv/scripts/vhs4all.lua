-- Big, obvious "Paused" message in the middle of the screen while paused.
local ov = mp.create_osd_overlay("ass-events")
ov.res_x, ov.res_y = 1920, 1080

mp.observe_property("pause", "bool", function(_, paused)
    if paused then
        ov.data = "{\\an5\\pos(960,540)\\fs200\\bord8\\b1\\1c&HFFFFFF&\\3c&H000000&}Paused\\N" ..
                  "{\\fs90\\b0}Press OK to keep watching"
        ov:update()
    else
        ov:remove()
    end
end)
