import os
import pickle

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
LEVELS_DIR = os.path.join(BASE_DIR, "levels")
INDEX_FILE = os.path.join(LEVELS_DIR, "index.txt")
RECORDS_FILE = os.path.join(BASE_DIR, "records.txt")
SAVE_FILE = os.path.join(BASE_DIR, "savegame3.pkl")

DIRECTIONS = {"w": (0, -1), "s": (0, 1), "a": (-1, 0), "d": (1, 0)}

PLAYER_ICON = "😎"
EFFECT_ICON = "✨"
HELP = ("Собери все ключи и дойди до 🏁. Ходи: W A S D + Enter "
        "(p — сохранить, l — загрузить, q — выход). Осторожно: 🔥 ранит!")


class Point:
    def __init__(self, x, y):
        self._x = x
        self._y = y

    @property
    def x(self):
        return self._x

    @property
    def y(self):
        return self._y

    def __add__(self, other):
        dx, dy = other
        return Point(self._x + dx, self._y + dy)

    def __eq__(self, other):
        if not isinstance(other, Point):
            return NotImplemented
        return (self._x, self._y) == (other._x, other._y)

    def __hash__(self):
        return hash((self._x, self._y))

    def __lt__(self, other):
        if not isinstance(other, Point):
            return NotImplemented
        return (self._y, self._x) < (other._y, other._x)

    def __iter__(self):
        yield self._x
        yield self._y

    def __repr__(self):
        return f"Point({self._x}, {self._y})"

    def __str__(self):
        return f"({self._x}, {self._y})"


class Collectable:
    points = 0

    def on_enter(self, game):
        game.player.add_score(self.points)
        game.field.replace(self.pos, Floor(self.pos))
        super().on_enter(game)


class Dangerous:
    damage = 1

    def on_enter(self, game):
        game.player.hurt(self.damage)
        super().on_enter(game)


class Cell:
    symbol = None
    icon = "⬜"
    name = "клетка"
    passable = True
    blocked_message = "Туда нельзя"
    points = 0
    required = False

    registry = {}
    created = 0

    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)
        if cls.__dict__.get("symbol"):
            Cell.registry[cls.symbol] = cls

    def __init__(self, pos):
        self._pos = pos
        Cell.created += 1

    @classmethod
    def create(cls, symbol, pos):
        if symbol not in cls.registry:
            raise ValueError(f"Неизвестный символ уровня: {symbol!r}")
        return cls.registry[symbol](pos)

    @property
    def pos(self):
        return self._pos

    def can_enter(self, game):
        return self.passable

    def on_enter(self, game):
        pass

    def __str__(self):
        return self.icon

    def __repr__(self):
        return f"{type(self).__name__}({self._pos})"


class Floor(Cell):
    symbol = "."
    icon = "⬜"
    name = "пусто"


class Wall(Cell):
    symbol = "#"
    icon = "⬛"
    name = "стена"
    passable = False
    blocked_message = "Там стена!"


class Door(Cell):
    symbol = "D"
    name = "дверь"
    blocked_message = "Дверь закрыта 🔒 — нужен ключ"

    def __init__(self, pos):
        super().__init__(pos)
        self._open = False

    @property
    def passable(self):
        return self._open

    @property
    def icon(self):
        return "⬜" if self._open else "🔒"

    def open(self):
        self._open = True


class Key(Collectable, Cell):
    symbol = "K"
    icon = "🔑"
    name = "ключ"
    points = 10
    required = True

    def on_enter(self, game):
        super().on_enter(game)
        game.player.keys += 1
        game.say("Ты взял ключ 🔑")
        door = game.open_next_door()
        if door is not None:
            game.effect = door.pos
            game.say(game.message + " — где-то открылась дверь ✨")


class Trap(Dangerous, Cell):
    symbol = "^"
    icon = "🔥"
    name = "ловушка"

    def on_enter(self, game):
        super().on_enter(game)
        game.say(f"Ловушка! Жизней осталось: {game.player.lives}")


class Exit(Cell):
    symbol = "E"
    icon = "🏁"
    name = "выход"
    points = 50
    blocked_message = "Выход закрыт! Собери все ключи."

    def can_enter(self, game):
        return game.player.keys >= game.total_keys

    def on_enter(self, game):
        game.player.add_score(self.points)
        game.finish()
        game.say("Ты вышел из лабиринта!")


class Field:
    def __init__(self, rows, start):
        self._rows = rows
        self.start = start

    @staticmethod
    def read_rows(path):
        with open(path, encoding="utf-8") as f:
            return [line.rstrip("\n") for line in f if line.strip()]

    @classmethod
    def from_file(cls, path):
        cells = []
        start = None
        for y, row in enumerate(cls.read_rows(path)):
            line = []
            for x, ch in enumerate(row):
                pos = Point(x, y)
                if ch == "@":
                    start = pos
                    ch = "."
                line.append(Cell.create(ch, pos))
            cells.append(line)
        if start is None:
            raise ValueError("В уровне нет игрока '@'")
        return cls(cells, start)

    @property
    def rows(self):
        return self._rows

    @property
    def height(self):
        return len(self._rows)

    def __getitem__(self, point):
        return self._rows[point.y][point.x]

    def __contains__(self, point):
        return (0 <= point.y < len(self._rows)
                and 0 <= point.x < len(self._rows[point.y]))

    def __iter__(self):
        for row in self._rows:
            yield from row

    def __len__(self):
        return sum(len(row) for row in self._rows)

    def replace(self, point, cell):
        self._rows[point.y][point.x] = cell


class Player:
    MAX_LIVES = 3

    def __init__(self, pos):
        self._pos = pos
        self.keys = 0
        self.steps = 0
        self.score = 0
        self.visited = {pos}
        self.__lives = Player.MAX_LIVES

    @property
    def pos(self):
        return self._pos

    @property
    def lives(self):
        return self.__lives

    @lives.setter
    def lives(self, value):
        if not isinstance(value, int) or not 0 <= value <= Player.MAX_LIVES:
            raise ValueError(f"Жизни должны быть от 0 до {Player.MAX_LIVES}")
        self.__lives = value

    @property
    def alive(self):
        return self.__lives > 0

    def move_to(self, pos):
        self._pos = pos
        self.steps += 1
        self.visited.add(pos)

    def add_score(self, points):
        self.score += points

    def hurt(self, damage):
        self.lives = max(0, self.__lives - damage)

    def __lt__(self, other):
        if not isinstance(other, Player):
            return NotImplemented
        return self.score < other.score

    def __str__(self):
        return f"Игрок {self._pos}, жизней: {self.__lives}, очков: {self.score}"

    def __repr__(self):
        return f"Player({self._pos!r})"


class Game:
    created = 0

    def __init__(self, level_path):
        self.level_name = os.path.basename(level_path)
        self.field = Field.from_file(level_path)
        self.player = Player(self.field.start)
        self.total_keys = sum(1 for cell in self.field if cell.required)
        self.effect = None
        self.message = HELP
        self._finished = False
        self._closed_doors = [cell for cell in self.field if isinstance(cell, Door)]
        Game.created += 1

    @property
    def is_won(self):
        return self._finished and self.player.alive

    @property
    def is_lost(self):
        return not self.player.alive

    @property
    def is_over(self):
        return self._finished or self.is_lost

    def say(self, text):
        self.message = text

    def finish(self):
        self._finished = True

    def open_next_door(self):
        if not self._closed_doors:
            return None
        door = self._closed_doors.pop()
        door.open()
        return door

    def move(self, key):
        self.effect = None
        self.message = ""
        if self.is_over:
            return
        target = self.player.pos + DIRECTIONS[key]
        if target not in self.field:
            self.say("Там стена!")
            return
        cell = self.field[target]
        if not cell.can_enter(self):
            self.say(cell.blocked_message)
            return
        self.player.move_to(target)
        cell.on_enter(self)

    def __repr__(self):
        return f"Game({self.level_name!r}, {self.player!r})"


class Record:
    def __init__(self, level, player, steps, score):
        self.level = level
        self.player = player
        self.steps = steps
        self.score = score

    @classmethod
    def from_line(cls, line):
        level, player, steps, score, *_ = line.strip().split(";")
        return cls(level, player, int(steps), int(score))

    def to_line(self):
        return ";".join([self.level, self.player, str(self.steps), str(self.score)])

    def __lt__(self, other):
        if not isinstance(other, Record):
            return NotImplemented
        return (self.steps, -self.score) < (other.steps, -other.score)

    def __str__(self):
        return f"{self.player} — {self.steps} шагов, {self.score} очков"


class Storage:
    @staticmethod
    def level_paths():
        with open(INDEX_FILE, encoding="utf-8") as f:
            names = [line.strip() for line in f if line.strip()]
        return [os.path.join(LEVELS_DIR, name) for name in names]

    @staticmethod
    def save_record(record):
        with open(RECORDS_FILE, "a", encoding="utf-8") as f:
            f.write(record.to_line() + "\n")

    @staticmethod
    def load_records():
        records = []
        if not os.path.exists(RECORDS_FILE):
            return records
        with open(RECORDS_FILE, encoding="utf-8") as f:
            for line in f:
                try:
                    records.append(Record.from_line(line))
                except ValueError:
                    continue
        return records

    @classmethod
    def top(cls, level, count=3):
        return sorted(r for r in cls.load_records() if r.level == level)[:count]

    @staticmethod
    def save_game(game, index):
        with open(SAVE_FILE, "wb") as f:
            pickle.dump((game, index), f)

    @staticmethod
    def load_game():
        if not os.path.exists(SAVE_FILE):
            return None
        try:
            with open(SAVE_FILE, "rb") as f:
                return pickle.load(f)
        except Exception:
            return None


class ConsoleView:
    def ask_name(self):
        return input("Имя игрока: ").strip().title() or "Игрок"

    def prompt(self):
        return input("> ").strip().lower()

    def pause(self, text="Enter — дальше..."):
        input(text)

    def show_text(self, text):
        print(text)

    def render(self, game):
        os.system("cls" if os.name == "nt" else "clear")
        player = game.player
        for row in game.field.rows:
            line = []
            for cell in row:
                if cell.pos == player.pos:
                    line.append(PLAYER_ICON)
                elif cell.pos == game.effect:
                    line.append(EFFECT_ICON)
                else:
                    line.append(str(cell))
            print("".join(line))
        print()
        print(" | ".join([
            game.level_name,
            f"Ключи: {player.keys}/{game.total_keys}",
            f"Жизни: {player.lives}/{Player.MAX_LIVES}",
            f"Шаги: {player.steps}",
            f"Клеток посещено: {len(player.visited)}",
            f"Очки: {player.score}",
        ]))
        print(game.message)

    def show_win(self, game, top):
        self.render(game)
        player = game.player
        print(f"\n🎉 Уровень {game.level_name} пройден! "
              f"Шагов: {player.steps}, очков: {player.score}")
        print("🏆 Лучшие результаты:")
        for place, record in enumerate(top, start=1):
            print(f"  {place}. {record}")

    def show_lose(self, game):
        self.render(game)
        print("\n💀 Ты погиб. Уровень начнётся заново.")


class App:
    def __init__(self, view=None):
        self.view = view or ConsoleView()
        self.levels = Storage.level_paths()
        self.index = 0
        self.total_score = 0
        self.game = None
        self.name = "Игрок"

    def run(self):
        self.name = self.view.ask_name()
        while self.index < len(self.levels):
            self.game = Game(self.levels[self.index])
            result = self.play()
            if result == "quit":
                self.view.show_text("Игра завершена.")
                return
            if result == "win":
                self.total_score += self.game.player.score
                self.index += 1
        self.view.show_text(f"\n🏁 Все уровни пройдены! Общий счёт: {self.total_score}")

    def play(self):
        while True:
            self.view.render(self.game)
            cmd = self.view.prompt()

            if cmd == "q":
                return "quit"
            if cmd == "p":
                Storage.save_game(self.game, self.index)
                self.game.say("Игра сохранена 💾")
                continue
            if cmd == "l":
                data = Storage.load_game()
                if data is None:
                    self.game.say("Сохранения нет.")
                else:
                    self.game, self.index = data
                    self.game.say("Игра загружена 📂")
                continue
            if cmd not in DIRECTIONS:
                self.game.say("Используй W A S D (p, l, q — команды)")
                continue

            self.game.move(cmd)
            if self.game.is_won:
                player = self.game.player
                Storage.save_record(Record(self.game.level_name, self.name,
                                           player.steps, player.score))
                self.view.show_win(self.game, Storage.top(self.game.level_name))
                self.view.pause()
                return "win"
            if self.game.is_lost:
                self.view.show_lose(self.game)
                self.view.pause()
                return "lose"


if __name__ == "__main__":
    App().run()
