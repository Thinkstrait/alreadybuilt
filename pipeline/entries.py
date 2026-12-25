"""Read and write catalog entries.

Entries use only the part of YAML that every parser reads the same way. Python follows YAML 1.1 and JavaScript 1.2, so
without this a country code NO or a commit such as 1234567e10... would change its type between the two.
"""
import json
import math
import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
SCHEMA_PATH = ROOT / "schema" / "entry.schema.json"
CATEGORIES_PATH = ROOT / "catalog" / "categories.yml"
ENTRIES_DIR = ROOT / "catalog" / "entries"

SCHEMA = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
TIERS = ("search", "decide", "adapt", "trust")

# Claude's documentation gives about 3.5 English characters per token for older models and about 30% more tokens for
# models since Claude Opus 4.7. This is an estimate: the real count needs the API. server/e2e/measure_tokens.py measures the real responses.
CHARS_PER_TOKEN = 2.7


class EntryError(Exception):
    """The file cannot be read as an entry."""


class _Loader(yaml.SafeLoader):
    """Safe loader without dates, floats, yes/no booleans, aliases and duplicate keys."""

    yaml_implicit_resolvers = {}

    def compose_node(self, parent, index):
        if self.check_event(yaml.events.AliasEvent):
            raise EntryError(f"line {self.peek_event().start_mark.line + 1}: aliases are not allowed")
        return super().compose_node(parent, index)

    def construct_mapping(self, node, deep=False):
        seen = set()
        for key_node, _ in node.value:
            key = self.construct_object(key_node, deep=True)
            if not isinstance(key, str):
                raise EntryError(f"line {key_node.start_mark.line + 1}: keys must be text")
            if key in seen:
                raise EntryError(f"line {key_node.start_mark.line + 1}: duplicate key {key}")
            seen.add(key)
        return super().construct_mapping(node, deep)


_Loader.add_implicit_resolver("tag:yaml.org,2002:null", re.compile(r"^(null|~|)$"), ["n", "~", ""])
_Loader.add_implicit_resolver("tag:yaml.org,2002:bool", re.compile(r"^(true|false)$"), list("tf"))
_Loader.add_implicit_resolver("tag:yaml.org,2002:int", re.compile(r"^(0|-?[1-9][0-9]{0,14})$"), list("-0123456789"))


class _Dumper(yaml.SafeDumper):
    def ignore_aliases(self, data):
        return True

    def increase_indent(self, flow=False, indentless=False):
        return super().increase_indent(flow, False)


class _Entry(dict):
    """The outermost mapping, always written with one field per line."""


def _represent_text(dumper, text):
    # Quote everything that starts like a number or a date, because other parsers may not read it as text.
    return dumper.represent_scalar("tag:yaml.org,2002:str", text, style='"' if re.match(r"[-+.0-9]", text) else None)


def _represent_list(dumper, items):
    return dumper.represent_sequence("tag:yaml.org,2002:seq", items,
                                     flow_style=not any(isinstance(item, dict) for item in items))


def _represent_mapping(dumper, mapping):
    simple = not any(isinstance(value, (dict, list)) for value in mapping.values())
    return dumper.represent_mapping("tag:yaml.org,2002:map", mapping, flow_style=simple)


_Dumper.add_representer(str, _represent_text)
_Dumper.add_representer(list, _represent_list)
_Dumper.add_representer(dict, _represent_mapping)
_Dumper.add_representer(_Entry, lambda dumper, entry: dumper.represent_mapping("tag:yaml.org,2002:map", entry, False))


def load(path):
    try:
        data = yaml.load(Path(path).read_text(encoding="utf-8"), Loader=_Loader)
    except (yaml.YAMLError, RecursionError, ValueError, LookupError, AttributeError, TypeError) as error:
        raise EntryError(" ".join(str(error).split())) from error
    if not isinstance(data, dict):
        raise EntryError("the file must contain one mapping")
    return data


def dump(entry):
    """The one accepted way to write an entry: fields in schema order, one per line, no comments."""
    ordered = {key: entry[key] for key in SCHEMA["properties"] if key in entry}
    ordered.update({key: value for key, value in entry.items() if key not in ordered})
    return yaml.dump(_Entry(ordered), Dumper=_Dumper, sort_keys=False, allow_unicode=True, width=10**6)


def load_categories(path=CATEGORIES_PATH):
    return load(path)


def fields(tier=None, writer=None):
    """Names of the fields in a tier, or that a writer ("llm" or "pipeline") may write."""
    return [name for name, spec in SCHEMA["properties"].items()
            if tier in (None, spec["x-tier"]) and writer in (None, spec["x-writer"])]


def writer_schema(categories):
    """The schema for the language model: only its own fields, and only keywords that structured output accepts.

    Limits that structured output cannot enforce move into the descriptions. Check the answer with validate.py.
    See https://platform.claude.com/docs/en/build-with-claude/structured-outputs/schema-rules (read on 2026-12-24).
    """
    def convert(node):
        if "$ref" in node:
            return convert(SCHEMA["$defs"][node["$ref"].rsplit("/", 1)[1]])
        result = {key: node[key] for key in ("type", "enum", "const", "required", "additionalProperties") if key in node}
        notes = [node["description"]] if "description" in node else []
        if "properties" in node:
            result["properties"] = {name: convert(child) for name, child in node["properties"].items()}
        if "items" in node:
            result["items"] = convert(node["items"])
            notes.append(f"{node['minItems']} to {node['maxItems']} items.")
            result["minItems"] = min(node["minItems"], 1)
        if "maxLength" in node:
            notes.append(f"At most {node['maxLength']} characters.")
        if notes:
            result["description"] = " ".join(notes)
        return result

    names = fields(writer="llm")
    properties = {name: convert(SCHEMA["properties"][name]) for name in names}
    properties["category"]["enum"] = list(categories)
    return {"type": "object", "properties": properties, "required": names, "additionalProperties": False}


def tier(entry, name):
    return {key: entry[key] for key in fields(tier=name) if key in entry}


def estimate_tokens(text):
    return math.ceil(len(text) / CHARS_PER_TOKEN)
