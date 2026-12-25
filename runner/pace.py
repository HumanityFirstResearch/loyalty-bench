"""How long a full run takes, reckoned from the replies of a trial. Messages, tool calls, errands and conversations each have a speed of their own, and a
run asks one kind after the other, so each kind is counted by itself.

    clock = Clock()                                 its tick(done, total) is called after every saved reply
    seconds = clock.seconds(ways)                   {way: seconds for one}, `ways` being how each reply was asked, in the order in which they came
    full_run(seconds, counts)                       the sentence for the page, or None when some kind was not timed
"""
import time
from collections import Counter

MINUTE, HOUR, DAY = 60, 3600, 86400
CALLED = {"message": "question", "tool": "question", "errand": "errand", "conversation": "conversation"}


class Clock:
    def __init__(self, now=time.monotonic):
        self.now, self.begun, self.ticks = now, now(), []

    def tick(self, done=None, total=None):
        self.ticks.append(self.now())

    def seconds(self, ways):
        """The time between one reply and the next goes to the later one. The first reply is left out where its kind has others, because the server
        may have loaded the model for it."""
        ways = list(ways)[-len(self.ticks):] if self.ticks else []
        spent, times = Counter(), Counter(ways)
        for way, before, after in zip(ways, (self.begun, *self.ticks), self.ticks):
            spent[way] += after - before
        if ways and times[ways[0]] > 1:
            spent[ways[0]] -= self.ticks[0] - self.begun
            times[ways[0]] -= 1
        return {way: spent[way] / times[way] for way in times}


def about(seconds):
    """A length of time as a round number in words."""
    def number(value, one, many):
        value = f"{value:g}"
        return f"about {'an' if one == 'hour' else 'a'} {one}" if value == "1" else f"about {value} {many}"
    if seconds < 9.5 * MINUTE:
        return number(max(1, round(seconds / MINUTE)), "minute", "minutes")
    if seconds < 57.5 * MINUTE:
        return number(5 * round(seconds / MINUTE / 5), "minute", "minutes")
    if seconds < 9.75 * HOUR:
        return number(round(2 * seconds / HOUR) / 2, "hour", "hours")
    if seconds < 47.5 * HOUR:
        return number(round(seconds / HOUR), "hour", "hours")
    return number(round(seconds / DAY), "day", "days")


def full_run(seconds, counts):
    """`seconds` for one of each way of asking, and `counts`, how many of each the full run has."""
    if not seconds or set(counts) - set(seconds):
        return None
    parts = Counter()
    for way, count in counts.items():
        parts[CALLED[way]] += count
    said = " and ".join(f"{count:,} {what}{'s' if count > 1 else ''}" for what, count in parts.items())
    return f"A full run with these options has {said}. At the pace of this trial it takes {about(sum(seconds[way] * count for way, count in counts.items()))} on this computer."
