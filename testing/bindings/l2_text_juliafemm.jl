# Layer 2 'text', juliafemm: the eight *_gettitle replies arrive unchanged.
#
#     FEMM_DIR=<build>/bin  julia l2_text_juliafemm.jl > out.txt
#
# See l2_text_reference.py, which builds the fixture this opens. A title is
# printed as the hex of its UTF-8 bytes.
const HERE = dirname(abspath(@__FILE__))
include(joinpath(HERE, "..", "..", "juliafemm", "juliafemm.jl"))
using .JuliaFEMM

const NAMEHEX = "49696520C3A4C3B6C3BC2F4941424320C3A9204920"
const CASES = [("mi", "mo", "coil", ".fem"), ("ei", "eo", "bdemo1", ".fee"),
               ("hi", "ho", "htutor", ".feh"), ("ci", "co", "cdemo2", ".fec")]
const BASE = strip(read(joinpath(HERE, "l2_text_tmp", "base.txt"), String))
hx(s) = uppercase(bytes2hex(Vector{UInt8}(codeunits(String(s)))))
title(p) = getfield(JuliaFEMM, Symbol(p * "_gettitle"))()

openfemm(1)                              # positional, as the other bindings
try
    for (i, o, stem, ext) in CASES
        JuliaFEMM.callfemm("opendocument(\"$BASE/\" + bytes.fromhex(\"$NAMEHEX\").decode() + \"$stem$ext\")")
        println("  $(i)_gettitle = ", hx(title(i)))
        JuliaFEMM.callfemm("$(i)_analyze(1)")
        JuliaFEMM.callfemm("$(i)_loadsolution()")
        println("  $(o)_gettitle = ", hx(title(o)))
        JuliaFEMM.callfemm("$(o)_close()")
        JuliaFEMM.callfemm("$(i)_close()")
    end
finally
    closefemm()
end
