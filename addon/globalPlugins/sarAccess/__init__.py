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
import core
import globalPluginHandler
import inputCore
import ui
from logHandler import log
from NVDAObjects import NVDAObject
from NVDAObjects.IAccessible import getNVDAObjectFromEvent  # pyright: ignore[reportUnknownVariableType]
from NVDAObjects.IAccessible import sysListView32
from winBindings import user32

# Outside an add-on package (NVDA's developer scratchpad), keep NVDA's own translations.
with contextlib.suppress(addonHandler.AddonError):
	addonHandler.initTranslation()

GWL_STYLE = -16
GWL_ID = -12
WS_TABSTOP = 0x00010000
ES_NUMBER = 0x2000
GA_PARENT = 1
GA_ROOT = 2
GW_OWNER = 4
OBJID_CLIENT = -4
WM_COMMAND = 0x0111
LVM_GETNEXTITEM = 0x100C
LVNI_SELECTED = 2
WM_GETTEXT = 0x000D
WM_GETTEXTLENGTH = 0x000E
EM_LIMITTEXT = 0x00C5
IDOK = 1
IDCANCEL = 2

#: Titles of the SAR windows: the property sheet and its two detail dialogs.
SAR_TITLES = ("Synchronous Audio Router", "Endpoint Details", "Application Details")
#: Title of the SAR dialog that adds an endpoint.
ENDPOINT_DETAILS_TITLE = "Endpoint Details"
#: Combo boxes that SAR creates without WS_TABSTOP:
#: hardware driver (1001), endpoint type (1103), application details (1320 to 1325).
COMBO_IDS = frozenset({1001, 1103, *range(1320, 1326)})
#: The Name field of Endpoint Details.
NAME_ID = 1101
#: Longest endpoint name, in UTF-16 code units. SAR copies the name with wcscpy_s into a buffer of
#: MAX_ENDPOINT_NAME_LENGTH + 1 characters (sar.h): a longer name ends the audio program.
MAX_NAME_LENGTH = 63
#: The Channel count field of Endpoint Details. SAR reads it with std::stoi, which throws
#: when the text is empty, not a number or too large, and the exception crashes the audio program.
CHANNEL_COUNT_ID = 1105
#: Largest value std::stoi accepts (a 32-bit int).
STOI_MAX = 2**31 - 1
#: Most channels the SAR driver accepts for an endpoint (SAR_MAX_CHANNEL_COUNT, sar.h). Above it,
#: the driver refuses the endpoint and SAR stops creating the endpoints (SarClient::createEndpoints).
MAX_CHANNEL_COUNT = 32
#: The endpoint list of the Endpoints tab.
ENDPOINT_LIST_ID = 1004
#: The application list of the Applications tab.
APPLICATION_LIST_ID = 1202
#: The check box that enables the application list.
ENABLE_ROUTING_ID = 1200
#: For each list, its Remove button and the column (one-based) that holds the row name.
REMOVABLE_LISTS: dict[int, tuple[int, int]] = {
	ENDPOINT_LIST_ID: (1006, 3),
	APPLICATION_LIST_ID: (1204, 1),
}
#: The list of each Remove button.
REMOVE_BUTTONS = {button: listID for listID, (button, _column) in REMOVABLE_LISTS.items()}

#: Names for the SAR controls that have none, by control ID, with the role the control must have.
#: Windows cannot link these controls to their label, so NVDA reads them without a name.
CONTROL_NAMES: dict[int, tuple[controlTypes.Role, str]] = {
	# Translators: name of the endpoint list in the Endpoints tab of SAR.
	ENDPOINT_LIST_ID: (controlTypes.Role.LIST, _("Windows Audio Devices")),
	# Translators: name of the application list in the Applications tab of SAR.
	1202: (controlTypes.Role.LIST, _("Applications")),
	# Translators: name of the Name field in the Endpoint Details dialog of SAR.
	NAME_ID: (controlTypes.Role.EDITABLETEXT, _("Name")),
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


def styleFix(hwnd: int) -> int:
	"""The style bits that the SAR control hwnd lacks, or 0 if it lacks none."""
	className = windowString(user32.GetClassName, hwnd)
	controlId = user32.GetWindowLong(hwnd, GWL_ID)
	if className == "ComboBox" and controlId in COMBO_IDS:
		return WS_TABSTOP
	if className == "Edit" and controlId == CHANNEL_COUNT_ID:
		# Digits only: Windows refuses letters as they are typed.
		return ES_NUMBER
	return 0


def fixStyles(dialog: int) -> int:
	"""Adds the missing style bits to the SAR controls inside dialog. Returns how many were changed."""
	changed = 0

	def visit(hwnd: int, _lParam: int) -> bool:
		nonlocal changed
		fix = styleFix(hwnd)
		if fix:
			style = user32.GetWindowLong(hwnd, GWL_STYLE)
			if style & fix != fix:
				user32.SetWindowLong(hwnd, GWL_STYLE, style | fix)
				changed += 1
		return True

	# EnumChildWindows also visits the controls of the property sheet pages.
	user32.EnumChildWindows(dialog, user32.WNDENUMPROC(visit), 0)
	return changed


def findControl(dialog: int, controlId: int) -> int:
	"""The window of the control controlId inside dialog, or 0 if there is none."""
	found = 0

	def visit(hwnd: int, _lParam: int) -> bool:
		nonlocal found
		if user32.GetWindowLong(hwnd, GWL_ID) == controlId:
			found = hwnd
			return False
		return True

	user32.EnumChildWindows(dialog, user32.WNDENUMPROC(visit), 0)
	return found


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


def windowOf(obj: NVDAObject | None) -> int:
	"""The window of obj, or 0 if obj has none."""
	return getattr(obj, "windowHandle", 0)


def controlID(obj: NVDAObject) -> int:
	"""The control ID of the window of obj, or 0 if obj has no window."""
	hwnd = windowOf(obj)
	return user32.GetWindowLong(hwnd, GWL_ID) if hwnd else 0


def objectOfWindow(hwnd: int, childID: int = 0) -> NVDAObject | None:
	"""The NVDA object of the window hwnd, or of its child childID (one-based), or None."""
	if not hwnd:
		return None
	# getNVDAObjectFromEvent is untyped.
	return cast(NVDAObject | None, getNVDAObjectFromEvent(hwnd, OBJID_CLIENT, childID))


def sarControlName(obj: NVDAObject) -> str | None:
	"""The name to give obj if it is one of the unnamed SAR controls, otherwise None."""
	entry = CONTROL_NAMES.get(controlID(obj))
	# The role check leaves out the rows of the lists, which share the window of their list.
	if entry is None or obj.role != entry[0]:
		return None
	return entry[1]


#: Time, in milliseconds, to wait for a focus event before speaking a message anyway.
FOCUS_TIMEOUT = 500
#: Time, in milliseconds, that SAR gets to remove a row before the focus goes back to the list.
REMOVE_DELAY = 100


class FocusAnnouncer:
	"""Moves the focus, then speaks a message once NVDA has announced the new focus.

	Speaking right away would not work: announcing the new focus cuts the message off.
	"""

	def __init__(self) -> None:
		super().__init__()
		self.message: str | None = None

	def moveFocusAndSpeak(self, target: NVDAObject | None, message: str) -> None:
		if target is None or windowOf(api.getFocusObject()) == windowOf(target):
			# The focus does not move, so no focus event will cut the message off.
			ui.message(message)
			return
		self.message = message
		target.setFocus()
		# In case no focus event comes.
		core.callLater(FOCUS_TIMEOUT, self.speak)  # pyright: ignore[reportUnknownMemberType]

	def speak(self) -> None:
		"""Speaks the waiting message, if any."""
		if self.message:
			ui.message(self.message)
			self.message = None


announcer = FocusAnnouncer()


def windowText(hwnd: int) -> str:
	"""The text of the control hwnd, even in another process, such as what was typed in an edit field."""
	length: int = user32.SendMessage(hwnd, WM_GETTEXTLENGTH, 0, 0)
	buf = ctypes.create_unicode_buffer(length + 1)
	_ = user32.SendMessage(hwnd, WM_GETTEXT, len(buf), ctypes.addressof(buf))
	return buf.value


def crashWarning() -> str:
	"""The sentence that follows the warning about a field of Endpoint Details that SAR cannot read."""
	# Translators: spoken after a warning about a field of the Endpoint Details dialog of SAR.
	return _("Otherwise SAR crashes, and the audio program with it.")


def endpointDetailsProblem(dialog: int) -> tuple[int, str] | None:
	"""The first field of the Endpoint Details dialog that SAR cannot use, with the message that says why.

	None if both fields are fine.
	"""
	name = findControl(dialog, NAME_ID)
	# Windows counts UTF-16 code units: a character outside the BMP, such as an emoji, counts twice.
	if name and len(windowText(name).encode("utf-16-le")) // 2 > MAX_NAME_LENGTH:
		# Translators: spoken when OK is pressed in Endpoint Details of SAR and the name is too long.
		message = _("The name can have at most {count} characters.").format(count=MAX_NAME_LENGTH)
		return name, f"{message} {crashWarning()}"
	field = findControl(dialog, CHANNEL_COUNT_ID)
	if not field:
		return None
	text = windowText(field).strip()
	if not (text.isascii() and text.isdigit() and int(text) <= STOI_MAX):
		# Translators: spoken when OK is pressed in Endpoint Details of SAR and Channel count is not a number.
		message = _("Channel count must be a number from 1 to {max}, such as 2.").format(
			max=MAX_CHANNEL_COUNT,
		)
		return field, f"{message} {crashWarning()}"
	count = int(text)
	if 1 <= count <= MAX_CHANNEL_COUNT:
		return None
	# Translators: spoken when OK is pressed in Endpoint Details of SAR and Channel count is 0 or too large.
	message = _("Channel count must be from 1 to {max}.").format(max=MAX_CHANNEL_COUNT)
	if count > MAX_CHANNEL_COUNT:
		# Translators: spoken after "Channel count must be from 1 to 32" when the number is too large.
		reason = _("Above {max}, the SAR driver refuses the endpoint, and SAR stops creating its endpoints.")
		message = f"{message} {reason.format(max=MAX_CHANNEL_COUNT)}"
	return field, message


def removeSelectedRow(listHwnd: int) -> None:
	"""Presses the Remove button of a SAR list, says what was removed, and puts the focus back on the list.

	Without this, the focus stays on the Remove button, which SAR disables because no row is selected
	any more, and NVDA says nothing.
	"""
	buttonID, nameColumn = REMOVABLE_LISTS[user32.GetWindowLong(listHwnd, GWL_ID)]
	page = user32.GetAncestor(listHwnd, GA_PARENT)
	button = findControl(page, buttonID)
	index: int = user32.SendMessage(listHwnd, LVM_GETNEXTITEM, ctypes.c_size_t(-1).value, LVNI_SELECTED)
	if index < 0 or not button or not user32.IsWindowEnabled(button):
		# Translators: spoken when the user asks to remove a row of a SAR list and no row is selected.
		ui.message(_("No row selected"))
		return
	row = objectOfWindow(listHwnd, index + 1)
	name = row.columnText(nameColumn) if isinstance(row, SarListItem) else None
	# The message a click sends; BN_CLICKED is 0, so the high word of wParam stays 0.
	_posted = user32.PostMessage(page, WM_COMMAND, buttonID, button)
	if name:
		# Translators: spoken when a row of a SAR list is removed; {name} is the name of the row.
		message = _("{name} removed").format(name=name)
	else:
		# Translators: spoken when a row of a SAR list is removed and the row has no name.
		message = _("Removed")
	listObj = objectOfWindow(listHwnd)
	core.callLater(REMOVE_DELAY, announcer.moveFocusAndSpeak, listObj, message)  # pyright: ignore[reportUnknownMemberType]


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
		# SAR disables the application list and its buttons while this box is not checked,
		# so Tab skips them without saying why.
		if (
			controlID(self) == ENABLE_ROUTING_ID
			and self.role == controlTypes.Role.CHECKBOX
			and controlTypes.State.CHECKED not in self.states
		):
			# Translators: description of the check box of the Applications tab of SAR, when it is not checked.
			return _("Check this box to use the application list and its Add button.")
		return translate(super()._get_description()) or ""


class SarRemoveButton(SarObject):
	"""A Remove button of SAR: says what it removed and puts the focus back on the list."""

	__gestures = {"kb:space": "remove", "kb:enter": "remove", "kb:numpadEnter": "remove"}

	def script_remove(self, gesture: inputCore.InputGesture) -> None:
		page = user32.GetAncestor(windowOf(self), GA_PARENT)
		removeSelectedRow(findControl(page, REMOVE_BUTTONS[controlID(self)]))


class SarEndpointDetailsControl(SarObject):
	"""A control of Endpoint Details: Alt+O checks Name and Channel count before SAR reads them.

	A too long name, or a Channel count that is empty, not a number or too large, crash the audio program.
	More than 32 channels stop the SAR endpoints.
	"""

	__gestures = {"kb:alt+o": "confirm"}

	def script_confirm(self, gesture: inputCore.InputGesture) -> None:
		problem = endpointDetailsProblem(user32.GetAncestor(windowOf(self), GA_ROOT))
		if problem is None:
			gesture.send()
			return
		field, message = problem
		announcer.moveFocusAndSpeak(objectOfWindow(field), message)


class SarEndpointConfirmControl(SarEndpointDetailsControl):
	"""A control of Endpoint Details on which Enter presses OK."""

	__gestures = {"kb:enter": "confirm", "kb:numpadEnter": "confirm"}


class SarEndpointOkButton(SarEndpointConfirmControl):
	"""The OK button of Endpoint Details."""

	__gestures = {"kb:space": "confirm"}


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

	def columnText(self, column: int) -> str | None:
		"""The text of the column column (one-based) of this row."""
		return self._getColumnContent(column)


class SarRemovableItem(SarListItem):
	"""A row of the endpoint list or of the application list: Delete and Alt+R remove it."""

	__gestures = {"kb:delete": "remove", "kb:numpadDelete": "remove", "kb:alt+r": "remove"}

	def script_remove(self, gesture: inputCore.InputGesture) -> None:
		removeSelectedRow(windowOf(self))


class SarEndpointItem(SarRemovableItem):
	"""A row of the SAR endpoint list.

	SAR does nothing when Enter is pressed on it, so Windows presses the default button, Configure,
	which opens the control panel of the hardware driver. Enter explains what to do instead.
	"""

	__gestures = {"kb:enter": "explainEdit", "kb:numpadEnter": "explainEdit"}

	def script_explainEdit(self, gesture: inputCore.InputGesture) -> None:
		ui.message(
			" ".join(
				(
					# Translators: spoken when Enter is pressed on an endpoint in SAR, which cannot edit endpoints.
					_("SAR cannot edit an endpoint. To change it, remove it and add it again."),
					# Translators: spoken after "SAR cannot edit an endpoint": a new endpoint goes last.
					_("It then goes to the end of the list."),
					# Translators: spoken after "It then goes to the end of the list". The order of the
					# endpoints is the order of their channels in the audio program.
					_("The REAPER channels of the endpoints after it shift."),
				),
			),
		)


def isEndpointDetails(hwnd: int) -> bool:
	"""Whether hwnd is the Endpoint Details dialog of SAR."""
	return isSarWindow(hwnd) and ENDPOINT_DETAILS_TITLE in windowString(user32.InternalGetWindowText, hwnd)


def overlayClass(obj: NVDAObject, hwnd: int) -> type[NVDAObject]:
	"""The overlay class for obj, an object of a SAR window that is not a list row."""
	controlId = controlID(obj)
	isButton = obj.role == controlTypes.Role.BUTTON
	if isEndpointDetails(user32.GetAncestor(hwnd, GA_ROOT)):
		if controlId == IDCANCEL:
			# Enter on Cancel must cancel; only Alt+O, which presses OK, is checked.
			return SarEndpointDetailsControl
		if controlId == IDOK and isButton:
			return SarEndpointOkButton
		return SarEndpointConfirmControl
	if controlId in REMOVE_BUTTONS and isButton:
		return SarRemoveButton
	return SarObject


class GlobalPlugin(globalPluginHandler.GlobalPlugin):
	"""Fixes the SAR property sheet when it opens, in any process."""

	def __init__(self) -> None:
		super().__init__()
		# A SAR window may already be open, for instance after reloading plugins.
		self.fixWindow(api.getForegroundObject())

	@override
	def chooseNVDAObjectOverlayClasses(self, obj: NVDAObject, clsList: list[type[NVDAObject]]) -> None:
		hwnd = windowOf(obj)
		if not hwnd or not ownedBySar(hwnd):
			return
		if sysListView32.ListItem in clsList:
			# Not SarObject: its value and description would bring back the English MSAA description,
			# which ListItem hides because the row name already reads every column.
			listId = controlID(obj)
			if listId == ENDPOINT_LIST_ID:
				clsList.insert(0, SarEndpointItem)
			elif listId == APPLICATION_LIST_ID:
				clsList.insert(0, SarRemovableItem)
			else:
				clsList.insert(0, SarListItem)
			return
		clsList.insert(0, overlayClass(obj, hwnd))

	def fixWindow(self, obj: NVDAObject | None) -> None:
		# Only window objects have a handle; the others are not SAR dialogs.
		hwnd = windowOf(obj)
		if not hwnd or not isSarWindow(hwnd):
			return
		changed = fixStyles(hwnd)
		if changed:
			log.debug(f"SAR Access: style fixed on {changed} controls in window {hwnd}")
		if isEndpointDetails(hwnd):
			name = findControl(hwnd, NAME_ID)
			if name:
				# Windows then refuses longer text, typed or pasted.
				_limited = user32.SendMessage(name, EM_LIMITTEXT, MAX_NAME_LENGTH, 0)

	def event_foreground(self, obj: NVDAObject, nextHandler: Callable[[], None]) -> None:
		self.fixWindow(obj)
		nextHandler()

	def event_gainFocus(self, obj: NVDAObject, nextHandler: Callable[[], None]) -> None:
		nextHandler()
		# After the new focus is announced, so that it does not cut the message off.
		announcer.speak()
