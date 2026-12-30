import importlib.machinery, importlib.util, json, os, shutil, signal, subprocess, sys, tempfile, time, unittest
from pathlib import Path

sys.dont_write_bytecode = True
TURN = str(Path(__file__).with_name('turn').resolve())
loader = importlib.machinery.SourceFileLoader('turn', TURN)
turn = importlib.util.module_from_spec(importlib.util.spec_from_loader('turn', loader))
loader.exec_module(turn)
BROWSER = next(filter(None, map(shutil.which, ('google-chrome', 'chromium', 'chromium-browser', 'microsoft-edge', 'brave-browser'))), None)
CAPPED = turn.LINUX and turn.run_quietly('systemd-run', '--user', '--scope', '--quiet', 'true').returncode == 0


class Turns(unittest.TestCase):
    def setUp(self):
        self.home = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.home, True)
        self.env = {k: v for k, v in os.environ.items() if k not in ('TURN', 'XDG_CONFIG_HOME')}
        self.env.update(HOME=str(self.home), TURN_DIR=str(self.home / 'line'))
        self.go('places', '1')
        self.go()

    def go(self, *args, **more):
        return subprocess.run([TURN, *args], env=self.env, cwd=self.home, capture_output=True, text=True, timeout=60, **more)

    def start(self, *args):
        return subprocess.Popen([TURN, '-m', '50M', *args], env=self.env, cwd=self.home, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)

    def until(self, what):
        end = time.time() + 30
        while what not in self.go().stdout:
            self.assertLess(time.time(), end, f'never saw {what}: {self.go().stdout}')
            time.sleep(.1)

    def test_passes_everything_through(self):
        r = self.go('-m', '50M', 'sh', '-c', 'cat; echo err >&2; exit 7', input='hello')
        self.assertEqual((r.returncode, r.stdout, r.stderr), (7, 'hello', 'err\n'))
        self.assertEqual(self.go('no-such-command').returncode, 127)

    def test_first_come_first_served(self):
        jobs = [self.start('sh', '-c', 'echo a >> out; sleep 2; echo a >> out')]
        self.until('Running')
        for i, x in enumerate('bcd'):
            jobs.append(self.start('sh', '-c', f'echo {x} >> out; sleep .3; echo {x} >> out'))
            self.until(f'echo {x} >>')
        self.assertIn('1 place, 1 taken', self.go().stdout)
        errors = [j.communicate(timeout=60)[1] for j in jobs]
        self.assertEqual((self.home / 'out').read_text().split(), list('aabbccdd'))
        self.assertIn('waiting behind sh -c', errors[1])
        self.assertIn('0 taken', self.go().stdout)

    def test_carries_on_without_a_line(self):
        (self.home / 'line').rename(self.home / 'old')
        (self.home / 'line').symlink_to(self.home / 'old')
        r = self.go('-m', '50M', 'echo', 'in')
        self.assertEqual(r.stdout, 'in\n')
        self.assertIn('running without a turn', r.stderr)
        self.assertEqual(self.go().returncode, 1)

    def test_two_places(self):
        self.go('places', '2')
        a, b = self.start('sleep', '3'), self.start('sleep', '3')
        self.until('2 places, 2 taken')
        a.communicate(), b.communicate()

    def test_a_turn_inside_a_turn(self):
        self.assertEqual(self.go('-m', '50M', TURN, 'echo', 'in').stdout, 'in\n')

    def test_place_comes_free_when_killed(self):
        for sig in [signal.SIGTERM] + [signal.SIGKILL] * turn.LINUX:
            j = self.start('sleep', '50')
            self.until('Running')
            time.sleep(1)
            j.send_signal(sig)
            j.communicate(timeout=20)
            self.assertIn('0 taken', self.go().stdout)

    def test_waits_for_promised_memory(self):
        self.go('places', '2')
        self.go('memory', '900G')
        most = f'{turn.available() * 6 // 10 >> 20}M'
        first = subprocess.Popen([TURN, '-m', most, 'sleep', '4'], env=self.env, cwd=self.home)
        self.until('Running')
        self.assertRegex(self.go('-m', most, 'true').stderr, r'of free memory \([\d.]+ [GM]B now\)')
        first.wait()

    @unittest.skipUnless(CAPPED, 'needs a systemd user session')
    def test_limit(self):
        r = self.go('-m', '60M', sys.executable, '-c', 'bytearray(300 << 20)')
        self.assertNotEqual(r.returncode, 0)
        self.assertIn('stopped at its limit', r.stderr)
        self.assertIn('stopped at its limit', self.go('-m', '60M', 'sh', '-c', f"{sys.executable} -c 'bytearray(300 << 20)'; true").stderr)
        self.assertNotIn('.scope', turn.run_quietly('systemctl', '--user', 'list-units', '--all', '--no-legend', f'turn-{os.getpid()}*').stdout)

    # Chrome moves itself out of the space it was started in. Started from inside a script, as Playwright does.
    BROWSE = '''
import pathlib, subprocess, sys, time
page, seconds, browser, profile = sys.argv[1:]
b = subprocess.Popen([browser, '--headless=new', '--no-first-run', '--disable-gpu', '--no-sandbox', '--remote-debugging-port=0',
                      '--user-data-dir=' + profile, page], start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
time.sleep(float(seconds))
for p in pathlib.Path('/proc').glob('[0-9]*'):
    try:
        if ('--user-data-dir=' + profile).encode() in (p / 'cmdline').read_bytes():
            print((p / 'cgroup').read_text().strip().rsplit('/', 1)[-1])
    except OSError:
        pass
b.kill()
'''

    def browse(self, limit, page, seconds):
        return self.go('-m', limit, sys.executable, '-c', self.BROWSE, page, seconds, BROWSER, str(self.home / 'profile'))

    @unittest.skipUnless(CAPPED and BROWSER, 'needs a systemd user session and a browser')
    def test_browser_stays_inside(self):
        spaces = self.browse('900M', 'about:blank', '6').stdout.split()
        self.assertGreater(len(spaces), 4, spaces)
        self.assertEqual(len(set(spaces)), 1, spaces)
        self.assertRegex(spaces[0], r'^turn-')

    @unittest.skipUnless(CAPPED and BROWSER, 'needs a systemd user session and a browser')
    def test_browser_is_limited(self):
        page = 'data:text/html,<script>k=[];setInterval(()=>k.push(new Uint8Array(48<<20).fill(7)),60)</script>'
        r = self.browse('700M', page, '40')
        self.assertIn('stopped at its limit', r.stderr)
        self.assertEqual(r.returncode, 137)

    def test_shared_memory(self):
        self.go('memory', '120M')
        first = self.start('--now', 'sleep', '4')
        self.until('Extra')
        self.assertIn('of the 120 MB shared by sleep 4', self.go('-m', '100M', '--now', 'true').stderr)
        first.communicate()
        self.assertIn('turn memory 1G', self.go('-m', '200M', 'true').stderr)

    def test_now_skips_the_line(self):
        first = self.start('sleep', '4')
        self.until('Running')
        self.assertEqual(self.go('-m', '50M', '--now', 'echo', 'in').stdout, 'in\n')
        self.assertIsNone(first.poll())
        extra = self.start('--now', 'sleep', '4')
        self.until('Extra')
        self.assertIn('1 taken', self.go().stdout)
        first.communicate(), extra.communicate()

    def test_hook(self):
        ask = lambda text: self.go('--hook', input=json.dumps({'tool_name': 'Bash', 'tool_input': {'command': text}}))
        for text, back in {
            'cargo build --release 2>&1 | tail -3': 'cargo build --release',
            'cd x && RUSTFLAGS="-C a" nice -n 15 cargo +nightly test -p y': 'cargo +nightly test -p y',
            'if make -j8; then echo ok; fi': 'make -j8',
            'x=$(cmake --build out)': 'cmake --build out',
            "bash -lc 'cd a; ninja -C out'": 'ninja -C out',
            'ffmpeg -i a.mov b.mp4': 'ffmpeg -i a.mov b.mp4',
            'timeout 60 lake build\necho done': 'lake build',
            '# don\'t\ncargo check': 'cargo check',
        }.items():
            r = ask(text)
            said = json.loads(r.stdout)['hookSpecificOutput']
            self.assertEqual(said['permissionDecision'], 'deny')
            self.assertIn(f' {back}`', said['permissionDecisionReason'])
        for text in ('turn cargo build', f'{TURN} -m 8G make', 'grep -rn "cargo build" .', 'git commit -m "make it"', 'cargo --version',
                     'cargo build --help', 'make clean', 'ffmpeg -i a.mp4 -frames:v 1 a.png', 'echo x > make', "cat > b.sh <<'E'\ncargo build\nE\nls", 'pkill -f "cargo build"', 'ls'):
            self.assertEqual(ask(text).stdout, '', text)
        (self.home / '.config/turn/heavy').write_text('python render.py\n')
        self.assertIn('deny', ask('python render.py --all').stdout)
        self.assertEqual(ask('python other.py').stdout, '')

    def test_on_and_off(self):
        f = self.home / '.claude/settings.json'
        f.parent.mkdir()
        mine = {'model': 'x', 'hooks': {'PreToolUse': [{'matcher': 'Bash', 'hooks': [{'type': 'command', 'command': 'other'}]}]}}
        f.write_text(json.dumps(mine))
        self.go('on'), self.go('on')
        rows = json.loads(f.read_text())['hooks']['PreToolUse']
        self.assertEqual([r['hooks'][0]['command'].split('/')[-1] for r in rows], ['other', 'turn --hook'])
        self.go('off')
        self.assertEqual(json.loads(f.read_text()), mine)
        self.assertEqual(json.loads(f.with_name('settings.json.before-turn').read_text()), mine)


if __name__ == '__main__':
    unittest.main()
