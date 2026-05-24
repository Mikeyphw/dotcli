-- ~/.config/yazi/init.lua
require("augment-command"):setup({
  prompt = true,
  default_item_group_for_prompt = "selected",
  smart_enter = true,
  smart_paste = true,
  smart_tab_create = true,
  smart_tab_switch = true,
  confirm_on_quit = true,
  enter_archives = true,
  recursively_extract_archives = true,
  smooth_scrolling = true,
  scroll_delay = 0.02,
  create_item_delay = 0.20,
  wraparound_file_navigation = true,
})

require("custom-shell"):setup({
  history_path = "default",
  save_history = true,
})

require("recycle-bin"):setup()
require("full-border"):setup()
require("linemode-plus"):setup({
  mode = "custom",
  default_mode = "size_mtime",
})
