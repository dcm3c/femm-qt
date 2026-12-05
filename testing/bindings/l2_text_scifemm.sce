// Layer 2 'text', scifemm: the eight *_gettitle replies arrive unchanged.
//
//     WScilex-cli -quit -f l2_text_scifemm.sce     (with FEMM_DIR set)
//
// See l2_text_reference.py, which builds the fixture this opens. A title is
// printed as the hex of its UTF-8 bytes (Scilab's strings are UTF-8, and
// ascii() gives their bytes).
HERE = get_absolute_file_path('l2_text_scifemm.sce');
exec(fullfile(HERE, '..', '..', 'scifemm', 'scifemm.sci'), -1);
NAMEHEX = '49696520C3A4C3B6C3BC2F4941424320C3A9204920';
Q = ascii(34);
lines_ = mgetl(fullfile(HERE, 'l2_text_tmp', 'base.txt'));
BASE = stripblanks(lines_(1));
function h = hx(s)
    b = ascii(s);
    h = strcat(msprintf('%02X\n', b(:)));
endfunction
cases = ['mi' 'mo' 'coil' '.fem'; 'ei' 'eo' 'bdemo1' '.fee'; ..
         'hi' 'ho' 'htutor' '.feh'; 'ci' 'co' 'cdemo2' '.fec'];
openfemm(1);
for k = 1:4
    i = cases(k, 1); o = cases(k, 2);
    callfemm('opendocument(' + Q + BASE + '/' + Q + ' + bytes.fromhex(' + Q + NAMEHEX + Q + ..
             ').decode() + ' + Q + cases(k, 3) + cases(k, 4) + Q + ')');
    execstr('t = ' + i + '_gettitle();');
    mprintf('  %s_gettitle = %s\n', i, hx(t));
    callfemm(i + '_analyze(1)');
    callfemm(i + '_loadsolution()');
    execstr('t = ' + o + '_gettitle();');
    mprintf('  %s_gettitle = %s\n', o, hx(t));
    callfemm(o + '_close()');
    callfemm(i + '_close()');
end
closefemm();
quit();
