#!/bin/bash
# emulator with spike capture running and fakereels foreground. Phases: slow (9s dwell), medium (2.5s), fast (0.6s)
sw(){ adb shell input swipe 540 1900 540 500 ${1:-90}; }
echo slow; for i in 1 2 3; do sleep 11; sw 70; done
echo medium; for i in 1 2 3 4 5 6; do sleep 2.5; sw 70; done
echo fast; for i in 1 2 3 4 5 6 7 8; do sleep 0.6; sw 70; done
sleep 8
