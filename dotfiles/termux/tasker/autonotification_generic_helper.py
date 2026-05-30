#!/data/data/com.termux/files/usr/bin/env python3
# FILE: autonotification_generic_helper.py

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path
from dataclasses import dataclass
from typing import Dict, Iterable, Mapping, Sequence, Tuple

MAX_BUTTONS = 5

DEFAULT_FIELD_ORDER = [
    "id",
    "use_html",
    "title",
    "title_expanded",
    "text",
    "text_expanded",
    "subtext",
    "ticker",
    "icon",
    "status_bar_icon_manual",
    "status_bar_icon",
    "background_color",
    "grouping",
    "category_id",
    "priority",
    "visibility",
    "persistent",
    "update",
    "timeout",
    "number",
    "content_info",
    "extra_info",
    "command_on_create",
    "command_on_touch",
    "command_on_dismiss",
    "dismiss_on_touch",
    "reply_action",
    "reply_label",
    "choices",
    "share",
    "use_newlines",
    "unlock_screen",
    "progress",
    "progress_max",
    "time",
    "button_1",
    "button_1_label",
    "button_1_icon",
    "button_1_icon_manual",
    "button_2",
    "button_2_label",
    "button_2_icon",
    "button_2_icon_manual",
    "button_3",
    "button_3_label",
    "button_3_icon",
    "button_3_icon_manual",
    "button_4",
    "button_4_label",
    "button_4_icon",
    "button_4_icon_manual",
    "button_5",
    "button_5_label",
    "button_5_icon",
    "button_5_icon_manual",
]

DEFAULT_DESCRIPTIVE_TASKER_NAME_MAP = {
    "id": "notification_id",
    "use_html": "use_html",
    "title": "notification_title",
    "title_expanded": "notification_title_expanded",
    "text": "notification_text",
    "text_expanded": "notification_text_expanded",
    "subtext": "notification_subtext",
    "ticker": "notification_ticker",
    "icon": "notification_icon",
    "status_bar_icon_manual": "status_bar_icon_name",
    "status_bar_icon": "status_bar_icon",
    "background_color": "notification_background_color",
    "grouping": "notification_group_key",
    "category_id": "notification_category_id",
    "priority": "notification_priority",
    "visibility": "notification_visibility",
    "persistent": "notification_persistent",
    "update": "notification_update_existing",
    "timeout": "notification_timeout",
    "number": "notification_number",
    "content_info": "notification_content_info",
    "extra_info": "notification_extra_info",
    "command_on_create": "command_on_create",
    "command_on_touch": "command_on_touch",
    "command_on_dismiss": "command_on_dismiss",
    "dismiss_on_touch": "dismiss_on_touch",
    "reply_action": "reply_action",
    "reply_label": "reply_label",
    "choices": "reply_choices",
    "share": "notification_show_share_button",
    "use_newlines": "notification_use_newlines",
    "unlock_screen": "notification_unlock_screen",
    "progress": "notification_progress_current",
    "progress_max": "notification_progress_max",
    "time": "notification_time_epoch_ms",
    "button_1": "button_1_command",
    "button_1_label": "button_1_label",
    "button_1_icon": "button_1_icon_name",
    "button_1_icon_manual": "button_1_icon_manual",
    "button_2": "button_2_command",
    "button_2_label": "button_2_label",
    "button_2_icon": "button_2_icon_name",
    "button_2_icon_manual": "button_2_icon_manual",
    "button_3": "button_3_command",
    "button_3_label": "button_3_label",
    "button_3_icon": "button_3_icon_name",
    "button_3_icon_manual": "button_3_icon_manual",
    "button_4": "button_4_command",
    "button_4_label": "button_4_label",
    "button_4_icon": "button_4_icon_name",
    "button_4_icon_manual": "button_4_icon_manual",
    "button_5": "button_5_command",
    "button_5_label": "button_5_label",
    "button_5_icon": "button_5_icon_name",
    "button_5_icon_manual": "button_5_icon_manual",
}

BOOLEAN_FIELDS = {
    "use_html",
    "persistent",
    "update",
    "dismiss_on_touch",
    "share",
    "use_newlines",
    "unlock_screen",
}


@dataclass(frozen=True, slots=True)
class AutoNotificationButton:
    action: str
    label: str = ""
    icon: str = ""
    icon_manual: str = ""

    def __post_init__(self) -> None:
        if not self.action.strip():
            raise ValueError("button action must not be empty")


def html_escape(value: str) -> str:
    return (
        value.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def now_epoch_ms() -> str:
    return str(int(time.time() * 1000))


def normalize_bool(value: bool | str) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"

    lowered = str(value).strip().lower()
    if lowered in {"true", "false"}:
        return lowered

    raise ValueError(f"Invalid boolean value: {value!r}")


def coerce_fields(fields: Mapping[str, object]) -> Dict[str, str]:
    coerced: Dict[str, str] = {}

    for name, value in fields.items():
        if value is None:
            coerced[name] = ""
            continue

        if name in BOOLEAN_FIELDS:
            if not isinstance(value, (bool, str)):
                raise ValueError(f"Boolean field {name!r} must be bool or str")
            coerced[name] = normalize_bool(value)
            continue

        coerced[name] = str(value)

    return coerced


def build_button_fields(
    buttons: Sequence[AutoNotificationButton] | None,
) -> Dict[str, str]:
    fields: Dict[str, str] = {}

    for index in range(1, MAX_BUTTONS + 1):
        fields[f"button_{index}"] = ""
        fields[f"button_{index}_label"] = ""
        fields[f"button_{index}_icon"] = ""
        fields[f"button_{index}_icon_manual"] = ""

    if not buttons:
        return fields

    if len(buttons) > MAX_BUTTONS:
        raise ValueError(f"AutoNotification supports up to {MAX_BUTTONS} buttons")

    for index, button in enumerate(buttons, start=1):
        fields[f"button_{index}"] = button.action
        fields[f"button_{index}_label"] = button.label
        fields[f"button_{index}_icon"] = button.icon
        fields[f"button_{index}_icon_manual"] = button.icon_manual

    return fields


def build_autonotification_fields(
    *,
    notification_id: str,
    title: str,
    text: str,
    text_expanded: str = "",
    subtext: str = "",
    ticker: str = "",
    icon: str = "",
    status_bar_icon_manual: str = "",
    status_bar_icon: str = "",
    background_color: str = "",
    grouping: str = "",
    category_id: str = "",
    priority: str = "",
    visibility: str = "",
    persistent: bool = False,
    update: bool = False,
    timeout: str = "",
    number: str = "",
    content_info: str = "",
    extra_info: str = "",
    command_on_create: str = "",
    command_on_touch: str = "",
    command_on_dismiss: str = "",
    dismiss_on_touch: bool = False,
    reply_action: str = "",
    reply_label: str = "",
    choices: str = "",
    share: bool = False,
    use_newlines: bool = False,
    unlock_screen: bool = False,
    progress: str = "",
    progress_max: str = "",
    buttons: Sequence[AutoNotificationButton] | None = None,
    use_html: bool = True,
    escape_html_fields: bool = False,
    title_expanded: str | None = None,
    when_ms: str | None = None,
    extra_fields: Iterable[Tuple[str, str]] | None = None,
) -> Dict[str, str]:
    if not notification_id.strip():
        raise ValueError("notification_id must not be empty")
    if not title.strip():
        raise ValueError("title must not be empty")
    if not text.strip():
        raise ValueError("text must not be empty")

    final_title = html_escape(title) if use_html and escape_html_fields else title
    final_title_expanded = (
        final_title
        if title_expanded is None
        else (
            html_escape(title_expanded)
            if use_html and escape_html_fields
            else title_expanded
        )
    )
    final_text = html_escape(text) if use_html and escape_html_fields else text
    final_text_expanded = (
        html_escape(text_expanded) if use_html and escape_html_fields else text_expanded
    )
    final_subtext = html_escape(subtext) if use_html and escape_html_fields else subtext
    final_ticker = html_escape(ticker) if use_html and escape_html_fields else ticker

    raw_fields: Dict[str, object] = {
        "id": notification_id,
        "use_html": use_html,
        "title": final_title,
        "title_expanded": final_title_expanded,
        "text": final_text,
        "text_expanded": final_text_expanded,
        "subtext": final_subtext,
        "ticker": final_ticker,
        "icon": icon,
        "status_bar_icon_manual": status_bar_icon_manual,
        "status_bar_icon": status_bar_icon,
        "background_color": background_color,
        "grouping": grouping,
        "category_id": category_id,
        "priority": priority,
        "visibility": visibility,
        "persistent": persistent,
        "update": update,
        "timeout": timeout,
        "number": number,
        "content_info": content_info,
        "extra_info": extra_info,
        "command_on_create": command_on_create,
        "command_on_touch": command_on_touch,
        "command_on_dismiss": command_on_dismiss,
        "dismiss_on_touch": dismiss_on_touch,
        "reply_action": reply_action,
        "reply_label": reply_label,
        "choices": choices,
        "share": share,
        "use_newlines": use_newlines,
        "unlock_screen": unlock_screen,
        "progress": progress,
        "progress_max": progress_max,
        "time": now_epoch_ms() if when_ms is None else when_ms,
    }

    raw_fields.update(build_button_fields(buttons))
    fields = coerce_fields(raw_fields)

    if extra_fields:
        for name, value in extra_fields:
            fields[str(name)] = str(value)

    return fields


def ordered_field_names(
    fields: Mapping[str, str],
    *,
    field_order: Sequence[str] | None = None,
) -> list[str]:
    order = list(DEFAULT_FIELD_ORDER if field_order is None else field_order)
    ordered = [name for name in order if name in fields]
    ordered.extend(name for name in fields if name not in ordered)
    return ordered


def tasker_name_for_field(
    field_name: str,
    *,
    prefix: str = "an_",
    tasker_name_map: Mapping[str, str] | None = None,
) -> str:
    mapped = (tasker_name_map or {}).get(field_name, field_name)
    if mapped.startswith("%"):
        mapped = mapped[1:]
    if mapped.startswith(prefix):
        return mapped
    return f"{prefix}{mapped}"


def prefix_tasker_fields(
    fields: Mapping[str, str],
    *,
    prefix: str = "an_",
    field_order: Sequence[str] | None = None,
    compact: bool = False,
    tasker_name_map: Mapping[str, str] | None = None,
) -> Dict[str, str]:
    order = ordered_field_names(fields, field_order=field_order)
    prefixed: Dict[str, str] = {}

    for field_name in order:
        value = fields.get(field_name, "")
        if compact and value == "":
            continue
        prefixed[tasker_name_for_field(field_name, prefix=prefix, tasker_name_map=tasker_name_map)] = value

    return prefixed


def ordered_tasker_field_names(
    tasker_fields: Mapping[str, str],
    *,
    field_names: Sequence[str],
    prefix: str = "an_",
    tasker_name_map: Mapping[str, str] | None = None,
) -> list[str]:
    ordered = [
        tasker_name_for_field(name, prefix=prefix, tasker_name_map=tasker_name_map)
        for name in field_names
        if tasker_name_for_field(name, prefix=prefix, tasker_name_map=tasker_name_map) in tasker_fields
    ]
    ordered.extend(name for name in tasker_fields if name not in ordered)
    return ordered


def encode_tasker_tsv_value(value: str) -> str:
    return (
        str(value)
        .replace("\\", "\\\\")
        .replace("\t", "\\t")
        .replace("\n", "\\n")
        .replace("\r", "\\r")
    )


def export_tasker_tsv(
    fields: Mapping[str, str],
    *,
    field_order: Sequence[str] | None = None,
) -> str:
    order = list(field_order) if field_order is not None else list(fields.keys())
    seen: set[str] = set()
    lines: list[str] = []

    for name in order:
        if name in seen or name not in fields:
            continue
        seen.add(name)
        lines.append(f"{name}\t{encode_tasker_tsv_value(fields[name])}")

    for name, value in fields.items():
        if name in seen:
            continue
        lines.append(f"{name}\t{encode_tasker_tsv_value(value)}")

    return "\n".join(lines)


def legacy_var_transport(
    fields: Mapping[str, str],
    *,
    field_order: Sequence[str] | None = None,
    separator: str = "¦",
) -> Dict[str, str]:
    order = ordered_field_names(fields, field_order=field_order)

    def sanitize(value: str) -> str:
        if separator in value:
            raise ValueError(f"Field value contains reserved separator {separator!r}: {value!r}")
        return value

    return {
        "var_names": separator.join(sanitize(name) for name in order),
        "var_values": separator.join(sanitize(fields.get(name, "")) for name in order),
    }


def export_debug_json(
    fields: Mapping[str, str],
    *,
    field_order: Sequence[str] | None = None,
    tasker_prefix: str = "an_",
    compact: bool = True,
    tasker_name_map: Mapping[str, str] | None = None,
) -> str:
    ordered = ordered_field_names(fields, field_order=field_order)
    tasker_fields = prefix_tasker_fields(
        fields,
        prefix=tasker_prefix,
        field_order=ordered,
        compact=compact,
        tasker_name_map=tasker_name_map,
    )
    payload = {
        "fields": dict(fields),
        "field_order": ordered,
        "tasker_fields": tasker_fields,
        "tasker_tsv": export_tasker_tsv(
            tasker_fields,
            field_order=ordered_tasker_field_names(
                tasker_fields,
                field_names=ordered,
                prefix=tasker_prefix,
                tasker_name_map=tasker_name_map,
            ),
        ),
        "legacy": legacy_var_transport(fields, field_order=ordered),
    }
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))

AUTONOTIFICATION_TASKER_IMPORT_JSLET = r"""// Tasker JavaScriptlet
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
"""
def build_tasker_fields_payload(
    fields: Mapping[str, str],
    *,
    tasker_prefix: str = "an_",
    compact: bool = True,
    tasker_name_map: Mapping[str, str] | None = None,
) -> str:
    """Return the JSON shape consumed by the Tasker JavaScriptlet."""
    tasker_fields = prefix_tasker_fields(
        fields,
        prefix=tasker_prefix,
        compact=compact,
        tasker_name_map=tasker_name_map or DEFAULT_DESCRIPTIVE_TASKER_NAME_MAP,
    )
    return json.dumps({"tasker_fields": tasker_fields}, ensure_ascii=False, separators=(",", ":"))


def candidate_tasker_output_dirs() -> list[Path]:
    """Return likely Tasker/Termux JavaScriptlet output directories in preference order."""
    candidates: list[Path] = []

    for env_name in ("TERMUX__HOME", "HOME"):
        env_value = os.environ.get(env_name)
        if not env_value:
            continue
        home = Path(env_value).expanduser()
        candidates.extend(
            [
                home / ".termux" / "tasker" / "input",
                home / ".termux" / "tasker",
            ]
        )

    return candidates


def default_tasker_output_dir() -> Path:
    """Choose the first existing Tasker output dir, or create the preferred one."""
    candidates = candidate_tasker_output_dirs()
    for candidate in candidates:
        if candidate.is_dir():
            return candidate

    if candidates:
        return candidates[0]

    return Path.cwd()


def write_javascriptlet_library(
    *,
    output_dir: str | os.PathLike[str] | None = None,
    filename: str = "autonotification_payload_importer.js",
    overwrite: bool = True,
) -> Path:
    """Write the embedded Tasker JavaScriptlet to the selected output directory."""
    target_dir = Path(output_dir).expanduser() if output_dir else default_tasker_output_dir()
    target_dir.mkdir(parents=True, exist_ok=True)

    output_path = target_dir / filename
    if output_path.exists() and not overwrite:
        raise FileExistsError(f"Refusing to overwrite existing file: {output_path}")

    output_path.write_text(AUTONOTIFICATION_TASKER_IMPORT_JSLET.rstrip() + "\n", encoding="utf-8")
    return output_path


def _build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="AutoNotification Tasker payload helper utilities."
    )
    subparsers = parser.add_subparsers(dest="command")

    jslet_parser = subparsers.add_parser(
        "write-jslet-library",
        aliases=["jslet-library", "write-javascriptlet-library"],
        help="Write the embedded Tasker JavaScriptlet to the output directory.",
    )
    jslet_parser.add_argument(
        "-o",
        "--output-dir",
        default=None,
        help="Output directory. Defaults to $TERMUX__HOME/.termux/tasker/input or $HOME/.termux/tasker/input.",
    )
    jslet_parser.add_argument(
        "-f",
        "--filename",
        default="autonotification_payload_importer.js",
        help="Output JS filename.",
    )
    jslet_parser.add_argument(
        "--no-overwrite",
        action="store_true",
        help="Fail if the target file already exists.",
    )
    jslet_parser.add_argument(
        "-q",
        "--quiet",
        action="store_true",
        help="Do not print the output path.",
    )

    print_parser = subparsers.add_parser(
        "print-jslet-library",
        aliases=["print-javascriptlet-library", "print-jslet"],
        help="Print the embedded Tasker JavaScriptlet to stdout.",
    )
    print_parser.add_argument(
        "-o",
        "--output",
        default=None,
        help="Optional file path. If omitted, prints to stdout.",
    )

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_arg_parser()
    args = parser.parse_args(argv)

    if args.command in {"write-jslet-library", "jslet-library", "write-javascriptlet-library"}:
        output_path = write_javascriptlet_library(
            output_dir=args.output_dir,
            filename=args.filename,
            overwrite=not args.no_overwrite,
        )
        if not args.quiet:
            print(output_path)
        return 0

    if args.command in {"print-jslet-library", "print-javascriptlet-library", "print-jslet"}:
        if args.output:
            output_path = Path(args.output).expanduser()
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(AUTONOTIFICATION_TASKER_IMPORT_JSLET.rstrip() + "\n", encoding="utf-8")
            print(output_path)
            return 0

        sys.stdout.write(AUTONOTIFICATION_TASKER_IMPORT_JSLET.rstrip() + "\n")
        return 0

    parser.print_help()
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
