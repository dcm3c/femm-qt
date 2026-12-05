% Recording stub for callfemm_text, the transport of the wrappers whose reply is
% text (*_gettitle, mi_getcircuitnames, mi_getnetlist, mi_netlistreport).
% Shadows octavefemm/callfemm_text.m exactly as callfemm.m here shadows
% callfemm.m, so those wrappers' commands are captured too. Returns '' -- the
% empty reply a text command can give.
function z = callfemm_text(x)
    global EMITTED
    EMITTED{end+1} = x;
    z = '';
end
