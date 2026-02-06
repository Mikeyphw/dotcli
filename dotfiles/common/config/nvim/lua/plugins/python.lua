return {
  {
    "neovim/nvim-lspconfig",
    opts = {
      servers = {
        pyright = {
          settings = {
            python = {
              pythonPath = "/usr/bin/python",
              analysis = {
                typeCheckingMode = "basic",
                autoSearchPaths = false,
                useLibraryCodeForTypes = true,
                diagnosticMode = "workspace",

                -- stop pyright from whining about Gtk, gi.repository, etc.
                reportMissingImports = "none",
                reportMissingModuleSource = "none",
              },

              -- disable venv detection (forces your interpreter)
              venvPath = "",
              venv = "",
            },
          },
        },
      },
    },
  },
}
