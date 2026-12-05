% SPDX-License-Identifier: MIT
% Copyright (C) 2026 David Meeker and contributors
function z = eo_gettitle()
z = callfemm_text('eo_gettitle()');  % the reply is text: callfemm would eval it
end
