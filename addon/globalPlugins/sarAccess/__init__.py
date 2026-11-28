# SAR Access: makes the Synchronous Audio Router configuration window accessible.
# Copyright (C) 2026 Enzo
# This file is covered by the GNU General Public License version 2.
# See the file COPYING.txt for more details.

import contextlib
import ctypes
from collections.abc import Callable

import addonHandler
import api
import globalPluginHandler
from logHandler import log
from NVDAObjects import NVDAObject
from winBindings import user32

# Outside an add-on package (NVDA's developer scratchpad), keep NVDA's own translations.
with contextlib.suppress(addonHandler.AddonError):
	addonHandler.initTranslation()

GWL_STYLE = -16
GWL_ID = -12
WS_TABSTOP = 0x00010000

#: Titles of the SAR windows: the property sheet and its two detail dialogs.
SAR_TITLES = ("Synchronous Audio Router", "Endpoint Details", "Application Details")
#: Combo boxes that SAR creates without WS_TABSTOP:
#: hardware driver (1001), endpoint type (1103), application details (1320 to 1325).
COMBO_IDS = frozenset({1001, 1103, *range(1320, 1326)})


def windowString(getter: Callable[[int, ctypes.Array[ctypes.c_wchar], int], int], hwnd: int) -> str:
	"""Reads a window string, such as its class name or its title, with a user32 function."""
	buf = ctypes.create_unicode_buffer(256)
	_ = getter(hwnd, buf, len(buf))
	return buf.value


def isSarWindow(hwnd: int) -> bool:
	"""Whether hwnd is one of the SAR dialogs."""
	if windowString(user32.GetClassName, hwnd) != "#32770":
		return False
	title = windowString(user32.InternalGetWindowText, hwnd)
	return any(sarTitle in title for sarTitle in SAR_TITLES)


def addTabStops(dialog: int) -> int:
	"""Adds WS_TABSTOP to the SAR combo boxes inside dialog. Returns how many were changed."""
	changed = 0

	def visit(hwnd: int, _lParam: int) -> bool:
		nonlocal changed
		if (
			windowString(user32.GetClassName, hwnd) == "ComboBox"
			and user32.GetWindowLong(hwnd, GWL_ID) in COMBO_IDS
		):
			style = user32.GetWindowLong(hwnd, GWL_STYLE)
			if not style & WS_TABSTOP:
				user32.SetWindowLong(hwnd, GWL_STYLE, style | WS_TABSTOP)
				changed += 1
		return True

	# EnumChildWindows also visits the controls of the property sheet pages.
	user32.EnumChildWindows(dialog, user32.WNDENUMPROC(visit), 0)
	return changed


class GlobalPlugin(globalPluginHandler.GlobalPlugin):
	"""Fixes the SAR property sheet when it opens, in any process."""

	def __init__(self) -> None:
		super().__init__()
		# A SAR window may already be open, for instance after reloading plugins.
		self.fixWindow(api.getForegroundObject())

	def fixWindow(self, obj: NVDAObject | None) -> None:
		# Only window objects have a handle; the others are not SAR dialogs.
		hwnd: int = getattr(obj, "windowHandle", 0)
		if not hwnd or not isSarWindow(hwnd):
			return
		changed = addTabStops(hwnd)
		if changed:
			log.debug(f"SAR Access: tab stop added to {changed} combo boxes in window {hwnd}")

	def event_foreground(self, obj: NVDAObject, nextHandler: Callable[[], None]) -> None:
		self.fixWindow(obj)
		nextHandler()
