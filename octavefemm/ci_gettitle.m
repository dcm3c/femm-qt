% SPDX-License-Identifier: MIT
% Copyright (C) 2026 David Meeker and contributors
function z = ci_gettitle()
z = callfemm_text('ci_gettitle()');  % the reply is text: callfemm would eval it
end
