require("full-border"):setup()
require("mime-ext"):setup {
    -- Expand the existing filename database (lowercase)
    with_files = {
        makefile = "text/makefile",
        Dockerfile = "text/x-dockerfile",
        README = "text/markdown",
        LICENSE = "text/plain",
    },

    -- Expand the existing extension database (lowercase)
    with_exts = {
        mk = "text/makefile",
        docker = "text/x-dockerfile",
        md = "text/markdown",
        txt = "text/plain",
        json = "application/json",
        yaml = "text/x-yaml",
        yml = "text/x-yaml",
        xml = "application/xml",
        css = "text/css",
        js = "application/javascript",
        html = "text/html",
        csv = "text/csv",
        pdf = "application/pdf",
        zip = "application/zip",
        tar = "application/x-tar",
        gz = "application/gzip",
        bz2 = "application/x-bzip2",
        xz = "application/x-xz",
        lz = "application/x-lz",
        lzma = "application/x-lzma",
        lz4 = "application/x-lz4",
        jpg = "image/jpeg",
        jpeg = "image/jpeg",
        png = "image/png",
        gif = "image/gif",
        svg = "image/svg+xml",
        webp = "image/webp",
        tiff = "image/tiff",
        bmp = "image/bmp",
        ico = "image/x-icon",
        mp4 = "video/mp4",
        avi = "video/x-msvideo",
        mkv = "video/x-matroska",
        mov = "video/quicktime",
        wmv = "video/x-ms-wmv",
        flv = "video/x-flv",
        mp3 = "audio/mpeg",
        wav = "audio/wav",
        flac = "audio/flac",
        ogg = "audio/ogg",
        m4a = "audio/mp4",
        aac = "audio/aac",
        opus = "audio/opus",
        txt = "text/plain",
        rtf = "application/rtf",
        doc = "application/msword",
        docx = "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        xls = "application/vnd.ms-excel",
        xlsx = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        ppt = "application/vnd.ms-powerpoint",
        pptx = "application/vnd.openxmlformats-officedocument.presentationml.presentation",
        iso = "application/x-iso9660-image",
        jar = "application/java-archive",
        class = "application/java",
        sh = "application/x-sh",
        exe = "application/x-msdownload",
        bin = "application/octet-stream",
        psd = "image/vnd.adobe.photoshop",
        ai = "application/postscript",
        eps = "application/postscript",
        ps = "application/postscript",
        xcf = "image/x-xcf",
        dxf = "image/vnd.dxf",
        svgz = "image/svg+xml",
        ["7z"] = "application/x-7z-compressed",  -- Corrected line
        msi = "application/x-msdownload",
        plist = "application/x-plist",
        sql = "application/sql",
        mdx = "application/vnd.metadata-exchange",
        msg = "application/vnd.ms-outlook",
        xps = "application/vnd.ms-xpsdocument",
        odt = "application/vnd.oasis.opendocument.text",
        ods = "application/vnd.oasis.opendocument.spreadsheet",
        odp = "application/vnd.oasis.opendocument.presentation",
        odg = "application/vnd.oasis.opendocument.graphics",
        odc = "application/vnd.oasis.opendocument.chart",
        odf = "application/vnd.oasis.opendocument.formula",
        odm = "application/vnd.oasis.opendocument.text-master",
    },

    -- If the mime-type is not in both filename and extension databases,
    -- then fallback to Yazi's preset `mime` plugin, which uses `file(1)`
    fallback_file1 = false,
}
require("gvfs"):setup({
  -- (Optional) Allowed keys to select device.
  which_keys = "1234567890qwertyuiopasdfghjklzxcvbnm-=[]\\;',./!@#$%^&*()_+{}|:\"<>?",

  -- (Optional) Save file.
  -- Default: ~/.config/yazi/gvfs.private
  save_path = os.getenv("HOME") .. "/.config/yazi/gvfs.private",

  -- (Optional) input position. Default: { "top-center", y = 3, w = 60 },
  -- Position, which is a table:
  -- 	`1`: Origin position, available values: "top-left", "top-center", "top-right",
  -- 	     "bottom-left", "bottom-center", "bottom-right", "center", and "hovered".
  --         "hovered" is the position of hovered file/folder
  -- 	`x`: X offset from the origin position.
  -- 	`y`: Y offset from the origin position.
  -- 	`w`: Width of the input.
  -- 	`h`: Height of the input.
  input_position = { "center", y = 0, w = 60 },

  -- (Optional) Select where to save passwords. Default: nil
  -- Available options: "keyring", "pass", or nil
  password_vault = "keyring",

  -- (Optional) Only need if you set password_vault = "pass"
  -- Read the guide at SECURE_SAVED_PASSWORD.md to get your key_grip
  key_grip = "BBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBB",

  -- (Optional) save password automatically after mounting. Default: false
  save_password_autoconfirm = true,
  -- (Optional) mountpoint of gvfs. Default: /run/user/USER_ID/gvfs
  -- On some system it could be ~/.gvfs
  -- You can't choose this path, it will be created automatically, Only changed if you know where gvfs mountpoint is.
  -- root_mountpoint = (os.getenv("XDG_RUNTIME_DIR") or ("/run/user/" .. ya.uid())) .. "/gvfs"
})
