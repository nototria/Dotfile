function fish_user_key_bindings
    if type -q fzf
        fzf --fish 2>/dev/null | source
        if test $pipestatus[1] -ne 0; and test -r "$HOME/.fzf/shell/key-bindings.fish"
            source "$HOME/.fzf/shell/key-bindings.fish"
            fzf_key_bindings
        end
    end

    # Match the same control characters in a direct terminal, SSH and tmux.
    bind \ca beginning-of-line
    bind \ce end-of-line
    bind \eb backward-word
    bind \ef forward-word
    bind \e\x7f backward-kill-word
end
