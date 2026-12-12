% SPDX-License-Identifier: MIT
% Copyright (C) 2026 David Meeker and contributors
% openfemm.m -- Open connection to femm-qt via TCP
% Development version using TCP IPC instead of ActiveX/file-link.
%
% Usage:
%   openfemm()           -- launch GUI on default port (48015)
%   openfemm(0)          -- same as openfemm()
%   openfemm(1)          -- launch headless on default port
%   openfemm(2)          -- launch headless where the solver's progress and
%                           messages can be seen: on Windows in a console
%                           window of its own, started minimized (main_restore
%                           shows it); elsewhere on the terminal MATLAB or
%                           Octave was started from (none: not seen)
%   openfemm(0, 48016)   -- launch GUI on port 48016
%   openfemm(1, 48016)   -- launch headless on port 48016
%
% For multi-instance, use femmselect(port) to switch between instances.

function openfemm(varargin)
    global femmSockets femmActivePort

    if isempty(femmSockets)
        femmSockets = struct();
    end

    % openfemm uses Java sockets and ProcessBuilder to talk to femm-qt.
    % Both MATLAB and Octave can do this via Java interop, but Java must
    % be available. If not, give the user runtime-specific guidance.
    isOctave = (exist('OCTAVE_VERSION', 'builtin') ~= 0);
    if usejava('jvm') == 0
        if isOctave
            error(sprintf(['openfemm requires Java support in Octave.\n' ...
                'Install a JRE or JDK (e.g. https://adoptium.net) and set\n' ...
                'the JAVA_HOME environment variable to point at it. You\n' ...
                'may also need to install and load the Octave java package:\n' ...
                '  pkg install -forge java\n' ...
                '  pkg load java']));
        else
            error('openfemm requires Java. Restart MATLAB without the -nojvm option.');
        end
    end

    host = '127.0.0.1';

    headless = 0;
    port = 48015;
    if nargin >= 1
        headless = varargin{1};
    end
    if nargin >= 2
        port = varargin{2};
    end

    verbose = (headless == 2);
    if headless
        % On Windows spawn the windowless build (femm_headlessw) so no console
        % window flashes; the console femm_headless is for terminal/batch use.
        % (openfemm(2) asks femm_headlessw for a console window: --console.)
        % Other platforms have only femm_headless.
        if ispc
            exename = 'femm_headlessw';
        else
            exename = 'femm_headless';
        end
    else
        exename = 'femm_gui';
    end

    portkey = ['p' num2str(port)];

    % If we already have an active connection on this port, just reuse it
    if ~isempty(femmSockets) && isfield(femmSockets, portkey)
        femmActivePort = port;
        return
    end

    % Try to connect to an already-running instance. KEEP the socket on
    % success — DO NOT probe-and-close, because femm-qt's IPC server now
    % terminates the process on client disconnect (commit 0d1ddd2 in
    % tcp_server.cpp: closeClient -> exit(0)). The previous probe-and-close
    % pattern would kill the existing femm-qt instead of detecting it.
    %
    % javaObject(...) is used for instantiation instead of MATLAB's
    % java.X.Y(...) dot syntax because Octave's java package only
    % supports the function form. javaObject(...) works in both runtimes,
    % so the same code path serves both. Method calls (jsock.connect,
    % jsock.setTcpNoDelay, etc.) use identical syntax in both, no change
    % needed there.
    jsock = [];
    try
        jsock = javaObject('java.net.Socket');
        jsock.connect(javaObject('java.net.InetSocketAddress', host, port), 100);
    catch
        jsock = [];
    end

    if isempty(jsock)
        % Search FEMM_DIR, then locations relative to this script. In each
        % directory, try every platform's executable form; the first one that
        % exists wins, so we don't need to branch on the OS. The third form is
        % the macOS application bundle: the GUI builds as <exename>.app, a
        % directory whose actual executable is at Contents/MacOS/<exename>.
        % That path only exists on macOS, so it is harmlessly skipped elsewhere.
        searchdirs = {};
        femmdir = getenv('FEMM_DIR');
        if ~isempty(femmdir)
            searchdirs{end+1} = femmdir;
        end
        thisdir = fileparts(mfilename('fullpath'));
        searchdirs{end+1} = fullfile(thisdir, '..', 'build', 'bin');
        searchdirs{end+1} = thisdir;
        % Last resort: every directory on PATH. An install puts femm_gui
        % and femm_headless there -- symlinks in ~/.local/bin on Unix,
        % {app}\bin on Windows -- so this is what lets the bindings work
        % with no FEMM_DIR set at all. It goes LAST so an explicit
        % FEMM_DIR, or a source tree being worked in, still wins.
        pathdirs = strsplit(getenv('PATH'), pathsep);
        for i = 1:numel(pathdirs)
            if ~isempty(pathdirs{i})
                searchdirs{end+1} = pathdirs{i};
            end
        end
        % macOS keeps programs in /Applications, not on PATH, so the PATH
        % search above cannot find an installed bundle -- and the bundle
        % is where a Mac user puts FEMM. These two directories are that
        % platform's equivalent of a PATH entry; the
        % femm_gui.app/Contents/MacOS/ form tried in every search
        % directory is what reaches inside. Added unconditionally rather
        % than behind an is-this-a-Mac test: on Windows and Linux they
        % simply do not exist, so the check costs two failed lookups, and
        % five languages means five chances to get five different platform
        % tests wrong.
        searchdirs{end+1} = '/Applications';
        if ~isempty(getenv('HOME'))
            searchdirs{end+1} = fullfile(getenv('HOME'), 'Applications');
        end

        candidates = {};
        for i = 1:numel(searchdirs)
            d = searchdirs{i};
            candidates{end+1} = fullfile(d, [exename '.exe']);                       % Windows
            candidates{end+1} = fullfile(d, 'femm_gui.app', 'Contents', 'MacOS', exename);  % macOS: inside the bundle
            candidates{end+1} = fullfile(d, exename);                                % Linux / macOS CLI
            candidates{end+1} = fullfile(d, [exename '.app'], 'Contents', 'MacOS', exename);  % macOS .app
        end

        exe = '';
        for k = 1:length(candidates)
            if exist(candidates{k}, 'file')
                exe = candidates{k};
                break
            end
        end
        if isempty(exe)
            error(['Cannot find ' exename ' executable. ' ...
                   'Set the FEMM_DIR environment variable to the directory containing it.']);
        end

        if ispc
            % ProcessBuilder with redirectOutput to NUL — no shell, no
            % console window flash. Works in both MATLAB and Octave
            % (with a modern JDK; Octave 11.1.0 + MATLAB's Java 8 JRE
            % segfaults on pb.start(), but Adoptium Temurin 25+ works).
            pb = javaObject('java.lang.ProcessBuilder', ...
                {strrep(exe,'/','\'), '--port', num2str(port)});
            pb.directory(javaObject('java.io.File', fileparts(exe)));
            % Clear QT_PLUGIN_PATH so femm_gui uses its own Qt plugins,
            % not Octave's (which may be an incompatible Qt version).
            env = pb.environment();
            env.remove('QT_PLUGIN_PATH');
            nul = javaObject('java.io.File', 'NUL');
            pb.redirectOutput(nul);
            pb.redirectError(nul);
            if verbose
                % openfemm(2): femm_headlessw starts the console build in a
                % console window of its own, minimized, and exits;
                % main_restore shows the window.
                pb.command({strrep(exe,'/','\'), '--console', '--verbose', ...
                    '--port', num2str(port)});
            end
            pb.start();
        else
            % MATLAB on Linux starts with its own library directories at the
            % front of LD_LIBRARY_PATH, among them its private Qt; femm-qt
            % built against the system's Qt then loads MATLAB's and dies
            % before main() (a report with a fix, dcm3c/femm-qt#1). Launch
            % with MATLAB's entries taken out and the user's own kept.
            % (macOS needs nothing: /bin/sh drops DYLD_* under SIP, and a
            % signed bundle ignores them. Octave does not set the variable.)
            ldOld = getenv('LD_LIBRARY_PATH');
            ldNew = ldOld;
            if ~ismac && ~exist('OCTAVE_VERSION', 'builtin') && ~isempty(ldOld)
                ldNew = ld_path_without(ldOld, matlabroot);
                setenv('LD_LIBRARY_PATH', ldNew);
            end
            % Quote the path: a macOS bundle's inner binary can sit under a
            % directory with spaces (e.g. /Users/me/My FEMM/...). The engine's
            % stdout goes to /dev/null, as in the other bindings, so its own
            % IPC lines do not land in the host's terminal; with openfemm(2)
            % its stderr stays on that terminal, for the solver's report.
            try
                if verbose
                    system(['"' exe '" --port ' num2str(port) ' --verbose </dev/null >/dev/null &']);
                else
                    system(['"' exe '" --port ' num2str(port) ' </dev/null >/dev/null 2>&1 &']);
                end
            catch err
                setenv('LD_LIBRARY_PATH', ldOld);
                rethrow(err);
            end
            if ~strcmp(ldNew, ldOld)
                setenv('LD_LIBRARY_PATH', ldOld);
            end
        end

        % Wait for TCP server. Try-and-keep, same reason as the
        % already-running check above. The first successful connect IS
        % our long-lived connection — don't close it and reopen.
        for attempt = 1:200
            pause(0.025);
            try
                jsock = javaObject('java.net.Socket');
                jsock.connect(javaObject('java.net.InetSocketAddress', host, port), 100);
                break
            catch
                jsock = [];
                if attempt == 200
                    error('femm-qt launched but TCP connection failed');
                end
            end
        end
    end

    % jsock is now the live connection (to either an existing instance
    % or the one we just launched). Wrap streams and store it.
    jsock.setTcpNoDelay(true);
    conn.socket = jsock;
    conn.out = jsock.getOutputStream();
    % Decode responses as UTF-8 (the wire encoding), not the JVM default
    % charset (Cp1252 on many Windows JVMs) — otherwise a non-ASCII filename
    % returned by e.g. mi_gettitle / getcurrentdirectory would be mangled.
    conn.reader = javaObject('java.io.BufferedReader', ...
        javaObject('java.io.InputStreamReader', jsock.getInputStream(), 'UTF-8'));

    % Store this connection and make it active
    femmSockets.(portkey) = conn;
    femmActivePort = port;

    callfemm(['setcurrentdirectory(' quote(strrep(pwd, '\', '/')) ')']);

end

function out = ld_path_without(ld, root)
    % LD_LIBRARY_PATH with every entry at or under ROOT dropped, and empty
    % entries (which mean the current directory to the loader) dropped too.
    parts = strsplit(ld, ':');
    root = regexprep(root, '/+$', '');
    keep = {};
    for k = 1:numel(parts)
        p = parts{k};
        if isempty(p) || strcmp(regexprep(p, '/+$', ''), root) ...
                || strncmp(p, [root '/'], numel(root) + 1)
            continue
        end
        keep{end+1} = p; %#ok<AGROW>
    end
    out = strjoin(keep, ':');
end
