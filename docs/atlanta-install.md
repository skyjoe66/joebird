# Installing at the Atlanta house

Step-by-step instructions for moving the two JoeBird boards onto the Atlanta
network. Everything is already installed on both boards; the only work at the
house is telling each one about its new Wi-Fi and address. Any laptop on the
Atlanta network will do, Windows, Mac or Linux. No SSH key is needed: both
boards accept the `joe` account's password.

Allow about 30 minutes.

## The two boards

| | Listening station | Frame |
| --- | --- | --- |
| Name | `birdstation` | `birdframe` |
| Hardware | Radxa N100, USB microphone | Raspberry Pi 5, Inky e-ink panel |
| System | Ubuntu Server 24.04 | Raspberry Pi OS |
| What it runs | BirdNET-Go (listens, identifies) | The picture, the artwork bot, the web pages |
| Atlanta address | `192.168.1.26` | `192.168.1.25` |
| Wi-Fi interface | `wlp1s0` | `wlan0` |
| Login | `joe` | `joe` |

On both boards JoeBird lives in `~/joebird`, `sudo` asks for no password, and
everything starts by itself at power-on. Both are already set for Atlanta's
coordinates (33.749, -84.388) and the Eastern time zone.

These instructions assume the Atlanta network is `192.168.1.0/24` with the
router at `192.168.1.1`, and that `.25` and `.26` are free. Step 2 shows how to
confirm the router's address.

## Before you leave

These are easier at home, where the boards are already online.

- [ ] **Know the `joe` password** on each board. It is your only way in from
      another computer. Test it from a machine that has no key:
      `ssh -o PubkeyAuthentication=no joe@birdstation.local`
- [ ] **Attach the Inky panel** to the frame's 40-pin header, then
      `sudo systemctl restart fugleramme-frame` and watch it draw.
- [ ] **Enter the OpenAI key**: frame admin page, System, AI images.
- [ ] **Sign Claude in on the frame**: `ssh -t joe@birdframe.local claude`,
      open the link it prints in any browser, paste the code back.
- [ ] **Pack**: both boards, both power supplies, the USB microphone, one
      Ethernet cable, and a laptop.

The key and the Claude sign-in travel with the frame. They can also be done in
Atlanta, once step 4 is finished.

## What you need at the house

- [ ] The Wi-Fi name, exactly as it is spelled, capitals included.
- [ ] The Wi-Fi password.
- [ ] A free Ethernet port on the router or a switch.
- [ ] `.25` and `.26` kept out of the router's hands: reserve them, or shrink
      its DHCP range so it never gives them to something else.

## Step 1: connect to the listening station

Do the station first; the frame needs its new address.

1. Plug the **USB microphone** into the station. It must be in before step 3,
   which refuses to run without one.
2. Plug the station into the router with the Ethernet cable, then into power.
   Wait one minute.
3. From the laptop:

   ```bash
   ssh joe@birdstation.local
   ```

   A laptop that has never seen the board asks whether to trust it. Answer
   `yes`, then give the password.

If `birdstation.local` is not found, open the router's list of connected
devices, find `birdstation` and use the address shown there instead:
`ssh joe@192.168.1.x`. Ethernet always takes an address from the router, so the
board is reachable on any network this way.

## Step 2: confirm the router's address

Still on the station:

```bash
ip route | grep default
```

The address after `via` is the router. If it is not `192.168.1.1`, use what it
shows for `GATEWAY` and `DNS` below, on both boards.

## Step 3: move the station

```bash
cd ~/joebird
nano site.env
```

Set these lines. Leave `LATITUDE`, `LONGITUDE` and `STATION_URL` as they are.

```ini
WIFI_SSID=<the Atlanta Wi-Fi name>
WIFI_PASSWORD=<the Atlanta Wi-Fi password>
STATIC_IP=192.168.1.26/24
GATEWAY=192.168.1.1
DNS=192.168.1.1
```

No quotes, no spaces around `=`, nothing after the value. Save with `Ctrl+O`,
`Enter`, then leave with `Ctrl+X`.

```bash
./apply-site.sh --check     # reads the file back; changes nothing
./apply-site.sh             # applies it, about a minute
```

The second command restarts BirdNET-Go and then joins the Wi-Fi. It ends with
`==> site applied`. Check the Wi-Fi before trusting it:

```bash
ip -br -4 addr show wlp1s0              # should show 192.168.1.26/24
ping -c 3 -I wlp1s0 192.168.1.1         # should get 3 replies
```

Open a **second** terminal on the laptop and confirm the new address answers:

```bash
ssh joe@192.168.1.26
```

Only when that works, unplug the Ethernet cable. Then open
<http://192.168.1.26:8090> in a browser: BirdNET-Go's page should load.

## Step 4: move the frame

Take the same Ethernet cable to the frame, power it, wait a minute, then:

```bash
ssh joe@birdframe.local
cd ~/joebird
nano site.env
```

```ini
WIFI_SSID=<the Atlanta Wi-Fi name>
WIFI_PASSWORD=<the Atlanta Wi-Fi password>
STATIC_IP=192.168.1.25/24
GATEWAY=192.168.1.1
DNS=192.168.1.1
STATION_URL=http://192.168.1.26:8090
```

`STATION_URL` is the line that tells the frame where the station now is. Leave
`LATITUDE` and `LONGITUDE` as they are.

```bash
./apply-site.sh --check
./apply-site.sh
```

This one updates the frame, the artwork bot and the Wi-Fi. Check it:

```bash
ip -br -4 addr show wlan0                                    # 192.168.1.25/24
ping -c 3 -I wlan0 192.168.1.1
curl -s -o /dev/null -w '%{http_code}\n' http://192.168.1.26:8090/   # 200 or 302
```

From a second terminal, `ssh joe@192.168.1.25`. When that works, unplug the
Ethernet cable.

## Step 5: check that it works

In a browser on the laptop:

| Address | What you should see |
| --- | --- |
| <http://192.168.1.25/> | The frame's picture |
| <http://192.168.1.25/admin> | The admin page |
| <http://192.168.1.26:8090> | BirdNET-Go, with live detections |

On the frame, the log should be quiet about the detector:

```bash
journalctl -u fugleramme-frame -n 20 --no-pager
```

`Detector unavailable` means the frame cannot reach the station; see
[If something goes wrong](#if-something-goes-wrong). The line
`Update check failed: HTTP Error 404` is expected and harmless.

For a test that does not wait for a real bird, add one made-up detection on the
**station**:

```bash
cd ~/joebird/birdart
FUGLERAMME_DIR=$HOME/joebird python3 -c "from birdart import simulate; simulate.detect('Cardinalis cardinalis')"
```

A Northern Cardinal appears on the frame at its next refresh, within a few
minutes. It stays in BirdNET-Go's history as one detection.

Finally, pull the power on both boards and plug them back in. Each should be
back at its address within two minutes, with nothing typed.

## Step 6: place them

- **Station**: wherever the microphone hears the garden. A window that opens,
  or the microphone led outside, beats a closed room.
- **Frame**: wherever you want the picture.

Both only need power and Wi-Fi. Check the signal at the final spot:

```bash
nmcli -f IN-USE,SSID,SIGNAL dev wifi | grep '^\*'      # on the frame
iw dev wlp1s0 station dump | grep 'signal avg'          # on the station
```

On the frame, 50 or more is comfortable. On the station, anything from -30 to
-70 dBm is fine; closer to zero is stronger.

## If something goes wrong

**The board did not join the Wi-Fi.** Almost always the name or the password.
Plug the Ethernet cable back in, `ssh joe@<name>.local`, correct `site.env`,
run `./apply-site.sh` again. It is safe to run as often as you like.

**`ssh` says the host identification has changed.** The laptop met a different
device at that address before. Clear the old entry and connect again:
`ssh-keygen -R 192.168.1.26` (or `.25`).

**You cannot reach a board at all.** Plug it into Ethernet and look it up in
the router's device list. Failing that, both boards have HDMI: connect a screen
and a USB keyboard, log in as `joe`, and work from step 3 or 4 directly.

**`apply-site.sh` stops at the mic pre-flight** (station). The microphone is
not plugged in or not seen. Plug it in, check `arecord -l` lists
`USB PnP Sound Device`, and run it again.

**The frame says `Detector unavailable`.** From the frame:
`curl -I http://192.168.1.26:8090/`. No answer means the station is off, off
the Wi-Fi, or `STATION_URL` in the frame's `site.env` is wrong.

**No birds are detected.** On the station: `docker ps` should show `birdnet-go`
as healthy, and `docker logs --tail 50 birdnet-go` shows what it hears. The
microphone level is set in BirdNET-Go's own settings page.

**A new bird shows no artwork.** New plates need the OpenAI key and the Claude
sign-in from [Before you leave](#before-you-leave). Check the bot:
`journalctl -u birdart-watcher -n 50 --no-pager`.

## Useful commands

| To | Board | Command |
| --- | --- | --- |
| Restart the picture | frame | `sudo systemctl restart fugleramme-frame` |
| Restart the artwork bot | frame | `sudo systemctl restart birdart-watcher birdart-overlay` |
| Restart BirdNET-Go | station | `docker restart birdnet-go` |
| Follow the frame's log | frame | `journalctl -u fugleramme-frame -f` |
| Follow BirdNET-Go's log | station | `docker logs -f birdnet-go` |
| Re-apply `site.env` | either | `cd ~/joebird && ./apply-site.sh` |
| Shut down before unplugging | either | `sudo poweroff` |

A copy of this page is on both boards: `less ~/joebird/docs/atlanta-install.md`.
