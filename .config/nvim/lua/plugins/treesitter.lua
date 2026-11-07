local parsers = { "c", "cpp", "lua", "markdown", "markdown_inline", "python", "vim", "vimdoc" }
local filetypes = { "c", "cpp", "lua", "markdown", "python", "vim", "vimdoc" }

return {
  {
    "nvim-treesitter/nvim-treesitter",
    branch = "main",
    -- Upstream now requires 0.12; keep the last 0.11-compatible revision.
    commit = vim.fn.has("nvim-0.12") == 0 and "f873ec2955098fc4b7c3abfe891bdd49fa7947e2" or nil,
    lazy = false,
    build = ":TSUpdate",
    config = function()
      require("nvim-treesitter").install(parsers)
      vim.api.nvim_create_autocmd("FileType", {
        pattern = filetypes,
        callback = function()
          vim.treesitter.start()
          vim.bo.indentexpr = "v:lua.require'nvim-treesitter'.indentexpr()"
        end,
      })
    end,
  },
}
