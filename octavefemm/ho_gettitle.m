% SPDX-License-Identifier: MIT
% Copyright (C) 2026 David Meeker and contributors
function z = ho_gettitle()
z = callfemm_text('ho_gettitle()');  % the reply is text: callfemm would eval it
end
