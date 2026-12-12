-- Module Lua STServer pour la passerelle Skyrim Together <-> SkyrimNet
local function write_party_log(event_type, player_name)
    local f = io.open("skyrimnet_party_events.jsonl", "a")
    if f then
        f:write(string.format('{"ts":%d,"event":"%s","player":"%s"}\n', os.time(), event_type, tostring(player_name)))
        f:close()
    end
end

print("[SkyrimNetBridge] Module serveur Lua charge !")
write_party_log("server_start", "STServer")
