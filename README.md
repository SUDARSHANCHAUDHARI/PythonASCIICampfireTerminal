# PythonASCIICampfireTerminal

**Web version:** https://campfire-three.sudarshantechlabs.com

![License: MIT](https://img.shields.io/badge/license-MIT-green) ![Python 3](https://img.shields.io/badge/python-3-blue) ![Terminal](https://img.shields.io/badge/platform-terminal-lightgrey)

> A campfire in a forest clearing under a sky full of stars, drawn in coloured ASCII letters right in your terminal. The flames dance, sparks rise and fade, the Milky Way turns slowly overhead and now and then a shooting star crosses the sky.

PythonASCIICampfireTerminal is the terminal version of the ASCII campfire. A fire burns in a ring of stones in a clearing, with a tent on the left, a log to sit on in front and a line of pines behind. The flames are white-yellow in the core, orange further out and red at the tips; sparks fly up and smoke drifts off with the wind. Left alone, the fire burns down to embers. Click the fire to add a log and it flares up with a burst of sparks; click the sky for a shooting star. It is a single Python file with no dependencies, for anyone who wants a quiet fire in a terminal window.

## Screenshots

![PythonASCIICampfireTerminal screenshot 1](screenshots/screenshot-1.jpg)
![PythonASCIICampfireTerminal screenshot 2](screenshots/screenshot-2.jpg)
![PythonASCIICampfireTerminal screenshot 3](screenshots/screenshot-3.jpg)
![PythonASCIICampfireTerminal screenshot 4](screenshots/screenshot-4.jpg)
![PythonASCIICampfireTerminal screenshot 5](screenshots/screenshot-5.jpg)

## Overview

`campfire.py` runs the same seeded simulation as the three.js twin, [ThreeJSASCIICampfire](https://github.com/SUDARSHANCHAUDHARI/ThreeJSASCIICampfire), ported line for line, so the fire, every spark, the smoke, the stars and the shooting stars come out the same in both. It paints the clearing with the same maths as the page's shader, one character per terminal cell, in 24-bit colour. The ground and the trees do not move, so they are worked out once per terminal size; the Milky Way turns slowly, so a few rows of it are brought up to date each frame; and each frame adds the firelight and the moving things.

## Features

- **The fire**: seven tongues of flame that dance and lean with the wind, white-yellow in the core, then orange, then red at the tips, over logs that char black and glow through their cracks, and embers pulsing in the ashes.
- **Burning down**: with no new wood the fire shrinks from a full blaze to low flames to glowing embers over about three minutes, and its light on the clearing dims and turns redder.
- **Add a log**: click the fire or press `L`. The fire flares, a fresh log lands on it and a burst of sparks flies up. Once the fire is full, a log is refused.
- **Sparks** that rise, wander and fade, and **smoke** that drifts up and away with the wind.
- **Wind** in three strengths: calm, a breeze (the default) and gusty, which lean the flames, sparks and smoke.
- **The night sky**: twinkling stars and a Milky Way with a dark dust lane, turning slowly. **Shooting stars** every 9 to 20 seconds; click the open sky or press `T` for one now.
- A ring of stones, a tent with a lantern inside, a log bench, grass and bare earth around the fire, and two rows of pines behind the clearing.
- A status line such as `campfire · breeze · fire burning 87% · logs 4 · sparks 29 · next shooting star in 4 s`.
- Follows the terminal size and starts the night again on resize, down to a 40 × 16 minimum.
- A snapshot mode (`--at`) that prints one plain-text frame and exits, with the size settable through `COLUMNS` and `LINES`.

## Usage

```sh
git clone https://github.com/SUDARSHANCHAUDHARI/PythonASCIICampfireTerminal.git
cd PythonASCIICampfireTerminal
python3 campfire.py
```

The clearing fills the terminal and follows it when you resize the window. Shrink the terminal font (`Cmd -`) for a more detailed scene. Quit with `Q`, `Esc` or `Ctrl-C`; the terminal is restored on the way out.

## Keys

- Mouse click: on the fire, add a log; in the open sky, start a shooting star there
- `W` calm / breeze / gusty
- `L` add a log
- `T` shooting star
- `Space` pause and resume
- `R` restart the night
- `Q` or `Esc` quit

## Options

- `--wind {calm,breeze,gusty}`: the starting wind (default `breeze`).
- `--at T` prints one plain-text frame (no colour codes) at `T` seconds and exits. Handy for a quick look or a test:

  ```sh
  python3 campfire.py --at 20
  python3 campfire.py --wind gusty --at 20
  ```

- The frame size follows the terminal. Set `COLUMNS` and `LINES` to pick a size, for example `COLUMNS=100 LINES=34 python3 campfire.py --at 20`. The smallest size is 40 × 16.

## Requirements

- Python 3, standard library only. Nothing to install.
- A terminal with truecolor (24-bit) support, such as iTerm2, Kitty, WezTerm or Windows Terminal.
- The keys and the mouse need a POSIX terminal (macOS or Linux). Elsewhere the night plays without controls.

## How It Works

- **Simulation.** `make_sim`, `step_sim` and `poke` are a line-for-line port of the three.js page's simulation: the same mulberry32 generator, integer hash and value noise, the same constants, the same order of steps and random draws, and the same drawing code. The view is 60 units tall and every part of the scene stands at a fraction of its width; a terminal cell is treated as twice as tall as it is wide.
- **Static cells.** For each terminal size, `Canvas` works out once what the page's shader paints in every cell: the sky, the tree line and undergrowth, the grass, earth and ash, and how strongly the firelight reaches each cell. The two big framing pines are stamped into their cells once too. The Milky Way is kept per sky cell and refreshed three rows a frame, since it turns very slowly.
- **Each frame.** `render()` adds the firelight at its current strength and colour and the Milky Way; then draws the stars and shooting stars, the tent, stones, logs and bench, the smoke as a soft glow, the framing pines, the fire (the brightest point in a cell wins, so the flames keep their core), and the soft glow over it. Each cell's letter is picked by its brightest channel from ` .,:-~=+*vxo%#&W@`. At 160 × 47 a frame takes about 20 ms.
- **Timings.** A full fire burns down to embers in about three minutes; a log's flare fades over 1.6 seconds; the first shooting star comes after 4 to 9 seconds, then one every 9 to 20.

## Tech Stack

- **Language**: Python 3, standard library only — no `pip install`, no `requirements.txt`
- **Rendering**: 24-bit ANSI escape codes, one character per terminal cell, chosen by brightness from ` .,:-~=+*vxo%#&W@`
- **Input**: `termios` and `tty` for cbreak-mode keys and SGR mouse reports, both optional — without them (Windows) the night plays without controls
- **Maths**: hash, value noise, tree line, Milky Way and ground shading ported from the three.js twin's simulation and shader
- **Build**: none

## License

MIT © 2026 Sudarshan Kishor Chaudhari (SudarshanTechLabs) — see [LICENSE](LICENSE).

---

## About

I'm Sudarshan Kishor Chaudhari, a Senior Quality Engineer, Test Automation specialist, and AI systems builder based in Bangkok, Thailand.

I have 13+ years of experience in software quality engineering, working across SaaS, fintech, gaming, web, mobile, cloud, and digital signage platforms. My background combines hands-on test automation with QA leadership, test strategy, CI/CD, release quality, production investigation, and cross-platform validation.

Alongside my professional QA career, I run [SudarshanTechLabs](https://sudarshantechlabs.com/), my independent engineering and product lab where I design, build, test, and ship software across Android, web, AI, cybersecurity, developer tooling, and cross-platform applications.

### What I work on

- ⚙️ **Quality Engineering & Test Automation** — Playwright, Selenium, Cypress, Appium, API testing, automation frameworks, end-to-end testing, CI/CD, release gates, GitHub Actions, risk-based testing, and production validation
- 🤖 **AI Systems & Automation** — AI agents, multi-agent orchestration, MCP servers, AI-assisted QA, prompt tooling, developer workflows, automation systems, and Claude Code plugins
- 📱 **Mobile & Cross-Platform Applications** — Android applications built with Kotlin and Jetpack Compose, Google Play releases, automated build and publishing pipelines, and cross-platform development spanning iOS, web, Windows, and macOS
- 🌐 **Web Applications & Platforms** — Full-stack applications using Next.js, TypeScript, Firebase, Cloudflare, REST APIs, and modern web infrastructure
- 🛠️ **Developer Tooling & CLI Engineering** — Rust, Python, TypeScript, CLI utilities, multi-repository tooling, build automation, release tooling, and engineering productivity systems
- 🛡️ **Cybersecurity & Observability** — Threat detection, log analysis, security auditing, vulnerability assessment, monitoring, and security-focused developer tools
- 📺 **Digital Signage & Device Platforms** — Content validation, playback testing, device compatibility, production investigation, monitoring, and QA across diverse hardware and operating-system environments

My work sits at the intersection of quality engineering, automation, AI, and software development. I approach products with a QA mindset from the beginning: understanding failure modes, designing for testability, automating repetitive work, and building release confidence into the engineering process.

Through SudarshanTechLabs, I also build products and tools from idea to production, covering architecture, development, testing, CI/CD, release automation, monitoring, and ongoing maintenance.

🌐 [sudarshantechlabs.com](https://sudarshantechlabs.com/) · 💼 [LinkedIn](https://linkedin.com/in/sudarshan-chaudhari) · 🐙 [GitHub](https://github.com/SUDARSHANCHAUDHARI) · ✉️ [sunny.sudarshan@gmail.com](mailto:sunny.sudarshan@gmail.com)
