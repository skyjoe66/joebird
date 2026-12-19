# JoeBird

A bird picture frame that draws every bird it hears.

A microphone listens. [BirdNET-Go](https://github.com/tphakala/birdnet-go)
names what it hears. The frame renders each species as a nineteenth-century
natural-history plate - engraved line, hand-tinted, on ivory paper - on an
e-ink panel in a picture frame, or on any screen. And when it hears a bird it
has no plate for, it makes one: fetched from a shared library if another
frame has already drawn it, generated with your own OpenAI key if not. Every
picture on the glass was made the same way, so they hang together as one
sheet.

> Built on **[Fugleramme](https://github.com/arnegiacomo/fugleramme)** by
> Arne Giacomo Munthe-Kaas: the frame, the renderer, the admin page and the
> install are his, MIT licensed, and this repository stays a fork so his fixes
> keep flowing in. Fugleramme ships hand-cut historical plates for Northern
> Europe; JoeBird is for everywhere else.

## How it works

```
 USB mic ──▶ BirdNET-Go ──▶ the frame ──▶ e-ink panel / kiosk
  (detector, :8090)         (renders :8080)
                  │              ▲
                  │   heard,     │ installs, redraws
                  ▼   undrawable │
              the bot ──▶ shared library? ──▶ generate ──▶ cut out ──▶ check ──▶ send
              (birdart)     (fetch, free)     (OpenAI)     (halo)   (claude -p)  (library)
```

1. **The detector** hears a bird and records it. Its own range filter, set by
   the board's latitude and longitude, decides which species are plausible.
2. **The frame** polls the detector, matches each species to a plate in
   `assets/artwork/library/`, packs them onto one page and redraws when the
   birds change. Species with no plate are left off.
3. **The bot** polls the same detector. For a species with no plate it first
   asks the [shared library](https://github.com/skyjoe66/joebird-library) -
   plates other frames have generated, downloaded and hash-checked, no token
   spent. Only on a miss does it generate one, cut the paper away, halo it to
   match the page, have `claude -p` confirm it is that bird with a properly
   formed head, and install it. The frame shows *Building Image of Current
   Species* meanwhile, then redraws. A new species takes about a minute.
4. **The library** gets the new plate back, if you let it: the bot opens the
   pull request itself, and the library merges it without anyone pressing a
   button.

The library starts with whatever it holds and grows as birds are heard. One
folder, one style, nothing to pick.

## One board or two

Everything can live on one Raspberry Pi behind the picture. When the picture
has to hang where a microphone hears nothing, split it:

```
 listening station                         frame
 (any Linux board, by a window)            (Raspberry Pi, behind the picture)

 USB mic ──▶ BirdNET-Go :8090  ◀── Wi-Fi ──  the frame :8080, the bot, Apache :80
```

- **The listening station** runs BirdNET-Go in Docker and nothing else. It
  does not have to be a Pi: an x86 mini PC on Ubuntu Server works.
- **The frame** renders, runs the bot and serves the web pages. It reads the
  station's detections over the network and needs no microphone.

The write-heavy work - BirdNET-Go's database and sound clips - stays on the
station, which is kind to an SD card in the frame.

## Hardware

A Raspberry Pi 5, an [Inky Impression 13.3"](https://shop.pimoroni.com/products/inky-impression)
(Spectra 6), a USB microphone and an A4 frame. The panel plugs onto the 40-pin
header and is optional: without one the frame runs web-only and any screen on
the network, or one on the Pi's own HDMI port, can show it. Full parts list
and why each part: **[Hardware](docs/hardware.md)**.

> [!WARNING]
> Use the official 27W supply (5.1 V, 5 A). A weaker one logs
> `Undervoltage detected!` and the Pi freezes under load - most readily with an
> NVMe drive attached or a browser on the HDMI port.

## Install

### One board

On the Pi, with the hardware attached:

```bash
curl -fsSL https://raw.githubusercontent.com/skyjoe66/joebird/main/install.sh | bash
```

That asks what this board is, where BirdNET-Go should live and which ports to
use, clones this repository to `~/joebird`, installs the dependencies, and
starts the frame as a service. A fresh system will probably want a reboot.
From a blank SD card, the full **[install guide](docs/install.md)** applies
unchanged.

### A listening station and a frame

The station first, with its microphone plugged in:

```bash
curl -fsSL https://raw.githubusercontent.com/skyjoe66/joebird/main/install.sh | bash -s -- --station
```

It ends by printing its address, e.g. `http://birdstation.local:8090`. Then
the frame, on the Pi: run the installer as for one board, answer **Yes, on
another machine** when it asks about BirdNET-Go, and give it that address. The
install guide has the detail under
[A separate listening station](docs/install.md#a-separate-listening-station).

### The bot

On the frame. It needs your OpenAI key, and a way to run `claude`:

```bash
cd ~/joebird/birdart && uv sync
cp .env.example state/joebird.env && chmod 600 state/joebird.env
$EDITOR state/joebird.env            # the keys below; everything else is documented there

sudo cp ../deploy/birdart-*.service /etc/systemd/system/   # edit the paths and User= first
sudo systemctl daemon-reload
sudo systemctl enable --now birdart-overlay birdart-watcher
```

| Setting | What it is for |
| --- | --- |
| `OPENAI_API_KEY` | Drawing a plate. Also settable on the admin page: System, AI images |
| `ANTHROPIC_API_KEY` | The check. [Claude Code](https://claude.com/claude-code) must be installed; with this key it needs no sign-in, which suits a frame nobody logs in to |
| `BIRDART_DETECTOR` | The station's address, on a frame that does not listen itself |
| `BIRDART_AUTO_SEND=1` | Send every plate this frame draws to the shared library |

A plate is never installed unchecked: if `claude` cannot be reached the bot
logs `not installing blind` and counts a failed attempt.

`deploy/` also holds the Apache site that puts the bot's banner in front of
the frame on port 80, and `kiosk.sh`, which opens Chromium full-screen on a
desktop Pi. The bot restarts the frame after each install, so the user it runs
as needs passwordless `sudo` for that one command.
**[birdart/README.md](birdart/README.md)** covers its commands, settings and
state.

## Where it lives: `site.env`

A board's location, Wi-Fi and address are in one file, so moving house is an
edit and a command:

```bash
cd ~/joebird
cp site.env.example site.env && chmod 600 site.env
$EDITOR site.env
./apply-site.sh --check     # reads it back; changes nothing
./apply-site.sh
```

| Setting | Meaning |
| --- | --- |
| `LATITUDE`, `LONGITUDE` | BirdNET-Go's range filter. The example file lists a few towns |
| `WIFI_SSID`, `WIFI_PASSWORD` | The network to join. Empty leaves the network alone |
| `STATIC_IP`, `GATEWAY`, `DNS` | A fixed address, e.g. `192.168.1.25/24`. Empty takes one from the router |
| `STATION_URL` | Frame only: where the listening station answers |

`apply-site.sh` writes these into BirdNET-Go's config, the frame, the bot and
the Wi-Fi connection, on Raspberry Pi OS (NetworkManager) and Ubuntu Server
(netplan) alike. It never touches Ethernet, so a board on a cable stays
reachable on any network while you change the rest. Each board has its own
`site.env`; it is gitignored, because it holds the Wi-Fi password.

[Moving the frame to another house](docs/operations.md#moving-the-frame-to-another-house)
is the short version.
**[Installing at the Atlanta house](docs/atlanta-install.md)** is one real
move written out in full, with the checks and the fixes.

## Living with it

- **`http://<frame>/`** is the frame, behind Apache; **`/admin`** is the
  settings page: display mode, kiosk size, rotation, how far back to look,
  species names and their language, typeface, and the image keys. All live, no
  restart. Without Apache the same pages are on `:8080`.
- **`http://<station>:8090/`** is BirdNET-Go's own dashboard: detections,
  spectrograms, live audio, its range filter and microphone level.
- **`http://<frame>/birdart/`** is the bot: what it is drawing, what it has
  tried. **`/birdart/gallery`** is every plate it has drawn - reject one with a
  note and it redraws, or send one to the shared library.
- The panel's four buttons cycle display modes, toggle names and rotate.
- **Portrait or landscape** is the Rotation setting on the admin page. An A4
  panel hung upright wants 90 or 270.
- **No panel?** [Showing the frame without the e-ink panel](docs/operations.md#showing-the-frame-without-the-e-ink-panel)
  covers another device's browser and a monitor on the Pi's own HDMI port.

**Cost.** Each species is generated at most once - after that it is in your
library, and if you contribute it, in everyone's. A new species is one or two
image-model calls and as many checks; a check runs on Claude Code's default
model and costs a few cents. A frame that hears forty species in its first
month pays for at most forty, fewer for anything the shared library already
has.

**A bird that never appears.** After three failed attempts the bot parks a
species and stops retrying it. Fix the cause - usually a missing key - then
delete that species from `birdart/state/ledger.json` and it is tried again
the next time it is heard.

## The shared library

[`skyjoe66/joebird-library`](https://github.com/skyjoe66/joebird-library) is
a plain public repository: `index.json` maps a species to its files and their
sha256, and `birds/` holds the plates. A frame reads it over raw GitHub; any
repository with the same layout works in its place (`BIRDART_LIBRARY`).
Everything in it is CC0.

Contributing a bird your frame drew is a pull request, opened by the gallery's
**Send to library** button or, with `BIRDART_AUTO_SEND=1`, by the bot as soon
as the plate is installed. Either needs GitHub's `gh` on the frame, logged in
once as the user the bot runs as:

```bash
sudo apt install gh && gh auth login
```

On a board with no browser, `gh` prints a one-time code, complains that it
cannot open a browser, and waits. Enter the code at
<https://github.com/login/device> on any other device and it finishes.

What happens to the pull request depends on who sent it. One from an account
that can push to the library arrives on a branch of the library itself, and
its `automerge` workflow merges it at once, provided it only adds plates under
`birds/`, then rebuilds the index. One from anybody else arrives from a fork
and waits for the library's owner.

## Run it without a Pi

Everything but the panel, the buttons and the microphone runs on a
workstation:

```bash
uv sync
uv run fugleramme-fake-detector      # stand-in BirdNET-Go on :8090, generated detections
uv run fugleramme-dev                # the frame on :8080, restarts on save
```

`uv run fugleramme-frame --preview out.png` renders the page once and exits.
`uv run fugleramme-check` says whether a real detector answers everything the
frame needs.

To watch the whole path without waiting for a bird, feed a species in by hand.
This writes to BirdNET-Go's database, so run it on the board that listens:

```bash
cd ~/joebird/birdart
FUGLERAMME_DIR=$HOME/joebird python3 -c "from birdart import simulate; simulate.detect('Sitta pusilla')"
FUGLERAMME_DIR=$HOME/joebird python3 -c "from birdart import simulate; simulate.clear_simulated()"
```

The second line removes every simulated detection again and leaves the real
ones alone.

## Layout

```
src/fugleramme/    the frame - upstream's renderer, admin and service; one row hidden
assets/artwork/    library/ - every plate the bot has made, plus five perches for an empty page
birdart/           the bot - watcher, generate, cut-out, check, library client, overlay
deploy/            systemd units, the Apache site, kiosk.sh
detector/          BirdNET-Go, containerised; its config and data stay out of git
install.sh         one-time machine setup, for a frame or a listening station
run.sh             brings a checkout up; re-run after a pull
apply-site.sh      writes site.env - location, Wi-Fi, address - into the system
tools/             add_bird.py (upstream's importer), build_library.py
docs/              the manual: hardware, install, display, operations, troubleshooting
```

## Licensing

The code is **MIT** - Fugleramme's licence, kept, with Arne's copyright
notice as it requires. The generated plates are dedicated to the public
domain under **CC0**; `assets/artwork/library/ATTRIBUTION.md` says exactly
what that dedication can and cannot promise for an AI-generated image. The
five perches are cut from the von Wright brothers' *Svenska Fåglar* and remain
CC BY-SA 4.0.

Fugleramme's own README, with the story of the original frame in a kitchen
window in Bergen, is at [arnegiacomo/fugleramme](https://github.com/arnegiacomo/fugleramme).
