% Layer 2 'text', octavefemm (MATLAB and Octave): the eight *_gettitle replies
% arrive unchanged.
%
%     matlab -batch "run('l2_text_octave.m')"       (with FEMM_DIR set)
%     octave-cli --no-gui -q l2_text_octave.m
%
% See l2_text_reference.py, which builds the fixture this opens. A title is
% printed as the hex of its UTF-8 bytes, so the console's encoding cannot
% touch what is compared.
here = fileparts(mfilename('fullpath'));
% Only THIS checkout's octavefemm (29 Nov 2026). A saved path can hold another
% checkout's folder -- MATLAB's here held master's -- and a file missing from
% this checkout was then taken from that one, silently: a release-tree run
% passed on master's callfemm_text.m. So every octavefemm folder comes off the
% path first. Session-only: the saved path is not touched.
femm_p_ = strsplit(path, pathsep);
for femm_k_ = 1:numel(femm_p_)
    if ~isempty(strfind(lower(femm_p_{femm_k_}), 'octavefemm')), rmpath(femm_p_{femm_k_}); end
end
clear femm_p_ femm_k_
addpath(fullfile(here, '..', '..', 'octavefemm'), '-begin');
NAMEHEX = '49696520C3A4C3B6C3BC2F4941424320C3A9204920';
cases = {{'mi', 'mo', 'coil', '.fem'}, {'ei', 'eo', 'bdemo1', '.fee'}, ...
         {'hi', 'ho', 'htutor', '.feh'}, {'ci', 'co', 'cdemo2', '.fec'}};
base = strtrim(fileread(fullfile(here, 'l2_text_tmp', 'base.txt')));
hx = @(s) sprintf('%02X', unicode2native(s, 'UTF-8'));
openfemm(1);                              % 1 = headless
for k = 1:numel(cases)
    c = cases{k};
    callfemm(['opendocument("' base '/" + bytes.fromhex("' NAMEHEX '").decode() + "' c{3} c{4} '")']);
    fprintf('  %s_gettitle = %s\n', c{1}, hx(feval([c{1} '_gettitle'])));
    callfemm([c{1} '_analyze(1)']);
    callfemm([c{1} '_loadsolution()']);
    fprintf('  %s_gettitle = %s\n', c{2}, hx(feval([c{2} '_gettitle'])));
    callfemm([c{2} '_close()']);
    callfemm([c{1} '_close()']);
end
closefemm();
