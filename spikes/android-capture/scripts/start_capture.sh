#!/bin/bash
# enable a11y, start capture (taps through consent dialog choosing "Entire screen"; coordinates for 1080x2400 emulator)
adb shell settings put secure enabled_accessibility_services ""; sleep 1
adb shell settings put secure enabled_accessibility_services ai.reframe.spike/ai.reframe.spike.ReelsAccessibilityService
adb shell am start -n ai.reframe.spike/.MainActivity --ez auto true >/dev/null; sleep 3
adb shell input tap 540 1160; sleep 1; adb shell input tap 460 1350; sleep 1; adb shell input tap 893 1700; sleep 3
adb shell am start -n ai.reframe.fakereels/.MainActivity >/dev/null; sleep 2
