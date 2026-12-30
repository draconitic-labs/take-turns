# Take Turns

Several coding agents on one computer will happily start three builds and a render at the same moment, and then everything stops. `turn` makes the heavy commands wait for each other.

```
$ turn
Running  cargo build --release (~/shop)              4 min  2.1 GB of 4 GB
Running  ffmpeg -i tour.mov tour.mp4 (~/films)        31 s  0.9 GB of 4 GB
Waiting  lake build (~/proofs)                       2 min
2 places, 2 taken. 9.3 GB of memory free.
```

Put it in front of a command:

```
turn cargo build --release
```

The command waits for a free place and enough free memory, first come, first served. Then it runs as usual, with the same output and exit code, and gives way to your other programs.

Each command gets up to 4 GB of memory, or a quarter of what a smaller computer has. Together they get half of the computer's. A command that needs more than its share is stopped before it can bring anything else down:

```
turn: stopped at its limit of 4 GB. To give it more: turn -m 8G cargo build --release
```

That holds for test browsers too. On Linux, Chrome and Electron apps move themselves out of the limits they were started under, even when Playwright or Puppeteer starts them. `turn` brings them back.

## Get it

It's one file, for Linux and macOS, and needs Python 3.9 or newer.

```
curl -fsSL --create-dirs -o ~/.local/bin/turn https://raw.githubusercontent.com/draconitic-labs/take-turns/v0.1.0/turn
chmod +x ~/.local/bin/turn
```

## Make your agents use it

```
turn on
```

This adds a hook to `~/.claude/settings.json`, and to `~/.codex/hooks.json` if you use Codex, which asks you to approve it. When an agent starts a build without `turn`, the command comes back with the right line to run. Your old file stays beside the new one, ending in `.before-turn`. `turn off` takes the hook out.

The hook knows Cargo, Make, Ninja, CMake, Lake, Go, Swift, Xcode, Maven, Gradle, Bazel, Docker, Podman, ffmpeg and Blender. Add your own to `~/.config/turn/heavy`, one to a line:

```
npm run build
python render.py
```

It can't see a build that starts inside a script. Put `turn` in the script.

## Everything it does

```
turn COMMAND...          run it when there's a free place and enough memory
turn -m 8G COMMAND...    let it use up to 8 GB (the usual limit is 4 GB)
turn --now COMMAND...    don't wait for a place, only for memory
turn                     what's running and what's waiting
turn places 3            how many run at once
turn memory 24G          how much they may use together (usually half the computer's)
turn on                  make Claude Code and Codex use turn for builds
turn off                 stop doing that
```

Two commands run at once if you have eight processor cores or more, otherwise one. Cargo, CMake and Make are told to share the cores between them, unless you've set that yourself.

Memory limits need Linux with systemd. On a Mac, or inside an agent's sandbox, `-m` decides when a command may start, but nothing stops it from growing.

Containers also run outside the limit. Give them one of their own: `turn docker build --memory 4g .`

Stopping `turn` stops its command and frees the place. The one exception is `kill -9` on a Mac: the command carries on, without holding a place.

MIT license.
