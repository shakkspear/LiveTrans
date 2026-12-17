"""Check the palette shipped with the app. Run directly to print the five lowest combinations."""
from itertools import product
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from theme import OPTIONS, PALETTE, TRANSLATION_TEXT_WEIGHT, preferences, resolve_appearance


def rgb(value):
    return tuple(int(value[index:index + 2], 16) / 255 for index in (1, 3, 5))


def luminance(channels):
    linear = [value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4
              for value in channels]
    return sum(value * weight for value, weight in zip(linear, (0.2126, 0.7152, 0.0722)))


def contrast(first, second):
    lighter, darker = sorted((luminance(first), luminance(second)), reverse=True)
    return (lighter + 0.05) / (darker + 0.05)


def mix(first, second, weight):
    return tuple(left * weight + right * (1 - weight) for left, right in zip(first, second))


def checks():
    for combo in product(PALETTE["neutral"], OPTIONS["accent"], OPTIONS["text_color"], OPTIONS["translation_color"]):
        mode, accent_name, text_name, translation_mode = combo
        neutral = PALETTE["neutral"][mode]
        accent_values = PALETTE["accent"][accent_name][mode]
        accent, accent_translation = map(rgb, accent_values[:2])
        accent_ink = rgb(accent_values[2]) if len(accent_values) > 2 else accent
        swatch = rgb(accent_values[3]) if len(accent_values) > 3 else accent
        foreground = rgb(PALETTE["text"][text_name][mode])
        translation = accent_translation if translation_mode == "accent" else mix(
            foreground, rgb(neutral["bg"]), TRANSLATION_TEXT_WEIGHT / 100)
        button_text = rgb(neutral["button-fg"])
        values = [("button", contrast(button_text, accent), 4.5)]
        for surface_name in ("bg", "panel", "panel2"):
            surface = rgb(neutral[surface_name])
            values.extend([
                (f"fg/{surface_name}", contrast(foreground, surface), 7),
                (f"translation/{surface_name}", contrast(translation, surface), 4.5),
                (f"muted/{surface_name}", contrast(rgb(neutral["muted"]), surface), 4.5),
                (f"accent-text/{surface_name}", contrast(accent_ink, surface), 4.5),
                (f"accent-ui/{surface_name}", contrast(accent, surface), 3),
                (f"swatch-ui/{surface_name}", contrast(swatch, surface), 3),
            ])
        yield combo, values


class ThemeContrastTests(unittest.TestCase):
    def test_all_combinations(self):
        combinations = list(checks())
        self.assertEqual(len(combinations), 128)
        for combo, metrics in combinations:
            for role, actual, required in metrics:
                with self.subTest(theme=combo, role=role):
                    self.assertGreaterEqual(actual, required)

    def test_legacy_and_invalid_preferences(self):
        expected = dict(appearance="dark", mode="dark", accent="amber", text_color="snow", translation_color="accent")
        self.assertEqual(resolve_appearance({}), expected)
        self.assertEqual(resolve_appearance({"appearance": [], "accent": "unknown", "text_color": None}), expected)
        with self.assertRaisesRegex(ValueError, "invalid_request"):
            preferences({"accent": "unknown"}, strict=True)
        self.assertEqual(preferences({"accent": "sakura", "audio_source": "microphone"}), {"accent": "sakura"})


if __name__ == "__main__":
    ranking = []
    for combo, values in checks():
        role, value, _ = min(values, key=lambda metric: metric[1])
        ranking.append((value, combo, role))
    for value, combo, role in sorted(ranking)[:5]:
        print(f"{'/'.join(combo)}  {role}  {value:.4f}:1", flush=True)
    unittest.main()
