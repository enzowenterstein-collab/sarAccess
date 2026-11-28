# SAR Access: makes the Synchronous Audio Router configuration window accessible.
# Copyright (C) 2026 Enzo
# This file is covered by the GNU General Public License version 2.
# See the file COPYING.txt for more details.

import addonHandler
import globalPluginHandler

addonHandler.initTranslation()


class GlobalPlugin(globalPluginHandler.GlobalPlugin):
	"""Fixes the SAR property sheet when it opens, in any process."""
