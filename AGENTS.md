# PythonASCIICampfireTerminal Repository Instructions

## Scope

PythonASCIICampfireTerminal is a single Python 3 script, `campfire.py`, that draws a campfire in a forest clearing under the stars in the terminal with 24-bit ANSI colour. It uses the standard library only and has no build step. Do not add third-party packages, a framework, a backend or analytics unless the project owner explicitly asks.

## Behavior contracts

- Standard library only. `termios` and `tty` are optional: without them (non-POSIX) the night plays without keyboard or mouse controls.
- The simulation (from `TAU` down to `emit_dynamic`) is a line-for-line port of the `SIM-START` ... `SIM-END` block in the three.js page (`ThreeJSASCIICampfire/index.html`): same constants, same mulberry32 `Rng`, same `hash2` and `vnoise`, same step order, the same order of random draws and the same emitters, so the same seed gives the same fire, sparks, smoke, stars and shooting stars in both. Keep the two in step.
- The view is `WORLD_H` = 60 units tall with y up from the bottom edge, and as wide as the terminal's shape allows; a terminal cell counts as twice as tall as it is wide. Everything in `layout(W)` stands at a fraction of the width, so a resize starts the night again.
- The fire: `fuel` starts at `FUEL_START` = 1 and falls by `(0.003 + 0.004 × fuel)` per second, reaching embers (`EMBER_AT` = 0.12) in about three minutes. `flame_level` follows the fuel, shrinks smoothly to 0 below `EMBER_AT` and adds 0.45 × `flare`.
- A left click is `poke`: on the fire (within `FIRE_HIT` = 8 units) it is `add_log`, which adds `LOG_FUEL` = 0.45 up to `FUEL_MAX` = 1.4, flares, adds a log (at most `MAX_LOGS` = 7) and throws `BURST` = 70 sparks, or says "the fire is full"; in the open sky it starts a shooting star at that point. `L` adds a log and `T` starts a shooting star at random.
- Shooting stars come after 4-9 s, then every 9-20 s. The sky turns at `SKY_RATE` = 0.0025 rad/s around `layout.pole`.
- Wind: `calm`, `breeze` (default) or `gusty` (`WIND` = target wind, gust strength). The wind eases toward the new mode; flames lean with it and sparks and smoke drift with it.
- Rendering ports the page's ground shader (`terrain`). Everything that never moves is computed once per terminal size in `Canvas`: each cell's base colour, its fire-light weights, which cells are open sky, and the two framing pines stamped into cells. The Milky Way (`sky_band`) is kept per sky cell and `refresh_sky` brings `SKY_ROWS_PER_FRAME` = 3 rows up to date each frame. Each frame adds the firelight (`fire_light` × `fire_tint`) and the band, then layers 0 (stars, shooting stars) and 1 (tent, stones, logs, bench) put into cells, 2 (smoke) as additive glow, the static pine stamp, 4 (embers, flames, sparks: the brightest point in a cell wins) and 5 (additive glow).
- The glyph comes from the brightest channel over the 17-glyph ramp ` .,:-~=+*vxo%#&W@`, the same rule as the ASCII koi pond.
- `--at T` runs the night from 0 to T seconds in 1/30 s steps and prints one plain-text frame (no escape codes) plus the status line, sized to the terminal (`COLUMNS` and `LINES` win), and exits 0. `--wind` sets the start.
- The live view needs at least 40 × 16; below that it shows "Make the terminal at least 40x16." instead of drawing.
- On every exit (`Q`, `Esc`, Ctrl+C or an error) the terminal is restored: input mode, mouse reporting off, cursor shown, alternate screen left.
- Change the look only when the project owner asks, one part at a time.

## Verification

Byte-compile the script and print snapshots before committing:

```sh
python3 -m py_compile campfire.py
COLUMNS=100 LINES=34 python3 campfire.py --at 20                  # exit 0: 33 rows of 100 characters, then "campfire · breeze · fire burning 87% · logs 4 · sparks N · next shooting star in N s ..."
COLUMNS=100 LINES=34 python3 campfire.py --wind gusty --at 20     # exit 0: the gusty night, "campfire · gusty · ..."
COLUMNS=30 LINES=10 python3 campfire.py --at 1                    # exit 0: "Make the terminal at least 40x16."
```

`py_compile` writes `__pycache__/`, which Git ignores. If the simulation changes, make the same change in the three.js page and compare the two: build `make_sim(aspect, seed, wind)` here and `makeSim(aspect, seed, wind)` there for each wind and a few aspects and seeds, step both at 1/30 s with an added log, a shooting star from a click in the sky, a refused log and a wind change on the way, and compare the fire, sparks, smoke, stars, shooting stars, the emitted points (static and moving), the Milky Way band and the status text: the numbers must agree to about 1e-12 and the strings exactly.

A frame must render well under 100 ms at 160 × 48. The live view, colours, keys and mouse only show in a real terminal, so ask the owner to run `python3 campfire.py` and confirm. Do not use screenshots or recordings unless the project owner explicitly authorizes that exact action in the current request.

## Repository safety

- Use `SUDARSHANCHAUDHARI <sunny.sudarshan@gmail.com>` for Git operations.
- Stage files explicitly; do not use `git add .`.
- Never commit `.env*`, credentials, private keys, host-local state, or generated caches.
- This repository is **public**: the project owner approved public visibility on 2026-12-05. Everything committed here is world-readable, so never add anything that should not be.
- Do not add GitHub Actions workflows.
