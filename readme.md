# SAR Access

Makes the configuration window of [Synchronous Audio Router](https://github.com/eiz/SynchronousAudioRouter) (SAR) accessible with NVDA.

The add-on works on the real SAR window, wherever it opens: from REAPER, from another audio program, or from `SarConfigure.exe`.

## Features

* All combo boxes can be reached with Tab.
* Unnamed lists and fields get a name.
* List rows are read in full.
* Everything NVDA reads is translated.
* Delete or Alt+R on a row of the endpoint or application list removes it. After a removal, NVDA says what was removed and puts the focus back on the list.
* The Channel count field accepts only digits. If it is empty, not a number, or not from 1 to 32, OK is refused with a warning: SAR would crash, and the audio program with it, or its endpoints would stop working.
* The endpoint name is limited to 63 characters. A longer name would crash the audio program.
* Enter on an endpoint explains how to change it, and that the channels of the endpoints after it shift in REAPER.
* On the Applications tab, the check box says that it must be checked to use the application list.

## Requirements

* NVDA 2026.1 or later.
* Synchronous Audio Router 0.13.2.
