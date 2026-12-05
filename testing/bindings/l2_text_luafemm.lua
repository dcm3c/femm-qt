-- Layer 2 'text', luafemm: the eight *_gettitle replies arrive unchanged.
--
--     FEMM_DIR=<build>/bin  lua4 l2_text_luafemm.lua > out.txt
--
-- See l2_text_reference.py, which builds the fixture this opens. A title is
-- printed as the hex of its bytes (Lua 4 strings are bytes, and the wire's
-- are UTF-8). Lua 4: no string library, format() and strbyte() are globals.
-- Run from this directory (the runner's cwd), so the relative path to
-- base.txt holds.

dofile("../../luafemm/femm.lua")

NAMEHEX = "49696520C3A4C3B6C3BC2F4941424320C3A9204920"
CASES = { {"mi", "mo", "coil", ".fem"}, {"ei", "eo", "bdemo1", ".fee"},
          {"hi", "ho", "htutor", ".feh"}, {"ci", "co", "cdemo2", ".fec"} }

readfrom("l2_text_tmp/base.txt")
BASE = read("*l")
readfrom()

function hx(s)
    local h = ""
    local k = 1
    while k <= strlen(s) do
        h = h .. format("%02X", strbyte(s, k))
        k = k + 1
    end
    return h
end

openfemm(1)
local k = 1
while k <= 4 do
    local c = CASES[k]
    local i, o = c[1], c[2]
    callfemm('opendocument("' .. BASE .. '/" + bytes.fromhex("' .. NAMEHEX .. '").decode() + "' .. c[3] .. c[4] .. '")')
    print("  " .. i .. "_gettitle = " .. hx(getglobal(i .. "_gettitle")()))
    callfemm(i .. "_analyze(1)")
    callfemm(i .. "_loadsolution()")
    print("  " .. o .. "_gettitle = " .. hx(getglobal(o .. "_gettitle")()))
    callfemm(o .. "_close()")
    callfemm(i .. "_close()")
    k = k + 1
end
closefemm()
