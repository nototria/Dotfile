function copy --description 'Copy standard input to the local clipboard, including over SSH'
    if isatty stdin
        echo 'Usage: command | copy' >&2
        return 2
    end
    if not set -q SSH_CONNECTION; and type -q pbcopy
        command pbcopy
    else if isatty stdout
        # OSC 52 travels back over the existing terminal connection.
        command base64 | string join '' | read -l data
        or return 1
        printf '\e]52;c;%s\a' "$data"
    else
        echo 'copy needs a terminal for OSC 52' >&2
        return 1
    end
end
