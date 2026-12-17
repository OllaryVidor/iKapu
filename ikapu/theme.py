import customtkinter as ctk

BG = ("#F2F2F7", "#000000")
CARD = ("#FFFFFF", "#1C1C1E")
LABEL = ("#000000", "#FFFFFF")
SECONDARY = ("#8A8A8E", "#8D8D93")
SEPARATOR = ("#E5E5EA", "#38383A")
BLUE = ("#007AFF", "#0A84FF")
BLUE_HOVER = ("#0066D6", "#3395FF")
GREEN = ("#34C759", "#30D158")
ORANGE = ("#FF9500", "#FF9F0A")
RED = ("#FF3B30", "#FF453A")
GRAY_DOT = ("#C7C7CC", "#48484A")
BLUE_DISABLED = ("#B3D7FF", "#1A3A5E")
SWITCH_OFF = ("#DCDCE1", "#39393D")
LOG_COLORS = {"info": "#8A8A8E", "ok": "#34C759", "warn": "#FF9500", "error": "#FF3B30"}


def pick(color) -> str:
    if isinstance(color, str):
        return color
    return color[1] if ctk.get_appearance_mode() == "Dark" else color[0]
