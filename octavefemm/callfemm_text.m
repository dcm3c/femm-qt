% SPDX-License-Identifier: MIT
% Copyright (C) 2026 David Meeker and contributors

% z = callfemm_text(x)
%
% Like callfemm, for a command that returns TEXT: the response comes back as
% the string it is, untouched. callfemm reads a response as numbers and, in
% doing so, turns every I into i (the wire's notation for complex numbers),
% which would alter text.
function z = callfemm_text(x)
    global femmSockets femmActivePort

    if isempty(femmSockets) || isempty(femmActivePort)
        error('Not connected to FEMM. Call openfemm() first.');
    end
    portkey = ['p' num2str(femmActivePort)];
    if ~isfield(femmSockets, portkey)
        error('No FEMM connection on port %d. Call openfemm() first.', femmActivePort);
    end
    conn = femmSockets.(portkey);
    try
        cmd = [unicode2native(x, 'UTF-8'), uint8(10)];
        conn.out.write(cmd, 0, length(cmd));
        conn.out.flush();
        z = char(conn.reader.readLine());
    catch ex
        try conn.socket.close(); catch; end
        femmSockets = rmfield(femmSockets, portkey);
        if isempty(fieldnames(femmSockets))
            femmActivePort = [];
        end
        error('callfemm:disconnected', 'FEMM connection lost (process may have closed). Call openfemm() to reconnect.');
    end
    if length(z) >= 6 && strcmp(z(1:6), 'error:')
        error('FEMM returns:\n%s', z(7:end));
    end
end
