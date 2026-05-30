// Tasker JavaScriptlet
(function () {
  var SOURCE_VAR = "par1";
  var OUTPUT_PREFIX = "an_";

  function getTaskerVar(name) {
    try {
      return local(name) || "";
    } catch (error) {
      return "";
    }
  }

  function setTaskerVar(name, value) {
    setLocal(name, value == null ? "" : String(value));
  }

  function normalizeBoolText(value) {
    var text = String(value == null ? "" : value).trim().toLowerCase();
    return text === "true" || text === "1" || text === "yes" || text === "on";
  }

  var DEBUG_LINES = [];

  function debugEnabled() {
    return normalizeBoolText(getTaskerVar("an_debug_flash"));
  }

  function debugFileEnabled() {
    var value = String(getTaskerVar("an_debug_to_file") || "").trim().toLowerCase();

    if (!value) {
      return debugEnabled();
    }

    return normalizeBoolText(value);
  }

  function debugLogPath() {
    return getTaskerVar("an_debug_log_path") || "/sdcard/Download/an_notify_from_payload_debug.log";
  }

  function timestampText() {
    try {
      return new Date().toISOString();
    } catch (error) {
      return String(Date.now());
    }
  }

  function appendDebugFile(message) {
    var path;
    var text;
    var writer;

    if (!debugFileEnabled()) {
      return;
    }

    path = debugLogPath();
    text = timestampText() + " " + String(message).replace(/\r?\n/g, "\\n") + "\n";

    try {
      if (typeof writeFile === "function") {
        writeFile(path, text, true);
        return;
      }
    } catch (error) {
    }

    try {
      writer = new java.io.FileWriter(path, true);
      writer.write(text);
      writer.close();
    } catch (error) {
      try {
        setTaskerVar("an_debug_file_error", error.message || String(error));
      } catch (ignored) {
      }
    }
  }

  function debugFlash(message) {
    var text = String(message);

    if (debugEnabled()) {
      DEBUG_LINES.push(text);
    }

    appendDebugFile(text);
  }

  function flushDebugSummary() {
    var text;

    if (!debugEnabled() || DEBUG_LINES.length < 1) {
      return;
    }

    text = DEBUG_LINES.join("\n\n");

    if (text.length > 3500) {
      text = text.slice(0, 3500) + "\n…(" + text.length + " chars total; see log file)";
    }

    try {
      flash(text);
    } catch (error) {
    }
  }

  function previewText(value, maxLength) {
    var text = String(value || "");
    var limit = maxLength || 300;

    if (text.length <= limit) {
      return text;
    }

    return text.slice(0, limit) + "\n…(" + text.length + " chars total)";
  }

  var KNOWN_NOTIFICATION_VARS = [
    "an_notification_id",
    "an_use_html",
    "an_notification_title",
    "an_notification_title_expanded",
    "an_notification_text",
    "an_notification_text_expanded",
    "an_notification_subtext",
    "an_notification_ticker",
    "an_notification_icon",
    "an_notification_icon_when_expanded",
    "an_status_bar_icon_name",
    "an_status_bar_text_size",
    "an_notification_background_color",
    "an_notification_group_key",
    "an_notification_category_id",
    "an_notification_priority",
    "an_notification_persistent",
    "an_notification_timeout",
    "an_notification_number",
    "an_notification_content_info",
    "an_notification_extra_info",
    "an_command_on_create",
    "an_command_on_touch",
    "an_command_on_dismiss",
    "an_dismiss_on_touch",
    "an_notification_url",
    "an_notification_big_picture",
    "an_notification_show_share_button",
    "an_notification_progress_current",
    "an_notification_progress_max",
    "an_notification_progress_indeterminate",
    "an_button_1_command",
    "an_button_1_label",
    "an_button_1_icon_name",
    "an_button_2_command",
    "an_button_2_label",
    "an_button_2_icon_name",
    "an_button_3_command",
    "an_button_3_label",
    "an_button_3_icon_name",
    "an_button_4_command",
    "an_button_4_label",
    "an_button_4_icon_name",
    "an_button_5_command",
    "an_button_5_label",
    "an_button_5_icon_name"
  ];

  var ROUTE_VARS = [
    "an_route_big_picture_valid",
    "an_route_progress_valid",
    "an_route_progress_mode",
    "an_route_url_valid",
    "an_route_button_count",
    "an_route_variant",
    "an_route_action_variant",
    "an_button_1_valid",
    "an_button_2_valid",
    "an_button_3_valid",
    "an_button_4_valid",
    "an_button_5_valid"
  ];

  function clearVars(names) {
    var index;
    for (index = 0; index < names.length; index += 1) {
      setTaskerVar(names[index], "");
    }
  }

  function sanitizeName(name) {
    var cleanName = String(name || "")
      .trim()
      .replace(/^%+/, "")
      .toLowerCase()
      .replace(/[^a-z0-9_]/g, "_")
      .replace(/_+/g, "_")
      .replace(/^_+|_+$/g, "");

    if (!cleanName) {
      return "";
    }

    if (cleanName.indexOf(OUTPUT_PREFIX) === 0) {
      return cleanName;
    }

    return OUTPUT_PREFIX + cleanName;
  }

  function isSet(value) {
    return String(value == null ? "" : value).trim() !== "";
  }

  function setDefault(name, value) {
    if (!isSet(getTaskerVar(name))) {
      setTaskerVar(name, value);
    }
  }

  function makeRandomId(prefix) {
    return prefix + "_" + Date.now() + "_" + Math.floor(Math.random() * 1000000);
  }

  function applyDefaults() {
    setDefault("an_notification_persistent", "false");
    setDefault("an_notification_priority", "1");
    setDefault("an_notification_show_share_button", "false");
    setDefault(
      "an_status_bar_icon_name",
      "android.resource://net.dinglisch.android.taskerm/hd_action_about"
    );
    setDefault("an_notification_id", makeRandomId("an_notif"));
    setDefault("an_notification_group_key", makeRandomId("an_group"));
    setDefault("an_notification_category_id", "notification");
    setDefault("an_notification_timeout", "2147483647");
    setDefault("an_dismiss_on_touch", "false");
    setDefault("an_status_bar_text_size", "16");
    setDefault("an_notification_title", "Notification");
    setDefault("an_notification_text", "");
  }

  function normalizePictureAndUrl() {
    var pictureValid = isSet(getTaskerVar("an_notification_big_picture"));
    var urlValid = isSet(getTaskerVar("an_notification_url"));

    if (urlValid) {
      setTaskerVar("an_command_on_touch", "");
    }

    setTaskerVar("an_route_big_picture_valid", pictureValid ? "true" : "false");
    setTaskerVar("an_route_url_valid", urlValid ? "true" : "false");

    return {
      pictureValid: pictureValid,
      urlValid: urlValid
    };
  }

  function normalizeProgress() {
    var maxProgress = getTaskerVar("an_notification_progress_max");
    var currentProgress = getTaskerVar("an_notification_progress_current");
    var indeterminate = normalizeBoolText(getTaskerVar("an_notification_progress_indeterminate"));
    var hasMax = isSet(maxProgress);
    var hasCurrent = isSet(currentProgress);
    var mode = "none";

    if (hasMax && indeterminate) {
      mode = "progress_indeterminate";
      setTaskerVar("an_notification_progress_current", "");
    } else if (hasMax && hasCurrent) {
      mode = "progress";
      setTaskerVar("an_notification_progress_indeterminate", "false");
    } else {
      setTaskerVar("an_notification_progress_max", "");
      setTaskerVar("an_notification_progress_current", "");
      setTaskerVar("an_notification_progress_indeterminate", "false");
    }

    setTaskerVar("an_route_progress_valid", mode === "none" ? "false" : "true");
    setTaskerVar("an_route_progress_mode", mode);

    return mode;
  }

  function getButton(index) {
    return {
      command: getTaskerVar("an_button_" + index + "_command"),
      label: getTaskerVar("an_button_" + index + "_label"),
      icon: getTaskerVar("an_button_" + index + "_icon_name")
    };
  }

  function setButton(index, button) {
    setTaskerVar("an_button_" + index + "_command", button.command || "");
    setTaskerVar("an_button_" + index + "_label", button.label || "");
    setTaskerVar("an_button_" + index + "_icon_name", button.icon || "");
  }

  function clearButton(index) {
    setButton(index, { command: "", label: "", icon: "" });
  }

  function normalizeButtons() {
    var validButtons = [];
    var index;
    var button;
    var valid;

    for (index = 1; index <= 5; index += 1) {
      button = getButton(index);
      valid = isSet(button.command) && (isSet(button.label) || isSet(button.icon));

      if (valid) {
        validButtons.push(button);
      }
    }

    for (index = 1; index <= 5; index += 1) {
      if (index <= validButtons.length) {
        setButton(index, validButtons[index - 1]);
        setTaskerVar("an_button_" + index + "_valid", "true");
      } else {
        clearButton(index);
        setTaskerVar("an_button_" + index + "_valid", "false");
      }
    }

    setTaskerVar("an_route_button_count", String(validButtons.length));
    return validButtons.length;
  }

  function buildRouteVariant(pictureValid, progressMode, buttonCount, urlValid) {
    return [
      pictureValid ? "picture" : "normal",
      progressMode,
      "buttons_" + buttonCount,
      urlValid ? "url" : "no_url"
    ].join("__");
  }

  function buildRouteActionVariant(pictureValid, progressMode) {
    if (pictureValid && progressMode === "progress") {
      return "picture_progress";
    }

    if (pictureValid && progressMode === "progress_indeterminate") {
      return "picture_indeterminate";
    }

    if (pictureValid) {
      return "picture";
    }

    if (progressMode === "progress") {
      return "progress";
    }

    if (progressMode === "progress_indeterminate") {
      return "indeterminate";
    }

    return "normal";
  }

  function normalizeAndRouteNotification() {
    var pictureAndUrl;
    var progressMode;
    var buttonCount;
    var routeVariant;

    applyDefaults();
    pictureAndUrl = normalizePictureAndUrl();
    progressMode = normalizeProgress();
    buttonCount = normalizeButtons();

    routeVariant = buildRouteVariant(
      pictureAndUrl.pictureValid,
      progressMode,
      buttonCount,
      pictureAndUrl.urlValid
    );

    setTaskerVar("an_route_variant", routeVariant);
    setTaskerVar(
      "an_route_action_variant",
      buildRouteActionVariant(pictureAndUrl.pictureValid, progressMode)
    );

    debugFlash(
      "AN route\n" +
        routeVariant + "\n" +
        "Action: " + getTaskerVar("an_route_action_variant") + "\n" +
        "Picture: " + pictureAndUrl.pictureValid + "\n" +
        "Progress: " + progressMode + "\n" +
        "Buttons: " + buttonCount + "\n" +
        "URL: " + pictureAndUrl.urlValid
    );
  }

  function safeNormalizeAndRoute() {
    try {
      normalizeAndRouteNotification();
      return true;
    } catch (error) {
      setTaskerVar("an_payload_parse_ok", "false");
      setTaskerVar("an_payload_parse_error", "Route error: " + error.message);
      setTaskerVar("an_notification_title", "AutoNotification route error");
      setTaskerVar("an_notification_text", error.message);
      setTaskerVar("an_route_variant", "normal__none__buttons_0__no_url");
      setTaskerVar("an_route_action_variant", "normal");
      debugFlash("AN route FAILED\n" + error.message);
      return false;
    }
  }

  function fail(message) {
    setTaskerVar("an_payload_parse_ok", "false");
    setTaskerVar("an_payload_parse_error", message);
    setTaskerVar("an_payload_source_format", "");
    setTaskerVar("an_payload_field_count", "0");
    setTaskerVar("an_notification_title", "AutoNotification payload error");
    setTaskerVar("an_notification_text", message);
    safeNormalizeAndRoute();

    debugFlash("AN payload FAILED\n" + message);
    flushDebugSummary();
    return;
  }

  function setPayloadMeta(formatName, fieldCount) {
    setTaskerVar("an_payload_parse_ok", "true");
    setTaskerVar("an_payload_parse_error", "");
    setTaskerVar("an_payload_source_format", formatName);
    setTaskerVar("an_payload_field_count", String(fieldCount));

    debugFlash(
      "AN payload OK\n" +
        "Format: " + formatName + "\n" +
        "Fields: " + fieldCount + "\n" +
        "Route: " + getTaskerVar("an_route_variant") + "\n" +
        "Action: " + getTaskerVar("an_route_action_variant") + "\n" +
        "Title: " + previewText(getTaskerVar("an_notification_title"), 80) + "\n" +
        "Log: " + debugLogPath()
    );
    flushDebugSummary();
  }

  function finishImport(formatName, importedCount) {
    safeNormalizeAndRoute();
    setPayloadMeta(formatName, importedCount);
    return;
  }

  function importMap(dataMap, formatName) {
    var keys = Object.keys(dataMap || {});
    var importedCount = 0;
    var i;
    var name;
    var value;

    debugFlash("AN payload\nImporting map: " + formatName + "\nKeys: " + keys.length);

    for (i = 0; i < keys.length; i += 1) {
      name = sanitizeName(keys[i]);
      if (!name) {
        continue;
      }

      value = dataMap[keys[i]];
      setTaskerVar(name, value);
      importedCount += 1;
    }

    finishImport(formatName, importedCount);
  }

  function decodeEscapedValue(value) {
    var result = "";
    var i = 0;
    var nextChar = "";

    value = String(value);

    while (i < value.length) {
      if (value.charAt(i) !== "\\") {
        result += value.charAt(i);
        i += 1;
        continue;
      }

      if (i + 1 >= value.length) {
        result += "\\";
        i += 1;
        continue;
      }

      nextChar = value.charAt(i + 1);

      if (nextChar === "n") {
        result += "\n";
      } else if (nextChar === "t") {
        result += "\t";
      } else if (nextChar === "r") {
        result += "\r";
      } else if (nextChar === "\\") {
        result += "\\";
      } else {
        result += nextChar;
      }

      i += 2;
    }

    return result;
  }

  function importTsv(tsvText, formatName) {
    var lines = String(tsvText || "").split("\n");
    var imported = 0;
    var i;
    var line;
    var tabIndex;
    var name;
    var value;

    debugFlash("AN payload\nImporting TSV\nLines: " + lines.length);

    for (i = 0; i < lines.length; i += 1) {
      line = lines[i];
      if (!line || !line.trim()) {
        continue;
      }

      tabIndex = line.indexOf("\t");
      if (tabIndex === -1) {
        continue;
      }

      name = sanitizeName(line.slice(0, tabIndex));
      if (!name) {
        continue;
      }

      value = decodeEscapedValue(line.slice(tabIndex + 1));
      setTaskerVar(name, value);
      imported += 1;
    }

    if (imported < 1) {
      fail("TSV payload did not contain any tasker variables");
      return;
    }

    finishImport(formatName || "tsv", imported);
  }

  function importLegacyEnvelope(envelope, formatName) {
    var delimiter = "¦";
    var names = String(envelope.var_names || "").split(delimiter);
    var values = String(envelope.var_values || "").split(delimiter);
    var imported = 0;
    var i;
    var name;

    if (!envelope.var_names || !envelope.var_values) {
      fail("Legacy envelope must contain var_names and var_values");
      return;
    }

    debugFlash("AN payload\nImporting legacy envelope\nNames: " + names.length);

    for (i = 0; i < names.length; i += 1) {
      name = sanitizeName(names[i]);
      if (!name) {
        continue;
      }

      setTaskerVar(name, values[i] || "");
      imported += 1;
    }

    finishImport(formatName || "legacy_envelope", imported);
  }

  function parseJsonPayload(rawJson) {
    var parsed;
    var directMap = null;

    debugFlash("AN payload\nParsing JSON\n" + previewText(rawJson, 250));

    try {
      parsed = JSON.parse(rawJson);
    } catch (error) {
      fail("Invalid JSON: " + error.message);
      return;
    }

    if (parsed && typeof parsed === "object" && !Array.isArray(parsed)) {
      if (parsed.autonotification && parsed.autonotification.tasker_fields) {
        importMap(parsed.autonotification.tasker_fields, "json.autonotification.tasker_fields");
        return;
      }

      if (parsed.tasker_fields) {
        importMap(parsed.tasker_fields, "json.tasker_fields");
        return;
      }

      if (parsed.autonotification && parsed.autonotification.tasker_tsv) {
        importTsv(parsed.autonotification.tasker_tsv, "json.autonotification.tasker_tsv");
        return;
      }

      if (parsed.tasker_tsv) {
        importTsv(parsed.tasker_tsv, "json.tasker_tsv");
        return;
      }

      if (parsed.autonotification && parsed.autonotification.var_names && parsed.autonotification.var_values) {
        importLegacyEnvelope(parsed.autonotification, "json.autonotification.legacy_envelope");
        return;
      }

      if (parsed.var_names && parsed.var_values) {
        importLegacyEnvelope(parsed, "json.legacy_envelope");
        return;
      }

      directMap = {};
      Object.keys(parsed).forEach(function (key) {
        if (key === "autonotification") {
          return;
        }
        directMap[key] = parsed[key];
      });

      if (Object.keys(directMap).length > 0) {
        importMap(directMap, "json.flat_object");
        return;
      }
    }

    fail("JSON payload format is not supported");
  }

  function main() {
    var rawPayload = getTaskerVar(SOURCE_VAR);

    debugFlash("AN payload\nStarting import from %" + SOURCE_VAR);

    clearVars(KNOWN_NOTIFICATION_VARS);
    clearVars(ROUTE_VARS);

    setTaskerVar("an_payload_parse_ok", "false");
    setTaskerVar("an_payload_parse_error", "");
    setTaskerVar("an_payload_source_format", "");
    setTaskerVar("an_payload_field_count", "0");
    setTaskerVar("an_payload_raw_stdout", rawPayload);

    if (!rawPayload) {
      fail("Variable %" + SOURCE_VAR + " is empty or missing");
      return;
    }

    debugFlash(
      "AN payload\nRaw length: " + rawPayload.length + "\nPreview:\n" + previewText(rawPayload, 300)
    );

    if (/^\s*[\{\[]/.test(rawPayload)) {
      debugFlash("AN payload\nDetected JSON payload");
      parseJsonPayload(rawPayload);
      return;
    }

    if (rawPayload.indexOf("\t") !== -1) {
      debugFlash("AN payload\nDetected TSV payload");
      importTsv(rawPayload, "tsv");
      return;
    }

    fail("Unsupported payload format in %" + SOURCE_VAR);
  }

  try {
    main();
  } catch (error) {
    setTaskerVar("an_payload_parse_ok", "false");
    setTaskerVar("an_payload_parse_error", "JS exception: " + error.message);
    setTaskerVar("an_notification_title", "AutoNotification JS exception");
    setTaskerVar("an_notification_text", error.message);
    setTaskerVar("an_route_variant", "normal__none__buttons_0__no_url");
    setTaskerVar("an_route_action_variant", "normal");
    debugFlash("AN JS EXCEPTION\n" + error.message);
    return;
  }
})();
