"""Quiet-time scheduling and grounded, local proactive messages."""
import random
import unittest
from types import SimpleNamespace

from lumi_friends.companion import Companion, INTERVALS, LINES, PERIOD_LINES, WEATHER_LINES


class Earliest:
    def uniform(self, low, high):
        return low

    def choice(self, values):
        return values[0]


class ContextFirst(Earliest):
    def choice(self, values):
        return values[-1]


class CompanionTests(unittest.TestCase):
    def test_first_message_waits_full_interval_and_suppression_freezes_clock(self):
        clock = Companion(rng=Earliest())
        self.assertIsNone(clock.tick(2699, eligible=True, character='penguin'))
        self.assertEqual(clock.remaining, 1)
        self.assertIsNone(clock.tick(86400, eligible=False, character='penguin'))
        self.assertEqual(clock.remaining, 1)
        self.assertIsInstance(clock.tick(1, eligible=True, character='penguin'), str)
        self.assertEqual(clock.remaining, 2700)

    def test_long_tick_emits_one_message_without_follow_up_backlog(self):
        clock = Companion(rng=Earliest())
        self.assertIsInstance(clock.tick(86400, eligible=True, character='otter'), str)
        self.assertIsNone(clock.tick(1, eligible=True, character='otter'))
        self.assertEqual(clock.remaining, 2699)

    def test_reset_after_chat_and_frequency_changes(self):
        clock = Companion(rng=Earliest())
        clock.tick(2600, eligible=True, character='lumi')
        clock.configure('moderate')
        self.assertEqual(clock.remaining, 100)
        clock.reset()
        self.assertEqual(clock.remaining, 2700)
        clock.configure('quiet')
        self.assertEqual(clock.remaining, 7200)
        clock.configure('lively')
        self.assertEqual(clock.remaining, 900)
        clock.configure('unrecognized')
        self.assertEqual(clock.frequency, 'moderate')
        self.assertEqual(clock.remaining, 2700)

    def test_random_intervals_stay_in_chosen_ranges(self):
        for frequency, (low, high) in INTERVALS.items():
            clock = Companion(frequency, random.Random(14))
            values = []
            for _ in range(40):
                clock.reset()
                values.append(clock.remaining)
            self.assertTrue(all(low <= value <= high for value in values))
            self.assertGreater(len(set(values)), 1)

    def test_no_immediate_repeats_even_after_character_switch(self):
        clock = Companion(rng=Earliest())
        first = clock.tick(2700, eligible=True, character='penguin')
        other = clock.tick(2700, eligible=True, character='otter')
        second = clock.tick(2700, eligible=True, character='penguin')
        self.assertIn(first, LINES['penguin'])
        self.assertIn(other, LINES['otter'])
        self.assertIn(second, LINES['penguin'])
        self.assertNotEqual(first, second)

    def test_only_current_available_weather_is_used(self):
        for role in LINES:
            with self.subTest(character=role):
                clock = Companion(rng=ContextFirst())
                fresh = SimpleNamespace(category='rain', available=True, current=True)
                self.assertEqual(clock.tick(2700, eligible=True, character=role, weather=fresh),
                                 WEATHER_LINES['rain'][role])
                stale = SimpleNamespace(category='rain', available=True, current=False)
                self.assertIn(clock.tick(2700, eligible=True, character=role, weather=stale), LINES[role])
                unavailable = dict(category='snow', available=False, current=True)
                self.assertIn(clock.tick(2700, eligible=True, character=role, weather=unavailable), LINES[role])

    def test_time_context_and_hot_weather_follow_supplied_state(self):
        clock = Companion(rng=ContextFirst())
        self.assertEqual(clock.tick(2700, eligible=True, character='lumi', period='morning'),
                         PERIOD_LINES['morning']['lumi'])
        hot = dict(available=True, current=True, category='clear', hot=True)
        self.assertEqual(clock.tick(2700, eligible=True, character='lumi', weather=hot),
                         WEATHER_LINES['hot']['lumi'])

    def test_bad_elapsed_values_do_not_advance_the_timer(self):
        clock = Companion(rng=Earliest())
        for dt in (0, -3, float('nan'), float('inf'), None, '3600'):
            self.assertIsNone(clock.tick(dt, eligible=True, character='penguin'))
            self.assertEqual(clock.remaining, 2700)


if __name__ == '__main__':
    unittest.main()
