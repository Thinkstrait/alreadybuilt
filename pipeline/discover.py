"""Find candidate repositories with the GitHub search API and filter them by their metadata (6.1 and 6.2)."""
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

import entries

TERMS_PATH = Path(__file__).with_name("search_terms.yml")
LICENSES = ("MIT", "Apache-2.0", "BSD-2-Clause", "BSD-3-Clause", "ISC")
MIN_STARS = 20
MAX_AGE_DAYS = 730
MAX_REPO_KB = 400_000
MAX_LANGUAGE_SHARE = 0.35
# Without these the most common languages fill every search. They are searched on their own as well.
RARER_LANGUAGES = ("C#", "C++", "Dart", "Elixir", "Go", "Java", "Kotlin", "PHP", "Ruby", "Rust", "Scala", "Svelte", "Vue")
COMMON_LANGUAGES = {"C", "JavaScript", "Python", "TypeScript", *RARER_LANGUAGES}
# Repositories in these are configuration, notes or editor plugins, not applications.
NOT_APP_LANGUAGES = {"Dockerfile", "Emacs Lisp", "HCL", "Jupyter Notebook", "Markdown", "MDX", "Nix", "TeX", "Vim Script"}
# GitHub names these as the main language when templates or styles are longer than the program, and "Hack" for some plain PHP files.
NOT_PROGRAM_LANGUAGES = {"Blade", "CSS", "EJS", "HTML", "Hack", "Handlebars", "Jinja", "Less", "Mustache", "Pug", "SCSS", "Smarty", "Twig"}
APPLE_LANGUAGES = {"Swift", "Objective-C"}
RUNS_ON_LINUX = {"vapor", "server-side-swift", "swift-server", "linux"}
MOBILE_LANGUAGES = {"Dart", "Kotlin"}
BUILD_ONLY_TOPICS = {"android", "android-app", "ios", "ios-app", "flutter", "flutter-app", "flutter-apps", "react-native", "expo", "jetpack-compose",
                     "discord-bot", "discord-js", "telegram-bot", "slack-bot", "whatsapp-bot"}
BUILD_ONLY_TEXT = re.compile(r"\b(android|flutter|react[ -]native|(discord|telegram|slack|whatsapp) bot)\b", re.I)
# From the first 200 candidates: what most of the refused ones and few of the accepted ones had in common.
ADD_ON_TEXT = re.compile(r"\b(plug-?ins?|add-?ons?|skills?|gem|engine|theme|collection|algorithms?|scripts?|userscript|neovim|nvim|obsidian|redmine|"
                         r"(for|in|to) (your |the )?(\w+ )?(rails|django|laravel|filament|elixir|phoenix|godot|unity|unreal|spring|delphi|wordpress|claude( code)?|agents?)"
                         r"( apps?| applications?| projects?)?)\b", re.I)
APP_TEXT = re.compile(r"\b(web ?)?(apps?|application|self-?hosted|system|manager|tracker|dashboard|platform|clone|game|website|web ?site|site|extension|cli|tui|"
                      r"command[- ]line|software|editor|viewer|player|server|tool|client|full-?stack|portal|panel|shop|store|blog|forum|chat)\b", re.I)
APP_TOPICS = {"self-hosted", "selfhosted", "webapp", "web-app", "web-application", "desktop-app", "cli", "tui", "game", "fullstack", "full-stack", "mern",
              "mern-stack", "chrome-extension", "firefox-extension", "browser-extension", "electron"}
TERMINAL_TOPICS = {"cli", "tui", "terminal", "command-line", "command-line-tool"}
TERMINAL_TEXT = re.compile(r"\b(cli|tui|terminal|command[- ]line)\b", re.I)
# What small organizations need. The retrieval test (retrieval/README.md) found that most requests are about this and few have a match.
WANTED = {"accounting", "appointment-queue", "asset-management", "crm", "document-management", "ecommerce", "event-ticketing", "expense-tracking",
          "forms-surveys", "helpdesk", "hotel-rental", "hr-recruiting", "inventory", "invoicing", "job-board", "learning-lms", "library-catalog",
          "petitions-fundraising", "polls-voting", "pos", "project-management", "real-estate", "restaurant", "scheduling", "school-management", "time-tracking"}
WANTED_WEIGHT = 3  # so many are picked for one of any other category
GENERAL_TOPICS = ("self-hosted", "webapp", "desktop-app", "productivity")

NOT_APP_NAME = re.compile(r"(^|[-_.])(awesome|tutorials?|course|homework|examples?|boilerplate|starter|templates?|sdk|"
                          r"bindings?|dotfiles|cheatsheet|workshop|bootcamp|learn|exercises?|plugin)([-_.]|$)", re.I)
NOT_APP_TEXT = re.compile(
    r"\b(curated list|awesome list|tutorials?|course ?work|homework|boilerplate|starter|template|"
    r"librar(y|ies) (for|to|that|which|of|written)|(\w+ )?(php|python|go|golang|node(\.?js)?|javascript|js|typescript|rust|java|"
    r"react|vue|swift|kotlin|flutter|ruby|c\+\+|\.net|laravel|django) (library|package|module|component|sdk|wrapper|"
    r"plugin|client)|sdk|api wrapper|wrapper (for|around)|ui kit|component library|npm package|framework for|"
    r"plugin for|package for|middleware|source code (for|of) (the|my) (book|article|blog post|video|talk))\b", re.I)

NOT_APP_TOPICS = re.compile(r"^(?!web-components?$|hacktoberfest|(music|media|photo|video|game|book|image|digital|personal)-library$|(dark|light)-theme$)(library|libraries|sdk|templates?|boilerplate|starter|starter-kit|awesome|awesome-list|tutorial|npm-package|ui-kit|"
                            r"[\w-]+-(library|package|component|components|sdk|template|boilerplate|starter|theme))$")


class SearchError(Exception):
    pass


def repo_id(full_name):
    return full_name.replace("/", "--").lower()


def language_id(name):
    return name.lower().replace(" ", "-")


class Search:
    """Repository search that stays within 30 requests a minute and obeys the limits that GitHub sends."""

    def __init__(self, token=None, pause=2.1, opener=urllib.request.urlopen, sleep=time.sleep):
        self.token, self.pause, self.opener, self.sleep = token, pause, opener, sleep

    def __call__(self, query, per_page=100):
        url = "https://api.github.com/search/repositories?" + urllib.parse.urlencode({"q": query, "per_page": per_page})
        headers = {"Accept": "application/vnd.github+json", "User-Agent": "catalog-pipeline"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        incomplete = 0
        for _ in range(6):
            self.sleep(self.pause)
            try:
                with self.opener(urllib.request.Request(url, headers=headers), timeout=60) as response:
                    data = json.load(response)
            except urllib.error.HTTPError as error:
                if error.code not in (403, 429, 500, 502, 503):
                    raise SearchError(f"HTTP {error.code} for {query}") from error
                self.sleep(self._wait(error.headers))
                continue
            except (urllib.error.URLError, TimeoutError):
                self.sleep(30)
                continue
            if data["incomplete_results"] and incomplete < 1:
                incomplete += 1
                continue
            return data["items"]
        raise SearchError(f"no answer for {query}")

    @staticmethod
    def _wait(headers):
        if value := headers.get("Retry-After"):
            return min(int(value), 900) + 1
        if headers.get("X-RateLimit-Remaining") == "0" and (reset := headers.get("X-RateLimit-Reset")):
            return min(max(int(reset) - time.time(), 0), 900) + 1
        return 60


def queries(categories=None, min_stars=MIN_STARS, today=None):
    """(category hint or None, query). Star ranges keep famous projects from hiding small ones."""
    since = (today or date.today()) - timedelta(days=MAX_AGE_DAYS)
    base = " ".join(f"license:{name.lower()}" for name in LICENSES) + f" pushed:>={since} archived:false fork:false"
    ranges = [f"stars:{min_stars}..300", "stars:>300"]
    for category, topics in entries.load(TERMS_PATH).items():
        if categories and category not in categories:
            continue
        for topic in topics:
            for stars in ranges:
                yield category, f"topic:{topic} {stars} {base}"
    if not categories:
        for language in RARER_LANGUAGES:
            for topic in GENERAL_TOPICS:
                yield None, f'topic:{topic} language:"{language}" stars:>={min_stars} {base}'


def summary(item):
    """Only what the pipeline needs. Nothing about the owner except the name in the address."""
    return {
        "repo": item["full_name"],
        "license": (item["license"] or {}).get("spdx_id"),
        "language": item["language"],
        "stars": item["stargazers_count"],
        "pushed_at": item["pushed_at"][:10],
        "size_kb": item["size"],
        "description": (item["description"] or "")[:300],
        "topics": item["topics"][:20],
        "archived": item["archived"], "fork": item["fork"], "disabled": item["disabled"],
        "is_template": item.get("is_template", False),
    }


def discover(search, plan, progress=print):
    """Search results by id. The same repository can answer several categories."""
    found = {}
    failed = number = 0
    for number, (category, query) in enumerate(plan, 1):
        try:
            items = search(query)
        except SearchError as error:
            progress(f"search failed: {error}")
            failed += 1
            continue
        for item in items:
            candidate = found.setdefault(repo_id(item["full_name"]), {**summary(item), "categories": []})
            if category and category not in candidate["categories"]:
                candidate["categories"].append(category)
        if number % 50 == 0:
            progress(f"{number} searches, {len(found)} repositories")
    if failed > number / 10:
        raise SearchError(f"{failed} of {number} searches failed")
    return found


def prefilter(candidate, min_stars=MIN_STARS, today=None):
    """None, or (code, detail) of the first rule that the metadata breaks."""
    oldest = (today or date.today()) - timedelta(days=MAX_AGE_DAYS)
    if candidate["license"] not in LICENSES:
        return "license_not_accepted", f"GitHub reports {candidate['license']}"
    for flag in ("archived", "fork", "disabled"):
        if candidate[flag]:
            return "status", f"the repository is marked as {flag}"
    if candidate["pushed_at"] < oldest.isoformat():
        return "stale", f"last push on {candidate['pushed_at']}"
    if candidate["stars"] < min_stars:
        return "too_few_stars", f"{candidate['stars']} stars"
    if not candidate["language"]:
        return "not_an_application", "GitHub finds no programming language"
    if candidate["language"] in NOT_APP_LANGUAGES:
        return "not_an_application", f"the main language is {candidate['language']}"
    if candidate["language"] in APPLE_LANGUAGES and not RUNS_ON_LINUX & set(candidate["topics"]):
        return "platform", f"{candidate['language']} without a sign that it runs on Linux, and we cannot build for macOS or iOS"
    if candidate["size_kb"] > MAX_REPO_KB:
        return "too_large", f"the repository has {candidate['size_kb']} KB"
    if candidate["is_template"]:
        return "not_an_application", "marked as a template"
    if match := NOT_APP_NAME.search(candidate["repo"].split("/")[1]):
        return "not_an_application", f"the name contains {match.group().strip('-_.').lower()}"
    if match := NOT_APP_TEXT.search(candidate["description"]):
        return "not_an_application", f"the description contains {match.group().lower()}"
    if topic := next((topic for topic in candidate["topics"] if NOT_APP_TOPICS.search(topic)), None):
        return "not_an_application", f"has the topic {topic}"
    return None


def probably_too_large(candidate):
    """Famous projects and big repositories often break the size rule, which is only known after the download."""
    return candidate["stars"] > 1500 or candidate["size_kb"] > 10_000


def probably_build_only(candidate):
    """Mobile applications and bots cannot start in the sandbox, and only a small part of the catalog may be like that (6.5)."""
    return (candidate["language"] in MOBILE_LANGUAGES or bool(BUILD_ONLY_TOPICS & set(candidate["topics"]))
            or bool(BUILD_ONLY_TEXT.search(candidate["description"])) or "discord-telegram-bot" in candidate["categories"])


def doubts(candidate):
    """How many signs speak against a complete application of the right size. It only decides what is picked first."""
    text = candidate["description"]
    return (2 * (candidate["language"] not in COMMON_LANGUAGES) + 2 * bool(ADD_ON_TEXT.search(f"{candidate['repo'].split('/')[1]} {text}"))
            + (not APP_TEXT.search(text) and not APP_TOPICS & set(candidate["topics"])) + probably_too_large(candidate)
            + bool(TERMINAL_TOPICS & set(candidate["topics"]) or TERMINAL_TEXT.search(text)))


def select(pool, count, taken_languages=(), taken_categories=(), build_only=None):
    """Pick candidates one category at a time, and in each the most promising ones, then the language that was picked least so far.

    pool: id -> candidate. The two taken lists describe what the catalog already has, so that later rounds balance it.
    build_only: how many may be picked that can probably only be built. None means any number.
    """
    languages, categories = Counter(taken_languages), Counter(taken_categories)
    groups = {}
    for key, candidate in sorted(pool.items()):
        for category in candidate["categories"] or ["(none)"]:
            groups.setdefault(category, []).append(key)
    picked, unstartable = [], {key for key in pool if probably_build_only(pool[key])}
    while groups and len(picked) < count:
        category = min(groups, key=lambda name: (categories[name] / (WANTED_WEIGHT if name in WANTED else 1), name))
        limit = MAX_LANGUAGE_SHARE * (len(taken_languages) + count)
        full = build_only is not None and len(unstartable.intersection(picked)) >= build_only
        open_keys = [key for key in groups[category] if key not in picked and not (full and key in unstartable)
                     and languages[language_id(pool[key]["language"])] < limit]
        if not open_keys:
            del groups[category]
            continue
        key = min(open_keys, key=lambda name: (
            doubts(pool[name]), languages[language_id(pool[name]["language"])], -pool[name]["stars"], name))
        picked.append(key)
        languages[language_id(pool[key]["language"])] += 1
        categories[category] += 1
    return picked
