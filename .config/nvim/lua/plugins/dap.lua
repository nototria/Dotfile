return {
    "mfussenegger/nvim-dap",
    keys = {
        { "<leader>db", function() require("dap").toggle_breakpoint() end, desc = "Toggle breakpoint" },
        { "<leader>dc", function() require("dap").continue() end, desc = "Start or continue debugging" },
        { "<leader>do", function() require("dap").step_over() end, desc = "Step over" },
        { "<leader>di", function() require("dap").step_into() end, desc = "Step into" },
        {
            "<leader>dr",
            function()
                require("dap").repl.toggle()
                for _, win in ipairs(vim.api.nvim_tabpage_list_wins(0)) do
                    local buf = vim.api.nvim_win_get_buf(win)
                    if vim.bo[buf].filetype == "dap-repl" then
                        vim.api.nvim_set_current_win(win)
                        vim.cmd("startinsert!")
                        return
                    end
                end
            end,
            desc = "Toggle debug REPL",
        },
        { "<leader>dv", desc = "Toggle debug variables" },
        { "<leader>dq", function() require("dap").terminate() end, desc = "End debug session" },
    },
    config = function()
        local dap = require("dap")
        local widgets = require("dap.ui.widgets")
        local variables = widgets.sidebar(widgets.scopes)
        vim.keymap.set("n", "<leader>dv", variables.toggle, { desc = "Toggle debug variables" })
        local adapter = vim.fn.exepath("lldb-dap")
        if adapter == "" and vim.fn.has("mac") == 1 then
            adapter = vim.trim(vim.fn.system({ "xcrun", "--find", "lldb-dap" }))
        end
        if vim.fn.executable(adapter) == 1 then
            dap.adapters.lldb = {
                type = "executable",
                command = adapter,
                options = { initialize_timeout_sec = 15 },
            }
        end

        dap.configurations.cpp = {
            {
                name = "Build and debug current C++ file",
                type = "lldb",
                request = "launch",
                cwd = "${fileDirname}",
                program = function()
                    if not dap.adapters.lldb or vim.fn.executable("clang++") == 0 then
                        vim.notify("C++ debugging requires clang++ and lldb-dap", vim.log.levels.ERROR)
                        return dap.ABORT
                    end
                    vim.cmd.update()
                    local source = vim.api.nvim_buf_get_name(0)
                    local executable = vim.fn.tempname()
                    local args = { "clang++", "-std=c++20" }
                    local cwd = vim.fs.root(source, "compile_flags.txt")
                    if cwd then
                        vim.list_extend(args, vim.fn.readfile(cwd .. "/compile_flags.txt"))
                    end
                    vim.list_extend(args, { "-g", "-O0", source, "-o", executable })
                    local result = vim.system(args, { text = true, cwd = cwd }):wait()
                    if result.code ~= 0 then
                        vim.notify(result.stderr, vim.log.levels.ERROR)
                        return dap.ABORT
                    end
                    return executable
                end,
            },
        }
    end,
}
