function fish_prompt
    set -l last_status $status
    set -l arrow green
    test $last_status -eq 0; or set arrow red
    set -l directory (string replace -r '^.*/([^/]+)$' '$1' -- (prompt_pwd))
    printf '%s➜  %s%s%s ' (set_color --bold $arrow) (set_color cyan) "$directory" (set_color normal)

    set -l branch (command git symbolic-ref --quiet --short HEAD 2>/dev/null; or command git rev-parse --short HEAD 2>/dev/null)
    if set -q branch[1]
        printf '%sgit:(%s%s%s)' (set_color --bold blue) (set_color red) "$branch" (set_color blue)
        if command git --no-optional-locks status --porcelain 2>/dev/null | read -l change
            printf ' %s✗' (set_color yellow)
        end
        printf '%s ' (set_color normal)
    end
end
