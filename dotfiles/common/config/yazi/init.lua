-- ~/.config/yazi/init.lua (Linux/macOS)
-- %AppData%\yazi\config\init.lua (Windows)
require("fs-usage"):setup()
require("full-border"):setup()
-- Bunny plugin: quick hops to common directories
require("bunny"):setup({
  hops = {
    { key = "/",          path = "/",              desc = "Root"         },
    { key = "t",          path = "/tmp",           desc = "Temporary"    },
    { key = "n",          path = "/nix/store",     desc = "Nix store"    },
    { key = "~",          path = "~",              desc = "Home"         },
    { key = "m",          path = "~/Music",        desc = "Music"        },
    { key = "d",          path = "~/Desktop",      desc = "Desktop"      },
    { key = "D",          path = "~/Documents",    desc = "Documents"    },
    { key = "c",          path = "~/.config",      desc = "Config files" },
    { key = { "l", "s" }, path = "~/.local/share", desc = "Local share"  },
    { key = { "l", "b" }, path = "~/.local/bin",   desc = "Local bin"    },
    { key = { "l", "t" }, path = "~/.local/state", desc = "Local state"  },
  },
  desc_strategy = "path",   -- Use "path" or "filename" if desc missing
  ephemeral     = true,     -- Ephemeral hops (default: true)
  tabs          = true,     -- Enable tab hops (default: true)
  notify        = false,    -- Notify after hopping (default: false)
  fuzzy_cmd     = "fzf",    -- Fuzzy search command (default: "fzf")
})

-- What-size plugin: calculate folder/file sizes
require("what-size"):setup({
  show_in_preview = true,   -- Display size in preview panel
  human_readable  = true,   -- Use human-readable units (KB, MB, GB)
  max_depth       = 1,      -- Limit recursion depth for folder size
})

-- Dual-pane plugin: enable two-pane navigation
require("dual-pane"):setup({
  enabled = false,
})

-- Augment-command plugin: smarter file operations
require("augment-command"):setup({
  prompt                          = true,
  default_item_group_for_prompt   = "selected",
  smart_enter                     = true,
  smart_paste                     = true,
  confirm_on_quit                 = true,
  enter_archives                  = true,
  recursively_extract_archives    = true,
  smooth_scrolling                = true,
  scroll_delay                    = 0.02,
  create_item_delay               = 0.25,
  wraparound_file_navigation      = true,
})

-- Mime-ext plugin: extend MIME type detection
require("mime-ext"):setup({
  -- Match by filename (lowercase)
  with_files = {
    ["makefile"]        = "text/makefile",
    ["dockerfile"]      = "text/dockerfile",
    ["vagrantfile"]     = "text/vagrant",
    ["cmakelists.txt"]  = "text/cmake",
    ["package.json"]    = "application/json",
    ["yarn.lock"]       = "text/yaml",
    ["pnpm-lock.yaml"]  = "text/yaml",
    ["requirements.txt"]= "text/plain",
    ["readme.md"]       = "text/markdown",
    ["license"]         = "text/plain",
    ["cargo.toml"]      = "text/toml",
    ["cargo.lock"]      = "text/toml",
    ["gemfile"]         = "text/ruby",
    ["gemfile.lock"]    = "text/ruby",
    ["composer.json"]   = "application/json",
    ["composer.lock"]   = "application/json",
    ["go.mod"]          = "text/plain",
    ["go.sum"]          = "text/plain",
    ["build.gradle"]    = "text/x-java",
    ["settings.gradle"] = "text/x-java",
    ["pom.xml"]         = "application/xml",
    ["pubspec.yaml"]    = "text/yaml",
    ["mix.exs"]         = "text/elixir",
    ["rebar.config"]    = "text/erlang",
    [".gitignore"]      = "text/plain",
    [".gitattributes"]  = "text/plain",
    [".editorconfig"]   = "text/plain",
    [".npmrc"]          = "text/plain",
    [".bashrc"]         = "application/x-sh",
    [".zshrc"]          = "application/x-sh",
    [".profile"]        = "application/x-sh",
  },

  -- Match by extension (lowercase)
  with_exts = {
    -- Code
    c   = "text/x-c",
    h   = "text/x-c",
    cpp = "text/x-c++",
    hpp = "text/x-c++",
    cs  = "text/x-csharp",
    java= "text/x-java",
    py  = "text/x-python",
    rb  = "text/x-ruby",
    go  = "text/x-go",
    rs  = "text/x-rust",
    js  = "application/javascript",
    ts  = "application/typescript",
    jsx = "application/javascript",
    tsx = "application/typescript",
    php = "application/x-php",
    lua = "text/x-lua",
    sh  = "application/x-sh",
    bash= "application/x-sh",
    zsh = "application/x-sh",
    fish= "application/x-sh",
    pl  = "text/x-perl",
    r   = "text/x-r",
    swift= "text/x-swift",
    kt  = "text/x-kotlin",
    dart= "text/x-dart",

    -- Config / Data
    json= "application/json",
    yaml= "text/yaml",
    yml = "text/yaml",
    toml= "text/toml",
    ini = "text/plain",
    cfg = "text/plain",
    conf= "text/plain",
    env = "text/plain",
    xml = "application/xml",
    html= "text/html",
    htm = "text/html",
    css = "text/css",
    scss= "text/x-scss",
    less= "text/x-less",

    -- Docs
    md   = "text/markdown",
    rst  = "text/x-rst",
    tex  = "text/x-tex",
    txt  = "text/plain",
    log  = "text/plain",
    csv  = "text/csv",
    tsv  = "text/tab-separated-values",
    pdf  = "application/pdf",
    doc  = "application/msword",
    docx = "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    xls  = "application/vnd.ms-excel",
    xlsx = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ppt  = "application/vnd.ms-powerpoint",
    pptx = "application/vnd.openxmlformats-officedocument.presentationml.presentation",

    -- Archives
    zip  = "application/zip",
    tar  = "application/x-tar",
    gz   = "application/gzip",
    bz2  = "application/x-bzip2",
    xz   = "application/x-xz",
    ["7z"]= "application/x-7z-compressed",
    rar  = "application/x-rar",
    zst  = "application/zstd",

    -- Images
    png  = "image/png",
    jpg  = "image/jpeg",
    jpeg = "image/jpeg",
    gif  = "image/gif",
    bmp  = "image/bmp",
    svg  = "image/svg+xml",
    webp = "image/webp",
    ico  = "image/x-icon",

    -- Audio
    mp3  = "audio/mpeg",
    wav  = "audio/wav",
    flac = "audio/flac",
    ogg  = "audio/ogg",
    m4a  = "audio/mp4",
    opus = "audio/opus",

    -- Video
    mp4  = "video/mp4",
    mkv  = "video/x-matroska",
    avi  = "video/x-msvideo",
    mov  = "video/quicktime",
    webm = "video/webm",
    flv  = "video/x-flv",
    mpeg = "video/mpeg",
  },

  -- Fallback to Yazi's preset mime plugin (file(1)) if not matched
  fallback_file1 = true,
})
