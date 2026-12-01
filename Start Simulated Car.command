#!/bin/bash
# Runs a fake E70 behind a fake WiFi adapter on this Mac, for practice.
# In Wrenchlight choose "WiFi adapter: BMW direct", address 127.0.0.1, port 35000.
cd "$(dirname "$0")"
python3 -m wrenchlight.simulator --mode bmw-fast --port 35000
