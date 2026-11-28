# SAR Access: makes the Synchronous Audio Router configuration window accessible.
# Copyright (C) 2026 Enzo
# This file is covered by the GNU General Public License version 2.
# See the file COPYING.txt for more details.

import contextlib
import ctypes
from collections.abc import Callable
from typing import cast, override

import addonHandler
import api
import controlTypes
import globalPluginHandler
import inputCore
import ui
from logHandler import log
from NVDAObjects import NVDAObject
from NVDAObjects.IAccessible import sysListView32
from winBindings import user32

# Outside an add-on package (NVDA's developer scratchpad), keep NVDA's own translations.
with contextlib.suppress(addonHandler.AddonError):
	addonHandler.initTranslation()

GWL_STYLE = -16
GWL_ID = -12
WS_TABSTOP = 0x00010000
GA_ROOT = 2
GW_OWNER = 4

#: Titles of the SAR windows: the property sheet and its two detail dialogs.
SAR_TITLES = ("Synchronous Audio Router", "Endpoint Details", "Application Details")
#: Combo boxes that SAR creates without WS_TABSTOP:
#: hardware driver (1001), endpoint type (1103), application details (1320 to 1325).
COMBO_IDS = frozenset({1001, 1103, *range(1320, 1326)})
#: The endpoint list of the Endpoints tab.
ENDPOINT_LIST_ID = 1004

#: Names for the SAR controls that have none, by control ID, with the role the control must have.
#: Windows cannot link these controls to their label, so NVDA reads them without a name.
CONTROL_NAMES: dict[int, tuple[controlTypes.Role, str]] = {
	# Translators: name of the endpoint list in the Endpoints tab of SAR.
	ENDPOINT_LIST_ID: (controlTypes.Role.LIST, _("Windows Audio Devices")),
	# Translators: name of the application list in the Applications tab of SAR.
	1202: (controlTypes.Role.LIST, _("Applications")),
	# Translators: name of the Name field in the Endpoint Details dialog of SAR.
	1101: (controlTypes.Role.EDITABLETEXT, _("Name")),
	# Translators: name of the Channel count field in the Endpoint Details dialog of SAR.
	1105: (controlTypes.Role.EDITABLETEXT, _("Channel count")),
	# Translators: name of a default endpoint combo box in the Application Details dialog of SAR.
	1320: (controlTypes.Role.COMBOBOX, _("Playback (System)")),
	# Translators: name of a default endpoint combo box in the Application Details dialog of SAR.
	1321: (controlTypes.Role.COMBOBOX, _("Playback (Communications)")),
	# Translators: name of a default endpoint combo box in the Application Details dialog of SAR.
	1322: (controlTypes.Role.COMBOBOX, _("Playback (Multimedia)")),
	# Translators: name of a default endpoint combo box in the Application Details dialog of SAR.
	1323: (controlTypes.Role.COMBOBOX, _("Recording (System)")),
	# Translators: name of a default endpoint combo box in the Application Details dialog of SAR.
	1324: (controlTypes.Role.COMBOBOX, _("Recording (Communications)")),
	# Translators: name of a default endpoint combo box in the Application Details dialog of SAR.
	1325: (controlTypes.Role.COMBOBOX, _("Recording (Multimedia)")),
}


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


#: Text in the user's language for the fixed English texts of SAR, as NVDA receives them:
#: without the "&" of keyboard shortcuts and without the final colon of labels.
#: Texts typed by the user, such as endpoint names, almost never match exactly, so they are left alone.
TRANSLATIONS: dict[str, str] = {
	# Translators: a tab of the SAR window, listing the virtual audio devices (endpoints).
	"Endpoints": _("Endpoints"),
	# Translators: a tab and a list of the SAR window, listing the applications with routing rules.
	"Applications": _("Applications"),
	# Translators: group box of the SAR window, around the hardware driver combo box.
	"Hardware Interface": _("Hardware Interface"),
	# Translators: button of the SAR window that opens the control panel of the hardware driver.
	"Configure": _("Configure"),
	# Translators: group box of the SAR window, around the endpoint list.
	"Windows Audio Devices": _("Windows Audio Devices"),
	# Translators: button of the SAR window that adds an endpoint or an application.
	"Add": _("Add"),
	# Translators: button of the SAR window that removes an endpoint or an application.
	"Remove": _("Remove"),
	# Translators: item of the hardware driver combo box of SAR, when no driver is chosen.
	"None": _("None"),
	# Translators: title of the SAR dialog that adds an endpoint.
	"Endpoint Details": _("Endpoint Details"),
	# Translators: label and column header in SAR.
	"Name": _("Name"),
	# Translators: label and column header in SAR: whether an endpoint is for playback or recording.
	"Type": _("Type"),
	# Translators: label in the Endpoint Details dialog of SAR.
	"Channel count": _("Channel count"),
	# Translators: column header of the endpoint list of SAR.
	"Channels": _("Channels"),
	# Translators: endpoint type in SAR.
	"Playback": _("Playback"),
	# Translators: endpoint type in SAR.
	"Recording": _("Recording"),
	# Translators: Cancel button of the SAR detail dialogs.
	"Cancel": _("Cancel"),
	# Translators: check box of the Applications tab of SAR.
	"Enable per-application audio routing rules": _("Enable per-application audio routing rules"),
	# Translators: title of the SAR dialog that adds or edits an application.
	"Application Details": _("Application Details"),
	# Translators: label and column header in SAR: the path of an application.
	"Path": _("Path"),
	# Translators: column header of the application list of SAR: whether the path is a regular expression.
	"Regex?": _("Regex?"),
	# Translators: value of the Regex column of the application list of SAR.
	"Yes": _("Yes"),
	# Translators: value of the Regex column of the application list of SAR.
	"No": _("No"),
	# Translators: check box of the Application Details dialog of SAR.
	"Use regular expressions": _("Use regular expressions"),
	# Translators: button of the Application Details dialog of SAR.
	"Running Applications...": _("Running Applications..."),
	# Translators: button of the Application Details dialog of SAR.
	"Browse...": _("Browse..."),
	# Translators: group box of the Application Details dialog of SAR.
	"Default Endpoints": _("Default Endpoints"),
	# Translators: text of the Application Details dialog of SAR.
	"Application restart may be required.": _("Application restart may be required."),
	# Translators: label of a default endpoint combo box in the Application Details dialog of SAR.
	"Playback (System)": _("Playback (System)"),
	# Translators: label of a default endpoint combo box in the Application Details dialog of SAR.
	"Playback (Communications)": _("Playback (Communications)"),
	# Translators: label of a default endpoint combo box in the Application Details dialog of SAR.
	"Playback (Multimedia)": _("Playback (Multimedia)"),
	# Translators: label of a default endpoint combo box in the Application Details dialog of SAR.
	"Recording (System)": _("Recording (System)"),
	# Translators: label of a default endpoint combo box in the Application Details dialog of SAR.
	"Recording (Communications)": _("Recording (Communications)"),
	# Translators: label of a default endpoint combo box in the Application Details dialog of SAR.
	"Recording (Multimedia)": _("Recording (Multimedia)"),
	# Translators: first item of the default endpoint combo boxes of SAR.
	"Use system default": _("Use system default"),
	# Translators: title of the SAR error messages.
	"Error": _("Error"),
	# Translators: SAR error message.
	"Failed to initialize ASIO driver.": _("Failed to initialize ASIO driver."),
	# Translators: SAR error message.
	"Failed to open ASIO driver.": _("Failed to open ASIO driver."),
	# Translators: SAR error message.
	"Failed to build the running application list.": _("Failed to build the running application list."),
	# Translators: title of the file dialog of SAR that chooses an application.
	"Select Application": _("Select Application"),
	# Translators: file type in the file dialog of SAR that chooses an application.
	"Executable files": _("Executable files"),
}


def translate(text: str | None) -> str | None:
	"""text in the user's language if it is a fixed SAR text, otherwise text unchanged."""
	if not text:
		return text
	return TRANSLATIONS.get(text.replace("&", "").strip().rstrip(":").rstrip(), text)


def ownedBySar(hwnd: int) -> bool:
	"""Whether the top-level window of hwnd is a SAR dialog, or a window it owns (message box, file dialog)."""
	root = user32.GetAncestor(hwnd, GA_ROOT)
	if windowString(user32.GetClassName, root) == "ComboLBox":
		# The drop-down list of a combo box belongs to no dialog; it is open in the foreground one.
		root = user32.GetForegroundWindow()
	# A few levels are enough: message box, then Application Details, then the SAR property sheet.
	for _level in range(4):
		if not root:
			return False
		if isSarWindow(root):
			return True
		root = user32.GetWindow(root, GW_OWNER)
	return False


def controlID(obj: NVDAObject) -> int:
	"""The control ID of the window of obj, or 0 if obj has no window."""
	hwnd: int = getattr(obj, "windowHandle", 0)
	return user32.GetWindowLong(hwnd, GWL_ID) if hwnd else 0


def sarControlName(obj: NVDAObject) -> str | None:
	"""The name to give obj if it is one of the unnamed SAR controls, otherwise None."""
	entry = CONTROL_NAMES.get(controlID(obj))
	# The role check leaves out the rows of the lists, which share the window of their list.
	if entry is None or obj.role != entry[0]:
		return None
	return entry[1]


class SarObject(NVDAObject):
	"""Any object of a SAR window: its fixed English texts are read in the user's language."""

	@override
	def _get_name(self) -> str:
		return sarControlName(self) or translate(super()._get_name()) or ""

	@override
	def _get_value(self) -> str:
		value = super()._get_value()
		# Edit fields hold what the user typed: never translate it.
		if self.role == controlTypes.Role.EDITABLETEXT:
			return value
		return translate(value) or ""

	@override
	def _get_description(self) -> str:
		return translate(super()._get_description()) or ""


class SarListItem(sysListView32.ListItem):
	"""A row of a SAR list: column headers and fixed values (Playback, Yes...) are translated."""

	@override
	def _get_name(self) -> str:
		# Single-column fallback of ListItem: the row name is the plain MSAA name.
		# NVDA's _get_name is untyped.
		return translate(cast(str | None, super()._get_name())) or ""

	@override
	def _getColumnContent(self, column: int) -> str | None:
		return translate(super()._getColumnContent(column))

	@override
	def _getColumnHeader(self, column: int) -> str | None:
		return translate(super()._getColumnHeader(column))


class SarEndpointItem(SarListItem):
	"""A row of the SAR endpoint list.

	SAR does nothing when Enter is pressed on it, so Windows presses the default button, Configure,
	which opens the control panel of the hardware driver. Enter explains what to do instead.
	"""

	__gestures = {"kb:enter": "explainEdit", "kb:numpadEnter": "explainEdit"}

	def script_explainEdit(self, gesture: inputCore.InputGesture) -> None:
		ui.message(
			# Translators: spoken when Enter is pressed on an endpoint in SAR, which cannot edit endpoints.
			_("SAR cannot edit an endpoint. To change it, remove it and add it again."),
		)


class GlobalPlugin(globalPluginHandler.GlobalPlugin):
	"""Fixes the SAR property sheet when it opens, in any process."""

	def __init__(self) -> None:
		super().__init__()
		# A SAR window may already be open, for instance after reloading plugins.
		self.fixWindow(api.getForegroundObject())

	@override
	def chooseNVDAObjectOverlayClasses(self, obj: NVDAObject, clsList: list[type[NVDAObject]]) -> None:
		hwnd: int = getattr(obj, "windowHandle", 0)
		if not hwnd or not ownedBySar(hwnd):
			return
		if sysListView32.ListItem in clsList:
			# Not SarObject: its value and description would bring back the English MSAA description,
			# which ListItem hides because the row name already reads every column.
			isEndpoint = controlID(obj) == ENDPOINT_LIST_ID
			clsList.insert(0, SarEndpointItem if isEndpoint else SarListItem)
			return
		clsList.insert(0, SarObject)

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
