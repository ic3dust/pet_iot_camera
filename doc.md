# 🐾 Pet Detector

**Goal:** Produce an audio signal whenever animal's behavior is unacceptable

**Scripts contributors:** Claude, ChatGPT  
**Scripts learned through:** 70% — bugs are plausible

---

## Overview

The initial idea was to make material and train a new model for that specific goal.

An old unused flash-drive was to serve as the drive for the material folder, where the script saved it to, and another script had to convert `.h264`s to `.mp4`.

---

## Storage / Flash Drive Setup

```bash
lsblk                              # list disk parts on pi
sudo mkdir -p /mnt/videos
sudo mount /dev/sda1 /mnt/videos
mv or cp /home/pi/videos/* /mnt/videos   # may had been the initial default directory,
                                         # but the one used was /dev/sda1 (listed by lsblk)
#          ^^^^^^^^^^^^^^^^
#          save dir
sudo umount /mnt/videos
pkill rpicam
```

---

## Bluetooth

Bluetooth module was supported on current Pi! Big deal for keyboards, speakers and more.

Bluetooth was disabled to save power by default, so to unblock some disabled services necessary (**softblock**):

```bash
rfkill list
rfkill unblock all    # for "bluetooth not ready" err
```

> `rfkill` = "radio frequency kill" → a tool to block/unblock wireless hardware  
> `unblock all` = turns Wi-Fi, Bluetooth, and other radios back on if they were off.

### Bluetooth Connections — Step by Step

```bash
sudo systemctl status bluetooth
```

> **Note:** A script is necessary to save energy, or manually disable Bluetooth before shutdown:

```bash
sudo shutdown -h now

# Disable bluetooth:
sudo systemctl disable bluetooth.service
sudo systemctl stop bluetooth.service

# After boot, re-enable:
sudo systemctl enable bluetooth.service
sudo systemctl start bluetooth.service
```

Then scan and pair:

```bash
bluetoothctl scan on
pair <Device's MAC>
bluetoothctl info "<mac>"
bluetoothctl connect "<mac>"
```

---

## WiFi via Console

```bash
nmcli dev wifi list
nmcli dev wifi connect "ssid" password "pass"
```

---

## SSH Host Key

I tried to reach the RPi via SSH after re-establishing the OS, and what I found out was that the **host key is unique to each OS installation**.

So we remove the private host key from the older connection and resort to a "plain paper" connection:

```bash
ssh-keygen -R "hostname or ip"
# -R = remove hostkey from ssh known_hosts file
```

---

## Convert H264 → MP4

```bash
for f in *.h264; do ffmpeg -framerate 30 -i "$f" -c copy "${f%.h264}.mp4"; done
```

---

## TMUX — Virtual Terminal

To run scripts when the Pi is isolated:

```bash
# Detach (inside tmux):
Ctrl+B, then D

# Reattach (in terminal):
tmux attach

# Kill session:
sudo tmux kill-session -t 0
# -t = target session
```

---

## Audio: SINKS, PulseAudio & PipeWire

**SINKS** = output devices.  
**PulseAudio** = audio handler.  
**PipeWire** = multimedia handler.

These are services (background processes) whose main job is to manage audio. That includes:

- Routing audio to different outputs (HDMI, Bluetooth speakers)
- Mixing audio from multiple applications (play music and system sounds at the same time)
- Per-application volume control (sound mixer)
- Supporting input devices
- Optional advanced features (network audio streaming)

`pactl` is a command-line utility used to control a running PulseAudio sound server:

```bash
pactl info    # info
```

### Media Players: `mpv`, `vlc`

```bash
mpv audio.mp3
vlc audio.mp3
mpv --ao=pulse myaudio.mp3
```

> `--ao=pulse`  
> `--ao` stands for **audio output**.  
> `pulse` tells mpv to send audio through PulseAudio.

---

## IP Confusion

```bash
hostname -I    # actual ip
```

![IP confusion](img/ip_confusion.png)

> ...is neither Pi's IP, nor PC's  
> Won't trust IPs which appear anywhere as long as I use DHCP, so better to find them out manually on both devices.

---

## Result

![Result 27.02.26](img/result_27_02_26.png)

---

_Short superficial docs — I am going to develop all further and with more self involvement._
