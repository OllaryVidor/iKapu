from __future__ import annotations

from datetime import date, datetime

TEXTS = {
    "months": "January February March April May June July August September October November December",
    "days": "Monday Tuesday Wednesday Thursday Friday Saturday Sunday",
    "date": "{weekday}, {month} {d}, {y}",
    "datetime": "{month} {d}, {y}, {time}",

    "tagline": "Copy photos and videos from your iPhone to your PC",
    "sec_device": "Device",
    "sec_what": "What to transfer",
    "sec_dest": "Save to",
    "sec_settings": "Settings",
    "sec_status": "Status",

    "dev_none": "Not connected",
    "dev_none_sub": "Connect your iPhone with a USB cable",
    "dev_apple": "One step left",
    "dev_apple_sub": "Apple’s free app is needed to access your iPhone.",
    "dev_open": "One step left",
    "dev_open_sub": "Open {app} so iKapu can access your iPhone.",
    "dev_detecting": "iPhone found",
    "dev_detecting_sub": "Waiting for Apple’s app. This can take a moment.",
    "dev_replug": "Reconnect your iPhone",
    "dev_replug_sub": "Unplug the cable and plug it in again.",
    "dev_connecting": "Connecting…",
    "dev_connecting_sub": "Just a moment",
    "dev_error": "Check your iPhone",
    "dev_connected": "Connected",
    "install": "Install",
    "open_app": "Open",

    "all_new": "All new photos and videos",
    "all_new_hint": "Skips items already transferred",
    "no_new": "No new items",
    "items": ("{n} item", "{n} items"),
    "chosen_items": ("{n} item selected", "{n} items selected"),
    "choose": "Choose",
    "reset_new": "All new",

    "open": "Open",
    "change": "Change",
    "opt_sort": "Sort by year and month",
    "opt_sort_hint": "Saves files into folders like 2026\\12 instead of one folder.",
    "dest_dialog": "Where should the files be saved?",

    "opt_win": "Windows-friendly format",
    "opt_win_hint": "Saves photos as JPG and videos as MP4 to the chosen folder.",
    "opt_keep": "Keep original files",
    "opt_keep_hint": "Also saves the original iPhone files to “{folder}” in the chosen folder.",
    "opt_orig": "Original format only",
    "opt_orig_hint": "Saves the original iPhone files to the chosen folder.",
    "originals_folder": "Originals",

    "start": "Start Transfer",
    "stop": "Stop",
    "stopping": "Stopping…",
    "waiting": "Waiting for device…",
    "ready": "Ready to transfer",
    "log": "Log",
    "upd_title": "iKapu {v} is available",
    "upd_text": "Update now? It’s a {size} download, and iKapu will restart by itself.",
    "upd_now": "Update",
    "upd_later": "Later",
    "upd_cancel": "Cancel",
    "upd_downloading": "Downloading update…",
    "upd_failed": "The update didn’t work",
    "upd_failed_text": "You can keep using this version ({v}), or download the new one yourself.",
    "upd_help": "Need help updating manually?",
    "upd_download": "Download",
    "upd_close": "Close",
    "upd_installing": "Updating iKapu…",
    "upd_installing_text": "It will start by itself in a moment.",

    "readme": "Read me",
    "feedback": "Feedback",
    "feedback_body": "\n\n\n---\nAdded automatically to help with troubleshooting: {info}",
    "log_start": "Starting transfer…",
    "files_progress": "{done} / {total} files",
    "eta": "about {time} left",
    "eta_s": "{s} sec",
    "eta_m": "{m} min",
    "eta_h": "{h} hr {m} min",
    "failed_title": "Something went wrong – see details below",
    "done_cancelled": ("Stopped – {n} file copied", "Stopped – {n} files copied"),
    "done_copied": ("Done – {n} file copied", "Done – {n} files copied"),
    "done_nothing": "Done – no new files on the device",
    "sum_copied": "Copied: {copied}, of which converted: {converted}",
    "sum_failed": ", failed: {n}",
    "sum_hdr": ("The original of {n} HDR file was also kept in the {folder} folder to avoid quality loss.",
                "The originals of {n} HDR files were also kept in the {folder} folder to avoid quality loss."),

    "tr_scan": "Looking for files on the device…",
    "tr_skipped": ("Skipping {n} file that was already transferred.",
                   "Skipping {n} files that were already transferred."),
    "tr_none": "No new files on the device.",
    "tr_new": ("{n} new file, {size} in total.", "{n} new files, {size} in total."),
    "tr_cancelled": "Transfer stopped. Files already copied are kept.",
    "tr_converting": "Converting: {name}",
    "tr_convert_failed": "{name}: could not be converted ({err}), the original was saved instead.",
    "tr_copying": "Copying: {name}",
    "tr_incomplete": "incomplete transfer ({got}/{want} bytes)",
    "tr_checksum": "checksum mismatch",
    "tr_gave_up": "{name}: copy failed after {n} attempts ({err}).",
    "tr_recovered": "{name}: copied successfully after retrying.",
    "tr_waiting": "Device disconnected. Connect it again to continue.",
    "tr_resumed": "Device connected again, continuing.",
    "tr_retry": "{name}: copy failed ({err}), retrying…",
    "tr_space": "Not enough space: about {need} needed, {free} free.",
    "ffmpeg_error": "ffmpeg error",

    "err_locked_scan": "Unlock your iPhone so the photos can be read.",
    "err_no_device": "No iPhone connected.",
    "err_trust": "Unlock your iPhone and tap “Trust”.",
    "err_denied": "Pairing was declined. Reconnect the cable and tap “Trust”.",
    "err_password": "Unlock your iPhone, then try again.",
    "err_unreachable": "Can’t reach the iPhone. Is the Apple Devices app installed?",
    "err_connect": "Connection error: {err}",

    "gal_title": "Choose Photos",
    "gal_all": "All",
    "gal_photos": "Photos",
    "gal_videos": "Videos",
    "gal_new": "New only",
    "gal_done": "Done",
    "gal_select_all": "Select All",
    "gal_empty": "Nothing to show",
    "gal_selected": "{n} selected",
    "gal_none_selected": "None selected",
    "gal_transferred": "Transferred",
    "select": "Select",
    "deselect": "Deselect",

    "close": "Close",
    "photo": "Photo",
    "info": "Info",
    "cam_main": "Main Camera",
    "cam_ultra": "Ultra Wide Camera",
    "cam_tele": "Telephoto Camera",
    "cam_front": "Front Camera",
    "video": "Video",
    "loading": "Loading…",
    "video_broken": "This video is damaged or empty on the iPhone, so it can’t be played.",
    "load_failed": "Couldn’t load ({err})",
}


def t(key: str, **kw) -> str:
    text = TEXTS[key]
    if isinstance(text, tuple):
        text = text[0 if kw.get("n") == 1 else 1]
    return text.format(**kw)


def format_date(d: date) -> str:
    return t("date", y=d.year, month=t("months").split()[d.month - 1], d=d.day,
             weekday=t("days").split()[d.weekday()])


def format_datetime(d: datetime) -> str:
    return t("datetime", y=d.year, month=t("months").split()[d.month - 1], d=d.day, time=f"{d:%H:%M}")
