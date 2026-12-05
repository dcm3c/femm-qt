(* Layer 2 'text', mathfemm: the eight *GetTitle replies arrive unchanged.

     math -script l2_text_mathfemm.m      (with FEMM_DIR set)

   See l2_text_reference.py, which builds the fixture this opens. A title is
   printed as the hex of its UTF-8 bytes, so neither the console's encoding
   nor Mathematica's number printing can touch what is compared. *)

here = DirectoryName[$InputFileName];
Get[FileNameJoin[{here, "..", "..", "mathfemm", "mathfemm.m"}]];
nameHex = "49696520C3A4C3B6C3BC2F4941424320C3A9204920";
cases = {{"mi", "mo", "MI", "MO", "coil", ".fem"}, {"ei", "eo", "EI", "EO", "bdemo1", ".fee"},
         {"hi", "ho", "HI", "HO", "htutor", ".feh"}, {"ci", "co", "CI", "CO", "cdemo2", ".fec"}};
base = StringTrim[First[ReadList[FileNameJoin[{here, "l2_text_tmp", "base.txt"}], String]]];
hx[s_String] := ToUpperCase[StringJoin[IntegerString[ToCharacterCode[s, "UTF-8"], 16, 2]]];
OpenFEMM[1];
Do[
  {i, o, iu, ou, stem, ext} = c;
  MLPut["opendocument(\"" <> base <> "/\" + bytes.fromhex(\"" <> nameHex <> "\").decode() + \"" <>
        stem <> ext <> "\")"];
  WriteString["stdout", "  " <> i <> "_gettitle = " <> hx[ToExpression[iu <> "GetTitle[]"]] <> "\n"];
  MLPut[i <> "_analyze(1)"];
  MLPut[i <> "_loadsolution()"];
  WriteString["stdout", "  " <> o <> "_gettitle = " <> hx[ToExpression[ou <> "GetTitle[]"]] <> "\n"];
  MLPut[o <> "_close()"];
  MLPut[i <> "_close()"],
  {c, cases}];
CloseFEMM[];
