"""Run with: python3 -m unittest discover -s pipeline/tests"""
import json
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
import translations  # noqa: E402

WORDS = [f"text{number}" for number in range(20)]


def php(own):
    return "<?php\nreturn [\n" + "".join(f"  '{word}' => '{own}{word}',\n" for word in WORDS) + "];\n"


class TranslationsTest(unittest.TestCase):
    def test_places(self):
        for path, expected in {"lang/de/shop.php": ("lang/*", "de"), "locales/pt-BR.yml": ("locales/*.yml", "pt-BR"), "i18n/messages.zh_CN.xlf": ("i18n/messages.*.xlf", "zh-CN"),
                               "locale/el/LC_MESSAGES/django.po": ("locale/*", "el"), "src/strings/fr.ts": ("src/strings/*.ts", "fr"), "src/app/main.ts": None, "lib/api/x.json": None,
                               "de/README.md": None}.items():
            self.assertEqual(translations.place(path), expected, path)

    def test_a_copy_of_the_english_texts_is_no_translation(self):
        files = {"lang/en/a.php": php(""), "lang/de/a.php": php("de "), "lang/ko/a.php": php(""), "lang/fr/a.php": "<?php\nreturn ['text1' => 'un'];\n"}
        table = translations.table(files)
        self.assertIn("en: 20 texts", table)
        self.assertIn("de: 100% there, 100% differ from en", table)
        self.assertIn("ko: 100% there, 0% differ from en", table)
        self.assertIn("fr: 5% there, 5% differ from en", table)

    def test_formats(self):
        formats = {"json": lambda own: json.dumps({"menu": {word: own + word for word in WORDS}}),
                   "yml": lambda own: "menu:\n" + "".join(f"  {word}: \"{own}{word}\"\n" for word in WORDS),
                   "po": lambda own: 'msgid ""\nmsgstr ""\n"Language: x\\n"\n\n' + "".join(f'msgid "{word}"\nmsgstr "{own}{word}"\n\n' for word in WORDS),
                   "xlf": lambda own: "".join(f"<unit><source>{word}</source>\n<target>{own}{word}</target></unit>" for word in WORDS),
                   "properties": lambda own: "".join(f"{word}={own}{word}\n" for word in WORDS),
                   "ts": lambda own: "export const x = {\n" + "".join(f"  {word}: '{own}{word}',\n" for word in WORDS) + "}"}
        for ending, write in formats.items():
            table = translations.table({f"locales/en.{ending}": write(""), f"locales/de.{ending}": write("de "), f"locales/it.{ending}": write("")})
            self.assertRegex(table, r"de: 100% there, (9\d|100)% differ from en", ending)
            self.assertRegex(table, r"it: 100% there, 0% differ from en", ending)

    def test_missing_texts_of_a_format_with_empty_places(self):
        files = {f"locale/{tag}/x.po": "".join(f'msgid "{word}"\nmsgstr "{own + word if number < last else ""}"\n\n' for number, word in enumerate(WORDS))
                 for tag, own, last in (("en", "", 20), ("fr", "fr ", 5))}
        self.assertIn("fr: 25% there, 25% differ from en", translations.table(files))

    def test_nothing_to_count(self):
        self.assertEqual(translations.table({"app.py": "x = 1", "locales/en.json": json.dumps(dict.fromkeys(WORDS, "a"))}), "")
        self.assertEqual(translations.table({"locales/en.json": "{", "locales/de.json": "[" * 5000}), "")

    def test_strange_files_end_soon(self):
        started = time.monotonic()
        for name, text in {"a/de.po": 'msgid "a"\n' + '"a" ' * 100_000, "de.xlf": "<source>" * 50_000, "de.ts": "a:`" * 100_000, "de.yml": "a " * 200_000}.items():
            translations.texts(name, text)
        self.assertLess(time.monotonic() - started, 20)


if __name__ == "__main__":
    unittest.main()
