"""Text prompts (song title, lyric line, ...) against the two ways Picoware's text screen
has read its key.

Picoware runs an app one tick at a time: it reads the keyboard once, calls the app, then
forgets the key.
- Old text screen (up to Picoware 2.6.0): takes the key from the input manager. An app can
  clear that with input_manager.reset().
- New text screen: takes the key from vm.button. An app cannot clear that, so the Enter
  that opened a prompt is still there for the rest of that tick.
On the PicoCalc the on-screen keyboard is hidden and Enter means "save". SongPad 1.4 drew
the prompt in the tick that opened it, so on the new text screen every prompt saved and
closed at once. These tests keep both working."""
import os, sys, types, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "apps"))


def _stub(name):
    """A stand-in for a picoware module: any name asked of it is a number of its own."""
    mod = types.ModuleType(name)
    seen = {}

    def number(attr):
        if attr.startswith("__"):
            raise AttributeError(attr)
        return seen.setdefault(attr, len(seen) + 1)
    mod.__getattr__ = number
    sys.modules.setdefault(name, mod)
    return sys.modules[name]


for _n in ("picoware", "picoware.system", "picoware.system.vector", "picoware.system.colors"):
    _stub(_n)
buttons = _stub("picoware.system.buttons")

from spad import look  # noqa: E402  (needs the stand-ins above)
from spad.app import App  # noqa: E402


def _draw_prompt(a):
    a.prompts += 1


REAL_PROMPT = look.prompt   # (test_smoke puts it back for its own run)
look.prompt = _draw_prompt  # what it looks like is for the simulator walkthroughs

ENTER, BACK = buttons.BUTTON_CENTER, buttons.BUTTON_BACK


class Input:
    def __init__(self):
        self.button = -1

    def reset(self):
        self.button = -1


class VM:
    def reset_input(self):
        self.input_manager.reset()

    def __init__(self, keyboard):
        self.button = -1
        self.input_manager = Input()
        self.keyboard = keyboard(self)


class TextScreen:
    """Picoware's Keyboard with the on-screen keys hidden: letters are typed, Enter saves,
    Back stops. `key()` says where this version looks for the key."""
    def __init__(self, vm):
        self.vm = vm
        self.reset()

    def reset(self):
        self.title, self.response = "", ""
        self.is_finished = self.stopped = False
        self.drawn = 0

    def run(self, swap=True, force=False, max_characters=0):
        if self.stopped:
            return False
        k = self.key()
        if k != -1 or force:
            if k == BACK:
                self.stopped = True
                return False
            if k == ENTER:
                self.is_finished = True
            elif isinstance(k, str) and (not max_characters or len(self.response) < max_characters):
                self.response += k
            self.drawn += 1
        return True


class OldTextScreen(TextScreen):
    def key(self):
        return self.vm.input_manager.button


class NewTextScreen(TextScreen):
    def key(self):
        return self.vm.button


class Shell:
    """The parts of the app a text prompt uses."""
    ask, run_ask, finish_ask = App.ask, App.run_ask, App.finish_ask

    def __init__(self, vm):
        self.vm = vm
        self.mode = "blades"
        self.prompts = 0
        self.ask_cb = None
        self.ask_new = False
        self.icache = {}
        self.dirty = False
        self.got = []
        self.on_enter = lambda: self.ask("Song title", "", self.got.append, 40)

    def touch(self):
        pass

    def tick(self, key=-1):
        """One pass of Picoware's loop, as view_manager.run() does it."""
        vm = self.vm
        vm.button = vm.input_manager.button = key
        if self.mode == "ask":
            self.run_ask(key)
        elif key != -1:
            vm.input_manager.reset()  # what App.tick does before it handles a key
            if key == ENTER:
                self.on_enter()
        vm.button = -1
        vm.input_manager.reset()


class OnTheOldTextScreen(unittest.TestCase):
    kind = OldTextScreen

    def app(self):  # one app; the class below runs every test again on the new screen
        return [Shell(VM(self.kind))]

    def test_the_enter_that_opens_a_prompt_does_not_save_it(self):
        for a in self.app():
            a.tick(ENTER)
            self.assertEqual((a.mode, a.got), ("ask", []))
            a.tick()
            self.assertEqual((a.mode, a.got), ("ask", []))
            self.assertEqual(a.prompts, 1)  # and it is on the screen

    def test_typing_then_enter_saves_the_text(self):
        for a in self.app():
            a.tick(ENTER)
            for k in (-1, "H", -1, "i", -1):
                a.tick(k)
            self.assertEqual(a.vm.keyboard.response, "Hi")
            a.tick(ENTER)
            self.assertEqual((a.mode, a.got), ("blades", ["Hi"]))

    def test_a_key_pressed_straight_away_is_not_lost(self):
        for a in self.app():
            a.tick(ENTER)
            a.tick("H")  # the very next tick: the prompt has not been drawn before
            a.tick(ENTER)
            self.assertEqual(a.got, ["H"])

    def test_back_leaves_without_saving(self):
        for a in self.app():
            a.tick(ENTER)
            a.tick("x")
            a.tick(BACK)
            self.assertEqual((a.mode, a.got), ("blades", []))
            a.tick(ENTER)  # and the next prompt starts empty
            a.tick()
            self.assertEqual(a.vm.keyboard.response, "")

    def test_rename_starts_with_the_old_text_and_keeps_it_open(self):
        for a in self.app():
            a.on_enter = lambda a=a: a.ask("Song title", "Old name", a.got.append, 40)
            a.tick(ENTER)
            a.tick()
            self.assertEqual((a.mode, a.vm.keyboard.response, a.got), ("ask", "Old name", []))
            a.tick(ENTER)
            self.assertEqual(a.got, ["Old name"])

    def test_a_prompt_opened_by_a_prompt_stays_open(self):
        for a in self.app():
            second = []
            a.on_enter = lambda a=a: a.ask(
                "First", "", lambda t: a.ask("Second", "", second.append, 40), 40)
            a.tick(ENTER)
            a.tick("a")
            a.tick(ENTER)  # saves the first, which opens the second
            a.tick()
            self.assertEqual((a.mode, a.vm.keyboard.title, second), ("ask", "Second", []))
            a.tick("b")
            a.tick(ENTER)
            self.assertEqual((a.mode, second), ("blades", ["b"]))


class OnTheNewTextScreen(OnTheOldTextScreen):
    kind = NewTextScreen


if __name__ == "__main__":
    unittest.main()
