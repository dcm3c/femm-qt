// SPDX-License-Identifier: MIT
// Copyright (C) 2026 David Meeker and contributors
// scifemm.sci — Scilab interface to femm-qt via TCP
//
// Uses Java sockets for TCP communication (same approach as octavefemm).
// Requires a JDK — set JAVA_HOME to point at the JDK installation.
// Adoptium Temurin 21+ recommended (https://adoptium.net).
//
// Usage:
//   exec('scifemm.sci', -1);
//   openfemm()           // launch GUI on default port (48015)
//   openfemm(1)          // launch headless on default port
//   openfemm(2)          // headless, the solver's progress and messages shown:
//                        // on Windows in a console window of its own, started
//                        // minimized (main_restore() shows it); on Linux and
//                        // macOS on the terminal Scilab was started from, if any
//   openfemm(0, 48016)   // launch GUI on port 48016
//
// Multi-instance:
//   openfemm(0, 48015)   // first instance
//   openfemm(1, 48016)   // second instance (headless)
//   femmselect(48015)    // commands go to first instance
//   mi_addnode(0, 0)
//   femmselect(48016)    // switch to second instance
//   mi_addnode(1, 1)

warning('off');
scifemm_path = get_absolute_file_path('scifemm.sci');

// Global state: parallel arrays of port numbers and connection structs.
// Each connection struct has fields: socket, writer (PrintWriter), reader
// (BufferedReader). scifemm_active_port is the port that callfemm uses.
global scifemm_ports scifemm_conns scifemm_active_port;
scifemm_ports = [];
scifemm_conns = list();
scifemm_active_port = -1;

// Helper: find the index of a port in scifemm_ports, or [] if not found.
function idx = _find_port(port)
    global scifemm_ports;
    idx = find(scifemm_ports == port);
endfunction

// Helper: LD_LIBRARY_PATH (ld) without the entries at or under root, and
// without empty entries (which the loader reads as the current directory).
// A root of /usr or /usr/local, or none, is a system install whose libraries
// are the system's own: nothing is taken out then.
function out = _ld_path_without(ld, root)
    out = ld;
    while length(root) > 1 & part(root, length(root)) == '/'
        root = part(root, 1:length(root) - 1);
    end
    if ld == '' | root == '' | root == '/' | root == '/usr' | root == '/usr/local' then
        return;
    end
    parts = strsplit(ld, ':');
    out = '';
    for i = 1:size(parts, '*')
        p = parts(i);
        if p == '' | p == root | p == root + '/' | part(p, 1:length(root) + 1) == root + '/' then
            continue;
        end
        if out == '' then
            out = p;
        else
            out = out + ':' + p;
        end
    end
endfunction

function openfemm(varargin)
    global scifemm_ports scifemm_conns scifemm_active_port;

    headless = 0;
    port = 48015;
    if argn(2) >= 1 then headless = varargin(1); end
    if argn(2) >= 2 then port = varargin(2); end

    verbose = (headless == 2);
    if headless then
        // On Windows spawn the windowless build (femm_headlessw) so no console
        // window flashes; the console femm_headless is for terminal/batch use.
        // (openfemm(2) asks femm_headlessw for a console window: --console.)
        // Other platforms have only femm_headless.
        if getos() == 'Windows' then
            exename = 'femm_headlessw';
        else
            exename = 'femm_headless';
        end
    else
        exename = 'femm_gui';
    end

    // Already connected on this port? Just switch to it.
    if _find_port(port) <> [] then
        scifemm_active_port = port;
        return;
    end

    // Java imports for socket communication
    jimport('java.net.Socket');
    jimport('java.net.InetSocketAddress');

    // Try to connect to an already-running instance. KEEP the socket
    // on success — don't probe-and-close, because femm-qt exits on
    // client disconnect (commit 0d1ddd2 in tcp_server.cpp).
    jsock = [];
    try
        jsock = jnewInstance(Socket);
        jsock.connect(jnewInstance(InetSocketAddress, '127.0.0.1', port), 100);
    catch
        jsock = [];
    end

    if type(jsock) == 1 then  // [] is type 1 (double); Java object is not
        // Find executable
        dirs = list();
        femmdir = getenv('FEMM_DIR', '');
        if femmdir <> '' then
            dirs($+1) = femmdir + filesep();
        end
        dirs($+1) = scifemm_path + '..' + filesep() + 'build' + filesep() + 'bin' + filesep();
        dirs($+1) = scifemm_path;
        // Last resort: every directory on PATH. An install puts femm_gui
        // and femm_headless there -- symlinks in ~/.local/bin on Unix,
        // {app}\bin on Windows -- so this is what lets the bindings work
        // with no FEMM_DIR set at all. It goes LAST so an explicit
        // FEMM_DIR, or a source tree being worked in, still wins.
        pathdirs = strsplit(getenv('PATH', ''), pathsep());
        for k = 1:size(pathdirs, '*')
            if pathdirs(k) <> '' then
                dirs($+1) = pathdirs(k) + filesep();
            end
        end
        // macOS keeps programs in /Applications, not on PATH, so the PATH
        // search above cannot find an installed bundle -- and the bundle
        // is where a Mac user puts FEMM. These two directories are that
        // platform's equivalent of a PATH entry; the
        // femm_gui.app/Contents/MacOS/ form tried in every search
        // directory is what reaches inside. Added unconditionally rather
        // than behind an is-this-a-Mac test: on Windows and Linux they
        // simply do not exist, so the check costs two failed lookups, and
        // five languages means five chances to get five different
        // platform tests wrong.
        dirs($+1) = '/Applications' + filesep();
        if getenv('HOME', '') <> '' then
            dirs($+1) = getenv('HOME', '') + filesep() + 'Applications' + filesep();
        end
        candidates = list();
        for k = 1:length(dirs)
            candidates($+1) = dirs(k) + exename;
        end

        // In each candidate directory try every platform's executable form;
        // the first that exists wins, so no OS branching is needed. The .app
        // form is the macOS application bundle (the GUI builds as
        // <exename>.app, whose real executable is at Contents/MacOS/<exename>);
        // that path only exists on macOS and is harmlessly skipped elsewhere.
        macsuffix = '.app' + filesep() + 'Contents' + filesep() + 'MacOS' + filesep() + exename;
        // femm_headless has no .app of its own, so without this form a
        // FEMM_DIR pointing at build/bin would launch the loose copy there
        // instead of the one inside the bundle.
        bundleform = 'femm_gui.app' + filesep() + 'Contents' + filesep() + 'MacOS' + filesep() + exename;
        exe = '';
        for k = 1:length(candidates)
            forms = [candidates(k) + '.exe', dirs(k) + bundleform, candidates(k), candidates(k) + macsuffix];
            for j = 1:size(forms, '*')
                if isfile(forms(j)) then
                    exe = forms(j);
                    break
                end
            end
            if exe <> '' then
                break
            end
        end
        if exe == '' then
            error('Cannot find ' + exename + '. Set FEMM_DIR environment variable.');
        end

        // Launch femm-qt detached. Quote the path: a macOS bundle's inner
        // binary can live under a directory with spaces.
        //
        // The quote character comes from ascii(), which looks laboured and
        // is not. In Scilab ' and " are INTERCHANGEABLE string delimiters, so
        // '"' is not "a string holding a double quote" -- the " closes the
        // string the ' opened. On its own that is a parse error ("Unexpected
        // end of line in a string"); inside a longer concatenation it merely
        // re-lexes into different literals and parses fine, which is what
        // this line used to do:
        //
        //   '"' + exe + '" --port ' + string(port) + ' &'
        //
        // built the literal text ' + exe + " --port 48015 & -- exe never
        // substituted, quotes unbalanced -- and sh answered "Syntax error:
        // Unterminated quoted string". The accompanying "File
        // /tmp/SCI_TMP_.../unix.err does not exist" reads like a temp-dir
        // permission problem and is only sh having failed before unix_s
        // could redirect into it.
        //
        // A literal quote of either kind must therefore be written doubled
        // ('''') or fetched by code point. ascii(39) is the latter, and it
        // cannot be misread by the next person the way '''' can. Single
        // quotes also suit sh better than double: no expansion inside them.
        //
        // Windows is unaffected and keeps its own idiom -- "" is the escape
        // inside a "-delimited string, and start's first "" is the window
        // title it insists on before a quoted path.
        if getos() == 'Windows' then
            if verbose then
                // femm_headlessw starts the console build in a console window
                // of its own, minimized, and exits
                host("start """" """ + exe + """ --console --verbose --port " + string(port));
            else
                host("start """" """ + exe + """ --port " + string(port));
            end
        else
            // The engine's stdio goes to /dev/null, and that is load-bearing,
            // not tidiness. unix_s collects a command's output by reading it
            // to EOF. A backgrounded child that INHERITS that output holds the
            // write end open after sh exits, so EOF never comes and unix_s
            // never returns: openfemm hangs forever, with the engine already
            // up and listening, before the connect loop below is ever reached.
            //
            // Measured on macOS with Scilab 2026.1.0: the engine's fd 1 and 2
            // were PIPEs, the port was LISTEN with nothing ESTABLISHED, and the
            // script never got past openfemm. Where unix_s captures into temp
            // files rather than a pipe -- the unix.err note above suggests that
            // is what it does on Linux -- the unredirected line happens to
            // work. Redirecting here makes it independent of how unix_s is
            // implemented. pyfemm (subprocess.DEVNULL) and juliafemm
            // (pipeline(cmd, devnull)) already launch the engine this way.
            q = ascii(39);
            // A host that puts its own library directories in LD_LIBRARY_PATH
            // hands them to the engine, which then loads the host's copies
            // (MATLAB on Linux did: its Qt, and femm_gui died before main();
            // a report with a fix, dcm3c/femm-qt#1). Launch with the entries
            // under Scilab's installation taken out, the user's kept, and the
            // variable put back afterwards. Not macOS: /bin/sh drops DYLD_*.
            ldOld = getenv('LD_LIBRARY_PATH', '');
            ldNew = ldOld;
            if getos() <> 'Darwin' then
                sciRoot = SCI;
                k = strindex(sciRoot, '/share/scilab');
                if k <> [] then
                    sciRoot = part(sciRoot, 1:k($) - 1);
                end
                ldNew = _ld_path_without(ldOld, sciRoot);
                if ldNew <> ldOld then
                    setenv('LD_LIBRARY_PATH', ldNew);
                end
            end
            if verbose then
                // openfemm(2): the engine's stderr on the terminal Scilab was
                // started from -- /dev/tty, NOT inherited (see above) -- and
                // on /dev/null where there is none (": 2>/dev/tty" fails).
                unix_s('( if : 2>/dev/tty; then exec ' + q + exe + q + ' --port ' + ..
                       string(port) + ' --verbose </dev/null >/dev/null 2>/dev/tty; else exec ' + ..
                       q + exe + q + ' --port ' + string(port) + ..
                       ' </dev/null >/dev/null 2>&1; fi ) </dev/null >/dev/null 2>&1 &');
            else
                unix_s(q + exe + q + ' --port ' + string(port) + ..
                       ' </dev/null >/dev/null 2>&1 &');
            end
            if ldNew <> ldOld then
                setenv('LD_LIBRARY_PATH', ldOld);
            end
        end

        // Wait for TCP server. Use a flag instead of break because
        // Scilab's break does not exit a for loop from inside try/catch.
        jsock = [];
        connected = %f;
        for attempt = 1:200
            if connected then break; end
            sleep(25);
            try
                jsock = jnewInstance(Socket);
                jsock.connect(jnewInstance(InetSocketAddress, '127.0.0.1', port), 100);
                connected = %t;
            catch
                jsock = [];
                if attempt == 200 then
                    error('femm-qt launched but TCP connection failed');
                end
            end
        end
    end

    // Disable Nagle's algorithm (same as octavefemm/mathfemm/pyfemm/juliafemm)
    jsock.setTcpNoDelay(%t);

    // Wrap streams: PrintWriter with autoflush for writing,
    // BufferedReader for line-oriented reading. PrintWriter.println()
    // handles string-to-bytes + newline + flush in one call;
    // BufferedReader.readLine() blocks until a full line arrives.
    jimport('java.io.PrintWriter');
    jimport('java.io.OutputStreamWriter');
    jimport('java.io.BufferedReader');
    jimport('java.io.InputStreamReader');

    // Pin the streams to UTF-8 (the wire encoding) rather than the JVM default
    // charset, so non-ASCII paths (e.g. an umlaut in a folder) survive in both
    // directions. Recent JVMs (JEP 400) already default to UTF-8, but being
    // explicit makes it correct on any JVM. OutputStreamWriter(stream,"UTF-8")
    // is the Java 1.1 form, so it works even on old runtimes.
    conn = struct('socket', jsock, ...
                  'writer', jnewInstance(PrintWriter, ...
                      jnewInstance(OutputStreamWriter, jsock.getOutputStream(), 'UTF-8'), %t), ...
                  'reader', jnewInstance(BufferedReader, ...
                      jnewInstance(InputStreamReader, jsock.getInputStream(), 'UTF-8')));

    scifemm_ports = [scifemm_ports, port];
    scifemm_conns($+1) = conn;
    scifemm_active_port = port;

    callfemm('setcurrentdirectory(' + quote(strsubst(pwd(), '\', '/')) + ')');

endfunction

function femmselect(port)
    global scifemm_ports scifemm_active_port;

    if scifemm_ports == [] then
        error('No FEMM connections open. Call openfemm() first.');
    end
    if find(scifemm_ports == port) == [] then
        error('No FEMM connection on port ' + string(port) + '. Call openfemm() with that port first.');
    end
    scifemm_active_port = port;
endfunction

function z = callfemm(x)
    global scifemm_conns scifemm_active_port;

    if scifemm_active_port < 0 then
        error('Not connected to FEMM. Call openfemm() first.');
    end

    idx = _find_port(scifemm_active_port);
    if idx == [] then
        error('No FEMM connection on port ' + string(scifemm_active_port));
    end
    conn = scifemm_conns(idx);

    // Send command (PrintWriter.println adds newline and flushes)
    conn.writer.println(strcat(x));

    // Read response (BufferedReader.readLine blocks until newline)
    response = string(conn.reader.readLine());

    z = 0;
    if response == '' | response == 'null' then return; end
    if part(response, 1) == ' ' then return; end

    if part(response, 1) == 'e' then
        error('FEMM returns: ' + response);
    end

    // Parse result: replace I with %i for Scilab complex numbers,
    // tab-separated values to comma-separated. If evstr fails (e.g.
    // the response is a string like a filename from mi_gettitle),
    // return the raw response string instead.
    response = strsubst(response, 'I', '%i');
    response = strsubst(response, ascii(9), ',');
    try
        z = evstr(response);
    catch
        z = response;
    end
endfunction

function z = callfemm_noeval(x)
    global scifemm_conns scifemm_active_port;

    if scifemm_active_port < 0 then
        error('Not connected to FEMM. Call openfemm() first.');
    end

    idx = _find_port(scifemm_active_port);
    if idx == [] then
        error('No FEMM connection on port ' + string(scifemm_active_port));
    end
    conn = scifemm_conns(idx);

    // Send command
    conn.writer.println(strcat(x));

    // Read and discard response
    response = string(conn.reader.readLine());

    z = 0;
    if response <> '' & response <> 'null' & part(response, 1) == 'e' then
        error('FEMM returns: ' + response);
    end
endfunction

// callfemm_text(x): send a command and return its reply as text, exactly as
// sent -- for the commands whose reply IS text (*_gettitle). callfemm turns
// every I into %i and every tab into a comma and evstr's the result, which is
// right for numbers and wrong for a path.
function z = callfemm_text(x)
    global scifemm_conns scifemm_active_port;
    if scifemm_active_port < 0 then
        error('Not connected to FEMM. Call openfemm() first.');
    end
    idx = _find_port(scifemm_active_port);
    if idx == [] then
        error('No FEMM connection on port ' + string(scifemm_active_port));
    end
    conn = scifemm_conns(idx);
    conn.writer.println(strcat(x));
    z = string(conn.reader.readLine());
    if z == 'null' then
        z = '';
    end
    if part(z, 1:6) == 'error:' then
        error('FEMM returns: ' + z);
    end
endfunction

function closefemm()
    global scifemm_ports scifemm_conns scifemm_active_port;

    if scifemm_active_port < 0 then return; end

    idx = _find_port(scifemm_active_port);
    if idx <> [] then
        conn = scifemm_conns(idx);
        // Send quit command (server exits before responding)
        try conn.writer.println('quit()'); catch end
        // Close Java socket
        try conn.socket.close(); catch end
        // Remove from parallel arrays
        scifemm_ports(idx) = [];
        scifemm_conns(idx) = null();
    end

    // Brief pause for femm-qt to fully exit (same as octavefemm)
    sleep(100);

    // Switch to another open connection, or mark disconnected
    if scifemm_ports == [] then
        scifemm_active_port = -1;
    else
        scifemm_active_port = scifemm_ports($);
    end
endfunction

function opendocument(fn)
    callfemm(['open(' , quote(fn) , ')']);
endfunction

function z = getlength(x)
    y = size(x);
    if (y(1) == 1) then
        z = y(2);
    else
        z = y(1);
    end
endfunction

function s = complex2str(x)
    re = real(x);
    im = imag(x);
    if (im == 0) then
        s = sprintf('%.17g', re);
    elseif (im == 1) then
        if (re == 0) then
            s = sprintf('I');
        else
            s = sprintf('%.17g+I', re);
        end
    elseif (im == -1) then
        if (re == 0) then
            s = sprintf('-I');
        else
            s = sprintf('%.17g-I', re);
        end
    elseif (im < 0) then
        if (re ~= 0) then
            s = sprintf('%.17g-I*%.17g', re, abs(im));
        else
            s = sprintf('-I*%.17g', abs(im));
        end
    elseif (im > 0) then
        if (re ~= 0) then
            s = sprintf('%.17g+I*%.17g', re, im);
        else
            s = sprintf('I*%.17g', im);
        end
    else
        s = '';
    end
endfunction

function s = num(n)
    s = complex2str(n);
endfunction

function s = numc(n)
    s = [complex2str(n), ','];
endfunction

function y = isstr(x)
    y = (type(x) == 10)
endfunction

function s = quote(u)
    if (~isstr(u)) u = string(u); end
    bs = ascii(92);       // backslash
    dq = ascii(34);       // double quote
    v = strsubst(u, bs+bs, bs);
    v = strsubst(v, bs, bs+bs);
    s = dq + v + dq;
endfunction

function s = quotec(u)
    s = quote(u) + ","
endfunction

function s = rawquote(v)
    s = ascii(34) + v + ascii(34);
endfunction

function newdocument(n)
	callfemm('create(' + num(n) + ')' );
endfunction 


function ci_addarc(x1,y1,x2,y2,angle,maxseg)
callfemm(['ci_addarc(' , numc(x1) , numc(y1) , numc(x2) , numc(y2) , numc(angle) , num(maxseg) , ')']);

endfunction

function ci_addblocklabel(x,y)
if (argn(2)==2)
	callfemm(['ci_addblocklabel(' , numc(x) , num(y) , ')' ]);
elseif (argn(2)==1)
	callfemm(['ci_addblocklabel(' , numc(x(1)) , num(x(2)) , ')' ]);
end

endfunction

function ci_addboundprop(pname,Vs,qs,c0,c1,fmt)
select argn(2)
	case 0 then
		callfemm('ci_addboundprop()');
	case 1 then
        callfemm(['ci_addboundprop(' , quote(pname) , ')' ]);
	case 2 then
        callfemm(['ci_addboundprop(' , quotec(pname) , num(Vs) , ')' ]);
	case 3 then
        callfemm(['ci_addboundprop(' , quotec(pname) , numc(Vs) , num(qs) , ')' ]);
	case 4 then
        callfemm(['ci_addboundprop(' , quotec(pname) , numc(Vs) , numc(qs) , num(c0) , ')' ]);
	case 5 then
        callfemm(['ci_addboundprop(' , quotec(pname) , numc(Vs) , numc(qs) , numc(c0) , num(c1) , ')' ]);
	else
        callfemm(['ci_addboundprop(' , quotec(pname) , numc(Vs) , numc(qs) , numc(c0) , numc(c1) , num(fmt), ')' ]);
end

endfunction

function ci_addconductorprop(pname,Tc,qc,ptype)
select argn(2)
	case 0 then
		callfemm('ci_addconductorprop()');
	case 1 then
		callfemm(['ci_addconductorprop(' , quote(pname) , ')' ]);
	case 2 then
		callfemm(['ci_addconductorprop(' , quotec(pname) , num(Tc) , ')' ]);
	case 3 then
		callfemm(['ci_addconductorprop(' , quotec(pname) , numc(Tc) , num(qc) , ')' ]);
	else
		callfemm(['ci_addconductorprop(' , quotec(pname) , numc(Tc) , numc(qc) , num(ptype) , ')' ]);
end

endfunction

function ci_addmaterial(pname,ox,oy,ex,ey,ltx,lty)
select argn(2)
	case 0 then 
		callfemm('ci_addmaterial()');
	case 1 then
		callfemm(['ci_addmaterial(' , quote(pname) ')' ]);
	case 2 then
		callfemm(['ci_addmaterial(' , quotec(pname) , num(ox) , ')' ]);
	case 3 then 
		callfemm(['ci_addmaterial(' , quotec(pname) , numc(ox) , num(oy) , ')' ]);
	case 4 then
		callfemm(['ci_addmaterial(' , quotec(pname) , numc(ox) , numc(oy) , num(ex) , ')' ]);
	case 5 then
		callfemm(['ci_addmaterial(' , quotec(pname) , numc(ox) , numc(oy) , numc(ex) , num(ey) , ')' ]);
	case 6 then
		callfemm(['ci_addmaterial(' , quotec(pname) , numc(ox) , numc(oy) , numc(ex) , numc(ey), num(ltx) , ')' ]);
	else
		callfemm(['ci_addmaterial(' , quotec(pname) , numc(ox) , numc(oy) , numc(ex) , numc(ey), numc(ltx) , num(lty) , ')' ]);
end

endfunction

function ci_addnode(x,y)
if (argn(2)==2)
    if (getlength(x)>1)
        if (getlength(y)~=getlength(x))
            error('invalid arguments to ci_addnode');
        end
        for k=1:getlength(x)
            callfemm(['ci_addnode(' , numc(x(k)) , num(y(k)) , ')']);
        end
    else callfemm(['ci_addnode(' , numc(x) , num(y) , ')']);
    end
elseif (argn(2)==1)
    callfemm(['ci_addnode(' , numc(x(1)) , num(x(2)) , ')']);
end

endfunction

function ci_addpointprop(pname,Tp,qp)
select argn(2)
	case 0 then
		callfemm('ci_addpointprop()')
	case 1 then
		callfemm(['ci_addpointprop(' , quote(pname) , ')']);
	case 2 then
		callfemm(['ci_addpointprop(' , quotec(pname) , num(Tp) , ')']);
	else
		callfemm(['ci_addpointprop(' , quotec(pname) , numc(Tp) , num(qp) , ')']);
end

endfunction

function ci_addsegment(x1,y1,x2,y2)
if (argn(2)==4)
	callfemm(['ci_addsegment(' , numc(x1) , numc(y1) , numc(x2) , num(y2) , ')' ]);
elseif (argn(2)==2)
	callfemm(['ci_addsegment(' , numc(x1(1)) , numc(x1(2)) , numc(y1(1)) , num(y1(2)) , ')' ]);
elseif (argn(2)==1)
	callfemm(['ci_addsegment(' , numc(x1(1,1)) , numc(x1(1,2)) , numc(x1(2,1)) , num(x1(2,2)) , ')' ]);
end

endfunction

function ci_analyse(n)
if (argn(2)==1)
	callfemm(['ci_analyze(' , num(n) , ')' ]);
elseif (argn(2)==0)
	callfemm('ci_analyze()');
end

endfunction

function ci_analyze(n)
if (argn(2)==1)
	callfemm(['ci_analyze(' , num(n) , ')' ]);
elseif (argn(2)==0)
	callfemm('ci_analyze()');
end

endfunction

function ci_attachouterspace()
callfemm('ci_attachouterspace()');
endfunction

function ci_clearselected()
callfemm('ci_clearselected()');

endfunction

function ci_close()
callfemm('ci_close()');

endfunction

function ci_copyrotate(p1,p2,p3,p4)
if (argn(2)==4)
	bx=p1; by=p2; angle=p3; copies=p4;
elseif (argn(2)==3)
	bx=p1(1); by=p1(2); angle=p2; copies=p3;
end
callfemm(['ci_copyrotate(' , numc(bx) , numc(by) , numc(angle) , num(copies) , ')' ]);

endfunction

function ci_copyrotate2(p1,p2,p3,p4,p5)
if (argn(2)==5)
	bx=p1; by=p2; angle=p3; copies=p4; editaction=p5;
elseif (argn(2)==4)
	bx=p1(1); by=p1(2); angle=p2; copies=p3; editaction=p4;
end
callfemm(['ci_copyrotate(' , numc(bx) , numc(by) , numc(angle) , numc(copies) , num(editaction) , ')' ]);

endfunction

function ci_copytranslate(p1,p2,p3)
if (argn(2)==3)
	bx=p1; by=p2; copies=p3;
elseif (argn(2)==2)
	bx=p1(1); by=p1(2); copies=p2;
end
callfemm(['ci_copytranslate(' , numc(bx) , numc(by) , num(copies) , ')' ]);

endfunction

function ci_copytranslate2(p1,p2,p3,p4)
if (argn(2)==4)
	bx=p1; by=p2; copies=p3; editaction=p4;
elseif (argn(2)==3)
	bx=p1(1); by=p1(2); copies=p2; editaction=p3;
end
callfemm(['ci_copytranslate(' , numc(bx) , numc(by) , numc(copies) , num(editaction) , ')' ]);

endfunction

function z=ci_createmesh()
z=callfemm('ci_createmesh()');

endfunction

function ci_createradius(x,y,r)
callfemm(['ci_createradius(' , numc(x) , numc(y), num(r) , ')' ]);

endfunction

function ci_defineouterspace(Zo,Ro,Ri)
callfemm(['ci_defineouterspace(' , numc(Zo) , numc(Ro) , num(Ri) , ')' ]);
endfunction

function ci_deleteboundprop(n)
callfemm(['ci_deleteboundprop(' , quote(n) , ')' ]);

endfunction

function ci_deleteconductor(n)
callfemm(['ci_deleteconductor(' , quote(n) , ')' ]);

endfunction

function ci_deletematerial(n)
callfemm(['ci_deletematerial(' , quote(n) , ')' ]);

endfunction

function ci_deletepointprop(n)
callfemm(['ci_deletepointprop(' , quote(n) , ')' ]);

endfunction

function ci_deleteselected()
callfemm('ci_deleteselected()');

endfunction

function ci_deleteselectedarcsegments()
callfemm('ci_deleteselectedarcsegments()');

endfunction

function ci_deleteselectedlabels()
callfemm('ci_deleteselectedlabels()');

endfunction

function ci_deleteselectednodes()
callfemm('ci_deleteselectednodes()');

endfunction

function ci_deleteselectedsegments()
callfemm('ci_deleteselectedsegments()');

endfunction

function ci_detachouterspace()
callfemm('ci_detachouterspace()');
endfunction

function ci_drawarc(p1,p2,p3,p4,p5,p6)
if (argn(2)==6)
	x1=p1; y1=p2; x2=p3; y2=p4; angle=p5; maxseg=p6;
elseif (argn(2)==4)
	x1=p1(1); y1=p1(2); x2=p2(1); y2=p2(2); angle=p3; maxseg=p4;
elseif (argn(2)==3)
	x1=p1(1,1); y1=p1(1,2); x2=p1(2,1); y2=p1(2,2); angle=p2; maxseg=p3;
end
	ci_addnode(x1,y1);
      ci_addnode(x2,y2);
      ci_addarc(x1,y1,x2,y2,angle,maxseg);

endfunction

function ci_drawline(p1,p2,p3,p4)
if (argn(2)==4)
	x1=p1; y1=p2; x2=p3; y2=p4;
elseif (argn(2)==2)
	x1=p1(1); y1=p1(2); x2=p2(1); y2=p2(2);
elseif (argn(2)==1)
	x1=p1(1,1); y1=p1(1,2); x2=p1(2,1); y2=p1(2,2);
end
	ci_addnode(x1,y1);
	ci_addnode(x2,y2);
	ci_addsegment(x1,y1,x2,y2);

endfunction

function ci_drawpolygon(p)
	ci_drawpolyline(p);
	n=getlength(p);
	ci_drawline(p(1,1),p(1,2),p(n,1),p(n,2));

endfunction

function ci_drawpolyline(p)
	n=getlength(p);
	for k = 1:(n-1)
		ci_drawline(p(k,1),p(k,2),p(k+1,1),p(k+1,2));
	end

endfunction

function ci_drawrectangle(p1,p2,p3,p4)
if (argn(2)==4)
	x1=p1; y1=p2; x2=p3; y2=p4;
elseif (argn(2)==2)
	x1=p1(1); y1=p1(2); x2=p2(1); y2=p2(2);
elseif (argn(2)==1)
	x1=p1(1,1); y1=p1(1,2); x2=p1(2,1); y2=p1(2,2);
end
ci_drawpolygon([x1,y1;x1,y2;x2,y2;x2,y1]);

endfunction

function ci_getmaterial(matname)
callfemm(['ci_getmaterial(' , quote(matname) , ')' ]);


endfunction

function vu=ci_getview()
    // tempname NEEDS the parentheses here: in Scilab a bare function
    // name binds the function pointer, not its result. It also CREATES
    // the file, so the base path has to be cleaned up as well.
    base=tempname();
    fname=base+".png";
    callfemm(['ci_savebitmap(', quote(fname), ')']);
    // Stock Scilab has no imread; it comes from an image module on
    // ATOMS. Say so, rather than dying on "Undefined variable: imread".
    if ~isdef('imread') then
        mdelete(fname); mdelete(base);
        error('ci_getview needs imread, which stock Scilab does not provide. Install an image module such as IPCV or SIVP from ATOMS.');
    end
    // No format argument: femm-qt writes PNG, and IPCV ignores the
    // argument anyway, so naming a format there only misleads.
    vu=imread(fname);
    // mdelete, not a shell "del": the toolbox also runs on Linux and
    // macOS. It is silent on a path that does not exist.
    mdelete(fname); mdelete(base);
endfunction

function ci_hidegrid()
callfemm('ci_hidegrid()');

endfunction

function ci_hidenames()
callfemm('ci_shownames(0)');

endfunction

function ci_loadsolution()
callfemm('ci_loadsolution()');

endfunction

function ci_maximize()
	callfemm('ci_maximize()');

endfunction

function ci_minimize()
	callfemm('ci_minimize()');

endfunction

function ci_mirror(p1,p2,p3,p4)
if (argn(2)==4)
	x1=p1; y1=p2; x2=p3; y2=p4;
elseif (argn(2)==2)
	x1=p1(1); y1=p1(2); x2=p2(1); y2=p2(2); 
elseif (argn(2)==1)
	x1=p1(1,1); y1=p1(1,2); x2=p1(2,1); y2=p1(2,2);
end
callfemm(['ci_mirror(' , numc(x1) , numc(y1) , numc(x2) , num(y2) , ')' ]);

endfunction

function ci_mirror2(p1,p2,p3,p4,p5)
if (argn(2)==5)
	x1=p1; y1=p2; x2=p3; y2=p4; editaction=p5;
elseif (argn(2)==3)
	x1=p1(1); y1=p1(2); x2=p2(1); y2=p2(2); editaction=p3;
elseif (argn(2)==2)
	x1=p1(1,1); y1=p1(1,2); x2=p1(2,1); y2=p1(2,2); editaction=p2;
end
callfemm(['ci_mirror(' , numc(x1) , numc(y1) , numc(x2) , numc(y2) , num(editaction) , ')' ]);

endfunction

function ci_modifyboundprop(pname,pnum,pval)
        if (pnum==0)
                callfemm(['ci_modifyboundprop(' , quotec(pname) , numc(pnum) , quote(pval) , ')']);
        else
                callfemm(['ci_modifyboundprop(' , quotec(pname) , numc(pnum) , num(pval) , ')']);
        end

endfunction

function ci_modifyconductorprop(pname,pnum,pval)
        if (pnum==0)
                callfemm(['ci_modifyconductorprop(' , quotec(pname) , numc(pnum) , quote(pval) , ')']);
	  else
                callfemm(['ci_modifyconductorprop(' , quotec(pname) , numc(pnum) , num(pval) , ')']);
        end

endfunction

function ci_modifymaterial(pname,pnum,pval)
        if (pnum==0)
                callfemm(['ci_modifymaterial(' , quotec(pname) , numc(pnum) , quote(pval) , ')']);
	  else
                callfemm(['ci_modifymaterial(' , quotec(pname) , numc(pnum) , num(pval) , ')']);
        end

endfunction

function ci_modifypointprop(pname,pnum,pval)
        if (pnum==0)
                callfemm(['ci_modifypointprop(' , quotec(pname) , numc(pnum) , quote(pval) , ')']);
        else
                callfemm(['ci_modifypointprop(' , quotec(pname) , numc(pnum) , num(pval) , ')']);
        end

endfunction

function ci_moverotate(p1,p2,p3)
if (argn(2)==3)
	bx=p1; by=p2; shiftangle=p3;
elseif (argn(2)==2)
	bx=p1(1); by=p1(2); shiftangle=p2;
end
callfemm(['ci_moverotate(' , numc(bx) , numc(by) , num(shiftangle) , ')' ]);

endfunction

function ci_moverotate2(bx,by,shiftangle,editaction)
callfemm(['ci_moverotate(' , numc(bx) , numc(by) , numc(shiftangle) , num(editaction) , ')' ]);
endfunction

function ci_movetranslate(bx,by)
if (argn(2)==2)
	callfemm(['ci_movetranslate(' , numc(bx) , num(by) ')' ]);
elseif (argn(2)==1)
	callfemm(['ci_movetranslate(' , numc(bx(1)) , num(bx(2)) ')' ]);
end

endfunction

function ci_movetranslate2(p1,p2,p3)
if (argn(2)==3)
	bx=p1; by=p2; editaction=p3;
elseif (argn(2)==2)
	bx=p1(1); by=p1(2); editaction=p2;
end
callfemm(['ci_movetranslate(' , numc(bx) , numc(by) , num(editaction) , ')' ]);

endfunction

function ci_probdef(units, ptype, frequency, precision, depth, minangle)
callfemm(['ci_probdef(' , quotec(units) , quotec(ptype) , numc(frequency) , numc(precision) , numc(depth) , num(minangle) , ')']);

endfunction

function ci_purgemesh()
callfemm('ci_purgemesh()');

endfunction

function ci_readdxf(docname)
callfemm(['ci_readdxf(' , quote(docname) , ')' ]);

endfunction

function ci_refreshview()
callfemm('ci_refreshview()');

endfunction

function ci_resize(nWidth,nHeight)
	callfemm(['ci_resize(', numc(nWidth), num(nHeight), ')' ]);

endfunction

function ci_restore()
	callfemm('ci_restore()');

endfunction

function ci_saveas(fn)
callfemm(['ci_saveas(' , quote(fn) , ')']);

endfunction

function ci_savebitmap(n)
callfemm(['ci_savebitmap(' , quote(n) , ')' ]);

endfunction

function ci_savedxf(docname)
callfemm(['ci_savedxf(' , quote(docname) , ')' ]);

endfunction

function ci_savemetafile(n)
callfemm(['ci_savemetafile(' , quote(n) , ')' ]);

endfunction

function ci_scale(p1,p2,p3)
if (argn(2)==3)
	bx=p1; by=p2; sc=p3;
elseif (argn(2)==2)
	bx=p1(1); by=p1(2); sc=p2;
end
callfemm(['ci_scale(' , numc(bx) , numc(by) , numc(sc) , ')' ]);

endfunction

function ci_scale2(p1,p2,p3,p4)
if (argn(2)==4)
	bx=p1; by=p2; sc=p3; ea=p4;
elseif (argn(2)==3)
	bx=p1(1); by=p1(2); sc=p2; ea=p3;
end
callfemm(['ci_scale(' , numc(bx) , numc(by) , numc(sc) , num(ea) , ')' ]);

endfunction

function z=ci_selectarcsegment(x,y)
if (argn(2)==2)
	z=callfemm(['ci_selectarcsegment(' , numc(x) , num(y) , ')']);
elseif (argn(2)==1)
	z=callfemm(['ci_selectarcsegment(' , numc(x(1)) , num(x(2)) , ')']);
end
 
endfunction

function ci_selectgroup(gr)
callfemm(['ci_selectgroup(' , num(gr) , ')' ]);

endfunction

function z=ci_selectlabel(x,y)
if (argn(2)==2)
	z=callfemm(['ci_selectlabel(' , numc(x) , num(y) , ')']);
elseif (argn(2)==1)
	z=callfemm(['ci_selectlabel(' , numc(x(1)) , num(x(2)) , ')']);
end

endfunction

function z=ci_selectnode(x,y) 
if (argn(2)==2)
	z=callfemm(['ci_selectnode(' , numc(x) , num(y) , ')']);
elseif (argn(2)==1)
	z=callfemm(['ci_selectnode(' , numc(x(1)) , num(x(2)) , ')']);
end

endfunction

function z=ci_selectsegment(x,y)
if (argn(2)==2)
	z=callfemm(['ci_selectsegment(' , numc(x) , num(y) , ')']);
elseif (argn(2)==1)
	z=callfemm(['ci_selectsegment(' , numc(x(1)) , num(x(2)) , ')']);
end

endfunction

function ci_setarcsegmentprop(maxsegdeg,propname,hide,group,incond)
callfemm(['ci_setarcsegmentprop(' , numc(maxsegdeg) , quotec(propname) , numc(hide) , numc(group) , quote(incond) , ')' ]);

endfunction

function ci_setblockprop(blockname,automesh,meshsize,group)
callfemm(['ci_setblockprop(' , quotec(blockname) , numc(automesh) , numc(meshsize) , num(group) , ')']);

endfunction

function ci_seteditmode(editmode)
callfemm(['ci_seteditmode(' , quote(editmode) , ')' ]);

endfunction

function ci_setfocus(docname)
callfemm(['ci_setfocus(' , quote(docname) , ')' ]);

endfunction

function ci_setgrid(density,ptype)
callfemm(['ci_setgrid(' , numc(density) , quote(ptype) , ')' ]);

endfunction

function z=ci_setgroup(n)
z=callfemm(['ci_setgroup(' , num(n) , ')' ]);



endfunction

function ci_setnodeprop(nodeprop,groupno,inconductor)
callfemm(['ci_setnodeprop(' , quotec(nodeprop) , numc(groupno) , quote(inconductor) , ')']);

endfunction

function ci_setsegmentprop(pn,es,am,hi,gr, inconductor)
callfemm(['ci_setsegmentprop(' , quotec(pn) , numc(es) , numc(am) , numc(hi) , numc(gr) , quote(inconductor) , ')']);

endfunction

function ci_showgrid()
callfemm('ci_showgrid()');

endfunction

function ci_showmesh()
callfemm('ci_showmesh()');

endfunction

function ci_shownames()
callfemm('ci_shownames(1)');

endfunction

function ci_snapgridoff()
callfemm('ci_gridsnap(""off"")');

endfunction

function ci_snapgridon()
callfemm('ci_gridsnap(""on"")');

endfunction

function ci_zoom(x1,y1,x2,y2)
if (argn(2)==4)
	callfemm(['ci_zoom(' , numc(x1) , numc(y1) , numc(x2) , num(y2) , ')' ]);
elseif (argn(2)==2)
	callfemm(['ci_zoom(' , numc(x1(1)) , numc(x1(2)) , numc(y1(1)) , num(y1(2)) , ')' ]);
elseif (argn(2)==1)
	callfemm(['ci_zoom(' , numc(x1(1,1)) , numc(x1(1,2)) , numc(x1(2,1)) , num(x1(2,2)) , ')' ]);
end

endfunction

function ci_zoomin()
callfemm('ci_zoomin()');

endfunction

function ci_zoomnatural()
callfemm('ci_zoomnatural()');

endfunction

function ci_zoomout()
callfemm('ci_zoomout()');

endfunction

function co_addcontour(x,y)
if (argn(2)==2)
	callfemm(['co_addcontour(' , numc(x) , num(y) , ')' ]);
elseif (argn(2)==1)
	callfemm(['co_addcontour(' , numc(x(1)) , num(x(2)) , ')' ]);
end

endfunction

function co_bendcontour(tta,dtta)
callfemm(['co_bendcontour(' , numc(tta) , num(dtta) , ')' ]);

endfunction

function z=co_blockintegral(ptype)
z=callfemm(['co_blockintegral(' , num(ptype) , ')' ]);
        
endfunction

function co_clearblock()
callfemm('co_clearblock()');

endfunction

function co_clearcontour()
callfemm('co_clearcontour()');

endfunction

function co_close()
callfemm('co_close()');

endfunction

function z=co_getconductorproperties(pname)
z=callfemm(['co_getconductorproperties(' , quote(pname) , ')' ]);

endfunction

function z=co_gete(x,y)
if (argn(2)==2)
	z=co_getpointvalues(x,y); z=z(:,6:7);
elseif (argn(2)==1)
	z=co_getpointvalues(x); z=z(:,6:7);
end

endfunction

function z=co_getelement(n)
z=callfemm(['co_getelement(' , num(n) , ')' ]);


endfunction

function z=co_getj(x,y)
if (argn(2)==2)
	z=co_getpointvalues(x,y); z=z(:,2:3);
elseif (argn(2)==1)
	z=co_getpointvalues(x); z=z(:,2:3);
end

endfunction

function z=co_getk(x,y)
if (argn(2)==2)
	z=co_getpointvalues(x,y); z=z(:,4:5);
elseif (argn(2)==1)
	z=co_getpointvalues(x); z=z(:,4:5);
end

endfunction

function z=co_getnode(n)
z=callfemm(['co_getnode(' , num(n) , ')' ]);

endfunction

function z=co_getpointvalues(x,y)
if (argn(2)==2)
	n=getlength(x);
	if (getlength(y)~=n)
		error('must be same number of entries in X and Y arrays');
	end
	z=zeros(n,15);
	for k=1:n
		z(k,:)=callfemm(['co_getpointvalues(' , numc(x(k)) , num(y(k)) , ')' ]);
	end
elseif (argn(2)==1)
	n=size(x); n=n(1);
	z=zeros(n,15);
	for k=1:n
		z(k,:)=callfemm(['co_getpointvalues(' , numc(x(k,1)) , num(x(k,2)) , ')' ]);
	end
end

endfunction

function z=co_getprobleminfo()
z=callfemm('co_getprobleminfo()');

endfunction

function z=co_getv(x,y)
if (argn(2)==2)
	z=co_getpointvalues(x,y); z=z(:,1);
elseif (argn(2)==1)
	z=co_getpointvalues(x); z=z(:,1);
end

endfunction

function vu=co_getview()
    // tempname NEEDS the parentheses here: in Scilab a bare function
    // name binds the function pointer, not its result. It also CREATES
    // the file, so the base path has to be cleaned up as well.
    base=tempname();
    fname=base+".png";
    callfemm(['co_savebitmap(', quote(fname), ')']);
    // Stock Scilab has no imread; it comes from an image module on
    // ATOMS. Say so, rather than dying on "Undefined variable: imread".
    if ~isdef('imread') then
        mdelete(fname); mdelete(base);
        error('co_getview needs imread, which stock Scilab does not provide. Install an image module such as IPCV or SIVP from ATOMS.');
    end
    // No format argument: femm-qt writes PNG, and IPCV ignores the
    // argument anyway, so naming a format there only misleads.
    vu=imread(fname);
    // mdelete, not a shell "del": the toolbox also runs on Linux and
    // macOS. It is silent on a path that does not exist.
    mdelete(fname); mdelete(base);
endfunction

function co_groupselectblock(n)
if(argn(2)==1)
callfemm(['co_groupselectblock(' , num(n) , ')' ]);
else
callfemm('co_groupselectblock()');
end

endfunction

function co_hidecontourplot()
callfemm('co_hidecontourplot()');

endfunction

function co_hidedensityplot()
callfemm('co_hidedensityplot()');

endfunction

function co_hidegrid()
callfemm('co_hidegrid()');

endfunction

function co_hidemesh()
callfemm('co_hidemesh()');

endfunction

function co_hidenames()
callfemm('co_shownames(0)');

endfunction

function co_hidepoints()
callfemm('co_hidepoints()');

endfunction

function z=co_lineintegral(ptype)
z=callfemm(['co_lineintegral(' , num(ptype) , ')' ]);

endfunction

function co_makeplot(plottype,numpoints,filename,fileformat)
if (argn(2)==4)
callfemm(['co_makeplot(' , numc(plottype) , numc(numpoints) , quotec(filename) , num(fileformat) , ')' ]);
end
if (argn(2)==3)
callfemm(['co_makeplot(' , numc(plottype) , numc(numpoints) , quote(filename) , ')' ]);
end
if (argn(2)==2)
callfemm(['co_makeplot(' , numc(plottype) , num(numpoints) , ')' ]);
end

endfunction

function co_maximize()
	callfemm('co_maximize()');

endfunction

function co_minimize()
	callfemm('co_minimize()');

endfunction

function z=co_numelements()
z=callfemm('co_numelements()');

endfunction

function z=co_numnodes()
z=callfemm('co_numnodes()');

endfunction

function co_refreshview()
callfemm('co_refreshview()');

endfunction

function co_reload()
callfemm('co_reload()');

endfunction

function co_resize(nWidth,nHeight)
	callfemm(['co_resize(', numc(nWidth), num(nHeight), ')' ]);

endfunction

function co_restore()
	callfemm('co_restore()');

endfunction

function co_savebitmap(fn)
callfemm(['co_savebitmap(' , quote(fn) , ')' ]);

endfunction

function co_savemetafile(fn)
callfemm(['co_savemetafile(' , quote(fn) , ')' ]);

endfunction

function co_selectblock(x,y)
if (argn(2)==2)
	callfemm(['co_selectblock(' , numc(x) , num(y) , ')' ]);
elseif (argn(2)==1)
	callfemm(['co_selectblock(' , numc(x(1)) , num(x(2)) , ')' ]);
end

endfunction

function co_selectconductor(pname)
callfemm(['co_selectconductor(' , quote(pname) , ')' ]);
endfunction

function co_selectpoint(x,y)
if (argn(2)==2)
	callfemm(['co_selectpoint(' , numc(x) , num(y) , ')' ]);
elseif (argn(2)==1)
	callfemm(['co_selectpoint(' , numc(x(1)) , num(x(2)) , ')' ]);
end

endfunction

function co_seteditmode(mode)
callfemm(['co_seteditmode(' , quote(mode) , ')' ]);

endfunction

function co_setgrid(density,ptype)
callfemm(['co_setgrid(' , numc(density) , quote(ptype) , ')' ]);

endfunction

function co_showcontourplot(numcontours,al,au)
callfemm(['co_showcontourplot(' , numc(numcontours) , numc(al) , num(au) , ')' ]);

endfunction

function co_showdensityplot(legend,gscale,ptype,bu,bl)
callfemm(['co_showdensityplot(' , numc(legend) , numc(gscale) , numc(ptype) , numc(bu) , num(bl) , ')' ]);

endfunction

function co_showgrid()
callfemm('co_showgrid()');

endfunction

function co_showmesh()
callfemm('co_showmesh()');

endfunction

function co_shownames()
callfemm('co_shownames(1)');

endfunction

function co_showpoints()
callfemm('co_showpoints()');

endfunction

function co_showvectorplot(plottype,scalefactor)
if (argn(2)==2)
	callfemm(['co_showvectorplot(' , numc(plottype) , num(scalefactor) , ')' ]);
elseif (argn(2)==1)
	callfemm(['co_showvectorplot(' , num(plottype) , ')' ]);
end

endfunction

function co_smooth(flag)
callfemm(['co_smooth(' , quote(flag) , ')' ]);

endfunction

function co_smoothoff()
callfemm('co_smooth(""off"")');

endfunction

function co_smoothon()
callfemm('co_smooth(""on"")');

endfunction

function co_snapgrid(flag)
callfemm(['co_gridsnap(' , quote(flag) , ')' ]);

endfunction

// The name the manual documents; co_snapgrid is the historical
// wrapper name and appears nowhere in the documentation.
function co_gridsnap(flag)
callfemm(['co_gridsnap(' , quote(flag) , ')' ]);

endfunction

function co_snapgridoff()
callfemm('co_gridsnap(""off"")');

endfunction

function co_snapgridon()
callfemm('co_gridsnap(""on"")');

endfunction

function co_zoom(x1,y1,x2,y2)
if (argn(2)==4)
	callfemm(['co_zoom(' , numc(x1) , numc(y1) , numc(x2) , num(y2) , ')' ]);
elseif (argn(2)==2)
	callfemm(['co_zoom(' , numc(x1(1)) , numc(x1(2)) , numc(y1(1)) , num(y1(2)) , ')' ]);
elseif (argn(2)==1)
	callfemm(['co_zoom(' , numc(x1(1,1)) , numc(x1(1,2)) , numc(x1(2,1)) , num(x1(2,2)) , ')' ]);
end

endfunction

function co_zoomin()
callfemm('co_zoomin()');

endfunction

function co_zoomnatural()
callfemm('co_zoomnatural()');

endfunction

function co_zoomout()
callfemm('co_zoomout()');

endfunction

function ei_addarc(x1,y1,x2,y2,angle,maxseg)
callfemm(['ei_addarc(' , numc(x1) , numc(y1) , numc(x2) , numc(y2) , numc(angle) , num(maxseg) , ')']);

endfunction

function ei_addblocklabel(x,y)
if (argn(2)==2)
	callfemm(['ei_addblocklabel(' , numc(x) , num(y) , ')' ]);
elseif (argn(2)==1)
	callfemm(['ei_addblocklabel(' , numc(x(1)) , num(x(2)) , ')' ]);
end

endfunction

function ei_addboundprop(pname,vs,qs,c0,c1,fmt)
        callfemm(['ei_addboundprop(' , quotec(pname) , numc(vs) , numc(qs) , numc(c0) , numc(c1) , num(fmt) , ')' ]);

endfunction

function ei_addconductorprop(pname,vc,qc,ptype)
callfemm(['ei_addconductorprop(' , quotec(pname) , numc(vc) , numc(qc) , num(ptype) , ')' ]);

endfunction

function ei_addmaterial(pname,ex,ey,qv)
callfemm(['ei_addmaterial(' , quotec(pname) , numc(ex) , numc(ey) , num(qv) , ')' ]);

endfunction

function ei_addnode(x,y)
if (argn(2)==2)
    if (getlength(x)>1)
        if (getlength(y)~=getlength(x))
            error('invalid arguments to ei_addnode');
        end
        for k=1:getlength(x)
            callfemm(['ei_addnode(' , numc(x(k)) , num(y(k)) , ')']);
        end
    else callfemm(['ei_addnode(' , numc(x) , num(y) , ')']);
    end
elseif (argn(2)==1)
    callfemm(['ei_addnode(' , numc(x(1)) , num(x(2)) , ')']);
end

endfunction

function ei_addpointprop(pname,vp,qp)
callfemm(['ei_addpointprop(' , quotec(pname) , numc(vp) , num(qp) , ')']);

endfunction

function ei_addsegment(x1,y1,x2,y2)
if (argn(2)==4)
	callfemm(['ei_addsegment(' , numc(x1) , numc(y1) , numc(x2) , num(y2) , ')' ]);
elseif (argn(2)==2)
	callfemm(['ei_addsegment(' , numc(x1(1)) , numc(x1(2)) , numc(y1(1)) , num(y1(2)) , ')' ]);
elseif (argn(2)==1)
	callfemm(['ei_addsegment(' , numc(x1(1,1)) , numc(x1(1,2)) , numc(x1(2,1)) , num(x1(2,2)) , ')' ]);
end

endfunction

function ei_analyse(n)
if (argn(2)==1)
	callfemm(['ei_analyze(' , num(n) , ')' ]);
elseif (argn(2)==0)
	callfemm('ei_analyze()');
end

endfunction

function ei_analyze(n)
if (argn(2)==1)
	callfemm(['ei_analyze(' , num(n) , ')' ]);
elseif (argn(2)==0)
	callfemm('ei_analyze()');
end

endfunction

function ei_attachouterspace()
callfemm('ei_attachouterspace()');

endfunction

function ei_clearselected()
callfemm('ei_clearselected()');

endfunction

function ei_close()
callfemm('ei_close()');

endfunction

function ei_copyrotate(p1,p2,p3,p4)
if (argn(2)==4)
	bx=p1; by=p2; angle=p3; copies=p4;
elseif (argn(2)==3)
	bx=p1(1); by=p1(2); angle=p2; copies=p3;
end
callfemm(['ei_copyrotate(' , numc(bx) , numc(by) , numc(angle) , num(copies) , ')' ]);

endfunction

function ei_copyrotate2(p1,p2,p3,p4,p5)
if (argn(2)==5)
	bx=p1; by=p2; angle=p3; copies=p4; editaction=p5;
elseif (argn(2)==4)
	bx=p1(1); by=p1(2); angle=p2; copies=p3; editaction=p4;
end
callfemm(['ei_copyrotate(' , numc(bx) , numc(by) , numc(angle) , numc(copies) , num(editaction) , ')' ]);

endfunction

function ei_copytranslate(p1,p2,p3)
if (argn(2)==3)
	bx=p1; by=p2; copies=p3;
elseif (argn(2)==2)
	bx=p1(1); by=p1(2); copies=p2;
end
callfemm(['ei_copytranslate(' , numc(bx) , numc(by) , num(copies) , ')' ]);

endfunction

function ei_copytranslate2(p1,p2,p3,p4)
if (argn(2)==4)
	bx=p1; by=p2; copies=p3; editaction=p4;
elseif (argn(2)==3)
	bx=p1(1); by=p1(2); copies=p2; editaction=p3;
end
callfemm(['ei_copytranslate(' , numc(bx) , numc(by) , numc(copies) , num(editaction) , ')' ]);

endfunction

function z=ei_createmesh()
z=callfemm('ei_createmesh()');

endfunction

function ei_createradius(x,y,r)
callfemm(['ei_createradius(' , numc(x) , numc(y), num(r) , ')' ]);

endfunction

function ei_defineouterspace(Zo,Ro,Ri)
callfemm(['ei_defineouterspace(' , numc(Zo) , numc(Ro) , num(Ri) , ')' ]);

endfunction

function ei_deleteboundprop(n)
callfemm(['ei_deleteboundprop(' , quote(n) , ')' ]);

endfunction

function ei_deleteconductor(n)
callfemm(['ei_deleteconductor(' , quote(n) , ')' ]);

endfunction

function ei_deletematerial(n)
callfemm(['ei_deletematerial(' , quote(n) , ')' ]);

endfunction

function ei_deletepointprop(n)
callfemm(['ei_deletepointprop(' , quote(n) , ')' ]);

endfunction

function ei_deleteselected()
callfemm('ei_deleteselected()');

endfunction

function ei_deleteselectedarcsegments()
callfemm('ei_deleteselectedarcsegments()');

endfunction

function ei_deleteselectedlabels()
callfemm('ei_deleteselectedlabels()');

endfunction

function ei_deleteselectednodes()
callfemm('ei_deleteselectednodes()');

endfunction

function ei_deleteselectedsegments()
callfemm('ei_deleteselectedsegments()');

endfunction

function ei_detachouterspace()
callfemm('ei_detachouterspace()');

endfunction

function ei_drawarc(p1,p2,p3,p4,p5,p6)
if (argn(2)==6)
	x1=p1; y1=p2; x2=p3; y2=p4; angle=p5; maxseg=p6;
elseif (argn(2)==4)
	x1=p1(1); y1=p1(2); x2=p2(1); y2=p2(2); angle=p3; maxseg=p4;
elseif (argn(2)==3)
	x1=p1(1,1); y1=p1(1,2); x2=p1(2,1); y2=p1(2,2); angle=p2; maxseg=p3;
end
	ei_addnode(x1,y1);
      ei_addnode(x2,y2);
      ei_addarc(x1,y1,x2,y2,angle,maxseg);

endfunction

function ei_drawline(p1,p2,p3,p4)
if (argn(2)==4)
	x1=p1; y1=p2; x2=p3; y2=p4;
elseif (argn(2)==2)
	x1=p1(1); y1=p1(2); x2=p2(1); y2=p2(2);
elseif (argn(2)==1)
	x1=p1(1,1); y1=p1(1,2); x2=p1(2,1); y2=p1(2,2);
end
	ei_addnode(x1,y1);
	ei_addnode(x2,y2);
	ei_addsegment(x1,y1,x2,y2);

endfunction

function ei_drawpolygon(p)
	ei_drawpolyline(p);
	n=getlength(p);
	ei_drawline(p(1,1),p(1,2),p(n,1),p(n,2));

endfunction

function ei_drawpolyline(p)
	n=getlength(p);
	for k = 1:(n-1)
		ei_drawline(p(k,1),p(k,2),p(k+1,1),p(k+1,2));
	end

endfunction

function ei_drawrectangle(p1,p2,p3,p4)
if (argn(2)==4)
	x1=p1; y1=p2; x2=p3; y2=p4;
elseif (argn(2)==2)
	x1=p1(1); y1=p1(2); x2=p2(1); y2=p2(2);
elseif (argn(2)==1)
	x1=p1(1,1); y1=p1(1,2); x2=p1(2,1); y2=p1(2,2);
end
ei_drawpolygon([x1,y1;x1,y2;x2,y2;x2,y1]);

endfunction

function ei_getmaterial(matname)
callfemm(['ei_getmaterial(' , quote(matname) , ')' ]);

endfunction

function vu=ei_getview()
    // tempname NEEDS the parentheses here: in Scilab a bare function
    // name binds the function pointer, not its result. It also CREATES
    // the file, so the base path has to be cleaned up as well.
    base=tempname();
    fname=base+".png";
    callfemm(['ei_savebitmap(', quote(fname), ')']);
    // Stock Scilab has no imread; it comes from an image module on
    // ATOMS. Say so, rather than dying on "Undefined variable: imread".
    if ~isdef('imread') then
        mdelete(fname); mdelete(base);
        error('ei_getview needs imread, which stock Scilab does not provide. Install an image module such as IPCV or SIVP from ATOMS.');
    end
    // No format argument: femm-qt writes PNG, and IPCV ignores the
    // argument anyway, so naming a format there only misleads.
    vu=imread(fname);
    // mdelete, not a shell "del": the toolbox also runs on Linux and
    // macOS. It is silent on a path that does not exist.
    mdelete(fname); mdelete(base);
endfunction

function ei_hidegrid()
callfemm('ei_hidegrid()');

endfunction

function ei_hidenames()
callfemm('ei_shownames(0)');

endfunction

function ei_loadsolution()
callfemm('ei_loadsolution()');

endfunction

function ei_maximize()
	callfemm('ei_maximize()');

endfunction

function ei_minimize()
	callfemm('ei_minimize()');

endfunction

function ei_mirror(p1,p2,p3,p4)
if (argn(2)==4)
	x1=p1; y1=p2; x2=p3; y2=p4;
elseif (argn(2)==2)
	x1=p1(1); y1=p1(2); x2=p2(1); y2=p2(2); 
elseif (argn(2)==1)
	x1=p1(1,1); y1=p1(1,2); x2=p1(2,1); y2=p1(2,2);
end
callfemm(['ei_mirror(' , numc(x1) , numc(y1) , numc(x2) , num(y2) , ')' ]);

endfunction

function ei_mirror2(p1,p2,p3,p4,p5)
if (argn(2)==5)
	x1=p1; y1=p2; x2=p3; y2=p4; editaction=p5;
elseif (argn(2)==3)
	x1=p1(1); y1=p1(2); x2=p2(1); y2=p2(2); editaction=p3;
elseif (argn(2)==2)
	x1=p1(1,1); y1=p1(1,2); x2=p1(2,1); y2=p1(2,2); editaction=p2;
end
callfemm(['ei_mirror(' , numc(x1) , numc(y1) , numc(x2) , numc(y2) , num(editaction) , ')' ]);

endfunction

function ei_modifyboundprop(pname,pnum,pval)
        if (pnum==0)
                callfemm(['ei_modifyboundprop(' , quotec(pname) , numc(pnum) , quote(pval) , ')']);
        else
                callfemm(['ei_modifyboundprop(' , quotec(pname) , numc(pnum) , num(pval) , ')']);
        end

endfunction

function ei_modifyconductorprop(pname,pnum,pval)
        if (pnum==0)
                callfemm(['ei_modifyconductorprop(' , quotec(pname) , numc(pnum) , quote(pval) , ')']);
	  else
                callfemm(['ei_modifyconductorprop(' , quotec(pname) , numc(pnum) , num(pval) , ')']);
        end

endfunction

function ei_modifymaterial(pname,pnum,pval)
        if (pnum==0)
                callfemm(['ei_modifymaterial(' , quotec(pname) , numc(pnum) , quote(pval) , ')']);
	  else
                callfemm(['ei_modifymaterial(' , quotec(pname) , numc(pnum) , num(pval) , ')']);
        end

endfunction

function ei_modifypointprop(pname,pnum,pval)
        if (pnum==0)
                callfemm(['ei_modifypointprop(' , quotec(pname) , numc(pnum) , quote(pval) , ')']);
        else
                callfemm(['ei_modifypointprop(' , quotec(pname) , numc(pnum) , num(pval) , ')']);
        end

endfunction

function ei_moverotate(p1,p2,p3)
if (argn(2)==3)
	bx=p1; by=p2; shiftangle=p3;
elseif (argn(2)==2)
	bx=p1(1); by=p1(2); shiftangle=p2;
end
callfemm(['ei_moverotate(' , numc(bx) , numc(by) , num(shiftangle) , ')' ]);

endfunction

function ei_moverotate2(bx,by,shiftangle,editaction)
callfemm(['ei_moverotate(' , numc(bx) , numc(by) , numc(shiftangle) , num(editaction) , ')' ]);
endfunction

function ei_movetranslate(bx,by)
if (argn(2)==2)
	callfemm(['ei_movetranslate(' , numc(bx) , num(by) ')' ]);
elseif (argn(2)==1)
	callfemm(['ei_movetranslate(' , numc(bx(1)) , num(bx(2)) ')' ]);
end

endfunction

function ei_movetranslate2(p1,p2,p3)
if (argn(2)==3)
	bx=p1; by=p2; editaction=p3;
elseif (argn(2)==2)
	bx=p1(1); by=p1(2); editaction=p2;
end
callfemm(['ei_movetranslate(' , numc(bx) , numc(by) , num(editaction) , ')' ]);

endfunction

function ei_probdef(units, ptype, precision, depth, minangle)
callfemm(['ei_probdef(' , quotec(units) , quotec(ptype) , numc(precision) , numc(depth) , num(minangle) , ')']);

endfunction

function ei_purgemesh()
callfemm('ei_purgemesh()');

endfunction

function ei_readdxf(docname)
callfemm(['ei_readdxf(' , quote(docname) , ')' ]);

endfunction

function ei_refreshview()
callfemm('ei_refreshview()');

endfunction

function ei_resize(nWidth,nHeight)
	callfemm(['ei_resize(', numc(nWidth), num(nHeight), ')' ]);

endfunction

function ei_restore()
	callfemm('ei_restore()');

endfunction

function ei_saveas(fn)
callfemm(['ei_saveas(' , quote(fn) , ')']);

endfunction

function ei_savebitmap(n)
callfemm(['ei_savebitmap(' , quote(n) , ')' ]);

endfunction

function ei_savedxf(docname)
callfemm(['ei_savedxf(' , quote(docname) , ')' ]);

endfunction

function ei_savemetafile(n)
callfemm(['ei_savemetafile(' , quote(n) , ')' ]);

endfunction

function ei_scale(p1,p2,p3)
if (argn(2)==3)
	bx=p1; by=p2; sc=p3;
elseif (argn(2)==2)
	bx=p1(1); by=p1(2); sc=p2;
end
callfemm(['ei_scale(' , numc(bx) , numc(by) , numc(sc) , ')' ]);

endfunction

function ei_scale2(p1,p2,p3,p4)
if (argn(2)==4)
	bx=p1; by=p2; sc=p3; ea=p4;
elseif (argn(2)==3)
	bx=p1(1); by=p1(2); sc=p2; ea=p3;
end
callfemm(['ei_scale(' , numc(bx) , numc(by) , numc(sc) , num(ea) , ')' ]);

endfunction

function z=ei_selectarcsegment(x,y)
if (argn(2)==2)
	z=callfemm(['ei_selectarcsegment(' , numc(x) , num(y) , ')']);
elseif (argn(2)==1)
	z=callfemm(['ei_selectarcsegment(' , numc(x(1)) , num(x(2)) , ')']);
end
 
endfunction

function ei_selectgroup(gr)
callfemm(['ei_selectgroup(' , num(gr) , ')' ]);

endfunction

function z=ei_selectlabel(x,y)
if (argn(2)==2)
	z=callfemm(['ei_selectlabel(' , numc(x) , num(y) , ')']);
elseif (argn(2)==1)
	z=callfemm(['ei_selectlabel(' , numc(x(1)) , num(x(2)) , ')']);
end

endfunction

function z=ei_selectnode(x,y) 
if (argn(2)==2)
	z=callfemm(['ei_selectnode(' , numc(x) , num(y) , ')']);
elseif (argn(2)==1)
	z=callfemm(['ei_selectnode(' , numc(x(1)) , num(x(2)) , ')']);
end

endfunction

function z=ei_selectsegment(x,y)
if (argn(2)==2)
	z=callfemm(['ei_selectsegment(' , numc(x) , num(y) , ')']);
elseif (argn(2)==1)
	z=callfemm(['ei_selectsegment(' , numc(x(1)) , num(x(2)) , ')']);
end

endfunction

function ei_setarcsegmentprop(maxsegdeg,propname,hide,group,incond)
callfemm(['ei_setarcsegmentprop(' , numc(maxsegdeg) , quotec(propname) , numc(hide) , numc(group) , quote(incond) , ')' ]);

endfunction

function ei_setblockprop(blockname,automesh,meshsize,group)
callfemm(['ei_setblockprop(' , quotec(blockname) , numc(automesh) , numc(meshsize) , num(group) , ')']);

endfunction

function ei_seteditmode(editmode)
callfemm(['ei_seteditmode(' , quote(editmode) , ')' ]);

endfunction

function ei_setfocus(docname)
callfemm(['ei_setfocus(' , quote(docname) , ')' ]);

endfunction

function ei_setgrid(density,ptype)
callfemm(['ei_setgrid(' , numc(density) , quote(ptype) , ')' ]);

endfunction

function z=ei_setgroup(n)
z=callfemm(['ei_setgroup(' , num(n) , ')' ]);

endfunction

function ei_setnodeprop(nodeprop,groupno,inconductor)
callfemm(['ei_setnodeprop(' , quotec(nodeprop) , numc(groupno) , quote(inconductor) , ')']);

endfunction

function ei_setsegmentprop(pn,es,am,hi,gr, inconductor)
callfemm(['ei_setsegmentprop(' , quotec(pn) , numc(es) , numc(am) , numc(hi) , numc(gr) , quote(inconductor) , ')']);

endfunction

function ei_showgrid()
callfemm('ei_showgrid()');

endfunction

function ei_showmesh()
callfemm('ei_showmesh()');

endfunction

function ei_shownames()
callfemm('ei_shownames(1)');

endfunction

function ei_snapgridoff()
callfemm('ei_gridsnap(""off"")');

endfunction

function ei_snapgridon()
callfemm('ei_gridsnap(""on"")');

endfunction

function ei_zoom(x1,y1,x2,y2)
if (argn(2)==4)
	callfemm(['ei_zoom(' , numc(x1) , numc(y1) , numc(x2) , num(y2) , ')' ]);
elseif (argn(2)==2)
	callfemm(['ei_zoom(' , numc(x1(1)) , numc(x1(2)) , numc(y1(1)) , num(y1(2)) , ')' ]);
elseif (argn(2)==1)
	callfemm(['ei_zoom(' , numc(x1(1,1)) , numc(x1(1,2)) , numc(x1(2,1)) , num(x1(2,2)) , ')' ]);
end

endfunction

function ei_zoomin()
callfemm('ei_zoomin()');

endfunction

function ei_zoomnatural()
callfemm('ei_zoomnatural()');

endfunction

function ei_zoomout()
callfemm('ei_zoomout()');

endfunction

function eo_addcontour(x,y)
if (argn(2)==2)
	callfemm(['eo_addcontour(' , numc(x) , num(y) , ')' ]);
elseif (argn(2)==1)
	callfemm(['eo_addcontour(' , numc(x(1)) , num(x(2)) , ')' ]);
end

endfunction

function eo_bendcontour(tta,dtta)
callfemm(['eo_bendcontour(' , numc(tta) , num(dtta) , ')' ]);

endfunction

function z=eo_blockintegral(ptype)
z=callfemm(['eo_blockintegral(' , num(ptype) , ')' ]);
        
endfunction

function eo_clearblock()
callfemm('eo_clearblock()');

endfunction

function eo_clearcontour()
callfemm('eo_clearcontour()');

endfunction

function eo_close()
callfemm('eo_close()');

endfunction

function z=eo_getconductorproperties(pname)
z=callfemm(['eo_getconductorproperties(' , quote(pname) , ')' ]);

endfunction

function z=eo_getd(x,y)
if (argn(2)==2)
	z=eo_getpointvalues(x,y); z=z(:,2:3);
elseif (argn(2)==1)
	z=eo_getpointvalues(x); z=z(:,2:3);
end

endfunction

function z=eo_gete(x,y)
if (argn(2)==2)
	z=eo_getpointvalues(x,y); z=z(:,4:5);
elseif (argn(2)==1)
	z=eo_getpointvalues(x); z=z(:,4:5);
end

endfunction

function z=eo_getelement(n)
z=callfemm(['eo_getelement(' , num(n) , ')' ]);

endfunction

function z=eo_getenergydensity(x,y)
if (argn(2)==2)
	z=eo_getpointvalues(x,y); z=z(:,8);
elseif (argn(2)==1)
	z=eo_getpointvalues(x); z=z(:,8);
end

endfunction

function z=eo_getnode(n)
z=callfemm(['eo_getnode(' , num(n) , ')' ]);

endfunction

function z=eo_getperm(x,y)
if (argn(2)==2)
	z=eo_getpointvalues(x,y); z=z(:,6:7);
elseif (argn(2)==1)
	z=eo_getpointvalues(x); z=z(:,6:7);
end

endfunction

function z=eo_getpointvalues(x,y)
if (argn(2)==2)
	n=getlength(x);
	if (getlength(y)~=n)
		error('must be same number of entries in X and Y arrays');
	end
	z=zeros(n,8);
	for k=1:n
		z(k,:)=callfemm(['eo_getpointvalues(' , numc(x(k)) , num(y(k)) , ')' ]);
	end
elseif (argn(2)==1)
	n=size(x); n=n(1);
	z=zeros(n,8);
	for k=1:n
		z(k,:)=callfemm(['eo_getpointvalues(' , numc(x(k,1)) , num(x(k,2)) , ')' ]);
	end
end

endfunction

function z=eo_getprobleminfo()
z=callfemm('eo_getprobleminfo()');

endfunction

function z=eo_getv(x,y)
if (argn(2)==2)
	z=eo_getpointvalues(x,y); z=z(:,1);
elseif (nargn==1)
	z=eo_getpointvalues(x); z=z(:,1);
end

endfunction

function vu=eo_getview()
    // tempname NEEDS the parentheses here: in Scilab a bare function
    // name binds the function pointer, not its result. It also CREATES
    // the file, so the base path has to be cleaned up as well.
    base=tempname();
    fname=base+".png";
    callfemm(['eo_savebitmap(', quote(fname), ')']);
    // Stock Scilab has no imread; it comes from an image module on
    // ATOMS. Say so, rather than dying on "Undefined variable: imread".
    if ~isdef('imread') then
        mdelete(fname); mdelete(base);
        error('eo_getview needs imread, which stock Scilab does not provide. Install an image module such as IPCV or SIVP from ATOMS.');
    end
    // No format argument: femm-qt writes PNG, and IPCV ignores the
    // argument anyway, so naming a format there only misleads.
    vu=imread(fname);
    // mdelete, not a shell "del": the toolbox also runs on Linux and
    // macOS. It is silent on a path that does not exist.
    mdelete(fname); mdelete(base);
endfunction

function eo_groupselectblock(n)
if(argn(2)==1)
callfemm(['eo_groupselectblock(' , num(n) , ')' ]);
else
callfemm('eo_groupselectblock()');
end

endfunction

function eo_hidecontourplot()
callfemm('eo_hidecontourplot()');

endfunction

function eo_hidedensityplot()
callfemm('eo_hidedensityplot()');

endfunction

function eo_hidegrid()
callfemm('eo_hidegrid()');

endfunction

function eo_hidemesh()
callfemm('eo_hidemesh()');

endfunction

function eo_hidenames()
callfemm('eo_shownames(0)');

endfunction

function eo_hidepoints()
callfemm('eo_hidepoints()');

endfunction

function z=eo_lineintegral(ptype)
z=callfemm(['eo_lineintegral(' , num(ptype) , ')' ]);

endfunction

function eo_makeplot(plottype,numpoints,filename,fileformat)
if (argn(2)==4)
callfemm(['eo_makeplot(' , numc(plottype) , numc(numpoints) , quotec(filename) , num(fileformat) , ')' ]);
end
if (argn(2)==3)
callfemm(['eo_makeplot(' , numc(plottype) , numc(numpoints) , quote(filename) , ')' ]);
end
if (argn(2)==2)
callfemm(['eo_makeplot(' , numc(plottype) , num(numpoints) , ')' ]);
end

endfunction

function eo_maximize()
	callfemm('eo_maximize()');

endfunction

function eo_minimize()
	callfemm('eo_minimize()');

endfunction

function z=eo_numelements()
z=callfemm('eo_numelements()');

endfunction

function z=eo_numnodes()
z=callfemm('eo_numnodes()');

endfunction

function eo_refreshview()
callfemm('eo_refreshview()');

endfunction

function eo_reload()
callfemm('eo_reload()');

endfunction

function eo_resize(nWidth,nHeight)
	callfemm(['eo_resize(', numc(nWidth), num(nHeight), ')' ]);


endfunction

function eo_restore()
	callfemm('eo_restore()');

endfunction

function eo_savebitmap(fn)
callfemm(['eo_savebitmap(' , quote(fn) , ')' ]);

endfunction

function eo_savemetafile(fn)
callfemm(['eo_savemetafile(' , quote(fn) , ')' ]);

endfunction

function eo_selectblock(x,y)
if (argn(2)==2)
	callfemm(['eo_selectblock(' , numc(x) , num(y) , ')' ]);
elseif (argn(2)==1)
	callfemm(['eo_selectblock(' , numc(x(1)) , num(x(2)) , ')' ]);
end

endfunction

function eo_selectconductor(pname)
callfemm(['eo_selectconductor(' , quote(pname) , ')' ]);
endfunction

function eo_selectpoint(x,y)
if (argn(2)==2)
	callfemm(['eo_selectpoint(' , numc(x) , num(y) , ')' ]);
elseif (argn(2)==1)
	callfemm(['eo_selectpoint(' , numc(x(1)) , num(x(2)) , ')' ]);
end

endfunction

function eo_seteditmode(mode)
callfemm(['eo_seteditmode(' , quote(mode) , ')' ]);

endfunction

function eo_setgrid(density,ptype)
callfemm(['eo_setgrid(' , numc(density) , quote(ptype) , ')' ]);

endfunction

function eo_showcontourplot(numcontours,al,au)
callfemm(['eo_showcontourplot(' , numc(numcontours) , numc(al) , num(au) , ')' ]);

endfunction

function eo_showdensityplot(legend,gscale,ptype,bu,bl)
callfemm(['eo_showdensityplot(' , numc(legend) , numc(gscale) , numc(ptype) , numc(bu) , num(bl) , ')' ]);

endfunction

function eo_showgrid()
callfemm('eo_showgrid()');

endfunction

function eo_showmesh()
callfemm('eo_showmesh()');

endfunction

function eo_shownames()
callfemm('eo_shownames(1)');

endfunction

function eo_showpoints()
callfemm('eo_showpoints()');

endfunction

function eo_showvectorplot(plottype,scalefactor)
if (argn(2)==2)
	callfemm(['eo_showvectorplot(' , numc(plottype) , num(scalefactor) , ')' ]);
elseif (argn(2)==1)
	callfemm(['eo_showvectorplot(' , num(plottype) , ')' ]);
end

endfunction

function eo_smooth(flag)
callfemm(['eo_smooth(' , quote(flag) , ')' ]);

endfunction

function eo_smoothoff()
callfemm('eo_smooth(""off"")');

endfunction

function eo_smoothon()
callfemm('eo_smooth(""on"")');

endfunction

function eo_snapgrid(flag)
callfemm(['eo_gridsnap(' , quote(flag) , ')' ]);

endfunction

// The name the manual documents; eo_snapgrid is the historical
// wrapper name and appears nowhere in the documentation.
function eo_gridsnap(flag)
callfemm(['eo_gridsnap(' , quote(flag) , ')' ]);

endfunction

function eo_snapgridoff()
callfemm('eo_gridsnap(""off"")');

endfunction

function eo_snapgridon()
callfemm('eo_gridsnap(""on"")');

endfunction

function eo_zoom(x1,y1,x2,y2)
if (argn(2)==4)
	callfemm(['eo_zoom(' , numc(x1) , numc(y1) , numc(x2) , num(y2) , ')' ]);
elseif (argn(2)==2)
	callfemm(['eo_zoom(' , numc(x1(1)) , numc(x1(2)) , numc(y1(1)) , num(y1(2)) , ')' ]);
elseif (argn(2)==1)
	callfemm(['eo_zoom(' , numc(x1(1,1)) , numc(x1(1,2)) , numc(x1(2,1)) , num(x1(2,2)) , ')' ]);
end


endfunction

function eo_zoomin()
callfemm('eo_zoomin()');

endfunction

function eo_zoomnatural()
callfemm('eo_zoomnatural()');

endfunction

function eo_zoomout()
callfemm('eo_zoomout()');

endfunction

function hi_addarc(x1,y1,x2,y2,angle,maxseg)
callfemm(['hi_addarc(' , numc(x1) , numc(y1) , numc(x2) , numc(y2) , numc(angle) , num(maxseg) , ')']);

endfunction

function hi_addblocklabel(x,y)
if (argn(2)==2)
	callfemm(['hi_addblocklabel(' , numc(x) , num(y) , ')' ]);
elseif (argn(2)==1)
	callfemm(['hi_addblocklabel(' , numc(x(1)) , num(x(2)) , ')' ]);
end

endfunction

function hi_addboundprop(pname,fmt,Tset,qs,Tinf,h,bta,TinfRad)
select argn(2)
	case 0 then
		callfemm('hi_addboundprop()');
	case 1 then
        callfemm(['hi_addboundprop(' , quote(pname) , ')' ]);
	case 2 then
        callfemm(['hi_addboundprop(' , quotec(pname) , num(fmt) , ')' ]);
	case 3 then
        callfemm(['hi_addboundprop(' , quotec(pname) , numc(fmt) , num(Tset) , ')' ]);
	case 4 then
        callfemm(['hi_addboundprop(' , quotec(pname) , numc(fmt) , numc(Tset) , num(qs) , ')' ]);
	case 5 then
        callfemm(['hi_addboundprop(' , quotec(pname) , numc(fmt) , numc(Tset) , numc(qs) , num(Tinf) , ')' ]);
	case 6 then
        callfemm(['hi_addboundprop(' , quotec(pname) , numc(fmt) , numc(Tset) , numc(qs) , numc(Tinf) , num(h), ')' ]);
	case 7 then
        callfemm(['hi_addboundprop(' , quotec(pname) , numc(fmt) , numc(Tset) , numc(qs) , numc(Tinf) , numc(h), num(bta) , ')' ]);
	else
        callfemm(['hi_addboundprop(' , quotec(pname) , numc(fmt) , numc(Tset) , numc(qs) , numc(Tinf) , numc(h), numc(bta) , num(TinfRad) , ')' ]);
end

endfunction

function hi_addconductorprop(pname,Tc,qc,ptype)
select argn(2)
	case 0 then
		callfemm('hi_addconductorprop()');
	case 1 then
		callfemm(['hi_addconductorprop(' , quote(pname) , ')' ]);
	case 2 then
		callfemm(['hi_addconductorprop(' , quotec(pname) , num(Tc) , ')' ]);
	case 3 then
		callfemm(['hi_addconductorprop(' , quotec(pname) , numc(Tc) , num(qc) , ')' ]);
	else
		callfemm(['hi_addconductorprop(' , quotec(pname) , numc(Tc) , numc(qc) , num(ptype) , ')' ]);
end

endfunction

function hi_addmaterial(pname,kx,ky,qv,kt)
select argn(2)
	case 0 then 
		callfemm('hi_addmaterial()');
	case 1 then
		callfemm(['hi_addmaterial(' , quote(pname) ')' ]);
	case 2 then
		callfemm(['hi_addmaterial(' , quotec(pname) , num(kx) , ')' ]);
	case 3 then 
		callfemm(['hi_addmaterial(' , quotec(pname) , numc(kx) , num(ky) , ')' ]);
	case 4 then
		callfemm(['hi_addmaterial(' , quotec(pname) , numc(kx) , numc(ky) , num(qv) , ')' ]);
	else
		callfemm(['hi_addmaterial(' , quotec(pname) , numc(kx) , numc(ky) , numc(qv) , num(kt) , ')' ]);
end

endfunction

function hi_addnode(x,y)
if (argn(2)==2)
    if (getlength(x)>1)
        if (getlength(y)~=getlength(x))
            error('invalid arguments to hi_addnode');
        end
        for k=1:getlength(x)
            callfemm(['hi_addnode(' , numc(x(k)) , num(y(k)) , ')']);
        end
    else callfemm(['hi_addnode(' , numc(x) , num(y) , ')']);
    end
elseif (argn(2)==1)
    callfemm(['hi_addnode(' , numc(x(1)) , num(x(2)) , ')']);
end

endfunction

function hi_addpointprop(pname,Tp,qp)
select argn(2)
	case 0 then
		callfemm('hi_addpointprop()')
	case 1 then
		callfemm(['hi_addpointprop(' , quote(pname) , ')']);
	case 2 then
		callfemm(['hi_addpointprop(' , quotec(pname) , num(Tp) , ')']);
	else
		callfemm(['hi_addpointprop(' , quotec(pname) , numc(Tp) , num(qp) , ')']);
end

endfunction

function hi_addsegment(x1,y1,x2,y2)
if (argn(2)==4)
	callfemm(['hi_addsegment(' , numc(x1) , numc(y1) , numc(x2) , num(y2) , ')' ]);
elseif (argn(2)==2)
	callfemm(['hi_addsegment(' , numc(x1(1)) , numc(x1(2)) , numc(y1(1)) , num(y1(2)) , ')' ]);
elseif (argn(2)==1)
	callfemm(['hi_addsegment(' , numc(x1(1,1)) , numc(x1(1,2)) , numc(x1(2,1)) , num(x1(2,2)) , ')' ]);
end

endfunction

function hi_addtkpoint(name,b,h)
callfemm(['hi_addtkpoint(' , quotec(name) , numc(b) , num(h) , ')' ]);

endfunction

function hi_addtkpoints(name,bh,h)
if(argn(2)==3)
	hi_addtkpoints(name,[bh;h]');
elseif (argn(2)==2)
	n=size(bh); n=n(1);
	for k=1:n
      	hi_addtkpoint(name,bh(k,1),bh(k,2));
	end
end

endfunction

function hi_analyse(n)
if (argn(2)==1)
	callfemm(['hi_analyze(' , num(n) , ')' ]);
elseif (argn(2)==0)
	callfemm('hi_analyze()');
end

endfunction

function hi_analyze(n)
if (argn(2)==1)
	callfemm(['hi_analyze(' , num(n) , ')' ]);
elseif (argn(2)==0)
	callfemm('hi_analyze()');
end

endfunction

function hi_attachouterspace()
callfemm('hi_attachouterspace()');

endfunction

function hi_clearselected()
callfemm('hi_clearselected()');

endfunction

function hi_cleartkpoints(n)
callfemm(['hi_cleartkpoints(' , quote(n) , ')' ]);


endfunction

function hi_close()
callfemm('hi_close()');

endfunction

function hi_copyrotate(p1,p2,p3,p4)
if (argn(2)==4)
	bx=p1; by=p2; angle=p3; copies=p4;
elseif (argn(2)==3)
	bx=p1(1); by=p1(2); angle=p2; copies=p3;
end
callfemm(['hi_copyrotate(' , numc(bx) , numc(by) , numc(angle) , num(copies) , ')' ]);

endfunction

function hi_copyrotate2(p1,p2,p3,p4,p5)
if (argn(2)==5)
	bx=p1; by=p2; angle=p3; copies=p4; editaction=p5;
elseif (argn(2)==4)
	bx=p1(1); by=p1(2); angle=p2; copies=p3; editaction=p4;
end
callfemm(['hi_copyrotate(' , numc(bx) , numc(by) , numc(angle) , numc(copies) , num(editaction) , ')' ]);

endfunction

function hi_copytranslate(p1,p2,p3)
if (argn(2)==3)
	bx=p1; by=p2; copies=p3;
elseif (argn(2)==2)
	bx=p1(1); by=p1(2); copies=p2;
end
callfemm(['hi_copytranslate(' , numc(bx) , numc(by) , num(copies) , ')' ]);

endfunction

function hi_copytranslate2(p1,p2,p3,p4)
if (argn(2)==4)
	bx=p1; by=p2; copies=p3; editaction=p4;
elseif (argn(2)==3)
	bx=p1(1); by=p1(2); copies=p2; editaction=p3;
end
callfemm(['hi_copytranslate(' , numc(bx) , numc(by) , numc(copies) , num(editaction) , ')' ]);

endfunction

function z=hi_createmesh()
z=callfemm('hi_createmesh()');

endfunction

function hi_createradius(x,y,r)
callfemm(['hi_createradius(' , numc(x) , numc(y), num(r) , ')' ]);

endfunction

function hi_defineouterspace(Zo,Ro,Ri)
callfemm(['hi_defineouterspace(' , numc(Zo) , numc(Ro) , num(Ri) , ')' ]);

endfunction

function hi_deleteboundprop(n)
callfemm(['hi_deleteboundprop(' , quote(n) , ')' ]);

endfunction

function hi_deleteconductor(n)
callfemm(['hi_deleteconductor(' , quote(n) , ')' ]);

endfunction

function hi_deletematerial(n)
callfemm(['hi_deletematerial(' , quote(n) , ')' ]);

endfunction

function hi_deletepointprop(n)
callfemm(['hi_deletepointprop(' , quote(n) , ')' ]);

endfunction

function hi_deleteselected()
callfemm('hi_deleteselected()');

endfunction

function hi_deleteselectedarcsegments()
callfemm('hi_deleteselectedarcsegments()');

endfunction

function hi_deleteselectedlabels()
callfemm('hi_deleteselectedlabels()');

endfunction

function hi_deleteselectednodes()
callfemm('hi_deleteselectednodes()');

endfunction

function hi_deleteselectedsegments()
callfemm('hi_deleteselectedsegments()');

endfunction

function hi_detachouterspace()
callfemm('hi_detachouterspace()');

endfunction

function hi_drawarc(p1,p2,p3,p4,p5,p6)
if (argn(2)==6)
	x1=p1; y1=p2; x2=p3; y2=p4; angle=p5; maxseg=p6;
elseif (argn(2)==4)
	x1=p1(1); y1=p1(2); x2=p2(1); y2=p2(2); angle=p3; maxseg=p4;
elseif (argn(2)==3)
	x1=p1(1,1); y1=p1(1,2); x2=p1(2,1); y2=p1(2,2); angle=p2; maxseg=p3;
end
	hi_addnode(x1,y1);
      hi_addnode(x2,y2);
      hi_addarc(x1,y1,x2,y2,angle,maxseg);

endfunction

function hi_drawline(p1,p2,p3,p4)
if (argn(2)==4)
	x1=p1; y1=p2; x2=p3; y2=p4;
elseif (argn(2)==2)
	x1=p1(1); y1=p1(2); x2=p2(1); y2=p2(2);
elseif (argn(2)==1)
	x1=p1(1,1); y1=p1(1,2); x2=p1(2,1); y2=p1(2,2);
end
	hi_addnode(x1,y1);
	hi_addnode(x2,y2);
	hi_addsegment(x1,y1,x2,y2);

endfunction

function hi_drawpolygon(p)
	hi_drawpolyline(p);
	n=getlength(p);
	hi_drawline(p(1,1),p(1,2),p(n,1),p(n,2));

endfunction

function hi_drawpolyline(p)
	n=getlength(p);
	for k = 1:(n-1)
		hi_drawline(p(k,1),p(k,2),p(k+1,1),p(k+1,2));
	end

endfunction

function hi_drawrectangle(p1,p2,p3,p4)
if (argn(2)==4)
	x1=p1; y1=p2; x2=p3; y2=p4;
elseif (argn(2)==2)
	x1=p1(1); y1=p1(2); x2=p2(1); y2=p2(2);
elseif (argn(2)==1)
	x1=p1(1,1); y1=p1(1,2); x2=p1(2,1); y2=p1(2,2);
end
hi_drawpolygon([x1,y1;x1,y2;x2,y2;x2,y1]);


endfunction

function hi_getmaterial(matname)
callfemm(['hi_getmaterial(' , quote(matname) , ')' ]);

endfunction

function vu=hi_getview()
    // tempname NEEDS the parentheses here: in Scilab a bare function
    // name binds the function pointer, not its result. It also CREATES
    // the file, so the base path has to be cleaned up as well.
    base=tempname();
    fname=base+".png";
    callfemm(['hi_savebitmap(', quote(fname), ')']);
    // Stock Scilab has no imread; it comes from an image module on
    // ATOMS. Say so, rather than dying on "Undefined variable: imread".
    if ~isdef('imread') then
        mdelete(fname); mdelete(base);
        error('hi_getview needs imread, which stock Scilab does not provide. Install an image module such as IPCV or SIVP from ATOMS.');
    end
    // No format argument: femm-qt writes PNG, and IPCV ignores the
    // argument anyway, so naming a format there only misleads.
    vu=imread(fname);
    // mdelete, not a shell "del": the toolbox also runs on Linux and
    // macOS. It is silent on a path that does not exist.
    mdelete(fname); mdelete(base);
endfunction

function hi_hidegrid()
callfemm('hi_hidegrid()');

endfunction

function hi_hidenames()
callfemm('hi_shownames(0)');

endfunction

function hi_loadsolution()
callfemm('hi_loadsolution()');

endfunction

function hi_maximize()
	callfemm('hi_maximize()');

endfunction

function hi_minimize()
	callfemm('hi_minimize()');

endfunction

function hi_mirror(p1,p2,p3,p4)
if (argn(2)==4)
	x1=p1; y1=p2; x2=p3; y2=p4;
elseif (argn(2)==2)
	x1=p1(1); y1=p1(2); x2=p2(1); y2=p2(2); 
elseif (argn(2)==1)
	x1=p1(1,1); y1=p1(1,2); x2=p1(2,1); y2=p1(2,2);
end
callfemm(['hi_mirror(' , numc(x1) , numc(y1) , numc(x2) , num(y2) , ')' ]);

endfunction

function hi_mirror2(p1,p2,p3,p4,p5)
if (argn(2)==5)
	x1=p1; y1=p2; x2=p3; y2=p4; editaction=p5;
elseif (argn(2)==3)
	x1=p1(1); y1=p1(2); x2=p2(1); y2=p2(2); editaction=p3;
elseif (argn(2)==2)
	x1=p1(1,1); y1=p1(1,2); x2=p1(2,1); y2=p1(2,2); editaction=p2;
end
callfemm(['hi_mirror(' , numc(x1) , numc(y1) , numc(x2) , numc(y2) , num(editaction) , ')' ]);

endfunction

function hi_modifyboundprop(pname,pnum,pval)
        if (pnum==0)
                callfemm(['hi_modifyboundprop(' , quotec(pname) , numc(pnum) , quote(pval) , ')']);
        else
                callfemm(['hi_modifyboundprop(' , quotec(pname) , numc(pnum) , num(pval) , ')']);
        end

endfunction

function hi_modifyconductorprop(pname,pnum,pval)
        if (pnum==0)
                callfemm(['hi_modifyconductorprop(' , quotec(pname) , numc(pnum) , quote(pval) , ')']);
	  else
                callfemm(['hi_modifyconductorprop(' , quotec(pname) , numc(pnum) , num(pval) , ')']);
        end

endfunction

function hi_modifymaterial(pname,pnum,pval)
        if (pnum==0)
                callfemm(['hi_modifymaterial(' , quotec(pname) , numc(pnum) , quote(pval) , ')']);
	  else
                callfemm(['hi_modifymaterial(' , quotec(pname) , numc(pnum) , num(pval) , ')']);
        end

endfunction

function hi_modifypointprop(pname,pnum,pval)
        if (pnum==0)
                callfemm(['hi_modifypointprop(' , quotec(pname) , numc(pnum) , quote(pval) , ')']);
        else
                callfemm(['hi_modifypointprop(' , quotec(pname) , numc(pnum) , num(pval) , ')']);
        end

endfunction

function hi_moverotate(p1,p2,p3)
if (argn(2)==3)
	bx=p1; by=p2; shiftangle=p3;
elseif (argn(2)==2)
	bx=p1(1); by=p1(2); shiftangle=p2;
end
callfemm(['hi_moverotate(' , numc(bx) , numc(by) , num(shiftangle) , ')' ]);

endfunction

function hi_moverotate2(bx,by,shiftangle,editaction)
callfemm(['hi_moverotate(' , numc(bx) , numc(by) , numc(shiftangle) , num(editaction) , ')' ]);
endfunction

function hi_movetranslate(bx,by)
if (argn(2)==2)
	callfemm(['hi_movetranslate(' , numc(bx) , num(by) ')' ]);
elseif (argn(2)==1)
	callfemm(['hi_movetranslate(' , numc(bx(1)) , num(bx(2)) ')' ]);
end

endfunction

function hi_movetranslate2(p1,p2,p3)
if (argn(2)==3)
	bx=p1; by=p2; editaction=p3;
elseif (argn(2)==2)
	bx=p1(1); by=p1(2); editaction=p2;
end
callfemm(['hi_movetranslate(' , numc(bx) , numc(by) , num(editaction) , ')' ]);

endfunction

function hi_probdef(units, ptype, precision, depth, minangle, prevsoln, dt)
if (argn(2)==5)
	callfemm(['hi_probdef(' , quotec(units) , quotec(ptype) , numc(precision) , numc(depth) , num(minangle) , ')']);
elseif (argn(2)==7)
	callfemm(['hi_probdef(' , quotec(units) , quotec(ptype) , numc(precision) , numc(depth) , numc(minangle) , quotec(prevsoln), num(dt), ')']);
end

endfunction

function hi_purgemesh()
callfemm('hi_purgemesh()');

endfunction

function hi_readdxf(docname)
callfemm(['hi_readdxf(' , quote(docname) , ')' ]);

endfunction

function hi_refreshview()
callfemm('hi_refreshview()');

endfunction

function hi_resize(nWidth,nHeight)
	callfemm(['hi_resize(', numc(nWidth), num(nHeight), ')' ]);

endfunction

function hi_restore()
	callfemm('hi_restore()');

endfunction

function hi_saveas(fn)
callfemm(['hi_saveas(' , quote(fn) , ')']);

endfunction

function hi_savebitmap(n)
callfemm(['hi_savebitmap(' , quote(n) , ')' ]);

endfunction

function hi_savedxf(docname)
callfemm(['hi_savedxf(' , quote(docname) , ')' ]);

endfunction

function hi_savemetafile(n)
callfemm(['hi_savemetafile(' , quote(n) , ')' ]);

endfunction

function hi_scale(p1,p2,p3)
if (argn(2)==3)
	bx=p1; by=p2; sc=p3;
elseif (argn(2)==2)
	bx=p1(1); by=p1(2); sc=p2;
end
callfemm(['hi_scale(' , numc(bx) , numc(by) , numc(sc) , ')' ]);

endfunction

function hi_scale2(p1,p2,p3,p4)
if (argn(2)==4)
	bx=p1; by=p2; sc=p3; ea=p4;
elseif (argn(2)==3)
	bx=p1(1); by=p1(2); sc=p2; ea=p3;
end
callfemm(['hi_scale(' , numc(bx) , numc(by) , numc(sc) , num(ea) , ')' ]);

endfunction

function z=hi_selectarcsegment(x,y)
if (argn(2)==2)
	z=callfemm(['hi_selectarcsegment(' , numc(x) , num(y) , ')']);
elseif (argn(2)==1)
	z=callfemm(['hi_selectarcsegment(' , numc(x(1)) , num(x(2)) , ')']);
end
 
endfunction

function hi_selectgroup(gr)
callfemm(['hi_selectgroup(' , num(gr) , ')' ]);

endfunction

function z=hi_selectlabel(x,y)
if (argn(2)==2)
	z=callfemm(['hi_selectlabel(' , numc(x) , num(y) , ')']);
elseif (argn(2)==1)
	z=callfemm(['hi_selectlabel(' , numc(x(1)) , num(x(2)) , ')']);
end

endfunction

function z=hi_selectnode(x,y) 
if (argn(2)==2)
	z=callfemm(['hi_selectnode(' , numc(x) , num(y) , ')']);
elseif (argn(2)==1)
	z=callfemm(['hi_selectnode(' , numc(x(1)) , num(x(2)) , ')']);
end

endfunction

function z=hi_selectsegment(x,y)
if (argn(2)==2)
	z=callfemm(['hi_selectsegment(' , numc(x) , num(y) , ')']);
elseif (argn(2)==1)
	z=callfemm(['hi_selectsegment(' , numc(x(1)) , num(x(2)) , ')']);
end

endfunction

function hi_setarcsegmentprop(maxsegdeg,propname,hide,group,incond)
callfemm(['hi_setarcsegmentprop(' , numc(maxsegdeg) , quotec(propname) , numc(hide) , numc(group) , quote(incond) , ')' ]);

endfunction

function hi_setblockprop(blockname,automesh,meshsize,group)
callfemm(['hi_setblockprop(' , quotec(blockname) , numc(automesh) , numc(meshsize) , num(group) , ')']);

endfunction

function hi_seteditmode(editmode)
callfemm(['hi_seteditmode(' , quote(editmode) , ')' ]);

endfunction

function hi_setfocus(docname)
callfemm(['hi_setfocus(' , quote(docname) , ')' ]);

endfunction

function hi_setgrid(density,ptype)
callfemm(['hi_setgrid(' , numc(density) , quote(ptype) , ')' ]);

endfunction

function z=hi_setgroup(n)
z=callfemm(['hi_setgroup(' , num(n) , ')' ]);

endfunction

function hi_setnodeprop(nodeprop,groupno,inconductor)
callfemm(['hi_setnodeprop(' , quotec(nodeprop) , numc(groupno) , quote(inconductor) , ')']);

endfunction

function hi_setsegmentprop(pn,es,am,hi,gr, inconductor)
callfemm(['hi_setsegmentprop(' , quotec(pn) , numc(es) , numc(am) , numc(hi) , numc(gr) , quote(inconductor) , ')']);

endfunction

function hi_showgrid()
callfemm('hi_showgrid()');

endfunction

function hi_showmesh()
callfemm('hi_showmesh()');

endfunction

function hi_shownames()
callfemm('hi_shownames(1)');

endfunction

function hi_snapgridoff()
callfemm('hi_gridsnap(""off"")');

endfunction

function hi_snapgridon()
callfemm('hi_gridsnap(""on"")');

endfunction

function hi_zoom(x1,y1,x2,y2)
if (argn(2)==4)
	callfemm(['hi_zoom(' , numc(x1) , numc(y1) , numc(x2) , num(y2) , ')' ]);
elseif (argn(2)==2)
	callfemm(['hi_zoom(' , numc(x1(1)) , numc(x1(2)) , numc(y1(1)) , num(y1(2)) , ')' ]);
elseif (argn(2)==1)
	callfemm(['hi_zoom(' , numc(x1(1,1)) , numc(x1(1,2)) , numc(x1(2,1)) , num(x1(2,2)) , ')' ]);
end

endfunction

function hi_zoomin()
callfemm('hi_zoomin()');

endfunction

function hi_zoomnatural()
callfemm('hi_zoomnatural()');

endfunction

function hi_zoomout()
callfemm('hi_zoomout()');

endfunction

function ho_addcontour(x,y)
if (argn(2)==2)
	callfemm(['ho_addcontour(' , numc(x) , num(y) , ')' ]);
elseif (argn(2)==1)
	callfemm(['ho_addcontour(' , numc(x(1)) , num(x(2)) , ')' ]);
end

endfunction

function ho_bendcontour(tta,dtta)
callfemm(['ho_bendcontour(' , numc(tta) , num(dtta) , ')' ]);

endfunction

function z=ho_blockintegral(ptype)
z=callfemm(['ho_blockintegral(' , num(ptype) , ')' ]);
        
endfunction

function ho_clearblock()
callfemm('ho_clearblock()');

endfunction

function ho_clearcontour()
callfemm('ho_clearcontour()');

endfunction

function ho_close()
callfemm('ho_close()');

endfunction

function z=ho_getconductorproperties(pname)
z=callfemm(['ho_getconductorproperties(' , quote(pname) , ')' ]);

endfunction

function z=ho_getelement(n)
z=callfemm(['ho_getelement(' , num(n) , ')' ]);

endfunction

function z=ho_getf(x,y)
if (argn(2)==2)
	z=ho_getpointvalues(x,y); z=z(:,2:3);
elseif (argn(2)==1)
	z=ho_getpointvalues(x); z=z(:,2:3);
end

endfunction

function z=ho_getg(x,y)
if (argn(2)==2)
	z=ho_getpointvalues(x,y); z=z(:,4:5);
elseif (argn(2)==1)
	z=ho_getpointvalues(x); z=z(:,4:5);
end

endfunction

function z=ho_getk(x,y)
if (argn(2)==2)
	z=ho_getpointvalues(x,y); z=z(:,6:7);
elseif (argn(2)==1)
	z=ho_getpointvalues(x); z=z(:,6:7);
end

endfunction

function z=ho_getnode(n)
z=callfemm(['ho_getnode(' , num(n) , ')' ]);

endfunction

function z=ho_getpointvalues(x,y)
if (argn(2)==2)
	n=getlength(x);
	if (getlength(y)~=n)
		error('must be same number of entries in X and Y arrays');
	end
	z=zeros(n,7);
	for k=1:n
		z(k,:)=callfemm(['ho_getpointvalues(' , numc(x(k)) , num(y(k)) , ')' ]);
	end
elseif (argn(2)==1)
	n=size(x); n=n(1);
	z=zeros(n,7);
	for k=1:n
		z(k,:)=callfemm(['ho_getpointvalues(' , numc(x(k,1)) , num(x(k,2)) , ')' ]);
	end
end

endfunction

function z=ho_getprobleminfo()
z=callfemm('ho_getprobleminfo()');

endfunction

function z=ho_gett(x,y)
if (argn(2)==2)
	z=ho_getpointvalues(x,y); z=z(:,1);
elseif (argn(2)==1)
	z=ho_getpointvalues(x); z=z(:,1);
end

endfunction

function vu=ho_getview()
    // tempname NEEDS the parentheses here: in Scilab a bare function
    // name binds the function pointer, not its result. It also CREATES
    // the file, so the base path has to be cleaned up as well.
    base=tempname();
    fname=base+".png";
    callfemm(['ho_savebitmap(', quote(fname), ')']);
    // Stock Scilab has no imread; it comes from an image module on
    // ATOMS. Say so, rather than dying on "Undefined variable: imread".
    if ~isdef('imread') then
        mdelete(fname); mdelete(base);
        error('ho_getview needs imread, which stock Scilab does not provide. Install an image module such as IPCV or SIVP from ATOMS.');
    end
    // No format argument: femm-qt writes PNG, and IPCV ignores the
    // argument anyway, so naming a format there only misleads.
    vu=imread(fname);
    // mdelete, not a shell "del": the toolbox also runs on Linux and
    // macOS. It is silent on a path that does not exist.
    mdelete(fname); mdelete(base);
endfunction

function ho_groupselectblock(n)
if(argn(2)==1)
callfemm(['ho_groupselectblock(' , num(n) , ')' ]);
else
callfemm('ho_groupselectblock()');
end

endfunction

function ho_hidecontourplot()
callfemm('ho_hidecontourplot()');

endfunction

function ho_hidedensityplot()
callfemm('ho_hidedensityplot()');

endfunction

function ho_hidegrid()
callfemm('ho_hidegrid()');

endfunction

function ho_hidemesh()
callfemm('ho_hidemesh()');

endfunction

function ho_hidenames()
callfemm('ho_shownames(0)');

endfunction

function ho_hidepoints()
callfemm('ho_hidepoints()');

endfunction

function z=ho_lineintegral(ptype)
z=callfemm(['ho_lineintegral(' , num(ptype) , ')' ]);

endfunction

function ho_makeplot(plottype,numpoints,filename,fileformat)
if (argn(2)==4)
callfemm(['ho_makeplot(' , numc(plottype) , numc(numpoints) , quotec(filename) , num(fileformat) , ')' ]);
end
if (argn(2)==3)
callfemm(['ho_makeplot(' , numc(plottype) , numc(numpoints) , quote(filename) , ')' ]);
end
if (argn(2)==2)
callfemm(['ho_makeplot(' , numc(plottype) , num(numpoints) , ')' ]);
end

endfunction

function ho_maximize()
	callfemm('ho_maximize()');

endfunction

function ho_minimize()
	callfemm('ho_minimize()');

endfunction

function z=ho_numelements()
z=callfemm('ho_numelements()');

endfunction

function z=ho_numnodes()
z=callfemm('ho_numnodes()');

endfunction

function ho_refreshview()
callfemm('ho_refreshview()');

endfunction

function ho_reload()
callfemm('ho_reload()');

endfunction

function ho_resize(nWidth,nHeight)
	callfemm(['ho_resize(', numc(nWidth), num(nHeight), ')' ]);


endfunction

function ho_restore()
	callfemm('ho_restore()');

endfunction

function ho_savebitmap(fn)
callfemm(['ho_savebitmap(' , quote(fn) , ')' ]);

endfunction

function ho_savemetafile(fn)
callfemm(['ho_savemetafile(' , quote(fn) , ')' ]);

endfunction

function ho_selectblock(x,y)
if (argn(2)==2)
	callfemm(['ho_selectblock(' , numc(x) , num(y) , ')' ]);
elseif (argn(2)==1)
	callfemm(['ho_selectblock(' , numc(x(1)) , num(x(2)) , ')' ]);
end

endfunction

function ho_selectconductor(pname)
callfemm(['ho_selectconductor(' , quote(pname) , ')' ]);
endfunction

function ho_selectpoint(x,y)
if (argn(2)==2)
	callfemm(['ho_selectpoint(' , numc(x) , num(y) , ')' ]);
elseif (argn(2)==1)
	callfemm(['ho_selectpoint(' , numc(x(1)) , num(x(2)) , ')' ]);
end

endfunction

function ho_seteditmode(mode)
callfemm(['ho_seteditmode(' , quote(mode) , ')' ]);

endfunction

function ho_setgrid(density,ptype)
callfemm(['ho_setgrid(' , numc(density) , quote(ptype) , ')' ]);

endfunction

function ho_showcontourplot(numcontours,al,au)
callfemm(['ho_showcontourplot(' , numc(numcontours) , numc(al) , num(au) , ')' ]);

endfunction

function ho_showdensityplot(legend,gscale,ptype,bu,bl)
callfemm(['ho_showdensityplot(' , numc(legend) , numc(gscale) , numc(ptype) , numc(bu) , num(bl) , ')' ]);

endfunction

function ho_showgrid()
callfemm('ho_showgrid()');

endfunction

function ho_showmesh()
callfemm('ho_showmesh()');

endfunction

function ho_shownames()
callfemm('ho_shownames(1)');

endfunction

function ho_showpoints()
callfemm('ho_showpoints()');

endfunction

function ho_showvectorplot(plottype, scalefactor)
if (argn(2)==2)
	callfemm(['ho_showvectorplot(' , numc(plottype) , num(scalefactor) , ')' ]);
elseif (argn(2)==1)
	callfemm(['ho_showvectorplot(' , num(plottype) , ')' ]);
end

endfunction

function ho_smooth(flag)
callfemm(['ho_smooth(' , quote(flag) , ')' ]);

endfunction

function ho_smoothoff()
callfemm('ho_smooth(""off"")');

endfunction

function ho_smoothon()
callfemm('ho_smooth(""on"")');

endfunction

function ho_snapgrid(flag)
callfemm(['ho_gridsnap(' , quote(flag) , ')' ]);

endfunction

// The name the manual documents; ho_snapgrid is the historical
// wrapper name and appears nowhere in the documentation.
function ho_gridsnap(flag)
callfemm(['ho_gridsnap(' , quote(flag) , ')' ]);

endfunction

function ho_snapgridoff()
callfemm('ho_gridsnap(""off"")');

endfunction

function ho_snapgridon()
callfemm('ho_gridsnap(""on"")');

endfunction

function ho_zoom(x1,y1,x2,y2)
if (argn(2)==4)
	callfemm(['ho_zoom(' , numc(x1) , numc(y1) , numc(x2) , num(y2) , ')' ]);
elseif (argn(2)==2)
	callfemm(['ho_zoom(' , numc(x1(1)) , numc(x1(2)) , numc(y1(1)) , num(y1(2)) , ')' ]);
elseif (argn(2)==1)
	callfemm(['ho_zoom(' , numc(x1(1,1)) , numc(x1(1,2)) , numc(x1(2,1)) , num(x1(2,2)) , ')' ]);
end


endfunction

function ho_zoomin()
callfemm('ho_zoomin()');

endfunction

function ho_zoomnatural()
callfemm('ho_zoomnatural()');

endfunction

function ho_zoomout()
callfemm('ho_zoomout()');


endfunction

function main_maximize()
	callfemm('main_maximize()');

endfunction

function main_minimize()
	callfemm('main_minimize()');

endfunction

function main_resize(nWidth,nHeight)
	callfemm(['main_resize(', numc(nWidth), num(nHeight), ')' ]);

endfunction

function main_restore()
	callfemm('main_restore()');

endfunction

// In OF these toggle the floating "FEMM Properties" window that always
// hangs over the preprocessor. femm-qt has no such persistent floating
// window, so there is nothing to toggle -- kept as no-ops for
// legacy-script compatibility.
// Dropped in 0a5be31; restored for octavefemm and luafemm in c6fe935.
function showpointprops()

endfunction

function hidepointprops()

endfunction

function mi_addarc(x1,y1,x2,y2,angle,maxseg)
callfemm(['mi_addarc(' , numc(x1) , numc(y1) , numc(x2) , numc(y2) , numc(angle) , num(maxseg) , ')']);

endfunction

function mi_addbhpoint(name,b,h)
callfemm(['mi_addbhpoint(' , quotec(name) , numc(b) , num(h) , ')' ]);

endfunction

function mi_addbhpoints(name,bh,h)
if(argn(2)==3)
	mi_addbhpoints(name,[bh;h]');
elseif (argn(2)==2)
	n=size(bh); n=n(1);
	for k=1:n
      	mi_addbhpoint(name,bh(k,1),bh(k,2));
	end
end

endfunction

function mi_addblocklabel(x,y)
if (argn(2)==2)
	callfemm(['mi_addblocklabel(' , numc(x) , num(y) , ')' ]);
elseif (argn(2)==1)
	callfemm(['mi_addblocklabel(' , numc(x(1)) , num(x(2)) , ')' ]);
end

endfunction

function mi_addboundprop(pname,a0,a1,a2,phi,mu,sig,c0,c1,fmt,ia,oa)

select argn(2)
	case 0 then
		callfemm('mi_addboundprop()');
	case 1 then
        callfemm(['mi_addboundprop(' , quote(pname) , ')' ]);
	case 2 then
		callfemm(['mi_addboundprop(' , quotec(pname) , num(a0) , ')' ]);
	case 3 then
		callfemm(['mi_addboundprop(' , quotec(pname) , numc(a0) , num(a1) , ')' ]);
	case 4 then
		callfemm(['mi_addboundprop(' , quotec(pname) , numc(a0) , numc(a1) , num(a2) ,  ')' ]);
	case 5 then
		callfemm(['mi_addboundprop(' , quotec(pname) , numc(a0) , numc(a1) , numc(a2) , num(phi)  , ')' ]);
	case 6 then
		callfemm(['mi_addboundprop(' , quotec(pname) , numc(a0) , numc(a1) , numc(a2) , numc(phi) , num(mu) , ')' ]);
	case 7 then
		callfemm(['mi_addboundprop(' , quotec(pname) , numc(a0) , numc(a1) , numc(a2) , numc(phi) , numc(mu) , num(sig) , ')' ]);
	case 8 then
		callfemm(['mi_addboundprop(' , quotec(pname) , numc(a0) , numc(a1) , numc(a2) , numc(phi) , numc(mu) , numc(sig) , num(c0) , ')' ]);
	case 9 then
		callfemm(['mi_addboundprop(' , quotec(pname) , numc(a0) , numc(a1) , numc(a2) , numc(phi) , numc(mu) , numc(sig) , numc(c0) , num(c1) , ')' ]);
	case 10 then
		callfemm(['mi_addboundprop(' , quotec(pname) , numc(a0) , numc(a1) , numc(a2) , numc(phi) , numc(mu) , numc(sig) , numc(c0) , numc(c1) , num(fmt) , ')' ]);
	case 11 then
		callfemm(['mi_addboundprop(' , quotec(pname) , numc(a0) , numc(a1) , numc(a2) , numc(phi) , numc(mu) , numc(sig) , numc(c0) , numc(c1) , numc(fmt) , num(ia), ')' ]);
	case 12 then
		callfemm(['mi_addboundprop(' , quotec(pname) , numc(a0) , numc(a1) , numc(a2) , numc(phi) , numc(mu) , numc(sig) , numc(c0) , numc(c1) , numc(fmt) , numc(ia), num(oa), ')' ]);
end 
endfunction

function mi_addcircprop(pname,ic,ptype)
callfemm(['mi_addcircprop(' , quotec(pname) , numc(ic) , num(ptype) , ')' ]);

endfunction

function mi_addmaterial(name,mux,muy,hc,js,c,lamd,phih,lamfill,lamtype,phihx,phihy,nstr,dwire)

select argn(2)
	case 0 then
		callfemm(['mi_addmaterial(',quote('Air'),')']);
	case 1 then
		callfemm(['mi_addmaterial(',quote(name),')']);
	case 2 then
		callfemm(['mi_addmaterial(',quotec(name),num(mux),')']);
	case 3 then
		callfemm(['mi_addmaterial(',quotec(name),numc(mux),num(muy),')']);
	case 4 then
		callfemm(['mi_addmaterial(',quotec(name),numc(mux),numc(muy),num(hc),')']);
	case 5 then
		callfemm(['mi_addmaterial(',quotec(name),numc(mux),numc(muy),numc(hc),num(js),')']);
	case 6 then
		callfemm(['mi_addmaterial(',quotec(name),numc(mux),numc(muy),numc(hc),numc(js),num(c),')']);
	case 7 then
		callfemm(['mi_addmaterial(',quotec(name),numc(mux),numc(muy),numc(hc),numc(js),numc(c),num(lamd),')']);
	case 8 then
		callfemm(['mi_addmaterial(',quotec(name),numc(mux),numc(muy),numc(hc),numc(js),numc(c),numc(lamd),num(phih),')']);
	case 9 then
		callfemm(['mi_addmaterial(',quotec(name),numc(mux),numc(muy),numc(hc),numc(js),numc(c),numc(lamd),numc(phih),num(lamfill),')']);
	case 10 then
		callfemm(['mi_addmaterial(',quotec(name),numc(mux),numc(muy),numc(hc),numc(js),numc(c),numc(lamd),numc(phih),numc(lamfill),num(lamtype),')']);
	case 11 then 
		callfemm(['mi_addmaterial(',quotec(name),numc(mux),numc(muy),numc(hc),numc(js),numc(c),numc(lamd),numc(phih),numc(lamfill),numc(lamtype),num(phihx),')']);
	case 12 then
		callfemm(['mi_addmaterial(',quotec(name),numc(mux),numc(muy),numc(hc),numc(js),numc(c),numc(lamd),numc(phih),numc(lamfill),numc(lamtype),numc(phihx),num(phihy),')']);
	case 13 then 
		callfemm(['mi_addmaterial(',quotec(name),numc(mux),numc(muy),numc(hc),numc(js),numc(c),numc(lamd),numc(phih),numc(lamfill),numc(lamtype),numc(phihx),num(phihy),')']);
	case 14 then
		callfemm(['mi_addmaterial(',quotec(name),numc(mux),numc(muy),numc(hc),numc(js),numc(c),numc(lamd),numc(phih),numc(lamfill),numc(lamtype),numc(phihx),numc(phihy),numc(nstr),num(dwire),')']);
end


endfunction

function mi_addnode(x,y)
if (argn(2)==2)
    if (getlength(x)>1)
        if (getlength(y)~=getlength(x))
            error('invalid arguments to mi_addnode');
        end
        for k=1:getlength(x)
            callfemm(['mi_addnode(' , numc(x(k)) , num(y(k)) , ')']);
        end
    else callfemm(['mi_addnode(' , numc(x) , num(y) , ')']);
    end
elseif (argn(2)==1)
    callfemm(['mi_addnode(' , numc(x(1)) , num(x(2)) , ')']);
end

endfunction

function mi_addpointprop(pname,ap,jp)
callfemm(['mi_addpointprop(' , quotec(pname) , numc(ap), num(jp), ')']);

endfunction

function mi_addsegment(x1,y1,x2,y2)
if (argn(2)==4)
	callfemm(['mi_addsegment(' , numc(x1) , numc(y1) , numc(x2) , num(y2) , ')' ]);
elseif (argn(2)==2)
	callfemm(['mi_addsegment(' , numc(x1(1)) , numc(x1(2)) , numc(y1(1)) , num(y1(2)) , ')' ]);
elseif (argn(2)==1)
	callfemm(['mi_addsegment(' , numc(x1(1,1)) , numc(x1(1,2)) , numc(x1(2,1)) , num(x1(2,2)) , ')' ]);
end

endfunction

function mi_analyse(n)
if (argn(2)==1)
    callfemm(['mi_analyze(' , num(n) , ')' ]);
elseif (argn(2)==0)
    callfemm('mi_analyze()');
end

endfunction

function mi_analyze(n)
if (argn(2)==1)
	callfemm(['mi_analyze(' , num(n) , ')' ]);
elseif (argn(2)==0)
	callfemm('mi_analyze()');
end

endfunction

function mi_attachouterspace()
callfemm('mi_attachouterspace()');

endfunction

function mi_clearbhpoints(n)
callfemm(['mi_clearbhpoints(' , quote(n) , ')' ]);

endfunction

function mi_clearselected()
callfemm(['mi_clearselected()']);

endfunction

function mi_close()
callfemm('mi_close()');

endfunction

function mi_copyrotate(p1,p2,p3,p4)
if (argn(2)==4)
	bx=p1; by=p2; angle=p3; copies=p4;
elseif (argn(2)==3)
	bx=p1(1); by=p1(2); angle=p2; copies=p3;
end
callfemm(['mi_copyrotate(' , numc(bx) , numc(by) , numc(angle) , num(copies) , ')' ]);

endfunction

function mi_copyrotate2(p1,p2,p3,p4,p5)
if (argn(2)==5)
	bx=p1; by=p2; angle=p3; copies=p4; editaction=p5;
elseif (argn(2)==4)
	bx=p1(1); by=p1(2); angle=p2; copies=p3; editaction=p4;
end
callfemm(['mi_copyrotate(' , numc(bx) , numc(by) , numc(angle) , numc(copies) , num(editaction) , ')' ]);

endfunction

function mi_copytranslate(p1,p2,p3)
if (argn(2)==3)
	bx=p1; by=p2; copies=p3;
elseif (argn(2)==2)
	bx=p1(1); by=p1(2); copies=p2;
end
callfemm(['mi_copytranslate(' , numc(bx) , numc(by) , num(copies) , ')' ]);

endfunction

function mi_copytranslate2(p1,p2,p3,p4)
if (argn(2)==4)
	bx=p1; by=p2; copies=p3; editaction=p4;
elseif (argn(2)==3)
	bx=p1(1); by=p1(2); copies=p2; editaction=p3;
end
callfemm(['mi_copytranslate(' , numc(bx) , numc(by) , numc(copies) , num(editaction) , ')' ]);

endfunction

function z=mi_createmesh()
z=callfemm('mi_createmesh()');

endfunction

function mi_createradius(x,y,r)
callfemm(['mi_createradius(' , numc(x) , numc(y), num(r) , ')' ]);


endfunction

function mi_defineouterspace(Zo,Ro,Ri)
callfemm(['mi_defineouterspace(' , numc(Zo) , numc(Ro) , num(Ri) , ')' ]);

endfunction

function mi_deleteboundprop(n)
callfemm(['mi_deleteboundprop(' , quote(n) , ')' ]);

endfunction

function mi_deletecircuit(n)
callfemm(['mi_deletecircuit(' , quote(n) , ')' ]);

endfunction

function mi_deletematerial(n)
callfemm(['mi_deletematerial(' , quote(n) , ')' ]);

endfunction

function mi_deletepointprop(n)
callfemm(['mi_deletepointprop(' , quote(n) , ')' ]);

endfunction

function mi_deleteselected()
callfemm(['mi_deleteselected()']);

endfunction

function mi_deleteselectedarcsegments()
callfemm(['mi_deleteselectedarcsegments()']);

endfunction

function mi_deleteselectedlabels()
callfemm(['mi_deleteselectedlabels()']);

endfunction

function mi_deleteselectednodes()
callfemm(['mi_deleteselectednodes()']);

endfunction

function mi_deleteselectedsegments()
callfemm(['mi_deleteselectedsegments()']);

endfunction

function mi_detachouterspace()
callfemm('mi_detachouterspace()');

endfunction

function mi_drawarc(p1,p2,p3,p4,p5,p6)
if (argn(2)==6)
	x1=p1; y1=p2; x2=p3; y2=p4; angle=p5; maxseg=p6;
elseif (argn(2)==4)
	x1=p1(1); y1=p1(2); x2=p2(1); y2=p2(2); angle=p3; maxseg=p4;
elseif (argn(2)==3)
	x1=p1(1,1); y1=p1(1,2); x2=p1(2,1); y2=p1(2,2); angle=p2; maxseg=p3;
end
	mi_addnode(x1,y1);
      mi_addnode(x2,y2);
      mi_addarc(x1,y1,x2,y2,angle,maxseg);

endfunction

function mi_drawline(p1,p2,p3,p4)
if (argn(2)==4)
	x1=p1; y1=p2; x2=p3; y2=p4;
elseif (argn(2)==2)
	x1=p1(1); y1=p1(2); x2=p2(1); y2=p2(2);
elseif (argn(2)==1)
	x1=p1(1,1); y1=p1(1,2); x2=p1(2,1); y2=p1(2,2);
end
	mi_addnode(x1,y1);
	mi_addnode(x2,y2);
	mi_addsegment(x1,y1,x2,y2);

endfunction

function mi_drawpolygon(p)
	mi_drawpolyline(p);
	n=getlength(p);
	mi_drawline(p(1,1),p(1,2),p(n,1),p(n,2));

endfunction

function mi_drawpolyline(p)
	n=getlength(p);
	for k = 1:(n-1)
		mi_drawline(p(k,1),p(k,2),p(k+1,1),p(k+1,2));
	end

endfunction

function mi_drawrectangle(p1,p2,p3,p4)
if (argn(2)==4)
	x1=p1; y1=p2; x2=p3; y2=p4;
elseif (argn(2)==2)
	x1=p1(1); y1=p1(2); x2=p2(1); y2=p2(2);
elseif (argn(2)==1)
	x1=p1(1,1); y1=p1(1,2); x2=p1(2,1); y2=p1(2,2);
end
mi_drawpolygon([x1,y1;x1,y2;x2,y2;x2,y1]);


endfunction

function mi_getmaterial(matname)
callfemm(['mi_getmaterial(' , quote(matname) , ')' ]);

endfunction

function vu=mi_getview()
    // tempname NEEDS the parentheses here: in Scilab a bare function
    // name binds the function pointer, not its result. It also CREATES
    // the file, so the base path has to be cleaned up as well.
    base=tempname();
    fname=base+".png";
    callfemm(['mi_savebitmap(', quote(fname), ')']);
    // Stock Scilab has no imread; it comes from an image module on
    // ATOMS. Say so, rather than dying on "Undefined variable: imread".
    if ~isdef('imread') then
        mdelete(fname); mdelete(base);
        error('mi_getview needs imread, which stock Scilab does not provide. Install an image module such as IPCV or SIVP from ATOMS.');
    end
    // No format argument: femm-qt writes PNG, and IPCV ignores the
    // argument anyway, so naming a format there only misleads.
    vu=imread(fname);
    // mdelete, not a shell "del": the toolbox also runs on Linux and
    // macOS. It is silent on a path that does not exist.
    mdelete(fname); mdelete(base);
endfunction

function mi_hidegrid()
callfemm('mi_hidegrid()');

endfunction

function mi_hidenames()
callfemm('mi_shownames(0)');

endfunction

function mi_loadsolution()
callfemm('mi_loadsolution()');


endfunction

function mi_maximize()
	callfemm('mi_maximize()');

endfunction

function mi_minimize()
	callfemm('mi_minimize()');

endfunction

function mi_mirror(p1,p2,p3,p4)
if (argn(2)==4)
	x1=p1; y1=p2; x2=p3; y2=p4;
elseif (argn(2)==2)
	x1=p1(1); y1=p1(2); x2=p2(1); y2=p2(2); 
elseif (argn(2)==1)
	x1=p1(1,1); y1=p1(1,2); x2=p1(2,1); y2=p1(2,2);
end
callfemm(['mi_mirror(' , numc(x1) , numc(y1) , numc(x2) , num(y2) , ')' ]);

endfunction

function mi_mirror2(p1,p2,p3,p4,p5)
if (argn(2)==5)
	x1=p1; y1=p2; x2=p3; y2=p4; editaction=p5;
elseif (argn(2)==3)
	x1=p1(1); y1=p1(2); x2=p2(1); y2=p2(2); editaction=p3;
elseif (argn(2)==2)
	x1=p1(1,1); y1=p1(1,2); x2=p1(2,1); y2=p1(2,2); editaction=p2;
end
callfemm(['mi_mirror(' , numc(x1) , numc(y1) , numc(x2) , numc(y2) , num(editaction) , ')' ]);

endfunction

function mi_modifyboundprop(pname,pnum,pval)
	if (pnum==0)
      	callfemm(['mi_modifyboundprop(' , quotec(pname) , numc(pnum) , quote(pval) , ')']);
      else
		callfemm(['mi_modifyboundprop(' , quotec(pname) , numc(pnum) , num(pval) , ')']);
      end

endfunction

function mi_modifycircprop(pname,pnum,pval)
        if (pnum==0)
                callfemm(['mi_modifycircprop(' , quotec(pname) , numc(pnum) , quote(pval) , ')']);
        else
                callfemm(['mi_modifycircprop(' , quotec(pname) , numc(pnum) , num(pval) , ')']);
        end

endfunction

function mi_modifymaterial(pname,pnum,pval)
	if (pnum==0) 
		callfemm(['mi_modifymaterial(' , quotec(pname) , numc(pnum) , quote(pval) , ')']);
	else
		callfemm(['mi_modifymaterial(' , quotec(pname) , numc(pnum) , num(pval) , ')']);
	end

endfunction

function mi_modifypointprop(pname,pnum,pval)
	if (pnum==0)
		callfemm(['mi_modifypointprop(' , quotec(pname) , numc(pnum) , quote(pval) , ')']);
	else
		callfemm(['mi_modifypointprop(' , quotec(pname) , numc(pnum) , num(pval) , ')']);
    end

endfunction

function mi_moverotate(p1,p2,p3)
if (argn(2)==3)
	bx=p1; by=p2; shiftangle=p3;
elseif (argn(2)==2)
	bx=p1(1); by=p1(2); shiftangle=p2;
end
callfemm(['mi_moverotate(' , numc(bx) , numc(by) , num(shiftangle) , ')' ]);

endfunction

function mi_moverotate2(bx,by,shiftangle,editaction)
callfemm(['mi_moverotate(' , numc(bx) , numc(by) , numc(shiftangle) , num(editaction) , ')' ]);
endfunction

function mi_movetranslate(bx,by)
if (argn(2)==2)
	callfemm(['mi_movetranslate(' , numc(bx) , num(by) ')' ]);
elseif (argn(2)==1)
	callfemm(['mi_movetranslate(' , numc(bx(1)) , num(bx(2)) ')' ]);
end

endfunction

function mi_movetranslate2(p1,p2,p3)
if (argn(2)==3)
	bx=p1; by=p2; editaction=p3;
elseif (argn(2)==2)
	bx=p1(1); by=p1(2); editaction=p2;
end
callfemm(['mi_movetranslate(' , numc(bx) , numc(by) , num(editaction) , ')' ]);

endfunction

function mi_probdef(freq, units, ptype, precision, depth, minangle, acsolver)
if (argn(2)==1)
callfemm(['mi_probdef(' , num(freq) , ')' ]);
elseif (argn(2)==2)
callfemm(['mi_probdef(' , numc(freq) , quote(units) , ')' ]);
elseif (argn(2)==3)
callfemm(['mi_probdef(' , numc(freq) , quotec(units) , quote(ptype) , ')' ]);
elseif (argn(2)==4)
callfemm(['mi_probdef(' , numc(freq) , quotec(units) , quotec(ptype) , num(precision) , ')' ]);
elseif (argn(2)==5)
callfemm(['mi_probdef(' , numc(freq) , quotec(units) , quotec(ptype) , numc(precision) , num(depth) , ')' ]);
elseif (argn(2)==6)
callfemm(['mi_probdef(' , numc(freq) , quotec(units) , quotec(ptype) , numc(precision) , numc(depth) , num(minangle) , ')' ]);
elseif (argn(2)==7)
callfemm(['mi_probdef(' , numc(freq) , quotec(units) , quotec(ptype) , numc(precision) , numc(depth) , numc(minangle) , num(acsolver) ')' ]);
end

endfunction

function mi_purgemesh()
callfemm('mi_purgemesh()');

endfunction

function mi_readdxf(docname)
callfemm(['mi_readdxf(' , quote(docname) , ')' ]);

endfunction

function mi_refreshview()
callfemm('mi_refreshview()');

endfunction

function mi_resize(nWidth,nHeight)
	callfemm(['mi_resize(', numc(nWidth), num(nHeight), ')' ]);

endfunction

function mi_restore()
	callfemm('mi_restore()');

endfunction

function mi_saveas(fn)
callfemm(['mi_saveas(' , quote(fn) , ')' ]);

endfunction

function mi_savebitmap(n)
callfemm(['mi_savebitmap(' , quote(n) , ')' ]);

endfunction

function mi_savedxf(docname)
callfemm(['mi_savedxf(' , quote(docname) , ')' ]);

endfunction

function mi_savemetafile(n)
callfemm(['mi_savemetafile(' , quote(n) , ')' ]);

endfunction

function mi_scale(p1,p2,p3)
if (argn(2)==3)
	bx=p1; by=p2; sc=p3;
elseif (argn(2)==2)
	bx=p1(1); by=p1(2); sc=p2;
end
callfemm(['mi_scale(' , numc(bx) , numc(by) , numc(sc) , ')' ]);

endfunction

function mi_scale2(p1,p2,p3,p4)
if (argn(2)==4)
	bx=p1; by=p2; sc=p3; ea=p4;
elseif (argn(2)==3)
	bx=p1(1); by=p1(2); sc=p2; ea=p3;
end
callfemm(['mi_scale(' , numc(bx) , numc(by) , numc(sc) , num(ea) , ')' ]);

endfunction

function z=mi_selectarcsegment(x,y)
if (argn(2)==2)
	z=callfemm(['mi_selectarcsegment(' , numc(x) , num(y) , ')']);
elseif (argn(2)==1)
	z=callfemm(['mi_selectarcsegment(' , numc(x(1)) , num(x(2)) , ')']);
end

endfunction

function mi_selectgroup(gr)
callfemm(['mi_selectgroup(' , num(gr) , ')' ]);

endfunction

function z=mi_selectlabel(x,y)
if (argn(2)==2)
	z=callfemm(['mi_selectlabel(' , numc(x) , num(y) , ')']);
elseif (argn(2)==1)
	z=callfemm(['mi_selectlabel(' , numc(x(1)) , num(x(2)) , ')']);
end

endfunction

function z=mi_selectnode(x,y) 
if (argn(2)==2)
	z=callfemm(['mi_selectnode(' , numc(x) , num(y) , ')']);
elseif (argn(2)==1)
	z=callfemm(['mi_selectnode(' , numc(x(1)) , num(x(2)) , ')']);
end

endfunction

function z=mi_selectsegment(x,y)
if (argn(2)==2)
	z=callfemm(['mi_selectsegment(' , numc(x) , num(y) , ')']);
elseif (argn(2)==1)
	z=callfemm(['mi_selectsegment(' , numc(x(1)) , num(x(2)) , ')']);
end

endfunction

function mi_setarcsegmentprop(maxsegdeg,propname,hide,group)
callfemm(['mi_setarcsegmentprop(' , numc(maxsegdeg) , quotec(propname) , numc(hide) , num(group) , ')' ]);

endfunction

function mi_setblockprop(blockname,automesh,meshsize,incirc,magdir,group,turns)
try
	bStr=or(type(magdir)==[1,5,8]);
catch
	bStr=isreal(magdir);
end
if bStr then
callfemm(['mi_setblockprop(' , quotec(blockname) , numc(automesh) , numc(meshsize) , quotec(incirc) , numc(magdir) , numc(group) , num(turns) , ')']);
else
callfemm(['mi_setblockprop(' , quotec(blockname) , numc(automesh) , numc(meshsize) , quotec(incirc) , quotec(magdir) , numc(group) , num(turns) , ')']);
end

endfunction

function mi_setcurrent(name,x)
mi_modifycircprop(name,1,x);

endfunction

function mi_seteditmode(editmode)
callfemm(['mi_seteditmode(' , quote(editmode) , ')' ]);

endfunction

function mi_setfocus(docname)
callfemm(['mi_setfocus(' , quote(docname) , ')' ]);

endfunction

function mi_setgrid(density,ptype)
callfemm(['mi_setgrid(' , numc(density) , quote(ptype) , ')' ]);

endfunction

function z=mi_setgroup(n)
z=callfemm(['mi_setgroup(' , num(n) , ')' ]);

endfunction

function mi_setnodeprop(nodeprop,groupno)
callfemm(['mi_setnodeprop(' , quotec(nodeprop) , num(groupno) , ')']);

endfunction

function mi_setsegmentprop(pn,es,am,hi,gr)
callfemm(['mi_setsegmentprop(' , quotec(pn) , numc(es) , numc(am) , numc(hi) , num(gr) , ')']);

endfunction

function mi_showgrid()
callfemm('mi_showgrid()');

endfunction

function mi_showmesh()
callfemm('mi_showmesh()');

endfunction

function mi_shownames()
callfemm('mi_shownames(1)');

endfunction

function mi_snapgridoff()
callfemm('mi_gridsnap(""off"")');

endfunction

function mi_snapgridon()
callfemm('mi_gridsnap(""on"")');

endfunction

function mi_zoom(x1,y1,x2,y2)
if (argn(2)==4)
	callfemm(['mi_zoom(' , numc(x1) , numc(y1) , numc(x2) , num(y2) , ')' ]);
elseif (argn(2)==2)
	callfemm(['mi_zoom(' , numc(x1(1)) , numc(x1(2)) , numc(y1(1)) , num(y1(2)) , ')' ]);
elseif (argn(2)==1)
	callfemm(['mi_zoom(' , numc(x1(1,1)) , numc(x1(1,2)) , numc(x1(2,1)) , num(x1(2,2)) , ')' ]);
end

endfunction

function mi_zoomin()
callfemm('mi_zoomin()');

endfunction

function mi_zoomnatural()
callfemm('mi_zoomnatural()');

endfunction

function mi_zoomout()
callfemm('mi_zoomout()');

endfunction

function mo_addcontour(x,y)
if (argn(2)==2)
	callfemm(['mo_addcontour(' , numc(x) , num(y) , ')' ]);
elseif (argn(2)==1)
	callfemm(['mo_addcontour(' , numc(x(1)) , num(x(2)) , ')' ]);
end

endfunction

function mo_bendcontour(tta,dtta)
callfemm(['mo_bendcontour(' , numc(tta) , num(dtta) , ')' ]);

endfunction

function z=mo_blockintegral(ptype)
	z=callfemm(['mo_blockintegral(' , num(ptype) , ')' ]);

endfunction

function mo_clearblock()
callfemm('mo_clearblock()');

endfunction

function mo_clearcontour()
callfemm('mo_clearcontour()');

endfunction

function mo_close()
callfemm('mo_close()');

endfunction

function z=mo_geta(x,y)
if (argn(2)==2)
	z=mo_getpointvalues(x,y); z=z(:,1);
elseif (argn(2)==1)
	z=mo_getpointvalues(x); z=z(:,1);
end

endfunction

function z=mo_getb(x,y)
if (argn(2)==2)
	z=mo_getpointvalues(x,y); z=z(:,2:3);
elseif (argn(2)==1)
	z=mo_getpointvalues(x); z=z(:,2:3);
end

endfunction

function z=mo_getcircuitproperties(name)
	z=callfemm(['mo_getcircuitproperties(' , quote(name) , ')' ]);

endfunction

function z=mo_getconductivity(x,y);
if (argn(2)==2)
	z=mo_getpointvalues(x,y); z=z(:,4);
elseif (argn(2)==1)
	z=mo_getpointvalues(x); z=z(:,4);
end

endfunction

function z=mo_getelement(n)
z=callfemm(['mo_getelement(' , num(n) , ')' ]);

endfunction

function z=mo_getenergydensity(x,y);
if (argn(2)==2)
	z=mo_getpointvalues(x,y); z=z(:,5);
elseif (argn(2)==1)
	z=mo_getpointvalues(x); z=z(:,5);
end

endfunction

function z=mo_getfill(x,y)
if (argn(2)==2)
	z=mo_getpointvalues(x,y); z=z(:,14);
elseif (argn(2)==1)
	z=mo_getpointvalues(x(1),x(2)); z=z(:,14);
end




endfunction

function z=mo_geth(x,y)
if (argn(2))==2
	z=mo_getpointvalues(x,y); z=z(:,6:7);
elseif (argn(2)==1)
	z=mo_getpointvalues(x); z=z(:,6:7);
end

endfunction

function z=mo_getj(x,y)
if (argn(2)==2)
	z=mo_getpointvalues(x,y); z=z(:,8:9)*[1;1];
elseif (argn(2)==1)
	z=mo_getpointvalues(x); z=z(:,8:9)*[1;1];
end

endfunction

function z=mo_getmu(x,y)
if (argn(2)==2)
	z=mo_getpointvalues(x,y); z=z(:,10:11);
elseif (argn(2)==1)
	z=mo_getpointvalues(x); z=z(:,10:11);
end

endfunction

function z=mo_getnode(n)
z=callfemm(['mo_getnode(' , num(n) , ')' ]);

endfunction

function z=mo_getpe(x,y)
if (argn(2)==2)
	z=mo_getpointvalues(x,y); z=z(:,12);
elseif (argn(2)==1)
	z=mo_getpointvalues(x); z=z(:,12);
end

endfunction

function z=mo_getph(x,y)
if (argn(2)==2)
	z=mo_getpointvalues(x,y); z=z(:,13);
elseif (argn(2)==1)
	z=mo_getpointvalues(x(1),x(2)); z=z(:,13);
end

endfunction

function p=mo_getpointvalues(x,y)
global pointvaluesfilter
if (argn(2)==2)
	n=getlength(x);
	if (getlength(y)~=n)
		error('must be same number of entries in X and Y arrays');
	end
	z=zeros(n,14);
	for k=1:n
		z(k,:)=callfemm(['mo_getpointvalues(' , numc(x(k)) , num(y(k)) , ')']);
	end
elseif (argn(2)==1)
	n=size(x); n=n(1);
	z=zeros(n,14);
	for k=1:n
		z(k,:)=callfemm(['mo_getpointvalues(' , numc(x(k,1)) , num(x(k,2)) , ')']);
	end
else
	z=0;
end
if (getlength(z)>1)
	p=z; 	
else
	p=zeros(getlength(x),14);
end
endfunction

//function p=mo_getpointvalues(x,y)
//	p=callfemm(['mo_getpointvalues(' , numc(x) , num(y) , ')']);
//endfunction

function z=mo_getprobleminfo()
	z=callfemm('mo_getprobleminfo()');

endfunction

function vu=mo_getview()
    // tempname NEEDS the parentheses here: in Scilab a bare function
    // name binds the function pointer, not its result. It also CREATES
    // the file, so the base path has to be cleaned up as well.
    base=tempname();
    fname=base+".png";
    callfemm(['mo_savebitmap(', quote(fname), ')']);
    // Stock Scilab has no imread; it comes from an image module on
    // ATOMS. Say so, rather than dying on "Undefined variable: imread".
    if ~isdef('imread') then
        mdelete(fname); mdelete(base);
        error('mo_getview needs imread, which stock Scilab does not provide. Install an image module such as IPCV or SIVP from ATOMS.');
    end
    // No format argument: femm-qt writes PNG, and IPCV ignores the
    // argument anyway, so naming a format there only misleads.
    vu=imread(fname);
    // mdelete, not a shell "del": the toolbox also runs on Linux and
    // macOS. It is silent on a path that does not exist.
    mdelete(fname); mdelete(base);
endfunction

function mo_groupselectblock(n)
if(argn(2)==1)
callfemm(['mo_groupselectblock(' , num(n) , ')' ]);
else
callfemm(['mo_groupselectblock()' ]);
end

endfunction

function mo_hidecontourplot()
callfemm('mo_hidecontourplot()');

endfunction

function mo_hidedensityplot()
callfemm('mo_hidedensityplot()');

endfunction

function mo_hidegrid()
callfemm('mo_hidegrid()');

endfunction

function mo_hidemesh()
callfemm('mo_hidemesh()');

endfunction

function mo_hidenames()
callfemm('mo_shownames(0)');

endfunction

function mo_hidepoints()
callfemm('mo_hidepoints()');

endfunction

function z=mo_lineintegral(ptype)
	z=callfemm(['mo_lineintegral(' , num(ptype) , ')']);

endfunction

function mo_makeplot(plottype,numpoints,filename,fileformat)
if (argn(2)==4)
callfemm(['mo_makeplot(' , numc(plottype) , numc(numpoints) , quotec(filename) , num(fileformat) , ')' ]);
end
if (argn(2)==3)
callfemm(['mo_makeplot(' , numc(plottype) , numc(numpoints) , quote(filename) , ')' ]);
end
if (argn(2)==2)
callfemm(['mo_makeplot(' , numc(plottype) , num(numpoints) , ')' ]);
end

endfunction

function mo_maximize()
	callfemm('mo_maximize()');

endfunction

function mo_minimize()
	callfemm('mo_minimize()');

endfunction

function z=mo_numelements()
z=callfemm('mo_numelements()');

endfunction

function z=mo_numnodes()
z=callfemm('mo_numnodes()');

endfunction

function mo_refreshview()
callfemm('mo_refreshview()');

endfunction

function mo_reload()
callfemm('mo_reload()');

endfunction

function mo_resize(nWidth,nHeight)
	callfemm(['mo_resize(', numc(nWidth), num(nHeight), ')' ]);

endfunction

function mo_restore()
	callfemm('mo_restore()');

endfunction

function mo_savebitmap(fn)
callfemm(['mo_savebitmap(' , quote(fn) , ')' ]);

endfunction

function mo_savemetafile(fn)
callfemm(['mo_savemetafile(' , quote(fn) , ')' ]);

endfunction

function mo_selectblock(x,y)
if (argn(2)==2)
	callfemm(['mo_selectblock(' , numc(x) , num(y) , ')' ]);
elseif (argn(2)==1)
	callfemm(['mo_selectblock(' , numc(x(1)) , num(x(2)) , ')' ]);
end

endfunction

function mo_selectpoint(x,y)
if (argn(2)==2)
	callfemm(['mo_selectpoint(' , numc(x) , num(y) , ')' ]);
elseif (argn(2)==1)
	callfemm(['mo_selectpoint(' , numc(x(1)) , num(x(2)) , ')' ]);
end

endfunction

function mo_seteditmode(mode)
callfemm(['mo_seteditmode(' , quote(mode) , ')' ]);

endfunction

function mo_setweightingscheme(mode)
callfemm(['mo_setweightingscheme(' , num(mode) , ')' ]);

endfunction

function mo_setgrid(density,ptype)
callfemm(['mo_setgrid(' , numc(density) , quote(ptype) , ')' ]);

endfunction

function mo_showcontourplot(numcontours,al,au,ptype)
callfemm(['mo_showcontourplot(' , numc(numcontours) , numc(al) ,  numc(au) , quote(ptype) , ')' ]);

endfunction

function mo_showdensityplot(legend,gscale,bu,bl,ptype)
callfemm(['mo_showdensityplot(' , numc(legend) , numc(gscale) , numc(bu) , numc(bl) , quote(ptype) , ')' ]);

endfunction

function mo_showgrid()
callfemm('mo_showgrid()');

endfunction

function mo_showmesh()
callfemm('mo_showmesh()');

endfunction

function mo_shownames()
callfemm('mo_shownames(1)');

endfunction

function mo_showpoints()
callfemm('mo_showpoints()');

endfunction

function mo_showvectorplot(plottype,scalefactor)
if (argn(2)==2)
	callfemm(['mo_showvectorplot(' , numc(plottype) , num(scalefactor) , ')' ]);
elseif (argn(2)==1)
	callfemm(['mo_showvectorplot(' , num(plottype) , ')' ]);
end

endfunction

function mo_smooth(flag)
callfemm(['mo_smooth(' , quote(flag) , ')' ]);

endfunction

function mo_smoothoff()
callfemm('mo_smooth(""off"")');

endfunction

function mo_smoothon()
callfemm('mo_smooth(""on"")');

endfunction

function mo_snapgrid(flag)
callfemm(['mo_gridsnap(' , quote(flag) , ')' ]);

endfunction

// The name the manual documents; mo_snapgrid is the historical
// wrapper name and appears nowhere in the documentation.
function mo_gridsnap(flag)
callfemm(['mo_gridsnap(' , quote(flag) , ')' ]);

endfunction

function mo_snapgridoff()
callfemm('mo_gridsnap(""off"")');

endfunction

function mo_snapgridon()
callfemm('mo_gridsnap(""on"")');

endfunction

function mo_zoom(x1,y1,x2,y2)
if (argn(2)==4)
	callfemm(['mo_zoom(' , numc(x1) , numc(y1) , numc(x2) , num(y2) , ')' ]);
elseif (argn(2)==2)
	callfemm(['mo_zoom(' , numc(x1(1)) , numc(x1(2)) , numc(y1(1)) , num(y1(2)) , ')' ]);
elseif (argn(2)==1)
	callfemm(['mo_zoom(' , numc(x1(1,1)) , numc(x1(1,2)) , numc(x1(2,1)) , num(x1(2,2)) , ')' ]);
end

endfunction

function mo_zoomin()
callfemm('mo_zoomin()');

endfunction

function mo_zoomnatural()
callfemm('mo_zoomnatural()');

endfunction

function mo_zoomout()
callfemm('mo_zoomout()');

endfunction

function mi_attachdefault()
callfemm('mi_attachdefault()');
endfunction

function mi_detachdefault()
callfemm('mi_detachdefault()');
endfunction

function ei_attachdefault()
callfemm('ei_attachdefault()');
endfunction

function ei_detachdefault()
callfemm('ei_detachdefault()');
endfunction

function hi_attachdefault()
callfemm('hi_attachdefault()');
endfunction

function hi_detachdefault()
callfemm('hi_detachdefault()');
endfunction

function ci_attachdefault()
callfemm('ci_attachdefault()');
endfunction

function ci_detachdefault()
callfemm('ci_detachdefault()');
endfunction


function ci_selectcircle(x,y,R,editmode)
if (argn(2)==3)
        callfemm(['ci_selectcircle(' , numc(x) , numc(y), num(R) , ')' ]);
elseif (argn(2)==4)
        callfemm(['ci_selectcircle(' , numc(x) , numc(y), numc(R), num(editmode) , ')' ]);
end
endfunction

function ei_selectcircle(x,y,R,editmode)
if (argn(2)==3)
        callfemm(['ei_selectcircle(' , numc(x) , numc(y), num(R) , ')' ]);
elseif (argn(2)==4)
        callfemm(['ei_selectcircle(' , numc(x) , numc(y), numc(R), num(editmode) , ')' ]);
end
endfunction

function hi_selectcircle(x,y,R,editmode)
if (argn(2)==3)
        callfemm(['hi_selectcircle(' , numc(x) , numc(y), num(R) , ')' ]);
elseif (argn(2)==4)
        callfemm(['hi_selectcircle(' , numc(x) , numc(y), numc(R), num(editmode) , ')' ]);
end
endfunction

function mi_selectcircle(x,y,R,editmode)
if (argn(2)==3)
        callfemm(['mi_selectcircle(' , numc(x) , numc(y), num(R) , ')' ]);
elseif (argn(2)==4)
        callfemm(['mi_selectcircle(' , numc(x) , numc(y), numc(R), num(editmode) , ')' ]);
end
endfunction

function ci_selectrectangle(x1,y1,x2,y2,editmode)
if (argn(2)==4)
        callfemm(['ci_selectrectangle(' , numc(x1) , numc(y1), numc(x2), num(y2) , ')' ]);
elseif (argn(2)==5)
        callfemm(['ci_selectrectangle(' , numc(x1) , numc(y1), numc(x2), numc(y2), num(editmode) , ')' ]);
end
endfunction

function ei_selectrectangle(x1,y1,x2,y2,editmode)
if (argn(2)==4)
        callfemm(['ei_selectrectangle(' , numc(x1) , numc(y1), numc(x2), num(y2) , ')' ]);
elseif (argn(2)==5)
        callfemm(['ei_selectrectangle(' , numc(x1) , numc(y1), numc(x2), numc(y2), num(editmode) , ')' ]);
end
endfunction

function hi_selectrectangle(x1,y1,x2,y2,editmode)
if (argn(2)==4)
        callfemm(['hi_selectrectangle(' , numc(x1) , numc(y1), numc(x2), num(y2) , ')' ]);
elseif (argn(2)==5)
        callfemm(['hi_selectrectangle(' , numc(x1) , numc(y1), numc(x2), numc(y2), num(editmode) , ')' ]);
end
endfunction

function mi_selectrectangle(x1,y1,x2,y2,editmode)
if (argn(2)==4)
        callfemm(['mi_selectrectangle(' , numc(x1) , numc(y1), numc(x2), num(y2) , ')' ]);
elseif (argn(2)==5)
        callfemm(['mi_selectrectangle(' , numc(x1) , numc(y1), numc(x2), numc(y2), num(editmode) , ')' ]);
end
endfunction

function mi_makeABC(n,R,x,y,bc)
if (argn(2)==5)
	callfemm(['mi_makeABC(' , numc(n) , numc(R), numc(x), numc(y), num(bc), ')' ]);
elseif (argn(2)==4)
        callfemm(['mi_makeABC(' , numc(n) , numc(R), numc(x), num(y) , ')' ]);
elseif (argn(2)==3)
        callfemm(['mi_makeABC(' , numc(n) , numc(R), num(x) , ')' ]);
elseif (argn(2)==2)
        callfemm(['mi_makeABC(' , numc(n) , num(R), ')' ]);
elseif (argn(2)==1)
        callfemm(['mi_makeABC(' , num(n) , ')' ]);
else
        callfemm('mi_makeABC()');
end
endfunction

function hi_makeABC(n,R,x,y,bc)
if (argn(2)==5)
	callfemm(['hi_makeABC(' , numc(n) , numc(R), numc(x), numc(y), num(bc), ')' ]);
elseif (argn(2)==4)
        callfemm(['hi_makeABC(' , numc(n) , numc(R), numc(x), num(y) , ')' ]);
elseif (argn(2)==3)
        callfemm(['hi_makeABC(' , numc(n) , numc(R), num(x) , ')' ]);
elseif (argn(2)==2)
        callfemm(['hi_makeABC(' , numc(n) , num(R), ')' ]);
elseif (argn(2)==1)
        callfemm(['hi_makeABC(' , num(n) , ')' ]);
else
        callfemm('hi_makeABC()');
end
endfunction

function ei_makeABC(n,R,x,y,bc)
if (argn(2)==5)
	callfemm(['ei_makeABC(' , numc(n) , numc(R), numc(x), numc(y), num(bc), ')' ]);
elseif (argn(2)==4)
        callfemm(['ei_makeABC(' , numc(n) , numc(R), numc(x), num(y) , ')' ]);
elseif (argn(2)==3)
        callfemm(['ei_makeABC(' , numc(n) , numc(R), num(x) , ')' ]);
elseif (argn(2)==2)
        callfemm(['ei_makeABC(' , numc(n) , num(R), ')' ]);
elseif (argn(2)==1)
        callfemm(['ei_makeABC(' , num(n) , ')' ]);
else
        callfemm('ei_makeABC()');
end
endfunction

function ci_makeABC(n,R,x,y,bc)
if (argn(2)==5)
	callfemm(['ci_makeABC(' , numc(n) , numc(R), numc(x), numc(y), num(bc), ')' ]);
elseif (argn(2)==4)
        callfemm(['ci_makeABC(' , numc(n) , numc(R), numc(x), num(y) , ')' ]);
elseif (argn(2)==3)
        callfemm(['ci_makeABC(' , numc(n) , numc(R), num(x) , ')' ]);
elseif (argn(2)==2)
        callfemm(['ci_makeABC(' , numc(n) , num(R), ')' ]);
elseif (argn(2)==1)
        callfemm(['ci_makeABC(' , num(n) , ')' ]);
else
        callfemm('ci_makeABC()');
end
endfunction

function hideconsole()
	callfemm('hideconsole()');
endfunction

function showconsole()
	callfemm('showconsole()');
endfunction

function messagebox(msg)
	callfemm(['messagebox(' , quote(msg) , ')' ]);
endfunction

function smartmesh(n)
	callfemm(['smartmesh(' , num(n) , ')' ]);
endfunction

function mi_smartmesh(n)
	callfemm(['mi_smartmesh(' , num(n) , ')' ]);
endfunction

function ei_smartmesh(n)
	callfemm(['ei_smartmesh(' , num(n) , ')' ]);
endfunction

function hi_smartmesh(n)
	callfemm(['hi_smartmesh(' , num(n) , ')' ]);
endfunction

function ci_smartmesh(n)
	callfemm(['ci_smartmesh(' , num(n) , ')' ]);
endfunction

function mi_setprevious(fn,pt)
if (argn(2)==1)
	callfemm(['mi_setprevious(' , quote(fn) , ')' ]);
elseif (argn(2)==2)
	callfemm(['mi_setprevious(' , quotec(fn) , num(pt) , ')' ]);
end
endfunction

function z=mo_getgapb(bdryname,angle)
	z=callfemm(['mo_getgapb(' , quotec(bdryname) , num(angle) , ')']);
endfunction

function z=mo_getgapa(bdryname,angle)
	z=callfemm(['mo_getgapa(' , quotec(bdryname) , num(angle) , ')'])
endfunction

function z=mo_gapintegral(bdryname,inttype)
	z=callfemm(['mo_gapintegral(' , quotec(bdryname) , num(inttype) , ')'])
endfunction

function z=mo_getgapharmonics(bdryname,n)
	if (argn(2)==1)
		z=callfemm(['mo_getgapharmonics(' , quote(bdryname) , ')'])
	else
		z=callfemm(['mo_getgapharmonics(' , quotec(bdryname) , num(n) , ')'])
	end
endfunction

function mi_setcomment(c)
	callfemm(['mi_setcomment(' , quote(c), ')']);
endfunction

function ei_setcomment(c)
	callfemm(['ei_setcomment(' , quote(c), ')']);
endfunction

function hi_setcomment(c)
	callfemm(['hi_setcomment(' , quote(c), ')']);
endfunction

function ci_setcomment(c)
	callfemm(['ci_setcomment(' , quote(c), ')']);
endfunction

// --- Preprocessor: getboundingbox, getprobleminfo, gettitle, gridsnap ---

function z=mi_getboundingbox()
z=callfemm('mi_getboundingbox()');
endfunction

function z=ei_getboundingbox()
z=callfemm('ei_getboundingbox()');
endfunction

function z=hi_getboundingbox()
z=callfemm('hi_getboundingbox()');
endfunction

function z=ci_getboundingbox()
z=callfemm('ci_getboundingbox()');
endfunction

function z=mi_getprobleminfo()
z=callfemm('mi_getprobleminfo()');
endfunction

function z=ei_getprobleminfo()
z=callfemm('ei_getprobleminfo()');
endfunction

function z=hi_getprobleminfo()
z=callfemm('hi_getprobleminfo()');
endfunction

function z=ci_getprobleminfo()
z=callfemm('ci_getprobleminfo()');
endfunction

function z=mi_gettitle()
z=callfemm_text('mi_gettitle()');
endfunction

function z=ei_gettitle()
z=callfemm_text('ei_gettitle()');
endfunction

function z=hi_gettitle()
z=callfemm_text('hi_gettitle()');
endfunction

function z=ci_gettitle()
z=callfemm_text('ci_gettitle()');
endfunction

// Was dispatching to mi_snapgridon/off, which are BINDING wrapper names,
// not engine commands -- the engine has only mi_gridsnap, so this always
// failed with "name 'mi_snapgridon' isn't defined". Now sends the
// documented mi_gridsnap("on"/"off") directly.
function mi_gridsnap(flag)
callfemm(['mi_gridsnap(' , quote(flag) , ')' ]);
endfunction

// Was dispatching to ei_snapgridon/off, which are BINDING wrapper names,
// not engine commands -- the engine has only ei_gridsnap, so this always
// failed with "name 'ei_snapgridon' isn't defined". Now sends the
// documented ei_gridsnap("on"/"off") directly.
function ei_gridsnap(flag)
callfemm(['ei_gridsnap(' , quote(flag) , ')' ]);
endfunction

// Was dispatching to hi_snapgridon/off, which are BINDING wrapper names,
// not engine commands -- the engine has only hi_gridsnap, so this always
// failed with "name 'hi_snapgridon' isn't defined". Now sends the
// documented hi_gridsnap("on"/"off") directly.
function hi_gridsnap(flag)
callfemm(['hi_gridsnap(' , quote(flag) , ')' ]);
endfunction

// Was dispatching to ci_snapgridon/off, which are BINDING wrapper names,
// not engine commands -- the engine has only ci_gridsnap, so this always
// failed with "name 'ci_snapgridon' isn't defined". Now sends the
// documented ci_gridsnap("on"/"off") directly.
function ci_gridsnap(flag)
callfemm(['ci_gridsnap(' , quote(flag) , ')' ]);
endfunction

// --- Bulk data retrieval (magnetics postprocessor) ---

function z=mo_getallelements()
    raw = callfemm('mo_getallelements()');
    z = matrix(raw, 7, -1)';
endfunction

function z=mo_getallnodes()
    raw = callfemm('mo_getallnodes()');
    z = matrix(raw, 2, -1)';
endfunction

function z=mo_getallb()
    raw = callfemm('mo_getallb()');
    z = matrix(raw, 2, -1)';
endfunction

function z=mo_getalla()
    raw = callfemm('mo_getalla()');
    z = raw(:);
endfunction

function z=eo_getallelements()
    raw = callfemm('eo_getallelements()');
    z = matrix(raw, 7, -1)';
endfunction

function z=eo_getallnodes()
    raw = callfemm('eo_getallnodes()');
    z = matrix(raw, 2, -1)';
endfunction

function z=eo_getalld()
    raw = callfemm('eo_getalld()');
    z = matrix(raw, 2, -1)';
endfunction

function z=eo_getallv()
    raw = callfemm('eo_getallv()');
    z = raw(:);
endfunction

function z=ho_getallnodes()
    raw = callfemm('ho_getallnodes()');
    z = matrix(raw, 2, -1)';
endfunction

function z=ho_getallelements()
    raw = callfemm('ho_getallelements()');
    z = matrix(raw, 7, -1)';
endfunction

function z=ho_getallf()
    raw = callfemm('ho_getallf()');
    z = matrix(raw, 2, -1)';
endfunction

function z=ho_getallt()
    raw = callfemm('ho_getallt()');
    z = raw(:);
endfunction

function z=co_getallnodes()
    raw = callfemm('co_getallnodes()');
    z = matrix(raw, 2, -1)';
endfunction

function z=co_getallelements()
    raw = callfemm('co_getallelements()');
    z = matrix(raw, 7, -1)';
endfunction

function z=co_getallj()
    raw = callfemm('co_getallj()');
    z = matrix(raw, 2, -1)';
endfunction

function z=co_getallv()
    raw = callfemm('co_getallv()');
    z = raw(:);
endfunction

function z=mo_getallgapb(agename, npts)
    if argn(2) < 2 then
        raw = callfemm(['mo_getallgapb(' , quote(agename) , ')']);
    else
        raw = callfemm(['mo_getallgapb(' , quotec(agename) , num(npts) , ')']);
    end
    z = matrix(raw, 2, -1)';
endfunction

function z=mo_getallgapa(agename, npts)
    if argn(2) < 2 then
        raw = callfemm(['mo_getallgapa(' , quote(agename) , ')']);
    else
        raw = callfemm(['mo_getallgapa(' , quotec(agename) , num(npts) , ')']);
    end
    z = raw(:);
endfunction

function z=mo_getallgapharmonics(agename)
    raw = callfemm(['mo_getallgapharmonics(' , quote(agename) , ')']);
    z = matrix(raw, 6, -1)';
endfunction

// --- Postprocessor: gettitle ---

function z=mo_gettitle()
z=callfemm_text('mo_gettitle()');
endfunction

function z=eo_gettitle()
z=callfemm_text('eo_gettitle()');
endfunction

function z=ho_gettitle()
z=callfemm_text('ho_gettitle()');
endfunction

function z=co_gettitle()
z=callfemm_text('co_gettitle()');
endfunction

